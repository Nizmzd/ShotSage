# -*- coding: utf-8 -*-
"""应用内 SQLite：设置 + 任务历史 + 图片质量评估 + 图库元数据索引 + 专题评审集合。

设计说明（v0.6.0，面向万级图库）：
- `assets_meta`：图库元数据索引表（拍摄时间 taken_at、入库时间 indexed_at、尺寸、描述/标签等），
  所有图库分页/排序/筛选/时间轴/单条查询都走主键或索引，不再全量扫描 LanceDB。
- `assets_fts`：FTS5(trigram) 关键词倒排索引，配合短词 LIKE 兜底，用于混合检索与库内筛选。
- `asset_quality`：通用「摄影师视角」质量评估（导入时自动生成）。
- `preset_sessions` / `preset_results`：用户手动圈选集合按摄影门类预设或自定义提示词做「专题评审」的结果。
- LanceDB 保留为向量库，只负责语义向量检索。
"""
import json
import re
import sqlite3
import threading
import time

from . import config

DB_PATH = config.DATA_DIR / "app.db"
_SCHEMA_READY = False
_SCHEMA_LOCK = threading.Lock()
_FTS_OK = True

_META_SELECT = (
    "m.asset_id, m.path, m.filename, m.mtime, m.taken_at, m.taken_src, m.size, m.width, m.height, "
    "m.scene, m.description, m.objects, m.text_content, m.tags, m.model, m.prompt_version, m.indexed_at"
)
_META_COLS = [
    "asset_id", "path", "filename", "mtime", "taken_at", "taken_src", "size", "width", "height",
    "scene", "description", "objects", "text_content", "tags", "model", "prompt_version", "indexed_at",
]
_SORTS = {
    "taken_desc": "m.taken_at DESC, m.asset_id DESC",
    "taken_asc": "m.taken_at ASC, m.asset_id ASC",
    "indexed_desc": "m.indexed_at DESC, m.taken_at DESC",
    "quality_desc": "(q.score IS NULL) ASC, q.score DESC, m.taken_at DESC",
    "name_asc": "m.filename COLLATE NOCASE ASC, m.asset_id ASC",
}


def _init_schema(c: sqlite3.Connection):
    c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    c.execute(
        "CREATE TABLE IF NOT EXISTS import_jobs ("
        "id TEXT PRIMARY KEY, dir TEXT, status TEXT, total INTEGER, done INTEGER, "
        "failed INTEGER, started_at REAL, finished_at REAL, kind TEXT DEFAULT 'import')"
    )
    try:
        cols = [r[1] for r in c.execute("PRAGMA table_info(import_jobs)").fetchall()]
        if "kind" not in cols:
            c.execute("ALTER TABLE import_jobs ADD COLUMN kind TEXT DEFAULT 'import'")
    except Exception:
        pass
    c.execute(
        "CREATE TABLE IF NOT EXISTS asset_quality ("
        "asset_id TEXT PRIMARY KEY, data TEXT, score REAL, grade TEXT, verdict TEXT, "
        "strictness TEXT, analyzed_at REAL)"
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_quality_verdict ON asset_quality(verdict)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_quality_score ON asset_quality(score)")
    # 图库元数据索引表
    c.execute(
        "CREATE TABLE IF NOT EXISTS assets_meta ("
        "asset_id TEXT PRIMARY KEY, path TEXT, filename TEXT, mtime REAL, taken_at REAL, "
        "taken_src TEXT, size INTEGER, width INTEGER, height INTEGER, scene TEXT, description TEXT, "
        "objects TEXT, text_content TEXT, tags TEXT, model TEXT, prompt_version TEXT, indexed_at TEXT)"
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_meta_taken ON assets_meta(taken_at DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_meta_indexed ON assets_meta(indexed_at DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_meta_name ON assets_meta(filename COLLATE NOCASE)")
    # 关键词倒排（trigram；不足 3 字的词在查询时用 LIKE 兜底）
    try:
        c.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS assets_fts USING fts5("
            "asset_id UNINDEXED, scene, description, objects, text_content, tags, filename, "
            "tokenize='trigram')"
        )
    except Exception:
        pass
    # 专题评审会话与结果（用户手动触发，独立于导入时的通用质量评估）
    c.execute(
        "CREATE TABLE IF NOT EXISTS preset_sessions ("
        "id TEXT PRIMARY KEY, name TEXT, preset_id TEXT, preset_name TEXT, preset_icon TEXT, "
        "prompt_text TEXT, asset_ids TEXT, status TEXT, total INTEGER, done INTEGER, failed INTEGER, "
        "created_at REAL, finished_at REAL, error TEXT)"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS preset_results ("
        "session_id TEXT, asset_id TEXT, score REAL, verdict TEXT, result TEXT, evaluated_at REAL, "
        "PRIMARY KEY(session_id, asset_id))"
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_preset_res_asset ON preset_results(asset_id)")


def _conn():
    global _SCHEMA_READY
    c = sqlite3.connect(str(DB_PATH), timeout=20)
    c.row_factory = sqlite3.Row
    if not _SCHEMA_READY:
        with _SCHEMA_LOCK:
            if not _SCHEMA_READY:
                _init_schema(c)
                c.commit()
                _SCHEMA_READY = True
    return c


# ---------------- 设置 ----------------

def get_setting(key: str, default: str = "") -> str:
    try:
        with _conn() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return row[0] if row else default
    except Exception:
        return default


def set_setting(key: str, value: str):
    with _conn() as c:
        c.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )


def get_settings() -> dict:
    try:
        with _conn() as c:
            return {k: v for k, v in c.execute("SELECT key, value FROM settings")}
    except Exception:
        return {}


# ---------------- 任务历史 ----------------

def save_job(job: dict):
    with _conn() as c:
        c.execute(
            "INSERT INTO import_jobs(id,dir,status,total,done,failed,started_at,finished_at,kind) "
            "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "status=excluded.status,total=excluded.total,done=excluded.done,"
            "failed=excluded.failed,finished_at=excluded.finished_at,kind=excluded.kind",
            (
                job["id"], job.get("dir", ""), job.get("status", ""),
                job.get("total", 0), job.get("done", 0), job.get("failed", 0),
                job.get("started_at", time.time()), job.get("finished_at"),
                job.get("kind", "import"),
            ),
        )


_JOB_KEYS = ["id", "dir", "status", "total", "done", "failed", "started_at", "finished_at", "kind"]


def recent_jobs(limit: int = 10) -> list[dict]:
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT id,dir,status,total,done,failed,started_at,finished_at,kind "
                "FROM import_jobs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(zip(_JOB_KEYS, r)) for r in rows]
    except Exception:
        return []


def get_job(job_id: str) -> dict | None:
    try:
        with _conn() as c:
            row = c.execute(
                "SELECT id,dir,status,total,done,failed,started_at,finished_at,kind "
                "FROM import_jobs WHERE id=?", (job_id,)
            ).fetchone()
        if not row:
            return None
        d = dict(zip(_JOB_KEYS, row))
        d["kind"] = d.get("kind") or "import"
        d["logs"] = []
        d["errors"] = []
        d["skipped"] = 0
        d["current"] = ""
        return d
    except Exception:
        return None


def delete_job(job_id: str):
    with _conn() as c:
        c.execute("DELETE FROM import_jobs WHERE id=?", (job_id,))


def reset_interrupted_jobs():
    """启动时把上次未完成（queued/running）的历史任务标为 error（应用退出导致中断）。"""
    try:
        with _conn() as c:
            c.execute(
                "UPDATE import_jobs SET status='error', finished_at=? "
                "WHERE status IN ('queued','running')",
                (time.time(),),
            )
    except Exception:
        pass


# ---------------- 质量评估结果 ----------------

def quality_save(asset_id: str, data: dict, strictness: str):
    with _conn() as c:
        c.execute(
            "INSERT INTO asset_quality(asset_id,data,score,grade,verdict,strictness,analyzed_at) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(asset_id) DO UPDATE SET "
            "data=excluded.data,score=excluded.score,grade=excluded.grade,"
            "verdict=excluded.verdict,strictness=excluded.strictness,analyzed_at=excluded.analyzed_at",
            (asset_id, json.dumps(data, ensure_ascii=False), float(data.get("overall_score", 0)),
             data.get("grade", ""), data.get("verdict", ""), strictness, time.time()),
        )


def quality_get(asset_id: str) -> dict | None:
    try:
        with _conn() as c:
            row = c.execute("SELECT data FROM asset_quality WHERE asset_id=?", (asset_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else None
    except Exception:
        return None


def quality_map() -> dict[str, dict]:
    try:
        with _conn() as c:
            rows = c.execute("SELECT asset_id, data FROM asset_quality").fetchall()
        out = {}
        for aid, data in rows:
            try:
                out[aid] = json.loads(data) if data else None
            except Exception:
                pass
        return {k: v for k, v in out.items() if v}
    except Exception:
        return {}


def quality_briefs(asset_ids: list[str]) -> dict[str, dict]:
    """批量取质量摘要（搜索结果页用，避免全表加载）。"""
    out: dict[str, dict] = {}
    if not asset_ids:
        return out
    try:
        with _conn() as c:
            for i in range(0, len(asset_ids), 400):
                chunk = asset_ids[i:i + 400]
                rows = c.execute(
                    "SELECT asset_id, score, grade, verdict, strictness FROM asset_quality "
                    "WHERE asset_id IN (" + ",".join("?" * len(chunk)) + ")", chunk,
                ).fetchall()
                for r in rows:
                    out[r["asset_id"]] = {
                        "overall_score": r["score"], "grade": r["grade"], "verdict": r["verdict"],
                        "strictness": r["strictness"] or "", "summary": "",
                    }
    except Exception:
        pass
    return out


def quality_summary() -> dict:
    try:
        with _conn() as c:
            rows = c.execute("SELECT grade, verdict, COUNT(*) FROM asset_quality GROUP BY grade, verdict").fetchall()
        out = {"total": 0, "grades": {}, "verdicts": {}}
        for grade, verdict, n in rows:
            out["total"] += n
            out["grades"][grade] = out["grades"].get(grade, 0) + n
            out["verdicts"][verdict] = out["verdicts"].get(verdict, 0) + n
        return out
    except Exception:
        return {"total": 0, "grades": {}, "verdicts": {}}


def quality_delete(asset_ids: list[str]):
    if not asset_ids:
        return
    with _conn() as c:
        for aid in asset_ids:
            c.execute("DELETE FROM asset_quality WHERE asset_id=?", (aid,))


# ---------------- 图库元数据索引（assets_meta + assets_fts） ----------------

def _as_json_list(v) -> str:
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("["):
            try:
                arr = json.loads(s)
                return json.dumps([str(x) for x in arr], ensure_ascii=False)
            except Exception:
                pass
        parts = [x.strip() for x in re.split(r"[、,，;；\n]+", s) if x.strip()]
        return json.dumps(parts, ensure_ascii=False)
    if isinstance(v, (list, tuple)):
        return json.dumps([str(x) for x in v], ensure_ascii=False)
    return "[]"


def _parse_list(v) -> list:
    if isinstance(v, list):
        return v
    try:
        arr = json.loads(v or "[]")
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def _fts_put(c: sqlite3.Connection, aid: str, row: dict):
    """同步单个资产的关键词倒排记录（失败不影响主流程）。"""
    try:
        c.execute("DELETE FROM assets_fts WHERE asset_id=?", (aid,))
        objs = " ".join(_parse_list(row.get("objects")))
        tags = " ".join(_parse_list(row.get("tags")))
        c.execute(
            "INSERT INTO assets_fts(asset_id, scene, description, objects, text_content, tags, filename) "
            "VALUES(?,?,?,?,?,?,?)",
            (aid, str(row.get("scene") or ""), str(row.get("description") or ""), objs,
             str(row.get("text_content") or ""), tags, str(row.get("filename") or "")),
        )
    except Exception:
        pass


def rebuild_fts():
    try:
        with _conn() as c:
            try:
                c.execute("DELETE FROM assets_fts")
            except Exception:
                return
            rows = c.execute("SELECT * FROM assets_meta").fetchall()
            for r in rows:
                _fts_put(c, r["asset_id"], dict(r))
    except Exception:
        pass


def _meta_upsert_conn(c: sqlite3.Connection, rec: dict, taken_at: float | None = None,
                      taken_src: str | None = None):
    aid = str(rec.get("asset_id") or "").strip()
    if not aid:
        return
    old = c.execute("SELECT taken_at, taken_src FROM assets_meta WHERE asset_id=?", (aid,)).fetchone()
    mtime = float(rec.get("mtime") or 0)
    if taken_at is None:
        if old is not None and old["taken_at"] is not None:
            taken_at, taken_src = float(old["taken_at"]), old["taken_src"] or "mtime"
        else:
            try:
                from . import media
                taken_at, taken_src = media.get_taken_timestamp(rec.get("path", ""), mtime)
            except Exception:
                taken_at, taken_src = mtime, "mtime"
    row = {
        "asset_id": aid,
        "path": str(rec.get("path") or ""),
        "filename": str(rec.get("filename") or ""),
        "mtime": mtime,
        "taken_at": float(taken_at if taken_at is not None else mtime),
        "taken_src": taken_src or "mtime",
        "size": int(rec.get("size") or 0),
        "width": int(rec.get("width") or 0),
        "height": int(rec.get("height") or 0),
        "scene": str(rec.get("scene") or ""),
        "description": str(rec.get("description") or ""),
        "objects": _as_json_list(rec.get("objects", [])),
        "text_content": str(rec.get("text_content") or ""),
        "tags": _as_json_list(rec.get("tags", [])),
        "model": str(rec.get("model") or ""),
        "prompt_version": str(rec.get("prompt_version") or ""),
        "indexed_at": str(rec.get("indexed_at") or time.strftime("%Y-%m-%dT%H:%M:%S")),
    }
    c.execute(
        "INSERT INTO assets_meta(" + ",".join(_META_COLS) + ") VALUES(" + ",".join("?" * len(_META_COLS)) + ") "
        "ON CONFLICT(asset_id) DO UPDATE SET " +
        ",".join(f"{k}=excluded.{k}" for k in _META_COLS if k != "asset_id"),
        [row[k] for k in _META_COLS],
    )
    _fts_put(c, aid, row)


def meta_upsert(rec: dict, taken_at: float | None = None, taken_src: str | None = None):
    """写入/更新一条图库元数据索引（并同步 FTS）。拍摄时间缺省时：保留旧值，否则从 EXIF/文件时间解析。"""
    with _conn() as c:
        _meta_upsert_conn(c, rec, taken_at, taken_src)


def _row_to_asset(row) -> dict:
    keys = row.keys() if hasattr(row, "keys") else []
    a = {}
    for k in _META_COLS:
        if k in keys:
            a[k] = row[k]
    for k in ("objects", "tags"):
        a[k] = _parse_list(a.get(k))
    a["is_raw"] = str(a.get("path") or "").lower().endswith(tuple(config.RAW_EXTS))
    if "q_score" in keys and row["q_score"] is not None:
        summary = ""
        try:
            summary = (json.loads(row["q_data"] or "{}") or {}).get("summary", "")
        except Exception:
            pass
        a["quality"] = {
            "overall_score": row["q_score"], "grade": row["q_grade"],
            "verdict": row["q_verdict"], "strictness": row["q_strictness"] or "", "summary": summary,
        }
    else:
        a["quality"] = None
    return a


def meta_get(asset_id: str) -> dict | None:
    try:
        with _conn() as c:
            row = c.execute("SELECT * FROM assets_meta WHERE asset_id=?", (asset_id,)).fetchone()
        if not row:
            return None
        a = _row_to_asset(row)
        a["quality"] = None
        return a
    except Exception:
        return None


def meta_get_many(asset_ids: list[str]) -> dict[str, dict]:
    if not asset_ids:
        return {}
    out = {}
    try:
        with _conn() as c:
            for i in range(0, len(asset_ids), 400):
                chunk = asset_ids[i:i + 400]
                rows = c.execute(
                    "SELECT * FROM assets_meta WHERE asset_id IN (" + ",".join("?" * len(chunk)) + ")",
                    chunk,
                ).fetchall()
                for r in rows:
                    a = _row_to_asset(r)
                    a["quality"] = None
                    out[a["asset_id"]] = a
    except Exception:
        pass
    return out


def meta_all_ids() -> list[str]:
    try:
        with _conn() as c:
            return [r[0] for r in c.execute("SELECT asset_id FROM assets_meta").fetchall()]
    except Exception:
        return []


def meta_count() -> int:
    try:
        with _conn() as c:
            return int(c.execute("SELECT COUNT(*) FROM assets_meta").fetchone()[0])
    except Exception:
        return 0


def meta_delete(asset_ids: list[str]):
    if not asset_ids:
        return
    try:
        with _conn() as c:
            for i in range(0, len(asset_ids), 400):
                chunk = asset_ids[i:i + 400]
                ph = ",".join("?" * len(chunk))
                c.execute(f"DELETE FROM assets_meta WHERE asset_id IN ({ph})", chunk)
                c.execute(f"DELETE FROM preset_results WHERE asset_id IN ({ph})", chunk)
                try:
                    c.execute(f"DELETE FROM assets_fts WHERE asset_id IN ({ph})", chunk)
                except Exception:
                    pass
    except Exception:
        pass


def sync_meta_rows(rows: list[dict]):
    """把 LanceDB 现有记录对账进 SQLite 索引（启动时补齐旧数据/外部 CLI 写入；单事务批量写入）。"""
    incoming = {r["asset_id"]: r for r in rows if r.get("asset_id")}
    with _conn() as c:
        existing = {r[0] for r in c.execute("SELECT asset_id FROM assets_meta").fetchall()}
        stale = list(existing - set(incoming))
        for i in range(0, len(stale), 400):
            chunk = stale[i:i + 400]
            ph = ",".join("?" * len(chunk))
            c.execute(f"DELETE FROM assets_meta WHERE asset_id IN ({ph})", chunk)
            c.execute(f"DELETE FROM preset_results WHERE asset_id IN ({ph})", chunk)
            try:
                c.execute(f"DELETE FROM assets_fts WHERE asset_id IN ({ph})", chunk)
            except Exception:
                pass
        for aid, r in incoming.items():
            if aid not in existing:
                _meta_upsert_conn(c, r)
    # FTS 数量与实际不一致时重建（例如旧库刚建立索引）
    try:
        with _conn() as c:
            mc = int(c.execute("SELECT COUNT(*) FROM assets_meta").fetchone()[0])
            try:
                fc = int(c.execute("SELECT COUNT(*) FROM assets_fts").fetchone()[0])
            except Exception:
                fc = -1
        if fc != mc:
            rebuild_fts()
    except Exception:
        pass


def keyword_match_ids(query: str, limit: int = 500) -> list[str]:
    """按关键词匹配资产（中文 ≥3 字走 FTS5 trigram，短词走 LIKE），返回 asset_id 列表。"""
    terms = [t.strip() for t in re.split(r"[\s,，、;；]+", (query or "").strip()) if t.strip()]
    if not terms:
        return []
    terms = terms[:8]

    def _run(use_fts: bool):
        clauses, params = [], []
        for term in terms:
            if use_fts and len(term) >= 3:
                clauses.append("m.asset_id IN (SELECT asset_id FROM assets_fts WHERE assets_fts MATCH ?)")
                params.append('"' + term.replace('"', '""') + '"')
            else:
                like = f"%{term}%"
                clauses.append("(m.scene LIKE ? ESCAPE '\\' OR m.description LIKE ? ESCAPE '\\' "
                               "OR m.objects LIKE ? ESCAPE '\\' OR m.tags LIKE ? ESCAPE '\\' "
                               "OR m.text_content LIKE ? ESCAPE '\\' OR m.filename LIKE ? ESCAPE '\\')")
                params += [like] * 6
        sql = ("SELECT m.asset_id FROM assets_meta m WHERE (" + " OR ".join(clauses) + ") "
               "ORDER BY m.taken_at DESC LIMIT ?")
        with _conn() as c:
            return [r[0] for r in c.execute(sql, params + [int(limit)]).fetchall()]

    try:
        return _run(use_fts=True)
    except Exception:
        try:
            return _run(use_fts=False)
        except Exception:
            return []


def _month_range(year_month: str) -> tuple[float, float] | None:
    m = re.match(r"^(\d{4})-(\d{2})$", (year_month or "").strip())
    if not m:
        return None
    y, mo = int(m.group(1)), int(m.group(2))
    if not (1990 <= y <= 2100 and 1 <= mo <= 12):
        return None
    start = time.mktime((y, mo, 1, 0, 0, 0, 0, 0, -1))
    if mo == 12:
        end = time.mktime((y + 1, 1, 1, 0, 0, 0, 0, 0, -1))
    else:
        end = time.mktime((y, mo + 1, 1, 0, 0, 0, 0, 0, -1))
    return start, end


def _build_where(quality: str = "all", year_month: str = "", q: str = "") -> tuple[str, list]:
    conds, params = [], []
    if quality in ("好片", "一般", "废片"):
        conds.append("q.verdict = ?")
        params.append(quality)
    elif quality == "none":
        conds.append("q.asset_id IS NULL")
    rng = _month_range(year_month)
    if rng:
        conds.append("m.taken_at >= ? AND m.taken_at < ?")
        params += [rng[0], rng[1]]
    if (q or "").strip():
        ids = keyword_match_ids(q.strip(), limit=5000)
        if not ids:
            return "1=0", []
        conds.append("m.asset_id IN (" + ",".join("?" * len(ids)) + ")")
        params += ids
    return (" AND ".join(conds) if conds else "1=1"), params


def meta_list(limit: int = 60, offset: int = 0, sort: str = "taken_desc", quality: str = "all",
              year_month: str = "", q: str = "") -> tuple[list[dict], int]:
    """图库分页查询：返回 (当前页资产列表, 符合条件总数)。"""
    where, params = _build_where(quality, year_month, q)
    order = _SORTS.get(sort, _SORTS["taken_desc"])
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    base = (
        f"FROM assets_meta m LEFT JOIN asset_quality q ON q.asset_id = m.asset_id WHERE {where}"
    )
    with _conn() as c:
        total = int(c.execute("SELECT COUNT(*) " + base, params).fetchone()[0])
        rows = c.execute(
            f"SELECT {_META_SELECT}, q.score AS q_score, q.grade AS q_grade, q.verdict AS q_verdict, "
            f"q.strictness AS q_strictness, q.data AS q_data {base} ORDER BY {order} LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()
    return [_row_to_asset(r) for r in rows], total


def gallery_ids(quality: str = "all", year_month: str = "", q: str = "", sort: str = "taken_desc") -> list[str]:
    where, params = _build_where(quality, year_month, q)
    order = _SORTS.get(sort, _SORTS["taken_desc"])
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT m.asset_id FROM assets_meta m LEFT JOIN asset_quality q ON q.asset_id = m.asset_id "
                f"WHERE {where} ORDER BY {order}", params,
            ).fetchall()
            return [r[0] for r in rows]
    except Exception:
        return []


def timeline(quality: str = "all") -> list[dict]:
    """按年月统计图片数量（用于相册式时间轴）。"""
    where, params = _build_where(quality, "", "")
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT strftime('%Y-%m', COALESCE(m.taken_at, m.mtime, 0), 'unixepoch', 'localtime') AS ym, "
                "COUNT(*) AS n FROM assets_meta m LEFT JOIN asset_quality q ON q.asset_id = m.asset_id "
                f"WHERE {where} GROUP BY ym ORDER BY ym DESC", params,
            ).fetchall()
        return [{"ym": r["ym"], "count": int(r["n"])} for r in rows if r["ym"]]
    except Exception:
        return []


def meta_list_all(quality: str = "all") -> list[dict]:
    """（兼容旧接口）按拍摄时间倒序返回全部资产。"""
    where, params = _build_where(quality, "", "")
    try:
        with _conn() as c:
            rows = c.execute(
                f"SELECT {_META_SELECT}, q.score AS q_score, q.grade AS q_grade, q.verdict AS q_verdict, "
                f"q.strictness AS q_strictness, q.data AS q_data FROM assets_meta m "
                f"LEFT JOIN asset_quality q ON q.asset_id = m.asset_id WHERE {where} "
                "ORDER BY m.taken_at DESC, m.asset_id DESC", params,
            ).fetchall()
        return [_row_to_asset(r) for r in rows]
    except Exception:
        return []


# ---------------- 专题评审（手动集合 + 预设/自定义标准） ----------------

_SESSION_FIELDS = ["name", "preset_id", "preset_name", "preset_icon", "prompt_text", "asset_ids",
                   "status", "total", "done", "failed", "created_at", "finished_at", "error"]


def _session_row(r) -> dict:
    d = {k: r[k] for k in ["id"] + _SESSION_FIELDS if k in r.keys()}
    try:
        aids = json.loads(d.get("asset_ids") or "[]")
        d["asset_ids"] = aids if isinstance(aids, list) else []
    except Exception:
        d["asset_ids"] = []
    d["asset_count"] = len(d.get("asset_ids") or [])
    return d


def preset_session_create(s: dict):
    cols = ["id"] + _SESSION_FIELDS
    vals = [s["id"]] + [
        json.dumps(s.get("asset_ids") or [], ensure_ascii=False) if k == "asset_ids" else s.get(k)
        for k in _SESSION_FIELDS
    ]
    with _conn() as c:
        c.execute(
            f"INSERT INTO preset_sessions({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals
        )


def preset_session_update(session_id: str, **fields):
    allowed = {"status", "total", "done", "failed", "finished_at", "error", "name"}
    sets, vals = [], []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            vals.append(v)
    if not sets:
        return
    try:
        with _conn() as c:
            c.execute(f"UPDATE preset_sessions SET {','.join(sets)} WHERE id=?", vals + [session_id])
    except Exception:
        pass


def preset_session_get(session_id: str) -> dict | None:
    try:
        with _conn() as c:
            r = c.execute("SELECT * FROM preset_sessions WHERE id=?", (session_id,)).fetchone()
        return _session_row(r) if r else None
    except Exception:
        return None


def preset_sessions_list(limit: int = 50) -> list[dict]:
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT * FROM preset_sessions ORDER BY created_at DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [_session_row(r) for r in rows]
    except Exception:
        return []


def preset_session_delete(session_id: str):
    with _conn() as c:
        c.execute("DELETE FROM preset_results WHERE session_id=?", (session_id,))
        c.execute("DELETE FROM preset_sessions WHERE id=?", (session_id,))


def preset_result_save(session_id: str, asset_id: str, score: float, verdict: str, result: dict):
    with _conn() as c:
        c.execute(
            "INSERT INTO preset_results(session_id, asset_id, score, verdict, result, evaluated_at) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(session_id, asset_id) DO UPDATE SET "
            "score=excluded.score, verdict=excluded.verdict, result=excluded.result, evaluated_at=excluded.evaluated_at",
            (session_id, asset_id, float(score), str(verdict),
             json.dumps(result, ensure_ascii=False), time.time()),
        )


def preset_results_session(session_id: str) -> tuple[list[dict], int]:
    """某次专题评审的结果（按专题分降序），含资产缩略/描述信息。返回 (items, total)。"""
    base = (
        f"FROM preset_results r JOIN assets_meta m ON m.asset_id = r.asset_id "
        f"LEFT JOIN asset_quality q ON q.asset_id = m.asset_id WHERE r.session_id = ?"
    )
    try:
        with _conn() as c:
            total = int(c.execute("SELECT COUNT(*) " + base, (session_id,)).fetchone()[0])
            rows = c.execute(
                f"SELECT {_META_SELECT}, r.score AS p_score, r.verdict AS p_verdict, r.result AS p_result, "
                f"r.evaluated_at AS p_evaluated_at, q.score AS q_score, q.grade AS q_grade, "
                f"q.verdict AS q_verdict, q.strictness AS q_strictness, q.data AS q_data {base} "
                "ORDER BY r.score DESC, r.evaluated_at ASC", (session_id,),
            ).fetchall()
        out = []
        for r in rows:
            a = _row_to_asset(r)
            try:
                res = json.loads(r["p_result"] or "{}")
            except Exception:
                res = {}
            a["preset_result"] = res
            a["preset_score"] = r["p_score"]
            a["preset_verdict"] = r["p_verdict"]
            a["preset_evaluated_at"] = r["p_evaluated_at"]
            out.append(a)
        return out, total
    except Exception:
        return [], 0


def preset_results_asset(asset_id: str) -> list[dict]:
    """某张图片在历次专题评审中的结果（最新在前）。"""
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT r.session_id, r.score, r.verdict, r.result, r.evaluated_at, "
                "s.name AS s_name, s.preset_id, s.preset_name, s.preset_icon, s.prompt_text, s.created_at "
                "FROM preset_results r JOIN preset_sessions s ON s.id = r.session_id "
                "WHERE r.asset_id = ? ORDER BY r.evaluated_at DESC", (asset_id,),
            ).fetchall()
        out = []
        for r in rows:
            try:
                res = json.loads(r["result"] or "{}")
            except Exception:
                res = {}
            out.append({
                "session_id": r["session_id"], "session_name": r["s_name"],
                "preset_id": r["preset_id"], "preset_name": r["preset_name"], "preset_icon": r["preset_icon"],
                "prompt_text": r["prompt_text"], "score": r["score"], "verdict": r["verdict"],
                "result": res, "evaluated_at": r["evaluated_at"],
            })
        return out
    except Exception:
        return []


def reset_interrupted_preset_sessions():
    try:
        with _conn() as c:
            c.execute(
                "UPDATE preset_sessions SET status='error', error='应用退出导致中断', finished_at=? "
                "WHERE status IN ('queued','running')", (time.time(),),
            )
    except Exception:
        pass
