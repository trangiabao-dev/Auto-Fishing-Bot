import cv2
import os

img = cv2.imread(r'C:\Users\ACER\.gemini\antigravity\brain\cd2269f4-dda1-4b08-ad20-527ae7c0a4b9\.user_uploaded\media_1794404645570_c2fe9132.png')
gray_img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'B2_DangCau', 'dau_cham_than')

scale = 1.48
results = []
for f in sorted(os.listdir(d)):
    if not f.endswith('.png'):
        continue
    p = os.path.join(d, f)
    tpl = cv2.imread(p)
    tpl_g = cv2.imread(p, 0)
    w = int(round(tpl.shape[1] * scale))
    h = int(round(tpl.shape[0] * scale))
    if w >= img.shape[1] or h >= img.shape[0]:
        continue
    t_scaled = cv2.resize(tpl, (w, h))
    tg_scaled = cv2.resize(tpl_g, (w, h))
    
    score_g = float(cv2.minMaxLoc(cv2.matchTemplate(gray_img, tg_scaled, cv2.TM_CCOEFF_NORMED))[1])
    score_bgr = float(cv2.minMaxLoc(cv2.matchTemplate(img, t_scaled, cv2.TM_CCOEFF_NORMED))[1])
    results.append((f, score_g, score_bgr))

results.sort(key=lambda x: x[1], reverse=True)
print("Top 10 matches on user photo (coral red on morning pink lake):")
for f, g, bgr in results[:10]:
    print(f"  {f:25s} | Gray: {g:.3f} | BGR: {bgr:.3f}")
