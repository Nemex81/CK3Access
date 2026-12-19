import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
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
