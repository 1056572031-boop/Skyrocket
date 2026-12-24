# -*- coding: utf-8 -*-
"""真 cocoa：菜单退出 / Dock 退出会问 applicationShouldTerminate:。

产品用转发代理换掉了 Qt 的应用委托。AppKit 先问 respondsToSelector:，
回答 NO 就直接 exit()，aboutToQuit 不会发出，会话账本停在 frame_ready，
下次启动被当成「上次没有正常结束」。

本进程只做这一件事：装上产品代理，弹出一个屏幕外的小窗，再走
NSApplication.terminate_。正常结束只写在 aboutToQuit 里——和生产环境
一样，不在代理里提前记账。父用例读账本相位，不看退出码：
有缺陷时进程也是被 exit() 带走的，退出码同样是 0。
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["QT_QPA_PLATFORM"] = "cocoa"
os.environ["SF_LOG_PATH"] = os.path.join(tempfile.gettempdir(), "sf-quit-forward.log")

LEDGER = sys.argv[1] if len(sys.argv) > 1 else ""


def _marker(key, value):
    print("%s=%s" % (key, value), flush=True)


def main():
    if not LEDGER:
        _marker("error", "missing ledger path")
        return 2
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QWidget
    from AppKit import NSApp
    import sf_logging
    from sf_run_session import RuntimeSessionLedger

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    ledger = RuntimeSessionLedger(LEDGER)
    ledger.begin(app_version="quit-forward", bundle_id="quit-forward")
    current = ledger.current()
    session_id = current["session_id"] if isinstance(current, dict) else ""
    if not session_id:
        _marker("error", "no session")
        return 2
    ledger.mark_frame_ready(session_id)

    window = QWidget()
    window.resize(40, 40)
    window.move(-12000, -12000)
    window.show()

    cls = sf_logging._ensure_reopen_class()  # discipline-ok(R5): 代理类没有公开工厂，退出链测的就是它
    if cls is None:
        _marker("error", "no delegate class")
        return 2
    proxy = cls.alloc().init()
    orig = NSApp.delegate()
    proxy._orig = orig  # discipline-ok(R5): 产品同样把 Qt 原委托放在这个字段上
    selector = "applicationShouldTerminate:"
    _marker("orig_responds", bool(orig.respondsToSelector_(selector)))
    _marker("proxy_responds", bool(proxy.respondsToSelector_(selector)))
    NSApp.setDelegate_(proxy)

    def _on_quit():
        _marker("about_to_quit", "1")
        ledger.mark_clean_exit(session_id)
        phase = ledger.current()["phase"]
        _marker("phase_in_quit", phase)

    app.aboutToQuit.connect(_on_quit)

    def _go():
        _marker("terminating", "1")
        NSApp.terminate_(None)
        _marker("terminate_returned", "1")

    QTimer.singleShot(300, _go)
    app.exec()
    _marker("exec_returned", "1")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        _marker("error", repr(exc))
        raise
