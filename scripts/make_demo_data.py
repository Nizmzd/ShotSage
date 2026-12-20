# -*- coding: utf-8 -*-
"""生成用于演示 / 截图 / 本地体验的合成照片集（不涉及任何个人照片）。

生成的图片是程序绘制的抽象风景/城市/花卉等画面（非真实摄影作品），带不同拍摄年月 EXIF
与横/竖/全景比例，用于展示 ShotSage 的图库、时间轴、搜索、质量评估与专题评审界面。

用法：python scripts/make_demo_data.py --out .demo/photos [--count 12]
"""
import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _grad(size, top, bottom):
    w, h = size
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    arr = np.array(top, dtype=np.float32) * (1 - t) + np.array(bottom, dtype=np.float32) * t
    arr = np.broadcast_to(arr, (h, w, 3)).copy()
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _glow(img, cx, cy, r, color, alpha=180):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i in range(10, 0, -1):
        rr = r * i / 10
        a = int(alpha * (1 - i / 11) ** 1.5)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=color + (a,))
    layer = layer.filter(ImageFilter.GaussianBlur(r * 0.12))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def sunset_lake(w=1200, h=800):
    img = _grad((w, h), (255, 150, 90), (120, 70, 140))
    img = _glow(img, w * 0.68, h * 0.42, h * 0.18, (255, 220, 150), 220)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([w * 0.62, h * 0.30, w * 0.74, h * 0.42], fill=(255, 240, 210))
    for i, (b, c) in enumerate([(0.52, (90, 60, 120)), (0.56, (65, 45, 100))]):
        pts = [(0, h * 0.55)]
        for x in range(0, w + 1, 40):
            y = h * b - math.sin(x / w * 4.2 + i) * h * 0.06 - i * h * 0.02
            pts.append((x, y))
        pts += [(w, h * 0.6), (0, h * 0.6)]
        d.polygon(pts, fill=c)
    d.rectangle([0, h * 0.58, w, h], fill=(40, 55, 95, 255))
    for k in range(22):
        y = h * 0.58 + k * h * 0.019
        a = int(110 - k * 4)
        d.line([(w * 0.56 - k * 22, y), (w * 0.56 + k * 22, y)], fill=(255, 190, 120, max(25, a)), width=2)
    return img.filter(ImageFilter.SMOOTH_MORE)


def misty_mountains(w=1200, h=800):
    img = _grad((w, h), (205, 225, 235), (120, 155, 175))
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(4):
        base = h * (0.45 + i * 0.12)
        col = (70 + i * 18, 95 + i * 18, 115 + i * 20)
        pts = [(0, h)]
        for x in range(0, w + 33, 30):
            y = base - abs(math.sin(x / w * (3 + i * 1.4) + i * 2.1)) * h * (0.2 - i * 0.025) - math.sin(x / 90 + i) * 18
            pts.append((x, y))
        pts += [(w, h)]
        d.polygon(pts, fill=col + (255,))
        d.rectangle([0, base + 20, w, base + 55], fill=(220, 232, 238, 80))
    d.rectangle([0, h * 0.72, w, h], fill=(90, 120, 135, 200))
    for bx in (w * 0.3, w * 0.36, w * 0.62):
        d.arc([bx, h * 0.2, bx + 30, h * 0.24], 200, 340, fill=(50, 60, 70), width=3)
    return img.filter(ImageFilter.GaussianBlur(0.5))


def city_night(w=900, h=1200):
    img = _grad((w, h), (10, 18, 48), (35, 45, 95))
    img = _glow(img, w * 0.75, h * 0.16, h * 0.11, (200, 220, 255), 150)
    d = ImageDraw.Draw(img, "RGBA")
    random = np.random.default_rng(3)
    x = 0
    while x < w:
        bw = int(random.integers(60, 130))
        bh = int(random.integers(h * 0.28, h * 0.62))
        top = h * 0.72 - bh
        shade = int(random.integers(18, 42))
        d.rectangle([x, top, x + bw - 6, h * 0.75], fill=(shade, shade + 12, shade + 40, 255))
        for wy in range(int(top) + 14, int(h * 0.72), 22):
            for wx in range(x + 10, x + bw - 16, 16):
                if random.random() < 0.55:
                    d.rectangle([wx, wy, wx + 6, wy + 9],
                                fill=(255, int(190 + random.integers(0, 50)), 110, 220))
        x += bw
    d.rectangle([0, h * 0.75, w, h], fill=(12, 16, 34, 255))
    for _ in range(28):
        rx = int(random.integers(10, w - 10))
        ry = int(random.integers(int(h * 0.76), h - 20))
        rw = int(random.integers(8, 46))
        d.line([(rx, ry), (rx + rw, ry)], fill=(255, 180, 90, 70), width=3)
    return img.filter(ImageFilter.GaussianBlur(0.4))


def autumn_forest(w=1200, h=800):
    img = _grad((w, h), (255, 200, 120), (120, 80, 45))
    img = _glow(img, w * 0.25, h * 0.15, h * 0.3, (255, 240, 190), 170)
    d = ImageDraw.Draw(img, "RGBA")
    rnd = np.random.default_rng(5)
    for _ in range(120):
        x, y = rnd.integers(0, w), rnd.integers(0, int(h * 0.75))
        r = int(rnd.integers(14, 46))
        col = [(220, 90, 40), (245, 150, 50), (250, 200, 90), (170, 70, 35)][int(rnd.integers(0, 4))]
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (140,))
    for i in range(12):
        x = 40 + i * (w / 12) + rnd.integers(-15, 15)
        tw = int(rnd.integers(8, 20))
        d.rectangle([x, 0, x + tw, h], fill=(70, 45, 28, 255))
    d.rectangle([0, h * 0.82, w, h], fill=(95, 62, 35, 255))
    d.polygon([(w * 0.35, h * 0.82), (w * 0.5, h * 0.78), (w * 0.65, h * 0.84), (w * 0.42, h * 0.88)], fill=(150, 110, 70, 200))
    return img.filter(ImageFilter.GaussianBlur(0.6))


def pink_flower(w=900, h=1200):
    img = _grad((w, h), (30, 70, 45), (15, 40, 25))
    img = img.filter(ImageFilter.GaussianBlur(14))
    d = ImageDraw.Draw(img, "RGBA")
    rnd = np.random.default_rng(9)
    for _ in range(45):
        x, y = rnd.integers(0, w), rnd.integers(0, h)
        r = int(rnd.integers(20, 70))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(120, 190, 120, 40))
    d.ellipse([w * 0.2, h * 0.34, w * 0.8, h * 0.66], fill=(40, 80, 45, 255))
    cx, cy = w * 0.5, h * 0.5
    for k in range(9):
        ang = k * (2 * math.pi / 9)
        px, py = cx + math.cos(ang) * w * 0.17, cy + math.sin(ang) * w * 0.17
        d.ellipse([px - w * 0.14, py - w * 0.14, px + w * 0.14, py + w * 0.14], fill=(255, 150, 185, 235))
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([cx - w * 0.09, cy - w * 0.09, cx + w * 0.09, cy + w * 0.09], fill=(255, 210, 90, 255))
    for _ in range(30):
        a = rnd.random() * 6.28
        r = rnd.random() * w * 0.07
        sx, sy = cx + math.cos(a) * r, cy + math.sin(a) * r
        d.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], fill=(180, 120, 30, 255))
    return img.filter(ImageFilter.GaussianBlur(0.5))


def ocean_waves(w=1400, h=600):
    img = _grad((w, h), (140, 200, 235), (20, 90, 160))
    img = _glow(img, w * 0.75, h * 0.25, h * 0.25, (255, 245, 210), 170)
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(7):
        base = h * (0.45 + i * 0.075)
        pts = [(0, h)]
        for x in range(0, w + 20, 20):
            y = base + math.sin(x / 130 + i * 1.3) * 22 + math.sin(x / 45 + i) * 6
            pts.append((x, y))
        pts += [(w, h)]
        c = (35 + i * 12, 105 + i * 10, 170 + i * 6)
        d.polygon(pts, fill=c + (255,))
        for x in range(0, w, 60):
            y = base + math.sin(x / 130 + i * 1.3) * 22
            d.line([(x, y), (x + 30, y + 2)], fill=(245, 250, 255, 150), width=3)
    return img.filter(ImageFilter.GaussianBlur(0.6))


def desert_dunes(w=1400, h=600):
    img = _grad((w, h), (255, 205, 130), (235, 140, 80))
    img = _glow(img, w * 0.22, h * 0.3, h * 0.2, (255, 240, 190), 200)
    d = ImageDraw.Draw(img, "RGBA")
    cols = [(225, 150, 75), (200, 120, 55), (165, 95, 45), (125, 70, 35)]
    for i, c in enumerate(cols):
        base = h * (0.5 + i * 0.13)
        pts = [(0, h)]
        for x in range(0, w + 40, 40):
            y = base + math.sin(x / w * (2.2 + i * 0.7) + i * 1.7) * h * 0.09
            pts.append((x, y))
        pts += [(w, h)]
        d.polygon(pts, fill=c + (255,))
    return img.filter(ImageFilter.GaussianBlur(0.5))


def snowy_peak(w=1200, h=800):
    img = _grad((w, h), (160, 210, 245), (225, 240, 250))
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(0, h), (0, h * 0.7), (w * 0.22, h * 0.35), (w * 0.42, h * 0.66), (w * 0.62, h * 0.22), (w * 0.86, h * 0.58), (w, h * 0.42), (w, h)], fill=(105, 135, 175, 255))
    d.polygon([(w * 0.22, h * 0.35), (w * 0.42, h * 0.66), (w * 0.62, h * 0.22), (w * 0.55, h * 0.42), (w * 0.42, h * 0.5), (w * 0.3, h * 0.48)], fill=(240, 248, 255, 235))
    d.polygon([(0, h), (0, h * 0.78), (w * 0.3, h * 0.6), (w * 0.6, h * 0.8), (w, h * 0.66), (w, h)], fill=(70, 100, 140, 255))
    for cx, cy, r in [(w * 0.72, h * 0.2, 55), (w * 0.78, h * 0.22, 42), (w * 0.2, h * 0.18, 38)]:
        d.ellipse([cx - r, cy - r * 0.55, cx + r, cy + r * 0.55], fill=(255, 255, 255, 210))
    return img.filter(ImageFilter.GaussianBlur(0.4))


def lavender_rows(w=900, h=1200):
    img = _grad((w, h), (185, 195, 245), (250, 205, 170))
    img = _glow(img, w * 0.5, h * 0.28, w * 0.4, (255, 235, 200), 170)
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(18):
        t = i / 17
        x0 = w * 0.5 + (t - 0.5) * w * 0.25
        x1 = w * 0.5 + (t - 0.5) * w * 2.1
        y0 = h * 0.48
        pts = [(x0 - 22 * (1 - t * 0.6), y0), (x0 + 22 * (1 - t * 0.6), y0), (x1 + 70, h), (x1 - 70, h)]
        d.polygon(pts, fill=(120, 80, 170, 235))
        for k in range(12):
            yy = y0 + (h - y0) * (k / 12)
            tt = k / 12
            cx = x0 + (x1 - x0) * tt
            ww = 28 + 90 * tt
            d.line([(cx - ww, yy), (cx + ww, yy - 4)], fill=(160, 110, 210, 130), width=max(2, int(2 + 7 * tt)))
    return img.filter(ImageFilter.GaussianBlur(0.8))


def street_rain(w=1200, h=800):
    img = _grad((w, h), (12, 16, 34), (30, 28, 52))
    d = ImageDraw.Draw(img, "RGBA")
    rnd = np.random.default_rng(11)
    for side, base_x, sign in (("L", 0, 1), ("R", w, -1)):
        for k in range(5):
            bw = int(rnd.integers(90, 150))
            bh = int(rnd.integers(220, 520))
            x0 = base_x if side == "L" else base_x - bw
            top = int(h * 0.75 - bh - k * 20)
            d.rectangle([x0, top, x0 + bw, h * 0.78], fill=(18 + k * 5, 20 + k * 5, 40 + k * 6, 255))
            for _ in range(int(bw * bh / 5000)):
                nx, ny = x0 + rnd.integers(8, bw - 18), top + rnd.integers(12, max(20, bh - 20))
                col = [(255, 80, 120), (80, 220, 255), (255, 200, 70)][int(rnd.integers(0, 3))]
                d.rectangle([nx, ny, nx + 10, ny + 14], fill=col + (210,))
    d.polygon([(w * 0.32, h * 0.78), (w * 0.68, h * 0.78), (w * 0.82, h), (w * 0.18, h)], fill=(28, 30, 52, 255))
    for _ in range(16):
        rx = int(rnd.integers(int(w * 0.2), int(w * 0.8)))
        ry = int(rnd.integers(int(h * 0.8), h - 10))
        col = [(255, 90, 130, 70), (80, 200, 255, 70), (255, 200, 90, 70)][int(rnd.integers(0, 3))]
        d.ellipse([rx - 40, ry - 8, rx + 40, ry + 8], fill=col)
    d.rectangle([w * 0.46, h * 0.55, w * 0.54, h * 0.74], fill=(20, 22, 40, 255))
    d.ellipse([w * 0.47, h * 0.5, w * 0.53, h * 0.57], fill=(240, 200, 160, 255))
    return img.filter(ImageFilter.GaussianBlur(0.5))


def golden_wheat(w=1200, h=800):
    img = _grad((w, h), (255, 215, 140), (235, 170, 90))
    img = _glow(img, w * 0.72, h * 0.3, h * 0.24, (255, 245, 210), 200)
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(0, h * 0.62), (w * 0.3, h * 0.5), (w * 0.62, h * 0.58), (w, h * 0.46), (w, h), (0, h)], fill=(190, 140, 60, 255))
    d.rectangle([0, h * 0.6, w, h], fill=(215, 165, 75, 255))
    rnd = np.random.default_rng(13)
    for _ in range(260):
        x = int(rnd.integers(0, w))
        base = int(rnd.integers(int(h * 0.62), h))
        ln = int(rnd.integers(30, 110))
        bend = int(rnd.integers(-16, 16))
        d.line([(x, base), (x + bend, base - ln)], fill=(245, 205, 105, 210), width=3)
        d.ellipse([x + bend - 5, base - ln - 12, x + bend + 5, base - ln + 4], fill=(255, 225, 130, 230))
    return img.filter(ImageFilter.GaussianBlur(0.5))


def starry_lake(w=900, h=1200):
    img = _grad((w, h), (8, 12, 36), (30, 40, 80))
    img = _glow(img, w * 0.4, h * 0.28, w * 0.5, (90, 110, 180), 130)
    d = ImageDraw.Draw(img, "RGBA")
    rnd = np.random.default_rng(17)
    for _ in range(500):
        x, y = int(rnd.integers(0, w)), int(rnd.integers(0, int(h * 0.55)))
        b = int(rnd.integers(120, 255))
        d.point((x, y), fill=(b, b, 255, 255))
    d.polygon([(0, h * 0.58), (w * 0.25, h * 0.42), (w * 0.5, h * 0.56), (w * 0.8, h * 0.36), (w, h * 0.5), (w, h), (0, h)], fill=(16, 22, 46, 255))
    d.rectangle([0, h * 0.62, w, h], fill=(14, 24, 50, 255))
    for k in range(30):
        y = h * 0.64 + k * 9
        d.line([(w * 0.45 - k * 9, y), (w * 0.45 + k * 9, y)], fill=(180, 200, 255, max(10, 90 - k * 3)), width=2)
    return img.filter(ImageFilter.GaussianBlur(0.4))


SCENES = [
    ("sunset_lake", "2026:12:08 17:42:10", sunset_lake),
    ("misty_mountains", "2026:12:09 07:18:30", misty_mountains),
    ("city_night", "2026:12:10 21:05:12", city_night),
    ("autumn_forest", "2026:12:11 15:30:44", autumn_forest),
    ("pink_flower", "2026:12:12 10:12:20", pink_flower),
    ("ocean_waves", "2026:11:22 16:40:05", ocean_waves),
    ("desert_dunes", "2026:11:23 18:02:51", desert_dunes),
    ("snowy_peak", "2026:11:24 09:25:18", snowy_peak),
    ("lavender_rows", "2026:11:25 10:48:33", lavender_rows),
    ("street_rain", "2026:10:15 20:30:27", street_rain),
    ("golden_wheat", "2026:10:16 17:15:09", golden_wheat),
    ("starry_lake", "2026:10:17 22:10:41", starry_lake),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".demo/photos", help="输出目录（演示照片库）")
    ap.add_argument("--count", type=int, default=12)
    args = ap.parse_args()
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    for i, (name, dt, fn) in enumerate(SCENES[:max(1, args.count)], 1):
        img = fn()
        exif = Image.Exif()
        exif[36867] = dt
        exif[36868] = dt
        exif[306] = dt
        exif[271] = "ShotSage Demo"
        exif[272] = "Procedural Sample"
        p = out / f"DEMO_{i:02d}_{name}.jpg"
        img.save(p, format="JPEG", quality=90, exif=exif)
        print("generated", p.name, img.size, dt)
    print("done ->", out.resolve())


if __name__ == "__main__":
    main()
