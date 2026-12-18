#!/usr/bin/env python3
"""发版前准备检查：一次列出资料、现场和环境缺口。

不打包、不安装、不上传、不提交、不创建发布状态，也不启动测试。
测试是否已经跑过，只认现成的关卡时间戳；没有时间戳就列为阻断，由人另行去跑。
退出码 0 表示没有阻断，1 表示有阻断，2 表示用法错误。
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATH = Path(__file__).resolve()
MAINLINE = "feat/target-price"
DISK_FREE_MIN = 5 * 1024 ** 3
VERSION_TOKEN = re.compile(r"\d+\.\d+\.\d+")

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from release_identity import NOTES_MAX_CHARS, count_notes_chars, notes_over_limit_detail  # noqa: E402


@dataclass(frozen=True)
class Item:
    code: str
    status: str
    summary: str


def _version_tuple(value: str) -> tuple[int, ...] | None:
    if not VERSION_TOKEN.fullmatch(value or ""):
        return None
    return tuple(int(part) for part in value.split("."))


def tree_version(root: Path) -> str:
    path = root / "sf_constants.py"
    if not path.is_file():
        return ""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError):
        return ""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "APP_VERSION":
                try:
                    value = ast.literal_eval(node.value)
                except (ValueError, SyntaxError):
                    return ""
                return value if isinstance(value, str) else ""
    return ""


def note_problems(text: str, version: str) -> list[str]:
    from make_update_assets import own_section_text
    from sf_update import UpdateError, require_numbered_notes

    section = own_section_text(text, version)
    if not section:
        return ["release_notes.txt 里没有 V%s 这一节，不能把历史说明塞进更新弹窗" % version]
    problems = []
    count = count_notes_chars(section)
    if count > NOTES_MAX_CHARS:
        problems.append("更新说明超过上限：" + notes_over_limit_detail(count))
    body = "\n".join(section.splitlines()[1:]).strip()
    try:
        require_numbered_notes(body)
    except UpdateError as exc:
        problems.append("更新说明编号不合格：" + str(exc))
    return problems


def version_problems(local: str, online: str | None, error: str) -> list[str]:
    if error:
        return [error if "清单读不到" in error else "清单读不到：" + error]
    local_tuple = _version_tuple(local)
    online_tuple = _version_tuple(online or "")
    if local_tuple is None:
        return ["读不到本机版本号，或版本号不是 X.Y.Z"]
    if online_tuple is None:
        return ["清单读不到有效版本号"]
    if local_tuple <= online_tuple:
        return ["本机版本 %s 没有高于线上 %s，不能开始新一轮发布" % (local, online)]
    return []


def baseline_problems(head: str, baseline: str, ancestor: bool | None,
                      version: str, error: str) -> list[str]:
    if error:
        return [error]
    if not baseline:
        return ["读不出上一版已发布提交，不能确定这次相对哪一版"]
    if not head:
        return ["读不到当前提交，无法核对上一版是不是它的祖先"]
    if ancestor is not True:
        return ["上一版提交 %s 不是当前提交的祖先" % baseline[:12]]
    if version:
        return []
    return ["上一版提交已找到，但没有对应的线上版本号"]


def local_only_readme_problems(text: str) -> list[str]:
    if "本构建仅用于本机覆盖安装" in text:
        return ["README 仍标着本机安装，不能进入公开发版"]
    return []


def feature_problems(root: Path, version: str) -> list[str]:
    from release_feature_check import gate, parse_checks, stale_declaration, testref_problems

    path = root / "release_checks.txt"
    parsed = parse_checks(path)
    problems = list(gate(parsed, version))
    _mine, stale_problems, _other = stale_declaration(parsed, version)
    problems.extend(stale_problems)
    problems.extend(testref_problems(parsed, root))
    for spec in list(parsed["checkfile"]) + list(parsed["forbidfile"]):
        stale = sorted(set(VERSION_TOKEN.findall(spec)) - {version})
        if stale:
            problems.append("checkfile 仍指向 %s，不是本版 %s：%s" % (", ".join(stale), version, spec))
    return problems


def workspace_problems(*, branch: str | None, dirty_tracked: list[str],
                       foreign_untracked: list[str], busy: list[str],
                       screen_locked: bool | None, app_running: bool | None,
                       head: str) -> list[str]:
    problems = []
    if not head:
        problems.append("读不到当前提交")
    if branch is None:
        problems.append("当前不在具名分支上，正式发版无法确定要同步的源码分支")
    elif branch != MAINLINE:
        problems.append("当前分支是 %s，不是开发主线 %s" % (branch, MAINLINE))
    if dirty_tracked:
        problems.append("已跟踪文件有未提交改动：" + "、".join(dirty_tracked[:8]))
    if foreign_untracked:
        problems.append("有未跟踪文件，不能混进本版；准备检查不挪动它们："
                        + "、".join(foreign_untracked[:8]))
    if busy:
        problems.append("已有测试、提交或打包在跑：" + "、".join(busy[:6]))
    if screen_locked is None:
        problems.append("读不到屏幕是否锁定")
    elif screen_locked:
        problems.append("屏幕锁定，依赖真实界面的检查会误报")
    if app_running is None:
        problems.append("读不到正式版是否正在运行")
    elif app_running:
        problems.append("正式版正在运行，公开快照测试会被它拦住")
    return problems


def worktree_problems(others: list[dict]) -> list[str]:
    problems = []
    for item in others:
        path = str(item.get("path") or "")
        if item.get("dirty"):
            problems.append("其他工作区有未提交改动，先决定本版含不含：%s" % path)
        elif not item.get("contained"):
            problems.append("其他工作区有尚未并入当前提交的改动，先决定本版含不含：%s" % path)
    return problems


ENVIRONMENT_LABELS = {
    "python": "工程 Python 3.14.10 且能加载界面库",
    "signing": "固定签名钥匙串可用",
    "update_key": "更新私钥和公钥是一对",
    "wrangler": "下载站工具和授权可用",
    "download_secret": "下载核对钥匙串项在",
    "disk": "磁盘剩余不少于 5GB",
    "old_app": "已装正式版签名有效，可以留作下一版的回退底",
    "docs": "公开资料检查通过",
    "dependencies": "依赖漏洞检查通过",
    "ledger": "质量复盘和台账排版通过",
    "diag": "诊断覆盖通过",
    "gate": "完整测试通过章与当前代码同源",
    "provenance": "覆盖率凭据与这次代码相符",
    "history": "公开历史只读审计通过",
}


PENDING = (
    Item("not_packaged", "pending", "尚未打包、安装、上传或切换线上清单"),
    Item("not_other_machines", "pending", "尚未在其他电脑、Intel 或四个浏览器专项上验证"),
    Item("not_public_ci", "pending", "公开发布之后的自动测试还没跑"),
    Item("not_click", "pending", "装机后的真点击还没做"),
    Item("not_rollback_run", "pending", "升级和回退还没实际做；准备阶段只确认旧包还在"),
)


def assemble(items: list[Item], head: str) -> dict:
    counts = {"block": 0, "pass": 0, "pending": 0}
    for item in items:
        counts[item.status] = counts.get(item.status, 0) + 1
    return {
        "head": head,
        "exit_code": 1 if counts["block"] else 0,
        "counts": counts,
        "items": [asdict(item) for item in items],
    }


def _item(code: str, problems: list[str], ok: str) -> Item:
    if problems:
        return Item(code, "block", "；".join(problems))
    return Item(code, "pass", ok)


def evaluate(root: Path, facts: dict) -> dict:
    """把已采集的事实收成报告。facts 由夹具或本机采集填入，本函数不再联网。"""
    version = str(facts.get("version") or "")
    head = str(facts.get("head") or "")
    items = [
        _item("version", version_problems(version, facts.get("online_version"),
                                          str(facts.get("online_error") or "")),
              "本机 %s 高于线上 %s" % (version, facts.get("online_version"))),
        _item("baseline", baseline_problems(
            head, str(facts.get("baseline") or ""), facts.get("baseline_ancestor"),
            str(facts.get("baseline_version") or ""), str(facts.get("baseline_error") or "")),
              "线上版本 %s 的提交 %s 是当前祖先" % (
                  facts.get("baseline_version"), str(facts.get("baseline") or "")[:12])),
        _item("workspace", workspace_problems(
            branch=facts.get("branch"), dirty_tracked=list(facts.get("dirty_tracked") or []),
            foreign_untracked=list(facts.get("foreign_untracked") or []),
            busy=list(facts.get("busy") or []), screen_locked=facts.get("screen_locked"),
            app_running=facts.get("app_running"), head=head),
              "工作区干净，屏幕未锁，正式版未在运行"),
        _item("worktrees", worktree_problems(list(facts.get("worktrees") or [])),
              "没有尚未并入的其他工作区"),
    ]
    notes_path = root / "release_notes.txt"
    if notes_path.is_file() and version:
        items.append(_item("notes", note_problems(notes_path.read_text(encoding="utf-8"), version),
                           "本版更新说明编号和字数可用"))
    else:
        items.append(Item("notes", "block", "没有本版更新说明或读不到版本号"))
    readme = root / "README.md"
    items.append(_item(
        "readme_channel",
        local_only_readme_problems(readme.read_text(encoding="utf-8") if readme.is_file() else ""),
        "README 不是本机安装稿"))
    if not readme.is_file():
        items.append(Item("readme_missing", "block", "没有 README.md"))
    if version and (root / "release_checks.txt").is_file():
        items.append(_item("features", feature_problems(root, version),
                           "功能清单的版本、豁免和包内说明字串可用"))
    else:
        items.append(Item("features", "block", "没有功能清单或读不到版本号"))
    scope = str(facts.get("scope") or "")
    if scope:
        items.append(Item("scope", "pass", scope))
    stage = str(facts.get("stage") or "")
    items.append(Item(
        "channel", "pending" if stage == "stable" else "pass",
        "源码阶段标签是稳定版，发稳定版需要你明确说一句" if stage == "stable"
        else "源码阶段标签不是稳定版，按 Beta 准备；要发稳定版需要你另说"))
    for code, label in ENVIRONMENT_LABELS.items():
        detail = (facts.get("environment") or {}).get(code)
        if detail is None:
            continue
        items.append(Item(code, "block" if detail else "pass", detail or label))
    items.extend(PENDING)
    return assemble(items, head)


# 下面这些函数会读本机钥匙串、私钥、已装程序或外网。判定本身在上面的纯函数里测。
# 改动行覆盖率不读 .coveragerc，所以这里用 pragma 标明「不在单测进程里跑」，
# 不是没做过：当前仓库上的实跑报告在准备检查的标准错误输出里。
def _git(root: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess[str]:  # pragma: no cover
    from gate_stamp import git_env
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True,
        timeout=30, check=check, env=git_env())


def _porcelain(root: Path) -> tuple[list[str], list[str]]:  # pragma: no cover
    result = _git(root, "status", "--porcelain")
    dirty, foreign = [], []
    if result.returncode != 0:
        return ["git status 失败"], []
    for line in result.stdout.splitlines():
        path = line[3:] if len(line) > 3 else line
        if line.startswith("??"):
            foreign.append(path.strip())
        elif line.strip():
            dirty.append(path.strip())
    return dirty, foreign


def _busy() -> list[str]:  # pragma: no cover
    try:
        result = subprocess.run(["ps", "-ax", "-o", "pid=,command="],
                                capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ["列不出进程，不能证明现场安静"]
    own = {os.getpid(), os.getppid()}
    found = []
    needles = ("run_tests.sh", "build_release.sh", "pre-commit", "tools/gate_queue.py")
    for line in result.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        if pid in own or "release_readiness.py" in parts[1]:
            continue
        for needle in needles:
            if needle in parts[1]:
                found.append(needle)
                break
    return sorted(set(found))


def _screen_and_app() -> tuple[bool | None, bool | None]:  # pragma: no cover
    from commit_preflight import screen_state
    locked = screen_state().get("locked")
    try:
        result = subprocess.run(["ps", "-ax", "-o", "command="],
                                capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return locked if isinstance(locked, bool) else None, None
    running = any("/Applications/Skyrocket.app/Contents/MacOS" in line
                  for line in result.stdout.splitlines())
    return locked if isinstance(locked, bool) or locked is None else None, running


def _online_version() -> tuple[str | None, str]:  # pragma: no cover
    import time
    from urllib.parse import urlsplit
    from sf_constants import UPDATE_MANIFEST_URL
    from sf_http import RestrictedRequest, read_limited, safe_urlopen

    host = urlsplit(UPDATE_MANIFEST_URL).hostname
    deadline = time.monotonic() + 20
    request = RestrictedRequest(
        UPDATE_MANIFEST_URL, headers={"Cache-Control": "no-cache"},
        allowed_hosts={host} if host else set(), deadline=deadline)
    try:
        with safe_urlopen(request, timeout=15) as response:
            raw = read_limited(response, deadline, 256 * 1024)
        manifest = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None, "清单读不到"
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or _version_tuple(version) is None:
        return None, "清单读不到有效版本号"
    return version, ""


def _baseline(root: Path, online: str | None) -> tuple[str, str, str]:  # pragma: no cover
    if not online:
        return "", "", "没有线上版本，不能确定上一版提交"
    base = root / "outputs" / "release-candidates"
    if not base.is_dir():
        return "", "", "没有发布归档，读不出上一版提交"
    heads = []
    for path in sorted(base.glob("*/post_release.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return "", "", "发布归档读不了"
        if str(data.get("version") or "") != online:
            continue
        source = data.get("release_source") if isinstance(data.get("release_source"), dict) else {}
        head = str(source.get("head") or "")
        heads.append(head)
        for state_path in path.parent.glob("release-state*.json"):
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return "", "", "发布状态归档读不了"
            state_source = state.get("source") if isinstance(state.get("source"), dict) else {}
            state_head = str(state_source.get("head") or state.get("head") or "")
            if state_head and state_head != head:
                return "", "", "发布记录和发布状态里的上一版提交不一致"
    unique = set(heads)
    if not unique:
        return "", "", "归档里没有线上版本 %s 的发布记录" % online
    if len(unique) != 1 or not next(iter(unique)):
        return "", "", "线上版本 %s 的归档提交号不一致" % online
    return next(iter(unique)), online, ""


def _ancestor(root: Path, baseline: str, head: str) -> bool | None:  # pragma: no cover
    if not baseline or not head:
        return None
    result = _git(root, "merge-base", "--is-ancestor", baseline, head)
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    return None


def _worktrees(root: Path, head: str) -> list[dict]:  # pragma: no cover
    result = _git(root, "worktree", "list", "--porcelain")
    if result.returncode != 0:
        return [{"path": "未知", "dirty": True, "contained": False}]
    others = []
    current: dict[str, str] = {}
    lines = result.stdout.splitlines() + [""]
    for line in lines:
        if line.startswith("worktree "):
            if current.get("path"):
                others.append(current)
            current = {"path": line.split(" ", 1)[1], "head": ""}
        elif line.startswith("HEAD "):
            current["head"] = line.split(" ", 1)[1]
        elif line == "" and current.get("path"):
            others.append(current)
            current = {}
    reports = []
    root_resolved = str(root.resolve())
    for item in others:
        if str(Path(item["path"]).resolve()) == root_resolved:
            continue
        status = _git(Path(item["path"]), "status", "--porcelain")
        contained = _ancestor(root, item.get("head") or "", head) is True or item.get("head") == head
        reports.append({
            "path": item["path"],
            "head": item.get("head") or "",
            "dirty": bool(status.stdout.strip()) or status.returncode != 0,
            "contained": contained,
        })
    return reports


def _scope(root: Path, baseline: str) -> str:  # pragma: no cover
    count = _git(root, "rev-list", "--count", "%s..HEAD" % baseline)
    names = _git(root, "diff", "--name-only", "%s...HEAD" % baseline)
    if count.returncode != 0 or names.returncode != 0:
        return ""
    files = [line for line in names.stdout.splitlines() if line.strip()]
    return "自上一版提交起 %s 个提交、%d 个文件" % (count.stdout.strip(), len(files))


def _stage(root: Path) -> str:  # pragma: no cover
    path = root / "sf_constants.py"
    if not path.is_file():
        return ""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError):
        return ""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "RELEASE_STAGE":
                try:
                    value = ast.literal_eval(node.value)
                except (ValueError, SyntaxError):
                    return ""
                return value if isinstance(value, str) else ""
    return ""


def _python_problem(root: Path) -> str:  # pragma: no cover
    program = root / ".venv" / "bin" / "python3"
    if not program.is_file():
        return "没有工程 .venv/bin/python3"
    try:
        result = subprocess.run(
            [str(program), "-c", "import sys, PyQt6; print(sys.version.split()[0])"],
            capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "工程 Python 没有跑起来"
    if result.returncode != 0:
        return "不能加载界面库"
    if result.stdout.strip() != "3.14.10":
        return "版本是 %s，不是 3.14.10" % (result.stdout.strip() or "未知")
    return ""


def _signing_problem(root: Path) -> str:  # pragma: no cover
    try:
        result = subprocess.run(
            [sys.executable, str(root / "tools" / "stable_signing.py"), "preflight"],
            capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "签名预检没有跑完"
    if result.returncode != 0:
        return "签名预检未通过"
    return ""


def _update_key_problem(root: Path) -> str:  # pragma: no cover
    path = root / ".private_tools" / "update_signing_key.txt"
    if not path.is_file() or path.is_symlink():
        return "更新私钥不在候选树可读取的位置"
    if path.stat().st_mode & 0o077:
        return "更新私钥权限过宽"
    try:
        import base64
        from nacl.signing import SigningKey
        from sf_constants import UPDATE_PUBLIC_KEY_B64
        key = SigningKey(base64.b64decode(path.read_text(encoding="ascii").strip(), validate=True))
        if bytes(key.verify_key) != base64.b64decode(UPDATE_PUBLIC_KEY_B64, validate=True):
            return "更新私钥和程序里的公钥不是一对"
    except (OSError, ValueError):
        return "更新私钥无法核对接对"
    return ""


def _command_ok(args: list[str], timeout: int) -> bool:  # pragma: no cover
    try:
        result = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def old_app_decision(installed: str, local: str, online: str | None, signed: bool) -> str:
    """已装包要能当下一版的回退底。版本还没升高时，它和线上相同是正常的。"""
    if not installed:
        return "没有已装正式版，升级和回退没有旧包"
    if not signed:
        return "已装正式版签名核验未通过"
    local_tuple = _version_tuple(local)
    online_tuple = _version_tuple(online or "")
    if local_tuple and online_tuple and local_tuple > online_tuple:
        if installed == local:
            return "已装版本和即将发布的版本相同，不能拿来做升级回退"
        if installed != online:
            return "已装版本是 %s，不是线上版本 %s" % (installed, online)
    return ""


def _old_app_problem(local: str, online: str | None) -> str:  # pragma: no cover
    app = Path("/Applications/Skyrocket.app")
    plist = app / "Contents" / "Info.plist"
    if not plist.is_file():
        return old_app_decision("", local, online, False)
    try:
        with plist.open("rb") as handle:
            info = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException):
        return "已装正式版的版本号读不了"
    installed = str(info.get("CFBundleShortVersionString") or "")
    signed = _command_ok(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], 60)
    return old_app_decision(installed, local, online, signed)


def _docs_problem(root: Path, version: str) -> str:  # pragma: no cover
    from public_docs_check import problems
    found = problems(root, version)
    if not found:
        return ""
    return found[0] if len(found) == 1 else "%s；另有 %d 条" % (found[0], len(found) - 1)


def _dependency_problem(root: Path) -> str:  # pragma: no cover
    from packaging.utils import canonicalize_name
    import importlib.metadata
    from dependency_audit import check_lock, findings, locked_packages, query

    try:
        locked = locked_packages(root / "requirements.lock")
        check_lock(locked_packages(root / "requirements.txt"), locked)
        installed = {canonicalize_name(dist.metadata["Name"]): dist.version
                     for dist in importlib.metadata.distributions()}
        check_lock(locked, installed)
        issues = findings(sorted(installed.items()), query(sorted(installed.items())))
    except (OSError, ValueError):
        return "依赖审计没有得出确定结论"
    if issues:
        return "已知漏洞 " + issues[0]
    return ""


def _ledger_problem(version: str) -> str:  # pragma: no cover
    from quality_trend import format_problems, load, validate
    problems = list(validate(load(), version))
    problems.extend(format_problems())
    if not problems:
        return ""
    return problems[0]


def _diag_problem(root: Path, version: str, baseline: str) -> str:  # pragma: no cover
    if not baseline:
        return "没有上一版提交，诊断覆盖拒答"
    from diag_coverage_check import check
    result = check(root, version=version, baseline=baseline)
    if result.get("refuse"):
        return str(result["refuse"])
    if result.get("empty_round"):
        return ""
    if result.get("ok"):
        return ""
    for key in ("undeclared", "declaration_problems", "redundant_declarations", "stale_declarations"):
        values = result.get(key) or []
        if values:
            return "%s：%s" % (key, values[0])
    return "诊断覆盖未通过"


def _gate_problem(root: Path) -> str:  # pragma: no cover
    from gate_stamp import check
    ok, detail = check(str(root))
    return "" if ok else detail


def _provenance_problem(root: Path) -> str:  # pragma: no cover
    receipt = root / "build" / ".coverage-provenance.json"
    if not receipt.is_file():
        return "没有覆盖率凭据"
    try:
        data = json.loads(receipt.read_text(encoding="utf-8"))
        config = data["begin"]["config"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return "覆盖率凭据读不了"
    env = os.environ.copy()
    if config.get("rcfile_env"):
        env["COVERAGE_RCFILE"] = config["rcfile_env"]
    if config.get("file_env"):
        env["COVERAGE_FILE"] = config["file_env"]
    program = root / ".venv" / "bin" / "python3"
    try:
        result = subprocess.run(
            [str(program), str(root / "tools" / "coverage_provenance.py"), "check"],
            cwd=root, env=env, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "覆盖率凭据没有核完"
    if result.returncode != 0:
        text = (result.stderr or result.stdout).strip().splitlines()
        return text[-1] if text else "覆盖率凭据未通过"
    return ""


def _history_problem(root: Path) -> str:  # pragma: no cover
    if not (root / "build").is_dir():
        return "没有 build 目录；公开历史审计会创建它，准备检查不代建"
    try:
        result = subprocess.run(
            [sys.executable, str(root / "tools" / "public_release.py"), "--audit-public-history"],
            cwd=root, capture_output=True, text=True, timeout=300, check=False)
    except subprocess.TimeoutExpired:
        return "公开历史审计超时"
    except OSError:
        return "公开历史审计没有启动"
    if result.returncode != 0:
        return "公开历史审计未通过"
    if "passed" not in result.stdout:
        return "公开历史审计没有给出通过结论"
    return ""


def live_facts(root: Path) -> dict:  # pragma: no cover
    version = tree_version(root)
    head_run = _git(root, "rev-parse", "HEAD")
    head = head_run.stdout.strip() if head_run.returncode == 0 else ""
    branch_run = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    branch = branch_run.stdout.strip() if branch_run.returncode == 0 else None
    dirty, foreign = _porcelain(root)
    locked, running = _screen_and_app()
    online, online_error = _online_version()
    baseline, baseline_version, baseline_error = _baseline(root, online)
    ancestor = _ancestor(root, baseline, head) if not baseline_error else None
    def safe(probe):
        try:
            return probe()
        except Exception as exc:
            return "这项检查自己失败了（%s）" % type(exc).__name__

    environment = {
        "python": safe(lambda: _python_problem(root)),
        "signing": safe(lambda: _signing_problem(root)),
        "update_key": safe(lambda: _update_key_problem(root)),
        "wrangler": safe(lambda: "" if _command_ok([
            str(root / "services/feedback-worker/node_modules/.bin/wrangler"),
            "auth", "token", "--json"], 60) else "Wrangler 不存在或授权检查未通过"),
        "download_secret": safe(lambda: "" if _command_ok([
            "/usr/bin/security", "find-generic-password", "-s", "SkyrocketDownloadCheck", "-w"], 20)
            else "下载核对钥匙串项不在"),
        "disk": safe(lambda: "" if shutil.disk_usage(root).free >= DISK_FREE_MIN else "剩余空间不足 5GB"),
        "old_app": safe(lambda: _old_app_problem(version, online)),
        "docs": safe(lambda: _docs_problem(root, version) if version else "读不到版本号"),
        "dependencies": safe(lambda: _dependency_problem(root)),
        "ledger": safe(lambda: _ledger_problem(version) if version else "读不到版本号"),
        "diag": safe(lambda: _diag_problem(root, version, baseline) if version else "读不到版本号"),
        "gate": safe(lambda: _gate_problem(root)),
        "provenance": safe(lambda: _provenance_problem(root)),
        "history": safe(lambda: _history_problem(root)),
    }
    return {
        "version": version,
        "head": head,
        "branch": branch,
        "dirty_tracked": dirty,
        "foreign_untracked": foreign,
        "busy": _busy(),
        "screen_locked": locked,
        "app_running": running,
        "online_version": online,
        "online_error": online_error,
        "baseline": baseline,
        "baseline_version": baseline_version,
        "baseline_error": baseline_error,
        "baseline_ancestor": ancestor,
        "worktrees": _worktrees(root, head),
        "scope": _scope(root, baseline) if baseline and ancestor else "",
        "stage": _stage(root),
        "environment": environment,
    }


def fixture_facts(root: Path) -> dict:
    return {
        "version": tree_version(root),
        "head": "",
        "branch": None,
        "dirty_tracked": [],
        "foreign_untracked": [],
        "busy": [],
        "screen_locked": None,
        "app_running": None,
        "online_version": None,
        "online_error": "清单读不到",
        "baseline": "",
        "baseline_version": "",
        "baseline_error": "夹具不读取发布归档",
        "baseline_ancestor": None,
        "worktrees": [],
        "scope": "",
        "stage": "",
        "environment": {"python": "夹具不检查本机环境"},
    }


def render_text(report: dict) -> str:
    labels = {"block": "阻断", "pass": "通过", "pending": "尚未做"}
    lines = ["准备检查 提交 %s" % (report["head"] or "无"),
             "阻断 %d / 通过 %d / 尚未做 %d" % (
                 report["counts"]["block"], report["counts"]["pass"], report["counts"]["pending"])]
    for status in ("block", "pass", "pending"):
        lines.append(labels[status])
        for item in report["items"]:
            if item["status"] == status:
                lines.append("- %s：%s" % (item["code"], item["summary"]))
    lines.append("有阻断，不能进入正式发版。" if report["exit_code"] else "没有阻断。这还不是发布通过。")
    return "\n".join(lines)


def self_test() -> int:
    good = "V1.2.3 发布说明:\n\n1. 修复重新打开后设置没有保留的问题。\n"
    if note_problems(good, "1.2.3") or not note_problems("没有这一节", "1.2.3"):
        return 1  # pragma: no cover
    if version_problems("1.0.1", "1.0.0", "") or not version_problems("1.0.0", "1.0.0", ""):
        return 1  # pragma: no cover
    report = assemble([Item("one", "pending", "尚未")], "abc")
    if report["exit_code"] != 0:
        return 1  # pragma: no cover
    print("release readiness self-test: notes, version order, pending does not block")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--fixture", action="store_true", help="只读夹具，不联网、不读本机钥匙串")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    root = args.root.resolve()
    facts = fixture_facts(root) if args.fixture else live_facts(root)
    report = evaluate(root, facts)
    print(render_text(report), file=sys.stderr)
    json.dump(report, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return int(report["exit_code"])


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
