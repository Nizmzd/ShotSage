# 开源开发标准（Open-Source Development Standard）

> 适用范围：ShotSage（ShotSage）项目及后续任何准备开源/已开源的项目。
> 本文件是**默认开发标准**：每次提交代码、新增依赖、引入模型、改界面/文档、发版本都按这里的清单执行。
> 项目内 `AGENTS.md` 是对 AI/自动化协作者的同等约束；`CONTRIBUTING.md` 面向人类贡献者。

## 1. 核心原则（五条铁律）

1. **默认可公开（Open-by-default）**：仓库里的任何内容都假设明天会被公开。不提交个人照片、真实姓名/路径/账号、机器名、凭据、模型权重、运行时二进制、用户数据、验收证据与缓存。
2. **许可清晰且分层**：
   - 自有代码：MIT（`LICENSE`）；文档/图标随项目同许可（如另选需在 README 写明）。
   - 第三方依赖、运行时、模型：**不适用 MIT**，必须登记到 `THIRD_PARTY_LICENSES.md`（名称、版本、用途、许可、注意事项）与 `docs/MODELS.md`。
   - 任何新增依赖/模型：先查许可，再决定能不能用、能不能随发布包分发。
3. **离线、只读、最小权限**：应用不主动联网（除用户显式发起的模型下载）、不上传照片与遥测、不保存凭据；用户原文件只读；数据只写应用目录（可用环境变量重定向）。
4. **可验证（质量门禁）**：每次提交必须通过 `compileall` + `node --check` + `unit tests`；涉及界面/模型流程要有可复现验证；CI 必须绿。
5. **可复现发布**：依赖版本锁定（`requirements*.txt`）；模型文件用大小 + SHA256 清单（`scripts/model_sources.json`）固定；发布物由脚本生成并附 `SHA256SUMS.txt`；代码与重资产分离（仓库 / GitHub Release / 模型站）。

## 2. 提交前检查清单（Definition of Done）

| 类别 | 检查项 |
|---|---|
| 代码 | 无硬编码本机路径/盘符（用相对路径或 `SHOTSAGE_*` / `LLAMA_SERVER` 环境变量）；离线下可用；错误信息清晰；不破坏既有功能 |
| 依赖 | 新增 Python 包 → 写入 `requirements.txt`（锁版本）+ 在 `THIRD_PARTY_LICENSES.md` 登记许可；新增预留功能放 `requirements-optional.txt`；不引入未声明依赖 |
| 模型 | 不把权重写进仓库；在 `scripts/model_sources.json` 记录来源/大小/SHA256/许可；非商用或限制性许可模型（如 InsightFace）不得进入公开包；需同意的许可（Gemma）在界面/文档提示 |
| 隐私 | 运行 `git grep -I -E "个人姓名/用户名/本机盘符路径/私有目录名"` 自查；截图/演示数据只用合成或 CC0 素材（`scripts/make_demo_data.py`）；不提交验收/测试证据（保留 `.gitignore`） |
| 许可 | 新文件/资源确认可随 MIT 发布；改动第三方代码需保留其许可声明；更新 `NOTICE`（如有新增归属） |
| 测试 | `python -m unittest discover -s tests -v` 全过；为新逻辑补单测（无 GPU/无模型可跑）；必要时跑 `scripts/bench_gallery.py`、打包冒烟 |
| 界面/交互 | 用无头浏览器或真实验收子代理验证关键路径；`node --check app/web/app.js`；无 JS 异常、无破图 |
| 文档 | `README.md`（中）+ `README.en.md`（英）+ `CHANGELOG.md` 同步；操作手册/使用说明涉及界面变化时更新；新环境变量写进 `docs/MODELS.md` |
| 发布 | `pyinstaller packaging/media_search.spec` 成功；`scripts/prepare_release.py` 生成干净目录（排除 `data/ logs/ insightface faster-whisper`）；附 `LICENSE / NOTICE / THIRD_PARTY_LICENSES / 手册 / SHA256SUMS.txt` |
| 分支 | 开发分支 `main` 可含历史；公开快照放独立干净分支（当前 `opensource`，单提交或干净历史）；公开前由**独立子代理**做一次审计与验收 |

## 3. 许可准入规则

| 类型 | 允许 | 需注意 | 禁止 |
|---|---|---|---|
| 代码依赖 | MIT / BSD / Apache-2.0 / ISC / HPND 等宽松许可 | LGPL（动态链接+附许可与可替换说明，如 rawpy/LibRaw）；GPL 工具仅作构建工具（PyInstaller bootloader 例外） | 无许可、来源不明、AGPL 直接并入核心 |
| 模型权重 | Apache-2.0 / MIT | Gemma Terms of Use 等**受限但可再分发**：需提示并接受条款、随附声明，不得当作 OSI 许可 | 仅限非商业/研究用途（如 InsightFace 预训练模型）；不明来源 |
| 数据/素材 | 自生成（`make_demo_data.py`）、CC0 | CC-BY 需署名 | 个人照片、未授权截图、隐私数据 |
| 字体/图标 | 自绘图标（`scripts/make_icon.py`） | 系统字体仅引用不打包 | 未授权商业字体/图标包 |

## 4. 模型与重资产分发规则

- **仓库**：不含 `models/ runtime/ dist/ data/ logs/ build/` 与测试证据；`git status` 干净。
- **GitHub Releases**：放无模型包（约 1.2GB）+ `SHA256SUMS.txt`；单文件 ≤2GB。
- **模型站（HuggingFace / ModelScope）**：放完整模型包或模型源文件；记录提交/版本与哈希；国内首推 ModelScope / hf-mirror，海外 HuggingFace。
- **运行时**：llama.cpp 用官方构建；无模型包含 CUDA 构建，CPU/Vulkan 可选；`LLAMA_SERVER`/`SHOTSAGE_LLAMA_DIR` 可覆盖。
- **缺失模型体验**：启动器不崩溃，进入「模型准备向导」；下载/导入后有大小+SHA256 校验、断点续传、进度、许可确认；完成后自动拉起模型服务。

## 5. 发版流程

### 5.0 版本号治理（谁拍板）

- **版本号只由项目所有者（用户）决定**，AI / 协作者不得自行推算或提升版本号。AI 可以建议该升 MAJOR/MINOR/PATCH，但**必须等用户明确给出版本号**才动手。
- 采用语义化版本 `MAJOR.MINOR.PATCH`：
  - **MAJOR**（如 0.x → 1.0）：不兼容变更、里程碑正式发布；
  - **MINOR**（如 0.6.0 → 0.7.0）：向下兼容的新功能；
  - **PATCH**（如 0.6.0 → 0.6.1）：向下兼容的 bug 修复。
- 唯一版本源头是 `app/config.py: APP_VERSION`；`CHANGELOG.md`、`RELEASE_NOTES`、tag 必须与之对齐。
- 提升版本用 `python scripts/bump_version.py <X.Y.Z>`（严格人工传入；脚本只做一致性更新，**不 commit / 不 tag / 不 push**）。`--dry-run` 可先预览。
- 「未发布（Unreleased）」段用于累积尚未定版的变更；只有用户拍板后才提升为正式版本段。

1. 改 `app/config.py` 版本号 + `CHANGELOG.md` + 必要时 `RELEASE_NOTES_vX.Y.Z.md`（可由 `bump_version.py` 代为一致性更新）。
2. 全量校验：`compileall`、`node --check`、`unittest`、10k benchmark（如动数据层）。
3. 打包：`pyinstaller packaging/media_search.spec --noconfirm --distpath dist --workpath build`，把 `models/runtime/manual/使用说明` 放入绿色包（仅本地）。
4. 回归：对真实用户数据只读验证 + 独立验收子代理（真实 GUI/接口/模型）。
5. 生成发布物：`python scripts/prepare_release.py --dist dist/ShotSage --out release [--no-models] [--zip]`。
6. **独立子代理开源前审计**：核对引用组件/许可/隐私/硬编码路径/文档一致性，输出问题清单并修复、复验。
7. 更新公开快照分支 `opensource`（干净历史），确认 `git grep` 无敏感信息后推送 `opensource:main`。
8. 打 tag、写 Release Notes、上传 `SHA256SUMS.txt`。

## 6. 审计要求（何时做）

- 任何公开发布 / 新增第三方依赖 / 新增模型 / 新增媒体素材之前；
- 至少由**独立子代理**执行一次：许可与引用清单审计 + 脱敏扫描 + 功能验收；审计报告存档（本地 `docs/test-oss/`），发现问题按 P0/P1/P2 修复并复验后才能发布。
