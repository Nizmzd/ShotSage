# -*- coding: utf-8 -*-
"""摄影师视角 · 图片质量评估模块。

参考成熟摄影评价体系（技术质量 / 构图美学 / 主体表达 / 景别视角 / 光影色彩），
由视觉模型逐维打分 + 客观指标（清晰度/直方图/RAW 动态范围/EXIF）校正，
按松紧尺度输出 S/A/B/C/D 等级、好片/一般/废片结论与理由，并解析 RAW 隐藏信息判断是否可修。
"""
import io
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image

from . import appdb, config, media, models_client, store

DIM_KEYS = ["focus", "composition", "shot_scale", "subject", "exposure", "color_light", "aesthetic"]
STRICTNESS_VALUES = list(config.QUALITY_THRESHOLDS.keys())


# ---------------- 工具 ----------------

def _clamp(v, lo=0, hi=100):
    try:
        return max(lo, min(hi, float(v)))
    except Exception:
        return lo


def _score(v):
    try:
        return int(round(_clamp(v)))
    except Exception:
        return 0


def _ratio(tag) -> float | None:
    try:
        v = tag.values[0]
        if hasattr(v, "num") and hasattr(v, "den"):
            return float(v.num) / float(v.den or 1)
        return float(v)
    except Exception:
        return None


def read_exif(path) -> dict[str, Any]:
    """读取 JPEG / RAW 的 EXIF 拍摄参数（相机、镜头、快门、光圈、ISO、焦距、曝光补偿）。"""
    out: dict[str, Any] = {}
    try:
        import exifread
        with open(path, "rb") as f:
            tags = exifread.process_file(f, details=False)
    except Exception:
        return out

    def s(key):
        t = tags.get(key)
        return str(t).strip() if t is not None else ""

    make = s("Image Make")
    model = s("Image Model")
    if make and model.lower().startswith(make.lower()):
        camera = model
    else:
        camera = (make + " " + model).strip()
    if camera:
        out["camera"] = camera
    for k, name in [("EXIF LensModel", "lens"), ("Image Software", "software")]:
        v = s(k)
        if v:
            out[name] = v
    t = _ratio(tags.get("EXIF ExposureTime")) if tags.get("EXIF ExposureTime") is not None else None
    if t:
        out["shutter"] = f"1/{int(round(1/t))}s" if 0 < t < 1 else f"{t:g}s"
        out["shutter_seconds"] = round(t, 6)
    fn = _ratio(tags.get("EXIF FNumber")) if tags.get("EXIF FNumber") is not None else None
    if fn:
        out["aperture"] = f"f/{fn:g}"
        out["fnumber"] = round(fn, 2)
    iso = tags.get("EXIF ISOSpeedRatings") or tags.get("EXIF ISOSpeed")
    if iso is not None:
        try:
            out["iso"] = int(iso.values[0])
        except Exception:
            try:
                out["iso"] = int(str(iso))
            except Exception:
                pass
    fl = _ratio(tags.get("EXIF FocalLength")) if tags.get("EXIF FocalLength") is not None else None
    if fl:
        out["focal_length"] = f"{fl:g}mm"
        out["focal_mm"] = round(fl, 1)
    eb = _ratio(tags.get("EXIF ExposureBiasValue")) if tags.get("EXIF ExposureBiasValue") is not None else None
    if eb is not None:
        out["exposure_bias"] = f"{eb:+g} EV" if eb else "0 EV"
        out["exposure_bias_ev"] = round(eb, 1)
    dt = s("EXIF DateTimeOriginal") or s("Image DateTime")
    if dt:
        out["taken_at"] = dt
    # 曝光值 EV100 = log2(N^2 / t)
    if t and fn:
        try:
            out["ev100"] = round(math.log2((fn ** 2) / t), 2)
        except Exception:
            pass
    return out


def objective_metrics(img: Image.Image) -> dict[str, Any]:
    """客观图像质量指标：拉普拉斯清晰度、亮度分布与裁切比例、色彩饱和度。"""
    small = img.convert("RGB")
    if max(small.size) > 1024:
        small.thumbnail((1024, 1024), Image.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    gray = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2])
    # 拉普拉斯方差（衡量清晰度）
    lap = (-4 * gray[1:-1, 1:-1] + gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:])
    lap_var = float(np.var(lap)) if lap.size else 0.0
    # 梯度能量（Tenengrad）
    gx = gray[:, 1:] - gray[:, :-1]
    gy = gray[1:, :] - gray[:-1, :]
    grad_energy = float(np.mean(gx ** 2) + np.mean(gy ** 2))
    luma = gray / 255.0
    mean_luma = float(np.mean(luma))
    dark_ratio = float(np.mean(luma < 0.08))
    bright_ratio = float(np.mean(luma > 0.92))
    mid_ratio = float(np.mean((luma >= 0.15) & (luma <= 0.85)))
    # 饱和度
    mx = arr.max(axis=2) / 255.0
    mn = arr.min(axis=2) / 255.0
    sat = float(np.mean((mx - mn) / (mx + 1e-5)))
    return {
        "sharpness_lapvar": round(lap_var, 1),
        "gradient_energy": round(grad_energy, 2),
        "mean_luma": round(mean_luma, 3),
        "dark_ratio": round(dark_ratio, 4),
        "bright_ratio": round(bright_ratio, 4),
        "mid_ratio": round(mid_ratio, 4),
        "saturation": round(sat, 3),
    }


def raw_metrics(path) -> dict[str, Any]:
    """解析相机 RAW 的隐藏信息：线性原始数据动态范围、高光/暗部余量、黑白场裁切。"""
    if not media.is_raw(path):
        return {"is_raw": False, "available": False}
    try:
        import rawpy
        with rawpy.imread(str(path)) as raw:
            w, h = raw.sizes.width, raw.sizes.height
            white = float(raw.white_level)
            blacks = raw.black_level_per_channel if raw.black_level_per_channel else [0, 0, 0, 0]
            black = float(sum(blacks)) / max(1, len(blacks))
            rng = max(1.0, white - black)
            arr = raw.raw_image_visible
            # 抽样计算分布，避免 3300 万像素全量排序拖慢
            sub = arr[::6, ::6].astype(np.float32)
            norm = np.clip((sub - black) / rng, 0.0, 1.0)
            p = {q: round(float(np.percentile(norm, q)) * 100, 1) for q in (1, 5, 25, 50, 75, 95, 99, 99.9)}
            total = float(norm.size)
            black_clip = float(np.mean(norm <= 0.003))
            near_low = float(np.mean((norm > 0.003) & (norm <= 0.16)))
            near_high = float(np.mean((norm >= 0.84) & (norm < 0.997)))
            white_clip = float(np.mean(norm >= 0.997))
            # 估算可用动态范围档数（基于百分位 1%~99.9% 的范围）
            span = max(1e-6, p[99.9] / 100.0 - p[1] / 100.0)
            stops_span = round(math.log2(max(1.0, span * 200)), 1)
            # 高光可恢复余量（未被完全裁切且落在高光区的像素比例）
            highlight_recoverable_pct = round((near_high + white_clip) * 100, 2)
            shadow_liftable_pct = round(near_low * 100, 2)
            return {
                "is_raw": True,
                "available": True,
                "sensor": {"width": int(w), "height": int(h), "white_level": int(white), "black_level": round(black, 1),
                           "bit_depth_hint": int(round(white)).bit_length()},
                "percentiles": p,
                "shadow_clip_pct": round(black_clip * 100, 2),
                "highlight_clip_pct": round(white_clip * 100, 2),
                "near_white_pct": round(near_high * 100, 2),
                "near_black_pct": round(near_low * 100, 2),
                "highlight_recoverable_pct": highlight_recoverable_pct,
                "shadow_liftable_pct": shadow_liftable_pct,
                "estimated_stops_span": stops_span,
            }
    except Exception as e:
        return {"is_raw": True, "available": False, "error": str(e)[:200]}


def _exposure_verdict(exif: dict, obj: dict, rm: dict) -> tuple[str, str, bool, dict]:
    """综合 EXIF / 直方图 / RAW 动态范围，判断曝光状况与是否可修（可拉回）。"""
    dark = obj.get("dark_ratio", 0.0)
    bright = obj.get("bright_ratio", 0.0)
    mean = obj.get("mean_luma", 0.5)
    is_raw = rm.get("is_raw", False) and rm.get("available", False)
    hclip = rm.get("highlight_clip_pct", 0.0) if is_raw else 0.0
    sclip = rm.get("shadow_clip_pct", 0.0) if is_raw else 0.0
    hrec = rm.get("highlight_recoverable_pct", 0.0) if is_raw else 0.0
    slift = rm.get("shadow_liftable_pct", 0.0) if is_raw else 0.0
    bias = exif.get("exposure_bias_ev", 0.0) or 0.0

    flags = []
    if bias >= 1.0:
        flags.append(f"曝光补偿 {bias:+g}EV（偏亮）")
    elif bias <= -1.0:
        flags.append(f"曝光补偿 {bias:+g}EV（偏暗）")

    if is_raw:
        if hclip > 8.0:
            verdict = "严重过曝：高光大面积溢出，RAW 也难以挽回"
            return verdict, "高光裁切 " + f"{hclip:.1f}%，超出 RAW 可恢复范围", False, {
                "highlight_recoverable": False, "shadow_recoverable": sclip < 10,
            }
        if hclip > 2.0 or bright > 0.12 or mean > 0.80 or bias >= 0.7 or (hclip > 0.8 and bias >= 0.3):
            if hclip > 3.0 and hrec > 25:
                verdict = f"偏亮/局部高光溢出，但 RAW 高光余量可拉回（高光区 {hrec:.1f}% 未完全死白）"
            elif hclip > 0.3:
                verdict = f"偏亮/局部高光溢出：RAW 高光裁切 {hclip:.1f}%，可拉回"
            else:
                verdict = "曝光略偏亮（RAW 动态范围充足，可轻松调回）"
            return verdict, "RAW 原始数据高光裁切 " + f"{hclip:.1f}%、高光可恢复区 {hrec:.1f}%" + ("；" + "，".join(flags) if flags else ""), True, {
                "highlight_recoverable": True, "shadow_recoverable": True,
            }
        if sclip > 15.0 and dark > 0.35:
            verdict = "严重欠曝：暗部大面积死黑"
            return verdict, f"RAW 暗部裁切 {sclip:.1f}%，可提亮余量有限", False, {"highlight_recoverable": True, "shadow_recoverable": False}
        if dark > 0.28 or mean < 0.28 or bias <= -0.7:
            verdict = f"偏暗/欠曝，但 RAW 暗部可提亮拉回（暗部可提亮区 {slift:.1f}%，死黑仅 {sclip:.1f}%）"
            return verdict, f"RAW 死黑 {sclip:.1f}%、暗部可拉回区 {slift:.1f}%" + ("；" + "，".join(flags) if flags else ""), True, {
                "highlight_recoverable": True, "shadow_recoverable": True,
            }
        verdict = "曝光基本正常（RAW 保留完整动态范围，后期空间充足）"
        return verdict, f"RAW 高光裁切仅 {hclip:.1f}%（可拉回余量 {hrec:.1f}%）、暗部死黑 {sclip:.1f}%、估算动态范围约 {rm.get('estimated_stops_span', '-')} 档", True, {
            "highlight_recoverable": hrec > 0.05, "shadow_recoverable": slift > 0.5,
        }
    # 非 RAW（JPEG/PNG 等）：已机身处理，可调空间有限
    if bright > 0.15 or mean > 0.82:
        return "偏亮/高光溢出（非 RAW，高光细节基本不可找回）", f"亮部过曝像素占 {bright*100:.1f}%", False, {"highlight_recoverable": False, "shadow_recoverable": True}
    if dark > 0.40 or mean < 0.16:
        return "偏暗/欠曝（非 RAW，提亮会放大噪点）", f"暗部像素占 {dark*100:.1f}%", False, {"highlight_recoverable": True, "shadow_recoverable": False}
    if bias >= 0.7:
        return "曝光略偏亮（可小幅调整）", "曝光补偿 " + f"{bias:+g}EV", True, {"highlight_recoverable": True, "shadow_recoverable": True}
    if bias <= -0.7:
        return "曝光略偏暗（可小幅调整）", "曝光补偿 " + f"{bias:+g}EV", True, {"highlight_recoverable": True, "shadow_recoverable": True}
    return "曝光基本正常", "亮度分布均衡", True, {"highlight_recoverable": True, "shadow_recoverable": True}


# ---------------- 视觉模型评判 ----------------

def _vl_judge(img: Image.Image, timeout: int = 240) -> dict[str, Any]:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    b64 = __import__("base64").b64encode(buf.getvalue()).decode()
    payload = {
        "model": config.VL_MODEL,
        "messages": [
            {"role": "system", "content": "你是严谨的摄影评委，只输出合法 JSON，不编造。"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": config.QUALITY_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            },
        ],
        "temperature": 0.0,
        "max_tokens": 1400,
        "cache_prompt": False,
    }
    r = requests.post(f"{config.VL_URL}/v1/chat/completions", json=payload, timeout=timeout)
    if r.status_code != 200:
        raise models_client.ModelError(f"质量评估 VL HTTP {r.status_code}: {r.text[:300]}")
    raw = r.json()["choices"][0]["message"]["content"]
    parsed = models_client._extract_json(raw)
    if not isinstance(parsed, dict):
        raise models_client.ModelError(f"质量评估返回非 JSON: {raw[:200]}")
    return parsed


def _norm_dim(d: Any, keys=("score", "detail")) -> dict:
    if not isinstance(d, dict):
        d = {}
    out = dict(d)
    out["score"] = _score(d.get("score", 60))
    return out


def assess_image(path, asset_id: str | None = None, strictness: str | None = None,
                 save: bool = True) -> dict[str, Any]:
    """对一张图片做摄影师视角质量评估（含 RAW 隐藏信息解析），返回结构化结果。"""
    path = Path(path)
    strictness = strictness or appdb.get_setting("quality_strictness", config.QUALITY_DEFAULT_STRICTNESS)
    if strictness not in config.QUALITY_THRESHOLDS:
        strictness = config.QUALITY_DEFAULT_STRICTNESS
    t0 = time.time()
    img = media.open_image_rgb(path, max_side=config.MAX_SIDE, prefer_embedded=True)
    obj = objective_metrics(img)
    rm = raw_metrics(path)
    exif = read_exif(path)
    rawd = _vl_judge(img)

    focus = _norm_dim(rawd.get("focus"))
    composition = _norm_dim(rawd.get("composition"))
    shot_scale = _norm_dim(rawd.get("shot_scale"))
    subject = _norm_dim(rawd.get("subject"))
    exposure = _norm_dim(rawd.get("exposure"))
    color_light = _norm_dim(rawd.get("color_light"))
    aesthetic = _norm_dim(rawd.get("aesthetic"))

    # 字符串字段兜底
    focus.setdefault("status", "不确定")
    composition["straight"] = bool(composition.get("straight", True))
    composition.setdefault("tilt", "端正" if composition["straight"] else "轻微倾斜")
    composition.setdefault("framing", "其他")
    shot_scale.setdefault("type", "中景")
    subject.setdefault("clarity", "一般")
    exposure.setdefault("status", "正常")

    # ---- 曝光/可修判定（结合 RAW 隐藏信息）----
    exp_verdict, exp_reason, repairable, rec_flags = _exposure_verdict(exif, obj, rm)
    # RAW 动态范围优势：RAW 轻微高光/暗部问题可拉回，不重罚曝光分
    adjustments: list[str] = []
    if rm.get("is_raw") and rm.get("available"):
        hclip = rm.get("highlight_clip_pct", 0.0)
        sclip = rm.get("shadow_clip_pct", 0.0)
        if repairable and (hclip > 0.3 or obj.get("dark_ratio", 0) > 0.28):
            exposure["score"] = _score(min(100, exposure["score"] + 8))
            adjustments.append("RAW 动态范围可拉回，曝光分已从宽处理 +8")
        elif not repairable and hclip > 8.0:
            exposure["score"] = _score(min(exposure["score"], 48))
            adjustments.append("RAW 高光大面积溢出，曝光分封顶 48")
        elif not repairable and sclip > 15.0 and obj.get("dark_ratio", 0) > 0.35:
            exposure["score"] = _score(min(exposure["score"], 50))
            adjustments.append("RAW 暗部大面积死黑，曝光分封顶 50")
    else:
        if obj.get("bright_ratio", 0) > 0.15:
            exposure["score"] = _score(min(exposure["score"], 52))
            adjustments.append("非 RAW 高光过曝，曝光分封顶 52")
        if obj.get("dark_ratio", 0) > 0.40:
            exposure["score"] = _score(min(exposure["score"], 55))
            adjustments.append("非 RAW 暗部过暗，曝光分封顶 55")

    # 客观清晰度校正：模糊图不让模型给高分
    lap = obj.get("sharpness_lapvar", 0.0)
    if lap < 12 and focus["score"] > 58:
        focus["score"] = 55
        adjustments.append("客观清晰度很低（拉普拉斯方差 <12），对焦分封顶 55")
    elif lap < 25 and focus["score"] > 72:
        focus["score"] = 68
        adjustments.append("客观清晰度偏低（拉普拉斯方差 <25），对焦分封顶 68")

    # 构图端正校正
    if composition.get("straight") is False and str(composition.get("tilt", "")).find("明显") >= 0:
        if composition["score"] > 68:
            composition["score"] = 66
            adjustments.append("构图明显歪斜，构图分封顶 66")
    # 主体校正
    if str(subject.get("clarity", "")).find("无主体") >= 0 and subject["score"] > 58:
        subject["score"] = 55
        adjustments.append("主体不明确，主体分封顶 55")

    dim_scores = {
        "focus": focus["score"], "composition": composition["score"], "shot_scale": shot_scale["score"],
        "subject": subject["score"], "exposure": exposure["score"],
        "color_light": color_light["score"], "aesthetic": aesthetic["score"],
    }
    weighted = sum(dim_scores[k] * config.QUALITY_WEIGHTS[k] for k in DIM_KEYS)
    # 模型整体分作为参考（15% 影响），最终以加权维度分为主
    model_overall = _score(rawd.get("overall_score", weighted))
    final_score = int(round(_clamp(0.85 * weighted + 0.15 * model_overall)))
    # 短板/致命问题封顶（不依赖模型自觉）：明显虚焦、无主体、严重曝光、明显歪斜
    fatal_cap = None
    if focus["score"] < 55 or str(focus.get("status", "")).find("明显虚焦") >= 0 or str(focus.get("status", "")).find("跑焦") >= 0:
        fatal_cap = 58
        adjustments.append("对焦严重不达标，综合分封顶 58")
    if str(subject.get("clarity", "")).find("无主体") >= 0 or subject["score"] < 50:
        fatal_cap = min(fatal_cap or 100, 60) if fatal_cap else 60
        adjustments.append("无明确主体，综合分封顶 60")
    if exposure["score"] <= 50 or (not repairable and (obj.get("bright_ratio", 0) > 0.2 or obj.get("dark_ratio", 0) > 0.5)):
        fatal_cap = min(fatal_cap or 100, 58) if fatal_cap else 58
        adjustments.append("严重曝光问题且难以拉回，综合分封顶 58")
    if composition.get("straight") is False and str(composition.get("tilt", "")).find("明显") >= 0:
        fatal_cap = min(fatal_cap or 100, 66) if fatal_cap else 66
        adjustments.append("构图明显歪斜，综合分封顶 66")
    if fatal_cap is not None and final_score > fatal_cap:
        final_score = fatal_cap
    th = config.QUALITY_THRESHOLDS[strictness]
    if final_score >= th["S"]:
        grade = "S"
    elif final_score >= th["A"]:
        grade = "A"
    elif final_score >= th["B"]:
        grade = "B"
    elif final_score >= th["C"]:
        grade = "C"
    else:
        grade = "D"
    if final_score >= th["good"]:
        verdict = "好片"
    elif final_score >= th["bad"]:
        verdict = "一般"
    else:
        verdict = "废片"

    # 分级理由
    weak = []
    if focus["score"] < 65:
        weak.append(f"对焦({focus.get('status')})")
    if composition["score"] < 65:
        weak.append(f"构图({composition.get('tilt')},{composition.get('framing')})")
    if subject["score"] < 65:
        weak.append(f"主体({subject.get('clarity')})")
    if exposure["score"] < 65:
        weak.append(f"曝光({exposure.get('status')})")
    strong = []
    if focus["score"] >= 80:
        strong.append("对焦准确")
    if composition["score"] >= 80:
        strong.append("构图端正/讲究")
    if subject["score"] >= 80:
        strong.append("主体突出")
    if exposure["score"] >= 80:
        strong.append("曝光得当")
    reason = (f"按「{strictness}」尺度（好片≥{th['good']}，废片<{th['bad']}）：综合 {final_score} 分 → {grade} 级 / {verdict}。"
              f"技术项：对焦 {focus['score']}（{focus.get('status')}）、构图 {composition['score']}（{composition.get('tilt')}·{composition.get('framing')}）、"
              f"景别 {shot_scale['score']}（{shot_scale.get('type')}）、主体 {subject['score']}（{subject.get('clarity')}）、"
              f"曝光 {exposure['score']}（{exposure.get('status')}）。")
    if strong:
        reason += " 优势：" + "、".join(strong) + "。"
    if weak:
        reason += " 主要扣分项：" + "、".join(weak) + "。"
    if rm.get("is_raw") and rm.get("available"):
        reason += f" RAW 曝光/可修：{exp_verdict}。"

    strengths = rawd.get("strengths") if isinstance(rawd.get("strengths"), list) else []
    weaknesses = rawd.get("weaknesses") if isinstance(rawd.get("weaknesses"), list) else []
    result: dict[str, Any] = {
        "version": config.QUALITY_PROMPT_VERSION,
        "strictness": strictness,
        "analyzed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_s": round(time.time() - t0, 2),
        "dimensions": {
            "focus": focus, "composition": composition, "shot_scale": shot_scale,
            "subject": subject, "exposure": exposure, "color_light": color_light, "aesthetic": aesthetic,
        },
        "scores": dim_scores,
        "model_overall": model_overall,
        "overall_score": final_score,
        "grade": grade,
        "verdict": verdict,
        "verdict_reason": reason,
        "summary": str(rawd.get("summary", "") or ""),
        "strengths": [str(x) for x in strengths][:6],
        "weaknesses": [str(x) for x in weaknesses][:6],
        "repair_suggestion": str(rawd.get("repair_suggestion", "") or ""),
        "is_screenshot_or_document": bool(rawd.get("is_screenshot_or_document", False)),
        "adjustments": adjustments,
        "objective": obj,
        "exif": exif,
        "raw": {
            "is_raw": media.is_raw(path),
            "metrics": rm,
            "exposure_verdict": exp_verdict,
            "exposure_reason": exp_reason,
            "highlight_recoverable": bool(rec_flags.get("highlight_recoverable", False)),
            "shadow_recoverable": bool(rec_flags.get("shadow_recoverable", False)),
            "repairable": bool(repairable),
            "repairable_reason": exp_reason,
            "straight": composition.get("straight"),
            "straight_text": composition.get("tilt"),
        },
    }
    if save and asset_id:
        appdb.quality_save(asset_id, result, strictness)
    return result


def assess_asset(asset: dict, strictness: str | None = None) -> dict[str, Any]:
    """对库中一条 asset 做质量评估并落库。"""
    path = Path(asset["path"])
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {path}")
    return assess_image(path, asset_id=asset["asset_id"], strictness=strictness, save=True)
