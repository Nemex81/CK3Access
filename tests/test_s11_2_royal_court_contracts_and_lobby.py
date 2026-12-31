# -*- coding: UTF-8 -*-
"""Unit tests for S11.2: royal court, load game back button, lobby/character CoA and vassal contracts."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.activities_and_dlc_classifier import classify_activities_or_dlc_window  # noqa: E402
from appModules.ck3_core.i18n import localize_screen_dialog, use_language  # noqa: E402
from appModules.ck3_core.interaction_classifier import classify_interaction_confirmation_window  # noqa: E402
from appModules.ck3_core.models import RawContainer, RawNode, WidgetKind  # noqa: E402
from appModules.ck3_core.realm_strategy_classifier import extract_progress_highlights  # noqa: E402
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.system_and_notifications_classifier import classify_system_window  # noqa: E402


class TestS112RoyalCourtContractsAndLobby(unittest.TestCase):
    def test_royal_court_screenshot_button_progress_and_disabled_artifact_slots(self) -> None:
        cont = RawContainer(container_id=100, root_name="royal_court_window", layer_name="middle")
        raw_nodes = (
            RawNode(
                widget_id=1,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Opzione 2",
                enabled=True,
                interactive=True,
                path="/royal_court/royal_court_window/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton",
            ),
            RawNode(
                widget_id=2,
                name="current_value_bar_below_baseline",
                class_name="CPdxGuiProgressBar",
                kind=WidgetKind.LABEL,
                label="current value bar below Valore base: 27%",
                enabled=True,
                interactive=False,
                path="/royal_court/royal_court_window/court_grandeur/current_value_bar_below_baseline",
            ),
            RawNode(
                widget_id=3,
                name="below_base_level",
                class_name="CPdxGuiProgressBar",
                kind=WidgetKind.LABEL,
                label="below base level: 40%",
                enabled=True,
                interactive=False,
                path="/royal_court/royal_court_window/court_grandeur/below_base_level",
            ),
            RawNode(
                widget_id=4,
                name="artifact_slot",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Slot manufatto 1",
                enabled=False,
                interactive=True,
                path="/royal_court/royal_court_window/court_artifact_slots/slot_1/artifact_slot",
            ),
            RawNode(
                widget_id=5,
                name="artifact_slot",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Corano Reale",
                enabled=True,
                interactive=True,
                path="/royal_court/royal_court_window/court_artifact_slots/slot_2/artifact_slot",
            ),
            RawNode(
                widget_id=6,
                name="icon_banner",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.TAB,
                label="Scheda 1",
                enabled=True,
                interactive=True,
                path="/royal_court/royal_court_window/top_left_info/tab_buttons/tab_throne_tutorial_uses_this/CPdxGuiPushButton/icon_banner",
            ),
        )
        enr = enrich_and_aggregate_nodes(raw_nodes)
        self.assertFalse(any(n.name == "icon_banner" for n in enr))
        dlg = classify_activities_or_dlc_window(cont, raw_nodes, enr, include_labels=True)
        all_labels = [w.label for w in dlg.all_items]
        self.assertIn("Modalità Schermata Corte", all_labels)
        self.assertNotIn("Opzione 2", all_labels)
        self.assertNotIn("Slot manufatto 1", all_labels)
        self.assertNotIn("below base level: 40%", all_labels)
        self.assertFalse(any("current value bar" in lbl.lower() for lbl in all_labels))
        self.assertIn("Magnificenza corte attuale: 27%", all_labels)
        art_zone = next(z for z in dlg.zones if z.key == "artifacts_and_claims")
        self.assertIn("Corano Reale", [w.label for w in art_zone.items])
        self.assertEqual(
            extract_progress_highlights(raw_nodes),
            ["Magnificenza corte attuale: 27%"],
        )
        other_bar = (
            RawNode(
                widget_id=99,
                name="custom_bar",
                class_name="CPdxGuiProgressBar",
                kind=WidgetKind.LABEL,
                label="current value bar custom: 50%",
                interactive=False,
            ),
        )
        self.assertEqual(extract_progress_highlights(other_bar), ["current value bar custom: 50%"])
        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
        labels_en = [w.label for w in dlg_en.all_items]
        self.assertIn("Court Screenshot Mode", labels_en)
        self.assertIn("Current Court Grandeur: 27%", labels_en)

    def test_load_game_anonymous_back_button_routed_to_window_actions(self) -> None:
        cont = RawContainer(container_id=200, root_name="ingame_load_ingame", layer_name="middle")
        raw_nodes = (
            RawNode(
                widget_id=1,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Partita Roma 1066",
                scrollable=True,
                interactive=True,
                path="/ingame_load_ingame/scrollarea/save_item[0]/btn",
            ),
            RawNode(
                widget_id=2,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Indietro",
                scrollable=False,
                interactive=True,
                shortcut_hint="esc",
                path="/ingame_load_ingame/button_standard_back",
            ),
            RawNode(
                widget_id=3,
                name="filter_back",
                class_name="CPdxGuiCheckButton",
                kind=WidgetKind.TOGGLE,
                label="Indietro",
                scrollable=False,
                interactive=True,
                shortcut_hint="esc",
                path="/ingame_load_ingame/filter_toggle",
            ),
        )
        dlg = classify_system_window(cont, raw_nodes, raw_nodes, include_labels=False)
        save_zone = next(z for z in dlg.zones if z.key == "save_list")
        act_zone = next(z for z in dlg.zones if z.key == "window_actions")
        opt_zone = next(z for z in dlg.zones if z.key == "save_options")
        self.assertEqual([w.label for w in save_zone.items], ["Partita Roma 1066"])
        self.assertEqual([w.label for w in act_zone.items], ["Indietro"])
        self.assertEqual([w.label for w in opt_zone.items], ["Indietro"])

    def test_lobbyview_stepper_prefers_grandparent_and_main_characters_coa(self) -> None:
        nodes = (
            RawNode(
                widget_id=1,
                name="ironman_status",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Modalità Ironman disattivata",
                interactive=False,
                sort_x=100.0,
                sort_y=100.0,
                path="/lobbyview/ironman_box/label",
            ),
            RawNode(
                widget_id=2,
                name="diff_label",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Difficoltà",
                interactive=False,
                sort_x=300.0,
                sort_y=105.0,
                path="/lobbyview/difficulty_group/header/label",
            ),
            RawNode(
                widget_id=3,
                name="diff_val",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Facile",
                interactive=False,
                sort_x=350.0,
                sort_y=105.0,
                path="/lobbyview/difficulty_group/header/value",
            ),
            RawNode(
                widget_id=4,
                name="prev_btn",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                interactive=True,
                sort_x=280.0,
                sort_y=120.0,
                width=32.0,
                height=32.0,
                path="/lobbyview/difficulty_group/buttons/prev",
            ),
            RawNode(
                widget_id=5,
                name="next_btn",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                interactive=True,
                sort_x=420.0,
                sort_y=120.0,
                width=32.0,
                height=32.0,
                path="/lobbyview/difficulty_group/buttons/next",
            ),
            RawNode(
                widget_id=6,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                interactive=True,
                sort_x=100.0,
                sort_y=300.0,
                path="/lobbyview/main_characters/liege_etc_area/coa_realm_tiny",
            ),
            RawNode(
                widget_id=7,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                interactive=True,
                sort_x=220.0,
                sort_y=300.0,
                path="/character_window/main_characters/heir_player/coa_realm_tiny",
            ),
        )
        enr = enrich_and_aggregate_nodes(nodes)
        by_id = {n.widget_id: n for n in enr}
        self.assertEqual(by_id[4].label, "Difficoltà, Facile, valore precedente")
        self.assertEqual(by_id[5].label, "Difficoltà, Facile, valore successivo")
        self.assertNotIn("Ironman", by_id[4].label)
        self.assertEqual(by_id[6].label, "Stemma reame Signore")
        self.assertEqual(by_id[7].label, "Stemma reame Erede")

    def test_modify_vassal_contract_clause_prefixes_and_sigils(self) -> None:
        cont = RawContainer(
            container_id=300,
            root_name="modify_vassal_contract_interaction_window",
            layer_name="middle",
        )
        raw_nodes = (
            RawNode(
                widget_id=10,
                name="",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Diritti di Fortificazione",
                interactive=False,
                sort_x=500.0,
                sort_y=200.0,
                path="/modify_vassal_contract_interaction_window/minor_list_levels_checkboxes/grid/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/label",
            ),
            RawNode(
                widget_id=11,
                name="button_checkbox",
                class_name="CPdxGuiCheckButton",
                kind=WidgetKind.TOGGLE,
                label="Concessi",
                interactive=True,
                sort_x=520.0,
                sort_y=220.0,
                path="/modify_vassal_contract_interaction_window/minor_list_levels_checkboxes/grid/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/button_checkbox",
            ),
            RawNode(
                widget_id=12,
                name="",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Diritti di Conio",
                interactive=False,
                sort_x=500.0,
                sort_y=300.0,
                path="/modify_vassal_contract_interaction_window/non_feudal_minor_list_levels_checkboxes/grid/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/label",
            ),
            RawNode(
                widget_id=13,
                name="button_checkbox",
                class_name="CPdxGuiCheckButton",
                kind=WidgetKind.TOGGLE,
                label="Concessi",
                interactive=True,
                sort_x=520.0,
                sort_y=320.0,
                path="/modify_vassal_contract_interaction_window/non_feudal_minor_list_levels_checkboxes/grid/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/button_checkbox",
            ),
            RawNode(
                widget_id=20,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                interactive=True,
                sort_x=200.0,
                sort_y=600.0,
                path="/modify_vassal_contract_interaction_window/hbox_sigil_and_signatures/left_sigil",
            ),
            RawNode(
                widget_id=21,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                interactive=True,
                sort_x=400.0,
                sort_y=600.0,
                path="/modify_vassal_contract_interaction_window/hbox_sigil_and_signatures/right_sigil",
            ),
        )
        enr = enrich_and_aggregate_nodes(raw_nodes)
        for n in enr:
            self.assertNotIn("valore precedente", n.label.lower())
            self.assertNotIn("valore successivo", n.label.lower())
        dlg = classify_interaction_confirmation_window(cont, raw_nodes, enr, include_labels=False)
        prop_zone = next(z for z in dlg.zones if z.key == "proposal_and_send")
        prop_labels = [w.label for w in prop_zone.items]
        self.assertIn("Diritti di Fortificazione: Concessi", prop_labels)
        self.assertIn("Diritti di Conio: Concessi", prop_labels)
        actors_zone = next(z for z in dlg.zones if z.key == "actors_and_portraits")
        actor_labels = [w.label for w in actors_zone.items]
        self.assertEqual(actor_labels, ["Stemma Signore", "Stemma Vassallo"])
        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
        actors_en = next(z for z in dlg_en.zones if z.key == "actors_and_portraits")
        self.assertEqual([w.label for w in actors_en.items], ["Liege coat of arms", "Vassal coat of arms"])


if __name__ == "__main__":
    unittest.main()
