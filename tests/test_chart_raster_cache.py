# -*- coding: utf-8 -*-
"""分时静态层位图：和直接绘制逐像素相同，且第二帧不再重画折线。"""
import math
import os
import sys
import tempfile
import unittest
from tests._base import SFCase
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication

import sf_quote
import sf_ui_render
import stock_float_window as appmod


def _quote(pre_close=403.50):
    return {
        "name": "贵州茅台", "code": "sh600519", "price": str(pre_close + 1.2),
        "pct": "0.30", "change": "1.20", "pre_close": str(pre_close),
        "high": str(pre_close + 2), "low": str(pre_close - 1),
        "volume": "12345", "limit_up": "443.85", "limit_down": "363.15",
    }


def _mk_pts(pre_close=403.50, n=240):
    times = [9 * 60 + 30 + i for i in range(120)] + [13 * 60 + i for i in range(120)]
    pts = []
    for i, tm in enumerate(times[:n]):
        price = pre_close * (1 + 0.02 * math.sin(i / 20.0))
        avg = pre_close * (1 + 0.01 * math.sin(i / 25.0))
        pts.append(("%02d%02d" % (tm // 60, tm % 60), price, avg, 1000 + i))
    return pts


class TestChartRasterCache(SFCase):  # discipline-ok(R7): 离屏对照，不走 SFCase
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._patches = [
            patch.object(appmod, "load_config", return_value=("sh600519", 100, 100, 420, "translucent")),
            patch.object(appmod, "load_api_urls", lambda: None),
            patch.object(appmod, "save_config", lambda *a, **k: None),
            patch.object(sf_quote, "http_get", lambda *a, **k: ""),
            patch.object(appmod, "start_icon_worker", lambda: None),
            patch.object(appmod.FloatWindow, "_force_top", lambda self: None),  # discipline-ok(R5): 避免测试里真的置顶
            patch.object(appmod.FloatWindow, "_setup_reopen_handler", lambda self: None),  # discipline-ok(R5): 避免装系统回调
            patch("PyQt6.QtWidgets.QMenu.popup", lambda *a, **k: None),
        ]
        for item in self._patches:
            item.start()
        self._time_patch = patch.object(sf_ui_render.time, "monotonic", return_value=1000.0)
        self._time_patch.start()
        self.win = appmod.FloatWindow()
        self.win.running = False
        self.win._wake.set()  # discipline-ok(R5): 停后台循环只能靠这个事件
        self.win.timer.stop()
        self.win.top_timer.stop()
        self.win._anim_timer.stop()  # discipline-ok(R5): 动画钟没有公开停口
        self.win._flash_timer.stop()  # discipline-ok(R5): 闪烁钟没有公开停口
        self.win._chart_expanded = True  # discipline-ok(R5): 展开态没有这次测试用的公开开关
        self.win.resize(360, 420)
        self.win.minute_points = _mk_pts()
        self.win.quote = _quote()
        self.win._disp_price = 404.7  # discipline-ok(R5): 展示价只存在内部字段
        self.win._real_price = 404.7  # discipline-ok(R5): 真实价只存在内部字段

    def tearDown(self):
        try:
            self.win.close()
        except Exception:
            pass
        self._time_patch.stop()
        for item in self._patches:
            item.stop()

    def _paint(self, bypass):
        self.win._chart_raster_bypass = bypass  # discipline-ok(R5): 对照开关只给测试
        if bypass:
            self.win._chart_raster = None  # discipline-ok(R5): 清缓存没有公开入口
        image = QImage(self.win.width(), self.win.height(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            self.win._paint_background(painter, self.win.width())  # discipline-ok(R5): 分层绘制没有公开入口
            self.win._paint_stock_content(painter, self.win.width())  # discipline-ok(R5): 分层绘制没有公开入口
            self.win._paint_buttons(painter, self.win.width())  # discipline-ok(R5): 分层绘制没有公开入口
        finally:
            painter.end()
        return image

    def _diff(self, left, right):
        differ = 0
        worst = 0
        for y in range(left.height()):
            for x in range(left.width()):
                a, b = left.pixelColor(x, y), right.pixelColor(x, y)
                delta = max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue()), abs(a.alpha() - b.alpha()))
                if delta:
                    differ += 1
                    worst = max(worst, delta)
        return differ, worst

    def test_cached_frame_matches_direct_paint(self):
        direct = self._paint(True)
        cached = self._paint(False)
        differ, worst = self._diff(direct, cached)
        self.assertEqual((differ, worst), (0, 0))

    def test_second_frame_does_not_rebuild_the_line(self):
        calls = []
        original = self.win._draw_chart_line  # discipline-ok(R5): 要数折线是否重画，只能包这一个内部方法

        def counting(painter, rect, metrics):
            calls.append(1)
            return original(painter, rect, metrics)

        self.win._draw_chart_line = counting  # discipline-ok(R5): 同上
        self.win._chart_raster = None  # discipline-ok(R5): 清缓存没有公开入口
        self.win._chart_raster_bypass = False  # discipline-ok(R5): 对照开关只给测试
        self._paint(False)
        self._paint(False)
        self.assertEqual(calls, [1])

    def test_price_change_rebuilds_once(self):
        calls = []
        original = self.win._draw_chart_line  # discipline-ok(R5): 要数折线是否重画，只能包这一个内部方法

        def counting(painter, rect, metrics):
            calls.append(1)
            return original(painter, rect, metrics)

        self.win._draw_chart_line = counting  # discipline-ok(R5): 同上
        self.win._chart_raster = None  # discipline-ok(R5): 清缓存没有公开入口
        self.win._chart_raster_bypass = False  # discipline-ok(R5): 对照开关只给测试
        self._paint(False)
        self.win.quote = _quote()
        self.win.quote["price"] = "410.00"
        self._paint(False)
        self.assertEqual(len(calls), 2)

    def test_collapsed_chart_drops_the_image(self):
        self._paint(False)
        self.assertIsNotNone(self.win._chart_raster)  # discipline-ok(R5): 缓存对象没有公开读口
        self.win._chart_expanded = False  # discipline-ok(R5): 收起没有这次用的公开开关
        self.win._dot_should_run = lambda: False  # discipline-ok(R5): 要停呼吸灯只能换这个判断
        self.win._dot_timer.start()  # discipline-ok(R5): 呼吸灯时钟没有公开入口
        self.win._dot_tick()  # discipline-ok(R5): 停表释放缓存走这一拍
        self.assertIsNone(self.win._chart_raster)  # discipline-ok(R5): 缓存对象没有公开读口
        self.assertFalse(self.win._dot_timer.isActive())  # discipline-ok(R5): 同上

    def test_cache_edges_and_direct_draw(self):
        win = self.win
        win._chart_raster_bypass = False  # discipline-ok(R5): 缓存开关只给测试
        class Same(object):
            def device(self):
                return win
        self.assertTrue(win._chart_cache_applies(Same()))  # discipline-ok(R5): 缓存判定没有公开入口
        class Odd(object):
            def device(self):
                return object()
        self.assertFalse(win._chart_cache_applies(Odd()))  # discipline-ok(R5): 同上
        class Boom(object):
            def device(self):
                raise RuntimeError("device")
        self.assertFalse(win._chart_cache_applies(Boom()))  # discipline-ok(R5): 同上
        image = QImage(8, 8, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(-1)
        class Zero(object):
            def device(self):
                return image
        win._chart_cache_applies(Zero())  # discipline-ok(R5): 零像素比分支没有公开入口
        class BadColor(object):
            def red(self):
                raise RuntimeError("color")
        self.assertIsNone(win._color_rgba(BadColor()))  # discipline-ok(R5): 颜色失败分支没有公开入口
        def fail():
            raise RuntimeError("dim")
        win._glass_dim = fail  # discipline-ok(R5): 玻璃暗度失败没有公开入口
        win.devicePixelRatioF = lambda: (_ for _ in ()).throw(RuntimeError("ratio"))  # discipline-ok(R5): 像素比失败没有公开入口
        rect = QRectF(14, 102, 120, 80)
        metrics = win._chart_metrics(win.minute_points, rect)  # discipline-ok(R5): 图的统计量没有公开入口
        win._chart_raster_key(rect, metrics)  # discipline-ok(R5): 缓存键没有公开入口
        win.devicePixelRatioF = lambda: -1  # discipline-ok(R5): 负像素比分支没有公开入口
        win._chart_raster_key(rect, metrics)  # discipline-ok(R5): 缓存键没有公开入口
        win._minute_stale = True  # discipline-ok(R5): 滞后绘制没有这次用的公开开关
        canvas = QImage(win.width(), win.height(), QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(canvas)
        try:
            win._draw_chart_static_direct(painter, rect, metrics)  # discipline-ok(R5): 直接绘制没有公开入口
            win._render_chart_raster(rect, metrics)  # discipline-ok(R5): 位图绘制没有公开入口
        finally:
            painter.end()
