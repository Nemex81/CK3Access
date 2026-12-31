# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.3: domicile_window scale-independent cleanup, intrigue section filter and close_window fallback."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_ROOT.parent
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.activities_and_dlc_classifier import classify_activities_or_dlc_window
from appModules.ck3_core.help_catalog import build_context_help_entries
from appModules.ck3_core.intrigue_classifier import classify_intrigue_window
from appModules.ck3_core.models import RawContainer, RawNode, ScreenDialog, ScreenPoint, WidgetKind
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes
from appModules.ck3_core.text_cleaner import WIDGET_NAME_FALLBACKS

_SNAPSHOT_BASE = (
    Path(os.environ.get("OneDrive", ""))
    / "progetti dei frati"
    / "accessible games"
    / "ck3 access manager"
    / "docs"
    / "report"
    / "allegati"
    / "live_snapshots"
    / "sessioni"
)


def _load_container(rel_path: str, root_name: str, *, scale_mult: float = 1.0) -> RawContainer:
    data = json.loads((_SNAPSHOT_BASE / rel_path).read_text(encoding="utf-8"))
    raw_c = next(c for c in data["raw_containers"] if c["root_name"] == root_name)
    nodes: list[RawNode] = []
    for nd in raw_c["nodes"]:
        pt = nd.get("client_point") or nd.get("point")
        sp = (
            ScreenPoint(float(pt[0]) * scale_mult, float(pt[1]) * scale_mult)
            if isinstance(pt, (list, tuple)) and len(pt) == 2
            else None
        )
        sz = nd.get("size")
        w_val = float(nd.get("width", sz[0] if isinstance(sz, (list, tuple)) and len(sz) == 2 else 0.0)) * scale_mult
        h_val = float(nd.get("height", sz[1] if isinstance(sz, (list, tuple)) and len(sz) == 2 else 0.0)) * scale_mult
        nodes.append(
            RawNode(
                widget_id=int(str(nd["widget_id"]), 0),
                name=str(nd.get("name", "") or ""),
                class_name=str(nd.get("class_name", "") or ""),
                kind=WidgetKind(nd["kind"]),
                label=str(nd.get("label", "") or ""),
                enabled=bool(nd.get("enabled", True)),
                selected=bool(nd.get("selected", False)),
                interactive=bool(nd.get("interactive", True)),
                client_point=sp,
                width=w_val,
                height=h_val,
                path=str(nd.get("path", "") or ""),
                sort_x=float(nd.get("sort_x", sp.x if sp else 0.0)),
                sort_y=float(nd.get("sort_y", sp.y if sp else 0.0)),
                shortcut_hint=str(nd.get("shortcut_hint", "") or ""),
                static_tooltip=str(nd.get("static_tooltip", "") or ""),
                has_tooltip=bool(nd.get("has_tooltip", True)),
            )
        )
    return RawContainer(
        container_id=int(str(raw_c.get("container_id", 1)), 0),
        layer_name=str(raw_c.get("layer_name", "middle")),
        root_name=root_name,
        nodes=tuple(nodes),
        is_native_modal=bool(raw_c.get("is_native_modal", False)),
    )


class TestS103AdventurerDomicileAndIntrigue(unittest.TestCase):
    def test_close_window_fallback_and_intrigue_context_help(self) -> None:
        self.assertEqual(WIDGET_NAME_FALLBACKS.get("close_window"), "Chiudi")
        scr = ScreenDialog(dialog_id=1, screen_key="intrigue_window", title="Intrigo", is_modal=False)
        _ctx_title, entries = build_context_help_entries(scr)
        joined = " ".join(f"{e.keys} {e.description}" for e in entries).lower()
        self.assertIn("hud", joined)
        self.assertIn("contratt", joined)

    @unittest.skipUnless(
        (_SNAPSHOT_BASE / "sessione_20261218_002258_v1.9.2_pid19520" / "002_002710_domicile_window.json").is_file(),
        "Snapshot domicile_window 20261218 not available",
    )
    def test_domicile_snapshot_cleanup_is_scale_independent(self) -> None:
        for scale_mult in (0.6, 1.0, 2.0):
            c = _load_container(
                "sessione_20261218_002258_v1.9.2_pid19520/002_002710_domicile_window.json",
                "domicile_window",
                scale_mult=scale_mult,
            )
            enriched = enrich_and_aggregate_nodes(c.nodes)
            scr = classify_activities_or_dlc_window(c, c.nodes, enriched, include_labels=False)
            assert scr is not None

            all_labels = [it.label for it in scr.all_items]
            self.assertFalse(
                any(lbl.lower().startswith("opzione") for lbl in all_labels),
                f"Residual generic option at scale={scale_mult}: {all_labels}",
            )
            self.assertTrue(any("Padiglione, Livello 1" in lbl for lbl in all_labels))
            self.assertTrue(any("(disponibile)" in lbl for lbl in all_labels))
            self.assertTrue(any("bloccato" in lbl.lower() for lbl in all_labels))

            actions_zone = next(z for z in scr.zones if z.key == "window_actions")
            action_labels = [it.label for it in actions_zone.items]
            self.assertEqual(len(action_labels), 3, f"Expected 3 window controls at scale={scale_mult}: {action_labels}")
            self.assertIn("Chiudi", action_labels)
            self.assertIn("Nascondi o mostra interfaccia domicilio", action_labels)
            self.assertIn("Centra visuale sul domicilio", action_labels)

            scr_lbl = classify_activities_or_dlc_window(c, c.nodes, enriched, include_labels=True)
            assert scr_lbl is not None
            header_hits = [it.label for it in scr_lbl.all_items if it.label == "Guardia Cagliaritano"]
            self.assertEqual(len(header_hits), 1, f"Expected deduplicated header label at scale={scale_mult}: {header_hits}")

    def test_domicile_wrapper_kept_when_no_child_visible(self) -> None:
        nodes = (
            RawNode(
                widget_id=10,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/CPdxGuiWidget/domicile_building_item",
                client_point=ScreenPoint(400, 400),
                width=200,
                height=200,
            ),
            RawNode(
                widget_id=11,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/CPdxGuiWidget/domicile_building_item",
                client_point=ScreenPoint(800, 400),
                width=200,
                height=200,
            ),
            RawNode(
                widget_id=12,
                name="building_banner",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Tenda, Livello 1",
                path="/middle/domicile_window/domicile_scene/CPdxGuiWidget/domicile_building_item/building_banner",
                client_point=ScreenPoint(800, 410),
                width=120,
                height=30,
            ),
        )
        c = RawContainer(container_id=2, layer_name="middle", root_name="domicile_window", nodes=nodes)
        enriched = enrich_and_aggregate_nodes(nodes)
        scr = classify_activities_or_dlc_window(c, nodes, enriched, include_labels=False)
        assert scr is not None
        labels = [it.label for it in scr.all_items]
        self.assertIn("Slot edificio domicilio 1", labels)
        self.assertIn("Tenda, Livello 1", labels)
        self.assertEqual(len([it for it in scr.all_items if it.widget_id == 11]), 0)

    def test_domicile_overlap_and_indexed_path_fallback_assign_single_owner(self) -> None:
        # 1) Overlapping wrappers: child belongs exclusively to minimum normalized-distance wrapper (widget_id=21)
        overlap_nodes = (
            RawNode(
                widget_id=20,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/domicile_building_item",
                client_point=ScreenPoint(500, 500),
                width=200,
                height=200,
            ),
            RawNode(
                widget_id=21,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/domicile_building_item",
                client_point=ScreenPoint(580, 500),
                width=200,
                height=200,
            ),
            RawNode(
                widget_id=22,
                name="building_banner",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Fucina, Livello 1",
                path="/middle/domicile_window/domicile_scene/domicile_building_item/building_banner",
                client_point=ScreenPoint(575, 500),
                width=80,
                height=30,
            ),
        )
        c1 = RawContainer(container_id=4, layer_name="middle", root_name="domicile_window", nodes=overlap_nodes)
        scr1 = classify_activities_or_dlc_window(c1, overlap_nodes, enrich_and_aggregate_nodes(overlap_nodes), include_labels=False)
        assert scr1 is not None
        ids1 = {it.widget_id for it in scr1.all_items}
        self.assertIn(20, ids1)
        self.assertNotIn(21, ids1)
        self.assertIn(22, ids1)

        # 2) No-geometry indexed path fallback: only matching [1] is suppressed, [0] kept
        fallback_nodes = (
            RawNode(
                widget_id=30,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/domicile_building_item[0]",
                client_point=None,
                width=0,
                height=0,
            ),
            RawNode(
                widget_id=31,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/domicile_building_item[1]",
                client_point=None,
                width=0,
                height=0,
            ),
            RawNode(
                widget_id=32,
                name="building_banner",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Stalla, Livello 1",
                path="/middle/domicile_window/domicile_scene/domicile_building_item[1]/building_banner",
                client_point=None,
                width=0,
                height=0,
            ),
        )
        c2 = RawContainer(container_id=5, layer_name="middle", root_name="domicile_window", nodes=fallback_nodes)
        scr2 = classify_activities_or_dlc_window(c2, fallback_nodes, enrich_and_aggregate_nodes(fallback_nodes), include_labels=False)
        assert scr2 is not None
        ids2 = {it.widget_id for it in scr2.all_items}
        self.assertIn(30, ids2)
        self.assertNotIn(31, ids2)
        self.assertIn(32, ids2)

        # 3) Mixed geometry + missing-geometry indexed path: only single geometric owner suppressed
        mixed_nodes = (
            RawNode(
                widget_id=40,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/domicile_building_item[0]",
                client_point=ScreenPoint(400, 400),
                width=200,
                height=200,
            ),
            RawNode(
                widget_id=41,
                name="domicile_building_item",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                path="/middle/domicile_window/domicile_scene/domicile_building_item[1]",
                client_point=None,
                width=0,
                height=0,
            ),
            RawNode(
                widget_id=42,
                name="building_banner",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Mensola, Livello 1",
                path="/middle/domicile_window/domicile_scene/domicile_building_item[1]/building_banner",
                client_point=ScreenPoint(410, 400),
                width=80,
                height=30,
            ),
        )
        c3 = RawContainer(container_id=6, layer_name="middle", root_name="domicile_window", nodes=mixed_nodes)
        scr3 = classify_activities_or_dlc_window(c3, mixed_nodes, enrich_and_aggregate_nodes(mixed_nodes), include_labels=False)
        assert scr3 is not None
        ids3 = {it.widget_id for it in scr3.all_items}
        self.assertNotIn(40, ids3)
        self.assertIn(41, ids3)
        self.assertIn(42, ids3)

    def test_intrigue_filters_contract_section_headers_and_preserves_real_contract_scheme(self) -> None:
        nodes = (
            RawNode(
                widget_id=1,
                name="open_scheme_tab",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.TAB,
                label="Complotti",
                selected=True,
                path="/windows_layer/intrigue_window/tabs/open_scheme_tab",
                client_point=ScreenPoint(100, 50),
            ),
            RawNode(
                widget_id=2,
                name="",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Complotti a Contratto",
                interactive=False,
                path="/windows_layer/intrigue_window/schemes/my_own_schemes/my_contract_schemes/CPdxGuiTextbox",
                client_point=ScreenPoint(100, 120),
            ),
            RawNode(
                widget_id=3,
                name="no_own_trade_schemes",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Nessuna questione commerciale",
                interactive=False,
                path="/windows_layer/intrigue_window/schemes/my_own_schemes/my_trade_schemes/no_own_trade_schemes",
                client_point=ScreenPoint(100, 150),
            ),
            RawNode(
                widget_id=4,
                name="",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Contratto di scorta",
                interactive=False,
                path="/windows_layer/intrigue_window/schemes/my_own_schemes/my_contract_schemes/my_own_contract_schemes/my_own_scheme[0]/my_own_scheme_header/CPdxGuiTextbox",
                client_point=ScreenPoint(100, 200),
            ),
            RawNode(
                widget_id=5,
                name="cancel_button",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Abbandona complotto",
                path="/windows_layer/intrigue_window/schemes/my_own_schemes/my_contract_schemes/my_own_contract_schemes/my_own_scheme[0]/my_own_scheme_header/cancel_button",
                client_point=ScreenPoint(300, 200),
            ),
        )
        c = RawContainer(container_id=3, layer_name="windows_layer", root_name="intrigue_window", nodes=nodes)
        scr = classify_intrigue_window(c, nodes, nodes, include_labels=True)
        schemes_zone = next(z for z in scr.zones if z.key == "schemes")
        scheme_labels = [it.label for it in schemes_zone.items]
        self.assertFalse(any("Complotti a Contratto" in lbl for lbl in scheme_labels), scheme_labels)
        self.assertFalse(any("Nessuna questione commerciale" in lbl for lbl in scheme_labels), scheme_labels)
        self.assertTrue(any("Contratto" in lbl and "Contratto di scorta" in lbl for lbl in scheme_labels), scheme_labels)


if __name__ == "__main__":
    unittest.main()
