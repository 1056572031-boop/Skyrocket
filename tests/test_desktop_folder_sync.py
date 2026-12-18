# -*- coding: utf-8 -*-
"""`tools/desktop_folder_sync.py` 的行为判据（桌面分发目录跟着发版走）。

为什么在主进程直调：链上自检测试是起子进程跑 `--self-test` 的，子进程不计入 `.coverage`
（AGENTS §6 第 10 条），新工具会把链上档拖低。这里直调同一批函数，既是判据也把账记回主进程。

守的四件事：
  1. 版本绑定件、冻结件、同步文档三类各判各的，任何一类种错都必须红。
  2. 发布件本身不对时，拒绝给文档盖章（盖章会把错误写成对账）。
  3. 只改文档的对账段，正文一个字不动；空跑不覆盖改前的备份。
  4. 自检与 --check 只读：不碰真实的桌面分发目录。
"""
import contextlib
import io
import json
import runpy
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import desktop_folder_sync as DFS  # noqa: E402

try:
    from _base import SFCase                     # noqa: E402
except ImportError:                              # 以包形式被 discover 导入时
    from tests._base import SFCase               # noqa: E402


def run_main(argv):
    """调 main 并吞掉输出；参数错误的 SystemExit 折算成退出码。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = DFS.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class FixtureCase(SFCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="sf_dfs_test_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.folder, self.repo = DFS.make_fixture(self.tmp)
        self.base = ["--dir", str(self.folder), "--repo", str(self.repo), "--version", DFS.VER]

    def refresh(self, *extra):
        return run_main(self.base + ["--refresh", "--backup-dir", str(self.tmp / "bak")] + list(extra))


class CommandLineShape(SFCase):
    """链上工具的参数形状规矩：未知参数与缺少动作一律退 2，绝不落到默认动作。"""

    def test_unknown_argument_and_missing_action_exit_two(self):
        for argv in (["--bogus"], [], ["--adopt", "x.md"], ["--check", "--refresh"], ["--stage", "--check"]):
            with self.subTest(argv=argv):
                self.assertEqual(run_main(argv)[0], 2)

    def test_adopt_without_refresh_is_refused(self):
        self.assertEqual(run_main(["--check", "--adopt", "x.md"])[0], 2)

    def test_self_test_passes_and_never_touches_the_real_desktop(self):
        real = Path(DFS.DESKTOP_OUTPUT_DIR)
        before = sorted(p.name for p in real.iterdir()) if real.is_dir() else None
        code, out, _ = run_main(["--self-test"])
        after = sorted(p.name for p in real.iterdir()) if real.is_dir() else None
        self.assertEqual(code, 0, out)
        self.assertEqual(before, after, "自检不许改动真实的桌面分发目录")


class CheckAndRefreshFlow(FixtureCase):
    def test_unregistered_document_is_a_note_not_a_failure(self):
        code, out, _ = run_main(self.base + ["--check"])
        self.assertEqual(code, 0, out)
        self.assertIn("notes.md", out)

    def test_adopt_then_check_is_green_and_leaves_body_untouched(self):
        self.assertEqual(self.refresh("--adopt", "notes.md")[0], 0)
        self.assertEqual(run_main(self.base + ["--check"])[0], 0)
        text = (self.folder / "notes.md").read_text(encoding="utf-8")
        for line in DFS.DOC_BODY.splitlines():
            if line.strip():
                self.assertIn(line, text)
        self.assertIn(DFS.BEGIN, text)

    def test_refresh_without_adopt_does_not_touch_an_unregistered_document(self):
        before = (self.folder / "notes.md").read_bytes()
        self.assertEqual(self.refresh()[0], 0)
        self.assertEqual((self.folder / "notes.md").read_bytes(), before)

    def test_refresh_refuses_when_the_release_zip_is_wrong(self):
        self.assertEqual(self.refresh("--adopt", "notes.md")[0], 0)
        (self.folder / ("Skyrocket-%s-macos.zip" % DFS.VER)).write_bytes(b"tampered")
        DFS.edit_doc(self.folder, "对账版本：" + DFS.VER, "对账版本：0.0.1")
        stale = (self.folder / "notes.md").read_bytes()
        self.assertEqual(self.refresh()[0], 1)
        self.assertEqual((self.folder / "notes.md").read_bytes(), stale)

    def test_stale_reference_exits_three_and_is_listed_not_rewritten(self):
        self.assertEqual(self.refresh("--adopt", "notes.md")[0], 0)
        DFS.append_doc(self.folder, "\n见 `tools/gone.py`\n")
        code, out, _ = self.refresh()
        self.assertEqual(code, 3, out)
        self.assertIn("tools/gone.py", out)
        self.assertTrue((self.folder / "notes.md").read_text(encoding="utf-8").rstrip().endswith("`tools/gone.py`"))

    def test_frozen_manifest_must_not_be_refreshed(self):
        name = next(iter(DFS.FROZEN))
        (self.folder / name).write_text('{"version": "%s"}' % DFS.VER, encoding="utf-8")
        code, out, _ = run_main(self.base + ["--check"])
        self.assertEqual(code, 1, out)
        self.assertIn(name, out)

    def test_old_release_leftovers_are_flagged(self):
        (self.folder / "Skyrocket-V0.0.1.dmg").write_bytes(b"old")
        code, out, _ = run_main(self.base + ["--check"])
        self.assertEqual(code, 1, out)
        self.assertIn("Skyrocket-V0.0.1.dmg", out)

    def test_missing_directory_is_a_failure(self):
        code, _, err = run_main(["--dir", str(self.tmp / "nope"), "--repo", str(self.repo), "--check"])
        self.assertEqual(code, 1)
        code, _, err = run_main(["--dir", str(self.tmp / "nope"), "--repo", str(self.repo), "--refresh",
                                 "--backup-dir", str(self.tmp / "bak")])
        self.assertEqual(code, 1)
        self.assertIn("不存在", err)


class ReleaseChainWiring(SFCase):
    """守的是不可逆 shell 调用的顺序，没有可调用的行为可断言（整条跑就是真发版）。"""

    def setUp(self):
        super().setUp()
        self.source = (ROOT / "build_release.sh").read_text(encoding="utf-8")
        self.call = '"$VENV_PY" tools/desktop_folder_sync.py --refresh'

    def test_sync_runs_after_publish_and_push_inside_the_publishing_branch(self):
        at = self.source.index(self.call)
        self.assertEqual(self.source.count(self.call), 1)
        self.assertGreater(at, self.source.index("tools/publish_update_release.py --assets"))
        self.assertGreater(at, self.source.index('git -C "$PROJ" push -q origin'))
        self.assertLess(at, self.source.index("== 本机模式：不生成/发布 OTA"))

    def test_failure_is_reported_in_the_final_verdict_not_swallowed(self):
        self.assertIn('DESKTOP_NOTE=""', self.source)
        self.assertIn('if [ -n "${DESKTOP_NOTE:-}" ]; then', self.source)
        self.assertLess(self.source.index(self.call), self.source.index('if [ -n "${DESKTOP_NOTE:-}" ]; then'))

    def test_update_assets_are_staged_after_publish_and_verified_by_reconcile(self):
        stage = '"$VENV_PY" tools/desktop_folder_sync.py --stage --version "$VERSION"'
        self.assertEqual(self.source.count(stage), 1)
        at = self.source.index(stage)
        self.assertGreater(at, self.source.index("tools/publish_update_release.py --assets"))
        self.assertLess(at, self.source.index(self.call))
        prepare_exit = self.source.index("exit 0", self.source.index("== 仅制作候选产物"))
        self.assertGreater(at, prepare_exit)
        self.assertIn("DESKTOP_STAGE_RC", self.source[at:self.source.index(self.call)])


class StageUpdateAssets(SFCase):
    """6.3 步：把本轮更新 ZIP 与清单复制到桌面，并回收旧版 ZIP。"""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="sf_dfs_stage_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.folder = self.tmp / "Desktop" / "Skyrocket"
        self.folder.mkdir(parents=True)
        self.repo = self.tmp / "repo"
        self.assets = self.repo / "build" / "update_assets" / ("V" + DFS.VER)
        self.assets.mkdir(parents=True)
        self.zip_bytes = b"new zip bytes"
        self.zip_name = "Skyrocket-%s-macos.zip" % DFS.VER
        self.zip = self.assets / self.zip_name
        self.zip.write_bytes(self.zip_bytes)
        self.manifest_text = json.dumps({
            "version": DFS.VER, "bundle_id": DFS.BUNDLE_ID,
            "published_at": "2026-01-01T00:00:00Z",
            "archive": {"url": "https://example.invalid/" + self.zip_name,
                        "size": len(self.zip_bytes), "sha256": DFS.sha256_of(self.zip)},
        }) + "\n"
        (self.assets / DFS.CURRENT_JSON).write_text(self.manifest_text, encoding="utf-8")
        self.backup = self.tmp / "backup"

    def stage(self, *extra):
        return run_main(["--stage", "--dir", str(self.folder), "--repo", str(self.repo),
                         "--version", DFS.VER, "--backup-dir", str(self.backup), *extra])

    def test_stage_copies_current_assets_and_retires_old_zip_files_only(self):
        old = self.folder / "Skyrocket-0.0.1-macos.zip"
        legacy = self.folder / "StockFloatTargetPrice-0.0.1-macos.zip"
        frozen = self.folder / "StockFloatTargetPrice-update.json"
        dmg = self.folder / "Skyrocket-V0.0.1.dmg"
        old.write_bytes(b"old")
        legacy.write_bytes(b"legacy")
        frozen.write_text('{"version": "1.4.54"}\n', encoding="utf-8")
        dmg.write_bytes(b"dmg")
        code, out, err = self.stage()
        self.assertEqual(code, 0, err)
        self.assertEqual((self.folder / self.zip_name).read_bytes(), self.zip_bytes)
        self.assertEqual((self.folder / DFS.CURRENT_JSON).read_text(encoding="utf-8"), self.manifest_text)
        self.assertFalse(old.exists())
        self.assertFalse(legacy.exists())
        self.assertTrue((self.backup / old.name).is_file())
        self.assertTrue((self.backup / legacy.name).is_file())
        self.assertEqual(frozen.read_text(encoding="utf-8"), '{"version": "1.4.54"}\n')
        self.assertEqual(dmg.read_bytes(), b"dmg")
        self.assertIn("桌面更新 ZIP", out)

    def test_stage_refuses_unreadable_or_wrong_version_manifest(self):
        (self.assets / DFS.CURRENT_JSON).write_text("{", encoding="utf-8")
        code, _out, err = self.stage()
        self.assertEqual(code, 1)
        self.assertIn("读不出来", err)
        (self.assets / DFS.CURRENT_JSON).write_text(json.dumps({"version": "0.0.1"}), encoding="utf-8")
        code, _out, err = self.stage()
        self.assertEqual(code, 1)
        self.assertIn("版本不是", err)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_stage_copy_failure_and_hash_mismatch_are_reported(self):
        with mock.patch.object(DFS.os, "replace", side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                self.stage()
        self.assertEqual([p.name for p in self.folder.iterdir()], [])
        def corrupt(source, destination):
            Path(destination).write_bytes(Path(source).read_bytes() + b"tampered")
        with mock.patch.object(DFS.shutil, "copyfile", side_effect=corrupt):
            code, _out, err = self.stage()
        self.assertEqual(code, 1)
        self.assertIn("字节不一致", err)

    def test_stage_retire_collision_and_retire_failure_are_handled(self):
        path = self.tmp / "existing.zip"
        path.write_bytes(b"x")
        self.assertNotEqual(DFS._unique_destination(path), path)  # discipline-ok(R5): 直接验证回收重名处理
        with mock.patch.object(Path, "exists", return_value=True):
            with self.assertRaises(OSError):
                DFS._unique_destination(path)  # discipline-ok(R5): 直接验证回收名耗尽
        old = self.folder / "Skyrocket-0.0.1-macos.zip"
        old.write_bytes(b"old")
        with mock.patch.object(DFS, "_retire_file", side_effect=OSError("denied")):
            code, _out, err = self.stage()
        self.assertEqual(code, 0)
        self.assertIn("旧 ZIP 回收失败", err)
        self.assertTrue(old.exists())

    def test_stage_refuses_missing_or_mismatched_assets_without_touching_desktop(self):
        old = self.folder / "Skyrocket-0.0.1-macos.zip"
        old.write_bytes(b"old")
        bad = json.loads(self.manifest_text)
        bad["archive"]["sha256"] = "0" * 64
        (self.assets / DFS.CURRENT_JSON).write_text(json.dumps(bad), encoding="utf-8")
        code, _out, err = self.stage()
        self.assertEqual(code, 1)
        self.assertIn("哈希", err)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), [old.name])
        (self.assets / self.zip_name).unlink()
        code, _out, err = self.stage()
        self.assertEqual(code, 1)
        self.assertIn("缺少或为空", err)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), [old.name])



class ManifestAndFrozenFailures(FixtureCase):
    """清单或冻结件读不出来时，必须是一条说得清的失败，而不是异常或默默放行。"""

    def problems(self):
        return "\n".join(DFS.audit(self.folder, DFS.VER, self.repo).problems)

    def test_missing_manifest_is_reported_and_stops_the_zip_comparison(self):
        (self.folder / DFS.CURRENT_JSON).unlink()
        report = DFS.audit(self.folder, DFS.VER, self.repo)
        self.assertEqual(report.code(), 1)
        text = "\n".join(report.problems)
        self.assertIn("缺少 " + DFS.CURRENT_JSON, text)
        self.assertIn("无法核对 ZIP", text)

    def test_manifest_that_is_not_json_is_named_as_unreadable(self):
        (self.folder / DFS.CURRENT_JSON).write_text("{not json", encoding="utf-8")
        text = self.problems()
        self.assertIn("读不出来", text)
        self.assertIn("无法核对 ZIP", text)

    def test_manifest_that_is_not_an_object_is_a_failure(self):
        (self.folder / DFS.CURRENT_JSON).write_text("[]", encoding="utf-8")
        self.assertIn("无法核对 ZIP", self.problems())

    def test_unreadable_frozen_manifest_is_a_failure(self):
        name = next(iter(DFS.FROZEN))
        for label, content in (("not json", "{not json"), ("not an object", "[]")):
            with self.subTest(label=label):
                (self.folder / name).write_text(content, encoding="utf-8")
                self.assertIn(name + " 读不出来", self.problems())

    def test_frozen_pin_equal_to_the_current_release_asks_for_review(self):
        pinned = next(iter(DFS.FROZEN.values()))
        report = DFS.Report()
        DFS.check_frozen(self.folder, pinned, report)
        self.assertTrue(any("登记表需要复核" in p for p in report.problems), report.problems)


class DocSyncRefusal(FixtureCase):
    def test_sync_doc_refuses_unregistered_and_broken_documents_untouched(self):
        doc = self.folder / "notes.md"
        original = doc.read_bytes()
        backup = self.tmp / "bak"
        self.assertEqual(DFS.sync_doc(doc, lambda body: "x", backup, False), "refused")
        self.assertEqual(doc.read_bytes(), original)
        broken = original + (DFS.BEGIN + "\n").encode("utf-8")
        doc.write_bytes(broken)
        self.assertEqual(DFS.sync_doc(doc, lambda body: "x", backup, True), "refused")
        self.assertEqual(doc.read_bytes(), broken)
        self.assertFalse(backup.exists(), "拒绝时不该留下备份目录")


class SelfTestMachinery(FixtureCase):
    """自检本身也要能失败：它红的时候必须说清楚红在哪、并返回非零。"""

    def test_tally_records_only_the_failed_expectations(self):
        tally = DFS.Tally()
        tally.expect("good", True)
        tally.expect("bad", False)
        self.assertEqual((tally.total, tally.failed), (2, ["bad"]))

    def test_self_test_turns_red_and_names_the_planted_failure(self):
        def planted(tally):
            tally.expect("planted failure", False)

        err = io.StringIO()
        with mock.patch.object(DFS, "selftest_edges", planted), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = DFS.self_test()
        self.assertEqual(code, 1)
        self.assertIn("planted failure", err.getvalue())
        self.assertIn("自检失败", err.getvalue())

    def test_fixture_helpers_fail_loudly_when_their_premise_is_wrong(self):
        with self.assertRaises(RuntimeError):
            DFS.edit_doc(self.folder, "这段文字不在夹具里", "x")
        with tempfile.TemporaryDirectory(prefix="sf_dfs_test_") as raw, \
                mock.patch.object(DFS, "refresh", return_value=1):
            with self.assertRaises(RuntimeError):
                DFS.adopted_fixture(Path(raw))

    def test_running_the_script_directly_exits_with_the_self_test_result(self):
        with mock.patch.object(sys, "argv", ["desktop_folder_sync.py", "--self-test"]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                runpy.run_path(str(ROOT / "tools" / "desktop_folder_sync.py"), run_name="__main__")
        self.assertEqual(caught.exception.code, 0)
