# -*- coding: UTF-8 -*-
"""Comprehensive verification tests for Lotto 5 (Missing Windows/Popups, 2D Grids, DLC/Florin Classifiers, Map Pins & Radar)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.gameplay_classifier import GAMEPLAY_PANEL_ROOTS
from appModules.ck3_core.help_catalog import build_context_help_entries
from appModules.ck3_core.interaction_classifier import INTERACTION_SCREEN_ROOTS
from appModules.ck3_core.military_war_classifier import MILITARY_WAR_SCREEN_ROOTS, build_map_radar_dialog
from appModules.ck3_core.models import (
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes
from appModules.ck3_core.screen_classifier import _is_hud_container, classify_containers
from appModules.ck3_core.text_cleaner import WIDGET_NAME_FALLBACKS
from appModules.ck3_core.window_catalog import EVENT_SCREEN_KEYS, SCREEN_TITLES
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider


def _make_node(
    wid: int,
    name: str,
    path: str,
    label: str = "",
    *,
    kind: WidgetKind = WidgetKind.BUTTON,
    interactive: bool = True,
    x: float = 100.0,
    y: float = 100.0,
    w: float = 160.0,
    h: float = 40.0,
    tooltip: str = "",
    shortcut: str = "",
) -> RawNode:
    cx = x + w * 0.5
    cy = y + h * 0.5
    return RawNode(
        widget_id=wid,
        name=name,
        class_name="button_standard" if interactive else "text_single",
        kind=kind,
        label=label,
        enabled=True,
        selected=False,
        interactive=interactive,
        client_point=ScreenPoint(cx, cy),
        width=w,
        height=h,
        path=path,
        sort_x=x,
        sort_y=y,
        static_tooltip=tooltip,
        shortcut_hint=shortcut,
    )


def _containers_for(
    root_name: str,
    nodes: tuple[RawNode, ...],
    *,
    layer: str = "top",
    native_modal: bool = False,
    cid: int = 0x550000,
) -> tuple[RawContainer, ...]:
    c = RawContainer(
        container_id=cid,
        root_name=root_name,
        layer_name=layer,
        nodes=nodes,
        window_rect=(100.0, 100.0, 1200.0, 760.0),
        is_native_modal=native_modal,
    )
    return (c,)


class TestLotto5WindowsAndPopups(unittest.TestCase):
    def test_scheme_events_and_interaction_popups_are_modal(self) -> None:
        for ev in (
            "scheme_successful_event",
            "scheme_failed_event",
            "scheme_conclusion_event_no_header",
            "visit_settlement_window",
        ):
            self.assertIn(ev, EVENT_SCREEN_KEYS)
            self.assertIn(ev, SCREEN_TITLES)
            snap = _containers_for(
                ev,
                (
                    _make_node(1, "title", f"/{ev}/title", "Titolo Evento", kind=WidgetKind.LABEL, interactive=False, y=20.0),
                    _make_node(2, "opt", f"/{ev}/event_option_button", "Concludi", y=120.0),
                ),
            )
            dlgs, _, _ = classify_containers(snap, include_labels=True, hud_mode=False)
            self.assertTrue(dlgs)
            self.assertEqual(dlgs[0].screen_key, ev)
            self.assertTrue(dlgs[0].is_modal)

        for pop in (
            "call_ally_interaction_notification_window",
            "marriage_interaction_notification_window",
            "interfere_in_war_interaction_notification_window",
        ):
            snap = _containers_for(
                pop,
                (
                    _make_node(10, "header_text", f"/{pop}/header_text", "Richiesta Alleato", kind=WidgetKind.LABEL, interactive=False),
                    _make_node(11, "send_button", f"/{pop}/send_button", "Accetta", y=160.0),
                ),
                layer="middle",
            )
            dlgs, _, _ = classify_containers(snap, include_labels=True, hud_mode=False)
            self.assertEqual(dlgs[0].screen_key, pop)
            self.assertTrue(dlgs[0].is_modal)

    def test_multiplayer_and_system_modals_and_is_hud_container_exclusion(self) -> None:
        self.assertIn("holding_type_selection_view", GAMEPLAY_PANEL_ROOTS)
        self.assertIn("hired_troop_detail_view", MILITARY_WAR_SCREEN_ROOTS)
        self.assertIn("Dettaglio Truppe Assoldate", SCREEN_TITLES["hired_troop_detail_view"])

        for mp_root, expect_modal in (
            ("JominiServerBrowser", False),
            ("JominiMultiplayerSetupWindow", True),
            ("JominiJoinServerDialog", True),
            ("multiplayer_join_request_dialog", True),
            ("multiplayer_oos_message", True),
            ("JominiMultiplayerEndPreparationConfirmation", True),
            ("dynasty_perk_confirmation_popup", True),
        ):
            self.assertIn(mp_root, SCREEN_TITLES)
            snap = _containers_for(
                mp_root,
                (_make_node(20, "confirm_button", f"/{mp_root}/confirm_button", "Conferma"),),
            )
            dlgs, _, _ = classify_containers(snap, include_labels=True, hud_mode=False)
            self.assertEqual(dlgs[0].screen_key, mp_root)
            self.assertEqual(dlgs[0].is_modal, expect_modal)

        # Specialized roots on layer='middle' must never be mistaken for HUD containers
        for root_sample in (
            "find_title_view",
            "mercenary_window",
            "marriage_interaction_window",
            "call_ally_interaction_notification_window",
            "character_event",
            "diplomatic_response_dialog",
        ):
            c = RawContainer(
                container_id=0x77,
                root_name=root_sample,
                layer_name="middle",
                nodes=(),
            )
            self.assertFalse(_is_hud_container(c), f"{root_sample} falsely classified as HUD")

        self.assertIn("marriage_interaction_window", INTERACTION_SCREEN_ROOTS)


class TestLotto5TwoDGridsAndEnrichments(unittest.TestCase):
    def test_indexed_2d_tall_cards_and_unindexed_nearest_x(self) -> None:
        # Level 1: 2 tall indexed cards side-by-side inside CPdxGuiFixedGridBox (height=150)
        nodes = (
            _make_node(101, "card_btn", "/win/CPdxGuiFixedGridBox/widget[0]/card_btn", "Opzione A", x=40.0, y=100.0, h=140.0),
            _make_node(102, "cost_lbl", "/win/CPdxGuiFixedGridBox/widget[0]/cost_lbl", "Costo 100", kind=WidgetKind.LABEL, interactive=False, x=50.0, y=195.0),
            _make_node(103, "eff_lbl", "/win/CPdxGuiFixedGridBox/widget[0]/eff_lbl", "+10 Prestigio", kind=WidgetKind.LABEL, interactive=False, x=50.0, y=220.0),
            _make_node(201, "card_btn", "/win/CPdxGuiFixedGridBox/widget[1]/card_btn", "Opzione B", x=420.0, y=100.0, h=140.0),
            _make_node(202, "cost_lbl", "/win/CPdxGuiFixedGridBox/widget[1]/cost_lbl", "Costo 250", kind=WidgetKind.LABEL, interactive=False, x=430.0, y=195.0),
        )
        enr = enrich_and_aggregate_nodes(nodes)
        btn_a = [n for n in enr if n.widget_id == 101][0]
        btn_b = [n for n in enr if n.widget_id == 201][0]
        self.assertIn("Costo 100", btn_a.label)
        self.assertIn("+10 Prestigio", btn_a.label)
        self.assertNotIn("Costo 250", btn_a.label)
        self.assertIn("Costo 250", btn_b.label)
        self.assertNotIn("Costo 100", btn_b.label)

        # Level 2: unindexed 2-column grid on same Y band (>=60px apart) uses nearest-X
        unidx = (
            _make_node(301, "col_btn", "/win/option_grid/hbox/col_btn", "Scelta Sx", x=40.0, y=100.0),
            _make_node(302, "col_lbl", "/win/option_grid/hbox/col_lbl", "Dettaglio Sx", kind=WidgetKind.LABEL, interactive=False, x=90.0, y=100.0),
            _make_node(303, "col_btn", "/win/option_grid/hbox/col_btn", "Scelta Dx", x=520.0, y=100.0),
            _make_node(304, "col_lbl", "/win/option_grid/hbox/col_lbl", "Dettaglio Dx", kind=WidgetKind.LABEL, interactive=False, x=560.0, y=100.0),
        )
        enr2 = enrich_and_aggregate_nodes(unidx)
        sx = [n for n in enr2 if n.widget_id == 301][0]
        dx = [n for n in enr2 if n.widget_id == 303][0]
        self.assertIn("Dettaglio Sx", sx.label)
        self.assertNotIn("Dettaglio Dx", sx.label)
        self.assertIn("Dettaglio Dx", dx.label)
        self.assertNotIn("Dettaglio Sx", dx.label)

    def test_message_settings_skip_and_targeted_enrichments(self) -> None:
        # window_message_settings must never aggregate across VBoxLayout[k]
        msg_nodes = (
            _make_node(401, "row_btn", "/window_message_settings/CPdxGuiVBoxLayout[0]/row_btn", "Tipo Messaggio", x=40.0, y=100.0),
            _make_node(402, "desc_lbl", "/window_message_settings/CPdxGuiVBoxLayout[0]/desc_lbl", "Descrizione Estesa", kind=WidgetKind.LABEL, interactive=False, x=40.0, y=130.0),
        )
        enr_msg = enrich_and_aggregate_nodes(msg_nodes)
        self.assertEqual(len(enr_msg), 2)

        # Treasury steppers '<' and '>' with leading receiver count ("12") left of percentage ("35%")
        tr_nodes = (
            _make_node(500, "recv", "/window_treasury_budget_change/recv", "12", kind=WidgetKind.LABEL, interactive=False, x=20.0, y=120.0),
            _make_node(501, "cat", "/window_treasury_budget_change/cat", "Stipendi Militari", kind=WidgetKind.LABEL, interactive=False, x=60.0, y=120.0),
            _make_node(502, "dec", "/window_treasury_budget_change/dec", "<", x=280.0, y=120.0),
            _make_node(503, "val", "/window_treasury_budget_change/val", "35%", kind=WidgetKind.LABEL, interactive=False, x=340.0, y=120.0),
            _make_node(504, "inc", "/window_treasury_budget_change/inc", ">", x=400.0, y=120.0),
        )
        enr_tr = enrich_and_aggregate_nodes(tr_nodes)
        dec_n = [n for n in enr_tr if n.widget_id == 502][0]
        inc_n = [n for n in enr_tr if n.widget_id == 504][0]
        self.assertEqual(dec_n.label, "Riduci bilancio: Stipendi Militari (35%)")
        self.assertEqual(inc_n.label, "Aumenta bilancio: Stipendi Militari (35%)")

        # Royal Court amenity radios (real button_checkbox name from shared/buttons.gui)
        rc_nodes = tuple(
            _make_node(600 + i, "button_checkbox", "/royal_court_window/court_amenity_fashion/button_checkbox", "", x=100.0 + i * 40.0, y=200.0)
            for i in range(5)
        )
        enr_rc = enrich_and_aggregate_nodes(rc_nodes)
        self.assertEqual([n.label for n in enr_rc], [f"Comodità Moda: livello {i}" for i in range(1, 6)])

        # Tax slots real CK3 tree (unnamed buttons inside tax_slot_list and taxpayer_box crossing Y=12 boundary + Italian mod tooltips)
        tax_nodes = (
            _make_node(701, "", "/window_manage_tax_slots/tax_slot_list/widget/hbox/button", "", x=100.0, y=10.0, tooltip="Sostituire esattore"),
            _make_node(702, "", "/window_manage_tax_slots/tax_slot_list/widget/hbox/button", "", x=150.0, y=13.0, tooltip="Fuoco esattore"),
            _make_node(703, "", "/window_manage_tax_slots/tax_slot_list/widget/taxpayer_box/button", "", x=300.0, y=10.0),
            _make_node(704, "", "/window_manage_tax_slots/tax_slot_list/widget/taxpayer_box/button", "", x=350.0, y=13.0, tooltip="Gestione contribuenti"),
        )
        enr_tax = enrich_and_aggregate_nodes(tax_nodes)
        self.assertEqual([n.label for n in enr_tax], ["Sostituisci esattore", "Rimuovi esattore", "Obblighi esattoria", "Gestisci vassalli esattoria"])

        # Domicile vertical bookmarks (real unnamed buttons with Control più 1..3 combo, Discepoli sharing tab_2, & my_realm_window mass_directives)
        dom_nodes = (
            _make_node(801, "", "/domicile_window/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton", "", kind=WidgetKind.BUTTON, tooltip="Seguaci del campo", shortcut="Control più 3"),
            _make_node(802, "", "/domicile_window/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton", "", kind=WidgetKind.BUTTON, tooltip="Albo dei Mecenati", shortcut="Control più 2"),
            _make_node(803, "", "/domicile_window/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton", "", kind=WidgetKind.BUTTON, tooltip="Artigianato Domicile: artefatti", shortcut=""),
            _make_node(804, "", "/domicile_window/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton", "", kind=WidgetKind.BUTTON, tooltip="", shortcut="Control più 1"),
            _make_node(805, "", "/domicile_window/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton", "", kind=WidgetKind.BUTTON, tooltip="Anziano e Discepolo", shortcut="Control più 2"),
            _make_node(806, "", "/my_realm_window/button_standard", "", shortcut="Alt più D"),
        )
        enr_dom = enrich_and_aggregate_nodes(dom_nodes)
        self.assertEqual([n.label for n in enr_dom], ["Seguaci", "Patroni", "Manufatti", "Panoramica", "Discepoli", "Direttive di massa ai vassalli"])

        self.assertIn("construct_button", WIDGET_NAME_FALLBACKS)
        self.assertIn("upgrade_button", WIDGET_NAME_FALLBACKS)
        self.assertIn("mass_directives", WIDGET_NAME_FALLBACKS)
        self.assertNotIn("button_give_directive", WIDGET_NAME_FALLBACKS)


class TestLotto5DlcFlorinClassifiersAndMapPins(unittest.TestCase):
    def test_government_administration_extracts_nested_merit_pool_modal(self) -> None:
        nodes = (
            _make_node(1, "open_themes_tab", "/government_administration_window/open_themes_tab", "Temi", kind=WidgetKind.TAB),
            _make_node(2, "admin_panel_character_item_merit_rank", "/government_administration_window/admin_panel_character_item_merit_rank", "Grado 3", y=140.0),
            _make_node(3, "merit_candidate", "/government_administration_window/merit_pool_characters_window/characters_grid/merit_candidate", "Candidato Wei", y=220.0),
        )
        dlgs, _, _ = classify_containers(_containers_for("government_administration_window", nodes), include_labels=True, hud_mode=False)
        keys = [d.screen_key for d in dlgs]
        self.assertEqual(keys, ["merit_pool_characters_window", "government_administration_window"])
        self.assertTrue(dlgs[0].is_modal)
        self.assertEqual(dlgs[0].title, "Graduatoria Merito Candidati")
        parent_zks = {z.key for z in dlgs[1].zones}
        self.assertIn("exams_and_merit", parent_zks)
        self.assertIn("tabs", parent_zks)

    def test_royal_court_domicile_and_new_dlc_classifiers(self) -> None:
        rc_nodes = (
            _make_node(10, "tab_artifact_tutorial_uses_this", "/royal_court_window/tab_artifact_tutorial_uses_this", "Manufatti di Corte", kind=WidgetKind.BUTTON),
            _make_node(11, "court_event_opt", "/royal_court_window/court_event_window/event_option", "Accetta petizione"),
            _make_node(12, "button_checkbox", "/royal_court_window/court_amenity_fashion/button_checkbox", ""),
            _make_node(13, "fund_btn", "/royal_court_window/inspirations/fund_btn", "Finanzia ispirazione"),
            _make_node(14, "court_lang", "/royal_court_window/court_grandeur/court_language", "Lingua di Corte"),
        )
        dlgs, _, _ = classify_containers(_containers_for("royal_court_window", rc_nodes), include_labels=True, hud_mode=False)
        rc_zks = [z.key for z in dlgs[0].zones]
        self.assertEqual(rc_zks[0], "court_event")
        self.assertIn("amenities_and_grandeur", rc_zks)
        amen_names = {w.name for z in dlgs[0].zones if z.key == "amenities_and_grandeur" for w in z.items}
        self.assertIn("court_lang", amen_names)
        self.assertIn("inspirations", rc_zks)
        self.assertIn("tabs", rc_zks)

        dom_c_nodes = (
            _make_node(15, "building_slot_empty", "/domicile_window/building_slot_empty", "Slot vuoto"),
            _make_node(16, "library_1_slot", "/domicile_window/bookmark_artifacts/library_1_slot", "Slot Biblioteca 1"),
            _make_node(17, "", "/domicile_window/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton", "", kind=WidgetKind.BUTTON, shortcut="Control più 1"),
        )
        dlgs_dom, _, _ = classify_containers(_containers_for("domicile_window", dom_c_nodes), include_labels=True, hud_mode=False)
        dom_zmap = {z.key: {w.name for w in z.items} for z in dlgs_dom[0].zones}
        self.assertIn("library_1_slot", dom_zmap.get("followers_and_patrons", set()))
        self.assertIn("Panoramica", {w.label for z in dlgs_dom[0].zones if z.key == "tabs" for w in z.items})

        for root_name in (
            "task_contract",
            "window_move_domicile",
            "merit_pool_characters_window",
            "window_manage_tax_slots",
            "window_treasury_budget_change",
            "assembly_window",
            "decision_approval_window",
            "window_situation",
            "great_project",
            "plan_great_project",
            "epidemics_window",
        ):
            snap = _containers_for(
                root_name,
                (_make_node(50, "primary_btn", f"/{root_name}/primary_btn", "Azione Principale"),),
            )
            dlgs_r, _, _ = classify_containers(snap, include_labels=True, hud_mode=False)
            self.assertEqual(dlgs_r[0].screen_key, root_name)
            if root_name == "decision_approval_window":
                self.assertTrue(dlgs_r[0].is_modal)

        # Dynastic Cycle & Legends must preserve exact main zone title
        for reg_root in ("window_tgp_dynastic_cycle", "legends_window"):
            snap = _containers_for(
                reg_root,
                (_make_node(60, "action", f"/{reg_root}/action", "Azione"),),
            )
            dlgs_reg, _, _ = classify_containers(snap, include_labels=True, hud_mode=False)
            self.assertEqual(dlgs_reg[0].zones[0].title, "Stato, Fasi e Azioni Principali")

        # Help catalog coverage for new families
        for fam in ("royal_court_window", "task_contract", "map_radar_panel", "JominiServerBrowser"):
            snap_h = _containers_for(fam, (_make_node(70, "ok_btn", f"/{fam}/ok_btn", "Conferma"),))
            dlgs_h, _, _ = classify_containers(snap_h, include_labels=True, hud_mode=False)
            _, entries = build_context_help_entries(dlgs_h[0] if dlgs_h else None)
            self.assertTrue(len(entries) >= 3)

    def test_map_pin_20_plus_categories_and_radar_points_of_interest(self) -> None:
        cases = (
            ("icon_combat", "Battaglia"),
            ("icon_siege", "Assedio"),
            ("unit_widget", "Armata"),
            ("rally_point_widget", "Punto di Raduno"),
            ("raidable_holding", "Razzia"),
            ("trade_post_pin", "Avamposto Commerciale"),
            ("market_icon", "Mercato"),
            ("silk_road_node", "Via della Seta"),
            ("situation_pin", "Situazione"),
            ("activity_pin", "Attività"),
            ("travel_pin", "Viaggio"),
            ("epidemic_icon", "Epidemia"),
            ("legend_banner", "Leggenda"),
            ("domicile_camp_icon", "Domicilio"),
            ("great_project_pin", "Grande Progetto"),
            ("radiance_value_icon", "Grande Progetto"),
            ("holy_site_icon", "Luogo Sacro"),
            ("holy_order_pin", "Ordine Sacro"),
            ("clerical_region_pin", "Regione Clericale"),
            ("religious_head_icon", "Capo Religioso"),
            ("faith_rite_capitals_pin", "Capo Religioso"),
            ("task_contract_pin", "Contratto"),
            ("special_building_pin", "Edificio Speciale"),
            ("unique_district_pin", "Distretto Unico"),
            ("top_produced_good_pin", "Bene Prodotto"),
            ("barterable_holding_pin", "Baratto"),
            ("migration_widget_pin", "Migrazione"),
            ("landless_rulers_pin", "Avventuriero"),
            ("confederation_icon_pin", "Confederazione"),
            ("admin_province_pin", "Provincia Amministrativa"),
            ("council_task_pin", "Incarico del Consiglio"),
            ("ford_widget_pin", "Guado o Stretto"),
            ("struggle_icon", "Conflitto"),
            ("realm_capital_icon", "Capitale"),
            ("title_capital_icon", "Capitale"),
            ("title_troop_pin", "Truppe Titolari"),
            ("men_at_arms_origin_pin", "Truppe Titolari"),
            ("embark_fleet_pin", "Imbarco Flotta"),
            ("plain_province_widget", "Provincia"),
        )
        for name, expected in cases:
            self.assertEqual(PdxGuiMemoryProvider._classify_map_pin_kind(name, "middle_layer"), expected)

        # Verify bare 'camp' / '*_camp' token splits cleanly despite space before path, and 'campania' -> Provincia
        self.assertEqual(PdxGuiMemoryProvider._classify_map_pin_kind("camp", "middle_layer"), "Domicilio")
        self.assertEqual(PdxGuiMemoryProvider._classify_map_pin_kind("my_camp", "middle_layer"), "Domicilio")
        self.assertEqual(PdxGuiMemoryProvider._classify_map_pin_kind("province_campania", "middle_layer"), "Provincia")

        # Build Radar Dialog with tactical + points_of_interest + provinces
        pins = (
            WidgetNode(1, "u1", "btn", WidgetKind.BUTTON, "Armata: Prima Armata", True, True, True, client_point=ScreenPoint(200.0, 200.0)),
            WidgetNode(2, "tp1", "btn", WidgetKind.BUTTON, "Avamposto Commerciale: Venezia", True, True, True, client_point=ScreenPoint(400.0, 300.0)),
            WidgetNode(3, "pr1", "btn", WidgetKind.BUTTON, "Provincia: Roma", True, True, True, client_point=ScreenPoint(600.0, 400.0)),
        )
        radar = build_map_radar_dialog(pins, 1920, 1080)
        zkeys = [z.key for z in radar.zones]
        self.assertEqual(zkeys, ["tactical", "points_of_interest", "provinces"])
        self.assertIn("punti di interesse", radar.summary_text)

        # When only tactical + province pins exist, points_of_interest is omitted cleanly
        radar_no_poi = build_map_radar_dialog((pins[0], pins[2]), 1920, 1080)
        self.assertEqual([z.key for z in radar_no_poi.zones], ["tactical", "provinces"])


if __name__ == "__main__":
    unittest.main()
