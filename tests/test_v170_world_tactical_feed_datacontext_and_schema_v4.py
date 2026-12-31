# -*- coding: UTF-8 -*-
"""Comprehensive tests for CK3 Next Gen v1.7.0 (Schema v4, Tactical War RAM, Native Feed, DataContext)."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import struct
import sys
import types
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = PROJECT_ROOT / "tools"
for p in (str(ADDON_ROOT), str(TESTS_DIR), str(TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
from appModules.ck3_core.military_war_classifier import (  # noqa: E402
    build_map_radar_dialog,
    build_tactical_war_dialog,
    tactical_snapshot_to_radar_pins,
)
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.quick_navigator import build_quick_nav_model  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.tactical_map import (  # noqa: E402
    ArmySnapshot,
    CombatSnapshot,
    SiegeSnapshot,
    TacticalWorldSnapshot,
    WorldCameraSnapshot,
    decode_jomini_date,
    format_army_entry,
    format_camera_province_announcement,
    format_combat_entry,
    format_game_clock_status,
    format_jomini_date_it,
    format_siege_entry,
    format_tactical_war_overview,
    project_world_to_screen,
)
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from appModules.ck3_platform.pdxgui_structures import (  # noqa: E402
    extract_widget_datacontext,
    read_datacontext_type_names,
)
from appModules.ck3_platform.world_state_reader import WorldStateReader  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402


def _pack_std_str(mem: dict[int, bytes], buf: bytearray, off: int, text: str, heap_addr: int) -> None:
    raw = text.encode("utf-8")
    if len(raw) <= 15:
        buf[off : off + 32] = b"\x00" * 32
        buf[off : off + len(raw)] = raw
        struct.pack_into("<QQ", buf, off + 16, len(raw), 15)
    else:
        mem[heap_addr] = raw + b"\x00"
        struct.pack_into("<QQQQ", buf, off, heap_addr, 0, len(raw), max(31, len(raw)))


def _build_full_v170_ram_world(schema: dict):
    """Build a full mock memory map matching Schema v4 world/tactical/feed/datacontext."""
    mem: dict[int, bytes] = {}
    base = 0x140000000
    cursor = [0x100000]

    def _next_addr(size: int) -> int:
        addr = cursor[0]
        cursor[0] = (addr + size + 0x100) & ~0xFF
        return addr

    def _alloc(size: int) -> tuple[int, bytearray]:
        addr = _next_addr(size)
        b = bytearray(size)
        mem[addr] = b
        return addr, b

    def _alloc_std_str(text: str) -> int:
        raw = text.encode("utf-8") + b"\x00"
        addr, b = _alloc(len(raw))
        b[:] = raw
        return addr

    def _pack_s(buf: bytearray, off_s: int, text: str) -> None:
        raw = text.encode("utf-8")
        if len(raw) <= 15:
            buf[off_s : off_s + 32] = b"\x00" * 32
            buf[off_s : off_s + len(raw)] = raw
            struct.pack_into("<QQ", buf, off_s + 16, len(raw), 15)
        else:
            haddr = _alloc_std_str(text)
            struct.pack_into("<QQQQ", buf, off_s, haddr, 0, len(raw), max(31, len(raw)))

    wms = schema["world_map_schema"]
    g = wms["globals_rva"]
    vt = wms["vtables_rva"]
    off = wms["offsets"]
    mfs = schema["message_feed_schema"]
    moff = mfs["offsets"]

    def _wptr(rva_hex: str, val: int) -> None:
        mem[base + int(rva_hex, 16)] = struct.pack("<Q", val)

    def _wu32(rva_hex: str, val: int) -> None:
        mem[base + int(rva_hex, 16)] = struct.pack("<I", val)

    # Idler + IdlerGfx + Handler + Camera + ArmyWindow + FeedHandler
    idler_a, idler = _alloc(0x40)
    idler_logic_a, _ = _alloc(0x20)
    idler_gfx_a, idler_gfx = _alloc(0x100)
    handler_a, handler = _alloc(0x800)
    cam_a, cam = _alloc(0x800)
    army_win_a, army_win = _alloc(0x120)
    feed_hdr_a, feed_hdr = _alloc(0x140)

    _wptr(g["g_ActiveIdler"], idler_a)
    struct.pack_into("<Q", idler, int(off["idler_logic_ptr"], 16), idler_logic_a)
    struct.pack_into("<Q", idler, int(off["idler_gfx_ptr"], 16), idler_gfx_a)
    idler[int(off["idler_paused"], 16)] = 1
    struct.pack_into("<Q", idler_gfx, 0, base + int(vt["CIngameInterfaceIdlerGfx"], 16))
    struct.pack_into("<Q", idler_gfx, int(off["idler_handler_ptr"], 16), handler_a)

    struct.pack_into("<Q", handler, int(off["handler_army_window_ptr"], 16), army_win_a)
    struct.pack_into("<Q", handler, int(off["handler_message_feed_ptr"], 16), feed_hdr_a)
    struct.pack_into("<Q", handler, int(off["handler_camera_ptr"], 16), cam_a)

    struct.pack_into("<Q", army_win, 0, base + int(vt["CArmyWindow"], 16))
    struct.pack_into("<I", army_win, int(off["army_window_selected_unit_id"], 16), 0x01000001)

    # Camera: VP matrix maps (100, 0, 100) cleanly to viewport center (960, 540)
    struct.pack_into("<Q", cam, 0, base + int(vt["CGameCamera"], 16))
    vp = [
        0.01, 0.0, 0.0, 0.0,
        0.0, 0.0, 0.0, 0.0,
        0.0, -0.01, 0.0, 0.0,
        -1.0, 1.0, 0.5, 1.0,
    ]
    struct.pack_into("<16f", cam, int(off["camera_vp_matrix"], 16), *vp)
    struct.pack_into("<ffff", cam, int(off["camera_cur_look_x"], 16), 100.0, 0.0, 100.0, 200.0)
    struct.pack_into("<ffff", cam, int(off["camera_look_x"], 16), 100.0, 0.0, 100.0, 200.0)
    struct.pack_into("<i", cam, int(off["camera_zoom_step"], 16), 6)

    # JominiMap pixel grid (256x256)
    jmap_a, jmap = _alloc(0x280)
    mgen_a, mgen = _alloc(0x40)
    pgrid_a, pgrid = _alloc(256 * 256 * 2)
    struct.pack_into("<H", pgrid, (100 * 256 + 100) * 2, 12)
    struct.pack_into("<Q", mgen, int(off["mapgen_pixel_grid_ptr"], 16), pgrid_a)
    struct.pack_into("<Q", jmap, 0, base + int(vt["CJominiMap"], 16))
    struct.pack_into("<ii", jmap, int(off["jmap_width"], 16), 256, 256)
    struct.pack_into("<Q", jmap, int(off["jmap_generator_ptr"], 16), mgen_a)
    _wptr(g["g_JominiMap"], jmap_a)

    # GameState + Clock (15 settembre 1066)
    raw_hours = (5000 + 1066) * 8760 + (257 * 24)
    gs_a, gs = _alloc(0xC0)
    world_a, world = _alloc(0x40000)
    _wptr(g["g_GameState"], gs_a)
    struct.pack_into("<i", gs, int(off["gamestate_date_hours"], 16), raw_hours)
    struct.pack_into("<h", gs, int(off["gamestate_date_cached_year"], 16), 1066)
    struct.pack_into("<i", gs, int(off["gamestate_speed"], 16), 2)
    struct.pack_into("<Q", gs, int(off["gamestate_world_ptr"], 16), world_a)

    # Provinces (12 = Roma, 13 = Ostia)
    prov_arr_a, prov_arr = _alloc(16 * 8)
    struct.pack_into("<Q", world, int(off["world_prov_arr"], 16), prov_arr_a)
    struct.pack_into("<i", world, int(off["world_prov_cnt"], 16), 16)

    prov12_a, prov12 = _alloc(0xB80)
    tmpl12_a, tmpl12 = _alloc(0x60)
    struct.pack_into("<ii", tmpl12, int(off["prov_tmpl_world_x"], 16), 100, 100)
    _pack_s(tmpl12, int(off["prov_template_key_stdstr"], 16), "b_roma")
    struct.pack_into("<Q", prov12, int(off["prov_template_ptr"], 16), tmpl12_a)
    struct.pack_into("<I", prov12, int(off["prov_id"], 16), 12)
    struct.pack_into("<I", prov12, int(off["prov_title_id"], 16), 0x01000005)
    struct.pack_into("<i", prov12, int(off["prov_siege_id"], 16), 0x01000001)
    struct.pack_into("<i", prov12, int(off["prov_fort_level"], 16), 4)
    struct.pack_into("<I", prov12, int(off["prov_magic_off"], 16), int(off["prov_magic_val"], 16))
    struct.pack_into("<Q", prov_arr, 12 * 8, prov12_a)

    prov13_a, prov13 = _alloc(0xB80)
    tmpl13_a, tmpl13 = _alloc(0x60)
    struct.pack_into("<ii", tmpl13, int(off["prov_tmpl_world_x"], 16), 300, 300)
    _pack_s(tmpl13, int(off["prov_template_key_stdstr"], 16), "b_ostia")
    struct.pack_into("<Q", prov13, int(off["prov_template_ptr"], 16), tmpl13_a)
    struct.pack_into("<I", prov13, int(off["prov_id"], 16), 13)
    struct.pack_into("<i", prov13, int(off["prov_siege_id"], 16), -1)
    struct.pack_into("<I", prov13, int(off["prov_magic_off"], 16), int(off["prov_magic_val"], 16))
    struct.pack_into("<Q", prov_arr, 13 * 8, prov13_a)

    def _make_pool(global_key: str, entries: dict[int, int]) -> None:
        pool_addr, p = _alloc(0x40)
        table_addr, tbl = _alloc(16 * 16)
        _wptr(g[global_key], pool_addr)
        struct.pack_into("<Q", p, int(off["pool_table_ptr"], 16), table_addr)
        struct.pack_into("<I", p, int(off["pool_cap"], 16), 16)
        for handle, obj_ptr in entries.items():
            slot = handle & 0x00FFFFFF
            struct.pack_into("<IIQ", tbl, slot * 16, handle, 0, obj_ptr)

    _wu32(g["g_PlayerCharID"], 0x02000001)
    tobj_a, tobj = _alloc(0x180)
    ttmpl_a, ttmpl = _alloc(0x80)
    struct.pack_into("<i", ttmpl, int(off["title_template_tier_off"], 16), 1)
    struct.pack_into("<II", tobj, int(off["title_id_off"], 16), 0x01000005, int(off["title_magic_val"], 16))
    struct.pack_into("<Q", tobj, int(off["title_template_ptr"], 16), ttmpl_a)
    struct.pack_into("<I", tobj, int(off["title_liege_id"], 16), 0xFFFFFFFF)
    struct.pack_into("<I", tobj, int(off["title_holder_id"], 16), 0x02000001)
    _make_pool("g_TitlePool", {0x01000005: tobj_a})

    cobj_a, cobj = _alloc(0x1600)
    struct.pack_into("<II", cobj, int(off["char_id_off"], 16), 0x02000001, int(off["char_magic_val"], 16))
    _pack_s(cobj, int(off["char_first_name_stdstr"], 16), "Matilde")
    _make_pool("g_CharPool", {0x02000001: cobj_a})

    reg1_a, reg1 = _alloc(0x48)
    struct.pack_into("<II", reg1, int(off["reg_id_off"], 16), 0x01000001, int(off["reg_magic_val"], 16))
    struct.pack_into("<i", reg1, int(off["reg_soldiers_off"], 16), 1450)
    reg2_a, reg2 = _alloc(0x48)
    struct.pack_into("<II", reg2, int(off["reg_id_off"], 16), 0x01000002, int(off["reg_magic_val"], 16))
    struct.pack_into("<i", reg2, int(off["reg_soldiers_off"], 16), 550)
    _make_pool("g_ArmyRegimentPool", {0x01000001: reg1_a, 0x01000002: reg2_a})

    army1_a, army1 = _alloc(0x200)
    reg_arr_a, reg_arr = _alloc(8)
    struct.pack_into("<I", reg_arr, 0, 0x01000001)
    struct.pack_into("<I", army1, int(off["army_id_off"], 16), 0x01000001)
    struct.pack_into("<Q", army1, int(off["army_reg_arr"], 16), reg_arr_a)
    struct.pack_into("<i", army1, int(off["army_reg_cnt"], 16), 1)
    struct.pack_into("<I", army1, int(off["army_fleet_id"], 16), 0xFFFFFFFF)
    struct.pack_into("<q", army1, int(off["army_supply"], 16), 85 * 100_000)
    _pack_s(army1, int(off["army_custom_name_stdstr"], 16), "Legione Italica")
    struct.pack_into("<i", army1, int(off["army_ordinal"], 16), 0)

    army2_a, army2 = _alloc(0x200)
    reg_arr2_a, reg_arr2 = _alloc(8)
    struct.pack_into("<I", reg_arr2, 0, 0x01000002)
    struct.pack_into("<I", army2, int(off["army_id_off"], 16), 0x01000002)
    struct.pack_into("<Q", army2, int(off["army_reg_arr"], 16), reg_arr2_a)
    struct.pack_into("<i", army2, int(off["army_reg_cnt"], 16), 1)
    struct.pack_into("<I", army2, int(off["army_fleet_id"], 16), 0xFFFFFFFF)
    struct.pack_into("<q", army2, int(off["army_supply"], 16), 100 * 100_000)
    struct.pack_into("<i", army2, int(off["army_ordinal"], 16), 1)
    army2[int(off["army_is_raid"], 16)] = 1
    _make_pool("g_ArmyPool", {0x01000001: army1_a, 0x01000002: army2_a})

    path_step_a, path_step = _alloc(16)
    struct.pack_into("<i", path_step, 0, 13)
    path_arr_a, path_arr = _alloc(8)
    struct.pack_into("<Q", path_arr, 0, path_step_a)

    unit1_a, unit1 = _alloc(0x190)
    struct.pack_into("<I", unit1, int(off["unit_id_off"], 16), 0x01000001)
    struct.pack_into("<i", unit1, int(off["unit_type_off"], 16), 0)
    struct.pack_into("<Q", unit1, int(off["unit_prov_ptr"], 16), prov12_a)
    struct.pack_into("<Q", unit1, int(off["unit_path_arr"], 16), path_arr_a)
    struct.pack_into("<i", unit1, int(off["unit_path_cnt"], 16), 1)
    struct.pack_into("<q", unit1, int(off["unit_move_progress"], 16), 42_000)
    struct.pack_into("<I", unit1, int(off["unit_owner_id"], 16), 0x02000001)
    struct.pack_into("<I", unit1, int(off["unit_army_id"], 16), 0x01000001)

    unit2_a, unit2 = _alloc(0x190)
    struct.pack_into("<I", unit2, int(off["unit_id_off"], 16), 0x01000002)
    struct.pack_into("<i", unit2, int(off["unit_type_off"], 16), 0)
    struct.pack_into("<Q", unit2, int(off["unit_prov_ptr"], 16), prov13_a)
    struct.pack_into("<I", unit2, int(off["unit_owner_id"], 16), 0x02000099)
    struct.pack_into("<I", unit2, int(off["unit_army_id"], 16), 0x01000002)
    _make_pool("g_UnitPool", {0x01000001: unit1_a, 0x01000002: unit2_a})

    u_ids_a, u_ids = _alloc(8)
    struct.pack_into("<II", u_ids, 0, 0x01000001, 0x01000002)
    struct.pack_into("<Q", world, int(off["world_unit_arr"], 16), u_ids_a)
    struct.pack_into("<i", world, int(off["world_unit_cnt"], 16), 2)

    sobj_a, sobj = _alloc(0x480)
    struct.pack_into("<II", sobj, int(off["siege_id_off"], 16), 0x01000001, int(off["siege_magic_val"], 16))
    struct.pack_into("<Q", sobj, int(off["siege_prov_ptr"], 16), prov12_a)
    struct.pack_into("<q", sobj, int(off["siege_progress"], 16), 500 * 100_000)
    sobj[int(off["siege_assaulting"], 16)] = 1
    _make_pool("g_SiegePool", {0x01000001: sobj_a})
    s_ids_a, s_ids = _alloc(4)
    struct.pack_into("<I", s_ids, 0, 0x01000001)
    struct.pack_into("<Q", world, int(off["world_siege_arr"], 16), s_ids_a)
    struct.pack_into("<i", world, int(off["world_siege_cnt"], 16), 1)

    cbt_a, cbt = _alloc(0x740)
    struct.pack_into("<I", cbt, int(off["combat_id_off"], 16), 0x01000001)
    struct.pack_into("<q", cbt, int(off["combat_attacker_off"], 16) + int(off["combat_side_men_off"], 16), 1200 * 100_000)
    struct.pack_into("<q", cbt, int(off["combat_defender_off"], 16) + int(off["combat_side_men_off"], 16), 800 * 100_000)
    struct.pack_into("<i", cbt, int(off["combat_phase_off"], 16), 2)
    struct.pack_into("<Q", cbt, int(off["combat_prov_ptr"], 16), prov12_a)
    _make_pool("g_CombatPool", {0x01000001: cbt_a})
    c_ids_a, c_ids = _alloc(4)
    struct.pack_into("<I", c_ids, 0, 0x01000001)
    struct.pack_into("<Q", world, int(off["world_combat_arr"], 16), c_ids_a)
    struct.pack_into("<i", world, int(off["world_combat_cnt"], 16), 1)

    struct.pack_into("<Q", feed_hdr, 0, base + int(mfs["vtable_rva"], 16))
    feed_arr_a, feed_arr = _alloc(16)
    fi1_a, fi1 = _alloc(0x1260)
    fi2_a, fi2 = _alloc(0x1260)
    struct.pack_into("<QQ", feed_arr, 0, fi1_a, fi2_a)
    struct.pack_into("<Q", feed_hdr, int(moff["items_arr"], 16), feed_arr_a)
    struct.pack_into("<i", feed_hdr, int(moff["items_cnt"], 16), 2)

    struct.pack_into("<i", fi1, int(moff["item_date_hours"], 16), raw_hours)
    struct.pack_into("<h", fi1, int(moff["item_date_cached_year"], 16), 1066)
    _pack_s(fi1, int(moff["item_title_stdstr"], 16), "Vittoria Assedio")
    _pack_s(fi1, int(moff["item_desc_stdstr"], 16), "Hai conquistato Roma")
    fi1[int(moff["item_should_hide"], 16)] = 0
    fi1[int(moff["item_is_set_to_delete"], 16)] = 0

    struct.pack_into("<i", fi2, int(moff["item_date_hours"], 16), raw_hours)
    struct.pack_into("<h", fi2, int(moff["item_date_cached_year"], 16), 1066)
    _pack_s(fi2, int(moff["item_title_stdstr"], 16), "Messaggio Cancellato")
    _pack_s(fi2, int(moff["item_desc_stdstr"], 16), "Ignorami")
    fi2[int(moff["item_is_set_to_delete"], 16)] = 1

    class _MemProv:
        def get_validated_process_info(self):
            return 888, base, schema

        def read_process_bytes(self, addr: int, size: int) -> bytes | None:
            for baddr, buf in mem.items():
                if baddr <= addr and addr + size <= baddr + len(buf):
                    s = addr - baddr
                    return bytes(buf[s : s + size])
            return None

    return _MemProv(), mem, cam, feed_hdr_a


class _V170Executor(FakeExecutor):
    def __init__(self) -> None:
        super().__init__()
        self.find_titles: list[str] = []

    def open_find_title(self, query: str) -> bool:
        self.find_titles.append(query)
        return True


class TestV170WorldTacticalFeedDatacontextAndSchemaV4(unittest.TestCase):
    def test_schema_v4_fields_and_extract_cross_patch(self) -> None:
        import extract_pdxgui_schema as eps  # noqa: E402

        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["schema_version"], 4)
        wms = schema["world_map_schema"]
        self.assertTrue(wms["available"])
        self.assertTrue(wms["tactical_available"])
        self.assertTrue(wms["feed_available"])
        self.assertEqual(wms["warnings"], [])
        for key in ("g_UnitPool", "g_ArmyPool", "g_ArmyRegimentPool", "g_CombatPool", "g_SiegePool"):
            self.assertIn(key, wms["globals_rva"])
        for vt_name in ("CArmyWindow", "CUnitManager", "CSiegeManager", "CCombatManager", "CMessageFeedHandler"):
            self.assertIn(vt_name, wms["vtables_rva"])

        mfs = schema["message_feed_schema"]
        self.assertTrue(mfs["available"])
        self.assertEqual(mfs["vtable_rva"], wms["vtables_rva"]["CMessageFeedHandler"])
        dcs = schema["datacontext_schema"]
        self.assertTrue(dcs["available"])
        self.assertIn("g_DataContextTypeNames_arr", dcs["globals_rva"])
        self.assertIn("g_DataContextTypeNames_cnt", dcs["globals_rva"])

        # Direct cross-patch extraction verification against ck3.exe if installed
        ck3_dir = eps._resolve_default_ck3_dir()
        exe_path = ck3_dir / "binaries" / "ck3.exe"
        if exe_path.exists():
            pe = eps.PeImageInfo(exe_path.read_bytes())
            # Verify rva_to_off refuses BSS (virtual offset past rsize)
            data_sec = pe.get_section(".data")
            assert data_sec is not None
            if data_sec["vsize"] > data_sec["rsize"]:
                self.assertIsNone(pe.rva_to_off(data_sec["vrva"] + data_sec["rsize"] + 0x10))
            ex_world = eps.extract_world_map_schema(pe)
            ex_feed = eps.extract_message_feed_schema(ex_world)
            ex_dc = eps.extract_datacontext_schema(pe)
            self.assertEqual(ex_world["globals_rva"], wms["globals_rva"])
            self.assertEqual(ex_feed["vtable_rva"], mfs["vtable_rva"])
            self.assertEqual(ex_dc["globals_rva"], dcs["globals_rva"])

    def test_jomini_date_and_world_to_screen_projection(self) -> None:
        raw_h = (5000 + 1066) * 8760 + (257 * 24)
        self.assertEqual(decode_jomini_date(raw_h, 1066), (1066, 9, 15))
        self.assertEqual(format_jomini_date_it(1066, 9, 15), "15 settembre 1066")
        self.assertEqual(decode_jomini_date(5000 * 8760 + 867 * 8760, -1), (867, 1, 1))
        self.assertEqual(decode_jomini_date(-5, -1), (0, 0, 0))
        self.assertEqual(format_game_clock_status("15 settembre 1066", True, 3), "15 settembre 1066, in pausa")
        self.assertEqual(format_game_clock_status("15 settembre 1066", False, 4), "15 settembre 1066, velocità 4")

        vp = (
            0.01, 0.0, 0.0, 0.0,
            0.0, 0.0, 0.0, 0.0,
            0.0, -0.01, 0.0, 0.0,
            -1.0, 1.0, 0.5, 1.0,
        )
        pt_center = project_world_to_screen(vp, 100.0, 0.0, 100.0, 1920, 1080)
        assert pt_center is not None
        self.assertAlmostEqual(pt_center[0], 960.0)
        self.assertAlmostEqual(pt_center[1], 540.0)
        # Behind camera (cw <= 0.001), out of viewport, NaN/Inf in coords & matrix, invalid shapes
        vp_behind = (
            1.0, 0.0, 0.0, 0.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, -1.0,
            0.0, 0.0, 0.0, 0.5,
        )
        self.assertIsNone(project_world_to_screen(vp_behind, 0.0, 0.0, 2.0, 1920, 1080))  # cw = -1.5 <= 0.001
        self.assertIsNone(project_world_to_screen(vp, 500.0, 0.0, 100.0, 1920, 1080))
        self.assertIsNone(project_world_to_screen(vp, math.nan, 0.0, 100.0, 1920, 1080))
        self.assertIsNone(project_world_to_screen((math.nan,) + vp[1:], 100.0, 0.0, 100.0, 1920, 1080))
        self.assertIsNone(project_world_to_screen((1.0,) * 15, 0.0, 0.0, 0.0, 1920, 1080))
        self.assertIsNone(project_world_to_screen(vp, 100.0, 0.0, 100.0, 0, 1080))

    def test_world_state_reader_clock_camera_motion_tactical_and_native_feed(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        mprov, mem, cam, feed_hdr_a = _build_full_v170_ram_world(schema)
        off = schema["world_map_schema"]["offsets"]
        moff = schema["message_feed_schema"]["offsets"]
        wr = WorldStateReader(mprov)

        # Camera settled vs moving
        self.assertFalse(wr.is_camera_moving())
        struct.pack_into("<ffff", cam, int(off["camera_look_x"], 16), 200.0, 0.0, 100.0, 200.0)
        self.assertTrue(wr.is_camera_moving())
        struct.pack_into("<ffff", cam, int(off["camera_look_x"], 16), 100.0, 0.0, 100.0, 200.0)

        # Clock + Camera Province
        self.assertEqual(wr.read_game_clock(), ("15 settembre 1066", True, 3))
        cam_snap = wr.read_camera_province()
        self.assertTrue(cam_snap.in_game)
        self.assertEqual(cam_snap.selected_army_name, "Legione Italica")
        self.assertEqual(cam_snap.selected_army_soldiers, 1450)
        self.assertEqual(cam_snap.siege_progress_pct, 50)
        self.assertTrue(cam_snap.siege_assaulting)
        msg_cam = format_camera_province_announcement(cam_snap, MapAtlas())
        self.assertIn("sotto assedio al 50 percento, assalto in corso", msg_cam)
        self.assertIn("armata selezionata: Legione Italica (1450 soldati)", msg_cam)
        self.assertIn("15 settembre 1066, in pausa", msg_cam)

        # Native feed filters deleted + should_hide items, uses cache on repeat, returns () on cnt==0
        feed = wr.read_native_message_feed()
        self.assertEqual(feed, ("Vittoria Assedio: Hai conquistato Roma (15 settembre 1066)",))
        self.assertEqual(wr.read_native_message_feed(), feed)
        fi1_ptr = struct.unpack_from("<Q", mem[struct.unpack_from("<Q", mem[feed_hdr_a], int(moff["items_arr"], 16))[0]], 0)[0]
        mem[fi1_ptr][int(moff["item_should_hide"], 16)] = 1
        wr.invalidate_cache()
        self.assertEqual(wr.read_native_message_feed(), ())
        mem[fi1_ptr][int(moff["item_should_hide"], 16)] = 0
        struct.pack_into("<i", mem[feed_hdr_a], int(moff["items_cnt"], 16), 0)
        wr.invalidate_cache()
        self.assertEqual(wr.read_native_message_feed(), ())
        struct.pack_into("<i", mem[feed_hdr_a], int(moff["items_cnt"], 16), 2)
        wr.invalidate_cache()

        # Vtable mismatch on feed handler fails closed -> None
        orig_feed_vt = struct.unpack_from("<Q", mem[feed_hdr_a], 0)[0]
        struct.pack_into("<Q", mem[feed_hdr_a], 0, 0xDEADBEEF)
        self.assertIsNone(wr.read_native_message_feed())
        struct.pack_into("<Q", mem[feed_hdr_a], 0, orig_feed_vt)
        wr.invalidate_cache()

        # Tactical world snapshot
        tw = wr.read_tactical_world()
        self.assertTrue(tw.in_game)
        self.assertEqual(len(tw.armies), 2)
        self.assertEqual(tw.armies[0].name, "Legione Italica")
        self.assertTrue(tw.armies[0].is_selected)
        self.assertTrue(tw.armies[0].is_player)
        self.assertEqual(tw.armies[0].soldiers, 1450)
        self.assertEqual(tw.armies[0].move_progress_pct, 42)
        self.assertEqual(tw.armies[0].supply_pct, 85)
        self.assertFalse(tw.armies[1].is_player)
        self.assertTrue(tw.armies[1].is_raiding)
        self.assertEqual(len(tw.sieges), 1)
        self.assertEqual(tw.sieges[0].progress_pct, 50)
        self.assertEqual(len(tw.combats), 1)
        self.assertEqual(tw.combats[0].attacker_men, 1200)
        self.assertEqual(tw.combats[0].defender_men, 800)
        self.assertTrue(tw.combats[0].is_pursuit)
        self.assertIn("Legione Italica", format_army_entry(tw.armies[0], MapAtlas()))
        self.assertIn("Assedio a", format_siege_entry(tw.sieges[0], MapAtlas()))
        self.assertIn("fase inseguimento", format_combat_entry(tw.combats[0], MapAtlas()))
        self.assertIn("1 tue armate (1450 soldati)", format_tactical_war_overview(tw, MapAtlas()))

    def test_datacontext_extraction_var_idx_0_1_and_2_3_with_fail_closed_guard(self) -> None:
        schema, be, _vts, _gm, main_root, mk_w, _mg, _mt, _mdh, link, _ext = _build_v150_ram_rig()
        base = be.exe_base
        dcs = schema["datacontext_schema"]
        wms = schema["world_map_schema"]
        off = wms["offsets"]

        # Allocate g_DataContextTypeNames_arr at high non-overlapping addresses: ["_null_type_", "Character", "Province", "Army"]
        dc_arr_addr = 0x900000
        dc_buf = bytearray(4 * 0x20)
        _pack_std_str(be._mem, dc_buf, 0x00, "_null_type_", 0x901000)
        _pack_std_str(be._mem, dc_buf, 0x20, "Character", 0x901100)
        _pack_std_str(be._mem, dc_buf, 0x40, "Province", 0x901200)
        _pack_std_str(be._mem, dc_buf, 0x60, "Army", 0x901300)
        be._mem[dc_arr_addr] = dc_buf
        be._mem[base + int(dcs["globals_rva"]["g_DataContextTypeNames_arr"], 16)] = struct.pack("<Q", dc_arr_addr)
        be._mem[base + int(dcs["globals_rva"]["g_DataContextTypeNames_cnt"], 16)] = struct.pack("<i", 4)

        # g_CharPool with handle 0x02000001 -> "Matilde", and raw_ptr Character -> "Alberto"
        cobj = bytearray(0x1600)
        struct.pack_into("<II", cobj, int(off["char_id_off"], 16), 0x02000001, int(off["char_magic_val"], 16))
        _pack_std_str(be._mem, cobj, int(off["char_first_name_stdstr"], 16), "Matilde", 0x902000)
        be._mem[0x904000] = cobj
        ctbl = bytearray(16 * 16)
        struct.pack_into("<IIQ", ctbl, 1 * 16, 0x02000001, 0, 0x904000)
        be._mem[0x906000] = ctbl
        cpool = bytearray(0x40)
        struct.pack_into("<Q", cpool, int(off["pool_table_ptr"], 16), 0x906000)
        struct.pack_into("<I", cpool, int(off["pool_cap"], 16), 16)
        be._mem[0x907000] = cpool
        be._mem[base + int(wms["globals_rva"]["g_CharPool"], 16)] = struct.pack("<Q", 0x907000)

        cobj_raw = bytearray(0x1600)
        struct.pack_into("<II", cobj_raw, int(off["char_id_off"], 16), 0x02000002, int(off["char_magic_val"], 16))
        _pack_std_str(be._mem, cobj_raw, int(off["char_first_name_stdstr"], 16), "Alberto", 0x902500)
        be._mem[0x920000] = cobj_raw

        # Province raw ptr (var_idx=1) -> "b_firenze"
        prov_obj = bytearray(0xB80)
        tmpl = bytearray(0x60)
        _pack_std_str(be._mem, tmpl, int(off["prov_template_key_stdstr"], 16), "b_firenze", 0x908000)
        be._mem[0x909000] = tmpl
        struct.pack_into("<Q", prov_obj, int(off["prov_template_ptr"], 16), 0x909000)
        struct.pack_into("<I", prov_obj, int(off["prov_magic_off"], 16), int(off["prov_magic_val"], 16))
        be._mem[0x90A000] = prov_obj

        # Army handle (var_idx=3 -> "Armata 3") + Army raw_ptr (var_idx=0 with CArmy vtable -> "Guardia Ducale")
        aobj_pool = bytearray(0x200)
        struct.pack_into("<I", aobj_pool, int(off["army_id_off"], 16), 0x01000007)
        struct.pack_into("<i", aobj_pool, int(off["army_ordinal"], 16), 2)
        be._mem[0x90B000] = aobj_pool
        atbl = bytearray(16 * 16)
        struct.pack_into("<IIQ", atbl, 7 * 16, 0x01000007, 0, 0x90B000)
        be._mem[0x90B400] = atbl
        apool = bytearray(0x40)
        struct.pack_into("<Q", apool, int(off["pool_table_ptr"], 16), 0x90B400)
        struct.pack_into("<I", apool, int(off["pool_cap"], 16), 16)
        be._mem[0x90B600] = apool
        be._mem[base + int(wms["globals_rva"]["g_ArmyPool"], 16)] = struct.pack("<Q", 0x90B600)

        aobj_raw = bytearray(0x200)
        struct.pack_into("<Q", aobj_raw, 0, base + int(wms["vtables_rva"]["CArmy"], 16))
        _pack_std_str(be._mem, aobj_raw, int(off["army_custom_name_stdstr"], 16), "Guardia Ducale", 0x90B900)
        be._mem[0x90C000] = aobj_raw

        def _attach_ctx(wptr: int, ctx_addr: int, dh_addr: int, fimpl_addr: int | None, *, var_idx: int, type_id: int, val: int) -> None:
            dh = bytearray(0xC0)
            ctx = bytearray(0x50)
            if var_idx in (2, 3) and fimpl_addr is not None:
                fimpl = bytearray(0x20)
                struct.pack_into("<I", fimpl, 0x18, val)
                be._mem[fimpl_addr] = fimpl
                struct.pack_into("<Q", ctx, 0x38, fimpl_addr)
            else:
                struct.pack_into("<Q", ctx, 0x00, val)
            struct.pack_into("<b", ctx, 0x40, var_idx)
            struct.pack_into("<i", ctx, 0x48, type_id)
            be._mem[ctx_addr] = ctx
            struct.pack_into("<Q", dh, 0xA8, ctx_addr)
            struct.pack_into("<i", dh, 0xB4, 1)
            be._mem[dh_addr] = dh
            struct.pack_into("<Q", be._mem[wptr], 0xE0, dh_addr)

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        win = mk_w("CPdxGuiWindow", "military_view", x=100, y=100, w=800, h=600)
        pbtn = mk_w("CGuiPortraitButton", "char_portrait", x=20, y=20, w=80, h=80)
        craw_btn = mk_w("CGuiPortraitButton", "char_raw", x=120, y=20, w=80, h=80)
        ebtn = mk_w("CPdxGuiPushButton", "prov_btn", x=20, y=120, w=140, h=40)
        apool_btn = mk_w("CPdxGuiPushButton", "army_pool_btn", x=20, y=180, w=140, h=40)
        araw_btn = mk_w("CPdxGuiPushButton", "army_raw_btn", x=20, y=240, w=140, h=40)

        _attach_ctx(pbtn, 0x911000, 0x912000, 0x910000, var_idx=2, type_id=1, val=0x02000001)
        _attach_ctx(craw_btn, 0x911400, 0x912400, None, var_idx=0, type_id=1, val=0x920000)
        _attach_ctx(ebtn, 0x913000, 0x914000, None, var_idx=1, type_id=2, val=0x90A000)
        _attach_ctx(apool_btn, 0x915000, 0x916000, 0x917000, var_idx=3, type_id=3, val=0x01000007)
        _attach_ctx(araw_btn, 0x918000, 0x919000, None, var_idx=0, type_id=3, val=0x90C000)

        link(main_root, [win_layer])
        link(win_layer, [win])
        link(win, [pbtn, craw_btn, ebtn, apool_btn, araw_btn])

        prov = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be)
        snap = prov.read_snapshot(include_labels=False)
        scr = snap.find_screen("military_view")
        assert scr is not None
        labels = [w.label for w in scr.all_items]
        self.assertIn("Matilde", labels)
        self.assertIn("Alberto", labels)
        self.assertIn("Firenze", labels)
        self.assertIn("Armata 3", labels)
        self.assertIn("Guardia Ducale", labels)

        # Duplicate DataContext entities + transparent/fallback-named buttons reuse per-snapshot DC cache
        base_rpm = int(prov.get_last_perf_stats()["rpm_calls"])
        dup_p = mk_w("CGuiPortraitButton", "char_dup", x=180, y=20, w=80, h=80)
        trans_btn = mk_w("CPdxGuiPushButton", "", x=180, y=120, w=80, h=40, flags_d0=0x20)
        close_btn = mk_w("CPdxGuiPushButton", "button_close", x=280, y=120, w=40, h=40)
        _attach_ctx(dup_p, 0x911000, 0x912000, 0x910000, var_idx=2, type_id=1, val=0x02000001)
        _attach_ctx(trans_btn, 0x913000, 0x914000, None, var_idx=1, type_id=2, val=0x90A000)
        _attach_ctx(close_btn, 0x913000, 0x914000, None, var_idx=1, type_id=2, val=0x90A000)
        link(win, [pbtn, craw_btn, ebtn, apool_btn, araw_btn, dup_p, trans_btn, close_btn])
        snap_dup = prov.read_snapshot(include_labels=False)
        dup_rpm = int(prov.get_last_perf_stats()["rpm_calls"])
        self.assertLessEqual(dup_rpm - base_rpm, 18)
        self.assertGreaterEqual(len([w for w in snap_dup.find_screen("military_view").all_items if w.label == "Matilde"]), 2)
        link(win, [pbtn, craw_btn, ebtn, apool_btn, araw_btn])

        # Fail-closed on corrupt province magic & corrupt Army vtable
        struct.pack_into("<I", be._mem[0x90A000], int(off["prov_magic_off"], 16), 0xBAD00000)
        struct.pack_into("<Q", be._mem[0x90C000], 0, 0xDEADBEEF)
        names = read_datacontext_type_names(be.read_bytes, prov._read_std_str, base + int(dcs["globals_rva"]["g_DataContextTypeNames_arr"], 16), base + int(dcs["globals_rva"]["g_DataContextTypeNames_cnt"], 16))
        self.assertEqual(names, ("_null_type_", "Character", "Province", "Army"))
        self.assertEqual(extract_widget_datacontext(bytes(be._mem[pbtn]), be.read_bytes, names, prov._dc_offsets), [("Character", 0, 0x02000001)])
        snap2 = prov.read_snapshot(include_labels=False)
        scr2 = snap2.find_screen("military_view")
        assert scr2 is not None
        labels2 = [w.label for w in scr2.all_items]
        self.assertNotIn("Firenze", labels2)
        self.assertNotIn("Guardia Ducale", labels2)

        # Restart with new PID on same Windows per-boot ASLR exe_base must invalidate bind state & caches
        gui_mgr_slot = base + int(schema["gui_mgr_rva"], 16)
        orig_gui_mgr_raw = bytes(be._mem[gui_mgr_slot])
        be.pid = be.pid + 100
        be._mem[gui_mgr_slot] = struct.pack("<Q", 0)
        snap_init = prov.read_snapshot(include_labels=False)
        self.assertEqual(snap_init.status, ProviderStatus.INITIALIZING)
        self.assertEqual(prov._validated_pid, 0)
        self.assertEqual(prov._gui_mgr_ptr, 0)
        self.assertEqual(prov._dc_type_names, ())
        be._mem[gui_mgr_slot] = orig_gui_mgr_raw
        snap_rebound = prov.read_snapshot(include_labels=False)
        self.assertEqual(snap_rebound.status, ProviderStatus.READY)
        self.assertEqual(prov._validated_pid, be.pid)

    def test_executor_deterministic_wait_camera_settled(self) -> None:
        calls = 0

        def _moving_twice() -> bool:
            nonlocal calls
            calls += 1
            return calls < 3

        exe = Win32ActionExecutor(async_mode=True, camera_moving_fn=_moving_twice)
        my_seq = exe._bump_motion_seq()
        with patch("appModules.ck3_platform.action_executor.time.sleep", return_value=None):
            ok = exe._wait_camera_settled(my_seq, min_wait_s=0.05, max_wait_s=1.0, poll_s=0.01)
        self.assertTrue(ok)
        self.assertEqual(calls, 3)

        # None fallback budget & caught exception degrade safely without raising
        exe_none = Win32ActionExecutor(async_mode=True, camera_moving_fn=lambda: None)
        with patch("appModules.ck3_platform.action_executor.time.sleep", return_value=None):
            self.assertTrue(exe_none._wait_camera_settled(exe_none._bump_motion_seq(), min_wait_s=0.01, max_wait_s=0.2, poll_s=0.01))

        def _boom() -> bool:
            raise RuntimeError("transient read error")

        exe_err = Win32ActionExecutor(async_mode=True, camera_moving_fn=_boom)
        with patch("appModules.ck3_platform.action_executor.time.sleep", return_value=None):
            self.assertTrue(exe_err._wait_camera_settled(exe_err._bump_motion_seq(), min_wait_s=0.01, max_wait_s=0.2, poll_s=0.01))

        # max_wait_s expires cleanly when camera keeps moving; close() cancels immediately
        exe_stuck = Win32ActionExecutor(async_mode=True, camera_moving_fn=lambda: True)
        with patch("appModules.ck3_platform.action_executor.time.sleep", return_value=None):
            self.assertTrue(exe_stuck._wait_camera_settled(exe_stuck._bump_motion_seq(), min_wait_s=0.01, max_wait_s=0.02, poll_s=0.005))
        seq_c = exe_stuck._bump_motion_seq()
        exe_stuck.close()
        self.assertFalse(exe_stuck._wait_camera_settled(seq_c))

        # Sequence bump cancels pending wait & lobby_select_from_find_title runs full pipeline using _wait_camera_settled
        exe2 = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=True, camera_moving_fn=lambda: True)
        seq2 = exe2._bump_motion_seq()
        exe2._bump_motion_seq()
        self.assertFalse(exe2._wait_camera_settled(seq2))

        waited: list[int] = []
        clicked: list[tuple[float, float, bool]] = []
        exe_lob = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=False, camera_moving_fn=lambda: False)
        exe_lob._wait_camera_settled = lambda s: (waited.append(s) or True)  # type: ignore[method-assign]
        exe_lob._perform_click_locked = lambda cl, _sc, _hw, right_click=False: clicked.append((cl.x, cl.y, right_click))  # type: ignore[method-assign]
        t_btn = WidgetNode(1, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Roma", client_point=ScreenPoint(400.0, 300.0))
        c_btn = WidgetNode(2, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(1800.0, 50.0))
        self.assertTrue(exe_lob.lobby_select_from_find_title(t_btn, c_btn))
        self.assertEqual(len(waited), 1)
        self.assertEqual(clicked, [(400.0, 300.0, True), (1800.0, 50.0, False), (960.0, 540.0, False)])

    def test_controller_tactical_war_radar_native_feed_and_purity(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        mprov, mem, _cam, feed_hdr_a = _build_full_v170_ram_world(schema)
        wr = WorldStateReader(mprov)
        tw = wr.read_tactical_world()
        dlg = build_tactical_war_dialog(tw, 1920, 1080, MapAtlas())
        self.assertEqual(dlg.screen_key, "tactical_war_panel")
        self.assertEqual(
            [z.key for z in dlg.zones],
            ["active_wars", "war_emergencies", "tactical_armies", "tactical_sieges", "tactical_combats", "tactical_overview"],
        )
        armies_z = next(z for z in dlg.zones if z.key == "tactical_armies")
        self.assertEqual(len(armies_z.items), 1)  # neutral Armata 2 filtered out in War Command Center
        self.assertIsNotNone(armies_z.items[0].client_point)  # Roma in viewport

        extra = tactical_snapshot_to_radar_pins(tw, 1920, 1080, MapAtlas())
        self.assertEqual(len(extra), 3)
        rad = build_map_radar_dialog((), 1920, 1080, extra_pins=extra)
        self.assertGreaterEqual(len(rad.zones[0].items), 2)

        hud_scr = ScreenDialog(10, "hud_panel", "HUD", False, (ScreenZone("main", "Azioni", (WidgetNode(1, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Consiglio", client_point=ScreenPoint(10, 10)),)),), summary_text="Contessa Matilde")
        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_scr,), feed_messages=("GUI Rumore (-5)",)))
        exe = _V170Executor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), map_atlas=MapAtlas(), world_reader=wr)

        # At rest when SILENT (_live_feed_speech=False, _feed_mode=False), poll_once skips native feed RPM calls; toggle_feed_mode reads immediately
        ctrl._live_feed_speech = False
        with patch.object(wr, "read_native_message_feed", wraps=wr.read_native_message_feed) as spy_feed:
            ctrl.poll_once()
            self.assertEqual(spy_feed.call_count, 0)
            ctrl.dispatch_action("toggle_feed_mode")
            self.assertGreaterEqual(spy_feed.call_count, 1)
        self.assertEqual(ctrl._feed_history, ["Vittoria Assedio: Hai conquistato Roma (15 settembre 1066)"])
        ctrl.dispatch_action("back")
        self.assertFalse(ctrl._feed_mode)

        # With live_feed_speech enabled (cycle SILENT -> STANDARD), native feed overrides GUI noise, then falls back cleanly on None
        ctrl.toggle_live_feed_speech()
        struct.pack_into("<Q", mem[feed_hdr_a], 0, 0xDEADBEEF)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_scr,), feed_messages=("Evento GUI fallback",))
        ctrl.poll_once()
        self.assertIn("Evento GUI fallback", ctrl._feed_history)

        # Error branches when world_reader missing or not in_game
        ctrl_no_wr = AccessibilityController(prov, exe, SpeechPipeline(FakeSpeechSink()))
        ctrl_no_wr.poll_once()
        self.assertTrue(ctrl_no_wr.dispatch_action("toggle_tactical_war"))
        self.assertFalse(ctrl_no_wr._tactical_war_mode)

        # Toggle Tactical War -> QuickNavigator works on virtual panel -> in-viewport left & right click -> offscreen right-click rejected -> Enter offscreen -> Map Radar & toggle from MapExplorer
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        self.assertTrue(ctrl._tactical_war_mode)
        qn = ctrl.get_quick_nav_model()
        assert qn is not None and qn.entries
        self.assertTrue(ctrl.execute_quick_nav_choice(qn.entries[0], mode="focus_only"))

        # In-viewport Roma activate & context_click (zone 2 = tactical_armies)
        ctrl._set_cursor("tactical_war_panel", 2, 0)
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertFalse(ctrl._tactical_war_mode)
        self.assertEqual(len(exe.clicks), 1)
        self.assertFalse(exe.clicks[0][1])

        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        ctrl._set_cursor("tactical_war_panel", 2, 0)
        self.assertTrue(ctrl.dispatch_action("context_click"))
        self.assertFalse(ctrl._tactical_war_mode)
        self.assertTrue(exe.clicks[-1][1])

        # Close via Escape (back) and via second toggle
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertFalse(ctrl._tactical_war_mode)
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        self.assertFalse(ctrl._tactical_war_mode)

        # Offscreen Ostia: context_click refused cleanly, activate opens find_title
        from dataclasses import replace as _dc_replace
        tw_off = _dc_replace(
            tw,
            armies=(
                tw.armies[0],
                _dc_replace(tw.armies[1], is_player=True, relation="player"),
            ),
        )
        with patch.object(wr, "read_tactical_world", return_value=tw_off):
            self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        ctrl._set_cursor("tactical_war_panel", 2, 1)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("context_click"))
        self.assertIn("premi Invio", sink.speeches[-1][0])
        self.assertTrue(ctrl._tactical_war_mode)
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertFalse(ctrl._tactical_war_mode)
        self.assertEqual(exe.find_titles, ["Ostia"])

        # Toggle Tactical War directly from active Map Explorer + newly_opened clears virtual modes cleanly
        ctrl.dispatch_action("toggle_map_explorer")
        self.assertTrue(ctrl.map_explorer_active)
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        self.assertFalse(ctrl.map_explorer_active)
        self.assertTrue(ctrl._tactical_war_mode)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(55, "character_window", "Personaggio", False, (ScreenZone("main", "Info", (WidgetNode(2, "ok", "CPdxGuiPushButton", WidgetKind.BUTTON, "OK", client_point=ScreenPoint(10, 10)),)),)),))
        ctrl.poll_once()
        self.assertFalse(ctrl._tactical_war_mode)
        self.assertIsNone(ctrl._tactical_cache)

        # toggle_map_radar with world_reader enriches extra_pins, activate clears _radar_extra_pins, & non-READY clears modes
        self.assertTrue(ctrl.dispatch_action("toggle_map_radar"))
        self.assertTrue(ctrl._map_radar_mode)
        self.assertGreaterEqual(len(ctrl._radar_extra_pins), 1)
        ctrl.dispatch_action("next_item")
        ctrl.dispatch_action("activate")
        self.assertFalse(ctrl._map_radar_mode)
        self.assertEqual(ctrl._radar_extra_pins, ())
        self.assertTrue(ctrl.dispatch_action("toggle_map_radar"))
        self.assertGreaterEqual(len(ctrl._radar_extra_pins), 1)
        prov.snapshot = UISnapshot(status=ProviderStatus.NOT_RUNNING)
        ctrl.poll_once()
        self.assertFalse(ctrl._map_radar_mode)
        self.assertEqual(ctrl._radar_extra_pins, ())

        # Blocking modal forbids opening virtual overlays even behind hud_panel (screens[1]) & QuickNav clears stale overlay
        modal_scr = ScreenDialog(99, "character_event", "Evento Reale", True, (ScreenZone("main", "Scelte", (WidgetNode(9, "opt_a", "CPdxGuiPushButton", WidgetKind.BUTTON, "Accetta", client_point=ScreenPoint(50, 50)),)),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_scr, modal_scr))
        ctrl.poll_once()
        for act in ("toggle_tactical_war", "toggle_map_radar", "toggle_feed_mode"):
            self.assertTrue(ctrl.dispatch_action(act))
            self.assertFalse(ctrl._tactical_war_mode)
            self.assertFalse(ctrl._map_radar_mode)
            self.assertFalse(ctrl._feed_mode)
        self.assertFalse(ctrl.dispatch_action("back"))

        # QuickNav targeting real modal that appeared after poll clears active virtual mode
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        self.assertTrue(ctrl._tactical_war_mode)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(modal_scr,))
        qn_modal = ctrl.get_quick_nav_model()
        assert qn_modal is not None and qn_modal.entries
        ctrl.execute_quick_nav_choice(qn_modal.entries[0], mode="activate")
        self.assertFalse(ctrl._tactical_war_mode)

        # Restore READY empty screens for Alt+Shift+C and free-map Alt+I clock readout
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(), version_banner="OK")
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("announce_camera_province"))
        self.assertIn("battaglia in corso: 1200 contro 800 soldati", sink.speeches[-1][0])
        sink.speeches.clear()
        ctrl.dispatch_action("read_summary")
        self.assertIn("15 settembre 1066, in pausa", sink.speeches[-1][0])

        # ck3.py exposes script_toggleTacticalWar & ADDON_VERSION == 1.9.0 & pure ck3_core
        stub_mods: dict[str, object] = {}
        for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler"):
            stub_mods[mn] = types.ModuleType(mn)
        stub_mods["appModuleHandler"].AppModule = object
        stub_mods["NVDAObjects"].NVDAObject = object
        stub_mods["wx"].Dialog = object
        stub_mods["logHandler"].log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)
        stub_mods["scriptHandler"].script = lambda **_kw: (lambda fn: fn)
        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            self.assertTrue(hasattr(ck3_mod.AppModule, "script_toggleTacticalWar"))

        self.assertEqual(ADDON_VERSION, "2.0.0")
        forbidden = {"ctypes", "wx", "api", "gui", "ui", "speech", "appModuleHandler", "scriptHandler", "logHandler", "win32api", "win32gui"}
        for pyf in (ADDON_ROOT / "appModules" / "ck3_core").rglob("*.py"):
            tree = ast.parse(pyf.read_text(encoding="utf-8"), filename=str(pyf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for n in node.names:
                        self.assertNotIn(n.name.split(".")[0], forbidden, msg=f"{pyf}: {n.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden, msg=f"{pyf}: {node.module}")


if __name__ == "__main__":
    unittest.main()
