# AGENTS.md — 给 AI / 自动化协作者的开发约束

本仓库按 [docs/OPEN_SOURCE_STANDARD.md](docs/OPEN_SOURCE_STANDARD.md) 进行开源化开发。动手前先读它；**要安装/启动/测试/排查本项目时，按 [docs/AI-RUNBOOK.md](docs/AI-RUNBOOK.md) 的命令与红线执行**。以下为必须遵守的硬规则：

1. **默认可公开**：不得提交或写入个人照片、真实姓名、本机路径/盘符、账号、Token、模型权重、运行时二进制、用户数据、验收/测试证据。演示截图请用 `scripts/make_demo_data.py` 生成的合成图片重拍。
2. **路径可配置**：代码不写死本机路径；使用 `config.ROOT/DATA_DIR/MODELS_DIR/LOG_DIR/LLAMA_DIR`（支持 `SHOTSAGE_*` 环境变量）与 `LLAMA_SERVER`。
3. **许可随依赖/模型更新**：新增 Python 依赖加入 `requirements.txt`（锁版本）并在 `THIRD_PARTY_LICENSES.md` 登记；新增模型/运行时写入 `scripts/model_sources.json`（大小+SHA256+许可+下载源）与 `docs/MODELS.md`。禁止引入非商用模型（如 InsightFace 预训练）进公开包。
4. **质量门禁**：提交前必须通过
   ```powershell
   python -m compileall -q app desktop scripts tests
   node --check app/web/app.js
   python -m unittest discover -s tests -v
   ```
   并保持 `.github/workflows/ci.yml` 绿灯；涉及界面/模型流程需用真实浏览器/打包版验证。
5. **离线与隐私**：不引入联网遥测/云依赖；保持原照片只读；模型下载只在用户明确同意许可后发起，并校验 SHA256。
6. **文档同步**：功能/界面/流程变化同步更新 `README.md`、`README.en.md`、`CHANGELOG.md`、操作手册/使用说明；发布前写 `docs/RELEASE_NOTES_vX.Y.Z.md`。
7. **发版与审计**：按 `docs/OPEN_SOURCE_STANDARD.md` 第 5、6 节的流程；公开前由独立子代理完成开源前审计与功能验收；`main` 不乱推，公开推送干净快照分支 `opensource`。
8. **版本号由用户拍板**：严禁 AI/协作者自行提升或推算版本号。唯一版本源头是 `app/config.py: APP_VERSION`；只有用户明确给出 `X.Y.Z` 后，才用 `python scripts/bump_version.py <X.Y.Z>` 做一致性更新；AI 不得 git commit / tag / push 决定版本。当前版本号见 `CHANGELOG.md` 与 `scripts/bump_version.py` 的 SemVer 判据。

违反上述规则（例如把个人路径/照片/受限模型/凭据写进仓库或发布包）视为阻断级问题，必须先修复再提交。
