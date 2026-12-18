# -*- coding: UTF-8 -*-
"""Regression tests for Lotto R8: R8.1 special governments / 3D court hardening and all 34 R8.2 DLC/Situations/Tax windows."""

from __future__ import annotations

import pathlib
import re
import sys
import unittest

TESTS_DIR = pathlib.Path(__file__).resolve().parent
ADDON_DIR = TESTS_DIR.parent / "addon" / "appModules"
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))

from ck3_core.activities_and_dlc_classifier import ACTIVITIES_AND_DLC_SPECIALIZED_ROOTS
from ck3_core.dlc_court_accolades_tax_classifier import DLC_COURT_ACCOLADES_TAX_ROOTS
from ck3_core.dlc_situations_legends_diarchy_classifier import DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS
from ck3_core.dynasty_activities_secondary_classifier import DYNASTY_ACTIVITIES_SECONDARY_ROOTS
from ck3_core.faith_culture_secondary_classifier import FAITH_CULTURE_SECONDARY_ROOTS
from ck3_core.help_catalog import _WINDOW_FAMILY_TIPS, build_context_help_entries
from ck3_core.models import RawContainer, RawNode, ScreenDialog, WidgetKind
from ck3_core.realm_strategy_classifier import REALM_STRATEGY_SPECIALIZED_ROOTS
from ck3_core.screen_classifier import classify_containers
from ck3_core.strategy_and_dlc_classifier import STRATEGY_AND_DLC_ROOTS
from ck3_core.titles_and_laws_classifier import TITLES_AND_LAWS_SPECIALIZED_ROOTS
from ck3_core.window_catalog import SCREEN_TITLES

_SYNTH_RE = re.compile(r"^(?:Opzione|Scheda)\s+\d+$", re.IGNORECASE)


def _node(
    wid: int,
    name: str,
    kind: WidgetKind,
    path: str,
    label: str = "",
    *,
    cls: str = "CPdxGuiPushButton",
    interactive: bool = True,
    x: float = 100.0,
    y: float = 100.0,
    w: float = 200.0,
    h: float = 36.0,
    progress_val: float | None = None,
    tooltip: str = "",
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name=cls,
        kind=kind,
        path=path,
        label=label,
        enabled=True,
        interactive=interactive,
        sort_x=x,
        sort_y=y,
        width=w,
        height=h,
        progress_val=progress_val,
        static_tooltip=tooltip,
    )


def _classify(root: str, nodes: tuple[RawNode, ...], *, include_labels: bool = False):
    c = RawContainer(
        container_id=0x8000 + abs(hash(root)) % 1000,
        layer_name="windows",
        root_name=root,
        nodes=nodes,
    )
    screens, _, _ = classify_containers((c,), include_labels=include_labels)
    return screens


def _all_items(dlg):
    return [it for z in dlg.zones for it in z.items]


class TestR8DlcGovernmentsAndSituations(unittest.TestCase):
    def test_zero_remaining_level_c_roots_in_strategy_and_dlc(self):
        self.assertEqual(len(DLC_COURT_ACCOLADES_TAX_ROOTS), 17)
        self.assertEqual(len(DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS), 17)
        self.assertFalse(DLC_COURT_ACCOLADES_TAX_ROOTS & DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS)
        specialized = (
            TITLES_AND_LAWS_SPECIALIZED_ROOTS
            | FAITH_CULTURE_SECONDARY_ROOTS
            | DYNASTY_ACTIVITIES_SECONDARY_ROOTS
            | REALM_STRATEGY_SPECIALIZED_ROOTS
            | ACTIVITIES_AND_DLC_SPECIALIZED_ROOTS
            | DLC_COURT_ACCOLADES_TAX_ROOTS
            | DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS
            | {"trade_market_window", "window_trade_good", "barter_window"}
        )
        remaining = STRATEGY_AND_DLC_ROOTS - specialized
        self.assertEqual(remaining, frozenset())

    def test_r81_royal_court_nan_guard_and_special_governments_hardening(self):
        rc_nodes = (
            _node(1, "court_scene_image", WidgetKind.BUTTON, "/royal_court_window/court_scene_image", "Scena 3D", y=100),
            _node(2, "fps_lbl", WidgetKind.LABEL, "/royal_court_window/fps_lbl", "60 FPS", cls="text_single", interactive=False, y=10),
            _node(3, "nan_node", WidgetKind.BUTTON, "/royal_court_window/main/nan_node", "Controllo instabile", x=float("nan"), y=float("inf"), progress_val=float("nan")),
            _node(4, "grandeur_bar", WidgetKind.LABEL, "/royal_court_window/court_grandeur/bar", "Grandiosità Livello 6", cls="CPdxGuiProgressBar", interactive=False, y=140, progress_val=60.0),
            _node(5, "throne_act", WidgetKind.BUTTON, "/royal_court_window/main/throne_act", "Tieni Udienza", y=220),
            _node(6, "close_court_view", WidgetKind.BUTTON, "/royal_court_window/close_court_view", "Chiudi Corte", y=20),
        )
        rc_dlg = _classify("royal_court_window", rc_nodes)[0]
        rc_labels = [w.label for w in _all_items(rc_dlg)]
        self.assertIn("Tieni Udienza", rc_labels)
        self.assertFalse(any("60 FPS" in lbl or "Controllo instabile" in lbl or "Scena 3D" in lbl for lbl in rc_labels))

        dom_nodes = (
            _node(10, "artifact_slot_type", WidgetKind.TAB, "/windows/domicile_window/artifact_slot_tabs/artifact_slot_type", "", cls="button_tab", y=90),
            _node(11, "building_btn", WidgetKind.BUTTON, "/windows/domicile_window/main/building_btn", "Padiglione Principale", y=180),
            _node(12, "button_close", WidgetKind.BUTTON, "/windows/domicile_window/subpanel_patrons/header/button_close", "Chiudi", y=30),
            _node(13, "button_close", WidgetKind.BUTTON, "/windows/domicile_window/CPdxGuiVBoxLayout/CPdxGuiMarginWidget/header_pattern/button_close", "Chiudi", y=20),
        )
        dom_dlg = _classify("domicile_window", dom_nodes)[0]
        dom_labels = [w.label for w in _all_items(dom_dlg)]
        self.assertIn("Slot manufatto 1", dom_labels)
        self.assertIn("Chiudi pannello subpanel patrons", dom_labels)
        self.assertIn("Chiudi", dom_labels)
        self.assertFalse(any("cpdxguivboxlayout" in lbl.lower() for lbl in dom_labels))

        adm_nodes = (
            _node(20, "", WidgetKind.BUTTON, "/windows/government_administration_window/open_themes_tab/tab_3", "", y=80, x=150),
            _node(21, "merit_btn", WidgetKind.BUTTON, "/windows/government_administration_window/merit_pool_characters_window/cand_1", "Candidato Imperiale", y=200),
            _node(22, "button_close", WidgetKind.BUTTON, "/windows/government_administration_window/header/button_close", "Chiudi", y=20),
        )
        adm_screens = _classify("government_administration_window", adm_nodes)
        self.assertEqual(len(adm_screens), 2)
        self.assertEqual(adm_screens[0].screen_key, "merit_pool_characters_window")
        adm_zones = {z.key: z for z in adm_screens[1].zones}
        self.assertIn("tabs", adm_zones)
        self.assertIn("Scheda temi amministrativi 1", [w.label for w in adm_zones["tabs"].items])
        self.assertEqual([w.label for w in adm_zones["window_actions"].items], ["Chiudi"])

        gg_nodes = (
            _node(30, "", WidgetKind.BUTTON, "/windows/window_gdp_guelph_ghibelline/CPdxGuiVBoxLayout/groups/btn_1", "", y=160, x=100, w=69, h=69, tooltip="Fazione Guelfa"),
            _node(31, "", WidgetKind.BUTTON, "/windows/window_gdp_guelph_ghibelline/CPdxGuiVBoxLayout/groups/btn_2", "", y=160, x=175, w=69, h=69, tooltip="Fazione Ghibellina"),
            _node(33, "", WidgetKind.BUTTON, "/windows/window_gdp_guelph_ghibelline/CPdxGuiVBoxLayout/history/btn_prev", "", y=300, x=100, w=37.5, h=37.5),
            _node(34, "", WidgetKind.BUTTON, "/windows/window_gdp_guelph_ghibelline/CPdxGuiVBoxLayout/history/btn_next", "", y=300, x=145, w=37.5, h=37.5),
            _node(32, "button_close", WidgetKind.BUTTON, "/windows/window_gdp_guelph_ghibelline/CPdxGuiVBoxLayout/header/button_close", "Chiudi", y=20),
        )
        gg_dlg = _classify("window_gdp_guelph_ghibelline", gg_nodes)[0]
        gg_labels = [w.label for w in _all_items(gg_dlg)]
        self.assertIn("Fazione Guelfa", gg_labels)
        self.assertIn("Fazione Ghibellina", gg_labels)
        self.assertIn("Pagina precedente cronologia", gg_labels)
        self.assertIn("Pagina successiva cronologia", gg_labels)

        for simple_root in ("government_republic_window", "window_pam_christian_church"):
            with self.subTest(root=simple_root):
                dlg = _classify(
                    simple_root,
                    (
                        _node(40, "btn_main", WidgetKind.BUTTON, f"/{simple_root}/btn_main", "Azione Istituzionale", y=160),
                        _node(41, "button_close", WidgetKind.BUTTON, f"/{simple_root}/header/button_close", "Chiudi", y=20),
                    ),
                )[0]
                self.assertGreaterEqual(len(dlg.zones), 1)

    def test_r82_module1_court_accolades_tax_and_titles(self):
        acc_nodes = (
            _node(50, "accolade_name", WidgetKind.EDIT, "/windows/accolade_view/accolade_name", "Spada dell'Alba", cls="CPdxGuiEditBox", y=70),
            _node(51, "button_me", WidgetKind.BUTTON, "/windows/accolade_view/header_pattern/button_me", "Vai al tuo personaggio", y=25),
            _node(55, "raw_noise_lbl", WidgetKind.LABEL, "/windows/accolade_view/vbox/raw_noise_lbl", "Etichetta decorativa", cls="text_single", interactive=False, y=130),
            _node(52, "hist_row", WidgetKind.LABEL, "/windows/accolade_view/vbox/scrollbox/accolade_history_entries/hist_row", "1088 — Vittoria al Torneo di Capua", cls="text_single", interactive=False, y=240),
            _node(53, "button_close", WidgetKind.BUTTON, "/windows/accolade_view/vbox/header_pattern/button_close", "Chiudi", y=200, tooltip="Go Back"),
            _node(54, "button_close", WidgetKind.BUTTON, "/windows/accolade_view/header_pattern/button_close", "Chiudi", y=20),
        )
        acc_dlg = _classify("accolade_view", acc_nodes, include_labels=False)[0]
        acc_zones = {z.key: z for z in acc_dlg.zones}
        self.assertNotIn("search_and_filters", acc_zones)
        self.assertIn("identity", acc_zones)
        self.assertEqual([w.label for w in acc_zones["identity"].items if w.name == "button_me"], ["Rinomina onorificenza"])
        self.assertTrue(any("Vittoria al Torneo di Capua" in w.label for w in acc_zones["history_entries"].items))
        self.assertIn("Torna all'onorificenza", [w.label for w in acc_zones["history_entries"].items])
        self.assertFalse(any(w.name == "raw_noise_lbl" for w in _all_items(acc_dlg)))
        self.assertEqual([w.name for w in acc_zones["window_actions"].items], ["button_close"])

        # Renamed nested filter panels and preset manager closes stay inside search_and_filters
        tax_nodes = (
            _node(60, "eligible_btn", WidgetKind.PORTRAIT, "/window_appoint_tax_collector/characters_grid/eligible_btn", "Maestro Berengario", y=180),
            _node(61, "filter_close", WidgetKind.BUTTON, "/window_appoint_tax_collector/appoint_tax_collector_filter_window/button_close", "Chiudi", y=90),
            _node(62, "button_close", WidgetKind.BUTTON, "/window_appoint_tax_collector/appoint_tax_collector_filter_window/button_close", "Chiudi", y=95),
            _node(63, "button_close", WidgetKind.BUTTON, "/window_appoint_tax_collector/header_pattern/button_close", "Chiudi finestra", y=20),
        )
        tax_dlg = _classify("window_appoint_tax_collector", tax_nodes)[0]
        tax_zones = {z.key: z for z in tax_dlg.zones}
        self.assertIn("character_filter_close", [w.name for w in tax_zones["search_and_filters"].items])
        self.assertEqual([w.name for w in tax_zones["window_actions"].items], ["button_close"])

        vass_nodes = (
            _node(70, "unassgiend_item", WidgetKind.PORTRAIT, "/window_tax_slot_vassals/unassgiend_vassals_grid/v1", "Barone Ugo", y=180),
            _node(71, "button_close", WidgetKind.BUTTON, "/window_tax_slot_vassals/tax_slot_unassigned_vassals_filter_window/button_close", "Chiudi", y=90),
            _node(72, "button_close", WidgetKind.BUTTON, "/window_tax_slot_vassals/header/button_close", "Chiudi", y=20),
        )
        vass_dlg = _classify("window_tax_slot_vassals", vass_nodes)[0]
        vass_zones = {z.key: z for z in vass_dlg.zones}
        self.assertIn("character_filter_close", [w.name for w in vass_zones["search_and_filters"].items])
        self.assertEqual([w.name for w in vass_zones["window_actions"].items], ["button_close"])

        bar_nodes = (
            _node(80, "", WidgetKind.BUTTON, "/windows/window_barbershop/button", "", y=20, x=1800, w=60, h=60),
            _node(81, "button_close_coa_realm", WidgetKind.BUTTON, "/windows/window_barbershop/barbershop_coa_window/button_close_coa_realm", "", y=40),
            _node(85, "pose_dd", WidgetKind.DROPDOWN, "/windows/window_barbershop/left_panel/pose_dd", "Posa Marziale", cls="CPdxGuiDropDown", y=160),
            _node(83, "button_checkbox", WidgetKind.TOGGLE, "/windows/window_barbershop/hide_ui_box/button_checkbox", "", y=300, tooltip="Nascondi interfaccia"),
            _node(84, "input", WidgetKind.EDIT, "/windows/window_barbershop/left_panel/input", "Cerca abiti", cls="CPdxGuiEditBox", y=120),
        )
        bar_dlg = _classify("window_barbershop", bar_nodes)[0]
        bar_zones = {z.key: z for z in bar_dlg.zones}
        self.assertEqual([w.label for w in bar_zones["window_actions"].items], ["Chiudi Barbiere senza salvare", "Chiudi stemma regno"])
        self.assertIn("pose_dd", [w.name for w in bar_zones["appearance_items"].items])
        self.assertEqual([w.name for w in bar_zones["search_and_filters"].items], ["input"])
        self.assertIn("Nascondi interfaccia", [w.label for w in _all_items(bar_dlg)])

        cv_dlg = _classify(
            "window_court_visuals",
            (
                _node(90, "visual_btn", WidgetKind.BUTTON, "/window_court_visuals/visuals/v1", "Corte Mediterranea", y=140),
                _node(91, "reset_filters_btn", WidgetKind.BUTTON, "/window_court_visuals/reset_filters_btn", "CHARACTER_RESET_FILTERS", y=260),
            ),
        )[0]
        self.assertNotIn("search_and_filters", {z.key for z in cv_dlg.zones})

        m1_samples = {
            "create_accolade_view": (
                _node(100, "accolade_name", WidgetKind.EDIT, "/create_accolade_view/accolade_name", "Lancia Sacra", cls="CPdxGuiEditBox", y=70),
                _node(101, "accolade_type_name", WidgetKind.LABEL, "/create_accolade_view/candidate_attributes_tutorial_uses_this/types_grid/accolade_type_name", "Prodezza", cls="text_single", interactive=False, y=150),
                _node(102, "", WidgetKind.BUTTON, "/create_accolade_view/candidate_attributes_tutorial_uses_this/types_grid/btn", "", y=170),
                _node(103, "button_close", WidgetKind.BUTTON, "/create_accolade_view/header/button_close", "Chiudi", y=20),
            ),
            "accolade_attribute_selection_view": (
                _node(104, "accolade_type_name", WidgetKind.LABEL, "/accolade_attribute_selection_view/types_grid/accolade_type_name", "Valoroso", cls="text_single", interactive=False, y=140),
                _node(105, "select", WidgetKind.BUTTON, "/accolade_attribute_selection_view/types_grid/select", "Seleziona elemento", y=170),
                _node(106, "confirm_button", WidgetKind.BUTTON, "/accolade_attribute_selection_view/confirm_button", "Conferma", y=340),
            ),
            "artifact_details_view": (
                _node(107, "artifact_description", WidgetKind.LABEL, "/artifact_details_view/artifact_description_scrollarea/artifact_description", "Spada forgiata nel 1066", cls="text_multi", interactive=False, y=140),
                _node(108, "reforge", WidgetKind.BUTTON, "/artifact_details_view/reforge", "Riforgia", y=260),
            ),
            "reforge_artifact_window": (
                _node(109, "effects_info", WidgetKind.LABEL, "/reforge_artifact_window/effects_info", "+2 Prodezza, +5 Prestigio", cls="text_multi", interactive=False, y=140),
                _node(110, "button_close", WidgetKind.BUTTON, "/reforge_artifact_window/header/button_close", "Chiudi", y=20),
            ),
            "change_court_type_window": (
                _node(111, "ct_lbl", WidgetKind.LABEL, "/change_court_type_window/potential_court_type/ct_lbl", "Corte Marziale (Costo 200)", cls="text_single", interactive=False, y=160),
                _node(112, "", WidgetKind.BUTTON, "/change_court_type_window/accept_btn", "Conferma cambio", y=340),
            ),
            "window_tax_slot_assign_vassal": (
                _node(113, "unasigned_vassal", WidgetKind.PORTRAIT, "/window_tax_slot_assign_vassal/unasigned_vassal/v2", "Conte Arduino", y=180),
                _node(114, "button_close", WidgetKind.BUTTON, "/window_tax_slot_assign_vassal/header/button_close", "Chiudi", y=20),
            ),
            "window_tax_slot_obligations": (
                _node(115, "obl_1", WidgetKind.BUTTON, "/window_tax_slot_obligations/obligations/obl_1", "Decima Regolare", y=160),
                _node(116, "button_close", WidgetKind.BUTTON, "/window_tax_slot_obligations/header/button_close", "Chiudi", y=20),
            ),
            "admin_vassal_detail_view": (
                _node(117, "overview_tab", WidgetKind.TAB, "/admin_vassal_detail_view/province_window_tabs/overview_tab", "Panoramica", cls="button_tab", y=80),
                _node(118, "button_goto", WidgetKind.BUTTON, "/admin_vassal_detail_view/button_goto", "Vai al Governatore", y=40),
                _node(119, "button_close", WidgetKind.BUTTON, "/admin_vassal_detail_view/button_close", "Chiudi", y=20),
            ),
            "lease_out_baronies_window": (
                _node(120, "text", WidgetKind.LABEL, "/windows/lease_out_baronies_window/titles_scroll_area/titles_grid/title_button/text", "Baronia di Cefalù", cls="text_single", interactive=False, y=140),
                _node(121, "title_button", WidgetKind.BUTTON, "/windows/lease_out_baronies_window/titles_scroll_area/titles_grid/title_button", "SELECT", y=170),
                _node(122, "confirm_button", WidgetKind.BUTTON, "/windows/lease_out_baronies_window/confirm_button", "Conferma", y=360),
            ),
            "window_title_selector": (
                _node(123, "text", WidgetKind.LABEL, "/windows/window_title_selector/titles_scroll_area/titles_grid/title_button/text", "Ducato di Calabria", cls="text_single", interactive=False, y=140),
                _node(124, "title_button", WidgetKind.BUTTON, "/windows/window_title_selector/titles_scroll_area/titles_grid/title_button", "SELECT", y=170),
                _node(125, "confirm_button", WidgetKind.BUTTON, "/windows/window_title_selector/confirm_button", "Conferma", y=360),
            ),
            "potential_agent_window": (
                _node(126, "ag_1", WidgetKind.PORTRAIT, "/potential_agent_window/characters_grid/ag_1", "Cortigiano Guido", y=180),
                _node(127, "button_close", WidgetKind.BUTTON, "/potential_agent_window/character_filter_window/button_close", "Chiudi", y=90),
                _node(128, "button_close", WidgetKind.BUTTON, "/potential_agent_window/header/button_close", "Chiudi", y=20),
            ),
            "potential_faction_member_window": (
                _node(129, "fm_1", WidgetKind.PORTRAIT, "/potential_faction_member_window/characters_grid/fm_1", "Duca Rainulfo", y=180),
                _node(130, "button_close", WidgetKind.BUTTON, "/potential_faction_member_window/header/button_close", "Chiudi", y=20),
            ),
        }
        for root, nodes in m1_samples.items():
            with self.subTest(root=root):
                dlg = _classify(root, nodes, include_labels=False)[0]
                self.assertGreaterEqual(len(dlg.zones), 1)
                self.assertFalse(any(_SYNTH_RE.match(w.label) for w in _all_items(dlg)))

    def test_r82_module2_situations_legends_diarchy_and_regions(self):
        diarchy_nodes = (
            _node(200, "tutorial_tab_visible_your_regent", WidgetKind.LABEL, "/windows/diarchy_window/tutorial_tab_visible_your_regent", "marker", interactive=False, w=0, h=0),
            _node(201, "your_regent_tab_tutorial_uses_this", WidgetKind.TAB, "/windows/diarchy_window/your_regent_tab_tutorial_uses_this", "Tuo Reggente", cls="button_tab", y=80),
            _node(202, "", WidgetKind.BUTTON, "/windows/diarchy_window/vbox/hbox/button_back", "", y=140, tooltip="Indietro ai poteri di diarchia"),
            _node(203, "button_close", WidgetKind.BUTTON, "/windows/diarchy_window/character_filter_window/button_close", "Chiudi", y=90),
            _node(204, "button_close", WidgetKind.BUTTON, "/windows/diarchy_window/header/button_close", "Chiudi", y=20),
        )
        d_dlg = _classify("diarchy_window", diarchy_nodes)[0]
        d_zones = {z.key: z for z in d_dlg.zones}
        self.assertFalse(any(w.name == "tutorial_tab_visible_your_regent" for w in _all_items(d_dlg)))
        self.assertIn("Torna alla diarchia", [w.label for w in d_zones["diarchs"].items])
        self.assertIn("character_filter_close", [w.name for w in d_zones["search_and_filters"].items])
        self.assertEqual([w.label for w in d_zones["window_actions"].items], ["Chiudi"])

        plan_loc_dlg = _classify(
            "potential_plan_location_window",
            (
                _node(210, "proj_lbl", WidgetKind.LABEL, "/potential_plan_location_window/proj_lbl", "Grande Cattedrale", cls="text_label_center", interactive=False, y=60),
                _node(211, "instr_lbl", WidgetKind.LABEL, "/potential_plan_location_window/instr_lbl", "Seleziona una provincia sulla mappa", cls="text_label_center", interactive=False, y=100),
                _node(212, "close_plan_window", WidgetKind.BUTTON, "/potential_plan_location_window/close_plan_window", "Indietro", y=200),
            ),
            include_labels=False,
        )[0]
        self.assertTrue(any("Seleziona una provincia" in w.label for w in _all_items(plan_loc_dlg)))
        self.assertEqual([w.name for w in dict((z.key, z) for z in plan_loc_dlg.zones)["window_actions"].items], ["close_plan_window"])

        landless_dlg = _classify(
            "window_landless_ruler_filter",
            (
                _node(220, "", WidgetKind.BUTTON, "/window_landless_ruler_filter/government_filter_list/btn_1", "", y=140, w=40, h=40, tooltip="Avventurieri Senza Terra"),
                _node(221, "button_close", WidgetKind.BUTTON, "/window_landless_ruler_filter/button_close", "Chiudi", y=20),
            ),
        )[0]
        lz = {z.key: z for z in landless_dlg.zones}
        self.assertIn("governments", lz)
        self.assertNotIn("search_and_filters", lz)
        self.assertIn("Avventurieri Senza Terra", [w.label for w in lz["governments"].items])

        m2_samples = {
            "organization_window": (
                _node(230, "mem_1", WidgetKind.PORTRAIT, "/organization_window/characters_grid/mem_1", "Maestro Bernardo", y=180),
                _node(231, "button_close", WidgetKind.BUTTON, "/organization_window/header/button_close", "Chiudi", y=20),
            ),
            "voting_session_result": (
                _node(232, "res_lbl", WidgetKind.LABEL, "/voting_session_result/res_lbl", "Legge approvata (7 a 2)", cls="text_multi", interactive=False, y=140),
                _node(233, "button_close", WidgetKind.BUTTON, "/voting_session_result/button_close", "Chiudi", y=20),
            ),
            "legend_chronicle": (
                _node(234, "legend_title", WidgetKind.LABEL, "/legend_chronicle/main_content/legend_title", "Cronaca di Re Federico", cls="text_single", interactive=False, y=100),
                _node(235, "chapter_text", WidgetKind.LABEL, "/legend_chronicle/main_content/chapters/chapter_text", "Capitolo I: La Croce e la Spada", cls="text_multi", interactive=False, y=150),
                _node(236, "button_close", WidgetKind.BUTTON, "/legend_chronicle/button_close", "Chiudi", y=20),
            ),
            "legend_creation": (
                _node(237, "famed_tab", WidgetKind.TAB, "/legend_creation/quality_tabs/famed_tab", "Famosa", cls="button_tab", y=80),
                _node(238, "inv_1", WidgetKind.PORTRAIT, "/legend_creation/invited_characters/inv_1", "Poeta Enrico", y=200),
            ),
            "potential_great_project_contributors_window": (
                _node(239, "c_1", WidgetKind.PORTRAIT, "/potential_great_project_contributors_window/characters_grid/c_1", "Duca Guglielmo", y=180),
                _node(240, "button_close", WidgetKind.BUTTON, "/potential_great_project_contributors_window/header/button_close", "Chiudi", y=20),
            ),
            "select_title_troop_assignment_window": (
                _node(241, "txt_1", WidgetKind.LABEL, "/select_title_troop_assignment_window/txt_1", "Assegna reggimento alla provincia", cls="text_label_center", interactive=False, y=100),
                _node(242, "close_assignment_window", WidgetKind.BUTTON, "/select_title_troop_assignment_window/close_assignment_window", "Chiudi", y=200),
            ),
            "geographical_regions_window": (
                _node(243, "reg_btn", WidgetKind.BUTTON, "/windows/geographical_regions_window/reg_btn", "world_europe_south_italy", y=160, tooltip="Italia Meridionale"),
                _node(244, "clr_btn", WidgetKind.BUTTON, "/windows/geographical_regions_window/clr_btn", "Clear Selection", y=100),
                _node(260, "editbox_search_field", WidgetKind.EDIT, "/windows/geographical_regions_window/editbox_search_field", "Cerca regione", cls="CPdxGuiEditBox", y=80),
            ),
            "window_silk_road": (
                _node(245, "cat_lbl", WidgetKind.LABEL, "/windows/window_silk_road/silk_road_catalysts_window/catalyst_entries/cat_lbl", "Carovana Imperiale (+25%)", cls="text_multi", interactive=False, y=220),
                _node(246, "visit_bazaar", WidgetKind.BUTTON, "/windows/window_silk_road/visit_bazaar", "Visita Bazar", y=150),
            ),
            "window_the_great_steppe": (
                _node(247, "task_1", WidgetKind.BUTTON, "/windows/window_the_great_steppe/task_items/task_1", "Tributo della Steppa", y=160),
                _node(248, "herd_1", WidgetKind.PORTRAIT, "/windows/window_the_great_steppe/herd_leaderboard_window/characters_grid/herd_1", "Khan Batu", y=240),
            ),
            "window_tgp_natural_disaster": (
                _node(249, "", WidgetKind.BUTTON, "/windows/window_tgp_natural_disaster/window_natural_disaster_participant_groups/grp_1", "", y=200, w=46, h=46, tooltip="Sovrani Colpiti"),
                _node(261, "sort_btn", WidgetKind.BUTTON, "/windows/window_tgp_natural_disaster/sort_buttons/sort_btn", "Ordina per rango", y=120),
                _node(250, "button_close", WidgetKind.BUTTON, "/windows/window_tgp_natural_disaster/header/button_close", "Chiudi", y=20),
            ),
            "window_situation_list": (
                _node(251, "open_legens_tab", WidgetKind.TAB, "/window_situation_list/situation_tabs/open_legens_tab", "Leggende", cls="button_tab", y=80),
                _node(252, "sit_btn", WidgetKind.BUTTON, "/window_situation_list/situations_content/sit_btn", "Crisi del Sultanato", y=180),
            ),
            "window_situation_participation": (
                _node(253, "part_1", WidgetKind.PORTRAIT, "/window_situation_participation/participant_section/characters_grid/part_1", "Emir Tariq", y=180),
                _node(254, "button_close", WidgetKind.BUTTON, "/window_situation_participation/header/button_close", "Chiudi", y=20),
            ),
            "situation_sub_region_window": (
                _node(255, "eff_lbl", WidgetKind.LABEL, "/situation_sub_region_window/effects/eff_lbl", "Bonus Commercio Marittimo +10%", cls="text_multi", interactive=False, y=140),
                _node(256, "button_close", WidgetKind.BUTTON, "/situation_sub_region_window/header/button_close", "Chiudi", y=20),
            ),
            "struggle_involvement_window": (
                _node(257, "cult_lbl", WidgetKind.LABEL, "/struggle_involvement_window/culture_section/cult_lbl", "Cultura Andalusa (Coinvolta)", cls="text_single", interactive=False, y=220),
                _node(258, "faith_lbl", WidgetKind.LABEL, "/struggle_involvement_window/faith_section/faith_lbl", "Fede Mozarabica (Coinvolta)", cls="text_single", interactive=False, y=260),
                _node(259, "button_close", WidgetKind.BUTTON, "/struggle_involvement_window/header/button_close", "Chiudi", y=20),
            ),
        }
        for root, nodes in m2_samples.items():
            with self.subTest(root=root):
                dlg = _classify(root, nodes, include_labels=False)[0]
                self.assertGreaterEqual(len(dlg.zones), 1)
                self.assertFalse(any(_SYNTH_RE.match(w.label) for w in _all_items(dlg)))
                if root == "geographical_regions_window":
                    reg_items = dict((z.key, z) for z in dlg.zones)["regions"].items
                    self.assertFalse(any("Clear Selection" in w.label for w in reg_items))
                if root == "window_tgp_natural_disaster":
                    flt_items = dict((z.key, z) for z in dlg.zones)["search_and_filters"].items
                    self.assertIn("sort_btn", [w.name for w in flt_items])

    def test_help_catalog_and_titles_for_all_40_r8_roots(self):
        r8_all = (
            DLC_COURT_ACCOLADES_TAX_ROOTS
            | DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS
            | {
                "royal_court_window",
                "government_republic_window",
                "domicile_window",
                "government_administration_window",
                "window_gdp_guelph_ghibelline",
                "window_pam_christian_church",
            }
        )
        self.assertEqual(len(r8_all), 40)
        arrow = chr(45) + chr(62)
        for root in sorted(r8_all):
            with self.subTest(root=root):
                self.assertIn(root, SCREEN_TITLES)
                self.assertIn(root, _WINDOW_FAMILY_TIPS)
                dlg = ScreenDialog(dialog_id=1, screen_key=root, title=SCREEN_TITLES[root], is_modal=False)
                ctx_title, entries = build_context_help_entries(dlg)
                self.assertTrue(ctx_title)
                self.assertTrue(entries)
                for ent in entries:
                    self.assertNotIn(arrow, ent.keys)
                    self.assertNotIn(arrow, ent.description)


if __name__ == "__main__":
    unittest.main()
