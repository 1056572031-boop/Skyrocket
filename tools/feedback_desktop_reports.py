#!/usr/bin/env python3
"""把已核对的反馈整理进桌面收件目录。

桌面只放二次脱敏后的可读报告。打开文件夹先双击「最新一份.md」，
那就是最近收到的一条。要看全部，双击「先看这里.html」。
每份反馈在「反馈/」里，文件夹名只有日期和用户原话。
不要求把文件夹从来回拖动。原始压缩包默认不复制到桌面。
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import html
import json
import os
import plistlib
import re
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sf_diag import identity_needles, scrub_text
from sf_feedback import MAX_FULL_ARCHIVE_BYTES
from sf_feedback_bundle import PrivacyRejected, check_privacy
from sf_privacy import scrub_secrets

MAX_REPORT_BYTES = 4 * 1024 * 1024
CASE_ID = re.compile(r"feedback-[a-f0-9]{32}\Z")
ANALYSIS_FILE = re.compile(r"analysis-[a-f0-9]{32}\.(?:md|json)\Z")
UNREAD = "未读"
READ = "已读"
CASES = "反馈"
PAGE_NAME = "先看这里.html"
LATEST_NAME = "最新一份.md"
OLD_INDEX = "收件一览.md"
MARKER = "案件编号.txt"
LEDGER = ".导出记录.json"
REPORT_NAME = {".md": "分析报告.md", ".json": "分析报告.json"}
TAG_ATTR = "com.apple.metadata:_kMDItemUserTags"
UNREAD_TAG = "未读\n6"
PLAIN_CONCLUSION = {
    "suspected_problem": "待确认",
    "insufficient_evidence": "没查出",
    "no_known_issue": "无异常",
}


def copy_verified(source, target, expected):
    if source.is_symlink():
        raise RuntimeError("source artifact is a symlink")
    with source.open("rb") as stream:
        body = stream.read(MAX_FULL_ARCHIVE_BYTES + 1)
    if len(body) > MAX_FULL_ARCHIVE_BYTES:
        raise RuntimeError("local artifact exceeds its limit")
    if hashlib.sha256(body).hexdigest() != expected:
        raise RuntimeError("source checksum mismatch")
    if target.is_symlink():
        raise RuntimeError("desktop target is a symlink")
    if target.exists():
        if target.stat().st_size != len(body) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise RuntimeError("refusing to overwrite a modified desktop artifact")
        return 0
    descriptor, temporary = tempfile.mkstemp(prefix=".feedback-", dir=target.parent)
    created = False
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, target)
            created = True
        except FileExistsError:
            if target.is_symlink() or target.stat().st_size != len(body) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                raise RuntimeError("desktop artifact changed concurrently") from None
        directory = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)
    with target.open("rb") as stream:
        copied = stream.read(MAX_FULL_ARCHIVE_BYTES + 1)
    if hashlib.sha256(copied).hexdigest() != expected:
        raise RuntimeError("desktop copy checksum mismatch")
    return int(created)


def redact(text):
    """桌面副本的第二层脱敏，用的就是诊断包那两套现成规则，不在这里另算一份标准。

    桌面目录是**会被看见、被同步、被截图**的地方：分析器那一份存在 0700 的私有对象目录里，
    复制到桌面时必须再过一遍身份与凭据。需要"身份 needles"本身取不到时，宁可整条案件失败
    并把原因写进 failed，也不放一份「以为脱过敏」的报告出去。
    """
    issues: list[str] = []
    needles = identity_needles(issues)
    if issues:
        raise RuntimeError("identity redaction unavailable")
    return scrub_text(scrub_secrets(text), needles)


def _scrub(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            clean_key = redact(key) if isinstance(key, str) else key
            if clean_key in result:
                raise RuntimeError("redaction key collision")
            result[clean_key] = _scrub(item)
        return result
    return value


def redacted_body(source, body):
    """JSON 报告按结构逐字段脱敏（并保证出来还是合法 JSON），Markdown 整篇过一遍。"""
    text = body.decode("utf-8")
    if source.suffix == ".json":
        try:
            data = _scrub(json.loads(text))
            output = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            check_privacy(output.decode("utf-8"))
            if len(output) > MAX_REPORT_BYTES:
                raise RuntimeError("redacted report exceeds its limit")
            return output
        except PrivacyRejected as exc:
            raise RuntimeError("redacted report failed privacy validation") from exc
        except (ValueError, UnicodeDecodeError) as exc:
            raise RuntimeError("report json is unreadable") from exc
    output = redact(text).encode("utf-8")
    try:
        check_privacy(output.decode("utf-8"))
    except PrivacyRejected as exc:
        raise RuntimeError("redacted report failed privacy validation") from exc
    if len(output) > MAX_REPORT_BYTES:
        raise RuntimeError("redacted report exceeds its limit")
    return output


def write_redacted(source, target, expected):
    """校验来源哈希 → 二次脱敏 → 原子落盘 → 读回核对**自己写出的字节**。

    来源哈希仍然必须等于队列账本记录的那一份：桌面副本可以变短、变样，但它到底来自
    哪个原始件必须可追。写完之后按写出内容的 SHA-256 记账，不再按源文件哈希记账 ——
    那会让人以为桌面那份与分析器那份逐字节相同。
    """
    if source.is_symlink():
        raise RuntimeError("source artifact is a symlink")
    try:
        if source.stat().st_size > MAX_REPORT_BYTES:
            raise RuntimeError("report exceeds its limit")
    except OSError as exc:
        raise RuntimeError("source artifact unavailable") from exc
    body = source.read_bytes()
    if len(body) > MAX_REPORT_BYTES:
        raise RuntimeError("report exceeds its limit")
    if hashlib.sha256(body).hexdigest() != expected:
        raise RuntimeError("source checksum mismatch")
    data = redacted_body(source, body)
    if len(data) > MAX_REPORT_BYTES:
        raise RuntimeError("redacted report exceeds its limit")
    if target.is_symlink():
        raise RuntimeError("desktop target is a symlink")
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        directory = os.open(target.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                             | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        raise RuntimeError("desktop target directory unavailable") from exc
    try:
        os.fchmod(directory, 0o700)
        target_name = target.name
        try:
            target_fd = os.open(target_name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=directory)
        except FileNotFoundError:
            target_fd = None
        if target_fd is not None:
            try:
                existing = os.read(target_fd, MAX_REPORT_BYTES + 1)
            finally:
                os.close(target_fd)
            if existing != data:
                raise RuntimeError("refusing to overwrite a modified desktop artifact")
            os.chmod(target, 0o600, follow_symlinks=False)
            created = False
        else:
            created = True
            temporary_name = ".feedback-%s.tmp" % uuid.uuid4().hex
            temporary_fd = os.open(temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                   | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=directory)
            try:
                with os.fdopen(temporary_fd, "wb") as stream:
                    temporary_fd = -1
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                try:
                    os.link(temporary_name, target_name, src_dir_fd=directory, dst_dir_fd=directory,
                            follow_symlinks=False)
                except FileExistsError:
                    check_fd = os.open(target_name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=directory)
                    try:
                        if os.read(check_fd, MAX_REPORT_BYTES + 1) != data:
                            raise RuntimeError("desktop artifact changed concurrently")
                    finally:
                        os.close(check_fd)
                    created = False
            finally:
                if temporary_fd >= 0:
                    os.close(temporary_fd)
                os.unlink(temporary_name, dir_fd=directory)
        os.fsync(directory)
    finally:
        os.close(directory)
    if hashlib.sha256(target.read_bytes()).hexdigest() != hashlib.sha256(data).hexdigest():
        raise RuntimeError("desktop copy mismatch")
    return {"written": int(created), "changed": int(data != body), "sha256": hashlib.sha256(data).hexdigest()}


def spoken_day(raw):
    """给人看的日期。今年省掉年份。读不懂就不要编一个。"""
    try:
        stamp = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return "日期不明", ""
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    local = stamp.astimezone()
    if local.year == datetime.now().astimezone().year:
        day = "%d月%d日" % (local.month, local.day)
    else:
        day = "%d年%d月%d日" % (local.year, local.month, local.day)
    return day, local.strftime("%H:%M")


def one_line(text, limit=20):
    cleaned = "".join(ch if ch.isprintable() and ch not in "/:\\" else " " for ch in text)
    cleaned = " ".join(cleaned.split()).strip(" .")
    leftover = cleaned.replace("<REDACTED>", "").replace("token=", "").replace("~", "").strip(" .=")
    if not cleaned or not leftover:
        return "无说明"
    if len(cleaned) > limit:
        return cleaned[:limit].rstrip() + "…"
    return cleaned


def feedback_text(report, receipt):
    context = report.get("source_context") if isinstance(report, dict) else None
    captured = context.get("capture_completed_at") if isinstance(context, dict) else None
    received = receipt.get("received_at") if isinstance(receipt, dict) else None
    description = report.get("user_description") if isinstance(report, dict) else ""
    if not isinstance(description, str):
        description = ""
    raw = captured or received
    day, clock = spoken_day(raw)
    title = one_line(redact(description))
    conclusion = report.get("conclusion") if isinstance(report, dict) else None
    note = PLAIN_CONCLUSION.get(conclusion, "") if isinstance(conclusion, str) else ""
    version = context.get("app_version") if isinstance(context, dict) else ""
    if not isinstance(version, str):
        version = ""
    version = "".join(ch for ch in version if ch.isalnum() or ch in ".-")[:16]
    try:
        stamp = datetime.fromisoformat(str(raw))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        order = stamp.astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        order = ""
    return day, clock, title, note, version, order


def case_folder_name(case, report, receipt):
    """文件夹只留日期和用户原话，不放结论、版本和编号。"""
    if not isinstance(case, str) or not CASE_ID.fullmatch(case):
        raise RuntimeError("invalid case identity")
    day, _clock, title, _note, _version, _order = feedback_text(report, receipt)
    name = "%s %s" % (day, title)
    if "/" in name or name.startswith(".") or len(name) > 80:
        raise RuntimeError("desktop case name is unsafe")
    return name


def write_book(directory, name, data):
    """重写收件清单、案件编号和导出账本。这三样是程序自己的，不是用户改过的报告。"""
    target = Path(directory) / name
    if target.is_symlink():
        raise RuntimeError("desktop bookkeeping file is a symlink")
    if target.is_file():
        try:
            if target.stat().st_size <= MAX_REPORT_BYTES and target.read_bytes() == data:
                return False
        except OSError as exc:
            raise RuntimeError("desktop bookkeeping file is a symlink") from exc
    descriptor, temporary = tempfile.mkstemp(prefix=".feedback-", dir=directory)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
        return True
    finally:
        Path(temporary).unlink(missing_ok=True)
    return False


def load_ledger(folder):
    path = folder / LEDGER
    if not path.exists():
        return {}
    if path.is_symlink() or path.stat().st_size > 64 * 1024:
        raise RuntimeError("desktop ledger is unreadable")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(not isinstance(key, str) or not isinstance(value, str) for key, value in data.items()):
        raise RuntimeError("desktop ledger is unreadable")
    return data


def publish_report(source, target, expected, ledger):
    """写出脱敏报告。账本对得上的旧稿可以换成新分析；用户改过的字节一律留下。"""
    if not target.exists():
        outcome = write_redacted(source, target, expected)
        ledger[target.name] = outcome["sha256"]
        return outcome
    if target.is_symlink() or target.stat().st_size > MAX_REPORT_BYTES:
        raise RuntimeError("refusing to overwrite a modified desktop artifact")
    current = target.read_bytes()
    body = source.read_bytes()
    if hashlib.sha256(body).hexdigest() != expected:
        raise RuntimeError("source checksum mismatch")
    incoming = redacted_body(source, body)
    if current != incoming and ledger.get(target.name) != hashlib.sha256(current).hexdigest():
        raise RuntimeError("refusing to overwrite a modified desktop artifact")
    if current != incoming:
        os.unlink(target)
    outcome = write_redacted(source, target, expected)
    ledger[target.name] = outcome["sha256"]
    return outcome


def retire_duplicate(folder, published):
    """和刚写出的「分析报告」逐字节相同的旧 analysis- 文件删掉，避免同一个结论两份名字。"""
    data = published.read_bytes()
    for child in folder.iterdir():
        if child.is_symlink() or not child.is_file() or not ANALYSIS_FILE.fullmatch(child.name):
            continue
        if child.suffix == published.suffix and child.stat().st_size == len(data) and child.read_bytes() == data:
            child.unlink()


def ensure_tray(path):
    if path.is_symlink():
        raise RuntimeError("desktop tray is a symlink")
    path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise RuntimeError("desktop tray is a symlink")
    path.chmod(0o700)


def locate_cases(destination):
    """认「反馈」、旧的未读/已读，以及还停在根上的 feedback- 编号文件夹。不跟着替身走。"""
    found = {}

    def consider(path, tray):
        if path.is_symlink():
            if tray == "legacy" and CASE_ID.fullmatch(path.name):
                found[path.name] = {"path": path, "tray": tray, "symlink": True}
                return
            raise RuntimeError("desktop case directory is a symlink")
        if not path.is_dir():
            return
        marker = path / MARKER
        if marker.is_symlink():
            raise RuntimeError("desktop case marker is a symlink")
        if marker.is_file():
            if marker.stat().st_size > 128:
                raise RuntimeError("desktop case identity mismatch")
            case = marker.read_text(encoding="utf-8").strip()
            if not CASE_ID.fullmatch(case):
                raise RuntimeError("invalid case identity")
            if CASE_ID.fullmatch(path.name) and path.name != case:
                raise RuntimeError("desktop case identity mismatch")
        elif tray == "legacy" and CASE_ID.fullmatch(path.name):
            case = path.name
        else:
            return
        if case in found:
            raise RuntimeError("desktop case directory is duplicated")
        found[case] = {"path": path, "tray": tray, "symlink": False}

    for tray in (CASES, UNREAD, READ):
        parent = destination / tray
        if not parent.exists():
            continue
        if parent.is_symlink():
            raise RuntimeError("desktop tray is a symlink")
        for child in parent.iterdir():
            consider(child, tray)
    for child in destination.iterdir():
        if child.name in (CASES, UNREAD, READ, PAGE_NAME, LATEST_NAME, OLD_INDEX) or child.name.startswith("."):
            continue
        if child.is_symlink() or CASE_ID.fullmatch(child.name):
            consider(child, "legacy")
    return found


def _owned_name(folder_name, case):
    """程序起的名字才可以改短。人改过的文件夹名留着。"""
    short = case[len("feedback-"):][:8]
    return folder_name == case or short in folder_name or " · " in folder_name


def _name_taken(parent, candidate, case):
    path = parent / candidate
    if path.is_symlink():
        raise RuntimeError("desktop case directory is a symlink")
    if not path.exists():
        return False
    marker = path / MARKER
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 128:
        return True
    return marker.read_text(encoding="utf-8").strip() != case


def prepare_case(destination, case, report, receipt, located):
    entry = located.get(case)
    if entry is not None and entry.get("symlink"):
        raise RuntimeError("desktop case directory is a symlink")
    home = destination / CASES
    ensure_tray(home)
    base = case_folder_name(case, report, receipt)
    _day, clock, _title, _note, _version, _order = feedback_text(report, receipt)
    name = base
    if _name_taken(home, name, case) and clock:
        hour, minute = clock.split(":")
        name = "%s %d点%d分 %s" % (_day, int(hour), int(minute), base.split(" ", 1)[-1])
    if _name_taken(home, name, case):
        name = "%s %s" % (base, case[len("feedback-"):][:8])
    if _name_taken(home, name, case):
        raise RuntimeError("desktop case name collision")
    if entry is None:
        folder = home / name
        folder.mkdir(mode=0o700)
        tray = CASES
    else:
        current = entry["path"]
        if current.is_symlink() or not current.is_dir():
            raise RuntimeError("desktop case directory is a symlink")
        keep_name = current.name if entry["tray"] == CASES and not _owned_name(current.name, case) else name
        folder = home / keep_name
        if current != folder:
            if folder.exists() or folder.is_symlink():
                raise RuntimeError("desktop case name collision")
            os.rename(current, folder)
        tray = CASES
    if not folder.resolve().is_relative_to(destination):
        raise RuntimeError("desktop path escapes the inbox")
    marker = folder / MARKER
    if marker.exists():
        if marker.is_symlink() or marker.stat().st_size > 128 or marker.read_text(encoding="utf-8").strip() != case:
            raise RuntimeError("desktop case identity mismatch")
    else:
        write_book(folder, MARKER, (case + "\n").encode())
    return folder, tray


def _href(relative):
    return "/".join(quote(part) for part in relative.split("/")) + "/" + quote("分析报告.md")


def _split_day(day):
    """把「11月2日」拆成「11月」和「2日」，方便月、日、时刻各自对齐。"""
    if isinstance(day, str) and "月" in day and day.endswith("日"):
        month, rest = day.split("月", 1)
        return month + "月", rest
    return day if isinstance(day, str) else "", ""


def render_page(entries, failed_count):
    """一页就能看的清单。最新一条单独放大，其余按时间从新到旧。"""
    def meta(item):
        bits = [item["note"]] if item.get("note") else []
        if item.get("version"):
            bits.append(item["version"])
        return html.escape(" · ".join(bits))

    def card(item, latest):
        title = html.escape(item["title"])
        link = html.escape(_href(item["relative"]), quote=True)
        month, daynum = _split_day(item["day"])
        clock = html.escape(item["clock"])
        when = "<span class='mo'>%s</span><span class='da'>%s</span><span class='hm'>%s</span>" % (
            html.escape(month), html.escape(daynum), clock)
        kicker = "<b class='kicker'>最新</b>" if latest else ""
        kind = "row latest" if latest else "row"
        return (
            "<a class='%s' href='%s'><span class='when'>%s</span>"
            "<span class='text'>%s<strong>%s</strong><em>%s</em></span><span class='go'>打开</span></a>"
        ) % (kind, link, when, kicker, title, meta(item))

    count = "%d份" % len(entries) if entries else "还没有"
    if entries:
        latest = card(entries[0], True)
        older = "".join(card(item, False) for item in entries[1:])
        older_block = "<section class='older'><h2><span></span><span>更早的</span></h2>%s</section>" % older if older else ""
    else:
        latest = "<p class='empty'>还没有反馈</p>"
        older_block = ""
    failed = "<p class='failed'>%d 份没整理好。</p>" % failed_count if failed_count else ""
    return """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=1280"><title>用户反馈</title>
<style>
:root { color-scheme: light; }
* { box-sizing: border-box; }
html, body { margin: 0; min-height: 100vh; }
body { display: flex; font: 400 16px/1.7 "PingFang SC", -apple-system, sans-serif; color: #1a1d23; background: #f7f7f5; }
aside { position: sticky; top: 0; width: 220px; height: 100vh; flex: none; padding: 40px 28px; background: #1a1d23; color: #f7f7f5; }
.brand { margin: 0; font: 600 12px/1.6 -apple-system, sans-serif; letter-spacing: 0.14em; color: #b7b3ab; }
aside h1 { margin: 16px 0 0; font-size: 22px; font-weight: 600; line-height: 1.4; }
.count { display: block; margin-top: 8px; font-size: 13px; line-height: 1.6; color: #b7b3ab; font-variant-numeric: tabular-nums; }
aside p { margin: 24px 0 0; font-size: 14px; line-height: 1.7; color: #d4d0c8; }
main { flex: 1; min-width: 0; padding: 40px 48px 72px; }
.row, .older h2 { display: grid; grid-template-columns: 9em minmax(0, 34em) 3em; column-gap: 24px; align-items: start; }
.row { padding: 12px 0 11px; border-bottom: 1px solid #e4e2dc; color: inherit; text-decoration: none; }
.row:hover { background: #f3f1eb; }
.row:focus-visible { outline: 2px solid #1a1d23; outline-offset: -2px; }
.latest { padding-top: 0; }
.when { display: grid; grid-template-columns: 2.7em 2.7em 3.2em; align-items: baseline; padding-top: 3px; font-size: 13px; line-height: 1.6; color: #6b675f; font-variant-numeric: tabular-nums; }
.mo, .da { text-align: right; }
.hm { padding-left: 0.6em; }
.kicker { display: block; margin: 0 0 2px; color: #9f2d22; font-size: 13px; font-weight: 600; line-height: 1.6; }
.latest .when { padding-top: 24px; }
.text strong { display: block; font-size: 16px; font-weight: 600; line-height: 1.6; }
.latest .text strong { font-size: 20px; line-height: 1.5; }
.text em { display: block; margin-top: 2px; color: #6b675f; font-size: 13px; font-style: normal; font-weight: 400; line-height: 1.5; }
.go { justify-self: end; padding-top: 3px; font-size: 14px; font-weight: 600; line-height: 1.6; white-space: nowrap; text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1px; }
.latest .go { padding-top: 24px; }
.row:hover .go { color: #9f2d22; }
.older { margin-top: 36px; }
.older h2 { margin: 0 0 4px; font-size: 13px; font-weight: 600; line-height: 1.6; color: #6b675f; }
.empty, .failed { margin: 0; font-size: 16px; line-height: 1.7; }
.failed { margin-top: 24px; color: #8a5a12; }
</style></head><body>
<aside>
<p class="brand">SKYROCKET</p>
<h1>用户反馈</h1>
<span class="count">%s</span>
</aside>
<main>
%s
%s
%s
</main>
</body></html>
""" % (count, latest, older_block, failed)


_FINDER_LIBC: ctypes.CDLL | None = None
_FINDER_LIBC_FAILED = False


def _finder_xattr():
    """这套 Python 没有 os.getxattr，Finder 标签改走系统库。失败只是没标签，不挡收件。"""
    global _FINDER_LIBC, _FINDER_LIBC_FAILED
    if _FINDER_LIBC_FAILED:
        return None
    if _FINDER_LIBC is None:
        try:
            libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
            libc.getxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
            libc.getxattr.restype = ctypes.c_ssize_t
            libc.setxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
            libc.setxattr.restype = ctypes.c_int
            libc.removexattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
            libc.removexattr.restype = ctypes.c_int
            _FINDER_LIBC = libc
        except OSError:
            _FINDER_LIBC_FAILED = True
            return None
    return _FINDER_LIBC


def set_unread_tag(path, unread):
    """Finder 红色「未读」标签。打不上不影响收件；已经是目标状态就不再写，避免每轮都改时间。"""
    if path.is_symlink() or not path.exists():
        return
    libc = _finder_xattr()
    if libc is None:
        return
    try:
        encoded, name = os.fsencode(path), TAG_ATTR.encode()
        size = libc.getxattr(encoded, name, None, 0, 0, 1)
        current: list[object]
        if size < 0 or size > 65536:
            if size > 65536:
                return
            current = []
        else:
            buf = ctypes.create_string_buffer(size)
            got = libc.getxattr(encoded, name, buf, size, 0, 1)
            loaded = plistlib.loads(buf.raw[:got]) if got > 0 else []
            current = loaded if isinstance(loaded, list) else []
        kept = [item for item in current if not (isinstance(item, str) and item.startswith("未读\n"))]
        desired = kept + ([UNREAD_TAG] if unread else [])
        if desired == current:
            return
        if desired:
            blob = plistlib.dumps(desired, fmt=plistlib.FMT_BINARY)
            if libc.setxattr(encoded, name, blob, len(blob), 0, 1) != 0:
                return
        elif libc.removexattr(encoded, name, 1) != 0:
            return
    except (OSError, ValueError):
        return


def export_reports(data, destination, *, include_archive=False):
    data, destination = Path(data), Path(destination)
    if data.is_symlink() or destination.is_symlink():
        raise RuntimeError("data or desktop directory is a symlink")
    data, destination = data.resolve(), destination.resolve()
    if any((data / name).is_symlink() for name in ("queue.sqlite3", "queue.sqlite3-wal", "queue.sqlite3-shm")):
        raise RuntimeError("queue database path is a symlink")
    destination.mkdir(parents=True, mode=0o700, exist_ok=True)
    destination.chmod(0o700)
    copied, failed = 0, []
    redaction = {"files": 0, "changed": 0}
    exported: dict[str, str] = {}
    entries = []
    located = locate_cases(destination)
    with closing(sqlite3.connect((data / "queue.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT case_id,report,receipt FROM queue WHERE status='ready'").fetchall()
    for case, raw_report, raw_receipt in rows:
        identity = case if isinstance(case, str) and CASE_ID.fullmatch(case) else "invalid_local_case"
        try:
            if identity == "invalid_local_case":
                raise RuntimeError("invalid case identity")
            report, receipt = json.loads(raw_report), json.loads(raw_receipt)
            folder, tray = prepare_case(destination, case, report, receipt, located)
            located[case] = {"path": folder, "tray": tray, "symlink": False}
            ledger = load_ledger(folder)
            for key in ("json_path", "markdown_path"):
                source = Path(report[key])
                parent = data / "reports" / case
                if source.parent != parent or source.is_symlink() or parent.is_symlink() or (data / "reports").is_symlink():
                    raise RuntimeError("invalid report path")
                published = folder / REPORT_NAME[source.suffix]
                outcome = publish_report(source, published, report["artifact_sha256"][str(source)], ledger)
                retire_duplicate(folder, published)
                copied += outcome["written"]
                redaction["files"] += 1
                redaction["changed"] += outcome["changed"]
                exported[str(published)] = outcome["sha256"]
            write_book(folder, LEDGER, (json.dumps(ledger, ensure_ascii=False, sort_keys=True) + "\n").encode())
            if include_archive:
                source = data / "objects" / (case + ".zip")
                if source.is_symlink() or (data / "objects").is_symlink():
                    raise RuntimeError("invalid archive path")
                if (receipt["case_id"] != case or receipt["archive_sha256"] != report["archive_sha256"]
                        or source.stat().st_size != receipt["size_bytes"]):
                    raise RuntimeError("archive receipt binding mismatch")
                copied += copy_verified(source, folder / source.name, receipt["archive_sha256"])
            day, clock, title, note, version, order = feedback_text(report, receipt)
            spoken = report.get("user_description") if isinstance(report.get("user_description"), str) else ""
            entries.append({
                "day": day, "clock": clock, "title": one_line(redact(spoken), 80) or title,
                "note": note, "version": version,
                "order": order, "relative": folder.relative_to(destination).as_posix(),
            })
            set_unread_tag(folder, False)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            failed.append({"case_id": identity, "category": type(exc).__name__})
    entries.sort(key=lambda item: item["order"], reverse=True)
    page_changed = write_book(destination, PAGE_NAME, render_page(entries, len(failed)).encode())
    latest_changed = False
    if entries:
        newest = destination / entries[0]["relative"] / "分析报告.md"
        if newest.is_file() and not newest.is_symlink():
            banner = (
                "# 最新一份\n\n"
                "最近一条。有新的会换掉。更早的看「先看这里」。\n\n---\n\n"
            ).encode()
            latest_changed = write_book(destination, LATEST_NAME, banner + newest.read_bytes())
    elif not (destination / LATEST_NAME).exists():
        latest_changed = write_book(destination, LATEST_NAME, "# 最新一份\n\n还没有收到反馈。\n".encode())
    old_index = destination / OLD_INDEX
    if old_index.is_file() and not old_index.is_symlink() and old_index.read_bytes()[:20].startswith(b"# \xe7\x94\xa8\xe6\x88\xb7\xe5\x8f\x8d\xe9\xa6\x88"):
        old_index.unlink()
    for tray in (UNREAD, READ):
        leftover = destination / tray
        if leftover.is_dir() and not leftover.is_symlink() and not any(leftover.iterdir()):
            leftover.rmdir()
    if (page_changed or latest_changed) and destination == (Path.home() / "Desktop/Skyrocket \u7528\u6237\u53cd\u9988\u62a5\u544a").resolve():
        subprocess.run(["/usr/bin/open", str(destination / PAGE_NAME)], check=False, timeout=10)
    return {"desktop_reports": str(destination), "cases": len(rows), "copied_files": copied,
            "redaction": redaction, "exported_sha256": exported, "includes_archive": bool(include_archive),
            "inbox": {"count": len(entries)},
            "failed": failed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--destination", type=Path, default=Path.home() / "Desktop/Skyrocket 用户反馈报告")
    parser.add_argument("--include-archive", action="store_true",
                        help="同时导出原始诊断 ZIP；默认只导出脱敏分析报告")
    args = parser.parse_args()
    os.umask(0o077)
    result = export_reports(args.data_dir, args.destination, include_archive=args.include_archive)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
