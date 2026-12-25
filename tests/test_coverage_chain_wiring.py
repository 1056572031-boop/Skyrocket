"""Exercise real shell wiring without running tests, installers or publishers."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

from tests._base import SFCase

ROOT = Path(__file__).resolve().parents[1]
BASE = "0123456789abcdef0123456789abcdef01234567"
WRAPPER = r'''
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
with open(os.environ["CHAIN_CALLS"], "a") as stream:
    stream.write(json.dumps(args) + "\n")
failures = json.loads(os.environ["CHAIN_FAILURES"])
if args == ["--version"]:
    print("isolated wrapper")
    raise SystemExit(0)
if args[:1] == ["-"]:
    if len(args) == 3 and args[-1].endswith(".log"):
        log = Path(args[-1])
        log.parent.mkdir(parents=True, exist_ok=True)
        mode = os.environ.get("CHAIN_WORKER_MODE", "ok")
        if mode == "hang":
            import time
            time.sleep(30)
        elif mode == "bad":
            log.write_text("ℹ tests 2\nℹ pass 1\nℹ fail 1\nℹ cancelled 0\nℹ skipped 0\n")
        elif mode == "zero":
            log.write_text("ℹ tests 0\nℹ pass 0\nℹ fail 0\nℹ cancelled 0\nℹ skipped 0\n")
        elif mode == "duplicate":
            log.write_text("ℹ tests 2\nℹ pass 2\nℹ fail 0\nℹ cancelled 0\nℹ skipped 0\nℹ tests 2\n")
        else:
            log.write_text("ℹ tests 2\nℹ pass 2\nℹ fail 0\nℹ cancelled 0\nℹ skipped 0\n")
        raise SystemExit(0)
    if len(args) == 2:
        source = sys.stdin.read()
        sys.argv = [sys.argv[0], *args[1:]]
        exec(compile(source, "<worker-runner-fixture>", "exec"), {"__name__": "__main__"})
        raise SystemExit(0)
if args[:1] == ["-c"]:
    if os.environ.get("SF_PUBLIC_REGRESSION") == "1":
        Path("build/change-coverage.json").write_text(json.dumps({
            "schema": 1, "status": "unverified-public-history", "ok": False,
        }))
    print(os.environ["SF_CHANGE_BASE"])
    raise SystemExit(failures.get("base", 0))
if args[:1] == ["tools/coverage_provenance.py"]:
    Path("coverage-env.json").write_text(json.dumps({"file": os.environ.get("COVERAGE_FILE"), "rcfile": os.environ.get("COVERAGE_RCFILE")}))
    action = args[1]
    code = failures.get("provenance:" + action, 0)
    if action == "check" and Path("regression-completed").exists():
        code = failures.get("provenance:after-regression", code)
    if action == "finish" and args[2:] != ["--exit-code", "0"]:
        code = code or 1
    raise SystemExit(code)
if args[:3] == ["-m", "coverage", "run"]:
    raise SystemExit(failures.get("runner", 0))
if args == ["-m", "coverage", "erase"]:
    raise SystemExit(0)
if args[:1] == ["tools/change_coverage_gate.py"]:
    raise SystemExit(failures.get("changegate", 0))
if args[:1] == ["tools/coverage_gate.py"]:
    raise SystemExit(failures.get("global", 0))
if args[:1] == ["tools/gate_stamp.py"]:
    if args[1:] == ["write"]:
        Path("build/.gate_stamp").write_text("fixture stamp")
    raise SystemExit(0)
if args == ["tools/test_runner.py"]:
    raise SystemExit(failures.get("runner", 0))
if args[:1] == ["tools/verify_bottom_gap_px.py"]:
    print("== 结论：隔离像素工具替身通过 ==")
    raise SystemExit(0)
if args[:1] in (["tools/public_docs_check.py"], ["tools/repair_pyqt6_stubs.py"], ["tools/static_gate.py"],
               ["tools/test_def_diff.py"], ["tools/pyobjc_sig_check.py"]):
    print("isolated prerequisite passed")
    raise SystemExit(0)
raise SystemExit("unexpected command in isolated fixture: " + repr(args))
'''


class TestCoverageChainWiring(SFCase):
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory(prefix="sf-chain-wiring-")
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        for name in (".venv/bin", "bin", "build", "home", "tmp"):
            (self.repo / name).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "run_tests.sh", self.repo / "run_tests.sh")
        self.python = self.repo / ".venv/bin/python3"
        self.python.write_text("#!" + sys.executable + "\n" + textwrap.dedent(WRAPPER))
        self.python.chmod(0o700)
        pgrep = self.repo / "bin/pgrep"
        pgrep.write_text("#!/bin/sh\nexit 1\n")
        pgrep.chmod(0o700)
        self.calls = self.repo / "calls.jsonl"
        for name in ("feedback-worker", "download-analytics"):
            worker = self.repo / "services" / name
            worker.mkdir(parents=True, exist_ok=True)
            (worker / "package.json").write_text('{"scripts":{"test":"node --test tests/*.test.mjs"}}')
            tests = worker / "tests"
            tests.mkdir()
            (tests / "smoke.test.mjs").write_text("// fixture\n")
        npm = self.repo / "bin/npm"
        npm.write_text("#!/bin/sh\n"
                       "case \"$CHAIN_WORKER_MODE\" in\n"
                       "  hang) sleep 30 ;;\n"
                       "  bad) printf 'ℹ tests 2\\nℹ pass 1\\nℹ fail 1\\nℹ cancelled 0\\nℹ skipped 0\\n' ;;\n"
                       "  zero) printf 'ℹ tests 0\\nℹ pass 0\\nℹ fail 0\\nℹ cancelled 0\\nℹ skipped 0\\n' ;;\n"
                       "  duplicate) printf 'ℹ tests 2\\nℹ pass 2\\nℹ fail 0\\nℹ cancelled 0\\nℹ skipped 0\\nℹ tests 2\\n' ;;\n"
                       "  *) printf 'ℹ tests 2\\nℹ pass 2\\nℹ fail 0\\nℹ cancelled 0\\nℹ skipped 0\\n' ;;\n"
                       "esac\nexit 0\n")
        npm.chmod(0o700)
        # Never inherit session paths, coverage startup hooks, skip switches or
        # git-hook repository selectors from the outer regression process.
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("SF_", "GIT_", "COVERAGE", "PYTHON"))
        }
        self.env.update(
            HOME=str(self.repo / "home"), TMPDIR=str(self.repo / "tmp"),
            PATH=str(self.repo / "bin") + ":/usr/bin:/bin",
            CHAIN_CALLS=str(self.calls), CHAIN_FAILURES="{}", SF_CHANGE_BASE=BASE,
        )

    def execute(self, command, failures=None, switches=None):
        env = dict(self.env)
        env["CHAIN_FAILURES"] = json.dumps(failures or {})
        env.update(switches or {})
        process = subprocess.Popen(command, cwd=self.repo, env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True)
        try:
            stdout, stderr = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
        finally:
            # The real shell uses this fixed /tmp log, not TMPDIR. Remove only
            # the log belonging to the child we launched, never a wildcard.
            Path(f"/tmp/sf_bottom_gap_px_{process.pid}.log").unlink(missing_ok=True)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []
        return process.returncode, stdout + stderr, calls

    def run_gate(self, **kwargs):
        return self.execute(["/bin/bash", str(self.repo / "run_tests.sh")], **kwargs)

    def assert_no_stamp(self, calls):
        self.assertNotIn(["tools/gate_stamp.py", "write"], calls)
        self.assertFalse((self.repo / "build/.gate_stamp").exists())

    def assert_old_stamp_invalidated(self, calls):
        self.assert_no_stamp(calls)
        archived = list((self.repo / "build/public-regression-invalidated").glob("*/.gate_stamp"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_text(), "oldstamp")

    def test_worker_success_records_both_local_test_steps(self):
        source = (ROOT / "run_tests.sh").read_text()
        self.assertIn('run_worker_tests "services/feedback-worker"', source)
        self.assertIn('run_worker_tests "services/download-analytics"', source)
        self.assertIn('subprocess.Popen(\n        ["node", "--test", *(path.relative_to(worker).as_posix() for path in test_files)]', source)
        self.assertIn('any(name in scripts for name in ("pretest", "posttest"))', source)
        code, output, _calls = self.run_gate()
        self.assertEqual(code, 0, output)
        self.assertIn("feedback Worker", output)
        self.assertIn("download Worker", output)
        self.assertIn("ℹ tests 2", output)

    def test_worker_fake_summary_or_inconsistent_fields_fails_default_entry(self):
        for mode in ("duplicate", "bad", "zero"):
            with self.subTest(mode=mode):
                code, text, _calls = self.run_gate(switches={"CHAIN_WORKER_MODE": mode})
                self.assertNotEqual(code, 0, text)

    def test_worker_timeout_values_are_rejected_without_traceback(self):
        source = (ROOT / "run_tests.sh").read_text()
        start = source.index("if ! \"$PY\" - \"$root/$worker_dir\" \"$log_file\"")
        marker = "PY\n  then"
        end = source.index(marker, start) + len("PY")
        runner = source[start:end]
        for value in ("abc", "nan", "inf", "0", "-1"):
            with self.subTest(value=value):
                result = subprocess.run(
                    [sys.executable, "-", str(self.repo / "services/feedback-worker"), str(self.repo / "build/worker-tests/value.log")],
                    input=runner.split("<<'PY'\n", 1)[1],
                    cwd=self.repo, env=dict(self.env, SF_WORKER_TEST_TIMEOUT=value),
                    capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("有限正数", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_worker_summary_accepts_ansi_crlf_and_rejects_duplicate_or_missing_fields(self):
        source = (ROOT / "run_tests.sh").read_text()
        start = source.index("if ! \"$PY\" - \"$log_file\"", source.index("run_worker_tests()"))
        marker = "<<'PY'\n"
        body_start = source.index(marker, start) + len(marker)
        body_end = source.index("\nPY\n", body_start)
        parser = source[body_start:body_end]
        cases = (
            ("\x1b[32mℹ tests 2\x1b[0m\r\nℹ pass 2\r\nℹ fail 0\r\nℹ cancelled 0\r\nℹ skipped 0\r\n", 0),
            ("ℹ tests 2\nℹ pass 2\nℹ fail 0\nℹ skipped 0\n", 1),
            ("ℹ tests 2\nℹ tests 2\nℹ pass 2\nℹ fail 0\nℹ cancelled 0\nℹ skipped 0\n", 1),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                log = self.repo / "build/worker-tests/summary.log"
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_text(text, encoding="utf-8")
                result = subprocess.run([sys.executable, "-", str(log)], input=parser,
                                        cwd=self.repo, env=dict(self.env, PY=str(self.python)),
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, expected)

    def test_worker_runner_expands_test_glob_before_node(self):
        source = (ROOT / "run_tests.sh").read_text()
        start = source.index("if ! \"$PY\" - \"$root/$worker_dir\" \"$log_file\"")
        body_marker = "<<'PY'\n"
        body_start = source.index(body_marker, start) + len(body_marker)
        body_end = source.index("\nPY\n", body_start)
        runner = source[body_start:body_end]
        with tempfile.TemporaryDirectory(prefix="sf-worker-glob-") as directory:
            root = Path(directory)
            worker = root / "services/feedback-worker"
            tests = worker / "tests"
            tests.mkdir(parents=True)
            (worker / "package.json").write_text('{"scripts":{"test":"node --test tests/*.test.mjs"}}')
            (tests / "smoke.test.mjs").write_text("// fixture\n")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            node = fake_bin / "node"
            node.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$@\" > \"$NODE_ARGS\"\n"
                "printf 'ℹ tests 1\\nℹ pass 1\\nℹ fail 0\\nℹ cancelled 0\\nℹ skipped 0\\n'\n"
            )
            node.chmod(0o700)
            args_path = root / "node-args.txt"
            log_path = root / "worker.log"
            env = dict(os.environ, PATH=str(fake_bin) + ":/usr/bin:/bin", NODE_ARGS=str(args_path))
            result = subprocess.run(
                [sys.executable, "-", str(worker), str(log_path)],
                input=runner,
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                args_path.read_text().splitlines(),
                ["--test", "tests/smoke.test.mjs"],
            )

    def test_worker_hanging_runner_times_out_and_is_cleaned(self):
        source = (ROOT / "run_tests.sh").read_text()
        start = source.index("run_worker_tests() {")
        end = source.index("\n\nrun_worker_tests ", start)
        function = source[start:end]
        with tempfile.TemporaryDirectory(prefix="sf-worker-timeout-") as directory:
            root = Path(directory)
            worker = root / "services/feedback-worker"
            tests = worker / "tests"
            tests.mkdir(parents=True)
            (worker / "package.json").write_text('{"scripts":{"test":"node --test tests/*.test.mjs"}}')
            (tests / "hang.test.mjs").write_text("// fixture\n")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            node = fake_bin / "node"
            child_pid = root / "grandchild.pid"
            node.write_text("#!/bin/sh\nsleep 30 &\nprintf '%s' \"$!\" > \"$GRANDCHILD_PID\"\nwait\n")
            node.chmod(0o700)
            result = subprocess.run(
                ["/bin/bash", "-c", function + "\nrun_worker_tests services/feedback-worker feedback"],
                cwd=root,
                env=dict(os.environ, PY=str(ROOT / ".venv/bin/python3"),
                         PATH=str(fake_bin) + ":/usr/bin:/bin", SF_WORKER_TEST_TIMEOUT="3",
                         GRANDCHILD_PID=str(child_pid)),
                capture_output=True, text=True, timeout=12,
            )
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("超时", result.stderr)
            self.assertTrue(list((root / "build/worker-tests").glob("feedback-worker.log")))
            deadline = time.monotonic() + 2
            while not child_pid.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            pid = int(child_pid.read_text())
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_worker_node_options_injection_is_removed_from_child(self):
        import shutil
        source = (ROOT / "run_tests.sh").read_text()
        start = source.index("run_worker_tests() {")
        end = source.index("\n\nrun_worker_tests ", start)
        function = source[start:end]
        node = shutil.which("node")
        self.assertIsNotNone(node)
        with tempfile.TemporaryDirectory(prefix="sf-worker-node-options-") as directory:
            root = Path(directory)
            worker = root / "services/feedback-worker"
            tests = worker / "tests"
            tests.mkdir(parents=True)
            (worker / "package.json").write_text('{"scripts":{"test":"node --test tests/*.test.mjs"}}')
            (tests / "env.test.mjs").write_text("import test from 'node:test'; test('env', () => { if (process.env.NODE_OPTIONS) throw new Error('injected'); });\n")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            npm = fake_bin / "npm"
            npm.write_text("#!/bin/sh\nnode --test tests/*.test.mjs\n")
            npm.chmod(0o700)
            inject = root / "inject.cjs"
            inject.write_text("throw new Error('NODE_OPTIONS was inherited');\n")
            env = dict(os.environ, PY=str(ROOT / ".venv/bin/python3"),
                       PATH=str(fake_bin) + ":" + str(Path(node).parent) + ":/usr/bin:/bin",
                       NODE_OPTIONS="--require " + str(inject), SF_WORKER_TEST_TIMEOUT="10")
            result = subprocess.run(["/bin/bash", "-c", function + "\nrun_worker_tests services/feedback-worker feedback"],
                                    cwd=root, env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("NODE_OPTIONS was inherited", result.stdout + result.stderr)
            self.assertRegex(result.stdout, r"(?m)^(?:ℹ|#) tests ")

        import shutil
        source = (ROOT / "run_tests.sh").read_text()
        start = source.index("run_worker_tests() {")
        end = source.index("\n\nrun_worker_tests ", start)
        function = source[start:end]
        npm = shutil.which("npm")
        node = shutil.which("node")
        self.assertIsNotNone(npm)
        self.assertIsNotNone(node)
        for script in ("true", "node --test tests/*.test.mjs"):
            with self.subTest(script=script), tempfile.TemporaryDirectory(prefix="sf-worker-empty-") as directory:
                root = Path(directory)
                package = root / "services/feedback-worker"
                package.mkdir(parents=True)
                (package / "package.json").write_text(json.dumps({"scripts": {"test": script}}))
                result = subprocess.run(
                    ["/bin/bash", "-c", function + "\nrun_worker_tests services/feedback-worker feedback"],
                    cwd=root,
                    env=dict(os.environ, PATH=str(Path(npm).parent) + ":" + str(Path(node).parent) + ":/usr/bin:/bin"),
                    capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)


    def test_public_regression_runs_provenance_and_global_but_marks_change_unverified(self):
        (self.repo / "build/.gate_stamp").write_text("oldstamp")
        code, output, calls = self.run_gate(switches={"SF_PUBLIC_REGRESSION": "1"})
        self.assertEqual(code, 0, output)
        self.assertIn(["tools/coverage_provenance.py", "begin"], calls)
        self.assertIn(["tools/coverage_provenance.py", "finish", "--exit-code", "0"], calls)
        self.assertIn(["tools/coverage_provenance.py", "check"], calls)
        self.assertIn(["tools/coverage_gate.py"], calls)
        self.assert_old_stamp_invalidated(calls)
        report = json.loads((self.repo / "build/change-coverage.json").read_text())
        self.assertEqual(report["status"], "unverified-public-history")
        self.assertFalse(report["ok"])
        self.assertIn("公开回归不是发布资格", output)

        for failure in ("provenance:begin", "runner", "provenance:check", "base", "global"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                # Each run gets a real old stamp and real filesystem mv, not a mocked command.
                archived_root = self.repo / "build/public-regression-invalidated"
                if archived_root.exists():
                    shutil.move(str(archived_root), str(Path(temporary) / "previous"))
                self.calls.unlink(missing_ok=True)
                (self.repo / "build/.gate_stamp").write_text("oldstamp")
                code, output, calls = self.run_gate(
                    failures={failure: 23}, switches={"SF_PUBLIC_REGRESSION": "1"},
                )
                self.assertNotEqual(code, 0, output)
                self.assert_old_stamp_invalidated(calls)

    def test_public_regression_failure_also_invalidates_old_stamp(self):
        for failure in ("provenance:begin", "runner", "provenance:check", "base", "global"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                archived_root = self.repo / "build/public-regression-invalidated"
                if archived_root.exists():
                    shutil.move(str(archived_root), str(Path(temporary) / "previous"))
                self.calls.unlink(missing_ok=True)
                (self.repo / "build/.gate_stamp").write_text("oldstamp")
                code, output, calls = self.run_gate(
                    failures={failure: 23}, switches={"SF_PUBLIC_REGRESSION": "1"},
                )
                self.assertNotEqual(code, 0, output)
                self.assert_old_stamp_invalidated(calls)

    def test_begin_failure_never_runs_coverage_or_writes_stamp(self):
        code, output, calls = self.run_gate(failures={"provenance:begin": 19})
        self.assertNotEqual(code, 0, output)
        self.assertIn(["tools/coverage_provenance.py", "begin"], calls)
        self.assertFalse(any(call[:3] == ["-m", "coverage", "run"] for call in calls))
        self.assert_no_stamp(calls)

    def test_runner_failure_reaches_finish_with_original_exit_code(self):
        code, output, calls = self.run_gate(failures={"runner": 23})
        self.assertNotEqual(code, 0, output)
        self.assertIn(["tools/coverage_provenance.py", "finish", "--exit-code", "23"], calls)
        self.assertNotIn(["tools/coverage_provenance.py", "check"], calls)
        self.assert_no_stamp(calls)

    def test_source_check_failure_blocks_changed_and_global_gates_and_stamp(self):
        code, output, calls = self.run_gate(failures={"provenance:check": 17})
        self.assertNotEqual(code, 0, output)
        self.assertIn(["tools/coverage_provenance.py", "check"], calls)
        self.assertFalse(any(call[0] == "tools/change_coverage_gate.py" for call in calls))
        self.assertNotIn(["tools/coverage_gate.py"], calls)
        self.assert_no_stamp(calls)

    def test_changed_lines_failure_blocks_global_gate_and_stamp(self):
        code, output, calls = self.run_gate(failures={"changegate": 13})
        self.assertNotEqual(code, 0, output)
        self.assertTrue(any(call[0] == "tools/change_coverage_gate.py" for call in calls))
        self.assertNotIn(["tools/coverage_gate.py"], calls)
        self.assert_no_stamp(calls)

    def test_custom_coverage_file_is_preserved_and_used_by_all_gates(self):
        custom = self.repo / "tmp/custom.coverage"
        code, output, calls = self.run_gate(switches={"COVERAGE_FILE": str(custom)})
        self.assertEqual(code, 0, output)
        self.assertIn(["-m", "coverage", "run", "tools/test_runner.py"], calls)
        change = next(call for call in calls if call[:1] == ["tools/change_coverage_gate.py"])
        self.assertIn(str(custom), change)
        provenance = json.loads((self.repo / "coverage-env.json").read_text())
        self.assertEqual(provenance["file"], str(custom))
        self.assertEqual(provenance["rcfile"], str(self.repo / ".coveragerc"))
        self.assertTrue(custom.parent.is_dir())

    def test_success_records_exact_order_and_explicit_base(self):
        code, output, calls = self.run_gate()
        self.assertEqual(code, 0, output)
        start = calls.index(["-m", "coverage", "erase"])
        expected_prefix = calls[start:start + 5]
        self.assertEqual(expected_prefix, [
            ["-m", "coverage", "erase"],
            ["tools/coverage_provenance.py", "begin"],
            ["-m", "coverage", "run", "tools/test_runner.py"],
            ["tools/coverage_provenance.py", "finish", "--exit-code", "0"],
            ["tools/coverage_provenance.py", "check"],
        ])
        repair_index = next(i for i, call in enumerate(calls)
                            if call == ["tools/repair_pyqt6_stubs.py", "--apply"])
        self.assertLess(repair_index, start)
        change_index = next(i for i, call in enumerate(calls[start + 5:], start + 5)
                            if call[:1] == ["tools/change_coverage_gate.py"])
        change = calls[change_index]
        self.assertEqual(change[:3], ["tools/change_coverage_gate.py", "--base", BASE])
        self.assertEqual(change[3], "--data-file")
        self.assertRegex(change[4], r"/build/\.coverage-run-\d+$")
        self.assertEqual(change[5:], ["--report-json", "build/change-coverage.json"])
        self.assertEqual(calls[change_index + 1:], [["tools/coverage_gate.py"], ["tools/gate_stamp.py", "write"]])
        self.assertTrue((self.repo / "build/.gate_stamp").is_file())

    def test_base_selection_failure_cannot_write_stamp(self):
        code, output, calls = self.run_gate(failures={"base": 1})
        self.assertNotEqual(code, 0, output)
        self.assertFalse(any(call[0] == "tools/change_coverage_gate.py" for call in calls))
        self.assert_no_stamp(calls)

    def test_global_gate_failure_cannot_write_stamp(self):
        code, output, calls = self.run_gate(failures={"global": 11})
        self.assertNotEqual(code, 0, output)
        self.assertIn(["tools/coverage_gate.py"], calls)
        self.assert_no_stamp(calls)

    def test_skip_and_random_modes_neither_use_provenance_nor_write_stamp(self):
        for switch in ("SF_SKIP_COVERAGE", "SF_RANDOM_ORDER"):
            with self.subTest(switch=switch):
                self.calls.unlink(missing_ok=True)
                code, output, calls = self.run_gate(switches={switch: "1"})
                self.assertEqual(code, 0, output)
                self.assertIn(["tools/test_runner.py"], calls)
                self.assertFalse(any(call[0] in (
                    "tools/coverage_provenance.py", "tools/change_coverage_gate.py",
                    "tools/coverage_gate.py", "-m",
                ) for call in calls))
                self.assert_no_stamp(calls)

    def run_release_gate(self, failures, runner_code, public=False):
        # Extract only as an executable fixture: running the full release script
        # would install/publish real artifacts. Assertions below observe calls and
        # exit status, not source strings or implementation spelling.
        source = (ROOT / "build_release.sh").read_text()
        start = source.index("GATE_STAMP_VALID=0\n")
        end = source.index("# ---- 1) 版本号", start)
        runner = self.repo / "run_tests.sh"
        runner.write_text(
            '#!/bin/sh\nprintf \'["isolated-regression"]\\n\' >> "$CHAIN_CALLS"\n'
            'touch regression-completed\n'
            f"exit {runner_code}\n"
        )
        runner.chmod(0o700)
        block = 'set -euo pipefail\nSKIP_TESTS=0\nVENV_PY="$PWD/.venv/bin/python3"\n'
        if public:
            guard_start = source.index('PUBLIC_REGRESSION="${SF_PUBLIC_REGRESSION:-0}"')
            guard_end = source.index('VENV_PY="$PROJ/.venv/bin/python3"', guard_start)
            block += source[guard_start:guard_end]
        block += source[start:end]
        block += '\nprintf "release-gate-valid=%s\\n" "$GATE_STAMP_VALID"\n'
        return self.execute(["/bin/bash", "-c", block], failures=failures,
                            switches={"SF_PUBLIC_REGRESSION": "1"} if public else None)

    def test_release_rejects_public_regression_mode(self):
        code, output, calls = self.run_release_gate({}, 0, public=True)
        self.assertNotEqual(code, 0, output)
        self.assertIn("不具备发布资格", output)
        self.assertEqual(calls, [])

    def test_old_stamp_success_but_provenance_failure_requires_regression(self):
        code, output, calls = self.run_release_gate({"provenance:check": 9, "provenance:after-regression": 0}, 0)
        self.assertEqual(code, 0, output)
        lane_discovery = []
        for call in calls:
            if call[:1] == ["-c"] and "lane_runner" in call[1]:
                lane_discovery.append(call)
        self.assertEqual(len(lane_discovery), 1, calls)
        self.assertEqual([call for call in calls if call not in lane_discovery], [
            ["tools/gate_stamp.py", "check"],
            ["tools/coverage_provenance.py", "check"],
            ["isolated-regression"],
            ["tools/gate_stamp.py", "check"],
            ["tools/coverage_provenance.py", "check"],
        ])
        self.assertIn("release-gate-valid=1", output)

    def test_rerun_without_coverage_provenance_aborts_release(self):
        code, output, calls = self.run_release_gate({"provenance:check": 9}, 0)
        self.assertNotEqual(code, 0, output)
        self.assertEqual(calls[-2:], [["tools/gate_stamp.py", "check"],
                                     ["tools/coverage_provenance.py", "check"]])
        self.assertNotIn("release-gate-valid=1", output)

    def test_required_regression_failure_aborts_release_gate(self):
        code, output, calls = self.run_release_gate({"provenance:check": 9}, 27)
        self.assertNotEqual(code, 0, output)
        self.assertIn(["isolated-regression"], calls)
        self.assertNotIn("release-gate-valid=1", output)

    def test_valid_stamp_and_provenance_do_not_repeat_regression(self):
        code, output, calls = self.run_release_gate({}, 27)
        self.assertEqual(code, 0, output)
        self.assertEqual(calls, [
            ["tools/gate_stamp.py", "check"],
            ["tools/coverage_provenance.py", "check"],
        ])
        self.assertIn("release-gate-valid=1", output)
