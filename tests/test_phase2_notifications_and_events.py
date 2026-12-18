# -*- coding: UTF-8 -*-
"""Tests for Phase 2 live alerts, message feed history (Alt+F), message popups, and complex events."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class TestPhase2NotificationsAndEvents(unittest.TestCase):
    def test_message_popup_and_editbox_inside_event_window(self) -> None:
        # 1. window_message_popup puts narrative body before Confirm button
        popup_nodes = (
            RawNode(1, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Dichiarazione di Guerra", interactive=False),
            RawNode(2, "desc", "CPdxGuiTextbox", WidgetKind.LABEL, "Il Duca di Spoleto ti ha dichiarato guerra!", interactive=False),
            RawNode(3, "close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ho capito", interactive=True, client_point=ScreenPoint(500, 600), width=140, height=40),
        )
        # 2. character_event with event_window_widget_name_child editbox
        ev_nodes = (
            RawNode(10, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "È nata una bambina", interactive=False),
            RawNode(11, "child_name", "CPdxGuiEditbox", WidgetKind.EDIT, "Nome", interactive=True, edit_text="Matilde", client_point=ScreenPoint(400, 300), width=220, height=34),
            RawNode(12, "opt_1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Benvenuta Matilde", interactive=True, path="/events/character_event/option", client_point=ScreenPoint(400, 420), width=300, height=40),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(100, "middle", "window_message_popup", popup_nodes),
                RawContainer(200, "events", "character_event", ev_nodes),
            ],
            include_labels=False,
        )
        self.assertEqual(scrs[0].screen_key, "character_event")
        self.assertEqual(scrs[0].zones[0].items[0].kind, WidgetKind.EDIT)
        pop = [s for s in scrs if s.screen_key == "window_message_popup"][0]
        self.assertTrue(pop.is_modal)
        self.assertEqual(pop.zones[0].items[0].kind, WidgetKind.LABEL)
        self.assertIn("Spoleto", pop.zones[0].items[0].label)

    def test_live_alert_increase_announcement_and_message_feed_alt_f(self) -> None:
        s1 = UISnapshot(
            status=ProviderStatus.READY,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Costruzione completata a Roma",),
            alert_count=2,
        )
        s2 = UISnapshot(
            status=ProviderStatus.READY,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Assedio iniziato a Benevento", "Costruzione completata a Roma"),
            alert_count=3,
        )
        prov = FakeProvider(s1)
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink))
        ctrl.poll_once()
        sink.speeches.clear()

        prov.snapshot = s2
        ctrl.poll_once()
        self.assertTrue(any("Nuovo avviso importante" in txt and "3 totali" in txt for txt, _ in sink.speeches))

        # Open 1-zone Active Alerts and Actions panel with Alt+F
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("toggle_feed_mode"))
        self.assertIn("Avvisi e Azioni Attive", sink.speeches[0][0])
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertFalse(ctrl._feed_mode)


if __name__ == "__main__":
    unittest.main()
