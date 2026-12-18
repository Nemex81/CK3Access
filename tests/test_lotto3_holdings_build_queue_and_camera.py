# -*- coding: UTF-8 -*-
"""Comprehensive Lotto 3 tests: RAM SDataContext holdings, holding_view/district_view modes, build_queue_window, county control anchor, and C-06 camera verification."""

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

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import _WINDOW_FAMILY_TIPS  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.tactical_map import WorldCameraSnapshot  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.text_cleaner import clean_jomini_text, resolve_fallback_label  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402


class _FakeClock:
    def __init__(self, start_ms: int = 1000) -> None:
        self.now_ms = start_ms

    def __call__(self) -> int:
        return self.now_ms


class _FakeWorldReader:
    def __init__(self, states: list[WorldCameraSnapshot], moving_seq: list[bool | None]) -> None:
        self._states = list(states)
        self._moving_seq = list(moving_seq)

    def read_camera_province(self) -> WorldCameraSnapshot:
        if len(self._states) > 1:
            return self._states.pop(0)
        return self._states[0]

    def is_camera_moving(self) -> bool | None:
        if len(self._moving_seq) > 1:
            return self._moving_seq.pop(0)
        return self._moving_seq[0] if self._moving_seq else False


class TestLotto3HoldingsBuildQueueAndCamera(unittest.TestCase):
    def test_pilastro1_ram_datacontext_parent_fallback_priority_transparent_and_control_anchors(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        dcs = schema["datacontext_schema"]
        dc_off = dcs["offsets"]
        gdo_vt = dcs["gdo_vtables_rva"]
        ent_off = dcs["entity_offsets"]

        _s150, be, _vts, _gui_mgr, main_root, mk_w, _mgfx, mk_tt, _mk_dh, link, _ev = _build_v150_ram_rig(
            strict_tooltip=False
        )
        base = be.exe_base
        type_names = (
            "Province",
            "DistrictType",
            "BuildingType",
            "GUIDistrictItem",
            "GUIPotentialDistrictItem",
            "GUIPotentialBuildingItem",
            "GUIBuildingItem",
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

        wms_o = schema["world_map_schema"]["offsets"]
        prov_tmpl = be.alloc(0x80)
        pack_s(be._mem[prov_tmpl], int(wms_o["prov_template_key_stdstr"], 16), "b_roma")
        prov_obj = be.alloc(0xC00)
        struct.pack_into("<Q", be._mem[prov_obj], int(wms_o["prov_template_ptr"], 16), prov_tmpl)
        struct.pack_into("<I", be._mem[prov_obj], int(wms_o["prov_magic_off"], 16), int(wms_o["prov_magic_val"], 16))

        def mk_gdo(vt_key: str, key_str: str) -> int:
            ga = be.alloc(0x60)
            gb = be._mem[ga]
            struct.pack_into("<Q", gb, 0, base + int(gdo_vt[vt_key], 16))
            pack_s(gb, int(ent_off["gdo_key_stdstr"], 16), key_str)
            struct.pack_into("<I", gb, int(ent_off["gdo_magic"], 16), int(ent_off["gdo_magic_val"], 16))
            return ga

        dtype_market = mk_gdo("CDistrictType", "market_district")
        btype_granary = mk_gdo("CBuildingType", "granary_01")
        dist_obj = be.alloc(0x60)
        struct.pack_into("<Q", be._mem[dist_obj], 0, base + int(gdo_vt["CDistrict"], 16))
        struct.pack_into("<II", be._mem[dist_obj], int(ent_off["district_id_off"], 16), 0x01000010, int(ent_off["district_magic_val"], 16))
        struct.pack_into("<Q", be._mem[dist_obj], int(ent_off["district_type_ptr"], 16), dtype_market)
        guidist_w = be.alloc(0x20)
        be.write_u64(guidist_w, int(ent_off["gui_district_item_district_ptr"], 16), dist_obj)
        pot_bldg_w = be.alloc(0x20)
        be.write_u64(pot_bldg_w, int(ent_off["gui_potential_item_building_ptr"], 16), btype_granary)

        tidx = {tn: i for i, tn in enumerate(type_names)}

        def mk_dc_dh(bindings: list[tuple[str, int]]) -> int:
            dha = be.alloc(0xD0)
            stride_ctx = int(dc_off["ctx_stride"], 16)
            ca = be.alloc(len(bindings) * stride_ctx)
            for idx_b, (tname, rptr) in enumerate(bindings):
                base_off = idx_b * stride_ctx
                be.write_u64(ca, base_off + int(dc_off["ctx_raw_ptr"], 16), rptr)
                be.write_u64(ca, base_off + int(dc_off["ctx_type_id"], 16), tidx[tname])
            be.write_u64(dha, int(dc_off["dh_ctx_arr"], 16), ca)
            be.write_u32(dha, int(dc_off["dh_ctx_cnt"], 16), len(bindings))
            return dha

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        hold_win = mk_w("CPdxGuiWindow", "holding_view", x=0, y=400, w=800, h=500)
        cstats = mk_w("CPdxGuiHBoxLayout", "county_stats", x=10, y=10, w=400, h=80)
        op_card = mk_w("CPdxGuiWidget", "", x=0, y=0, w=60, h=70, flags_d1=0x40, tt_ptr=mk_tt("Opinion"))
        ctrl_card = mk_w("CPdxGuiWidget", "", x=70, y=0, w=60, h=70, flags_d1=0x40, tt_ptr=mk_tt("Control"))
        op_txt = mk_w("CPdxGuiTextbox", "", text="15", x=5, y=40, w=40, h=20)
        ctrl_txt = mk_w("CPdxGuiTextbox", "", text="92", x=5, y=40, w=40, h=20)
        link(op_card, [op_txt])
        link(ctrl_card, [ctrl_txt])
        link(cstats, [op_card, ctrl_card])

        area = mk_w("CPdxGuiFlowContainer", "holding_view_buildings_area", x=10, y=200, w=400, h=120)
        dh_dist = mk_dc_dh([("GUIDistrictItem", guidist_w)])
        outer_d = mk_w("CPdxGuiPushButton", "regular_district_slot", x=0, y=0, w=90, h=90, dh_ptr=dh_dist)
        inner_dbtn = mk_w("CPdxGuiPushButton", "district_button", text="Distretto", x=0, y=0, w=90, h=90)
        cancel_d = mk_w("CPdxGuiPushButton", "cancel_district_item", x=70, y=0, w=20, h=20)
        link(outer_d, [inner_dbtn, cancel_d])
        link(area, [outer_d])

        sub = mk_w("CPdxGuiWindow", "", x=420, y=10, w=360, h=420)
        pot_icons = mk_w("CPdxGuiVBoxLayout", "potential_building_icons", x=10, y=40, w=120, h=300)
        cand_wrap = mk_w("CPdxGuiWidget", "", x=0, y=0, w=64, h=64)
        # Province listed BEFORE GUIPotentialBuildingItem -> candidate must pick Granary, never Roma
        dh_pot = mk_dc_dh([("Province", prov_obj), ("GUIPotentialBuildingItem", pot_bldg_w)])
        cand_btn = mk_w("CPdxGuiPushButton", "", flags_d0=0x20, x=0, y=0, w=64, h=64, dh_ptr=dh_pot)
        link(cand_wrap, [cand_btn])
        link(pot_icons, [cand_wrap])
        link(sub, [pot_icons])

        link(hold_win, [cstats, area, sub])

        # Add separate my_realm_window with tutorial_highlight_control
        realm_win = mk_w("CPdxGuiWindow", "my_realm_window", x=900, y=10, w=500, h=400)
        ctrl_realm = mk_w("CPdxGuiTextbox", "tutorial_highlight_control", text="100", x=40, y=80, w=110, h=30, flags_d1=0x40, tt_ptr=mk_tt("Controllo"))
        link(realm_win, [ctrl_realm])
        link(win_layer, [hold_win, realm_win])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be, hwnd_getter=lambda: 0)
        try:
            prov.read_snapshot(include_map_pins=False)
            containers = {c.root_name: c for c in prov.last_raw_containers()}
        finally:
            prov.close()
        hold_c = containers["holding_view"]
        realm_c = containers["my_realm_window"]

        # district_button inside outer_d bypassed in_button & resolve_fallback_label via parent_wb
        db_node = next(n for n in hold_c.nodes if n.name == "district_button")
        self.assertEqual(db_node.label, "Distretto del Mercato")
        # cancel_district_item did NOT inherit parent_wb District name
        can_node = next(n for n in hold_c.nodes if n.name == "cancel_district_item")
        self.assertEqual(can_node.label, "")
        # transparent selected potential building preserved and prioritized over Province
        pot_node = next(n for n in hold_c.nodes if "/potential_building_icons/" in n.path.lower() and n.interactive)
        self.assertTrue(pot_node.selected)
        self.assertEqual(pot_node.label, PdxGuiMemoryProvider._format_gdo_key_label("granary_01"))
        # county_stat_card emitted WITHOUT absorbing child textboxes ("15", "92" remain untouched labels)
        stat_cards = [n for n in hold_c.nodes if n.name == "county_stat_card"]
        self.assertEqual([n.label for n in sorted(stat_cards, key=lambda x: x.sort_x)], ["15", "92"])
        raw_stat_txts = [n.label for n in hold_c.nodes if not n.interactive and "/county_stats/" in n.path.lower()]
        self.assertEqual(raw_stat_txts, ["15", "92"])
        # tutorial_highlight_control in my_realm_window promoted to inspectable interactive button
        ctrl_r_node = next(n for n in realm_c.nodes if n.name == "tutorial_highlight_control")
        self.assertTrue(ctrl_r_node.interactive)
        self.assertEqual(ctrl_r_node.kind, WidgetKind.BUTTON)
        self.assertTrue(ctrl_r_node.has_tooltip)

    def test_pilastro2_holding_view_control_progress_and_3_district_modes(self) -> None:
        base_main = "/windows_layer/holding_view/CPdxGuiVBoxLayout/window_content"
        base_sub = "/windows_layer/holding_view/CPdxGuiWindow/CPdxGuiVBoxLayout"
        main_nodes = (
            RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Cagliari", interactive=False, path=f"{base_main}/county_header/CPdxGuiTextbox"),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "-5", interactive=False, sort_x=100, path=f"{base_main}/county_info/county_stats/CPdxGuiTextbox"),
            RawNode(3, "", "CPdxGuiTextbox", WidgetKind.LABEL, "92", interactive=False, sort_x=200, path=f"{base_main}/county_info/county_stats/CPdxGuiTextbox"),
            RawNode(4, "county_stat_card", "CPdxGuiWidget", WidgetKind.BUTTON, "-5", interactive=True, has_tooltip=True, sort_x=100, client_point=ScreenPoint(100, 120), path=f"{base_main}/county_info/county_stats/CPdxGuiWidget"),
            RawNode(5, "county_stat_card", "CPdxGuiWidget", WidgetKind.BUTTON, "92", interactive=True, has_tooltip=True, sort_x=200, client_point=ScreenPoint(200, 120), path=f"{base_main}/county_info/county_stats/CPdxGuiWidget"),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Cagliari", interactive=False, path=f"{base_main}/holding_info/CPdxGuiTextbox"),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "233", interactive=False, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiTextbox"),
            RawNode(8, "constructing_holding_progress", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso costruzione: 65%", interactive=False, path=f"{base_main}/holding_info/holding_stats_sidebar/constructing_holding_progress"),
            RawNode(9, "construct_holding", "CPdxGuiPushButton", WidgetKind.BUTTON, "", enabled=False, width=100, height=40, path=f"{base_main}/holding_info/holding_stats_sidebar/construct_holding"),
            RawNode(10, "cancel_construct_holding", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=40, height=40, path=f"{base_main}/holding_info/holding_stats_sidebar/cancel_construct_holding"),
            RawNode(11, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=100, sort_y=600, width=120, height=120, path=f"{base_main}/holding_info/holding_view_buildings_area/regular_districts_tutorial_uses_this/CPdxGuiPushButton"),
            RawNode(12, "district_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Distretto Mercantile", sort_x=100, sort_y=600, width=120, height=120, path=f"{base_main}/holding_info/holding_view_buildings_area/regular_districts_tutorial_uses_this/CPdxGuiPushButton/district_button"),
            RawNode(13, "", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso distretto: 40%", interactive=False, sort_x=100, sort_y=600, path=f"{base_main}/holding_info/holding_view_buildings_area/regular_districts_tutorial_uses_this/CPdxGuiPushButton/CPdxGuiProgressBar"),
        )
        # Mode A: Existing district + progressbar + buildings_grid (must not misread progressbar/numbers as building_name)
        sub_mode_a = (
            RawNode(30, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Distretto Mercantile", interactive=False, path=f"{base_sub}/header/header_text"),
            RawNode(31, "", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso costruzione: 40%", interactive=False, path=f"{base_sub}/upgrade/construct_progressbar"),
            RawNode(32, "", "CPdxGuiTextbox", WidgetKind.LABEL, "100", interactive=False, path=f"{base_sub}/upgrade/CPdxGuiTextbox"),
            RawNode(33, "", "CPdxGuiTextbox", WidgetKind.LABEL, "8 mesi", interactive=False, path=f"{base_sub}/upgrade/CPdxGuiTextbox"),
            RawNode(34, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Mercato Rionale", interactive=False, path=f"{base_sub}/upgrade/CPdxGuiTextbox"),
            RawNode(35, "abort_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=40, height=40, path=f"{base_sub}/upgrade/abort_button"),
            RawNode(36, "building_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Granaio", width=100, height=100, sort_x=100, path=f"{base_sub}/buildings_grid/building_button"),
            RawNode(37, "construct_building_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=100, height=100, sort_x=220, path=f"{base_sub}/buildings_grid/construct_building_tutorial_uses_this"),
            RawNode(38, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", width=40, height=40, path=f"{base_sub}/header/button_close"),
        )
        scrs_a, _, _ = classify_containers([RawContainer(1, "windows_layer", "holding_view", main_nodes + sub_mode_a)], include_labels=True)
        d_a, h_a = scrs_a[0], scrs_a[1]
        h_zones = {z.key: z for z in h_a.zones}
        info_items = h_zones["county_and_holding_info"].items
        self.assertTrue(info_items[0].label.startswith("Contea:"))
        self.assertTrue(info_items[1].label.startswith("Possedimento:"))
        self.assertIn("Progresso costruzione: 65%", info_items[1].label)
        # Controllo contea placed at index 2+ (after both summary cards) with has_tooltip=True
        self.assertEqual(info_items[2].label, "Controllo contea: 92")
        self.assertTrue(info_items[2].has_tooltip)
        # No bare orphan numbers even with include_labels=True
        self.assertFalse(any(it.label.strip() in ("-5", "92", "233") for it in info_items))
        dist_lbls = [it.label for it in h_zones["districts_and_buildings"].items]
        self.assertTrue(any("Distretto Mercantile, Progresso distretto: 40%" in lbl for lbl in dist_lbls))
        self.assertTrue(any("Interrompi costruzione possedimento" in lbl for lbl in dist_lbls))

        d_a_zones = {z.key: z for z in d_a.zones}
        d_a_build_lbls = [it.label for it in d_a_zones["building_construction"].items]
        self.assertIn("Mercato Rionale", d_a_build_lbls[0])
        self.assertIn("Progresso costruzione: 40%", d_a_build_lbls[0])
        self.assertNotIn("100", d_a_build_lbls[0].split("Riepilogo Distretto:")[1].split(",")[0])
        self.assertTrue(any("Annulla costruzione: Mercato Rionale" in lbl for lbl in d_a_build_lbls))
        self.assertIn("Granaio", d_a_build_lbls)
        self.assertIn("Slot vuoto: costruisci nuovo edificio", d_a_build_lbls)
        self.assertNotIn("district_buildings", d_a_zones)

        # Mode B: New district selection (candidate list first, detail/confirm second)
        sub_mode_b = (
            RawNode(40, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Nuovo Distretto", interactive=False, path=f"{base_sub}/header/header_text"),
            RawNode(41, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Distretto Agricolo", selected=True, width=64, height=64, sort_y=100, path=f"{base_sub}/vbox_construct_new_district/potential_district_icons/CPdxGuiWidget/CPdxGuiPushButton"),
            RawNode(42, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Distretto Militare", selected=False, width=64, height=64, sort_y=180, path=f"{base_sub}/vbox_construct_new_district/potential_district_icons/CPdxGuiWidget/CPdxGuiPushButton"),
            RawNode(43, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Costruzioni", width=180, height=50, sort_y=400, path=f"{base_sub}/vbox_construct_new_district/main_construction_button/CPdxGuiPushButton"),
            RawNode(44, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", width=40, height=40, path=f"{base_sub}/header/button_close"),
        )
        scrs_b, _, _ = classify_containers([RawContainer(2, "windows_layer", "holding_view", sub_mode_b)], include_labels=False)
        self.assertEqual([z.key for z in scrs_b[0].zones], ["potential_districts", "district_selection_detail", "window_actions"])
        d_b_zones = {z.key: z for z in scrs_b[0].zones}
        self.assertEqual([it.label for it in d_b_zones["district_selection_detail"].items][1:], ["Avvia costruzione: Distretto Agricolo"])
        self.assertEqual([it.label for it in d_b_zones["potential_districts"].items], ["Distretto Agricolo", "Distretto Militare"])

        # Mode C: New building selection with new_mod_converted IT labels ("Costruzioni", "Que.", "Aggiornamento di queue")
        sub_mode_c = (
            RawNode(50, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Seleziona Edificio", interactive=False, path=f"{base_sub}/header/header_text"),
            RawNode(51, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fattorie", selected=True, width=64, height=64, sort_y=100, path=f"{base_sub}/vbox_construct_new_building/potential_building_icons/CPdxGuiWidget/CPdxGuiPushButton"),
            # Real CK3 1.21 GUI: collapse_future_buildings is the wrapper CPdxGuiWidget containing an anonymous CPdxGuiPushButton
            RawNode(52, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=160, height=32, sort_y=200, path=f"{base_sub}/vbox_construct_new_building/potential_building_icons/collapse_future_buildings/CPdxGuiPushButton"),
            RawNode(53, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Que.", width=180, height=50, sort_y=400, path=f"{base_sub}/vbox_construct_new_building/detail_view/main_construction_button/CPdxGuiPushButton"),
            RawNode(54, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Aggiornamento di queue", width=180, height=50, sort_y=460, path=f"{base_sub}/vbox_construct_new_building/detail_view/CPdxGuiPushButton"),
            RawNode(55, "button_back", "CPdxGuiPushButton", WidgetKind.BUTTON, "Indietro", width=40, height=40, path=f"{base_sub}/header/button_back"),
        )
        scrs_c, _, _ = classify_containers([RawContainer(3, "windows_layer", "holding_view", sub_mode_c)], include_labels=False)
        self.assertEqual([z.key for z in scrs_c[0].zones], ["potential_buildings", "building_selection_detail", "window_actions"])
        d_c_zones = {z.key: z for z in scrs_c[0].zones}
        self.assertIn("Accoda costruzione: Fattorie", [it.label for it in d_c_zones["building_selection_detail"].items])
        self.assertIn("Accoda miglioramento: Fattorie", [it.label for it in d_c_zones["building_selection_detail"].items])
        self.assertEqual(
            [it.label for it in d_c_zones["potential_buildings"].items],
            ["Fattorie", "Mostra o nascondi edifici futuri"],
        )
        self.assertEqual(resolve_fallback_label("holding_type_selection_view"), "Scegli tipo possedimento")

    def test_pilastro3_standalone_build_queue_window_and_my_realm_control(self) -> None:
        bq_nodes = (
            RawNode(1, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", width=40, height=40, sort_x=400, sort_y=20, path="/windows_layer/build_queue_window/header_pattern/button_close"),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Caserma, Contea di Cagliari", width=320, height=50, sort_x=40, sort_y=100, path="/windows_layer/build_queue_window/active_constructions/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiPushButton"),
            RawNode(3, "", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso: 55%", interactive=False, sort_x=100, sort_y=105, path="/windows_layer/build_queue_window/active_constructions/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiPushButton/CPdxGuiProgressBar"),
            RawNode(4, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", width=28, height=28, sort_x=340, sort_y=105, path="/windows_layer/build_queue_window/active_constructions/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiPushButton/button_close"),
            RawNode(5, "empty_state_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Quando in coda una costruzione, apparirà qui", interactive=False, sort_y=220, path="/windows_layer/build_queue_window/build_queue_queue_tutorial_uses_this/empty_state_text"),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Edifici", interactive=False, sort_x=40, sort_y=320, path="/windows_layer/build_queue_window/build_queue_reserve_tutorial_uses_this/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(7, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "100", selected=True, width=60, height=32, sort_x=160, sort_y=320, path="/windows_layer/build_queue_window/build_queue_reserve_tutorial_uses_this/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
        )
        realm_nodes = (
            RawNode(20, "realm_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Regno di Sardegna", interactive=False, path="/windows_layer/my_realm_window/header/realm_name"),
            RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Cagliari", interactive=False, client_point=ScreenPoint(180, 310), sort_x=180, sort_y=310, path="/windows_layer/my_realm_window/county_group/CPdxGuiTextbox"),
            RawNode(22, "tutorial_highlight_control", "CPdxGuiPushButton", WidgetKind.BUTTON, "85", has_tooltip=True, client_point=ScreenPoint(260, 325), sort_x=260, sort_y=325, path="/windows_layer/my_realm_window/county_group/tutorial_highlight_control"),
        )
        hud_btn = RawNode(30, "build_queue_button_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "Coda costruzioni", width=40, height=40, path="/hud_layer/ingame_topbar/build_queue_button_tutorial_uses_this")
        scrs, _, _ = classify_containers(
            [
                RawContainer(10, "windows_layer", "build_queue_window", bq_nodes),
                RawContainer(11, "windows_layer", "my_realm_window", realm_nodes),
                RawContainer(12, "hud_layer", "ingame_topbar", (hud_btn,)),
            ],
            include_labels=False,
            hud_mode=True,
        )
        by_key = {s.screen_key: s for s in scrs}
        self.assertIn("build_queue_window", by_key)
        bq_zones = {z.key: z for z in by_key["build_queue_window"].zones}
        self.assertEqual([it.label for it in bq_zones["active_constructions"].items], ["Caserma, Contea di Cagliari, Progresso: 55%", "Annulla costruzione attiva: Caserma"])
        self.assertEqual(bq_zones["queued_constructions"].items[0].label, "Quando in coda una costruzione, apparirà qui")
        self.assertEqual(bq_zones["build_reserves"].items[0].label, "Edifici: 100")
        self.assertTrue(bq_zones["build_reserves"].items[0].selected)
        self.assertEqual(bq_zones["window_actions"].items[0].label, "Chiudi coda costruzioni")

        # HUD topbar keeps build_queue shortcut button while build_queue_window is standalone
        hud_items = [it.name for z in by_key["hud_panel"].zones for it in z.items]
        self.assertIn("build_queue_button_tutorial_uses_this", hud_items)

        realm_items = [it for z in by_key["my_realm_window"].zones for it in z.items]
        ctrl_item = next(it for it in realm_items if it.name == "tutorial_highlight_control")
        self.assertEqual(ctrl_item.label, "Controllo Contea di Cagliari: 85")
        self.assertTrue(ctrl_item.has_tooltip)

    def test_pilastro4_camera_pan_verification_outcomes_and_find_title_help_alignment(self) -> None:
        cam_btn = RawNode(
            widget_id=501,
            name="button_go_to",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Centra visuale sulla mappa",
            enabled=True,
            interactive=True,
            client_point=ScreenPoint(500, 120),
            width=40,
            height=40,
            path="/windows_layer/holding_view/county_header/button_go_to",
        )
        scrs, _, _ = classify_containers([RawContainer(1, "windows_layer", "holding_view", (cam_btn,))], include_labels=False)
        snap = UISnapshot(status=ProviderStatus.READY, pid=777, viewport_w=1920, viewport_h=1080, screens=scrs)

        # Case 1: camera moves from Sassari (41) to Cagliari (88) and settles -> verificato_ok with target province name
        clk = _FakeClock(1000)
        wr_ok = _FakeWorldReader(
            states=[
                WorldCameraSnapshot(in_game=True, province_id=41, province_key="b_sassari", cam_x=10.0, cam_z=20.0, zoom_dist=200.0),
                WorldCameraSnapshot(in_game=True, province_id=88, province_key="b_cagliari", cam_x=140.0, cam_z=90.0, zoom_dist=200.0),
            ],
            moving_seq=[True, False],
        )
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(FakeProvider(snap), FakeExecutor(), SpeechPipeline(sink), clock_ms=clk, world_reader=wr_ok)
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertIsNotNone(ctrl._pending)
        self.assertTrue(ctrl._pending.is_camera_pan)
        # No premature "Visuale centrata" before poll verification
        self.assertEqual(sink.speeches, [])

        # Poll while moving: stays armed
        clk.now_ms = 1100
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)
        self.assertTrue(ctrl._pending.camera_saw_motion)

        # Poll when settled: confirms Cagliari + verificato_ok
        clk.now_ms = 1220
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Visuale centrata su Cagliari", sink.speeches[-1][0])
        self.assertEqual(ctrl._diagnostics._commands[-1]["outcome"], "verificato_ok")

        # Case 2: camera does not move -> after >=850ms reports verificato_fallito
        clk2 = _FakeClock(2000)
        wr_fail = _FakeWorldReader(
            states=[WorldCameraSnapshot(in_game=True, province_id=41, province_key="b_sassari", cam_x=10.0, cam_z=20.0, zoom_dist=200.0)],
            moving_seq=[False],
        )
        sink2 = FakeSpeechSink()
        ctrl2 = AccessibilityController(FakeProvider(snap), FakeExecutor(), SpeechPipeline(sink2), clock_ms=clk2, world_reader=wr_fail)
        ctrl2.poll_once()
        sink2.speeches.clear()
        ctrl2.dispatch_action("activate")
        clk2.now_ms = 2200
        ctrl2.poll_once()
        self.assertIsNotNone(ctrl2._pending)
        clk2.now_ms = 2900
        ctrl2.poll_once()
        self.assertIsNone(ctrl2._pending)
        self.assertEqual(ctrl2._diagnostics._commands[-1]["outcome"], "verificato_fallito")
        self.assertIn("La visuale non si è spostata", sink2.speeches[-1][0])

        # Case 3: Help catalog aligns with military_war_classifier on Invio vs Shift+Invio in Trova Titolo
        ft_help = " ".join(f"{k} {v}" for k, v in _WINDOW_FAMILY_TIPS["find_title_view"]).lower()
        self.assertIn("apre la schermata del titolo", ft_help)
        self.assertIn("shift più invio", ft_help)
        self.assertIn("centra la mappa", ft_help)

    def test_lotto3_italian_localization_sidebar_stats_and_help(self) -> None:
        # 1) Curated Italian building & district dictionary
        self.assertEqual(PdxGuiMemoryProvider._format_gdo_key_label("villages_district"), "Distretto dei Villaggi")
        self.assertEqual(PdxGuiMemoryProvider._format_gdo_key_label("millet_district"), "Distretto del Miglio")
        self.assertEqual(PdxGuiMemoryProvider._format_gdo_key_label("guild_district"), "Distretto delle Gilde")
        self.assertEqual(PdxGuiMemoryProvider._format_gdo_key_label("bureaucratic_district"), "Distretto Burocratico")
        self.assertEqual(PdxGuiMemoryProvider._format_gdo_key_label("castle_citadel_1"), "Cittadella del Castello")

        # 2) Centralized Italian text normalization in clean_jomini_text
        self.assertEqual(clean_jomini_text(",trade_good_horses Cavalli"), "Cavalli")
        self.assertEqual(clean_jomini_text("trade_good_spices Spezie, trade_good_wine Vino"), "Spezie, Vino")
        self.assertEqual(clean_jomini_text("1st Gennaio, 26th Maggio"), "1° Gennaio, 26 Maggio")
        self.assertEqual(clean_jomini_text("Mercato 1st, posizione 6th"), "Mercato 1º, posizione 6º")
        self.assertEqual(clean_jomini_text("Empty District Slot"), "Slot distretto vuoto")
        self.assertEqual(clean_jomini_text("Costruisci un nuovo TIPO"), "Costruisci un nuovo edificio")
        self.assertEqual(clean_jomini_text("Queued: Granaio, Baseline: 0.4"), "In coda: Granaio, Valore base: 0.4")
        self.assertEqual(clean_jomini_text("Abandon Lands"), "Abbandona terre")
        self.assertEqual(clean_jomini_text("Raze"), "Radi al suolo")

        # 3) Holding sidebar stats: @gold_icon! +1.19 & @soldier_icon! 165 -> Leve 165, Bottino 11, Resistenza 3, Terreno Pianure, Mercato 6º
        base_main = "/windows_layer/holding_view/CPdxGuiVBoxLayout/window_content"
        main_stats = (
            RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Cagliari", interactive=False, path=f"{base_main}/holding_info/CPdxGuiTextbox"),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "1", interactive=False, sort_x=10, path=f"{base_main}/holding_info/holding_stats_sidebar/cpdxguiicon/CPdxGuiTextbox"),
            RawNode(3, "", "CPdxGuiTextbox", WidgetKind.LABEL, "@gold_icon! +1.19", interactive=False, sort_x=20, path=f"{base_main}/holding_info/holding_stats_sidebar/tutorial_highlight_holding_view_taxes_box/CPdxGuiTextbox"),
            RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "@soldier_icon! 165", interactive=False, sort_x=30, sort_y=40, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiTextbox"),
            RawNode(5, "", "CPdxGuiTextbox", WidgetKind.LABEL, "11", interactive=False, sort_x=40, path=f"{base_main}/holding_info/holding_stats_sidebar/tutorial_highlight_holding_view_loot_box/CPdxGuiTextbox"),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "3", interactive=False, sort_x=50, sort_y=80, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiTextbox"),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "4.64K", interactive=False, sort_x=60, sort_y=120, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiTextbox"),
            RawNode(8, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Pianure", interactive=False, sort_x=70, sort_y=160, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiTextbox"),
            RawNode(9, "county_view_market_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "6th", interactive=True, sort_x=80, sort_y=200, path=f"{base_main}/holding_info/county_view_market_button"),
        )
        scrs_stats, _, _ = classify_containers([RawContainer(10, "windows_layer", "holding_view", main_stats)], include_labels=False)
        card_lbl = scrs_stats[0].zones[0].items[0].label
        self.assertIn("Tasse +1.19", card_lbl)
        self.assertIn("Leve 165", card_lbl)
        self.assertIn("Bottino 11", card_lbl)
        self.assertIn("Resistenza epidemie 3", card_lbl)
        self.assertIn("Limite rifornimenti 4.64K", card_lbl)
        self.assertIn("Terreno Pianure", card_lbl)
        self.assertIn("Mercato 6º", card_lbl)
        self.assertNotIn("Terreno soldati", card_lbl)

        # 4) Mode A: suppresses level_icon and anonymous slot ratio buttons, moves track controls to level_track
        base_sub = "/windows_layer/holding_view/CPdxGuiWindow/CPdxGuiVBoxLayout"
        sub_noise = (
            RawNode(20, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Distretto Agricolo", interactive=False, path=f"{base_sub}/header/header_text"),
            RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0/5", interactive=False, path=f"{base_sub}/header/CPdxGuiTextbox"),
            RawNode(22, "level_icon", "CPdxGuiPushButton", WidgetKind.BUTTON, "II", width=24, height=24, path=f"{base_sub}/upgrade/level_icon"),
            RawNode(23, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "0/5", width=30, height=24, path=f"{base_sub}/upgrade/CPdxGuiPushButton"),
            RawNode(24, "current_building", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fattorie", width=80, height=80, path=f"{base_sub}/upgrade/current_building"),
            RawNode(25, "track_icon", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=40, height=40, path=f"{base_sub}/upgrade/track_icon"),
            RawNode(26, "construct_building_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=100, height=100, path=f"{base_sub}/buildings_grid/construct_building_tutorial_uses_this"),
            RawNode(27, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", width=40, height=40, path=f"{base_sub}/header/button_close"),
        )
        scrs_noise, _, _ = classify_containers([RawContainer(11, "windows_layer", "holding_view", sub_noise)], include_labels=False)
        nz = {z.key: [it.label for it in z.items] for z in scrs_noise[0].zones}
        self.assertIn("Slot vuoto: costruisci nuovo edificio", nz["building_construction"])
        self.assertNotIn("II", nz["building_construction"])
        self.assertNotIn("0/5", nz["building_construction"])
        self.assertEqual(nz["level_track"], ["Livello edificio attuale: Fattorie", "Traccia potenziamento livello 1"])

        # 5) Contextual Alt+Shift+H tips for holding_district_view and build_queue_window
        self.assertIn("holding_district_view", _WINDOW_FAMILY_TIPS)
        self.assertIn("build_queue_window", _WINDOW_FAMILY_TIPS)
        hd_help = " ".join(f"{k} {v}" for k, v in _WINDOW_FAMILY_TIPS["holding_district_view"]).lower()
        bq_help = " ".join(f"{k} {v}" for k, v in _WINDOW_FAMILY_TIPS["build_queue_window"]).lower()
        self.assertIn("slot vuoto: costruisci nuovo edificio", hd_help)
        self.assertIn("alt più freccia destra", bq_help)
        self.assertIn("riserve oro", bq_help)
        self.assertNotIn("manodopera", bq_help)


if __name__ == "__main__":
    unittest.main()
