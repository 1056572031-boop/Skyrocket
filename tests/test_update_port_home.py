"""更新弹窗和下载交接必须离开主窗口文件。"""

from pathlib import Path
from unittest import mock

from tests._base import SFCase


ROOT = Path(__file__).resolve().parents[1]


class UpdatePortHomeTests(SFCase):
    def test_update_port_lives_outside_the_main_window(self):
        import sf_update_window_port as port_module
        import stock_float_window as window_module

        self.assertIs(window_module._UpdateFlowPort, port_module._UpdateFlowPort)  # discipline-ok(R5): 再导出的类名本身就是被测契约。
        self.assertIs(window_module._UpdateWindowControls, port_module._UpdateWindowControls)  # discipline-ok(R5): 再导出的类名本身就是被测契约。
        self.assertIs(window_module.make_update_flow_port, port_module.make_update_flow_port)
        source = (ROOT / "stock_float_window.py").read_text(encoding="utf-8")
        self.assertNotIn("class _UpdateFlowPort", source)
        self.assertNotIn("class _UpdateWindowControls", source)

    def test_quitting_window_does_not_schedule_update_retry(self):
        import stock_float_window as window_module
        from tests.test_force_update_flow import FakeCache

        class ClosingWindow:
            def is_quitting(self):
                return True

            def update_controller(self):
                return mock.Mock()

        owner = ClosingWindow()
        with mock.patch("sf_update_window_port.UpdateCache", return_value=FakeCache()):
            port = window_module.make_update_flow_port(owner)
        port.schedule_manifest_retry()
        self.assertFalse(port._manifest_retry_attempts)  # discipline-ok(R5): 退出中的窗口不得留下重试次数。
        self.assertFalse(port._manifest_retry_scheduled)  # discipline-ok(R5): 退出中的窗口不得排上下一次检查。
