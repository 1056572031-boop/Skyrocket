# -*- coding: utf-8 -*-
"""空闲功耗：盘后长睡不再被 5 秒帽切碎。"""
import os
import sys
import unittest
from tests._base import SFCase
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sf_constants import LOOP_TICK_CAP
from sf_quote_loop import QuoteLoopSchedule
from sf_runtime import SystemWakeWatch
import stock_float_window as appmod


class _Center(object):
    def __init__(self):
        self.block = None
        self.removed = None

    def addObserverForName_object_queue_usingBlock_(self, name, obj, queue, block):
        self.name = name
        self.block = block
        return "token"

    def removeObserver_(self, token):
        self.removed = token


class _Workspace(object):
    def __init__(self):
        self.center = _Center()

    def notificationCenter(self):
        return self.center

    def didWakeNotification(self):
        return "didWake"


class TestNapRelease(SFCase):  # discipline-ok(R7): 纯调度，不需要窗口夹具
    def test_in_market_tick_unchanged_even_if_cap_released(self):
        sched = QuoteLoopSchedule()
        sched.step(1000.0, 0.1)
        self.assertAlmostEqual(sched.nap_seconds(1000.0, 0.1, 30.0, release_cap=True), 0.1, places=9)

    def test_known_boundary_sleeps_until_due_when_released(self):
        sched = QuoteLoopSchedule()
        sched.step(1000.0, 3600.0)
        self.assertEqual(sched.nap_seconds(1000.0, 3600.0, 7200.0, release_cap=True), 3600.0)

    def test_unknown_boundary_keeps_five_second_cap(self):
        sched = QuoteLoopSchedule()
        sched.step(1000.0, 3600.0)
        self.assertEqual(sched.nap_seconds(1000.0, 3600.0, 0.0, release_cap=True), LOOP_TICK_CAP)

    def test_default_still_caps_a_known_boundary(self):
        sched = QuoteLoopSchedule()
        sched.step(1000.0, 3600.0)
        self.assertEqual(sched.nap_seconds(1000.0, 3600.0, 7200.0), LOOP_TICK_CAP)

    def test_closer_boundary_still_wins(self):
        sched = QuoteLoopSchedule()
        sched.step(1000.0, 3600.0)
        self.assertEqual(sched.nap_seconds(1000.0, 3600.0, 12.0, release_cap=True), 12.0)


class _Watch(object):
    def __init__(self, armed):
        self.code = "sh600519"
        self._system_wake = type("W", (), {"armed": armed})()  # discipline-ok(R5): 唤醒钩子没有公开读口


class _Sched(object):
    def __init__(self):
        self.last = 10.0
        self.tick_seconds = 0.25
        self.calls = []

    def nap_seconds(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return 3600.0 if kwargs.get("release_cap") else 0.25


class TestNapWiring(SFCase):  # discipline-ok(R7): 纯调度，不需要窗口夹具
    def test_unarmed_watch_keeps_the_old_call_shape(self):
        sched = _Sched()
        with mock.patch.object(appmod, "seconds_to_session_change", return_value=7200.0):
            got = appmod.FloatWindow._nap(_Watch(False), sched, 11.0, 3600.0)  # discipline-ok(R5): 睡眠决策没有公开入口
        self.assertEqual(got, 0.25)
        self.assertEqual(sched.calls, [((11.0, 3600.0, 7200.0), {})])

    def test_armed_watch_releases_the_cap(self):
        sched = _Sched()
        with mock.patch.object(appmod, "seconds_to_session_change", return_value=7200.0):
            got = appmod.FloatWindow._nap(_Watch(True), sched, 11.0, 3600.0)  # discipline-ok(R5): 睡眠决策没有公开入口
        self.assertEqual(got, 3600.0)
        self.assertEqual(sched.calls, [((11.0, 3600.0, 7200.0), {"release_cap": True})])

    def test_ui_watchdog_wakes_the_loops_after_sleep(self):
        stub = _Watch(True)
        stub._ui_wake_detector = None  # discipline-ok(R5): 探测基线只存在这个内部字段
        stub.calls = 0

        def resched():
            stub.calls += 1

        stub._resched_loops = resched  # discipline-ok(R5): 叫醒入口没有公开替身
        appmod.FloatWindow._poke_wake_reschedule(stub)  # discipline-ok(R5): 醒来补拉没有公开入口
        self.assertEqual(stub.calls, 0)
        stub._ui_wake_detector._offset -= 60  # discipline-ok(R5): 只能改内部基线来模拟睡眠
        appmod.FloatWindow._poke_wake_reschedule(stub)  # discipline-ok(R5): 醒来补拉没有公开入口
        self.assertEqual(stub.calls, 1)

    def test_none_watch_does_not_crash(self):
        sched = _Sched()
        with mock.patch.object(appmod, "seconds_to_session_change", return_value=0.0):
            self.assertEqual(appmod.FloatWindow._nap(None, sched, 11.0, 3600.0), 0.25)  # discipline-ok(R5): 睡眠决策没有公开入口


class TestSystemWakeWatch(SFCase):  # discipline-ok(R7): 不碰窗口
    def test_wake_notification_calls_back_and_stop_removes_it(self):
        fired = []
        watch = SystemWakeWatch()
        workspace = _Workspace()
        self.assertTrue(watch.start(lambda: fired.append("wake"), workspace=workspace))
        self.assertTrue(watch.armed)
        self.assertEqual(workspace.center.name, "didWake")
        workspace.center.block(None)
        self.assertEqual(fired, ["wake"])
        watch.stop()
        self.assertFalse(watch.armed)
        self.assertEqual(workspace.center.removed, "token")

    def test_failed_install_stays_unarmed(self):
        class Broken(object):
            def notificationCenter(self):
                raise RuntimeError("no workspace")

            def didWakeNotification(self):
                return "didWake"

        watch = SystemWakeWatch()
        self.assertFalse(watch.start(lambda: None, workspace=Broken()))
        self.assertFalse(watch.armed)


    def test_second_start_and_callback_edges(self):
        watch = SystemWakeWatch()
        workspace = _Workspace()
        self.assertTrue(watch.start(lambda: None, workspace=workspace))
        self.assertTrue(watch.start(lambda: None, workspace=workspace))
        watch._callback = None  # discipline-ok(R5): 回调清空后的分支没有公开入口
        watch._block(None)  # discipline-ok(R5): 通知块只留在安装时的闭包里
        def boom():
            raise RuntimeError("callback failed")
        watch._callback = boom  # discipline-ok(R5): 回调失败分支没有公开入口
        watch._block(None)  # discipline-ok(R5): 同上

    def test_missing_token_and_remove_failure(self):
        class Empty(_Center):
            def addObserverForName_object_queue_usingBlock_(self, name, obj, queue, block):
                self.block = block
                return None

        class Space(_Workspace):
            def __init__(self):
                self.center = Empty()

        watch = SystemWakeWatch()
        self.assertFalse(watch.start(lambda: None, workspace=Space()))

        class Bad(_Center):
            def removeObserver_(self, token):
                raise RuntimeError("remove failed")

        watch._center = Bad()  # discipline-ok(R5): 拆观察者失败没有公开入口
        watch._token = "token"  # discipline-ok(R5): 同上
        watch.stop()
        self.assertFalse(watch.armed)


    def test_explicit_system_workspace_lookup(self):
        watch = SystemWakeWatch()
        watch.use_system_workspace = True
        self.assertTrue(watch.start(lambda: None))
        watch.stop()

    def test_system_workspace_is_readable(self):
        workspace, name = SystemWakeWatch().system_workspace()
        self.assertIsNotNone(workspace)
        self.assertTrue(name)

    def test_detector_error_does_not_escape(self):
        stub = _Watch(True)

        class Broken(object):
            def check(self, wall, mono):
                raise RuntimeError("clock")

        stub._ui_wake_detector = Broken()  # discipline-ok(R5): 时钟失败分支没有公开入口
        appmod.FloatWindow._poke_wake_reschedule(stub)  # discipline-ok(R5): 醒来补拉没有公开入口

    def test_exit_swallows_wake_stop_errors(self):
        stub = _Watch(True)

        class Bad(object):
            def stop(self):
                raise RuntimeError("stop")

        stub._system_wake = Bad()  # discipline-ok(R5): 退出拆钩子失败没有公开入口
        stub._threads_stopped = False  # discipline-ok(R5): 退出收口的闸门没有公开入口
        stub._update_controller = None  # discipline-ok(R5): 轻量替身
        stub._performance_monitor = None  # discipline-ok(R5): 轻量替身
        stub._diagnostics_controller = None  # discipline-ok(R5): 轻量替身
        stub._target_ticks = None  # discipline-ok(R5): 轻量替身
        stub._update_maintenance = None  # discipline-ok(R5): 轻量替身
        stub._snapshot_writer = None  # discipline-ok(R5): 轻量替身
        stub._update_port = None  # discipline-ok(R5): 轻量替身
        stub._quote_runtime = None  # discipline-ok(R5): 轻量替身
        stub.running = True
        appmod.FloatWindow._shutdown_threads(stub)  # discipline-ok(R5): 退出收口没有这次用的公开入口
