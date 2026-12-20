import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import extract_pdxgui_schema as extractor
from extract_pdxgui_schema import _unique_exact_pool, _select_title_pool


class TestS72Schema(unittest.TestCase):
    def test_exact_candidates(self):
        self.assertIsNone(_unique_exact_pool(set()))
        self.assertEqual(_unique_exact_pool({0x6A94298}), 0x6A94298)
        with self.assertRaises(ValueError):
            _unique_exact_pool({0x6A94298, 0x6A942A0})

    def test_exact_delta_precedence_exclusion_and_fallback(self):
        loads = [[0x1010, 0x1000], [0x1010, 0x1000],
                 [0x2008, 0x2000], [0x3018, 0x3000], [0x4008, 0x4000]]
        self.assertEqual(_select_title_pool(loads, 0x2000), 0x3018)
        self.assertEqual(_select_title_pool(loads[:3] + loads[4:], 0x2000), 0x4008)
        with self.assertRaises(ValueError):
            _select_title_pool(loads[:3], 0x2000)
        with self.assertRaises(ValueError):
            _select_title_pool(loads + [[0x5018, 0x5000]], 0x2000)

    def test_packaged_schema_s7_2_values(self):
        schema = json.loads((ROOT / "addon/appModules/ck3_platform/pdxgui_schema.json").read_text(encoding="utf-8"))
        wms = schema["world_map_schema"]
        self.assertTrue(wms["available"])
        self.assertEqual(wms["globals_rva"]["g_TitlePool"], "0x6a94298")
        self.assertEqual(wms["offsets"]["title_template_key_stdstr"], "0x18")
        self.assertEqual(wms["offsets"]["char_first_name_stdstr"], "0x20")

    def test_extract_world_map_schema_handles_missing_char_or_title_pool(self):
        from types import SimpleNamespace
        secs = {
            ".text": {"vrva": 0x1000, "vsize": 0x100, "rptr": 0, "rsize": 0x100},
            ".data": {"vrva": 0x2000, "vsize": 0x100, "rptr": 0x100, "rsize": 0x100},
        }
        pe = SimpleNamespace(
            data=b"\x00" * 0x200,
            image_base=0x140000000,
            sections=secs,
            get_section=lambda name: secs.get(name),
            rva_to_off=lambda rva: rva - 0x1000 if 0x1000 <= rva < 0x1100 else (rva - 0x2000 + 0x100 if 0x2000 <= rva < 0x2100 else None),
        )
        res_no_char = extractor.extract_world_map_schema(pe)
        self.assertFalse(res_no_char["available"])
        self.assertTrue(any("g_CharPool" in w for w in res_no_char["warnings"]))

        # Ramo except ValueError attorno a _select_title_pool
        with patch.object(extractor, "_find_rdata_string_rva", return_value=0x2000), \
             patch.object(extractor, "_find_rip_string_refs", return_value=[0x1010]), \
             patch.object(extractor, "_select_title_pool", side_effect=ValueError("boom")), \
             patch.object(
                 extractor,
                 "_scan_rip_targets",
                 return_value=([(0x8D, 0, 0x1020), (0x8B, 0, 0x2010), (0x8B, 0, 0x2018), (0x8B, 0, 0x2020)], []),
             ):
            res_bad_tp = extractor.extract_world_map_schema(pe)
        self.assertFalse(res_bad_tp["available"])
        self.assertTrue(any("Unresolved g_TitlePool: boom" in w for w in res_bad_tp["warnings"]))
