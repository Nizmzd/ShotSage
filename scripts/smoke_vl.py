# -*- coding: utf-8 -*-
"""Qwen2.5-VL 冒烟测试：起 llama-server → 发一张合成测试图 → 打印描述。"""
import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = Path(os.environ.get("SHOTSAGE_MODELS_DIR") or (ROOT / "models"))
LLAMA_SERVER = Path(os.environ.get("LLAMA_SERVER") or (ROOT / "runtime" / "llama" / "llama-server.exe"))
MODEL = MODELS_DIR / "qwen2.5-vl-7b" / "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"
MMPROJ = MODELS_DIR / "qwen2.5-vl-7b" / "mmproj-F16.gguf"
PORT = 8080
BASE = f"http://127.0.0.1:{PORT}"


def make_test_image(path: Path) -> Path:
    img = Image.new("RGB", (1024, 768), (135, 206, 235))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 430, 1024, 768], fill=(30, 105, 180))
    d.ellipse([720, 60, 880, 220], fill=(255, 210, 60))
    d.polygon([(470, 420), (470, 180), (650, 420)], fill=(220, 50, 50))
    d.polygon([(430, 420), (430, 250), (330, 420)], fill=(245, 245, 245))
    d.rectangle([320, 430, 720, 470], fill=(90, 50, 20))
    d.text((40, 40), "2026", fill=(255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def wait_ready(timeout: int = 180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = requests.get(f"{BASE}/health", timeout=2)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def main():
    img_path = make_test_image(ROOT / "data" / "test-scene.png")
    b64 = base64.b64encode(img_path.read_bytes()).decode()
    cmd = [
        str(LLAMA_SERVER), "-m", str(MODEL), "--mmproj", str(MMPROJ),
        "--host", "127.0.0.1", "--port", str(PORT), "-ngl", "99", "-c", "8192",
    ]
    print("starting llama-server ...")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_ready():
            print("server not ready in time")
            sys.exit(1)
        payload = {
            "model": "qwen2.5-vl",
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": "用中文详细描述这张图片的内容，包括主体、颜色、场景和文字。"},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ],
            }],
            "temperature": 0.2,
            "max_tokens": 512,
        }
        r = requests.post(f"{BASE}/v1/chat/completions", json=payload, timeout=600)
        r.raise_for_status()
        out = r.json()["choices"][0]["message"]["content"]
        (ROOT / "data" / "smoke-vl-output.txt").write_text(out, encoding="utf-8")
        print("=== Qwen2.5-VL 描述 ===")
        print(out)
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
