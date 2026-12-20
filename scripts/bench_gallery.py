# -*- coding: utf-8 -*-
"""图库数据层 10,000 张规模基准测试（临时 SQLite，不动真实数据）。

用法：.venv\\Scripts\\python.exe scripts\\bench_gallery.py [数量，默认 10000]
输出：分页（首页/深翻）、质量筛选、年月筛选、时间轴、关键词短词(LIKE)/长词(FTS5)、全量 ID 的耗时(ms)。
"""
import json
import pathlib
import random
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app import appdb  # noqa: E402


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
    tmp = pathlib.Path(tempfile.mkdtemp()) / "bench_gallery.db"
    appdb.DB_PATH = tmp
    appdb._SCHEMA_READY = False
    base = 1766000000.0
    random.seed(7)
    rows = []
    for i in range(n):
        ts = base - i * 1900
        rows.append((
            f"{i:016x}", f"C:/photos/DSC{i:06d}.JPG", f"DSC{i:06d}.JPG", ts, ts, "exif",
            3000000, 4000, 3000,
            ("江边风景" if i % 3 == 0 else "城市建筑") + f" 照片{i}",
            "湖面 树林 天空 城市 街道 人物 美食 花草", "[\"树林\", \"湖水\"]", "",
            "[\"风景\", \"自然\"]", "qwen2.5-vl-7b", "v3", "2026-12-19T00:00:00",
        ))
    t0 = time.time()
    with appdb._conn() as c:
        c.executemany(
            "INSERT INTO assets_meta(" + ",".join(appdb._META_COLS) + ") VALUES(" + ",".join("?" * len(appdb._META_COLS)) + ")",
            rows,
        )
        c.executemany(
            "INSERT INTO asset_quality(asset_id,data,score,grade,verdict,strictness,analyzed_at) VALUES(?,?,?,?,?,?,?)",
            [(r[0], json.dumps({"summary": "s", "overall_score": i % 100}), i % 100, "ABC"[i % 3],
              ["好片", "一般", "废片"][i % 3], "标准", r[3]) for i, r in enumerate(rows)],
        )
    insert_s = round(time.time() - t0, 2)
    t0 = time.time()
    appdb.rebuild_fts()
    fts_s = round(time.time() - t0, 2)

    def bench(fn, times=7):
        vals = []
        out = None
        for _ in range(times):
            t = time.time()
            out = fn()
            vals.append((time.time() - t) * 1000)
        return round(min(vals), 1), out

    ym = time.strftime("%Y-%m", time.localtime(base))
    result = {
        "count": n, "insert_s": insert_s, "rebuild_fts_s": fts_s,
        "db_mb": round(tmp.stat().st_size / 1024 / 1024, 1),
        "page1_36_ms": bench(lambda: len(appdb.meta_list(limit=36)[0]))[0],
        "deep_offset_9990_ms": bench(lambda: len(appdb.meta_list(limit=10, offset=max(0, n - 10))[0]))[0],
        "quality_filter_ms": bench(lambda: len(appdb.meta_list(limit=36, quality="好片")[0]))[0],
        "month_filter_ms": bench(lambda: len(appdb.meta_list(limit=36, year_month=ym)[0]))[0],
        "sort_quality_desc_ms": bench(lambda: len(appdb.meta_list(limit=36, sort="quality_desc")[0]))[0],
        "timeline_ms": bench(lambda: len(appdb.timeline()))[0],
        "kw_2char_like_ms": bench(lambda: len(appdb.keyword_match_ids("江边", limit=60)))[0],
        "kw_4char_fts_ms": bench(lambda: len(appdb.keyword_match_ids("江边风景", limit=60)))[0],
        "gallery_ids_ms": bench(lambda: len(appdb.gallery_ids()))[0],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
