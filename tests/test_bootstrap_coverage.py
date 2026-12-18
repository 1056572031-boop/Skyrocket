# -*- coding: utf-8 -*-
"""补启动位置守卫里标题不含 Skyrocket 时的兜底。不弹真窗口。"""
import os
import tempfile
import unittest
from unittest.mock import patch

import sf_bootstrap
import sf_i18n
from tests._base import SFCase


class _Calls:
    def __init__(self):
        self.argvs = []

    def run(self, argv, **kwargs):
        self.argvs.append(list(argv))
        return None


class BootstrapTitleFallbackTests(SFCase):
    def test_title_without_skyrocket_uses_the_english_fallback(self):
        def startup_context(*, frozen=True):
            return object(), None

        def message(_context, key, **variables):
            if key == "bootstrap.wrong_location_title":
                return "Launch location is wrong"
            if key == "bootstrap.temp_copy_message":
                return "temporary copy: %s" % variables.get("path", "")
            return key

        calls = _Calls()
        with tempfile.TemporaryDirectory(prefix="sf_bootstrap_cov_") as folder:
            exe = os.path.join(folder, "Skyrocket.app", "Contents", "MacOS", "Skyrocket")
            with patch.object(sf_i18n, "startup_context", startup_context), \
                    patch.object(sf_i18n, "message", message), \
                    patch.object(sf_bootstrap.subprocess, "run", calls.run), \
                    patch.object(sf_bootstrap.sys, "frozen", True, create=True), \
                    patch.object(sf_bootstrap.sys, "executable", exe), \
                    patch.dict(os.environ, {"SF_ALLOW_TEMP_LAUNCH": ""}):
                with self.assertRaises(SystemExit) as raised:
                    sf_bootstrap.guard_temporary_launch()
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(len(calls.argvs), 1)
        script = calls.argvs[0][2]
        self.assertIn('display alert "Skyrocket: Wrong launch location"', script)
        self.assertNotIn("Launch location is wrong", script)


if __name__ == "__main__":
    unittest.main()
