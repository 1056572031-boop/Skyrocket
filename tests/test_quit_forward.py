# -*- coding: utf-8 -*-
"""菜单退出 / Dock 退出必须把这次运行写成正常结束。

缺陷形态：转发代理换掉 Qt 委托后，没有回答 applicationShouldTerminate:。
系统直接结束进程，aboutToQuit 不发出，账本停在 frame_ready，下次打开约 2 秒
弹出「刚才似乎没有正常退出」。窗口上的关闭按钮不走这条路，所以点关闭不会弹。

判据读的是退出之后的账本相位，不是代理的方法名。子进程见
tests/_quit_forward_child.py。
"""
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from _base import SFCase
except ImportError:  # pragma: no cover
    from tests._base import SFCase

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHILD = ROOT / "tests" / "_quit_forward_child.py"
TIMEOUT_SECONDS = 30


def _spawn(ledger):
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "cocoa"
    proc = subprocess.run(
        [sys.executable, str(CHILD), str(ledger)],
        capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
        cwd=str(ROOT), env=env)
    markers = {}
    for line in (proc.stdout or "").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            markers[key.strip()] = value.strip()
    return proc, markers


def _phase(ledger):
    connection = sqlite3.connect(pathlib.Path(ledger).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT phase FROM session_events ORDER BY rowid DESC").fetchall()
    finally:
        connection.close()
    return [row[0] for row in rows]


class QuitForwardCocoaTest(SFCase):

    @classmethod
    def setUpClass(cls):
        if sys.platform != "darwin":
            raise unittest.SkipTest("退出询问只在 macOS 的 cocoa 委托上发生")

    def test_system_terminate_marks_the_session_clean(self):
        """系统退出必须走到 aboutToQuit，账本落成 clean_exit，下次不再误报。"""
        with tempfile.TemporaryDirectory() as directory:
            ledger = pathlib.Path(directory) / "run-session.sqlite3"
            proc, markers = _spawn(ledger)
            phase = _phase(ledger)
        detail = "rc=%s markers=%s phase=%s stderr=%s" % (
            proc.returncode, markers, phase, (proc.stderr or "")[-400:])
        self.assertNotIn("error", markers, detail)
        self.assertEqual(markers.get("orig_responds"), "True", detail)
        self.assertEqual(markers.get("proxy_responds"), "True",
                         "代理不承认能处理退出，系统会直接 exit()：" + detail)
        self.assertEqual(markers.get("about_to_quit"), "1",
                         "aboutToQuit 没发出，正常退出记账不会跑：" + detail)
        self.assertEqual(phase, ["clean_exit"], detail)


if __name__ == "__main__":
    import unittest
    unittest.main()
