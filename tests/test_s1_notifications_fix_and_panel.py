# -*- coding: UTF-8 -*-
"""Regression tests for Lotto S1: progress_val=None, fail-safe _feed_mode, 1-zone panel, no Alt+Shift+A."""

from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

ADDON_MODULES = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "addon", "appModules")
)
if ADDON_MODULES not in sys.path:
    sys.path.insert(0, ADDON_MODULES)

from ck3_core.controller import AccessibilityController  # noqa: E402
from ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    UISnapshot,
    WidgetKind,
)
from ck3_core.notifications_catalog import extract_hud_notification_buckets  # noqa: E402
from ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from ck3_core.system_and_notifications_classifier import build_message_feed_dialog  # noqa: E402


class _DummySink:
    def __init__(self) -> None:
        self.speeches: list[str] = []

    def speak(self, text: str, *, interrupt: bool = True, **kwargs) -> None:
        self.speeches.append(text)

    def braille(self, text: str) -> None:
        pass

    def tone(self, *args, **kwargs) -> None:
        pass


class _DummyExecutor:
    def __getattr__(self, name: str):
        return lambda *a, **kw: True


class _DummyProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self._snap = snap

    def read_snapshot(self, **kwargs) -> UISnapshot:
        return self._snap

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        return ()

    def read_active_shortcuts(self) -> tuple:
        return ()


class TestS1NotificationsFixAndPanel(unittest.TestCase):
    def test_extract_hud_notification_buckets_handles_none_progress_val(self) -> None:
        node = RawNode(
            widget_id=101,
            name="holding_btn",
            class_name="CPdxGuiButton",
            kind=WidgetKind.BUTTON,
            label="Costruzione in corso 50%",
            path="/outliner_window/holding_item/holding_btn",
            enabled=True,
            interactive=True,
            progress_val=None,
        )
        raw = RawContainer(
            container_id=10,
            layer_name="hud",
            root_name="outliner_window",
            nodes=(node,),
        )
        buckets = extract_hud_notification_buckets((raw,))
        self.assertEqual(len(buckets.progress_items), 1)

    def test_toggle_feed_mode_failsafe_resets_flag_on_poll_error(self) -> None:
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        sink = _DummySink()
        ctrl = AccessibilityController(_DummyProvider(snap), _DummyExecutor(), SpeechPipeline(sink))
        with patch.object(ctrl, "poll_once", side_effect=RuntimeError("simulated poll crash")):
            res = ctrl._toggle_feed_mode(from_alt_f=False)
        self.assertTrue(res)
        self.assertFalse(ctrl._feed_mode)
        self.assertTrue(any("stato ripristinato" in s.lower() for s in sink.speeches))

    def test_message_feed_panel_single_zone_active_actions(self) -> None:
        dlg = build_message_feed_dialog((), "", 0)
        self.assertEqual(dlg.screen_key, "message_feed_panel")
        self.assertEqual([z.key for z in dlg.zones], ["active_actions"])


if __name__ == "__main__":
    unittest.main()
