# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.2: interaction confirmation actor realm CoAs and zone ordering."""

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

from appModules.ck3_core.interaction_classifier import classify_interaction_confirmation_window
from appModules.ck3_core.models import RawContainer, RawNode, ScreenPoint, WidgetKind
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes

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


def _load_container_from_snapshot(rel_path: str, root_name: str) -> RawContainer:
    data = json.loads((_SNAPSHOT_BASE / rel_path).read_text(encoding="utf-8"))
    raw_c = next(c for c in data["raw_containers"] if c["root_name"] == root_name)
    nodes: list[RawNode] = []
    for nd in raw_c["nodes"]:
        pt = nd.get("client_point") or nd.get("point")
        sp = ScreenPoint(float(pt[0]), float(pt[1])) if isinstance(pt, (list, tuple)) and len(pt) == 2 else None
        sz = nd.get("size")
        w_val = float(nd.get("width", sz[0] if isinstance(sz, (list, tuple)) and len(sz) == 2 else 0.0))
        h_val = float(nd.get("height", sz[1] if isinstance(sz, (list, tuple)) and len(sz) == 2 else 0.0))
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
        is_native_modal=bool(raw_c.get("is_native_modal", True)),
    )


class TestS102InteractionConfirmationActorsAndChoices(unittest.TestCase):
    @unittest.skipUnless(
        (_SNAPSHOT_BASE / "sessione_20261223_170710_v1.9.3_pid12160" / "001_170710_character_interaction_confirmation_window.json").is_file(),
        "Snapshot 20261223 not available",
    )
    def test_snapshot_20261223_removes_spurious_step1_and_routes_recipient_coa(self) -> None:
        c = _load_container_from_snapshot(
            "sessione_20261223_170710_v1.9.3_pid12160/001_170710_character_interaction_confirmation_window.json",
            "character_interaction_confirmation_window",
        )
        enriched = enrich_and_aggregate_nodes(c.nodes)
        scr = classify_interaction_confirmation_window(c, c.nodes, enriched, include_labels=False)

        self.assertEqual(scr.zones[0].key, "proposal_and_send")
        self.assertEqual(scr.zones[0].title, "Accettazione, Opzioni e Invio")
        all_labels = [it.label for it in scr.all_items]
        self.assertFalse(any(lbl.startswith("Scelta interazione ") for lbl in all_labels), f"Unexpected generic choice: {all_labels}")

        actors_zone = next(z for z in scr.zones if z.key == "actors_and_portraits")
        actor_labels = [it.label for it in actors_zone.items]
        self.assertIn("Stemma reame destinatario", actor_labels)

    @unittest.skipUnless(
        (_SNAPSHOT_BASE / "sessione_20261217_135931_v1.9.2_pid18960" / "003_150248_character_interaction_confirmation_window.json").is_file(),
        "Snapshot 20261217 not available",
    )
    def test_snapshot_20261217_routes_player_target_and_me_coas_to_actors(self) -> None:
        c = _load_container_from_snapshot(
            "sessione_20261217_135931_v1.9.2_pid18960/003_150248_character_interaction_confirmation_window.json",
            "character_interaction_confirmation_window",
        )
        enriched = enrich_and_aggregate_nodes(c.nodes)
        scr = classify_interaction_confirmation_window(c, c.nodes, enriched, include_labels=False)

        all_labels = [it.label for it in scr.all_items]
        self.assertFalse(any(lbl.startswith("Scelta interazione ") for lbl in all_labels), f"Unexpected generic choice: {all_labels}")

        actors_zone = next(z for z in scr.zones if z.key == "actors_and_portraits")
        actor_labels = [it.label for it in actors_zone.items]
        self.assertIn("Stemma reame esecutore", actor_labels)
        self.assertIn("Stemma reame bersaglio", actor_labels)
        self.assertIn("Stemma reame mittente", actor_labels)

    def test_synthetic_coa_tooltip_preservation_other_effects_and_real_choice_guard(self) -> None:
        nodes = (
            RawNode(
                widget_id=10,
                name="portrait",
                class_name="CGuiPortraitButton",
                kind=WidgetKind.PORTRAIT,
                label="",
                path="/middle/character_interaction_confirmation_window/affected_characters_accept/recipient/CPdxGuiWidget/CGuiPortraitButton",
                client_point=ScreenPoint(100, 100),
            ),
            RawNode(
                widget_id=11,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                path="/middle/character_interaction_confirmation_window/affected_characters_accept/recipient/CPdxGuiWidget/CPdxGuiButtonGroup",
                static_tooltip="Stemma: Partito d'oro e rosso",
                has_tooltip=True,
                client_point=ScreenPoint(120, 120),
            ),
            RawNode(
                widget_id=12,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                path="/middle/character_interaction_confirmation_window/affected_characters_accept/other_effects/item_0/CPdxGuiWidget/CPdxGuiButtonGroup",
                static_tooltip="Stemma: Croce d'argento",
                has_tooltip=True,
                client_point=ScreenPoint(200, 120),
            ),
            RawNode(
                widget_id=13,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                path="/middle/character_interaction_confirmation_window/affected_characters_accept/other_effects/item_1/CPdxGuiWidget/CPdxGuiButtonGroup",
                static_tooltip="Stemma: Leone rampante",
                has_tooltip=True,
                client_point=ScreenPoint(260, 120),
            ),
            # Real choice inside picker must STAY in choices_and_candidates
            RawNode(
                widget_id=20,
                name="",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="",
                path="/middle/character_interaction_confirmation_window/interaction_window_title_picker/titles_list/CPdxGuiWidget/CPdxGuiButtonGroup",
                client_point=ScreenPoint(400, 300),
            ),
            RawNode(
                widget_id=21,
                name="portrait",
                class_name="CGuiPortraitButton",
                kind=WidgetKind.PORTRAIT,
                label="",
                path="/middle/character_interaction_confirmation_window/interaction_window_title_picker/titles_list/CPdxGuiWidget/CGuiPortraitButton",
                client_point=ScreenPoint(380, 300),
            ),
            # Send button disabled
            RawNode(
                widget_id=30,
                name="send_offer_button",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Invia proposta",
                enabled=False,
                path="/middle/character_interaction_confirmation_window/send_offer_button",
                client_point=ScreenPoint(500, 700),
            ),
        )
        c = RawContainer(container_id=99, layer_name="middle", root_name="character_interaction_confirmation_window", nodes=nodes)
        enriched = enrich_and_aggregate_nodes(nodes)
        scr = classify_interaction_confirmation_window(c, nodes, enriched, include_labels=False)

        actors = next(z for z in scr.zones if z.key == "actors_and_portraits")
        rec_coa = next(it for it in actors.items if it.widget_id == 11)
        self.assertEqual(rec_coa.label, "Stemma reame destinatario")
        self.assertEqual(rec_coa.tooltip, "Stemma: Partito d'oro e rosso")
        self.assertTrue(rec_coa.has_tooltip)

        other_coas = [it for it in actors.items if it.widget_id in (12, 13)]
        self.assertEqual(
            [it.label for it in other_coas],
            ["Stemma reame altro personaggio coinvolto 1", "Stemma reame altro personaggio coinvolto 2"],
        )

        choices = next(z for z in scr.zones if z.key == "choices_and_candidates")
        self.assertTrue(any(it.widget_id == 20 for it in choices.items))


if __name__ == "__main__":
    unittest.main()
