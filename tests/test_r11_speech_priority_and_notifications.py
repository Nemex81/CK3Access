# -*- coding: UTF-8 -*-
"""Lotto R11 tests: SpeechPriorityEngine (SkyrimAccess model), 2-zone center, action_items, and C-06 alerts."""

from __future__ import annotations

import ast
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
    WidgetNode,
)
from appModules.ck3_core.notifications_catalog import FeedEntry  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.speech_priority import (  # noqa: E402
    LiveFeedProfile,
    NotificationHistoryBuffer,
    SpeechPolicy,
    SpeechPriority,
    SpeechPriorityEngine,
    classify_alert_priority,
    classify_feed_entry_priority,
    next_profile,
)
from appModules.ck3_core.system_and_notifications_classifier import build_message_feed_dialog  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class TestR11SpeechPriorityAndNotifications(unittest.TestCase):
    def test_speech_priority_module_is_ast_pure_and_arrow_free(self) -> None:
        sp_path = ADDON_ROOT / "appModules" / "ck3_core" / "speech_priority.py"
        src = sp_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(sp_path))
        forbidden = {"ctypes", "wx", "gui", "api", "appModuleHandler", "winreg", "subprocess", "ui", "speech", "tones"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                for bad in ("->", "<-", "\u2192", "\u2190", "=>"):
                    self.assertNotIn(bad, node.value)

    def test_five_priority_levels_hold_user_reset_and_deferred_critical(self) -> None:
        eng = SpeechPriorityEngine(dedupe_cooldown_ms=15000)

        # Profile filtering: AMBIENT is dropped in STANDARD, FEED allowed in STANDARD, ALERT allowed in ESSENTIAL, none in SILENT
        d_amb = eng.evaluate("Dettaglio minore", SpeechPriority.AMBIENT, SpeechPolicy.QUEUE_IF_BUSY, 1000, profile=LiveFeedProfile.STANDARD)
        self.assertFalse(d_amb.emit)
        self.assertEqual(d_amb.reason, "profile_filtered")

        d_feed_ess = eng.evaluate("Toast guerra", SpeechPriority.FEED, SpeechPolicy.QUEUE_IF_BUSY, 1000, profile=LiveFeedProfile.ESSENTIAL)
        self.assertFalse(d_feed_ess.emit)
        self.assertEqual(d_feed_ess.reason, "profile_filtered")

        d_al_sil = eng.evaluate("Nuovo avviso", SpeechPriority.ALERT, SpeechPolicy.QUEUE_IF_BUSY, 1000, profile=LiveFeedProfile.SILENT)
        self.assertFalse(d_al_sil.emit)

        # Alert arms feed hold; lower-priority FEED during hold queues (does NOT interrupt!)
        d_al = eng.evaluate(
            "Nuovo avviso importante: Consiglio",
            SpeechPriority.ALERT,
            SpeechPolicy.INTERRUPT_LOWER_ONLY,
            1000,
            profile=LiveFeedProfile.STANDARD,
        )
        self.assertTrue(d_al.emit)
        self.assertTrue(d_al.interrupt)
        self.assertGreater(eng.feed_hold_until_ms, 1000)

        d_feed_hold = eng.evaluate(
            "Feed: Costruzione completata",
            SpeechPriority.FEED,
            SpeechPolicy.QUEUE_IF_BUSY,
            1200,
            profile=LiveFeedProfile.STANDARD,
        )
        self.assertTrue(d_feed_hold.emit)
        self.assertFalse(d_feed_hold.interrupt)
        self.assertEqual(d_feed_hold.reason, "queue_during_hold")

        # User navigation resets hold immediately
        eng.reset_feed_hold(1300)
        self.assertEqual(eng.feed_hold_until_ms, 0)
        self.assertEqual(eng.current_priority, SpeechPriority.USER_NAV)

        # CRITICAL preempts lower priority and records speaking window
        d_crit = eng.evaluate(
            "Sovrano in fin di vita",
            SpeechPriority.CRITICAL,
            SpeechPolicy.INTERRUPT_LOWER_OR_EQUAL,
            1400,
            profile=LiveFeedProfile.ESSENTIAL,
        )
        self.assertTrue(d_crit.emit)
        self.assertTrue(d_crit.interrupt)
        self.assertTrue(eng.is_critical_speaking(1500))

        # Editing mode / Help overlay defers CRITICAL without dropping it
        d_def = eng.evaluate(
            "Territorio sotto razzia",
            SpeechPriority.CRITICAL,
            SpeechPolicy.INTERRUPT_LOWER_OR_EQUAL,
            1600,
            editing_mode=True,
            profile=LiveFeedProfile.STANDARD,
        )
        self.assertFalse(d_def.emit)
        self.assertTrue(d_def.deferred)
        self.assertEqual(eng.pop_deferred_critical(), ["Territorio sotto razzia"])
        self.assertEqual(eng.pop_deferred_critical(), [])

    def test_notification_history_buffer_cap_dedupe_and_navigation(self) -> None:
        buf = NotificationHistoryBuffer(capacity=100)
        self.assertEqual(buf.navigate("prev"), ("empty", "Nessuna notifica recente."))

        self.assertTrue(buf.record("Prima notifica", "feed", SpeechPriority.FEED))
        # Adjacent duplicate suppressed
        self.assertFalse(buf.record("  prima   notifica ", "feed", SpeechPriority.FEED))
        self.assertTrue(buf.record("Seconda notifica", "alert", SpeechPriority.ALERT))
        self.assertTrue(buf.record("Terza notifica", "toast", SpeechPriority.FEED))
        self.assertEqual(buf.size(), 3)

        # First prev starts on newest
        self.assertEqual(buf.navigate("prev"), ("spoken", "Terza notifica, 3 di 3"))
        self.assertEqual(buf.navigate("prev"), ("spoken", "Seconda notifica, 2 di 3"))
        self.assertEqual(buf.navigate("prev"), ("spoken", "Prima notifica, 1 di 3"))
        self.assertEqual(buf.navigate("prev"), ("boundary_start", "Inizio cronologia notifiche."))
        self.assertEqual(buf.navigate("next"), ("spoken", "Seconda notifica, 2 di 3"))
        self.assertEqual(buf.navigate("last"), ("spoken", "Terza notifica, 3 di 3"))
        self.assertEqual(buf.navigate("next"), ("boundary_end", "Fine cronologia notifiche."))
        self.assertEqual(buf.navigate("first"), ("spoken", "Prima notifica, 1 di 3"))

        # Circular cap 100
        for i in range(110):
            buf.record(f"Voce {i}", "feed", SpeechPriority.FEED)
        self.assertEqual(buf.size(), 100)

    def test_controller_default_standard_profile_cycling_burst_and_history_shortcuts(self) -> None:
        now_ms = [1000]
        prov = FakeProvider(
            UISnapshot(
                status=ProviderStatus.READY,
                pid=1,
                viewport_w=1920,
                viewport_h=1080,
                feed_messages=("Storia iniziale",),
                alert_count=1,
                alert_labels=("Decisione disponibile",),
            )
        )
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink, clock_ms=lambda: now_ms[0]), clock_ms=lambda: now_ms[0])

        # Standard profile is active by default
        self.assertEqual(ctrl.live_feed_profile, LiveFeedProfile.STANDARD)
        self.assertTrue(ctrl.live_feed_speech)

        # First poll establishes baseline without chatter burst, and populates initial history
        ctrl.poll_once()
        self.assertEqual(sink.speeches, [])

        # 3 new feed items in one tick -> grouped into ONE anti-spam summary, all 3 saved in 100-item history
        now_ms[0] = 20000
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Messaggio 3", "Messaggio 2", "Messaggio 1", "Storia iniziale"),
            alert_count=2,
            alert_labels=("Decisione disponibile", "Sovrano in fin di vita"),
        )
        ctrl.poll_once()
        spoken_msgs = [t for t, _ in sink.speeches]
        self.assertTrue(any("3 nuovi messaggi" in t for t in spoken_msgs))
        self.assertTrue(any("Sovrano in fin di vita" in t for t in spoken_msgs))

        # Critical alert is currently speaking (now=20000 < speaking_until); history_prev is blocked to protect critical speech
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("history_prev"))
        self.assertEqual(sink.speeches, [])

        # Once critical speaking finishes, history_prev and history_first work on the fly
        now_ms[0] = 35000
        self.assertTrue(ctrl.dispatch_action("history_last"))
        self.assertTrue(any("Avviso importante" in t for t, _ in sink.speeches))
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("history_first"))
        self.assertTrue(any("Storia iniziale" in t for t, _ in sink.speeches))

        # Cycle profiles: STANDARD -> ESSENTIAL -> SILENT -> STANDARD
        self.assertEqual(next_profile(LiveFeedProfile.STANDARD), LiveFeedProfile.ESSENTIAL)
        self.assertTrue(ctrl.dispatch_action("toggle_live_feed_speech"))
        self.assertEqual(ctrl.live_feed_profile, LiveFeedProfile.ESSENTIAL)
        self.assertTrue(ctrl.live_feed_speech)

        self.assertTrue(ctrl.dispatch_action("toggle_live_feed_speech"))
        self.assertEqual(ctrl.live_feed_profile, LiveFeedProfile.SILENT)
        self.assertFalse(ctrl.live_feed_speech)

        self.assertTrue(ctrl.dispatch_action("toggle_live_feed_speech"))
        self.assertEqual(ctrl.live_feed_profile, LiveFeedProfile.STANDARD)
        self.assertTrue(ctrl.live_feed_speech)

    def test_simplified_2zone_notifications_center_and_classifiers(self) -> None:
        alert_norm = WidgetNode(10, "action_icon", "CPdxGuiButton", WidgetKind.BUTTON, "Decisione disponibile", interactive=True)
        alert_crit = WidgetNode(11, "action_icon", "CPdxGuiButton", WidgetKind.BUTTON, "Sovrano in fin di vita", interactive=True)
        diplo = WidgetNode(12, "action_icon", "CPdxGuiButton", WidgetKind.BUTTON, "Alleanza proposta", interactive=True)
        sugg = WidgetNode(13, "suggestions_button", "CPdxGuiButton", WidgetKind.BUTTON, "2", interactive=True)
        entries = (
            FeedEntry("Pace firmata", category_key="diplomacy", can_open=True),
            FeedEntry("Matrimonio celebrato", category_key="family", can_open=False),
        )
        dlg = build_message_feed_dialog(
            entries,
            "Re Roberto, 1066",
            alert_count=2,
            alert_nodes=(alert_norm, alert_crit),
            diplomatic_nodes=(diplo,),
            suggestions_button=sugg,
            unread_suggestions_count=2,
            has_dangerous_suggestion=True,
            toast_history=("Raccolto scarso",),
        )
        self.assertEqual(len(dlg.zones), 1)
        self.assertEqual(dlg.zones[0].key, "active_actions")

        # No feed_status_card header clutter; critical alert ordered first
        names_z0 = [w.name for w in dlg.zones[0].items]
        self.assertNotIn("feed_status_card", names_z0)
        self.assertEqual(dlg.zones[0].items[0].label, "Sovrano in fin di vita")
        self.assertEqual(dlg.zones[0].items[1].label, "Alleanza proposta")
        self.assertEqual(dlg.zones[0].items[2].label, "Decisione disponibile")

        self.assertEqual(classify_alert_priority("action_being_raided"), SpeechPriority.CRITICAL)
        self.assertEqual(classify_alert_priority("Decisione disponibile"), SpeechPriority.ALERT)
        self.assertEqual(classify_feed_entry_priority("war", "Assedio finito"), SpeechPriority.FEED)
        self.assertEqual(classify_feed_entry_priority("court", "Consigliere nominato"), SpeechPriority.FEED)
        self.assertEqual(classify_feed_entry_priority("war", "Battaglia vinta a Milano"), SpeechPriority.FEED)
        self.assertEqual(classify_feed_entry_priority("war", "Il Duca ti ha dichiarato guerra a sorpresa"), SpeechPriority.CRITICAL)
        self.assertEqual(classify_feed_entry_priority("events", "ha dichiarato guerra a te"), SpeechPriority.CRITICAL)

    def test_action_items_expanded_with_zero_or_one_suggestion_and_c06_alert_icon_fix(self) -> None:
        # 1. Collapsed action_items stays HUD
        collapsed = RawContainer(
            100,
            "hud_layer",
            "action_items",
            (
                RawNode(1, "suggestions_button", "CPdxGuiButton", WidgetKind.BUTTON, "0", interactive=True, client_point=ScreenPoint(900, 30)),
            ),
        )
        scrs_c, _, _ = classify_containers([collapsed], include_labels=False, hud_mode=False)
        self.assertFalse(any(s.screen_key == "action_items" for s in scrs_c))

        # 2. Expanded action_items with ONLY 1 interactive suggestion + button_close is NOT hidden as HUD
        expanded = RawContainer(
            101,
            "hud_layer",
            "action_items",
            (
                RawNode(1, "suggestions_button", "CPdxGuiButton", WidgetKind.BUTTON, "1", interactive=True, client_point=ScreenPoint(900, 30)),
                RawNode(2, "button_close", "CPdxGuiButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/action_items/expanded_action_items/button_close", client_point=ScreenPoint(950, 80)),
            ),
        )
        scrs_e, _, _ = classify_containers([expanded], include_labels=False, hud_mode=False)
        self.assertTrue(any(s.screen_key == "action_items" for s in scrs_e))

        # 3. C-06 on action_icon: alert_count drop confirms OK without false "Impossibile aprire"
        now_ms = [1000]
        raw_alert = RawContainer(
            200,
            "hud_layer",
            "ingame_topbar",
            (
                RawNode(
                    501,
                    "action_icon",
                    "CPdxGuiButton",
                    WidgetKind.BUTTON,
                    "Decisione disponibile",
                    interactive=True,
                    path="/ingame_topbar/alerts/action_icon",
                    client_point=ScreenPoint(400, 30),
                    width=40,
                    height=40,
                ),
            ),
        )
        s0 = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=2)
        s1 = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=1)
        prov = FakeProvider(s0)
        prov._raw = (raw_alert,)  # type: ignore[attr-defined]
        # Attach last_raw_containers so extract_hud_notification_buckets populates alerts
        prov.last_raw_containers = lambda: prov._raw  # type: ignore[attr-defined]
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink, clock_ms=lambda: now_ms[0]), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()
        ctrl.dispatch_action("open_notifications_category:active_actions")
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))

        now_ms[0] = 1100
        prov._raw = ()  # type: ignore[attr-defined]
        prov.snapshot = s1
        ctrl.poll_once()
        self.assertFalse(any("Impossibile aprire" in t for t, _ in sink.speeches))
        self.assertTrue(any("Avviso attivato" in t for t, _ in sink.speeches))

        # 4. Also if action_icon merely pans camera (timeout reached without count change), confirm gracefully instead of false error
        prov._raw = (raw_alert,)  # type: ignore[attr-defined]
        prov.snapshot = s0
        ctrl.poll_once()
        ctrl.dispatch_action("open_notifications_category:active_actions")
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        now_ms[0] = 3500
        ctrl.poll_once()
        self.assertFalse(any("Impossibile aprire" in t for t, _ in sink.speeches))
        self.assertTrue(any("Avviso attivato" in t for t, _ in sink.speeches))

    def test_deferred_critical_queue_firstread_protection_court_and_silent_resync(self) -> None:
        now_ms = [1000]
        sink = FakeSpeechSink()
        pipe = SpeechPipeline(sink, clock_ms=lambda: now_ms[0])

        # 1. announce_screen_opened syncs USER_NAV so subsequent ALERT queues instead of truncating firstRead
        pipe.announce_screen_opened("Il Mio Reame", "Dominio e Leggi")
        d_al = pipe.speak_prioritized(
            "Nuovo avviso importante: Consiglio",
            SpeechPriority.ALERT,
            SpeechPolicy.INTERRUPT_LOWER_ONLY,
            profile=LiveFeedProfile.STANDARD,
        )
        self.assertTrue(d_al.emit)
        self.assertFalse(d_al.interrupt)

        # 2. Multiple deferred critical alerts drained via QUEUE_IF_BUSY never truncate each other
        sink.speeches.clear()
        now_ms[0] = 5000
        d1 = pipe.speak_prioritized("Emergenza 1: Razzia", SpeechPriority.CRITICAL, SpeechPolicy.INTERRUPT_LOWER_OR_EQUAL, editing_mode=True)
        d2 = pipe.speak_prioritized("Emergenza 2: Erede", SpeechPriority.CRITICAL, SpeechPolicy.INTERRUPT_LOWER_OR_EQUAL, editing_mode=True)
        self.assertTrue(d1.deferred and d2.deferred)
        pipe.speak_interrupt("Modifica testo terminata", allow_duplicate=True)
        for msg in pipe.priority_engine.pop_deferred_critical():
            pipe.speak_prioritized(msg, SpeechPriority.CRITICAL, SpeechPolicy.QUEUE_IF_BUSY)
        crit_speeches = [(t, intr) for t, intr in sink.speeches if t.startswith("Emergenza")]
        self.assertEqual(len(crit_speeches), 2)
        self.assertTrue(all(not intr for _, intr in crit_speeches))

        # 3. Court category speaks in STANDARD; SILENT keeps zero-RPM, syncs history on-demand, and avoids burst when unmuting
        class _FakeWR:
            def __init__(self) -> None:
                self.calls = 0
                self.entries: tuple[FeedEntry, ...] = (
                    FeedEntry("Manufatto forgiato", category_key="court", group_label="Corte"),
                )

            def read_native_message_feed(self, limit: int = 30):
                self.calls += 1
                return tuple(e.text for e in self.entries)

            def last_cached_feed_entries(self):
                return self.entries

        wr = _FakeWR()
        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080))
        sink2 = FakeSpeechSink()
        clk2 = [1000]
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink2, clock_ms=lambda: clk2[0]), clock_ms=lambda: clk2[0], world_reader=wr)
        ctrl.poll_once()
        sink2.speeches.clear()
        wr.entries = (
            FeedEntry("Manufatto forgiato", category_key="court", group_label="Corte"),
            FeedEntry("Consigliere reale nominato", category_key="court", group_label="Consiglio"),
        )
        clk2[0] = 5000
        ctrl.poll_once()
        self.assertTrue(any("Consigliere reale nominato" in t for t, _ in sink2.speeches))

        # Switch STANDARD -> ESSENTIAL -> SILENT
        ctrl.dispatch_action("toggle_live_feed_speech")
        ctrl.dispatch_action("toggle_live_feed_speech")
        self.assertEqual(ctrl.live_feed_profile, LiveFeedProfile.SILENT)
        calls_before_silent = wr.calls
        wr.entries = (
            FeedEntry("Manufatto forgiato", category_key="court", group_label="Corte"),
            FeedEntry("Consigliere reale nominato", category_key="court", group_label="Consiglio"),
            FeedEntry("Messaggio silenzioso 1", category_key="events"),
            FeedEntry("Messaggio silenzioso 2", category_key="war"),
        )
        clk2[0] = 6000
        ctrl.poll_once()
        self.assertEqual(wr.calls, calls_before_silent)

        # On-demand history navigation in SILENT reads native feed into history
        sink2.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("history_last"))
        self.assertGreater(wr.calls, calls_before_silent)
        self.assertTrue(any("Messaggio silenzioso 2" in t for t, _ in sink2.speeches))

        # Switching SILENT -> STANDARD syncs baseline without flooding stale unread items
        wr.entries = wr.entries + (FeedEntry("Messaggio silenzioso 3", category_key="war"),)
        ctrl.dispatch_action("toggle_live_feed_speech")
        self.assertEqual(ctrl.live_feed_profile, LiveFeedProfile.STANDARD)
        sink2.speeches.clear()
        clk2[0] = 7000
        ctrl.poll_once()
        self.assertFalse(any("Messaggio silenzioso 3" in t for t, _ in sink2.speeches))

        # New message arriving AFTER unmuting DOES speak normally, and alert oscillation is deduplicated
        wr.entries = wr.entries + (FeedEntry("Nuovo messaggio post-riattivazione", category_key="war"),)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=1, alert_labels=("Decisione",))
        clk2[0] = 8000
        ctrl.poll_once()
        self.assertTrue(any("Nuovo messaggio post-riattivazione" in t for t, _ in sink2.speeches))

        # Alert oscillation 1 -> 0 -> 1 within 15s deduplicated
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=0, alert_labels=())
        clk2[0] = 9000
        ctrl.poll_once()
        sink2.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=1, alert_labels=("Decisione",))
        clk2[0] = 10000
        ctrl.poll_once()
        self.assertFalse(any("Nuovo avviso importante: Decisione" in t for t, _ in sink2.speeches))

        # Opening a screen via ctrl.dispatch_action preserves USER_NAV speaking_until_ms across notify_user_action
        clk2[0] = 30000
        sink2.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_notifications_category:active_actions"))
        # 400ms later (well past 200ms) an ALERT arrives -> must queue behind firstRead instead of interrupting
        clk2[0] = 30400
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=2, alert_labels=("Decisione", "Nuovo consiglio"))
        ctrl.poll_once()
        al_speeches = [(t, intr) for t, intr in sink2.speeches if "Nuovo consiglio" in t]
        self.assertEqual(len(al_speeches), 1)
        self.assertFalse(al_speeches[0][1])


if __name__ == "__main__":
    unittest.main()
