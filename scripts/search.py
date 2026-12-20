# -*- coding: utf-8 -*-
"""CLI：自然语言检索。用法：python scripts/search.py "帆船" [--k 5]"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import pipeline  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--k", type=int, default=5)
    args = ap.parse_args()
    results = pipeline.search(args.query, k=args.k)
    if not results:
        print("无结果（库为空？先跑 scripts/ingest.py）")
        return
    for i, r in enumerate(results, 1):
        print(f"{i}. [{r['score']:.4f}] {r['filename']}")
        print(f"   scene: {r['scene']}")
        print(f"   desc : {r['description'][:120]}")
        print(f"   tags : {', '.join(r['tags'])}")


if __name__ == "__main__":
    main()
