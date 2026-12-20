# 更新日志（Changelog）

本项目遵循语义化版本（`MAJOR.MINOR.PATCH`）。

## 未发布（Unreleased）

- **品牌更名**：应用英文名定为 **ShotSage**（原名「拾光 ShiGuang」；经查重，同功能 App 已有十余款、商标近似风险高）。界面、打包（`ShotSage.exe`）、环境变量（`SHIGUANG_*` → `SHOTSAGE_*`）与文档全面更名；历史版本条目与发布说明同步更名。
- 修复：图库照片全部删除后卡在骨架屏加载状态，不显示「图库还是空的」空状态（`loadAssets()` 渲染前未复位 `lib.loading`）；空库首次打开的同类问题一并修复。

## v0.6.0 — 2026-12-19

- **文档补全（面向新手与 AI 代理）**：新增 `docs/QUICKSTART.md`（5 分钟零门槛上手）、`docs/TROUBLESHOOTING.md`（常见问题排查与日志取证）、`docs/BUILD.md`（源码运行→打包→发布全流程）、`docs/AI-RUNBOOK.md`（AI 代理操作手册：启动/健康检查/环境变量/红线）；新增根目录 `start.bat`（Windows 源码一键启动：自动建 venv 装依赖，CRLF）。

- **万级图库浏览**：新增 SQLite 元数据索引 `assets_meta`（拍摄时间 EXIF 优先 + 索引）、FTS5(trigram) 关键词索引（短词 LIKE 兜底）；LanceDB 仅负责向量检索；启动自动对账迁移旧数据。
- 新接口：`/api/gallery/assets`（分页/排序/质量筛选/年月筛选/关键词）、`/api/gallery/timeline`（年月计数）、`/api/gallery/ids`（全选当前筛选）；搜索升级为「向量 + 关键词」混合检索。
- 新前端图库：每页 36 张无限滚动、年月时间轴 chips、按月份分组标题、5 种排序、服务端筛选、跨页选择、320px 缩略图。
- **AI 专题评审**（手动触发、不随导入自动运行）：8 个摄影门类预设（人像/婚纱婚礼/风光/建筑城市/动物鸟类/植物花卉/美食/街头纪实，各 6 维度权重 100）+ 自定义自然语言标准（支持权重）；后台任务队列、会话管理（取消/删除/重新运行）、结果按专题分降序、详情抽屉完整报告与历史记录；`/api/presets`、`/api/preset/sessions*`、`/api/preset/asset/{id}`。
- 性能基准脚本 `scripts/bench_gallery.py`：10,000 张规模分页首页约 2ms、深翻 9990 条约 10ms、时间轴约 7ms。
- 修复：已有历史会话时新建专题评审偶发详情区停在空状态的竞态。
- **首次启动模型准备向导**：检测模型缺失自动弹出向导；支持 ModelScope / hf-mirror / HuggingFace / 本地文件夹 / 自定义镜像；必须勾选同意模型许可；断点续传、多源回退、SHA256 校验、进度/日志；完成后启动器自动拉起模型服务；设置页「模型文件管理与下载…」可重开；同时提供 `/api/setup/*` 接口。
- **模型清单与直链**：`scripts/model_sources.json` 内置 Qwen2.5-VL（unsloth GGUF）与 EmbeddingGemma（ggml-org GGUF）在 ModelScope / hf-mirror / HuggingFace 的直链与实测 SHA256。
- **开源准备**：MIT License、第三方及模型许可说明与 `docs/licenses/` 许可全文（48 个依赖 + 运行时/模型声明）、依赖锁定、环境变量路径覆盖、16 项单元测试、CI、模型下载与干净发布脚本（强制排除 insightface/faster-whisper/data/logs，自动从仓库取文档与许可并生成 SHA256SUMS）、中英 README、脱敏手册截图（合成演示图 19 张）、开源开发标准 `docs/OPEN_SOURCE_STANDARD.md` 与 `AGENTS.md`。

## v0.5.0 — 2026-12-19

- 独立应用定名「ShotSage」（原「拾光 ShiGuang」，2026-12-19 查重后更名）并设计新图标（页面/窗口/EXE/favicon）。
- 修复竖屏照片（含 RAW 内嵌预览与 EXIF 旋转位图）缩略图/大图横显。
- 启动不再弹出模型控制台黑框（`CREATE_NO_WINDOW` + `SW_HIDE`）。
- 设置页「模型与性能」面板：硬件识别、当前运行档位与说明、实时显存、模型清单；新增 `/api/system`。
- 低配自适应：llama.cpp `-ngl auto --fit on` 自动全量/分层，显存不足或无独显自动用 CPU（模型/提示词/分辨率不变），GPU 失败自动回退 CPU；可手动选「仅用 CPU」。

## v0.4.0 — 2026-12-18

- 新增「摄影师视角」图片质量评估（7 维 + 客观指标校正 + RAW 隐藏信息 + 松紧尺度 + 分级理由）；图库质量徽标/筛选、详情质量报告、设置质量面板与批量补评。

## v0.3.0 — 2026-12-18

- 新增删除（默认不删原片）、相机 RAW 全链路（rawpy）、原图缩放灯箱、导入任务队列、应用内文件夹浏览器（快捷方式/磁盘/收藏/图片缩略图/单张导入）、编辑描述与重新识别（提示词 v3 防幻觉）。

## v0.2.0 — 2026-12-18

- 首个桌面版：pywebview + FastAPI + LanceDB + SQLite 绿色 EXE；搜索/图库/导入/设置/导出；模型看门狗、单实例复用、缩略图并发锁等稳定性修复。

## v0.1.0 — 2026-12-18

- 本机引擎原型：Qwen2.5-VL 描述 → EmbeddingGemma 嵌入 → LanceDB 检索闭环；提示词与评测脚本。
