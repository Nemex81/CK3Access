# -*- coding: UTF-8 -*-
"""Tests for Lotto R6: my_realm_window, character_window + RAM CoA heraldry, and 8 Title/Law windows."""

from __future__ import annotations

import json
import struct
import sys
import unittest
from pathlib import Path

ADDON_DIR = Path(__file__).resolve().parent.parent / "addon"
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from appModules.ck3_core.coa_catalog import format_coa_heraldic_description  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import build_context_help_entries  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.titles_and_laws_classifier import TITLES_AND_LAWS_SPECIALIZED_ROOTS  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402


def _make_node(
    wid: int,
    name: str,
    path: str,
    label: str,
    *,
    cls: str = "CPdxGuiPushButton",
    kind: WidgetKind = WidgetKind.BUTTON,
    interactive: bool = True,
    enabled: bool = True,
    selected: bool = False,
    x: float = 100.0,
    y: float = 100.0,
    w: float = 140.0,
    h: float = 36.0,
    tooltip: str = "",
    shortcut: str = "",
    scrollable: bool = False,
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name=cls,
        kind=kind,
        label=label,
        enabled=enabled,
        selected=selected,
        interactive=interactive,
        client_point=ScreenPoint(x, y),
        width=w,
        height=h,
        path=path,
        scrollable=scrollable,
        sort_x=x,
        sort_y=y,
        static_tooltip=tooltip,
        shortcut_hint=shortcut,
    )


class TestR6RealmCharacterCoaAndTitles(unittest.TestCase):
    def test_r61_my_realm_window_partitions_tabs_domain_vassals_succession_merchant_and_filters(self) -> None:
        base = "/windows_layer/my_realm_window"
        nodes = (
            _make_node(1, "realm_name", f"{base}/header/realm_name", "Regno di Sardegna", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=40.0),
            _make_node(2, "", f"{base}/header/CPdxGuiButtonGroup", "", cls="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, x=40.0, y=50.0, w=50.0, h=50.0),
            _make_node(3, "tab_domain", f"{base}/tabs/tab_domain", "Dominio", kind=WidgetKind.TAB, selected=True, x=60.0, y=100.0),
            _make_node(4, "tab_subjects", f"{base}/tabs/tab_subjects", "Sudditi", kind=WidgetKind.TAB, x=180.0, y=100.0),
            # Note: in window_my_realm.gui:5089 "tab_succession" is the body vbox, NOT a tab widget
            _make_node(5, "heir_name", f"{base}/tab_succession/heir_name", "Giudice Mariano", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=380.0),
            _make_node(6, "", f"{base}/tab_succession/heir_portrait", "", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=390.0),
            _make_node(7, "", f"{base}/county_group[0]/CPdxGuiTextbox", "Contea di Cagliari", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, x=160.0, y=220.0),
            _make_node(8, "tutorial_highlight_control", f"{base}/county_group[0]/tutorial_highlight_control", "95", x=320.0, y=225.0),
            _make_node(9, "tutorial_highlight_vassal_limit", f"{base}/vassals/tutorial_highlight_vassal_limit", "Vassalli 4/12", y=310.0),
            _make_node(10, "", f"{base}/fixedgridbox[0]/tutorial_highlight_vassal/portrait", "Duca Ugo", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=330.0),
            _make_node(11, "", f"{base}/fixedgridbox[1]/tutorial_highlight_tributary/subject_modify_tributary_contract_interaction", "Modifica contratto tributario", y=360.0),
            _make_node(12, "put_on_notice_interaction", f"{base}/merchant_patron_section_tutorial_uses_this/put_on_notice_interaction", "Metti in preavviso", y=460.0),
            _make_node(13, "request_trade_monopoly_for_character_interaction", f"{base}/merchant_company_purpose_tutorial_uses_this/request_trade_monopoly_for_character_interaction", "Richiedi monopolio", y=490.0),
            _make_node(14, "government_filters_dropdown", f"{base}/vassal_filters_container/government_filters_dropdown", "Tutti i governi", cls="CPdxGuiDropdown", kind=WidgetKind.DROPDOWN, y=540.0),
            _make_node(15, "", f"{base}/vassal_filters_container/CPdxGuiButton[0]", "", tooltip="Direttive di massa", shortcut="mass_directives", x=100.0, y=540.0),
            _make_node(16, "", f"{base}/vassal_filters_container/CPdxGuiButton[1]", "", tooltip="Elenco compatto sudditi", x=160.0, y=540.0),
            _make_node(17, "", f"{base}/compact_box/widget[0]/button_round", "Direttiva compatta", y=610.0),
            _make_node(18, "", f"{base}/overlord/CPdxGuiButton", "Sovrano supremo", y=160.0),
            _make_node(19, "button_close", f"{base}/button_close", "Chiudi", x=560.0, y=40.0),
        )
        enr = enrich_and_aggregate_nodes(nodes)
        scrs, _, _ = classify_containers([RawContainer(10, "windows_layer", "my_realm_window", enr)], include_labels=False)
        scr = scrs[0]
        self.assertEqual(scr.screen_key, "my_realm_window")
        zkeys = [z.key for z in scr.zones]
        self.assertEqual(
            zkeys,
            [
                "tabs",
                "realm_overview",
                "domain_holdings",
                "vassals_and_subjects",
                "succession_and_heirs",
                "merchant_company",
                "search_and_filters",
                "window_actions",
            ],
        )
        by_zone = {z.key: z for z in scr.zones}
        self.assertEqual([it.label for it in by_zone["tabs"].items], ["Dominio", "Sudditi"])
        self.assertEqual(by_zone["realm_overview"].items[0].name, "panel_summary_card")
        self.assertIn("Controllo Contea di Cagliari: 95", [it.label for it in by_zone["domain_holdings"].items])
        self.assertEqual(len(by_zone["vassals_and_subjects"].items), 4)
        self.assertIn("Sovrano supremo", [it.label for it in by_zone["realm_overview"].items])
        self.assertEqual(len(by_zone["merchant_company"].items), 2)
        self.assertEqual(len(by_zone["search_and_filters"].items), 3)
        self.assertFalse(any(it.label.lower().startswith("opzione ") for it in scr.all_items))

    def test_r62_character_window_separates_key_ties_from_relations_and_preserves_coa_tooltip(self) -> None:
        base = "/middle/character_window"
        nodes = (
            _make_node(1, "character_name", f"{base}/character_name", "Giudice Barisone", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=30.0),
            _make_node(2, "", f"{base}/liege_etc_area/liege_portrait", "", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=220.0),
            _make_node(3, "", f"{base}/heir_player/CGuiPortraitButton", "", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=280.0),
            _make_node(4, "", f"{base}/children/CGuiPortraitButton", "", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=460.0),
            _make_node(5, "coa_house_btn", f"{base}/char_view_house_area/coa_house_big/coa_house_widget/CPdxGuiButtonGroup", "Casata: Lacon-Gunale", cls="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, tooltip="Casata Lacon-Gunale. Stemma: Inquartato, colori Rosso e Oro; emblemi: Albero sradicato (Verde)", y=140.0),
            _make_node(6, "button_close", f"{base}/button_close", "Chiudi", y=30.0, x=560.0),
        )
        enr = enrich_and_aggregate_nodes(nodes)
        scr = classify_containers([RawContainer(11, "middle", "character_window", enr)], include_labels=False)[0][0]
        by_zone = {z.key: z for z in scr.zones}
        self.assertIn("key_ties", by_zone)
        self.assertIn("relations_and_court", by_zone)
        self.assertEqual(len(by_zone["key_ties"].items), 2)
        self.assertEqual(len(by_zone["relations_and_court"].items), 1)
        house_btn = next(it for it in scr.all_items if it.name == "coa_house_btn")
        self.assertEqual(house_btn.label, "Casata: Lacon-Gunale")
        self.assertIn("Stemma:", house_btn.tooltip)
        self.assertTrue(house_btn.has_tooltip)

    def test_r62_heraldic_formatter_grouping_truncation_and_empty_guard(self) -> None:
        self.assertEqual(format_coa_heraldic_description("", ()), "")
        plain = format_coa_heraldic_description("pattern_solid.dds", ("red",))
        self.assertEqual(plain, "Stemma: Tinta unita, colori Rosso; nessun emblema")

        rich = format_coa_heraldic_description(
            "pattern_quarter.dds",
            ("blue", "yellow", "white", "black"),
            (
                ("ce_lion_rampant.dds", ("yellow", "red"), 2),
                ("ce_lion_rampant.dds", ("yellow", "red"), 1),
                ("ce_eagle_double.dds", ("black",), 1),
                ("ce_cross_pattee.dds", ("white",), 1),
                ("ce_crown.dds", ("yellow",), 1),
                ("ce_star.dds", ("white",), 1),
            ),
            sub_count=4,
        )
        self.assertIn("Inquartato a 4 quadranti", rich)
        self.assertIn("colori Blu, Giallo e Bianco", rich)
        self.assertIn("inquartato in 4 sezioni", rich)
        self.assertIn("3 Leone rampante (Giallo, Rosso)", rich)
        self.assertIn("e altro 1", rich)

    def test_r62_ram_coa_reader_fail_closed_robin_hood_and_coa_designer_randomize(self) -> None:
        _s150, be, vts, _gui_mgr, main_root, mk_w, mk_gfx, _mk_tt, _mk_dh, link, _ev = _build_v150_ram_rig(
            strict_tooltip=False
        )
        base = be.exe_base
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        dcs = schema["datacontext_schema"]
        dc_off = dcs["offsets"]
        wms = schema["world_map_schema"]

        type_names = (
            "CoatOfArms",
            "CoatOfArmsDesigner",
            "DynastyHouse",
            "Title",
            "Dynasty",
        )
        tidx = {tn: i for i, tn in enumerate(type_names)}

        def pack_s(buf: bytearray, off_s: int, text: str) -> None:
            raw = text.encode("utf-8")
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

        def mk_dh(bindings: list[tuple[str, int]]) -> int:
            dha = be.alloc(0xD0)
            cs = int(dc_off["ctx_stride"], 16)
            ca = be.alloc(len(bindings) * cs)
            for idx_b, (tn, rptr) in enumerate(bindings):
                bo = idx_b * cs
                be.write_u64(ca, bo + int(dc_off["ctx_raw_ptr"], 16), rptr)
                be.write_u64(ca, bo + int(dc_off["ctx_type_id"], 16), tidx[tn])
            be.write_u64(dha, int(dc_off["dh_ctx_arr"], 16), ca)
            be.write_u32(dha, int(dc_off["dh_ctx_cnt"], 16), len(bindings))
            return dha

        def build_coa_struct(pattern: str, col_names: list[str], ce_specs: list[tuple[str, int, int]]) -> int:
            named_ptrs = []
            for cn in col_names:
                np = be.alloc(0x30)
                pack_s(be._mem[np], 0x08, cn)
                named_ptrs.append(np)

            data_buf = be.alloc(0x108)
            pack_s(be._mem[data_buf], 0x00, pattern)
            for idx_c, np in enumerate(named_ptrs[:5]):
                off_c = 0x20 + idx_c * 0x18
                be._mem[data_buf][off_c : off_c + 4] = bytes((10, 20, 200, 255))
                be.write_u64(data_buf, off_c + 0x08, np)
                be._mem[data_buf][off_c + 0x10] = 1

            if ce_specs:
                ce_arr = be.alloc(len(ce_specs) * 0xA8)
                for idx_e, (etex, inst_cnt, ref_tok) in enumerate(ce_specs):
                    eb_off = idx_e * 0xA8
                    pack_s(be._mem[ce_arr], eb_off + 0x00, etex)
                    struct.pack_into("<i", be._mem[ce_arr], eb_off + 0x3C, inst_cnt)
                    be._mem[ce_arr][eb_off + 0x48 + 0x10] = 0
                    struct.pack_into("<i", be._mem[ce_arr], eb_off + 0x48 + 0x18, ref_tok)
                be.write_u64(data_buf, 0xD0, ce_arr)
                struct.pack_into("<i", be._mem[data_buf], 0xDC, len(ce_specs))

            coa_obj = be.alloc(0x60)
            be.write_u64(coa_obj, 0x40, data_buf)
            struct.pack_into("<i", be._mem[coa_obj], 0x4C, 1)
            return coa_obj

        # 1) CCoatOfArmsSprite via 3-hop ancestor in coa_designer_previews
        preview_coa = build_coa_struct("pattern_vertical_split_01.dds", ["blue", "yellow"], [("ce_eagle.dds", 2, 2)])
        sprite_obj = be.alloc(0x20)
        be.write_u64(sprite_obj, 0x10, preview_coa)

        # 2) CoatOfArmsDesigner (+0x108 inline CCoatOfArms) + corrupted CCoatOfArms (fail-closed)
        des_obj = be.alloc(0x200)
        bad_data = be.alloc(0x108)
        pack_s(be._mem[bad_data], 0x00, "\x01bad_garbage_ptr")
        be.write_u64(des_obj, 0x108 + 0x40, bad_data)
        struct.pack_into("<i", be._mem[des_obj], 0x108 + 0x4C, 1)

        # 3) CGameCoatOfArmsManager Robin Hood table resolving DynastyHouse (+0x164)
        house_coa = build_coa_struct("pattern_quarter.dds", ["red", "white"], [("ce_crown.dds", 1, 2)])
        gs_ptr = be.alloc(0xC0)
        world_ptr = be.alloc(0x47000)
        buckets_ptr = be.alloc((16 + 2) * 0x18)
        be.write_at(base + int(wms["globals_rva"]["g_GameState"], 16), struct.pack("<Q", gs_ptr))
        be.write_u64(gs_ptr, 0xA0, world_ptr)
        be.write_u64(world_ptr, 0x46E30 + 0x40, buckets_ptr)
        struct.pack_into("<I", be._mem[world_ptr], 0x46E30 + 0x4C, 15)  # mask=15 (16 primary buckets)
        be._mem[world_ptr][0x46E30 + 0x50] = 2  # max_probe_dist uint8 = 2

        house_id = 0x12345678
        h_fnv = 0x811C9DC5
        for b in struct.pack("<I", house_id):
            h_fnv = ((h_fnv ^ b) * 0x01000193) & 0xFFFFFFFF
        slot = h_fnv & 15
        be._mem[buckets_ptr][slot * 0x18 + 0x04] = 1  # psl uint8 1-based home slot
        struct.pack_into("<I", be._mem[buckets_ptr], slot * 0x18 + 0x08, house_id)
        be.write_u64(buckets_ptr, slot * 0x18 + 0x10, house_coa)

        dyn_house_dc = be.alloc(0x180)
        struct.pack_into("<I", be._mem[dyn_house_dc], 0x164, house_id)

        # Build widget tree: dynasty_customization_window + character_window
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        dc_win = mk_w("CPdxGuiWindow", "dynasty_customization_window", x=20, y=20, w=1000, h=900)
        previews_box = mk_w("CPdxGuiVBoxLayout", "coa_designer_previews", x=40, y=60, w=300, h=300, flags_d0=0x20)
        house_anc = mk_w("CPdxGuiWidget", "house", x=40, y=60, w=120, h=120, flags_d0=0x20, dh_ptr=mk_dh([("CoatOfArms", sprite_obj)]))
        house_hbox = mk_w("CPdxGuiHBoxLayout", "", x=40, y=60, w=120, h=120, flags_d0=0x20)
        house_icon = mk_w("CPdxGuiIcon", "coat_of_arms_preview", x=40, y=60, w=100, h=100, gfx_ptr=mk_gfx(vts["CGuiGfxTypeCoatOfArms"]))
        link(house_hbox, [house_icon])
        link(house_anc, [house_hbox])
        link(previews_box, [house_anc])
        bad_icon = mk_w("CPdxGuiIcon", "bad_coa", x=200, y=60, w=60, h=60, gfx_ptr=mk_gfx(vts["CGuiGfxTypeCoatOfArms"]), dh_ptr=mk_dh([("CoatOfArmsDesigner", des_obj)]))
        rand_btn = mk_w("CPdxGuiPushButton", "randomize", x=40, y=380, w=160, h=36, text="Stemma casuale")
        link(dc_win, [previews_box, bad_icon, rand_btn])

        char_win = mk_w("CPdxGuiWindow", "character_window", x=1040, y=20, w=600, h=800)
        house_area = mk_w("CPdxGuiWidget", "char_view_house_area", x=1050, y=80, w=140, h=140, flags_d0=0x20, dh_ptr=mk_dh([("DynastyHouse", dyn_house_dc)]))
        house_bg = mk_w("CPdxGuiButtonGroup", "", x=1050, y=80, w=120, h=120)
        house_bg_lbl = mk_w("CPdxGuiTextbox", "", x=1055, y=170, w=110, h=24, text="Casata Lacon")
        link(house_bg, [house_bg_lbl])
        link(house_area, [house_bg])
        link(char_win, [house_area])

        link(win_layer, [dc_win, char_win])
        link(main_root, [win_layer])

        reader = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be, hwnd_getter=lambda: 0)
        try:
            snap = reader.read_snapshot(include_labels=False)
        finally:
            reader.close()
        dc_scr = snap.find_screen("dynasty_customization_window")
        self.assertIsNotNone(dc_scr)
        self.assertIn("Partito verticale", dc_scr.summary_text)
        self.assertIn("2 Aquila (Giallo)", dc_scr.summary_text)
        self.assertEqual(dc_scr.zones[0].items[0].name, "coa_preview_card")

        ch_scr = snap.find_screen("character_window")
        self.assertIsNotNone(ch_scr)
        house_item = next(it for it in ch_scr.all_items if "Casata Lacon" in it.label)
        self.assertIn("Inquartato a 4 quadranti", house_item.tooltip)
        self.assertIn("Corona (Bianco)", house_item.tooltip)
        self.assertTrue(house_item.has_tooltip)

        # Verify real RAM CoA diff on randomize confirms immediately, while unchanged keeps C-06 timeout honest
        alt_coa = build_coa_struct("pattern_horizontal_split_01.dds", ["red", "white"], [("ce_lion_rampant.dds", 1, 2)])
        be.write_u64(sprite_obj, 0x10, alt_coa)
        reader2 = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be, hwnd_getter=lambda: 0)
        try:
            snap_after = reader2.read_snapshot(include_labels=False)
        finally:
            reader2.close()

        now_ms = [1000]
        prov = FakeProvider(snap)
        exe = FakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()
        sink.speeches.clear()
        rand_item = next(it for it in dc_scr.all_items if it.name == "randomize")
        ctrl._activate_item(snap, dc_scr, rand_item, right_click=False)
        prov.snapshot = snap_after
        now_ms[0] += 100
        ctrl.poll_once()
        spoken_texts = [s[0] for s in sink.speeches]
        self.assertTrue(any("Troncato orizzontale" in t and "Leone rampante" in t for t in spoken_texts))
        self.assertIsNone(ctrl._pending)

        # Unchanged snapshot triggers real timeout without false positive
        sink.speeches.clear()
        dc_after = snap_after.find_screen("dynasty_customization_window")
        rand_after = next(it for it in dc_after.all_items if it.name == "randomize")
        ctrl._activate_item(snap_after, dc_after, rand_after, right_click=False)
        now_ms[0] += 1600
        ctrl.poll_once()
        self.assertTrue(any("Nessuna modifica nella finestra." in s[0] for s in sink.speeches))

    def test_r63_all_eight_title_and_law_classifiers_and_help_catalog(self) -> None:
        self.assertEqual(
            TITLES_AND_LAWS_SPECIALIZED_ROOTS,
            frozenset(
                {
                    "title_view_window",
                    "title_election",
                    "title_add_law_window",
                    "law_change_window",
                    "claimants_window",
                    "title_history_window",
                    "designate_heir",
                    "title_appointment",
                }
            ),
        )

        # 0. title_view_window allegiance vassals_tab_contents routed to dejure_and_vassals
        tv_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "", "/w/title_view_window/header_area/title_lbl", "Ducato di Torres", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=40.0),
                _make_node(2, "", "/w/title_view_window/vassals_tab_contents/scroll/vbox/button_standard_list", "Conte Mariano", y=220.0),
                _make_node(3, "button_close", "/w/title_view_window/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        tv_scr = classify_containers([RawContainer(10, "windows_layer", "title_view_window", tv_nodes)], include_labels=False)[0][0]
        tv_by = {z.key: z for z in tv_scr.zones}
        self.assertIn("Conte Mariano", [it.label for it in tv_by["dejure_and_vassals"].items])

        # 1. title_election
        el_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "show_candidate_button", "/w/title_election/show_candidate_button", "Candidati", y=80.0),
                _make_node(2, "show_electors_button", "/w/title_election/show_electors_button", "Elettori", x=220.0, y=80.0),
                _make_node(3, "add_candidate", "/w/title_election/my_candidate/add_candidate", "Nomina candidato", y=150.0),
                _make_node(4, "", "/w/title_election/candiates_list/candidates/candidate[0]/portrait", "Duca Ugone", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=260.0),
                _make_node(5, "trait_icon", "/w/title_election/candiates_list/candidates/candidate[0]/traits_grid_5/trait_icon", "Coraggioso", y=280.0),
                _make_node(6, "filter_edit", "/w/title_election/window_character_filter/filter_edit", "", kind=WidgetKind.EDIT, y=420.0),
                _make_node(7, "button_close", "/w/title_election/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        el_scr = classify_containers([RawContainer(1, "windows_layer", "title_election", el_nodes)], include_labels=False)[0][0]
        self.assertEqual([z.key for z in el_scr.zones], ["tabs", "election_summary", "candidates_and_electors", "character_grid_details", "search_and_filters", "window_actions"])

        # 2. title_add_law_window
        al_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "title_info", "/w/title_add_law_window/title_info/lbl", "Regno di Sardegna", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=60.0),
                _make_node(2, "", "/w/title_add_law_window/laws/laws_grid/law_item[0]/btn", "Primogenitura", y=180.0),
                _make_node(3, "add_law_button", "/w/title_add_law_window/add_law_button", "Aggiungi Legge", y=340.0),
                _make_node(4, "button_close", "/w/title_add_law_window/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        al_scr = classify_containers([RawContainer(2, "windows_layer", "title_add_law_window", al_nodes)], include_labels=False)[0][0]
        self.assertEqual([z.key for z in al_scr.zones], ["law_summary", "available_laws", "confirm_action", "window_actions"])

        # 3. law_change_window (including anonymous voter coa_house_tiny BUTTON_GROUP & 40x40 interaction button_round)
        lc_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "proposed_law_tab", "/w/law_change_window/law_change_tabs/proposed_law_tab", "Legge proposta", kind=WidgetKind.TAB, selected=True, y=80.0),
                _make_node(2, "", "/w/law_change_window/session/approve", "Approva", y=180.0),
                _make_node(3, "", "/w/law_change_window/vbox/fixedgridbox/widget/vbox/hbox/portrait", "Conte Guido", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=280.0, w=200.0, h=220.0),
                _make_node(4, "", "/w/law_change_window/vbox/fixedgridbox/widget/vbox/hbox/vbox/widget/CPdxGuiButtonGroup", "", cls="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, x=180.0, y=285.0, w=84.0, h=84.0),
                _make_node(5, "", "/w/law_change_window/vbox/fixedgridbox/widget/vbox/hbox/CPdxGuiPushButton", "", x=240.0, y=460.0, w=80.0, h=80.0),
                _make_node(6, "button_close", "/w/law_change_window/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        lc_scr = classify_containers([RawContainer(3, "windows_layer", "law_change_window", lc_nodes)], include_labels=False)[0][0]
        self.assertEqual([z.key for z in lc_scr.zones], ["tabs", "laws_list", "voters_and_stance", "window_actions"])
        lc_by = {z.key: z for z in lc_scr.zones}
        self.assertFalse(any("Legge reame" in it.label for it in lc_by["laws_list"].items))
        self.assertIn("Interazioni votante: Conte Guido", [it.label for it in lc_by["voters_and_stance"].items])
        self.assertEqual(len(lc_by["voters_and_stance"].items), 3)

        # 4. claimants_window
        cl_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "sort_dropdown", "/w/claimants_window/sort_dropdown", "Forza militare", cls="CPdxGuiDropdown", kind=WidgetKind.DROPDOWN, y=80.0),
                _make_node(2, "", "/w/claimants_window/claimants_scroll_area/portrait", "Guglielmo", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=180.0),
                _make_node(3, "", "/w/claimants_window/claimants_scroll_area/type", "Rivendicazione forte", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=185.0),
                _make_node(4, "coa_house", "/w/claimants_window/claimants_scroll_area/coa_house_small", "Casata Salica", cls="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, y=185.0),
                _make_node(5, "button_close", "/w/claimants_window/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        cl_scr = classify_containers([RawContainer(4, "windows_layer", "claimants_window", cl_nodes)], include_labels=False)[0][0]
        self.assertEqual([z.key for z in cl_scr.zones], ["claimants_list", "character_grid_details", "search_and_filters", "window_actions"])
        self.assertTrue(any("Rivendicazione forte" in it.label for it in cl_scr.zones[0].items))

        # 5. title_history_window (2 items matching real window_title_history.gui order: date BEFORE portrait_head!)
        th_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "date", "/w/title_history_window/characters_grid/widget[0]/vbox/date", "1249", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=103.0),
                _make_node(2, "", "/w/title_history_window/characters_grid/widget[0]/vbox/hbox/portrait", "", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=128.0),
                _make_node(3, "holder_name", "/w/title_history_window/characters_grid/widget[0]/vbox/hbox/holder_name", "Re Enzio", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=138.0),
                _make_node(4, "coa_house", "/w/title_history_window/characters_grid/widget[0]/coa_house_small", "Casata Hohenstaufen", cls="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, y=140.0),
                _make_node(5, "date", "/w/title_history_window/characters_grid/widget[1]/vbox/date", "1272", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=263.0),
                _make_node(6, "", "/w/title_history_window/characters_grid/widget[1]/vbox/hbox/portrait", "", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=288.0),
                _make_node(7, "holder_name", "/w/title_history_window/characters_grid/widget[1]/vbox/hbox/holder_name", "Re Pietro", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=298.0),
                _make_node(8, "button_close", "/w/title_history_window/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        th_scr = classify_containers([RawContainer(5, "windows_layer", "title_history_window", th_nodes)], include_labels=False)[0][0]
        self.assertEqual([z.key for z in th_scr.zones], ["history_list", "character_grid_details", "window_actions"])
        th_labels = [it.label for it in th_scr.zones[0].items if it.kind == WidgetKind.PORTRAIT]
        self.assertEqual(len(th_labels), 2)
        self.assertIn("1249", th_labels[0])
        self.assertIn("Re Enzio", th_labels[0])
        self.assertNotIn("1272", th_labels[0])
        self.assertIn("1272", th_labels[1])
        self.assertIn("Re Pietro", th_labels[1])
        self.assertNotIn("1249", th_labels[1])

        # 6. designate_heir (enact_designate inside /close_designate/ MUST land in confirm_and_actions!)
        dh_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "choose_advice_label", "/w/designate_heir/choose_advice_label", "Scegli un erede tra i tuoi figli", cls="CPdxGuiTextbox", kind=WidgetKind.LABEL, interactive=False, y=70.0),
                _make_node(2, "", "/w/designate_heir/designate_heir_list/characters_grid/portrait", "Principe Comita", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=180.0),
                _make_node(3, "enact_designate", "/w/designate_heir/close_designate/enact_designate", "Designa erede", y=340.0),
                _make_node(4, "close_window_button", "/w/designate_heir/close_designate/close_window_button", "Annulla", y=340.0, x=260.0),
                _make_node(5, "filter_edit", "/w/designate_heir/window_character_filter/filter_edit", "", kind=WidgetKind.EDIT, y=420.0),
                _make_node(6, "button_close", "/w/designate_heir/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        dh_scr = classify_containers([RawContainer(6, "windows_layer", "designate_heir", dh_nodes)], include_labels=False)[0][0]
        self.assertEqual([z.key for z in dh_scr.zones], ["heir_selection", "confirm_and_actions", "search_and_filters", "window_actions"])
        dh_by = {z.key: z for z in dh_scr.zones}
        self.assertEqual([it.name for it in dh_by["confirm_and_actions"].items], ["enact_designate"])
        self.assertEqual({it.name for it in dh_by["window_actions"].items}, {"close_window_button", "button_close"})

        # 7. title_appointment
        ta_nodes = enrich_and_aggregate_nodes(
            (
                _make_node(1, "", "/w/title_appointment/characters_grid/portrait", "Strategos Leone, 35", cls="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, y=180.0),
                _make_node(2, "support_candidacy", "/w/title_appointment/characters_grid/support_candidacy", "", y=195.0),
                _make_node(3, "rite_button", "/w/title_appointment/characters_grid/rite_button", "Fede Ortodossa", y=195.0),
                _make_node(4, "filter_edit", "/w/title_appointment/window_character_filter/filter_edit", "", kind=WidgetKind.EDIT, y=380.0),
                _make_node(5, "button_me", "/w/title_appointment/button_me", "Vai al mio personaggio", x=480.0, y=40.0),
                _make_node(6, "button_close", "/w/title_appointment/button_close", "Chiudi", x=560.0, y=40.0),
            )
        )
        ta_scr = classify_containers([RawContainer(7, "windows_layer", "title_appointment", ta_nodes)], include_labels=False)[0][0]
        self.assertEqual([z.key for z in ta_scr.zones], ["appointment_candidates", "character_grid_details", "search_and_filters", "window_actions"])
        ta_by = {z.key: z for z in ta_scr.zones}
        self.assertTrue(any(it.label.startswith("Sostieni candidatura: Strategos Leone") for it in ta_by["appointment_candidates"].items))
        self.assertEqual([it.name for it in ta_by["character_grid_details"].items], ["rite_button"])

        # 8. help_catalog consistency for all R6 roots
        for r6_root in ("my_realm_window", "character_window", *sorted(TITLES_AND_LAWS_SPECIALIZED_ROOTS)):
            dummy_scr = ScreenDialog(1, r6_root, r6_root, is_modal=False, zones=())
            _htitle, entries = build_context_help_entries(dummy_scr)
            help_txt = "\n".join(f"{e.keys}: {e.description}" for e in entries)
            self.assertTrue(len(entries) >= 1, f"No help entries for {r6_root}")
            self.assertNotIn("->", help_txt)
            self.assertNotIn("<-", help_txt)


if __name__ == "__main__":
    unittest.main()
