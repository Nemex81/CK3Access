# -*- coding: UTF-8 -*-
"""Unit tests for S9.5: war commentary in notification history and 2-level telemetry coverage."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
for p in (str(ADDON_ROOT), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from appModules.ck3_core import war_command_flow  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    ScrollAreaState,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.speech_priority import SpeechPriority  # noqa: E402
from appModules.ck3_core.tactical_map import TacticalWorldSnapshot  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeSpeechSink  # noqa: E402


class _FakeDiag:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def record_event(self, kind: str, detail: str) -> None:
        self.events.append((kind, detail))


class _FakeWarWorldReader:
    def __init__(self, tac: TacticalWorldSnapshot) -> None:
        self.tac = tac

    def read_tactical_world(self, only_player_relevant: bool = False) -> TacticalWorldSnapshot:
        del only_player_relevant
        return self.tac


class _DummyProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self._snap = snap

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        del include_labels, hud_mode
        return self._snap

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def read_hovered_widget_id(self) -> int:
        return 0

    def is_widget_or_descendant(self, cand: int, tgt: int, max_depth: int = 8) -> bool:
        return cand == tgt

    def close(self) -> None:
        return None


class TestS95WarHistoryAndTelemetry(unittest.TestCase):
    def test_poll_war_alerts_records_history_under_war_category_and_telemetry(self) -> None:
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, hwnd=1, viewport_w=1920, viewport_h=1080)
        ctrl = AccessibilityController(_DummyProvider(snap), FakeExecutor(), SpeechPipeline(FakeSpeechSink()))
        ctrl._war_feed_level = war_command_flow.WarFeedLevel.EXTENDED
        ctrl._diagnostics = _FakeDiag()

        tac = TacticalWorldSnapshot(in_game=True)
        ctrl._world_reader = _FakeWarWorldReader(tac)

        class _StubMonitor:
            def is_due(self, now_ms: int) -> bool:
                del now_ms
                return True

            def reset(self) -> None:
                return None

            def evaluate(self, tactical, banners, atlas, now_ms, level=None):
                del tactical, banners, atlas, now_ms, level
                return [
                    "Emergenza: nuova guerra contro Ducato di Spoleto.",
                    "Tua armata 1 si muove verso Viterbo.",
                ]

        ctrl._war_alert_monitor = _StubMonitor()
        orig_ctx = war_command_flow._get_hud_war_context
        war_command_flow._get_hud_war_context = lambda _c: ([{"war_id": 1}], [])
        try:
            war_command_flow.poll_war_alerts(ctrl, snap, 1000)
        finally:
            war_command_flow._get_hud_war_context = orig_ctx

        # Both entries stored in notification history under category "war"
        entries = ctrl._notification_history.entries()
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(e.category_key == "war" for e in entries))
        self.assertTrue(all(e.source == "war_feed" for e in entries))
        self.assertEqual(entries[0].priority, SpeechPriority.CRITICAL)
        self.assertEqual(entries[1].priority, SpeechPriority.FEED)

        # Filterable under "Guerra e Battaglie" (war)
        key, label, count = ctrl._notification_history.set_filter("war")
        self.assertEqual(key, "war")
        self.assertEqual(label, "Guerra e Battaglie")
        self.assertEqual(count, 2)

        # Diagnostics events recorded
        diag_kinds = [k for k, _ in ctrl._diagnostics.events]
        self.assertEqual(diag_kinds.count("war_feed"), 2)

        # toggle_war_alerts records level change event
        war_command_flow.toggle_war_alerts(ctrl)
        self.assertTrue(any(k == "war_feed_level" for k, _ in ctrl._diagnostics.events))

    def test_scroll_and_controls_records_edge_scroll_and_autoscroll_recover(self) -> None:
        sa = ScrollAreaState(
            clip_left=100.0, clip_top=100.0, clip_right=600.0, clip_bottom=400.0,
            anchor_point=ScreenPoint(350.0, 250.0), v_value=0.0, v_min=0.0, v_max=200.0, v_wheelstep=25.0, has_v_scroll=True,
        )
        w_off = WidgetNode(
            2001, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cortigiano X",
            client_point=ScreenPoint(220.0, 520.0), zone_key="courtiers", scrollable=True, scroll_area=sa, character_id=777,
        )
        w_on = WidgetNode(
            8888, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cortigiano X",
            client_point=ScreenPoint(220.0, 240.0), zone_key="courtiers", scrollable=True, scroll_area=sa, character_id=777,
        )
        s0 = UISnapshot(status=ProviderStatus.READY, pid=1, hwnd=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(1, "court_window", "Corte", False, (ScreenZone("courtiers", "Cortigiani", (w_off,), scrollable=True),)),))
        s1 = UISnapshot(status=ProviderStatus.READY, pid=1, hwnd=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(1, "court_window", "Corte", False, (ScreenZone("courtiers", "Cortigiani", (w_on,), scrollable=True),)),))

        class _StepProv(_DummyProvider):
            def __init__(self) -> None:
                super().__init__(s0)

            def advance(self) -> None:
                self._snap = s1

        class _StepExe(FakeExecutor):
            def __init__(self, cb) -> None:
                super().__init__()
                self._cb = cb

            def scroll_widget_async(self, widget, delta_steps: int, *, horizontal: bool = False, on_done=None) -> bool:
                self._cb()
                if on_done is not None:
                    on_done()
                return True

        prov = _StepProv()
        events: list[tuple[str, str]] = []
        ctrl = AccessibilityController(prov, _StepExe(prov.advance), SpeechPipeline(FakeSpeechSink()))
        orig_rec = ctrl._diagnostics.record_event

        def _tap(kind: str, detail: str) -> None:
            events.append((kind, detail))
            orig_rec(kind, detail)

        ctrl._diagnostics.record_event = _tap  # type: ignore[method-assign]
        ctrl.poll_once()
        ctrl.dispatch_action("activate")

        self.assertTrue(any(k == "autoscroll_recover" and "da 2001 a 8888" in d for k, d in events))


if __name__ == "__main__":
    unittest.main()
