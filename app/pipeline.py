# -*- coding: utf-8 -*-
"""流水线：扫描本地目录 → 描述 → 嵌入 → 入库；混合检索（向量 + 关键词）。"""
import math
from pathlib import Path
from typing import Any, Callable

from . import appdb, config, models_client, store


def iter_images(root: Path):
    files = sorted(
        p for p in Path(root).rglob("*")
        if p.is_file() and p.suffix.lower() in config.IMAGE_EXTS
    )
    return files


def ingest_file(path: Path) -> dict[str, Any]:
    rec = models_client.describe_image(path)
    embed_text = models_client.build_embed_text(rec)
    vec = models_client.embed_texts([embed_text])[0]
    st = path.stat()
    row = {
        "asset_id": store.asset_id_for(path),
        "path": str(path.resolve()),
        "filename": path.name,
        "mtime": st.st_mtime,
        "size": st.st_size,
        "width": rec["width"],
        "height": rec["height"],
        "scene": rec["scene"],
        "description": rec["description"],
        "objects": rec["objects"],
        "text_content": rec["text_content"],
        "tags": rec["tags"],
        "raw_json": rec["raw_json"],
        "model": config.VL_MODEL,
        "prompt_version": config.PROMPT_VERSION,
        "indexed_at": "",
    }
    store.upsert(row, vec)
    # 同步 SQLite 元数据索引（拍摄时间取 EXIF，回退文件时间），图库分页/时间轴/关键词检索都走索引
    try:
        appdb.meta_upsert(row)
    except Exception:
        pass
    return row


def ingest_dir(root: Path, limit: int | None = None, skip_existing: bool = False,
               log: Callable[[str], None] = print) -> list[dict[str, Any]]:
    files = iter_images(root)
    if limit:
        files = files[:limit]
    done: set[str] = set()
    if skip_existing:
        done = store.existing_ids()
    results = []
    for i, f in enumerate(files, 1):
        aid = store.asset_id_for(f)
        if skip_existing and aid in done:
            log(f"[{i}/{len(files)}] skip {f.name} (已入库)")
            continue
        log(f"[{i}/{len(files)}] 处理 {f.name} ...")
        try:
            row = ingest_file(f)
            results.append(row)
            log(f"    scene={row['scene']} | tags={row['tags']}")
        except Exception as e:  # 单张失败不影响整批
            log(f"    FAILED: {e}")
    return results


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


def search(query: str, k: int = 5) -> list[dict]:
    """混合检索：LanceDB 向量召回 + SQLite 关键词命中加权（支持中文短词）。"""
    query = (query or "").strip()[:config.MAX_QUERY_CHARS]
    if not query:
        return []
    vec = models_client.embed_texts([query])[0]
    pool = min(max(k * 4, 60), 200)
    raw = store.search(vec, k=pool)
    kw_ids = appdb.keyword_match_ids(query, limit=max(60, k * 6))
    kw_set = set(kw_ids)
    seen = {r["asset_id"] for r in raw}

    # 关键词命中但不在向量候选里的：用同一嵌入模型现算向量相似度，补进结果
    extra_ids = [i for i in kw_ids if i not in seen][:24]
    if extra_ids:
        metas = appdb.meta_get_many(extra_ids)
        ids2 = [i for i in extra_ids if i in metas]
        texts = [models_client.build_embed_text(metas[i]) for i in ids2]
        try:
            vecs = models_client.embed_texts(texts) if texts else []
        except Exception:
            vecs = []
        for idx, aid in enumerate(ids2):
            a = metas[aid]
            s = _cosine(vec, vecs[idx]) if idx < len(vecs) else 0.35
            raw.append({
                "asset_id": aid, "filename": a.get("filename", ""), "path": a.get("path", ""),
                "scene": a.get("scene", ""), "description": a.get("description", ""),
                "objects": a.get("objects", []), "text_content": a.get("text_content", ""),
                "tags": a.get("tags", []), "score": round(max(0.0, s), 4),
            })
            seen.add(aid)

    # 用 SQLite 最新元数据刷新字段（编辑描述后即时生效），并打上关键词命中加权
    metas = appdb.meta_get_many(list(seen)) if seen else {}
    for r in raw:
        aid = r["asset_id"]
        m = metas.get(aid)
        if m:
            for key in ("filename", "path", "scene", "description", "objects", "text_content", "tags",
                        "width", "height", "size", "mtime", "taken_at", "indexed_at", "model",
                        "prompt_version", "is_raw"):
                if key in m:
                    r[key] = m[key]
        base = float(r.get("score") or 0)
        is_kw = aid in kw_set
        r["keyword_hit"] = is_kw
        r["_base"] = base
        r["_adj"] = round(base + (0.12 if is_kw else 0.0), 4)

    ordered = sorted(raw, key=lambda x: (x.get("_adj", 0), x.get("_base", 0)), reverse=True)
    top_base = max((x["_base"] for x in ordered), default=0.0)
    out, used = [], set()
    for r in ordered:
        aid = r["asset_id"]
        if aid in used:
            continue
        base = r["_base"]
        if not r["keyword_hit"]:
            if base < config.SEARCH_MIN_SCORE:
                continue
            if base < top_base * config.SEARCH_REL_CUTOFF:
                continue
        out.append({key: val for key, val in r.items() if not key.startswith("_")})
        used.add(aid)
        if len(out) >= k:
            break
    return out
