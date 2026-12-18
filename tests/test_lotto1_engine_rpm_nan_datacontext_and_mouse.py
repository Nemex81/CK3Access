# -*- coding: UTF-8 -*-
"""Test Lotto 1: motore RAM, RPM cache, guardie float NaN/Inf, CMap, DataContext economia/edifici, griglie e mouse parking."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ADDON_DIR = TESTS_DIR.parent / "addon"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import build_global_help_categories, format_global_help_summary  # noqa: E402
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
from appModules.ck3_core.tactical_map import WorldCameraSnapshot  # noqa: E402
from appModules.ck3_platform.action_executor import (  # noqa: E402
    WM_MOUSELEAVE,
    Win32ActionExecutor,
)
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from appModules.ck3_platform.world_state_reader import WorldStateReader  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402
from test_v170_world_tactical_feed_datacontext_and_schema_v4 import _build_full_v170_ram_world  # noqa: E402


class _RecordingParkExecutor(FakeExecutor):
    def __init__(self) -> None:
        super().__init__()
        self.park_calls: list[bool] = []

    def park_cursor(self, force: bool = True, avoid_pt: ScreenPoint | None = None) -> bool:
        self.park_calls.append(bool(force))
        return True


class _FakeWorldReaderWithError:
    def read_camera_province(self) -> WorldCameraSnapshot:
        return WorldCameraSnapshot(in_game=False, error_reason="Griglia mappa non disponibile.")


class Lotto1EngineRpmNanDatacontextAndMouseTests(unittest.TestCase):
    def test_rpm_reduction_caches_hidden_skip_gfx_class_and_map_pins_optout(self) -> None:
        _schema, be, _vts, _gui_mgr, main_root, mk_w, mk_gfx, mk_tt_obj, _mk_dh, link, extra_vts = _build_v150_ram_rig(
            strict_tooltip=True
        )
        requests: list[tuple[int, int]] = []
        orig_read = be.read_bytes

        def _counting_read(addr: int, size: int) -> bytes | None:
            requests.append((addr, size))
            be.rpm_count = getattr(be, "rpm_count", 0) + 1
            return orig_read(addr, size)

        be.rpm_count = 0
        be.read_bytes = _counting_read  # type: ignore[method-assign]

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        panel = mk_w("CPdxGuiWindow", "character_window", x=20, y=20, w=800, h=600)
        hbox = mk_w(
            "CPdxGuiHBoxLayout",
            "pure_box",
            x=10,
            y=10,
            w=400,
            h=40,
            flags_d0=0x20,
            flags_d1=0x40,
            tt_ptr=mk_tt_obj(main="Tooltip ignorato sul layout puro"),
        )
        grid = mk_w("CPdxGuiFixedGridBox", "grid_btns", x=10, y=60, w=500, h=120, flags_d0=0x20)
        b1 = mk_w("CPdxGuiPushButton", "row_btn", x=0, y=0, w=180, h=32)
        b2 = mk_w("CPdxGuiPushButton", "row_btn", x=0, y=36, w=180, h=32)
        link(b1, [mk_w("CPdxGuiTextbox", "", text="Primo elemento della riga")])
        link(b2, [mk_w("CPdxGuiTextbox", "", text="Secondo elemento della riga")])
        hidden_big = mk_w("CPdxGuiCheckButton", "hidden_check_item", x=0, y=80, w=180, h=32, flags_d0=0x08)
        icon_gfx_ptr = mk_gfx(extra_vts["coa_vt"])
        icon_gfx = mk_w("CPdxGuiIcon", "dynasty_coa", x=200, y=10, w=40, h=40, gfx_ptr=icon_gfx_ptr)
        link(grid, [b1, b2, hidden_big, icon_gfx])
        link(panel, [hbox, grid])
        link(win_layer, [panel])

        l_layer = mk_w("CPdxGuiWidget", "_layer_", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        lhbox = mk_w("CPdxGuiHBoxLayout", "layer_hbox", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        lwin = mk_w("CPdxGuiWindow", "layer_window", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        mid = mk_w("CPdxGuiWidget", "middle_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        army_pin = mk_w("CPdxGuiWidget", "unit_widget", x=400, y=400, w=60, h=40, flags_d0=0x00)
        link(army_pin, [mk_w("CPdxGuiTextbox", "", text="1500")])
        link(mid, [army_pin])
        link(lwin, [mid])
        link(lhbox, [lwin])
        link(l_layer, [lhbox])
        link(main_root, [win_layer, l_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap_with_pins = prov.read_snapshot(include_map_pins=True)
            rpm_with_pins = int(prov.get_last_perf_stats()["rpm_calls"])
            self.assertEqual(len(snap_with_pins.map_pins), 1)
            # Nascosto (flags & 0x08) non deve mai chiedere lettura estesa 0x920
            hidden_ext_reads = [sz for addr, sz in requests if addr == hidden_big and sz > 0x200]
            self.assertEqual(hidden_ext_reads, [])
            # CPdxGuiIcon con gfx chiama _read_gfx_class (8 byte invece di 0x280)
            icon_gfx_sizes = [sz for addr, sz in requests if addr == icon_gfx_ptr]
            self.assertIn(8, icon_gfx_sizes)
            self.assertNotIn(0x280, icon_gfx_sizes)

            requests.clear()
            snap_no_pins = prov.read_snapshot(include_map_pins=False)
            rpm_no_pins = int(prov.get_last_perf_stats()["rpm_calls"])
            self.assertEqual(snap_no_pins.map_pins, ())
            self.assertLess(rpm_no_pins, rpm_with_pins)

            # AccessibilityController deve disattivare map_pins in polling normale
            ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(FakeSpeechSink()))
            snap_ctrl = ctrl.poll_once()
            self.assertIsNotNone(snap_ctrl)
            self.assertEqual(snap_ctrl.map_pins, ())
            # Cache per-snapshot pulita alla fine della lettura
            self.assertFalse(prov._snap_cache_active)
            self.assertEqual(prov._snap_widget_cache, {})
        finally:
            prov.close()

    def test_universal_nan_inf_guard_across_walk_scroll_anchor_and_pins(self) -> None:
        schema, be, _vts, _gui_mgr, main_root, mk_w, _mgfx, _mk_tt, _mk_dh, link, _ev = _build_v150_ram_rig(
            strict_tooltip=False
        )
        wo = schema["widget_offsets"]
        co = schema.get("control_offsets", {})
        off_lx = int(wo.get("local_x", "0x120"), 16)
        off_fb = int(wo.get("fallback_w", "0x140"), 16)
        off_scale = int(wo.get("root_scale", "0x380"), 16)
        off_sb = int(co.get("scrollbar_val", "0x418"), 16)

        # Inietta NaN e +Inf su scala root, layer, widget container, scrollarea e pin mappa
        if len(be._mem[main_root]) >= off_scale + 4:
            struct.pack_into("<f", be._mem[main_root], off_scale, float("nan"))
        struct.pack_into("<ff", be._mem[main_root], off_lx + 8, float("inf"), float("nan"))

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        struct.pack_into("<ff", be._mem[win_layer], off_lx, float("nan"), float("inf"))

        panel = mk_w("CPdxGuiWindow", "court_window", x=20, y=20, w=900, h=700)
        btn_nan = mk_w("CPdxGuiPushButton", "courtier_btn", x=10, y=20, w=200, h=40)
        struct.pack_into("<ffff", be._mem[btn_nan], off_lx, float("nan"), float("-inf"), float("nan"), float("inf"))
        struct.pack_into("<ff", be._mem[btn_nan], off_fb, 220.0, 44.0)
        link(btn_nan, [mk_w("CPdxGuiTextbox", "", text="Cortigiano Valido")])

        sb_nan = mk_w("CPdxGuiScrollBar", "custom_slider", x=10, y=90, w=200, h=24)
        struct.pack_into("<fffff", be._mem[sb_nan], off_sb, float("nan"), 0.0, 100.0, float("inf"), 10.0)
        sa = mk_w("CPdxGuiScrollArea", "sa_nan", x=10, y=130, w=300, h=200)
        struct.pack_into("<ff", be._mem[sa], off_lx, float("nan"), float("inf"))

        link(panel, [btn_nan, sb_nan, sa])
        link(win_layer, [panel])

        l_layer = mk_w("CPdxGuiWidget", "_layer_", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        lhbox = mk_w("CPdxGuiHBoxLayout", "layer_hbox", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        lwin = mk_w("CPdxGuiWindow", "layer_window", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        mid = mk_w("CPdxGuiWidget", "middle_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        nan_pin = mk_w("CPdxGuiWidget", "unit_widget", x=400, y=400, w=60, h=40, flags_d0=0x00)
        struct.pack_into("<ff", be._mem[nan_pin], off_lx, float("nan"), 400.0)
        link(nan_pin, [mk_w("CPdxGuiTextbox", "", text="Armata NaN")])
        link(mid, [nan_pin])
        link(lwin, [mid])
        link(lhbox, [lwin])
        link(l_layer, [lhbox])
        link(main_root, [win_layer, l_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot(include_map_pins=True)
            self.assertEqual(snap.status, ProviderStatus.READY)
            self.assertGreaterEqual(len(snap.screens), 1)
            for scr in snap.screens:
                for z in scr.zones:
                    for it in z.items:
                        self.assertNotIn(str(it.sort_x).lower(), ("nan", "inf", "-inf"))
                        self.assertNotIn(str(it.sort_y).lower(), ("nan", "inf", "-inf"))
        finally:
            prov.close()

    def test_world_state_accepts_cmap_vtable_mapgen_fallback_and_diag_error_reason(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        wms = schema["world_map_schema"]
        self.assertIn("CMap", wms["vtables_rva"])

        mem_prov, mem, _cam, _feed_hdr = _build_full_v170_ram_world(schema)
        base = mem_prov.get_validated_process_info()[1]
        off = wms["offsets"]
        g = wms["globals_rva"]
        vt = wms["vtables_rva"]

        # Sostituisce vtable CJominiMap con vtable CMap reale e mette width/height=0 su jmap ma 256x256 in mapgen
        jmap_ptr = struct.unpack("<Q", mem[base + int(g["g_JominiMap"], 16)])[0]
        struct.pack_into("<Q", mem[jmap_ptr], 0, base + int(vt["CMap"], 16))
        struct.pack_into("<ii", mem[jmap_ptr], int(off["jmap_width"], 16), 0, 0)
        mgen_ptr = struct.unpack_from("<Q", mem[jmap_ptr], int(off["jmap_generator_ptr"], 16))[0]
        if len(mem[mgen_ptr]) < 0x60:
            ext = bytearray(0x60)
            ext[: len(mem[mgen_ptr])] = mem[mgen_ptr]
            mem[mgen_ptr] = ext
        struct.pack_into("<ii", mem[mgen_ptr], int(off.get("mapgen_width", "0x50"), 16), 256, 256)

        ws_reader = WorldStateReader(mem_prov)
        try:
            ws = ws_reader.read_camera_province()
            self.assertTrue(ws.in_game)
            self.assertEqual(ws.province_id, 12)
            self.assertEqual(ws.province_key, "b_roma")
            self.assertEqual(ws.error_reason, "")
        finally:
            ws_reader.close()

        # Verifica diagnostica con world_state.error_reason
        with tempfile.TemporaryDirectory() as tmp:
            fake_snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080)
            ctrl = AccessibilityController(
                FakeProvider(fake_snap),
                FakeExecutor(),
                SpeechPipeline(FakeSpeechSink()),
                world_reader=_FakeWorldReaderWithError(),
            )
            res = ctrl.capture_diagnostic_snapshot(tmp)
            payload = json.loads(Path(res.file_path).read_text(encoding="utf-8"))
            self.assertEqual(payload["live_context"]["world_state"]["error_reason"], "Griglia mappa non disponibile.")

    def test_datacontext_0ms_decodes_trade_goods_buildings_districts_and_wrappers(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        dcs = schema["datacontext_schema"]
        dc_off = dcs["offsets"]
        gdo_vt = dcs["gdo_vtables_rva"]
        ent_off = dcs["entity_offsets"]
        pools = dcs["entity_pools_rva"]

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

        def mk_gdo(vt_key: str, key_str: str) -> int:
            ga = be.alloc(0x60)
            gb = be._mem[ga]
            struct.pack_into("<Q", gb, 0, base + int(gdo_vt[vt_key], 16))
            pack_s(gb, int(ent_off["gdo_key_stdstr"], 16), key_str)
            struct.pack_into("<I", gb, int(ent_off["gdo_magic"], 16), int(ent_off["gdo_magic_val"], 16))
            return ga

        tg_grain = mk_gdo("STradeGoodType", "grain")
        tg_wine = mk_gdo("STradeGoodType", "wine")
        tg_cat = mk_gdo("STradeGoodCategoryType", "luxury_goods")
        btype_cast = mk_gdo("CBuildingType", "castle_02")
        btype_farm = mk_gdo("CBuildingType", "farm_fields_01")
        dtype_city = mk_gdo("CDistrictType", "urban_district")

        bldg_ptr = be.alloc(0x500)
        bldg_buf = be._mem[bldg_ptr]
        struct.pack_into("<Q", bldg_buf, 0, base + int(gdo_vt["CBuilding"], 16))
        struct.pack_into("<II", bldg_buf, int(ent_off["building_id_off"], 16), 0x01000077, int(ent_off["building_magic_val"], 16))
        struct.pack_into("<Q", bldg_buf, int(ent_off["building_type_ptr"], 16), btype_cast)

        pool_a = be.alloc(0x40)
        tbl_a = be.alloc(256 * 16)
        be.write_at(base + int(pools["g_BuildingPool"], 16), struct.pack("<Q", pool_a))
        struct.pack_into("<Q", be._mem[pool_a], 0x20, tbl_a)
        struct.pack_into("<I", be._mem[pool_a], 0x2C, 256)
        struct.pack_into("<IIQ", be._mem[tbl_a], 0x77 * 16, 0x01000077, 0, bldg_ptr)

        dist_ptr = be.alloc(0x60)
        dist_buf = be._mem[dist_ptr]
        struct.pack_into("<Q", dist_buf, 0, base + int(gdo_vt["CDistrict"], 16))
        struct.pack_into("<II", dist_buf, int(ent_off["district_id_off"], 16), 0x01000088, int(ent_off["district_magic_val"], 16))
        struct.pack_into("<Q", dist_buf, int(ent_off["district_type_ptr"], 16), dtype_city)

        prod_w = be.alloc(0x20)
        be.write_u64(prod_w, int(ent_off["gui_production_item_good_ptr"], 16), tg_grain)

        tm_good_w = be.alloc(0x20)
        be.write_u64(tm_good_w, int(ent_off["trade_market_good_type_ptr"], 16), tg_wine)

        tm_rneed_w = be.alloc(0x40)
        be.write_u64(tm_rneed_w, int(ent_off["trade_market_realm_need_good_ptr"], 16), 0)
        be.write_u64(tm_rneed_w, int(ent_off["trade_market_realm_need_cat_ptr"], 16), tg_cat)

        gbldg_w = be.alloc(0x30)
        be.write_u64(gbldg_w, int(ent_off["gui_building_item_building_ptr"], 16), bldg_ptr)

        gdist_w = be.alloc(0x20)
        be.write_u64(gdist_w, int(ent_off["gui_district_item_district_ptr"], 16), dist_ptr)

        pot_dist_w = be.alloc(0x400)
        be.write_u64(pot_dist_w, int(ent_off["gui_potential_district_type_ptr"], 16), dtype_city)

        track_w = be.alloc(0x4B0)
        be.write_u64(track_w, int(ent_off["gui_track_item_current_ptr"], 16), btype_farm)

        tidx = {tn: i for i, tn in enumerate(type_names)}

        def mk_dc_dh(tname: str, raw_ptr: int, handle_id: int = 0) -> int:
            dha = be.alloc(0xD0)
            cs = int(dc_off["ctx_stride"], 16)
            ca = be.alloc(cs)
            be.write_u64(ca, int(dc_off["ctx_raw_ptr"], 16), raw_ptr)
            be.write_u64(ca, int(dc_off["ctx_type_id"], 16), tidx[tname])
            if handle_id:
                fa = be.alloc(0x30)
                be.write_u32(fa, int(dc_off["ctx_func_handle_off"], 16), handle_id)
                be.write_u64(ca, int(dc_off["ctx_func_impl_ptr"], 16), fa)
                be.write_u32(ca, int(dc_off["ctx_var_idx"], 16), 2)
            be.write_u64(dha, int(dc_off["dh_ctx_arr"], 16), ca)
            be.write_u32(dha, int(dc_off["dh_ctx_cnt"], 16), 1)
            return dha

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        panel = mk_w("CPdxGuiWindow", "trade_market_window", x=20, y=20, w=900, h=700)
        btns = [
            mk_w("CPdxGuiPushButton", "b_prod", x=10, y=20, w=140, h=30, dh_ptr=mk_dc_dh("GUIProductionItem", prod_w)),
            mk_w("CPdxGuiPushButton", "b_tmg", x=10, y=60, w=140, h=30, dh_ptr=mk_dc_dh("TradeMarketGood", tm_good_w)),
            mk_w("CPdxGuiPushButton", "b_tmrn", x=10, y=100, w=140, h=30, dh_ptr=mk_dc_dh("TradeMarketRealmNeed", tm_rneed_w)),
            mk_w("CPdxGuiPushButton", "b_bldg_pool", x=10, y=140, w=140, h=30, dh_ptr=mk_dc_dh("Building", 0, 0x01000077)),
            mk_w("CPdxGuiPushButton", "b_gbldg", x=10, y=180, w=140, h=30, dh_ptr=mk_dc_dh("GUIBuildingItem", gbldg_w)),
            mk_w("CPdxGuiPushButton", "b_gdist", x=10, y=220, w=140, h=30, dh_ptr=mk_dc_dh("GUIDistrictItem", gdist_w)),
            mk_w("CPdxGuiPushButton", "b_potdist", x=10, y=260, w=140, h=30, dh_ptr=mk_dc_dh("GUIPotentialDistrictItem", pot_dist_w)),
            mk_w("CPdxGuiPushButton", "b_track", x=10, y=300, w=140, h=30, dh_ptr=mk_dc_dh("GUITrackItem", track_w)),
        ]
        link(panel, btns)
        link(win_layer, [panel])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, schema_path=DEFAULT_SCHEMA_PATH, hwnd_getter=lambda: 0)
        try:
            prov.read_snapshot(include_map_pins=False)
            raw_c = next(c for c in prov.last_raw_containers() if c.root_name == "trade_market_window")
            by_n = {n.name: n.label for n in raw_c.nodes}
            self.assertEqual(by_n["b_prod"], "Grain")
            self.assertEqual(by_n["b_tmg"], "Wine")
            self.assertEqual(by_n["b_tmrn"], "Luxury Goods")
            self.assertEqual(by_n["b_bldg_pool"], "Castello II")
            self.assertEqual(by_n["b_gbldg"], "Castello II")
            self.assertEqual(by_n["b_gdist"], "Urban District")
            self.assertEqual(by_n["b_potdist"], "Urban District")
            self.assertEqual(by_n["b_track"], "Farm Fields 01")
        finally:
            prov.close()

    def test_gridbox_duplicate_names_indexed_and_classifiers_compatible(self) -> None:
        _schema, be, _vts, _gui_mgr, main_root, mk_w, _mgfx, _mk_tt, _mk_dh, link, _ev = _build_v150_ram_rig(
            strict_tooltip=False
        )
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        panel = mk_w("CPdxGuiWindow", "character_interaction_menu_window", x=20, y=20, w=600, h=500)
        grid = mk_w("CPdxGuiFixedGridBox", "interaction_list", x=10, y=50, w=500, h=300, flags_d0=0x20)
        uniq_hdr = mk_w("CPdxGuiWidget", "header", x=0, y=0, w=400, h=24, flags_d0=0x20)
        iw0 = mk_w("CPdxGuiWidget", "interaction_widget", x=0, y=30, w=400, h=36, flags_d0=0x20)
        b0 = mk_w("CPdxGuiPushButton", "interaction_button", x=0, y=0, w=400, h=36)
        link(b0, [mk_w("CPdxGuiTextbox", "", text="Dichiara Guerra")])
        link(iw0, [b0])
        iw1 = mk_w("CPdxGuiWidget", "interaction_widget", x=0, y=70, w=400, h=36, flags_d0=0x20)
        b1 = mk_w("CPdxGuiPushButton", "interaction_button", x=0, y=0, w=400, h=36)
        link(b1, [mk_w("CPdxGuiTextbox", "", text="Offri Vassallaggio")])
        link(iw1, [b1])
        link(grid, [uniq_hdr, iw0, iw1])
        link(panel, [grid])
        link(win_layer, [panel])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot(include_map_pins=False)
            raw_c = next(c for c in prov.last_raw_containers() if c.root_name == "character_interaction_menu_window")
            paths = [n.path for n in raw_c.nodes if n.name == "interaction_button"]
            self.assertTrue(any("/interaction_widget[1]/" in p for p in paths))
            self.assertTrue(any("/interaction_widget[2]/" in p for p in paths))
            scr = next(s for s in snap.screens if s.screen_key == "character_interaction_menu_window")
            labels = [w.label for z in scr.zones for w in z.items]
            self.assertIn("Dichiara Guerra", labels)
            self.assertIn("Offri Vassallaggio", labels)
        finally:
            prov.close()

        # Verifica matcher compatibili per segmented_control[ e title_button[
        r_nodes = (
            RawNode(1, "setting_title", "CPdxGuiTextbox", WidgetKind.LABEL, "Audio", path="/jomini_settings_window/grouping_gridbox/setting_item/setting_title", sort_y=10.0, sort_x=20.0),
            RawNode(2, "opt_a", "CPdxGuiPushButton", WidgetKind.BUTTON, "Stereo", interactive=True, selected=True, client_point=ScreenPoint(120, 40), width=80, height=28, path="/jomini_settings_window/grouping_gridbox/setting_item/segmented_control[0]/opt_a", sort_y=10.0, sort_x=120.0),
        )
        rules_scrs, _, _ = classify_containers((RawContainer(10, "windows_layer", "jomini_settings_window", r_nodes),))
        self.assertIn("Audio", rules_scrs[0].zones[0].items[0].label)

        ft_nodes = (
            RawNode(1, "title_button", "CPdxGuiButtonGroup", WidgetKind.BUTTON, "Ducato di Spoleto", interactive=True, client_point=ScreenPoint(200, 80), width=300, height=34, path="/find_title_view/results/title_button[0]/title_button", sort_y=80.0, sort_x=50.0),
            RawNode(2, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Opzione 1", interactive=True, client_point=ScreenPoint(210, 80), width=40, height=34, path="/find_title_view/results/title_button[0]/CPdxGuiButtonGroup", sort_y=80.0, sort_x=60.0),
        )
        ft_scrs, _, _ = classify_containers((RawContainer(11, "windows_layer", "find_title_view", ft_nodes),))
        res_labels = [w.label for w in ft_scrs[0].zones[0].items]
        self.assertTrue(any("Ducato di Spoleto" in lbl for lbl in res_labels))
        self.assertFalse(any(lbl == "Opzione 1" for lbl in res_labels))

    def test_two_level_mouse_parking_manual_command_and_adaptive_timer(self) -> None:
        stub_mods: dict[str, object] = {}
        for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler"):
            stub_mods[mn] = types.ModuleType(mn)
        stub_mods["appModuleHandler"].AppModule = object  # type: ignore[attr-defined]
        stub_mods["NVDAObjects"].NVDAObject = object  # type: ignore[attr-defined]
        stub_mods["logHandler"].log = types.SimpleNamespace(  # type: ignore[attr-defined]
            info=lambda *a, **k: None,
            warning=lambda *a, **k: None,
            error=lambda *a, **k: None,
        )
        stub_mods["scriptHandler"].script = lambda **kw: (lambda fn: fn)  # type: ignore[attr-defined]

        with mock.patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            from appModules.ck3 import POLL_INTERVAL_MS, AppModule

            dummy = AppModule.__new__(AppModule)
            dummy._current_poll_interval_ms = POLL_INTERVAL_MS
            dummy._fast_poll_streak = 0
            slow_iv = AppModule._update_adaptive_poll_interval(dummy, 180.0)
            self.assertEqual(slow_iv, 450)
            for _ in range(4):
                self.assertEqual(AppModule._update_adaptive_poll_interval(dummy, 30.0), 450)
            self.assertEqual(AppModule._update_adaptive_poll_interval(dummy, 30.0), POLL_INTERVAL_MS)

        from appModules.ck3_platform import action_executor as ae_mod

        with mock.patch.object(ae_mod, "_U32") as fake_u32:
            def _win_rect(_hwnd, ptr):
                obj = ptr._obj
                obj.left, obj.top, obj.right, obj.bottom = 100, 80, 1700, 980
                return 1

            def _cli_rect(_hwnd, ptr):
                obj = ptr._obj
                obj.left, obj.top, obj.right, obj.bottom = 0, 0, 1584, 860
                return 1

            def _c2s(_hwnd, ptr):
                pt = ptr._obj
                pt.x += 108
                pt.y += 112
                return 1

            fake_u32.IsWindow.return_value = 1
            fake_u32.IsIconic.return_value = 0
            fake_u32.GetWindowRect.side_effect = _win_rect
            fake_u32.GetClientRect.side_effect = _cli_rect
            fake_u32.ClientToScreen.side_effect = _c2s
            pt_win = Win32ActionExecutor._compute_offscreen_park_screen_point(0x1234)
            self.assertIsNotNone(pt_win)
            self.assertEqual((pt_win.x, pt_win.y), (900.0, 96.0))

            def _fs_win_rect(_hwnd, ptr):
                obj = ptr._obj
                obj.left, obj.top, obj.right, obj.bottom = 0, 0, 1920, 1080
                return 1

            def _fs_cli_rect(_hwnd, ptr):
                obj = ptr._obj
                obj.left, obj.top, obj.right, obj.bottom = 0, 0, 1920, 1080
                return 1

            def _fs_c2s(_hwnd, _ptr):
                return 1

            fake_u32.GetWindowRect.side_effect = _fs_win_rect
            fake_u32.GetClientRect.side_effect = _fs_cli_rect
            fake_u32.ClientToScreen.side_effect = _fs_c2s
            fake_u32.MonitorFromWindow.return_value = 1
            fake_u32.GetMonitorInfoW.return_value = 1
            fake_u32.GetSystemMetrics.side_effect = lambda m: {76: 0, 77: 0, 78: 3840, 79: 1080}.get(m, 0)
            pt_multi = Win32ActionExecutor._compute_offscreen_park_screen_point(0x1234)
            self.assertIsNotNone(pt_multi)
            self.assertEqual((pt_multi.x, pt_multi.y), (1936.0, 540.0))

            fake_u32.GetSystemMetrics.side_effect = lambda m: {76: 0, 77: 0, 78: 1920, 79: 1080}.get(m, 0)
            self.assertIsNone(Win32ActionExecutor._compute_offscreen_park_screen_point(0x1234))

            exe = Win32ActionExecutor(hwnd_getter=lambda: 0x1234, viewport_getter=lambda: (1920, 1080), async_mode=False)
            exe._send_mouse = mock.MagicMock(return_value=1)  # type: ignore[method-assign]
            fake_u32.GetWindowRect.side_effect = _win_rect
            fake_u32.GetClientRect.side_effect = _cli_rect
            fake_u32.ClientToScreen.side_effect = _c2s
            self.assertFalse(exe.park_cursor(force=False))
            self.assertTrue(exe.park_cursor(force=True))
            self.assertTrue(any(c.args[1] == WM_MOUSELEAVE for c in fake_u32.PostMessageW.call_args_list))

            # Finestra minimizzata o con client area nulla -> non sposta il cursore neppure al Livello 2
            fake_u32.SetCursorPos.reset_mock()
            fake_u32.IsIconic.return_value = 1
            self.assertIsNone(Win32ActionExecutor._compute_offscreen_park_screen_point(0x1234))
            exe._park_cursor_locked(0x1234)
            fake_u32.SetCursorPos.assert_not_called()

            fake_u32.IsIconic.return_value = 0

            def _zero_cli(_hwnd, ptr):
                obj = ptr._obj
                obj.left, obj.top, obj.right, obj.bottom = 0, 0, 0, 0
                return 1

            fake_u32.GetClientRect.side_effect = _zero_cli
            exe._park_cursor_locked(0x1234)
            fake_u32.SetCursorPos.assert_not_called()

            # Stale park_cursor annullato da _motion_seq successivo (race vs hover_for_tooltip)
            fake_u32.GetClientRect.side_effect = _cli_rect
            dispatched: list[object] = []
            exe._dispatch_worker = dispatched.append  # type: ignore[method-assign]
            exe._cursor_dirty_from_hover = True
            self.assertTrue(exe.park_cursor(force=True))
            exe._bump_motion_seq()
            dispatched[-1]()  # type: ignore[misc]
            fake_u32.SetCursorPos.assert_not_called()
            self.assertTrue(exe._cursor_dirty_from_hover)
            exe.close()

        from appModules.ck3_core.models import ScreenDialog, ScreenZone, WidgetNode

        pin_node = WidgetNode(
            999,
            "pin_roma",
            "CPdxGuiWidget",
            WidgetKind.BUTTON,
            "Provincia: Roma",
            client_point=ScreenPoint(500.0, 500.0),
            width=40.0,
            height=40.0,
            zone_key="map_radar",
        )
        hud_node = WidgetNode(
            998,
            "btn_ok",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "OK",
            client_point=ScreenPoint(40.0, 40.0),
            width=80.0,
            height=30.0,
        )
        scr_real = ScreenDialog(10, "character_window", "Personaggio", False, (ScreenZone("main", "Info", (hud_node,)),))
        snap_radar = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, map_pins=(pin_node,))
        snap_win = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_real,))
        snap_empty = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())

        class _MapPinTrackingProvider(FakeProvider):
            def __init__(self, s: UISnapshot) -> None:
                super().__init__(s)
                self.pins_history: list[bool] = []

            def set_map_pins_enabled(self, enabled: bool) -> None:
                self.pins_history.append(bool(enabled))

        prov = _MapPinTrackingProvider(snap_win)
        park_exe = _RecordingParkExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, park_exe, SpeechPipeline(sink))
        self.assertEqual(prov.pins_history[-1], False)

        # Auto-park alla chiusura dell'ultima finestra verso mappa libera
        ctrl.poll_once()
        park_exe.park_calls.clear()
        prov.snapshot = snap_empty
        ctrl.poll_once()
        self.assertEqual(park_exe.park_calls, [True])

        # Apertura Radar abilita map_pins; attivazione pin o chiusura riallinea map_pins=False e auto-park
        prov.snapshot = snap_radar
        self.assertTrue(ctrl.dispatch_action("toggle_map_radar"))
        self.assertTrue(ctrl._map_radar_mode)
        self.assertEqual(prov.pins_history[-1], True)
        park_exe.park_calls.clear()
        ctrl.dispatch_action("next_item")
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertFalse(ctrl._map_radar_mode)
        self.assertEqual(prov.pins_history[-1], False)
        self.assertIn(False, park_exe.park_calls)

        # Comando manuale + sospensione
        park_exe.park_calls.clear()
        self.assertTrue(ctrl.dispatch_action("park_cursor"))
        self.assertEqual(park_exe.park_calls, [True])
        self.assertIn("Cursore spostato fuori area", sink.speeches[-1][0])

        park_exe.park_calls.clear()
        ctrl.toggle_enabled()
        self.assertEqual(park_exe.park_calls, [True])

        cats = {c.key: c for c in build_global_help_categories()}
        diag_keys = [e.keys for e in cats["help_diagnostics"].entries]
        self.assertTrue(any("NVDA più Shift più P" in k for k in diag_keys))
        self.assertIn("NVDA più Shift più P", format_global_help_summary())
