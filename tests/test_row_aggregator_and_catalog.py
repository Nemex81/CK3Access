# -*- coding: UTF-8 -*-
"""Unit tests for window_catalog and row_aggregator (portraits, steppers, list rows)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import RawNode, ScreenPoint, WidgetKind  # noqa: E402
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.window_catalog import SCREEN_TITLES, resolve_path_fallback  # noqa: E402


class TestRowAggregatorAndCatalog(unittest.TestCase):
    def test_catalog_covers_core_and_dlc_windows(self) -> None:
        self.assertEqual(SCREEN_TITLES["lobbyview"], "Selezione Sovrano su Mappa")
        self.assertEqual(SCREEN_TITLES["find_title_view"], "Trova Titolo")
        self.assertEqual(SCREEN_TITLES["trade_window"], "Commercio")
        self.assertEqual(SCREEN_TITLES["holding_view"], "Vista Contea e Dominio")
        self.assertEqual(SCREEN_TITLES["royal_court_window"], "Corte Reale")
        self.assertIn("Modalità mappa: Reami", resolve_path_fallback("/_layer_/lobbyview/map_mode_realms_button/btn"))

    def test_portrait_and_difficulty_stepper_enrichment(self) -> None:
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Conte Gundakar di Innsbruck, 28", interactive=False, path="/_layer_/lobbyview/tab_character/character_name"),
            RawNode(2, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, client_point=ScreenPoint(3400, 700), path="/_layer_/lobbyview/main_characters/tutorial_highlight_main_character_button/CGuiPortraitButton"),
            RawNode(3, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, client_point=ScreenPoint(3140, 520), path="/_layer_/lobbyview/main_characters/liege/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Difficoltà:", interactive=False, sort_y=1719, sort_x=3182, path="/_layer_/lobbyview/game_rules_mini/lbl"),
            RawNode(5, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Normale", interactive=False, sort_y=1719, sort_x=3503, path="/_layer_/lobbyview/game_rules_mini/box/val"),
            RawNode(6, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, width=50, height=50, sort_y=1719, sort_x=3350, client_point=ScreenPoint(3375, 1719), path="/_layer_/lobbyview/game_rules_mini/CPdxGuiWidget/CPdxGuiPushButton"),
            RawNode(7, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, width=50, height=50, sort_y=1719, sort_x=3660, client_point=ScreenPoint(3685, 1719), path="/_layer_/lobbyview/game_rules_mini/CPdxGuiWidget/CPdxGuiPushButton"),
        )
        out = enrich_and_aggregate_nodes(nodes)
        by_id = {n.widget_id: n for n in out}
        self.assertEqual(by_id[2].label, "Ritratto: Conte Gundakar di Innsbruck, 28")
        self.assertEqual(by_id[3].label, "Ritratto: Signore")
        self.assertIn("valore precedente", by_id[6].label)
        self.assertIn("Normale", by_id[6].label)
        self.assertIn("valore successivo", by_id[7].label)

    def test_composite_list_row_aggregation_keeps_rows_distinct(self) -> None:
        # Two rows in a FixedGridBox share identical template paths and only differ by sort_y
        nodes = (
            RawNode(10, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, height=80, sort_y=200, sort_x=500, scrollable=True, path="/_layer_/find_title_view/title_grid/title_button"),
            RawNode(11, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Innsbruck", interactive=False, sort_y=200, sort_x=600, path="/_layer_/find_title_view/title_grid/CPdxGuiTextbox"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Ducato di Tirolo", interactive=False, sort_y=205, sort_x=800, path="/_layer_/find_title_view/title_grid/tier"),
            RawNode(20, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, height=80, sort_y=320, sort_x=500, scrollable=True, path="/_layer_/find_title_view/title_grid/title_button"),
            RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Roma", interactive=False, sort_y=320, sort_x=600, path="/_layer_/find_title_view/title_grid/CPdxGuiTextbox"),
        )
        out = enrich_and_aggregate_nodes(nodes)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0].label, "Contea di Innsbruck, Ducato di Tirolo")
        self.assertEqual(out[1].label, "Contea di Roma")

    def test_councillor_trait_intrigue_and_suggestions_enrichment(self) -> None:
        nodes = (
            RawNode(1, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", interactive=True, path="/middle/character_window/personality_traits/virtue_trait/trait_icon"),
            RawNode(2, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", interactive=True, path="/middle/character_window/traits/inheritable_trait/trait_icon"),
            RawNode(3, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path="/windows_layer/council_window/my_council/councillor_portrait/CGuiPortraitButton"),
            RawNode(4, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Godi", interactive=False, path="/windows_layer/council_window/my_council/title"),
            RawNode(5, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Godi Örvar", interactive=False, path="/windows_layer/council_window/my_council/txt"),
            RawNode(6, "replace", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/council_window/my_council/replace"),
            RawNode(7, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/council_window/my_council/council_position_tasks/btn1"),
            RawNode(8, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/intrigue_window/_icons/btn"),
            RawNode(9, "suggestions_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "6", interactive=True, path="/hud_layer/action_items/suggestions_button"),
        )
        out = enrich_and_aggregate_nodes(nodes)
        by_id = {n.widget_id: n for n in out}
        self.assertIn("Tratto personalità 1 (virtù)", by_id[1].label)
        self.assertEqual(by_id[2].label, "Tratto 2 (ereditario)")
        self.assertEqual(by_id[3].label, "Consigliere: Godi, Godi Örvar")
        self.assertEqual(by_id[6].label, "Sostituisci Godi")
        self.assertEqual(by_id[7].label, "Incarico Godi 1")
        self.assertEqual(by_id[8].label, "Contromisura intrigo 1")
        self.assertEqual(by_id[9].label, "Suggerimenti: 6")


if __name__ == "__main__":
    unittest.main()
