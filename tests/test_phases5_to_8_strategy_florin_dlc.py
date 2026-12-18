# -*- coding: UTF-8 -*-
"""Tests for Phases 5-8: Strategic Pillars, Activities/Court 2D, Florin 1.21 Economy/Church, DLC & MP."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import RawContainer, RawNode, ScreenPoint, WidgetKind  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402


class TestPhases5To8StrategyFlorinDLC(unittest.TestCase):
    def test_phase5_lifestyle_faith_culture_dynasty_inspectives(self) -> None:
        ls_nodes = (
            RawNode(1, "perk_unlocked", "CPdxGuiWidget", WidgetKind.BUTTON, "Stratega (sbloccato)", interactive=True, selected=True, client_point=ScreenPoint(300, 300), width=64, height=64),
        )
        faith_nodes = (
            RawNode(2, "tenet_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/faith_window/tenet", client_point=ScreenPoint(200, 200), width=130, height=200),
        )
        cult_nodes = (
            RawNode(3, "tradition_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/culture_window/tradition", client_point=ScreenPoint(250, 250), width=120, height=80),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(501, "windows_layer", "character_lifestyle_window", ls_nodes),
                RawContainer(502, "windows_layer", "faith_window", faith_nodes),
                RawContainer(503, "windows_layer", "culture_window", cult_nodes),
            ],
            include_labels=False,
        )
        ls = [s for s in scrs if s.screen_key == "character_lifestyle_window"][0]
        fa = [s for s in scrs if s.screen_key == "faith_window"][0]
        cu = [s for s in scrs if s.screen_key == "culture_window"][0]
        self.assertEqual(ls.zones[0].title, "Focus e Perk Stile di Vita")
        self.assertIn("Stratega (sbloccato)", [w.label for w in ls.all_items])
        self.assertIn("Dogma fede 1", [w.label for w in fa.all_items])
        self.assertIn("Tradizione culturale 1", [w.label for w in cu.all_items])

    def test_phase6_royal_court_filters_3d_scene_and_exposes_2d_controls(self) -> None:
        rc_nodes = (
            RawNode(10, "fps_help", "CPdxGuiPushButton", WidgetKind.BUTTON, "Muovi camera FPS", interactive=True, path="/royal_court/royal_court_window/court_scene_image/fps_help", client_point=ScreenPoint(900, 500), width=40, height=40),
            RawNode(11, "button_hold_court_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/royal_court/royal_court_window/actions", client_point=ScreenPoint(200, 700), width=180, height=48),
            RawNode(12, "tab_grandeur_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.TAB, "Grandiosità di Corte", interactive=True, path="/royal_court/royal_court_window/tabs", client_point=ScreenPoint(300, 100), width=120, height=40),
        )
        scrs, _, _ = classify_containers(
            [RawContainer(601, "royal_court", "royal_court_window", rc_nodes)],
            include_labels=False,
        )
        rc = scrs[0]
        labels = [w.label for w in rc.all_items]
        self.assertNotIn("Muovi camera FPS", labels)
        self.assertIn("Tieni Corte", labels)
        self.assertIn("Grandiosità di Corte", labels)

    def test_phase7_florin_121_and_phase8_dlc_windows(self) -> None:
        trade_nodes = (
            RawNode(20, "create_profit_route", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, client_point=ScreenPoint(300, 400), width=200, height=42),
        )
        guelph_nodes = (
            RawNode(21, "catalyst_history_toggle", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "", interactive=True, client_point=ScreenPoint(400, 200), width=160, height=32),
        )
        admin_nodes = (
            RawNode(22, "open_themes_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Temi", interactive=True, client_point=ScreenPoint(200, 120), width=120, height=38),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(701, "windows_layer", "trade_window", trade_nodes),
                RawContainer(702, "windows_layer", "window_gdp_guelph_ghibelline", guelph_nodes),
                RawContainer(801, "windows_layer", "government_administration_window", admin_nodes),
            ],
            include_labels=False,
        )
        tr = [s for s in scrs if s.screen_key == "trade_window"][0]
        gg = [s for s in scrs if s.screen_key == "window_gdp_guelph_ghibelline"][0]
        ad = [s for s in scrs if s.screen_key == "government_administration_window"][0]
        self.assertEqual(tr.zones[0].title, "Panoramica e Azioni Commerciali")
        self.assertIn("Crea Rotta di Profitto", [w.label for w in tr.all_items])
        self.assertEqual(gg.title, "Conflitto Guelfi e Ghibellini")
        self.assertIn("Cronologia Catalizzatori", [w.label for w in gg.all_items])
        self.assertEqual(ad.title, "Amministrazione Imperiale")


if __name__ == "__main__":
    unittest.main()
