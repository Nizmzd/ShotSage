# -*- coding: utf-8 -*-
r"""版本号提升工具（人工拍板驱动，绝不自行决定版本号）。

铁律：
- 版本号只由项目所有者（用户）决定并显式传入；本脚本不会自动推算下一个版本，
  也不会自动 git commit / tag / push。它只做"给定版本号后"的一致性更新。
- 必须先满足 docs/OPEN_SOURCE_STANDARD.md 的 SemVer 升级判据，由人来确认该升 MAJOR/MINOR/PATCH。

用法：
  python scripts/bump_version.py 0.7.0          # 把版本提升到 0.7.0
  python scripts/bump_version.py 1.0.0 --date 2026-12-21
  python scripts/bump_version.py 0.7.0 --dry-run  # 只预览将改动，不写文件

它做：
1. 校验版本号为严格 MAJOR.MINOR.PATCH（非负整数，无前导 0）。
2. 改 app/config.py 的 APP_VERSION。
3. 把 CHANGELOG.md 的「## 未发布（Unreleased）」段落提升为「## vX.Y.Z — YYYY-MM-DD」，
   并在上方重建一个空的「未发布」段。若该段为空则提示。
4. 生成 docs/RELEASE_NOTES_vX.Y.Z.md 模板（若不存在）。
5. 打印后续人工步骤（改 RELEASE_NOTES、跑门禁、打 tag、推 opensource）。

不做：不 git commit、不 git tag、不 git push、不改 tag。
"""
import argparse
import datetime as _dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "app" / "config.py"
CHANGELOG = ROOT / "CHANGELOG.md"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
UNRELEASED = re.compile(r"^##\s+未发布（Unreleased）\s*$", re.M)


def bump_config(version: str, dry: bool) -> bool:
    text = CONFIG.read_text(encoding="utf-8")
    new, n = re.subn(r'(?m)^(APP_VERSION\s*=\s*)"[^"]*"', rf'\g<1>"{version}"', text)
    if n != 1:
        print(f"[错误] app/config.py 中 APP_VERSION 匹配数={n}，期望 1；未改动。", file=sys.stderr)
        return False
    print(f"[改] app/config.py: APP_VERSION -> {version}")
    if not dry:
        CONFIG.write_text(new, encoding="utf-8")
    return True


def bump_changelog(version: str, date: str, dry: bool) -> bool:
    text = CHANGELOG.read_text(encoding="utf-8")
    m = UNRELEASED.search(text)
    if not m:
        print("[错误] CHANGELOG.md 未找到「## 未发布（Unreleased）」段；未改动。", file=sys.stderr)
        return False
    # 该段内容 = 从标题行之后到下一个 ## 标题之前
    nxt = re.search(r"^##\s+", text[m.end():], re.M)
    end = m.end() + (nxt.start() if nxt else len(text) - m.end())
    body = text[m.end():end].strip("\n")
    if not body:
        print("[警告] 「未发布」段为空，提升后新版本无条目。")
    replacement = (
        "## 未发布（Unreleased）\n\n"
        f"## v{version} — {date}\n\n"
        + body + "\n\n"
    )
    new = text[:m.start()] + replacement + text[end:]
    print(f"[改] CHANGELOG.md: 未发布段 -> v{version} — {date}")
    if not dry:
        CHANGELOG.write_text(new, encoding="utf-8")
    return True


def write_release_notes(version: str, dry: bool) -> None:
    path = ROOT / "docs" / f"RELEASE_NOTES_v{version}.md"
    if path.exists():
        print(f"[跳过] {path.relative_to(ROOT)} 已存在")
        return
    content = (
        f"# ShotSage v{version} — Release Notes\n\n"
        "> 由维护者在 `scripts/bump_version.py` 提升版本后填写；本文件为模板。\n\n"
        "## 亮点\n\n- \n\n"
        "## 变更\n\n- \n\n"
        "## 修复\n\n- \n\n"
        "## 模型与许可\n\n"
        "- 本版本继续不随仓库/无模型包分发任何模型权重；模型由用户经向导自行下载并同意许可。\n\n"
        "## 校验\n\n- 发布物 SHA256 见 `SHA256SUMS.txt`。\n"
    )
    print(f"[新增] {path.relative_to(ROOT)}")
    if not dry:
        path.write_text(content, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="版本号提升（人工拍板驱动）")
    ap.add_argument("version", help="目标版本号，严格 MAJOR.MINOR.PATCH，如 1.0.0")
    ap.add_argument("--date", default=_dt.date.today().isoformat(), help="发布日期 YYYY-MM-DD，默认今天")
    ap.add_argument("--dry-run", action="store_true", help="只预览，不写文件")
    args = ap.parse_args()

    if not SEMVER.match(args.version):
        print(f"[错误] 版本号 '{args.version}' 不符合 MAJOR.MINOR.PATCH（如 1.0.0）。", file=sys.stderr)
        return 2
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", args.date):
        print(f"[错误] 日期格式应为 YYYY-MM-DD：{args.date}", file=sys.stderr)
        return 2

    prefix = "[DRY-RUN] " if args.dry_run else ""
    print(f"{prefix}目标版本 v{args.version}，日期 {args.date}")
    ok = bump_config(args.version, args.dry_run)
    ok = bump_changelog(args.version, args.date, args.dry_run) and ok
    write_release_notes(args.version, args.dry_run)
    if not ok:
        return 1

    print("\n后续人工步骤（本脚本不会自动执行）：")
    print("  1. 填写 docs/RELEASE_NOTES_v{0}.md".format(args.version))
    print("  2. 过门禁：compileall / node --check / unittest")
    print("  3. 生成发布物：python scripts/prepare_release.py --no-models --zip")
    print("  4. 独立子代理开源前审计 + 复验")
    print("  5. 更新 opensource 快照分支后：git tag v{0}；git push origin v{0}".format(args.version))
    print("  6. 上传 zip + SHA256SUMS.txt 到 GitHub Releases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
