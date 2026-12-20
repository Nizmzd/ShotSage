# -*- coding: utf-8 -*-
"""EmbeddingGemma 冒烟测试：起 llama-server（embedding 模式）→ 生成向量 → 检查维度与相似度。"""
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = Path(os.environ.get("SHOTSAGE_MODELS_DIR") or (ROOT / "models"))
LLAMA_SERVER = Path(os.environ.get("LLAMA_SERVER") or (ROOT / "runtime" / "llama" / "llama-server.exe"))
MODEL = MODELS_DIR / "embeddinggemma" / "embeddinggemma-300M-Q8_0.gguf"
PORT = 8081
BASE = f"http://127.0.0.1:{PORT}"


def wait_ready(timeout: int = 120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if requests.get(f"{BASE}/health", timeout=2).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def embed(texts):
    r = requests.post(f"{BASE}/v1/embeddings", json={"input": texts}, timeout=120)
    r.raise_for_status()
    data = r.json()["data"]
    return [d["embedding"] for d in data]


def cos(a, b):
    s = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return s / (na * nb)


def main():
    cmd = [str(LLAMA_SERVER), "-m", str(MODEL), "--host", "127.0.0.1", "--port", str(PORT),
           "--embeddings", "--pooling", "mean", "-ngl", "99"]
    print("starting embedding server ...")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_ready():
            print("server not ready in time")
            sys.exit(1)
        vecs = embed(["一只橘猫趴在窗台上晒太阳", "一只猫在窗边晒太阳", "今天股市大涨"])
        print("dim =", len(vecs[0]))
        print("sim(猫,猫) =", round(cos(vecs[0], vecs[1]), 4))
        print("sim(猫,股市) =", round(cos(vecs[0], vecs[2]), 4))
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
