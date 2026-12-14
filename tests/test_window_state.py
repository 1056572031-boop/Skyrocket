from types import SimpleNamespace
from unittest import main

from stock_float_window import FloatWindow
from sf_window_state import FaceGuardValueState, LifecycleState, QuoteState, UpdateFlowState


def _wire(instance, **values):
    for name, value in values.items():
        setattr(instance, name, value)


def _peek(instance, name):
    return getattr(instance, name)

try:
    from _base import SFCase
except ImportError:
    from tests._base import SFCase


class TestWindowState(SFCase):
    def test_state_objects_have_independent_mutable_defaults(self):
        first = QuoteState()
        second = QuoteState()
        first.minute_points.append((1, 2))
        self.assertEqual(second.minute_points, [])

        first_face = FaceGuardValueState()
        second_face = FaceGuardValueState()
        first_face.last_stop["reason"] = "closed"
        self.assertEqual(second_face.last_stop["reason"], "")

    def test_lifecycle_and_update_state_are_plain_values(self):
        lifecycle = LifecycleState()
        update = UpdateFlowState()
        self.assertTrue(lifecycle.running)
        self.assertFalse(lifecycle.quitting)
        self.assertFalse(update.checking)
        self.assertFalse(update.downloading)

    def test_proxy_factory_reuses_owner_and_preserves_state_or_direct_attribute_mapping(self):
        host = FloatWindow.__new__(FloatWindow)  # discipline-ok(R5): no QWidget construction for proxy contract
        created = []

        def factory():
            controller = SimpleNamespace(state=SimpleNamespace(value="initial"), direct="first")
            created.append(controller)
            return controller

        controller_property = _peek(FloatWindow, "_controller_property")
        state_proxy = controller_property("_state_owner", factory, "value")
        self.assertEqual(state_proxy.__get__(host, FloatWindow), "initial")
        state_proxy.__set__(host, "updated")
        self.assertEqual(created[0].state.value, "updated")
        self.assertIs(_peek(host, "_state_owner"), created[0])

        none_host = FloatWindow.__new__(FloatWindow)  # discipline-ok(R5): no QWidget construction for lazy None contract
        _wire(none_host, _none_owner=None)
        none_proxy = controller_property("_none_owner", factory, "value")
        self.assertEqual(none_proxy.__get__(none_host, FloatWindow), "initial")
        self.assertIs(_peek(none_host, "_none_owner"), created[1])

        existing = SimpleNamespace(state=SimpleNamespace(value="existing"), direct="old")
        _wire(host, _direct_owner=existing)
        direct_proxy = controller_property("_direct_owner", factory, "direct", state=False)
        self.assertEqual(direct_proxy.__get__(host, FloatWindow), "old")
        direct_proxy.__set__(host, "new")
        self.assertEqual(existing.direct, "new")
        self.assertEqual(len(created), 2)


if __name__ == "__main__":
    main()
