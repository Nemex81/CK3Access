"""S7.2 political geography, using the distributed layout and sparse synthetic memory."""
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
from appModules.ck3_platform.world_state_reader import WorldStateReader
from appModules.ck3_platform.realm_reader import camera_tier
from appModules.ck3_core.tactical_map import WorldCameraSnapshot, format_camera_province_announcement
from appModules.ck3_core.map_atlas import MapAtlas


class Memory:
    def __init__(self):
        self.schema = json.loads((ROOT / "addon/appModules/ck3_platform/pdxgui_schema.json").read_text("utf8"))
        self.mem = bytearray(0x200000)
        self.globals = {}
        for key, address in (("g_GameState", 0x10000), ("g_CharPool", 0x30000), ("g_TitlePool", 0x40000)):
            self.globals[0x10000000 + int(self.schema["world_map_schema"]["globals_rva"][key], 16)] = address
        self.set(0x10008, "I", 123456)
        self.set(0x100A0, "Q", 0x20000)
        self.set(0x24140, "Q4xI", 0x50000, 7)
        self.set(0x30020, "Q4xI", 0x60000, 64)
        self.set(0x40020, "Q4xI", 0x70000, 64)
        for cid in range(1, 10):
            ptr = 0x80000 + cid * 0x200
            self.set(0x60008 + 16 * cid, "Q", ptr)
            self.set(ptr + 0x18, "II", cid, 0x43686172)
            self.string(ptr + 0x20, f"Nome{cid}")
        for i in range(1, 7):
            ptr = 0x90000 + i * 0x1000
            self.set(0x50000 + i * 8, "Q", ptr)
            self.set(ptr + 0x9C0, "I", i)
            self.set(ptr + 0xB24, "I", 0x50726F76)
        self.title(1, "b_isili", 0xFFFFFFFF, 7)
        self.title(2, "b_city", 8, 8)
        self.title(3, "b_vacant", 0, 8)
        self.title(4, "b_malta", 9, 9)
        self.title(5, "b_logudoro", 4, 10)
        self.title(6, "b_mine", 8, 7)
        self.title(7, "c_arborea", 1, 11)
        self.title(8, "c_cagliari", 2, 12)
        self.title(9, "c_malta", 3, 13)
        self.title(10, "c_logudoro", 4, 12)
        self.title(11, "d_my", 1, 12)
        self.title(12, "k_superior", 2, 0xFFFFFFFF)
        self.title(13, "d_malta", 5, 14)
        self.title(14, "k_my", 1, 0xFFFFFFFF)

    def set(self, addr, fmt, *values):
        struct.pack_into("<" + fmt, self.mem, addr, *values)

    def string(self, addr, value):
        self.set(addr, "16sQQ", value.encode(), len(value), 15)

    def title(self, tid, key, cid, liege):
        ptr = 0xA0000 + tid * 0x400
        self.set(0x70008 + tid * 16, "Q", ptr)
        self.set(ptr + 0x10, "II", tid, 0x4C616E64)
        self.set(ptr + 0x50, "Q", ptr + 0x200)
        self.set(ptr + 0x128, "I", liege)
        self.set(ptr + 0x168, "I", cid)
        self.string(ptr + 0x218, key)
        self.set(ptr + 0x26C, "I", " bcdk".index(key[0]))

    def get_validated_process_info(self):
        return 42, 0x10000000, self.schema

    def read_process_bytes(self, addr, size):
        if addr in self.globals:
            return struct.pack("<Q", self.globals[addr])
        return bytes(self.mem[addr:addr + size])

    def get_title(self, key):
        return {"n": key[2:].title()}


class RealmTests(unittest.TestCase):
    def setUp(self):
        self.m = Memory()
        self.r = WorldStateReader(self.m)
        self.r._province_adjacencies = {1:(2, 3, 5), 2:(1,), 3:(1,), 4:(), 5:(1,), 6:()}

    def read(self):
        return self.r.read_character_realm_intel(1, self.m)

    def test_isili_superior_mayor_subvassal_and_island(self):
        result = self.read()
        self.assertFalse(result.partial)
        self.assertEqual([(b.neighbor_char_id, b.border_county_keys) for b in result.borders],
                         [(2, ("c_cagliari",)), (4, ("c_logudoro",))])
        self.assertEqual([(v.vassal_char_id, v.county_keys) for v in result.vassals], [(5, ("c_malta",))])

    def test_slot_reuse_and_invalidation(self):
        result = self.read()
        self.assertIs(self.read(), result)
        self.r.invalidate_cache()
        self.assertIsNot(self.read(), result)
        self.m.set(0x80218, "I", 0x1000001)
        self.assertIsNone(self.read())
        self.m.set(0x80218, "II", 1, 0)
        self.assertIsNone(self.r.realm_context(1))

    def test_expiry_date_and_transfer_in_pause(self):
        with patch("appModules.ck3_platform.realm_reader.time.monotonic", return_value=100):
            first = self.read()
            self.m.title(10, "c_logudoro", 1, 11)
            self.r.invalidate_realm_cache()
            second = self.read()
            self.assertEqual(len(second.borders), 1)
            self.assertEqual(len(first.borders), 2)
            self.m.set(0x10008, "I", 123457)
            third = self.read()
            self.assertIsNot(second, third)
        with patch("appModules.ck3_platform.realm_reader.time.monotonic", return_value=131):
            self.assertIsNot(self.read(), third)

    def test_corrupt_and_incomplete_chains(self):
        for addr, value in ((0xA0000 + 10 * 0x400 + 0x26C, 1),
                            (0xA0000 + 10 * 0x400 + 0x128, 10),
                            (0xA0000 + 10 * 0x400 + 0x14, 0),
                            (0xA0000 + 10 * 0x400 + 0x168, 0xFFFFFFFF)):
            with self.subTest(addr=addr):
                self.setUp()
                self.m.set(addr, "I", value)
                result = self.read()
                self.assertTrue(result.partial)
                self.assertEqual(len(result.borders), 1)

    def test_camera_levels(self):
        for i, key, label in ((1,"b_isili","Baronia"), (2,"c_arborea","Contea"), (3,"d_sardinia","Ducato")):
            tier = camera_tier(i, key)
            self.assertEqual(tier, i-1)
            state = WorldCameraSnapshot(in_game=True, province_id=1, province_key="b_isili", title_id=1, title_tier=tier)
            self.assertIn(label, format_camera_province_announcement(state, MapAtlas()))
        self.assertEqual(camera_tier(1, "c_bad"), -1)
        self.assertEqual(camera_tier(4, "k_unconfirmed"), -1)
