# -*- coding: utf-8 -*-
"""ShotSage 本地后端 API（FastAPI）：检索、图库、导入队列、导出、删除、RAW 支持、设置、静态前端。"""
import csv
import json
import os
import shutil
import string
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import appdb, config, hardware, jobs, media, model_setup, models_client, pipeline, presets, quality, store

app = FastAPI(title=config.APP_NAME, version=config.APP_VERSION)

_META_SYNC_DONE = threading.Event()
_META_SYNC_LOCK = threading.Lock()


def _meta_ready_guard(timeout: float = 30.0):
    """等启动时的 SQLite 元数据索引对账完成（避免首次请求查到空表）。"""
    if not _META_SYNC_DONE.is_set():
        _META_SYNC_DONE.wait(timeout)


def _sync_meta_from_lancedb():
    """启动时把 LanceDB 已有记录对账进 SQLite 图库索引（一次性迁移旧数据）。"""
    try:
        n_lance = store.get_table().count_rows()
        if appdb.meta_count() != n_lance:
            rows = store.list_assets()
            appdb.sync_meta_rows(rows)
    except Exception:
        import traceback
        try:
            with _ERR_LOG.open("a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] meta sync failed\n")
                f.write(traceback.format_exc() + "\n")
        except Exception:
            pass
    finally:
        _META_SYNC_DONE.set()


threading.Thread(target=_sync_meta_from_lancedb, daemon=True, name="meta-sync").start()


def _asset_count() -> int:
    _meta_ready_guard()
    return appdb.meta_count()

_THUMB_SEM = threading.BoundedSemaphore(4)
_THUMB_LOCKS: dict[str, threading.Lock] = {}
_THUMB_LOCKS_GUARD = threading.Lock()
_ERR_LOG = config.LOGS_DIR / "app.log"


def _file_lock(key: str) -> threading.Lock:
    with _THUMB_LOCKS_GUARD:
        lk = _THUMB_LOCKS.get(key)
        if lk is None:
            lk = threading.Lock()
            _THUMB_LOCKS[key] = lk
        return lk


@app.middleware("http")
async def _log_unhandled(request, call_next):
    try:
        return await call_next(request)
    except Exception:
        import traceback
        try:
            with _ERR_LOG.open("a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {request.method} {request.url.path}\n")
                f.write(traceback.format_exc() + "\n")
        except Exception:
            pass
        raise


WEB = config.WEB_DIR
if WEB.exists():
    app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


def _find_asset(asset_id: str) -> dict | None:
    _meta_ready_guard()
    a = appdb.meta_get(asset_id)
    if a is None:
        # 兼容：旧库索引尚未同步完成时兜底
        a = next((dict(x) for x in store.list_assets() if x["asset_id"] == asset_id), None)
    return a


def _decorate(a: dict) -> dict:
    a["is_raw"] = Path(a.get("path", "")).suffix.lower() in config.RAW_EXTS
    a["thumb_url"] = f"/api/asset/{a['asset_id']}/thumb"
    a["file_url"] = f"/api/asset/{a['asset_id']}/file"
    return a


def _quality_brief(q: dict | None) -> dict | None:
    if not q:
        return None
    return {
        "overall_score": q.get("overall_score"), "grade": q.get("grade"), "verdict": q.get("verdict"),
        "summary": q.get("summary", ""), "strictness": q.get("strictness", ""),
    }


def _attach_quality_brief(rows: list[dict]) -> list[dict]:
    need = [r["asset_id"] for r in rows if not r.get("quality")]
    briefs = appdb.quality_briefs(need) if need else {}
    for r in rows:
        if not r.get("quality"):
            r["quality"] = briefs.get(r.get("asset_id"))
    return rows


def _purge_cached_files(asset_id: str):
    for folder in (config.THUMB_DIR, config.PREVIEW_DIR):
        try:
            for p in folder.glob(f"{asset_id}_*"):
                try:
                    p.unlink(missing_ok=True)
                except Exception:
                    pass
        except Exception:
            pass


# ---------------- 基础 ----------------

@app.get("/api/ping")
def ping():
    """非阻塞存活探测：启动器/前端用它判断后端是否已就绪（不触碰模型）。"""
    return {"ok": True, "app": config.APP_NAME, "version": config.APP_VERSION}


@app.get("/health")
def health():
    return {
        "app": config.APP_NAME,
        "vl_ready": models_client.vl_ready(),
        "emb_ready": models_client.emb_ready(),
        "assets": _asset_count(),
        "version": config.APP_VERSION,
    }


@app.get("/api/status")
def status():
    active = jobs.active_jobs()
    return {
        "app": config.APP_NAME,
        "version": config.APP_VERSION,
        "vl_ready": models_client.vl_ready(),
        "emb_ready": models_client.emb_ready(),
        "models_installed": model_setup.models_present(),
        "assets": _asset_count(),
        "prompt_version": config.PROMPT_VERSION,
        "quality_prompt_version": config.QUALITY_PROMPT_VERSION,
        "quality_strictness": appdb.get_setting("quality_strictness", config.QUALITY_DEFAULT_STRICTNESS),
        "quality_summary": appdb.quality_summary(),
        "max_side": config.MAX_SIDE,
        "vl_model": config.VL_MODEL,
        "emb_model": config.EMB_MODEL,
        "paths": {
            "root": str(config.ROOT),
            "data": str(config.DATA_DIR),
            "samples": str(config.SAMPLE_DIR),
            "exports": str(config.EXPORT_DIR),
            "lancedb": str(config.LANCE_DIR),
        },
        "active_jobs": len(active),
        "job": active[0] if active else None,
    }


# ---------------- 专题评审（手动集合 + 摄影门类预设 / 自定义标准） ----------------

@app.get("/api/presets")
def api_presets():
    return {
        "presets": presets.list_presets(),
        "verdicts": presets.VERDICT_LABELS,
        "thresholds": {"recommend": presets.RECOMMEND_MIN, "ok": presets.OK_MIN},
    }


class PresetSessionReq(BaseModel):
    preset_id: str = "custom"
    name: str = ""
    prompt: str = ""
    asset_ids: list[str]


@app.post("/api/preset/sessions")
def api_preset_session_create(req: PresetSessionReq):
    """创建一次专题评审会话并加入后台任务队列（只在用户手动触发时运行）。"""
    _meta_ready_guard()
    ids = list(dict.fromkeys([str(x) for x in req.asset_ids if str(x).strip()]))
    if not ids:
        raise HTTPException(status_code=400, detail="请先在图库勾选要评审的照片")
    mmap = appdb.meta_get_many(ids)
    ids = [i for i in ids if i in mmap]
    if not ids:
        raise HTTPException(status_code=404, detail="所选照片不存在")
    custom_name = (req.name or "").strip()[:60]
    if req.preset_id == "custom":
        prompt_text = (req.prompt or "").strip()
        if len(prompt_text) < 4:
            raise HTTPException(status_code=422, detail="请填写自定义评审标准（自然语言，至少几个字）")
        prompt_text = prompt_text[:2000]
        preset_id, preset_name, icon = "custom", "自定义标准", "✨"
    else:
        p = presets.get_preset(req.preset_id)
        if not p:
            raise HTTPException(status_code=404, detail="未知的专题预设")
        preset_id, preset_name, icon, prompt_text = p["id"], p["name"], p["icon"], ""
    sid = uuid.uuid4().hex[:12]
    name = custom_name or f"{preset_name} · {time.strftime('%m-%d %H:%M')}"
    sess = {
        "id": sid, "name": name, "preset_id": preset_id, "preset_name": preset_name,
        "preset_icon": icon, "prompt_text": prompt_text, "asset_ids": ids,
        "status": "queued", "total": len(ids), "done": 0, "failed": 0,
        "created_at": time.time(), "finished_at": None, "error": "",
    }
    appdb.preset_session_create(sess)
    job = jobs.start_preset_job(sess)
    if isinstance(job, dict) and job.get("error"):
        raise HTTPException(status_code=409, detail=job["error"])
    return {"session": appdb.preset_session_get(sid), "job": job}


@app.get("/api/preset/sessions")
def api_preset_sessions(limit: int = 50):
    return {"sessions": appdb.preset_sessions_list(limit=min(max(int(limit), 1), 200))}


@app.get("/api/preset/sessions/{session_id}")
def api_preset_session_detail(session_id: str):
    s = appdb.preset_session_get(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="专题评审会话不存在")
    items, total = appdb.preset_results_session(session_id)
    items = [_decorate(a) for a in items]
    return {"session": s, "results": items, "total": total}


@app.post("/api/preset/sessions/{session_id}/cancel")
def api_preset_session_cancel(session_id: str):
    s = appdb.preset_session_get(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="专题评审会话不存在")
    ok = jobs.cancel_preset_session_job(session_id)
    if not ok and s.get("status") in ("queued", "running"):
        # 任务已不在内存队列（例如历史中断残留）时直接标记取消，避免会话一直卡在进行中
        appdb.preset_session_update(session_id, status="cancelled", finished_at=time.time())
        ok = True
    return {"ok": ok, "session": appdb.preset_session_get(session_id)}


@app.delete("/api/preset/sessions/{session_id}")
def api_preset_session_delete(session_id: str):
    s = appdb.preset_session_get(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="专题评审会话不存在")
    if s.get("status") in ("queued", "running"):
        raise HTTPException(status_code=409, detail="专题评审正在进行中，请先取消再删除")
    appdb.preset_session_delete(session_id)
    return {"ok": True}


@app.get("/api/preset/asset/{asset_id}")
def api_preset_asset(asset_id: str):
    return {"results": appdb.preset_results_asset(asset_id)}


# ---------------- 模型准备向导（首次使用下载 / 导入模型） ----------------

@app.get("/api/setup/status")
def api_setup_status():
    return model_setup.setup_status()


class SetupStartReq(BaseModel):
    source: str = "modelscope"
    base_url: str = ""
    source_dir: str = ""
    accept_license: bool = False


@app.post("/api/setup/start")
def api_setup_start(req: SetupStartReq):
    r = model_setup.start_task(req.source, req.base_url, req.source_dir, req.accept_license)
    if not r.get("ok"):
        raise HTTPException(status_code=400, detail=r.get("error") or "启动模型准备任务失败")
    return {"ok": True, "task": r.get("task")}


@app.post("/api/setup/cancel")
def api_setup_cancel():
    return {"ok": model_setup.cancel_task(), "task": model_setup.task_snapshot()}


# ---------------- 模型与性能（硬件 / 模型清单 / 运行档位） ----------------

@app.get("/api/system")
def api_system():
    hw = hardware.detect_hardware()
    mode = appdb.get_setting("compute_mode", config.DEFAULT_COMPUTE_MODE)
    if mode not in hardware.COMPUTE_MODES:
        mode = config.DEFAULT_COMPUTE_MODE
    runtime = hardware.read_runtime_info()
    profiles = {}
    for m in hardware.COMPUTE_MODES:
        profiles[m] = hardware.choose_profile(m, hw)
    applied_setting = (runtime or {}).get("setting")
    return {
        "app": config.APP_NAME,
        "brand": config.APP_BRAND,
        "version": config.APP_VERSION,
        "hardware": hw,
        "vram": hardware.vram_status(),
        "compute_mode": mode,
        "compute_modes": hardware.COMPUTE_MODES,
        "profiles": profiles,
        "runtime": runtime,
        "restart_needed": bool(runtime and applied_setting and applied_setting != mode),
        "models": hardware.model_catalog(),
        "runtimes": [
            {"name": "llama.cpp", "role": "本地模型推理引擎（CUDA + CPU 动态后端）", "note": "离线运行，不联网"},
            {"name": "FastAPI + LanceDB + SQLite", "role": "本地服务、向量检索、设置与任务队列"},
        ],
        "max_side": config.MAX_SIDE,
    }


# ---------------- 图库 / 检索 ----------------

@app.get("/api/assets")
def assets():
    """（兼容旧接口）返回全部资产；前端图库使用分页接口 /api/gallery/assets。"""
    _meta_ready_guard()
    rows = [_decorate(r) for r in appdb.meta_list_all()]
    return _attach_quality_brief(rows)


@app.get("/api/gallery/assets")
def gallery_assets(limit: int = Query(60, ge=1, le=200), offset: int = Query(0, ge=0),
                   sort: str = "taken_desc", quality: str = "all", year_month: str = "", q: str = ""):
    """图库分页接口：按拍摄时间/入库时间/质量分/文件名排序，支持质量、年月、关键词筛选。"""
    _meta_ready_guard()
    if sort not in appdb._SORTS:
        sort = "taken_desc"
    items, total = appdb.meta_list(limit=limit, offset=offset, sort=sort, quality=quality,
                                   year_month=year_month, q=(q or "")[:200])
    items = [_decorate(a) for a in items]
    return {
        "items": items, "total": total, "limit": limit, "offset": offset,
        "has_more": offset + len(items) < total, "sort": sort, "quality": quality,
        "year_month": year_month,
    }


@app.get("/api/gallery/timeline")
def gallery_timeline(quality: str = "all"):
    """相册式时间轴：按年月统计数量，供图库左侧/顶部快速跳转。"""
    _meta_ready_guard()
    buckets = appdb.timeline(quality)
    out = []
    for b in buckets:
        ym = b["ym"]
        try:
            y, m = ym.split("-")
            label = f"{int(y)}年{int(m)}月"
        except Exception:
            label = ym
        out.append({"ym": ym, "label": label, "count": b["count"]})
    return {"buckets": out, "total": sum(b["count"] for b in out)}


@app.get("/api/gallery/ids")
def gallery_ids(quality: str = "all", year_month: str = "", q: str = "", sort: str = "taken_desc"):
    """当前筛选条件下的全部资产 ID（“全选当前筛选”用，不受分页限制）。"""
    _meta_ready_guard()
    if sort not in appdb._SORTS:
        sort = "taken_desc"
    return {"ids": appdb.gallery_ids(quality=quality, year_month=year_month, q=(q or "")[:200], sort=sort)}


@app.get("/api/asset/{asset_id}")
def asset_detail(asset_id: str):
    a = _find_asset(asset_id)
    if not a:
        raise HTTPException(status_code=404, detail="asset not found")
    a = _decorate(a)
    a["quality"] = appdb.quality_get(asset_id)
    a["preset_results"] = appdb.preset_results_asset(asset_id)
    return a


@app.post("/api/asset/{asset_id}/quality")
def asset_quality(asset_id: str):
    """对单张图片运行「摄影师视角」质量评估（同步，约 3-6 秒）。"""
    a = _find_asset(asset_id)
    if not a:
        raise HTTPException(status_code=404, detail="asset not found")
    if not Path(a["path"]).exists():
        raise HTTPException(status_code=404, detail="原文件不存在")
    if not models_client.vl_ready():
        raise HTTPException(status_code=503, detail="视觉模型尚未就绪，请稍候再试")
    try:
        q = quality.assess_asset(a)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"质量评估失败: {e}")
    return {"quality": q, "asset": asset_detail(asset_id)}


class QualityBackfillReq(BaseModel):
    asset_ids: list[str] | None = None
    force: bool = False


@app.post("/api/quality/backfill")
def quality_backfill(req: QualityBackfillReq):
    """批量质量评估：asset_ids 为空时评估全部未评测图片（force=True 则全部重评）。"""
    if not models_client.vl_ready():
        raise HTTPException(status_code=503, detail="视觉模型尚未就绪，请稍候再试")
    j = jobs.start_quality_job(req.asset_ids, force=req.force)
    if isinstance(j, dict) and j.get("error"):
        raise HTTPException(status_code=409, detail=j["error"])
    return {"job": j}


@app.get("/api/quality/summary")
def quality_summary():
    total = _asset_count()
    sm = appdb.quality_summary()
    return {
        "assets": total, "evaluated": sm.get("total", 0), "missing": max(0, total - sm.get("total", 0)),
        "grades": sm.get("grades", {}), "verdicts": sm.get("verdicts", {}),
        "strictness": appdb.get_setting("quality_strictness", config.QUALITY_DEFAULT_STRICTNESS),
        "prompt_version": config.QUALITY_PROMPT_VERSION,
    }


class AssetEdit(BaseModel):
    scene: str | None = None
    description: str | None = None
    text_content: str | None = None
    objects: list[str] | None = None
    tags: list[str] | None = None


@app.put("/api/asset/{asset_id}")
def asset_update(asset_id: str, req: AssetEdit):
    """手动修正识别结果（场景/描述/物体/标签/文字），并重新计算嵌入向量。"""
    a = _find_asset(asset_id)
    if not a:
        raise HTTPException(status_code=404, detail="asset not found")
    rec = dict(a)
    if req.scene is not None:
        rec["scene"] = req.scene.strip()
    if req.description is not None:
        rec["description"] = req.description.strip()
    if req.text_content is not None:
        rec["text_content"] = req.text_content.strip()
    if req.objects is not None:
        rec["objects"] = [str(x).strip() for x in req.objects if str(x).strip()]
    if req.tags is not None:
        rec["tags"] = [str(x).strip() for x in req.tags if str(x).strip()]
    if not models_client.emb_ready():
        raise HTTPException(status_code=503, detail="嵌入模型尚未就绪，无法保存修改")
    try:
        vec = models_client.embed_texts([models_client.build_embed_text(rec)])[0]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"重新计算向量失败: {e}")
    store.upsert(rec, vec)
    try:
        appdb.meta_upsert(rec, taken_at=rec.get("taken_at"), taken_src=rec.get("taken_src"))
    except Exception:
        pass
    return _decorate(appdb.meta_get(asset_id) or rec)


@app.post("/api/asset/{asset_id}/reindex")
def asset_reindex(asset_id: str):
    """用当前提示词重新识别这张图片并更新描述与向量。"""
    a = _find_asset(asset_id)
    if not a:
        raise HTTPException(status_code=404, detail="asset not found")
    p = Path(a["path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="原文件不存在，无法重新识别")
    if not models_client.vl_ready() or not models_client.emb_ready():
        raise HTTPException(status_code=503, detail="模型尚未就绪，请稍候再试")
    try:
        pipeline.ingest_file(p)
        # 重新识别后同步重评质量
        try:
            quality.assess_asset(_find_asset(asset_id) or a)
        except Exception:
            pass
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"重新识别失败: {e}")
    return asset_detail(asset_id)


@app.delete("/api/asset/{asset_id}")
def asset_delete(asset_id: str, delete_source: bool = False):
    return _delete_assets([asset_id], delete_source=delete_source)


class DeleteReq(BaseModel):
    asset_ids: list[str]
    delete_source: bool = False


@app.post("/api/assets/delete")
def assets_delete(req: DeleteReq):
    return _delete_assets(req.asset_ids, delete_source=req.delete_source)


def _delete_assets(asset_ids: list[str], delete_source: bool = False):
    if not asset_ids:
        raise HTTPException(status_code=400, detail="未选择任何图片")
    _meta_ready_guard()
    amap = appdb.meta_get_many(asset_ids)
    picked = [amap[i] for i in asset_ids if i in amap]
    if not picked:
        raise HTTPException(status_code=404, detail="所选图片不存在")
    ids = [a["asset_id"] for a in picked]
    n = store.delete_assets(ids)
    try:
        appdb.quality_delete(ids)
    except Exception:
        pass
    try:
        appdb.meta_delete(ids)
    except Exception:
        pass
    files_deleted = 0
    for a in picked:
        _purge_cached_files(a["asset_id"])
        if delete_source:
            try:
                p = Path(a["path"])
                if p.exists() and p.is_file():
                    p.unlink()
                    files_deleted += 1
            except Exception:
                pass
    return {"ok": True, "deleted": n, "files_deleted": files_deleted}


@app.get("/api/asset/{asset_id}/thumb")
def thumb(asset_id: str, size: int = 480):
    item = _find_asset(asset_id)
    if not item:
        raise HTTPException(status_code=404, detail="asset not found")
    p = Path(item["path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="file missing")
    size = max(64, min(int(size), 1920))
    out = config.THUMB_DIR / f"{asset_id}_{size}_o2.jpg"
    if not out.exists():
        with _file_lock(f"thumb_{asset_id}_{size}"):
            if not out.exists():
                with _THUMB_SEM:
                    tmp = config.THUMB_DIR / f"{asset_id}_{size}_{uuid.uuid4().hex[:8]}.tmp"
                    try:
                        im = media.open_image_rgb(p, max_side=size, prefer_embedded=True)
                        if max(im.size) < size and not media.is_raw(p):
                            pass
                        im.save(tmp, format="JPEG", quality=84)
                        os.replace(tmp, out)
                    except Exception as e:
                        try:
                            tmp.unlink(missing_ok=True)
                        except Exception:
                            pass
                        raise HTTPException(status_code=500, detail=f"缩略图生成失败: {e}")
    return Response(content=out.read_bytes(), media_type="image/jpeg")


@app.get("/api/asset/{asset_id}/file")
def asset_file(asset_id: str):
    """返回可查看的原图：普通位图直接给原文件；相机 RAW 首次访问转成高质量 JPEG 并缓存。

    带 EXIF 旋转方向的位图（手机/相机竖拍）也先转正再返回，避免不同浏览器/WebView 对
    EXIF Orientation 处理不一致导致竖图横着显示。
    """
    item = _find_asset(asset_id)
    if not item:
        raise HTTPException(status_code=404, detail="asset not found")
    p = Path(item["path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="file missing")
    if not media.is_raw(p):
        if not media.need_orientation_fix(p):
            return FileResponse(str(p))
        out = config.PREVIEW_DIR / f"{asset_id}_oriented.jpg"
        if not out.exists():
            with _file_lock(f"preview_{asset_id}"):
                if not out.exists():
                    with _THUMB_SEM:
                        try:
                            media.make_preview_jpeg(p, out, max_side=config.PREVIEW_MAX_SIDE, quality=92,
                                                    prefer_embedded=False)
                        except Exception as e:
                            raise HTTPException(status_code=500, detail=f"原图方向校正失败: {e}")
        return FileResponse(str(out), media_type="image/jpeg")
    out = config.PREVIEW_DIR / f"{asset_id}_full.jpg"
    if not out.exists():
        with _file_lock(f"preview_{asset_id}"):
            if not out.exists():
                with _THUMB_SEM:
                    try:
                        media.make_preview_jpeg(p, out, max_side=config.PREVIEW_MAX_SIDE, quality=88,
                                                prefer_embedded=False)
                    except Exception as e:
                        raise HTTPException(status_code=500, detail=f"RAW 预览生成失败: {e}")
    return FileResponse(str(out), media_type="image/jpeg")


@app.get("/api/search")
def api_search(q: str = Query(..., min_length=1), k: int = Query(12, ge=1, le=100)):
    q = q.strip()[:config.MAX_QUERY_CHARS]
    if not q:
        raise HTTPException(status_code=422, detail="搜索词不能为空")
    if not models_client.emb_ready():
        raise HTTPException(status_code=503, detail="模型正在加载中，请稍候再搜索")
    try:
        rows = _attach_quality_brief([_decorate(r) for r in pipeline.search(q, k=k)])
        return {"query": q, "results": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# 兼容旧路径
@app.get("/search")
def search(q: str = Query(..., min_length=1), k: int = Query(5, ge=1, le=100)):
    return api_search(q=q, k=k)


@app.get("/assets")
def assets_alias():
    return store.list_assets()


# ---------------- 导入（队列） ----------------

class ImportReq(BaseModel):
    dir: str
    skip_existing: bool = True


@app.post("/api/import")
def api_import(req: ImportReq):
    root = Path(req.dir.strip().strip('"')).expanduser()
    if not root.exists():
        raise HTTPException(status_code=400, detail=f"路径不存在: {root}")
    if root.is_file():
        if root.suffix.lower() not in config.IMAGE_EXTS:
            raise HTTPException(status_code=400, detail=f"不是支持的图片格式: {root.suffix}")
    elif not root.is_dir():
        raise HTTPException(status_code=400, detail=f"路径无效: {root}")
    if not models_client.vl_ready() or not models_client.emb_ready():
        raise HTTPException(status_code=503, detail="模型服务尚未就绪，请稍候再试")
    j = jobs.start_import(root, skip_existing=req.skip_existing)
    if isinstance(j, dict) and j.get("error"):
        raise HTTPException(status_code=409, detail=j["error"])
    try:
        appdb.set_setting("last_import_dir", str(root))
    except Exception:
        pass
    return {"job": j}


@app.get("/api/jobs")
def api_jobs(limit: int = 30):
    return {"jobs": jobs.list_jobs(limit=limit)}


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str):
    j = jobs.get_job(job_id)
    if not j:
        raise HTTPException(status_code=404, detail="job not found")
    return j


@app.post("/api/jobs/{job_id}/cancel")
def api_job_cancel(job_id: str):
    ok = jobs.cancel_job(job_id)
    if not ok:
        raise HTTPException(status_code=404, detail="任务不存在或已结束")
    return {"ok": True, "job": jobs.get_job(job_id)}


@app.delete("/api/jobs/{job_id}")
def api_job_delete(job_id: str):
    ok, msg = jobs.delete_job(job_id)
    if not ok:
        raise HTTPException(status_code=409, detail=msg)
    return {"ok": True}


@app.post("/api/import/cancel")
def api_import_cancel():
    active = jobs.active_jobs()
    cancelled = False
    for j in active:
        if jobs.cancel_job(j["id"]):
            cancelled = True
    return {"cancelled": cancelled}


# ---------------- 导出 ----------------

class ExportReq(BaseModel):
    asset_ids: list[str]
    format: str = "both"          # json | csv | both
    target_dir: str | None = None
    copy_files: bool = False
    include_descriptions: bool = True


@app.post("/api/export")
def api_export(req: ExportReq):
    if not req.asset_ids:
        raise HTTPException(status_code=400, detail="未选择任何图片")
    amap = appdb.meta_get_many(req.asset_ids)
    picked = [amap[i] for i in req.asset_ids if i in amap]
    if not picked:
        raise HTTPException(status_code=400, detail="所选图片不存在")

    base = Path(req.target_dir.strip().strip('"')).expanduser() if req.target_dir else config.EXPORT_DIR
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = base / f"media-search-export-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    fields = ["asset_id", "filename", "path", "width", "height", "size", "mtime",
              "scene", "description", "objects", "text_content", "tags",
              "model", "prompt_version", "indexed_at"]
    if not req.include_descriptions:
        fields = ["asset_id", "filename", "path", "width", "height", "size", "mtime",
                  "scene", "tags", "model", "prompt_version", "indexed_at"]

    def _row(a):
        r = dict(a)
        r["objects"] = "、".join(a.get("objects", []))
        r["tags"] = "、".join(a.get("tags", []))
        return {k: r.get(k, "") for k in fields}

    written = []
    if req.format in ("json", "both"):
        p = out_dir / "manifest.json"
        p.write_text(json.dumps({
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "app": config.APP_NAME, "version": config.APP_VERSION,
            "count": len(picked), "items": [_row(a) for a in picked],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(str(p))
    if req.format in ("csv", "both"):
        p = out_dir / "manifest.csv"
        with p.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for a in picked:
                w.writerow(_row(a))
        written.append(str(p))
    copied = 0
    if req.copy_files:
        files_dir = out_dir / "files"
        files_dir.mkdir(exist_ok=True)
        for a in picked:
            src = Path(a["path"])
            if not src.exists():
                continue
            dst = files_dir / src.name
            if dst.exists():
                dst = files_dir / f"{a['asset_id']}_{src.name}"
            shutil.copy2(src, dst)
            copied += 1
    try:
        appdb.set_setting("last_export_dir", str(base))
    except Exception:
        pass
    return {"ok": True, "dir": str(out_dir), "files": written, "copied": copied, "count": len(picked)}


# ---------------- 设置 ----------------

class SettingsReq(BaseModel):
    values: dict


@app.get("/api/settings")
def api_settings_get():
    return {"settings": appdb.get_settings()}


@app.post("/api/settings")
def api_settings_set(req: SettingsReq):
    for k, v in req.values.items():
        if k == "quality_strictness" and str(v) not in config.QUALITY_THRESHOLDS:
            raise HTTPException(status_code=422, detail=f"松紧尺度只能是: {' / '.join(config.QUALITY_THRESHOLDS)}")
        if k == "compute_mode" and str(v) not in hardware.COMPUTE_MODES:
            raise HTTPException(status_code=422, detail=f"运行模式只能是: {' / '.join(hardware.COMPUTE_MODES)}")
        appdb.set_setting(str(k), str(v))
    return {"ok": True, "settings": appdb.get_settings()}


@app.post("/api/open-folder")
def api_open_folder(which: str = "data", path: str = ""):
    target = Path(path).expanduser() if path else {
        "data": config.DATA_DIR, "exports": config.EXPORT_DIR, "root": config.ROOT
    }.get(which, config.DATA_DIR)
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"目录不存在: {target}")
    try:
        if hasattr(os, "startfile"):
            os.startfile(str(target))
        return {"ok": True, "dir": str(target)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------- 文件夹浏览 / 快捷方式 / 收藏 ----------------

def _drives_list():
    out = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if os.path.exists(root):
            out.append({"name": f"{letter}:\\", "path": root})
    return out


def _system_shortcuts():
    home = Path.home()
    items = [
        ("桌面", home / "Desktop"),
        ("下载", home / "Downloads"),
        ("图片", home / "Pictures"),
        ("文档", home / "Documents"),
        ("主目录", home),
    ]
    out = []
    for name, p in items:
        if p.exists():
            out.append({"name": name, "path": str(p)})
    return out


def _favorites() -> list[str]:
    try:
        raw = appdb.get_setting("favorites", "[]")
        arr = json.loads(raw)
        return [str(x) for x in arr if isinstance(x, str) and Path(x).exists()]
    except Exception:
        return []


def _browse_extras():
    return {
        "drives": _drives_list(),
        "shortcuts": _system_shortcuts(),
        "favorites": _favorites(),
    }


@app.get("/api/browse")
def api_browse(path: str = ""):
    """应用内文件夹浏览器：始终带磁盘列表/常用快捷方式/收藏。"""
    extras = _browse_extras()
    raw = (path or "").strip().strip('"')
    if not raw or not Path(raw).exists() or not Path(raw).is_dir():
        return {"path": "", "parent": None, "dirs": extras["drives"], "images": 0, "is_root": True, **extras}
    p = Path(raw)
    try:
        entries = list(os.scandir(p))
    except PermissionError:
        raise HTTPException(status_code=403, detail="没有权限读取此目录")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    hidden = {"$recycle.bin", "system volume information", "config.msi", "recovery"}
    dirs = []
    files = []
    images = 0
    raw_images = 0
    for e in entries:
        try:
            if e.is_dir() and not e.name.startswith(".") and e.name.lower() not in hidden:
                dirs.append({"name": e.name, "path": e.path})
            elif e.is_file():
                suf = Path(e.name).suffix.lower()
                if suf in config.IMAGE_EXTS:
                    images += 1
                    is_raw = suf in config.RAW_EXTS
                    if is_raw:
                        raw_images += 1
                    if len(files) < 400:
                        files.append({"name": e.name, "path": e.path, "is_raw": is_raw})
        except OSError:
            continue
    dirs.sort(key=lambda d: d["name"].lower())
    files.sort(key=lambda d: d["name"].lower())
    parent = str(p.parent) if p.parent != p else ""
    return {"path": str(p), "parent": parent, "dirs": dirs, "files": files,
            "files_total": images, "images": images, "raw_images": raw_images,
            "is_root": False, **extras}


@app.get("/api/browse-thumb")
def api_browse_thumb(path: str = Query(...), size: int = Query(240, ge=64, le=640)):
    """浏览器里任意图片（含相机 RAW）的小缩略图，按路径+mtime 缓存。"""
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    if p.suffix.lower() not in config.IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="不支持的图片格式")
    import hashlib
    st = p.stat()
    key = hashlib.sha1(f"{p.resolve()}|{st.st_size}|{int(st.st_mtime)}|{size}|o2".encode("utf-8")).hexdigest()[:20]
    out = config.THUMB_DIR / f"browse_o2_{key}.jpg"
    if not out.exists():
        with _file_lock(f"browse_{key}"):
            if not out.exists():
                with _THUMB_SEM:
                    tmp = config.THUMB_DIR / f"browse_{key}_{uuid.uuid4().hex[:8]}.tmp"
                    try:
                        im = media.open_image_rgb(p, max_side=size, prefer_embedded=True)
                        im.save(tmp, format="JPEG", quality=82)
                        os.replace(tmp, out)
                    except Exception as e:
                        try:
                            tmp.unlink(missing_ok=True)
                        except Exception:
                            pass
                        raise HTTPException(status_code=500, detail=f"缩略图生成失败: {e}")
    return Response(content=out.read_bytes(), media_type="image/jpeg")


class FavoriteReq(BaseModel):
    path: str
    action: str = "add"   # add | remove


@app.post("/api/favorites")
def api_favorites(req: FavoriteReq):
    path = str(Path(req.path.strip().strip('"')).resolve()) if req.path.strip() else ""
    favs = _favorites()
    if req.action == "add":
        if path and Path(path).exists() and path not in favs:
            favs.append(path)
    else:
        favs = [x for x in favs if x != path and x != req.path]
    appdb.set_setting("favorites", json.dumps(favs, ensure_ascii=False))
    return {"favorites": favs}


@app.post("/api/reveal")
def api_reveal(asset_id: str):
    """在资源管理器中定位该图片（只读展示，不修改文件）。"""
    a = _find_asset(asset_id)
    if not a:
        raise HTTPException(status_code=404, detail="asset not found")
    p = Path(a["path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="file missing")
    try:
        subprocess.Popen(["explorer", "/select,", str(p)])
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------- 前端页面 ----------------

@app.get("/", response_class=HTMLResponse)
def index():
    p = WEB / "index.html"
    if not p.exists():
        return HTMLResponse("<h3>ShotSage UI 未找到</h3>")
    return HTMLResponse(p.read_text(encoding="utf-8"))
