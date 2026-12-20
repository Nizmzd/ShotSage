# -*- coding: utf-8 -*-
"""模型服务客户端：Qwen2.5-VL 图像描述 + EmbeddingGemma 文本嵌入。"""
import base64
import io
import json
import re
import threading
import time
from typing import Any

import requests
from PIL import Image, ImageOps

from . import config, media


class ModelError(RuntimeError):
    pass


def _raw_health(url: str, timeout: float = 1.0) -> bool:
    try:
        return requests.get(f"{url}/health", timeout=timeout).status_code == 200
    except Exception:
        return False


# 模型就绪状态缓存：后台线程定时探测，API 读取缓存（避免 Windows 上访问未监听端口阻塞 ~2s）
_READY = {"vl": False, "emb": False}
_POLL_STARTED = False
_POLL_LOCK = threading.Lock()


def _poll_loop():
    while True:
        vl = _raw_health(config.VL_URL, timeout=1.0)
        emb = _raw_health(config.EMB_URL, timeout=1.0)
        _READY["vl"] = vl
        _READY["emb"] = emb
        time.sleep(1.0 if not (vl and emb) else 3.0)


def _ensure_poller():
    global _POLL_STARTED
    if _POLL_STARTED:
        return
    with _POLL_LOCK:
        if _POLL_STARTED:
            return
        threading.Thread(target=_poll_loop, daemon=True).start()
        _POLL_STARTED = True


def probe_now(url: str, timeout: float = 1.0) -> bool:
    """立即探测一次（会阻塞，仅供启动器/测试使用）。"""
    return _raw_health(url, timeout=timeout)


def vl_ready() -> bool:
    _ensure_poller()
    return bool(_READY["vl"])


def emb_ready() -> bool:
    _ensure_poller()
    return bool(_READY["emb"])


def wait_ready(url: str, timeout: int = 180) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if _raw_health(url, timeout=1.0):
            return True
        time.sleep(1)
    return False


def encode_image(path, max_side: int = config.MAX_SIDE) -> tuple[str, int, int]:
    """读图（位图或相机 RAW）并缩放到长边 max_side，返回 (base64 JPEG, 原图宽, 原图高)。"""
    im = media.open_image_rgb(path, max_side=max_side, prefer_embedded=True)
    try:
        w, h = media.inspect_dimensions(path)
    except Exception:
        w, h = im.size
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode(), w, h


def _extract_json(text: str) -> dict[str, Any] | None:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        pass
    i, j = t.find("{"), t.rfind("}")
    if i != -1 and j > i:
        try:
            return json.loads(t[i:j + 1])
        except Exception:
            return None
    return None


def describe_image(path, timeout: int = 300) -> dict[str, Any]:
    b64, w, h = encode_image(path)
    payload = {
        "model": config.VL_MODEL,
        "messages": [
            {"role": "system", "content": "你是严谨的中文图像标注助手，只输出合法 JSON。"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": config.DESCRIBE_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            },
        ],
        "temperature": 0.0,
        "max_tokens": 1024,
        "cache_prompt": False,
    }
    r = requests.post(f"{config.VL_URL}/v1/chat/completions", json=payload, timeout=timeout)
    if r.status_code != 200:
        raise ModelError(f"VL HTTP {r.status_code}: {r.text[:300]}")
    raw = r.json()["choices"][0]["message"]["content"]
    parsed = _extract_json(raw)
    if not isinstance(parsed, dict):
        parsed = {"scene": "", "description": raw.strip(), "objects": [], "text": "", "tags": []}
    out = {
        "scene": str(parsed.get("scene", "") or ""),
        "description": str(parsed.get("description", "") or ""),
        "objects": parsed.get("objects") if isinstance(parsed.get("objects"), list) else [],
        "text_content": str(parsed.get("text", "") or ""),
        "tags": parsed.get("tags") if isinstance(parsed.get("tags"), list) else [],
        "raw_json": json.dumps(parsed, ensure_ascii=False),
        "width": w,
        "height": h,
    }
    return out


def chat_json(path, system_prompt: str, user_prompt: str, max_tokens: int = 1200,
              timeout: int = 300, max_side: int = config.MAX_SIDE) -> dict[str, Any] | None:
    """通用视觉模型 JSON 调用（专题评审/自定义标准用）：返回解析后的 dict，失败返回 None。"""
    b64, _w, _h = encode_image(path, max_side=max_side)
    payload = {
        "model": config.VL_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            },
        ],
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "cache_prompt": False,
    }
    r = requests.post(f"{config.VL_URL}/v1/chat/completions", json=payload, timeout=timeout)
    if r.status_code != 200:
        raise ModelError(f"VL HTTP {r.status_code}: {r.text[:300]}")
    raw = r.json()["choices"][0]["message"]["content"]
    return _extract_json(raw)


def embed_texts(texts: list[str], timeout: int = 120) -> list[list[float]]:
    r = requests.post(f"{config.EMB_URL}/v1/embeddings", json={"input": texts}, timeout=timeout)
    if r.status_code != 200:
        raise ModelError(f"EMB HTTP {r.status_code}: {r.text[:300]}")
    data = sorted(r.json()["data"], key=lambda d: d["index"])
    return [d["embedding"] for d in data]


def build_embed_text(rec: dict[str, Any]) -> str:
    parts = [
        rec.get("scene", ""),
        rec.get("description", ""),
        "物体: " + "、".join(map(str, rec.get("objects", []))) if rec.get("objects") else "",
        "文字: " + rec.get("text_content", "") if rec.get("text_content") else "",
        "标签: " + "、".join(map(str, rec.get("tags", []))) if rec.get("tags") else "",
    ]
    return "\n".join(p for p in parts if p)
