# -*- coding: UTF-8 -*-
"""Tests for Lotto S7.1: character_window opinion, diplomacy zone, and vassals zone."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADDON_APP_MODULES = PROJECT_ROOT / "addon" / "appModules"
if str(ADDON_APP_MODULES) not in sys.path:
    sys.path.insert(0, str(ADDON_APP_MODULES))

from ck3_core.controller import AccessibilityController  # noqa: E402
from ck3_core.help_catalog import build_context_help_entries, build_global_help_categories  # noqa: E402
from ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from ck3_core.opening_summary import build_opening_summary  # noqa: E402
from ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from ck3_core.screen_classifier import classify_containers  # noqa: E402


def _node(
    wid: int,
    name: str,
    path: str,
    label: str = "",
    *,
    cls: str = "CPdxGuiPushButton",
    kind: WidgetKind = WidgetKind.BUTTON,
    interactive: bool = True,
    selected: bool = False,
    enabled: bool = True,
    point: ScreenPoint | None = ScreenPoint(100, 100),
    static_tooltip: str = "",
    y: float = 100.0,
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name=cls,
        kind=kind,
        label=label,
        enabled=enabled,
        selected=selected,
        interactive=interactive,
        client_point=point if interactive else None,
        path=path,
        sort_y=y,
        static_tooltip=static_tooltip,
        has_tooltip=bool(static_tooltip) or interactive,
    )


class TestS71CharacterWindowZones(unittest.TestCase):
    def test_1_opinion_towards_player_and_anticollision_with_include_labels_false(self) -> None:
        cp = "/middle/character_window/main_content"
        nodes = (
            _node(1, "character_name", f"{cp}/character_info/name_and_traits/character_name", "Juighe Arzoccu", kind=WidgetKind.LABEL, interactive=False, y=20.0),
            _node(2, "character_relation_to_you", f"{cp}/character_info/name_and_traits/character_relation_to_you", "Capo delle Spie", kind=WidgetKind.LABEL, interactive=False, y=30.0),
            _node(3, "", f"{cp}/main_characters/tutorial_highlight_main_character_button/CGuiPortraitButton", "", kind=WidgetKind.PORTRAIT, y=80.0),
            _node(
                4,
                "tutorial_highlight_character_view_opinion",
                f"{cp}/main_characters/tutorial_highlight_main_character_button/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion",
                "Opinione: +17",
                cls="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                interactive=False,
                static_tooltip="Tratti compatibili +10, Buon Cancelliere +7",
                y=90.0,
            ),
            _node(
                5,
                "tutorial_highlight_character_view_opinion",
                f"{cp}/main_characters/liege_etc_area/liege_opinion/tutorial_highlight_character_view_opinion",
                "-9",
                cls="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                interactive=False,
                y=150.0,
            ),
            _node(6, "", f"{cp}/main_characters/container_secondary/CGuiPortraitButton", "Coniuge", kind=WidgetKind.PORTRAIT, y=200.0),
            _node(7, "button_close", f"{cp}/button_close", "Chiudi", y=10.0),
        )
        enr = enrich_and_aggregate_nodes(nodes)
        scr = classify_containers((RawContainer(10, "middle", "character_window", enr),), include_labels=False)[0][0]
        by_zone = {z.key: z for z in scr.zones}
        self.assertIn("stats_and_traits", by_zone)
        stats_labels = [w.label for w in by_zone["stats_and_traits"].items]
        self.assertTrue(any("Sua opinione verso di te: +17" in lbl for lbl in stats_labels))
        self.assertFalse(any("-9" in lbl for lbl in stats_labels))
        op_widget = next(w for w in by_zone["stats_and_traits"].items if w.name == "tutorial_highlight_character_view_opinion")
        self.assertEqual(op_widget.label, "Dettaglio opinione, premi Invio o Diviso")
        self.assertIn("Tratti compatibili +10", op_widget.tooltip)
        self.assertIn("Sua opinione verso di te: +17", scr.summary_text)
        self.assertIn("Capo delle Spie", scr.summary_text)
        self.assertIn("Sua opinione verso di te: +17", build_opening_summary(scr))
        self.assertIn("relations_and_court", by_zone)
        self.assertTrue(any("Coniuge" in w.label for w in by_zone["relations_and_court"].items))

        # Own ruler sheet without tutorial_highlight_character_view_opinion: fail-closed
        own_nodes = tuple(n for n in nodes if n.widget_id != 4)
        own_scr = classify_containers((RawContainer(11, "middle", "character_window", enrich_and_aggregate_nodes(own_nodes)),), include_labels=False)[0][0]
        self.assertNotIn("Sua opinione verso di te", own_scr.summary_text)

    def test_2_diplomacy_zone_with_header_plus_count_warscore_and_empty_guard(self) -> None:
        cp = "/middle/character_window/main_content"
        nodes = (
            _node(1, "character_name", f"{cp}/character_info/character_name", "Re Guido", kind=WidgetKind.LABEL, interactive=False, y=20.0),
            _node(2, "family_button", f"{cp}/tabs/family_button", "Famiglia, 4", kind=WidgetKind.TAB, selected=True, y=300.0),
            _node(
                3,
                "",
                f"{cp}/CPdxGuiWidget/realm_info/diplomacy_items/diplomacy/CPdxGuiPushButton",
                "Diplomazia, +3",
                y=210.0,
            ),
            _node(
                4,
                "",
                f"{cp}/CPdxGuiWidget/realm_info/diplomacy_items/diplomacy/diplomacy_items/CPdxGuiButtonGroup",
                "",
                kind=WidgetKind.BUTTON_GROUP,
                y=240.0,
            ),
            _node(
                5,
                "warscore",
                f"{cp}/diplomacy_expanded/diplomacy_items/warscore",
                "+42%",
                kind=WidgetKind.LABEL,
                interactive=False,
                y=250.0,
            ),
            _node(6, "button_close", f"{cp}/button_close", "Chiudi", y=10.0),
        )
        enr = enrich_and_aggregate_nodes(nodes)
        scr = classify_containers((RawContainer(20, "middle", "character_window", enr),), include_labels=False)[0][0]
        zone_keys = [z.key for z in scr.zones]
        self.assertEqual(zone_keys[1], "tabs")
        self.assertEqual(zone_keys[2], "active_wars")
        self.assertEqual(zone_keys[3], "diplomacy")
        war_labels = [w.label for w in scr.zones[2].items]
        dip_labels = [w.label for w in scr.zones[3].items]
        self.assertIn("Punteggio guerra: +42%", war_labels)
        self.assertIn("Diplomazia (+3 rapporti): espandi o comprimi elenco completo", dip_labels)
        self.assertTrue(any("Relazione diplomatica" in lbl for lbl in dip_labels))

        # No war nodes -> active_wars zone not emitted
        no_war = tuple(n for n in nodes if n.widget_id != 5)
        scr_peace = classify_containers((RawContainer(22, "middle", "character_window", enrich_and_aggregate_nodes(no_war)),), include_labels=False)[0][0]
        self.assertNotIn("active_wars", [z.key for z in scr_peace.zones])

        # No diplomacy nodes -> neither active_wars nor diplomacy zone emitted
        no_dip = tuple(n for n in nodes if n.widget_id not in (3, 4, 5))
        scr_empty = classify_containers((RawContainer(21, "middle", "character_window", enrich_and_aggregate_nodes(no_dip)),), include_labels=False)[0][0]
        self.assertNotIn("active_wars", [z.key for z in scr_empty.zones])
        self.assertNotIn("diplomacy", [z.key for z in scr_empty.zones])

    def test_3_vassals_zone_open_compact_vs_closed_proxy_and_tab_routing(self) -> None:
        cp = "/middle/character_window/main_content"
        # Tab Sudditi open (compact list without /characters_grid/ + spouse in /main_characters/)
        nodes_open = (
            _node(1, "character_name", f"{cp}/character_info/character_name", "Imperatore", kind=WidgetKind.LABEL, interactive=False, y=20.0),
            _node(2, "family_button", f"{cp}/tabs/family_button", "Famiglia, 3", kind=WidgetKind.TAB, selected=False, y=300.0),
            _node(3, "vassals_button", f"{cp}/tabs/vassals_button", "Sudditi, 2", kind=WidgetKind.TAB, selected=True, y=300.0),
            _node(4, "vassal_sort_options", f"{cp}/character_list/vassal_sort_options", "Ordina per forza", kind=WidgetKind.DROPDOWN, y=340.0),
            _node(5, "", f"{cp}/character_list/CPdxGuiFixedGridBox/CGuiPortraitButton", "Duca Ugo", kind=WidgetKind.PORTRAIT, y=380.0),
            _node(6, "", f"{cp}/character_list/CPdxGuiFixedGridBox/powerful_vassal_lbl", "Vassallo potente", kind=WidgetKind.LABEL, interactive=False, y=390.0),
            _node(7, "trait_icon", f"{cp}/character_list/characters_grid/trait_icon", "Coraggioso", y=410.0),
            _node(8, "", f"{cp}/main_characters/container_secondary/CGuiPortraitButton", "Coniuge", kind=WidgetKind.PORTRAIT, y=180.0),
            _node(9, "button_close", f"{cp}/button_close", "Chiudi", y=10.0),
        )
        scr_open = classify_containers((RawContainer(30, "middle", "character_window", enrich_and_aggregate_nodes(nodes_open)),), include_labels=False)[0][0]
        by_open = {z.key: z for z in scr_open.zones}
        self.assertIn("vassals", by_open)
        v_labels = [w.label for w in by_open["vassals"].items]
        self.assertTrue(any("Ordina per forza" in lbl for lbl in v_labels))
        self.assertTrue(any("Duca Ugo" in lbl for lbl in v_labels))
        self.assertTrue(any("Vassallo potente" in lbl for lbl in v_labels))
        self.assertIn("character_grid_details", by_open)
        self.assertIn("relations_and_court", by_open)
        self.assertTrue(any("Coniuge" in w.label for w in by_open["relations_and_court"].items))
        self.assertFalse(any("Duca Ugo" in w.label for w in by_open["relations_and_court"].items))

        # Tab Sudditi closed -> proxy button with unique widget_id
        nodes_closed = (
            _node(1, "character_name", f"{cp}/character_info/character_name", "Imperatore", kind=WidgetKind.LABEL, interactive=False, y=20.0),
            _node(2, "family_button", f"{cp}/tabs/family_button", "Famiglia, 3", kind=WidgetKind.TAB, selected=True, y=300.0),
            _node(3, "vassals_button", f"{cp}/tabs/vassals_button", "Sudditi, 2", kind=WidgetKind.TAB, selected=False, point=ScreenPoint(600, 300), y=300.0),
            _node(4, "", f"{cp}/family/CGuiPortraitButton", "Figlio", kind=WidgetKind.PORTRAIT, y=380.0),
            _node(5, "button_close", f"{cp}/button_close", "Chiudi", y=10.0),
        )
        scr_closed = classify_containers((RawContainer(31, "middle", "character_window", enrich_and_aggregate_nodes(nodes_closed)),), include_labels=False)[0][0]
        by_closed = {z.key: z for z in scr_closed.zones}
        self.assertIn("vassals", by_closed)
        proxy_btn = by_closed["vassals"].items[0]
        self.assertEqual(proxy_btn.name, "open_vassals_tab_proxy:vassals_button")
        self.assertEqual(proxy_btn.label, "Apri elenco Sudditi, 2")
        self.assertNotEqual(proxy_btn.widget_id, 3)
        self.assertEqual(proxy_btn.client_point, ScreenPoint(600, 300))
        all_ids = [w.widget_id for w in scr_closed.all_items]
        self.assertEqual(len(all_ids), len(set(all_ids)))

        # _resolve_tab_target_zone routes vassals/subordinates to vassals and family/court to relations_and_court
        vass_idx = next(i for i, z in enumerate(scr_open.zones) if z.key == "vassals")
        rel_idx = next(i for i, z in enumerate(scr_open.zones) if z.key == "relations_and_court")
        self.assertEqual(AccessibilityController._resolve_tab_target_zone(scr_open, ("tabs", "vassals_button", "Sudditi, 2")), vass_idx)
        self.assertEqual(AccessibilityController._resolve_tab_target_zone(scr_open, ("tabs", "subordinates_button", "Sottoposti, 1")), vass_idx)
        self.assertEqual(AccessibilityController._resolve_tab_target_zone(scr_open, ("tabs", "family_button", "Famiglia, 3")), rel_idx)

    def test_4_window_actions_last_help_and_encoding_contracts(self) -> None:
        cp = "/middle/character_window/main_content"
        nodes = (
            _node(1, "character_name", f"{cp}/character_info/character_name", "Duca", kind=WidgetKind.LABEL, interactive=False, y=20.0),
            _node(2, "vassals_button", f"{cp}/tabs/vassals_button", "Sudditi, 1", kind=WidgetKind.TAB, selected=False, y=300.0),
            _node(3, "button_close", f"{cp}/button_close", "Chiudi", y=10.0),
        )
        scr = classify_containers((RawContainer(40, "middle", "character_window", enrich_and_aggregate_nodes(nodes)),), include_labels=False)[0][0]
        self.assertEqual(scr.zones[1].key, "tabs")
        self.assertEqual(scr.zones[-1].key, "window_actions")

        cats = build_global_help_categories()
        self.assertEqual(len(cats), 6)
        _, ctx_entries = build_context_help_entries(scr)
        ctx_text = " ".join(f"{e.keys} {e.description}" for e in ctx_entries)
        self.assertIn("Guerre e Conflitti in Corso (se presenti), Diplomazia e Alleanze", ctx_text)
        self.assertIn("Territori e Confini", ctx_text)
        self.assertIn("Vassalli e Sottoposti", ctx_text)

        for p in (
            ADDON_APP_MODULES / "ck3_core" / "gameplay_classifier.py",
            ADDON_APP_MODULES / "ck3_core" / "controller.py",
            ADDON_APP_MODULES / "ck3_core" / "help_catalog.py",
            PROJECT_ROOT / "tests" / "test_s7_1_character_window_zones.py",
            PROJECT_ROOT / "tests" / "test_v102_live_session_fixes.py",
        ):
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {p}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Lone LF in {p}")


if __name__ == "__main__":
    unittest.main()
