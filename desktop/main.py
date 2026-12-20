# -*- coding: utf-8 -*-
"""ShotSage 桌面启动器。

流程（GUI）：先起 FastAPI 后端（秒开）→ 打开窗口（立即显示界面，状态栏提示模型加载中）
→ 后台线程拉起 llama-server（Qwen2.5-VL 8080 / EmbeddingGemma 8081）→ 关闭窗口时清理所有子进程。

性能自适应（质量不变、时间换空间）：
- 自动：检测 NVIDIA 显卡与可用显存；显存充足用 llama.cpp `-ngl auto --fit on` 自动全量/分层加速；
  无独显、核显或显存不足时自动用 CPU 跑同一个模型（慢一些但结果一致）；GPU 启动失败自动回退 CPU。
- 仅 CPU：设置里强制纯 CPU（省显存 / 兼容核显）。

用法：
  python desktop/main.py            桌面窗口
  python desktop/main.py --headless 无窗口（测试/调试用，等待模型就绪后写 ready-file）
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

# 打包后 ROOT = EXE 所在目录；源码运行 = 项目根目录
ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import appdb, config, hardware, model_setup  # noqa: E402

try:
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

LOGS_DIR = config.LOGS_DIR
LOGS_DIR.mkdir(parents=True, exist_ok=True)
# PyInstaller 窗口模式（console=False）下 stdout/stderr 为 None：必须绑定文件流
if sys.stdout is None:
    sys.stdout = open(LOGS_DIR / "stdout.log", "a", encoding="utf-8", buffering=1)
if sys.stderr is None:
    sys.stderr = open(LOGS_DIR / "stderr.log", "a", encoding="utf-8", buffering=1)

PROCS: list[subprocess.Popen] = []
MODEL_PROCS: dict[str, subprocess.Popen] = {}
MODEL_ARGS: dict[str, list[str]] = {}
MODEL_SPAWN_TS: dict[str, float] = {}
EARLY_FAILS: dict[str, int] = {"vl": 0, "emb": 0}
MODELS_LOCK = threading.Lock()
_WATCH_STOP = threading.Event()
_WATCH_STARTED = False
ACTIVE_HW: dict | None = None
ACTIVE_PROFILE: dict | None = None
ACTIVE_NOTE = ""
LOG_FILE = LOGS_DIR / "launcher.log"
BOOT_TIMEOUT = 300


def log(msg: str):
    line = f"[{time.strftime('%H:%M:%S')}] [ShotSage] {msg}"
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    try:
        if sys.stdout is not None:
            print(line, flush=True)
    except Exception:
        pass


def _llama_exe() -> Path:
    candidates = [
        os.environ.get("LLAMA_SERVER", ""),
        str(config.LLAMA_DIR / "llama-server.exe"),
        str(ROOT / "runtime" / "llama" / "llama-server.exe"),
        str(ROOT / "runtime" / "llama-cpu" / "llama-server.exe"),
    ]
    for c in candidates:
        if c and Path(c).exists():
            return Path(c)
    raise FileNotFoundError("找不到 llama-server.exe（可放 runtime\\llama\\，或用 SHOTSAGE_LLAMA_DIR / LLAMA_SERVER 指定）")


def _http_json(url: str, timeout: float = 1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            if r.status != 200:
                return None
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception:
        return None


def _health(url: str, timeout: float = 1.2) -> bool:
    try:
        with urllib.request.urlopen(url + "/health", timeout=timeout) as r:
            body = r.read().decode("utf-8", "ignore")
            return r.status == 200 and '"ok"' in body
    except Exception:
        return False


def _wait_health_proc(url: str, timeout: int = BOOT_TIMEOUT, proc: subprocess.Popen | None = None) -> bool:
    """等待模型健康；若子进程已提前退出立即返回 False（便于快速触发 CPU 回退）。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if _health(url):
            return True
        if proc is not None and proc.poll() is not None:
            return False
        time.sleep(1.2)
    return False


MODEL_SPECS = {
    "vl": ("Qwen2.5-VL", config.VL_URL),
    "emb": ("EmbeddingGemma", config.EMB_URL),
}


def _compute_mode_setting() -> str:
    try:
        mode = appdb.get_setting("compute_mode", config.DEFAULT_COMPUTE_MODE)
    except Exception:
        mode = config.DEFAULT_COMPUTE_MODE
    return mode if mode in hardware.COMPUTE_MODES else config.DEFAULT_COMPUTE_MODE


def _write_info(profile: dict, hw: dict, note: str | None = None):
    try:
        if note is None:
            note = ACTIVE_NOTE
        info = {
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "setting": _compute_mode_setting(),
            "profile": profile,
            "hardware": hw,
            "llama_exe": str(_llama_exe()),
            "llama_args": MODEL_ARGS,
            "note": note,
        }
        hardware.write_runtime_info(info)
    except Exception:
        pass


def _model_args(kind: str, profile: dict) -> list[str]:
    name, url = MODEL_SPECS[kind]
    port = url.rsplit(":", 1)[-1]
    cpu = profile.get("accelerator") == "cpu"
    threads = str(profile.get("threads") or 4)
    fit = str(profile.get("fit", "on"))
    if kind == "vl":
        vl = config.MODELS_DIR / "qwen2.5-vl-7b" / "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"
        mm = config.MODELS_DIR / "qwen2.5-vl-7b" / "mmproj-F16.gguf"
        if not vl.exists() or not mm.exists():
            raise FileNotFoundError(f"缺少视觉模型文件: {vl}")
        args = [
            "-m", str(vl), "--mmproj", str(mm),
            "--host", "127.0.0.1", "--port", port,
            "-ngl", str(profile.get("vl_ngl", "auto")), "-c", str(profile.get("ctx", 8192)),
            "--fit", fit, "--log-disable",
        ]
        if cpu:
            # 纯 CPU 档：计算、视觉投影(mmproj)全部不碰显存，确保核显/无独显/省显存场景不占独立显存
            args += ["-dev", "none", "--no-mmproj-offload", "-t", threads]
        return args
    emb = config.MODELS_DIR / "embeddinggemma" / "embeddinggemma-300M-Q8_0.gguf"
    if not emb.exists():
        raise FileNotFoundError(f"缺少嵌入模型文件: {emb}")
    args = [
        "-m", str(emb), "--host", "127.0.0.1", "--port", port,
        "--embeddings", "--pooling", "mean",
        "-ngl", str(profile.get("emb_ngl", "auto")), "--fit", fit, "--log-disable",
    ]
    if cpu:
        args += ["-dev", "none", "-t", threads]
    return args


def _spawn_kind(kind: str, profile: dict | None = None) -> subprocess.Popen:
    exe = _llama_exe()
    profile = profile or ACTIVE_PROFILE or hardware.choose_profile(_compute_mode_setting())
    name, _ = MODEL_SPECS[kind]
    args = _model_args(kind, profile)
    MODEL_ARGS[kind] = args
    log(f"启动 {name}（{profile.get('label', profile.get('id'))}，"
        f"ngl={profile.get('vl_ngl') if kind == 'vl' else profile.get('emb_ngl')}）...")
    # 关键：隐藏控制台窗口，GUI 启动时不再弹出两个黑框
    p = subprocess.Popen(
        [str(exe)] + args,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        **hardware.hidden_subprocess_kwargs(),
    )
    PROCS.append(p)
    MODEL_PROCS[kind] = p
    MODEL_SPAWN_TS[kind] = time.time()
    # 参数确定后回写运行信息（供设置页诊断/展示）
    if ACTIVE_PROFILE is not None and ACTIVE_HW is not None:
        _write_info(ACTIVE_PROFILE, ACTIVE_HW)
    return p


def _kill_procs():
    for p in list(PROCS):
        try:
            if p.poll() is None:
                p.terminate()
        except Exception:
            pass
    for p in list(PROCS):
        try:
            p.wait(timeout=6)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    PROCS.clear()
    MODEL_PROCS.clear()


def _boot(profile: dict) -> bool:
    """按档位拉起两个模型并等待健康；任一失败返回 False。"""
    for kind in ("vl", "emb"):
        p = MODEL_PROCS.get(kind)
        _, url = MODEL_SPECS[kind]
        if _health(url):
            continue
        if p is not None and p.poll() is None:
            continue  # 已在加载中
        _spawn_kind(kind, profile)
    ok = True
    for kind in ("vl", "emb"):
        name, url = MODEL_SPECS[kind]
        if _health(url):
            continue
        p = MODEL_PROCS.get(kind)
        if not _wait_health_proc(url, BOOT_TIMEOUT, p):
            code = p.poll() if p is not None else None
            log(f"警告：{name} 未在超时内就绪" + (f"（进程已退出 code={code}）" if code is not None else ""))
            ok = False
    return ok


def start_models() -> bool:
    """启动（如未在跑）两个模型服务并等待健康。线程安全。"""
    global ACTIVE_HW, ACTIVE_PROFILE, ACTIVE_NOTE
    with MODELS_LOCK:
        ok = True
        try:
            mode = _compute_mode_setting()
            hw = hardware.detect_hardware()
            profile = hardware.apply_env_override(hardware.choose_profile(mode, hw))
            ACTIVE_HW, ACTIVE_PROFILE, ACTIVE_NOTE = hw, profile, ""
            log(f"计算档位：{profile['label']}（设置={mode}）｜{profile['reason']}")
            _write_info(profile, hw)
            ok = _boot(profile)
            if not ok and profile.get("accelerator") == "cuda" and not profile.get("env_override"):
                note = "GPU 模式启动失败，已自动回退 CPU（模型与提示词不变，识别质量不变，只是更慢）"
                log(note)
                cpu = hardware.choose_profile(hardware.MODE_CPU, hw)
                cpu["label"] = "CPU 兼容模式（GPU 启动失败自动回退）"
                cpu["reason"] = f"{note}。原档位：{profile['reason']}"
                _kill_procs()
                ACTIVE_PROFILE, ACTIVE_NOTE = cpu, note
                _write_info(cpu, hw, note=note)
                ok = _boot(cpu)
            log("模型服务已就绪" if ok else "模型服务未完全就绪")
        except Exception:
            log("启动模型失败:\n" + traceback.format_exc())
            ok = False
        return ok


def start_watchdog():
    """看门狗：模型子进程意外退出时自动重启；GPU 模式连续早退则自动降级 CPU。"""
    global _WATCH_STARTED, ACTIVE_PROFILE
    if _WATCH_STARTED:
        return
    _WATCH_STARTED = True

    def loop():
        global ACTIVE_PROFILE, ACTIVE_NOTE
        while not _WATCH_STOP.wait(5):
            try:
                for kind in ("vl", "emb"):
                    p = MODEL_PROCS.get(kind)
                    if p is None or p.poll() is None:
                        continue
                    with MODELS_LOCK:
                        code = p.returncode
                        alive_sec = time.time() - MODEL_SPAWN_TS.get(kind, 0)
                        log(f"检测到 {MODEL_SPECS[kind][0]} 进程退出(code={code})，自动重启")
                        profile = ACTIVE_PROFILE or hardware.choose_profile(_compute_mode_setting())
                        if profile.get("accelerator") == "cuda" and alive_sec < 20:
                            EARLY_FAILS[kind] = EARLY_FAILS.get(kind, 0) + 1
                        else:
                            EARLY_FAILS[kind] = 0
                        if (profile.get("accelerator") == "cuda" and EARLY_FAILS.get(kind, 0) >= 2
                                and ACTIVE_HW is not None):
                            note = "GPU 模式反复启动失败，已自动回退 CPU（识别质量不变）"
                            log(note)
                            cpu = hardware.choose_profile(hardware.MODE_CPU, ACTIVE_HW)
                            cpu["label"] = "CPU 兼容模式（GPU 启动失败自动回退）"
                            cpu["reason"] = f"{note}。原档位：{profile['reason']}"
                            _kill_procs()
                            ACTIVE_PROFILE, ACTIVE_NOTE = cpu, note
                            _write_info(cpu, ACTIVE_HW, note=note)
                            for k2 in ("vl", "emb"):
                                if not _health(MODEL_SPECS[k2][1]):
                                    _spawn_kind(k2, cpu)
                            break
                        _spawn_kind(kind, profile)
            except Exception:
                log("看门狗异常:\n" + traceback.format_exc())

    threading.Thread(target=loop, daemon=True).start()


def stop_models():
    _WATCH_STOP.set()
    _kill_procs()


def _models_installed() -> bool:
    try:
        return model_setup.models_present()
    except Exception:
        return False


def _models_wait_and_start():
    """等模型文件就绪（首次使用时由界面「模型准备向导」下载/导入）后再拉起 llama-server。"""
    logged = False
    while not _WATCH_STOP.is_set():
        if _models_installed():
            log("检测到模型文件已就绪，开始加载模型服务…")
            start_models()
            start_watchdog()
            return
        if not logged:
            logged = True
            log("模型文件尚未准备完成，等待在界面「模型准备向导」中下载/导入…")
            try:
                hardware.write_runtime_info({
                    "state": "waiting_models",
                    "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "profile": None,
                    "hardware": hardware.detect_hardware(),
                    "models_dir": str(config.MODELS_DIR),
                    "missing": model_setup.missing_model_files(),
                    "note": "模型缺失：请在应用界面完成模型下载/本地导入，完成后会自动加载",
                })
            except Exception:
                pass
        time.sleep(2)


def _free_port(preferred: int = 8000) -> int:
    for port in (preferred, preferred + 1, preferred + 10, 8800):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_backend(port: int):
    import uvicorn
    from app.api import app

    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                         log_config=None, access_log=False)
    server = uvicorn.Server(cfg)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(150):
        data = _http_json(url + "/api/ping", timeout=2.0)
        if isinstance(data, dict) and data.get("ok"):
            return server
        if not t.is_alive():
            break
        time.sleep(0.2)
    raise RuntimeError(f"后端启动失败（端口 {port}）")


def _wait_api_models(url: str, timeout: int = 20) -> None:
    """等 API 层的模型就绪缓存变 true，保证 ready-file 出现时 /api/status 已是就绪态。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        data = _http_json(url + "/api/status", timeout=2.0)
        if isinstance(data, dict) and data.get("vl_ready") and data.get("emb_ready"):
            return
        time.sleep(0.3)


def _existing_instance() -> str | None:
    """已有实例运行在 8000 时，直接复用，避免重复起模型占显存。"""
    data = _http_json("http://127.0.0.1:8000/api/ping", timeout=2.5)
    if isinstance(data, dict) and data.get("app") == config.APP_NAME:
        return "http://127.0.0.1:8000"
    return None


def _icon_path() -> Path | None:
    candidates = [
        config.WEB_DIR / "icon.ico",
        ROOT / "app" / "web" / "icon.ico",
        config.WEB_DIR / "icon-256.png",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _apply_window_icon_async(title: str, ico: Path | None):
    """Windows 窗口标题栏/任务栏图标（PyInstaller EXE 图标在打包时写入，这里补源码运行与窗口图标）。"""
    if os.name != "nt" or ico is None or ico.suffix.lower() != ".ico":
        return

    def work():
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                          ctypes.c_int, ctypes.c_int, wintypes.UINT]
            user32.SendMessageW.restype = ctypes.c_void_p
            user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x10
            WM_SETICON = 0x80
            hwnd = 0
            for _ in range(150):
                hwnd = user32.FindWindowW(None, title)
                if hwnd:
                    break
                time.sleep(0.1)
            if not hwnd:
                found = []

                @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
                def _cb(h, _l):
                    if user32.IsWindowVisible(h):
                        ln = user32.GetWindowTextLengthW(h)
                        if ln > 0:
                            buf = ctypes.create_unicode_buffer(ln + 1)
                            user32.GetWindowTextW(h, buf, ln + 1)
                            if config.APP_BRAND in buf.value:
                                found.append(h)
                                return False
                    return True

                user32.EnumWindows(_cb, 0)
                hwnd = found[0] if found else 0
            if not hwnd:
                return
            for size, which in ((256, 1), (64, 0)):
                h = user32.LoadImageW(None, str(ico), IMAGE_ICON, size, size, LR_LOADFROMFILE)
                if h:
                    user32.SendMessageW(hwnd, WM_SETICON, which, h)
        except Exception:
            pass

    threading.Thread(target=work, daemon=True).start()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--headless", action="store_true", help="不显示窗口，仅运行服务（测试用）")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-models", action="store_true", help="不自动拉起 llama-server（假设已外部启动）")
    ap.add_argument("--ready-file", default="", help="就绪后写入后端 URL 的文件（测试用）")
    args = ap.parse_args()

    started_models = False
    try:
        if args.headless:
            # 测试/调试：模型齐全时先模型后后端；缺失时仍起后端，等界面/接口准备好模型后自动加载
            models_ready = _models_installed()
            if not args.no_models:
                started_models = True
                if models_ready:
                    start_models()
                    start_watchdog()
                else:
                    threading.Thread(target=_models_wait_and_start, daemon=True).start()
            port = _free_port(args.port)
            start_backend(port)
            url = f"http://127.0.0.1:{port}"
            log(f"后端已就绪: {url}")
            if not args.no_models and models_ready:
                _wait_api_models(url)
            if args.ready_file:
                Path(args.ready_file).write_text(url, encoding="utf-8")
            log("headless 模式运行中，Ctrl+C 退出")
            while True:
                time.sleep(1)

        # ---------- GUI 模式 ----------
        existing = _existing_instance()
        if existing and not args.no_models:
            log(f"发现已运行实例，复用 {existing}")
            url = existing
        else:
            # 1) 后端秒起
            port = _free_port(args.port)
            start_backend(port)
            url = f"http://127.0.0.1:{port}"
            log(f"后端已就绪: {url}")
            # 2) 模型后台加载，不阻塞窗口出现；模型文件缺失时等界面模型准备向导完成
            if not args.no_models:
                started_models = True
                threading.Thread(target=_models_wait_and_start, daemon=True).start()
            if args.ready_file:
                Path(args.ready_file).write_text(url, encoding="utf-8")
        import webview
        webview.create_window(
            config.APP_TITLE, url,
            width=1280, height=820, min_size=(1000, 640), text_select=True,
        )
        _apply_window_icon_async(config.APP_TITLE, _icon_path())
        webview.start(debug=False, gui="edgechromium")
        log("窗口关闭")
    except KeyboardInterrupt:
        pass
    except Exception:
        log("启动/运行失败:\n" + traceback.format_exc())
        raise
    finally:
        if started_models:
            stop_models()
        log("已退出")


if __name__ == "__main__":
    main()
