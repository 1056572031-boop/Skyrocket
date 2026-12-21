import threading
from unittest import main

from sf_quote_runtime import QuoteRuntimeController

try:
    from _base import SFCase, wait_for
except ImportError:
    from tests._base import SFCase, wait_for


class TestQuoteRuntime(SFCase):
    def test_start_owns_both_worker_threads(self):
        calls = []
        runtime = QuoteRuntimeController()
        runtime.start(lambda: calls.append("quote"), lambda: calls.append("minute"))
        self.assertTrue(wait_for(lambda: len(calls) == 2))
        self.assertEqual(runtime.diagnostics(), {"quote_alive": False, "minute_alive": False,
                                                  "stop_requested": False})

    def test_stop_requests_workers_and_waits_for_them(self):
        release = threading.Event()
        started = threading.Event()

        def worker():
            started.set()
            release.wait(timeout=2)

        runtime = QuoteRuntimeController()
        runtime.start(worker, worker)
        self.assertTrue(wait_for(started.is_set))
        self.assertFalse(runtime.stop(timeout=0.01))
        self.assertTrue(runtime.diagnostics()["stop_requested"])
        release.set()
        self.assertTrue(runtime.stop(timeout=1))
        self.assertFalse(runtime.diagnostics()["quote_alive"])
        self.assertFalse(runtime.diagnostics()["minute_alive"])

    def test_thread_slots_can_be_replaced_after_recovery(self):
        runtime = QuoteRuntimeController()
        quote = threading.Thread(target=lambda: None)
        minute = threading.Thread(target=lambda: None)
        runtime.replace_quote(quote)
        runtime.replace_minute(minute)
        self.assertEqual(runtime.threads(), (quote, minute))


if __name__ == "__main__":
    main()
