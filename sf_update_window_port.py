"""更新弹窗、下载交接和清单重试。

这些动作原先写在主窗口文件里。主窗口现在只提供打开、关闭、安装和退出。
版本号、暂存目录和旧流程单例到用到时再向主窗口取，测试打在主窗口上的补丁仍然有效。
"""

import inspect
import os
import threading
import time
from pathlib import Path

from sf_update_cache import UpdateCache
from sf_update_controller import UpdateController
from sf_update_flow import UpdateFlowController


def _window():
    """主窗口模块。延后导入，避免两边在导入时互相卡住。"""
    import stock_float_window as window_module
    return window_module


def _ensure_update_controller(target):
    """给真实窗口和旧式替身提供同一个更新后台边界。"""
    controller = getattr(target, "_update_controller", None)
    if controller is not None:
        return controller
    enqueue = getattr(target, "_q_put", lambda _message: None)
    controller = UpdateController(enqueue, _window()._bundle_version)
    target._update_controller = controller
    return controller


def _call_with_optional_token(method, *args, token=None):
    """Select legacy signatures before calling; never retry an executed operation."""
    try:
        signature = inspect.signature(method)
    except (TypeError, ValueError):
        # Unknown callables use the current contract once; failures stay visible.
        return method(*args, token)
    try:
        signature.bind(*args, token)
    except TypeError:
        signature.bind(*args)
        return method(*args)
    return method(*args, token)


class _UpdateWindowControls:
    """Narrow lifecycle controls that the update flow needs from its window."""

    def __init__(self, target):
        self._target = target

    def controller(self):
        return self._target.update_controller()

    def download_started(self, cancel_event, prompt_when_ready, show_progress, token=None):
        return _call_with_optional_token(self._target.begin_update_download,
                                         cancel_event, prompt_when_ready, show_progress, token=token)

    def download_finished(self, update, archive, error, record, token=None):
        return _call_with_optional_token(self._target.finish_update_download,
                                         update, archive, error, record, token=token)

    def finish_update_check(self, manual):
        return self._target.finish_update_check(manual, consume_abort=True)

    def record_download(self, details):
        return self._target.record_update_download(details)

    def dispose_dialog(self, dialog):
        return self._target.dispose_update_dialog(dialog)

    def current_prompt_dialog(self):
        return self._target.current_update_prompt_dialog()

    def anchor_dialog(self):
        return self._target.anchor_update_dialog_screen()

    def set_prompt_dialog(self, dialog):
        return self._target.set_update_prompt_dialog(dialog)

    def queue(self, item):
        return self._target.queue_update_message(item)

    def show_message(self, title, body):
        return self._target._show_update_message(title, body)

    def show_checking(self):
        return self._target.show_checking_dialog()

    def install(self, update, archive):
        return self._target.install_update(update, archive)

    def quit(self):
        return self._target.quit()


class _UpdateFlowPort:
    """把真实窗口的生命周期/UI动作装配到强制更新流程。"""

    def __init__(self, owner):
        self._owner = owner
        self._controls = _UpdateWindowControls(owner)
        self._controller = self._controls.controller()
        try:
            self._cache: UpdateCache | None = UpdateCache(Path(_window().UPDATE_STAGING_DIR))
        except Exception as exc:
            self._cache = None
            _window().log_swallow("stock_float_window.update_cache_init", exc)
        self._flow = UpdateFlowController(port=self, cache=self._cache,
                                           log=lambda *args: _window().log_line(*args),
                                           swallow=lambda *args: _window().log_swallow(*args))
        self._cancel_event = None
        self._check_token = None
        self._manifest_retry_scheduled = False
        self._manifest_retry_attempts = 0
        self._stopped = False
        self._prompt_token = None

    def invalidate_prompt(self):
        self._prompt_token = None

    @property
    def flow(self):
        return self._flow

    @property
    def cache(self):
        return self._cache


    def accept_legacy_manifest(self, update):
        """在缓存锁下拒绝已经迁移到现代协议后的旧清单。"""
        if self._cache is None:
            raise RuntimeError("更新缓存不可用，无法验证协议降级")
        with self._cache.write_lock():
            return self._cache.accept_manifest_identity(update)

    def finish_update_check(self, manual):
        return self._controls.finish_update_check(manual)

    def handle_modern_check_result(self, update, manual, *, aborted=False):
        manual = self.finish_update_check(manual)
        _window()._UPDATE_FLOW.record_checked(self._owner, manual, update, None)
        if aborted:
            return False
        return self._flow.on_manifest_verified(update, automatic=not manual)

    def get_local_version(self):
        return _window()._bundle_version()

    def get_local_sequence(self):
        try:
            import plistlib
            plist = os.path.abspath(os.path.join(os.path.dirname(_window().sys.executable), '..', 'Info.plist'))
            if os.path.exists(plist):
                with open(plist, 'rb') as f:
                    sequence = plistlib.load(f).get('SkyrocketReleaseSequence')
                if type(sequence) is int and sequence > 0:
                    return sequence
        except Exception as exc:
            _window().log_swallow("sf_update_window_port.get_local_sequence", exc)
        return _window().RELEASE_SEQUENCE

    def start_download(self, update, *, prompt_when_ready, show_progress, token=None):
        self._cancel_event = threading.Event()
        cancel_event = self._cancel_event
        try:
            self._controls.download_started(
                cancel_event, prompt_when_ready, show_progress, token)
            started = _call_with_optional_token(self._controller.download, update, cancel_event, token=token)
            if started is False:
                raise RuntimeError("更新下载未能启动")
        except Exception as exc:
            cancel_event.set()
            if token is not None:
                try:
                    self._controller.cancel_download(update, token=token)
                except Exception as cleanup_exc:
                    _window().log_swallow("stock_float_window.update_start_cancel", cleanup_exc)
                try:
                    self._controls.download_finished(update, None, exc, self._record_download, token)
                except Exception as cleanup_exc:
                    _window().log_swallow("stock_float_window.update_start_cleanup", cleanup_exc)
            if self._cancel_event is cancel_event:
                self._cancel_event = None
            raise

    def on_download_finished(self, update, archive, error, token=None):
        current = self._flow.accepts_download_terminal(update, token)
        try:
            self._controls.download_finished(update, archive, error, self._record_download, token)
        except Exception as exc:
            _window().log_swallow("stock_float_window.update_terminal_cleanup", exc)
        if not current:
            return False
        return self._flow.on_download_finished(update, archive, error, token)

    def _record_download(self, update, archive, error, background):
        try:
            import sf_update
            cancelled = isinstance(error, sf_update.UpdateCancelled)
            fatal = isinstance(error, sf_update.UpdateFatal)
        except Exception as exc:
            cancelled = fatal = False
            _window().log_swallow("stock_float_window.update_download_classify", exc)
        try:
            self._controls.record_download({
                "outcome": ("ok" if error is None else
                            ("cancelled" if cancelled else "failed")),
                "fatal": bool(fatal),
                "error_type": type(error).__name__ if error is not None else "",
                "error": str(error)[:200] if error is not None else "",
                "version": str(getattr(update, "version", "") or ""),
                "silent": bool(background),
                "at": time.time(),
            })
        except Exception as exc:
            _window().log_swallow("stock_float_window.update_last_download", exc)

    def cancel_download(self, update=None, *, token=None):
        return self._controller.cancel_download(update, token=token)

    def stop(self):
        self._stopped = True
        self.invalidate_prompt()
        self._flow.cancel_download()
        self._controller.stop()

    def prompt_update(self, update, *, kind, generation=None, identity=None):
        if kind in ("force_pending", "force_ready"):
            self._show_forced_prompt(update, kind, generation=generation, identity=identity)
        else:
            self._show_ported_update_prompt(update, kind, generation=generation, identity=identity)

    def _show_ported_update_prompt(self, update, kind, *, generation=None, identity=None):
        import sf_system_alert
        from sf_i18n import i18n_text
        owner = getattr(self, "_owner", None)
        self._controls.dispose_dialog(self._controls.current_prompt_dialog())
        prompt_token = object()
        self._prompt_token = prompt_token
        notes = _localized_notes(owner, update)
        ready = kind == "ready"
        rollback = kind == "rollback"
        stage = getattr(update, "stage", "stable")
        if rollback:
            buttons = (_action_button(owner, "update.rollback.decline", "update.dont_roll_back"),
                       _action_button(owner, "update.rollback", "update.roll_back"))
            channel = i18n_text(owner, "update.beta_label") if stage == "beta" else ""
            headline = i18n_text(owner, "update.rollback_available", channel=channel, version=update.version)
        elif ready:
            buttons = (_action_button(owner, "update.not_now", "update.not_now"),
                       _action_button(owner, "update.restart", "update.restart"))
            headline = i18n_text(owner, "update.found_beta" if stage == "beta" else "update.found_release",
                                 version=update.version)
        else:
            buttons = (_action_button(owner, "update.not_now", "update.not_now"),
                       _action_button(owner, "update.now", "update.update_now"))
            headline = i18n_text(owner, "update.found_beta" if stage == "beta" else "update.found_release",
                                 version=update.version)
        self._controls.anchor_dialog()
        dialog = sf_system_alert.show_alert(
            title=i18n_text(owner, "update.title"), text="%s\n\n%s" % (headline, notes),
            message=headline, info=notes,
            buttons=buttons, default=buttons[1], cancel=buttons[0],
            icon_path=sf_system_alert.bundled_icon_path(),
            on_result=lambda button: self._controls.queue(
                ("update_prompt_answer", (button, generation, identity, prompt_token))))
        self._controls.set_prompt_dialog(dialog)



    def _quitting_flag(self):
        """优先问公开方法。旧替身没有这个方法时，保留原来的标记判断。"""
        owner = getattr(self, "_owner", None)
        if owner is None:
            return False
        method = getattr(type(owner), "is_quitting", None)
        if callable(method):
            return bool(method(owner))
        return getattr(owner, "_quitting", False)

    def schedule_manifest_retry(self):
        if not self._manifest_retry_scheduled and not self._stopped and not self._quitting_flag():
            if self._manifest_retry_attempts >= 10:
                from sf_i18n import i18n_text
                self._controls.show_message(i18n_text(self, "update.check_failed_title"),
                                            i18n_text(self, "update.cache_busy"))
                return
            self._manifest_retry_attempts += 1
            self._manifest_retry_scheduled = True
            _window().QTimer.singleShot(1000, self._retry_pending_manifest)

    def _retry_pending_manifest(self):
        self._manifest_retry_scheduled = False
        if not self._stopped and not self._quitting_flag():
            result = self._flow.retry_pending_manifest()
            if result is not None:
                self._manifest_retry_attempts = 0

    def show_download_progress(self):
        self._flow.progress_revealed()
        self._owner.show_background_download_progress()

    def show_update_message(self, title, body):
        self._controls.show_message(title, body)

    def install_update(self, update, archive):
        return self._controls.install(update, archive)

    def accepts_check(self, token):
        from sf_update_phase import same_attempt
        return same_attempt(self._check_token, token)

    def accepts_progress(self, token):
        active = self._flow.download_token
        if active is None:
            cancel = getattr(self._owner, "_update_cancel", None)
            if cancel is not None and cancel.is_set():
                return False
            active = getattr(self._owner, "_update_download_token", None)
        return token is active

    def request_check(self, manual, token=None):
        if manual:
            self._manifest_retry_attempts = 0
        self._check_token = token if token is not None else object()
        _call_with_optional_token(self._controller.check, manual, token=self._check_token)

    def _show_forced_prompt(self, update, kind, *, generation=None, identity=None):
        import sf_system_alert
        from sf_i18n import i18n_text
        owner = getattr(self, "_owner", None)
        self._controls.dispose_dialog(self._controls.current_prompt_dialog())
        prompt_token = object()
        self._prompt_token = prompt_token
        notes = _localized_notes(owner, update)
        if kind == "force_pending":
            buttons = (_action_button(owner, "update.download", "update.start_download"),
                       _action_button(owner, "app.quit", "app.quit"))
        else:
            buttons = (_action_button(owner, "update.restart", "update.restart"),
                       _action_button(owner, "app.quit", "app.quit"))
        self._controls.anchor_dialog()
        label = i18n_text(owner, "update.beta_label") if getattr(update, "stage", "stable") == "beta" else i18n_text(owner, "update.version_label")
        headline = i18n_text(owner, "update.required_to_continue", channel=label, version=update.version)
        dialog = sf_system_alert.show_alert(
            title=i18n_text(owner, "update.title"), text="%s\n\n%s" % (headline, notes),
            message=headline,
            info=notes, buttons=buttons, default=buttons[0],
            icon_path=sf_system_alert.bundled_icon_path(),
            dismissible=False,
            on_result=lambda button: self._controls.queue(
                ("update_prompt_answer", (button, generation, identity, prompt_token))))
        self._controls.set_prompt_dialog(dialog)

    def handle_prompt_answer(self, answer):
        generation = identity = None
        if isinstance(answer, tuple):
            if len(answer) == 4:
                button, generation, identity, token = answer
                if token is not getattr(self, "_prompt_token", None) or token is None:
                    return False
                self.invalidate_prompt()
            elif len(answer) == 3:
                button, generation, identity = answer
            else:
                return False
        else:
            button = answer
        if getattr(self, "_stopped", False) or self._quitting_flag() is True:
            return False
        if (generation is not None and generation != self._flow.generation) or (
                identity is not None and not self._flow.is_current(identity=identity,
                                                                   generation=generation)):
            return False
        if button == "app.quit":
            self._controls.quit()
            return True
        if button in ("update.now", "update.rollback", "update.restart"):
            if button in ("update.now", "update.rollback"):
                return self._flow.start_download(prompt_when_ready=True, show_progress=True)
            return self._flow.install_ready()
        if button == "update.download":
            return self._flow.handle_force_action("update.download", identity=identity,
                                                 generation=generation)
        return False


def make_update_flow_port(owner):
    """公开装配入口，供主窗口和离屏契约测试共用。"""
    return _UpdateFlowPort(owner)


def _action_button(owner, action_id, key):
    """旧确认框仍由主窗口打开，按钮文案从这里取。"""
    from sf_i18n import i18n_text
    return (action_id, i18n_text(owner, key))


def _localized_notes(owner, update):
    """按当前语言取本次更新说明；没有译文时退回原来的编号正文。"""
    import sf_update
    mapping = getattr(update, "notes_by_locale", None)
    language = getattr(owner, "i18n", None)
    language_id = getattr(language, "language_id", "en-US")
    if isinstance(mapping, dict):
        return mapping.get(language_id) or mapping.get("en-US") or ""
    try:
        return sf_update.numbered_notes_for_display(
            getattr(update, "notes", ""), getattr(update, "version", ""))
    except sf_update.UpdateError:
        return ""


def _manifest_has_sequence(update):
    return getattr(update, "release_sequence", None) is not None


def route_update_check_result(port, manual, update, error, token, *, aborted, show_message,
                              checked, log_line, text, host):
    """判定一次检查回包走哪条路。主窗口只把队列里的结果交进来。

    带序号的清单走现代流程。现代流程还悬着待确认清单时，没有序号的旧清单只收口，
    不覆盖那份清单。其余旧清单先核对缓存，再沿用原来的弹窗和下载。
    """
    if port is not None and not port.accepts_check(token):
        return False
    if (port is not None and error is None and update is not None
            and _manifest_has_sequence(update)):
        return port.handle_modern_check_result(update, manual, aborted=aborted())
    if (port is not None and error is None and update is not None
            and not _manifest_has_sequence(update)
            and port._flow.has_pending_manifest is True):
        port.finish_update_check(manual)
        return False
    if (port is not None and error is None and update is not None
            and not _manifest_has_sequence(update)):
        try:
            if not port.accept_legacy_manifest(update):
                raise ValueError(text(host, "update.rejected_legacy_protocol"))
            import sf_update
            if not sf_update.is_newer(update.version, port.get_local_version()):
                update = None
        except Exception as exc:
            log_line("update legacy manifest rejected: %r" % (exc,), "WARNING")
            port._flow.clear_verified_session()
            manual = port.finish_update_check(manual)
            if manual:
                show_message(text(host, "update.check_failed_title"),
                             text(host, "update.check_unavailable"))
            return False
    if port is not None:
        port._flow.clear_verified_session()
    return checked(manual, update, error)
