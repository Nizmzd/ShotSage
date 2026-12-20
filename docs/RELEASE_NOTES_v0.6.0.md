# 版本发布说明 · ShotSage v0.6.0

> 本文件是首版开源 Release Notes 草稿，发布时按需替换 `<仓库地址>` 与下载链接。

## 这是什么

ShotSage 是一个 Windows 本地离线 AI 照片管理与挑片工具：
- 本地视觉模型逐张生成中文描述/标签，支持自然语言搜索（向量 + 关键词混合检索）；
- 导入自动生成「摄影师视角」质量评估（7 维 + 客观校正 + RAW 隐藏信息）；
- 相册式图库：按拍摄年月时间轴、月份分组、分页无限滚动、5 种排序、质量/年月筛选（上万张毫秒级）；
- AI 专题评审（手动触发）：8 个摄影门类预设 + 自定义自然语言标准（可写权重），对勾选的照片批量评审、按分排序并给出完整报告；
- 原照片只读、不联网、不上传。

## 下载哪个

| 文件 | 大小 | 说明 |
|---|---|---|
| `ShotSage-v0.6.0-win64-no-models.zip` | 压缩包 ≈0.8GB（解压 ≈1.2GB） | **推荐**。含程序、CUDA 版 llama.cpp 运行时、手册、许可文件与许可全文（`THIRD_PARTY_LICENSES/`）；首次启动会出现「模型准备向导」，选择 ModelScope / hf-mirror / HuggingFace / 本地目录即可下载并校验模型（约 6GB） |
| 完整模型包（HuggingFace / ModelScope） | ≈7GB | 已含 Qwen2.5-VL-7B-Instruct Q4_K_M + EmbeddingGemma-300M Q8_0 与运行时，解压即用 |
| 源码 | <10MB | `<仓库地址>`（分支 `opensource`） |

> 模型权重不随 GitHub Release 仓库分发；`SHA256SUMS.txt` 附在 Release 附件中，可校验下载完整性。

## 安装与首次运行

> 图文版：源码仓库 [docs/QUICKSTART.md](QUICKSTART.md)（5 分钟上手）；遇到问题看 [docs/TROUBLESHOOTING.md](TROUBLESHOOTING.md)。

1. 解压 `ShotSage-v0.6.0-win64-no-models.zip`（或完整模型包）；
2. 双击 `ShotSage.exe`（Windows 10/11 x64，需系统 WebView2 Runtime，一般自带）；
3. 无模型包会弹出「首次使用 · 准备本地模型」：
   - 选择下载源（ModelScope 国内推荐 / hf-mirror / HuggingFace）或「本地已有模型文件夹」；
   - 阅读并勾选同意模型许可（Qwen2.5-VL Apache-2.0；EmbeddingGemma Gemma Terms of Use）；
   - 点击开始，支持断点续传与 SHA256 校验，完成后自动启动识别服务（约 10–20 秒）；
4. 发布包内没有 Python 脚本，普通用户用向导即可；源码仓库用户可用 `scripts\download_models.py --check / --source modelscope` 校验或下载模型（详见源码仓库 `docs/MODELS.md`）。

## 硬件要求

- 无需独立显卡：有 NVIDIA 显卡自动 GPU 加速（显存不足自动分层）；核显/无独显自动用 CPU 跑同一个模型（较慢但结果一致），设置页可手动切「仅用 CPU」。
- 纯 CPU 建议 16GB 以上内存；完整包约 9GB（无模型包 + 模型约 7.5GB 磁盘）。

## 主要更新（v0.6.0）

- 相册式大图库：SQLite 索引 + FTS5 + 分页无限滚动 + 年月时间轴 + 5 种排序 + 混合检索（10k 基准毫秒级）；
- AI 专题评审：8 个摄影门类预设 + 自定义自然语言标准，手动集合批量评估、会话管理、详情报告；
- 首次启动模型准备向导（下载源切换 / 许可确认 / 断点续传 / SHA256 校验 / 进度 / 完成后自动加载）；
- 开源化：MIT 许可、依赖锁定、环境变量路径、单测与 CI、干净发布脚本、脱敏手册截图（演示照片为程序合成图片）。

更早历史见 [CHANGELOG.md](../CHANGELOG.md)。

## 许可与合规

- 应用代码：MIT（见 `LICENSE`）。
- 第三方组件与运行时：见 `THIRD_PARTY_LICENSES.md` 与 `THIRD_PARTY_LICENSES/` 许可全文目录（含 48 个依赖的版权/许可文本、rawpy/LibRaw、PyInstaller、llama.cpp、NVIDIA CUDA 运行库 EULA、LLVM OpenMP、MSVC 运行库、Python PSF 许可等）。
- 模型：Qwen2.5-VL-7B-Instruct 为 Apache-2.0；EmbeddingGemma-300M 适用 Gemma Terms of Use（非 OSI 许可，含使用限制）；两者均不随源码仓库分发。
- 未启用的人脸模型 InsightFace buffalo_l 仅限非商业研究，不在任何公开发布包中。

## 已知限制

- 视频检索、人脸聚类尚未接入（模型预留未启用）；
- 首次识别/评审耗时取决于显卡与显存；CPU 模式较慢；
- 界面与部分提示词目前以中文为主，英文界面在路线图中；
- 无自动更新与代码签名（下载请核对 `SHA256SUMS.txt`）。

## 反馈

欢迎在 `<仓库地址>/issues` 反馈问题；安全问题请按 `SECURITY.md` 私下报告。
