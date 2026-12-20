# 第三方组件与模型许可说明

> 本文件是索引性说明，不构成法律意见；**完整许可文本**随仓库放在 `docs/licenses/`，随发布包放在 `THIRD_PARTY_LICENSES/`（由 `scripts/collect_licenses.py` 从已安装依赖的 dist-info 收集，运行时/模型声明人工维护）。正式发布前请以各项目仓库 / 模型卡原文为准。
> ShotSage自身代码采用 **MIT License**（见 `LICENSE`）；下列第三方组件、运行时与模型权重 **不适用 MIT**，各自保留原许可。

## 一、直接依赖（`requirements*.txt`，版本为 v0.6.0 实测锁定）

| 组件 | 版本 | 许可 | 说明 |
|---|---|---|---|
| FastAPI | 0.168.2 | MIT | Web API 框架 |
| Uvicorn（`[standard]`） | 0.58.0 | BSD-3-Clause | ASGI 服务器；standard extras 见下方传递依赖 |
| Pydantic | 2.14.4 | MIT | 数据校验 |
| Requests | 2.34.2 | Apache-2.0 | HTTP 客户端（含 NOTICE） |
| Pillow | 13.0.0 | MIT-CMU（HPND） | 图像处理 |
| rawpy | 0.28.0 | MIT；内置 LibRaw 为 LGPL-2.1 / CDDL 双许可 | 相机 RAW 解码（动态库可替换，许可全文见 `docs/licenses/rawpy-0.28.0/`） |
| exifread | 3.5.1 | BSD-3-Clause | EXIF 读取 |
| NumPy | 2.5.5 | BSD-3-Clause | 数值计算（含其子库许可文件） |
| LanceDB | 0.42.1 | Apache-2.0 | 本地向量库 |
| PyArrow | 26.0.1 | Apache-2.0 | 列式数据（含 NOTICE） |
| pywebview | 6.2.1 | BSD-3-Clause | 桌面窗口（系统 WebView2 Runtime） |
| PyInstaller（仅构建工具） | 6.22.3 | GPL-2.0-or-later，带 bootloader 例外 | 产物不受 GPL 传染；发布包附其 COPYING |
| faster-whisper / onnxruntime（可选未启用） | 1.2.1 / 1.32.0 | MIT / MIT | 仅列入 `requirements-optional.txt`，v0.6.0 运行时未使用、公开包不含 |

## 二、随包传递依赖（由直接依赖 / PyInstaller 收集带入）

| 组件 | 版本 | 许可 | 来源 |
|---|---|---|---|
| Starlette | 1.10.0 | BSD-3-Clause | FastAPI |
| AnyIO | 4.16.0 | MIT | Starlette |
| h11 | 0.16.0 | MIT | uvicorn |
| Click | 8.5.1 | BSD-3-Clause | uvicorn |
| httptools | 0.9.0 | MIT（vendored http-parser MIT） | uvicorn[standard] |
| websockets | 17.4 | BSD-3-Clause | uvicorn[standard] |
| watchfiles | 1.3.0 | MIT | uvicorn[standard] |
| python-dotenv | 1.2.4 | BSD-3-Clause | uvicorn[standard] |
| PyYAML | 6.0.5 | MIT | uvicorn[standard] |
| colorama | 0.4.6 | BSD-3-Clause（classifier: BSD） | uvicorn[standard] / 终端颜色 |
| typing_extensions | 4.16.0 | PSF-2.0 | 多处 |
| typing-inspection | 0.4.5 | MIT | pydantic |
| annotated-types | 0.8.0 | MIT | pydantic |
| annotated-doc | 0.0.7 | MIT | FastAPI |
| pydantic-core | 2.50.5 | MIT | pydantic |
| opentelemetry-api | 1.46.2 | Apache-2.0 | lancedb |
| charset-normalizer | 3.5.3 | MIT | requests |
| idna | 3.22 | BSD-3-Clause | requests |
| urllib3 | 2.8.1 | MIT | requests |
| certifi | 2026.11.20 | MPL-2.0 | requests |
| deprecation | 2.1.0 | Apache-2.0 | lancedb |
| packaging | 26.4 | Apache-2.0 或 BSD-2-Clause（双许可） | 多处 |
| tqdm | 4.70.2 | MPL-2.0 AND MIT | lancedb |
| lance-namespace / lance-namespace-urllib3-client | 0.13.0 | Apache-2.0 | lancedb |
| httpx2 / httpcore2 | 2.18.1 | BSD-3-Clause | lancedb |
| python-dateutil | 4.0.0 | Apache-2.0（或 BSD-3，以许可文件为准） | lancedb |
| tzdata | 2026.6 | Apache-2.0 | python-dateutil |
| cffi | 2.1.1 | MIT-0 | pywebview/pythonnet |
| pycparser | 3.12 | BSD-3-Clause | cffi |
| pythonnet / clr_loader | 3.2.1 / 0.3.1 | MIT | pywebview（.NET 绑定） |
| proxy_tools | 0.1.0 | MIT | pywebview |
| bottle | 0.13.5 | MIT | pywebview 内置 HTTP 服务 |
| setuptools（vendor 部分） | 84.2.1 | MIT | PyInstaller 运行时依赖 |

> 上述每个包的版权声明与许可全文收集在 `docs/licenses/<Name>-<ver>/`（发布包内 `THIRD_PARTY_LICENSES/<Name>-<ver>/`），清单索引见 `docs/licenses/INDEX.json`；无独立许可文件的包（lance-namespace 系、proxy_tools）以 `NOTICE.txt` 指向 `_standard/Apache-2.0.txt`、`_standard/MIT.txt`。

## 三、推理运行时与系统组件

| 组件 | 许可 | 说明 |
|---|---|---|
| llama.cpp（b12430，`llama-server.exe` 及 ggml DLL） | MIT | 随包 `runtime\llama\` 来自官方 Windows 构建；许可全文 `docs/licenses/runtime/llama.cpp-MIT.txt` |
| NVIDIA CUDA 运行库（`cudart64_13.dll`、`cublas64_13.dll`、`cublasLt64_13.dll`） | NVIDIA CUDA Toolkit EULA / cuBLAS / cuDART 条款（非 MIT） | 仅随 `runtime\llama\` 的 CUDA 构建分发；声明见 `docs/licenses/runtime/NVIDIA-CUDA-Runtime-Notice.txt` |
| LLVM OpenMP 运行库（`libomp.dll`） | Apache-2.0 with LLVM Exceptions | 许可全文 `docs/licenses/runtime/LLVM-OpenMP-LICENSE.txt`（原 `runtime\llama\LICENSE-LLVM-OpenMP`） |
| Microsoft VC++ 运行库（`MSVCP140.dll`/`VCRUNTIME140*.dll`） | Microsoft Visual Studio 可再分发条款 | 声明见 `docs/licenses/runtime/Microsoft-VC-Runtime-Notice.txt` |
| Microsoft Edge WebView2 Runtime | Microsoft 条款 | 系统组件，不随包分发；声明见 `docs/licenses/runtime/WebView2-Notice.txt` |
| Python 3.12 运行时（`python312.dll` 等） | PSF License | 许可全文 `docs/licenses/python-3.12/PSF-LICENSE.txt` |

## 四、模型权重（不随源码仓库分发）

| 模型 | 用途 | 默认文件 | 许可 | 说明 |
|---|---|---|---|---|
| Qwen2.5-VL-7B-Instruct（GGUF Q4_K_M + mmproj-F16） | 图片识别与质量/专题评审 | `models\qwen2.5-vl-7b\` | Apache-2.0（原模型卡为准） | 量化来源 `unsloth/Qwen2.5-VL-7B-Instruct-GGUF`；声明见 `docs/licenses/models/Qwen2.5-VL-7B-Instruct-NOTICE.txt` |
| EmbeddingGemma-300M（GGUF Q8_0） | 文本嵌入 768 维 | `models\embeddinggemma\` | **Gemma Terms of Use（非 OSI，含使用限制）** | 来源 `ggml-org/embeddinggemma-300M-GGUF`；下载向导/脚本强制勾选同意；声明见 `docs/licenses/models/EmbeddingGemma-300M-NOTICE.txt` |
| InsightFace buffalo_l（ONNX，预留未启用） | 人脸检测/特征 | **不在公开包** | 仅限非商业研究用途 | 严禁随公开/商用发布包分发；`scripts/prepare_release.py` 不再提供打入该模型的选项 |
| faster-whisper-medium（预留未启用） | 视频转写 | **不在公开包** | 代码 MIT（Whisper 权重以其模型卡为准） | 公开包默认排除 |

## 五、发布包中的许可文件位置

- 发布包根目录：`LICENSE`、`NOTICE`、`THIRD_PARTY_LICENSES.md`、`README.md`、`README.en.md`、`CHANGELOG.md`、`CONTRIBUTING.md`、`SECURITY.md`、`AGENTS.md`、`使用说明.txt`、`SHA256SUMS.txt`。
- `THIRD_PARTY_LICENSES/`：`<Name>-<ver>/` 各依赖版权与许可全文、`_standard/`（Apache-2.0 / MIT / BSD-3-Clause 标准文本）、`python-3.12/PSF-LICENSE.txt`、`runtime/`、`models/` 声明。
- `runtime\llama\` 内同时放 `llama.cpp-MIT.txt`、`NVIDIA-CUDA-Runtime-Notice.txt`、`Microsoft-VC-Runtime-Notice.txt`、`LICENSE-LLVM-OpenMP`。
- `manual\`：操作手册（演示截图为程序合成图片，不含个人身份信息）；`manual\MODELS.md`、`manual\RELEASE_NOTES_v0.6.0.md`、`manual\README.md`。

## 六、发布前检查清单

1. 运行 `python scripts/collect_licenses.py` 更新 `docs/licenses/`（新增/升级依赖后必须重跑）。
2. 确认发布包内 `THIRD_PARTY_LICENSES/` 与 `docs/licenses/` 内容一致，且 `runtime\llama\` 内含运行时许可声明。
3. 不要在公开包中放入 `models\insightface\`、`models\faster-whisper-medium\`、`data\`、`logs\` 或个人素材；`prepare_release.py` 已强制排除。
4. 对模型/量化文件来源与许可再次核对（模型卡可能更新）。
