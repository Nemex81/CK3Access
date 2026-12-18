# -*- coding: UTF-8 -*-
"""Comprehensive verification tests for Trade, Markets, Route Planner, Barter, and Merchant Interactions overhaul."""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController
from appModules.ck3_core.help_catalog import build_context_help_entries
from appModules.ck3_core.models import (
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
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes
from appModules.ck3_core.screen_classifier import classify_containers
from appModules.ck3_core.speech_pipeline import SpeechPipeline
from appModules.ck3_core.text_cleaner import (
    WIDGET_NAME_FALLBACKS,
    needs_tooltip_enrichment,
)
from appModules.ck3_core.trade_windows_classifier import TRADE_GOOD_NAMES_IT, _normalize_trade_text
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider, _RE_TRADE_VALUE_ONLY


def _node(
    wid: int,
    name: str,
    path: str,
    label: str = "",
    *,
    kind: WidgetKind = WidgetKind.BUTTON,
    interactive: bool = True,
    enabled: bool = True,
    selected: bool = False,
    x: float = 100.0,
    y: float = 100.0,
    w: float = 160.0,
    h: float = 40.0,
    shortcut: str = "",
    tooltip: str = "",
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name="CPdxGuiPushButton" if interactive else "CPdxGuiTextbox",
        kind=kind,
        label=label,
        enabled=enabled,
        selected=selected,
        interactive=interactive,
        client_point=ScreenPoint(x + w * 0.5, y + h * 0.5),
        width=w,
        height=h,
        path=path,
        sort_x=x,
        sort_y=y,
        shortcut_hint=shortcut,
        static_tooltip=tooltip,
    )


class TestTradeOverhaulRoutesAndInteractions(unittest.TestCase):
    def test_trade_market_interaction_window_live_commission_replay_clean(self) -> None:
        base = "/middle/trade_market_interaction_window/CPdxGuiVBoxLayout"
        nodes = (
            _node(1, "header_text", f"{base}/header/header_text", "Commissiona rotta commerciale", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base}/CPdxGuiVBoxLayout/CPdxGuiTextbox", "Scegliere il mercato commerciale", kind=WidgetKind.LABEL, interactive=False, y=80.0),
            _node(3, "", f"{base}/trade_market_list/CPdxGuiVBoxLayout/trade_market_grid/CPdxGuiHBoxLayout/CPdxGuiPushButton", "Il Sarda Mercato", selected=True, x=200.0, y=140.0, w=600.0),
            _node(4, "", f"{base}/trade_market_list/CPdxGuiVBoxLayout/trade_market_grid/CPdxGuiHBoxLayout/CPdxGuiPushButton", "", x=820.0, y=140.0, w=50.0),
            _node(5, "", f"{base}/interaction_window_trade_good_list_picker/CPdxGuiScrollArea/CPdxGuiVBoxLayout/trade_good_grid_small/CPdxGuiTextbox", "- No.27", kind=WidgetKind.LABEL, interactive=False, y=240.0),
            _node(6, "", f"{base}/interaction_window_trade_good_list_picker/CPdxGuiScrollArea/CPdxGuiVBoxLayout/trade_good_grid_small/CPdxGuiPushButton", "Trade Good Beer, saldo -30", enabled=True, x=200.0, y=280.0),
            _node(7, "", f"{base}/interaction_window_trade_good_list_picker/CPdxGuiScrollArea/CPdxGuiVBoxLayout/trade_good_grid_small/CPdxGuiPushButton", "Trade Good Grain, saldo +88.5", enabled=False, x=360.0, y=280.0),
            _node(8, "", f"{base}/interaction_window_trade_good_list_picker/CPdxGuiScrollArea/CPdxGuiVBoxLayout/trade_good_grid_small/CPdxGuiPushButton", "Trade Good Dyes", enabled=False, x=200.0, y=340.0),
            _node(9, "", f"{base}/interaction_window_trade_good_list_picker/CPdxGuiHBoxLayout/CPdxGuiTextbox", "avviso Nessun obiettivo selezionato", kind=WidgetKind.LABEL, interactive=False, y=420.0),
            _node(10, "button_checkbox", f"{base}/options_grid/multiple_selection_options/CPdxGuiWidget/CPdxGuiHBoxLayout/button_checkbox", "", kind=WidgetKind.TOGGLE, enabled=False, x=200.0, y=470.0, w=40.0),
            _node(11, "", f"{base}/options_grid/multiple_selection_options/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiTextbox", "Utilizzare un Gancio Forte", kind=WidgetKind.LABEL, interactive=False, x=260.0, y=470.0),
            _node(12, "no_trade_good_selected_info", f"{base}/effects/effects_scrollarea/CPdxGuiVBoxLayout/no_trade_good_selected_info", "Seleziona un Merci per mostrarne gli effetti", kind=WidgetKind.LABEL, interactive=False, y=520.0),
            _node(13, "", f"{base}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox", "Costo:", kind=WidgetKind.LABEL, interactive=False, x=400.0, y=1890.0),
            _node(14, "", f"{base}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox", "prestigio 200", kind=WidgetKind.LABEL, interactive=False, x=490.0, y=1888.0),
            _node(15, "send_offer_button", f"{base}/CPdxGuiVBoxLayout/send_offer_button", "Commissiona rotta commerciale", enabled=False, x=300.0, y=650.0, w=600.0),
            _node(16, "button_close", f"{base}/header/button_close", "", x=950.0, y=40.0, w=50.0),
        )
        scrs, _, _ = classify_containers((RawContainer(0x901, "middle", "trade_market_interaction_window", nodes, is_native_modal=True),), include_labels=True, hud_mode=False)
        self.assertEqual(len(scrs), 1)
        dlg = scrs[0]
        self.assertEqual(dlg.screen_key, "trade_market_interaction_window")
        self.assertEqual(dlg.title, "Interazione Mercato: Commissiona rotta commerciale")
        self.assertTrue(dlg.is_modal)
        zkeys = [z.key for z in dlg.zones]
        self.assertEqual(
            zkeys,
            [
                "status_and_next_step",
                "markets",
                "goods_or_categories",
                "summary_and_confirm",
                "unavailable_goods",
                "window_actions",
            ],
        )
        self.assertEqual(dlg.zones[1].title, "Passo 1: Scelta Mercato Commerciale")
        self.assertEqual(dlg.zones[2].title, "Passo 2: Merci o Categorie Disponibili")
        self.assertEqual(dlg.zones[3].title, "Passo 3: Opzioni e Conferma")
        self.assertEqual(dlg.zones[5].title, "Azioni Finestra e Schede Mercato")
        self.assertNotIn("- No.27", dlg.summary_text)
        self.assertIn("Costo: prestigio 200", dlg.summary_text)
        self.assertIn("Seleziona una merce per mostrarne gli effetti", dlg.summary_text)

        z_status = [w.label for w in dlg.zones[0].items]
        self.assertEqual(len(z_status), 1)
        self.assertIn("Mercato unico già selezionato: Il Sarda Mercato", z_status[0])
        self.assertIn("Costo: prestigio 200", z_status[0])
        self.assertIn("Passo 2: Merci o Categorie Disponibili", z_status[0])

        z_mkts = [w.label for w in dlg.zones[1].items]
        self.assertEqual(z_mkts, ["Il Sarda Mercato (selezionato)"])

        z_goods = [w.label for w in dlg.zones[2].items]
        self.assertEqual(z_goods, ["Birra: carenza -30"])

        z_sum = [w.label for w in dlg.zones[3].items]
        self.assertIn("Utilizzare un Gancio Forte", z_sum)
        self.assertEqual(z_sum[-1], "Commissiona rotta commerciale")

        z_unavail = [w.label for w in dlg.zones[4].items]
        self.assertIn("Grano: eccedenza +88.5", z_unavail)
        self.assertIn("Tinture", z_unavail)
        self.assertFalse(any("Trade Good" in l for l in z_goods + z_unavail))

        z_act = [w.label for w in dlg.zones[5].items]
        self.assertEqual(z_act[0], "Apri scheda mercato: Il Sarda Mercato")
        self.assertEqual(z_act[-1], "Chiudi")

    def test_trade_market_interaction_toll_arrows_named_cleanly(self) -> None:
        base = "/middle/trade_market_interaction_window/CPdxGuiVBoxLayout"
        nodes = (
            _node(1, "header_text", f"{base}/header/header_text", "Richiedi pedaggio", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base}/toll_level_selection/dec", "", x=200.0, y=220.0, w=36.0),
            _node(3, "", f"{base}/toll_level_selection/lvl", "Dazio Medio", kind=WidgetKind.LABEL, interactive=False, x=260.0, y=220.0),
            _node(4, "", f"{base}/toll_level_selection/inc", "", x=380.0, y=220.0, w=36.0),
            _node(5, "send_offer_button", f"{base}/send_offer_button", "Invia proposta", x=300.0, y=400.0),
        )
        scrs, _, _ = classify_containers((RawContainer(0x902, "middle", "trade_market_interaction_window", nodes, is_native_modal=True),), include_labels=True, hud_mode=False)
        confirm_z = next(z for z in scrs[0].zones if z.key == "summary_and_confirm")
        self.assertEqual(confirm_z.title, "Passo 1: Opzioni e Conferma")
        lbls = [w.label for w in confirm_z.items]
        self.assertIn("Livello pedaggio precedente", lbls)
        self.assertIn("Livello pedaggio successivo", lbls)

    def test_monopoly_categories_translated_and_clean_from_datacontext(self) -> None:
        base = "/middle/trade_market_interaction_window/CPdxGuiVBoxLayout"
        nodes = (
            _node(1, "header_text", f"{base}/header/header_text", "Richiedi monopolio commerciale", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "trade_category_button", f"{base}/trade_category_area/vbox_trade_category_list_picker/cat1", "Trade Category Alcohol", x=100.0, y=180.0),
            _node(3, "trade_category_button", f"{base}/trade_category_area/vbox_trade_category_list_picker/cat2", "Trade Category Beasts Of Burden", x=260.0, y=180.0),
            _node(4, "trade_category_button", f"{base}/trade_category_area/vbox_trade_category_list_picker/cat3", "trade_category_luxury_consumption", x=420.0, y=180.0),
            _node(5, "trade_category_button", f"{base}/trade_category_area/vbox_trade_category_list_picker/cat4", "Trade Category Carpentry Supplies", x=580.0, y=180.0),
            _node(6, "send_offer_button", f"{base}/send_offer_button", "Richiedi monopolio commerciale", x=300.0, y=400.0),
        )
        scrs, _, _ = classify_containers((RawContainer(0x908, "middle", "trade_market_interaction_window", nodes, is_native_modal=True),), include_labels=True, hud_mode=False)
        goods_z_cat = next(z for z in scrs[0].zones if z.key == "goods_or_categories")
        self.assertEqual(goods_z_cat.title, "Passo 1: Merci o Categorie Disponibili")
        self.assertEqual(next(z for z in scrs[0].zones if z.key == "summary_and_confirm").title, "Passo 2: Opzioni e Conferma")
        cats = [w.label for w in goods_z_cat.items]
        self.assertEqual(cats, ["Alcolici", "Bestie da Soma", "Consumi di Lusso", "Forniture di Carpenteria"])

        # Raw underscore trade_good_* tokens (even with balance) must translate instead of being stripped
        raw_token_nodes = (
            _node(1, "header_text", f"{base}/header/header_text", "Richiesta Merce", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "trade_good_button", f"{base}/interaction_window_trade_good_list_picker/g1", "trade_good_beer", y=160.0),
            _node(3, "trade_good_button", f"{base}/interaction_window_trade_good_list_picker/g2", "trade_good_beer, saldo -30", y=200.0),
            _node(4, "trade_good_button", f"{base}/interaction_window_trade_good_list_picker/g3", "trade_good_books_paper", y=240.0),
            _node(5, "send_offer_button", f"{base}/send_offer_button", "Invia proposta", y=400.0),
        )
        scrs_raw, _, _ = classify_containers((RawContainer(0x909, "middle", "trade_market_interaction_window", raw_token_nodes, is_native_modal=True),), include_labels=True, hud_mode=False)
        self.assertEqual(
            [w.label for w in next(z for z in scrs_raw[0].zones if z.key == "goods_or_categories").items],
            ["Birra", "Birra: carenza -30", "Libri e Carta"],
        )

        # Bare decimal numbers (-30.5, +12.5) must not leak as unlabelled values or balanced goods
        dec_nodes = (
            _node(1, "header_text", f"{base}/header/header_text", "Richiesta", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base}/interaction_window_trade_good_list_picker/d1", "-30.5", y=160.0),
            _node(3, "send_offer_button", f"{base}/send_offer_button", "Invia", y=300.0),
        )
        scrs_dec, _, _ = classify_containers((RawContainer(0x90A, "middle", "trade_market_interaction_window", dec_nodes, is_native_modal=True),), include_labels=True, hud_mode=False)
        self.assertEqual(
            [w.label for w in next(z for z in scrs_dec[0].zones if z.key == "goods_or_categories").items],
            ["Merce 1: saldo -30.5"],
        )

        tm_dec = (
            _node(1, "", "/windows_layer/trade_market_window/main_content/market_balances_tutorial_uses_this/CPdxGuiFlowContainer/d1", "-30.5", y=200.0),
        )
        scrs_tdec, _, _ = classify_containers((RawContainer(0x90B, "windows_layer", "trade_market_window", tm_dec),), include_labels=True, hud_mode=False)
        def_lbls = [w.label for z in scrs_tdec[0].zones if z.key == "market_deficits" for w in z.items]
        self.assertEqual(def_lbls, ["Merce di base: -30.5 (Base)"])

    def test_trade_window_clients_cards_keep_actions_with_merchant_name_and_tabs_labeled(self) -> None:
        base = "/windows_layer/trade_window/CPdxGuiMarginWidget/CPdxGuiWidget/CPdxGuiVBoxLayout"
        grid = f"{base}/CPdxGuiVBoxLayout/character_list/characters_scroll_area/CPdxGuiVBoxLayout/characters_grid/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout"
        nodes = (
            _node(1, "", f"{base}/CPdxGuiHBoxLayout/CPdxGuiPushButton", "", kind=WidgetKind.TAB, shortcut="Control più 1", x=100.0, y=100.0),
            _node(2, "", f"{base}/CPdxGuiHBoxLayout/CPdxGuiPushButton", "", kind=WidgetKind.TAB, selected=True, shortcut="Control più 3", x=400.0, y=100.0),
            _node(3, "invite_merchants_decision", f"{base}/CPdxGuiVBoxLayout/invite_merchants_decision", "Attrarre mercanti", y=200.0),
            _node(10, "", f"{grid}/CGuiPortraitButton", "Maestro Naftali di Amittai Società, Mercante", kind=WidgetKind.PORTRAIT, x=100.0, y=400.0),
            _node(11, "suzerain_modify_tributary_contract_interaction", f"{grid}/suzerain_modify_tributary_contract_interaction", "", x=300.0, y=480.0),
            _node(12, "grant_merchant_charter_interaction", f"{grid}/grant_merchant_charter_interaction", "", enabled=False, x=380.0, y=480.0),
            _node(13, "commission_trade_route_interaction", f"{grid}/commission_trade_route_interaction", "", x=460.0, y=540.0),
            _node(20, "", f"{grid}/CGuiPortraitButton", "Maestro Damianu di Cagliari Società, Mercante", kind=WidgetKind.PORTRAIT, x=100.0, y=640.0),
            _node(21, "grant_merchant_charter_interaction", f"{grid}/grant_merchant_charter_interaction", "", enabled=False, x=380.0, y=720.0),
        )
        scrs, _, _ = classify_containers((RawContainer(0x903, "windows_layer", "trade_window", nodes),), include_labels=True, hud_mode=False)
        tw = next(s for s in scrs if s.screen_key == "trade_window")
        zmap = {z.key: [w.label for w in z.items] for z in tw.zones}
        self.assertEqual(zmap["tabs"], ["Rotte commerciali", "Mercanti clienti (selezionato)"])
        self.assertIn("Attrarre mercanti", zmap["competitors"])
        # Grant merchant charter buttons inside client cards must remain in routes_and_markets with their merchant's name
        rm = zmap["routes_and_markets"]
        self.assertIn("Modifica contratto sovrano: Maestro Naftali di Amittai Società", rm)
        self.assertIn("Concedi patente mercantile: Maestro Naftali di Amittai Società", rm)
        self.assertIn("Commissiona rotta commerciale: Maestro Naftali di Amittai Società", rm)
        self.assertIn("Concedi patente mercantile: Maestro Damianu di Cagliari Società", rm)
        self.assertNotIn("Concedi patente mercantile", zmap["competitors"])

    def test_trade_route_planner_all_goods_routing_typos_and_needs_arrows(self) -> None:
        base = "/windows_layer/trade_route_planner_window"
        nodes = (
            _node(1, "clear_markets", f"{base}/clear_markets", "", y=120.0),
            _node(2, "clear_goods", f"{base}/trade_route_planner_carried_goods/clear_goods", "", y=120.0),
            _node(3, "cancel_button", f"{base}/trade_route_confirm_hbox/discard", "Discorso", y=160.0),
            _node(4, "", f"{base}/CPdxGuiVBoxLayout/vbox/btn_beer", "Trade Good Beer", y=240.0),
            _node(5, "", f"{base}/hbox_planner_all_goods_category/btn_silk", "Silk, saldo +20", y=280.0),
            _node(6, "", f"{base}/window_trade_route_planner_needs/prev", "", x=500.0, y=100.0, w=36.0),
            _node(7, "", f"{base}/window_trade_route_planner_needs/next", "", x=640.0, y=100.0, w=36.0),
            _node(8, "", f"{base}/window_trade_route_planner_needs/cb", "Solo tuoi possedimenti", kind=WidgetKind.TOGGLE, y=150.0),
        )
        scrs, _, _ = classify_containers((RawContainer(0x904, "windows_layer", "trade_route_planner_window", nodes),), include_labels=True, hud_mode=False)
        needs = next(s for s in scrs if s.screen_key == "window_trade_route_planner_needs")
        needs_lbls = [w.label for w in needs.all_items]
        self.assertIn("Mercato precedente sulla rotta", needs_lbls)
        self.assertIn("Mercato successivo sulla rotta", needs_lbls)

        rp = next(s for s in scrs if s.screen_key == "trade_route_planner_window")
        zmap = {z.key: [w.label for w in z.items] for z in rp.zones}
        self.assertIn("Svuota mercati selezionati", zmap["main"])
        self.assertIn("Svuota merci caricate", zmap["main"])
        self.assertIn("Scarta rotta", zmap["window_actions"])
        self.assertTrue(any("NVDA più Shift più R" in l for l in zmap["main"]))
        self.assertEqual(zmap["goods"], ["Birra", "Seta, saldo +20"])

        # Gold profit value regex in pdxgui_reader and classifier formatting for carried/recommended goods
        self.assertIsNotNone(_RE_TRADE_VALUE_ONLY.match("oro +2.5"))
        self.assertIsNotNone(_RE_TRADE_VALUE_ONLY.match("oro -0.45"))
        self.assertIsNotNone(_RE_TRADE_VALUE_ONLY.match("-30.5"))
        rp_gold = (
            _node(1, "", f"{base}/trade_route_planner_carried_goods/g1", "Silk, profitto oro +2.5", y=200.0),
        )
        scrs_rpg, _, _ = classify_containers((RawContainer(0x90C, "windows_layer", "trade_route_planner_window", rp_gold),), include_labels=True, hud_mode=False)
        goods_g = [w.label for z in scrs_rpg[0].zones if z.key == "goods" for w in z.items]
        self.assertEqual(goods_g, ["Seta, profitto oro +2.5"])

    def test_barter_no_stepper_corruption_and_window_trade_good_dynamic_title(self) -> None:
        barter_nodes = (
            _node(1, "", "/windows_layer/barter_window/CPdxGuiWidget/CPdxGuiHBoxLayout/bg1", "", kind=WidgetKind.BUTTON_GROUP, x=100.0, y=40.0),
            _node(2, "", "/windows_layer/barter_window/CPdxGuiWidget/CPdxGuiHBoxLayout/bg2", "", kind=WidgetKind.BUTTON_GROUP, x=150.0, y=40.0),
            _node(3, "", "/windows_layer/barter_window/CPdxGuiWidget/p1", "Progresso attaccante: 65%", kind=WidgetKind.LABEL, interactive=False, y=100.0),
            _node(4, "", "/windows_layer/barter_window/CPdxGuiWidget/p2", "Progresso difensore: 65%", kind=WidgetKind.LABEL, interactive=False, y=100.0),
        )
        enr_b = enrich_and_aggregate_nodes(barter_nodes)
        scrs_b, _, _ = classify_containers((RawContainer(0x905, "windows_layer", "barter_window", enr_b),), include_labels=True, hud_mode=False)
        b_lbls = [w.label for w in scrs_b[0].all_items]
        self.assertIn("Apri finestra Armata", b_lbls)
        self.assertIn("Apri finestra Insediamento", b_lbls)
        self.assertFalse(any("valore precedente" in l.lower() or "valore successivo" in l.lower() for l in b_lbls))
        self.assertEqual(scrs_b[0].summary_text.count("65%"), 1)

        tg_nodes = (
            _node(10, "trade_submode_button", "/hud_layer/window_trade_good/trade_submode_button", "", selected=True, y=60.0),
            _node(11, "", "/hud_layer/window_trade_good/vbox_same_category_goods/b1", "Wine, saldo +10", selected=True, y=120.0),
        )
        scrs_tg, _, _ = classify_containers((RawContainer(0x906, "hud_layer", "window_trade_good", tg_nodes),), include_labels=True, hud_mode=False)
        self.assertEqual(scrs_tg[0].title, "Bene Commerciale: Vino")

    def test_market_natural_sort_tolls_arrows_fallbacks_and_help_catalog(self) -> None:
        self.assertEqual(len(TRADE_GOOD_NAMES_IT), 44)
        self.assertIn("button_remove_trade_route", WIDGET_NAME_FALLBACKS)
        self.assertIn("commission_trade_route_interaction", WIDGET_NAME_FALLBACKS)
        for prefix in (
            "Merce varie 1",
            "Merce rotta 2",
            "Controllo commercio 1",
            "Controllo rotta 1",
            "Controllo mercato 1",
            "Bene correlato 1",
            "Controllo baratto 1",
            "Elemento dazi: riga 1",
        ):
            self.assertTrue(needs_tooltip_enrichment(prefix), f"Smart hover missing for {prefix!r}")

        tm_nodes = (
            _node(1, "", "/windows_layer/trade_market_window/tolls_subwindow/dec", "", x=200.0, y=120.0, w=36.0),
            _node(2, "", "/windows_layer/trade_market_window/tolls_subwindow/inc", "", x=320.0, y=120.0, w=36.0),
            _node(3, "", "/windows_layer/trade_market_window/tolls_subwindow/val_noise", "valore:", kind=WidgetKind.LABEL, interactive=False, y=120.0),
            _node(10, "", "/windows_layer/trade_market_window/main_content/market_balances_tutorial_uses_this/CPdxGuiFlowContainer/g10", "Merce di base 10", y=300.0),
            _node(11, "", "/windows_layer/trade_market_window/main_content/market_balances_tutorial_uses_this/CPdxGuiFlowContainer/g2", "Merce di base 2", y=340.0),
        )
        scrs_tm, _, _ = classify_containers((RawContainer(0x907, "windows_layer", "trade_market_window", tm_nodes),), include_labels=True, hud_mode=False)
        tolls = next(s for s in scrs_tm if s.screen_key == "trade_market_tolls_subwindow")
        tolls_lbls = [w.label for w in tolls.all_items]
        self.assertIn("Livello pedaggio precedente", tolls_lbls)
        self.assertIn("Livello pedaggio successivo", tolls_lbls)
        self.assertNotIn("valore:", tolls.summary_text)

        main_tm = next(s for s in scrs_tm if s.screen_key == "trade_market_window")
        bal_lbls = [w.label for z in main_tm.zones if z.key == "market_balanced" for w in z.items]
        self.assertEqual(bal_lbls, ["Merce di base 2 (Base)", "Merce di base 10 (Base)"])

        for fam in ("trade_route_planner_window", "trade_market_interaction_window", "barter_window", "window_trade_good", "trader_planner_character_list_window"):
            sc = classify_containers((RawContainer(0x99, "windows_layer", fam, (_node(99, "b", f"/{fam}/b", "Ok"),)),), include_labels=True, hud_mode=False)[0][0]
            _, entries = build_context_help_entries(sc)
            self.assertGreaterEqual(len(entries), 3, f"Missing help entries for {fam}")

    def test_gdo_key_cache_reused_and_cleared_on_close(self) -> None:
        raw_key = b"trade_good_wine"
        # Offset reale letto da schema v4
        prov_tmp = PdxGuiMemoryProvider()
        key_off = prov_tmp._dc_gdo_key_off
        mag_off = prov_tmp._dc_gdo_mag_off
        mag_val = prov_tmp._dc_gdo_mag_val
        vt_rva = prov_tmp._dc_trade_good_vt_rva
        prov_tmp.close()

        span = max(key_off + 32, mag_off + 4)
        obj = bytearray(span)
        obj_addr = 0x20000000
        vt_base = 0x140000000
        struct.pack_into("<Q", obj, 0, vt_base + vt_rva)
        struct.pack_into("<I", obj, mag_off, mag_val)
        obj[key_off : key_off + len(raw_key)] = raw_key
        struct.pack_into("<QQ", obj, key_off + 16, len(raw_key), 15)

        calls: list[tuple[int, int]] = []

        class _FakeBackend:
            pid = 4304

            def read_bytes(self, addr: int, size: int) -> bytes:
                calls.append((addr, size))
                if addr == obj_addr:
                    return bytes(obj[:size])
                return b""

            def close(self) -> None:
                pass

        prov = PdxGuiMemoryProvider(backend=_FakeBackend())
        prov._validated_base = vt_base
        prov._read_snapshot_locked_inner = (  # type: ignore[method-assign]
            lambda **kw: UISnapshot(
                status=ProviderStatus.READY,
                pid=4304,
                version_banner=prov._read_gdo_key(obj_addr, vt_rva),
            )
        )
        s1 = prov._read_snapshot_locked()
        s2 = prov._read_snapshot_locked()
        self.assertEqual(s1.version_banner, "trade_good_wine")
        self.assertEqual(s2.version_banner, "trade_good_wine")
        self.assertEqual(len(calls), 1)
        prov.close()
        self.assertEqual(prov._read_gdo_key(obj_addr, vt_rva), "trade_good_wine")
        self.assertEqual(len(calls), 2)

    def test_subtree_has_tooltip_cache_scoped_to_snapshot(self) -> None:
        prov = PdxGuiMemoryProvider()
        tt_calls: list[int] = []

        def _fake_read_widget(ptr: int):
            tt_calls.append(ptr)
            if ptr == 0x30001:
                buf = bytearray(max(prov._off_flags + 4, prov._off_children_cnt + 4))
                return (bytes(buf), "CPdxGuiPushButton")
            return (None, "")

        prov._read_widget = _fake_read_widget  # type: ignore[method-assign]
        prov._get_children = lambda wb: ()  # type: ignore[method-assign]
        prov._snap_cache_active = True
        self.assertFalse(prov._subtree_has_tooltip(0x30001))
        self.assertFalse(prov._subtree_has_tooltip(0x30001))
        self.assertEqual(len(tt_calls), 1)
        prov._clear_snap_caches()
        prov._snap_cache_active = True
        self.assertFalse(prov._subtree_has_tooltip(0x30001))
        self.assertEqual(len(tt_calls), 2)
        prov.close()

    @staticmethod
    def _make_trade_interaction_snapshot(
        selected_good: str = "wood",
        cost_text: str = "100",
        wood_label: str = "Trade Good Wood, saldo -10",
        iron_label: str = "Trade Good Iron, saldo -5",
        confirm_enabled: bool = True,
    ) -> UISnapshot:
        base = "/middle/trade_market_interaction_window/CPdxGuiVBoxLayout"
        nodes = (
            _node(1, "header_text", f"{base}/header/header_text", "Commissiona rotta commerciale", kind=WidgetKind.LABEL, interactive=False, x=200.0, y=40.0),
            _node(2, "", f"{base}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/cost_lbl", "Costo:", kind=WidgetKind.LABEL, interactive=False, x=400.0, y=90.0),
            _node(3, "", f"{base}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/cost_val", cost_text, kind=WidgetKind.LABEL, interactive=False, x=490.0, y=90.0),
            _node(4, "send_offer_button", f"{base}/CPdxGuiVBoxLayout/send_offer_button", "Commissiona rotta commerciale", kind=WidgetKind.BUTTON, enabled=confirm_enabled, x=300.0, y=140.0),
            _node(5, "trade_good_wood", f"{base}/interaction_window_trade_good_list_picker/CPdxGuiScrollArea/CPdxGuiVBoxLayout/trade_good_grid_small/trade_good_wood", wood_label, kind=WidgetKind.BUTTON, selected=(selected_good == "wood"), x=200.0, y=300.0),
            _node(6, "trade_good_iron", f"{base}/interaction_window_trade_good_list_picker/CPdxGuiScrollArea/CPdxGuiVBoxLayout/trade_good_grid_small/trade_good_iron", iron_label, kind=WidgetKind.BUTTON, selected=(selected_good == "iron"), x=200.0, y=350.0),
            _node(7, "button_close", f"{base}/header/button_close", "", kind=WidgetKind.BUTTON, x=950.0, y=40.0, w=50.0),
        )
        scrs, _, _ = classify_containers((RawContainer(0x910, "middle", "trade_market_interaction_window", nodes, is_native_modal=True),), include_labels=True, hud_mode=False)
        return UISnapshot(status=ProviderStatus.READY, pid=100, hwnd=1, viewport_w=1280, viewport_h=720, scale=1.0, screens=scrs)

    def test_controller_trade_interaction_already_selected_and_c06_confirm_hint(self) -> None:
        class _Sink:
            def __init__(self) -> None:
                self.speeches: list[tuple[str, bool]] = []
                self.tones: list[tuple[float, int, int]] = []

            def speak(self, text: str, interrupt: bool = True) -> None:
                self.speeches.append((text, interrupt))

            def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
                self.tones.append((hz, duration_ms, volume))

        class _Prov:
            def __init__(self, snapshot: UISnapshot) -> None:
                self.snapshot = snapshot

            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                return self.snapshot

            def read_tooltip_only(self) -> str:
                return ""

            def dump_diagnostic_snapshot(self, out_dir: str) -> str:
                return out_dir

            def last_status(self) -> ProviderStatus:
                return self.snapshot.status

            def last_hwnd(self) -> int:
                return self.snapshot.hwnd

            def last_viewport(self) -> tuple[int, int]:
                return (self.snapshot.viewport_w, self.snapshot.viewport_h)

            def close(self) -> None:
                pass

        class _Exe:
            def __init__(self) -> None:
                self.clicks: list[tuple[int, bool]] = []
                self.park_calls: list[bool] = []

            def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
                self.clicks.append((widget.widget_id, right_click))
                return True

            def click_screen_center(self, right_click: bool = False) -> bool:
                return True

            def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
                return True

            def hover_for_tooltip(self, widget: WidgetNode, tooltip_reader_fn=None, on_result_cb=None, fast_mode: bool = False) -> bool:
                return True

            def open_find_title(self, query: str) -> bool:
                return True

            def park_cursor(self, force: bool = False) -> bool:
                self.park_calls.append(bool(force))
                return True

        snap1 = self._make_trade_interaction_snapshot(selected_good="wood", cost_text="100")
        prov = _Prov(snap1)
        exe = _Exe()
        sink = _Sink()
        now = [1000]
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: now[0])
        ctrl.poll_once()
        # Spostiamoci sulla zona goods_or_categories e selezioniamo Legno (già selected=True)
        for _ in range(len(snap1.screens[0].zones)):
            cur_z, cur_it, _, _ = ctrl._current_zone_and_item(ctrl._select_active_screen(snap1))
            if cur_z is not None and cur_z.key == "goods_or_categories":
                break
            ctrl.dispatch_action("next_zone")
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(exe.clicks, [])
        self.assertIsNone(ctrl._pending)
        spoken_already = " ".join(s for s, _ in sink.speeches)
        self.assertIn("Già selezionato: Legno: carenza -10", spoken_already)
        self.assertIn("Costo: 100", spoken_already)
        self.assertIn("Passo 2: Opzioni e Conferma", spoken_already)

        # Ora spostiamoci su Ferro (non selezionato) -> click -> C-06 aggiorna UI -> hint di conferma in coda + auto-park
        ctrl.dispatch_action("next_item")
        sink.speeches.clear()
        exe.park_calls.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(len(exe.clicks), 1)
        self.assertIsNotNone(ctrl._pending)
        prov.snapshot = self._make_trade_interaction_snapshot(selected_good="iron", cost_text="125")
        now[0] = 1200
        ctrl.poll_once()
        self.assertEqual(exe.park_calls, [True])
        spoken_confirm = " ".join(s for s, _ in sink.speeches)
        self.assertIn("Costo: 125", spoken_confirm)
        self.assertIn("Commissiona rotta commerciale disponibile in Passo 2: Opzioni e Conferma", spoken_confirm)

        # Verifica timeout C-06 su BUTTON genericamente selezionato fuori trade_market_interaction_window
        btn_other = WidgetNode(
            widget_id=501,
            name="mode_btn",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Modalità vista",
            enabled=True,
            selected=True,
            interactive=True,
            client_point=ScreenPoint(120.0, 120.0),
            path="/trade_market_window/mode_btn",
            zone_key="main",
        )
        scr_other = ScreenDialog(
            dialog_id=0x501,
            screen_key="trade_market_window",
            title="Mercato",
            is_modal=False,
            zones=(ScreenZone(key="main", title="Principale", items=(btn_other,)),),
            summary_text="Mercato",
        )
        snap_other = UISnapshot(status=ProviderStatus.READY, pid=100, hwnd=1, viewport_w=1280, viewport_h=720, scale=1.0, screens=(scr_other,))
        prov.snapshot = snap_other
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        now[0] += 2000
        ctrl.poll_once()
        self.assertIn("Già selezionato: Modalità vista", " ".join(s for s, _ in sink.speeches))

    def test_cognitive_overhaul_zero_enabled_goods_dynamic_titles_and_single_cards(self) -> None:
        # 1. trade_market_interaction_window con 0 merci abilitate (solo unavailable_goods)
        base_int = "/middle/trade_market_interaction_window/CPdxGuiVBoxLayout"
        nodes_zero = (
            _node(1, "header_text", f"{base_int}/header/header_text", "Commissiona rotta commerciale", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base_int}/trade_market_list/m1", "Mercato di Genova", selected=True, x=200.0, y=140.0, w=500.0),
            _node(3, "trade_good_iron", f"{base_int}/interaction_window_trade_good_list_picker/g1", "Trade Good Iron", enabled=False, x=200.0, y=280.0),
            _node(4, "send_offer_button", f"{base_int}/send_offer_button", "Commissiona rotta commerciale", enabled=False, x=300.0, y=500.0),
        )
        dlg_zero = classify_containers((RawContainer(0x920, "middle", "trade_market_interaction_window", nodes_zero, is_native_modal=True),), include_labels=True, hud_mode=False)[0][0]
        self.assertEqual([z.key for z in dlg_zero.zones], ["status_and_next_step", "markets", "summary_and_confirm", "unavailable_goods"])
        self.assertEqual(dlg_zero.zones[1].title, "Passo 1: Scelta Mercato Commerciale")
        self.assertEqual(dlg_zero.zones[2].title, "Passo 2: Opzioni e Conferma")
        self.assertIn("Nessuna merce disponibile", dlg_zero.zones[0].items[0].label)

        # 2. _trade_interaction_confirm_hint prioritizza send_offer_button rispetto alle frecce dazi
        tolls_nodes = (
            _node(1, "header_text", f"{base_int}/header/header_text", "Richiedi pedaggio", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base_int}/toll_level_selection/dec", "", x=200.0, y=120.0, w=36.0),
            _node(3, "", f"{base_int}/toll_level_selection/inc", "", x=320.0, y=120.0, w=36.0),
            _node(4, "send_offer_button", f"{base_int}/send_offer_button", "Invia proposta", enabled=True, x=300.0, y=400.0),
        )
        dlg_tolls = classify_containers((RawContainer(0x921, "middle", "trade_market_interaction_window", tolls_nodes, is_native_modal=True),), include_labels=True, hud_mode=False)[0][0]
        hint_tolls = AccessibilityController._trade_interaction_confirm_hint(dlg_tolls)
        self.assertIn("Invia proposta disponibile in Passo 1: Opzioni e Conferma", hint_tolls)
        self.assertNotIn("Livello pedaggio", hint_tolls)

        # 3. trade_window titolo dinamico per routes_and_markets e nessuna zona intermedia main di solo testo
        base_tw = "/windows_layer/trade_window/CPdxGuiVBoxLayout"
        tw_routes_nodes = (
            _node(1, "", f"{base_tw}/tabs/t1", "", kind=WidgetKind.TAB, selected=True, shortcut="Control più 1", x=100.0, y=80.0),
            _node(2, "", f"{base_tw}/hdr_tw", "Commercio", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(3, "", f"{base_tw}/hdr_zero", "+0.0", kind=WidgetKind.LABEL, interactive=False, y=60.0),
            _node(4, "", f"{base_tw}/routes_area/r1", "Rotta Sardegna", y=220.0),
        )
        dlg_tw = classify_containers((RawContainer(0x922, "windows_layer", "trade_window", tw_routes_nodes),), include_labels=True, hud_mode=False)[0][0]
        self.assertFalse(any(z.key == "main" for z in dlg_tw.zones))
        z_tw_routes = next(z for z in dlg_tw.zones if z.key == "routes_and_markets")
        self.assertEqual(z_tw_routes.title, "Rotte Commerciali Attive")
        self.assertEqual(sum(1 for it in z_tw_routes.items if it.name == "trade_summary_card"), 1)
        card_tw_lbl = z_tw_routes.items[0].label
        self.assertIn("Scheda attiva: Rotte commerciali", card_tw_lbl)
        self.assertNotIn("+0.0", card_tw_lbl)

        # 4. Sottofinestra mercato e route planner: singola card unificata (mai 2 card consecutive)
        sub_nodes = (
            _node(1, "", "/windows_layer/trade_market_window/CPdxGuiWindow/profit_routes/hdr", "Entrate: 10", kind=WidgetKind.LABEL, interactive=False, y=60.0),
            _node(2, "", "/windows_layer/trade_market_window/CPdxGuiWindow/profit_routes/r1", "Rotta Roma", y=140.0),
        )
        scrs_sub, _, _ = classify_containers((RawContainer(0x923, "windows_layer", "trade_market_window", sub_nodes),), include_labels=True, hud_mode=False)
        sub_profit = next(s for s in scrs_sub if s.screen_key == "trade_market_profit_routes_subwindow")
        sub_main = next(z for z in sub_profit.zones if z.key == "main")
        self.assertEqual(sum(1 for it in sub_main.items if it.kind == WidgetKind.LABEL), 1)
        self.assertIn("Rotte profittevoli del mercato", sub_main.items[0].label)

        rp_nodes = (
            _node(1, "confirm_btn", "/windows_layer/trade_route_planner_window/confirm_route", "Conferma rotta", enabled=True, y=140.0),
            _node(2, "", "/windows_layer/trade_route_planner_window/hbox_planner_all_goods_category/b1", "Trade Good Grain", y=240.0),
        )
        rp_dlg = classify_containers((RawContainer(0x924, "windows_layer", "trade_route_planner_window", rp_nodes),), include_labels=True, hud_mode=False)[0][0]
        self.assertEqual(rp_dlg.zones[0].title, "Passo 1: Stato Rotta, Mercati e Conferma")
        self.assertEqual(rp_dlg.zones[1].title, "Passo 2: Merci da Caricare")
        self.assertEqual(sum(1 for it in rp_dlg.zones[0].items if it.name == "route_planner_summary_card"), 1)
        self.assertIn("1 merci in lista", rp_dlg.zones[0].items[0].label)

        # 5. Costo decimale separato correttamente da testo successivo sia nel classificatore sia in controller.py
        nodes_dec_cost = (
            _node(1, "header_text", f"{base_int}/header/header_text", "Richiedi monopolio", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base_int}/c1", "Costo:", kind=WidgetKind.LABEL, interactive=False, x=200.0, y=100.0),
            _node(3, "", f"{base_int}/c2", "oro 2.5", kind=WidgetKind.LABEL, interactive=False, x=280.0, y=100.0),
            _node(4, "", f"{base_int}/eff", "Effetto: ottieni monopolio sul mercato", kind=WidgetKind.LABEL, interactive=False, x=200.0, y=150.0),
            _node(5, "send_offer_button", f"{base_int}/send_offer_button", "Invia proposta", enabled=True, y=400.0),
        )
        dlg_dec_cost = classify_containers((RawContainer(0x925, "middle", "trade_market_interaction_window", nodes_dec_cost, is_native_modal=True),), include_labels=True, hud_mode=False)[0][0]
        status_lbl = dlg_dec_cost.zones[0].items[0].label
        self.assertIn("Costo: oro 2.5.", status_lbl)
        self.assertNotIn("Effetto: ottieni monopolio", status_lbl)
        hint_dec = AccessibilityController._trade_interaction_confirm_hint(dlg_dec_cost)
        self.assertTrue(hint_dec.startswith("Costo: oro 2.5. Invia proposta disponibile"))

        # 6. Pre-click already_selected su mercato con 0 merci abilitate guida a cambiare mercato / non disponibili
        class _Sink2:
            def __init__(self) -> None:
                self.speeches: list[tuple[str, bool]] = []

            def speak(self, text: str, interrupt: bool = True) -> None:
                self.speeches.append((text, interrupt))

            def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
                pass

        class _Prov2:
            def __init__(self, snapshot: UISnapshot) -> None:
                self.snapshot = snapshot

            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                return self.snapshot

            def read_tooltip_only(self) -> str:
                return ""

            def dump_diagnostic_snapshot(self, out_dir: str) -> str:
                return out_dir

            def last_status(self) -> ProviderStatus:
                return self.snapshot.status

            def last_hwnd(self) -> int:
                return self.snapshot.hwnd

            def last_viewport(self) -> tuple[int, int]:
                return (self.snapshot.viewport_w, self.snapshot.viewport_h)

            def close(self) -> None:
                pass

        class _Exe2:
            def __init__(self) -> None:
                self.clicks: list[tuple[int, bool]] = []
                self.park_calls: list[bool] = []

            def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
                self.clicks.append((widget.widget_id, right_click))
                return True

            def click_screen_center(self, right_click: bool = False) -> bool:
                return True

            def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
                return True

            def hover_for_tooltip(self, widget: WidgetNode, tooltip_reader_fn=None, on_result_cb=None, fast_mode: bool = False) -> bool:
                return True

            def open_find_title(self, query: str) -> bool:
                return True

            def park_cursor(self, force: bool = False) -> bool:
                self.park_calls.append(bool(force))
                return True

        snap_zero = UISnapshot(status=ProviderStatus.READY, pid=101, hwnd=1, viewport_w=1280, viewport_h=720, scale=1.0, screens=(dlg_zero,))
        sink2 = _Sink2()
        exe2 = _Exe2()
        prov2 = _Prov2(snap_zero)
        now2 = [1000]
        ctrl2 = AccessibilityController(prov2, exe2, SpeechPipeline(sink2), clock_ms=lambda: now2[0])
        ctrl2.poll_once()
        ctrl2.dispatch_action("next_zone")  # va su markets (Mercato di Genova selezionato)
        sink2.speeches.clear()
        self.assertTrue(ctrl2.dispatch_action("activate"))
        self.assertEqual(exe2.clicks, [])
        spoken_mkt = " ".join(s for s, _ in sink2.speeches)
        self.assertIn("Già selezionato: Mercato di Genova", spoken_mkt)
        self.assertIn("Nessuna merce disponibile qui", spoken_mkt)
        self.assertNotIn("per inviare", spoken_mkt)

        # 7. Pulsante di conferma disabilitato in Passo 3 + pulizia artefatti mod ::3, • e ,Canapa
        nodes_dis = (
            _node(1, "header_text", f"{base_int}/header/header_text", "Commissiona rotta commerciale", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base_int}/eff", "Maestro::3, • porterà ,Canapa a Cagliari:3, • Richiede prestigio", kind=WidgetKind.LABEL, interactive=False, y=90.0),
            _node(3, "", f"{base_int}/c1", "Costo:", kind=WidgetKind.LABEL, interactive=False, x=200.0, y=120.0),
            _node(4, "", f"{base_int}/c2", "prestigio 200", kind=WidgetKind.LABEL, interactive=False, x=280.0, y=120.0),
            _node(5, "trade_good_hemp", f"{base_int}/interaction_window_trade_good_list_picker/g1", "Trade Good Hemp, saldo -10", selected=True, enabled=True, y=220.0),
            _node(6, "send_offer_button", f"{base_int}/send_offer_button", "Commissiona rotta commerciale", enabled=False, y=400.0),
        )
        dlg_dis = classify_containers((RawContainer(0x926, "middle", "trade_market_interaction_window", nodes_dis, is_native_modal=True),), include_labels=True, hud_mode=False)[0][0]
        self.assertNotIn("::3", dlg_dis.summary_text)
        self.assertNotIn("•", dlg_dis.summary_text)
        self.assertNotIn(",Canapa", dlg_dis.summary_text)
        self.assertIn("Canapa", dlg_dis.summary_text)
        self.assertIn("non ancora disponibile", dlg_dis.zones[0].items[0].label)
        dis_hint = AccessibilityController._trade_interaction_confirm_hint(dlg_dis)
        self.assertIn("non ancora disponibile in Passo 2: Opzioni e Conferma", dis_hint)
        self.assertIn("NVDA più D", dis_hint)

        # 8. Orari/rapporti 12:30 intatti e frecce dazi abilitate non oscurano send_offer_button disabilitato
        self.assertEqual(_normalize_trade_text("Scadenza 12:30, rapporto 1:2"), "Scadenza 12:30, rapporto 1:2")
        tolls_dis = (
            _node(1, "header_text", f"{base_int}/header/header_text", "Richiedi pedaggio", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _node(2, "", f"{base_int}/toll_level_selection/dec", "", x=200.0, y=120.0, w=36.0),
            _node(3, "", f"{base_int}/toll_level_selection/inc", "", x=320.0, y=120.0, w=36.0),
            _node(4, "send_offer_button", f"{base_int}/send_offer_button", "Invia proposta", enabled=False, x=300.0, y=400.0),
        )
        dlg_tolls_dis = classify_containers((RawContainer(0x927, "middle", "trade_market_interaction_window", tolls_dis, is_native_modal=True),), include_labels=True, hud_mode=False)[0][0]
        dis_tolls_hint = AccessibilityController._trade_interaction_confirm_hint(dlg_tolls_dis)
        self.assertIn("Invia proposta non ancora disponibile", dis_tolls_hint)
        self.assertNotIn("Livello pedaggio", dis_tolls_hint)

        # 9. C-06 con cambio titolo dinamico su stesso screen_key (window_trade_good) parcheggia il mouse esattamente una volta
        btn_g1 = WidgetNode(
            widget_id=601,
            name="beer_btn",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Birra",
            enabled=True,
            selected=False,
            interactive=True,
            client_point=ScreenPoint(140.0, 220.0),
            path="/window_trade_good/beer_btn",
            zone_key="main",
        )
        scr_tg1 = ScreenDialog(
            dialog_id=0x600,
            screen_key="window_trade_good",
            title="Bene Commerciale: Vino",
            is_modal=False,
            zones=(ScreenZone(key="main", title="Dettagli", items=(btn_g1,)),),
            summary_text="Vino",
        )
        scr_tg2 = ScreenDialog(
            dialog_id=0x600,
            screen_key="window_trade_good",
            title="Bene Commerciale: Birra",
            is_modal=False,
            zones=(ScreenZone(key="main", title="Dettagli", items=(btn_g1,)),),
            summary_text="Birra",
        )
        prov2.snapshot = UISnapshot(status=ProviderStatus.READY, pid=101, hwnd=1, viewport_w=1280, viewport_h=720, scale=1.0, screens=(scr_tg1,))
        ctrl2.poll_once()
        exe2.park_calls.clear()
        self.assertTrue(ctrl2.dispatch_action("activate"))
        prov2.snapshot = UISnapshot(status=ProviderStatus.READY, pid=101, hwnd=1, viewport_w=1280, viewport_h=720, scale=1.0, screens=(scr_tg2,))
        now2[0] += 200
        ctrl2.poll_once()
        self.assertEqual(exe2.park_calls, [True])


if __name__ == "__main__":
    unittest.main()
