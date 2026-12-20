# -*- coding: utf-8 -*-
"""图片解码统一层：普通位图 + 相机 RAW（Sony/Nikon/Canon/Fujifilm 等，rawpy/libraw）。"""
import io
import threading
from pathlib import Path

from PIL import Image, ImageOps

from . import config

_RAW_IMPORT_ERR = None


def is_raw(path) -> bool:
    return Path(path).suffix.lower() in config.RAW_EXTS


def _import_rawpy():
    global _RAW_IMPORT_ERR
    try:
        import rawpy  # noqa: F401
        return rawpy
    except Exception as e:  # 打包缺库等情况给出明确报错
        _RAW_IMPORT_ERR = e
        return None


def decode_raw_to_image(path, max_side: int | None = None, prefer_embedded: bool = False) -> Image.Image:
    """解析相机 RAW 为 RGB PIL Image。

    prefer_embedded=True 时优先用 RAW 内嵌 JPEG 预览（毫秒级，适合缩略图）；
    否则用 libraw 完整解码（更准，适合识别/查看原图）。
    """
    rawpy = _import_rawpy()
    if rawpy is None:
        raise RuntimeError(f"缺少 RAW 解码组件 rawpy: {_RAW_IMPORT_ERR}")
    p = str(path)
    with rawpy.imread(p) as raw:
        if prefer_embedded:
            try:
                th = raw.extract_thumb()
                if th.format == rawpy.ThumbFormat.JPEG:
                    # 相机内嵌预览保留传感器方向 + EXIF Orientation，必须按方向旋转后再用
                    im = ImageOps.exif_transpose(Image.open(io.BytesIO(th.data))).convert("RGB")
                    if max_side and max(im.size) > max_side:
                        im.thumbnail((max_side, max_side), Image.LANCZOS)
                    return im
                if th.format == rawpy.ThumbFormat.BITMAP:
                    im = Image.fromarray(th.data).convert("RGB")
                    if max_side and max(im.size) > max_side:
                        im.thumbnail((max_side, max_side), Image.LANCZOS)
                    return im
            except Exception:
                pass
        half = bool(max_side and max_side <= 1200)
        rgb = raw.postprocess(use_camera_wb=True, half_size=half, no_auto_bright=False)
        im = Image.fromarray(rgb).convert("RGB")
    if max_side and max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.LANCZOS)
    return im


def open_image_rgb(path, max_side: int | None = None, prefer_embedded: bool = False) -> Image.Image:
    """打开任意支持格式（位图/RAW）为 RGB 图，可选按长边缩小。"""
    p = Path(path)
    if is_raw(p):
        return decode_raw_to_image(p, max_side=max_side, prefer_embedded=prefer_embedded)
    with Image.open(p) as im:
        if im.format == "JPEG" and max_side:
            im.draft("RGB", (max_side * 2, max_side * 2))
        im = ImageOps.exif_transpose(im).convert("RGB")
        if max_side and max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.LANCZOS)
        return im.copy()


def get_taken_timestamp(path, fallback_mtime: float) -> tuple[float, str]:
    """读取照片拍摄时间（EXIF DateTimeOriginal / DateTime），失败回退文件修改时间。

    返回 (epoch 秒, 来源 "exif" | "mtime")。用于图库按拍摄时间/年月浏览。
    """
    import time as _time
    p = Path(path)
    raw_dt = ""
    try:
        if is_raw(p):
            try:
                import exifread
                with open(p, "rb") as f:
                    tags = exifread.process_file(f, details=False)
                raw_dt = str(tags.get("EXIF DateTimeOriginal") or tags.get("Image DateTime") or "").strip()
            except Exception:
                raw_dt = ""
        else:
            try:
                with Image.open(p) as im:
                    ex = im.getexif()
                    for tag in (36867, 36868, 306):  # DateTimeOriginal / DateTimeDigitized / DateTime
                        v = ex.get(tag)
                        if v:
                            raw_dt = str(v).strip()
                            break
            except Exception:
                raw_dt = ""
        if raw_dt and raw_dt not in ("0000:00:00 00:00:00", "0000-00-00 00:00:00"):
            txt = raw_dt.replace(":", "-", 2)
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S"):
                try:
                    st = _time.strptime(txt, fmt)
                    ts = _time.mktime(st)
                    if 631152000 <= ts <= _time.time() + 86400 * 2:  # 1990 年之后且不在未来
                        return float(ts), "exif"
                except Exception:
                    continue
    except Exception:
        pass
    return float(fallback_mtime or 0), "mtime"


def need_orientation_fix(path) -> bool:
    """位图是否带有需要旋转的 EXIF Orientation（1=正常；带方向信息需先转正再展示）。"""
    p = Path(path)
    if is_raw(p):
        return False
    try:
        with Image.open(p) as im:
            ori = im.getexif().get(274, 1)
            return int(ori or 1) != 1
    except Exception:
        return False


def inspect_dimensions(path) -> tuple[int, int]:
    """读取宽高（RAW 不完整解码，尽量走内嵌预览尺寸；失败回退完整解码尺寸）。"""
    p = Path(path)
    if is_raw(p):
        rawpy = _import_rawpy()
        if rawpy is None:
            raise RuntimeError(f"缺少 RAW 解码组件 rawpy: {_RAW_IMPORT_ERR}")
        with rawpy.imread(str(p)) as raw:
            # raw.sizes.width/height 是传感器方向尺寸，展示尺寸按 flip 旋转
            w, h = raw.sizes.width, raw.sizes.height
            if getattr(raw.sizes, "flip", 0) in (5, 6, 7, 8):
                w, h = h, w
            return int(w), int(h)
    with Image.open(p) as im:
        im = ImageOps.exif_transpose(im)
        return int(im.width), int(im.height)


def make_preview_jpeg(path, out_path: Path, max_side: int = config.PREVIEW_MAX_SIDE, quality: int = 88,
                      prefer_embedded: bool = False) -> Path:
    """生成/复用 JPEG 预览缓存（RAW 转 JPEG、普通图直接可用时由调用方决定）。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im = open_image_rgb(path, max_side=max_side, prefer_embedded=prefer_embedded)
    tmp = out_path.with_name(out_path.stem + f"_{threading.get_ident()}.tmp")
    try:
        im.save(tmp, format="JPEG", quality=quality, optimize=True)
        tmp.replace(out_path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
    return out_path
