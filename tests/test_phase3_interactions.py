# -*- coding: UTF-8 -*-
"""Tests for Phase 3 interaction windows (Marriage hitbox & formatting, Declare War, Vassal Contract, Confirm)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import RawContainer, RawNode, ScreenPoint, WidgetKind  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402


class TestPhase3Interactions(unittest.TestCase):
    def test_marriage_candidate_list_formats_skills_army_and_puts_candidates_first(self) -> None:
        base_p = "/middle/marriage_interaction_window/vbox/character_list/marriage_window_character_list/characters_grid"
        nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Organizza Matrimonio", interactive=False),
            RawNode(2, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path=f"{base_p}/portrait", client_point=ScreenPoint(200, 300), width=80, height=100, sort_x=200, sort_y=300),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Principessa Hildegard di Francia Occidentale, 16, 2, 12, 5, 9, Francese, 2836", interactive=True, path=f"{base_p}/button_standard", client_point=ScreenPoint(260, 270), width=560, height=90, sort_x=240, sort_y=300),
            RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "16", interactive=False, path=f"{base_p}/skills_grid/skill_1", sort_x=500, sort_y=295),
            RawNode(5, "", "CPdxGuiTextbox", WidgetKind.LABEL, "2", interactive=False, path=f"{base_p}/skills_grid/skill_2", sort_x=520, sort_y=295),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "12", interactive=False, path=f"{base_p}/skills_grid/skill_3", sort_x=540, sort_y=295),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "5", interactive=False, path=f"{base_p}/skills_grid/skill_4", sort_x=560, sort_y=295),
            RawNode(8, "", "CPdxGuiTextbox", WidgetKind.LABEL, "9", interactive=False, path=f"{base_p}/skills_grid/skill_5", sort_x=580, sort_y=295),
            RawNode(9, "matrilineal_cb", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Matrilineare", interactive=True, client_point=ScreenPoint(300, 150), width=180, height=32),
        )
        scrs, _, _ = classify_containers(
            [RawContainer(300, "middle", "marriage_interaction_window", nodes)],
            include_labels=False,
        )
        self.assertEqual(scrs[0].screen_key, "marriage_interaction_window")
        self.assertEqual(scrs[0].zones[0].key, "choices_and_candidates")
        cand_lbl = scrs[0].zones[0].items[0].label
        self.assertTrue(cand_lbl.startswith("Seleziona candidato: Principessa Hildegard"))
        self.assertIn("Diplomazia 16", cand_lbl)
        self.assertIn("Forza militare 2836", cand_lbl)

        # When Send Proposal button is visible, confirmation zone moves first
        nodes_confirm = (
            RawNode(10, "marriage_info", "CPdxGuiTextbox", WidgetKind.LABEL, "Accettazione: +45", interactive=False),
            RawNode(11, "tutorial_highlight_send_proposal_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Invia Proposta di Matrimonio", interactive=True, client_point=ScreenPoint(400, 700), width=250, height=45),
        )
        scrs2, _, _ = classify_containers(
            [RawContainer(301, "middle", "marriage_interaction_window", nodes_confirm)],
            include_labels=False,
        )
        self.assertEqual(scrs2[0].zones[0].key, "proposal_and_send")
        self.assertIn("Accettazione: +45", scrs2[0].summary_text)

    def test_declare_war_and_vassal_contract_classification(self) -> None:
        dw_nodes = (
            RawNode(20, "str_us", "CPdxGuiTextbox", WidgetKind.LABEL, "Le tue truppe: 2400, Nemico: 1800", interactive=False),
            RawNode(21, "cb_item", "CPdxGuiPushButton", WidgetKind.BUTTON, "Rivendicazione di Contea di Capua", interactive=True, client_point=ScreenPoint(200, 300), width=350, height=44),
            RawNode(22, "tutorial_highlight_declare_war_send_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Dichiara Guerra", enabled=False, interactive=True, client_point=ScreenPoint(400, 750), width=220, height=44),
        )
        vc_nodes = (
            RawNode(30, "tyranny", "CPdxGuiTextbox", WidgetKind.LABEL, "Tirannia: +10, serve un Gancio per evitare tirannia", interactive=False),
            RawNode(31, "tax_high", "CPdxGuiPushButton", WidgetKind.BUTTON, "Tasse Feudali Alte", interactive=True, client_point=ScreenPoint(300, 350), width=160, height=36),
            RawNode(32, "tutorial_highlight_modify_contract_hook_button", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "", interactive=True, client_point=ScreenPoint(300, 500), width=180, height=32),
            RawNode(33, "send_offer_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Invia Proposta", interactive=True, client_point=ScreenPoint(300, 700), width=200, height=42),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(400, "middle", "declare_war_window", dw_nodes),
                RawContainer(401, "middle", "modify_vassal_contract_interaction_window", vc_nodes),
            ],
            include_labels=False,
        )
        dw = [s for s in scrs if s.screen_key == "declare_war_window"][0]
        vc = [s for s in scrs if s.screen_key == "modify_vassal_contract_interaction_window"][0]
        self.assertIn("2400", dw.summary_text)
        self.assertEqual(dw.zones[1].title, "Casus Belli e Obiettivi")
        self.assertTrue(any("Usa Gancio sul Contratto" in it.label for it in vc.all_items))


if __name__ == "__main__":
    unittest.main()
