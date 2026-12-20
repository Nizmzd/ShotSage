# AI 代理操作手册（Runbook）

> 给想用 AI 助手（Claude / CodeBuddy / Copilot Agent 等）来安装、启动、测试本项目的你：把本文档连同问题一起丢给 AI，它就知道该怎么下手。人类开发者同样适用。
> 开发约束的完整硬规则见 [AGENTS.md](../AGENTS.md)。

## 1. 这个项目一分钟看懂

Windows 本地离线照片 AI 检索桌面应用。**桌面壳（pywebview）→ 本机 FastAPI（`app/`）→ llama.cpp 子进程跑 2 个 GGUF 模型**；元数据/关键词走 SQLite，向量走 LanceDB；前端是无构建的单页（`app/web/`）。原图只读，一切产物在 `data\` 与 `logs\`。

```
app/            FastAPI 后端（config/api/appdb/store/pipeline/jobs/quality/presets/media/models_client/hardware）
app/web/        单页前端（index.html / app.css / app.js，无构建、无 CDN）
desktop/main.py 桌面启动器（模型生命周期、档位自适应、窗口、单实例）
scripts/        模型下载校验、发布打包、基准、演示数据
packaging/      PyInstaller spec
tests/          16 项单元测试（不需要模型/GPU/真实数据）
docs/           QUICKSTART / TROUBLESHOOTING / BUILD / MODELS / 技术方案
```

## 2. 启动与验证（可直接执行的命令）

```powershell
# 依赖（若无 .venv）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 模型三连：校验 / 本地导入 / 直链下载（约 6GB，勿在未获用户同意时下载）
.venv\Scripts\python.exe scripts\download_models.py --check --target-dir models
.venv\Scripts\python.exe scripts\download_models.py --source-dir <本地模型目录> --target-dir models
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --source modelscope

# 无窗口启动（推荐给 AI 代理做自动化验证）
.venv\Scripts\python.exe desktop\main.py --headless --port 8000 --ready-file data\cache\ready.txt
```

**就绪判定**：`--ready-file` 指定的文件出现即后端就绪；随后逐项核对：

| 检查 | 期望 |
|---|---|
| `GET http://127.0.0.1:8000/api/status` | `version`=当前版本、`models_installed`、`vl`/`emb` 就绪布尔 |
| `GET /api/setup/status` | `ready`、`missing_files`（无模型时=3）、`runtime.exists=true`、`display_path` 为相对路径、`sources`=5 |
| `GET /api/search?q=测试` | 200（有数据时返回结果） |
| `logs\launcher.log` | 无 Traceback |

## 3. 环境变量（隔离测试用）

| 变量 | 默认 | 用途 |
|---|---|---|
| `SHOTSAGE_DATA_DIR` | `<ROOT>\data` | 数据目录（SQLite/LanceDB/缩略图） |
| `SHOTSAGE_MODELS_DIR` | `<ROOT>\models` | 模型目录 |
| `SHOTSAGE_LLAMA_DIR` | `<ROOT>\runtime\llama` | llama-server 目录 |
| `SHOTSAGE_LOGS_DIR` | `<ROOT>\logs` | 日志目录 |
| `LLAMA_SERVER` | 空 | 直接指定 llama-server.exe（优先级最高） |
| `VL_URL` / `EMB_URL` | 127.0.0.1:8080 / 8081 | 已有模型服务直连（调试） |

完整表见 [MODELS.md 第 5 节](MODELS.md#5-路径环境变量源码运行--测试隔离)。**测试隔离的标准做法**：把三个 DIR 都指到临时目录，测完删除。

## 4. 排查取证入口

- `logs\launcher.log`：启动全过程（模型等待/拉起/错误）——**定位问题先看它**
- `logs\stdout.log` / `logs\stderr.log`：后台输出
- `data\app.db`：SQLite（assets_meta / asset_quality / preset_sessions 等）
- 常见故障速查：[TROUBLESHOOTING.md](TROUBLESHOOTING.md)

## 5. 红线（AI 代理必读）

1. **不动用户数据**：不导入/删除/修改用户已入库照片与质量评估；`data\`、用户图库只读，除非用户明确要求。
2. **不擅自下大文件**：模型约 6GB，仅在用户同意后用向导/脚本下载；不 pip 安装未声明的依赖。
3. **不写死路径**：一律用 `config` 与 `SHOTSAGE_*` 环境变量；不把本机绝对路径写进代码/文档。
4. **隐私**：不提交个人照片/凭据/用户数据；演示与截图用 `scripts/make_demo_data.py` 合成数据。
5. **改动后过门禁**（compileall / node --check / unittest 16 项）再提交；发版流程见 [BUILD.md 第 7 节](BUILD.md#7-维护者发版本仓库约定)。
