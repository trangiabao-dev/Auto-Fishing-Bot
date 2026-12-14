"""
Per-pixel alpha (32-bit PArgb) Desktop Pet renderer using GDI+ (System.Drawing).
Reproduces the exact organic geometry & palettes of the in-app mascots onto a
transparent Win32 Layered Window without spawning a second Edge WebView2 instance.
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

# Palette format: (body_rgb, accent_rgb, glow_rgb)
_THEME_PALETTES: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    "element_pyro": ((255, 122, 2), (255, 227, 59), (255, 38, 8)),
    "element_hydro": ((82, 204, 255), (195, 244, 255), (56, 152, 255)),
    "element_electro": ((186, 128, 255), (255, 232, 138), (144, 92, 255)),
    "element_dendro": ((118, 224, 138), (222, 255, 178), (64, 188, 112)),
    "element_anemo": ((98, 234, 206), (220, 255, 246), (62, 198, 182)),
    "element_geo": ((248, 194, 86), (255, 240, 178), (218, 146, 52)),
    "element_cryo": ((156, 226, 255), (242, 252, 255), (112, 194, 248)),
    "firefly": ((255, 194, 108), (255, 244, 186), (255, 148, 86)),
    "obsidian": ((148, 168, 255), (224, 232, 255), (104, 128, 245)),
    "sakura": ((255, 156, 198), (255, 234, 244), (244, 114, 172)),
}

_MASCOT_DEFAULT_THEME: Dict[str, str] = {
    "hoa_tinh_linh": "element_pyro",
    "loi_may_sam_set": "element_electro",
    "cu_giai": "element_hydro",
    "thien_binh": "element_anemo",
    "dragon": "firefly",
    "cat": "sakura",
    "fox": "element_pyro",
    "spirit": "element_hydro",
    "owl": "obsidian",
    "deer": "element_dendro",
}

_THEME_DEFAULT_MASCOT: Dict[str, str] = {
    "element_pyro": "hoa_tinh_linh",
    "element_electro": "loi_may_sam_set",
    "element_hydro": "cu_giai",
    "element_anemo": "thien_binh",
}

# Exact 72-point flame silhouette from ui/pet/nguyen_to/hoa_tinh_linh.js
_BASE_FLAME_PTS: Tuple[Tuple[float, float], ...] = (
    (-3.04, -25.84), (-4.13, -24.68), (-3.69, -22.83), (-3.29, -20.85), (-3.45, -18.86),
    (-4.25, -17.03), (-5.28, -15.29), (-6.48, -13.62), (-7.77, -11.99), (-9.01, -10.34),
    (-9.9, -7.8),    (-10.6, -5.6),   (-11.5, -5.7),   (-12.1, -8.3),   (-12.7, -10.5),
    (-14.0, -8.6),   (-14.88, -6.93), (-15.7, -5.1),   (-16.44, -3.24), (-16.83, -1.24),
    (-17.24, 0.76),  (-17.33, 2.87),  (-17.03, 4.9),   (-16.59, 6.89),  (-16.03, 8.81),
    (-15.14, 10.56), (-14.11, 12.3),  (-12.81, 13.92), (-11.41, 15.43), (-9.78, 16.67),
    (-8.11, 17.74),  (-6.33, 18.53),  (-4.41, 19.11),  (-2.46, 19.63),  (-0.39, 19.86),
    (1.72, 19.75),   (3.75, 19.43),   (5.7, 18.94),    (7.38, 18.01),   (9.2, 17.2),
    (10.82, 16.04),  (12.29, 14.65),  (13.68, 13.16),  (14.78, 11.46),  (15.8, 9.71),
    (16.46, 7.82),   (16.92, 5.84),   (17.23, 3.8),    (17.25, 1.65),   (17.08, -0.44),
    (16.79, -2.49),  (16.26, -4.44),  (15.67, -6.37),  (14.77, -8.14),  (13.55, -9.3),
    (12.74, -7.9),   (12.27, -5.97),  (11.08, -4.65),  (9.35, -4.67),   (8.45, -6.2),
    (8.51, -8.18),   (9.0, -10.14),   (9.28, -12.16),  (8.91, -14.14),  (8.45, -16.11),
    (7.8, -17.97),   (6.92, -19.7),   (5.7, -21.34),   (4.11, -22.68),  (2.5, -24.0),
    (0.78, -24.96),  (-1.1, -25.63),
)


def resolve_effective_mascot_id(mascot_id: str, theme: str) -> str:
    if mascot_id and mascot_id != "auto":
        return mascot_id
    return _THEME_DEFAULT_MASCOT.get(theme, "hoa_tinh_linh")


def resolve_pet_palette(
    mascot_id: str,
    theme: str,
    mascot_tint: bool = False,
) -> Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]:
    """Resolves (body_rgb, accent_rgb, glow_rgb) matching the active mascot & theme."""
    if mascot_tint or mascot_id == "auto":
        key = theme if theme in _THEME_PALETTES else "firefly"
        return _THEME_PALETTES[key]
    origin_theme = _MASCOT_DEFAULT_THEME.get(mascot_id, theme)
    key = origin_theme if origin_theme in _THEME_PALETTES else "firefly"
    return _THEME_PALETTES[key]


def _draw_flame_spirit(
    g,
    Drawing,
    Drawing2D,
    sz: int,
    scale: float,
    t_sec: float,
    yaw: int,
    happy: float,
    is_escaping: bool,
    is_idle_sleepy: bool,
    blink: bool,
    body_rgb: Tuple[int, int, int],
    accent_rgb: Tuple[int, int, int],
    glow_rgb: Tuple[int, int, int],
) -> None:
    """Renders Hỏa Tinh Linh (or tinted elemental flame spirit) matching hoa_tinh_linh.js."""
    bob = math.sin(t_sec * (9.5 if is_escaping else 3.0)) * 3.8 * scale
    cx = sz * 0.5
    cy = sz * 0.54 + bob

    g.TranslateTransform(float(cx), float(cy))
    if yaw < 0:
        g.ScaleTransform(-1.0, 1.0)
    if is_escaping:
        g.RotateTransform(-12.0)

    s = scale * 1.55
    speed = 7.2 if is_escaping else (5.6 if happy > 0 else 4.2)
    amp = 0.24 if is_escaping else 0.16

    def _build_pts(sx: float, sy: float, y_off: float, phase: float) -> List:
        out = []
        for bx, by in _BASE_FLAME_PTS:
            h = max(0.0, min(1.0, (19.86 - by) / 45.7))
            h2 = h * h
            sway = (
                math.sin(t_sec * speed - h * 4.1 + phase) * amp * 16.0
                + math.sin(t_sec * speed * 1.78 - h * 6.8 + phase + 0.7) * amp * 4.5
            ) * h2
            lift = -math.cos(t_sec * speed - h * 3.4 + phase) * amp * 4.8 * h2
            out.append(Drawing.PointF(float((bx * sx + sway) * s), float((by * sy + y_off + lift) * s)))
        return out

    disposables = []
    try:
        # Outer flame gradient matching hoa_tinh_linh.js (red tip top -> yellow-amber bottom)
        outer_pts = _build_pts(1.0, 1.0, 0.0, 0.0)
        outer_path = Drawing2D.GraphicsPath()
        outer_path.AddClosedCurve(outer_pts, 0.45)
        grad_outer = Drawing2D.LinearGradientBrush(
            Drawing.PointF(0.0, float(-28.0 * s)),
            Drawing.PointF(0.0, float(22.0 * s)),
            Drawing.Color.FromArgb(255, glow_rgb[0], glow_rgb[1], glow_rgb[2]),
            Drawing.Color.FromArgb(255, accent_rgb[0], accent_rgb[1], accent_rgb[2]),
        )
        disposables.extend([outer_path, grad_outer])
        g.FillPath(grad_outer, outer_path)

        mid_pts = _build_pts(0.84, 0.84, 2.2, 0.35)
        mid_path = Drawing2D.GraphicsPath()
        mid_path.AddClosedCurve(mid_pts, 0.45)
        mid_brush = Drawing.SolidBrush(Drawing.Color.FromArgb(230, body_rgb[0], body_rgb[1], body_rgb[2]))
        disposables.extend([mid_path, mid_brush])
        g.FillPath(mid_brush, mid_path)

        core_pts = _build_pts(0.56, 0.56, 5.2, 0.7)
        core_path = Drawing2D.GraphicsPath()
        core_path.AddClosedCurve(core_pts, 0.45)
        core_brush = Drawing.SolidBrush(Drawing.Color.FromArgb(245, 255, 252, 178))
        disposables.extend([core_path, core_brush])
        g.FillPath(core_brush, core_path)

        eye_col = Drawing.Color.FromArgb(250, 59, 28, 18)
        eye_brush = Drawing.SolidBrush(eye_col)
        white_brush = Drawing.SolidBrush(Drawing.Color.FromArgb(255, 255, 255, 255))
        cheek_brush = Drawing.SolidBrush(Drawing.Color.FromArgb(160, 255, 118, 128))
        mouth_pen = Drawing.Pen(eye_col, float(1.4 * s))
        disposables.extend([eye_brush, white_brush, cheek_brush, mouth_pen])

        g.FillEllipse(cheek_brush, float(-11.5 * s), float(5.5 * s), float(6.0 * s), float(3.4 * s))
        g.FillEllipse(cheek_brush, float(5.5 * s), float(5.5 * s), float(6.0 * s), float(3.4 * s))

        if is_escaping:
            g.FillEllipse(white_brush, float(-9.5 * s), float(0.0 * s), float(6.2 * s), float(6.8 * s))
            g.FillEllipse(white_brush, float(3.3 * s), float(0.0 * s), float(6.2 * s), float(6.8 * s))
            g.FillEllipse(eye_brush, float(-8.0 * s), float(1.5 * s), float(3.2 * s), float(3.6 * s))
            g.FillEllipse(eye_brush, float(4.8 * s), float(1.5 * s), float(3.2 * s), float(3.6 * s))
        elif blink or is_idle_sleepy:
            eye_pen = Drawing.Pen(eye_col, float(1.7 * s))
            disposables.append(eye_pen)
            g.DrawArc(eye_pen, float(-9.0 * s), float(2.0 * s), float(5.5 * s), float(3.8 * s), 10, 160)
            g.DrawArc(eye_pen, float(3.5 * s), float(2.0 * s), float(5.5 * s), float(3.8 * s), 10, 160)
        elif happy > 0:
            eye_pen = Drawing.Pen(eye_col, float(1.8 * s))
            disposables.append(eye_pen)
            g.DrawArc(eye_pen, float(-9.0 * s), float(1.0 * s), float(5.5 * s), float(4.4 * s), 190, 160)
            g.DrawArc(eye_pen, float(3.5 * s), float(1.0 * s), float(5.5 * s), float(4.4 * s), 190, 160)
        else:
            g.FillEllipse(eye_brush, float(-8.6 * s), float(0.4 * s), float(5.0 * s), float(6.0 * s))
            g.FillEllipse(eye_brush, float(3.6 * s), float(0.4 * s), float(5.0 * s), float(6.0 * s))
            g.FillEllipse(white_brush, float(-7.4 * s), float(1.4 * s), float(1.9 * s), float(2.2 * s))
            g.FillEllipse(white_brush, float(4.8 * s), float(1.4 * s), float(1.9 * s), float(2.2 * s))

        g.DrawArc(mouth_pen, float(-2.8 * s), float(6.0 * s), float(5.6 * s), float(3.4 * s), 15, 150)

        g.ResetTransform()
        spark_brush = Drawing.SolidBrush(Drawing.Color.FromArgb(240, 255, 245, 184))
        disposables.append(spark_brush)
        if happy > 0:
            heart_font = Drawing.Font("Segoe UI", float(max(10.0, 14.0 * scale)), Drawing.FontStyle.Bold)
            disposables.append(heart_font)
            g.DrawString("♥", heart_font, spark_brush, Drawing.PointF(float(cx + 16 * scale), float(cy - 54 * scale)))
        elif is_idle_sleepy:
            z_font = Drawing.Font("Segoe UI", float(max(9.0, 11.0 * scale)), Drawing.FontStyle.Bold)
            disposables.append(z_font)
            g.DrawString("Zzz", z_font, spark_brush, Drawing.PointF(float(cx + 18 * scale), float(cy - 50 * scale)))
    finally:
        for obj in disposables:
            try:
                obj.Dispose()
            except Exception:
                pass


def render_pet_bitmap(
    size_px: int,
    mascot_id: str,
    theme: str,
    mascot_tint: bool,
    t_sec: float,
    yaw: int = 1,
    happy: float = 0.0,
    is_escaping: bool = False,
    is_idle_sleepy: bool = False,
    blink: bool = False,
):
    """Renders the mascot onto a transparent 32-bit PArgb System.Drawing.Bitmap."""
    import System.Drawing as Drawing
    import System.Drawing.Drawing2D as Drawing2D
    import System.Drawing.Imaging as Imaging

    sz = max(80, int(size_px))
    bmp = Drawing.Bitmap(sz, sz, Imaging.PixelFormat.Format32bppPArgb)
    g = Drawing.Graphics.FromImage(bmp)
    try:
        g.SmoothingMode = Drawing2D.SmoothingMode.AntiAlias
        g.Clear(Drawing.Color.Transparent)

        eff_id = resolve_effective_mascot_id(mascot_id, theme)
        body_rgb, accent_rgb, glow_rgb = resolve_pet_palette(eff_id, theme, mascot_tint)
        scale = sz / 160.0

        if "hoa" in eff_id:
            _draw_flame_spirit(
                g,
                Drawing,
                Drawing2D,
                sz,
                scale,
                t_sec,
                yaw,
                happy,
                is_escaping,
                is_idle_sleepy,
                blink,
                body_rgb,
                accent_rgb,
                glow_rgb,
            )
            return bmp

        # Other mascots fallback (no opaque disc aura; all GDI+ objects disposed cleanly)
        bob = math.sin(t_sec * (9.5 if is_escaping else 2.8)) * 4.5 * scale
        cx = sz * 0.5
        cy = sz * 0.54 + bob

        g.TranslateTransform(float(cx), float(cy))
        tilt_deg = (-14.0 * yaw) if is_escaping else (math.sin(t_sec * 10.0) * 6.0 if happy > 0 else math.sin(t_sec * 1.8) * 2.5)
        g.RotateTransform(float(tilt_deg))
        if yaw < 0:
            g.ScaleTransform(-1.0, 1.0)

        s = scale * 1.05
        body_col = Drawing.Color.FromArgb(250, body_rgb[0], body_rgb[1], body_rgb[2])
        accent_col = Drawing.Color.FromArgb(255, accent_rgb[0], accent_rgb[1], accent_rgb[2])
        dark_col = Drawing.Color.FromArgb(245, 30, 34, 48)
        white_col = Drawing.Color.FromArgb(255, 255, 255, 255)
        cheek_col = Drawing.Color.FromArgb(165, 255, 118, 152)

        body_brush = Drawing.SolidBrush(body_col)
        accent_brush = Drawing.SolidBrush(accent_col)
        dark_brush = Drawing.SolidBrush(dark_col)
        white_brush = Drawing.SolidBrush(white_col)
        cheek_brush = Drawing.SolidBrush(cheek_col)
        outline_pen = Drawing.Pen(Drawing.Color.FromArgb(180, 255, 255, 255), float(2.0 * s))

        if "loi_may" in eff_id:
            # Fluffy storm cloud puffs + lightning crest
            for ox, oy, rx, ry in ((-18, 4, 24, 20), (18, 4, 24, 20), (0, -8, 30, 24)):
                g.FillEllipse(body_brush, float((ox - rx / 2) * s), float((oy - ry / 2) * s), float(rx * s), float(ry * s))
            g.FillEllipse(body_brush, float(-28 * s), float(-18 * s), float(56 * s), float(40 * s))
        else:
            flap = math.sin(t_sec * (14.0 if is_escaping else 6.0)) * 7.0 * s
            g.FillPolygon(accent_brush, [
                Drawing.PointF(float(-22 * s), float(-4 * s)),
                Drawing.PointF(float(-44 * s), float(-18 * s + flap)),
                Drawing.PointF(float(-34 * s), float(10 * s + flap * 0.4)),
            ])
            g.FillPolygon(accent_brush, [
                Drawing.PointF(float(22 * s), float(-4 * s)),
                Drawing.PointF(float(44 * s), float(-18 * s + flap)),
                Drawing.PointF(float(34 * s), float(10 * s + flap * 0.4)),
            ])
            g.FillEllipse(body_brush, float(-29 * s), float(-25 * s), float(58 * s), float(50 * s))
            g.DrawEllipse(outline_pen, float(-29 * s), float(-25 * s), float(58 * s), float(50 * s))
            g.FillEllipse(accent_brush, float(-17 * s), float(2 * s), float(34 * s), float(20 * s))

        g.FillEllipse(cheek_brush, float(-22 * s), float(0 * s), float(10 * s), float(6 * s))
        g.FillEllipse(cheek_brush, float(12 * s), float(0 * s), float(10 * s), float(6 * s))

        if is_escaping:
            g.FillEllipse(white_brush, float(-16 * s), float(-11 * s), float(11 * s), float(12 * s))
            g.FillEllipse(white_brush, float(5 * s), float(-11 * s), float(11 * s), float(12 * s))
            g.FillEllipse(dark_brush, float(-13 * s), float(-8 * s), float(5 * s), float(6 * s))
            g.FillEllipse(dark_brush, float(8 * s), float(-8 * s), float(5 * s), float(6 * s))
        elif blink or is_idle_sleepy:
            eye_pen = Drawing.Pen(dark_col, float(2.5 * s))
            g.DrawArc(eye_pen, float(-16 * s), float(-8 * s), float(10 * s), float(7 * s), 10, 160)
            g.DrawArc(eye_pen, float(6 * s), float(-8 * s), float(10 * s), float(7 * s), 10, 160)
        elif happy > 0:
            eye_pen = Drawing.Pen(dark_col, float(2.6 * s))
            g.DrawArc(eye_pen, float(-16 * s), float(-10 * s), float(10 * s), float(8 * s), 190, 160)
            g.DrawArc(eye_pen, float(6 * s), float(-10 * s), float(10 * s), float(8 * s), 190, 160)
        else:
            g.FillEllipse(dark_brush, float(-15 * s), float(-11 * s), float(9 * s), float(11 * s))
            g.FillEllipse(dark_brush, float(6 * s), float(-11 * s), float(9 * s), float(11 * s))
            g.FillEllipse(white_brush, float(-13 * s), float(-9.5 * s), float(3.5 * s), float(4.0 * s))
            g.FillEllipse(white_brush, float(8 * s), float(-9.5 * s), float(3.5 * s), float(4.0 * s))

        mouth_pen = Drawing.Pen(dark_col, float(2.0 * s))
        g.DrawArc(mouth_pen, float(-5 * s), float(-1 * s), float(10 * s), float(6 * s), 15, 150)

        g.ResetTransform()
        if happy > 0:
            heart_font = Drawing.Font("Segoe UI", float(max(10.0, 14.0 * scale)), Drawing.FontStyle.Bold)
            g.DrawString("♥", heart_font, accent_brush, Drawing.PointF(float(cx + 16 * scale), float(cy - 54 * scale)))
        elif is_idle_sleepy:
            z_font = Drawing.Font("Segoe UI", float(max(9.0, 11.0 * scale)), Drawing.FontStyle.Bold)
            g.DrawString("Zzz", z_font, accent_brush, Drawing.PointF(float(cx + 18 * scale), float(cy - 50 * scale)))
    finally:
        g.Dispose()
    return bmp
