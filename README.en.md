# ShotSage

> Offline AI photo search & photo-quality review desktop app for Windows. Find photos with natural language, rate them with a photographer's-eye rubric or category-specific review presets — originals stay read-only, nothing leaves your PC.

[中文 README](README.md) ｜ [Quick start (5 min, 中文)](docs/QUICKSTART.md) ｜ [Troubleshooting (中文)](docs/TROUBLESHOOTING.md) ｜ [Build guide (中文)](docs/BUILD.md) ｜ [AI agent runbook (中文)](docs/AI-RUNBOOK.md) ｜ [Changelog](CHANGELOG.md) ｜ [Contributing](CONTRIBUTING.md) ｜ [Models & licenses](docs/MODELS.md) ｜ [Third-party licenses](THIRD_PARTY_LICENSES.md)

> Note: the in-package UI and detailed guides are currently Chinese-only; the UI text is scheduled for an English pass (see Roadmap). The app itself works fine on any locale of Windows.

![Library](docs/manual/images/01-library.png)

## Features

- **Local vision captioning** — Qwen2.5-VL-7B-Instruct (GGUF Q4_K_M + mmproj-F16) writes Chinese scene/description/objects/OCR/tags for every photo, fully offline.
- **Natural-language search** — EmbeddingGemma-300M (768-d) + LanceDB semantic recall, fused with SQLite FTS5 keyword hits.
- **Album-style library at scale** — SQLite metadata index + FTS5; 36-per-page infinite scroll, year-month timeline chips, month headers, 5 sort modes, quality + month filters, cross-page selection. Millisecond page/timeline/keyword queries at 10k photos (benchmark script included).
- **Photographer's-eye quality assessment** (automatic on import) — 7 dimensions (focus, composition, framing, subject, exposure, light/color, aesthetics) + objective corrections (Laplacian sharpness, histogram, RAW linear highlight/shadow stats), anti-inflation anchors, S/A/B/C/D + 好片/一般/废片 verdict, reasons and retouch advice; loose/standard/strict scales.
- **Camera RAW pipeline** — Sony ARW, Nikon NEF, Canon CR2/CR3, Fujifilm RAF, DNG etc. via rawpy/libraw; auto orientation fix; RAW headroom/dynamic-range analysis.
- **AI thematic review** (manually triggered, never on import) — select photos in the library and review them against 8 photography presets (portrait, wedding, landscape, architecture/city, wildlife/bird, flora, food, street/documentary; each with 6 differentiated weighted dimensions) or your own natural-language criteria with weights. Results are ranked by thematic score (≥80 Recommend / 60–79 Optional / <60 Reject) with full per-dimension reports and history in the detail drawer.
- **File management** — import queue, built-in folder browser, edit description / re-identify, zoomable lightbox, export JSON/CSV, delete (keeps originals by default), reveal in Explorer.
- **Low-spec friendly** — NVIDIA GPU acceleration with automatic layer fit; automatic CPU fallback on iGPU/no-GPU machines with the same model, prompts and resolution (slower, same quality); manual "CPU only" mode.
- **Fully offline** — server binds to 127.0.0.1 only; data lives in the app's own `data\` folder; originals are read-only.

## Platform & requirements

- Windows 10/11 x64 (WebView2 Runtime), Python 3.12 only needed when running from source.
- GPU optional: NVIDIA 8GB+ recommended, CPU mode works (16GB+ RAM recommended).
- Package size ~9GB with all models (required models ≈ 6.0GB; llama.cpp CUDA runtime 776MB).

## Models (never bundled in the source repo)

The source repository and the pull-request CI never contain weights. Releases come in two flavours:

| Artifact | Approx. size | Where | What |
|---|---|---|---|
| **No-models package** (recommended) | ≈1.2GB unzipped (~0.8GB zip) | GitHub Releases | `ShotSage.exe`, `_internal`, bundled `runtime\llama`, manual, license files; prepare models with the steps below |
| **Full model pack** | ≈7GB | HuggingFace / ModelScope | Ready-to-run with the two required models (GitHub Releases cannot host >2GB single assets) |
| Source repo | <10MB | GitHub | Code, docs, sanitized demo screenshots, scripts only |

Required files (place under the app folder):

| File | Directory | Size | Purpose | License |
|---|---|---|---|---|
| `Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf` | `models\qwen2.5-vl-7b\` | 4.36 GiB | Vision captioning, quality & thematic review | Apache-2.0 |
| `mmproj-F16.gguf` | `models\qwen2.5-vl-7b\` | 1.26 GiB | Vision projector | Apache-2.0 |
| `embeddinggemma-300M-Q8_0.gguf` | `models\embeddinggemma\` | 318 MB | Text embeddings (search) | Gemma Terms of Use |
| `llama-server.exe` + DLLs | `runtime\llama\` | 776MB (CUDA) / less for CPU | Local inference runtime (tested b12430); **already bundled in no-models package** | MIT (llama.cpp) + NVIDIA CUDA runtime EULA |

```powershell
# Verify existing files or copy from a local models directory (SHA256 manifest in scripts\model_sources.json)
.venv\Scripts\python.exe scripts\download_models.py --check --target-dir models
.venv\Scripts\python.exe scripts\download_models.py --source-dir D:\your_models --target-dir models

# Or download directly: manifest already contains ModelScope / hf-mirror / HuggingFace URLs
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --source modelscope
# or pass a custom mirror base URL
.venv\Scripts\python.exe scripts\download_models.py --target-dir models --base-url https://your-mirror/models-root
```

- Default quant sources: `unsloth/Qwen2.5-VL-7B-Instruct-GGUF` (ModelScope / HuggingFace) and `ggml-org/embeddinggemma-300M-GGUF` (HuggingFace / hf-mirror); SHA256 matches the tested files. You can also download same-named files manually and run `--check` (other quant sources differ — edit `model_sources.json` or pass `--skip-hash`).
- Read and accept the **Gemma Terms of Use** before downloading/using EmbeddingGemma. `InsightFace buffalo_l` (non-commercial research only) and `faster-whisper` (planned) are disabled and excluded from public release packages.
- The no-models package already bundles the official CUDA llama.cpp runtime in `runtime\llama\`. Only for source runs or swapping builds, put the official llama.cpp Windows build (`llama-server.exe` + DLLs) there, or point `SHOTSAGE_LLAMA_DIR` / `LLAMA_SERVER` at an existing runtime (CPU/Vulkan builds are much smaller).
- Details & environment variables: [docs/MODELS.md](docs/MODELS.md).
- **Built-in first-run model wizard**: when models are missing, the app opens a setup dialog — pick a source (ModelScope / hf-mirror / HuggingFace / local folder / custom mirror), accept the model licenses (including Gemma Terms of Use), then download or import locally with resume, SHA256 verification, progress and logs; the launcher starts the model service automatically when files are ready. Reopen it from Settings → 模型与性能 → 模型文件管理与下载… or use `scripts\download_models.py`.

## Quick start

### A. Download a release

1. Download `ShotSage-v<ver>-win64-no-models.zip` (~0.8GB zip, ~1.2GB unzipped) from Releases, or the full model pack from HuggingFace / ModelScope;
2. For the no-models package, prepare `models\` and `runtime\llama\` as described above; for the full pack, skip;
3. Double-click `ShotSage.exe` and wait for "模型就绪" (models ready).

### B. Run from source

```powershell
git clone <your-repo-url> shotsage
cd shotsage
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
# Put models in models\qwen2.5-vl-7b\, models\embeddinggemma\ and llama-server.exe + DLLs in runtime\llama\
.venv\Scripts\python.exe desktop\main.py
# headless for tests:
.venv\Scripts\python.exe desktop\main.py --headless --port 8000 --ready-file data\cache\ready.txt
```

Path overrides: `SHOTSAGE_DATA_DIR`, `SHOTSAGE_MODELS_DIR`, `SHOTSAGE_LLAMA_DIR`, `SHOTSAGE_LOGS_DIR`, `LLAMA_SERVER`, `SHOTSAGE_ROOT`.

## Tech stack

pywebview (WebView2) · vanilla HTML/CSS/JS · Python 3.12 · FastAPI · uvicorn · llama.cpp `llama-server.exe` (hidden sidecar) · Qwen2.5-VL-7B-Instruct Q4_K_M + EmbeddingGemma-300M Q8_0 · SQLite (metadata/FTS5/quality/review) · LanceDB · Pillow/rawpy/exifread/numpy · PyInstaller onedir.

See [docs/技术方案.md](docs/技术方案.md) (Chinese) for architecture and design notes.

## Development & tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v      # 16 unit tests, no GPU/models needed
.venv\Scripts\python.exe scripts\bench_gallery.py 10000        # 10k-scale gallery benchmark
.venv\Scripts\python.exe -m PyInstaller packaging\media_search.spec --noconfirm --distpath dist --workpath build
.venv\Scripts\python.exe scripts\prepare_release.py --dist dist\ShotSage --out release --no-models
```

### Privacy & data

Originals are read-only; the app never uploads photos or telemetry; no credentials are stored. All indexes and caches live under `data\` inside the app folder.

## License

- Application source: **MIT** ([LICENSE](LICENSE)).
- Third-party libraries, llama.cpp runtime and model weights are under their own licenses ([THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md), [docs/MODELS.md](docs/MODELS.md)). Model weights are **not** included in the source repo.
- InsightFace `buffalo_l` pretrained weights are non-commercial/research-only and are excluded from release scripts; EmbeddingGemma is under the Gemma Terms of Use.
