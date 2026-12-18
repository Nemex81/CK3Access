# -*- coding: UTF-8 -*-
"""Tests for offline geographical MapAtlas built from CK3 1.21 locators and BIG ITA."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402


class TestMapAtlas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.atlas = MapAtlas()

    def test_atlas_loaded_and_excludes_landless_noble_families(self) -> None:
        self.assertTrue(self.atlas.is_available())
        titles = self.atlas._ensure_loaded()
        counties = [k for k, v in titles.items() if v.get("t") == "c"]
        self.assertGreater(len(counties), 3000)
        self.assertNotIn("c_nf_doukas", titles)
        self.assertNotIn("c_nf_ampelas", titles)

    def test_sync_hierarchy_and_cardinal_stepping(self) -> None:
        self.assertEqual(self.atlas.sync_from_text("Contea di Innsbruck"), "c_innsbruck")
        self.assertEqual(self.atlas.sync_from_text("Conte Gundakar di Innsbruck, 28"), "c_innsbruck")
        self.assertEqual(self.atlas.parent_of("c_innsbruck"), "d_tyrol")
        self.assertEqual(self.atlas.parent_of("d_tyrol"), "k_bavaria")
        self.assertIn("c_innsbruck", self.atlas.children_of("d_tyrol"))

        src = self.atlas.get_title("c_innsbruck")
        assert src is not None
        step_s = self.atlas.step_cardinal("c_innsbruck", "S")
        step_n = self.atlas.step_cardinal("c_innsbruck", "N")
        step_e = self.atlas.step_cardinal("c_innsbruck", "E")
        step_w = self.atlas.step_cardinal("c_innsbruck", "W")
        self.assertIsNotNone(step_s)
        self.assertIsNotNone(step_n)
        self.assertIsNotNone(step_e)
        self.assertIsNotNone(step_w)
        assert step_s and step_n and step_e and step_w
        self.assertLess(self.atlas.get_title(step_s[0])["y"], src["y"])
        self.assertGreater(self.atlas.get_title(step_n[0])["y"], src["y"])
        self.assertGreater(self.atlas.get_title(step_e[0])["x"], src["x"])
        self.assertLess(self.atlas.get_title(step_w[0])["x"], src["x"])

        nbrs = self.atlas.neighbors_of("c_roma", limit=6)
        self.assertEqual(len(nbrs), 6)
        self.assertNotIn("c_roma", [tid for tid, _, _ in nbrs])
        formatted = self.atlas.format_title(nbrs[0][0], nbrs[0][1], nbrs[0][2])
        self.assertIn("Contea", formatted)
        self.assertIn("distanza", formatted)


if __name__ == "__main__":
    unittest.main()
