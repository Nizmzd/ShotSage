# -*- coding: utf-8 -*-
"""后台导入任务队列：多个导入任务按提交顺序排队、逐个处理；支持取消与删除任务记录。"""
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from . import appdb, config, pipeline, presets, quality, store

_COND = threading.Condition()
_QUEUE: deque[str] = deque()
_JOBS: dict[str, dict[str, Any]] = {}
_WORKER_STARTED = False


def _log(job: dict, msg: str):
    job["logs"].append(msg)
    if len(job["logs"]) > 300:
        del job["logs"][:-300]


def _public(job: dict) -> dict[str, Any]:
    return {
        "id": job["id"], "dir": job["dir"], "status": job["status"], "kind": job.get("kind", "import"),
        "total": job["total"], "done": job["done"], "failed": job["failed"],
        "skipped": job.get("skipped", 0), "current": job.get("current", ""),
        "logs": job["logs"][-60:], "errors": job["errors"][-10:],
        "started_at": job.get("started_at"), "updated_at": job.get("updated_at"),
        "finished_at": job.get("finished_at"),
    }


def get_job(job_id: str) -> dict | None:
    j = _JOBS.get(job_id)
    if j:
        return _public(j)
    return appdb.get_job(job_id)


def active_jobs() -> list[dict]:
    with _COND:
        return [_public(j) for j in _JOBS.values() if j["status"] in ("queued", "running")]


def list_jobs(limit: int = 30) -> list[dict]:
    """活跃任务（含日志） + 历史任务（来自 SQLite）合并，按开始时间倒序。"""
    live = list(_JOBS.values())
    live_ids = {j["id"] for j in live}
    out = [_public(j) for j in live]
    for r in appdb.recent_jobs(limit=limit):
        if r["id"] in live_ids:
            continue
        r = dict(r)
        r["logs"] = []
        r["errors"] = []
        r["skipped"] = 0
        r["current"] = ""
        r.setdefault("kind", "import")
        out.append(r)
    out.sort(key=lambda x: x.get("started_at") or 0, reverse=True)
    return out[:limit]


def _execute_quality(job: dict):
    """批量质量评估任务：对缺少评估的图片（或指定 asset_ids）逐张跑摄影师视角评估。"""
    job["status"] = "running"
    job["updated_at"] = time.time()
    appdb.save_job(job)
    try:
        qmap = appdb.quality_map()
        targets = job.get("target_ids")
        if targets:
            mmap = appdb.meta_get_many(list(targets))
            assets = [mmap[i] for i in targets if i in mmap]
        elif job.get("force"):
            assets = appdb.meta_list_all()
        else:
            missing = [aid for aid in appdb.meta_all_ids() if aid not in qmap]
            mmap = appdb.meta_get_many(missing)
            assets = [mmap[i] for i in missing if i in mmap]
        if not assets:
            job["status"] = "done"
            job["total"] = 0
            _log(job, "没有需要质量评估的图片")
            job["finished_at"] = time.time()
            appdb.save_job(job)
            return
        job["total"] = len(assets)
        for i, a in enumerate(assets, 1):
            if job.get("cancel"):
                job["status"] = "cancelled"
                _log(job, f"已取消（已评估 {job['done']}/{job['total']}）")
                break
            job["current"] = a.get("filename", "")
            job["updated_at"] = time.time()
            t0 = time.time()
            try:
                q = quality.assess_asset(a)
                job["done"] = i
                _log(job, f"[{i}/{len(assets)}] ✓ {a.get('filename','')} · {q['overall_score']}分 {q['grade']}级 {q['verdict']} · {time.time()-t0:.1f}s")
            except Exception as e:
                job["done"] = i
                job["failed"] = job.get("failed", 0) + 1
                job["errors"].append({"file": a.get("filename", ""), "error": str(e)[:300]})
                _log(job, f"[{i}/{len(assets)}] ✗ {a.get('filename','')} · {e}")
            job["updated_at"] = time.time()
        if job["status"] == "running":
            job["status"] = "done"
            job["finished_at"] = time.time()
            _log(job, f"质量评估完成：共 {job['total']} 张，失败 {job['failed']}")
        elif not job.get("finished_at"):
            job["finished_at"] = time.time()
        appdb.save_job(job)
    except Exception as e:
        job["status"] = "error"
        job["errors"].append({"file": "", "error": str(e)[:500]})
        _log(job, f"质量评估任务失败: {e}")
        job["finished_at"] = time.time()
        try:
            appdb.save_job(job)
        except Exception:
            pass
    finally:
        job["current"] = ""
        job["updated_at"] = time.time()


def _execute_preset(job: dict):
    """专题评审任务：对某次会话集合里的图片按预设/自定义标准逐张评估，结果写入 preset_results。"""
    job["status"] = "running"
    job["updated_at"] = time.time()
    appdb.save_job(job)
    sid = job.get("session_id")
    try:
        sess = appdb.preset_session_get(sid)
        if not sess:
            raise RuntimeError("专题评审会话不存在")
        aids = sess.get("asset_ids") or []
        preset_id = sess.get("preset_id") or "custom"
        prompt_text = sess.get("prompt_text") or ""
        job["total"] = len(aids)
        appdb.preset_session_update(sid, status="running", total=len(aids), done=0, failed=0)
        if not aids:
            job["status"] = "done"
            _log(job, "集合里没有需要评审的图片")
            job["finished_at"] = time.time()
            appdb.preset_session_update(sid, status="done", finished_at=job["finished_at"])
            appdb.save_job(job)
            return
        metas = appdb.meta_get_many(aids)
        for i, aid in enumerate(aids, 1):
            if job.get("cancel"):
                job["status"] = "cancelled"
                _log(job, f"已取消（已评审 {job['done']}/{job['total']}）")
                break
            a = metas.get(aid)
            job["current"] = (a or {}).get("filename", aid)
            job["updated_at"] = time.time()
            t0 = time.time()
            try:
                if not a:
                    raise FileNotFoundError("资产记录不存在（可能已被移除）")
                res = presets.evaluate_asset(a, preset_id, prompt_text)
                appdb.preset_result_save(sid, aid, res["overall_score"], res["verdict"], res)
                job["done"] = i
                _log(job, f"[{i}/{len(aids)}] ✓ {a.get('filename', '')} · {res['overall_score']}分 {res['verdict']} · {time.time()-t0:.1f}s")
            except Exception as e:
                job["done"] = i
                job["failed"] = job.get("failed", 0) + 1
                job["errors"].append({"file": (a or {}).get("filename", aid), "error": str(e)[:300]})
                _log(job, f"[{i}/{len(aids)}] ✗ {(a or {}).get('filename', aid)} · {str(e)[:160]}")
            appdb.preset_session_update(sid, done=job["done"], failed=job["failed"])
            job["updated_at"] = time.time()
        if job["status"] == "running":
            job["status"] = "done"
            job["finished_at"] = time.time()
            _log(job, f"专题评审完成：共 {job['total']} 张，失败 {job['failed']}")
        elif not job.get("finished_at"):
            job["finished_at"] = time.time()
        err = ""
        if job.get("failed"):
            err = "；".join(str(e.get("error")) for e in job["errors"][-2:])[:300]
        appdb.preset_session_update(sid, status=job["status"], done=job["done"], failed=job["failed"],
                                    finished_at=job["finished_at"], error=err or None)
        appdb.save_job(job)
    except Exception as e:
        job["status"] = "error"
        job["errors"].append({"file": "", "error": str(e)[:500]})
        _log(job, f"专题评审任务失败: {e}")
        job["finished_at"] = time.time()
        try:
            appdb.preset_session_update(sid, status="error", error=str(e)[:300], finished_at=job["finished_at"])
            appdb.save_job(job)
        except Exception:
            pass
    finally:
        job["current"] = ""
        job["updated_at"] = time.time()


def _execute(job: dict):
    if job.get("kind") == "quality":
        return _execute_quality(job)
    if job.get("kind") == "preset":
        return _execute_preset(job)
    job["status"] = "running"
    job["updated_at"] = time.time()
    appdb.save_job(job)
    root = Path(job["dir"])
    try:
        if root.is_file():
            files = [root] if root.suffix.lower() in config.IMAGE_EXTS else []
        else:
            files = pipeline.iter_images(root)
        if not files:
            job["status"] = "done"
            _log(job, "目录里没有找到支持的图片（jpg/jpeg/png/webp/bmp / 相机 RAW）")
            job["finished_at"] = time.time()
            appdb.save_job(job)
            return
        job["total"] = len(files)
        for i, f in enumerate(files, 1):
            if job.get("cancel"):
                job["status"] = "cancelled"
                _log(job, f"已取消（已处理 {job['done']}/{job['total']}）")
                break
            job["current"] = f.name
            job["updated_at"] = time.time()
            if job.get("skip_existing", True):
                aid = store.asset_id_for(f)
                if aid in store.existing_ids():
                    job["done"] = i
                    job["skipped"] = job.get("skipped", 0) + 1
                    _log(job, f"[{i}/{len(files)}] 跳过（已入库） {f.name}")
                    continue
            t0 = time.time()
            try:
                row = pipeline.ingest_file(f)
                qinfo = ""
                try:
                    # 附加步骤：内容识别完成后立即做「摄影师视角」质量评估
                    q = quality.assess_asset(row)
                    qinfo = f" · 质量 {q['overall_score']}分 {q['grade']}级 {q['verdict']}"
                except Exception as qe:
                    _log(job, f"    ⚠ 质量评估失败（不影响入库）: {str(qe)[:160]}")
                job["done"] = i
                _log(job, f"[{i}/{len(files)}] ✓ {f.name} · {row['scene']} · {time.time()-t0:.1f}s{qinfo}")
            except Exception as e:
                job["done"] = i
                job["failed"] = job.get("failed", 0) + 1
                job["errors"].append({"file": f.name, "error": str(e)[:300]})
                _log(job, f"[{i}/{len(files)}] ✗ {f.name} · {e}")
            job["updated_at"] = time.time()
        if job["status"] == "running":
            job["status"] = "done"
            job["finished_at"] = time.time()
            _log(job, f"任务完成：共 {job['total']} 张，跳过 {job.get('skipped',0)}，失败 {job['failed']}")
        elif not job.get("finished_at"):
            job["finished_at"] = time.time()
        appdb.save_job(job)
    except Exception as e:
        job["status"] = "error"
        job["errors"].append({"file": "", "error": str(e)[:500]})
        _log(job, f"任务失败: {e}")
        job["finished_at"] = time.time()
        try:
            appdb.save_job(job)
        except Exception:
            pass
    finally:
        job["current"] = ""
        job["updated_at"] = time.time()


def _worker_loop():
    while True:
        with _COND:
            while not _QUEUE:
                _COND.wait()
            jid = _QUEUE.popleft()
        job = _JOBS.get(jid)
        if job and job["status"] == "queued":
            try:
                _execute(job)
            except Exception:
                pass


def _ensure_worker():
    global _WORKER_STARTED
    if _WORKER_STARTED:
        return
    threading.Thread(target=_worker_loop, daemon=True).start()
    _WORKER_STARTED = True


def start_import(root: Path, skip_existing: bool = True) -> dict:
    """创建一个排队任务并返回；同一目录已有排队/进行中任务时拒绝重复提交。"""
    root = Path(root).resolve()
    with _COND:
        for j in _JOBS.values():
            if (j.get("kind", "import") == "import" and j["status"] in ("queued", "running")
                    and j["dir"] == str(root)):
                return {"error": "该文件夹已在任务队列中（排队或进行中）", "job_id": j["id"]}
        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id, "dir": str(root), "status": "queued", "kind": "import", "skip_existing": skip_existing,
            "total": 0, "done": 0, "failed": 0, "skipped": 0, "current": "",
            "logs": [], "errors": [],
            "started_at": time.time(), "updated_at": time.time(), "finished_at": None,
        }
        _JOBS[job_id] = job
        _log(job, f"已加入队列：{root}")
        _QUEUE.append(job_id)
        _ensure_worker()
        appdb.save_job(job)
        _COND.notify()
        return _public(job)


def start_quality_job(target_ids: list[str] | None = None, force: bool = False) -> dict:
    """排队一个「摄影师视角」质量评估任务。target_ids=None 表示全部缺少评估图片（或 force 全部）。"""
    with _COND:
        for j in _JOBS.values():
            if j.get("kind") == "quality" and j["status"] in ("queued", "running"):
                return {"error": "已有质量评估任务在排队/进行中", "job_id": j["id"]}
        job_id = uuid.uuid4().hex[:12]
        label = "质量评估任务 · 全部未评测图片" if not target_ids else f"质量评估任务 · 指定 {len(target_ids)} 张"
        job = {
            "id": job_id, "dir": label, "status": "queued", "kind": "quality",
            "target_ids": list(target_ids) if target_ids else None, "force": bool(force),
            "total": 0, "done": 0, "failed": 0, "skipped": 0, "current": "",
            "logs": [], "errors": [],
            "started_at": time.time(), "updated_at": time.time(), "finished_at": None,
        }
        _JOBS[job_id] = job
        _log(job, f"已加入队列：{label}")
        _QUEUE.append(job_id)
        _ensure_worker()
        appdb.save_job(job)
        _COND.notify()
        return _public(job)


def start_preset_job(session: dict) -> dict:
    """排队一个「专题评审」任务（手动集合评估；同一集合不重复入队）。"""
    sid = session["id"]
    with _COND:
        for j in _JOBS.values():
            if j.get("kind") == "preset" and j.get("session_id") == sid and j["status"] in ("queued", "running"):
                return {"error": "该专题评审集合已在排队/进行中", "job_id": j["id"]}
        job_id = uuid.uuid4().hex[:12]
        label = f"专题评审 · {session.get('preset_name', '')} · {session.get('name', '')}"
        job = {
            "id": job_id, "dir": label, "status": "queued", "kind": "preset", "session_id": sid,
            "total": len(session.get("asset_ids") or []), "done": 0, "failed": 0, "skipped": 0,
            "current": "", "logs": [], "errors": [],
            "started_at": time.time(), "updated_at": time.time(), "finished_at": None,
        }
        _JOBS[job_id] = job
        _log(job, f"已加入队列：{label}")
        _QUEUE.append(job_id)
        _ensure_worker()
        appdb.save_job(job)
        _COND.notify()
        return _public(job)


def cancel_preset_session_job(session_id: str) -> bool:
    with _COND:
        for j in _JOBS.values():
            if j.get("kind") == "preset" and j.get("session_id") == session_id and j["status"] in ("queued", "running"):
                jid = j["id"]
                break
        else:
            return False
    return cancel_job(jid)


def cancel_job(job_id: str) -> bool:
    with _COND:
        job = _JOBS.get(job_id)
        if not job:
            return False
        if job["status"] == "queued":
            try:
                _QUEUE.remove(job_id)
            except ValueError:
                pass
            job["status"] = "cancelled"
            job["finished_at"] = time.time()
            _log(job, "已取消（排队中）")
            if job.get("kind") == "preset" and job.get("session_id"):
                try:
                    appdb.preset_session_update(job["session_id"], status="cancelled",
                                                done=job.get("done", 0), failed=job.get("failed", 0),
                                                finished_at=job["finished_at"])
                except Exception:
                    pass
            appdb.save_job(job)
            return True
        if job["status"] == "running":
            job["cancel"] = True
            _log(job, "正在取消…（当前图片处理完后停止）")
            return True
    return False


def delete_job(job_id: str) -> tuple[bool, str]:
    with _COND:
        job = _JOBS.get(job_id)
        if job and job["status"] in ("queued", "running"):
            return False, "任务正在排队/进行中，请先取消再删除"
        _JOBS.pop(job_id, None)
    try:
        appdb.delete_job(job_id)
    except Exception:
        pass
    return True, ""


# 启动时把上次进程退出导致的中断任务标为 error
try:
    appdb.reset_interrupted_jobs()
    appdb.reset_interrupted_preset_sessions()
except Exception:
    pass
