#!/usr/bin/env python3
"""每晚清理 Skyrocket 工程里可再生的垃圾和已证实的重复件。

默认只打印将要移走的项目。加上 --apply 才移到废纸篓，
并卸掉已经并进主线、没有未提交内容的工作树和分支。
发版或整档测试进行中时，不碰打包目录、发布现场、工作树和分支。
不删除安装包、回退程序、发布记录点名的源码目录、资料归档，也不清空废纸篓。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
TMP = Path("/private/tmp")
ARCHIVE_NAME = "资料归档（本地不提交）"
SANDBOX_NAMES = {
    "icon.png", "run-session.sqlite3", "config.json",
    "config.json.target-ticks.lock", "config.json.lock", "config.json.bak",
    "target_ticks.sqlite", "securities.json", "debug.log",
    "single.sock.lock", "single.sock", ".update-cache.lock",
    "update-cache.json", "outbox.recovery.lock", "outbox.sqlite3", "app.log",
}
KEEP_TMP_EXACT = {
    "sf-150-frozen-tree", "usfix-wt", "sf-shot", "sf-hold-unrelated",
    "skyrocket-icon-probe", "sf-power-backup", "sf-150-fingerprint-keep",
}


def du(path: Path) -> int:
    if not path.exists() or path.is_symlink():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    for dirpath, _, filenames in os.walk(path, followlinks=False):
        for name in filenames:
            file_path = Path(dirpath) / name
            try:
                if not file_path.is_symlink():
                    total += file_path.stat().st_size
            except OSError:
                pass
    return total


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def busy(path: Path) -> bool:
    if du(path) < 10 * 1024 * 1024:
        return False
    command = ["lsof", "+D", str(path)] if path.is_dir() else ["lsof", str(path)]
    result = subprocess.run(command, capture_output=True, text=True)
    lines = [line for line in result.stdout.splitlines() if line and not line.startswith("COMMAND")]
    return bool(lines)


def named_in_release_logs() -> set[str]:
    names: set[str] = set()
    base = ROOT / "outputs" / "release-candidates"
    if not base.exists():
        return names
    for path in base.rglob("*"):
        if not path.is_file() or path.suffix not in {".log", ".json", ".md"}:
            continue
        try:
            if path.stat().st_size > 8_000_000:
                continue
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        for token in ("public_regress_", "public_v", "release-v"):
            start = 0
            while True:
                index = text.find(token, start)
                if index < 0:
                    break
                end = index
                while end < len(text) and text[end] not in " /\\\"'\n\t,]}":
                    end += 1
                names.add(text[index:end])
                start = end
    return names


def canonical_hashes() -> set[str]:
    hashes: set[str] = set()
    for folder in (BUILD / "public_assets", BUILD / "update_assets"):
        if not folder.exists():
            continue
        for dirpath, _, filenames in os.walk(folder, followlinks=False):
            for name in filenames:
                path = Path(dirpath) / name
                try:
                    if path.is_file() and not path.is_symlink() and path.stat().st_size:
                        hashes.add(sha256(path))
                except OSError:
                    pass
    for path in BUILD.glob("Skyrocket-V*.dmg"):
        if path.is_file():
            hashes.add(sha256(path))
    return hashes


def file_names(path: Path) -> set[str]:
    found: set[str] = set()
    for dirpath, _, filenames in os.walk(path, followlinks=False):
        for name in filenames:
            file_path = Path(dirpath) / name
            if not file_path.is_symlink():
                found.add(name)
    return found


def git_head(source: Path) -> str | None:
    if not (source / ".git").is_dir():
        return None
    result = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def version_key(text: str) -> tuple[int, ...] | None:
    parts = []
    for piece in text.split("."):
        if not piece.isdigit():
            return None
        parts.append(int(piece))
    return tuple(parts) if parts else None


def app_version(app: Path) -> tuple[int, ...] | None:
    for plist in app.rglob("Info.plist"):
        try:
            with plist.open("rb") as handle:
                info = plistlib.load(handle)
        except (OSError, plistlib.InvalidFileException):
            continue
        text = str(info.get("CFBundleShortVersionString") or "")
        parsed = version_key(text)
        if parsed:
            return parsed
    return None


def newest_kept_rollback() -> tuple[int, ...] | None:
    kept: list[tuple[int, ...]] = []
    for path in BUILD.glob("_rollback_*.app"):
        parsed = app_version(path)
        if parsed is not None:
            kept.append(parsed)
    if len(kept) < 2:
        return None
    return max(kept)


def git_count(source: Path) -> int:
    result = subprocess.run(
        ["git", "-C", str(source), "rev-list", "--count", "HEAD"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return 0
    return int(result.stdout.strip() or "0")


class Cleaner:
    def __init__(self, apply: bool) -> None:
        self.apply = apply
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.trash = Path.home() / ".Trash" / f"skyrocket-nightly-{stamp}"
        self.planned: list[tuple[int, Path]] = []
        self.skipped: list[str] = []

    def add(self, path: Path) -> None:
        if not path.exists() or path.is_symlink():
            return
        if busy(path):
            self.skipped.append(f"正在使用，跳过 {path}")
            return
        self.planned.append((du(path), path))

    def finish(self) -> int:
        total = 0
        seen: set[Path] = set()
        for size, path in self.planned:
            if path in seen or any(parent in seen for parent in path.parents):
                continue
            seen.add(path)
            total += size
            print(f"{'MOVE' if self.apply else 'PLAN'} {size / 1024 / 1024:8.1f} MB  {path}")
            if not self.apply:
                continue
            if path.is_relative_to(ROOT):
                relative = Path("repo") / path.relative_to(ROOT)
            else:
                relative = Path("outside") / path.name
            dest = self.trash / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                raise SystemExit(f"废纸篓里已有同名项：{dest}")
            shutil.move(str(path), str(dest))
            if path.exists() or du(dest) != size:
                raise SystemExit(f"移动后大小对不上：{path}")
        print(f"合计 {total / 1024 / 1024:.1f} MB，{len(seen)} 项")
        if self.apply and seen:
            print(f"废纸篓 {self.trash}")
        for line in self.skipped:
            print(line)
        return 0


def release_block_reason() -> str | None:
    """发版或整档测试还在进行时，返回原因；否则返回空。"""
    locks = [".build_release_targetprice.lock", ".run_tests.tree.lock"]
    found: list[str] = []
    roots = [ROOT]
    try:
        roots.extend(path for path, _, _ in worktree_entries() if path.resolve() != ROOT.resolve())
    except (OSError, subprocess.CalledProcessError):
        pass
    for base in roots:
        for name in locks:
            if (base / name).exists():
                found.append(str(base / name))
    processes = subprocess.run(["ps", "-ax", "-o", "command="], capture_output=True, text=True)
    markers = ("build_release.sh", "run_tests.sh", "PyInstaller", "hdiutil")
    for line in processes.stdout.splitlines():
        if "nightly_disk_cleanup.py" in line:
            continue
        if any(marker in line for marker in markers) and (
            str(ROOT) in line or "StockFloat.spec" in line or "Skyrocket" in line or "build_release.sh" in line or "run_tests.sh" in line
        ):
            found.append(line.strip()[:160])
    if not found:
        return None
    return "；".join(found[:4])


def collect(cleaner: Cleaner, *, releasing: bool) -> None:
    named = named_in_release_logs()
    if BUILD.exists() and not releasing:
        for path in BUILD.glob(".coverage-run-*"):
            cleaner.add(path)
        for name in ("StockFloat", "_prev", "lanes"):
            path = BUILD / name
            if path.exists():
                cleaner.add(path)
        for path in BUILD.iterdir():
            if path.name.startswith("public_regress_") and path.name not in named:
                cleaner.add(path)
            elif path.name.startswith("public_v") and path.name not in named:
                cleaner.add(path)
            elif path.is_dir() and path.name.startswith("release-v") and path.name not in named:
                cleaner.add(path)
    if not releasing:
        for name in (".mypy_cache", ".ruff_cache"):
            path = ROOT / name
            if path.exists():
                cleaner.add(path)
        site_dist = ROOT / "services" / "download-analytics" / "dist"
        if site_dist.exists():
            cleaner.add(site_dist)
    if not releasing:
        for dirpath, dirnames, _ in os.walk(ROOT, followlinks=False):
            base = os.path.basename(dirpath)
            if base in {".venv", ".git", "node_modules", ARCHIVE_NAME}:
                dirnames.clear()
                continue
            if ARCHIVE_NAME in Path(dirpath).parts:
                dirnames.clear()
                continue
            if base == "__pycache__":
                cleaner.add(Path(dirpath))
                dirnames.clear()
    hashes = set() if releasing else canonical_hashes()
    if BUILD.exists() and not releasing:
        for folder in BUILD.rglob("readback-*"):
            if not folder.is_dir():
                continue
            files = [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()]
            if files and all(sha256(path) in hashes for path in files):
                cleaner.add(folder)
        for zip_path in BUILD.glob("public_v*/Skyrocket-*-source.zip"):
            version_text = zip_path.parent.name.split("_")[1]
            version_text = version_text[1:] if version_text.startswith("v") else version_text
            canon = BUILD / "public_assets" / f"V{version_text}" / zip_path.name
            if canon.exists() and sha256(canon) == sha256(zip_path):
                cleaner.add(zip_path)
    sources = [] if releasing else [path for path in BUILD.glob("public_v*/source") if (path / ".git").is_dir()]
    heads = {source: git_head(source) for source in sources}
    counts = {source: git_count(source) for source in sources}
    for source, commit in heads.items():
        if not commit:
            continue
        duplicate = any(
            other != source and heads[other] == commit and str(other) > str(source)
            for other in heads
        )
        # 只有一笔记录的账可以移走。两份最新提交相同的，留路径名较后的那本。
        if counts[source] == 1 or duplicate:
            cleaner.add(source / ".git")
    secret = TMP / "skyrocket-hk-quote-audit-20261225" / "secret-candidates.json"
    if secret.is_file():
        cleaner.add(secret)
    if TMP.exists():
        for path in TMP.iterdir():
            name = path.name
            if name in KEEP_TMP_EXACT or name.startswith(("sf-150", "skyrocket-hk", "_rollback")):
                continue
            if name.startswith("sf_prev_targetprice_") and not releasing:
                cleaner.add(path)
            elif name.startswith(("sf_ng_", "sf_dt_", "sf_bottom_gap_px_")):
                cleaner.add(path)
            elif name.startswith("sf_fs_probe_") and path.is_dir() and not file_names(path):
                cleaner.add(path)
            elif name.startswith(("sf-i18n-notify-", "sf-notify-v2-cov-", "sf_glass_audit_")):
                if path.is_dir() and not file_names(path):
                    cleaner.add(path)
            elif name.startswith("skyrocket-release-session.") and path.is_file() and path.stat().st_size == 0:
                cleaner.add(path)
            elif name == "skyrocket-installed-pyz.pyz" and not releasing:
                cleaner.add(path)
            elif path.is_dir() and (name.startswith("sf-") or name.startswith("sf_")):
                names = file_names(path)
                if names and names <= SANDBOX_NAMES:
                    cleaner.add(path)
            elif path.is_file() and name.startswith(("sf-", "sf_")) and path.suffix == ".rc" and path.stat().st_size <= 32:
                cleaner.add(path)
    newest = None if releasing else newest_kept_rollback()
    if newest is not None and TMP.exists():
        for path in TMP.iterdir():
            if not path.is_dir() or not path.name.startswith("_rollback_"):
                continue
            version = app_version(path)
            if version is not None and version < newest:
                cleaner.add(path)
    for path in ROOT.rglob(".DS_Store"):
        if ARCHIVE_NAME in path.parts or ".venv" in path.parts or ".git" in path.parts:
            continue
        cleaner.add(path)


def worktree_entries() -> list[tuple[Path, str, str]]:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "worktree", "list", "--porcelain"],
        capture_output=True, text=True, check=True,
    )
    entries: list[tuple[Path, str, str]] = []
    path = commit = branch = ""
    for line in result.stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            if path:
                entries.append((Path(path), commit, branch))
            path, commit, branch = line.split(" ", 1)[1], "", ""
        elif line.startswith("HEAD "):
            commit = line.split(" ", 1)[1]
        elif line.startswith("branch "):
            branch = line.split(" ", 1)[1]
        elif line == "" and path:
            entries.append((Path(path), commit, branch))
            path = commit = branch = ""
    return entries


def ancestor_of_main(commit: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "merge-base", "--is-ancestor", commit, "HEAD"],
        capture_output=True,
    )
    return result.returncode == 0


def unique_installers(worktree: Path) -> list[str]:
    found: list[str] = []
    build = worktree / "build"
    if not build.exists():
        return found
    for path in build.iterdir():
        if path.suffix == ".dmg" or path.name.startswith("_rollback_"):
            if not (BUILD / path.name).exists():
                found.append(path.name)
    return found


def changes_already_on_main(branch: str) -> bool:
    base = subprocess.run(
        ["git", "-C", str(ROOT), "merge-base", "HEAD", branch],
        capture_output=True, text=True,
    )
    if base.returncode != 0 or not base.stdout.strip():
        return False
    changed = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--name-only", base.stdout.strip(), branch],
        capture_output=True, text=True,
    )
    if changed.returncode != 0:
        return False
    files = [line for line in changed.stdout.splitlines() if line.strip()]
    if not files:
        return True
    diff = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--exit-code", "HEAD", branch, "--", *files],
        capture_output=True,
    )
    return diff.returncode == 0


def prune_refs(apply: bool, *, releasing: bool) -> None:
    print("=== 工作树 ===")
    if releasing:
        print("正在发版或跑整档测试，今晚不卸工作树、不删分支")
        return
    entries = worktree_entries()
    for path, commit, branch in entries:
        if path.resolve() == ROOT.resolve():
            print(f"留下 主树 {path}")
            continue
        status = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain"],
            capture_output=True, text=True,
        )
        dirty = [line for line in status.stdout.splitlines() if line.strip()]
        reasons = []
        if not ancestor_of_main(commit):
            reasons.append("提交还不在主线里")
        if dirty:
            reasons.append(f"有 {len(dirty)} 处未提交内容")
        extras = unique_installers(path)
        if extras:
            reasons.append("有主树没有的安装包或回退程序：" + "、".join(extras))
        if reasons:
            print(f"留下 {path}：{'；'.join(reasons)}")
            continue
        print(f"{'REMOVE' if apply else 'PLAN'} 工作树 {path}")
        if apply:
            result = subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", str(path)])
            if result.returncode != 0:
                print(f"卸不掉，留下 {path}")
    print("=== 分支 ===")
    merged = subprocess.run(
        ["git", "-C", str(ROOT), "branch", "--merged", "HEAD"],
        capture_output=True, text=True, check=True,
    )
    attached = {branch for _, _, branch in worktree_entries()}
    current = subprocess.run(
        ["git", "-C", str(ROOT), "branch", "--show-current"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    for raw in merged.stdout.splitlines():
        name = raw.strip().lstrip("* ").strip()
        if not name or name == current:
            continue
        ref = f"refs/heads/{name}"
        if ref in attached:
            print(f"留下分支 {name}：还挂着工作树")
            continue
        print(f"{'REMOVE' if apply else 'PLAN'} 已合并分支 {name}")
        if apply:
            result = subprocess.run(["git", "-C", str(ROOT), "branch", "-d", name])
            if result.returncode != 0:
                print(f"删不掉，留下 {name}")
    unmerged = subprocess.run(
        ["git", "-C", str(ROOT), "branch", "--no-merged", "HEAD"],
        capture_output=True, text=True, check=True,
    )
    for raw in unmerged.stdout.splitlines():
        name = raw.strip().lstrip("* ").strip()
        if not name or name == current or f"refs/heads/{name}" in attached:
            continue
        if changes_already_on_main(name):
            print(f"{'REMOVE' if apply else 'PLAN'} 内容已在主线的分支 {name}")
            if apply:
                result = subprocess.run(["git", "-C", str(ROOT), "branch", "-D", name])
                if result.returncode != 0:
                    print(f"删不掉，留下 {name}")
        else:
            print(f"留下分支 {name}：还有主线上没有的修改，不自动删")


def main() -> int:
    parser = argparse.ArgumentParser(description="清理 Skyrocket 可再生垃圾和已证实的重复件")
    parser.add_argument("--apply", action="store_true", help="真正移到废纸篓；不加则只打印")
    args = parser.parse_args()
    reason = release_block_reason()
    if reason:
        print("正在发版或跑整档测试，跳过打包目录、发布现场、工作树和分支")
        print(reason)
    print("=== 文件 ===")
    cleaner = Cleaner(args.apply)
    collect(cleaner, releasing=reason is not None)
    code = cleaner.finish()
    prune_refs(args.apply, releasing=reason is not None)
    return code


if __name__ == "__main__":
    sys.exit(main())  # pragma: no cover
