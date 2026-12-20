# ShotSage

> 本地离线 AI 照片检索与质量评测桌面应用（Windows）。用自然语言找照片，按「摄影师视角」和摄影门类预设挑片，原图始终只读、不上传、不联网。

[English README](README.en.md) ｜ [5 分钟快速上手](docs/QUICKSTART.md) ｜ [常见问题排查](docs/TROUBLESHOOTING.md) ｜ [更新日志](CHANGELOG.md) ｜ [贡献指南](CONTRIBUTING.md) ｜ [模型与许可](docs/MODELS.md) ｜ [第三方许可](THIRD_PARTY_LICENSES.md)

![图库](docs/manual/images/01-library.png)

## 功能一览

- **本地视觉识别**：`Qwen2.5-VL-7B-Instruct`（GGUF Q4_K_M + mmproj）逐张生成中文场景、描述、物体、画面文字与检索标签；离线、不传云。
- **自然语言搜索**：`EmbeddingGemma-300M`（768 维）+ LanceDB 向量检索，叠加 SQLite FTS5 关键词命中（混合检索），相似度过滤掉不相关结果。
- **相册式大图库**：SQLite 元数据索引 + FTS5 倒排；每页 36 张无限滚动、按拍摄年月的相册时间轴、按月份分组、5 种排序（拍摄时间/入库时间/质量分/文件名）、质量+年月筛选、跨页选择与「全选当前筛选」。10,000 张规模分页/时间轴/关键词均为毫秒级。
- **摄影师视角质量评估**（导入时自动）：7 维评分（对焦/构图/景别/主体/曝光/光影色彩/审美）+ 客观指标校正（拉普拉斯清晰度、直方图、RAW 线性高光/暗部统计）+ 防评分通胀；输出 S/A/B/C/D 与 好片/一般/废片、理由、优缺点、后期建议；支持宽松/标准/严格尺度。
- **相机 RAW 全链路**：Sony ARW/NEF/CR2/CR3/RAF/DNG 等（rawpy/libraw）；竖拍方向自动校正；RAW 隐藏信息（高光裁切、暗部死黑、可恢复区、动态范围、EXIF）判断是否可修。
- **AI 专题评审**（手动触发，不随导入自动运行）：在图库勾选一组照片，按 8 个摄影门类预设（人像、婚纱/婚礼、风光、建筑/城市、动物/鸟类、植物/花卉、美食、街头/纪实，各 6 个差异化维度与权重）或**自定义自然语言标准**（可写权重）批量细评；结果按专题分降序（≥80 推荐 / 60–79 可选 / <60 淘汰），详情抽屉保留完整报告与历次记录。
- **文件管理**：导入任务队列（排队/取消）、应用内文件夹浏览器（快捷方式/磁盘/收藏/缩略图/单张导入）、编辑描述与重新识别、原图缩放灯箱、导出 JSON/CSV（可选复制副本）、删除（默认不删原片）、在资源管理器定位。
- **低配友好**：有 NVIDIA 显卡自动用 GPU（显存不足自动分层），无独显/核显自动用 CPU 跑同一个模型（更慢但结果一致）；可手动切「仅用 CPU」；模型/提示词/分辨率不降级。
- **完全离线**：后端与模型只监听 `127.0.0.1`；数据都在应用自己的 `data\` 目录；原照片只读。

## 平台与硬件

- Windows 10/11 x64（依赖系统 WebView2 Runtime，一般已自带）
- 不强制独显：NVIDIA 显卡 8GB+ 更舒服（12GB+ 全量）；无独显 / 核显可用 CPU（建议 16GB+ 内存，较慢）
- 磁盘：绿色包约 9GB（模型 7.7GB，其中当前功能必需约 6.0GB；`runtime\llama\` CUDA 构建 776MB）

## 模型怎么来（开源版不含模型权重）

开源仓库**永久不存模型权重**；发布物分两种：

| 发布物 | 大概体积 | 放哪 | 说明 |
|---|---|---|---|
| **无模型包**（GitHub Releases，推荐） | 解压后 ≈1.2GB（压缩包 ≈0.8GB） | GitHub Releases | 含 `ShotSage.exe`、`_internal`、`runtime\llama`、手册、许可文件；启动前按下面步骤准备模型 |
| **完整模型包** | ≈7GB | HuggingFace / ModelScope | 已放好当前必需的 2 个模型（Qwen2.5-VL + EmbeddingGemma），下载解压即用（GitHub Release 单文件 2GB 上限放不下） |
| 源码仓库 | <10MB | GitHub | 只有代码、文档、脱敏演示截图与脚本 |

需要准备的模型/运行时（放到应用目录对应位置）：

| 文件 | 目录 | 大小 | 用途 | 许可 |
|---|---|---|---|---|
| `Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf` | `models\qwen2.5-vl-7b\` | 4.36 GiB | 视觉识别、质量评估、专题评审 | Apache-2.0 |
| `mmproj-F16.gguf` | `models\qwen2.5-vl-7b\` | 1.26 GiB | 视觉投影（mmproj） | Apache-2.0 |
| `embeddinggemma-300M-Q8_0.gguf` | `models\embeddinggemma\` | 318 MB | 文本嵌入（自然语言搜索） | Gemma Terms of Use |
| `llama-server.exe` + 同目录 DLL | `runtime\llama\` | CUDA 构建 776MB；CPU/Vulkan 更小 | 本地推理运行时（b12430 实测）；**无模型包已自带** | MIT（llama.cpp）+ NVIDIA CUDA 运行库 EULA |

**两种准备方式（推荐脚本，带 SHA256 校验）**：

```powershell
# 1) 已有模型文件：校验或从本地目录复制（哈希见 scripts\model_sources.json）
.venv\Scripts\python.exe scripts\download_models.py --check --target-dir models
.venv\Scripts\python.exe scripts\download_models.py --source-dir D:\your_models --target-dir models

# 2) 自动下载：清单已内置 ModelScope / hf-mirror / HuggingFace 直链，按源选择
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --source modelscope
# 或自定义镜像基址
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --base-url https://你的镜像/模型根路径
```

- 默认量化来源：`unsloth/Qwen2.5-VL-7B-Instruct-GGUF`（ModelScope / HuggingFace）与 `ggml-org/embeddinggemma-300M-GGUF`（HuggingFace / hf-mirror），SHA256 与本机实测一致；也可手动下载同名文件放到上表目录后 `--check` 校验（其他量化版本哈希不同，可改 `model_sources.json` 或加 `--skip-hash`）。
- **下载 / 使用 EmbeddingGemma 前请先阅读并同意 Gemma Terms of Use**；`InsightFace buffalo_l`（人脸，非商用研究许可）与 `faster-whisper`（视频转写）当前未启用，公开包默认排除。
- **llama.cpp 运行时**：无模型包已内置官方 Windows CUDA 构建到 `runtime\llama\`；只有从源码运行或想换 CPU/Vulkan 构建时，才从 llama.cpp 官方构建取 `llama-server.exe` 与同目录 DLL 放 `runtime\llama\`（或设置 `SHOTSAGE_LLAMA_DIR` / `LLAMA_SERVER`）。
- 详细说明、环境变量与预留模型见 [docs/MODELS.md](docs/MODELS.md)。
- **首次启动模型准备向导（已内置）**：用无模型包启动时，若检测到模型缺失，会自动弹出向导——选择下载源（ModelScope / hf-mirror / HuggingFace / 本地已有文件夹 / 自定义镜像）→ 阅读并勾选同意模型许可（含 Gemma Terms of Use）→ 一键下载或本地导入（支持断点续传、SHA256 校验、进度与日志）→ 完成后启动器自动拉起模型服务。设置页「模型与性能 → 模型文件管理与下载…」可随时重新打开；命令行同样可用 `scripts\download_models.py`。

## 快速开始

### 方式 A：下载发布包（推荐）

> 新手请先读 [docs/QUICKSTART.md](docs/QUICKSTART.md)（5 分钟图文流程），出问题看 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

1. 从 Releases 下载 `ShotSage-v<版本>-win64-no-models.zip`（压缩包约 0.8GB，解压约 1.2GB），或用 HuggingFace / ModelScope 上的完整模型包；
2. 无模型包请按上面 [模型怎么来](#模型怎么来开源版不含模型权重) 把模型放到 `models\`、运行时放到 `runtime\llama\`（或直接用首次启动向导）；完整模型包已包含，可跳过；
3. 双击 `ShotSage.exe`，等左下角变成「模型就绪」后使用。完整图文说明见随包 `manual\操作手册.html` 与 `使用说明.txt`。

### 方式 B：从源码运行

> Windows 下最省事：双击根目录 **`start.bat`**（自动建 venv、装依赖、启动）。手动方式：

```powershell
git clone <你的仓库地址> shotsage
cd shotsage
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 准备模型与 llama.cpp（见 docs/MODELS.md）：
#   models\qwen2.5-vl-7b\  models\embeddinggemma\  runtime\llama\llama-server.exe + DLL

.venv\Scripts\python.exe desktop\main.py
# 无窗口测试模式
.venv\Scripts\python.exe desktop\main.py --headless --port 8000 --ready-file data\cache\ready.txt
```

路径可用环境变量覆盖：`SHOTSAGE_DATA_DIR`、`SHOTSAGE_MODELS_DIR`、`SHOTSAGE_LLAMA_DIR`、`SHOTSAGE_LOGS_DIR`、`LLAMA_SERVER`、`SHOTSAGE_ROOT`（说明见 [docs/MODELS.md](docs/MODELS.md#4-路径环境变量源码运行--测试隔离)）。

## 技术栈

| 层 | 选型 |
|---|---|
| 桌面壳 | pywebview 6（Windows WebView2），Win32 窗口图标 |
| 前端 | 原生 HTML / CSS / JS 单页，无 Node、无外部 CDN |
| 后端 | Python 3.12、FastAPI、uvicorn（127.0.0.1 随机端口） |
| 推理 | llama.cpp `llama-server.exe`（sidecar 子进程，隐藏窗口；CUDA/CPU 动态后端） |
| 模型 | Qwen2.5-VL-7B-Instruct Q4_K_M + mmproj-F16；EmbeddingGemma-300M Q8_0 |
| 存储 | SQLite（元数据索引 / FTS5 / 质量评估 / 专题评审 / 设置 / 任务）+ LanceDB（向量）+ 本地缩略图缓存 |
| 图像 | Pillow、rawpy/libraw、exifread、numpy |
| 打包 | PyInstaller `--onedir` 绿色目录 |

更详细的设计见 [docs/技术方案.md](docs/技术方案.md)。仓库结构：

```
app/            FastAPI 后端（config/api/appdb/store/pipeline/jobs/quality/presets/media/models_client/hardware）
app/web/        单页前端（index.html / app.css / app.js）与图标
desktop/main.py 桌面启动器（模型生命周期、档位自适应、窗口、单实例）
packaging/      PyInstaller spec（相对路径，不绑定本机目录）
scripts/        模型下载/校验、发布打包、图标生成、基准与开发脚本
tests/          无模型/无 GPU 的单元测试（unittest）
docs/           技术方案、模型说明、操作手册（脱敏演示截图）、使用说明
```

## 数据与隐私

- 原照片/原视频**只读**：应用不修改、不移动源目录；删除默认只移索引与缓存，勾选后才会删除源文件。
- 应用数据都在 `data\`：`app.db`（SQLite）、`lancedb\`（向量）、`thumbs\`/`previews\`（缓存）、`exports\`（默认导出）。
- 不联网、不上传、不收集遥测、不保存任何账号或 Token。
- 设置页可查看数据位置；想清空重建，退出后删除 `data\` 即可（不影响原图）。

## 开发与测试

> 打包与发版的完整步骤见 [docs/BUILD.md](docs/BUILD.md)；让 AI 助手代操作的说明见 [docs/AI-RUNBOOK.md](docs/AI-RUNBOOK.md)。

```powershell
# 单元测试（16 项，无需模型/GPU/真实数据）
.venv\Scripts\python.exe -m unittest discover -s tests -v

# 语法检查
.venv\Scripts\python.exe -m compileall -q app desktop scripts tests
node --check app/web/app.js

# 10,000 张图库数据层基准
.venv\Scripts\python.exe scripts\bench_gallery.py 10000

# 模型校验
.venv\Scripts\python.exe scripts\download_models.py --check --target-dir models

# 打包（生成 dist\ShotSage\ShotSage.exe + _internal\，再把 models\runtime\manual\使用说明 放进去）
.venv\Scripts\python.exe -m PyInstaller packaging\media_search.spec --noconfirm --distpath dist --workpath build

# 生成开源发布目录（只含必需模型、排除受限/预留模型与用户数据；--no-models 出无模型包）
.venv\Scripts\python.exe scripts\prepare_release.py --dist dist\ShotSage --out release --no-models
```

CI（GitHub Actions，`.github/workflows/ci.yml`）：Windows runner 上做语法检查 + 单元测试 + 无模型包的 onedir 构建。

## 开源与许可

- 应用源码：**MIT License**（[LICENSE](LICENSE)）。
- 第三方库、llama.cpp 运行时与模型权重**不适用 MIT**，详见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) 与 [docs/MODELS.md](docs/MODELS.md)。
- **仓库不包含模型权重、llama.cpp 二进制和用户数据**；模型请按说明自行准备并校验 SHA256。
- 注意：`InsightFace buffalo_l` 预训练模型仅限非商业研究使用，当前版本未启用、发布脚本默认排除；`EmbeddingGemma` 适用 Gemma Terms of Use。
- 若你使用/修改本项目，请保留 `LICENSE`、`NOTICE` 及第三方许可说明。

## 路线图

- 视频检索：关键帧抽取 + faster-whisper 转写 + 分段描述
- 人脸检测/聚类与人物相册（需先解决合规模型来源）
- 专题评审增强：同批相似图分组选最优、硬伤一票否决开关、更多门类/团队评审标准
- 发布体验：首次启动自动检测硬件并下载模型/运行时、代码签名、安装器
- 界面与提示词英文版

开发与发布遵循 [docs/OPEN_SOURCE_STANDARD.md](docs/OPEN_SOURCE_STANDARD.md)（开源开发标准）与 [AGENTS.md](AGENTS.md)；欢迎 Issue / PR，参与前请读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [SECURITY.md](SECURITY.md)。
