# -*- coding: utf-8 -*-
"""并发压测：模拟前端轮询 + 多视图请求，检查后端是否卡死/超时。"""
import concurrent.futures
import random
import sys
import time

import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
DURATION = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0
WORKERS = int(sys.argv[3]) if len(sys.argv) > 3 else 16


def one(t_end):
    lat = []
    errs = []
    n = 0
    while time.time() < t_end:
        n += 1
        kind = random.choice(["status", "assets", "search", "health"])
        t0 = time.time()
        try:
            if kind == "status":
                r = requests.get(BASE + "/api/status", timeout=8)
            elif kind == "assets":
                r = requests.get(BASE + "/api/assets", timeout=8)
            elif kind == "health":
                r = requests.get(BASE + "/health", timeout=8)
            else:
                r = requests.get(BASE + "/api/search?q=%E6%B9%96%E6%B3%8A&k=4", timeout=20)
            if r.status_code != 200:
                errs.append(f"{kind}:{r.status_code}")
            lat.append(time.time() - t0)
        except Exception as e:
            errs.append(f"{kind}:{type(e).__name__}")
    return lat, errs


def main():
    t_end = time.time() + DURATION
    all_lat, all_err = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for lat, errs in ex.map(lambda _: one(t_end), range(WORKERS)):
            all_lat += lat
            all_err += errs
    all_lat.sort()
    if not all_lat:
        print("NO SUCCESS, errors:", all_err[:10]); return
    p50 = all_lat[len(all_lat) // 2]
    p95 = all_lat[int(len(all_lat) * 0.95) - 1]
    print(f"requests={len(all_lat)+len(all_err)} ok={len(all_lat)} errors={len(all_err)} "
          f"p50={p50*1000:.0f}ms p95={p95*1000:.0f}ms max={all_lat[-1]*1000:.0f}ms")
    if all_err:
        from collections import Counter
        print("err types:", Counter(all_err).most_common(8))


if __name__ == "__main__":
    main()
