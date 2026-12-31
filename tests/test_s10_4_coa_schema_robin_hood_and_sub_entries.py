# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.4: CoA schema 1.21.2, linear Robin Hood overflow, and multi-entry/quartered CoAs."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_ROOT.parent
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from appModules.ck3_core.coa_catalog import format_coa_heraldic_description  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_s4_1_rpm_polling_optimization import CountingMemoryBackend  # noqa: E402


def _fnv_slot(cid: int, mask: int) -> int:
    h = 0x811C9DC5
    for b in struct.pack("<I", cid & 0xFFFFFFFF):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h & mask


def _write_coa_entry(
    backend: CountingMemoryBackend,
    buf_addr: int,
    base_off: int,
    *,
    pattern: str = "",
    color_names: tuple[str, ...] = (),
    ce_specs: tuple[tuple[str, int, int], ...] = (),
    parent_key: str = "",
) -> None:
    if pattern:
        backend.write_std_str(buf_addr, base_off + 0x00, pattern)
    for idx_c, cname in enumerate(color_names[:5]):
        np = backend.alloc(0x30)
        backend.write_std_str(np, 0x08, cname)
        coff = base_off + 0x20 + idx_c * 0x18
        backend._mem[buf_addr][coff : coff + 4] = bytes((20, 40, 200, 255))
        backend.write_u64(buf_addr, coff + 0x08, np)
        backend.write_u8(buf_addr, coff + 0x10, 1)
    if parent_key:
        backend.write_std_str(buf_addr, base_off + 0x98, parent_key)
    if ce_specs:
        ce_arr = backend.alloc(len(ce_specs) * 0xA8)
        for idx_e, (etex, inst_cnt, ref_tok) in enumerate(ce_specs):
            eb = idx_e * 0xA8
            backend.write_std_str(ce_arr, eb + 0x00, etex)
            backend.write_i32(ce_arr, eb + 0x3C, inst_cnt)
            backend.write_u8(ce_arr, eb + 0x48 + 0x10, 0)
            backend.write_i32(ce_arr, eb + 0x48 + 0x18, ref_tok)
        backend.write_u64(buf_addr, base_off + 0xD0, ce_arr)
        backend.write_i32(buf_addr, base_off + 0xDC, len(ce_specs))


class TestS104CoaSchemaRobinHoodAndSubEntries(unittest.TestCase):
    def test_schema_contains_verified_coa_schema_and_world_offset(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema.get("schema_version"), 4)
        self.assertEqual(len(schema.get("vtable_rvas") or {}), 41)
        wm_off = (schema.get("world_map_schema") or {}).get("offsets") or {}
        self.assertEqual(wm_off.get("world_coa_mgr_off"), "0x46e30")

        cs = schema.get("coa_schema") or {}
        self.assertTrue(cs.get("available"))
        self.assertEqual(cs.get("warnings"), [])
        self.assertEqual(
            set((cs.get("vtables_rva") or {}).keys()),
            {
                "CGameCoatOfArmsManager",
                "CCoatOfArms",
                "CCoatOfArmsSprite",
                "CLandedTitle",
                "CDynastyHouse",
                "CDynasty",
            },
        )
        req_offsets = {
            "gamestate_world_ptr",
            "world_coa_mgr_off",
            "coa_mgr_buckets_off",
            "coa_mgr_mask_off",
            "coa_mgr_max_probe_off",
            "coa_bucket_stride",
            "coa_bucket_psl_off",
            "coa_bucket_id_off",
            "coa_bucket_ptr_off",
            "coa_data_arr_off",
            "coa_data_cnt_off",
            "coa_data_stride",
            "coa_data_parent_off",
            "coa_data_te_arr_off",
            "coa_data_te_cnt_off",
            "coa_data_ce_arr_off",
            "coa_data_ce_cnt_off",
            "coa_ce_stride",
            "coa_te_stride",
            "coa_sprite_coa_ptr_off",
            "coa_designer_editing_off",
            "dynasty_house_coa_id_off",
            "title_coa_id_off",
            "dynasty_coa_id_off",
        }
        self.assertEqual(set((cs.get("offsets") or {}).keys()), req_offsets)

    def test_robin_hood_uint8_max_probe_overflow_and_psl_guards(self) -> None:
        backend = CountingMemoryBackend()
        provider = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=backend)
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        gs_rva = int(schema["world_map_schema"]["globals_rva"]["g_GameState"], 16)
        provider._validated_base = backend.exe_base
        backend._mem[backend.exe_base + gs_rva] = bytearray(8)

        gs_ptr = backend.alloc(0xC0)
        world_ptr = backend.alloc(0x47000)
        mask = 15
        buckets = backend.alloc((16 + 3) * 0x18)

        struct.pack_into("<Q", backend._mem[backend.exe_base + gs_rva], 0, gs_ptr)
        backend.write_u64(gs_ptr, 0xA0, world_ptr)
        backend.write_u64(world_ptr, 0x46E30 + 0x40, buckets)
        backend.write_u32(world_ptr, 0x46E30 + 0x4C, mask)
        # Put non-zero garbage in bytes 0x51..0x53 to prove max_probe_dist is read strictly as uint8
        backend.write_u8(world_ptr, 0x46E30 + 0x50, 2)
        backend.write_u8(world_ptr, 0x46E30 + 0x51, 0xFF)
        backend.write_u8(world_ptr, 0x46E30 + 0x52, 0xAA)
        backend.write_u8(world_ptr, 0x46E30 + 0x53, 0x55)

        b_ptr, m_val, max_probe = provider._read_coa_mgr_table()
        self.assertEqual((b_ptr, m_val, max_probe), (buckets, mask, 2))

        cid = next(c for c in range(1, 500) if _fnv_slot(c, mask) == 15)
        target_coa = 0x25000088000
        # 1) Linear overflow into slot 16 (NOT wrapped to 0) with psl=2
        backend.write_u8(buckets, 15 * 0x18 + 0x04, 1)
        backend.write_u32(buckets, 15 * 0x18 + 0x08, 777)
        backend.write_u64(buckets, 15 * 0x18 + 0x10, 0x25000010000)
        backend.write_u8(buckets, 16 * 0x18 + 0x04, 2)
        backend.write_u32(buckets, 16 * 0x18 + 0x08, cid)
        backend.write_u64(buckets, 16 * 0x18 + 0x10, target_coa)
        self.assertEqual(provider._lookup_coa_by_id(cid), target_coa)

        # 2) Freed slot (psl=0) with stale matching b_id must fail closed and return 0
        backend.write_u8(buckets, 15 * 0x18 + 0x04, 0)
        backend.write_u32(buckets, 15 * 0x18 + 0x08, cid)
        backend.write_u64(buckets, 15 * 0x18 + 0x10, target_coa)
        self.assertEqual(provider._lookup_coa_by_id(cid), 0)

        # 3) Early Robin Hood stop: at probe step 1 (expected psl >= 2), psl == 1 stops immediately
        backend.write_u8(buckets, 15 * 0x18 + 0x04, 1)
        backend.write_u32(buckets, 15 * 0x18 + 0x08, 777)
        backend.write_u8(buckets, 16 * 0x18 + 0x04, 1)
        backend.write_u32(buckets, 16 * 0x18 + 0x08, cid)
        backend.write_u64(buckets, 16 * 0x18 + 0x10, target_coa)
        self.assertEqual(provider._lookup_coa_by_id(cid), 0)

        # 4) Explicit coa_schema.available=False or empty/missing dict disables lookup Fail-Closed
        bad_schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        bad_schema["coa_schema"]["available"] = False
        provider._init_coa_schema(bad_schema)
        provider._snap_coa_mgr_table = None
        self.assertEqual(provider._read_coa_mgr_table(), (0, 0, 0))

        empty_schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        empty_schema["coa_schema"] = {}
        provider._init_coa_schema(empty_schema)
        provider._snap_coa_mgr_table = None
        self.assertEqual(provider._read_coa_mgr_table(), (0, 0, 0))

        # 5) max_probe_dist uint8 > 63 clamps to 63, and multi-batch probe (step >= 16) finds entry at slot + 18
        ok_schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        provider._init_coa_schema(ok_schema)
        provider._snap_coa_mgr_table = None
        big_buckets = backend.alloc((16 + 64) * 0x18)
        backend.write_u64(world_ptr, 0x46E30 + 0x40, big_buckets)
        backend.write_u8(world_ptr, 0x46E30 + 0x50, 200)
        b_ptr2, m_val2, max_probe2 = provider._read_coa_mgr_table()
        self.assertEqual((b_ptr2, m_val2, max_probe2), (big_buckets, mask, 63))
        cid_far = next(c for c in range(1, 500) if _fnv_slot(c, mask) == 0)
        for st in range(18):
            backend.write_u8(big_buckets, st * 0x18 + 0x04, st + 1)
            backend.write_u32(big_buckets, st * 0x18 + 0x08, 1000 + st)
        backend.write_u8(big_buckets, 18 * 0x18 + 0x04, 19)
        backend.write_u32(big_buckets, 18 * 0x18 + 0x08, cid_far)
        backend.write_u64(big_buckets, 18 * 0x18 + 0x10, target_coa)
        self.assertEqual(provider._lookup_coa_by_id(cid_far), target_coa)

        # 6) Truncated/corrupt stride schema fails closed without struct.error
        corrupt_stride_schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        corrupt_stride_schema["coa_schema"]["offsets"]["coa_bucket_stride"] = "0x08"
        provider._init_coa_schema(corrupt_stride_schema)
        self.assertEqual(provider._lookup_coa_by_id(cid_far), 0)

        # 7) Explicit coa_schema.available=False blocks direct struct and DataContext resolution Fail-Closed
        disabled_schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        disabled_schema["coa_schema"]["available"] = False
        provider._init_coa_schema(disabled_schema)
        provider._snap_coa_desc_cache.clear()
        self.assertEqual(provider._read_coa_struct_description(target_coa), "")
        self.assertEqual(provider._resolve_coa_heraldic_description(b"\x00" * 512), "")

        # 8) world_coa_mgr_off == 0x0 disables CoA schema Fail-Closed
        zero_mgr_schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        zero_mgr_schema["coa_schema"]["offsets"]["world_coa_mgr_off"] = "0x0"
        provider._init_coa_schema(zero_mgr_schema)
        provider._snap_coa_mgr_table = None
        self.assertFalse(provider._coa_schema_available)
        self.assertEqual(provider._read_coa_mgr_table(), (0, 0, 0))

        # 9) Inverted coa_data_cnt_off < coa_data_arr_off + 8 fails closed without struct.error
        inv_schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        inv_schema["coa_schema"]["offsets"]["coa_data_cnt_off"] = "0x38"
        provider._init_coa_schema(inv_schema)
        provider._snap_coa_desc_cache.clear()
        self.assertEqual(provider._read_coa_struct_description(target_coa), "")

    def test_quartered_sub_entries_empty_root_parent_fallback_and_caps(self) -> None:
        backend = CountingMemoryBackend()
        provider = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=backend)

        # 1) Empty root entry 0 + populated Q1/Q2 sub-entries + corrupt sub-entry discarded independently
        coa_ptr = backend.alloc(0x80)
        data_arr = backend.alloc(4 * 0x108)
        backend.write_u64(coa_ptr, 0x40, data_arr)
        backend.write_i32(coa_ptr, 0x4C, 4)
        _write_coa_entry(backend, data_arr, 0 * 0x108)  # empty root
        _write_coa_entry(backend, data_arr, 1 * 0x108, pattern="\x01corrupt_sub")  # skipped only
        _write_coa_entry(
            backend,
            data_arr,
            2 * 0x108,
            pattern="pattern_solid.dds",
            color_names=("red",),
            ce_specs=(("ce_lion_rampant.dds", 1, 1),),
        )
        _write_coa_entry(
            backend,
            data_arr,
            3 * 0x108,
            pattern="pattern_vertical_split_01.dds",
            color_names=("blue", "white"),
        )
        desc = provider._read_coa_struct_description(coa_ptr)
        self.assertIn("inquartato in 4 sezioni", desc)
        self.assertIn("sezioni: Q1:", desc)
        self.assertIn("Leone rampante", desc)
        self.assertIn("Q2:", desc)
        self.assertIn("Partito verticale", desc)
        self.assertNotIn("corrupt", desc.lower())

        # 2) Corrupt root entry 0 stays Fail-Closed ("")
        bad_coa = backend.alloc(0x80)
        bad_arr = backend.alloc(2 * 0x108)
        backend.write_u64(bad_coa, 0x40, bad_arr)
        backend.write_i32(bad_coa, 0x4C, 2)
        _write_coa_entry(backend, bad_arr, 0, pattern="\x01bad_root")
        _write_coa_entry(backend, bad_arr, 0x108, pattern="pattern_solid.dds", color_names=("red",))
        self.assertEqual(provider._read_coa_struct_description(bad_coa), "")

        # 3) Parent key fallback (+0x98) when root and sub-entries have no pattern/emblems
        par_coa = backend.alloc(0x80)
        par_arr = backend.alloc(0x108)
        backend.write_u64(par_coa, 0x40, par_arr)
        backend.write_i32(par_coa, 0x4C, 1)
        _write_coa_entry(backend, par_arr, 0, parent_key="k_sardinia")
        self.assertEqual(provider._read_coa_struct_description(par_coa), "Stemma: derivato da k_sardinia")

        # 4) Singular vs plural overflow wording when sub_count > 5
        self.assertEqual(format_coa_heraldic_description("", ()), "")
        six = format_coa_heraldic_description(
            "pattern_solid.dds",
            ("red",),
            sub_count=6,
            sub_descriptions=("Tinta unita, colori Blu", "Tinta unita, colori Verde", "Tinta unita, colori Giallo", "Tinta unita, colori Nero"),
        )
        seven = format_coa_heraldic_description(
            "pattern_solid.dds",
            ("red",),
            sub_count=7,
            sub_descriptions=("Tinta unita, colori Blu", "Tinta unita, colori Verde", "Tinta unita, colori Giallo", "Tinta unita, colori Nero"),
        )
        self.assertIn("e altra 1 sezione", six)
        self.assertIn("e altre 2 sezioni", seven)


if __name__ == "__main__":
    unittest.main()
