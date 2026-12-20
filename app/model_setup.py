# -*- coding: utf-8 -*-
"""模型准备：检测缺失 + 下载/本地导入（断点续传）+ SHA256 校验 + 进度状态。

同时服务两处：
- 启动器 desktop/main.py：models_present() 判断模型是否齐全，缺失时等待界面向导完成后再拉起 llama-server；
- Web 界面「模型准备向导」与脚本 scripts/download_models.py：读同一份 scripts/model_sources.json 清单。
"""
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import config

_TASK_LOCK = threading.Lock()
_TASK: dict | None = None
_CANCEL = threading.Event()
_MANIFEST_CACHE: dict | None = None

SOURCE_FALLBACK = {
    "modelscope": ["modelscope", "hf-mirror", "huggingface"],
    "hf-mirror": ["hf-mirror", "huggingface", "modelscope"],
    "huggingface": ["huggingface", "hf-mirror", "modelscope"],
}
SOURCES = [
    {"id": "modelscope", "name": "ModelScope（国内推荐）", "desc": "Qwen2.5-VL 走 ModelScope 直链；EmbeddingGemma 自动使用国内镜像"},
    {"id": "hf-mirror", "name": "hf-mirror（国内 HuggingFace 镜像）", "desc": "两个模型均可用，国内访问较快"},
    {"id": "huggingface", "name": "HuggingFace（海外官方源）", "desc": "海外网络推荐"},
    {"id": "local", "name": "本地已有模型文件夹", "desc": "从已下载好的 models 目录复制（含 qwen2.5-vl-7b / embeddinggemma 子目录）"},
    {"id": "custom", "name": "自定义镜像地址", "desc": "按 <基址>/<模型目录>/<文件名> 拉取"},
]


def manifest_path() -> Path:
    env = os.environ.get("SHOTSAGE_MODEL_MANIFEST", "").strip()
    if env:
        return Path(env)
    candidates = [
        config.ROOT / "scripts" / "model_sources.json",
        Path(getattr(sys, "_MEIPASS", config.ROOT)) / "app" / "model_sources.json",
        config.ROOT / "app" / "model_sources.json",
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError("找不到模型清单 model_sources.json")


def load_manifest(force: bool = False) -> dict:
    global _MANIFEST_CACHE
    if _MANIFEST_CACHE is not None and not force and not os.environ.get("SHOTSAGE_MODEL_MANIFEST"):
        return _MANIFEST_CACHE
    data = json.loads(manifest_path().read_text(encoding="utf-8"))
    if not os.environ.get("SHOTSAGE_MODEL_MANIFEST"):
        _MANIFEST_CACHE = data
    return data


def _required_files(manifest: dict | None = None):
    m = manifest or load_manifest()
    out = []
    for model in m.get("models", []):
        for item in model.get("files", []):
            out.append((model, item))
    return out


def file_target(model: dict, item: dict, root: Path | None = None) -> Path:
    return (root or config.MODELS_DIR) / model["target_dir"] / item["name"]


def file_ok(model: dict, item: dict, root: Path | None = None) -> bool:
    p = file_target(model, item, root)
    try:
        return p.exists() and p.stat().st_size == int(item["size"])
    except Exception:
        return False


def models_present(root: Path | None = None, manifest: dict | None = None) -> bool:
    """快速检测（只看存在与大小；哈希在校验/下载时计算）。"""
    try:
        files = _required_files(manifest)
        return all(file_ok(m, it, root) for m, it in files)
    except Exception:
        return False


def missing_model_files(root: Path | None = None, manifest: dict | None = None) -> list[str]:
    try:
        files = _required_files(manifest)
        return [str(file_target(m, it, root)) for m, it in files if not file_ok(m, it, root)]
    except Exception:
        return []


def _display_path(p: str) -> str:
    """界面展示用：位于应用目录内时显示相对路径（不暴露本机绝对路径），否则原样显示。"""
    try:
        rp = Path(p).resolve()
        root = Path(config.ROOT).resolve()
        return str(rp.relative_to(root))
    except Exception:
        return str(p)


def runtime_status() -> dict:
    cands = [os.environ.get("LLAMA_SERVER", ""), str(config.LLAMA_DIR / "llama-server.exe"),
             str(config.ROOT / "runtime" / "llama" / "llama-server.exe")]
    for c in cands:
        if c and Path(c).exists():
            return {"exists": True, "path": str(c), "display_path": _display_path(c)}
    return {"exists": False, "path": str(config.LLAMA_DIR / "llama-server.exe"),
            "display_path": _display_path(str(config.LLAMA_DIR / "llama-server.exe"))}


def setup_status() -> dict:
    """供 /api/setup/status 与界面向导使用。"""
    m = load_manifest()
    models_out = []
    missing_files = 0
    total_need = 0
    all_ok = True
    for model in m.get("models", []):
        files_out = []
        model_ok = True
        for item in model.get("files", []):
            p = file_target(model, item)
            exists = p.exists()
            actual = p.stat().st_size if exists else 0
            ok = exists and actual == int(item["size"])
            if not ok:
                model_ok = False
                all_ok = False
                missing_files += 1
                total_need += max(0, int(item["size"]) - actual) if exists else int(item["size"])
            files_out.append({
                "name": item["name"], "path": str(p), "size": int(item["size"]),
                "sha256": item.get("sha256", ""), "exists": exists, "actual_size": actual,
                "size_ok": ok, "ok": ok,
            })
        models_out.append({
            "id": model.get("id"), "name": model.get("name"), "role": model.get("role", ""),
            "license": model.get("license", ""), "license_url": model.get("license_url", ""),
            "model_card": model.get("model_card", ""), "require_consent": bool(model.get("require_consent")),
            "target_dir": model["target_dir"], "ready": model_ok, "files": files_out,
        })
    rt = runtime_status()
    return {
        "ready": all_ok,
        "missing_files": missing_files,
        "missing_bytes": total_need,
        "models_dir": str(config.MODELS_DIR),
        "models": models_out,
        "runtime": rt,
        "sources": SOURCES,
        "task": task_snapshot(),
        "download_page_hint": "模型约 6.0 GB；支持断点续传与 SHA256 校验；请先阅读并同意模型许可条款",
    }


def task_snapshot() -> dict | None:
    with _TASK_LOCK:
        if _TASK is None:
            return None
        t = dict(_TASK)
        t["logs"] = list(_TASK.get("logs", []))[-80:]
        return t


def _log(task: dict, msg: str):
    task.setdefault("logs", []).append(f"[{time.strftime('%H:%M:%S')}] {msg}")
    if len(task["logs"]) > 200:
        del task["logs"][:-200]
    task["message"] = msg


def _set_task(**kw):
    with _TASK_LOCK:
        if _TASK is not None:
            _TASK.update(kw)


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _sha256_file(path: Path, task: dict | None = None, base_done: int = 0, cancel: threading.Event | None = None):
    h = hashlib.sha256()
    total = path.stat().st_size if path.exists() else 0
    done = 0
    with path.open("rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                return None
            chunk = f.read(8 * 1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if task is not None:
                _set_task(done_bytes=base_done + done, percent=min(99.9, (base_done + done) / max(1, task.get("total_bytes", 1)) * 100))
    return h.hexdigest()


def _urls_for(item: dict, source: str, base_url: str = "") -> list[str]:
    if source == "custom":
        return []  # 由调用方按 base_url 拼接
    urls = item.get("urls") or {}
    if isinstance(urls, list):
        return [str(u) for u in urls if u]
    out = []
    order = SOURCE_FALLBACK.get(source, [source] + list(urls.keys()))
    for key in order:
        u = urls.get(key)
        if u and u not in out:
            out.append(u)
    for u in urls.values():
        if u and u not in out:
            out.append(u)
    return out


def _download_one(url: str, dest: Path, expected_size: int, task: dict, file_base: int,
                  cancel: threading.Event):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    have = tmp.stat().st_size if tmp.exists() else 0
    if expected_size and have >= expected_size:
        tmp.replace(dest)
        return
    req = urllib.request.Request(url, headers={"User-Agent": "ShotSage-ModelSetup/1.0"})
    if have > 0:
        req.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(req, timeout=60) as r:
        status = getattr(r, "status", 200) or 200
        if have > 0 and status != 206:
            have = 0
            mode = "wb"
        else:
            mode = "ab" if have > 0 else "wb"
        with tmp.open(mode) as f:
            written = have
            while True:
                if cancel.is_set():
                    raise InterruptedError("cancelled")
                chunk = r.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                written += len(chunk)
                _set_task(done_bytes=file_base + written,
                          percent=min(99.9, (file_base + written) / max(1, task.get("total_bytes", 1)) * 100),
                          downloaded_bytes=file_base + written)
    if expected_size and tmp.stat().st_size != expected_size:
        raise IOError(f"下载大小不符（实际 {tmp.stat().st_size}，期望 {expected_size}）")
    tmp.replace(dest)


def _copy_local(src: Path, dest: Path, expected_size: int, task: dict, file_base: int,
                cancel: threading.Event):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as fi, tmp.open("wb") as fo:
        done = 0
        while True:
            if cancel.is_set():
                raise InterruptedError("cancelled")
            chunk = fi.read(4 * 1024 * 1024)
            if not chunk:
                break
            fo.write(chunk)
            done += len(chunk)
            _set_task(done_bytes=file_base + done,
                      percent=min(99.9, (file_base + done) / max(1, task.get("total_bytes", 1)) * 100),
                      downloaded_bytes=file_base + done)
    if expected_size and tmp.stat().st_size != expected_size:
        try:
            tmp.unlink()
        except Exception:
            pass
        raise IOError(f"本地文件大小不符（实际 {tmp.stat().st_size}，期望 {expected_size}）")
    tmp.replace(dest)


def _run_task(source: str, base_url: str, source_dir: str, manifest: dict):
    global _TASK
    task = None
    with _TASK_LOCK:
        task = _TASK
    cancel = _CANCEL
    try:
        files = _required_files(manifest)
        pending = [(m, it) for m, it in files if not file_ok(m, it)]
        file_index = 0
        file_total = len(pending)
        done_before = 0
        for model, item in pending:
            if cancel.is_set():
                raise InterruptedError("cancelled")
            file_index += 1
            dest = file_target(model, item)
            expected = int(item["size"])
            _set_task(stage="downloading" if source != "local" else "copying",
                      current_file=item["name"], file_index=file_index, file_total=file_total,
                      done_bytes=done_before, message=f"{'复制' if source == 'local' else '下载'} {item['name']}（{_human(expected)}）")
            _log(task, f"[{file_index}/{file_total}] {model['name']} · {item['name']} · {_human(expected)} · 源={source}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source == "local":
                sd = Path(source_dir).expanduser()
                cands = [sd / model["target_dir"] / item["name"], sd / item["name"]]
                src = next((c for c in cands if c.exists()), None)
                if src is None:
                    raise FileNotFoundError(f"本地目录里找不到 {model['target_dir']}/{item['name']}（已找过 {[str(c) for c in cands]}）")
                if src.stat().st_size != expected:
                    raise IOError(f"本地文件大小不符：{src}（{src.stat().st_size} != {expected}）")
                try:
                    _copy_local(src, dest, expected, task, done_before, cancel)
                except InterruptedError:
                    raise
            else:
                if source == "custom":
                    if not base_url.strip():
                        raise ValueError("自定义镜像需要填写基址 URL")
                    urls = [base_url.rstrip("/") + f"/{model['target_dir']}/{item['name']}"]
                else:
                    urls = _urls_for(item, source, base_url)
                if not urls:
                    raise RuntimeError(f"{item['name']} 在所选源没有可用直链，请换一个源或使用本地导入")
                last_err = None
                for u in urls:
                    if cancel.is_set():
                        raise InterruptedError("cancelled")
                    try:
                        _log(task, f"  下载：{u}")
                        _download_one(u, dest, expected, task, done_before, cancel)
                        last_err = None
                        break
                    except InterruptedError:
                        raise
                    except Exception as e:
                        last_err = e
                        _log(task, f"  该源失败：{str(e)[:160]}，尝试下一个源…")
                if last_err is not None:
                    raise IOError(f"全部下载源均失败：{last_err}")
            # 校验 SHA256
            _set_task(stage="verifying", message=f"校验 {item['name']} 的 SHA256…")
            _log(task, f"  校验 SHA256：{item['name']} …")
            digest = _sha256_file(dest, task, done_before, cancel)
            if digest is None:
                raise InterruptedError("cancelled")
            expect_sha = (item.get("sha256") or "").lower()
            if expect_sha and digest.lower() != expect_sha:
                try:
                    dest.unlink()
                except Exception:
                    pass
                raise IOError(f"{item['name']} 校验失败：实际 {digest[:16]}…，期望 {expect_sha[:16]}…（已删除损坏文件，可重试）")
            done_before += expected
            _set_task(done_bytes=done_before, downloaded_bytes=done_before,
                      percent=min(99.9, done_before / max(1, task.get("total_bytes", 1)) * 100))
            _log(task, f"  ✓ {item['name']} 校验通过")
        _set_task(stage="done", status="done", running=False, percent=100, done_bytes=task.get("total_bytes", done_before),
                  message="模型准备完成，正在启动识别服务…", finished_at=time.time(), current_file="")
        _log(task, "全部模型文件已就绪 ✓")
    except InterruptedError:
        _set_task(stage="cancelled", status="cancelled", running=False, message="已取消（已完成的文件保留，下次可继续）", finished_at=time.time())
        _log(task, "任务已取消")
    except Exception as e:
        _set_task(stage="error", status="error", running=False, error=str(e)[:500],
                  message=f"失败：{str(e)[:200]}", finished_at=time.time())
        _log(task, f"失败：{str(e)[:300]}")


def start_task(source: str, base_url: str = "", source_dir: str = "",
               accept_license: bool = False) -> dict:
    """启动模型准备任务（本地复制或网络下载）。返回 {ok/error, task}。"""
    global _TASK
    if source not in ("modelscope", "hf-mirror", "huggingface", "local", "custom"):
        return {"ok": False, "error": f"未知下载源: {source}"}
    if not accept_license:
        return {"ok": False, "error": "请先阅读并勾选同意模型许可条款（Qwen2.5-VL Apache-2.0 / EmbeddingGemma Gemma Terms of Use）"}
    with _TASK_LOCK:
        if _TASK is not None and _TASK.get("running"):
            return {"ok": False, "error": "已有模型准备任务在进行中，请等待或先取消"}
    try:
        manifest = load_manifest()
    except Exception as e:
        return {"ok": False, "error": f"读取模型清单失败: {e}"}
    pending = [(m, it) for m, it in _required_files(manifest) if not file_ok(m, it)]
    if not pending:
        return {"ok": False, "error": "模型文件已齐全，无需重复下载"}
    if source == "local":
        sd = Path(source_dir).expanduser() if source_dir else None
        if not sd or not sd.exists() or not sd.is_dir():
            return {"ok": False, "error": "请填写存在的本地模型文件夹路径"}
        missing_local = []
        for model, item in pending:
            if not any((sd / model["target_dir"] / item["name"]).exists() or (sd / item["name"]).exists() for _ in [0]):
                missing_local.append(f"{model['target_dir']}/{item['name']}")
        if missing_local:
            return {"ok": False, "error": "本地目录缺少文件：" + "、".join(missing_local)}
    if source == "custom" and not str(base_url).strip().startswith(("http://", "https://")):
        return {"ok": False, "error": "自定义镜像地址需以 http:// 或 https:// 开头"}
    total = 0
    for model, item in pending:
        dest = file_target(model, item)
        have = dest.with_suffix(dest.suffix + ".part").stat().st_size if dest.with_suffix(dest.suffix + ".part").exists() else 0
        total += max(0, int(item["size"]) - have)
    now = time.time()
    task = {
        "running": True, "status": "queued", "stage": "queued", "source": source,
        "current_file": "", "file_index": 0, "file_total": len(pending),
        "total_bytes": total, "done_bytes": 0, "downloaded_bytes": 0, "percent": 0.0,
        "message": "准备开始…", "error": "", "logs": [], "started_at": now, "finished_at": None,
    }
    _CANCEL.clear()
    with _TASK_LOCK:
        _TASK = task
    threading.Thread(target=_run_task, args=(source, base_url, source_dir, manifest), daemon=True, name="model-setup").start()
    return {"ok": True, "task": task_snapshot()}


def cancel_task() -> bool:
    with _TASK_LOCK:
        if _TASK is None or not _TASK.get("running"):
            return False
    _CANCEL.set()
    return True
