# -*- coding: UTF-8 -*-
"""Unit and controller integration tests for Lotto S2 notification history filters."""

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
from ck3_core.models import ProviderStatus, UISnapshot  # noqa: E402
from ck3_core.notifications_catalog import FeedEntry  # noqa: E402
from ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from ck3_core.speech_priority import (  # noqa: E402
    HISTORY_FILTER_CATEGORIES,
    HistoryEntry,
    LiveFeedProfile,
    NotificationHistoryBuffer,
    SpeechPriority,
    entry_matches_history_filter,
)


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[str] = []

    def speak(self, text: str, *, interrupt: bool = True, **kwargs) -> None:
        self.speeches.append(text)

    def braille(self, text: str) -> None:
        pass

    def tone(self, *args, **kwargs) -> None:
        pass


class _FakeExecutor:
    def __getattr__(self, name: str):
        return lambda *a, **kw: True


class _FakeProvider:
    def __init__(self, snap: UISnapshot, feed_entries: tuple[FeedEntry, ...] = ()) -> None:
        self._snap = snap
        self._feed = feed_entries
        self.feed_reads = 0

    def read_snapshot(self, **kwargs) -> UISnapshot:
        return self._snap

    def last_raw_containers(self) -> tuple:
        return ()

    def read_active_shortcuts(self) -> tuple:
        return ()

    def read_message_feed(self, max_items: int = 35) -> tuple[FeedEntry, ...]:
        self.feed_reads += 1
        return self._feed[:max_items]


class TestS2NotificationHistoryFilters(unittest.TestCase):
    def test_cycle_8_categories_forward_backward_and_counts(self) -> None:
        buf = NotificationHistoryBuffer(capacity=20)
        buf.record("Battaglia vinta", source="feed", priority=SpeechPriority.FEED, category_key="war")
        buf.record("Assedio iniziato", source="feed", priority=SpeechPriority.FEED, category_key="battle")
        buf.record("Sovrano in fin di vita", source="alert", priority=SpeechPriority.CRITICAL, category_key="events")

        self.assertEqual(buf.active_filter_key(), "all")
        self.assertEqual(len(HISTORY_FILTER_CATEGORIES), 8)

        seen_keys: list[str] = []
        for _ in range(len(HISTORY_FILTER_CATEGORIES)):
            key, _, cnt = buf.cycle_filter(1)
            seen_keys.append(key)
            if key == "war":
                self.assertEqual(cnt, 2)
            elif key == "alerts":
                self.assertEqual(cnt, 1)
            elif key == "all":
                self.assertEqual(cnt, 3)
            elif key == "events":
                # Alert HUD with category_key="events" must NOT appear under "events"
                self.assertEqual(cnt, 0)
        self.assertEqual(seen_keys, [k for k, _ in HISTORY_FILTER_CATEGORIES[1:]] + ["all"])

        key_back, _, _ = buf.cycle_filter(-1)
        self.assertEqual(key_back, "events")

    def test_category_matching_aliases_and_alert_exclusion_from_events(self) -> None:
        cases = [
            (HistoryEntry(1, "alert", SpeechPriority.ALERT, "Avviso", "avviso", "events"), "alerts", True),
            (HistoryEntry(2, "alert", SpeechPriority.ALERT, "Avviso", "avviso", "events"), "events", False),
            (HistoryEntry(3, "diplomacy", SpeechPriority.ALERT, "Offerta", "offerta", "diplomacy"), "alerts", True),
            (HistoryEntry(4, "diplomacy", SpeechPriority.ALERT, "Offerta", "offerta", "diplomacy"), "diplomacy", True),
            (HistoryEntry(5, "feed", SpeechPriority.FEED, "Reame", "reame", "realm"), "diplomacy", True),
            (HistoryEntry(6, "feed", SpeechPriority.FEED, "Battaglia", "battaglia", "battle"), "war", True),
            (HistoryEntry(7, "feed", SpeechPriority.FEED, "Dinastia", "dinastia", "dynasty"), "family", True),
            (HistoryEntry(8, "feed", SpeechPriority.FEED, "Complotto", "complotto", "schemes"), "schemes", True),
            (HistoryEntry(9, "feed", SpeechPriority.FEED, "Segreto", "segreto", "secret"), "schemes", True),
            (HistoryEntry(10, "feed", SpeechPriority.FEED, "Religione", "religione", "religion"), "court", True),
            (HistoryEntry(11, "feed", SpeechPriority.FEED, "Epidemia", "epidemia", "epidemic"), "events", True),
            (HistoryEntry(12, "toast", SpeechPriority.FEED, "Toast", "toast", "other"), "events", True),
        ]
        for entry, fkey, expected in cases:
            self.assertEqual(entry_matches_history_filter(entry, fkey), expected, f"{entry.category_key} vs {fkey}")
        self.assertTrue(entry_matches_history_filter(cases[0][0], "unknown_filter"))

    def test_navigation_filtered_vs_all_and_eviction_cursor_realign(self) -> None:
        buf = NotificationHistoryBuffer(capacity=3)
        buf.record("Guerra 1", source="feed", priority=SpeechPriority.FEED, category_key="war")
        buf.record("Corte 1", source="feed", priority=SpeechPriority.FEED, category_key="court")
        buf.record("Guerra 2", source="feed", priority=SpeechPriority.FEED, category_key="war")

        # "all" preserves exact legacy strings
        out, txt = buf.navigate("prev")
        self.assertEqual(out, "spoken")
        self.assertEqual(txt, "Guerra 2, 3 di 3")

        # Filtered navigation includes filter label and respects boundaries
        buf.set_filter("war")
        out, txt = buf.navigate("first")
        self.assertEqual(out, "spoken")
        self.assertEqual(txt, "Guerra 1, 1 di 2, Guerra e Battaglie")
        out_b, txt_b = buf.navigate("prev")
        self.assertEqual(out_b, "boundary_start")
        self.assertEqual(txt_b, "Inizio cronologia Guerra e Battaglie.")

        # Evict oldest ("Guerra 1") -> cursor realigns to "Guerra 2"
        buf.record("Guerra 3", source="feed", priority=SpeechPriority.FEED, category_key="war")
        out_n, txt_n = buf.navigate("next")
        self.assertEqual(out_n, "spoken")
        self.assertEqual(txt_n, "Guerra 3, 2 di 2, Guerra e Battaglie")

        buf.set_filter("schemes")
        out_e, txt_e = buf.navigate("prev")
        self.assertEqual(out_e, "empty")
        self.assertEqual(txt_e, "Nessuna notifica recente nel filtro Intrighi e Segreti.")

    def test_controller_filter_editing_passthrough_critical_guard_and_silent_sync(self) -> None:
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        fe = FeedEntry(category_key="war", text="Guerra dichiarata")
        prov = _FakeProvider(snap, feed_entries=(fe,))
        sink = _FakeSink()
        now_ms = [5000]
        ctrl = AccessibilityController(prov, _FakeExecutor(), SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl._last_snapshot = snap

        # editing_mode passthrough
        ctrl._editing_mode = True
        self.assertFalse(ctrl.dispatch_action("history_filter_next"))
        self.assertEqual(ctrl._notification_history.active_filter_key(), "all")
        self.assertEqual(sink.speeches, [])
        ctrl._editing_mode = False

        # Critical speaking guard blocks interruption
        ctrl._speech.priority_engine.current_priority = SpeechPriority.CRITICAL
        ctrl._speech.priority_engine.speaking_until_ms = 9000
        self.assertTrue(ctrl.dispatch_action("history_filter_next"))
        self.assertEqual(ctrl._notification_history.active_filter_key(), "all")
        ctrl._speech.priority_engine.speaking_until_ms = 0

        # SILENT profile syncs feed on filter cycle
        ctrl._live_feed_profile = LiveFeedProfile.SILENT
        with patch.object(ctrl, "_sync_feed_entries", return_value=[]) as sync_mock:
            self.assertTrue(ctrl.dispatch_action("history_filter_next"))  # -> alerts (0)
            sync_mock.assert_called_once_with(snap, read_native=True)
        self.assertIn("Filtro cronologia: Emergenze e Avvisi, nessuna notifica.", sink.speeches[-1])

        ctrl._notification_history.record("Guerra dichiarata", source="feed", priority=SpeechPriority.FEED, category_key="war")
        self.assertTrue(ctrl.dispatch_action("history_filter_next"))  # -> war (1)
        self.assertIn("Filtro cronologia: Guerra e Battaglie, 1 notifica.", sink.speeches[-1])


if __name__ == "__main__":
    unittest.main()
