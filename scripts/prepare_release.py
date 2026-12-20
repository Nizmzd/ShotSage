# -*- coding: utf-8 -*-
r"""开源发布打包脚本：从已构建的绿色包目录生成干净的可公开分发包。

默认行为：
- 程序文件从已构建绿色包取：ShotSage.exe、_internal、runtime/（来自 dist）；
- 文档/许可一律从仓库当前版本取（不信任 dist 里可能残留的旧文件）：
  manual 来自 docs/manual，README/CHANGELOG/CONTRIBUTING/SECURITY/AGENTS/NOTICE/LICENSE/
  THIRD_PARTY_LICENSES.md 来自仓库根，docs/MODELS.md 等来自 docs/，许可全文来自 docs/licenses → THIRD_PARTY_LICENSES/；
- 模型：仅当未指定 --no-models 时复制**必需模型** qwen2.5-vl-7b 与 embeddinggemma；
  **强制排除** insightface、faster-whisper-medium、data/、logs/（不提供打入选项）；
- runtime/llama/ 内补放 llama.cpp / CUDA / MSVC 运行时许可声明；
- 生成 SHA256SUMS.txt，可选打 zip（文件名 = 目录名 + .zip，另写 release/SHA256SUMS.txt）。

用法：
  python scripts/prepare_release.py                       # 生成 release\ShotSage-v<版本>-win64（含必需模型）
  python scripts/prepare_release.py --no-models           # 无模型发布包（解压约 1.2GB；推荐 GitHub Releases）
  python scripts/prepare_release.py --zip                 # 额外打 zip
"""
import argparse
import hashlib
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_MODEL_DIRS = ["qwen2.5-vl-7b", "embeddinggemma"]
DIST_FILES = ["ShotSage.exe"]
DIST_DIRS = ["_internal", "runtime"]
REPO_ROOT_FILES = [
    "LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md", "README.md", "README.en.md",
    "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "AGENTS.md",
]
REPO_DOCS = ["MODELS.md", "技术方案.md", "OPEN_SOURCE_STANDARD.md", "RELEASE_NOTES_v0.6.0.md", "使用说明.txt"]
MANUAL_DIR = ROOT / "docs" / "manual"
LICENSE_DIR = ROOT / "docs" / "licenses"
RUNTIME_LICENSE_FILES = [
    "llama.cpp-MIT.txt", "NVIDIA-CUDA-Runtime-Notice.txt", "Microsoft-VC-Runtime-Notice.txt",
]


def app_version() -> str:
    try:
        sys.path.insert(0, str(ROOT))
        from app import config
        return config.APP_VERSION
    except Exception:
        return "dev"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_tree(src: Path, dst: Path):
    if src.is_dir():
        shutil.copytree(src, dst)
    elif src.exists():
        shutil.copy2(src, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", default=str(ROOT / "dist" / "ShotSage"), help="已构建好的绿色包目录")
    ap.add_argument("--out", default=str(ROOT / "release"), help="输出目录")
    ap.add_argument("--no-models", action="store_true", help="不打入任何模型（无模型包）")
    ap.add_argument("--zip", action="store_true", help="额外生成 .zip")
    ap.add_argument("--no-hash", action="store_true", help="跳过 SHA256SUMS 生成")
    args = ap.parse_args()

    dist = Path(args.dist).expanduser().resolve()
    if not (dist / "ShotSage.exe").exists():
        raise SystemExit(f"找不到已构建的绿色包：{dist}（先运行 PyInstaller 构建并放入 models/runtime）")
    ver = app_version()
    name = f"ShotSage-v{ver}-win64" + ("-no-models" if args.no_models else "")
    out_dir = Path(args.out).expanduser().resolve() / name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) 程序文件（来自 dist）
    for f in DIST_FILES:
        src = dist / f
        if not src.exists():
            raise SystemExit(f"缺少文件：{src}")
        shutil.copy2(src, out_dir / f)
    for d in DIST_DIRS:
        src = dist / d
        if not src.exists():
            raise SystemExit(f"缺少目录：{src}")
        copy_tree(src, out_dir / d)

    # 2) 文档/许可一律取自仓库当前版本（避免 dist 里残留旧截图/旧文本）
    for f in REPO_ROOT_FILES:
        src = ROOT / f
        if not src.exists():
            raise SystemExit(f"缺少仓库文档：{src}")
        shutil.copy2(src, out_dir / f)
    docs_out = out_dir / "docs"
    docs_out.mkdir(exist_ok=True)
    for f in REPO_DOCS:
        src = ROOT / "docs" / f
        if src.exists():
            shutil.copy2(src, docs_out / f)
    usage = ROOT / "docs" / "使用说明.txt"
    if usage.exists():
        shutil.copy2(usage, out_dir / "使用说明.txt")
    if not MANUAL_DIR.exists():
        raise SystemExit(f"缺少操作手册目录：{MANUAL_DIR}")
    copy_tree(MANUAL_DIR, out_dir / "manual")
    # README 里的图片链接是 docs/manual/images/...：在发布包里也放一份，保证链接可达
    copy_tree(MANUAL_DIR, docs_out / "manual")
    manual_html = (out_dir / "manual" / "操作手册.html").read_text(encoding="utf-8")
    for rel in re.findall(r'<img src="([^"]+)"', manual_html):
        if not (out_dir / "manual" / rel).exists():
            raise SystemExit(f"操作手册引用的图片缺失：manual/{rel}")
    if LICENSE_DIR.exists():
        copy_tree(LICENSE_DIR, out_dir / "THIRD_PARTY_LICENSES")
    for fn in RUNTIME_LICENSE_FILES:
        src = LICENSE_DIR / "runtime" / fn
        if src.exists():
            shutil.copy2(src, out_dir / "runtime" / "llama" / fn)

    # 3) 模型：只复制必需模型；永不复制受限/预留模型
    if not args.no_models:
        models_src = dist / "models"
        models_out = out_dir / "models"
        if not models_src.exists():
            raise SystemExit(f"找不到模型目录：{models_src}（或加 --no-models）")
        models_out.mkdir(parents=True, exist_ok=True)
        for d in REQUIRED_MODEL_DIRS:
            src = models_src / d
            if not src.exists():
                raise SystemExit(f"缺少必需模型目录：{src}（如需无模型包请加 --no-models）")
            copy_tree(src, models_out / d)

    # 4) 安全断言：发布目录不得出现受限模型/用户数据/日志
    for bad in ("data", "logs"):
        if (out_dir / bad).exists():
            raise SystemExit(f"发布目录不应包含 {bad}/")
    for p in out_dir.rglob("*"):
        rel = p.relative_to(out_dir).as_posix().lower()
        low = p.name.lower()
        # 仅检查真正的模型目录；许可说明文件（如 THIRD_PARTY_LICENSES/models/*EXCLUDED.txt）允许保留
        if rel.startswith("models/") and any(k in rel for k in ("insightface", "faster-whisper", "buffalo_l")):
            raise SystemExit(f"发布目录出现受限/预留模型文件：{p}")
        if "insightface" in low or "faster-whisper" in low or "buffalo_l" in low:
            if not rel.startswith("third_party_licenses/"):
                raise SystemExit(f"发布目录出现受限/预留模型文件：{p}")
        if p.suffix.lower() == ".onnx" and rel.startswith("models/"):
            raise SystemExit(f"发布目录出现非预期的 ONNX 模型文件：{p}")

    total_bytes = 0
    if not args.no_hash:
        lines = []
        for p in sorted(out_dir.rglob("*")):
            if p.is_file() and p.name != "SHA256SUMS.txt":
                lines.append(f"{sha256_file(p)}  {p.relative_to(out_dir).as_posix()}")
                total_bytes += p.stat().st_size
        (out_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        total_bytes = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())

    print(f"发布目录已生成：{out_dir}")
    print(f"包含模型：{'否（无模型包）' if args.no_models else '是（仅必需模型 qwen2.5-vl-7b + embeddinggemma）'}")
    print(f"解压后体积：{total_bytes / 1024**3:.2f} GB")
    print("已强制排除：data/、logs/、insightface、faster-whisper-medium；文档与许可取自仓库当前版本")

    if args.zip:
        zpath = out_dir.with_name(name + ".zip")
        print(f"正在打包 zip：{zpath} …")
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
            for p in out_dir.rglob("*"):
                if p.is_file():
                    zf.write(p, Path(name) / p.relative_to(out_dir))
        zsize = zpath.stat().st_size
        zsha = sha256_file(zpath)
        (zpath.parent / "SHA256SUMS.txt").write_text(f"{zsha}  {zpath.name}\n", encoding="utf-8")
        print(f"zip 完成：{zpath}（{zsize / 1024**3:.2f} GB，sha256={zsha[:16]}…）；已写 {zpath.parent / 'SHA256SUMS.txt'}")


if __name__ == "__main__":
    main()
