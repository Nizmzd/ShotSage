# -*- coding: utf-8 -*-
"""硬件探测与自适应运行档位：让应用在不同显卡/内存的电脑上都用「同一个模型、同一套提示词」稳定跑通。

设计原则（质量优先、时间换空间）：
- 识别质量只由模型权重/量化/提示词/输入图片分辨率决定，运行档位只改变「算在哪」。
- 有足够显存的 NVIDIA 显卡：llama.cpp `-ngl auto --fit on` 自动把层放进显存（满速）。
- 显存不足：同一个参数让 llama.cpp 自动只把放得下的层放显存，其余留内存（变慢但不降质量）。
- 无独显 / 核显 / 显存太小：自动切纯 CPU（`-ngl 0`），同一个 Q4_K_M 模型照样能跑。
- 固定上下文 `-c 8192`、固定图片最长边 1536、固定提示词，不被自动适配悄悄改掉。
"""
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import config

_HW_CACHE: dict | None = None
_VRAM_CACHE: dict = {"t": 0.0, "data": None}

MODE_AUTO = "auto"
MODE_CPU = "cpu"
COMPUTE_MODES = {
    MODE_AUTO: "自动（推荐）",
    MODE_CPU: "仅用 CPU（省显存 / 兼容核显与无独显）",
}

# 显存低于该阈值时直接用 CPU（避免部分卸载在极小显存上反复换入换出）
GPU_MIN_FREE_MB = 4800


def hidden_subprocess_kwargs() -> dict:
    """Windows 下隐藏控制台窗口启动子进程，避免弹出黑框。"""
    kw: dict = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kw["startupinfo"] = si
    return kw


def _run_hidden(cmd: list[str], timeout: float = 4.0) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, **hidden_subprocess_kwargs())
        out = p.stdout or b""
        return out.decode("utf-8", "ignore") if isinstance(out, bytes) else str(out)
    except Exception:
        return ""


def _nvidia_gpus() -> list[dict]:
    out = _run_hidden([
        "nvidia-smi",
        "--query-gpu=index,name,memory.total,memory.free,driver_version",
        "--format=csv,noheader,nounits",
    ], timeout=4.0)
    gpus = []
    for line in out.splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 5:
            continue
        try:
            gpus.append({
                "index": int(parts[0]),
                "name": parts[1],
                "vram_total_mb": int(float(parts[2])),
                "vram_free_mb": int(float(parts[3])),
                "driver": parts[4],
                "backend": "cuda",
            })
        except Exception:
            continue
    return gpus


def _cim_gpu_names() -> list[str]:
    """没有 nvidia-smi 时查显卡型号（核显 / AMD），仅用于界面展示。"""
    ps = ("Get-CimInstance Win32_VideoController | "
          "Select-Object -ExpandProperty Name")
    out = _run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=5.0)
    names = []
    for line in out.splitlines():
        s = line.strip()
        if s and s not in names:
            names.append(s)
    return names


def _cpu_name() -> str:
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except Exception:
            pass
    return os.environ.get("PROCESSOR_IDENTIFIER", "") or "CPU"


def _total_ram_mb() -> int:
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return int(st.ullTotalPhys // (1024 * 1024))
    except Exception:
        pass
    return 0


def detect_hardware(force: bool = False) -> dict:
    """探测本机硬件（结果缓存，界面/启动器/API 共用）。"""
    global _HW_CACHE
    if _HW_CACHE is not None and not force:
        return _HW_CACHE
    logical = os.cpu_count() or 0
    gpus = _nvidia_gpus()
    other_names = [] if gpus else _cim_gpu_names()
    hw = {
        "os": sys.platform,
        "cpu_name": _cpu_name(),
        "cpu_logical": logical,
        "cpu_physical_guess": max(1, logical // 2) if logical >= 4 else max(1, logical),
        "ram_total_mb": _total_ram_mb(),
        "gpus": gpus,
        "gpu_names_other": other_names,
        "cuda_available": bool(gpus),
        "primary_gpu": None,
    }
    if gpus:
        hw["primary_gpu"] = max(gpus, key=lambda g: g["vram_total_mb"])
    _HW_CACHE = hw
    return hw


def vram_status() -> dict | None:
    """实时显存占用（仅 NVIDIA，nvidia-smi 缓存 3 秒）。"""
    now = time.time()
    if _VRAM_CACHE["data"] is not None and now - _VRAM_CACHE["t"] < 3.0:
        return _VRAM_CACHE["data"]
    out = _run_hidden([
        "nvidia-smi",
        "--query-gpu=name,memory.total,memory.used,memory.free",
        "--format=csv,noheader,nounits",
    ], timeout=2.0)
    data = None
    for line in out.splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) >= 4:
            try:
                data = {
                    "name": parts[0],
                    "total_mb": int(float(parts[1])),
                    "used_mb": int(float(parts[2])),
                    "free_mb": int(float(parts[3])),
                }
                break
            except Exception:
                continue
    _VRAM_CACHE["t"] = now
    _VRAM_CACHE["data"] = data
    return data


def _dir_size_bytes(path: Path) -> int:
    total = 0
    try:
        if path.is_dir():
            for f in path.rglob("*"):
                try:
                    if f.is_file():
                        total += f.stat().st_size
                except OSError:
                    pass
        elif path.is_file():
            total = path.stat().st_size
    except Exception:
        pass
    return total


def model_catalog() -> list[dict]:
    """当前使用与预留的模型清单（含真实文件大小）。"""
    m = config.MODELS_DIR

    def _size(*parts) -> int:
        return sum(_dir_size_bytes(m / p) for p in parts)

    vl_size = _size("qwen2.5-vl-7b")
    emb_size = _size("embeddinggemma")
    whisper_size = _size("faster-whisper-medium")
    face_size = _size("insightface") + _size("buffalo_l")

    items = [
        {
            "id": "vl",
            "name": "Qwen2.5-VL-7B-Instruct",
            "role": "视觉理解：图片识别 + 摄影师视角质量评估",
            "quant": "Q4_K_M（+ mmproj-F16 视觉投影）",
            "enabled": True,
            "files_size": vl_size,
            "vram_need": "约 6.5–7.5 GB（整模型进显存 + 8K 上下文）",
            "ram_need": "约 6.5 GB 内存（纯 CPU / 部分卸载时）",
            "note": "画质、文字、构图、对焦、曝光、RAW 可恢复信息都靠它；默认始终用同一个 7B 模型，不因硬件降级换小模型。",
        },
        {
            "id": "emb",
            "name": "EmbeddingGemma-300M",
            "role": "文本嵌入：自然语言搜索的 768 维语义向量",
            "quant": "Q8_0",
            "enabled": True,
            "files_size": emb_size,
            "vram_need": "约 0.5 GB（GPU）",
            "ram_need": "约 0.4 GB 内存（CPU）",
            "note": "很小的模型，核显/纯 CPU 也几乎瞬间完成搜索。",
        },
        {
            "id": "whisper",
            "name": "faster-whisper-medium",
            "role": "语音转写（视频字幕/口播检索，后续版本启用）",
            "quant": "CTranslate2 int8",
            "enabled": False,
            "files_size": whisper_size,
            "vram_need": "约 1.5 GB",
            "ram_need": "约 2 GB",
            "note": "预留未启用，当前版本不加载；公开包不包含该模型。",
        },
        {
            "id": "face",
            "name": "InsightFace buffalo_l",
            "role": "人脸检测与特征聚类（后续版本启用）",
            "quant": "ONNX",
            "enabled": False,
            "files_size": face_size,
            "vram_need": "约 0.5 GB",
            "ram_need": "约 0.5 GB",
            "note": "预留未启用，当前版本不加载；公开包不包含该模型。",
        },
    ]
    for it in items:
        it["ready"] = it["files_size"] > 0
    return items


def choose_profile(mode: str, hw: dict | None = None) -> dict:
    """根据设置与硬件选择运行档位。返回 llama-server 启动参数。"""
    hw = hw or detect_hardware()
    mode = mode if mode in COMPUTE_MODES else MODE_AUTO
    threads = max(1, int(hw.get("cpu_physical_guess") or 4))
    gpu = hw.get("primary_gpu")
    free_mb = int(gpu.get("vram_free_mb") or 0) if gpu else 0

    def _cpu(reason: str) -> dict:
        return {
            "id": "cpu", "mode": "cpu", "label": "CPU 兼容模式", "accelerator": "cpu",
            "vl_ngl": "0", "emb_ngl": "0", "ctx": 8192, "threads": threads,
            "fit": "off", "reason": reason,
        }

    if mode == MODE_CPU:
        return _cpu("已手动选择「仅用 CPU」：不占用显存，速度较慢但几乎所有电脑都能运行。")

    if not hw.get("cuda_available") or not gpu:
        return _cpu("未检测到 NVIDIA 独立显卡（核显或 AMD 显卡）：自动使用 CPU 运行同一个模型，不降低识别质量。")
    if free_mb < GPU_MIN_FREE_MB:
        return _cpu(f"显卡可用显存仅 {free_mb} MB（低于 {GPU_MIN_FREE_MB} MB）：自动使用 CPU，避免显存不足失败。")

    return {
        "id": "auto_gpu", "mode": "gpu", "label": "GPU 自动加速", "accelerator": "cuda",
        "vl_ngl": "auto", "emb_ngl": "auto", "ctx": 8192, "threads": threads,
        "fit": "on",
        "reason": (f"检测到 {gpu.get('name', 'NVIDIA GPU')}（可用显存 {free_mb} MB）："
                   "llama.cpp 自动把放得下的层放进显存（够则全量加速，不够则自动分层），"
                   "放不下的留在内存，识别质量不变。"),
    }


def apply_env_override(profile: dict) -> dict:
    """兼容旧环境变量 VL_NGL（调试用）。"""
    vl_ngl = os.environ.get("VL_NGL", "").strip()
    if vl_ngl:
        p = dict(profile)
        p["vl_ngl"] = vl_ngl
        p["env_override"] = f"VL_NGL={vl_ngl}"
        return p
    return profile


def runtime_info_path() -> Path:
    p = config.CACHE_DIR / "runtime_info.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def read_runtime_info() -> dict | None:
    try:
        p = runtime_info_path()
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def write_runtime_info(info: dict):
    try:
        p = runtime_info_path()
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass
