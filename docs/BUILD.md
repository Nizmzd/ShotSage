# 从源码到发布包（开发者指南）

> 目标读者：想从源码跑起来、二改、或自己打一个发布包的人。普通用户请看 [QUICKSTART.md](QUICKSTART.md)。

## 1. 环境准备

- Windows 10/11 x64、Python 3.12、Git（前端无 Node 依赖，`node --check` 仅语法门禁用）
- NVIDIA 显卡可选；没有也能跑（CPU 档位，效果一致）

```powershell
git clone <仓库地址> shotsage
cd shotsage
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

或者 Windows 下直接双击仓库根目录的 **`start.bat`**（自动建 venv、装依赖、启动）。

## 2. 质量门禁（提交前必过）

```powershell
.venv\Scripts\python.exe -m compileall -q app desktop scripts tests
node --check app/web/app.js
.venv\Scripts\python.exe -m unittest discover -s tests -v   # 16 项，无需模型/GPU
```

## 3. 从源码运行

```powershell
# 先准备模型（见 docs/MODELS.md 第 2、3 节）：models\qwen2.5-vl-7b\、models\embeddinggemma\、runtime\llama\llama-server.exe
.venv\Scripts\python.exe scripts\download_models.py --check --target-dir models

# GUI 启动
.venv\Scripts\python.exe desktop\main.py

# 无窗口模式（脚本/远程/CI 用）
.venv\Scripts\python.exe desktop\main.py --headless --port 8000 --ready-file data\cache\ready.txt
```

路径全部可用环境变量覆盖（`SHOTSAGE_DATA_DIR` / `SHOTSAGE_MODELS_DIR` / `SHOTSAGE_LLAMA_DIR` / `SHOTSAGE_LOGS_DIR` 等，见 [MODELS.md 第 5 节](MODELS.md#5-路径环境变量源码运行--测试隔离)）。

## 4. 打包 EXE（PyInstaller onedir 绿色目录）

```powershell
.venv\Scripts\python.exe -m PyInstaller packaging\media_search.spec --noconfirm --distpath dist --workpath build
```

产物：`dist\ShotSage\ShotSage.exe` + `_internal\`。随后把 `models\`、`runtime\llama\`、`docs\manual\`、`docs\使用说明.txt` 放/拷进该目录（发布脚本会自动处理，见下一步）。

> ⚠️ **重打包会整体清空 `dist\ShotSage\`**（含已放入的 models/manual），且打包版正在运行时会因 `data\app.db` 文件锁失败——重打包前先退出应用，打包后重做组装步骤。

## 5. 生成开源发布目录

```powershell
# 无模型包（推荐发布形态；已内置 llama.cpp CUDA 运行时）
.venv\Scripts\python.exe scripts\prepare_release.py --dist dist\ShotSage --out release --no-models --zip

# 含必需模型的完整包（去掉 --no-models）
.venv\Scripts\python.exe scripts\prepare_release.py --dist dist\ShotSage --out release --zip
```

脚本自动：从仓库取手册/文档/许可全文、强制排除 `insightface` / `faster-whisper` / `data\` / `logs\`、生成 `SHA256SUMS.txt` 与 zip、补根目录《使用说明.txt》（源文件在 `docs\使用说明.txt`）。**不要手工往发布目录塞文件**，改了内容就重跑脚本。

## 6. 发布前校验

```powershell
# zip 哈希与 release\SHA256SUMS.txt 比对
Get-FileHash release\ShotSage-v*-win64-no-models.zip -Algorithm SHA256

# 目录内全量校验
cd release\ShotSage-v*-win64-no-models
Get-Content SHA256SUMS.txt | ForEach-Object { ... }   # 或用任意 sha256 工具逐条核对
```

检查点：顶层文件齐全（LICENSE/NOTICE/README*/CHANGELOG/CONTRIBUTING/SECURITY/AGENTS/使用说明.txt/manual/docs 副本）；无 `models\data\logs\.gguf\.onnx`；`manual\images` 为脱敏截图。

## 7. 维护者发版（本仓库约定）

按 [OPEN_SOURCE_STANDARD.md](OPEN_SOURCE_STANDARD.md) 第 5、6 节执行，要点：

1. 更新 `CHANGELOG.md` 与 `docs/RELEASE_NOTES_vX.Y.Z.md`；
2. 过第 2 节门禁 + 真实打包版回归；
3. **独立子代理做开源前审计与验收**（引用组件/许可/隐私/功能）；
4. 刷新孤立快照分支 `opensource`（单提交、树与 main 一致），**只推该分支**：`git push -u origin opensource:main`；
5. 打 tag（如 `v0.6.0-os`），上传 zip 与 `SHA256SUMS.txt` 到 GitHub Releases。
