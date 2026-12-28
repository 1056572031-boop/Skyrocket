# -*- coding: utf-8 -*-
"""覆盖发版核验让出鼠标键盘时，新加的那些分支。"""
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtWidgets import QApplication

import sf_glass
import sf_quote
import stock_float_window as window_module
import tools.popup_material_probe as popup_probe
import tools.post_release_click_walkthrough as walkthrough
import tools.smoke_frozen_app as smoke
from tests._base import SFCase


def _native(level=0, ignores=True, visible=True, raises=False):
    window = mock.Mock()
    if raises:
        window.level.side_effect = RuntimeError("level")
    else:
        window.level.return_value = level
    window.ignoresMouseEvents.return_value = ignores
    window.isVisible.return_value = visible
    window.windowNumber.return_value = 4
    return window


class YieldBranchCoverage(SFCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_glass_yield_checks_every_reason_to_move_or_stay(self):
        glass_host = sf_glass.GlassMixin.__new__(sf_glass.GlassMixin)
        glass_host._minimized = False  # discipline-ok(R5): 置顶复核读这两个内部标记，没有公开写法
        glass_host._quitting = False  # discipline-ok(R5): 同上
        glass_host._glass_window = None  # discipline-ok(R5): 同上，玻璃窗引用没有公开入口
        high = _native(level=25, ignores=False)
        self.assertFalse(glass_host._yield_state_ok(high, None))  # discipline-ok(R5): 核验让窗没有公开入口
        other = _native(level=25, ignores=False)
        self.assertFalse(glass_host._yield_state_ok(_native(), other))  # discipline-ok(R5): 同上
        self.assertFalse(glass_host._yield_state_ok(_native(raises=True), None))  # discipline-ok(R5): 同上
        self.assertTrue(glass_host._yield_state_ok(_native(), None))  # discipline-ok(R5): 同上
        broken = _native()
        broken.setLevel_.side_effect = RuntimeError("order")
        glass_host._yield_behind_user(broken, None)  # discipline-ok(R5): 失败分支只留日志
        with mock.patch.dict(os.environ, {"SF_YIELD_INPUT": "1"}), \
                mock.patch("sf_glass.content_ns_window", return_value=high):
            glass_host._force_top()  # discipline-ok(R5): 置顶复核在核验模式下改走让窗
        with mock.patch.dict(os.environ, {"SF_YIELD_INPUT": "1"}), \
                mock.patch("sf_glass.content_ns_window", return_value=_native()):
            glass_host._force_top()  # discipline-ok(R5): 已经让开时不再惊动窗口服务器

    def _quiet_window(self, hide_dock):
        self.track_patch(mock.patch.object(
            window_module, "load_config",
            return_value=("sh600519", 100, 100, 200, "translucent")))
        self.track_patch(mock.patch.object(window_module, "save_config", lambda *a, **k: True))
        self.track_patch(mock.patch.object(sf_quote, "http_get", return_value=""))
        self.track_patch(mock.patch.object(window_module, "start_icon_worker", lambda *a, **k: None))
        self.track_patch(mock.patch.object(window_module.FloatWindow, "_inject_glass", lambda self: None))
        self.track_patch(mock.patch.object(window_module.FloatWindow, "_setup_reopen_handler", lambda self: None))
        self.track_patch(mock.patch.object(window_module.FloatWindow, "_quote_loop_wrapper", lambda self: None))
        self.track_patch(mock.patch.object(window_module.FloatWindow, "_minute_loop_wrapper", lambda self: None))
        self.track_patch(mock.patch("sf_icons.hide_dock", hide_dock))
        with mock.patch.dict(os.environ, {"SF_YIELD_INPUT": "1"}):
            win = self.track_widget(window_module.FloatWindow())
        win.running = False
        win._wake.set()  # discipline-ok(R5): 停线程的公开开关就是 running，_wake 没有对外读法
        win._resched.set()  # discipline-ok(R5): 同上，重排唤醒位没有对外接口
        win.timer.stop()  # discipline-ok(R5): 常驻定时器没有对外停止口
        return win

    def test_yield_window_does_not_take_the_dock_or_open_settings(self):
        win = self._quiet_window(lambda: None)
        with mock.patch.dict(os.environ, {"SF_YIELD_INPUT": "1"}):
            self.assertFalse(win._open_camera_privacy_settings())  # discipline-ok(R5): 核验模式的早退没有公开入口
            win._restore_window_now()  # discipline-ok(R5): 恢复时让到其他程序后面，没有单独的公开入口
            tool = mock.Mock()
            tool.winId.return_value = 1
            native = _native()
            objc = mock.Mock()
            objc.objc_object.return_value.window.return_value = native
            with mock.patch.object(window_module, "native_cocoa_active", return_value=True), \
                    mock.patch.object(window_module, "_objc_deps", return_value=(objc, object)), \
                    mock.patch.object(window_module, "content_ns_window", return_value=native):
                win._raise_tool_window(tool)  # discipline-ok(R5): 工具窗让层没有公开入口
        broken = self._quiet_window(mock.Mock(side_effect=RuntimeError("dock")))
        self.assertIsNotNone(broken)

    def test_editor_activation_failure_and_yield_restore_are_covered(self):
        panel = self._quiet_window(lambda: None)
        panel.running = True
        import AppKit
        failing = mock.Mock()
        failing.activateIgnoringOtherApps_.side_effect = RuntimeError("activate")
        with mock.patch.dict(os.environ, {"SF_YIELD_INPUT": ""}), \
                mock.patch.object(AppKit, "NSApp", failing):
            panel.open_editor()
        editor = panel._editor  # discipline-ok(R5): 编辑窗引用没有公开读取口，测完必须关掉
        if editor is not None:
            editor.close()
        panel._minimized = True  # discipline-ok(R5): 只有已缩小的窗口才会走到恢复，没有公开写法
        with mock.patch.dict(os.environ, {"SF_YIELD_INPUT": "1"}):
            panel._restore_window_now()  # discipline-ok(R5): 恢复时让到其他程序后面，没有单独的公开入口

    def test_beta_stage_still_marks_the_version_row(self):
        panel = self._quiet_window(lambda: None)
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, QPoint(8, 8), panel.mapToGlobal(QPoint(8, 8)))
        with mock.patch.object(window_module, "RELEASE_STAGE", "beta"):
            panel.contextMenuEvent(event)
        menu = panel._ctx_menu  # discipline-ok(R5): 右键菜单引用没有公开读取口
        try:
            labels = [action.text() for action in menu.actions()]
            self.assertTrue(any("Beta" in label for label in labels), labels)
        finally:
            menu.close()

    def test_window_stack_capture_reports_each_outcome(self):
        import AppKit
        import Quartz
        path = Path(tempfile.mkdtemp(prefix="sf_stack_")) / "shot.png"
        image = mock.Mock()
        rep = mock.Mock()
        rep.representationUsingType_properties_.return_value = rep
        rep.writeToFile_atomically_.return_value = True
        bitmap = mock.Mock()
        bitmap.alloc.return_value.initWithCGImage_.return_value = rep
        with mock.patch.object(Quartz, "CGRectMake", lambda *args: args), \
                mock.patch.object(Quartz, "CGWindowListCreateImageFromArray", return_value=None):
            empty = popup_probe.capture_window_stack([1], 0, 0, 2, 2, path)
        self.assertEqual(empty.returncode, 1)
        with mock.patch.object(Quartz, "CGRectMake", side_effect=RuntimeError("quartz")):
            failed = popup_probe.capture_window_stack([1], 0, 0, 2, 2, path)
        self.assertEqual(failed.returncode, 1)
        rep.writeToFile_atomically_.return_value = False
        with mock.patch.object(Quartz, "CGRectMake", lambda *args: args), \
                mock.patch.object(Quartz, "CGWindowListCreateImageFromArray", return_value=image), \
                mock.patch.object(AppKit, "NSBitmapImageRep", bitmap):
            rejected = popup_probe.capture_window_stack([1], 0, 0, 2, 2, path)
        self.assertIn("could not be written", rejected.stderr)
        rep.writeToFile_atomically_.return_value = True
        with mock.patch.object(Quartz, "CGRectMake", lambda *args: args), \
                mock.patch.object(Quartz, "CGWindowListCreateImageFromArray", return_value=image), \
                mock.patch.object(AppKit, "NSBitmapImageRep", bitmap):
            saved = popup_probe.capture_window_stack([1], 0, 0, 2, 2, path)
        self.assertEqual(saved.returncode, 0)

    def test_menu_capture_uses_only_the_menu_window(self):
        out = Path(tempfile.mkdtemp(prefix="sf_menu_")) / "menu.png"
        import popup_material_probe as bare_probe
        with mock.patch.object(bare_probe, "capture_window_stack",
                                return_value=bare_probe._CaptureResult(0)) as stacked:  # discipline-ok(R5): 截图结果类型没有公开构造入口
            saved = walkthrough.capture_region(
                {"X": 1, "Y": 2, "Width": 3, "Height": 4, "WindowNumber": 9}, out)
        self.assertEqual(saved, out)
        stacked.assert_called_once()
        with mock.patch.object(bare_probe, "capture_window_stack",
                                return_value=bare_probe._CaptureResult(1)):  # discipline-ok(R5): 同上
            self.assertIsNone(walkthrough.capture_region(
                {"X": 1, "Y": 2, "Width": 3, "Height": 4, "WindowNumber": 9}, out))

    def test_cocoa_smoke_sets_the_yield_flag_without_launching(self):
        app = Path("/Applications/Skyrocket.app")
        if not app.exists():
            self.skipTest("installed app is not available")
        proc = mock.Mock()
        proc.poll.return_value = 0
        proc.returncode = 0
        seen = {}

        def popen(cmd, env, **kwargs):
            seen["yield"] = env.get("SF_YIELD_INPUT")
            return proc

        with mock.patch.object(smoke.subprocess, "Popen", popen):
            code, report = smoke.run_smoke(app, platform="cocoa", timeout=1)
        self.assertEqual(seen["yield"], "1")
        self.assertIn(code, (0, 1))
        self.assertTrue(report["started"])
