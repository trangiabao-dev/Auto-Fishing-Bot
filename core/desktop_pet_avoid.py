"""
Desktop Pet spatial avoidance & smooth spring-physics engine.

Keeps the floating Desktop Pet clear of Play Together HUD clusters, the character's
Head ROI during fishing, and screen modals, while supporting:
- 'free' mode: smooth curved roaming + occasional window perching when bot is idle.
- 'follow' mode: playful cursor tracking with a safe standoff radius (auto-yields when bot runs).
- 'region' mode: stays strictly inside a user-drawn rectangular flight zone.
- 'idle' mode: rests in place (supports throw-and-bounce and still escapes active avoid zones).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import random
from typing import List, Optional, Sequence, Tuple

from core.geometry import Rect

# 5 fixed Play Together HUD clusters (normalized fractions of game frame)
_HUD_AVOID_FRACTIONS: Tuple[Tuple[float, float, float, float], ...] = (
    (0.00, 0.00, 0.22, 0.36),  # Top-left: avatar, hearts, daily quests, time-of-day
    (0.60, 0.00, 1.00, 0.34),  # Top-right: currency, events, shop, map, farm actions
    (0.91, 0.34, 1.00, 0.65),  # Mid-right: phone & backpack
    (0.72, 0.54, 1.00, 1.00),  # Bottom-right: cast/reel/net/keep, +, [X], jump, vehicle
    (0.26, 0.86, 0.74, 1.00),  # Bottom-center: chat & hotbar 1..6 + Tab
)

_CENTER_MODAL_FRACTION: Tuple[float, float, float, float] = (0.30, 0.25, 0.70, 0.80)
_FARM_MODAL_FRACTION: Tuple[float, float, float, float] = (0.12, 0.12, 0.90, 0.90)


def _frac_rect(
    frac: Tuple[float, float, float, float],
    fw: int,
    fh: int,
    ox: int,
    oy: int,
) -> Rect:
    x0 = ox + int(round(fw * frac[0]))
    y0 = oy + int(round(fh * frac[1]))
    x1 = ox + int(round(fw * frac[2]))
    y1 = oy + int(round(fh * frac[3]))
    return Rect(x0, y0, max(1, x1 - x0), max(1, y1 - y0))


def build_fishing_avoid_rects(
    frame_wh: Tuple[int, int],
    origin: Tuple[int, int] = (0, 0),
    head_roi: Optional[Tuple[int, int, int, int]] = None,
    state_name: str = "STAGE_2",
    head_pad: int = 36,
) -> List[Rect]:
    """Builds all screen-space rectangles the Desktop Pet must avoid during bot runs."""
    fw, fh = int(frame_wh[0]), int(frame_wh[1])
    ox, oy = int(origin[0]), int(origin[1])
    if fw <= 0 or fh <= 0:
        return []

    rects: List[Rect] = [_frac_rect(f, fw, fh, ox, oy) for f in _HUD_AVOID_FRACTIONS]

    if head_roi is not None and len(head_roi) == 4:
        hx, hy, hw, hh = (int(v) for v in head_roi)
        if hw > 0 and hh > 0:
            rects.append(
                Rect(
                    hx - head_pad,
                    hy - head_pad,
                    hw + 2 * head_pad,
                    hh + 2 * head_pad,
                )
            )

    state_u = str(state_name).upper()
    if state_u == "FARM":
        rects.append(_frac_rect(_FARM_MODAL_FRACTION, fw, fh, ox, oy))
    elif state_u in ("STAGE_3", "STAGE_REPAIR"):
        rects.append(_frac_rect(_CENTER_MODAL_FRACTION, fw, fh, ox, oy))

    return rects


def is_pet_overlapping_head_roi(
    pet_rect: Optional[Rect],
    head_roi: Optional[Tuple[int, int, int, int]],
    pad: int = 18,
) -> bool:
    """True when the floating pet currently intersects the character's Head ROI (+ pad)."""
    if pet_rect is None or head_roi is None or len(head_roi) != 4:
        return False
    hx, hy, hw, hh = (int(v) for v in head_roi)
    if hw <= 0 or hh <= 0:
        return False
    guarded = Rect(hx - pad, hy - pad, hw + 2 * pad, hh + 2 * pad)
    return pet_rect.intersect(guarded) is not None


@dataclass(frozen=True)
class PetPhysicsState:
    x: float
    y: float
    tx: float
    ty: float
    vx: float = 0.0
    vy: float = 0.0
    yaw: int = 1
    mode: str = "free"                 # "free" | "follow" | "region" | "idle"
    flight_region: Optional[Rect] = None
    dragging: bool = False
    is_escaping: bool = False
    fsm_timer: float = 2.0
    hover_timer: float = 0.0
    arc_sign: float = 1.0
    perching: bool = False
    perch_timer: float = 0.0
    bounce_seq: int = 0
    phase: str = "outside"             # "in_app" | "exiting" | "outside" | "returning"
    bonk_timer: float = 0.0
    bonk_dir: int = 1
    wall_stun_timer: float = 0.0
    wall_stun_type: str = ""           # "wall_splat" | "wall_bump" | "wall_pinball"
    wall_hit_side: str = ""            # "left" | "right" | "top" | "bottom"
    wall_bounce_stage: int = 0
    spin_dizzy_timer: float = 0.0


WALL_STUN_DURS = {
    "wall_splat": 2.15,
    "wall_bump": 2.25,
    "wall_pinball": 2.30,
}
_WALL_STUN_BAG: List[str] = []
_LAST_WALL_STUN: str = ""


def next_wall_stun_style() -> str:
    global _WALL_STUN_BAG, _LAST_WALL_STUN
    if not _WALL_STUN_BAG:
        _WALL_STUN_BAG = list(WALL_STUN_DURS.keys())
        random.shuffle(_WALL_STUN_BAG)
        if len(_WALL_STUN_BAG) > 1 and _WALL_STUN_BAG[-1] == _LAST_WALL_STUN:
            _WALL_STUN_BAG[0], _WALL_STUN_BAG[-1] = _WALL_STUN_BAG[-1], _WALL_STUN_BAG[0]
    _LAST_WALL_STUN = _WALL_STUN_BAG.pop()
    return _LAST_WALL_STUN


def eval_app_edge_relation(
    x: float,
    y: float,
    app_rect: Tuple[int, int, int, int],
) -> Tuple[float, float, float, float]:
    """
    Returns (min_inside_dist, outside_dist, out_nx, out_ny) relative to app_rect:
    - min_inside_dist > 0 when inside app_rect (distance to nearest edge).
    - outside_dist > 0 when outside app_rect (Euclidean distance to border).
    - (out_nx, out_ny) is outward unit normal from the nearest app border.
    """
    mx, my, mw, mh = float(app_rect[0]), float(app_rect[1]), float(app_rect[2]), float(app_rect[3])
    right = mx + mw
    bottom = my + mh

    d_left = x - mx
    d_right = right - x
    d_top = y - my
    d_bottom = bottom - y
    min_inside = min(d_left, d_right, d_top, d_bottom)

    clamped_x = max(mx, min(right, x))
    clamped_y = max(my, min(bottom, y))
    dx_out = x - clamped_x
    dy_out = y - clamped_y
    outside_dist = math.hypot(dx_out, dy_out)

    if outside_dist > 1e-3:
        nx, ny = dx_out / outside_dist, dy_out / outside_dist
    else:
        edges = [
            (abs(d_left), -1.0, 0.0),
            (abs(d_right), 1.0, 0.0),
            (abs(d_top), 0.0, -1.0),
            (abs(d_bottom), 0.0, 1.0),
        ]
        edges.sort(key=lambda item: item[0])
        _, nx, ny = edges[0]
    return (min_inside, outside_dist, nx, ny)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _pet_box(x: float, y: float, pet_size: int) -> Rect:
    half = max(16, int(pet_size // 2))
    return Rect(int(round(x - half)), int(round(y - half)), 2 * half, 2 * half)


def _overlaps_any(box: Rect, avoid_rects: Sequence[Rect]) -> Optional[Rect]:
    for r in avoid_rects:
        if box.intersect(r) is not None:
            return r
    return None


def _point_in_any_monitor(px: float, py: float, monitors: Sequence[Rect]) -> bool:
    for m in monitors:
        if m.x <= px <= m.right and m.y <= py <= m.bottom:
            return True
    return False


def _nearest_monitor(x: float, y: float, monitors: Sequence[Rect]) -> Rect:
    best = monitors[0]
    best_d2 = float("inf")
    for m in monitors:
        cx = _clamp(x, float(m.x), float(m.right))
        cy = _clamp(y, float(m.y), float(m.bottom))
        d2 = (x - cx) ** 2 + (y - cy) ** 2
        if d2 == 0.0:
            return m
        if d2 < best_d2:
            best_d2 = d2
            best = m
    return best


def _monitor_travel_limits(
    x: float,
    y: float,
    half: float,
    monitors: Sequence[Rect],
) -> Tuple[float, float, float, float]:
    """
    Computes (min_x, max_x, min_y, max_y) around the monitor containing (x, y).
    Shared borders connected to another monitor stay open so the pet crosses seamlessly;
    outer borders and L-shaped dead voids act as solid walls inset by `half`.
    """
    m = _nearest_monitor(x, y, monitors)
    probe = max(6.0, half * 0.25)

    left_open = _point_in_any_monitor(m.x - probe, y, monitors)
    right_open = _point_in_any_monitor(m.right + probe, y, monitors)
    top_open = _point_in_any_monitor(x, m.y - probe, monitors)
    bot_open = _point_in_any_monitor(x, m.bottom + probe, monitors)

    min_x = (m.x - half) if left_open else (m.x + half)
    max_x = (m.right + half) if right_open else (m.right - half)
    min_y = (m.y - half) if top_open else (m.y + half)
    max_y = (m.bottom + half) if bot_open else (m.bottom - half)

    if min_x > max_x:
        mid_x = m.x + m.w * 0.5
        min_x = max_x = mid_x
    if min_y > max_y:
        mid_y = m.y + m.h * 0.5
        min_y = max_y = mid_y
    return (min_x, max_x, min_y, max_y)


def clamp_pet_to_monitors(
    x: float,
    y: float,
    wall_half: float,
    monitors: Sequence[Rect],
    fallback_bounds: Rect,
) -> Tuple[float, float, str]:
    """
    Clamps (x, y) to the union of real monitors using visual `wall_half`.
    Returns (clamped_x, clamped_y, hit_side) where `hit_side` is non-empty only on true outer walls.
    """
    if not monitors:
        lo_x = fallback_bounds.x + wall_half
        hi_x = max(lo_x, fallback_bounds.right - wall_half)
        lo_y = fallback_bounds.y + wall_half
        hi_y = max(lo_y, fallback_bounds.bottom - wall_half)
    else:
        lo_x, hi_x, lo_y, hi_y = _monitor_travel_limits(x, y, wall_half, monitors)

    cx = _clamp(x, lo_x, hi_x)
    cy = _clamp(y, lo_y, hi_y)
    hit_side = ""
    dx_pen = 0.0
    dy_pen = 0.0
    if x < lo_x - 0.5:
        dx_pen = lo_x - x
        hit_side = "left"
    elif x > hi_x + 0.5:
        dx_pen = x - hi_x
        hit_side = "right"

    if y < lo_y - 0.5:
        dy_pen = lo_y - y
        if dy_pen > dx_pen:
            hit_side = "top"
    elif y > hi_y + 0.5:
        dy_pen = y - hi_y
        if dy_pen > dx_pen:
            hit_side = "bottom"

    return (cx, cy, hit_side)


def _clamp_to_monitors(
    x: float,
    y: float,
    half: float,
    monitors: Sequence[Rect],
    fallback_bounds: Rect,
) -> Tuple[float, float]:
    cx, cy, _ = clamp_pet_to_monitors(x, y, half, monitors, fallback_bounds)
    return (cx, cy)


def _pick_safe_target(
    bounds: Rect,
    pet_size: int,
    avoid_rects: Sequence[Rect],
    cur_x: float,
    cur_y: float,
    monitor_rects: Sequence[Rect] = (),
    dpi_scale: float = 1.0,
) -> Tuple[float, float]:
    dpi = max(0.75, float(dpi_scale))
    half = max(20.0 * dpi, pet_size * 0.5)

    chosen_bounds = bounds
    if len(monitor_rects) > 1:
        cur_mon = _nearest_monitor(cur_x, cur_y, monitor_rects)
        if random.random() < 0.62:
            chosen_bounds = cur_mon
        else:
            others = [m for m in monitor_rects if m != cur_mon]
            chosen_bounds = random.choice(others) if others else cur_mon
    elif len(monitor_rects) == 1:
        chosen_bounds = monitor_rects[0]

    min_x = chosen_bounds.x + half
    max_x = max(min_x, chosen_bounds.right - half)
    min_y = chosen_bounds.y + half
    max_y = max(min_y, chosen_bounds.bottom - half)

    min_hop = 90.0 * dpi
    for _ in range(18):
        cx = random.uniform(min_x, max_x)
        cy = random.uniform(min_y, max_y)
        if math.hypot(cx - cur_x, cy - cur_y) < min_hop and (max_x - min_x) > 220.0 * dpi:
            continue
        if _overlaps_any(_pet_box(cx, cy, pet_size), avoid_rects) is None:
            return (cx, cy)
    return (cur_x, cur_y)


def _nearest_escape_delta(
    box: Rect,
    avoid: Rect,
    bounds: Rect,
    pet_size: int,
) -> Tuple[float, float]:
    """Returns a unit direction vector pushing `box` out of `avoid` toward the nearest valid edge."""
    half = max(16.0, pet_size * 0.5)
    candidates: List[Tuple[float, float, float]] = []

    push_left = (avoid.x - half) - (box.x + box.w / 2.0)
    push_right = (avoid.right + half) - (box.x + box.w / 2.0)
    push_up = (avoid.y - half) - (box.y + box.h / 2.0)
    push_down = (avoid.bottom + half) - (box.y + box.h / 2.0)

    if avoid.x - half >= bounds.x + half:
        candidates.append((abs(push_left), -1.0, 0.0))
    if avoid.right + half <= bounds.right - half:
        candidates.append((abs(push_right), 1.0, 0.0))
    if avoid.y - half >= bounds.y + half:
        candidates.append((abs(push_up), 0.0, -1.0))
    if avoid.bottom + half <= bounds.bottom - half:
        candidates.append((abs(push_down), 0.0, 1.0))

    if candidates:
        candidates.sort(key=lambda c: c[0])
        _, dx, dy = candidates[0]
        return (dx, dy)

    cx = box.x + box.w / 2.0
    cy = box.y + box.h / 2.0
    ax = avoid.x + avoid.w / 2.0
    ay = avoid.y + avoid.h / 2.0
    vx, vy = cx - ax, cy - ay
    dist = math.hypot(vx, vy)
    if dist < 1e-3:
        return (-1.0, 0.0)
    return (vx / dist, vy / dist)


def step_pet_physics(
    state: PetPhysicsState,
    dt: float,
    screen_rect: Rect,
    pet_size: int = 140,
    avoid_rects: Sequence[Rect] = (),
    cursor_pos: Optional[Tuple[int, int]] = None,
    perch_rect: Optional[Rect] = None,
    bot_active: bool = False,
    app_rect: Optional[Rect] = None,
    monitor_rects: Sequence[Rect] = (),
    dpi_scale: float = 1.0,
    wall_half: Optional[float] = None,
) -> PetPhysicsState:
    """Advances Desktop Pet position by `dt` seconds with multi-monitor & DPI-independent spring steering."""
    dt = max(0.001, min(0.08, float(dt)))
    dpi = max(0.75, min(4.0, float(dpi_scale)))
    use_region = (state.mode == "region" and state.flight_region is not None)
    bounds = state.flight_region if use_region else screen_rect
    active_monitors: Sequence[Rect] = () if use_region else monitor_rects

    half = max(16.0 * dpi, pet_size * 0.5)
    w_half = max(14.0 * dpi, float(wall_half)) if wall_half is not None else half
    s_min_x = screen_rect.x + w_half
    s_max_x = max(s_min_x, screen_rect.right - w_half)
    s_min_y = screen_rect.y + w_half
    s_max_y = max(s_min_y, screen_rect.bottom - w_half)

    if state.dragging:
        return replace(
            state,
            is_escaping=False,
            perching=False,
            hover_timer=0.0,
            bonk_timer=0.0,
            vx=0.0,
            vy=0.0,
        )

    # 0. Pha bị choáng sau khi đập đầu vào mép app (giữ nguyên hành vi cũ)
    if state.bonk_timer > 0.0:
        rem_b = max(0.0, state.bonk_timer - dt)
        drag = math.exp(-5.8 * dt)
        nvx = state.vx * drag
        nvy = state.vy * drag
        nx = _clamp(state.x + nvx * dt, s_min_x, s_max_x)
        ny = _clamp(state.y + nvy * dt, s_min_y, s_max_y)
        return replace(
            state,
            x=nx,
            y=ny,
            vx=nvx,
            vy=nvy,
            bonk_timer=rem_b,
            is_escaping=False,
            perching=False,
            hover_timer=0.0,
        )

    # 0.1. Pha choáng đập 4 mép màn hình (kèm hit-stop 75ms tại điểm chạm để khớp khung ảnh JS)
    if state.wall_stun_timer > 0.0 and state.phase == "outside":
        cur_box_w = _pet_box(state.x, state.y, pet_size)
        if not (bot_active and _overlaps_any(cur_box_w, avoid_rects) is not None):
            total_w = WALL_STUN_DURS.get(state.wall_stun_type, 2.20)
            elapsed_w = max(0.0, total_w - state.wall_stun_timer)
            rem_w = max(0.0, state.wall_stun_timer - dt)
            nvx, nvy = state.vx, state.vy
            step_vx, step_vy = nvx, nvy
            w_stage = state.wall_bounce_stage

            if state.wall_stun_type == "wall_splat":
                if elapsed_w < 0.42:
                    # Dính bẹp cứng ngay mặt kính
                    nvx, nvy = 0.0, 0.0
                    step_vx, step_vy = 0.0, 0.0
                elif elapsed_w < 1.15:
                    # Trượt từ từ dọc sát theo mặt kính
                    nvx = 0.0
                    nvy = 62.0 * dpi if state.wall_hit_side != "bottom" else -26.0 * dpi
                    step_vx, step_vy = nvx, nvy
                elif elapsed_w < 1.50:
                    # Tách nhẹ khỏi kính rồi lơ lửng hồi phục
                    nvx = (52.0 * dpi) if state.wall_hit_side == "left" else ((-52.0 * dpi) if state.wall_hit_side == "right" else 0.0)
                    nvy = (42.0 * dpi) if state.wall_hit_side == "top" else ((-36.0 * dpi) if state.wall_hit_side == "bottom" else 12.0 * dpi)
                    step_vx, step_vy = nvx, nvy
                else:
                    drag_s = math.exp(-5.8 * dt)
                    nvx *= drag_s
                    nvy *= drag_s
                    step_vx, step_vy = nvx, nvy
            elif elapsed_w < 0.075:
                # Hit-stop 75ms giữ thân pet ngay sát mép tường để lóe sóng/vết đập đúng vị trí
                step_vx, step_vy = 0.0, 0.0
            elif state.wall_stun_type == "wall_pinball":
                if w_stage == 1 and elapsed_w >= 0.30:
                    w_stage = 0
                    nvx = nvx * 0.92
                    nvy = nvy * 0.72 - 155.0 * dpi
                else:
                    drag_p = math.exp(-3.1 * dt)
                    nvx *= drag_p
                    nvy *= drag_p
                step_vx, step_vy = nvx, nvy
            else:
                drag_b = math.exp(-3.8 * dt)
                nvx *= drag_b
                nvy *= drag_b
                step_vx, step_vy = nvx, nvy

            nx, ny = _clamp_to_monitors(state.x + step_vx * dt, state.y + step_vy * dt, w_half, active_monitors, bounds)
            return replace(
                state,
                x=nx,
                y=ny,
                tx=nx,
                ty=ny,
                vx=nvx,
                vy=nvy,
                wall_stun_timer=rem_w,
                wall_stun_type=state.wall_stun_type if rem_w > 0.0 else "",
                wall_hit_side=state.wall_hit_side if rem_w > 0.0 else "",
                wall_bounce_stage=w_stage if rem_w > 0.0 else 0,
                is_escaping=False,
                perching=False,
                hover_timer=0.0,
            )

    # 0.2. Pha choáng sau khi bị kéo nhanh / quay vòng tròn liên tục
    if state.spin_dizzy_timer > 0.0 and state.phase == "outside":
        cur_box_s = _pet_box(state.x, state.y, pet_size)
        if not (bot_active and _overlaps_any(cur_box_s, avoid_rects) is not None):
            rem_s = max(0.0, state.spin_dizzy_timer - dt)
            drag_d = math.exp(-5.0 * dt)
            nvx = state.vx * drag_d
            nvy = state.vy * drag_d
            nx, ny = _clamp_to_monitors(state.x + nvx * dt, state.y + nvy * dt, w_half, active_monitors, bounds)
            return replace(
                state,
                x=nx,
                y=ny,
                tx=nx,
                ty=ny,
                vx=nvx,
                vy=nvy,
                spin_dizzy_timer=rem_s,
                is_escaping=False,
                perching=False,
                hover_timer=0.0,
            )

    # 0.5. Pha bay mượt từ bất kỳ màn hình nào quay về trong app
    if state.phase == "returning":
        x_cur = _clamp(state.x, s_min_x, s_max_x)
        y_cur = _clamp(state.y, s_min_y, s_max_y)
        inside_safe = False
        if app_rect is not None and app_rect.w >= int(120 * dpi) and app_rect.h >= int(100 * dpi):
            pad_x = min(68.0 * dpi, app_rect.w * 0.24)
            pad_top = min(96.0 * dpi, app_rect.h * 0.26)
            pad_bot = min(64.0 * dpi, app_rect.h * 0.24)
            cx_app = app_rect.x + app_rect.w * 0.5
            cy_app = app_rect.y + app_rect.h * 0.52
            near_x = _clamp(x_cur, app_rect.x + pad_x, app_rect.right - pad_x)
            near_y = _clamp(y_cur, app_rect.y + pad_top, app_rect.bottom - pad_bot)
            tx = near_x * 0.72 + cx_app * 0.28
            ty = near_y * 0.72 + cy_app * 0.28
            inside_safe = (
                (app_rect.x + pad_x <= x_cur <= app_rect.right - pad_x)
                and (app_rect.y + pad_top <= y_cur <= app_rect.bottom - pad_bot)
            )
        else:
            tx, ty = state.tx, state.ty

        dist_r = math.hypot(tx - x_cur, ty - y_cur)
        if inside_safe or dist_r < 12.0 * dpi:
            return replace(
                state,
                x=x_cur,
                y=y_cur,
                tx=x_cur,
                ty=y_cur,
                vx=state.vx,
                vy=state.vy,
                phase="in_app",
                bonk_timer=0.0,
                is_escaping=False,
                perching=False,
                hover_timer=0.0,
            )

        ux, uy = (tx - x_cur) / dist_r, (ty - y_cur) / dist_r
        desired_spd = min(680.0 * dpi, max(165.0 * dpi, dist_r * 3.2))
        des_vx = ux * desired_spd
        des_vy = uy * desired_spd
        smooth = 1.0 - math.exp(-8.5 * dt)
        nvx = state.vx + (des_vx - state.vx) * smooth
        nvy = state.vy + (des_vy - state.vy) * smooth
        nx = _clamp(x_cur + nvx * dt, s_min_x, s_max_x)
        ny = _clamp(y_cur + nvy * dt, s_min_y, s_max_y)
        new_yaw = 1 if (tx - x_cur) > 8.0 * dpi else (-1 if (tx - x_cur) < -8.0 * dpi else state.yaw)
        return replace(
            state,
            x=nx,
            y=ny,
            tx=tx,
            ty=ty,
            vx=nvx,
            vy=nvy,
            yaw=new_yaw,
            is_escaping=False,
            perching=False,
            hover_timer=0.0,
        )

    # 0.6. Pha bay mượt từ trong app đi ra ngoài màn hình
    if state.phase == "exiting":
        x_cur = _clamp(state.x, s_min_x, s_max_x)
        y_cur = _clamp(state.y, s_min_y, s_max_y)
        tx = _clamp(state.tx, s_min_x, s_max_x)
        ty = _clamp(state.ty, s_min_y, s_max_y)
        dist_e = math.hypot(tx - x_cur, ty - y_cur)

        cleared_app = False
        if state.mode != "region" and app_rect is not None:
            _, out_d, _, _ = eval_app_edge_relation(
                x_cur, y_cur, (app_rect.x, app_rect.y, app_rect.w, app_rect.h)
            )
            cleared_app = out_d >= 125.0 * dpi

        if dist_e < 26.0 * dpi or cleared_app:
            spd_now = math.hypot(state.vx, state.vy)
            if spd_now > 20.0 * dpi:
                raw_tx = x_cur + (state.vx / spd_now) * 180.0 * dpi
                raw_ty = y_cur + (state.vy / spd_now) * 140.0 * dpi
            else:
                raw_tx, raw_ty = tx, ty
            nx_t, ny_t = _clamp_to_monitors(raw_tx, raw_ty, w_half, active_monitors, bounds)
            return replace(
                state,
                x=x_cur,
                y=y_cur,
                tx=nx_t,
                ty=ny_t,
                phase="outside",
                fsm_timer=random.uniform(2.5, 4.2),
                hover_timer=0.0,
                is_escaping=False,
                perching=False,
            )

        ux, uy = (tx - x_cur) / dist_e, (ty - y_cur) / dist_e
        desired_spd = min(300.0 * dpi, max(135.0 * dpi, dist_e * 1.9))
        des_vx = ux * desired_spd
        des_vy = uy * desired_spd
        smooth = 1.0 - math.exp(-5.4 * dt)
        nvx = state.vx + (des_vx - state.vx) * smooth
        nvy = state.vy + (des_vy - state.vy) * smooth
        nx = _clamp(x_cur + nvx * dt, s_min_x, s_max_x)
        ny = _clamp(y_cur + nvy * dt, s_min_y, s_max_y)
        new_yaw = 1 if nvx > 24.0 * dpi else (-1 if nvx < -24.0 * dpi else state.yaw)
        return replace(
            state,
            x=nx,
            y=ny,
            tx=tx,
            ty=ty,
            vx=nvx,
            vy=nvy,
            yaw=new_yaw,
            is_escaping=False,
            perching=False,
            hover_timer=0.0,
        )

    # Kẹp tọa độ hiện tại sát đúng mép thân pet (w_half) thay vì hộp né HUD lớn
    x, y = _clamp_to_monitors(state.x, state.y, w_half, active_monitors, bounds)
    if active_monitors:
        min_x, max_x, min_y, max_y = _monitor_travel_limits(x, y, w_half, active_monitors)
    else:
        min_x = bounds.x + w_half
        max_x = max(min_x, bounds.right - w_half)
        min_y = bounds.y + w_half
        max_y = max(min_y, bounds.bottom - w_half)

    box = _pet_box(x, y, pet_size)
    hit_avoid = _overlaps_any(box, avoid_rects)

    # 1. Ưu tiên tuyệt đối: thoát nhanh khỏi vùng né HUD / Head ROI
    if hit_avoid is not None:
        dx, dy = _nearest_escape_delta(box, hit_avoid, bounds, pet_size)
        escape_speed = 920.0 * dpi
        nx, ny = _clamp_to_monitors(
            x + dx * escape_speed * dt,
            y + dy * escape_speed * dt,
            w_half,
            active_monitors,
            bounds,
        )
        new_yaw = 1 if dx > 0.05 else (-1 if dx < -0.05 else state.yaw)
        return replace(
            state,
            x=nx,
            y=ny,
            tx=nx,
            ty=ny,
            vx=dx * escape_speed,
            vy=dy * escape_speed,
            yaw=new_yaw,
            is_escaping=True,
            perching=False,
            hover_timer=0.0,
        )

    # 2. Quán tính Quăng & Bật nảy (xuyên ranh giới giữa các màn hình, bật nảy & choáng ở 4 mép ngoài)
    speed_now = math.hypot(state.vx, state.vy)
    if speed_now > 170.0 * dpi or (state.mode == "idle" and speed_now > 24.0 * dpi):
        drag = math.exp(-1.45 * dt)
        nvx = state.vx * drag
        nvy = state.vy * drag
        nx = x + nvx * dt
        ny = y + nvy * dt
        bounced = False
        hit_side = ""
        impact_spd = 0.0

        if nx < min_x:
            impact_spd = max(impact_spd, abs(nvx))
            hit_side = "left"
            nx = min_x
            nvx = abs(nvx) * 0.68
            bounced = True
        elif nx > max_x:
            impact_spd = max(impact_spd, abs(nvx))
            hit_side = "right"
            nx = max_x
            nvx = -abs(nvx) * 0.68
            bounced = True

        if ny < min_y:
            if not hit_side or abs(nvy) > impact_spd:
                hit_side = "top"
            impact_spd = max(impact_spd, abs(nvy))
            ny = min_y
            nvy = abs(nvy) * 0.68
            bounced = True
        elif ny > max_y:
            if not hit_side or abs(nvy) > impact_spd:
                hit_side = "bottom"
            impact_spd = max(impact_spd, abs(nvy))
            ny = max_y
            nvy = -abs(nvy) * 0.68
            bounced = True

        w_type = ""
        w_timer = 0.0
        w_stage = 0
        if bounced and impact_spd >= 210.0 * dpi:
            w_type = next_wall_stun_style()
            w_timer = WALL_STUN_DURS[w_type]
            if w_type == "wall_splat":
                nvx, nvy = 0.0, 0.0
            elif w_type == "wall_bump":
                nvx = (nvx * 1.15) if abs(nvx) > 90.0 * dpi else ((220.0 * dpi) if hit_side == "left" else ((-220.0 * dpi) if hit_side == "right" else nvx))
                nvy = nvy * 1.05 - (85.0 * dpi if hit_side in ("left", "right") else 0.0)
            elif w_type == "wall_pinball":
                nvx *= 1.28
                nvy *= 1.28
                w_stage = 1

        new_yaw = 1 if nvx > 18.0 * dpi else (-1 if nvx < -18.0 * dpi else state.yaw)
        return replace(
            state,
            x=nx,
            y=ny,
            tx=nx,
            ty=ny,
            vx=nvx,
            vy=nvy,
            yaw=new_yaw,
            is_escaping=False,
            perching=False,
            hover_timer=0.6 if (bounced and not w_type) else 0.0,
            bounce_seq=state.bounce_seq + (1 if bounced else 0),
            wall_stun_timer=w_timer,
            wall_stun_type=w_type,
            wall_hit_side=hit_side if w_type else "",
            wall_bounce_stage=w_stage,
        )

    # 3. Chế độ Đứng yên (idle)
    if state.mode == "idle":
        damp = math.exp(-8.0 * dt)
        return replace(
            state,
            x=x,
            y=y,
            vx=state.vx * damp,
            vy=state.vy * damp,
            is_escaping=False,
            perching=False,
        )

    # 4. Chế độ Đuổi theo chuột (phanh êm đứng chờ khi chuột tiến lại gần để dễ vuốt / chuột phải)
    if state.mode == "follow" and not bot_active and not avoid_rects and cursor_pos is not None:
        cx, cy = float(cursor_pos[0]), float(cursor_pos[1])
        standoff = max(68.0 * dpi, w_half * 1.45)
        dx_c = x - cx
        dy_c = y - cy
        d_c = math.hypot(dx_c, dy_c)

        if d_c <= standoff + 16.0 * dpi:
            damp = math.exp(-9.0 * dt)
            nvx = state.vx * damp
            nvy = state.vy * damp
            nx, ny = _clamp_to_monitors(x + nvx * dt, y + nvy * dt, w_half, active_monitors, bounds)
            look_yaw = 1 if (cx - nx) > 10.0 * dpi else (-1 if (cx - nx) < -10.0 * dpi else state.yaw)
            return replace(
                state,
                x=nx,
                y=ny,
                tx=nx,
                ty=ny,
                vx=nvx,
                vy=nvy,
                yaw=look_yaw,
                is_escaping=False,
                perching=False,
                hover_timer=0.0,
            )

        raw_tx = cx + (dx_c / d_c) * standoff
        raw_ty = cy + (dy_c / d_c) * standoff
        target_x, target_y = _clamp_to_monitors(raw_tx, raw_ty, w_half, active_monitors, bounds)

        dist_t = math.hypot(target_x - x, target_y - y)
        desired_spd = min(340.0 * dpi, dist_t * 2.4)
        des_vx = ((target_x - x) / dist_t * desired_spd) if dist_t > 4.0 * dpi else 0.0
        des_vy = ((target_y - y) / dist_t * desired_spd) if dist_t > 4.0 * dpi else 0.0
        smooth = 1.0 - math.exp(-6.2 * dt)
        nvx = state.vx + (des_vx - state.vx) * smooth
        nvy = state.vy + (des_vy - state.vy) * smooth
        nx, ny = _clamp_to_monitors(x + nvx * dt, y + nvy * dt, w_half, active_monitors, bounds)
        look_yaw = 1 if (cx - nx) > 10.0 * dpi else (-1 if (cx - nx) < -10.0 * dpi else state.yaw)
        return replace(
            state,
            x=nx,
            y=ny,
            tx=target_x,
            ty=target_y,
            vx=nvx,
            vy=nvy,
            yaw=look_yaw,
            is_escaping=False,
            perching=False,
            hover_timer=0.0,
        )

    # 5. Đang đậu nghỉ trên mép cửa sổ (hỗ trợ cửa sổ ở bất kỳ màn hình nào)
    if state.perching:
        if bot_active or avoid_rects or state.mode != "free" or perch_rect is None:
            tx, ty = _pick_safe_target(bounds, pet_size, avoid_rects, x, y, active_monitors, dpi)
            return replace(state, x=x, y=y, tx=tx, ty=ty, perching=False, perch_timer=0.0, fsm_timer=3.2)
        rem = state.perch_timer - dt
        perch_y = _clamp(perch_rect.y - w_half * 0.72, min_y, max_y)
        perch_x = _clamp(x, max(min_x, perch_rect.x + w_half), min(max_x, perch_rect.right - w_half))
        if rem <= 0.0 or abs(y - perch_y) > 48.0 * dpi:
            tx, ty = _pick_safe_target(bounds, pet_size, avoid_rects, x, y, active_monitors, dpi)
            return replace(
                state,
                x=x,
                y=y,
                tx=tx,
                ty=ty,
                vx=0.0,
                vy=-28.0 * dpi,
                perching=False,
                perch_timer=0.0,
                fsm_timer=random.uniform(3.2, 5.2),
            )
        smooth_p = 1.0 - math.exp(-8.0 * dt)
        return replace(
            state,
            x=x + (perch_x - x) * smooth_p,
            y=y + (perch_y - y) * smooth_p,
            vx=0.0,
            vy=0.0,
            perching=True,
            perch_timer=rem,
            is_escaping=False,
        )

    # 6. Lơ lửng nghỉ nhẹ giữa 2 chặng bay
    if state.hover_timer > 0.0:
        rem_h = state.hover_timer - dt
        damp = math.exp(-4.5 * dt)
        nvx = state.vx * damp
        nvy = state.vy * damp
        nx, ny = _clamp_to_monitors(x + nvx * dt, y + nvy * dt, w_half, active_monitors, bounds)
        if rem_h <= 0.0:
            if (
                state.mode == "free"
                and not bot_active
                and not avoid_rects
                and perch_rect is not None
                and perch_rect.w >= pet_size + 60.0 * dpi
                and random.random() < 0.22
            ):
                px_t = random.uniform(perch_rect.x + w_half, perch_rect.right - w_half)
                py_t = perch_rect.y - w_half * 0.72
                px_t, py_t = _clamp_to_monitors(px_t, py_t, w_half, active_monitors, bounds)
                return replace(
                    state,
                    x=nx,
                    y=ny,
                    tx=px_t,
                    ty=py_t,
                    vx=nvx,
                    vy=nvy,
                    hover_timer=0.0,
                    fsm_timer=4.5,
                    arc_sign=random.choice((-1.0, 1.0)),
                    perch_timer=random.uniform(7.5, 11.5),
                )
            tx, ty = _pick_safe_target(bounds, pet_size, avoid_rects, nx, ny, active_monitors, dpi)
            return replace(
                state,
                x=nx,
                y=ny,
                tx=tx,
                ty=ty,
                vx=nvx,
                vy=nvy,
                hover_timer=0.0,
                fsm_timer=random.uniform(3.2, 5.4),
                arc_sign=random.choice((-1.0, 1.0)),
                perch_timer=0.0,
            )
        return replace(state, x=nx, y=ny, vx=nvx, vy=nvy, hover_timer=rem_h, is_escaping=False)

    # 7. Bay vòng cung mượt có quán tính xuyên đa màn hình (Spring Steering)
    tx, ty = _clamp_to_monitors(state.tx, state.ty, w_half, active_monitors, bounds)
    fsm_timer = state.fsm_timer - dt
    dist_t = math.hypot(tx - x, ty - y)

    if dist_t < 20.0 * dpi:
        if state.perch_timer > 0.0 and not bot_active and not avoid_rects and perch_rect is not None:
            return replace(
                state,
                x=x,
                y=y,
                vx=0.0,
                vy=0.0,
                perching=True,
                hover_timer=0.0,
                is_escaping=False,
            )
        return replace(
            state,
            x=x,
            y=y,
            vx=state.vx * 0.65,
            vy=state.vy * 0.65,
            hover_timer=random.uniform(1.1, 2.3),
            is_escaping=False,
        )

    if fsm_timer <= 0.0 or _overlaps_any(_pet_box(tx, ty, pet_size), avoid_rects) is not None:
        tx, ty = _pick_safe_target(bounds, pet_size, avoid_rects, x, y, active_monitors, dpi)
        fsm_timer = random.uniform(3.2, 5.4)
        dist_t = math.hypot(tx - x, ty - y)

    if dist_t < 1e-3:
        return replace(state, x=x, y=y, tx=tx, ty=ty, vx=0.0, vy=0.0, fsm_timer=fsm_timer, is_escaping=False)

    ux, uy = (tx - x) / dist_t, (ty - y) / dist_t
    max_cruise = 132.0 * dpi
    desired_spd = min(max_cruise, dist_t * 1.35)
    arc = min(0.30, dist_t / (420.0 * dpi)) * state.arc_sign
    des_vx = (ux - uy * arc) * desired_spd
    des_vy = (uy + ux * arc) * desired_spd

    smooth = 1.0 - math.exp(-4.2 * dt)
    nvx = state.vx + (des_vx - state.vx) * smooth
    nvy = state.vy + (des_vy - state.vy) * smooth

    cand_x, cand_y = _clamp_to_monitors(x + nvx * dt, y + nvy * dt, w_half, active_monitors, bounds)

    # Kiểm tra trước để không bao giờ bước chân vào vùng né của bot
    if _overlaps_any(_pet_box(cand_x, cand_y, pet_size), avoid_rects) is not None:
        tx, ty = _pick_safe_target(bounds, pet_size, avoid_rects, x, y, active_monitors, dpi)
        return replace(
            state,
            x=x,
            y=y,
            tx=tx,
            ty=ty,
            vx=nvx * 0.25,
            vy=nvy * 0.25,
            fsm_timer=1.8,
            arc_sign=-state.arc_sign,
            is_escaping=False,
            perch_timer=0.0,
        )

    new_yaw = 1 if nvx > 14.0 * dpi else (-1 if nvx < -14.0 * dpi else state.yaw)
    return replace(
        state,
        x=cand_x,
        y=cand_y,
        tx=tx,
        ty=ty,
        vx=nvx,
        vy=nvy,
        yaw=new_yaw,
        fsm_timer=fsm_timer,
        is_escaping=False,
    )