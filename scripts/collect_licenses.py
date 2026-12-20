# -*- coding: utf-8 -*-
"""收集随发布包分发的第三方依赖许可全文到 `docs/licenses/`（开发期运行一次，产物入库随发布包分发）。

用法：.venv\\Scripts\\python.exe scripts\\collect_licenses.py
产物：
- docs/licenses/<dist-name>-<version>/...  从各依赖 dist-info 复制 LICENSE/COPYING/NOTICE 等文本
- docs/licenses/_standard/                 Apache-2.0 / MIT / BSD-3-Clause 标准文本
- docs/licenses/INDEX.json                 包名 -> 版本 -> 许可文件清单（供 THIRD_PARTY_LICENSES.md 引用）
- docs/licenses/python-3.12/PSF-LICENSE.txt  Python 许可
- 运行时/模型声明文件在 docs/licenses/runtime/ 与 docs/licenses/models/（人工维护，脚本不覆盖）
"""
import importlib.metadata as md
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "licenses"

# 随包分发的 Python 依赖（直接 + 传递，覆盖 PyInstaller 收进 _internal 的包及辅助包）
PACKAGES = [
    "fastapi", "uvicorn", "pydantic", "pydantic-core", "starlette", "anyio", "h11", "click",
    "httptools", "websockets", "watchfiles", "python-dotenv", "PyYAML", "colorama",
    "typing_extensions", "typing-inspection", "annotated-types", "annotated-doc",
    "opentelemetry-api", "requests", "charset-normalizer", "idna", "urllib3", "certifi",
    "deprecation", "packaging", "tqdm", "lance-namespace", "lance-namespace-urllib3-client",
    "httpx2", "httpcore2", "python-dateutil", "tzdata", "cffi", "pycparser", "pythonnet",
    "clr_loader", "proxy_tools", "bottle", "setuptools", "pillow", "rawpy", "exifread",
    "numpy", "lancedb", "pyarrow", "pywebview", "pyinstaller",
]
STANDARD_FROM = {"Apache-2.0.txt": "requests", "MIT.txt": "h11", "BSD-3-Clause.txt": "starlette"}
NO_FILE_NOTE = {
    "lance-namespace": "Apache-2.0（见 _standard/Apache-2.0.txt；源码 https://github.com/lancedb/lance-namespace ）",
    "lance-namespace-urllib3-client": "Apache-2.0（见 _standard/Apache-2.0.txt；源码 https://github.com/lancedb/lance-namespace ）",
    "proxy_tools": "MIT（见 _standard/MIT.txt；源码 https://github.com/jtushman/proxy_tools ）",
}


def license_files(dist) -> list[Path]:
    out = []
    for f in dist.files or []:
        s = str(f)
        name = Path(s).name.lower()
        if any(k in name for k in ("license", "licence", "copying", "notice", "authors")):
            # 只取该包自己的许可文件（避免把嵌套 vendored 依赖全量搬进来；numpy/setuptools 例外保留 licenses 目录）
            out.append(Path(dist.locate_file(f)))
    return [p for p in out if p.exists()]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = {}
    for name in PACKAGES:
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            print("skip missing", name)
            continue
        key = f"{dist.metadata['Name']}-{dist.version}"
        dest = OUT / key
        copied = []
        for src in license_files(dist):
            try:
                rel = src.relative_to(dist.locate_file(""))
            except Exception:
                rel = Path(src.name)
            # 只保留该包顶层 dist-info 下的许可文件（含 licenses/ 子目录，保留文件名避免重名）
            low = str(rel).lower()
            if "dist-info" not in low:
                continue
            if "numpy-" in key and "licenses" in low:
                # numpy 保留完整 licenses 目录（含子库许可）
                target = dest / "licenses" / Path(*Path(low).parts[Path(low).parts.index("licenses") + 1:])
            else:
                target = dest / src.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(src, target)
            copied.append(str(target.relative_to(OUT)).replace("\\", "/"))
        if not copied:
            (dest).mkdir(parents=True, exist_ok=True)
            note = NO_FILE_NOTE.get(dist.metadata["Name"], "")
            lic = dist.metadata.get("License") or "（以官方仓库为准）"
            (dest / "NOTICE.txt").write_text(
                f"{dist.metadata['Name']} {dist.version}\nLicense: {lic}\n{note}\n"
                f"Project: {dist.metadata.get('Home-page') or dist.metadata.get('Project-URL') or ''}\n",
                encoding="utf-8",
            )
            copied.append(str((dest / "NOTICE.txt").relative_to(OUT)).replace("\\", "/"))
        index[f"{dist.metadata['Name']}=={dist.version}"] = {"dir": key, "files": sorted(set(copied))}
        print(f"collected {key}: {len(set(copied))} file(s)")

    # 标准许可文本（供无独立文本的包引用）
    std = OUT / "_standard"
    std.mkdir(exist_ok=True)
    for out_name, pkg in STANDARD_FROM.items():
        try:
            d = md.distribution(pkg)
            cands = license_files(d)
            pref = [p for p in cands if "apache" in p.name.lower()] if out_name.startswith("Apache") else cands
            src = (pref or cands)[0]
            shutil.copy2(src, std / out_name)
            print("standard", out_name, "from", pkg, src.name)
        except Exception as e:
            print("standard fail", out_name, e)

    # Python 许可
    try:
        pylic = Path(sys.base_prefix) / "LICENSE.txt"
        if pylic.exists():
            (OUT / "python-3.12").mkdir(parents=True, exist_ok=True)
            shutil.copy2(pylic, OUT / "python-3.12" / "PSF-LICENSE.txt")
            print("python license copied")
    except Exception as e:
        print("python license fail", e)

    (OUT / "INDEX.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    print("packages indexed:", len(index), "->", OUT)


if __name__ == "__main__":
    main()
