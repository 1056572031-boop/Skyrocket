# -*- coding: utf-8 -*-
"""一刷一种说法、更新只停在允许的下一步。"""

import os
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sf_constants import FG_DIM
from sf_i18n import i18n_text
from sf_quote_frame import LIVE, OFFLINE, STALE, WAITING, frame_for, quote_frame
from sf_update_phase import (
    ABANDONED, ALLOWED, CHECKING, DOWNLOADING, FAILED, IDLE, PHASES, WAITING as UPDATE_WAITING,
    allowed_next, move, phase_of, same_attempt,
)
from tests._base import SFCase


def _headline_was_drawn(headline, texts):
    """整句画出来，或画出来的是同一句被挤窄后的省略，都算标题说的是这句话。"""
    for text in texts:
        if headline in text:
            return True
        if "…" in text:
            stem = text.split("…", 1)[0]
            if len(stem) >= 8 and headline.startswith(stem):
                return True
    return False


class _Host:
    def __init__(self, **kw):
        self.quote = kw.get("quote")
        self._net_ok = kw.get("net_ok", True)
        self._quote_stale = kw.get("quote_stale", False)


class QuoteFrameTests(SFCase):
    def test_one_refresh_has_one_story(self):
        offline = quote_frame(net_ok=False, quote_stale=True, has_quote=True)
        self.assertEqual(offline.kind, OFFLINE)
        self.assertFalse(offline.price_looks_live)
        self.assertEqual(offline.headline_key, "error.network")

        stale = quote_frame(net_ok=True, quote_stale=True, has_quote=True)
        self.assertEqual(stale.kind, STALE)
        self.assertFalse(stale.price_looks_live)
        self.assertEqual(stale.headline_key, "error.quote_stale")
        self.assertNotEqual(stale.headline_key, offline.headline_key)

        waiting = quote_frame(net_ok=True, quote_stale=False, has_quote=False)
        self.assertEqual(waiting.kind, WAITING)
        self.assertFalse(waiting.price_looks_live)

        live = quote_frame(net_ok=True, quote_stale=False, has_quote=True)
        self.assertEqual(live.kind, LIVE)
        self.assertTrue(live.price_looks_live)
        self.assertIsNone(live.headline_key)

    def test_header_and_price_read_the_same_frame(self):
        host = _Host(quote={"name": "茅台"}, net_ok=False)
        frame = frame_for(host)
        self.assertEqual(frame.kind, OFFLINE)
        self.assertFalse(frame.price_looks_live)


class UpdatePhaseTests(SFCase):
    def test_each_phase_only_lists_real_next_steps(self):
        self.assertEqual(set(ALLOWED), set(PHASES))
        for phase in PHASES:
            nxt = allowed_next(phase)
            self.assertTrue(nxt)
            self.assertTrue(nxt <= set(PHASES))
            self.assertNotIn(phase, nxt)
            for step in nxt:
                self.assertEqual(move(phase, step), step)

    def test_illegal_jump_is_refused(self):
        with self.assertRaises(ValueError):
            allowed_next("no-such-phase")
        with self.assertRaises(ValueError):
            move(IDLE, FAILED)
        with self.assertRaises(ValueError):
            move(IDLE, ABANDONED)
        with self.assertRaises(ValueError):
            move(DOWNLOADING, CHECKING)

    def test_flags_collapse_to_one_phase(self):
        both = phase_of(type("H", (), {
            "_update_downloading": True,
            "_update_checking": True,
            "_update_transition_pending": True,
            "_update_ready_archive": None,
            "_update_pending": None,
            "_update_last_result": None,
        })())
        self.assertEqual(both, DOWNLOADING)

        stuck = phase_of(type("H", (), {
            "_update_downloading": False,
            "_update_checking": True,
            "_update_transition_pending": True,
            "_update_ready_archive": None,
            "_update_pending": None,
            "_update_last_result": {"outcome": "abandoned"},
        })())
        self.assertEqual(stuck, CHECKING)

        gave_up = phase_of(type("H", (), {
            "_update_downloading": False,
            "_update_checking": False,
            "_update_transition_pending": False,
            "_update_ready_archive": None,
            "_update_pending": None,
            "_update_last_result": {"outcome": "abandoned"},
        })())
        self.assertEqual(gave_up, ABANDONED)

        failed = phase_of(type("H", (), {
            "_update_downloading": False,
            "_update_checking": False,
            "_update_transition_pending": False,
            "_update_ready_archive": None,
            "_update_pending": object(),
            "_update_last_result": {"outcome": "error"},
        })())
        self.assertEqual(failed, FAILED)

        waiting = phase_of(type("H", (), {
            "_update_downloading": False,
            "_update_checking": False,
            "_update_transition_pending": False,
            "_update_ready_archive": "/tmp/x.zip",
            "_update_pending": object(),
            "_update_last_result": {"outcome": "new"},
        })())
        self.assertEqual(waiting, UPDATE_WAITING)

    def test_idle_when_nothing_is_happening(self):
        self.assertEqual(phase_of(type("H", (), {})()), IDLE)

    def test_old_reply_does_not_count(self):
        current = object()
        self.assertFalse(same_attempt(current, object()))
        self.assertTrue(same_attempt(current, current))
        self.assertFalse(same_attempt(current, None))
        self.assertTrue(same_attempt(None, None))


class StaleCheckNamesTheExit(SFCase):
    def test_timed_out_check_is_abandoned_before_the_next_try(self):
        from sf_constants import UPDATE_CHECK_STALE_SEC
        from stock_float_window import FloatWindow

        fake = type("Fake", (), {
            "_threads_stopped": False,
            "_update_checking": True,
            "_update_downloading": False,
            "_update_transition_pending": True,
            "_update_pending": None,
            "_update_check_dialog": None,
            "_update_manual_wait": False,
            "_update_check_aborted": False,
            "_update_last_check_at": time.time() - UPDATE_CHECK_STALE_SEC - 1,
            "_update_check_stale": FloatWindow._update_check_stale,  # discipline-ok(R5): 过期判定没有公开入口，只能绑产品方法
            "_update_stale_resets": 0,
            "_update_last_result": {"outcome": "new"},
            "_dispose_update_dialog": lambda self, dialog: None,
            "_show_checking_dialog": lambda self: None,
        })()

        class _Thread:
            def __init__(self, *args, **kwargs):
                del args, kwargs

            def start(self):
                return None

        with patch("stock_float_window.threading.Thread", _Thread):
            FloatWindow._check_updates_background(fake, manual=True)  # discipline-ok(R5): 被测就是这条私有检查入口
        self.assertEqual(fake._update_last_result["outcome"], "abandoned")  # discipline-ok(R5): 放弃记号只写在这个结果字段上
        self.assertEqual(phase_of(fake), CHECKING)


class PaintSharesOneStory(SFCase):
    """标题和价格必须出自同一次绘制，不能各说各的。"""

    def setUp(self):
        super().setUp()
        from tests.test_render import TestRenderBase
        TestRenderBase.setUpClass()
        self._render = TestRenderBase()
        self._render.setUp()

    def tearDown(self):
        self._render.tearDown()
        super().tearDown()

    def _paint(self, **flags):
        from PyQt6.QtGui import QPainter
        from tests.test_render import QUOTE_NORMAL
        win = self._render.win
        quote = dict(QUOTE_NORMAL)
        quote["pct"] = "1.23"
        quote["change"] = "4.90"
        win._apply_quote(quote)  # discipline-ok(R5): 注入行情只有这条私有入口
        win._flash_drop_on = False  # discipline-ok(R5): 闪烁开关没有公开入口，必须关掉才看得出暗色
        win._price_flash_on = False  # discipline-ok(R5): 破位闪烁同样没有公开入口
        for name, value in flags.items():
            setattr(win, name, value)
        colors = []
        texts = []
        real_roll = type(win)._draw_roll_text  # discipline-ok(R5): 要记下价格真正用的颜色，只能包住绘制方法
        real_draw = QPainter.drawText

        def roll(self_, p, rect, s, font, color, align_bottom=False, roll_key="text",
                 pct_small_font=None):
            if roll_key == "price":
                colors.append(color.name().lower())
            return real_roll(self_, p, rect, s, font, color, align_bottom=align_bottom,
                             roll_key=roll_key, pct_small_font=pct_small_font)

        def draw(self_, *args, **kwargs):
            real_draw(self_, *args, **kwargs)
            for arg in args:
                if isinstance(arg, str):
                    texts.append(arg)

        with patch.object(type(win), "_draw_roll_text", roll), \
                patch.object(QPainter, "drawText", draw):
            win._need_redraw = True  # discipline-ok(R5): 强制重绘标记没有公开入口
            frame = win.grab()
        self.assertFalse(frame.isNull())
        return colors, texts

    def test_offline_header_and_price_agree(self):
        colors, texts = self._paint(_net_ok=False, _quote_stale=True)
        headline = i18n_text(self._render.win, "error.network")
        self.assertTrue(any(headline in text for text in texts), texts)
        self.assertTrue(colors, "断网时价格必须仍然画出来")
        self.assertTrue(all(color == FG_DIM.name().lower() for color in colors), colors)
        self.assertFalse(frame_for(self._render.win).price_looks_live)

    def test_stale_header_and_price_agree(self):
        colors, texts = self._paint(_net_ok=True, _quote_stale=True)
        headline = i18n_text(self._render.win, "error.quote_stale")
        self.assertNotEqual(headline, i18n_text(self._render.win, "error.network"))
        self.assertTrue(_headline_was_drawn(headline, texts), texts)
        self.assertTrue(colors)
        self.assertTrue(all(color == FG_DIM.name().lower() for color in colors), colors)
        self.assertEqual(frame_for(self._render.win).kind, "stale")


if __name__ == "__main__":
    unittest.main()
