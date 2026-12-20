# -*- coding: utf-8 -*-
"""模型下载 / 校验脚本（ShotSage）。

模型权重不随源码仓库分发（约 6GB）。脚本按 `scripts/model_sources.json`（含直链与 SHA256）：
- 已有同名文件且大小/SHA256 正确 → 跳过；
- 按 `--source` 从对应源（默认 hf-mirror；可选 modelscope / huggingface）下载，断点续传，校验后落位；
- `--source-dir` 从已有模型目录复制并校验；
- `--base-url` 自定义镜像（按 <base>/<target_dir>/<file> 拼接）。

用法（项目根目录）：
  python scripts/download_models.py --check --target-dir models
  python scripts/download_models.py --target-dir models --source modelscope
  python scripts/download_models.py --target-dir models --source huggingface
  python scripts/download_models.py --target-dir models --source-dir D:/models
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).resolve().parent / "model_sources.json"
SOURCE_FALLBACK = {
    "modelscope": ["modelscope", "hf-mirror", "huggingface"],
    "hf-mirror": ["hf-mirror", "huggingface", "modelscope"],
    "huggingface": ["huggingface", "hf-mirror", "modelscope"],
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def verify_file(path: Path, item: dict, skip_hash: bool = False) -> tuple[bool, str]:
    if not path.exists():
        return False, "缺失"
    size = path.stat().st_size
    if item.get("size") and size != int(item["size"]):
        return False, f"大小不符（实际 {size}，期望 {item['size']}）"
    if skip_hash:
        return True, "大小一致（已跳过哈希）"
    digest = sha256_file(path)
    if item.get("sha256") and digest.lower() != item["sha256"].lower():
        return False, f"SHA256 不符（实际 {digest}）"
    return True, f"OK · {human(size)} · sha256={digest[:16]}…"


def download(url: str, dest: Path, expected_size: int | None = None, retries: int = 3):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            have = tmp.stat().st_size if tmp.exists() else 0
            if expected_size and have >= expected_size:
                tmp.replace(dest)
                return
            req = urllib.request.Request(url, headers={"User-Agent": "ShotSage-ModelSetup/1.0"})
            if have > 0:
                req.add_header("Range", f"bytes={have}-")
            with urllib.request.urlopen(req, timeout=60) as r, tmp.open("ab" if have > 0 else "wb") as f:
                total = int(r.headers.get("Content-Length") or 0) + have
                done = have
                t0 = time.time()
                while True:
                    chunk = r.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if done % (32 * 1024 * 1024) < 1024 * 1024:
                        speed = done / max(1e-6, time.time() - t0)
                        print(f"    {human(done)} / {human(total or expected_size or 0)}  ({human(speed)}/s)", flush=True)
            tmp.replace(dest)
            return
        except Exception as e:
            print(f"    下载失败（第 {attempt}/{retries} 次）：{e}")
            if attempt == retries:
                raise


def urls_for(item: dict, source: str) -> list[str]:
    urls = item.get("urls") or {}
    if isinstance(urls, list):
        return [str(u) for u in urls if u]
    order = SOURCE_FALLBACK.get(source, [source] + list(urls.keys()))
    out = []
    for key in order:
        if urls.get(key) and urls[key] not in out:
            out.append(urls[key])
    for u in urls.values():
        if u and u not in out:
            out.append(u)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--target-dir", default=str(ROOT / "models"))
    ap.add_argument("--source-dir", default="", help="已有模型所在 models 目录（本地复制）")
    ap.add_argument("--source", default="hf-mirror", choices=["hf-mirror", "modelscope", "huggingface"],
                    help="下载源（默认 hf-mirror；国内可选 modelscope）")
    ap.add_argument("--base-url", default=os.environ.get("SHOTSAGE_MODEL_BASE_URL", ""),
                    help="自定义镜像基址：按 <base>/<target_dir>/<name> 拼接下载地址")
    ap.add_argument("--check", action="store_true", help="只校验不下载")
    ap.add_argument("--skip-hash", action="store_true", help="不校验 SHA256（不推荐）")
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    target = Path(args.target_dir).expanduser()
    source = Path(args.source_dir).expanduser() if args.source_dir else None
    all_ok = True
    for model in manifest.get("models", []):
        print(f"\n== {model['name']} ==\n   许可：{model.get('license', '?')}\n   模型页：{model.get('model_card', '?')}")
        for item in model.get("files", []):
            dest = target / model["target_dir"] / item["name"]
            ok, msg = verify_file(dest, item, skip_hash=args.skip_hash)
            if ok:
                print(f"  [已有] {dest}  {msg}")
                continue
            if args.check:
                print(f"  [缺失/不符] {dest}  {msg}")
                all_ok = False
                continue
            if source is not None:
                cands = [source / model["target_dir"] / item["name"], source / item["name"]]
                src = next((c for c in cands if c.exists() and c.resolve() != dest.resolve()), None)
                if src is not None:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    print(f"  复制 {src} -> {dest} …")
                    shutil.copy2(src, dest)
                    ok, msg = verify_file(dest, item, skip_hash=args.skip_hash)
                    if ok:
                        print(f"  [完成] {dest}  {msg}")
                        continue
            urls = urls_for(item, args.source)
            if args.base_url:
                urls.insert(0, args.base_url.rstrip("/") + f"/{model['target_dir']}/{item['name']}")
            if not urls:
                print(f"  ✗ 该文件没有可用下载地址，请手动从模型页下载到：{dest}")
                all_ok = False
                continue
            last_err = None
            for u in urls:
                try:
                    src_label = "自定义镜像" if (args.base_url and u.startswith(args.base_url.rstrip("/"))) else args.source
                    print(f"  下载（{src_label}）{u}\n     -> {dest}")
                    download(u, dest, item.get("size"))
                    ok, msg = verify_file(dest, item, skip_hash=args.skip_hash)
                    if ok:
                        print(f"  [完成] {msg}")
                        last_err = None
                        break
                    last_err = msg
                    try:
                        dest.unlink()
                        print(f"    校验失败，已删除损坏文件：{dest}")
                    except Exception:
                        pass
                except Exception as e:
                    last_err = str(e)
                    print(f"    该源失败：{str(e)[:160]}，尝试下一个源…")
            if last_err:
                print(f"  ✗ 全部下载源失败：{last_err}")
                all_ok = False
    print("\n" + ("全部模型文件校验通过 ✓" if all_ok else "存在缺失或校验失败的文件 ✗"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
