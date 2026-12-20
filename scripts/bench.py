# -*- coding: utf-8 -*-
"""本地评测：导出当前库快照，统计探针关键词覆盖率，对比不同提示词版本。

用法：
  python scripts/bench.py export v1        # 导出当前库到 data/eval/results-v1.json
  python scripts/bench.py report           # 打印所有版本的关键词覆盖率对比
"""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import store  # noqa: E402

EVAL_DIR = ROOT / "data" / "eval"
EVAL_DIR.mkdir(parents=True, exist_ok=True)

PROBES = {
    "水体": ["水", "江", "湖", "海", "河", "水库", "水面", "海湾", "水域", "港湾"],
    "视角": ["航拍", "俯拍", "俯瞰", "平拍", "仰拍", "航摄"],
    "天空天气": ["天空", "蓝天", "云", "晴", "阴"],
    "城市建筑": ["城市", "建筑", "楼", "房"],
    "植被": ["树", "植被", "草地", "绿", "林"],
    "人物/手": ["手", "人", "行人", "人物"],
}


def _text_of(r: dict) -> str:
    return " ".join([
        r.get("scene", ""), r.get("description", ""),
        " ".join(r.get("objects", [])), " ".join(r.get("tags", [])),
        r.get("text_content", ""),
    ])


def export(version: str):
    rows = store.list_assets()
    out = {
        "version": version,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "prompt_version": rows[0].get("prompt_version") if rows else None,
        "assets": rows,
    }
    p = EVAL_DIR / f"results-{version}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"导出 {len(rows)} 条 → {p}")


def report():
    files = sorted(EVAL_DIR.glob("results-*.json"))
    if not files:
        print("没有快照，先跑 export")
        return
    for p in files:
        data = json.loads(p.read_text(encoding="utf-8"))
        assets = data["assets"]
        print(f"\n== {data['version']} (prompt {data.get('prompt_version')}), {len(assets)} 张, 导出于 {data['exported_at']}")
        for name, kws in PROBES.items():
            hit_assets = 0
            per_file = []
            for a in assets:
                t = _text_of(a)
                hits = [k for k in kws if k in t]
                if hits:
                    hit_assets += 1
                per_file.append(f"{a['filename'][-9:-6]}:{','.join(hits[:2]) or '-'}")
            print(f"  {name:<5} 命中 {hit_assets}/{len(assets)}  | " + " ; ".join(per_file))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "export":
        export(sys.argv[2] if len(sys.argv) > 2 else "snapshot")
    else:
        report()
