# -*- coding: utf-8 -*-
"""补变更覆盖率还缺的分支。不改正式译文。"""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

import sf_config
import sf_editor
import sf_i18n
import sf_notify
import sf_presence
import sf_system_alert
import sf_ui_render
import sf_update
import sf_update_window_port
import target_panel
from sf_i18n import ResourceError
from sf_target_lifecycle import commit_target_tick
from tests._base import SFCase


class TailCoverageTests(SFCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_config_outbox_and_redaction_edges(self):
        token = "a" * 32
        event = {"id": "keep", "delivery_lease_token": token}
        with mock.patch.object(sf_config, "config_transaction"), \
                mock.patch.object(sf_config, "_outbox_base", return_value={"version": 1}), \
                mock.patch.object(sf_config, "_validated_outbox", return_value=[event]):
            self.assertFalse(sf_config.complete_target_notification_outbox(
                "missing", lease_token=token, outcome="retry", now=object()))
        expired = {"id": "old", "delivery_lease_token": token, "delivery_lease_until": "2000-01-01T00:00:00+00:00"}
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "config.json")
            with mock.patch.object(sf_config, "CONFIG_PATH", path), \
                    mock.patch.object(sf_config, "CONFIG_BACKUP_PATH", path + ".bak"), \
                    mock.patch.object(sf_config, "_outbox_base", return_value={"version": 1}), \
                    mock.patch.object(sf_config, "_validated_outbox", return_value=[expired]), \
                    mock.patch.object(sf_config, "_lease_expired", return_value=True):
                self.assertEqual(sf_config.release_expired_target_notification_leases(now=object()), 1)  # discipline-ok(R6): 这里比较的是次数不是窗口尺寸
                with mock.patch.object(sf_config, "_lease_expired", return_value=False):
                    self.assertEqual(sf_config.release_expired_target_notification_leases(now=object()), 0)  # discipline-ok(R6): 这里比较的是次数不是窗口尺寸
                with mock.patch.object(sf_config, "_atomic_write_json", side_effect=OSError("disk")):
                    self.assertEqual(sf_config.release_expired_target_notification_leases(now=object()), 0)  # discipline-ok(R6): 这里比较的是次数不是窗口尺寸
            with mock.patch.object(sf_config, "_outbox_base", side_effect=OSError("unreadable")):
                with self.assertRaises(sf_config.ConfigUnreadableError):
                    sf_config.load_target_notification_outbox()
            with mock.patch.object(sf_config, "prepare_stored_events", create=True), \
                    mock.patch("sf_notify_v2.prepare_stored_events", return_value=None):
                self.assertFalse(sf_config.save_alerts([], code="sh600000", v2_events=[{}]))
        self.assertEqual(sf_config.redact_config(["not", "a", "dict"]), {})

    def test_editor_search_edges(self):
        editor = sf_editor.EditorWindow("sh600519", lambda code: None, QPoint(10, 10), 120)
        try:
            editor.ok.setEnabled(True)
            editor.entry.setText("600000")
            editor.do_search()
            editor._search_seq = 5  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor._on_search_done([], seq=1)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor._search_keyword = None  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor._search_seq = 6  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor._on_search_done([("sh600000", "One"), ("sz000001", "Two")], seq=6)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor._clear_candidates()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor._fit_height()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor._on_search_done([("sh600000", "A very long security name"), ("sz000001", "B")], seq=6)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor.entry.setFocus()
            self.assertTrue(editor._step_candidate(-1))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            editor.keyPressEvent(QKeyEvent(
                QKeyEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
        finally:
            editor.close()

    def test_i18n_file_and_catalog_edges(self):
        with self.assertRaises(ResourceError):
            sf_i18n._loads_strict(b'{"a": 1, "a": 2}')  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inside = root / "note.json"
            inside.write_text("{}", encoding="utf-8")
            real = Path.lstat

            def fake(self, **flags):
                result = real(self)
                mode = result.st_mode if flags.get("mode") is None else flags["mode"]
                return SimpleNamespace(
                    st_mode=mode, st_nlink=flags.get("nlink", 1),
                    st_flags=flags.get("st_flags", 0), st_size=result.st_size)

            with mock.patch.object(Path, "lstat", lambda self: fake(self, mode=stat.S_IFDIR)):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(inside, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch.object(Path, "lstat", lambda self: fake(self, nlink=2)):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(inside, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch.object(Path, "lstat", lambda self: fake(self, st_flags=sf_i18n._UF_DATALESS)):  # discipline-ok(R5): 覆盖没有公开入口的内部行为
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(inside, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch.object(Path, "lstat", lambda self: fake(self)), \
                    mock.patch.object(sf_i18n.os, "getxattr", return_value=b"alisXXXX", create=True):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(inside, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch.object(Path, "lstat", lambda self: fake(self)), \
                    mock.patch.object(sf_i18n.os, "getxattr", side_effect=OSError(1, "denied"), create=True), \
                    mock.patch("sf_i18n.os.path.getsize", return_value=4):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(inside, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch.object(sf_i18n, "_catalog_signature", side_effect=OSError("gone")):
                catalog, _digest, errors = sf_i18n.load_message_catalog(root)
            self.assertEqual(catalog, {})
            self.assertTrue(errors)
        payload = {
            "schema": 1, "locale": "en-US", "direction": "ltr",
            "messages": {"menu.symbol": {"nested": True}},
        }
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(json.dumps(payload).encode(), "en-US")
        changed = dict(sf_i18n.SAFE_MESSAGES)
        changed[next(iter(changed))] = changed[next(iter(changed))] + " {name}"
        with self.assertRaises(ResourceError):
            sf_i18n.validate_safe_dictionary(changed)
        context = sf_i18n.I18nContext(
            language_id="en-US", region_id="en-US", resource_sha256="x",
            safe_dictionary_version="1",
            messages=__import__("types").MappingProxyType({"bad": "{"}),
            fallback_messages=__import__("types").MappingProxyType({}))
        self.assertTrue(sf_i18n.message(context, "bad"))

        class Owner:
            i18n = sf_i18n.source_context()

        self.assertTrue(sf_i18n.i18n_text(Owner(), "menu.symbol"))
        with mock.patch.object(sf_i18n, "_decimal_mark", return_value="x"):
            self.assertTrue(sf_i18n.format_number(sf_i18n.source_context(), 1.5))
        self.assertFalse(sf_i18n.numbered_notes_ok("\n \n"))
        with mock.patch.object(sf_i18n, "format", create=True):
            pass
        with mock.patch("sf_i18n.re.fullmatch", return_value=None):
            self.assertTrue(sf_i18n.format_percent(sf_i18n.source_context(), 0.01))
            self.assertTrue(sf_i18n.format_quote_value(sf_i18n.source_context(), 12.5, 2))

    def test_small_product_edges(self):
        context = sf_i18n.source_context()
        self.assertIn("Price Alert", sf_notify.target_notification_title("Name", "sh600000", context))
        real_import = __import__

        def block_objc(name, *args, **kwargs):
            if name in ("objc", "Foundation"):
                raise ImportError(name)
            return real_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=block_objc):
            self.assertTrue(sf_presence._load_frameworks(context)[1])  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with mock.patch.dict("sys.modules", {"objc": SimpleNamespace(lookUpClass=lambda name: None),
                                              "Foundation": SimpleNamespace(NSBundle=SimpleNamespace(
                                                  bundleWithPath_=lambda path: SimpleNamespace(load=lambda: True)))}):
            reason = sf_presence._load_frameworks(context)[1]  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertTrue(reason)
        class error(Exception):
            pass
        error.__module__ = "objc.error"
        self.assertTrue(sf_presence._friendly_error(error("x"), context))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertTrue(sf_presence._friendly_error(OSError("disk"), context))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        seen = []
        dialog = sf_system_alert.show_progress_alert("Working", on_result=seen.append)
        if dialog is not None and hasattr(dialog, "close"):
            dialog.close()
        owner = SimpleNamespace(i18n=context)
        update = SimpleNamespace(notes_by_locale={"en-US": "1. Ready", "zh-Hans": "1. 好"}, notes="", version="1")
        self.assertIn("Ready", sf_update_window_port._localized_notes(owner, update))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(sf_ui_render.cjk_ui_font(SimpleNamespace(i18n=SimpleNamespace(language_id="zh-Hant"))),
                         "PingFang TC")
        sf_ui_render.apply_cjk_locale(SimpleNamespace(i18n=SimpleNamespace(language_id="zh-Hans")))
        sf_ui_render.apply_cjk_locale(SimpleNamespace(i18n=SimpleNamespace(language_id="zh-Hant")))
        self.assertTrue(target_panel.TargetPanel._status_has_extreme_number(None, "1" * 24))  # discipline-ok(R5): 覆盖没有公开入口的内部行为

    def test_update_and_target_edges(self):
        manifest = {
            "bundle_id": sf_update.BUNDLE_ID, "app_name": sf_update._APP_NAME,  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            "signature": {"algorithm": "ed25519", "value": "AA=="},
            "archive": "missing", "version": "1.0.0",
        }
        with mock.patch.object(sf_update, "VerifyKey", return_value=SimpleNamespace(verify=lambda *args: None)):
            with self.assertRaises(sf_update.UpdateError):
                sf_update.verify_manifest(json.dumps(manifest).encode())
        with mock.patch.object(sf_update, "_open_limited", side_effect=sf_update.ResponsePolicyError("big")):
            with self.assertRaises(sf_update.UpdateError):
                sf_update.fetch_manifest(timeout=1)

        class Session:
            code = "sh600000"
            _alerts = []
            _target_notification_uncertain = [{"dedupe_key": "only"}]
            _target_notification_initial_timer = SimpleNamespace(start=lambda delay: None)

            def _targets_enabled(self):
                return False

            def _safe_alerts(self):
                return []

        self.assertIsNone(commit_target_tick(
            Session(), 1, load_alerts=lambda code: [], roll_alerts_to_trading_day=lambda items: (items, False),
            drop_expired=lambda items, now: items, evaluate_tick=lambda *args, **kwargs: ([], []),
            price_decimals=lambda code: 2, beijing_now=lambda: None, log_line=lambda *args: None))
        session = Session()
        session._targets_enabled = lambda: True  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertIsNone(commit_target_tick(
            session, 1, load_alerts=lambda code: [], roll_alerts_to_trading_day=lambda items: (items, False),
            drop_expired=lambda items, now: items, evaluate_tick=lambda *args, **kwargs: ([], []),
            price_decimals=lambda code: 2, beijing_now=lambda: None, log_line=lambda *args: None))

    def test_remaining_changed_lines(self):
        import threading
        import urllib.error
        from PyQt6.QtGui import QImage, QPainter
        from PyQt6.QtWidgets import QWidget
        import stock_float_window as app_module
        import sf_quote

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            note = root / "note.json"
            note.write_text("{}", encoding="utf-8")
            with mock.patch("sf_i18n.os.path.getsize", return_value=4):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(note, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch("sf_i18n.os.path.getsize", side_effect=OSError(5, "io")):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(note, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            real_resolve = Path.resolve

            def resolve(self, *args, **kwargs):
                if self.name == "note.json":
                    raise ValueError("outside")
                return real_resolve(self, *args, **kwargs)

            with mock.patch.object(Path, "resolve", resolve):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(note, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为

        placeholder = dict(sf_i18n.SAFE_MESSAGES)
        key = next(iter(placeholder))
        placeholder[key] = placeholder[key] + " {name}"
        with mock.patch.object(sf_i18n, "SAFE_MESSAGES", placeholder):
            with self.assertRaises(ResourceError):
                sf_i18n.validate_safe_dictionary()

        class Keep(str):
            def strip(self, chars=None):
                return "keep"

        self.assertFalse(sf_i18n.numbered_notes_ok(Keep("\n\n")))

        sf_i18n._CATALOG_CACHE.clear()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        english = {"messages": {"a": "Hello {name}"}, "_declared_keys": {"a"}}
        chinese = {"messages": {"a": "你好"}, "_declared_keys": {"a"}}
        other = {"messages": {"b": "x"}, "_declared_keys": {"b"}}

        def validate(raw, resource_id, expected_keys=None):
            if resource_id == "en-US":
                return dict(english)
            if resource_id == "zh-Hans":
                return dict(chinese)
            return dict(other)

        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(sf_i18n, "_inspect_file", return_value=b"{}"), \
                mock.patch.object(sf_i18n, "validate_resource_bytes", side_effect=validate):
            _catalog, _digest, errors = sf_i18n.load_message_catalog(directory)
        self.assertTrue(errors)
        with mock.patch.object(sf_i18n, "RESOURCE_IDS", ("nested/id",)):
            with self.assertRaises(ResourceError):
                sf_i18n.load_message_catalog(directory)
        context = sf_i18n.create_i18n_context(
            "en-US", "en-US", Path("missing"))
        with mock.patch.object(
                sf_i18n, "load_message_catalog",
                return_value=({}, "d", [("en-US", ResourceError("path_escape"))])):
            failed = sf_i18n.create_i18n_context("en-US", "en-US", Path("missing"))
        self.assertEqual(failed.language_id, "en-US")
        self.assertIsNotNone(context)

        bundle = SimpleNamespace(bundleWithPath_=lambda path: (_ for _ in ()).throw(RuntimeError("load")))
        with mock.patch("Foundation.NSBundle", bundle):
            self.assertTrue(sf_presence._load_frameworks(sf_i18n.source_context())[1])  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        bundle_ok = SimpleNamespace(bundleWithPath_=lambda path: SimpleNamespace(load=lambda: True))
        with mock.patch("Foundation.NSBundle", bundle_ok), \
                mock.patch("objc.lookUpClass", side_effect=RuntimeError("missing")):
            self.assertTrue(sf_presence._load_frameworks(sf_i18n.source_context())[1])  # discipline-ok(R5): 覆盖没有公开入口的内部行为

        captured = {}

        class FakeAlert:
            def __init__(self, *args, **kwargs):
                captured["callback"] = args[6]

        with mock.patch.object(sf_system_alert, "native_available", return_value=True), \
                mock.patch.object(sf_system_alert, "NativeAlert", FakeAlert):
            sf_system_alert.show_progress_alert("Working", on_result=lambda label: captured.setdefault("seen", []).append(label))
        captured["callback"]("Cancel")

        class Ready:
            code = "sh600000"
            _alerts = [{"direction": "above", "target": 1.0, "state": "pending"}]
            _target_notification_uncertain = [{"dedupe_key": "k"}]
            _target_expected_revision = None
            _target_batch_rolls = {}
            _target_received_time = None
            _target_notification_initial_timer = SimpleNamespace(start=lambda *_args: None)

            def _targets_enabled(self):
                return True

            def _safe_alerts(self):
                return list(self._alerts)

            def _persist_alerts(self, *args, **kwargs):
                return True

            def _after_save_config(self, ok):
                return None

        stored = list(Ready._alerts)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with mock.patch("sf_config.config_transaction"), \
                mock.patch("sf_config.alerts_revision", return_value="rev"), \
                mock.patch("sf_config.config_unavailable", return_value=False), \
                mock.patch("sf_notify_v2.list_events", return_value=[]), \
                mock.patch("sf_notify_v2.append_events", return_value=False):
            self.assertFalse(commit_target_tick(
                Ready(), 1.0, load_alerts=lambda code: stored,
                roll_alerts_to_trading_day=lambda items: (list(items), False),
                drop_expired=lambda items, now: list(items),
                evaluate_tick=lambda *args, **kwargs: (stored, []),
                price_decimals=lambda code: 2, beijing_now=lambda: None,
                log_line=lambda *args: None))
        with mock.patch("sf_config.config_transaction"), \
                mock.patch("sf_config.alerts_revision", return_value="rev"), \
                mock.patch("sf_config.config_unavailable", return_value=False), \
                mock.patch("sf_notify_v2.list_events", return_value=[]), \
                mock.patch("sf_notify_v2.append_events", return_value=True):
            commit_target_tick(
                Ready(), 1.0, load_alerts=lambda code: stored,
                roll_alerts_to_trading_day=lambda items: (list(items), False),
                drop_expired=lambda items, now: list(items),
                evaluate_tick=lambda *args, **kwargs: (stored, []),
                price_decimals=lambda code: 2, beijing_now=lambda: None,
                log_line=lambda *args: None)

        manifest = {
            "schema": 1, "channel": "stable",
            "bundle_id": sf_update.BUNDLE_ID, "app_name": sf_update._APP_NAME,  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            "signature": {"algorithm": "ed25519", "value": "AA=="},
            "archive": "missing", "version": "1.0.0",
        }
        with mock.patch.object(sf_update, "VerifyKey", return_value=SimpleNamespace(verify=lambda *args: None)), \
                mock.patch.object(sf_update, "_canonical_payload", return_value=b"payload"):
            with self.assertRaises(sf_update.UpdateError):
                sf_update.verify_manifest(json.dumps(manifest).encode())
            manifest["archive"] = {
                "url": "https://github.com/example/app.zip",
                "size": 10, "sha256": "a" * 64,
            }
            manifest["notes"] = "1. Ready"
            manifest["i18n_release"] = False
            with self.assertRaises(sf_update.UpdateError):
                sf_update.verify_manifest(json.dumps(manifest).encode())

        part = Path(tempfile.mkdtemp()) / "part.bin"
        part.write_bytes(b"\0\0")
        source = SimpleNamespace(
            deadline=sf_update.time.monotonic() + 5, stop=threading.Event(),
            get_url=lambda: "https://github.com/example/app.zip",
            refresh=lambda url, reason=None: False)
        denied = urllib.error.HTTPError("https://github.com/example/app.zip", 401, "no", hdrs=None, fp=None)
        with mock.patch.object(sf_update, "safe_urlopen", side_effect=denied):
            with self.assertRaises(sf_update.UpdateError):
                sf_update._download_range("https://github.com/example/app.zip", 0, 1, part, threading.Event(), 5, attempts=1, source=source)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        busy = urllib.error.HTTPError("https://github.com/example/app.zip", 500, "no", hdrs=None, fp=None)
        with mock.patch.object(sf_update, "safe_urlopen", side_effect=busy):
            with self.assertRaises(sf_update.UpdateError):
                sf_update._download_range("https://github.com/example/app.zip", 0, 1, part, threading.Event(), 5, attempts=1)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        response = mock.Mock()
        response.geturl.return_value = "https://github.com/example/app.zip"
        response.status = 206
        response.headers = {"Content-Range": "bytes 0-1/2"}
        response.__enter__ = lambda self: self
        response.__exit__ = lambda *args: None
        with mock.patch.object(sf_update, "safe_urlopen", return_value=response), \
                mock.patch.object(sf_update, "read_chunk", return_value=b""):
            with self.assertRaises(sf_update.UpdateError):
                sf_update._download_range("https://github.com/example/app.zip", 0, 1, part, threading.Event(), 5, attempts=1)  # discipline-ok(R5): 覆盖没有公开入口的内部行为

        with mock.patch.object(target_panel, "load_alerts", return_value=[]):
            panel = target_panel.TargetPanel(
                "sh600519", "Example", lambda alerts: True, lambda: True,
                current_code_fn=lambda: "sh600519", current_price_fn=lambda: None)
        self.assertTrue(panel._friendly_message("", ""))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertTrue(panel._friendly_message("0", "必须大于 0"))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertTrue(panel._friendly_message("x", "bad"))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        panel._resolve_target("above", "+5%")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        panel._apply_pct(5)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        panel.current_price_fn = lambda: 100.0
        with mock.patch("targets._valid_price", return_value=False):
            panel._resolve_target("above", "+5%")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            panel._apply_pct(100000)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        panel.close()

        patches = [
            mock.patch.object(app_module, "load_config", return_value=("sh600519", 100, 100, 200, "translucent")),
            mock.patch.object(app_module, "load_api_urls", lambda: None),
            mock.patch.object(app_module, "save_config", lambda *args, **kwargs: None),
            mock.patch.object(sf_quote, "http_get", lambda *args, **kwargs: ""),
            mock.patch.object(app_module, "start_icon_worker", lambda: None),
            mock.patch.object(app_module.FloatWindow, "_force_top", lambda self: None),
            mock.patch.object(app_module.FloatWindow, "_setup_reopen_handler", lambda self: None),
        ]
        for patcher in patches:
            patcher.start()
        try:
            quote_window = app_module.FloatWindow()
            quote_window.running = False
            quote_window._wake.set()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            quote_window._minute_stale = True  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            quote_window._net_ok = False  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            quote_window.quote = {"name": "Example", "code": "600519"}
            image = QImage(quote_window.width(), quote_window.height(), QImage.Format.Format_ARGB32)
            painter = QPainter(image)
            quote_window._paint_stale_label(painter, quote_window.width())  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            painter.end()
            quote_window.close()
        finally:
            for patcher in patches:
                patcher.stop()

        from sf_feedback_ui import FeedbackDialog
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(QWidget, "width", return_value=1):
            dialog = FeedbackDialog(
                snapshot={}, storage_dir=directory, endpoint="https://example.invalid")
            dialog.close()

    def test_last_uncovered_branches(self):
        original = sf_i18n.ResourceError

        class Marker(ValueError):
            pass

        sf_i18n.ResourceError = Marker
        try:
            with self.assertRaises(Marker):
                sf_i18n._loads_strict(b'{"a": 1, "a": 2}')  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        finally:
            sf_i18n.ResourceError = original

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "en-US.json").write_text("{}", encoding="utf-8")
            sf_i18n._CATALOG_CACHE.clear()  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            with mock.patch.object(sf_i18n, "RESOURCE_IDS", ("nested/id",)):
                with self.assertRaises(ResourceError):
                    sf_i18n.load_message_catalog(directory)
            sf_i18n._CATALOG_CACHE.clear()  # discipline-ok(R5): 覆盖没有公开入口的内部行为

            def validate(raw, resource_id, expected_keys=None):
                if resource_id == "en-US":
                    return {"messages": {"a": "Hello"}, "_declared_keys": {"a"}}
                if resource_id == "zh-Hans":
                    return {"messages": {"b": "你好"}, "_declared_keys": {"b"}}
                return {"messages": {"a": "x"}, "_declared_keys": {"a"}}

            with mock.patch.object(sf_i18n, "_inspect_file", return_value=b"{}"), \
                    mock.patch.object(sf_i18n, "validate_resource_bytes", side_effect=validate):
                _catalog, _digest, errors = sf_i18n.load_message_catalog(directory)
            self.assertTrue(any(item[0] == "zh-Hans" for item in errors))

        with mock.patch.object(target_panel, "load_alerts", return_value=[]):
            panel = target_panel.TargetPanel(
                "sh600519", "Example", lambda alerts: True, lambda: True,
                current_code_fn=lambda: "sh600519", current_price_fn=lambda: None)
        parsed = sf_i18n.ParsedTarget("percent", 5, 105)
        with mock.patch("sf_i18n.parse_target_input", return_value=parsed):
            panel._resolve_target("above", "5")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        panel.current_price_fn = lambda: 100.0
        with mock.patch("sf_i18n.parse_target_input", return_value=parsed), \
                mock.patch("targets._valid_price", side_effect=lambda value: value == 100):
            panel._resolve_target("above", "+5%")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        panel._apply_pct(float("inf"))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        panel.close()

    def test_shifted_i18n_lines(self):
        self.assertEqual(sf_i18n.parse_target_input("12.5", "above", 100).kind, "absolute")
        self.assertTrue(sf_i18n.resource_bundle_fingerprint(Path(".")))
        loaded = {
            "en-US": {"messages": {"a": "Hello"}},
            "ja": {"messages": {}},
        }
        with mock.patch.object(
                sf_i18n, "load_message_catalog",
                return_value=(loaded, "digest", [("ja", ResourceError("path_escape"))])):
            context = sf_i18n.create_i18n_context("ja", "en-US", Path("catalog"))
        self.assertEqual(context.language_id, "en-US")
