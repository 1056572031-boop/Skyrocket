"""Native menu and keyboard actions for the otherwise custom-painted window."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import QApplication, QMenuBar


def install_window_actions(owner, native_menu=False):
    def top_button(name):
        if name in ("edit", "bell") and owner._is_btn_disabled(name):
            owner._show_btn_blocked_feedback(name)
            return
        owner._trigger_top_button(name)

    def edit(command):
        widget = QApplication.focusWidget()
        callback = getattr(widget, command, None)
        if callable(callback):
            callback()

    from sf_i18n import i18n_text
    commands = (
        ("replace", i18n_text(owner, "menu.replace_symbol"), "Ctrl+E", lambda: top_button("edit")),
        ("targets", i18n_text(owner, "menu.price_alert"), "Ctrl+T", lambda: top_button("bell")),
        ("refresh", i18n_text(owner, "menu.refresh_quote"), "Ctrl+R", owner.refresh_quote_from_menu),
        ("minimize", i18n_text(owner, "menu.collapse_dock"), "Ctrl+W", lambda: top_button("min")),
        ("restore", i18n_text(owner, "menu.show_window"), "", owner.restore_window_from_menu),
        ("update", i18n_text(owner, "menu.check_update"), "", owner.check_updates_from_menu),
        ("diagnostics", i18n_text(owner, "menu.export_diagnostics"), "Ctrl+Shift+D",
         owner.export_diagnostics_from_menu),
        ("quit", i18n_text(owner, "menu.quit"), "Ctrl+Q", owner.quit),
        ("cut", i18n_text(owner, "menu.cut"), QKeySequence.StandardKey.Cut, lambda: edit("cut")),
        ("copy", i18n_text(owner, "menu.copy"), QKeySequence.StandardKey.Copy, lambda: edit("copy")),
        ("paste", i18n_text(owner, "menu.paste"), QKeySequence.StandardKey.Paste, lambda: edit("paste")),
        ("select_all", i18n_text(owner, "menu.select_all"), QKeySequence.StandardKey.SelectAll,
         lambda: edit("selectAll")),
    )
    actions = {}
    for key, title, shortcut, callback in commands:
        action = QAction(title, owner)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.triggered.connect(callback)
        owner.addAction(action)
        actions[key] = action
    actions["quit"].setMenuRole(QAction.MenuRole.QuitRole)
    if not native_menu:
        return actions, None
    bar = QMenuBar(owner)
    bar.setNativeMenuBar(True)
    for title, keys in ((i18n_text(owner, "menu.symbol"), ("replace", "targets", "refresh")),
                        (i18n_text(owner, "menu.edit"), ("cut", "copy", "paste", "select_all")),
                        (i18n_text(owner, "menu.window"), ("minimize", "restore", "quit")),
                        (i18n_text(owner, "menu.help"), ("update", "diagnostics"))):
        menu = bar.addMenu(title)
        for key in keys:
            menu.addAction(actions[key])  # type: ignore[union-attr]
    return actions, bar
