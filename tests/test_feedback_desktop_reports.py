"""Desktop delivery retains original bytes and never overwrites user changes."""

import ctypes
import hashlib
import io
import json
import os
import plistlib
import runpy
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from sf_feedback_admin import FeedbackAgent
from sf_feedback_analyzer import analyze_archive
from sf_feedback_github import GitHubInbox
from tests._base import SFCase
from tests.test_feedback_full_bundle import full_packet
from tests.test_feedback_pipeline import MemoryGitHub
from tools import feedback_agent
from tools import feedback_desktop_reports as desktop


def exported_case(destination, case):
    matches = [marker.parent for marker in Path(destination).rglob("案件编号.txt")
               if not marker.is_symlink() and marker.read_text(encoding="utf-8").strip() == case]
    if len(matches) != 1:
        raise AssertionError((case, matches))
    return matches[0]


class DesktopReportTests(SFCase):
    def case(self, root, api=None):
        api = MemoryGitHub() if api is None else api
        path, envelope, _content = full_packet(root)
        receipt = GitHubInbox(api).accept(envelope, path.read_bytes())
        agent = FeedbackAgent(api, root / "data", analyzer=analyze_archive)
        result = agent.run_once()
        self.assertEqual(result["failed"], [])
        self.assertTrue(result["ready"])
        return api, receipt["case_id"], agent

    def test_reports_are_exported_without_the_original_packet_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, case, agent = self.case(root)
            destination = root / "desktop"
            first = desktop.export_reports(agent.root, destination)
            self.assertEqual(first["failed"], [])
            self.assertEqual(first["copied_files"], 2)
            self.assertFalse(first["includes_archive"])
            folder = exported_case(destination, case)
            self.assertEqual(folder.parent.name, "反馈")
            self.assertNotIn(case.split("-", 1)[1][:8], folder.name)
            self.assertNotIn("待核实", folder.name)
            self.assertTrue((folder / "分析报告.md").is_file())
            self.assertTrue((folder / "分析报告.json").is_file())
            self.assertFalse((folder / (case + ".zip")).exists())
            page = (destination / "先看这里.html").read_text(encoding="utf-8")
            self.assertIn("最新", page)
            self.assertIn("打开", page)
            self.assertTrue((destination / "最新一份.md").is_file())
            self.assertFalse((destination / "未读").exists())
            self.assertFalse((destination / "已读").exists())
            self.assertEqual(desktop.export_reports(agent.root, destination)["copied_files"], 0)

    def test_explicit_archive_export_preserves_matching_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, case, agent = self.case(root)
            destination = root / "desktop"
            result = desktop.export_reports(agent.root, destination, include_archive=True)
            self.assertTrue(result["includes_archive"])
            folder = exported_case(destination, case)
            self.assertEqual((folder / (case + ".zip")).read_bytes(),
                             (agent.root / "objects" / (case + ".zip")).read_bytes())

    def test_modified_desktop_report_is_not_overwritten_and_other_cases_continue(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            api, first_case, agent = self.case(root)
            destination = root / "desktop"
            desktop.export_reports(agent.root, destination)
            report = exported_case(destination, first_case) / "分析报告.md"
            report.write_text("owner notes")
            _api, second_case, _agent = self.case(root, api)
            result = desktop.export_reports(agent.root, destination)
            self.assertEqual(result["failed"][0]["case_id"], first_case)
            self.assertEqual(report.read_text(), "owner notes")
            self.assertEqual(exported_case(destination, second_case).parent.name, "反馈")
            self.assertFalse((exported_case(destination, second_case) / (second_case + ".zip")).exists())

    def test_invalid_case_path_and_receipt_cannot_export_unbound_archives(self):
        for fault in ("identity", "path", "receipt", "source_hash", "case_link", "object_link"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                _api, case, agent = self.case(root)
                destination = root / "desktop"
                with closing(sqlite3.connect(agent.database)) as db:
                    with db:
                        raw_report, raw_receipt = db.execute("SELECT report,receipt FROM queue WHERE case_id=?", (case,)).fetchone()
                        report, receipt = json.loads(raw_report), json.loads(raw_receipt)
                        if fault == "identity":
                            db.execute("UPDATE queue SET case_id='../unsafe'")
                        elif fault == "path":
                            report["json_path"] = str(root / "outside.json")
                            db.execute("UPDATE queue SET report=?", (json.dumps(report),))
                        elif fault == "receipt":
                            receipt["archive_sha256"] = "0" * 64
                            db.execute("UPDATE queue SET receipt=?", (json.dumps(receipt),))
                        elif fault == "source_hash":
                            Path(report["json_path"]).write_text("modified source")
                if fault == "case_link":
                    destination.mkdir()
                    (destination / case).symlink_to(root, target_is_directory=True)
                if fault == "object_link":
                    archive = agent.root / "objects" / (case + ".zip")
                    body = archive.read_bytes()
                    archive.unlink()
                    elsewhere = root / "elsewhere.zip"
                    elsewhere.write_bytes(body)
                    archive.symlink_to(elsewhere)
                result = desktop.export_reports(agent.root, destination, include_archive=True)
                self.assertEqual(len(result["failed"]), 1)

    def test_symlink_roots_database_and_targets_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, _case, agent = self.case(root)
            alias = root / "alias"
            alias.symlink_to(agent.root, target_is_directory=True)
            with self.assertRaises(RuntimeError):
                desktop.export_reports(alias, root / "desktop")
            with self.assertRaises(RuntimeError):
                desktop.export_reports(agent.root, alias)
            bad = root / "bad-data"
            bad.mkdir()
            (bad / "queue.sqlite3").symlink_to(agent.database)
            with self.assertRaises(RuntimeError):
                desktop.export_reports(bad, root / "desktop")

    def test_copy_limits_hashes_symlinks_and_concurrent_changes_are_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, target = root / "source", root / "target"
            source.write_bytes(b"synthetic body")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaises(RuntimeError):
                desktop.copy_verified(source, target, "0" * 64)
            with patch.object(desktop, "MAX_FULL_ARCHIVE_BYTES", 1), self.assertRaises(RuntimeError):
                desktop.copy_verified(source, target, digest)
            link = root / "link"
            link.symlink_to(source)
            with self.assertRaises(RuntimeError):
                desktop.copy_verified(link, target, digest)
            target.symlink_to(source)
            with self.assertRaises(RuntimeError):
                desktop.copy_verified(source, target, digest)
            target.unlink()
            for matching in (True, False):
                def raced(_temporary, destination):
                    Path(destination).write_bytes(source.read_bytes() if matching else b"owner change")
                    raise FileExistsError
                with patch.object(desktop.os, "link", side_effect=raced):
                    if matching:
                        self.assertEqual(desktop.copy_verified(source, target, digest), 0)  # discipline-ok(R6): copied-file count, not desktop geometry
                    else:
                        with self.assertRaises(RuntimeError):
                            desktop.copy_verified(source, target, digest)
                target.unlink()
            original_link = os.link
            def corrupt(temporary, destination):
                original_link(temporary, destination)
                Path(destination).write_bytes(b"corrupt")
            with patch.object(desktop.os, "link", side_effect=corrupt), self.assertRaises(RuntimeError):
                desktop.copy_verified(source, target, digest)

    def test_agent_combines_desktop_errors_with_its_single_notification_sync(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            api, _case, agent = self.case(root)
            notice = Mock()
            notice.sync.return_value = {"failed": []}
            arguments = ["feedback_agent", "--data-dir", str(agent.root), "--gh", "/synthetic/gh", "--desktop-dir", str(root / "desktop")]
            with patch.object(sys, "argv", arguments), patch.object(feedback_agent, "GitHubAPI", return_value=api), \
                    patch.object(feedback_agent.subprocess, "run", return_value=SimpleNamespace(stdout="synthetic-token")), \
                    patch.object(feedback_agent, "FeedbackNotifications", return_value=notice), patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(feedback_agent.main(), 0)
                notice.sync.assert_called_once()
                with patch.object(feedback_agent, "export_reports", return_value={"failed": [{"case_id": "synthetic", "category": "RuntimeError"}]}):
                    self.assertEqual(feedback_agent.main(), 1)
                self.assertIn("desktop:", notice.sync.call_args.args[1])

    def test_export_cli_runs_without_authentication_or_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, _case, agent = self.case(root)
            args = ["feedback_desktop_reports", "--data-dir", str(agent.root), "--destination", str(root / "desktop")]
            with patch.object(sys, "argv", args), patch("sys.stdout", new_callable=io.StringIO):
                with self.assertRaises(SystemExit) as caught:
                    runpy.run_module("tools.feedback_desktop_reports", run_name="__main__")
            self.assertEqual(caught.exception.code, 0)

    def test_a_renamed_folder_is_left_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, case, agent = self.case(root)
            destination = root / "desktop"
            desktop.export_reports(agent.root, destination)
            folder = exported_case(destination, case)
            renamed = folder.parent / "我记下的"
            folder.rename(renamed)
            again = desktop.export_reports(agent.root, destination)
            self.assertEqual(again["failed"], [])
            self.assertEqual(exported_case(destination, case), renamed)

    def test_a_preexisting_hash_folder_moves_into_the_plain_list(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, case, agent = self.case(root)
            destination = root / "desktop"
            desktop.export_reports(agent.root, destination)
            folder = exported_case(destination, case)
            legacy = destination / case
            folder.rename(legacy)
            result = desktop.export_reports(agent.root, destination)
            self.assertEqual(result["failed"], [])
            self.assertFalse(legacy.exists())
            self.assertEqual(exported_case(destination, case).parent.name, "反馈")
            self.assertEqual(result["inbox"]["count"], 1)

    def test_case_folder_name_drops_secrets_and_jargon(self):
        version = "1.4.125"
        report = {"user_description": "token=do-not-export " + os.path.expanduser("~"),
                  "conclusion": "insufficient_evidence",
                  "source_context": {"capture_completed_at": "2026-12-21T07:04:00+00:00",
                                     "app_version": version}}
        case = "feedback-" + ("ab" * 16)
        name = desktop.case_folder_name(case, report, {"received_at": "2026-12-21T08:04:00+00:00"})
        day, _clock = desktop.spoken_day("2026-12-21T07:04:00+00:00")
        self.assertNotIn("do-not-export", name)
        self.assertNotIn(os.path.expanduser("~"), name)
        self.assertNotIn("abababab", name)
        self.assertNotIn("证据不足", name)
        self.assertNotIn(version, name)
        self.assertIn(day, name)
        self.assertIn("无说明", name)


class SecondPassRedactionTests(SFCase):
    """桌面那份是会被看见、被同步、被截图的地方：必须再过一遍身份与凭据。

    分析器写的那一份存在 0700 的私有对象目录里；复制到桌面时二次脱敏，
    同时**保留来源哈希绑定**（桌面副本可以变短变样，但它来自哪个原始件必须可追）。
    """

    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "report.json"
        self.target = self.root / "desktop" / "report.json"
        self.target.parent.mkdir(parents=True)

    def write(self, body):
        self.source.write_bytes(body)
        return hashlib.sha256(body).hexdigest()

    def test_a_secret_and_identity_never_reach_the_desktop_copy(self):
        body = json.dumps({"note": "token=do-not-export 这一段留着",
                           "home": os.path.expanduser("~")}).encode()
        digest = self.write(body)
        outcome = desktop.write_redacted(self.source, self.target, digest)
        text = self.target.read_text(encoding="utf-8")
        self.assertNotIn("do-not-export", text)
        self.assertNotIn(os.path.expanduser("~"), text)
        self.assertIn("<REDACTED>", text)
        self.assertEqual(outcome["changed"], 1, "桌面副本与原始件不同时必须记账为改过")
        self.assertEqual(outcome["sha256"], hashlib.sha256(self.target.read_bytes()).hexdigest())
        self.assertEqual(self.source.read_bytes(), body, "私有目录里那一份必须逐字节不动")

    def test_json_keys_are_scrubbed_and_the_copy_stays_valid_json(self):
        body = json.dumps({os.path.expanduser("~") + "/Library/reports": "反馈编号"}).encode()
        digest = self.write(body)
        desktop.write_redacted(self.source, self.target, digest)
        restored = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(list(restored), ["~/Library/reports"])
        self.assertNotIn(os.path.expanduser("~") + "/Library", self.target.read_text(encoding="utf-8"))

    def test_json_formatting_limit_is_enforced(self):
        body = json.dumps({"data": "fixture"}).encode()
        self.write(body)
        with patch.object(desktop, "MAX_REPORT_BYTES", 1):
            with self.assertRaisesRegex(RuntimeError, "redacted report exceeds"):
                desktop.redacted_body(self.source, body)

    def test_redacted_report_is_checked_by_the_full_feedback_privacy_guard(self):
        body = json.dumps({"note": "fixture"}).encode()
        self.write(body)
        with patch.object(desktop, "check_privacy", side_effect=desktop.PrivacyRejected("late secret")):
            with self.assertRaisesRegex(RuntimeError, "failed privacy validation"):
                desktop.redacted_body(self.source, body)

    def test_markdown_copy_is_checked_by_the_full_feedback_privacy_guard(self):
        body = b"fixture"
        self.source = self.root / "report.md"
        self.write(body)
        with patch.object(desktop, "check_privacy", side_effect=desktop.PrivacyRejected("late secret")):
            with self.assertRaisesRegex(RuntimeError, "failed privacy validation"):
                desktop.redacted_body(self.source, body)

    def test_markdown_formatting_limit_is_enforced(self):
        body = b"markdown body"
        self.source = self.root / "report.md"
        self.write(body)
        with patch.object(desktop, "MAX_REPORT_BYTES", 1):
            with self.assertRaisesRegex(RuntimeError, "redacted report exceeds"):
                desktop.redacted_body(self.source, body)

    def test_read_after_stat_detects_a_source_that_grows(self):
        body = b"{}"
        digest = self.write(body)
        original_read = Path.read_bytes

        def grown():
            data = original_read(self.source)
            return data + b"x" * (desktop.MAX_REPORT_BYTES + 1)

        with patch.object(Path, "read_bytes", side_effect=grown):
            with self.assertRaisesRegex(RuntimeError, "report exceeds its limit"):
                desktop.write_redacted(self.source, self.target, digest)

    def test_source_stat_failure_is_reported_as_unavailable(self):
        digest = self.write(b"{}")
        with patch.object(Path, "stat", side_effect=OSError("stat failed")):
            with self.assertRaisesRegex(RuntimeError, "source artifact unavailable"):
                desktop.write_redacted(self.source, self.target, digest)

    def test_redacted_json_key_collision_is_refused(self):
        body = json.dumps({os.path.expanduser("~") + "/a": 1, "~/a": 2}).encode()
        digest = self.write(body)
        with self.assertRaisesRegex(RuntimeError, "key collision"):
            desktop.write_redacted(self.source, self.target, digest)
        self.assertFalse(self.target.exists())

    def test_redacted_output_size_is_limited_after_formatting(self):
        body = json.dumps({"data": "fixture"}).encode()
        digest = self.write(body)
        oversized = b"x" * (desktop.MAX_REPORT_BYTES + 1)
        with patch.object(desktop, "redacted_body", return_value=oversized):
            with self.assertRaisesRegex(RuntimeError, "redacted report exceeds"):
                desktop.write_redacted(self.source, self.target, digest)
        self.assertFalse(self.target.exists())

    def test_hashes_and_numbers_survive_the_redaction_unchanged(self):
        """不能把 SHA-256 或计数当成凭据抹掉 —— 那会悄悄毁掉与原始件的绑定关系。"""
        digest_value = hashlib.sha256(b"x").hexdigest()
        body = json.dumps({"sha": digest_value, "count": 7, "ok": True, "ratio": 1.5,
                           "list": [digest_value]}).encode()
        source_digest = self.write(body)
        desktop.write_redacted(self.source, self.target, source_digest)
        self.assertEqual(json.loads(self.target.read_text(encoding="utf-8")),
                         json.loads(body.decode("utf-8")))

    def test_a_malformed_json_report_is_refused_not_copied_raw(self):
        digest = self.write(b"{not json")
        with self.assertRaises(RuntimeError) as raised:
            desktop.write_redacted(self.source, self.target, digest)
        self.assertIn("unreadable", str(raised.exception))
        self.assertFalse(self.target.exists())

    def test_unavailable_identity_needles_fail_closed(self):
        digest = self.write(json.dumps({"note": "x"}).encode())
        with patch.object(desktop, "identity_needles", lambda issues: issues.append("no_home")):
            with self.assertRaises(RuntimeError) as raised:
                desktop.write_redacted(self.source, self.target, digest)
        self.assertIn("identity redaction unavailable", str(raised.exception))
        self.assertFalse(self.target.exists(), "取不到脱敏规则时不许写出一份「以为干净」的报告")

    def test_the_source_hash_binding_is_still_enforced(self):
        self.write(b"{}")
        with self.assertRaises(RuntimeError) as raised:
            desktop.write_redacted(self.source, self.target, "0" * 64)
        self.assertIn("source checksum mismatch", str(raised.exception))

    def test_republish_replaces_an_owned_copy_only(self):
        digest = self.write(json.dumps({"note": "one"}).encode())
        ledger = {}
        desktop.publish_report(self.source, self.target, digest, ledger)
        self.assertEqual(json.loads(self.target.read_text(encoding="utf-8"))["note"], "one")
        digest = self.write(json.dumps({"note": "two"}).encode())
        desktop.publish_report(self.source, self.target, digest, ledger)
        self.assertEqual(json.loads(self.target.read_text(encoding="utf-8"))["note"], "two")
        self.target.write_text("用户改过", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "refusing to overwrite"):
            desktop.publish_report(self.source, self.target, digest, ledger)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "用户改过")

    def test_a_modified_desktop_copy_is_refused_and_an_identical_one_is_a_no_op(self):
        digest = self.write(json.dumps({"note": "token=do-not-export"}).encode())
        first = desktop.write_redacted(self.source, self.target, digest)
        self.assertEqual(first["written"], 1)
        self.assertEqual(desktop.write_redacted(self.source, self.target, digest)["written"], 0)
        self.target.write_text("用户自己改过", encoding="utf-8")
        with self.assertRaises(RuntimeError) as raised:
            desktop.write_redacted(self.source, self.target, digest)
        self.assertIn("refusing to overwrite", str(raised.exception))

    def test_an_oversized_report_is_refused_before_reading_it_all(self):
        digest = self.write(b"x" * (desktop.MAX_REPORT_BYTES + 1))
        with self.assertRaises(RuntimeError) as raised:
            desktop.write_redacted(self.source, self.target, digest)
        self.assertIn("exceeds its limit", str(raised.exception))
        self.assertFalse(self.target.exists())

    def test_re_exporting_an_unchanged_archive_is_a_no_op_and_a_modified_one_is_refused(self):
        """原始件那条路线仍然要求证：重复导出不许重写，桌面那份被改过就不许覆盖。

        报告文件现在走二次脱敏的写入器，`copy_verified` 只剩原始 ZIP 这一条路 ——
        它自己的三道守卫不能再指望别的用例顺带跑到。
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, case, agent = DesktopReportTests().case(root)
            destination = root / "desktop"
            original = (agent.root / "objects" / (case + ".zip")).read_bytes()
            first = desktop.export_reports(agent.root, destination, include_archive=True)
            self.assertEqual(first["failed"], [])
            archived = exported_case(destination, case) / (case + ".zip")
            self.assertEqual(archived.read_bytes(), original)
            self.assertEqual(first["copied_files"], 3, "两份报告加一份原始包")

            again = desktop.export_reports(agent.root, destination, include_archive=True)
            self.assertEqual(again["failed"], [])
            self.assertEqual(again["copied_files"], 0, "内容一致时重复导出必须是空操作")

            archived.write_text("用户自己动过桌面这份", encoding="utf-8")
            third = desktop.export_reports(agent.root, destination, include_archive=True)
            self.assertEqual([item["category"] for item in third["failed"]], ["RuntimeError"])
            self.assertEqual(archived.read_text(encoding="utf-8"), "用户自己动过桌面这份",
                             "被改过的桌面副本不许被悄悄覆盖回原样")
            self.assertEqual((agent.root / "objects" / (case + ".zip")).read_bytes(), original,
                             "私有目录里那一份始终是原始件")

    def test_symlinked_source_or_desktop_target_is_refused_before_any_write(self):
        """两份都是软链接就不许写：桌面目录可能被人换成指向别处的替身。"""
        real = self.root / "real.json"
        digest = self.write(real.read_bytes() if real.exists() else b"{}")
        link = self.root / "link.json"
        link.symlink_to(self.source)
        with self.assertRaises(RuntimeError) as raised:
            desktop.write_redacted(link, self.target, digest)
        self.assertIn("source artifact is a symlink", str(raised.exception))
        self.target.symlink_to(self.source)
        with self.assertRaises(RuntimeError) as raised:
            desktop.write_redacted(self.source, self.target, digest)
        self.assertIn("desktop target is a symlink", str(raised.exception))

    def test_a_desktop_file_that_changes_under_the_write_is_detected(self):
        """链接完之后被改写：读回来核对的是**自己写出的字节**，不是源文件。"""
        digest = self.write(json.dumps({"note": "token=do-not-export"}).encode())
        original_link = os.link

        def corrupt(temporary, destination, **kwargs):
            original_link(temporary, destination, **kwargs)
            self.target.write_bytes(b"someone else")

        with patch.object(desktop.os, "link", side_effect=corrupt):
            with self.assertRaises(RuntimeError) as raised:
                desktop.write_redacted(self.source, self.target, digest)
        self.assertIn("desktop copy mismatch", str(raised.exception))
        self.assertFalse(self.source.is_symlink(), "原始件不该被这次失败的写入动过")

    def test_write_refuses_an_unavailable_destination_directory(self):
        digest = self.write(b"{}")
        with patch.object(desktop.os, "open", side_effect=OSError("no directory")):
            with self.assertRaisesRegex(RuntimeError, "directory unavailable"):
                desktop.write_redacted(self.source, self.target, digest)
        self.assertFalse(self.target.exists())

    def test_write_refuses_when_the_temporary_file_cannot_be_created(self):
        digest = self.write(b"{}")
        real_open = desktop.os.open

        def fail_temporary(name, flags, mode=0o777, *, dir_fd=None):
            if isinstance(name, str) and name.startswith(".feedback-"):
                raise OSError("read-only directory")
            return real_open(name, flags, mode, dir_fd=dir_fd)

        with patch.object(desktop.os, "open", side_effect=fail_temporary):
            with self.assertRaises(OSError):
                desktop.write_redacted(self.source, self.target, digest)
        self.assertFalse(self.target.exists())

    def test_temporary_stream_failure_closes_the_open_file_descriptor(self):
        digest = self.write(b"{}")
        with patch.object(desktop.os, "fdopen", side_effect=OSError("stream failed")):
            with self.assertRaisesRegex(OSError, "stream failed"):
                desktop.write_redacted(self.source, self.target, digest)
        self.assertFalse(any(self.target.parent.glob(".feedback-*.tmp")))

    def test_concurrent_identical_destination_is_idempotent(self):
        digest = self.write(b"{}")
        expected = desktop.redacted_body(self.source, b"{}")

        def already_there(*args, **kwargs):
            self.target.write_bytes(expected)
            raise FileExistsError(self.target)

        with patch.object(desktop.os, "link", side_effect=already_there):
            result = desktop.write_redacted(self.source, self.target, digest)
        self.assertEqual(result["written"], 0)
        self.assertEqual(self.target.read_bytes(), expected)

    def test_concurrent_changed_destination_is_refused(self):
        digest = self.write(b"{}")

        def changed_destination(*args, **kwargs):
            self.target.write_bytes(b"different")
            raise FileExistsError(self.target)

        with patch.object(desktop.os, "link", side_effect=changed_destination):
            with self.assertRaisesRegex(RuntimeError, "changed concurrently"):
                desktop.write_redacted(self.source, self.target, digest)
        self.assertEqual(self.target.read_bytes(), b"different")

    def test_export_reports_counts_every_desktop_file_it_redacted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, case, agent = DesktopReportTests().case(root)
            destination = root / "desktop"
            result = desktop.export_reports(agent.root, destination)
            self.assertEqual(result["failed"], [])
            self.assertEqual(result["redaction"]["files"], 2)
            self.assertEqual(len(result["exported_sha256"]), 2)
            for path, recorded in result["exported_sha256"].items():
                self.assertEqual(recorded, hashlib.sha256(Path(path).read_bytes()).hexdigest())
                if Path(path).suffix == ".json":
                    json.loads(Path(path).read_text(encoding="utf-8"))


CASE = "feedback-" + ("cd" * 16)
OTHER = "feedback-" + ("ef" * 16)


def sample_pair(when="2020-05-06T07:08:00+00:00", description="你好", version="beta"):
    report = {
        "user_description": description,
        "conclusion": "no_known_issue",
        "source_context": {"capture_completed_at": when, "app_version": version},
    }
    return report, {"received_at": when}


class InboxGuardTests(SFCase):
    def test_unreadable_dates_and_non_text_fields_stay_blank(self):
        day, clock = desktop.spoken_day("not-a-date")
        self.assertEqual((day, clock), ("日期不明", ""))
        naive = desktop.spoken_day("2020-05-06T07:08:00")
        self.assertIn("年", naive[0])
        self.assertTrue(naive[1])
        older = desktop.spoken_day("2020-05-06T07:08:00+00:00")
        self.assertIn("年", older[0])
        blank = desktop.feedback_text({"user_description": None, "source_context": {
            "capture_completed_at": "2020-05-06T07:08:00", "app_version": 1}}, {})
        self.assertEqual(blank[2], "无说明")
        self.assertEqual(blank[4], "")
        broken = desktop.feedback_text({"source_context": {"capture_completed_at": "nope"}}, {})
        self.assertEqual(broken[5], "")

    def test_case_names_reject_a_bad_identity_or_an_unsafe_label(self):
        with self.assertRaisesRegex(RuntimeError, "invalid case identity"):
            desktop.case_folder_name("not-a-case", {}, {})
        with patch.object(desktop, "feedback_text", return_value=("12月1日", "", "a/b", "", "", "")):
            with self.assertRaisesRegex(RuntimeError, "unsafe"):
                desktop.case_folder_name(CASE, {}, {})

    def test_bookkeeping_refuses_a_link_and_a_file_that_disappears(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            link = root / "先看这里.html"
            link.symlink_to(root / "missing")
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.write_book(root, link.name, b"new")
            book = root / "账本.txt"
            book.write_bytes(b"old")
            real = Path.read_bytes

            def disappear(self):
                if self.name == book.name:
                    raise OSError("gone")
                return real(self)

            with patch.object(Path, "read_bytes", disappear):
                with self.assertRaisesRegex(RuntimeError, "symlink"):
                    desktop.write_book(root, book.name, b"new")

    def test_ledger_and_publish_refuse_damaged_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "case"
            folder.mkdir()
            ledger = folder / ".导出记录.json"
            real_ledger = root / "real.json"
            real_ledger.write_text("{}", encoding="utf-8")
            ledger.symlink_to(real_ledger)
            with self.assertRaisesRegex(RuntimeError, "unreadable"):
                desktop.load_ledger(folder)
            ledger.unlink()
            ledger.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "unreadable"):
                desktop.load_ledger(folder)
            source = root / "a.md"
            source.write_bytes(b"hello")
            digest = hashlib.sha256(b"hello").hexdigest()
            link = root / "分析报告.md"
            link.symlink_to(source)
            with self.assertRaisesRegex(RuntimeError, "modified"):
                desktop.publish_report(source, link, digest, {})
            target = folder / "分析报告.md"
            target.write_bytes(b"hello")
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                desktop.publish_report(source, target, "0" * 64, {})
            duplicate = folder / ("analysis-" + ("ab" * 16) + ".md")
            duplicate.write_bytes(target.read_bytes())
            desktop.retire_duplicate(folder, target)
            self.assertFalse(duplicate.exists())

    def test_trays_and_case_markers_reject_links_and_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            link = root / "反馈"
            link.symlink_to(root, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.ensure_tray(link)
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.locate_cases(root)

            class Flip:
                def __init__(self):
                    self.seen = 0

                def is_symlink(self):
                    self.seen += 1
                    return self.seen > 1

                def mkdir(self, mode=0, exist_ok=False):
                    return None

                def is_dir(self):
                    return True

                def chmod(self, mode):
                    raise AssertionError("tray should already have been refused")

            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.ensure_tray(Flip())

            quiet = root / "quiet"
            quiet_tray = quiet / "已读"
            quiet_tray.mkdir(parents=True)
            (quiet_tray / "plain.txt").write_text("skip", encoding="utf-8")
            self.assertEqual(desktop.locate_cases(quiet), {})

            faults = root / "faults"
            faults.mkdir()
            read = faults / "已读"
            read.mkdir()
            linked = read / "linked"
            linked.mkdir()
            (linked / "案件编号.txt").symlink_to(faults)
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.locate_cases(faults)
            for child in list(read.iterdir()):
                if child.is_symlink() or child.is_file():
                    child.unlink()
                else:
                    for nested in child.iterdir():
                        nested.unlink()
                    child.rmdir()
            huge = read / "huge"
            huge.mkdir()
            (huge / "案件编号.txt").write_text("x" * 129, encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "mismatch"):
                desktop.locate_cases(faults)
            (huge / "案件编号.txt").unlink()
            huge.rmdir()
            bad = read / "bad"
            bad.mkdir()
            (bad / "案件编号.txt").write_text("not-a-case", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "invalid case identity"):
                desktop.locate_cases(faults)
            (bad / "案件编号.txt").unlink()
            bad.rmdir()
            mismatch = read / CASE
            mismatch.mkdir()
            (mismatch / "案件编号.txt").write_text(OTHER + "\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "mismatch"):
                desktop.locate_cases(faults)
            for nested in mismatch.iterdir():
                nested.unlink()
            mismatch.rmdir()
            for name in ("one", "two"):
                folder = read / name
                folder.mkdir()
                (folder / "案件编号.txt").write_text(CASE + "\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "duplicated"):
                desktop.locate_cases(faults)

    def test_legacy_case_folders_and_a_linked_tray_entry_are_recognized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = root / CASE
            legacy.mkdir()
            plain = root / "已读" / "plain-dir"
            plain.mkdir(parents=True)
            found = desktop.locate_cases(root)
            self.assertEqual(found[CASE]["tray"], "legacy")
            (root / "已读" / "linked-dir").symlink_to(legacy, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.locate_cases(root)

    def test_prepare_case_stops_on_name_collisions_and_a_wrong_marker(self):
        report, receipt = sample_pair()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            home = root / "反馈"
            home.mkdir()
            day, clock, title, _note, _version, _order = desktop.feedback_text(report, receipt)
            base = f"{day} {title}"
            hour, minute = clock.split(":")
            names = [
                base,
                f"{day} {int(hour)}点{int(minute)}分 {title}",
                f"{base} {CASE[len('feedback-'):][:8]}",
            ]
            for name in names:
                folder = home / name
                folder.mkdir()
                (folder / "案件编号.txt").write_text(OTHER + "\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "collision"):
                desktop.prepare_case(root, CASE, report, receipt, {})
            for name in names:
                (home / name).rename(home / (name + "-kept"))
            (home / names[0]).symlink_to(home, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.prepare_case(root, CASE, report, receipt, {})
            (home / names[0]).unlink()
            blocked = home / names[0]
            blocked.mkdir()
            (blocked / "案件编号.txt").symlink_to(home)
            folder, _tray = desktop.prepare_case(root, CASE, report, receipt, {})
            self.assertNotEqual(folder.name, names[0])
            outside = root / "outside"
            outside.mkdir()
            located = {CASE: {"path": outside, "tray": "未读", "symlink": False}}
            (home / folder.name).mkdir(exist_ok=True)
            with self.assertRaisesRegex(RuntimeError, "collision"):
                desktop.prepare_case(root, CASE, report, receipt, located)
            linked = root / "linked-case"
            linked.symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                desktop.prepare_case(root, CASE, report, receipt, {
                    CASE: {"path": linked, "tray": "反馈", "symlink": False}})
            other_report, other_receipt = sample_pair(description="另一条")
            fresh, _tray = desktop.prepare_case(root, OTHER, other_report, other_receipt, {})
            (fresh / "案件编号.txt").write_text(CASE + "\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "mismatch"):
                desktop.prepare_case(root, OTHER, sample_pair(description="另一条")[0],
                                     sample_pair(description="另一条")[1],
                                     {OTHER: {"path": fresh, "tray": "反馈", "symlink": False}})
            escaped = root / "escape"
            escaped.mkdir()
            with patch.object(Path, "is_relative_to", lambda self, other: False):
                with self.assertRaisesRegex(RuntimeError, "escapes"):
                    desktop.prepare_case(escaped, CASE, report, receipt, {})

    def test_page_splits_an_unknown_day_and_tags_follow_the_requested_state(self):
        page = desktop.render_page([{
            "day": "日期不明", "clock": "", "title": "无说明", "note": "", "version": "",
            "relative": "反馈/日期不明 无说明",
        }], 0)
        self.assertIn("日期不明", page)

        def lib(payload=b"", size=None, set_result=0, remove_result=0, explode=False):
            chosen = len(payload) if size is None else size

            def getxattr(encoded, name, buf, length, position, options):
                if explode:
                    raise OSError("xattr")
                if buf is None:
                    return chosen
                data = payload[:length]
                ctypes.memmove(buf, data, len(data))
                return len(data)

            def setxattr(encoded, name, blob, length, position, options):
                return set_result

            def removexattr(encoded, name, options):
                return remove_result

            return SimpleNamespace(getxattr=getxattr, setxattr=setxattr, removexattr=removexattr)

        def reset(failed=False):
            state["_FINDER_LIBC"] = None
            state["_FINDER_LIBC_FAILED"] = failed

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "case"
            folder.mkdir()
            state = vars(desktop)
            saved = (state["_FINDER_LIBC"], state["_FINDER_LIBC_FAILED"])
            try:
                reset(True)
                desktop.set_unread_tag(folder, True)
                desktop.set_unread_tag(folder / "missing", True)
                reset(False)
                with patch.object(desktop.ctypes, "CDLL", side_effect=OSError("no lib")):
                    desktop.set_unread_tag(folder, True)
                reset(False)
                with patch.object(desktop.ctypes, "CDLL", return_value=lib(size=70000)):
                    desktop.set_unread_tag(folder, True)
                reset(False)
                with patch.object(desktop.ctypes, "CDLL", return_value=lib(size=-1, set_result=1)):
                    desktop.set_unread_tag(folder, True)
                reset(False)
                present = plistlib.dumps(["未读\n6"], fmt=plistlib.FMT_BINARY)
                with patch.object(desktop.ctypes, "CDLL", return_value=lib(payload=present)):
                    desktop.set_unread_tag(folder, True)
                reset(False)
                with patch.object(desktop.ctypes, "CDLL", return_value=lib(payload=present, remove_result=1)):
                    desktop.set_unread_tag(folder, False)
                reset(False)
                with patch.object(desktop.ctypes, "CDLL", return_value=lib(explode=True)):
                    desktop.set_unread_tag(folder, True)
                reset(False)
                odd = plistlib.dumps({"not": "a list"}, fmt=plistlib.FMT_BINARY)
                with patch.object(desktop.ctypes, "CDLL", return_value=lib(payload=odd)):
                    desktop.set_unread_tag(folder, True)
            finally:
                state["_FINDER_LIBC"] = saved[0]
                state["_FINDER_LIBC_FAILED"] = saved[1]

    def test_a_finished_inbox_drops_the_old_index_and_empty_trays(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _api, _case, agent = DesktopReportTests().case(root)
            inbox = root / "Desktop" / "Skyrocket 用户反馈报告"
            opened = Mock()
            with patch.object(Path, "home", return_value=root), patch.object(
                    desktop.subprocess, "run", opened):
                first = desktop.export_reports(agent.root, inbox)
            self.assertEqual(first["failed"], [])
            self.assertTrue(opened.called)
            (inbox / "收件一览.md").write_bytes("# 用户反馈\n旧清单\n".encode())
            for name in ("未读", "已读"):
                (inbox / name).mkdir()
            with patch.object(Path, "home", return_value=root), patch.object(
                    desktop.subprocess, "run", opened):
                second = desktop.export_reports(agent.root, inbox)
            self.assertEqual(second["failed"], [])
            self.assertFalse((inbox / "收件一览.md").exists())
            self.assertFalse((inbox / "未读").exists())
            self.assertFalse((inbox / "已读").exists())
