# -*- coding: UTF-8 -*-
"""Comprehensive Lotto 2 regression tests: HUD Economics/Time, Pilastro 1 RAM engine, Market, and Trade windows."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_ROOT = Path(__file__).resolve().parent
for p in (ADDON_ROOT, TESTS_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from appModules.ck3_core.gameplay_classifier import (  # noqa: E402
    build_structured_hud_summary,
    classify_hud_panel,
)
from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.activities_and_dlc_classifier import classify_activities_or_dlc_window  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.strategy_and_dlc_classifier import classify_strategy_or_dlc_window  # noqa: E402
from appModules.ck3_core.trade_windows_classifier import TRADE_GOOD_NAMES_IT  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402

REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")


def _load_fixture_containers(path: Path) -> list[RawContainer]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: list[RawContainer] = []
    for c in data["raw_containers"]:
        nodes = tuple(
            RawNode(
                widget_id=idx + 1,
                name=n.get("name") or "",
                class_name=n.get("class_name") or "",
                kind=WidgetKind(n.get("kind")),
                label=n.get("label") or "",
                enabled=bool(n.get("enabled", True)),
                selected=bool(n.get("selected", False)),
                interactive=bool(n.get("interactive", False)),
                client_point=ScreenPoint(*n["point"]) if n.get("point") else None,
                width=float((n.get("size") or [0.0, 0.0])[0]),
                height=float((n.get("size") or [0.0, 0.0])[1]),
                path=n.get("path") or "",
                scrollable=bool(n.get("scrollable", False)),
                sort_y=float((n.get("point") or [0, 0])[1]),
                sort_x=float((n.get("point") or [0, 0])[0]),
                edit_text=n.get("edit_text") or "",
            )
            for idx, n in enumerate(c["nodes"])
        )
        out.append(RawContainer(int(str(c["container_id"]), 16), c["layer_name"], c["root_name"], nodes))
    return out


class TestLotto2EconomyHudAndTradeMarkets(unittest.TestCase):
    def test_pilastro1_hover_resources_alwaystransparent_and_numeric_datacontext(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        dcs = schema["datacontext_schema"]
        dc_off = dcs["offsets"]
        gdo_vt = dcs["gdo_vtables_rva"]
        ent_off = dcs["entity_offsets"]

        _s150, be, _vts, _gui_mgr, main_root, mk_w, _mgfx, _mk_tt, _mk_dh, link, _ev = _build_v150_ram_rig(
            strict_tooltip=False
        )
        base = be.exe_base
        type_names = (
            "Character",
            "TradeGoodType",
            "TradeGoodCategory",
            "BuildingType",
            "DistrictType",
            "Building",
            "District",
            "GUIProductionItem",
            "TradeMarketShare",
            "TradeMarketGood",
            "TradeMarketRealmNeed",
            "TradeMarketUnmetNeed",
            "GUIBuildingItem",
            "GUIDistrictItem",
            "GUIPotentialBuildingItem",
            "GUIPotentialDistrictItem",
            "GUITrackItem",
        )

        def pack_s(buf: bytearray, off_s: int, txt: str) -> None:
            raw = txt.encode("utf-8")
            if len(raw) <= 15:
                buf[off_s : off_s + 32] = b"\x00" * 32
                buf[off_s : off_s + len(raw)] = raw
                struct.pack_into("<QQ", buf, off_s + 16, len(raw), 15)
            else:
                ha = be.alloc(len(raw) + 1)
                be._mem[ha][: len(raw)] = raw
                struct.pack_into("<QQQQ", buf, off_s, ha, 0, len(raw), max(31, len(raw)))

        stride = int(dc_off["type_name_stride"], 16)
        arr_a = be.alloc(len(type_names) * stride)
        for i, tn in enumerate(type_names):
            pack_s(be._mem[arr_a], i * stride, tn)
        be.write_at(base + int(dcs["globals_rva"]["g_DataContextTypeNames_arr"], 16), struct.pack("<Q", arr_a))
        be.write_at(base + int(dcs["globals_rva"]["g_DataContextTypeNames_cnt"], 16), struct.pack("<I", len(type_names)))

        tg_grain = be.alloc(0x60)
        gb = be._mem[tg_grain]
        struct.pack_into("<Q", gb, 0, base + int(gdo_vt["STradeGoodType"], 16))
        pack_s(gb, int(ent_off["gdo_key_stdstr"], 16), "grain")
        struct.pack_into("<I", gb, int(ent_off["gdo_magic"], 16), int(ent_off["gdo_magic_val"], 16))

        tidx = {tn: i for i, tn in enumerate(type_names)}

        def mk_dc_dh(tname: str, raw_ptr: int) -> int:
            dha = be.alloc(0xD0)
            ca = be.alloc(int(dc_off["ctx_stride"], 16))
            be.write_u64(ca, int(dc_off["ctx_raw_ptr"], 16), raw_ptr)
            be.write_u64(ca, int(dc_off["ctx_type_id"], 16), tidx[tname])
            be.write_u64(dha, int(dc_off["dh_ctx_arr"], 16), ca)
            be.write_u32(dha, int(dc_off["dh_ctx_cnt"], 16), 1)
            return dha

        tmg_ptr = be.alloc(0x20)
        be.write_u64(tmg_ptr, int(ent_off["trade_market_good_type_ptr"], 16), tg_grain)

        # 1) Topbar hover-only resource anchors + child textbox
        hud_layer = mk_w("CPdxGuiWidget", "hud_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        topbar = mk_w("CPdxGuiWidget", "ingame_topbar", x=0, y=0, w=1920, h=100, flags_d0=0x20)
        res_bar = mk_w("CPdxGuiWidget", "tutorial_highlight_resources_bar", x=400, y=0, w=700, h=90, flags_d0=0x20)
        hover_names = ("gold", "provisions", "barter_goods", "prestige", "influence", "herd")
        hover_widgets = []
        for idx, rname in enumerate(hover_names):
            rw = mk_w("CPdxGuiWidget", rname, x=idx * 90, y=0, w=80, h=80, flags_d0=0x20)
            link(rw, [mk_w("CPdxGuiTextbox", "", x=0, y=50, w=80, h=24, text=f"{100 + idx}")])
            hover_widgets.append(rw)
        link(res_bar, hover_widgets)
        link(topbar, [res_bar])
        link(hud_layer, [topbar])

        # 2) market_balances_tutorial_uses_this: selected alwaystransparent toggle + numeric DataContext good button
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        market = mk_w("CPdxGuiWindow", "trade_market_window", x=20, y=20, w=1000, h=700)
        bal = mk_w("CPdxGuiWidget", "market_balances_tutorial_uses_this", x=10, y=100, w=900, h=400, flags_d0=0x20)
        mode_w = mk_w("CPdxGuiWidget", "", x=0, y=0, w=900, h=40, flags_d0=0x20)
        mode_btn = mk_w("CPdxGuiPushButton", "", x=800, y=5, w=30, h=30, flags_d0=0x20)
        link(mode_w, [mode_btn])
        flow = mk_w("CPdxGuiFlowContainer", "", x=0, y=50, w=900, h=300, flags_d0=0x20)
        good_num_btn = mk_w(
            "CPdxGuiPushButton",
            "",
            x=20,
            y=20,
            w=70,
            h=30,
            dh_ptr=mk_dc_dh("TradeMarketGood", tmg_ptr),
        )
        link(good_num_btn, [mk_w("CPdxGuiTextbox", "", x=5, y=5, w=50, h=20, text="+135")])
        # Also verify alwaystransparent selection inside vbox_same_category_goods
        same_cat = mk_w("CPdxGuiWidget", "vbox_same_category_goods", x=10, y=520, w=300, h=60, flags_d0=0x20)
        cat_btn = mk_w(
            "CPdxGuiPushButton",
            "",
            x=10,
            y=10,
            w=40,
            h=40,
            flags_d0=0x20,
            dh_ptr=mk_dc_dh("TradeMarketGood", tmg_ptr),
        )
        link(cat_btn, [mk_w("CPdxGuiTextbox", "", x=2, y=2, w=36, h=20, text="50%")])
        link(same_cat, [cat_btn])
        # Real window_trade_good RAM path (template vbox_same_category_goods omits widget name)
        w_tg = mk_w("CPdxGuiWindow", "window_trade_good", x=300, y=600, w=500, h=200, flags_d0=0x20)
        tg_box = mk_w("CPdxGuiWidget", "", x=10, y=10, w=300, h=50, flags_d0=0x20)
        tg_btn = mk_w(
            "CPdxGuiPushButton",
            "",
            x=10,
            y=5,
            w=40,
            h=40,
            flags_d0=0x20,
            dh_ptr=mk_dc_dh("TradeMarketGood", tmg_ptr),
        )
        link(tg_btn, [mk_w("CPdxGuiTextbox", "", x=2, y=2, w=36, h=20, text="50%")])
        link(tg_box, [tg_btn])
        link(w_tg, [tg_box])
        link(flow, [good_num_btn])
        link(bal, [mode_w, flow])
        link(market, [bal, same_cat])
        link(win_layer, [market])
        link(hud_layer, [topbar, w_tg])
        link(main_root, [hud_layer, win_layer])

        prov = PdxGuiMemoryProvider(backend=be, schema_path=DEFAULT_SCHEMA_PATH, hwnd_getter=lambda: 0)
        try:
            prov.read_snapshot(include_map_pins=False)
            containers = {c.root_name: c for c in prov.last_raw_containers()}

            top_c = containers["ingame_topbar"]
            top_by_name = {n.name: n for n in top_c.nodes}
            for idx, rname in enumerate(hover_names):
                self.assertIn(rname, top_by_name)
                anchor = top_by_name[rname]
                self.assertEqual(anchor.kind, WidgetKind.BUTTON)
                self.assertTrue(anchor.interactive)
                self.assertTrue(anchor.has_tooltip)
                self.assertIsNotNone(anchor.client_point)
                # Point targets upper clickable half (< ny + 40 = 40) and child textbox still exists
                self.assertLess(anchor.client_point.y, 40.0)
            child_texts = {n.label for n in top_c.nodes if n.kind == WidgetKind.LABEL}
            for idx in range(len(hover_names)):
                self.assertIn(f"{100 + idx}", child_texts)

            mkt_c = containers["trade_market_window"]
            sel_toggles = [n for n in mkt_c.nodes if n.kind == WidgetKind.BUTTON and n.selected]
            self.assertEqual(len(sel_toggles), 2)
            labels = [n.label for n in mkt_c.nodes]
            self.assertIn("Grain, saldo +135", labels)
            self.assertIn("Grain, saldo 50%", labels)

            tg_c = containers["window_trade_good"]
            tg_sel = [n for n in tg_c.nodes if n.kind == WidgetKind.BUTTON and n.selected]
            self.assertEqual(len(tg_sel), 1)
            self.assertEqual(tg_sel[0].label, "Grain, saldo 50%")
        finally:
            prov.close()

    def test_real_hud_fixture_026_splits_two_zones_and_zero_orphan_numbers(self) -> None:
        fixture = next((REPO_ROOT / "docs").rglob("026_013212_mappa_hud.json"))
        containers = _load_fixture_containers(fixture)
        hud_screens, _, _ = classify_containers(containers, include_labels=True, hud_mode=True)
        hud_dlg = next(s for s in hud_screens if s.screen_key == "hud_panel")
        zkeys = [z.key for z in hud_dlg.zones]
        self.assertIn("resources", zkeys)
        self.assertIn("time_and_controls", zkeys)
        res_z = next(z for z in hud_dlg.zones if z.key == "resources")
        time_z = next(z for z in hud_dlg.zones if z.key == "time_and_controls")
        self.assertEqual(res_z.title, "Risorse del Sovrano")
        self.assertEqual(time_z.title, "Tempo, Velocità e Strumenti")

        # Even with include_labels=True, no orphan pure numbers may appear in resource items
        for it in res_z.items:
            self.assertFalse(it.label.strip().lstrip("+-").replace(".", "").isdigit(), f"Orphan number in HUD: {it.label}")
        # Time button merges date + pause state when paused, no separate pause label
        self.assertTrue(any("1° Gennaio, 867DC, In Pausa" in it.label for it in time_z.items))
        self.assertFalse(any(it.name == "paused_by_player_text_used_by_tutorial" for it in time_z.items))

    def test_hud_merchant_competitiveness_treasury_buttons_and_extra_resources(self) -> None:
        pfx = "/hud_layer/ingame_topbar/resources/spendables"
        nodes = (
            RawNode(1, "gold_btn", "CPdxGuiWidget", WidgetKind.BUTTON, "Oro", interactive=True, path=f"{pfx}/tutorial_highlight_resources_bar/gold"),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "250", interactive=False, path=f"{pfx}/tutorial_highlight_resources_bar/gold/val"),
            RawNode(3, "", "CPdxGuiTextbox", WidgetKind.LABEL, "+4.2", interactive=False, path=f"{pfx}/tutorial_highlight_resources_bar/gold/inc"),
            RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "40", interactive=False, path=f"{pfx}/tutorial_highlight_resources_bar/treasury/val"),
            RawNode(5, "treasury_anchor", "CPdxGuiWidget", WidgetKind.BUTTON, "Tesoreria", interactive=True, path=f"{pfx}/tutorial_highlight_resources_bar/treasury/anchor"),
            RawNode(6, "extract_gold_from_treasury", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path=f"{pfx}/tutorial_highlight_resources_bar/treasury/CPdxGuiFlowContainer/b1"),
            RawNode(7, "transfer_gold_to_treasury_button_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path=f"{pfx}/tutorial_highlight_resources_bar/treasury/CPdxGuiFlowContainer/b2"),
            RawNode(8, "provisions_max", "CPdxGuiTextbox", WidgetKind.LABEL, "800/1200", interactive=False, path=f"{pfx}/tutorial_highlight_resources_bar/provisions/provisions_max"),
            RawNode(9, "soldiers_max", "CPdxGuiTextbox", WidgetKind.LABEL, "350/500", interactive=False, path=f"{pfx}/military/soldiers_max"),
            RawNode(10, "army_from_herd", "CPdxGuiTextbox", WidgetKind.LABEL, "600", interactive=False, path=f"{pfx}/tutorial_highlight_resources_bar/herd/army_from_herd"),
        )
        c = RawContainer(10, "hud_layer", "ingame_topbar", nodes)
        summary = build_structured_hud_summary([c])
        self.assertIn("Oro 250 (+4.2)", summary)
        self.assertIn("Tesoreria 40", summary)
        self.assertIn("Provviste 800/1200", summary)
        self.assertIn("Mandria 600", summary)
        self.assertIn("Soldati 350/500", summary)

        dlg = classify_hud_panel([(c, nodes)], summary, include_labels=True)
        self.assertIsNotNone(dlg)
        res_lbls = [it.label for it in dlg.zones[0].items]
        self.assertIn("Estrai oro dalla Tesoreria", res_lbls)
        self.assertIn("Trasferisci oro in Tesoreria", res_lbls)

        # Merchant Republic HUD under /military/ (competitiveness + /trade_route_limit/)
        merc_nodes = (
            RawNode(20, "", "CPdxGuiTextbox", WidgetKind.LABEL, "18", interactive=False, path=f"{pfx}/military/comp_val"),
            RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "2/4", interactive=False, path=f"{pfx}/military/trade_route_limit/val"),
            RawNode(22, "mil_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path=f"{pfx}/military/mil_btn"),
        )
        mc = RawContainer(11, "hud_layer", "ingame_topbar", merc_nodes)
        m_summary = build_structured_hud_summary([mc])
        self.assertIn("Competitività commerciale 18", m_summary)
        self.assertIn("Rotte commerciali 2/4", m_summary)
        self.assertNotIn("Soldati", m_summary)
        m_dlg = classify_hud_panel([(mc, merc_nodes)], m_summary, include_labels=False)
        assert m_dlg is not None
        self.assertIn("Commercio: Competitività 18, Rotte 2/4", [it.label for it in m_dlg.zones[0].items])

    def test_trade_market_real_replay_selected_good_column_order_and_all_5_subwindows(self) -> None:
        fixture = next((REPO_ROOT / "docs").rglob("001_191852_trade_market_window.json"))
        scrs, _, _ = classify_containers(_load_fixture_containers(fixture), include_labels=False)
        tm = next(s for s in scrs if s.screen_key == "trade_market_window")
        mgmt_lbls = [it.label for it in tm.zones[0].items]
        self.assertIn("Entrate dai dazi: oro 0.00", mgmt_lbls[0])
        self.assertIn("Ritratto: Proprietario del mercato, Emiro Sawdan (opinione -53)", mgmt_lbls)

        # Verify balanced catalog strictly Base -> Commerciale -> Varie and Italian naming
        bal_zone = next(z for z in tm.zones if z.key == "market_balanced")
        self.assertTrue(all(it.label.endswith(("(Base)", "(Commerciale)", "(Varie)")) for it in bal_zone.items))
        cat_order = [{"(Base)": 0, "(Commerciale)": 1, "(Varie)": 2}[next(s for s in ("(Base)", "(Commerciale)", "(Varie)") if it.label.endswith(s))] for it in bal_zone.items]
        self.assertEqual(cat_order, sorted(cat_order))

        # Market WITH selected good + both toggles + each of the 5 subwindows
        base = "/middle/trade_market_window/main_content/CPdxGuiVBoxLayout"
        bal = f"{base}/market_balances_tutorial_uses_this"
        sub_specs = (
            ("/middle/trade_market_window/tolls_subwindow/toll_btn", "toll_btn", "Livello Dazio Alto", "trade_market_tolls_subwindow"),
            ("/middle/trade_market_window/cpdxguiwindow/merchants_sorting/sort_trade_market_merchants", "sort_trade_market_merchants", "", "trade_market_traders_subwindow"),
            ("/middle/trade_market_window/cpdxguiwindow/trade_post_district/btn", "tp_btn", "Costruisci Avamposto", "trade_market_trade_posts_subwindow"),
            ("/middle/trade_market_window/cpdxguiwindow/hdr", "rt_btn", "Rotte di Profitto: Milano", "trade_market_profit_routes_subwindow"),
            ("/middle/trade_market_window/cpdxguiwindow/hdr", "dr_btn", "Rotte di Distribuzione: Roma", "trade_market_distribution_routes_subwindow"),
        )
        for spath, sname, slbl, expected_key in sub_specs:
            nodes = (
                RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Mercato di Genova", interactive=False, path=f"{base}/market_header/title", sort_x=400, sort_y=40),
                RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Grano: Prezzo 1.40, Saldo +20", interactive=False, path=f"{base}/selected_good/info", sort_x=400, sort_y=260),
                RawNode(3, "open_good_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Dettagli Grano", interactive=True, path=f"{base}/selected_good/btn", sort_x=500, sort_y=300),
                RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Bilancio dei Merce commerciale di base", interactive=False, path=f"{bal}/CPdxGuiVBoxLayout/hdr1", sort_x=500, sort_y=500),
                RawNode(5, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, interactive=True, path=f"{bal}/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiPushButton", sort_x=900, sort_y=500),
                RawNode(6, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=False, interactive=True, path=f"{bal}/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiPushButton", sort_x=1100, sort_y=500),
                RawNode(7, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Grano, saldo +20", selected=True, interactive=True, path=f"{bal}/CPdxGuiFlowContainer/g1", sort_x=200, sort_y=600),
                RawNode(8, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Sale, saldo 0", selected=False, interactive=True, path=f"{bal}/CPdxGuiFlowContainer/g2", sort_x=800, sort_y=600),
                RawNode(9, sname, "CPdxGuiPushButton", WidgetKind.BUTTON, slbl, interactive=True, path=spath, sort_x=300, sort_y=400),
                RawNode(10, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/middle/trade_market_window/tolls_subwindow/button_close" if "tolls" in spath else "/middle/trade_market_window/cpdxguiwindow/button_close", sort_x=900, sort_y=100),
            )
            dlgs, _, _ = classify_containers([RawContainer(950, "middle", "trade_market_window", nodes)], include_labels=False)
            sub_dlg = dlgs[0]
            main_dlg = dlgs[1]
            self.assertEqual(sub_dlg.screen_key, expected_key)
            self.assertTrue(sub_dlg.is_modal)
            self.assertNotEqual(sub_dlg.dialog_id, main_dlg.dialog_id)
            self.assertEqual(main_dlg.screen_key, "trade_market_window")
            self.assertEqual(main_dlg.zones[0].key, "selected_good")
            self.assertIn("Modalità vista: Saldo netto (attiva)", [w.label for w in main_dlg.zones[1].items])

    def test_trade_window_route_planner_trade_good_barter_and_popup(self) -> None:
        # 1) trade_window + promoted trader_character_list_window & competitors_leaderboard_window
        tw_nodes = (
            RawNode(1, "create_profit_route", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/trade_window/create_profit_route"),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Rotta Genova-Venezia, +12 oro", interactive=False, path="/windows_layer/trade_window/routes/row1/lbl", sort_x=100, sort_y=200),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/trade_window/routes/row1/btn", sort_x=300, sort_y=200),
            RawNode(4, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Marco Polo", interactive=True, path="/windows_layer/trade_window/trader_character_list_window/list/b1"),
            RawNode(5, "open_competitors_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Venezia", interactive=True, path="/windows_layer/trade_window/competitors_leaderboard_window/list/b2"),
        )
        # 2) trade_route_planner_window + promoted subwindows
        rp_nodes = (
            RawNode(10, "clear_markets", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/trade_route_planner_window/clear_markets"),
            RawNode(11, "clear_goods", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/trade_route_planner_window/trade_route_planner_carried_goods/clear_goods"),
            RawNode(12, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Seta, saldo +40", interactive=True, path="/windows_layer/trade_route_planner_window/trade_route_planner_basic_goods/g1"),
            RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Matteo Mercante", interactive=True, path="/windows_layer/trade_route_planner_window/trader_planner_character_list_window/c1"),
            RawNode(14, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Domanda Ferro +15", interactive=True, path="/windows_layer/trade_route_planner_window/window_trade_route_planner_needs/n1"),
        )
        # 3) window_trade_good
        tg_nodes = (
            RawNode(20, "trade_submode_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, interactive=True, path="/hud_layer/window_trade_good/trade_submode_button"),
            RawNode(21, "potential_production_submode_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/hud_layer/window_trade_good/potential_production_submode_button"),
            RawNode(22, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Vino, saldo +5", selected=True, interactive=True, path="/hud_layer/window_trade_good/vbox_same_category_goods/b1"),
        )
        # 4) barter_window (2 unnamed header button_groups + 1 non-army button_group)
        barter_two = (
            RawNode(30, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/windows_layer/barter_window/window_content/bg1", sort_x=400, sort_y=50),
            RawNode(31, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/windows_layer/barter_window/window_content/bg2", sort_x=460, sort_y=50),
            RawNode(32, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/barter_window/window_content/button_close", sort_x=520, sort_y=50),
        )
        barter_one = (
            RawNode(40, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path="/windows_layer/barter_window/window_content/bg2", sort_x=460, sort_y=50),
        )
        # 5) confirm_trade_route_confirmation_popup
        popup_nodes = (
            RawNode(50, "confirm_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Conferma", interactive=True, path="/windows_layer/confirm_trade_route_confirmation_popup/confirm_button"),
        )

        scrs_tw, _, _ = classify_containers([RawContainer(101, "windows_layer", "trade_window", tw_nodes)], include_labels=False)
        tw_keys = [s.screen_key for s in scrs_tw]
        self.assertIn("trader_character_list_window", tw_keys)
        self.assertIn("competitors_leaderboard_window", tw_keys)
        tw_main = next(s for s in scrs_tw if s.screen_key == "trade_window")
        tw_lbls = [w.label for w in tw_main.all_items]
        self.assertIn("Crea Rotta di Profitto", tw_lbls)
        self.assertIn("Rotta commerciale: Rotta Genova-Venezia, +12 oro", tw_lbls)
        self.assertFalse(any("Opzione commercio" in lbl for lbl in tw_lbls))

        scrs_rp, _, _ = classify_containers([RawContainer(102, "windows_layer", "trade_route_planner_window", rp_nodes)], include_labels=False)
        rp_keys = [s.screen_key for s in scrs_rp]
        self.assertIn("trader_planner_character_list_window", rp_keys)
        self.assertIn("window_trade_route_planner_needs", rp_keys)
        rp_main = next(s for s in scrs_rp if s.screen_key == "trade_route_planner_window")
        rp_lbls = [w.label for w in rp_main.all_items]
        self.assertIn("Svuota mercati selezionati", rp_lbls)
        self.assertIn("Svuota merci caricate", rp_lbls)
        self.assertIn("Seta, saldo +40", rp_lbls)
        self.assertFalse(any("Opzione commercio" in lbl for lbl in rp_lbls))

        scrs_tg, _, _ = classify_containers([RawContainer(103, "hud_layer", "window_trade_good", tg_nodes)], include_labels=False, hud_mode=False)
        tg_lbls = [w.label for w in scrs_tg[0].all_items]
        self.assertIn("Modalità commercio bene (selezionato)", tg_lbls)
        self.assertIn("Modalità produzione potenziale", tg_lbls)
        self.assertIn("Vino, saldo +5 (selezionato)", tg_lbls)

        scrs_b2, _, _ = classify_containers([RawContainer(104, "windows_layer", "barter_window", barter_two)], include_labels=False)
        b2_lbls = [w.label for w in scrs_b2[0].all_items]
        self.assertEqual(b2_lbls[:2], ["Apri finestra Armata", "Apri finestra Insediamento"])
        self.assertFalse(any(lbl.startswith("Opzione") for lbl in b2_lbls))

        scrs_b1, _, _ = classify_containers([RawContainer(105, "windows_layer", "barter_window", barter_one)], include_labels=False)
        self.assertEqual([w.label for w in scrs_b1[0].all_items], ["Apri finestra Insediamento"])

        scrs_pop, _, _ = classify_containers([RawContainer(106, "windows_layer", "confirm_trade_route_confirmation_popup", popup_nodes)], include_labels=False)
        self.assertEqual(scrs_pop[0].screen_key, "confirm_trade_route_confirmation_popup")
        self.assertEqual(scrs_pop[0].title, "Conferma Rotta Commerciale")
        self.assertTrue(scrs_pop[0].is_modal)

    def test_real_ck3_121_gui_paths_and_new_mod_converted_localization(self) -> None:
        # 1) Real hud.gui Merchant HUD where competitiveness and route ratio are absorbed inside button.label
        pfx = "/hud_layer/ingame_topbar/resources/spendables"
        merc_absorbed = (
            RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "18, 2/4", interactive=True, path=f"{pfx}/military/CPdxGuiPushButton"),
        )
        mc_real = RawContainer(201, "hud_layer", "ingame_topbar", merc_absorbed)
        m_sum = build_structured_hud_summary([mc_real])
        self.assertIn("Competitività commerciale 18", m_sum)
        self.assertIn("Rotte commerciali 2/4", m_sum)
        self.assertNotIn("Soldati", m_sum)
        m_dlg = classify_hud_panel([(mc_real, merc_absorbed)], m_sum, include_labels=False)
        assert m_dlg is not None
        self.assertIn("Commercio: Competitività 18, Rotte 2/4", [it.label for it in m_dlg.zones[0].items])

        # 2) Real window_trade_route_planner.gui needs window (/trade_route_planner_window/CPdxGuiWindow/)
        rp_real_needs = (
            RawNode(10, "clear_markets", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/royal_court/trade_route_planner_window/clear_markets"),
            RawNode(11, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ferro, fabbisogno 4/10", interactive=True, path="/royal_court/trade_route_planner_window/CPdxGuiWindow/CPdxGuiVBoxLayout/need1"),
        )
        rp_c = RawContainer(202, "royal_court", "trade_route_planner_window", rp_real_needs)
        scrs_rp, _, _ = classify_containers([rp_c], include_labels=False)
        self.assertEqual(scrs_rp[0].screen_key, "window_trade_route_planner_needs")
        self.assertTrue(scrs_rp[0].is_modal)

        # Direct caller parity between strategy_and_dlc_classifier and activities_and_dlc_classifier
        direct_rp = classify_activities_or_dlc_window(rp_c, rp_real_needs, rp_real_needs, False)
        self.assertEqual(direct_rp.screen_key, "window_trade_route_planner_needs")

        # 3) new_mod_converted + English vanilla Tradable headers, Misc., Percorsi di distribuzione, empty Post commerciali
        base = "/middle/trade_market_window/main_content/CPdxGuiVBoxLayout"
        bal = f"{base}/market_balances_tutorial_uses_this"
        for placeholder_lbl, basic_hdr, comm_hdr, misc_lbl in (
            (
                "Seleziona una Articolo per vedere il suo stato nel Mercato",
                "Quantità commerciabili per Merce di base",
                "Bilanci per Bene commerciale",
                "Misc.",
            ),
            (
                "Select a Good to see its status in the Market",
                "Basic Trade Good Tradable Amounts",
                "Trade Good Tradable Amounts",
                "Misc.",
            ),
        ):
            mkt_nodes = (
                RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Mercato di Pisa", interactive=False, path=f"{base}/market_header/title", sort_x=400, sort_y=40),
                RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, placeholder_lbl, interactive=False, path=f"{base}/placeholder", sort_x=400, sort_y=260),
                RawNode(3, "", "CPdxGuiTextbox", WidgetKind.LABEL, basic_hdr, interactive=False, path=f"{bal}/hdr1", sort_x=400, sort_y=400),
                RawNode(4, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Legno, saldo +10", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/b1", sort_x=200, sort_y=450),
                RawNode(5, "", "CPdxGuiTextbox", WidgetKind.LABEL, comm_hdr, interactive=False, path=f"{bal}/hdr2", sort_x=400, sort_y=600),
                RawNode(6, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Spezie, saldo +5", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/c1", sort_x=200, sort_y=650),
                RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, misc_lbl, interactive=False, path=f"{bal}/hdr3", sort_x=100, sort_y=750),
                RawNode(8, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Reliquia, saldo +1", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m1", sort_x=200, sort_y=760),
                RawNode(9, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Competitività del mercato: 7", interactive=False, path=f"{base}/footer/prosperity", sort_x=240, sort_y=850),
                RawNode(10, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Reddito da Canon: oro 1.25", interactive=False, path=f"{base}/footer/tolls", sort_x=700, sort_y=850),
            )
            dlgs, _, _ = classify_containers([RawContainer(203, "middle", "trade_market_window", mkt_nodes)], include_labels=False)
            tm = dlgs[0]
            self.assertNotIn("selected_good", [z.key for z in tm.zones])
            self.assertIn("Competitività del mercato: 7", tm.summary_text)
            self.assertIn("Entrate dai dazi: oro 1.25", tm.summary_text)
            sur_lbls = [it.label for it in next(z for z in tm.zones if z.key == "market_surpluses").items]
            self.assertEqual(
                sur_lbls,
                ["Legno: +10 (Base)", "Spezie: +5 (Commerciale)", "Reliquia: +1 (Varie)"],
            )

        # 4) NVDA-First live PID 27296 parity: 44 Italian goods, decision sorting, toggle protection, right buttons, toll_level, trade_window rows
        self.assertEqual(len(TRADE_GOOD_NAMES_IT), 44)
        live_mkt_nodes = (
            RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Il Sarda Mercato", interactive=False, path=f"{base}/market_header/title", sort_x=400, sort_y=60),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Bilanci per Merce di base", interactive=False, path=f"{bal}/CPdxGuiVBoxLayout/CPdxGuiWidget/hdr", sort_x=597, sort_y=944),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, interactive=True, width=28, height=28, path=f"{bal}/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiPushButton", sort_x=1062, sort_y=944),
            RawNode(4, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=False, interactive=True, width=28, height=28, path=f"{bal}/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiPushButton", sort_x=1134, sort_y=944),
            RawNode(5, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Bilanci per Merce commerciale", interactive=False, path=f"{bal}/CPdxGuiVBoxLayout/hdr2", sort_x=597, sort_y=1337),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Misc.", interactive=False, path=f"{bal}/CPdxGuiHBoxLayout/CPdxGuiWidget/hdr3", sort_x=78, sort_y=1760),
            # Surpluses out of order + Deficits out of order + Balanced out of alphabetical order
            RawNode(7, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Millet, saldo +68", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m1", sort_x=292, sort_y=1070),
            RawNode(8, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Wood, saldo -30", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m2", sort_x=758, sort_y=996),
            RawNode(9, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Beer", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m3", sort_x=220, sort_y=996),
            RawNode(10, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Stone, saldo +162", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m4", sort_x=758, sort_y=1218),
            RawNode(11, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Textiles, saldo -24", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m5", sort_x=148, sort_y=1388),
            RawNode(12, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Salt, saldo +399", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m6", sort_x=220, sort_y=1790),
            RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Books Paper", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m7", sort_x=940, sort_y=1790),
            RawNode(14, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Trade Good Wine", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/m8", sort_x=292, sort_y=996),
            # Misleading new_mod_converted right-panel stacked buttons + Mezzo medio toll button
            RawNode(15, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "0/5 Vendite", interactive=True, path=f"{base}/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton", sort_x=972, sort_y=1850),
            RawNode(16, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "5 Rotte commerciali", interactive=True, path=f"{base}/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton", sort_x=864, sort_y=1904),
            RawNode(17, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "0 Rotta commerciale", interactive=True, path=f"{base}/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton", sort_x=854, sort_y=1958),
            RawNode(18, "toll_level_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Mezzo medio", interactive=True, path=f"{base}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/toll_level_button", sort_x=850, sort_y=2056),
        )
        live_dlgs, _, _ = classify_containers([RawContainer(205, "middle", "trade_market_window", live_mkt_nodes)], include_labels=False)
        live_tm = live_dlgs[0]
        self.assertIn("2 carenze, 3 eccedenze", live_tm.summary_text)
        mgmt_items = [w.label for w in next(z for z in live_tm.zones if z.key == "market_management").items]
        self.assertIn("Modalità vista: Saldo netto (attiva)", mgmt_items)
        self.assertIn("Modalità vista: Quantità scambiabili", mgmt_items)
        self.assertFalse(any("valore precedente" in lbl or "valore successivo" in lbl for lbl in mgmt_items))
        self.assertIn("Avamposti commerciali: 0/5", mgmt_items)
        self.assertIn("Rotte di profitto: 5", mgmt_items)
        self.assertIn("Rotte di distribuzione: 0", mgmt_items)
        self.assertIn("Livello dazi: Medio", mgmt_items)
        self.assertEqual(
            [w.label for w in next(z for z in live_tm.zones if z.key == "market_deficits").items],
            ["Legno: -30 (Base)", "Tessuti: -24 (Commerciale)"],
        )
        self.assertEqual(
            [w.label for w in next(z for z in live_tm.zones if z.key == "market_surpluses").items],
            ["Sale: +399 (Varie)", "Pietra: +162 (Base)", "Miglio: +68 (Base)"],
        )
        self.assertEqual(
            [w.label for w in next(z for z in live_tm.zones if z.key == "market_balanced").items],
            ["Birra (Base)", "Vino (Base)", "Libri e Carta (Varie)"],
        )

        # Live trade_window holding rows sharing parent VBox (1st Cagliari, 3rd Tortoli, 6th Arborea)
        vbox_p = "/windows_layer/trade_window/CPdxGuiVBoxLayout/routes_area/CPdxGuiScrollArea/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout"
        tw_live_nodes = (
            RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "1st", interactive=False, path=f"{vbox_p}/CPdxGuiHBoxLayout/t1", sort_x=2726, sort_y=1571),
            RawNode(2, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path=f"{vbox_p}/CPdxGuiHBoxLayout/bg1", sort_x=2810, sort_y=1570),
            RawNode(3, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Cagliari", interactive=False, path=f"{vbox_p}/CPdxGuiHBoxLayout/t2", sort_x=2904, sort_y=1569),
            RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "3rd", interactive=False, path=f"{vbox_p}/CPdxGuiHBoxLayout/t3", sort_x=2726, sort_y=1675),
            RawNode(5, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path=f"{vbox_p}/CPdxGuiHBoxLayout/bg2", sort_x=2810, sort_y=1674),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Tortoli", interactive=False, path=f"{vbox_p}/CPdxGuiHBoxLayout/t4", sort_x=2900, sort_y=1673),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "6th", interactive=False, path=f"{vbox_p}/CPdxGuiHBoxLayout/t5", sort_x=2726, sort_y=1779),
            RawNode(8, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, path=f"{vbox_p}/CPdxGuiHBoxLayout/bg3", sort_x=2810, sort_y=1778),
            RawNode(9, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Arborea", interactive=False, path=f"{vbox_p}/CPdxGuiHBoxLayout/t6", sort_x=2909, sort_y=1777),
        )
        tw_live, _, _ = classify_containers([RawContainer(206, "windows_layer", "trade_window", tw_live_nodes)], include_labels=False)
        tw_live_lbls = [w.label for w in tw_live[0].all_items]
        self.assertIn("Priorità mercato 1°: Cagliari", tw_live_lbls)
        self.assertIn("Priorità mercato 3°: Tortoli", tw_live_lbls)
        self.assertIn("Priorità mercato 6°: Arborea", tw_live_lbls)

        # Edge cases: empty toll_level_button (no double prefix), % preservation on goods, selected_band portrait isolation
        tg_pct = classify_containers(
            [
                RawContainer(
                    207,
                    "hud_layer",
                    "window_trade_good",
                    (
                        RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Grain, saldo 50%", selected=True, interactive=True, path="/hud_layer/window_trade_good/b1"),
                    ),
                )
            ],
            include_labels=False,
            hud_mode=False,
        )[0][0]
        self.assertIn("Grano, saldo 50% (selezionato)", [w.label for w in tg_pct.all_items])

        edge_mkt_nodes = (
            RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Mercato Test", interactive=False, path=f"{base}/market_header/title", sort_x=400, sort_y=40),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Mercante Luca", interactive=False, path=f"{base}/selected_good/row/lbl", sort_x=300, sort_y=260),
            RawNode(3, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path=f"{base}/selected_good/row/p", sort_x=200, sort_y=260),
            RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Bilanci per Merce di base", interactive=False, path=f"{bal}/CPdxGuiVBoxLayout/hdr", sort_x=500, sort_y=500),
            RawNode(5, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Grain, saldo 50%", interactive=True, path=f"{bal}/CPdxGuiFlowContainer/g1", sort_x=200, sort_y=550),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "proprietario del mercato", interactive=False, path=f"{base}/CPdxGuiHBoxLayout/o_hdr", sort_x=200, sort_y=900),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Duca Andrea", interactive=False, path=f"{base}/CPdxGuiHBoxLayout/o_name", sort_x=200, sort_y=920),
            RawNode(8, "toll_level_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path=f"{base}/CPdxGuiHBoxLayout/toll_level_button", sort_x=800, sort_y=920),
        )
        edge_tm = classify_containers([RawContainer(208, "middle", "trade_market_window", edge_mkt_nodes)], include_labels=False)[0][0]
        sel_z_lbls = [w.label for w in next(z for z in edge_tm.zones if z.key == "selected_good").items]
        self.assertNotIn("Ritratto: Proprietario del mercato, Duca Andrea", sel_z_lbls)
        self.assertIn("Ritratto: Mercante Luca", sel_z_lbls)
        mgmt_edge_lbls = [w.label for w in next(z for z in edge_tm.zones if z.key == "market_management").items]
        self.assertIn("Livello dazi", mgmt_edge_lbls)
        self.assertFalse(any("Livello dazi: Livello Dazi" in lbl for lbl in mgmt_edge_lbls))
        sur_edge_lbls = [w.label for w in next(z for z in edge_tm.zones if z.key == "market_surpluses").items]
        self.assertIn("Grano: 50% (Base)", sur_edge_lbls)

        # Subwindow discrimination with new_mod_converted titles & direct strategy caller parity
        for title_lbl, exp_key in (
            ("Percorsi di distribuzione", "trade_market_distribution_routes_subwindow"),
            ("Post commerciali", "trade_market_trade_posts_subwindow"),
            ("Trade Posts", "trade_market_trade_posts_subwindow"),
        ):
            sub_n = (
                RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, title_lbl, interactive=False, path="/middle/trade_market_window/cpdxguiwindow/title", sort_x=400, sort_y=100),
                RawNode(2, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/middle/trade_market_window/cpdxguiwindow/button_close", sort_x=700, sort_y=100),
            )
            mkt_c = RawContainer(204, "middle", "trade_market_window", sub_n)
            dlgs_sub, _, _ = classify_containers([mkt_c], include_labels=False)
            self.assertEqual(dlgs_sub[0].screen_key, exp_key)
            self.assertEqual(classify_strategy_or_dlc_window(mkt_c, sub_n, sub_n, False).screen_key, exp_key)


if __name__ == "__main__":
    unittest.main()
