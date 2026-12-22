# -*- coding: UTF-8 -*-
"""Lotto R10 tests: native tab-switch feedback, foreground autofocus, automatic readout, and v1.9.0 alignment."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = ROOT / "addon"

if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.notifications_catalog import NATIVE_ALT_F_SCREEN_KEYS  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.tactical_map import (  # noqa: E402
    ArmySnapshot,
    TacticalWorldSnapshot,
)


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, *, interrupt: bool = True) -> None:
        self.speeches.append((text, interrupt))

    def silence(self) -> None:
        pass

    def play_earcon(self, name: str) -> None:
        pass

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        self.tones.append((hz, duration_ms, volume))


class _FakeProvider:
    def __init__(self, snapshot: UISnapshot, raw_containers: tuple[RawContainer, ...] = ()) -> None:
        self.snapshot = snapshot
        self.raw_containers = raw_containers

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snapshot

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        return self.raw_containers

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""


class _FakeExecutor:
    def click_widget(self, node: WidgetNode, *, right_click: bool = False, pre_hover: bool = False, hover_wait_s: float = 0.0) -> bool:
        return True

    def click_screen_center(self, *, right_click: bool = False) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        return True

    def park_cursor(self, force: bool = False) -> bool:
        return True


class _FakeWorldReader:
    def read_camera_province(self):
        return None

    def read_game_clock(self):
        return ("15 settembre 1066", True, 3)

    def read_native_message_feed(self):
        return None

    def read_tactical_world(self, max_armies: int = 128) -> TacticalWorldSnapshot:
        return TacticalWorldSnapshot(
            in_game=True,
            date_text="15 settembre 1066",
            is_paused=True,
            game_speed=3,
            armies=(ArmySnapshot(1, 0x10, "Armata 1", 1200, 1, True, False, 10, "b_roma"),),
        )


def _mk_my_realm_screen(selected_tab: str) -> ScreenDialog:
    tabs = (
        WidgetNode(1, "tab_domain", "CPdxGuiPushButton", WidgetKind.TAB, "Dominio", zone_key="tabs", selected=(selected_tab == "Dominio"), client_point=ScreenPoint(10, 10)),
        WidgetNode(2, "tab_vassals", "CPdxGuiPushButton", WidgetKind.TAB, "Vassalli", zone_key="tabs", selected=(selected_tab == "Vassalli"), client_point=ScreenPoint(50, 10)),
        WidgetNode(3, "tab_succession", "CPdxGuiPushButton", WidgetKind.TAB, "Successione", zone_key="tabs", selected=(selected_tab == "Successione"), client_point=ScreenPoint(90, 10)),
    )
    return ScreenDialog(
        10,
        "my_realm_window",
        "Il Mio Reame",
        False,
        (
            ScreenZone("tabs", "Schede", tabs),
            ScreenZone("realm_overview", "Sintesi Reame", (WidgetNode(4, "ov", "SummaryLabel", WidgetKind.LABEL, "Dominio 4 su 5", zone_key="realm_overview"),)),
            ScreenZone("domain_holdings", "Dominio e Contee", (WidgetNode(5, "dom1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Contea di Roma", zone_key="domain_holdings", client_point=ScreenPoint(20, 80)),)),
            ScreenZone("vassals_and_subjects", "Vassalli e Tributari", (WidgetNode(6, "vas1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Duca di Spoleto", zone_key="vassals_and_subjects", client_point=ScreenPoint(20, 120)),)),
            ScreenZone("succession_and_heirs", "Successione ed Eredi", (WidgetNode(7, "suc1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Primo Erede: Pietro", zone_key="succession_and_heirs", client_point=ScreenPoint(20, 160)),)),
        ),
        summary_text="Regno d'Italia",
    )


def _mk_character_screen(selected_tab: str | None) -> ScreenDialog:
    tabs = (
        WidgetNode(11, "family_button", "CPdxGuiPushButton", WidgetKind.TAB, "Famiglia", zone_key="tabs", selected=(selected_tab == "Famiglia"), client_point=ScreenPoint(10, 40)),
        WidgetNode(12, "court_button", "CPdxGuiPushButton", WidgetKind.TAB, "Corte", zone_key="tabs", selected=(selected_tab == "Corte"), client_point=ScreenPoint(50, 40)),
    )
    content_label = "Cortigiano Goffredo" if selected_tab == "Corte" else "Coniuge Adelaide"
    return ScreenDialog(
        20,
        "character_window",
        "Re Desiderio",
        False,
        (
            ScreenZone("stats_and_traits", "Sintesi e Tratti", (WidgetNode(10, "char_id", "SummaryLabel", WidgetKind.LABEL, "Re Desiderio, Marziale 14", zone_key="stats_and_traits"),)),
            ScreenZone("tabs", "Schede", tabs),
            ScreenZone("relations_and_court", "Famiglia, Corte e Vassalli", (WidgetNode(13, "rc1", "CPdxGuiPushButton", WidgetKind.BUTTON, content_label, zone_key="relations_and_court", client_point=ScreenPoint(30, 200)),)),
        ),
        summary_text="Re Desiderio, Marziale 14",
    )


class R10WindowShortcutsAutofocusAndReleaseTests(unittest.TestCase):
    def test_r101_native_tab_switch_routes_to_content_zone_and_no_double_speech_on_c06(self) -> None:
        now = [1000]
        sink = _FakeSink()
        prov = _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_my_realm_screen("Dominio"),)))
        ctrl = AccessibilityController(prov, _FakeExecutor(), SpeechPipeline(sink), clock_ms=lambda: now[0])
        ctrl.poll_once()

        # 1) Native Control+2 switches tab to Vassalli: cursor jumps directly to vassals_and_subjects and announces
        sink.speeches.clear()
        sink.tones.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_my_realm_screen("Vassalli"),))
        ctrl.poll_once()
        self.assertEqual(len(sink.speeches), 1)
        spoken, interrupt = sink.speeches[0]
        self.assertTrue(interrupt)
        self.assertIn("Scheda Vassalli", spoken)
        self.assertIn("Vassalli e Tributari", spoken)
        self.assertIn("Duca di Spoleto", spoken)
        self.assertTrue(any(hz == 520.0 for hz, _, _ in sink.tones))

        # 2) In character_window: initial frame without selected tab must NOT fire spurious speech
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_character_screen(None),))
        ctrl.poll_once()
        sink.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_character_screen("Famiglia"),))
        ctrl.poll_once()
        self.assertEqual(sink.speeches, [])

        # Dynamic counter change inside selected tab (e.g. "Famiglia, 11" vs "Famiglia, 12") must NOT trigger tab switch
        dyn_1_tab = ScreenDialog(
            20,
            "character_window",
            "Re Desiderio",
            False,
            (
                _mk_character_screen("Famiglia").zones[0],
                ScreenZone("tabs", "Schede", (WidgetNode(11, "family_button", "CPdxGuiPushButton", WidgetKind.TAB, "Famiglia, 11", zone_key="tabs", selected=True, client_point=ScreenPoint(10, 40)),)),
                ScreenZone("relations_and_court", "Famiglia", (
                    WidgetNode(13, "rc1", "CPdxGuiPushButton", WidgetKind.BUTTON, "A", zone_key="relations_and_court", client_point=ScreenPoint(30, 200)),
                    WidgetNode(14, "rc2", "CPdxGuiPushButton", WidgetKind.BUTTON, "B", zone_key="relations_and_court", client_point=ScreenPoint(30, 240)),
                )),
            ),
            summary_text="Re Desiderio, Marziale 14",
        )
        dyn_2_tab = ScreenDialog(
            20,
            "character_window",
            "Re Desiderio",
            False,
            (
                dyn_1_tab.zones[0],
                ScreenZone("tabs", "Schede", (WidgetNode(11, "family_button", "CPdxGuiPushButton", WidgetKind.TAB, "Famiglia, 12", zone_key="tabs", selected=True, client_point=ScreenPoint(10, 40)),)),
                dyn_1_tab.zones[2],
            ),
            summary_text="Re Desiderio, Marziale 14",
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(dyn_1_tab,))
        ctrl.poll_once()
        ctrl.dispatch_action("next_zone")
        ctrl.dispatch_action("next_zone")
        ctrl.dispatch_action("next_item")
        self.assertEqual(ctrl._get_cursor(dyn_1_tab), (2, 1))
        sink.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(dyn_2_tab,))
        ctrl.poll_once()
        self.assertEqual(sink.speeches, [])
        self.assertEqual(ctrl._get_cursor(dyn_2_tab), (2, 1))

        # Restore clean character_window with Famiglia and switch to Corte
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_character_screen("Famiglia"),))
        ctrl.poll_once()
        sink.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_character_screen("Corte"),))
        ctrl.poll_once()
        self.assertEqual(len(sink.speeches), 1)
        self.assertIn("Scheda Corte", sink.speeches[0][0])
        self.assertIn("Cortigiano Goffredo", sink.speeches[0][0])

        # 3) Add-on click via C-06 must NOT double-announce "Scheda Famiglia" when _pending confirms
        ctrl._cursor_by_screen["character_window"] = (1, 0)  # Famiglia tab button
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        now[0] = 1030  # < 60ms min_confirm_ms
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_character_screen("Famiglia"),))
        ctrl.poll_once()
        now[0] = 1120  # >= 60ms confirm
        ctrl.poll_once()
        self.assertFalse(any(t.startswith("Scheda ") for t, _ in sink.speeches), f"Doppio annuncio C-06: {sink.speeches}")

        # 4) Tabs without unique name distinguished by numeric label (e.g. holding_view "Possedimento 1" / "Possedimento 2") trigger cleanly
        def _mk_holding_scr(sel: int) -> ScreenDialog:
            return ScreenDialog(
                50,
                "holding_view",
                "Contea di Roma",
                False,
                (
                    ScreenZone("tabs", "Possedimenti", (
                        WidgetNode(51, "", "CPdxGuiPushButton", WidgetKind.TAB, "Possedimento 1", zone_key="tabs", selected=(sel == 1)),
                        WidgetNode(52, "", "CPdxGuiPushButton", WidgetKind.TAB, "Possedimento 2", zone_key="tabs", selected=(sel == 2)),
                    )),
                    ScreenZone("main", "Edifici", (WidgetNode(53, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, f"Edificio {sel}", zone_key="main"),)),
                ),
            )

        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_holding_scr(1),))
        ctrl.poll_once()
        sink.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(_mk_holding_scr(2),))
        ctrl.poll_once()
        self.assertEqual(len(sink.speeches), 1)
        self.assertIn("Scheda Possedimento 2", sink.speeches[0][0])
        self.assertIn("Edificio 2", sink.speeches[0][0])

    def test_r101_window_native_shortcuts_passthrough_verification(self) -> None:
        ck3_src = (ADDON_ROOT / "appModules" / "ck3.py").read_text(encoding="utf-8")
        tree = ast.parse(ck3_src)
        mapped_gestures: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("script_"):
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call):
                        for kw in dec.keywords:
                            if kw.arg == "gesture":
                                mapped_gestures.add(ast.literal_eval(kw.value).lower())
                            elif kw.arg == "gestures":
                                mapped_gestures.update(g.lower() for g in ast.literal_eval(kw.value))
        # Control+1..9, Alt+1..5, Tab, V, C, Q are NOT intercepted by ck3.py
        for unmapped in ("kb:control+1", "kb:control+2", "kb:alt+1", "kb:tab", "kb:v", "kb:c", "kb:q"):
            self.assertNotIn(unmapped, mapped_gestures)

        # Left/Right pass through on normal buttons, Backspace passes when help closed, Alt+F passes on NATIVE_ALT_F_SCREEN_KEYS
        btn_scr = ScreenDialog(1, "royal_court_window", "Corte Reale", False, (ScreenZone("main", "Azioni", (WidgetNode(1, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Azione", client_point=ScreenPoint(10, 10)),)),))
        ctrl = AccessibilityController(_FakeProvider(UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(btn_scr,))), _FakeExecutor(), SpeechPipeline(_FakeSink()))
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("left_item"))
        self.assertFalse(ctrl.dispatch_action("right_item"))
        self.assertFalse(ctrl.dispatch_action("help_back"))

        for sk in sorted(NATIVE_ALT_F_SCREEN_KEYS):
            ctrl2 = AccessibilityController(
                _FakeProvider(UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(ScreenDialog(2, sk, sk, False, (ScreenZone("main", "C", ()),)),))),
                _FakeExecutor(),
                SpeechPipeline(_FakeSink()),
            )
            ctrl2.poll_once()
            self.assertFalse(ctrl2.dispatch_action("toggle_feed_mode", char="alt"))

    def test_r102_all_virtual_modes_yield_foreground_and_announce_new_window(self) -> None:
        hud_scr = ScreenDialog(1, "hud_panel", "HUD", False, (ScreenZone("main", "Azioni", (WidgetNode(1, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Consiglio", client_point=ScreenPoint(10, 10)),)),))
        sub_scr = ScreenDialog(
            2,
            "council_window",
            "Il Consiglio",
            False,
            (ScreenZone("main", "Consiglieri", (WidgetNode(2, "c1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cancelliere Ugo", client_point=ScreenPoint(40, 80)),)),),
            summary_text="5 seggi attivi",
        )

        # Test all 5 virtual modes yielding cleanly to a newly opened window
        for mode_attr, enable_action in (
            ("_hud_mode", "toggle_hud_mode"),
            ("_map_radar_mode", "toggle_map_radar"),
            ("_tactical_war_mode", "toggle_tactical_war"),
            ("_feed_mode", "toggle_feed_mode"),
            ("_map_explorer_active", "toggle_map_explorer"),
        ):
            sink = _FakeSink()
            prov = _FakeProvider(UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(hud_scr,)))
            ctrl = AccessibilityController(prov, _FakeExecutor(), SpeechPipeline(sink), map_atlas=MapAtlas(), world_reader=_FakeWorldReader())
            ctrl.poll_once()
            self.assertTrue(ctrl.dispatch_action(enable_action))
            self.assertTrue(getattr(ctrl, mode_attr), f"{mode_attr} non attivato")

            sink.speeches.clear()
            prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(sub_scr, hud_scr))
            ctrl.poll_once()
            self.assertFalse(getattr(ctrl, mode_attr), f"{mode_attr} non ha ceduto il primo piano")
            self.assertEqual(ctrl.active_screen_key, "council_window")
            joined = " | ".join(t for t, _ in sink.speeches)
            self.assertIn("Il Consiglio", joined)
            self.assertIn("5 seggi attivi", joined)
            self.assertIn("Cancelliere Ugo", joined)

    def test_r102_background_instance_update_modal_protection_and_help_deferred_autofocus(self) -> None:
        parent_scr = ScreenDialog(
            10,
            "my_realm_window",
            "Il Mio Reame",
            False,
            (ScreenZone("domain_holdings", "Dominio", (
                WidgetNode(1, "d1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Roma", client_point=ScreenPoint(10, 10)),
                WidgetNode(2, "d2", "CPdxGuiPushButton", WidgetKind.BUTTON, "Capua", client_point=ScreenPoint(10, 40)),
            )),),
        )
        bg_char_v1 = ScreenDialog(
            20,
            "character_window",
            "Duca Guido",
            False,
            (ScreenZone("stats", "Sintesi", (WidgetNode(3, "c", "SummaryLabel", WidgetKind.LABEL, "Duca Guido", zone_key="stats"),)),),
        )
        bg_char_v2 = ScreenDialog(
            21,
            "character_window",
            "Papa Giovanni",
            False,
            (ScreenZone("stats", "Sintesi", (WidgetNode(4, "c", "SummaryLabel", WidgetKind.LABEL, "Papa Giovanni", zone_key="stats"),)),),
        )
        modal_popup_1 = ScreenDialog(
            30,
            "basic_confirmation_popup",
            "Conferma",
            True,
            (ScreenZone("main", "Richiesta", (
                WidgetNode(5, "ok", "CPdxGuiPushButton", WidgetKind.BUTTON, "Conferma azione", client_point=ScreenPoint(200, 200)),
                WidgetNode(6, "no", "CPdxGuiPushButton", WidgetKind.BUTTON, "Annulla azione", client_point=ScreenPoint(260, 200)),
            )),),
            summary_text="Vuoi procedere con la decisione?",
        )

        sink = _FakeSink()
        prov = _FakeProvider(UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(parent_scr, bg_char_v1)))
        ctrl = AccessibilityController(prov, _FakeExecutor(), SpeechPipeline(sink))
        ctrl.poll_once()
        # Move parent cursor to Capua (item 1)
        ctrl.dispatch_action("next_item")
        self.assertEqual(ctrl._get_cursor(parent_scr), (0, 1))

        # 1) Background instance change on character_window (when active screen is non-modal parent) brings it to foreground!
        sink.speeches.clear()
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(parent_scr, bg_char_v2))
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "character_window")
        self.assertIn("Papa Giovanni", " ".join(t for t, _ in sink.speeches))

        # 2) Open modal popup, move cursor to item 1 ("Annulla azione"), verify non-modal background update & load_screen do NOT steal focus!
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(modal_popup_1, parent_scr, bg_char_v1))
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "basic_confirmation_popup")
        ctrl.dispatch_action("next_item")
        self.assertEqual(ctrl._get_cursor(modal_popup_1), (0, 1))

        load_bg_1 = ScreenDialog(90, "load_screen", "Suggerimento 1", False, ())
        load_bg_2 = ScreenDialog(91, "load_screen", "Suggerimento 2", False, ())
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(modal_popup_1, parent_scr, bg_char_v2, load_bg_1))
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "basic_confirmation_popup")
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(modal_popup_1, parent_scr, bg_char_v2, load_bg_2))
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "basic_confirmation_popup")

        # 3) Close modal: returns to parent_scr preserving parent cursor on Capua (item 1); reopen modal with same title resets cursor
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(parent_scr,))
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "my_realm_window")
        self.assertEqual(ctrl._get_cursor(parent_scr), (0, 1))

        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(modal_popup_1, parent_scr))
        ctrl.poll_once()
        self.assertEqual(ctrl._get_cursor(modal_popup_1), (0, 0))

        # Cycle screen updates _last_selected_tabs_by_screen for destination window
        realm_tabs = _mk_my_realm_screen("Vassalli")
        char_tabs = _mk_character_screen("Corte")
        ctrl._last_selected_tabs_by_screen["character_window"] = (("tabs", "family_button", "Famiglia"),)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(realm_tabs, char_tabs))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("cycle_screen"))
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertEqual(sink.speeches, [])

        # toggle_enabled clears _prev_open_instances and _last_selected_tabs_by_screen cleanly
        ctrl.toggle_enabled()
        self.assertEqual(ctrl._prev_open_instances, {})
        self.assertEqual(ctrl._last_selected_tabs_by_screen, {})
        ctrl.toggle_enabled()
        ctrl.poll_once()

        # 4) Window opened while help overlay is active gets autofocused & read right after Escape closes help
        ctrl.dispatch_action("toggle_context_help")
        self.assertTrue(ctrl.help_overlay_open)
        new_event = ScreenDialog(40, "character_event", "Messaggio Urgente", True, (ScreenZone("main", "Testo", (WidgetNode(9, "o1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ho capito", client_point=ScreenPoint(100, 100)),)),))
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(new_event, parent_scr))
        ctrl.poll_once()
        self.assertTrue(ctrl.help_overlay_open)
        ctrl.dispatch_action("back")
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "character_event")
        self.assertIn("Messaggio Urgente", " ".join(t for t, _ in sink.speeches))

    def test_r102_announce_screen_with_current_no_duplication_and_summary_enrichment(self) -> None:
        # Summary already contained in first item (SummaryLabel) without duplication!
        sink = _FakeSink()
        dup_scr = ScreenDialog(
            1,
            "character_window",
            "Re Pietro",
            False,
            (ScreenZone("stats", "Sintesi", (WidgetNode(1, "id", "SummaryLabel", WidgetKind.LABEL, "Re Pietro, Marziale 16, Tesoro 400"),)),),
            summary_text="Re Pietro, Marziale 16",
        )
        ctrl = AccessibilityController(_FakeProvider(UISnapshot(ProviderStatus.READY, 1, 1920, 1080, screens=(dup_scr,))), _FakeExecutor(), SpeechPipeline(sink))
        ctrl.poll_once()
        self.assertEqual(sink.speeches[0], ("Re Pietro", True))
        self.assertEqual(sink.speeches[1][0].count("Marziale 16"), 1)

    def test_r103_release_version_190_consistency(self) -> None:
        self.assertEqual(ADDON_VERSION, "1.9.3")
        manifest_txt = (ADDON_ROOT / "manifest.ini").read_text(encoding="utf-8")
        self.assertRegex(manifest_txt, r"(?m)^version\s*=\s*1\.9\.3\s*$")


if __name__ == "__main__":
    unittest.main()
