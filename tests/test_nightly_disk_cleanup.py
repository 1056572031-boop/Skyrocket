"""每晚清理脚本的决策：该留的留下，该移的能移走。"""

from __future__ import annotations

import io
import os
import plistlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import tools.nightly_disk_cleanup as nightly
from tests._base import SFCase


class Decisions(SFCase):
    def setUp(self):
        super().setUp()
        # 提交钩子会把 GIT_DIR 指到真仓库。临时仓库里的 git 必须看不见它。
        self._hidden_git_env = {
            key: os.environ.pop(key) for key in list(os.environ) if key.startswith("GIT_")
        }

    def tearDown(self):
        os.environ.update(self._hidden_git_env)
        super().tearDown()

    def test_version_key_rejects_words(self):
        self.assertIsNone(nightly.version_key(""))
        self.assertIsNone(nightly.version_key("1.4.beta"))
        parsed = nightly.version_key("1.4.125")
        self.assertEqual(parsed, (1, 4, 125))

    def test_app_version_reads_plist_and_skips_garbage(self):
        with self._tmpdir() as root:
            app = root / "Demo.app" / "Contents"
            app.mkdir(parents=True)
            bad = app / "bad.plist"
            bad.write_bytes(b"not a plist")
            good = app / "Info.plist"
            with good.open("wb") as handle:
                plistlib.dump({"CFBundleShortVersionString": "1.4.125"}, handle)
            self.assertEqual(nightly.app_version(root / "Demo.app"), (1, 4, 125))
            self.assertIsNone(nightly.app_version(root / "missing.app"))

    def test_du_skips_missing_symlink_and_unreadable(self):
        with self._tmpdir() as root:
            missing = root / "nope"
            self.assertEqual(nightly.du(missing), 0)
            link = root / "link"
            link.symlink_to(root)
            self.assertEqual(nightly.du(link), 0)
            folder = root / "dir"
            folder.mkdir()
            (folder / "a.txt").write_text("hi", encoding="utf-8")
            self.assertGreater(nightly.du(folder), 0)
            original = Path.stat

            def boom(self, *args, **kwargs):
                if self.name == "a.txt":
                    raise OSError("unreadable")
                return original(self, *args, **kwargs)

            with mock.patch.object(Path, "stat", boom):
                self.assertEqual(nightly.du(folder), 0)

    def test_small_file_is_not_treated_as_busy(self):
        with self._tmpdir() as root:
            path = root / "tiny"
            path.write_text("x", encoding="utf-8")
            self.assertFalse(nightly.busy(path))

    def test_collect_moves_only_safe_copies(self):
        with self._tmpdir() as root:
            build = root / "build"
            public = build / "public_assets" / "V1.60.0"
            public.mkdir(parents=True)
            payload = b"same-bytes"
            (public / "Skyrocket-1.60.0-source.zip").write_bytes(payload)
            (build / "Skyrocket-V1.60.0.dmg").write_bytes(payload)
            extra = build / "public_v1.60.0_extra"
            extra.mkdir()
            (extra / "Skyrocket-1.60.0-source.zip").write_bytes(payload)
            kept = build / "public_v1.60.0_kept"
            kept.mkdir()
            (kept / "note.txt").write_text("keep", encoding="utf-8")
            (build / "public_regress_old").mkdir()
            (build / "release-v9.9.9-attempt").mkdir()
            (build / "release-v1.60.0-r7").mkdir()
            (build / ".coverage-run-1").write_text("cov", encoding="utf-8")
            (build / "StockFloat").mkdir()
            (build / "_prev").mkdir()
            (build / "lanes").mkdir()
            (root / ".mypy_cache").mkdir()
            (root / "services" / "download-analytics" / "dist").mkdir(parents=True)
            cache = root / "tools" / "__pycache__"
            cache.mkdir(parents=True)
            (cache / "x.pyc").write_bytes(b"pyc")
            archive_cache = root / "资料归档（本地不提交）" / "__pycache__"
            archive_cache.mkdir(parents=True)
            (archive_cache / "keep.pyc").write_bytes(b"keep")
            logs = root / "outputs" / "release-candidates" / "v1"
            logs.mkdir(parents=True)
            (logs / "publish.log").write_text(
                "Audited public source: /tmp/build/public_v1.60.0_kept/source\n"
                "Audited public source: /tmp/build/public_v1.60.0_one/source\n"
                "anchor build/release-v1.60.0-r7/anchor.json\n",
                encoding="utf-8",
            )
            readback = build / "readback-same"
            readback.mkdir()
            (readback / "Skyrocket-V1.60.0.dmg").write_bytes(payload)
            one = build / "public_v1.60.0_one" / "source"
            one.mkdir(parents=True)
            (one / "app.py").write_text("print(1)\n", encoding="utf-8")
            self._git_one_commit(one)
            tmp = root / "tmp"
            tmp.mkdir()
            (tmp / "sf_ng_abc").mkdir()
            (tmp / "sf_bottom_gap_px_1.log").write_text("1", encoding="utf-8")
            (tmp / "sf_fs_probe_empty").mkdir()
            (tmp / "sf-i18n-notify-empty").mkdir()
            (tmp / "skyrocket-release-session.1.log").write_bytes(b"")
            (tmp / "skyrocket-installed-pyz.pyz").write_bytes(b"pyz")
            (tmp / "sf-sandbox").mkdir()
            (tmp / "sf-sandbox" / "config.json").write_text("{}", encoding="utf-8")
            (tmp / "sf-150-retest.log").write_text("keep", encoding="utf-8")
            (tmp / "sf-click.rc").write_text("0", encoding="utf-8")
            (tmp / "secret-dir").mkdir()
            secret = tmp / "skyrocket-hk-quote-audit-20261225"
            secret.mkdir()
            (secret / "secret-candidates.json").write_text("[]", encoding="utf-8")
            (secret / "review-report.json").write_text("{}", encoding="utf-8")
            old = tmp / "_rollback_Old.app" / "Contents"
            old.mkdir(parents=True)
            with (old / "Info.plist").open("wb") as handle:
                plistlib.dump({"CFBundleShortVersionString": "1.4.100"}, handle)
            new = build / "_rollback_New.app" / "Contents"
            new.mkdir(parents=True)
            with (new / "Info.plist").open("wb") as handle:
                plistlib.dump({"CFBundleShortVersionString": "1.9.0"}, handle)
            newer = build / "_rollback_Newer.app" / "Contents"
            newer.mkdir(parents=True)
            with (newer / "Info.plist").open("wb") as handle:
                plistlib.dump({"CFBundleShortVersionString": "2.0.0"}, handle)
            (root / ".DS_Store").write_bytes(b"ds")

            trash = root / "trash-home"
            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(nightly, "BUILD", build), \
                 mock.patch.object(nightly, "TMP", tmp), \
                 mock.patch.object(nightly, "busy", return_value=False), \
                 mock.patch.object(Path, "home", return_value=trash):
                cleaner = nightly.Cleaner(True)
                nightly.collect(cleaner, releasing=True)
                nightly.collect(cleaner, releasing=False)
                buffer = io.StringIO()
                with mock.patch("sys.stdout", buffer):
                    self.assertEqual(cleaner.finish(), 0)
            self.assertFalse((tmp / "sf_ng_abc").exists())
            self.assertFalse((tmp / "_rollback_Old.app").exists())
            self.assertTrue((secret / "review-report.json").exists())
            self.assertFalse((secret / "secret-candidates.json").exists())
            self.assertTrue((build / "public_v1.60.0_kept").exists())
            self.assertTrue((build / "release-v1.60.0-r7").exists())
            self.assertFalse((build / "release-v9.9.9-attempt").exists())
            self.assertFalse((one / ".git").exists())
            self.assertTrue((one / "app.py").exists())
            self.assertTrue((root / "资料归档（本地不提交）" / "__pycache__" / "keep.pyc").exists())
            self.assertIn("MOVE", buffer.getvalue())

    def test_release_block_and_refs_are_reported(self):
        with self._tmpdir() as root:
            (root / ".build_release_targetprice.lock").mkdir()
            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(nightly, "worktree_entries", return_value=[]), \
                 mock.patch.object(nightly.subprocess, "run", return_value=subprocess.CompletedProcess(
                     [], 0, stdout="build_release.sh\n", stderr="")):
                self.assertIn("build_release", nightly.release_block_reason() or "")
            other = root / "other-tree"
            other.mkdir()
            (other / "build").mkdir()
            (other / "build" / "Skyrocket-V9.dmg").write_bytes(b"dmg")
            plain = root / "plain-tree"
            plain.mkdir()
            entries = [(root, "abc", "refs/heads/feat/target-price"),
                       (plain, "def", ""),
                       (other, "ghi", "refs/heads/release/old")]
            commands = {
                "status": subprocess.CompletedProcess([], 0, stdout="", stderr=""),
                "merged": subprocess.CompletedProcess([], 0, stdout="* feat/target-price\n  old-merged\n", stderr=""),
                "current": subprocess.CompletedProcess([], 0, stdout="feat/target-price\n", stderr=""),
                "no-merged": subprocess.CompletedProcess([], 0, stdout="  still-open\n", stderr=""),
            }

            def fake_run(cmd, **kwargs):
                text = " ".join(cmd)
                if "status" in cmd:
                    return commands["status"]
                if "--merged" in cmd:
                    return commands["merged"]
                if "--show-current" in cmd:
                    return commands["current"]
                if "--no-merged" in cmd:
                    return commands["no-merged"]
                if "merge-base" in cmd and "still-open" not in text:
                    return subprocess.CompletedProcess(cmd, 0, stdout="base\n", stderr="")
                if "diff" in cmd and "--name-only" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, stdout="sf_quote.py\n", stderr="")
                if "diff" in cmd:
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
                if cmd[:3] == ["git", "-C", str(root)] and "worktree" in cmd and "remove" in cmd:
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
                if "branch" in cmd and "-d" in cmd:
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(nightly, "BUILD", root / "build"), \
                 mock.patch.object(nightly, "worktree_entries", return_value=entries), \
                 mock.patch.object(nightly, "ancestor_of_main", return_value=True), \
                 mock.patch.object(nightly.subprocess, "run", side_effect=fake_run):
                buffer = io.StringIO()
                with mock.patch("sys.stdout", buffer):
                    nightly.prune_refs(True, releasing=False)
                    nightly.prune_refs(False, releasing=True)
            text = buffer.getvalue()
            self.assertIn("卸不掉", text)
            self.assertIn("删不掉", text)
            self.assertIn("还有主线上没有的修改", text)
            self.assertIn("今晚不卸工作树", text)

    def test_duplicate_public_git_keeps_the_later_path(self):
        with self._tmpdir() as root:
            build = root / "build"
            first = build / "public_va" / "source"
            second = build / "public_vb" / "source"
            first.mkdir(parents=True)
            (first / "app.py").write_text("print(1)\n", encoding="utf-8")
            self._git_one_commit(first)
            (first / "more.txt").write_text("more\n", encoding="utf-8")
            subprocess.run(["git", "add", "more.txt"], cwd=first, check=True, capture_output=True)
            subprocess.run(
                ["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                 "commit", "-m", "two"],
                cwd=first, check=True, capture_output=True,
            )
            shutil_copy = __import__("shutil").copytree
            shutil_copy(first, second)
            logs = root / "outputs" / "release-candidates" / "v1"
            logs.mkdir(parents=True)
            (logs / "publish.log").write_text(
                "Audited public source: /tmp/build/public_va/source\n"
                "Audited public source: /tmp/build/public_vb/source\n",
                encoding="utf-8",
            )
            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(nightly, "BUILD", build), \
                 mock.patch.object(nightly, "TMP", root / "tmp"), \
                 mock.patch.object(nightly, "busy", return_value=False), \
                 mock.patch.object(Path, "home", return_value=root / "trash"):
                (root / "tmp").mkdir()
                cleaner = nightly.Cleaner(True)
                nightly.collect(cleaner, releasing=False)
                nightly.collect(cleaner, releasing=False)
                cleaner.finish()
            self.assertFalse((first / ".git").exists())
            self.assertTrue((second / ".git").exists())
            self.assertTrue((first / "app.py").exists())
            self.assertTrue((second / "app.py").exists())

    def test_unreadable_logs_hashes_and_busy_files_are_skipped(self):
        with self._tmpdir() as root:
            folder = root / "held"
            folder.mkdir()
            (folder / "blob").write_text("x", encoding="utf-8")
            held = subprocess.CompletedProcess([], 0, stdout="COMMAND\npython 9\n", stderr="")
            idle = subprocess.CompletedProcess([], 0, stdout="COMMAND\n", stderr="")
            with mock.patch.object(nightly, "du", return_value=10 * 1024 * 1024 + 1), \
                 mock.patch.object(nightly.subprocess, "run", side_effect=[held, idle]):
                self.assertTrue(nightly.busy(folder))
                self.assertFalse(nightly.busy(root / "blob-file"))
            (root / "blob-file").write_text("x", encoding="utf-8")
            logs = root / "outputs" / "release-candidates"
            logs.mkdir(parents=True)
            (logs / "huge.log").write_bytes(b"public_vhuge " + b"x" * 8_000_000)
            (logs / "bad.log").write_text("public_vsecret", encoding="utf-8")
            (logs / "ok.log").write_text("named public_vkeep tail", encoding="utf-8")
            real_read = Path.read_text

            def unreadable(self, *args, **kwargs):
                if self.name == "bad.log":
                    raise OSError("unreadable")
                return real_read(self, *args, **kwargs)

            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(Path, "read_text", unreadable):
                names = nightly.named_in_release_logs()
            self.assertIn("public_vkeep", names)
            self.assertNotIn("public_vsecret", names)
            empty = root / "empty-root"
            empty.mkdir()
            with mock.patch.object(nightly, "ROOT", empty):
                self.assertEqual(nightly.named_in_release_logs(), set())
            assets = root / "build" / "public_assets"
            assets.mkdir(parents=True)
            blocked = assets / "blocked.bin"
            blocked.write_bytes(b"secret")
            blocked.chmod(0)
            (assets / "open.bin").write_bytes(b"public")
            try:
                with mock.patch.object(nightly, "BUILD", root / "build"):
                    hashes = nightly.canonical_hashes()
            finally:
                blocked.chmod(0o644)
            self.assertEqual(len(hashes), 1)

    def test_plan_only_and_trash_conflicts_stop(self):
        with self._tmpdir() as root:
            home = root / "home"
            outside = root.parent / "sf_nightly_outside.txt"
            outside.write_text("out", encoding="utf-8")
            try:
                with mock.patch.object(nightly, "ROOT", root), \
                     mock.patch.object(Path, "home", return_value=home):
                    plan = nightly.Cleaner(False)
                    plan.add(root / "missing.txt")
                    link = root / "link"
                    link.symlink_to(root)
                    plan.add(link)
                    used = root / "used.txt"
                    used.write_text("used", encoding="utf-8")
                    with mock.patch.object(nightly, "busy", return_value=True):
                        plan.add(used)
                    plan.add(outside)
                    buffer = io.StringIO()
                    with mock.patch("sys.stdout", buffer):
                        self.assertEqual(plan.finish(), 0)
                    self.assertIn("PLAN", buffer.getvalue())
                    self.assertIn("正在使用", buffer.getvalue())
                    self.assertTrue(outside.exists())
                    mover = nightly.Cleaner(True)
                    mover.add(outside)
                    buffer = io.StringIO()
                    with mock.patch("sys.stdout", buffer):
                        mover.finish()
                    self.assertFalse(outside.exists())
                    self.assertIn("outside", buffer.getvalue())
                    clash = root / "clash.txt"
                    clash.write_text("clash", encoding="utf-8")
                    blocked = nightly.Cleaner(True)
                    blocked.add(clash)
                    dest = blocked.trash / "repo" / "clash.txt"
                    dest.parent.mkdir(parents=True)
                    dest.write_text("already", encoding="utf-8")
                    with self.assertRaises(SystemExit):
                        blocked.finish()
                    odd = root / "odd.txt"
                    odd.write_text("abc", encoding="utf-8")
                    mismatched = nightly.Cleaner(True)
                    mismatched.add(odd)
                    real_du = nightly.du

                    def wrong_size(path: Path) -> int:
                        if ".Trash" in str(path):
                            return 999
                        return real_du(path)

                    with mock.patch.object(nightly, "du", side_effect=wrong_size):
                        with self.assertRaises(SystemExit):
                            mismatched.finish()
            finally:
                if outside.exists():
                    outside.unlink()

    def test_archive_tree_bad_git_and_protected_stores_stay(self):
        with self._tmpdir() as base:
            root = base / "资料归档（本地不提交）" / "proj"
            build = root / "build"
            bad = build / "public_vbad" / "source"
            bad.mkdir(parents=True)
            (bad / ".git").mkdir()
            (bad / "app.py").write_text("print(1)\n", encoding="utf-8")
            (build / "readback-file").write_text("not-a-dir", encoding="utf-8")
            tmp = root / "tmp"
            tmp.mkdir()
            previous = tmp / "sf_prev_targetprice_old"
            previous.write_text("old", encoding="utf-8")
            (root / ".git").mkdir()
            (root / ".git" / ".DS_Store").write_bytes(b"ds")
            (root / ".venv").mkdir()
            (root / ".venv" / ".DS_Store").write_bytes(b"ds")
            self.assertIsNone(nightly.git_head(bad))
            self.assertEqual(nightly.git_count(bad), 0)
            file_git = root / "filegit"
            file_git.mkdir()
            (file_git / ".git").write_text("gitdir: none\n", encoding="utf-8")
            self.assertIsNone(nightly.git_head(file_git))
            app = root / "Broken.app" / "Contents"
            app.mkdir(parents=True)
            plist = app / "Info.plist"
            plist.write_bytes(b"not")
            plist.chmod(0)
            try:
                self.assertIsNone(nightly.app_version(root / "Broken.app"))
            finally:
                plist.chmod(0o644)
            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(nightly, "BUILD", build), \
                 mock.patch.object(nightly, "TMP", tmp), \
                 mock.patch.object(nightly, "busy", return_value=False), \
                 mock.patch.object(Path, "home", return_value=base / "trash"):
                cleaner = nightly.Cleaner(True)
                nightly.collect(cleaner, releasing=False)
                cleaner.finish()
            self.assertFalse(previous.exists())
            self.assertTrue((root / ".git" / ".DS_Store").exists())
            self.assertTrue((root / ".venv" / ".DS_Store").exists())
            self.assertTrue((build / "readback-file").exists())

    def test_worktree_parser_ancestor_and_same_content_branch(self):
        sample = "\n".join([
            "worktree /tmp/one",
            "HEAD aaa",
            "branch refs/heads/main",
            "worktree /tmp/two",
            "HEAD bbb",
            "",
        ])
        with mock.patch.object(
            nightly.subprocess, "run",
            return_value=subprocess.CompletedProcess([], 0, stdout=sample, stderr=""),
        ):
            entries = nightly.worktree_entries()
        self.assertEqual(entries, [
            (Path("/tmp/one"), "aaa", "refs/heads/main"),
            (Path("/tmp/two"), "bbb", ""),
        ])
        with mock.patch.object(
            nightly.subprocess, "run",
            side_effect=[
                subprocess.CompletedProcess([], 0),
                subprocess.CompletedProcess([], 1),
            ],
        ):
            self.assertTrue(nightly.ancestor_of_main("aaa"))
            self.assertFalse(nightly.ancestor_of_main("bbb"))

        def fake_run(cmd, **kwargs):
            if "merge-base" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="base\n", stderr="")
            if "--name-only" in cmd and "broken" in cmd:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
            if "--name-only" in cmd and "empty" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="\n", stderr="")
            if "--name-only" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="sf.py\n", stderr="")
            if "diff" in cmd:
                code = 0 if "same" in cmd else 1
                return subprocess.CompletedProcess(cmd, code, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with mock.patch.object(nightly.subprocess, "run", side_effect=fake_run):
            self.assertFalse(nightly.changes_already_on_main("broken"))
            self.assertTrue(nightly.changes_already_on_main("empty"))
            self.assertTrue(nightly.changes_already_on_main("same"))
            self.assertFalse(nightly.changes_already_on_main("different"))

    def test_prune_keeps_dirty_trees_and_reports_failed_branch_delete(self):
        with self._tmpdir() as root:
            other = root / "other"
            other.mkdir()

            def fake_run(cmd, **kwargs):
                if "status" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, stdout=" M dirty\n", stderr="")
                if "--no-merged" in cmd:
                    return subprocess.CompletedProcess(
                        cmd, 0, stdout="  feat/target-price\n  copied\n", stderr="",
                    )
                if "--merged" in cmd:
                    return subprocess.CompletedProcess(
                        cmd, 0, stdout="* feat/target-price\n  old-merged\n", stderr="",
                    )
                if "--show-current" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, stdout="feat/target-price\n", stderr="")
                if "-D" in cmd:
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            entries = [
                (root, "abc", "refs/heads/feat/target-price"),
                (other, "def", "refs/heads/old-merged"),
            ]
            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(nightly, "BUILD", root / "build"), \
                 mock.patch.object(nightly, "worktree_entries", return_value=entries), \
                 mock.patch.object(nightly, "ancestor_of_main", return_value=False), \
                 mock.patch.object(nightly, "changes_already_on_main", return_value=True), \
                 mock.patch.object(nightly.subprocess, "run", side_effect=fake_run):
                buffer = io.StringIO()
                with mock.patch("sys.stdout", buffer):
                    nightly.prune_refs(True, releasing=False)
            text = buffer.getvalue()
            self.assertIn("提交还不在主线里", text)
            self.assertIn("未提交内容", text)
            self.assertIn("还挂着工作树", text)
            self.assertIn("内容已在主线的分支", text)
            self.assertIn("删不掉", text)

    def test_release_block_ignores_itself_and_main_prints_the_reason(self):
        with self._tmpdir() as root:
            with mock.patch.object(nightly, "ROOT", root), \
                 mock.patch.object(
                     nightly, "worktree_entries",
                     side_effect=subprocess.CalledProcessError(1, ["git"]),
                 ), \
                 mock.patch.object(
                     nightly.subprocess, "run",
                     return_value=subprocess.CompletedProcess(
                         [], 0, stdout="python nightly_disk_cleanup.py\nunrelated\n", stderr="",
                     ),
                 ):
                self.assertIsNone(nightly.release_block_reason())
        with mock.patch.object(sys, "argv", ["nightly_disk_cleanup.py"]), \
             mock.patch.object(nightly, "release_block_reason", return_value="正在打包"), \
             mock.patch.object(nightly, "collect") as collect, \
             mock.patch.object(nightly, "prune_refs") as prune, \
             mock.patch.object(nightly.Cleaner, "finish", return_value=0):
            buffer = io.StringIO()
            with mock.patch("sys.stdout", buffer):
                self.assertEqual(nightly.main(), 0)
        self.assertIn("跳过打包目录", buffer.getvalue())
        self.assertTrue(collect.call_args.kwargs["releasing"])
        self.assertTrue(prune.call_args.kwargs["releasing"])

    def _git_one_commit(self, source: Path) -> None:
        subprocess.run(["git", "init"], cwd=source, check=True, capture_output=True)
        subprocess.run(["git", "add", "app.py"], cwd=source, check=True, capture_output=True)
        subprocess.run(
            ["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
             "commit", "-m", "one"],
            cwd=source, check=True, capture_output=True,
        )

    def _tmpdir(self):
        import contextlib
        import tempfile

        @contextlib.contextmanager
        def _opened():
            outer = tempfile.TemporaryDirectory(prefix="sf_nightly_")
            try:
                yield Path(outer.name)
            finally:
                outer.cleanup()

        return _opened()


if __name__ == "__main__":
    unittest.main()
