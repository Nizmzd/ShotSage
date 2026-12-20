# -*- coding: utf-8 -*-
"""CLI：入库本地目录图片。用法：python scripts/ingest.py [目录] [--limit N] [--no-skip]"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config, models_client, pipeline  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", nargs="?", default=str(config.SAMPLE_DIR))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-skip", action="store_true", help="不跳过已入库文件，强制重跑")
    args = ap.parse_args()

    if not models_client.vl_ready():
        print("VL 服务未就绪:", config.VL_URL); sys.exit(1)
    if not models_client.emb_ready():
        print("嵌入服务未就绪:", config.EMB_URL); sys.exit(1)

    rows = pipeline.ingest_dir(Path(args.dir), limit=args.limit, skip_existing=not args.no_skip)
    print(f"完成：新入库 {len(rows)} 张")


if __name__ == "__main__":
    main()
