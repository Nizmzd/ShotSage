# -*- coding: utf-8 -*-
"""生成「ShotSage」应用图标（纯离线 Pillow + numpy，超采样抗锯齿）。

输出：
  app/web/icon-1024.png / icon-512.png / icon-256.png / icon-192.png / icon-128.png
  app/web/favicon.png（64）/ app/web/icon.ico（多尺寸，窗口与 EXE 图标）
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "web"
S = 2048  # 超采样画布


def _lerp(c1, c2, t):
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c1, c2))


def _rounded_mask(size: int, radius: int) -> Image.Image:
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return m


def _radial_glow(size: int, cx: float, cy: float, radius: float, color, alpha: int) -> Image.Image:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / radius
    a = np.clip(1.0 - dist, 0.0, 1.0) ** 2 * alpha
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = color[0]
    rgba[..., 1] = color[1]
    rgba[..., 2] = color[2]
    rgba[..., 3] = a.astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def _ring_gradient(size: int, cx: float, cy: float, r_out: float, r_in: float,
                   stops: list[tuple[float, tuple[int, int, int, int]]]) -> Image.Image:
    """圆环 + 沿对角线方向的线性渐变（按 (x+y) 位置插值色标）。"""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    mask = (dist <= r_out) & (dist >= r_in)
    t = np.clip(((xx - cx) + (yy - cy)) / (2.0 * r_out) + 0.5, 0.0, 1.0)
    rgba = np.zeros((size, size, 4), dtype=np.float32)
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        seg = (t >= t0) & (t <= t1 if i == len(stops) - 2 else t < t1)
        if not np.any(seg):
            continue
        u = np.clip((t - t0) / max(1e-6, t1 - t0), 0.0, 1.0)
        for ch in range(4):
            rgba[..., ch] = np.where(seg, c0[ch] + (c1[ch] - c0[ch]) * u, rgba[..., ch])
    # 边缘抗锯齿：用距离做柔化
    aa = np.clip((r_out - dist) / 2.2, 0.0, 1.0) * np.clip((dist - r_in) / 2.2, 0.0, 1.0)
    rgba[..., 3] *= aa
    rgba[~mask & (aa <= 0.001)] = 0
    return Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), "RGBA")


def _disc_gradient(size: int, cx: float, cy: float, r: float, c_center, c_edge, alpha: int = 255) -> Image.Image:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    t = np.clip(dist / r, 0.0, 1.0) ** 1.6
    rgba = np.zeros((size, size, 4), dtype=np.float32)
    for ch in range(3):
        rgba[..., ch] = c_center[ch] + (c_edge[ch] - c_center[ch]) * t
    rgba[..., 3] = np.clip((r - dist) / 2.5, 0.0, 1.0) * alpha
    return Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), "RGBA")


def _star_points(cx: float, cy: float, r_outer: float, r_inner: float, n: int = 4,
                 rotation: float = 0.0) -> list[tuple[float, float]]:
    pts = []
    for i in range(n * 2):
        ang = rotation + i * np.pi / n
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + np.cos(ang) * r, cy + np.sin(ang) * r))
    return pts


def build(size: int = S) -> Image.Image:
    cx = cy = size / 2.0
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # 1) 圆角方形背景：深靛蓝 → 紫罗兰对角渐变
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    arr = np.zeros((size, size, 4), dtype=np.float32)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    t = np.clip((xx + yy) / (2.0 * size), 0.0, 1.0)
    c0, c1, c2 = (28, 22, 92), (66, 42, 170), (124, 58, 214)
    for ch in range(3):
        arr[..., ch] = np.where(t < 0.55,
                                c0[ch] + (c1[ch] - c0[ch]) * (t / 0.55),
                                c1[ch] + (c2[ch] - c1[ch]) * ((t - 0.55) / 0.45))
    arr[..., 3] = 255
    bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")

    # 光晕：左上冷青色 + 右下暖金色，呼应「光」
    bg = Image.alpha_composite(bg, _radial_glow(size, size * 0.20, size * 0.16, size * 0.62, (103, 232, 249), 120))
    bg = Image.alpha_composite(bg, _radial_glow(size, size * 0.86, size * 0.88, size * 0.60, (255, 176, 102), 130))
    bg = Image.alpha_composite(bg, _radial_glow(size, size * 0.50, size * 0.50, size * 0.55, (139, 92, 246), 90))

    mask = _rounded_mask(size, int(size * 0.225))
    canvas = Image.composite(bg, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask)

    # 2) 镜头玻璃（深色渐变圆）
    lens_r = size * 0.300
    glass = _disc_gradient(size, cx, cy, lens_r, (22, 26, 78), (10, 12, 40), alpha=235)
    canvas = Image.alpha_composite(canvas, glass)

    # 内部柔光（镜头反光）
    canvas = Image.alpha_composite(canvas, _radial_glow(size, cx - size * 0.075, cy - size * 0.085,
                                                        size * 0.24, (165, 243, 252), 110))
    canvas = Image.alpha_composite(canvas, _radial_glow(size, cx + size * 0.08, cy + size * 0.09,
                                                        size * 0.20, (253, 186, 116), 85))

    # 3) 渐变镜头外环（冰蓝 → 淡紫 → 暖金）
    ring = _ring_gradient(size, cx, cy, size * 0.352, size * 0.300, [
        (0.00, (224, 247, 255, 255)),
        (0.32, (125, 211, 252, 255)),
        (0.60, (196, 181, 253, 255)),
        (0.82, (253, 224, 171, 255)),
        (1.00, (255, 196, 120, 255)),
    ])
    canvas = Image.alpha_composite(canvas, ring)

    # 4) 镜头高光弧（左上白色反光）
    arc = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(arc)
    r_arc = size * 0.252
    d.arc((cx - r_arc, cy - r_arc, cx + r_arc, cy + r_arc), start=196, end=268,
          fill=(255, 255, 255, 170), width=max(4, int(size * 0.018)))
    arc = arc.filter(ImageFilter.GaussianBlur(radius=size * 0.002))
    canvas = Image.alpha_composite(canvas, arc)

    # 5) 中心「光」星芒（暖金四角星）
    star = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ds = ImageDraw.Draw(star)
    scx, scy = cx + size * 0.012, cy - size * 0.010
    # 星芒主体（大四角 + 斜向小四角，圆润感由叠加实现）
    ds.polygon(_star_points(scx, scy, size * 0.150, size * 0.036, 4, rotation=-np.pi / 2),
               fill=(255, 248, 220, 255))
    ds.polygon(_star_points(scx, scy, size * 0.095, size * 0.034, 4, rotation=-np.pi / 4),
               fill=(255, 214, 130, 235))
    star = star.filter(ImageFilter.GaussianBlur(radius=size * 0.0015))
    canvas = Image.alpha_composite(canvas, star)
    # 中心亮点
    canvas = Image.alpha_composite(canvas, _radial_glow(size, scx, scy, size * 0.070, (255, 255, 255), 235))

    # 6) 右上角大星芒点缀
    spx, spy = cx + size * 0.235, cy - size * 0.250
    sp = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dsp = ImageDraw.Draw(sp)
    dsp.polygon(_star_points(spx, spy, size * 0.085, size * 0.018, 4, rotation=-np.pi / 2),
                fill=(255, 250, 235, 250))
    dsp.polygon(_star_points(spx, spy, size * 0.046, size * 0.014, 4, rotation=0),
                fill=(255, 226, 160, 220))
    sp = sp.filter(ImageFilter.GaussianBlur(radius=size * 0.001))
    canvas = Image.alpha_composite(canvas, sp)
    canvas = Image.alpha_composite(canvas, _radial_glow(size, spx, spy, size * 0.032, (255, 255, 255), 200))

    # 7) 细边高光
    edge = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    de = ImageDraw.Draw(edge)
    de.rounded_rectangle((size * 0.012, size * 0.012, size * 0.988, size * 0.988),
                         radius=int(size * 0.215), outline=(255, 255, 255, 42),
                         width=max(2, int(size * 0.006)))
    canvas = Image.alpha_composite(canvas, edge)
    return canvas


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    master = build(S)
    for name, px in [("icon-1024.png", 1024), ("icon-512.png", 512), ("icon-256.png", 256),
                     ("icon-192.png", 192), ("icon-128.png", 128), ("favicon.png", 64)]:
        im = master.resize((px, px), Image.LANCZOS)
        im.save(OUT / name)
    ico_sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]
    master.resize((256, 256), Image.LANCZOS).save(OUT / "icon.ico", format="ICO", sizes=ico_sizes)
    print("icon generated ->", OUT)


if __name__ == "__main__":
    main()
