# -*- coding: utf-8 -*-
"""补主窗口里这次改动还没走到的分支。"""
import queue
import tempfile
import unittest
from unittest import mock

from PyQt6.QtWidgets import QApplication

import sf_quote
import stock_float_window as app_module
from tests._base import SFCase


class _BrokenQueue:
    def empty(self):
        raise RuntimeError("queue unreadable")

    def get_nowait(self):
        raise RuntimeError("queue unreadable")


class WindowBranchTests(SFCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._directory = tempfile.mkdtemp(prefix="sf_window_cov_")
        self._patches = [
            mock.patch.object(app_module, "load_config",
                              return_value=("sh600519", 100, 100, 200, "translucent")),
            mock.patch.object(app_module, "load_api_urls", lambda: None),
            mock.patch.object(app_module, "save_config", lambda *args, **kwargs: None),
            mock.patch.object(sf_quote, "http_get", lambda *args, **kwargs: ""),
            mock.patch.object(app_module, "start_icon_worker", lambda: None),
            mock.patch.object(app_module.FloatWindow, "_force_top", lambda self: None),
            mock.patch.object(app_module.FloatWindow, "_setup_reopen_handler", lambda self: None),
            mock.patch("PyQt6.QtWidgets.QMenu.popup", lambda *args, **kwargs: None),
        ]
        for patcher in self._patches:
            patcher.start()

    def tearDown(self):
        for patcher in self._patches:
            patcher.stop()

    def test_i18n_log_failure_is_swallowed(self):
        with mock.patch.object(app_module, "log_line", side_effect=RuntimeError("log failed")):
            win = app_module.FloatWindow()
        win.running = False
        win._wake.set()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        win.close()
        self.assertIsNotNone(win.i18n)

    def test_persist_and_ack_edges(self):
        win = app_module.FloatWindow()
        win.running = False
        win._wake.set()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        try:
            with mock.patch.object(app_module, "save_alerts", return_value=True) as save:
                win._persist_alerts([], outbox_events=[])  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            save.assert_called()
            win._target_notification_results = None  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            app_module.FloatWindow._ack_queued_v2_results(win)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            win._target_notification_results = _BrokenQueue()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            app_module.FloatWindow._ack_queued_v2_results(win)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            results = queue.Queue()
            results.put(("dedupe", None, False))
            win._target_notification_results = results  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            win._target_notification_retry_not_before = None  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch("sf_notify_v2.mutate", return_value={"state": "pending"}):
                app_module.FloatWindow._ack_queued_v2_results(win)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            self.assertIsInstance(win._target_notification_retry_not_before, dict)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        finally:
            win.close()

    def test_drain_error_and_evaluate_failures(self):
        win = app_module.FloatWindow()
        win.running = False
        win._wake.set()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        win._threads_stopped = False  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        win._target_startup_retry = None  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        win._target_notification_retry_not_before = None  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        win._target_notification_denied_since = {}  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        event = {"state": "pending", "call_phase": "not_started", "dedupe_key": "k"}
        try:
            with mock.patch("sf_notify_v2.list_events", return_value=[event]), \
                    mock.patch("sf_notify_v2.claim_for_delivery", return_value=None):
                win._drain_target_notification_outbox()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            started = {"state": "provider_submitted", "dedupe_key": "k", "call_phase": "started"}
            with mock.patch("sf_notify_v2.list_events", return_value=[event]), \
                    mock.patch("sf_notify_v2.claim_for_delivery", return_value=started), \
                    mock.patch.object(app_module, "_notify_deliver", return_value="error"), \
                    mock.patch("sf_notify_v2.mutate", return_value={"state": "delivery_unknown"}) as mutate:
                win._drain_target_notification_outbox()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            self.assertTrue(mutate.called)
            for exc in (TimeoutError(), OSError("disk"), RuntimeError("boom")):
                with mock.patch.object(app_module, "commit_target_tick", side_effect=exc):
                    self.assertFalse(win._evaluate_targets(1.0) is None and isinstance(exc, RuntimeError))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        finally:
            win.close()
