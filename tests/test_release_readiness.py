"""发版前准备检查：只报告阻断，不改仓库、不启动测试、不创建发布状态。"""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
from pathlib import Path

from tests._base import SFCase
from tools import release_readiness as ready


class ReleaseReadinessTests(SFCase):
    def test_numbered_notes_within_limit_pass(self):
        version = "1.2.3"
        text = "V1.2.3 发布说明（Beta）：准备更清楚\n\n1. 修复重新打开后设置没有保留的问题。\n"
        self.assertEqual(ready.note_problems(text, version), [])

    def test_missing_notes_section_blocks(self):
        version = "1.2.3"
        problems = ready.note_problems("V1.2.2 发布说明:\n\n1. 旧内容。\n", version)
        self.assertTrue(problems)
        self.assertIn(version, problems[0])

    def test_broken_numbering_blocks(self):
        text = "V1.2.3 发布说明:\n\n1. 第一项。\n3. 跳号了。\n"
        problems = ready.note_problems(text, "1.2.3")
        self.assertTrue(any("编号" in item or "3" in item for item in problems))

    def test_notes_over_limit_block(self):
        body = "1. " + ("字" * (ready.NOTES_MAX_CHARS + 5))
        text = "V1.2.3 发布说明:\n\n" + body + "\n"
        problems = ready.note_problems(text, "1.2.3")
        self.assertTrue(any("200" in item or "上限" in item for item in problems))

    def test_local_version_must_be_newer_than_online(self):
        newer = ready.version_problems("1.4.126", "1.4.125", "")
        self.assertEqual(newer, [])
        same = ready.version_problems("1.4.125", "1.4.125", "")
        older = ready.version_problems("1.4.124", "1.4.125", "")
        unread = ready.version_problems("1.4.126", None, "清单读不到")
        self.assertTrue(same and older and unread)
        self.assertIn("清单读不到", unread[0])

    def test_baseline_must_exist_and_be_ancestor(self):
        matched = ready.baseline_problems("abc", "abc", True, "1.4.125", "")
        self.assertEqual(matched, [])
        self.assertTrue(ready.baseline_problems("", "", None, "", "归档里没有"))
        unrelated = ready.baseline_problems("abc", "def", False, "1.4.125", "")
        self.assertTrue(unrelated)

    def test_second_version_line_and_old_checkfile_block(self):
        root = Path(self._tmpdir())
        checks = root / "release_checks.txt"
        checks.write_text(
            "version 1.2.3\n"
            "version 1.2.2\n"
            "checkfile Contents/Resources/docs/README.md::v1.2.2 Beta\n",
            encoding="utf-8")
        problems = ready.feature_problems(root, "1.2.3")
        old_token = "1.2.2"
        self.assertTrue(any("第二个 version" in item for item in problems))
        mentions_old = any(old_token in item and "checkfile" in item for item in problems)
        self.assertTrue(mentions_old)

    def test_stale_feature_without_version_blocks(self):
        root = Path(self._tmpdir())
        (root / "release_checks.txt").write_text(
            "version 1.2.3\ncheck sf_constants::APP_VERSION\n"
            "stale-feature 没有写版本\n",
            encoding="utf-8")
        problems = ready.feature_problems(root, "1.2.3")
        self.assertTrue(any("stale-feature" in item for item in problems))

    def test_workspace_dirt_detached_head_and_lock_block(self):
        clean = ready.workspace_problems(
            branch="feat/target-price", dirty_tracked=[], foreign_untracked=[],
            busy=[], screen_locked=False, app_running=False, head="abc")
        self.assertEqual(clean, [])
        dirty = ready.workspace_problems(
            branch=None, dirty_tracked=["sf_constants.py"], foreign_untracked=["notes.json"],
            busy=["run_tests.sh"], screen_locked=True, app_running=True, head="")
        self.assertGreaterEqual(len(dirty), 6)

    def test_other_worktree_with_unmerged_head_blocks(self):
        problems = ready.worktree_problems([
            {"path": "/tmp/other", "head": "fff", "dirty": False, "contained": False},
        ])
        self.assertTrue(problems)
        self.assertEqual(ready.worktree_problems([
            {"path": "/tmp/other", "head": "abc", "dirty": False, "contained": True},
        ]), [])

    def test_pending_items_do_not_block_exit(self):
        items = [
            ready.Item("notes", "pass", "说明可用"),
            ready.Item("package", "pending", "尚未打包"),
        ]
        report = ready.assemble(items, "abc123")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(report["counts"]["pending"], 1)
        blocked = ready.assemble(items + [ready.Item("online", "block", "版本没有更高")], "abc123")
        self.assertEqual(blocked["exit_code"], 1)

    def test_installed_app_matching_online_is_the_rollback_base(self):
        shipped = "1.4.125"
        nxt = "1.4.126"
        stale = "1.4.124"
        same = ready.old_app_decision(shipped, shipped, shipped, True)
        kept = ready.old_app_decision(shipped, nxt, shipped, True)
        self.assertEqual(same, "")
        self.assertEqual(kept, "")
        replaced = ready.old_app_decision(nxt, nxt, shipped, True)
        wrong = ready.old_app_decision(stale, nxt, shipped, True)
        self.assertIn("相同", replaced)
        self.assertIn(stale, wrong)
        missing = ready.old_app_decision("", nxt, shipped, True)
        unsigned = ready.old_app_decision(shipped, nxt, shipped, False)
        self.assertTrue(missing)
        self.assertTrue(unsigned)

    def test_local_only_readme_blocks(self):
        self.assertTrue(ready.local_only_readme_problems("本构建仅用于本机覆盖安装\n"))
        self.assertEqual(ready.local_only_readme_problems("正常说明\n"), [])

    def test_command_prints_report_and_does_not_write(self):
        root = Path(self._tmpdir())
        (root / "release_notes.txt").write_text(
            "V9.9.9 发布说明（Beta）：只读\n\n1. 这是一条测试说明。\n", encoding="utf-8")
        (root / "release_checks.txt").write_text(
            "version 9.9.9\ncheckfile Contents/Resources/docs/README.md::v9.9.9\n",
            encoding="utf-8")
        (root / "README.md").write_text("正常说明\n", encoding="utf-8")
        before = sorted(path.name for path in root.iterdir())
        result = subprocess.run(
            [sys.executable, str(ready.PATH), "--root", str(root), "--fixture"],
            cwd=root, capture_output=True, text=True, timeout=30, check=False)
        after = sorted(path.name for path in root.iterdir())
        self.assertEqual(before, after)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["head"], "")
        self.assertGreater(payload["counts"]["block"], 0)
        self.assertGreater(payload["counts"]["pending"], 0)
        self.assertTrue(all(item["status"] != "pass" or item["code"] != "online"
                            for item in payload["items"]))

    def test_remaining_decision_branches_run_in_process(self):
        self.assertEqual(ready.tree_version(Path(self._tmpdir())), "")
        root = Path(self._tmpdir())
        version = "9.9.9"
        (root / "sf_constants.py").write_text("APP_VERSION = '%s'\n" % version, encoding="utf-8")
        found = ready.tree_version(root)
        self.assertEqual(found, version)
        (root / "sf_constants.py").write_text("APP_VERSION = 1\n", encoding="utf-8")
        self.assertEqual(ready.tree_version(root), "")
        (root / "sf_constants.py").write_text("APP_VERSION = name\n", encoding="utf-8")
        self.assertEqual(ready.tree_version(root), "")
        (root / "sf_constants.py").write_text("def (\n", encoding="utf-8")
        self.assertEqual(ready.tree_version(root), "")
        (root / "sf_constants.py").write_text("def unused():\n    return 1\nOTHER = 1\n", encoding="utf-8")
        self.assertEqual(ready.tree_version(root), "")
        ready_root = Path(self._tmpdir())
        (ready_root / "release_notes.txt").write_text(
            "V9.9.9 发布说明（Beta）：齐\n\n1. 修复重新打开后设置没有保留的问题。\n",
            encoding="utf-8")
        (ready_root / "release_checks.txt").write_text(
            "version 9.9.9\ncheck sf_constants::APP_VERSION\n", encoding="utf-8")
        (ready_root / "README.md").write_text("正常说明\n", encoding="utf-8")
        covered = ready.evaluate(ready_root, {
            "version": "9.9.9", "head": "abc", "branch": ready.MAINLINE,
            "dirty_tracked": [], "foreign_untracked": [], "busy": [],
            "screen_locked": False, "app_running": False,
            "online_version": "9.9.8", "online_error": "",
            "baseline": "abc", "baseline_version": "9.9.8", "baseline_error": "",
            "baseline_ancestor": True, "worktrees": [], "scope": "自上一版提交起 1 个提交、1 个文件",
            "stage": "", "environment": {},
        })
        self.assertTrue(any(item["code"] == "notes" and item["status"] == "pass"
                            for item in covered["items"]))
        self.assertTrue(any(item["code"] == "scope" for item in covered["items"]))
        blank = ready.version_problems("", "1.0.0", "")
        invalid = ready.version_problems("1.0.1", "nope", "")
        offline = ready.version_problems("1.0.2", "1.0.1", "网络断了")
        self.assertTrue(blank)
        self.assertTrue(invalid)
        self.assertIn("网络断了", offline[0])
        no_base = ready.baseline_problems("abc", "", True, "1.0.0", "")
        no_head = ready.baseline_problems("", "abc", True, "1.0.0", "")
        no_version = ready.baseline_problems("abc", "def", True, "", "")
        self.assertTrue(no_base)
        self.assertTrue(no_head)
        self.assertTrue(no_version)
        wrong_branch = ready.workspace_problems(
            branch="side", dirty_tracked=[], foreign_untracked=[], busy=[],
            screen_locked=None, app_running=None, head="abc")
        self.assertTrue(any("side" in item for item in wrong_branch))
        self.assertTrue(any("屏幕" in item for item in wrong_branch))
        self.assertTrue(ready.worktree_problems(
            [{"path": "/tmp/other", "dirty": True, "contained": False}]))
        empty = Path(self._tmpdir())
        missing = ready.evaluate(empty, {
            "version": "", "head": "", "branch": None, "dirty_tracked": [],
            "foreign_untracked": [], "busy": [], "screen_locked": None,
            "app_running": None, "online_version": None, "online_error": "清单读不到",
            "baseline": "", "baseline_version": "", "baseline_error": "没有归档",
            "baseline_ancestor": None, "worktrees": [], "scope": "", "stage": "stable",
            "environment": {"python": ""},
        })
        self.assertEqual(missing["exit_code"], 1)
        self.assertIn("没有阻断", ready.render_text(
            ready.assemble([ready.Item("one", "pass", "好")], "abc")))
        self.assertIn("有阻断", ready.render_text(missing))
        self.assertEqual(ready.self_test(), 0)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = ready.main(["--fixture", "--root", str(empty)])
        self.assertEqual(code, 1)
        json.loads(stdout.getvalue())
        self.assertEqual(ready.main(["--self-test"]), 0)

    def test_unknown_argument_exits_two(self):
        result = subprocess.run(
            [sys.executable, str(ready.PATH), "--not-a-real-flag"],
            capture_output=True, text=True, timeout=20, check=False)
        self.assertEqual(result.returncode, 2)

    def _tmpdir(self) -> str:
        import tempfile
        directory = tempfile.TemporaryDirectory(prefix="sf-readiness-")
        self.addCleanup(directory.cleanup)
        return directory.name
