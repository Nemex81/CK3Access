# -*- coding: UTF-8 -*-
"""Tests for S8.2 — Live character age in Council and Court windows."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.gameplay_classifier import inject_age_into_label  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_v070_deferred_choice_options import FakeMemoryBackend  # noqa: E402


def _jomini_hours(year: int, month: int, day: int) -> int:
    # Reverse of decode_jomini_date (Clausewitz 5000 BC epoch)
    month_days = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    total_days = (year + 5000) * 365 + month_days[month - 1] + (day - 1)
    return total_days * 24


class TestS82CharacterAgeCouncilAndCourt(unittest.TestCase):
    def test_inject_age_formatting_and_dedup(self) -> None:
        self.assertEqual(
            inject_age_into_label("Consigliere: Maresciallo, Arzoccu, abilità 16", 34),
            "Consigliere: Maresciallo, Arzoccu, 34 anni, abilità 16",
        )
        self.assertEqual(
            inject_age_into_label("Judesa Fidula di Arborea, Cortigiana, opinione +20", 28),
            "Judesa Fidula di Arborea, 28 anni, Cortigiana, opinione +20",
        )
        self.assertEqual(
            inject_age_into_label("Posizione di Corte: Medico, Maestro Pietro, opinione +15", 52),
            "Posizione di Corte: Medico, Maestro Pietro, 52 anni, opinione +15",
        )
        # Anti-duplication guards
        self.assertEqual(inject_age_into_label("Barone Enrico, 41, Cavaliere", 41), "Barone Enrico, 41, Cavaliere")
        self.assertEqual(inject_age_into_label("Caterina, 29 anni, Moglie", 29), "Caterina, 29 anni, Moglie")
        self.assertEqual(inject_age_into_label("Arzoccu", None), "Arzoccu")
        self.assertEqual(inject_age_into_label("Arzoccu", 180), "Arzoccu")

    def test_council_and_court_age_integrated_and_vacant_skipped(self) -> None:
        base_c = "/windows_layer/council_window/CPdxGuiWidget/my_council/CPdxGuiVBoxLayout[3]/CPdxGuiHBoxLayout[0]"
        council_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Consiglio", interactive=False),
            RawNode(10, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", character_id=101, character_age=29, client_point=ScreenPoint(120, 200), path=f"{base_c}/CPdxGuiWidget[1]/councillor_portrait"),
            RawNode(11, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Moglie", interactive=False, path=f"{base_c}/CPdxGuiWidget[1]/title"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Caterina", interactive=False, path=f"{base_c}/CPdxGuiWidget[1]/name"),
            RawNode(20, "councillor_portrait_blank", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", character_id=0, character_age=None, client_point=ScreenPoint(420, 200), path=f"{base_c}/CPdxGuiWidget[2]/councillor_portrait_blank"),
            RawNode(21, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Amministratore", interactive=False, path=f"{base_c}/CPdxGuiWidget[2]/title"),
        )
        base_ct = "/windows_layer/court_window/court/character_list/characters_grid/CPdxGuiWidget[0]"
        base_cp = "/windows_layer/court_window/court_positions/court_position_items/CPdxGuiWidget[0]"
        court_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Corte", interactive=False),
            RawNode(30, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", character_id=202, character_age=37, client_point=ScreenPoint(120, 260), width=80, height=100, sort_x=120, sort_y=260, path=f"{base_ct}/p1"),
            RawNode(31, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Torbenu di Cagliari", interactive=False, sort_x=220, sort_y=260, path=f"{base_ct}/name"),
            RawNode(32, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Cortigiano", interactive=False, sort_x=220, sort_y=280, path=f"{base_ct}/desc"),
            RawNode(40, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", character_id=303, character_age=54, client_point=ScreenPoint(120, 480), width=80, height=100, sort_x=120, sort_y=480, path=f"{base_cp}/p2"),
            RawNode(41, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Medico di Corte", interactive=False, sort_x=220, sort_y=480, path=f"{base_cp}/pos"),
            RawNode(42, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Maestro Pietro", interactive=False, sort_x=220, sort_y=500, path=f"{base_cp}/holder"),
            RawNode(43, "opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "+22", interactive=False, sort_x=220, sort_y=520, path=f"{base_cp}/opinion"),
        )
        scrs, _, _ = classify_containers(
            (
                RawContainer(10, "windows_layer", "council_window", council_nodes),
                RawContainer(20, "windows_layer", "court_window", court_nodes),
            ),
            include_labels=False,
            hud_mode=False,
        )
        by_k = {s.screen_key: s for s in scrs}
        c_rows = by_k["council_window"].zones[0].items
        self.assertIn("29 anni", c_rows[0].label)
        self.assertNotIn("anni", c_rows[1].label)

        ct_labels = [w.label for w in by_k["court_window"].all_items]
        self.assertTrue(any("Torbenu di Cagliari" in lbl and "37 anni" in lbl for lbl in ct_labels))
        self.assertTrue(any("Posizione di Corte:" in lbl and "54 anni" in lbl for lbl in ct_labels))

    def test_memory_reader_age_birthday_failclosed_and_cache(self) -> None:
        schema_path = ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        base = 0x140000000
        be = FakeMemoryBackend()
        wms = schema["world_map_schema"]
        g_rva = int(wms["globals_rva"]["g_GameState"], 16)
        c_rva = int(wms["globals_rva"]["g_CharPool"], 16)
        off = wms["offsets"]
        magic = int(off["char_magic_val"], 16)

        # Allocate GameState with date 871-07-21
        gs_ptr = be.alloc(0x40)
        be.write_at(base + g_rva, struct.pack("<Q", gs_ptr))
        gs_buf = bytearray(0x40)
        struct.pack_into("<i", gs_buf, int(off["gamestate_date_hours"], 16), _jomini_hours(871, 7, 21))
        struct.pack_into("<h", gs_buf, int(off["gamestate_date_cached_year"], 16), 871)
        be.write_at(gs_ptr, bytes(gs_buf))

        # Allocate CharPool with cap=10 and 3 entries: before bday (cid=1), after bday (cid=2), bad magic (cid=3)
        tbl_ptr = be.alloc(16 * 10)
        cpool_ptr = be.alloc(0x40)
        ch_hdr = bytearray(0x40)
        struct.pack_into("<Q", ch_hdr, int(off["pool_table_ptr"], 16), tbl_ptr)
        struct.pack_into("<I", ch_hdr, int(off["pool_cap"], 16), 10)
        be.write_at(cpool_ptr, bytes(ch_hdr))
        be.write_at(base + c_rva, struct.pack("<Q", cpool_ptr))

        def _put_char(cid: int, by: int, bm: int, bd: int, mag: int = magic) -> None:
            cptr = be.alloc(0x80)
            cb = bytearray(0x80)
            struct.pack_into("<I", cb, int(off["char_id_off"], 16), cid)
            struct.pack_into("<I", cb, int(off["char_magic_off"], 16), mag)
            struct.pack_into("<i", cb, int(off["char_birth_date_hours"], 16), _jomini_hours(by, bm, bd))
            struct.pack_into("<h", cb, int(off["char_birth_date_cached_year"], 16), by)
            be.write_at(cptr, bytes(cb))
            be.write_u64(tbl_ptr, cid * 16 + 8, cptr)

        _put_char(1, 840, 10, 5)   # Birthday not yet reached in 871-07-21 -> 30
        _put_char(2, 840, 3, 12)   # Birthday already passed in 871-07-21 -> 31
        _put_char(3, 840, 3, 12, mag=0xDEADBEEF)  # Invalid magic -> None

        prov = PdxGuiMemoryProvider(schema_path=schema_path, backend=be)
        prov._validated_pid = 999
        prov._validated_base = base
        ymd = prov._read_current_game_date_ymd()
        self.assertEqual(ymd, (_jomini_hours(871, 7, 21) // 24, 871, 7, 21))
        self.assertEqual(prov._read_character_age(1, ymd), 30)
        self.assertEqual(prov._read_character_age(2, ymd), 31)
        self.assertIsNone(prov._read_character_age(3, ymd))
        self.assertIsNone(prov._read_character_age(0, ymd))
        # Cache hit on same day
        self.assertIn((999, 1), prov._char_age_cache)
        # Cache invalidated when day advances
        next_day_ymd = (ymd[0] + 1, 871, 7, 22)
        self.assertEqual(prov._read_character_age(2, next_day_ymd), 31)
        self.assertNotIn((999, 1), prov._char_age_cache)


if __name__ == "__main__":
    unittest.main()
