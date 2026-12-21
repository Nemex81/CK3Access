# -*- coding: UTF-8 -*-
"""Tests for Lotto R5 (R5.1 Army/Reorg/Rally/Automation, R5.2 War/Siege/Combat/Raid, R5.3 MAA/Knights/Levy, R5.4 Council)."""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402


def _assert_no_generic_option(test: unittest.TestCase, items) -> None:
    for it in items:
        test.assertFalse(
            re.fullmatch(r"opzione\s+\d+", it.label.strip(), re.IGNORECASE),
            f"Unexpected generic label: {it.label!r} ({it.name} @ {it.path})",
        )


class TestR5MilitaryWarAndCouncil(unittest.TestCase):
    def test_r51_army_reorg_rally_automation_and_close_assignment_window(self) -> None:
        army_nodes = (
            RawNode(1, "owner_flag", "CGuiGfxTypeCoatOfArmsButton", WidgetKind.PORTRAIT, "", interactive=True, path="/middle/army_window/header/owner_flag", client_point=ScreenPoint(100, 100)),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, shortcut_hint="go_back", path="/middle/army_window/CPdxGuiPushButton", client_point=ScreenPoint(140, 100), sort_x=140, sort_y=100),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, shortcut_hint="go_next", path="/middle/army_window/CPdxGuiPushButton[1]", client_point=ScreenPoint(180, 100), sort_x=180, sort_y=100),
            RawNode(4, "army_commander", "CPdxGuiWidget", WidgetKind.LABEL, "Comandante: Orlando", interactive=False, path="/middle/army_window/CPdxGuiWidget/army_commander", sort_y=200),
            RawNode(6, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/army_window/CPdxGuiWidget/CPdxGuiPushButton", client_point=ScreenPoint(220, 210), sort_y=210),
            RawNode(7, "", "CGuiGfxTypeCoatOfArmsButton", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/army_window/CPdxGuiWidget/coa_box/CGuiGfxTypeCoatOfArmsButton", client_point=ScreenPoint(260, 210), sort_y=210),
            RawNode(8, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, static_tooltip="RAID_OPEN_INTENT_WINDOW", path="/middle/army_window/CPdxGuiPushButton_raid", client_point=ScreenPoint(260, 320), sort_y=320),
            RawNode(5, "regiment_item", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/army_window/troops/regiment_item", client_point=ScreenPoint(220, 420), sort_y=420),
        )
        reorg_nodes = (
            RawNode(10, "select", "CPdxGuiPushButton", WidgetKind.BUTTON, "Seleziona", interactive=True, path="/middle/army_reorganization_window/left_buttons/select", client_point=ScreenPoint(120, 400)),
            RawNode(11, "select", "CPdxGuiPushButton", WidgetKind.BUTTON, "Seleziona", interactive=True, path="/middle/army_reorganization_window/right_buttons/select", client_point=ScreenPoint(520, 400)),
            RawNode(12, "regiment_item", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/army_reorganization_window/troops/regiment_item", client_point=ScreenPoint(320, 300)),
        )
        rally_nodes = (
            RawNode(20, "raise_all_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/rally_point_window/raise_all_button", client_point=ScreenPoint(200, 500)),
            RawNode(21, "rally_point_icon", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/rally_point_window/rally_point_items_grid/rally_point_icon", client_point=ScreenPoint(200, 260)),
            RawNode(22, "move_rally_point", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/rally_point_window/move_rally_point", client_point=ScreenPoint(260, 260)),
        )
        auto_nodes = (
            RawNode(30, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Comandanti", interactive=False, sort_y=180),
            RawNode(31, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Automated", interactive=True, path="/middle/army_automation_options_view/cmd/btn1", sort_y=210, client_point=ScreenPoint(220, 210)),
            RawNode(32, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Razzia", interactive=False, sort_y=320),
            RawNode(33, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Manual", interactive=True, path="/middle/army_automation_options_view/raid/btn2", sort_y=350, client_point=ScreenPoint(220, 350)),
        )
        place_rally_nodes = (
            RawNode(40, "close_assignment_window", "CPdxGuiPushButton", WidgetKind.BUTTON, "Annulla", interactive=True, path="/middle/place_rally_point_window/close_assignment_window", client_point=ScreenPoint(400, 700)),
        )

        scrs, _, _ = classify_containers(
            [
                RawContainer(1, "middle", "army_window", army_nodes),
                RawContainer(2, "middle", "army_reorganization_window", reorg_nodes),
                RawContainer(3, "middle", "rally_point_window", rally_nodes),
                RawContainer(4, "middle", "army_automation_options_view", auto_nodes),
                RawContainer(5, "middle", "place_rally_point_window", place_rally_nodes),
            ],
            include_labels=False,
        )
        by_k = {s.screen_key: s for s in scrs}

        for key in ("army_window", "army_reorganization_window", "rally_point_window", "army_automation_options_view", "place_rally_point_window"):
            _assert_no_generic_option(self, by_k[key].all_items)

        army_lbls = [w.label for w in by_k["army_window"].all_items]
        self.assertIn("Stemma proprietario armata", army_lbls)
        self.assertIn("Armata precedente", army_lbls)
        self.assertIn("Armata successiva", army_lbls)
        self.assertIn("Cambia comandante", army_lbls)
        self.assertIn("Stemma reame comandante", army_lbls)
        self.assertIn("Scegli intento razzia", army_lbls)
        self.assertIn("Dettaglio reggimento", army_lbls)
        cmd_z = next(z for z in by_k["army_window"].zones if z.key == "commander_and_traits")
        self.assertIn("Cambia comandante", [w.label for w in cmd_z.items])

        reorg_zkeys = [z.key for z in by_k["army_reorganization_window"].zones]
        self.assertNotIn("commander_and_traits", reorg_zkeys)
        self.assertIn("regiments_and_troops", reorg_zkeys)
        reorg_lbls = [w.label for w in by_k["army_reorganization_window"].all_items]
        self.assertTrue(any("armata sinistra" in x for x in reorg_lbls))
        self.assertTrue(any("armata destra" in x for x in reorg_lbls))

        self.assertEqual([z.key for z in by_k["rally_point_window"].zones], ["main", "rally_points_list"])

        auto_lbls = [w.label for w in by_k["army_automation_options_view"].all_items]
        self.assertIn("Comandanti: Automated", auto_lbls)
        self.assertIn("Razzia: Manual", auto_lbls)

        self.assertEqual([z.key for z in by_k["place_rally_point_window"].zones], ["window_actions"])

    def test_r52_war_overview_filters_before_actions_and_siege_combat_raid_headers(self) -> None:
        war_nodes = (
            RawNode(1, "warscore", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso: 62%", interactive=False, progress_val=62.0, progress_min=0.0, progress_max=100.0),
            RawNode(2, "t_peace", "CPdxGuiPushButton", WidgetKind.TAB, "Offri Pace", interactive=True, path="/middle/war_overview_window/tab_buttons/t_peace", client_point=ScreenPoint(200, 150)),
            RawNode(3, "request_white_peace_interaction", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/war_overview_window/request_white_peace_interaction", client_point=ScreenPoint(300, 700)),
            RawNode(4, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/war_overview_window/attackers_info_left/CPdxGuiButtonGroup", client_point=ScreenPoint(120, 380)),
            RawNode(7, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/war_overview_window/allies_list_left/bg1", client_point=ScreenPoint(120, 440)),
            RawNode(5, "window_character_filter", "CPdxGuiEditbox", WidgetKind.EDIT, "Filtra ostaggi", interactive=True, path="/middle/war_overview_window/window_exchange_hostages/window_character_filter", client_point=ScreenPoint(500, 260)),
            RawNode(6, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/middle/war_overview_window/button_close", client_point=ScreenPoint(900, 100)),
        )
        siege_nodes = (
            RawNode(10, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/siege_window/header/bg_army", client_point=ScreenPoint(100, 80), width=40.0, height=40.0, sort_x=100, sort_y=80),
            RawNode(11, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, shortcut_hint="county_go_to_siege", path="/middle/siege_window/header/bg_hold", client_point=ScreenPoint(150, 80), width=40.0, height=40.0, sort_x=150, sort_y=80),
            RawNode(12, "occupant_realm", "CGuiGfxTypeCoatOfArmsButton", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/siege_window/occupant_realm", client_point=ScreenPoint(200, 200)),
            RawNode(13, "assault_attacker", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/middle/siege_window/assault_attacker", client_point=ScreenPoint(300, 600)),
        )
        raid_nodes = (
            RawNode(20, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/raid_window/header/bg_army", client_point=ScreenPoint(100, 80), width=40.0, height=40.0, sort_x=100, sort_y=80),
            RawNode(21, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/raid_window/header/bg_hold", client_point=ScreenPoint(150, 80), width=40.0, height=40.0, sort_x=150, sort_y=80),
            RawNode(22, "raider_realm", "CGuiGfxTypeCoatOfArmsButton", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/raid_window/raider_realm", client_point=ScreenPoint(200, 220)),
            RawNode(23, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/middle/raid_window/button_close", client_point=ScreenPoint(700, 80)),
        )
        combat_nodes = (
            RawNode(30, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/middle/combat_window/new_battle_event/CPdxGuiButtonGroup", client_point=ScreenPoint(300, 240)),
            RawNode(31, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path="/middle/combat_window/left_commander/portrait", client_point=ScreenPoint(120, 300)),
        )

        scrs, _, _ = classify_containers(
            [
                RawContainer(11, "middle", "war_overview_window", war_nodes),
                RawContainer(12, "middle", "siege_window", siege_nodes),
                RawContainer(13, "middle", "raid_window", raid_nodes),
                RawContainer(14, "middle", "combat_window", combat_nodes),
            ],
            include_labels=False,
        )
        by_k = {s.screen_key: s for s in scrs}

        for k in ("war_overview_window", "siege_window", "raid_window", "combat_window"):
            _assert_no_generic_option(self, by_k[k].all_items)

        war_z = [z.key for z in by_k["war_overview_window"].zones]
        self.assertEqual(war_z, ["main", "tabs", "participants", "search_and_filters", "window_actions"])
        war_lbls = [w.label for w in by_k["war_overview_window"].all_items]
        self.assertIn("Richiedi Pace Bianca", war_lbls)
        self.assertIn("Stemma reame coinvolto", war_lbls)
        self.assertIn("Mostra alleati attaccanti", war_lbls)

        siege_lbls = [w.label for w in by_k["siege_window"].all_items]
        self.assertIn("Apri Armata", siege_lbls)
        self.assertIn("Apri Possedimento", siege_lbls)
        self.assertIn("Assalta Fortezza", siege_lbls)
        siege_units_z = next(z for z in by_k["siege_window"].zones if z.key == "commanders_and_units")
        self.assertNotIn("Comandanti", siege_units_z.title)

        raid_lbls = [w.label for w in by_k["raid_window"].all_items]
        self.assertIn("Apri Armata", raid_lbls)
        self.assertIn("Apri Possedimento", raid_lbls)
        self.assertFalse(any("valore precedente" in x.lower() for x in raid_lbls))
        self.assertEqual([z.key for z in by_k["raid_window"].zones], ["main", "commanders_and_units", "window_actions"])

        combat_lbls = [w.label for w in by_k["combat_window"].all_items]
        self.assertIn("Dettagli evento battaglia", combat_lbls)
        self.assertIn("commanders_and_units", [z.key for z in by_k["combat_window"].zones])

    def test_r53_and_r54_menatarms_knights_levy_council_and_potential_councillor(self) -> None:
        maa_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Picchieri", interactive=False),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/menatarms_view/soldiers/CPdxGuiPushButton", static_tooltip="Aumenta dimensione", client_point=ScreenPoint(200, 300), sort_y=300),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/menatarms_view/soldiers/hbox/CPdxGuiPushButton", static_tooltip="Riduci dimensione", client_point=ScreenPoint(200, 360), sort_y=360),
            RawNode(4, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/menatarms_view/CPdxGuiHBoxLayout/CPdxGuiPushButton", client_point=ScreenPoint(200, 420), sort_y=420),
            RawNode(5, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/menatarms_view/maa_location/button_round", client_point=ScreenPoint(200, 480), sort_y=480),
        )
        knight_nodes = (
            RawNode(10, "invite_knights_decision", "CPdxGuiPushButton", WidgetKind.BUTTON, "Invita Cavalieri", interactive=True, path="/windows_layer/knight_view/decision_buttons/invite_knights_decision", client_point=ScreenPoint(200, 200)),
            RawNode(11, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, shortcut_hint="knight_permissions", path="/windows_layer/knight_view/btn_perm", client_point=ScreenPoint(200, 250)),
            RawNode(12, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/knight_view/knight_permissions/decrease_skill", client_point=ScreenPoint(400, 300)),
            RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/knight_view/knight_permissions/increase_skill", client_point=ScreenPoint(450, 300)),
            RawNode(14, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/windows_layer/knight_view/knight_permissions/button_close", client_point=ScreenPoint(500, 120)),
            RawNode(15, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ser Gualtiero", interactive=True, path="/windows_layer/knight_view/knights/k1", client_point=ScreenPoint(200, 400)),
            RawNode(16, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Spada del Reame", interactive=True, path="/windows_layer/knight_view/accolades_box/a1", client_point=ScreenPoint(200, 520)),
        )
        levy_nodes = (
            RawNode(20, "levy_total", "CPdxGuiTextbox", WidgetKind.LABEL, "2450 Coscritti", interactive=False),
            RawNode(21, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/windows_layer/levy_view/button_close", client_point=ScreenPoint(500, 100)),
        )
        council_nodes = (
            RawNode(30, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path="/windows_layer/council_window/my_council/councillor_portrait_blank/CGuiPortraitButton", client_point=ScreenPoint(120, 240)),
            RawNode(31, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Maresciallo", interactive=False, path="/windows_layer/council_window/my_council/title"),
            RawNode(32, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/council_window/my_council/show_tasks/btn", client_point=ScreenPoint(180, 260)),
            RawNode(33, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/council_window/my_council/council_position_tasks/btn1", client_point=ScreenPoint(220, 340)),
            RawNode(36, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, static_tooltip="CLOSE_TOOLTIP", path="/windows_layer/council_window/kurultai_council_first/potential_council_position_tasks/button_round", client_point=ScreenPoint(480, 120)),
            RawNode(37, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "3", interactive=True, static_tooltip="Show Interactions with Minister", path="/windows_layer/council_window/vbox/button_round", client_point=ScreenPoint(440, 260)),
            RawNode(34, "task", "CPdxGuiWidget", WidgetKind.LABEL, "Aumenta Controllo (12 mesi)", interactive=False, path="/windows_layer/council_window/task"),
            RawNode(35, "close_assignment_window", "CPdxGuiPushButton", WidgetKind.BUTTON, "Indietro", interactive=True, path="/windows_layer/council_window/close_assignment_window", client_point=ScreenPoint(600, 100)),
        )
        pot_councillor_nodes = (
            RawNode(40, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path="/windows_layer/potential_councillor_window/characters_grid/portrait", client_point=ScreenPoint(120, 200), width=80, height=100, sort_x=120, sort_y=200),
            RawNode(41, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Barone Enrico, 41", interactive=False, path="/windows_layer/potential_councillor_window/characters_grid/name", sort_x=220, sort_y=210),
            RawNode(42, "add_to_position", "CPdxGuiPushButton", WidgetKind.BUTTON, "Assegna", interactive=True, path="/windows_layer/potential_councillor_window/characters_grid/add_to_position", client_point=ScreenPoint(420, 270), width=120, height=36, sort_x=420, sort_y=270),
            RawNode(43, "ransom", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/potential_councillor_window/characters_grid/ransom", client_point=ScreenPoint(540, 270), width=100, height=36, sort_x=540, sort_y=270),
        )

        scrs, _, _ = classify_containers(
            [
                RawContainer(21, "windows_layer", "menatarms_view", maa_nodes),
                RawContainer(22, "windows_layer", "knight_view", knight_nodes),
                RawContainer(23, "windows_layer", "levy_view", levy_nodes),
                RawContainer(24, "windows_layer", "council_window", council_nodes),
                RawContainer(25, "windows_layer", "potential_councillor_window", pot_councillor_nodes),
            ],
            include_labels=False,
        )
        by_k = {s.screen_key: s for s in scrs}

        for k in ("menatarms_view", "knight_view", "levy_view", "council_window", "potential_councillor_window"):
            _assert_no_generic_option(self, by_k[k].all_items)

        self.assertEqual([z.key for z in by_k["menatarms_view"].zones], ["main"])
        maa_lbls = [w.label for w in by_k["menatarms_view"].all_items]
        self.assertIn("Aumenta dimensione reggimento", maa_lbls)
        self.assertIn("Riduci dimensione reggimento", maa_lbls)
        self.assertIn("Sciogli o distruggi reggimento", maa_lbls)
        self.assertIn("Cambia provincia di stazionamento", maa_lbls)

        self.assertEqual(
            [z.key for z in by_k["knight_view"].zones],
            ["main", "knights_list", "knight_permissions", "accolades"],
        )
        self.assertIn("Apri permessi cavalieri", [w.label for w in by_k["knight_view"].zones[0].items])
        perm_lbls = [w.label for w in by_k["knight_view"].zones[2].items]
        self.assertIn("Riduci soglia abilità marziale", perm_lbls)
        self.assertIn("Aumenta soglia abilità marziale", perm_lbls)
        self.assertIn("Chiudi permessi cavalieri", perm_lbls)

        self.assertEqual([z.key for z in by_k["levy_view"].zones], ["main", "window_actions"])
        self.assertEqual(by_k["levy_view"].zones[0].items[0].name, "panel_summary_card")

        council_z = [z.key for z in by_k["council_window"].zones]
        self.assertEqual(council_z, ["councillors", "window_actions"])
        c_lbls = [w.label for w in by_k["council_window"].zones[0].items]
        self.assertTrue(any("Maresciallo" in x and "seggio vacante" in x for x in c_lbls))
        marshal_det = by_k["council_window"].detail_items_for_group("council_maresciallo")
        d_lbls = [w.label for w in marshal_det]
        self.assertTrue(any("Incarico Maresciallo 1" in x for x in d_lbls))
        self.assertTrue(any("Chiudi selezione incarichi" in x for x in d_lbls))
        self.assertIn("Apri Ministero Celeste (3)", d_lbls)
        self.assertFalse(any(x.lower() == "chiudi" for x in d_lbls))
        self.assertIn("Chiudi", [w.label for w in by_k["council_window"].zones[1].items])

        pot_lbls = [w.label for w in by_k["potential_councillor_window"].zones[0].items]
        self.assertTrue(any("Assegna: Barone Enrico, 41" in x for x in pot_lbls))
        self.assertTrue(any("Riscatta prigioniero: Barone Enrico, 41" in x for x in pot_lbls))


if __name__ == "__main__":
    unittest.main()
