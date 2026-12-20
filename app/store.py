# -*- coding: utf-8 -*-
"""LanceDB 存储：图片描述 + 768 维向量 + 相似度检索。"""
import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path

import lancedb
import pyarrow as pa

from . import config

_LOCK = threading.Lock()
_TABLE = None

SCHEMA = pa.schema([
    pa.field("asset_id", pa.string()),
    pa.field("path", pa.string()),
    pa.field("filename", pa.string()),
    pa.field("mtime", pa.float64()),
    pa.field("size", pa.int64()),
    pa.field("width", pa.int32()),
    pa.field("height", pa.int32()),
    pa.field("scene", pa.string()),
    pa.field("description", pa.string()),
    pa.field("objects", pa.string()),
    pa.field("text_content", pa.string()),
    pa.field("tags", pa.string()),
    pa.field("raw_json", pa.string()),
    pa.field("model", pa.string()),
    pa.field("prompt_version", pa.string()),
    pa.field("indexed_at", pa.string()),
    pa.field("vector", pa.list_(pa.float32(), config.EMBED_DIM)),
])


def _db():
    return lancedb.connect(str(config.LANCE_DIR))


def get_table():
    global _TABLE
    with _LOCK:
        if _TABLE is None:
            db = _db()
            if config.TABLE_NAME in db.table_names():
                _TABLE = db.open_table(config.TABLE_NAME)
            else:
                _TABLE = db.create_table(config.TABLE_NAME, schema=SCHEMA)
        return _TABLE


def asset_id_for(path: Path) -> str:
    st = path.stat()
    key = f"{path.resolve()}|{st.st_size}|{int(st.st_mtime)}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def existing_ids() -> set[str]:
    t = get_table()
    if t.count_rows() == 0:
        return set()
    return set(t.to_arrow()["asset_id"].to_pylist())


def upsert(rec: dict, vector: list[float]):
    row = dict(rec)
    row["objects"] = json.dumps(rec.get("objects", []), ensure_ascii=False)
    row["tags"] = json.dumps(rec.get("tags", []), ensure_ascii=False)
    row["vector"] = [float(x) for x in vector]
    row["indexed_at"] = datetime.now().isoformat(timespec="seconds")
    t = get_table()
    with _LOCK:
        try:
            t.delete(f"asset_id = '{row['asset_id']}'")
        except Exception:
            pass
        t.add([{k: row[k] for k in SCHEMA.names}])


def search(vector: list[float], k: int = 5) -> list[dict]:
    t = get_table()
    if t.count_rows() == 0:
        return []
    rows = (
        t.search([float(x) for x in vector])
        .metric("cosine")
        .limit(k)
        .to_list()
    )
    out = []
    for r in rows:
        dist = r.get("_distance", 0.0)
        out.append({
            "asset_id": r["asset_id"],
            "filename": r["filename"],
            "path": r["path"],
            "scene": r["scene"],
            "description": r["description"],
            "objects": json.loads(r["objects"] or "[]"),
            "text_content": r["text_content"],
            "tags": json.loads(r["tags"] or "[]"),
            "score": round(1.0 - float(dist), 4),
        })
    return out


def delete_assets(asset_ids: list[str]) -> int:
    t = get_table()
    n = 0
    with _LOCK:
        for aid in asset_ids:
            try:
                t.delete(f"asset_id = '{aid}'")
                n += 1
            except Exception:
                pass
    return n


def list_assets() -> list[dict]:
    t = get_table()
    if t.count_rows() == 0:
        return []
    rows = t.to_arrow().to_pylist()
    out = []
    for r in rows:
        r.pop("vector", None)
        r["objects"] = json.loads(r["objects"] or "[]")
        r["tags"] = json.loads(r["tags"] or "[]")
        out.append(r)
    return out
