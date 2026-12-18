"""All custom-painted commands have system-visible action equivalents."""
from unittest import mock

from PyQt6.QtWidgets import QWidget
from sf_macos_menu import install_window_actions
from stock_float_window import FloatWindow
from tests._base import SFCase


class Host(QWidget):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.blocked = False

    def _is_btn_disabled(self, name):
        return self.blocked

    def _show_btn_blocked_feedback(self, name):
        self.calls.append(("blocked", name))

    def _trigger_top_button(self, name):
        self.calls.append(("button", name))

    def _force_fetch(self):
        self.calls.append(("refresh",))

    def refresh_quote_from_menu(self):
        self._force_fetch()

    def _restore_window(self):
        self.calls.append(("restore",))

    def restore_window_from_menu(self):
        self._restore_window()

    def _check_updates_background(self, manual=False):
        self.calls.append(("update", manual))

    def check_updates_from_menu(self):
        self._check_updates_background(manual=True)

    def _export_diagnostics(self, background=False):
        self.calls.append(("diagnostics", background))

    def export_diagnostics_from_menu(self):
        self._export_diagnostics(background=True)

    def quit(self):
        self.calls.append(("quit",))


class MacActionsQualityTests(SFCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.ensure_qapp()

    def test_actions_use_existing_commands_and_preserve_mutual_exclusion(self):
        host = Host()
        self.track_widget(host)
        actions, bar = install_window_actions(host)
        self.assertIsNone(bar)
        actions["replace"].trigger()
        host.blocked = True
        actions["targets"].trigger()
        actions["diagnostics"].trigger()
        self.assertEqual(host.calls, [("button", "edit"), ("blocked", "bell"), ("diagnostics", True)])
        self.assertFalse(actions["replace"].shortcut().isEmpty())

    def test_native_business_edit_window_help_menu_order(self):
        host = Host()
        self.track_widget(host)
        actions, bar = install_window_actions(host, native_menu=True)
        self.assertEqual([action.text() for action in bar.actions()], ["Symbol", "Edit", "Window", "Help"])
        self.assertEqual(actions["quit"].menuRole().name, "QuitRole")

    def test_public_menu_entries_delegate_to_the_existing_commands(self):
        calls = []

        class Bare(FloatWindow):
            def __init__(self):
                pass

        with mock.patch.object(FloatWindow, "_restore_window", lambda self: calls.append("restore")), \
                mock.patch.object(FloatWindow, "_check_updates_background",
                                  lambda self, manual=False: calls.append(("update", manual))), \
                mock.patch.object(FloatWindow, "_export_diagnostics",
                                  lambda self, background=False: calls.append(("diag", background))):
            bare = Bare()
            bare.restore_window_from_menu()
            bare.check_updates_from_menu()
            bare.export_diagnostics_from_menu()
        self.assertEqual(calls, ["restore", ("update", True), ("diag", True)])
