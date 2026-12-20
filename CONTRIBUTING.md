# 贡献指南（Contributing）

感谢愿意帮ShotSage变得更好。提交前请花两分钟看完下面几条。完整规则见 [`docs/OPEN_SOURCE_STANDARD.md`](docs/OPEN_SOURCE_STANDARD.md)（开源开发标准）与 [`AGENTS.md`](AGENTS.md)。

## 开发环境

- 系统：Windows 10/11 x64；Python 3.12；Node 只在检查 `app/web/app.js` 语法时用到（可选）。
- 安装依赖：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

- 运行源码（需要先按 `docs/MODELS.md` 准备模型与 `runtime\llama\` 运行时）：

```powershell
.venv\Scripts\python.exe desktop\main.py                # 桌面窗口
.venv\Scripts\python.exe desktop\main.py --headless --port 8000 --ready-file data\cache\ready.txt
```

- 想隔离数据、不碰默认 `data\`，可设置环境变量：`SHOTSAGE_DATA_DIR`、`SHOTSAGE_MODELS_DIR`、`SHOTSAGE_LLAMA_DIR`（详见 `docs/MODELS.md` 第 4 节）。

## 改动前须知

1. **原图只读**：应用任何路径都不修改、不移动用户照片；删除原片必须显式勾选且二次确认。
2. **不提交重资产**：`models/`、`runtime/`、`dist/`、`data/`、`logs/`、`build/`、`docs/test-*`、`docs/screenshots/` 已被 `.gitignore` 排除，请勿强制加入。
3. **隐私与脱敏**：文档/截图/测试证据里不要出现个人照片、真实路径、账号或机器名；截图请用合成或 CC0 演示图重拍。
4. **模型许可**：不要把 InsightFace 预训练模型或来源不明权重加入仓库/发布包；EmbeddingGemma 需遵守 Gemma 条款。
5. **保留离线与本地优先**：不引入联网遥测/云依赖；模型推理与数据都留在本机。

## 提交前自测

```powershell
.venv\Scripts\python.exe -m compileall -q app desktop scripts tests
node --check app/web/app.js
.venv\Scripts\python.exe -m unittest discover -s tests -v
# 可选：重新打包验证
.venv\Scripts\python.exe -m PyInstaller packaging\media_search.spec --noconfirm --distpath dist_ci --workpath build_ci
```

涉及界面/评审提示词的改动，请额外说明你在什么照片上验证过（不要附个人照片原件；可描述或附脱敏截图）。

## 提交 PR

- 一个 PR 聚焦一件事；标题用「feat/fix/docs/test/refactor: 简述」。
- 说明：改了什么、为什么、怎么验证的；如改了提示词/权重，请贴出前后对比结果（如基准分数或样例输出）。
- 不要提交生成物、缓存、日志、`SHA256SUMS.txt` 的本地临时版本。
- 参与即表示同意你的贡献以 MIT License 授权（与项目一致）。

## 报告问题 / 提建议

- 用仓库 Issue 模板；附版本号（设置页或 `/api/status` 里的 `version`）、系统/显卡（可选）、复现步骤。
- 安全漏洞请按 `SECURITY.md` 私下报告，不要公开贴利用细节。
