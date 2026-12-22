# -*- coding: UTF-8 -*-
"""Test completi per S9 — Centro Comando Guerre (W1), Classificatori (W2), Bollettino e Allarmi (W3)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = PROJECT_ROOT / "addon"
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
from appModules.ck3_core.tactical_map import (  # noqa: E402
    ArmySnapshot,
    CombatSnapshot,
    SiegeSnapshot,
    TacticalWorldSnapshot,
    WarSnapshot,
    cardinal_direction_and_distance_it,
    format_army_entry,
    format_combat_entry,
    format_siege_entry,
)
from appModules.ck3_core.war_command_flow import (  # noqa: E402
    WarAlertMonitor,
    build_war_command_dialog,
    extract_hud_war_banners_and_actions,
    format_quick_war_bulletin,
)


class _DummySink:
    def __init__(self, spoken: list[str]) -> None:
        self._spoken = spoken

    def speak(self, text: str, interrupt: bool = False) -> None:
        self._spoken.append(text)

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        return None


class _DummyProvider:
    def __init__(self, raws: tuple[RawContainer, ...] = ()) -> None:
        self._raws = raws

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return UISnapshot(status=ProviderStatus.READY, pid=100, hwnd=1)

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        return self._raws

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def read_hovered_widget_id(self) -> int:
        return 0

    def is_widget_or_descendant(self, candidate_ptr: int, target_ptr: int, max_depth: int = 8) -> bool:
        return False

    def set_map_pins_enabled(self, enabled: bool) -> None:
        return None

    def close(self) -> None:
        return None


class _DummyExecutor:
    def __init__(self) -> None:
        self.found_titles: list[str] = []
        self.found_chars: list[str] = []

    def click_widget(self, *args, **kwargs) -> bool:
        return True

    def click_screen_center(self, *args, **kwargs) -> bool:
        return True

    def scroll_widget(self, *args, **kwargs) -> bool:
        return True

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        self.found_titles.append(query)
        return True

    def open_find_character(self, query: str) -> bool:
        self.found_chars.append(query)
        return True


class _DummyWorldReader:
    def __init__(self, snap: TacticalWorldSnapshot) -> None:
        self.snap = snap

    def read_tactical_world(self, max_armies: int = 128) -> TacticalWorldSnapshot:
        return self.snap

    def invalidate_cache(self) -> None:
        return None


class TestS9WarCommandAndAlerts(unittest.TestCase):
    def test_cardinal_direction_and_distance_ck3_orientation(self) -> None:
        self.assertEqual(cardinal_direction_and_distance_it(100.0, 100.0, 100.0, 300.0), "a Nord, vicino")
        self.assertEqual(cardinal_direction_and_distance_it(100.0, 300.0, 100.0, 100.0), "a Sud, vicino")
        self.assertEqual(cardinal_direction_and_distance_it(100.0, 100.0, 1000.0, 100.0), "a Est, lontano")
        self.assertEqual(cardinal_direction_and_distance_it(100.0, 100.0, 10.0, 10.0), "a Sud-Ovest, molto vicino")
        self.assertEqual(cardinal_direction_and_distance_it(100.0, 100.0, 110.0, 110.0), "stessa zona")

    def test_formatters_include_relation_and_direction(self) -> None:
        ref = (1000.0, 1000.0)
        enemy = ArmySnapshot(
            unit_id=2, army_id=20, name="Armata Ducale", soldiers=2400, owner_id=99,
            is_player=False, is_selected=False, province_id=10, province_key="c_roma",
            world_x=1000.0, world_z=1200.0, relation="enemy", in_player_realm=True,
        )
        txt = format_army_entry(enemy, ref_pos=ref)
        self.assertIn("Armata nemica", txt)
        self.assertIn("nel tuo territorio", txt)
        self.assertIn("a Nord, vicino", txt)

        siege = SiegeSnapshot(
            siege_id=5, province_id=10, province_key="c_roma",
            world_x=1000.0, world_z=1200.0, progress_pct=42, is_assaulting=True,
            relation="enemy_on_us", in_player_realm=True,
        )
        stxt = format_siege_entry(siege, ref_pos=ref)
        self.assertIn("Assedio a Roma (nemico su tuo territorio)", stxt)
        self.assertIn("assalto in corso", stxt)

        combat = CombatSnapshot(
            combat_id=7, province_id=10, province_key="c_roma",
            world_x=1000.0, world_z=1200.0, attacker_men=1800, defender_men=1200,
            relation="player",
        )
        ctxt = format_combat_entry(combat, ref_pos=ref)
        self.assertIn("Tua battaglia a Roma", ctxt)

    def test_extract_hud_war_banners_and_quick_actions(self) -> None:
        hud = RawContainer(
            1,
            "bottom_layer",
            "hud_bottom",
            (
                RawNode(
                    10, "war_btn_0", "CPdxGuiPushButton", WidgetKind.BUTTON, "",
                    interactive=True, client_point=ScreenPoint(1700, 980),
                    static_tooltip="Guerra di conquista per Capua",
                    path="/hud_bottom/wars/regular_wars/CPdxGuiWidget[0]/war_btn_0",
                ),
                RawNode(
                    11, "warscore", "CPdxGuiTextbox", WidgetKind.LABEL, "+100%",
                    interactive=False,
                    path="/hud_bottom/wars/regular_wars/CPdxGuiWidget[0]/warscore",
                ),
                RawNode(
                    12, "enforce_victory_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "",
                    interactive=False,
                    path="/hud_bottom/wars/regular_wars/CPdxGuiWidget[0]/enforce_victory_icon",
                ),
                RawNode(
                    20, "tutorial_highlight_raise_troops", "CPdxGuiPushButton", WidgetKind.BUTTON, "",
                    interactive=True, client_point=ScreenPoint(1600, 980),
                    path="/hud_bottom/tutorial_highlight_raise_troops",
                ),
            ),
        )
        banners, actions = extract_hud_war_banners_and_actions((hud,))
        self.assertEqual(len(banners), 1)
        self.assertIn("Guerra", banners[0].label)
        self.assertIn("Guerra di conquista per Capua", banners[0].label)
        self.assertIn("punteggio +100%", banners[0].label)
        self.assertIn("Pronto a imporre richieste", banners[0].label)
        self.assertTrue(banners[0].selected)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].label, "Raduna tutte le armate")

    def test_build_war_command_dialog_zones_and_ai_noise_filter(self) -> None:
        tactical = TacticalWorldSnapshot(
            in_game=True,
            date_text="10 maggio 875",
            is_paused=False,
            game_speed=3,
            player_char_id=100,
            selected_unit_id=1,
            wars=(
                WarSnapshot(
                    war_id=1, is_attacker=True, is_leader=True,
                    primary_attacker_id=100, primary_defender_id=200,
                    attacker_ids=(100, 101), defender_ids=(200,),
                    target_title_keys=("c_capua",),
                ),
            ),
            armies=(
                ArmySnapshot(1, 1, "Armata Reale", 3000, 100, True, True, 1, "c_salerno", 1000.0, 1000.0, relation="player", in_player_realm=True),
                ArmySnapshot(2, 2, "Esercito Nemico", 1500, 200, False, False, 1, "c_salerno", 1020.0, 1000.0, relation="enemy", in_player_realm=True),
                ArmySnapshot(3, 3, "Rinforzi Nemici", 900, 200, False, False, 3, "c_capua", 1000.0, 1250.0, relation="enemy", in_player_realm=False),
                ArmySnapshot(4, 4, "Alleato", 1100, 101, False, False, 4, "c_benevento", 1200.0, 1000.0, relation="ally", in_player_realm=False),
                ArmySnapshot(5, 5, "AI Lontana", 5000, 999, False, False, 99, "c_vestisland", 200.0, 4000.0, relation="neutral", in_player_realm=False),
            ),
            sieges=(
                SiegeSnapshot(10, 1, "c_salerno", 1000.0, 1000.0, progress_pct=55, relation="enemy_on_us", in_player_realm=True),
                SiegeSnapshot(11, 3, "c_capua", 1000.0, 1250.0, progress_pct=30, relation="player", in_player_realm=False),
                SiegeSnapshot(12, 99, "c_vestisland", 200.0, 4000.0, progress_pct=80, relation="other", in_player_realm=False),
            ),
            combats=(
                CombatSnapshot(20, 1, "c_salerno", 1000.0, 1000.0, 3000, 1500, relation="player", in_player_realm=True),
                CombatSnapshot(21, 99, "c_vestisland", 200.0, 4000.0, 4000, 4000, relation="other", in_player_realm=False),
            ),
        )
        scr = build_war_command_dialog(tactical, 1920, 1080)
        self.assertEqual(scr.title, "Centro Comando Guerre")
        zkeys = [z.key for z in scr.zones]
        self.assertEqual(
            zkeys,
            ["active_wars", "war_emergencies", "tactical_armies", "war_forces", "tactical_sieges", "tactical_combats", "tactical_overview"],
        )
        # Neutral AI army, siege, and combat must be filtered out
        all_labels = " | ".join(w.label for w in scr.all_items)
        self.assertNotIn("AI Lontana", all_labels)
        self.assertNotIn("Vestisland", all_labels)
        self.assertIn("Attacco per Capua", scr.zones[0].items[0].label)
        self.assertEqual(len(scr.zones[1].items), 3)  # enemy siege + player combat + invader

    def test_war_overview_siege_and_combat_classifiers_w2(self) -> None:
        war_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Guerra di Capua", interactive=False),
            RawNode(2, "war_score", "CPdxGuiTextbox", WidgetKind.LABEL, "+62%", interactive=False, path="/war_overview_window/main_center_panel/war_score"),
            RawNode(3, "ticking_warscore", "CPdxGuiTextbox", WidgetKind.LABEL, "+20%", interactive=False, path="/war_overview_window/war_score_categories/ticking_warscore"),
            RawNode(4, "battles_warscore", "CPdxGuiTextbox", WidgetKind.LABEL, "+32%", interactive=False, path="/war_overview_window/war_score_categories/battles_warscore"),
            RawNode(5, "occupation_warscore", "CPdxGuiTextbox", WidgetKind.LABEL, "+10%", interactive=False, path="/war_overview_window/war_score_categories/occupation_warscore"),
            RawNode(6, "atk_men", "CPdxGuiTextbox", WidgetKind.LABEL, "3200", interactive=False, path="/war_overview_window/attackers_info_left/atk_men"),
            RawNode(7, "def_men", "CPdxGuiTextbox", WidgetKind.LABEL, "1800", interactive=False, path="/war_overview_window/defenders_info_right/def_men"),
            RawNode(8, "send_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Imponi Richieste", enabled=False, interactive=True, path="/war_overview_window/send_button"),
            RawNode(9, "victory_button", "CPdxGuiPushButton", WidgetKind.TAB, "Vittoria", selected=True, interactive=True, path="/war_overview_window/tab_buttons/victory_button"),
            RawNode(10, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True),
        )
        war_scr = classify_containers((RawContainer(10, "middle", "war_overview_window", war_nodes),), include_labels=False)[0][0]
        self.assertIn("Guerra di Capua", war_scr.summary_text)
        self.assertIn("punteggio +62%", war_scr.summary_text)
        self.assertIn("Obiettivi: +20%", war_scr.summary_text)
        self.assertIn("Battaglie: +32%", war_scr.summary_text)
        self.assertIn("Occupazioni: +10%", war_scr.summary_text)
        self.assertIn("Forze: 3200 contro 1800", war_scr.summary_text)
        main_lbls = [w.label for w in war_scr.zones[0].items]
        self.assertIn("Non ancora disponibile: Imponi Richieste", main_lbls)

        siege_nodes = (
            RawNode(1, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Salerno", interactive=False),
            RawNode(2, "time_left", "CPdxGuiTextbox", WidgetKind.LABEL, "4 mesi", interactive=False),
            RawNode(3, "defender_side", "CPdxGuiTextbox", WidgetKind.LABEL, "350", interactive=False),
            RawNode(4, "pb", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso", interactive=False, progress_val=50.0, progress_min=0.0, progress_max=100.0),
        )
        s_scr = classify_containers((RawContainer(11, "middle", "siege_window", siege_nodes),), include_labels=False)[0][0]
        self.assertEqual(s_scr.summary_text, "Assedio: Salerno, Progresso: 50%, tempo residuo 4 mesi, guarnigione 350")

        combat_nodes = (
            RawNode(1, "phase", "CPdxGuiTextbox", WidgetKind.LABEL, "Fase inseguimento", interactive=False),
            RawNode(2, "label", "CPdxGuiTextbox", WidgetKind.LABEL, "+12", interactive=False, path="/combat_window/left_commander/martial_value/label"),
            RawNode(3, "label", "CPdxGuiTextbox", WidgetKind.LABEL, "+4", interactive=False, path="/combat_window/right_commander/martial_value/label"),
        )
        c_scr = classify_containers((RawContainer(12, "middle", "combat_window", combat_nodes),), include_labels=False)[0][0]
        self.assertIn("Fase inseguimento", c_scr.summary_text)
        self.assertIn("vantaggio comandanti +12 contro +4", c_scr.summary_text)

    def test_quick_bulletin_and_proactive_alert_monitor_w3(self) -> None:
        base_tac = TacticalWorldSnapshot(
            in_game=True,
            player_char_id=100,
            wars=(WarSnapshot(1, True, True, 100, 200, (100,), (200,), ("c_capua",)),),
            armies=(ArmySnapshot(1, 1, "Armata 1", 2000, 100, True, False, 1, "c_salerno", relation="player", in_player_realm=True),),
        )
        b_txt = format_quick_war_bulletin(base_tac)
        self.assertIn("Guerre attive (1): attacco su Capua", b_txt)
        self.assertIn("Tue armate: 1 (2000 soldati)", b_txt)

        mon = WarAlertMonitor(min_interval_ms=2000, cooldown_ms=15000)
        # First call sets silent baseline
        self.assertEqual(mon.evaluate(base_tac, (), None, 1000), [])

        # Enemy siege + invasion + player combat appear -> capped at 2 alerts per tick
        hot_tac = TacticalWorldSnapshot(
            in_game=True,
            player_char_id=100,
            wars=base_tac.wars,
            armies=(
                base_tac.armies[0],
                ArmySnapshot(2, 2, "Nemico", 1400, 200, False, False, 1, "c_salerno", relation="enemy", in_player_realm=True),
            ),
            sieges=(SiegeSnapshot(50, 1, "c_salerno", progress_pct=10, relation="enemy_on_us", in_player_realm=True),),
            combats=(CombatSnapshot(60, 1, "c_salerno", 2000, 1400, relation="player", in_player_realm=True),),
        )
        alerts = mon.evaluate(hot_tac, (), None, 4000)
        self.assertEqual(len(alerts), 2)
        self.assertTrue(any("assedio nemico su Salerno" in a for a in alerts))
        self.assertTrue(any("armata nemica di 1400 soldati entrata a Salerno" in a for a in alerts))

        # Controller actions: announce_war_bulletin and toggle_war_alerts
        spoken: list[str] = []
        ctrl = AccessibilityController(_DummyProvider(), _DummyExecutor(), SpeechPipeline(_DummySink(spoken)), world_reader=_DummyWorldReader(hot_tac))
        self.assertTrue(ctrl.dispatch_action("announce_war_bulletin"))
        self.assertIn("1 assedio subito", spoken[-1])
        self.assertTrue(ctrl.dispatch_action("toggle_war_alerts"))
        self.assertIn("Estesi", spoken[-1])
        self.assertTrue(ctrl.dispatch_action("toggle_war_alerts"))
        self.assertIn("Dettagliati", spoken[-1])
        self.assertTrue(ctrl.dispatch_action("toggle_war_alerts"))
        self.assertFalse(ctrl._war_alerts_enabled)
        self.assertIn("Spento", spoken[-1])
        self.assertTrue(ctrl.dispatch_action("toggle_war_alerts"))
        self.assertTrue(ctrl._war_alerts_enabled)
        self.assertIn("Principali", spoken[-1])

    def test_s9_1_world_wars_separation_army_labels_and_options_menu(self) -> None:
        from appModules.ck3_core.tactical_map import format_tactical_war_overview
        from appModules.ck3_core.war_command_flow import build_world_war_options_dialog

        tac = TacticalWorldSnapshot(
            in_game=True,
            date_text="8 agosto 871",
            is_paused=False,
            game_speed=1,
            player_char_id=18278,
            wars=(
                WarSnapshot(
                    1, True, True, 18278, 17369, (18278,), (17369,), ("d_apulia",),
                    primary_attacker_name="Louis", primary_defender_name="Sawdan",
                    attacker_count=1, defender_count=1, is_player_war=True, ticking_score_pct=14,
                ),
            ),
            world_wars=(
                WarSnapshot(
                    20, False, False, 1001, 1002, (1001, 1003), (1002,), ("c_roma",),
                    primary_attacker_name="Lubb", primary_defender_name="Muhammad",
                    attacker_count=2, defender_count=1, is_player_war=False, ticking_score_pct=-69,
                    target_world_x=1050.0, target_world_z=1050.0,
                ),
                WarSnapshot(
                    10, False, False, 2001, 2002, (2001,), (2002,), ("c_salerno",),
                    primary_attacker_name="Adalberto", primary_defender_name="Berardo",
                    attacker_count=1, defender_count=1, is_player_war=False, ticking_score_pct=25,
                    target_world_x=1010.0, target_world_z=1010.0,
                ),
            ),
            armies=(
                ArmySnapshot(
                    1, 1, "Armata 1", 2112, 18278, True, False, 10, "c_salerno",
                    world_x=1000.0, world_z=1000.0, relation="player", commander_name="Egilulf",
                ),
                ArmySnapshot(
                    2, 2, "Armata 1", 12, 18278, True, False, 11, "c_roma",
                    world_x=1000.0, world_z=1000.0, is_embarked=True, relation="player", commander_name="Konrad",
                ),
                ArmySnapshot(
                    3, 3, "Armata 1", 690, 17369, False, False, 12, "c_taranto",
                    world_x=1000.0, world_z=800.0, relation="enemy", owner_name="Sawdan", commander_name="Hamid",
                ),
            ),
            sieges=(
                SiegeSnapshot(50, 10, "c_salerno", progress_pct=19, relation="player"),
                SiegeSnapshot(51, 99, "c_roma", progress_pct=50, relation="other"),
            ),
            combats=(
                CombatSnapshot(60, 88, "c_roma", 500, 400, relation="other"),
            ),
        )

        # Overview clearly separates player vs world stats
        ov = format_tactical_war_overview(tac)
        self.assertIn("1 guerra attiva", ov)
        self.assertIn("1 tuo assedio", ov)
        self.assertIn("2 tue armate (2124 soldati)", ov)
        self.assertIn("nel mondo: 2 altre guerre, 1 altro assedio, 1 altra battaglia", ov)

        # Dialog has distinct sequential army labels, commander, siege activity, and distance-sorted world_wars
        dlg = build_war_command_dialog(tac, 1920, 1080)
        by_z = {z.key: z for z in dlg.zones}
        own_lbls = [it.label for it in by_z["tactical_armies"].items]
        self.assertIn("Tua armata 1, comandante Egilulf, 2112 soldati, in assedio a Salerno (19 percento)", own_lbls[0])
        self.assertIn("Tua armata 2, comandante Konrad, 12 soldati, a Roma, imbarcata", own_lbls[1])
        en_lbls = [it.label for it in by_z["war_forces"].items]
        self.assertIn("Armata nemica 1 di Sawdan, comandante Hamid, 690 soldati", en_lbls[0])

        ww_items = by_z["world_wars"].items
        self.assertEqual(len(ww_items), 2)
        self.assertIn("Adalberto contro Berardo, per Salerno, obiettivi +25% attaccante", ww_items[0].label)
        self.assertIn("Lubb (+1 alleato) contro Muhammad, per Roma, obiettivi +69% difensore", ww_items[1].label)

        # Options menu includes title, attacker, defender, and linked siege/combat
        opt_dlg = build_world_war_options_dialog(tac.world_wars[0], tac)
        opt_lbls = [it.label for it in opt_dlg.zones[0].items]
        self.assertTrue(any("Centra territorio conteso: Roma" in x for x in opt_lbls))
        self.assertTrue(any("Cerca attaccante: Lubb" in x for x in opt_lbls))
        self.assertTrue(any("Cerca difensore: Muhammad" in x for x in opt_lbls))
        self.assertTrue(any("Centra assedio:" in x and "Roma" in x for x in opt_lbls))
        self.assertTrue(any("Centra battaglia:" in x and "Roma" in x for x in opt_lbls))

        # Controller interactions: Enter = open_find_title, Shift+Enter = options menu, Escape = back to tactical_war_panel
        spoken: list[str] = []
        exe = _DummyExecutor()
        ctrl = AccessibilityController(_DummyProvider(), exe, SpeechPipeline(_DummySink(spoken)), world_reader=_DummyWorldReader(tac))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        ww_idx = next(i for i, z in enumerate(dlg.zones) if z.key == "world_wars")
        ctrl._set_cursor("tactical_war_panel", ww_idx, 0)
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(exe.found_titles, ["Salerno"])
        self.assertFalse(ctrl._tactical_war_mode)

        # Re-open, Shift+Enter opens options menu, Escape returns to tactical_war_panel
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        ctrl._set_cursor("tactical_war_panel", ww_idx, 1)
        self.assertTrue(ctrl.dispatch_action("context_click"))
        self.assertIsNotNone(ctrl._world_war_menu)
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertIsNone(ctrl._world_war_menu)
        self.assertTrue(ctrl._tactical_war_mode)

        # Open options menu again and choose attacker (index 1) -> open_find_character("Lubb")
        ctrl._set_cursor("tactical_war_panel", ww_idx, 1)
        self.assertTrue(ctrl.dispatch_action("context_click"))
        ctrl._set_cursor("world_war_options_menu", 0, 1)
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(exe.found_chars, ["Lubb"])
        self.assertIsNone(ctrl._world_war_menu)
        self.assertFalse(ctrl._tactical_war_mode)

    def test_vassal_war_siege_does_not_trigger_player_emergencies(self) -> None:
        from appModules.ck3_core.tactical_map import format_tactical_war_overview

        vassal_siege = SiegeSnapshot(
            siege_id=91, province_id=2560, province_key="c_siena", progress_pct=27,
            relation="vassal_war", in_player_realm=True,
        )
        enemy_siege = SiegeSnapshot(
            siege_id=92, province_id=2561, province_key="c_roma", progress_pct=15,
            relation="enemy_on_us", in_player_realm=True,
        )
        peace_tac = TacticalWorldSnapshot(
            in_game=True,
            player_char_id=18278,
            sieges=(vassal_siege,),
        )
        self.assertEqual(format_siege_entry(vassal_siege), "Assedio a Siena (tra vassalli): 27 percento")
        self.assertIn("1 assedio tra vassalli", format_tactical_war_overview(peace_tac))
        b_txt = format_quick_war_bulletin(peace_tac)
        self.assertIn("Nessuna guerra attiva", b_txt)
        self.assertNotIn("Emergenze", b_txt)
        dlg = build_war_command_dialog(peace_tac, 1920, 1080)
        z_keys = [z.key for z in dlg.zones]
        self.assertNotIn("war_emergencies", z_keys)
        self.assertNotIn("tactical_sieges", z_keys)

        mon = WarAlertMonitor()
        self.assertEqual(mon.evaluate(peace_tac, (), None, 1000), [])
        # A new vassal siege must NOT alert, while a real enemy siege MUST alert
        peace_tac2 = TacticalWorldSnapshot(
            in_game=True, player_char_id=18278, sieges=(vassal_siege, SiegeSnapshot(93, 2531, "c_luni", progress_pct=3, relation="vassal_war", in_player_realm=True)),
        )
        self.assertEqual(mon.evaluate(peace_tac2, (), None, 5000), [])
        hot_tac = TacticalWorldSnapshot(
            in_game=True, player_char_id=18278, sieges=(vassal_siege, enemy_siege),
        )
        alerts = mon.evaluate(hot_tac, (), None, 9000)
        self.assertEqual(len(alerts), 1)
        self.assertIn("Roma", alerts[0])

    def test_s9_2_war_feed_levels_and_main_map_gating(self) -> None:
        from appModules.ck3_core.war_command_flow import WarFeedLevel, poll_war_alerts

        w0 = WarSnapshot(1, True, True, 100, 200, (100,), (200,), ("c_roma",), ticking_score_pct=10)
        a_own = ArmySnapshot(
            1, 1, "Armata 1", 2000, 100, True, False, 10, "c_salerno",
            relation="player", commander_name="Egilulf", supply_pct=80,
        )
        a_ally = ArmySnapshot(
            2, 2, "Armata 1", 800, 150, False, False, 11, "c_taranto",
            relation="ally", owner_name="Berardo", commander_name="Ugo",
        )
        s_own = SiegeSnapshot(50, 10, "c_salerno", progress_pct=40, relation="player")
        c_own = CombatSnapshot(60, 10, "c_salerno", 2000, 1500, is_pursuit=False, relation="player")
        tac0 = TacticalWorldSnapshot(in_game=True, player_char_id=100, wars=(w0,), armies=(a_own, a_ally), sieges=(s_own,), combats=(c_own,))

        # 1. ESSENTIAL suppresses movement/milestone chatter
        mon_ess = WarAlertMonitor()
        self.assertEqual(mon_ess.evaluate(tac0, (), None, 1000, level=WarFeedLevel.ESSENTIAL), [])
        tac_move = TacticalWorldSnapshot(
            in_game=True, player_char_id=100, wars=(w0,),
            armies=(ArmySnapshot(1, 1, "Armata 1", 2000, 100, True, False, 10, "c_salerno", dest_province_id=20, dest_province_key="c_roma", relation="player", commander_name="Egilulf", supply_pct=80), a_ally),
            sieges=(SiegeSnapshot(50, 10, "c_salerno", progress_pct=55, is_assaulting=True, relation="player"),),
            combats=(CombatSnapshot(60, 10, "c_salerno", 2000, 500, is_pursuit=True, relation="player"),),
        )
        self.assertEqual(mon_ess.evaluate(tac_move, (), None, 10000, level=WarFeedLevel.ESSENTIAL), [])

        # 2. EXTENDED announces army destination, siege 50%/assault, combat pursuit & end
        mon_ext = WarAlertMonitor()
        self.assertEqual(mon_ext.evaluate(tac0, (), None, 1000, level=WarFeedLevel.EXTENDED), [])
        msgs_ext = mon_ext.evaluate(tac_move, (), None, 10000, level=WarFeedLevel.EXTENDED)
        self.assertEqual(len(msgs_ext), 2)
        self.assertTrue(any("Assalto iniziato a Salerno" in m for m in msgs_ext))

        mon_ext2 = WarAlertMonitor()
        mon_ext2.evaluate(tac0, (), None, 1000, level=WarFeedLevel.EXTENDED)
        tac_dst_only = TacticalWorldSnapshot(
            in_game=True, player_char_id=100, wars=(w0,),
            armies=(ArmySnapshot(1, 1, "Armata 1", 2000, 100, True, False, 10, "c_salerno", dest_province_id=20, dest_province_key="c_roma", relation="player", commander_name="Egilulf", supply_pct=80), a_ally),
            sieges=(s_own,),
            combats=(c_own,),
        )
        msgs_dst = mon_ext2.evaluate(tac_dst_only, (), None, 10000, level=WarFeedLevel.EXTENDED)
        self.assertTrue(any("diretta a Roma" in m and "Egilulf" in m for m in msgs_dst))

        tac_cend = TacticalWorldSnapshot(in_game=True, player_char_id=100, wars=(w0,), armies=(a_own, a_ally), sieges=(s_own,), combats=())
        msgs_end = mon_ext2.evaluate(tac_cend, (), None, 20000, level=WarFeedLevel.EXTENDED)
        self.assertTrue(any("Battaglia conclusa a Salerno" in m for m in msgs_end))

        # 3. DETAILED announces retreat, embark, low supply, ally move, ticking warscore shift
        mon_det = WarAlertMonitor()
        mon_det.evaluate(tac0, (), None, 1000, level=WarFeedLevel.DETAILED)
        tac_det = TacticalWorldSnapshot(
            in_game=True, player_char_id=100,
            wars=(WarSnapshot(1, True, True, 100, 200, (100,), (200,), ("c_roma",), ticking_score_pct=25),),
            armies=(
                ArmySnapshot(1, 1, "Armata 1", 1000, 100, True, False, 10, "c_salerno", is_retreating=True, is_embarked=True, supply_pct=35, relation="player", commander_name="Egilulf"),
                a_ally,
            ),
            sieges=(s_own,), combats=(c_own,),
        )
        msgs_det = mon_det.evaluate(tac_det, (), None, 20000, level=WarFeedLevel.DETAILED)
        self.assertEqual(len(msgs_det), 2)
        self.assertTrue(any("in ritirata" in m for m in msgs_det))
        self.assertTrue(any("imbarcata" in m for m in msgs_det))

        mon_tick = WarAlertMonitor()
        mon_tick.evaluate(tac0, (), None, 1000, level=WarFeedLevel.DETAILED)
        tac_tick = TacticalWorldSnapshot(
            in_game=True, player_char_id=100,
            wars=(WarSnapshot(1, True, True, 100, 200, (100,), (200,), ("c_roma",), ticking_score_pct=25),),
            armies=(a_own, a_ally), sieges=(s_own,), combats=(c_own,),
        )
        msgs_tick = mon_tick.evaluate(tac_tick, (), None, 20000, level=WarFeedLevel.DETAILED)
        self.assertTrue(any("Guerra su Roma: obiettivi +25% attaccante." in m for m in msgs_tick))

        # 4. OFF skips RAM read completely; modal screen downgrades EXTENDED to ESSENTIAL
        calls = 0
        class _SpyWR:
            def read_tactical_world(self, only_player_relevant: bool = False):
                nonlocal calls
                calls += 1
                return tac_dst_only
        hud_banner_raw = (
            RawContainer(
                1, "bottom_layer", "hud_bottom",
                (RawNode(10, "w", "CPdxGuiPushButton", WidgetKind.BUTTON, "Guerra 0%", path="/bottom/in_progress_systems/wars/regular_wars/CPdxGuiPushButton", interactive=True),),
            ),
        )
        spoken: list[str] = []
        ctrl = AccessibilityController(_DummyProvider(hud_banner_raw), _DummyExecutor(), SpeechPipeline(_DummySink(spoken)), world_reader=_SpyWR())
        ctrl._war_feed_level = WarFeedLevel.OFF
        poll_war_alerts(ctrl, UISnapshot(status=ProviderStatus.READY, pid=1), 1000)
        self.assertEqual(calls, 0)

        ctrl._war_feed_level = WarFeedLevel.EXTENDED
        ctrl._war_alert_monitor.evaluate(tac0, (), None, 1000, level=WarFeedLevel.EXTENDED)
        # Open modal/window -> downgraded to ESSENTIAL so movement does NOT speak
        from appModules.ck3_core.models import ScreenDialog
        snap_modal = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(ScreenDialog(5, "character_window", "Scheda", False, ()),))
        poll_war_alerts(ctrl, snap_modal, 10000)
        self.assertEqual(calls, 1)
        self.assertEqual(spoken, [])


if __name__ == "__main__":
    unittest.main()
