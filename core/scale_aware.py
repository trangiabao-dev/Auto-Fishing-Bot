"""
Scale-aware '!' search: the head ROI and the '!' templates follow the camera zoom.

Symptom (user's log, morning session): works with the camera close to the character, fails when zoomed out.
Cause: PlateTracker already reports the zoom (`PlateHit.scale`, 0.85 -> 0.90 -> 1.11 within 10 s in the log),
but the '!' stage still uses (a) a head ROI of fixed pixel size (above=180, pad_x=50) and (b) templates
matched at native size (multi_scale=False). A '!' that is 0.5x as big can never reach 0.72 against a 1.0x template.

Fix: derive both from the plate scale. This is "estimate, don't search": one resize per template, cached per
quantised scale (5 % steps), instead of the old 16-scale sweep that cost 400-1600 ms.

Assumption to verify: the '!' templates were cut at the same zoom as the name template (ratio 1.0). If they
were not, pass `reference_scale` (plate scale at which the '!' templates were captured).
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from core.geometry import Rect

_MIN_SCALE, _MAX_SCALE = 0.35, 3.0


def clamp_scale(scale: float) -> float:
    return max(_MIN_SCALE, min(_MAX_SCALE, float(scale)))


def scaled_head_roi(plate: Rect, scale: float, above: int = 180, below: int = 10, pad_x: int = 50) -> Rect:
    """
    Search band for the '!' above the plate, with the pixel offsets multiplied by the zoom.
    `plate` is already in zoomed pixels (PlateHit.plate), so only the three constants are scaled.
    """
    s = clamp_scale(scale)
    a, b, p = int(round(above * s)), int(round(below * s)), int(round(pad_x * s))
    return Rect(plate.x - p, plate.y - a, plate.w + 2 * p, a + b)


@dataclass(frozen=True)
class BankMatch:
    score: float
    x: int            # top-left inside the image that was searched
    y: int
    w: int
    h: int
    name: str
    template: np.ndarray   # the resized template that produced the match (re-usable by StaticVeto)
    inverted: bool = False


class BiteTemplateBank:
    _BGR_FALLBACK_NAMES = (
        "chamthan_do_sanho.png",
        "chamthan_ho_tim.png",
        "chamthan_blend_cyan.png",
        "chamthan_hoanghon.png",
        "chamthan_vang_nang.png",
    )

    def __init__(self, directory: str, reference_scale: float = 1.0, quantum: float = 0.05, min_side: int = 8):
        self._ref = float(reference_scale)
        self._q = float(quantum)
        self._min_side = min_side
        self._base: List[Tuple[str, np.ndarray]] = []
        self._base_map: Dict[str, np.ndarray] = {}
        self._base_bgr: Dict[str, np.ndarray] = {}
        for f in sorted(os.listdir(directory)):
            if not f.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                continue
            path = os.path.join(directory, f)
            img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
            img_bgr = cv2.imread(path, cv2.IMREAD_COLOR)
            if img is not None:
                self._base.append((f, img))
                self._base_map[f] = img
                if img_bgr is not None:
                    self._base_bgr[f] = img_bgr
        if not self._base:
            raise ValueError(f"No '!' templates in {directory}")
        self._cache: Dict[Tuple[str, int], np.ndarray] = {}
        self._cache_bgr: Dict[Tuple[str, int], np.ndarray] = {}

    def __len__(self) -> int:
        return len(self._base)

    def _scaled(self, name: str, img: np.ndarray, scale: float) -> Optional[np.ndarray]:
        key = (name, int(round(scale / self._q)))
        t = self._cache.get(key)
        if t is None:
            s = key[1] * self._q
            w, h = int(round(img.shape[1] * s)), int(round(img.shape[0] * s))
            if w < self._min_side or h < self._min_side:
                return None
            t = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA if s < 1.0 else cv2.INTER_LINEAR)
            self._cache[key] = t
        return t

    def _scaled_bgr(self, name: str, img_bgr: np.ndarray, scale: float) -> Optional[np.ndarray]:
        key = (name, int(round(scale / self._q)))
        t = self._cache_bgr.get(key)
        if t is None:
            s = key[1] * self._q
            w, h = int(round(img_bgr.shape[1] * s)), int(round(img_bgr.shape[0] * s))
            if w < self._min_side or h < self._min_side:
                return None
            t = cv2.resize(img_bgr, (w, h), interpolation=cv2.INTER_AREA if s < 1.0 else cv2.INTER_LINEAR)
            self._cache_bgr[key] = t
        return t

    def color_score(self, patch_bgr: np.ndarray, name: str) -> float:
        """
        Calculates 3-channel BGR correlation between candidate patch and template.
        Returns float in [-1.0, 1.0]. Returns 1.0 if template is missing BGR.
        """
        if patch_bgr is None or patch_bgr.size == 0:
            return 0.0
        h, w = patch_bgr.shape[:2]
        t_orig = self._base_bgr.get(name)
        if t_orig is None:
            return 1.0
        if t_orig.shape[1] != w or t_orig.shape[0] != h:
            t = cv2.resize(t_orig, (w, h), interpolation=cv2.INTER_AREA if (w < t_orig.shape[1]) else cv2.INTER_LINEAR)
        else:
            t = t_orig
        scores = []
        for c in range(3):
            p_c = patch_bgr[:, :, c]
            t_c = t[:, :, c]
            if p_c.std() < 1.0 or t_c.std() < 1.0:
                diff = abs(float(p_c.mean()) - float(t_c.mean()))
                scores.append(max(0.0, 1.0 - diff / 50.0))
            else:
                res = cv2.matchTemplate(p_c, t_c, cv2.TM_CCOEFF_NORMED)
                val = float(res[0, 0])
                if not np.isfinite(val):
                    val = 0.0
                scores.append(val)
        # Trên môi trường nước đổi màu (ví dụ hồ tím, hoàng hôn), kênh màu nền (như Blue)
        # có thể bị đảo cực tương phản (s < -0.5) với nền nước tím, trong khi 2 kênh còn lại
        # tương quan cực mạnh (>= 0.80). Khi đó lấy trung bình các kênh dương mạnh.
        # Ngược lại đối với tóc trắng hoặc bóng râm (không có kênh đảo cực mạnh), tính trung bình cả 3 kênh.
        if any(s < -0.5 for s in scores):
            pos_scores = [s for s in scores if s > 0]
            if len(pos_scores) >= 2 and all(s >= 0.80 for s in pos_scores):
                return float(sum(pos_scores) / len(pos_scores))
        return float(sum(scores) / 3.0)

    def best_match(
        self,
        roi_gray: np.ndarray,
        plate_scale: float,
        roi_bgr: Optional[np.ndarray] = None,
        min_contrast: int = 10,
        center_x: Optional[float] = None,
        max_dx: Optional[float] = None,
        min_y: int = 0,
    ) -> Optional[BankMatch]:
        """Best template at the zoom implied by the plate. Evaluates polarity-invariant grayscale first, with canonical downscale, corridor filtering & targeted BGR fallback."""
        h0, w0 = roi_gray.shape[:2]
        if h0 == 0 or w0 == 0:
            return None

        s = clamp_scale(plate_scale) / self._ref
        crop_y0 = max(0, min(int(min_y), h0 - 1)) if min_y > 0 else 0
        crop_x0, crop_x1 = 0, w0
        has_x_corridor = center_x is not None and max_dx is not None and max_dx > 0
        if has_x_corridor:
            pad_w = int(round(24.0 * s))
            crop_x0 = max(0, int(math.floor(float(center_x) - float(max_dx) - pad_w)))
            crop_x1 = min(w0, int(math.ceil(float(center_x) + float(max_dx) + pad_w)))
            if crop_x1 <= crop_x0:
                return None

        sub_gray = roi_gray[crop_y0:h0, crop_x0:crop_x1]
        sub_bgr = (
            roi_bgr[crop_y0:h0, crop_x0:crop_x1]
            if (roi_bgr is not None and roi_bgr.ndim == 3)
            else None
        )

        if s > 1.15:
            dw = max(1, int(round(sub_gray.shape[1] / s)))
            dh = max(1, int(round(sub_gray.shape[0] / s)))
            work_gray = cv2.resize(sub_gray, (dw, dh), interpolation=cv2.INTER_AREA)
            work_bgr = (
                cv2.resize(sub_bgr, (dw, dh), interpolation=cv2.INTER_AREA)
                if (sub_bgr is not None and sub_bgr.ndim == 3)
                else None
            )
            work_scale = 1.0
            coord_scale = s
        else:
            work_gray = sub_gray
            work_bgr = sub_bgr
            work_scale = s
            coord_scale = 1.0

        def _corridor_x_bounds(res_w: int, tpl_w: int) -> Optional[Tuple[int, int]]:
            if not has_x_corridor:
                return (0, res_w - 1)
            lx_min = max(
                0,
                int(math.ceil(((float(center_x) - float(max_dx) - crop_x0) / coord_scale) - tpl_w / 2.0)),
            )
            lx_max = min(
                res_w - 1,
                int(math.floor(((float(center_x) + float(max_dx) - crop_x0) / coord_scale) - tpl_w / 2.0)),
            )
            if lx_max < lx_min:
                return None
            return (lx_min, lx_max)

        # Tuple: (score, lx, ly, tw, th, name, base_gray_img, inverted)
        best_cand: Optional[Tuple[float, int, int, int, int, str, np.ndarray, bool]] = None

        for name, img in self._base:
            t = self._scaled(name, img, work_scale)
            if t is None or work_gray.shape[0] < t.shape[0] or work_gray.shape[1] < t.shape[1]:
                continue
            th, tw = t.shape[:2]
            res = cv2.matchTemplate(work_gray, t, cv2.TM_CCOEFF_NORMED)
            bounds = _corridor_x_bounds(res.shape[1], tw)
            if bounds is None:
                continue
            lx_min, lx_max = bounds
            res_view = res[:, lx_min : lx_max + 1] if (lx_min > 0 or lx_max < res.shape[1] - 1) else res
            min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(res_view)
            tpl_contrast = int(t.max()) - int(t.min())
            eff_min_c = min(min_contrast, max(2, tpl_contrast - 1))

            # Positive polarity: bright '!' on darker background
            if np.isfinite(max_val) and (best_cand is None or max_val > best_cand[0]):
                lx, ly = int(max_loc[0]) + lx_min, int(max_loc[1])
                patch = work_gray[ly:ly + th, lx:lx + tw]
                if patch.size > 0 and (int(patch.max()) - int(patch.min())) >= eff_min_c:
                    best_cand = (float(max_val), lx, ly, tw, th, name, img, False)

            # Inverted polarity: darker '!' on bright snow/ice background
            inv_score = -float(min_val)
            if np.isfinite(inv_score) and inv_score >= 0.80 and (best_cand is None or inv_score > best_cand[0]):
                ix, iy = int(min_loc[0]) + lx_min, int(min_loc[1])
                ipatch = work_gray[iy:iy + th, ix:ix + tw]
                if ipatch.size > 0:
                    if (
                        int(ipatch.max()) >= 180
                        and (int(ipatch.max()) - int(ipatch.min())) >= max(12, eff_min_c)
                        and int(np.percentile(ipatch, 25)) >= 70
                    ):
                        best_cand = (inv_score, ix, iy, tw, th, name, img, True)

        # Color-Aware BGR fallback (limited to isoluminant templates for speed)
        if work_bgr is not None and work_bgr.ndim == 3 and (best_cand is None or best_cand[0] < 0.78):
            bgr_keys = [k for k in self._BGR_FALLBACK_NAMES if k in self._base_bgr]
            if not bgr_keys:
                bgr_keys = list(self._base_bgr.keys())
            for name in bgr_keys:
                img_bgr = self._base_bgr[name]
                t_bgr = self._scaled_bgr(name, img_bgr, work_scale)
                if t_bgr is None or work_bgr.shape[0] < t_bgr.shape[0] or work_bgr.shape[1] < t_bgr.shape[1]:
                    continue
                th, tw = t_bgr.shape[:2]
                res_bgr = cv2.matchTemplate(work_bgr, t_bgr, cv2.TM_CCOEFF_NORMED)
                bounds = _corridor_x_bounds(res_bgr.shape[1], tw)
                if bounds is None:
                    continue
                lx_min, lx_max = bounds
                res_bgr_view = (
                    res_bgr[:, lx_min : lx_max + 1]
                    if (lx_min > 0 or lx_max < res_bgr.shape[1] - 1)
                    else res_bgr
                )
                _, score_bgr, _, loc_bgr = cv2.minMaxLoc(res_bgr_view)
                if np.isfinite(score_bgr) and (best_cand is None or score_bgr > best_cand[0]):
                    lx, ly = int(loc_bgr[0]) + lx_min, int(loc_bgr[1])
                    patch_bgr = work_bgr[ly:ly + th, lx:lx + tw]
                    if patch_bgr.size > 0 and float(patch_bgr.std()) >= 4.0:
                        base_gray = self._base_map.get(name)
                        if base_gray is None:
                            base_gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
                        best_cand = (float(score_bgr), lx, ly, tw, th, name, base_gray, False)

        if best_cand is None:
            return None

        score, lx, ly, tw, th, name, base_img, is_inv = best_cand
        if coord_scale != 1.0:
            t_full = self._scaled(name, base_img, s)
            if t_full is None:
                fw = max(1, int(round(tw * coord_scale)))
                fh = max(1, int(round(th * coord_scale)))
                t_full = cv2.resize(base_img, (fw, fh), interpolation=cv2.INTER_LINEAR)
            else:
                fh, fw = t_full.shape[:2]
            if fw > sub_gray.shape[1] or fh > sub_gray.shape[0]:
                fw = min(fw, sub_gray.shape[1])
                fh = min(fh, sub_gray.shape[0])
                t_full = cv2.resize(t_full, (fw, fh), interpolation=cv2.INTER_AREA)
            fx_sub = min(max(0, sub_gray.shape[1] - fw), int(round(lx * coord_scale)))
            fy_sub = min(max(0, sub_gray.shape[0] - fh), int(round(ly * coord_scale)))
        else:
            t_full = self._scaled(name, base_img, s)
            if t_full is None:
                t_full = cv2.resize(base_img, (tw, th))
            fx_sub, fy_sub, fw, fh = lx, ly, t_full.shape[1], t_full.shape[0]

        fx = crop_x0 + fx_sub
        fy = crop_y0 + fy_sub
        final_tpl = (255 - t_full).astype(np.uint8) if is_inv else t_full
        return BankMatch(float(score), fx, fy, fw, fh, name, final_tpl, inverted=is_inv)
