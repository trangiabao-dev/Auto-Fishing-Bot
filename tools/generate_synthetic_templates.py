"""
Script to generate synthetic environment-shifted exclamation mark templates.
Creates tightly cropped templates for dynamic environmental lighting:
  1. Amber on purple lake (chamthan_ho_tim.png)
  2. Blended over cyan badge (chamthan_blend_cyan.png)
  3. Golden yellow in daylight (chamthan_vang_nang.png)
  4. Lavender dusk / evening (chamthan_hoanghon.png)
  5. Neon bright night / dark water (chamthan_dem.png)
"""
import os
import cv2
import numpy as np

def generate_templates():
    target_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "B2_DangCau", "dau_cham_than")

    # Base reference chamthan_hong (23x49)
    ref_path = os.path.join(target_dir, "chamthan_hong.png")
    ref_img = cv2.imread(ref_path)
    if ref_img is None:
        raise FileNotFoundError(f"Base template not found: {ref_path}")

    h, w = ref_img.shape[:2]
    bg_ref = np.array([32.89583333, 120.91666667, 193.36805556])
    diff = np.linalg.norm(ref_img.astype(float) - bg_ref, axis=2)
    alpha = np.clip(diff / diff.max(), 0.0, 1.0)
    alpha = cv2.GaussianBlur(alpha, (3, 3), 0.5)

    # Tight crop: width 21, height 49 (Aspect Ratio = 2.33)
    crop_w = 21
    x1 = 11 - crop_w // 2
    x2 = x1 + crop_w
    sub_alpha = alpha[:, x1:x2].copy()

    # Enforce zero boundary (zero extraneous background)
    sub_alpha[0, :] = 0.0
    sub_alpha[-1, :] = 0.0
    sub_alpha[:, 0] = 0.0
    sub_alpha[:, -1] = 0.0

    specs = {
        "chamthan_ho_tim.png": {
            "name": "Amber on purple lake",
            "bg": np.array([195.0, 128.0, 160.0]),
            "fg": np.array([75.0, 215.0, 255.0]),
        },
        "chamthan_blend_cyan.png": {
            "name": "Blended over cyan badge",
            "bg": np.array([215.0, 230.0, 85.0]),
            "fg": np.array([120.0, 245.0, 255.0]),
        },
        "chamthan_vang_nang.png": {
            "name": "Golden yellow in daylight",
            "bg": np.array([185.0, 165.0, 110.0]),
            "fg": np.array([45.0, 215.0, 255.0]),
        },
        "chamthan_hoanghon.png": {
            "name": "Lavender dusk / evening",
            "bg": np.array([210.0, 135.0, 175.0]),
            "fg": np.array([155.0, 185.0, 255.0]),
        },
        "chamthan_dem.png": {
            "name": "Neon bright night / dark water",
            "bg": np.array([45.0, 35.0, 30.0]),
            "fg": np.array([85.0, 245.0, 255.0]),
        }
    }

    results = {}
    print("=== GENERATING SYNTHETIC TEMPLATES ===")
    for filename, info in specs.items():
        bg = info["bg"]
        fg = info["fg"]
        th, tw = sub_alpha.shape
        tpl = np.zeros((th, tw, 3), dtype=np.float32)
        for c in range(3):
            tpl[:, :, c] = sub_alpha * fg[c] + (1.0 - sub_alpha) * bg[c]
        tpl = np.clip(np.round(tpl), 0, 255).astype(np.uint8)

        out_path = os.path.join(target_dir, filename)
        cv2.imwrite(out_path, tpl)

        hsv = cv2.cvtColor(tpl, cv2.COLOR_BGR2HSV)
        mean_bgr = [round(float(x), 1) for x in tpl.mean(axis=(0, 1))]
        fg_core_bgr = [round(float(x), 1) for x in tpl[sub_alpha > 0.8].mean(axis=0)]
        bg_rim_bgr = [round(float(x), 1) for x in tpl[sub_alpha == 0].mean(axis=0)]
        ar = round(th / tw, 2)

        results[filename] = {
            "description": info["name"],
            "dimensions": f"{tw}x{th}",
            "aspect_ratio": ar,
            "max_v": int(hsv[:, :, 2].max()),
            "bg_bgr": bg_rim_bgr,
            "fg_core_bgr": fg_core_bgr,
            "mean_bgr": mean_bgr,
        }

        print(f"Template: {filename}")
        print(f"  Description    : {info['name']}")
        print(f"  Dimensions     : {tw}x{th} (AR={ar})")
        print(f"  Luminescence V : max={results[filename]['max_v']}")
        print(f"  Background BGR : {bg_rim_bgr}")
        print(f"  Core BGR       : {fg_core_bgr}")
        print(f"  Mean BGR       : {mean_bgr}")

    return results

if __name__ == "__main__":
    generate_templates()
