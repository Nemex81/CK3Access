# -*- coding: UTF-8 -*-
"""Unit tests for S11.3: TransitionBurstGuard, preload storm filtering, and ghost subwindow suppression."""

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
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.opening_summary import TransitionBurstGuard  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.trade_windows_classifier import classify_trade_market_and_subwindows  # noqa: E402


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[str] = []

    def speak(self, text: str, interrupt: bool = False) -> None:
        self.speeches.append(text)

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        return None


class _FakeExecutor:
    def click_widget(self, *args, **kwargs) -> bool:
        return True

    def click_screen_center(self, *args, **kwargs) -> bool:
        return True

    def scroll_widget(self, *args, **kwargs) -> bool:
        return True

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def open_find_title(self, *args, **kwargs) -> bool:
        return True


class _MutableProv:
    def __init__(self, initial: UISnapshot) -> None:
        self.snapshot = initial

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snapshot

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def close(self) -> None:
        return None


def _make_scr(key: str, title: str, did: int, *, is_modal: bool = False) -> ScreenDialog:
    btn = WidgetNode(
        did * 10 + 1,
        "btn_main",
        "CPdxGuiPushButton",
        WidgetKind.BUTTON,
        f"Pulsante_{did}",
        client_point=ScreenPoint(100.0, 100.0),
    )
    return ScreenDialog(
        dialog_id=did,
        screen_key=key,
        title=title,
        is_modal=is_modal,
        zones=(ScreenZone("main", "Principale", (btn,)),),
    )


class TestS113TransitionBurstAndFlash(unittest.TestCase):
    def test_burst_guard_unit_settle_cap_empty_and_disarm(self) -> None:
        g = TransitionBurstGuard(settle_ms=750, max_hold_ms=5000)
        self.assertFalse(g.is_armed)
        self.assertTrue(g.begin_exit_hold(1000, "mainmenu_panel_bottom", ("mainmenu_panel_bottom", 1, "Menu")))

        g.arm(1000, origin_screen_key="load_screen")
        self.assertTrue(g.is_armed)
        self.assertFalse(g.begin_exit_hold(1200, "ruler_designer", ("ruler_designer", 2, "Ruler")))
        self.assertFalse(g.observe(1500, "royal_court_window", ("royal_court_window", 3, "Court")))
        self.assertFalse(g.observe(1800, "mainmenu_panel_bottom", ("mainmenu_panel_bottom", 4, "Menu")))
        self.assertFalse(g.observe(2400, "mainmenu_panel_bottom", ("mainmenu_panel_bottom", 4, "Menu")))
        self.assertTrue(g.observe(2550, "mainmenu_panel_bottom", ("mainmenu_panel_bottom", 4, "Menu")))
        self.assertFalse(g.is_armed)

        # Settle on empty map disarms silently
        g.arm(3000)
        self.assertFalse(g.begin_exit_hold(3100, "", ("", 0, "")))
        self.assertFalse(g.observe(3900, "", ("", 0, "")))
        self.assertFalse(g.is_armed)

        # Hard cap releases current real screen even while oscillating
        g.arm(4000)
        self.assertFalse(g.begin_exit_hold(4000, "a", ("a", 1, "A")))
        self.assertFalse(g.observe(7000, "b", ("b", 2, "B")))
        self.assertTrue(g.observe(9100, "c", ("c", 3, "C")))
        self.assertFalse(g.is_armed)

        # Disarm unlocks immediately
        g.arm(10000)
        self.assertFalse(g.begin_exit_hold(10100, "x", ("x", 1, "X")))
        g.disarm()
        self.assertFalse(g.is_armed)

        # Non-monotonic clock does not stall guard indefinitely
        g.arm(20000)
        self.assertFalse(g.begin_exit_hold(20100, "y", ("y", 1, "Y")))
        self.assertFalse(g.observe(19000, "y", ("y", 1, "Y")))
        self.assertTrue(g.observe(19800, "y", ("y", 1, "Y")))

    def test_empty_map_multi_tick_disarms_and_load_screen_read_keeps_guard_armed(self) -> None:
        clock = [1000]
        load_scr = _make_scr("load_screen", "Caricamento in corso", 10)
        event_scr = _make_scr("character_event", "Evento", 50)
        prov = _MutableProv(UISnapshot(status=ProviderStatus.READY, pid=1, screens=(load_scr,)))
        sink = _FakeSink()
        ctrl = AccessibilityController(
            prov,
            _FakeExecutor(),
            SpeechPipeline(sink, clock_ms=lambda: clock[0]),
            clock_ms=lambda: clock[0],
        )
        ctrl.poll_once()
        self.assertTrue(ctrl._transition_guard.is_armed)
        # Reading current item while still on load_screen must keep guard armed
        ctrl.dispatch_action("read_current")
        self.assertTrue(ctrl._transition_guard.is_armed)
        self.assertFalse(ctrl._transition_guard.is_holding)

        # Exit to empty map across multiple ticks -> disarms silently after settle_ms
        sink.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=())
        clock[0] += 150
        ctrl.poll_once()
        self.assertTrue(ctrl._transition_guard.is_holding)
        clock[0] += 800
        ctrl.poll_once()
        self.assertFalse(ctrl._transition_guard.is_armed)
        self.assertEqual(sink.speeches, [])

        # Subsequent event opens immediately without debounce delay
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(event_scr,))
        clock[0] += 150
        ctrl.poll_once()
        self.assertTrue(any("Evento" in s for s in sink.speeches))

    def test_holding_disarms_before_toggle_hud_and_does_not_starve_pending_timeout(self) -> None:
        from appModules.ck3_core.models import PendingActivation

        clock = [1000]
        load_scr = _make_scr("load_screen", "Caricamento in corso", 10)
        hud_scr = _make_scr("hud_panel", "Pannello HUD", 20)
        prov = _MutableProv(UISnapshot(status=ProviderStatus.READY, pid=1, screens=(load_scr,)))
        sink = _FakeSink()
        ctrl = AccessibilityController(
            prov,
            _FakeExecutor(),
            SpeechPipeline(sink, clock_ms=lambda: clock[0]),
            clock_ms=lambda: clock[0],
        )
        ctrl.poll_once()
        ctrl._pending = PendingActivation(
            action_type="click",
            screen_key="other_screen",
            widget_id=999,
            widget_label="Bottone Altro",
            before_sig="",
            created_ms=1000,
            min_confirm_ms=50,
            timeout_ms=1500,
        )
        clock[0] += 600
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(_make_scr("transient_a", "Trans A", 30),))
        ctrl.poll_once()
        self.assertTrue(ctrl._transition_guard.is_holding)
        self.assertIsNotNone(ctrl._pending)

        clock[0] += 1000
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(_make_scr("transient_b", "Trans B", 31),))
        ctrl.poll_once()
        self.assertTrue(ctrl._transition_guard.is_holding)
        self.assertIsNone(ctrl._pending)

        # Toggle HUD while is_holding must disarm BEFORE internal poll_once so announcement is not swallowed
        sink.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(hud_scr,))
        handled = ctrl.dispatch_action("toggle_hud_mode")
        self.assertTrue(handled)
        self.assertFalse(ctrl._transition_guard.is_holding)
        self.assertTrue(any("Pannello HUD" in s or "HUD" in s for s in sink.speeches))

        # Exiting load_screen while hud_quick_close is still pending must still start exit hold
        win_w = _make_scr("character_window", "Personaggio", 70)
        ctrl._pending = PendingActivation(
            action_type="hud_quick_close",
            screen_key="character_window",
            widget_id=701,
            widget_label="Chiudi",
            before_sig="",
            created_ms=clock[0],
            min_confirm_ms=50,
            timeout_ms=3000,
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(load_scr, win_w))
        clock[0] += 150
        ctrl.poll_once()
        self.assertTrue(ctrl._transition_guard.is_armed)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(_make_scr("transient_c", "Trans C", 71), win_w))
        clock[0] += 150
        ctrl.poll_once()
        self.assertTrue(ctrl._transition_guard.is_holding)

    def test_controller_suppresses_post_load_burst_to_single_announcement(self) -> None:
        clock = [1000]
        load_scr = _make_scr("load_screen", "Caricamento in corso", 10)
        main_scr = _make_scr("mainmenu_panel_bottom", "Menu Principale", 20)
        prov = _MutableProv(UISnapshot(status=ProviderStatus.READY, pid=1, screens=(load_scr,)))
        sink = _FakeSink()
        ctrl = AccessibilityController(
            prov,
            _FakeExecutor(),
            SpeechPipeline(sink, clock_ms=lambda: clock[0]),
            clock_ms=lambda: clock[0],
        )
        ctrl.poll_once()
        self.assertTrue(any("Caricamento in corso" in s for s in sink.speeches))
        sink.speeches.clear()

        for i in range(14):
            clock[0] += 150
            prov.snapshot = UISnapshot(
                status=ProviderStatus.READY,
                pid=1,
                screens=(_make_scr(f"transient_{i}", f"Transitorio {i}", 100 + i),),
            )
            ctrl.poll_once()
        self.assertEqual(sink.speeches, [])

        clock[0] += 150
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(main_scr,))
        ctrl.poll_once()
        self.assertEqual(sink.speeches, [])

        clock[0] += 800
        ctrl.poll_once()
        self.assertEqual(len([s for s in sink.speeches if "Menu Principale" in s]), 1)

    def test_controller_resign_to_mainmenu_announces_immediately(self) -> None:
        clock = [5000]
        resign_scr = _make_scr("ingame_resign_confirmation", "Conferma Uscita", 30, is_modal=True)
        main_scr = _make_scr("mainmenu_panel_bottom", "Menu Principale", 40)
        prov = _MutableProv(UISnapshot(status=ProviderStatus.READY, pid=1, screens=(resign_scr,)))
        sink = _FakeSink()
        ctrl = AccessibilityController(
            prov,
            _FakeExecutor(),
            SpeechPipeline(sink, clock_ms=lambda: clock[0]),
            clock_ms=lambda: clock[0],
        )
        ctrl.poll_once()
        sink.speeches.clear()

        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(main_scr,))
        ctrl.poll_once()
        self.assertTrue(any("Menu Principale" in s for s in sink.speeches))

    def test_preload_storm_filters_ghosts_but_keeps_load_screen_and_normal_save(self) -> None:
        c_login = RawContainer(
            1,
            "middle",
            "login_window",
            (RawNode(1, "btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Login", interactive=True),),
        )
        c_save = RawContainer(
            2,
            "middle",
            "save_game_window",
            (RawNode(2, "save_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salva", interactive=True),),
        )
        c_load = RawContainer(
            3,
            "middle",
            "load_screen",
            (RawNode(3, "hint", "CPdxGuiTextbox", WidgetKind.LABEL, "Suggerimento", interactive=False),),
        )
        dlgs, _, _ = classify_containers([c_login, c_save, c_load])
        self.assertEqual([d.screen_key for d in dlgs], ["load_screen"])

        # Legitimate save_game_window opened over pause menu is preserved
        c_pause = RawContainer(
            4,
            "middle",
            "ingame_pausemenu",
            (RawNode(4, "resume_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Riprendi", interactive=True),),
        )
        dlgs_norm, _, _ = classify_containers([c_pause, c_save])
        keys_norm = {d.screen_key for d in dlgs_norm}
        self.assertIn("save_game_window", keys_norm)

    def test_trade_market_empty_filter_only_subwindow_suppressed(self) -> None:
        cont = RawContainer(950, "middle", "trade_market_window")
        raw_nodes = (
            RawNode(
                1,
                "sort_trade_market_merchants",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Ordina commercianti",
                interactive=True,
                path="/middle/trade_market_window/cpdxguiwindow/merchants_sorting/sort_trade_market_merchants",
            ),
        )
        dlgs = classify_trade_market_and_subwindows(cont, raw_nodes, raw_nodes, include_labels=False)
        self.assertFalse(any(d.screen_key == "trade_market_traders_subwindow" for _, d in dlgs))


if __name__ == "__main__":
    unittest.main()
