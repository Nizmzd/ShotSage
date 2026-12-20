# 模型与运行时（下载 / 校验 / 许可）

ShotSage默认使用两个本地模型（合计约 6.0 GB）。**模型权重不在源码仓库里，也不包含在「无模型发布包」中**；无模型包已内置 llama.cpp 运行时（`runtime\llama\`，CUDA 构建约 776 MB，压缩包约 0.8 GB / 解压约 1.2 GB）。只有从源码运行、或运行时缺失时，才需要自行准备 llama.cpp。

## 需要准备的东西

| 内容 | 放到哪里 | 大小 | 许可 | 获取/状态 |
|---|---|---|---|---|
| `Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf` + `mmproj-F16.gguf` | `models\qwen2.5-vl-7b\` | 4.36 GiB + 1.26 GiB | Apache-2.0（原模型卡为准） | 需准备（向导/脚本） |
| `embeddinggemma-300M-Q8_0.gguf` | `models\embeddinggemma\` | 318 MB | Gemma Terms of Use（非 OSI，请先阅读并同意） | 需准备（向导/脚本） |
| `llama-server.exe` 及同目录 DLL | `runtime\llama\`（或 `SHOTSAGE_LLAMA_DIR` / `LLAMA_SERVER`） | CUDA 构建约 776 MB；CPU/Vulkan 更小 | MIT（官方构建 b12430 实测）+ NVIDIA CUDA 运行库（EULA） | **无模型包已自带**；源码/换运行时时再准备 |

- Qwen2.5-VL 默认量化来源：`unsloth/Qwen2.5-VL-7B-Instruct-GGUF`（HuggingFace / ModelScope 均有；主模型 SHA256 与 `scripts\model_sources.json` 完全一致）。
- EmbeddingGemma 默认来源：`ggml-org/embeddinggemma-300M-GGUF`（HuggingFace / hf-mirror；Q8_0 文件 SHA256 完全一致）。
- 精确大小、SHA256 与各源直链见 `scripts\model_sources.json`（发布包内为 `_internal\app\model_sources.json`，同一份清单；清单核对日期 2026-12-19）。

## 1. 普通用户：用首次启动模型准备向导（推荐）

使用无模型包且 `models\` 缺少文件时，启动后自动弹出「首次使用 · 准备本地模型」：

1. 列出 Qwen2.5-VL-7B-Instruct 与 EmbeddingGemma-300M 各文件状态（已就绪 / 缺失 / 大小不符）与 llama.cpp 运行时状态；
2. 选择获取方式：**ModelScope（国内推荐）** / **hf-mirror（国内 HuggingFace 镜像）** / **HuggingFace（海外）** / **本地已有模型文件夹** / **自定义镜像地址**；
3. 勾选同意模型许可（Qwen2.5-VL Apache-2.0；EmbeddingGemma Gemma Terms of Use）；
4. 点击「开始下载并校验」（本地目录为「导入并校验本地模型」）：后台下载使用 `.part` 临时文件 + HTTP Range 断点续传，多源自动回退；或从本地目录复制；每个文件完成后校验大小 + SHA256，损坏自动删除可重试；
5. 完成后启动器检测到模型齐全，自动拉起 llama-server 并在约 10–20 秒后进入「模型就绪」，向导自动关闭；中途可「稍后再说」后台继续，设置页「模型与性能 → 模型文件管理与下载…」或点击左下角模型状态可重新打开。

> 发布包内没有 Python 脚本，普通用户用向导即可；下面命令行方式面向源码仓库 / 高级用户。

## 2. 源码仓库 / 命令行：校验与下载

在源码仓库根目录（已安装依赖 / 使用项目 `.venv`）：

```powershell
# 只校验现有模型（核对大小与 SHA256，可校验项目目录或绿色包的 models 目录）
.venv\Scripts\python.exe scripts\download_models.py --check --target-dir models

# 从已有模型目录迁移/复制（本地复制，逐文件校验 SHA256）
.venv\Scripts\python.exe scripts\download_models.py --source-dir D:\my_models --target-dir models

# 直接按清单直链下载：默认 hf-mirror；国内可选 modelscope；海外选 huggingface
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --source modelscope
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --source huggingface

# 自定义镜像基址（按 <基址>/<模型目录>/<文件名> 拼接）
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --base-url https://你的镜像/模型根路径
```

- `scripts\model_sources.json` 已内置各源直链（`urls: {huggingface, hf-mirror, modelscope}`；EmbeddingGemma 无 ModelScope 直链会在所选 modelscope 下自动回退到 hf-mirror）；也支持手动下载同名文件后 `--check`。
- 若使用其他量化版本，哈希不同：改 `model_sources.json` 的 `size/sha256`，或临时 `--skip-hash`（不推荐）。
- 下载 EmbeddingGemma 前请先阅读并同意 [Gemma Terms of Use](https://ai.google.dev/gemma/terms) 与禁止使用政策；向导/脚本都会要求显式同意。

## 3. 准备 llama.cpp 运行时（仅源码运行或替换时）

- 无模型发布包已内置官方 Windows CUDA 构建（b12430 实测）到 `runtime\llama\`；源码运行或想换 CPU/Vulkan 构建时：
  1. 从 llama.cpp 官方 Windows 构建获取 `llama-server.exe` 与同目录 DLL（NVIDIA 用 CUDA 构建；无独显/核显建议 CPU 或 Vulkan 构建，体积小得多）；
  2. 放进 `runtime\llama\`，或用 `SHOTSAGE_LLAMA_DIR` / `LLAMA_SERVER` 指向已有目录/可执行文件。
- 程序启动自动探测硬件：有 NVIDIA 显卡且可用显存足够时 GPU 自动加速/自动分层；否则自动用 CPU 跑同一个模型（更慢、质量不变）；设置页可手动切「仅用 CPU」。
- 运行时的许可与声明见 `docs\licenses\runtime\` 与 `THIRD_PARTY_LICENSES.md`。

## 4. 预留但当前未启用的模型（不在任何公开包中）

| 模型 | 用途 | 说明 |
|---|---|---|
| faster-whisper-medium | 视频语音转写 | 预留，v0.6.0 不加载；公开包默认且强制排除 |
| InsightFace buffalo_l | 人脸检测与特征 | **预训练模型仅限非商业研究用途**；公开包强制排除，请勿随公开包分发 |

## 5. 路径环境变量（源码运行 / 测试隔离）

| 变量 | 默认 | 作用 |
|---|---|---|
| `SHOTSAGE_ROOT` | 源码根目录 / EXE 所在目录 | 应用根目录 |
| `SHOTSAGE_DATA_DIR` | `<ROOT>\data` | 数据目录（SQLite、LanceDB、缩略图缓存） |
| `SHOTSAGE_MODELS_DIR` | `<ROOT>\models` | 模型目录 |
| `SHOTSAGE_LLAMA_DIR` | `<ROOT>\runtime\llama` | llama-server 运行目录 |
| `SHOTSAGE_LOGS_DIR` | `<ROOT>\logs` | 日志目录 |
| `SHOTSAGE_MODEL_MANIFEST` | 内置清单 | 覆盖 `model_sources.json`（测试用） |
| `SHOTSAGE_MODEL_BASE_URL` | 空 | 下载脚本的默认自定义镜像基址 |
| `LLAMA_SERVER` | 空 | 直接指定 `llama-server.exe` 路径（优先级最高） |
| `VL_URL` / `EMB_URL` | `http://127.0.0.1:8080` / `8081` | 模型服务地址（调试用） |
