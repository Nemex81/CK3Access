"""Geographic graph generation and packaged adjacency invariants."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
try:
    import build_map_atlas as builder
finally:
    sys.path.pop(0)


try:
    from PIL import Image  # noqa: F401
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


class TestProvinceAdjacencies(unittest.TestCase):
    @unittest.skipUnless(_HAS_PIL, "Pillow (PIL) non installato")
    def test_graph_generation_preserves_atlas_and_isolated_land(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "game/map_data"
            data.mkdir(parents=True)
            (data / "default.map").write_text(
                "sea_zones = RANGE { 7 8 }\nsea_zones = LIST { 9 }\n"
                "river_provinces = list { 10 }\nlakes = LIST { 11 }\n"
                "impassable_seas = RANGE { 12 12 }\nimpassable_mountains = list { 13 }\n"
                "# sea_zones = LIST { 6 }\n", encoding="utf-8-sig",
            )
            (data / "definition.csv").write_text(
                "0;0;0;0;x;x;\n13;0;0;0;x;x;\n"
                + "".join(f"{i};{i};0;0;land;x;\n" for i in range(1, 13)),
                encoding="utf-8-sig",
            )
            image = Image.new("RGB", (4, 3))
            image.putdata([(i, 0, 0) for i in (1, 2, 7, 3, 4, 0, 8, 3, 9, 6, 10, 5)])
            image.save(data / "provinces.png")
            (data / "adjacencies.csv").write_text(
                "From;To;Type\n#3;6;sea\n2;5;sea\n5;2;sea\n3;4;river_large\n"
                "1;6;impassable\n1;6\n"
                "-1;-1;;-1;\n0;1;sea\n11;1;sea\n12;3;sea\n6;6;sea\n99;6;sea\n",
                encoding="utf-8-sig",
            )
            atlas = root / "map_atlas.json"
            atlas.write_bytes(b'{"c_roma":"Roma"}')
            args = ["--adjacencies-only", "--ck3-dir", str(root)]
            with patch.object(builder, "DEFAULT_OUT_PATH", atlas):
                self.assertEqual(builder.main(args), 0)
                with self.assertRaises(SystemExit), patch("sys.stderr"):
                    builder.main(args + ["--out", str(atlas)])
            self.assertEqual(atlas.read_bytes(), b'{"c_roma":"Roma"}')
            graph = json.loads((root / "province_adjacencies.json").read_bytes())
            self.assertEqual(graph, {"schema_version": 1, "adjacencies": {
                "1": [2, 4], "2": [1, 5], "3": [4, 5], "4": [1, 3], "5": [2, 3], "6": [],
            }})

    def test_packaged_graph_is_symmetric_without_loops(self):
        payload = json.loads((ROOT / "addon/appModules/ck3_platform/province_adjacencies.json").read_bytes())
        self.assertEqual(payload["schema_version"], 1)
        graph = {int(key): values for key, values in payload["adjacencies"].items()}
        self.assertTrue(graph)
        for province, neighbours in graph.items():
            self.assertGreater(province, 0)
            self.assertEqual(neighbours, sorted(set(neighbours)))
            self.assertNotIn(province, neighbours)
            for neighbour in neighbours:
                self.assertIn(province, graph[neighbour])
