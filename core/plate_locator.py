"""
Name-plate locator v2: blob-based, scale ESTIMATED from geometry, hue-based colour mask.

Why it replaces core/head_locator.NameLocator (measured on the real telemetry, 35 STAGE_2 waits):
  * locate() cost depends on the BOUNDING BOX of every green pixel on screen, not on the plate: on the
    recorded sessions it was 30-60 ms with one player in view and 430-760 ms (up to 1.6 s) with other
    players' names on screen, because the box then spans several players and the old code runs
    16 scales x N templates of matchTemplate over all of it.
  * Its scale list stops at 1.25x; a zoomed-in camera makes the plate ~2.0x and locate() returns None.
  * Its colour mask (G>170, R<120, B<120) keeps only 6-52 % of the text pixels in storm / rain / fog /
    aurora frames (the neon text gets darker), so the correlation collapses.

What this module does instead
  1. HUE mask (H 50-78, S>=140, V>=110): 3-10x more text pixels in weather, foliage (teal, H~84) stays out.
  2. Connected components after a horizontal dilation: ONE blob per name. Work is proportional to the
     blobs, never to the distance between two players.
  3. The blob WIDTH gives the scale directly (scale = blob_width / template_text_width). We verify at
     three scales around that estimate instead of searching 16: covers 0.3x-3x at the same cost.
  4. PlateTracker searches only a window around the last position while tracking (camera rotation moves the
     plate, but not by more than a few hundred pixels between two scans) and falls back to a rate-limited
     global search when the plate is lost. It also refuses to jump to a distant candidate whose score
     is not clearly better (anti-hijack by construction, not by threshold).

Pure OpenCV/NumPy, no Win32, no engine dependency: unit-testable on any machine.
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from core.geometry import Rect

HSV_LO = (48, 120, 105)
HSV_HI = (83, 255, 255)
# Sắc thái chữ cặp đôi (Cyan / Sky-blue)
HSV_CYAN_LO = (84, 100, 125)
HSV_CYAN_HI = (106, 255, 255)
# Sắc thái nền viên thuốc cặp đôi (Tím / Hồng) giúp tách chữ Cyan khỏi nền nước biển xanh
HSV_PILL_PURPLE_LO = (122, 75, 85)
HSV_PILL_PURPLE_HI = (175, 255, 255)
_PILL_DILATE_KERNEL = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 9))

# Fractions of the frame: (x0, y0, x1, y1). The chat log prints the player's own nickname in the same
# neon green as the plate; it must never be matched as a plate.
CHAT_ZONE = (0.0, 0.50, 0.30, 1.0)
# Android / LDPlayer places the active chat bar bottom-center where it can mimic a 1.5x green name plate.
MOBILE_CHAT_ZONE = (0.18, 0.75, 0.76, 1.0)

# Canonical green-text height (px) at 1.0x zoom (measured on columbinaa.png & sleepy.png)
_CANONICAL_TEXT_H = 14.0
AUTO_PLAYER_TOKEN = "AUTO"


@dataclass(frozen=True)
class PlateHit:
    plate: Rect    # estimated whole-plate box (screen coordinates), same meaning as HeadLocation.plate
    text: Rect     # tight box of the green text (screen coordinates)
    score: float   # 0..1 shape correlation against the template
    name: str      # template file name
    scale: float   # plate size relative to the template image

    def head_roi(self, above: int = 180, below: int = 10, pad_x: int = 50) -> Tuple[int, int, int, int]:
        """Drop-in for HeadLocation.head_roi(); the geometry of the '!' search band is a SEPARATE question."""
        x, y, w, _ = self.plate.to_tuple()
        return (x - pad_x, y - above, w + 2 * pad_x, above + below)


@dataclass(frozen=True)
class _Template:
    name: str
    mask: np.ndarray            # tight crop of the text mask, uint8 0/255
    text_xy: Tuple[int, int]    # where that crop sits inside the template image
    image_wh: Tuple[int, int]
    mask_type: str = "green"    # "green" | "couple"
    norm_factor: float = 1.0    # >1.0 when template itself was captured at zoomed-in scale (text_h > 22)


def hue_mask(bgr: np.ndarray) -> np.ndarray:
    """uint8 0/255 mask of 'neon green' pixels (name-plate text), suppressing isolated 1-2px ocean/foliage speckles."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    raw = cv2.inRange(hsv, HSV_LO, HSV_HI)
    nb = cv2.boxFilter(raw, -1, (3, 3), normalize=True, borderType=cv2.BORDER_REPLICATE)
    _, dense = cv2.threshold(nb, 70, 255, cv2.THRESH_BINARY)
    return cv2.bitwise_and(raw, dense)


def couple_plate_mask(bgr: np.ndarray) -> np.ndarray:
    """uint8 0/255 mask of couple name-plate text (cyan text only, invariant to decorative badges)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, HSV_CYAN_LO, HSV_CYAN_HI)


def couple_pill_mask(bgr: np.ndarray) -> np.ndarray:
    """uint8 0/255 mask of cyan couple text strictly inside/adjacent to a purple/pink pill background."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    cyan = cv2.inRange(hsv, HSV_CYAN_LO, HSV_CYAN_HI)
    if not np.any(cyan):
        return cyan
    purple = cv2.inRange(hsv, HSV_PILL_PURPLE_LO, HSV_PILL_PURPLE_HI)
    if not np.any(purple):
        return np.zeros_like(cyan)
    pill_zone = cv2.dilate(purple, _PILL_DILATE_KERNEL)
    return cv2.bitwise_and(cyan, pill_zone)


def _is_tilted_non_text(sub_mask: np.ndarray) -> bool:
    """Rejects diagonal 3D world props (e.g. tilted green swords/wings) while keeping horizontal UI text."""
    th, tw = sub_mask.shape[:2]
    if tw < 18 or th < 8:
        return False
    third = max(3, tw // 3)
    yl = np.where(sub_mask[:, :third] > 0)[0]
    yr = np.where(sub_mask[:, tw - third:] > 0)[0]
    if len(yl) < 3 or len(yr) < 3:
        return False
    dy = abs(float(yl.mean()) - float(yr.mean()))
    return dy > max(4.5, 0.30 * th) and (dy / float(tw)) > 0.065


def _load_templates(path_or_dir: str) -> List[_Template]:
    if os.path.isdir(path_or_dir):
        paths = [os.path.join(path_or_dir, f) for f in sorted(os.listdir(path_or_dir))
                 if f.lower().endswith((".png", ".jpg", ".jpeg"))]
    elif os.path.isfile(path_or_dir):
        paths = [path_or_dir]
    else:
        raise FileNotFoundError(f"Name template path not found: {path_or_dir}")
    out: List[_Template] = []
    for p in paths:
        img = cv2.imread(p, cv2.IMREAD_COLOR)
        if img is None:
            continue
        # Try neon green mask first
        m = hue_mask(img)
        ys, xs = np.where(m > 0)
        m_type = "green"
        if len(xs) < 25:
            hsv_tpl = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            purp_px = cv2.countNonZero(cv2.inRange(hsv_tpl, HSV_PILL_PURPLE_LO, HSV_PILL_PURPLE_HI))
            pill_ratio = float(purp_px) / float(max(1, img.shape[0] * img.shape[1]))
            if pill_ratio >= 0.12:
                m = couple_pill_mask(img)
                ys, xs = np.where(m > 0)
                m_type = "couple_pill"
            if len(xs) < 25:
                # Try plain couple cyan mask (no purple/pink pill)
                m = couple_plate_mask(img)
                ys, xs = np.where(m > 0)
                m_type = "couple"
        if len(xs) < 25:
            continue  # Not a recognized plate format
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        th = y1 - y0
        norm_factor = (float(th) / _CANONICAL_TEXT_H) if th > 22 else 1.0
        out.append(_Template(os.path.basename(p), m[y0:y1, x0:x1].copy(), (x0, y0),
                             (img.shape[1], img.shape[0]), mask_type=m_type, norm_factor=norm_factor))
    if not out:
        raise ValueError(f"No valid name plate template found in: {path_or_dir}")
    return out


def _auto_plate_mask(bgr: np.ndarray) -> np.ndarray:
    """Combined mask for AUTO mode: neon-green plates plus purple/pink-pill couple plates."""
    green = hue_mask(bgr)
    pill = couple_pill_mask(bgr)
    if not np.any(pill):
        return green
    return cv2.bitwise_or(green, pill)


class PlateLocator:
    def __init__(self, template_path_or_dir: Optional[str], min_score: float = 0.55,
                 scale_probe: Sequence[float] = (0.92, 1.0, 1.08), max_blobs: int = 24,
                 emulator_mode: bool = False):
        self._min_score = min_score
        self._probe = tuple(scale_probe)
        self._max_blobs = max_blobs
        self._emulator_mode = bool(emulator_mode)
        if template_path_or_dir is None or str(template_path_or_dir).strip().upper() in (AUTO_PLAYER_TOKEN, "__AUTO__"):
            self._auto_mode = True
            self._templates = []
            self._frame_mask = _auto_plate_mask
        else:
            self._auto_mode = False
            self._templates = _load_templates(template_path_or_dir)
            # Dynamic frame mask selection:
            types = {t.mask_type for t in self._templates}
            mask_fns = []
            if "green" in types:
                mask_fns.append(hue_mask)
            if "couple_pill" in types:
                mask_fns.append(couple_pill_mask)
            if "couple" in types:
                mask_fns.append(couple_plate_mask)
            if len(mask_fns) == 1:
                self._frame_mask = mask_fns[0]
            else:
                def _combined_mask(bgr: np.ndarray, fns=tuple(mask_fns)) -> np.ndarray:
                    acc = fns[0](bgr)
                    for fn in fns[1:]:
                        acc = cv2.bitwise_or(acc, fn(bgr))
                    return acc
                self._frame_mask = _combined_mask

    def set_emulator_mode(self, enabled: bool) -> None:
        self._emulator_mode = bool(enabled)

    # ------------------------------------------------------------------ public
    def locate(self, frame_bgr: np.ndarray, origin: Tuple[int, int] = (0, 0),
               window: Optional[Rect] = None, exclude_rects: Sequence[Rect] = ()) -> Optional[PlateHit]:
        hits = self.candidates(frame_bgr, origin, window, exclude_rects=exclude_rects)
        return hits[0] if hits else None

    def candidates(self, frame_bgr: np.ndarray, origin: Tuple[int, int] = (0, 0),
                   window: Optional[Rect] = None, exclude_rects: Sequence[Rect] = ()) -> List[PlateHit]:
        """All plausible plates (best first), one per text blob. `window` is in SCREEN coordinates."""
        fh, fw = frame_bgr.shape[:2]
        ox, oy = origin
        wx0, wy0, wx1, wy1 = 0, 0, fw, fh
        if window is not None:
            inter = window.intersect(Rect(ox, oy, fw, fh))
            if inter is None:
                return []
            wx0, wy0 = inter.x - ox, inter.y - oy
            wx1, wy1 = wx0 + inter.w, wy0 + inter.h
        crop = frame_bgr[wy0:wy1, wx0:wx1]
        mask = self._frame_mask(crop)

        # blank the chat log (zone defined on the FULL frame)
        cx0, cy0, cx1, cy1 = CHAT_ZONE
        mask[max(0, int(fh * cy0) - wy0):max(0, int(fh * cy1) - wy0),
             max(0, int(fw * cx0) - wx0):max(0, int(fw * cx1) - wx0)] = 0
        if self._emulator_mode:
            mx0, my0, mx1, my1 = MOBILE_CHAT_ZONE
            mask[max(0, int(fh * my0) - wy0):max(0, int(fh * my1) - wy0),
                 max(0, int(fw * mx0) - wx0):max(0, int(fw * mx1) - wx0)] = 0
        for er in exclude_rects:
            ex0 = max(0, er.x - 8 - ox - wx0)
            ey0 = max(0, er.y - 8 - oy - wy0)
            ex1 = min(mask.shape[1], er.right + 8 - ox - wx0)
            ey1 = min(mask.shape[0], er.bottom + 8 - oy - wy0)
            if ex1 > ex0 and ey1 > ey0:
                mask[ey0:ey1, ex0:ex1] = 0
        if int(np.count_nonzero(mask)) < 20:
            return []

        hits: List[PlateHit] = []
        if self._auto_mode:
            half_w = max(1.0, fw / 2.0)
            frame_cx = ox + fw / 2.0
            for bx, by, bw, bh in self._blobs(mask, fh):
                sub = mask[by:by + bh, bx:bx + bw]
                ys, xs = np.where(sub > 0)
                if len(xs) < 20:
                    continue
                tx0, ty0 = bx + int(xs.min()), by + int(ys.min())
                tw, th = int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1
                if th <= 0 or th > 0.052 * fh or (tw / float(th)) < 1.5:
                    continue
                fill = float(len(xs)) / float(max(1, tw * th))
                if fill > 0.78:
                    continue
                if _is_tilted_non_text(mask[ty0:ty0 + th, tx0:tx0 + tw]):
                    continue
                scale = max(0.35, min(3.0, th / _CANONICAL_TEXT_H))
                pad_l = int(round(0.35 * tw))
                pad_r = int(round(0.18 * tw))
                pad_t = int(round(0.85 * th))
                pad_b = int(round(0.85 * th))
                sx0, sy0 = ox + wx0 + tx0, oy + wy0 + ty0
                plate = Rect(sx0 - pad_l, sy0 - pad_t, tw + pad_l + pad_r, th + pad_t + pad_b)
                cx = sx0 + tw / 2.0
                score = max(0.65, 0.95 - 0.30 * abs(cx - frame_cx) / half_w)
                hits.append(PlateHit(
                    plate=plate,
                    text=Rect(sx0, sy0, tw, th),
                    score=float(score),
                    name="auto_player",
                    scale=float(scale),
                ))
            hits.sort(key=lambda h: h.score, reverse=True)
            return hits

        for bx, by, bw, bh in self._blobs(mask, fh):
            hit = self._best_for_blob(mask, bx, by, bw, bh, (ox + wx0, oy + wy0))
            if hit is not None:
                hits.append(hit)
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits

    # ------------------------------------------------------------------ internals
    def _blobs(self, mask: np.ndarray, frame_h: int) -> List[Tuple[int, int, int, int]]:
        # Merge the letters of one name into one component. Gap between letters grows with zoom, so the
        # kernel scales with the frame, not with a template.
        kw = max(5, int(round(frame_h * 0.012))) | 1
        merged = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 3)))
        n, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
        boxes = []
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if h < 5 or w < 12 or h > 0.12 * frame_h or w < 1.6 * h or w > 18.0 * h:
                continue                      # a name is a wide, short text line (not an ocean wave streak)
            boxes.append((area, x, y, w, h))
        boxes.sort(reverse=True)              # biggest first; cap the work in busy scenes
        return [(x, y, w, h) for _, x, y, w, h in boxes[: self._max_blobs]]

    def _best_for_blob(self, mask: np.ndarray, bx: int, by: int, bw: int, bh: int,
                       crop_origin: Tuple[int, int]) -> Optional[PlateHit]:
        sub = mask[by:by + bh, bx:bx + bw]
        ys, xs = np.where(sub > 0)
        if len(xs) < 15:
            return None
        tx0, ty0 = bx + int(xs.min()), by + int(ys.min())
        tw, th = int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1
        pad = 3
        px0, py0 = max(0, tx0 - pad), max(0, ty0 - pad)
        padded = mask[py0:ty0 + th + pad, px0:tx0 + tw + pad]

        best: Optional[PlateHit] = None
        for tpl in self._templates:
            base = tw / float(tpl.mask.shape[1])
            h_base = th / float(max(1, tpl.mask.shape[0]))
            if base < 0.20 or base > 4.0:
                continue
            if max(base / max(0.01, h_base), h_base / max(0.01, base)) > 1.85:
                continue
            for k in self._probe:
                s = base * k
                rw, rh = max(4, int(round(tpl.mask.shape[1] * s))), max(3, int(round(tpl.mask.shape[0] * s)))
                interp = cv2.INTER_AREA if s < 1.0 else cv2.INTER_LINEAR
                t = cv2.resize(tpl.mask, (rw, rh), interpolation=interp)
                hay = padded
                if hay.shape[0] < rh or hay.shape[1] < rw:   # template slightly larger than the blob: pad
                    hay = cv2.copyMakeBorder(hay, 0, max(0, rh - hay.shape[0]), 0, max(0, rw - hay.shape[1]),
                                             cv2.BORDER_CONSTANT, value=0)
                res = cv2.matchTemplate(hay, t, cv2.TM_CCOEFF_NORMED)
                _, score, _, loc = cv2.minMaxLoc(res)
                if not np.isfinite(score) or score < self._min_score:
                    continue
                if best is not None and score <= best.score:
                    continue
                s_eff = rw / float(tpl.mask.shape[1])
                text_left = crop_origin[0] + px0 + loc[0]
                text_top = crop_origin[1] + py0 + loc[1]
                plate_left = int(round(text_left - tpl.text_xy[0] * s_eff))
                plate_top = int(round(text_top - tpl.text_xy[1] * s_eff))
                best = PlateHit(
                    plate=Rect(plate_left, plate_top, int(round(tpl.image_wh[0] * s_eff)),
                               int(round(tpl.image_wh[1] * s_eff))),
                    text=Rect(crop_origin[0] + tx0, crop_origin[1] + ty0, tw, th),
                    score=float(score), name=tpl.name, scale=float(s_eff * tpl.norm_factor))
        return best


# ---------------------------------------------------------------------------------------------- tracking
@dataclass(frozen=True)
class TrackResult:
    hit: Optional[PlateHit]     # best knowledge of the plate (may be the last known one when stale)
    state: str                  # "TRACKING" | "STALE" | "LOST"
    ambiguous: bool = False     # a second, distant plate scored within `ambiguity_margin` (global search only)
    motion: Tuple[int, int] = (0, 0)  # (dx, dy) movement in pixels since last frame (prevents crash on track_res.motion)


class PlateTracker:
    """
    Keeps the plate position alive while the camera moves.

    TRACKING : search only a window around the last position (cheap; runs every tick if you want).
    STALE    : nothing found in the window for < `lost_after_s`; the last hit is returned unchanged.
    LOST     : nothing for `lost_after_s`; a global search is tried every `global_interval_s`.

    Anti-hijack rule: a candidate far from the last position replaces it only if it beats the nearest
    candidate by `jump_margin`. A stranger with a slightly higher score can no longer steal the lock.

    Cold Start rule: in 3rd person perspective, the main player is centered at X ≈ 960 (on 1080p).
    If multiple green name candidates appear at cold start, prioritize the candidate closest to the
    horizontal center of the screen. Once locked, maintain the anchor across rounds (Sticky Anchor).
    """

    def __init__(self, locator: PlateLocator, *, margin: Tuple[int, int] = (360, 260),
                 lost_after_s: float = 1.0, global_interval_s: float = 0.5,
                 jump_margin: float = 0.12, ambiguity_margin: float = 0.05,
                 center_x: Optional[float] = None, center_corridor: float = 150.0,
                 min_score: float = 0.55,
                 clock: Callable[[], float] = time.perf_counter):
        self._loc = locator
        self._margin = margin
        self._lost_after = lost_after_s
        self._global_every = global_interval_s
        self._jump_margin = jump_margin
        self._amb_margin = ambiguity_margin
        self._center_x = center_x
        self._center_corridor = center_corridor
        self._min_score = min_score
        self._clock = clock
        self._last: Optional[PlateHit] = None
        self._last_seen = -1e9
        self._last_global = -1e9

    def reset(self) -> None:
        self._last = None
        self._last_seen = -1e9

    def update(self, frame_bgr: np.ndarray, origin: Tuple[int, int] = (0, 0),
               exclude_rects: Sequence[Rect] = ()) -> TrackResult:
        now = self._clock()
        fh, fw = frame_bgr.shape[:2]
        target_center_x = self._center_x if self._center_x is not None else (origin[0] + fw / 2.0)
        is_auto_screen = bool(getattr(self._loc, "_auto_mode", False) and fw >= 200)
        corridor_ratio = 0.22 if getattr(self._loc, "_emulator_mode", False) else 0.085
        auto_corridor = max(self._center_corridor, corridor_ratio * fw)

        def _query(win: Optional[Rect], apply_auto_corridor: bool = True) -> List[PlateHit]:
            if exclude_rects:
                found = self._loc.candidates(frame_bgr, origin, win, exclude_rects=exclude_rects)
            else:
                found = self._loc.candidates(frame_bgr, origin, win)
            if is_auto_screen and apply_auto_corridor:
                found = [
                    h for h in found
                    if abs(h.text.center.x - target_center_x) <= auto_corridor
                    and (0.22 * fh <= (h.text.center.y - origin[1]) <= 0.78 * fh)
                ]
            return found

        # 1. WINDOWED TRACKING (Sticky Anchor active: follow camera pan even if player shifts off-center)
        if self._last is not None and now - self._last_seen < self._lost_after:
            window = self._last.text.inflate(*self._margin)
            hits = _query(window, apply_auto_corridor=False)
            chosen = self._choose(hits)
            if chosen is not None:
                motion = (chosen.text.center.x - self._last.text.center.x,
                          chosen.text.center.y - self._last.text.center.y)
                self._last, self._last_seen = chosen, now
                return TrackResult(chosen, "TRACKING", motion=motion)
            return TrackResult(self._last, "STALE", motion=(0, 0))

        # 2. GLOBAL SEARCH (Rate limited)
        if now - self._last_global < self._global_every:
            return TrackResult(self._last, "LOST", motion=(0, 0))
        self._last_global = now
        hits = _query(None)
        if not hits:
            return TrackResult(self._last, "LOST", motion=(0, 0))

        ambiguous = False
        if len(hits) > 1:
            far = [h for h in hits[1:] if _dist(h, hits[0]) > 0.5 * hits[0].plate.w]
            ambiguous = bool(far) and (hits[0].score - far[0].score) < self._amb_margin

        # Candidate selection in global search
        if self._last is not None:
            # Re-lock recovery: follow candidate nearest to our last known position (anti-hijack)
            valid_hits = [h for h in hits if h.score >= self._min_score]
            if not valid_hits:
                return TrackResult(self._last, "LOST", motion=(0, 0))
            chosen = self._choose(valid_hits)
        else:
            # Cold start: prioritize candidate closest to screen center (X ≈ 960 on 1080p)
            is_screen_scale = (fw >= 200 or (self._center_x is not None and self._center_x >= 200))
            if is_screen_scale:
                center_hits = [
                    h for h in hits
                    if abs(h.text.center.x - target_center_x) <= self._center_corridor
                    and h.score >= self._min_score
                ]
                if center_hits:
                    chosen = min(center_hits, key=lambda h: abs(h.text.center.x - target_center_x))
                else:
                    # Fallback when main player is angled or off-center on the boat:
                    # accept valid candidate with score >= min_score and y >= 300 (rejecting sky decoys)
                    valid_fallback = [
                        h for h in hits
                        if h.score >= self._min_score and h.text.center.y >= int(0.25 * fh)
                    ]
                    if valid_fallback:
                        chosen = min(valid_fallback, key=lambda h: abs(h.text.center.x - target_center_x))
                    else:
                        return TrackResult(self._last, "LOST", motion=(0, 0))
            else:
                # Synthetic / unit test scale fallback (where frame is tiny dummy e.g. 10x10)
                corridor_hits = [h for h in hits if abs(h.text.center.x - target_center_x) <= self._center_corridor]
                chosen = min(corridor_hits, key=lambda h: abs(h.text.center.x - target_center_x)) if corridor_hits else hits[0]

        if chosen is None:
            return TrackResult(self._last, "LOST", motion=(0, 0))

        motion = (0, 0)
        if self._last is not None and chosen is not None:
            motion = (chosen.text.center.x - self._last.text.center.x,
                      chosen.text.center.y - self._last.text.center.y)
        self._last, self._last_seen = chosen, now
        return TrackResult(chosen, "TRACKING", ambiguous=ambiguous, motion=motion)

    def _choose(self, hits: List[PlateHit]) -> Optional[PlateHit]:
        if not hits:
            return None
        if self._last is None:
            return hits[0]
        nearest = min(hits, key=lambda h: _dist(h, self._last))
        best = hits[0]
        if best is nearest:
            return best
        # best candidate is elsewhere: only follow it when it is CLEARLY better than the nearest one
        return best if best.score - nearest.score >= self._jump_margin else nearest


def _dist(a: PlateHit, b: PlateHit) -> float:
    ac, bc = a.text.center, b.text.center
    return float(np.hypot(ac.x - bc.x, ac.y - bc.y))


def capture_player_plate(frame_bgr: np.ndarray, save_path: str,
                         exclude_rects: Sequence[Rect] = ()) -> Optional[PlateHit]:
    """
    Captures the green name plate closest to the center of `frame_bgr`,
    normalizes its height to canonical ~14px text height, and writes it to `save_path`.
    """
    if frame_bgr is None or frame_bgr.size == 0:
        return None
    fh, fw = frame_bgr.shape[:2]
    cands = PlateLocator(AUTO_PLAYER_TOKEN, min_score=0.55).candidates(frame_bgr, exclude_rects=exclude_rects)
    if not cands:
        return None
    cx, cy = fw / 2.0, fh * 0.5
    chosen = min(
        cands,
        key=lambda h: math.hypot(h.text.center.x - cx, (h.text.center.y - cy) * 0.5),
    )
    x0 = max(0, chosen.plate.x)
    y0 = max(0, chosen.plate.y)
    x1 = min(fw, chosen.plate.right)
    y1 = min(fh, chosen.plate.bottom)
    if x1 <= x0 or y1 <= y0:
        return None
    crop = frame_bgr[y0:y1, x0:x1].copy()
    th = chosen.text.h
    if th < 12 or th > 16:
        norm_s = _CANONICAL_TEXT_H / float(max(1, th))
        nw = max(8, int(round(crop.shape[1] * norm_s)))
        nh = max(6, int(round(crop.shape[0] * norm_s)))
        crop = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA if norm_s < 1.0 else cv2.INTER_LINEAR)
    parent = os.path.dirname(os.path.abspath(save_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    cv2.imwrite(save_path, crop)
    return chosen
