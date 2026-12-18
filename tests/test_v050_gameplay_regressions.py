# -*- coding: UTF-8 -*-
"""Adversarial regression tests for v0.5.0 covering live findings R-09 through R-16."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class TestV050GameplayRegressions(unittest.TestCase):
    def test_court_window_characters_grid_isolation_and_filter_labels(self) -> None:
        base_card = "/windows_layer/court_window/CPdxGuiVBoxLayout/court/character_list/characters_scroll_area/characters_grid/CPdxGuiWidget"
        sort_base = "/windows_layer/court_window/CPdxGuiVBoxLayout/court/character_list/sort_buttons"
        nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Corte", interactive=False, path="/windows_layer/court_window/header/header_text"),
            RawNode(2, "filters", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=50, height=50, sort_y=511, sort_x=2675, client_point=ScreenPoint(2700, 536), path=f"{sort_base}/filters"),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ostaggio", width=380, height=66, sort_y=511, sort_x=3078, client_point=ScreenPoint(3268, 544), path=f"{sort_base}/court_sort_options/CPdxGuiPushButton"),
            RawNode(4, "sort_order", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=50, height=50, sort_y=511, sort_x=3303, client_point=ScreenPoint(3328, 536), path=f"{sort_base}/sort_order"),
            RawNode(5, "skill_diplomacy", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=64, height=64, sort_y=512, sort_x=3400, client_point=ScreenPoint(3432, 544), path=f"{sort_base}/skill_diplomacy"),
            RawNode(6, "skill_martial", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=64, height=64, sort_y=512, sort_x=3464, client_point=ScreenPoint(3496, 544), path=f"{sort_base}/skill_martial"),
            RawNode(7, "skill_stewardship", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=64, height=64, sort_y=512, sort_x=3528, client_point=ScreenPoint(3560, 544), path=f"{sort_base}/skill_stewardship"),
            RawNode(8, "skill_intrigue", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=64, height=64, sort_y=512, sort_x=3592, client_point=ScreenPoint(3624, 544), path=f"{sort_base}/skill_intrigue"),
            RawNode(9, "skill_learning", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=64, height=64, sort_y=512, sort_x=3656, client_point=ScreenPoint(3688, 544), path=f"{sort_base}/skill_learning"),
            # Card 1: Magnús (+11, guest + skills 8,18,12,0,13 + recruit button + trait + rite + Norrena)
            RawNode(100, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", sort_y=580, sort_x=2658, width=200, height=250, client_point=ScreenPoint(2758, 705), path=f"{base_card}/CGuiPortraitButton"),
            RawNode(101, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "+11", interactive=False, sort_y=780, sort_x=2759, path=f"{base_card}/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            RawNode(102, "name", "CPdxGuiTextbox", WidgetKind.LABEL, "Magnús", interactive=False, sort_y=590, sort_x=2900, path=f"{base_card}/name"),
            RawNode(103, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "8", interactive=False, sort_y=615, sort_x=3400, path=f"{base_card}/skills_grid/value"),
            RawNode(104, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "18", interactive=False, sort_y=615, sort_x=3464, path=f"{base_card}/skills_grid/value"),
            RawNode(105, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "12", interactive=False, sort_y=615, sort_x=3528, path=f"{base_card}/skills_grid/value"),
            RawNode(106, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "0", interactive=False, sort_y=615, sort_x=3592, path=f"{base_card}/skills_grid/value"),
            RawNode(107, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "13", interactive=False, sort_y=615, sort_x=3656, path=f"{base_card}/skills_grid/value"),
            RawNode(108, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Ospite. Un eccezionale Combattente (22 Maestria)", interactive=False, sort_y=650, sort_x=2900, path=f"{base_card}/relation"),
            RawNode(109, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_y=728, sort_x=2878, width=80, height=80, client_point=ScreenPoint(2918, 768), path=f"{base_card}/CPdxGuiPushButton"),
            RawNode(110, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Norrena", sort_y=720, sort_x=2944, width=112, height=112, client_point=ScreenPoint(2944, 770), path=f"{base_card}/CPdxGuiButtonGroup"),
            RawNode(111, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", sort_y=742, sort_x=3118, width=60, height=60, client_point=ScreenPoint(3118, 742), path=f"{base_card}/traits_grid_five/normal_trait/trait_icon"),
            RawNode(112, "rite_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_y=770, sort_x=3518, width=80, height=80, client_point=ScreenPoint(3518, 770), path=f"{base_card}/rite_button"),
            # Card 2: Hrafna-Flóki (-28)
            RawNode(200, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", sort_y=840, sort_x=2658, width=200, height=250, client_point=ScreenPoint(2758, 965), path=f"{base_card}/CGuiPortraitButton"),
            RawNode(201, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "-28", interactive=False, sort_y=1040, sort_x=2759, path=f"{base_card}/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            RawNode(202, "name", "CPdxGuiTextbox", WidgetKind.LABEL, "Hrafna-Flóki Þyli", interactive=False, sort_y=850, sort_x=2900, path=f"{base_card}/name"),
            RawNode(203, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "4", interactive=False, sort_y=875, sort_x=3400, path=f"{base_card}/skills_grid/value"),
            RawNode(204, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "8", interactive=False, sort_y=875, sort_x=3464, path=f"{base_card}/skills_grid/value"),
            RawNode(205, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "2", interactive=False, sort_y=875, sort_x=3528, path=f"{base_card}/skills_grid/value"),
            RawNode(206, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "16", interactive=False, sort_y=875, sort_x=3592, path=f"{base_card}/skills_grid/value"),
            RawNode(207, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "8", interactive=False, sort_y=875, sort_x=3656, path=f"{base_card}/skills_grid/value"),
            RawNode(208, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Amministratore e Campione", interactive=False, sort_y=910, sort_x=2900, path=f"{base_card}/relation"),
            RawNode(210, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Norrena", sort_y=980, sort_x=2944, width=112, height=112, client_point=ScreenPoint(2944, 1028), path=f"{base_card}/CPdxGuiButtonGroup"),
            RawNode(211, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", sort_y=1030, sort_x=3038, width=60, height=60, client_point=ScreenPoint(3038, 1030), path=f"{base_card}/traits_grid_five/sin_trait/trait_icon"),
            RawNode(212, "rite_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_y=1030, sort_x=3518, width=80, height=80, client_point=ScreenPoint(3518, 1030), path=f"{base_card}/rite_button"),
            # Card 3: Vigdis (+86, duplicate skills 8,8,8,8,11)
            RawNode(300, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", sort_y=1100, sort_x=2658, width=200, height=250, client_point=ScreenPoint(2758, 1225), path=f"{base_card}/CGuiPortraitButton"),
            RawNode(301, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "+86", interactive=False, sort_y=1300, sort_x=2759, path=f"{base_card}/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            RawNode(302, "name", "CPdxGuiTextbox", WidgetKind.LABEL, "Contessa Vigdis di Montaigu", interactive=False, sort_y=1110, sort_x=2900, path=f"{base_card}/name"),
            RawNode(303, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "8", interactive=False, sort_y=1135, sort_x=3400, path=f"{base_card}/skills_grid/value"),
            RawNode(304, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "8", interactive=False, sort_y=1135, sort_x=3464, path=f"{base_card}/skills_grid/value"),
            RawNode(305, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "8", interactive=False, sort_y=1135, sort_x=3528, path=f"{base_card}/skills_grid/value"),
            RawNode(306, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "8", interactive=False, sort_y=1135, sort_x=3592, path=f"{base_card}/skills_grid/value"),
            RawNode(307, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "11", interactive=False, sort_y=1135, sort_x=3656, path=f"{base_card}/skills_grid/value"),
            RawNode(308, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Moglie e Jarl", interactive=False, sort_y=1170, sort_x=2900, path=f"{base_card}/relation"),
            RawNode(310, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Norrena", sort_y=1240, sort_x=2944, width=112, height=112, client_point=ScreenPoint(2944, 1290), path=f"{base_card}/CPdxGuiButtonGroup"),
        )
        screens, _, _ = classify_containers([RawContainer(10, "windows_layer", "court_window", nodes)], include_labels=True)
        scr = screens[0]
        by_zone = {z.key: z for z in scr.zones}

        # Filter bar: no false stepper, all 5 skill sort buttons labeled
        filter_lbls = [it.label for it in by_zone["search_and_filters"].items]
        self.assertIn("Filtri", filter_lbls)
        self.assertIn("Inverti ordine elenco", filter_lbls)
        self.assertIn("Ordina per Diplomazia", filter_lbls)
        self.assertIn("Ordina per Erudizione", filter_lbls)
        self.assertFalse(any("valore precedente" in lbl or "valore successivo" in lbl for lbl in filter_lbls))

        # Main list: zero orphan numbers, strict per-card opinion + all 5 skills
        main_items = by_zone["main"].items
        self.assertFalse(any(it.kind == WidgetKind.LABEL and it.label.isdigit() for it in main_items))
        portraits = [it for it in main_items if it.kind == WidgetKind.PORTRAIT]
        self.assertEqual(len(portraits), 3)
        self.assertIn("Magnús", portraits[0].label)
        self.assertIn("Opinione +11", portraits[0].label)
        self.assertNotIn("-28", portraits[0].label)
        self.assertIn("Hrafna-Flóki", portraits[1].label)
        self.assertIn("Opinione -28", portraits[1].label)
        self.assertNotIn("+11", portraits[1].label)
        self.assertIn("Contessa Vigdis", portraits[2].label)
        self.assertIn("Opinione +86", portraits[2].label)
        self.assertIn("Diplomazia 8, Marziale 8, Amministrazione 8, Intrigo 8, Erudizione 11", portraits[2].label)
        self.assertTrue(any(it.label == "Recluta a corte: Magnús" for it in main_items))

        # Secondary details zone gets traits, rites, and house/culture groups labeled by character
        detail_lbls = [it.label for it in by_zone["character_grid_details"].items]
        self.assertIn("Magnús: Tratto 1", detail_lbls)
        self.assertIn("Hrafna-Flóki Þyli: Tratto 1 (peccato)", detail_lbls)
        self.assertIn("Fede e rito di Hrafna-Flóki Þyli", detail_lbls)

    def test_holding_view_with_open_district_subwindow_and_without(self) -> None:
        base_main = "/windows_layer/holding_view/CPdxGuiVBoxLayout/window_content/CPdxGuiVBoxLayout"
        base_sub = "/windows_layer/holding_view/CPdxGuiWindow/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout"
        main_nodes = (
            RawNode(1, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Montaigu", interactive=False, path=f"{base_main}/county_header/CPdxGuiTextbox"),
            RawNode(2, "your_county", "CPdxGuiTextbox", WidgetKind.LABEL, "La tua Contea", interactive=False, path=f"{base_main}/county_header/your_county"),
            RawNode(3, "button_go_to", "CPdxGuiPushButton", WidgetKind.BUTTON, "Centra visuale sulla mappa", width=60, height=60, sort_y=910, sort_x=1056, client_point=ScreenPoint(1056, 910), path=f"{base_main}/county_header/button_go_to"),
            RawNode(4, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", width=60, height=60, sort_y=910, sort_x=1236, client_point=ScreenPoint(1236, 910), path=f"{base_main}/county_header/button_close"),
            RawNode(5, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", width=160, height=200, sort_y=1124, sort_x=102, client_point=ScreenPoint(102, 1224), path=f"{base_main}/county_info/holder_info/CGuiPortraitButton"),
            RawNode(6, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Francese", width=125, height=42, sort_y=1187, sort_x=316, client_point=ScreenPoint(316, 1187), path=f"{base_main}/county_info/CPdxGuiButtonGroup"),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "(0%)", interactive=False, sort_y=1187, sort_x=417, path=f"{base_main}/county_info/CPdxGuiTextbox"),
            RawNode(8, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Cristianesimo carolingio", width=260, height=33, sort_y=1242, sort_x=388, client_point=ScreenPoint(388, 1242), path=f"{base_main}/county_info/CPdxGuiButtonGroup"),
            RawNode(9, "", "CPdxGuiTextbox", WidgetKind.LABEL, "-21", interactive=False, sort_y=1283, sort_x=684, path=f"{base_main}/county_info/county_stats/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(10, "", "CPdxGuiTextbox", WidgetKind.LABEL, "35", interactive=False, sort_y=1283, sort_x=807, path=f"{base_main}/county_info/county_stats/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(11, "", "CPdxGuiTextbox", WidgetKind.LABEL, "5", interactive=False, sort_y=1283, sort_x=931, path=f"{base_main}/county_info/county_stats/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "+66", interactive=False, sort_y=1283, sort_x=1080, path=f"{base_main}/county_info/county_stats/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(13, "", "CPdxGuiTextbox", WidgetKind.LABEL, "-5", interactive=False, sort_y=1283, sort_x=1216, path=f"{base_main}/county_info/county_stats/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(14, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Montaigu", interactive=False, sort_y=1486, sort_x=341, path=f"{base_main}/holding_info/CPdxGuiTextbox"),
            RawNode(15, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Il tuo Possedimento Castello", interactive=False, sort_y=1552, sort_x=407, path=f"{base_main}/holding_info/CPdxGuiTextbox"),
            RawNode(16, "county_view_market_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "3º", width=200, height=96, sort_y=1502, sort_x=1188, client_point=ScreenPoint(1188, 1502), path=f"{base_main}/holding_info/holding_stats_sidebar/county_view_market_button"),
            RawNode(17, "", "CPdxGuiTextbox", WidgetKind.LABEL, "1", interactive=False, sort_y=1519, sort_x=965, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiIcon/CPdxGuiTextbox"),
            RawNode(18, "", "CPdxGuiTextbox", WidgetKind.LABEL, "+1.1", interactive=False, sort_y=1588, sort_x=1118, path=f"{base_main}/holding_info/holding_stats_sidebar/tutorial_highlight_holding_view_taxes_box/CPdxGuiTextbox"),
            RawNode(19, "", "CPdxGuiTextbox", WidgetKind.LABEL, "233", interactive=False, sort_y=1652, sort_x=1015, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(20, "", "CPdxGuiTextbox", WidgetKind.LABEL, "11", interactive=False, sort_y=1652, sort_x=1217, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiVBoxLayout/tutorial_highlight_holding_view_loot_box/CPdxGuiTextbox"),
            RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "10", interactive=False, sort_y=1716, sort_x=1015, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(22, "", "CPdxGuiTextbox", WidgetKind.LABEL, "4.72K", interactive=False, sort_y=1716, sort_x=1217, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(23, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Pianure", interactive=False, sort_y=1849, sort_x=1132, path=f"{base_main}/holding_info/holding_stats_sidebar/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(24, "holding_district_button_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "2, 181", width=384, height=168, sort_y=2044, sort_x=1088, client_point=ScreenPoint(1088, 2044), path=f"{base_main}/holding_info/holding_stats_sidebar/holding_district_button_tutorial_uses_this"),
            # Duplicate district container + inner district_button / non_operational_district_button pairs
            RawNode(25, "resource_district", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=136, height=136, sort_y=1932, sort_x=88, client_point=ScreenPoint(88, 1932), path=f"{base_main}/holding_info/holding_view_buildings_area/CPdxGuiFlowContainer/resource_district"),
            RawNode(26, "district_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Distretto", width=136, height=136, sort_y=1932, sort_x=88, client_point=ScreenPoint(88, 1932), path=f"{base_main}/holding_info/holding_view_buildings_area/CPdxGuiFlowContainer/resource_district/district_button"),
            RawNode(27, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=136, height=136, sort_y=2072, sort_x=88, client_point=ScreenPoint(88, 2072), path=f"{base_main}/holding_info/holding_view_buildings_area/regular_districts_tutorial_uses_this/CPdxGuiPushButton"),
            RawNode(28, "district_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Distretto", selected=True, width=136, height=136, sort_y=2072, sort_x=88, client_point=ScreenPoint(88, 2072), path=f"{base_main}/holding_info/holding_view_buildings_area/regular_districts_tutorial_uses_this/CPdxGuiPushButton/district_button"),
            RawNode(29, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=136, height=136, sort_y=2072, sort_x=228, client_point=ScreenPoint(228, 2072), path=f"{base_main}/holding_info/holding_view_buildings_area/regular_districts_tutorial_uses_this/CPdxGuiPushButton"),
            RawNode(30, "non_operational_district_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", enabled=True, width=136, height=136, sort_y=2072, sort_x=228, client_point=ScreenPoint(228, 2072), path=f"{base_main}/holding_info/holding_view_buildings_area/regular_districts_tutorial_uses_this/CPdxGuiPushButton/non_operational_district_button"),
        )
        sub_nodes = (
            RawNode(50, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Distretto militare", interactive=False, path=f"{base_sub}/header/header_text"),
            RawNode(51, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", width=60, height=60, sort_y=892, sort_x=2364, client_point=ScreenPoint(2364, 892), path=f"{base_sub}/header/button_close"),
            RawNode(52, "replace_district", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=80, height=80, sort_y=1006, sort_x=2338, client_point=ScreenPoint(2338, 1006), path=f"{base_sub}/replace_district"),
            RawNode(53, "building_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, width=154, height=154, sort_y=1123, sort_x=1469, client_point=ScreenPoint(1469, 1123), path=f"{base_sub}/CPdxGuiWidget/building_button"),
            RawNode(54, "building_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=120, height=120, sort_y=1140, sort_x=1614, client_point=ScreenPoint(1614, 1140), path=f"{base_sub}/buildings_grid/building_button"),
            RawNode(55, "", "CPdxGuiTextbox", WidgetKind.LABEL, "1/1", interactive=False, sort_y=1164, sort_x=1748, path=f"{base_sub}/CPdxGuiTextbox"),
            RawNode(56, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Campi di Addestramento", interactive=False, sort_y=1244, sort_x=1903, path=f"{base_sub}/CPdxGuiTextbox"),
            RawNode(57, "current_building", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, width=120, height=52, sort_y=1296, sort_x=1456, client_point=ScreenPoint(1456, 1296), path=f"{base_sub}/current_building"),
            RawNode(58, "next_building", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=80, height=52, sort_y=1296, sort_x=1556, client_point=ScreenPoint(1556, 1296), path=f"{base_sub}/next_building"),
            RawNode(59, "track_icon", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=64, height=52, sort_y=1296, sort_x=1628, client_point=ScreenPoint(1628, 1296), path=f"{base_sub}/level_track_next/track_icon"),
            RawNode(60, "track_icon", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=64, height=52, sort_y=1296, sort_x=1692, client_point=ScreenPoint(1692, 1296), path=f"{base_sub}/level_track_next/track_icon"),
            RawNode(61, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Questo Possedimento:, Imposte civiche: +0.10/mese", interactive=False, path=f"{base_sub}/upgrade/CPdxGuiTextbox"),
            RawNode(62, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Metti in coda il miglioramento", width=340, height=66, sort_y=2093, sort_x=2044, client_point=ScreenPoint(2044, 2093), path=f"{base_sub}/upgrade/main_construction_button/CPdxGuiPushButton"),
            RawNode(63, "", "CPdxGuiTextbox", WidgetKind.LABEL, "oro 100", interactive=False, sort_y=2093, sort_x=1624, path=f"{base_sub}/upgrade/CPdxGuiTextbox"),
            RawNode(64, "", "CPdxGuiTextbox", WidgetKind.LABEL, "tempo 8 mesi", interactive=False, sort_y=2092, sort_x=1758, path=f"{base_sub}/upgrade/CPdxGuiTextbox"),
        )

        screens, _, _ = classify_containers([RawContainer(99, "windows_layer", "holding_view", main_nodes + sub_nodes)], include_labels=False)
        self.assertEqual([s.screen_key for s in screens], ["holding_district_view", "holding_view"])

        dist_scr, hold_scr = screens[0], screens[1]
        d_zones = {z.key: z for z in dist_scr.zones}
        d_lbls = [it.label for it in d_zones["building_construction"].items]
        self.assertIn("Campi di Addestramento", d_lbls[0])
        self.assertIn("Spazi edificio 1/1", d_lbls[0])
        self.assertEqual(d_lbls[1], "Metti in coda il miglioramento: Campi di Addestramento (oro 100, tempo 8 mesi)")
        track_lbls = [it.label for it in d_zones["level_track"].items]
        self.assertIn("Traccia potenziamento livello 1", track_lbls)
        self.assertIn("Traccia potenziamento livello 2", track_lbls)
        self.assertIn("Cambia tipo di distretto", d_lbls)
        self.assertFalse(any("valore precedente" in lbl for lbl in d_lbls))
        self.assertEqual(d_zones["window_actions"].items[0].label, "Chiudi pannello distretto")

        h_zones = {z.key: z for z in hold_scr.zones}
        info_lbls = [it.label for it in h_zones["county_and_holding_info"].items]
        self.assertIn("Opinione popolare -21, Controllo 35, Prosperità 5, Produzione +66, Fabbisogni mercato -5", info_lbls[0])
        self.assertIn("Dimensione insediamento 1, Tasse +1.1, Leve 233, Bottino 11, Resistenza epidemie 10, Limite rifornimenti 4.72K, Terreno Pianure, Mercato 3º", info_lbls[1])
        self.assertIn("Cultura contea: Francese (0%)", info_lbls)
        self.assertIn("Fede contea: Cristianesimo carolingio", info_lbls)
        self.assertIn("Mercato contea: posizione 3º", info_lbls)

        dist_items = h_zones["districts_and_buildings"].items
        self.assertEqual(
            [it.label for it in dist_items],
            [
                "Distretto Principale: Fortezza 2, Guarnigione 181",
                "Distretto Risorse",
                "Distretto Regolare 1",
                "Distretto Regolare 2 (non operativo)",
            ],
        )
        self.assertTrue(dist_items[2].selected)
        self.assertFalse(dist_items[3].selected)
        self.assertEqual(h_zones["window_actions"].items[-1].label, "Chiudi vista contea")

        # Sub-window closed -> only holding_view returned
        only_hold, _, _ = classify_containers([RawContainer(99, "windows_layer", "holding_view", main_nodes)], include_labels=False)
        self.assertEqual([s.screen_key for s in only_hold], ["holding_view"])

    def test_middle_priority_narratives_and_realm_military_fixes(self) -> None:
        decisions = RawContainer(
            1,
            "windows_layer",
            "decisions_view",
            (RawNode(1, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(3700, 140)),),
        )
        detail = RawContainer(
            2,
            "middle",
            "decisiondetail_view",
            (
                RawNode(10, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Chiama Campioni", interactive=False),
                RawNode(11, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Effetti: Evoca 3 guerrieri", interactive=False),
                RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Costo: Prestigio 150", interactive=False),
                RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Invia l'araldo", client_point=ScreenPoint(3200, 1800)),
            ),
        )
        maa = RawContainer(
            3,
            "middle",
            "menatarmstype_view",
            (
                RawNode(20, "select", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cavalieri Leggeri, oro 27", selected=True, client_point=ScreenPoint(2200, 400)),
                RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Danno 22, Inseguimento 30", interactive=False, path="/middle/menatarmstype_view/selected_maa/CPdxGuiTextbox"),
                RawNode(22, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "oro 27", client_point=ScreenPoint(2200, 1500), path="/middle/menatarmstype_view/selected_maa/CPdxGuiPushButton"),
            ),
        )
        mil = RawContainer(
            4,
            "windows_layer",
            "military_view",
            (
                RawNode(30, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Totale dei Soldati", interactive=False, path="/windows_layer/military_view/scrollbox_troops/lbl1"),
                RawNode(31, "", "CPdxGuiTextbox", WidgetKind.LABEL, "2047", interactive=False, path="/windows_layer/military_view/scrollbox_troops/val1"),
                RawNode(32, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(3700, 140)),
            ),
        )
        realm = RawContainer(
            5,
            "windows_layer",
            "my_realm_window",
            (
                RawNode(40, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Montaigu", interactive=False),
                RawNode(41, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Le tue entrate:", interactive=False),
                RawNode(42, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Vassalli", interactive=False),
                RawNode(43, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Tributari", interactive=False),
                RawNode(44, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Dominio", interactive=False),
                RawNode(45, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0.1", interactive=False),
                RawNode(46, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0.0", interactive=False),
                RawNode(47, "", "CPdxGuiTextbox", WidgetKind.LABEL, "1.2", interactive=False),
                RawNode(48, "", "CPdxGuiTextbox", WidgetKind.LABEL, "10", interactive=False),
                RawNode(49, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0.0", interactive=False),
                RawNode(50, "", "CPdxGuiTextbox", WidgetKind.LABEL, "233", interactive=False),
                RawNode(51, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(3700, 140)),
            ),
        )
        tut = RawContainer(
            6,
            "tutorial",
            "tutorial_window",
            (
                RawNode(60, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Enciclopedia", interactive=False),
                RawNode(61, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Apri Enciclopedia con F10.", interactive=False),
                RawNode(62, "tutorial_highlight_next_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Capisco", client_point=ScreenPoint(2200, 1400)),
            ),
        )

        screens, _, _ = classify_containers([decisions, detail, maa, mil, realm, tut], include_labels=False)
        self.assertEqual(screens[0].screen_key, "tutorial_window")
        self.assertIn("Apri Enciclopedia con F10", screens[0].zones[0].items[0].label)

        # Middle layer screens precede windows_layer screens
        mid_keys = [s.screen_key for s in screens[1:3]]
        self.assertEqual(set(mid_keys), {"decisiondetail_view", "menatarmstype_view"})
        det_scr = next(s for s in screens if s.screen_key == "decisiondetail_view")
        self.assertIn("Effetti: Evoca 3 guerrieri", det_scr.zones[0].items[0].label)
        maa_scr = next(s for s in screens if s.screen_key == "menatarmstype_view")
        self.assertIn("Recluta Cavalieri Leggeri: oro 27", [i.label for i in maa_scr.zones[0].items])
        mil_scr = next(s for s in screens if s.screen_key == "military_view")
        self.assertIn("2047", mil_scr.summary_text)
        realm_scr = next(s for s in screens if s.screen_key == "my_realm_window")
        self.assertIn("Entrate: Vassalli 0.1, Tributari 0.0, Dominio 1.2; Leve: Vassalli 10, Tributari 0.0, Dominio 233", realm_scr.summary_text)

    def test_hud_autoclose_on_window_open_and_instant_already_selected(self) -> None:
        base_scr = ScreenDialog(
            1,
            "my_realm_window",
            "Il Mio Reame",
            False,
            (ScreenZone("tabs", "Schede", (WidgetNode(10, "tab_domain", "CPdxGuiPushButton", WidgetKind.TAB, "Dominio", selected=True, client_point=ScreenPoint(100, 100)),)),),
        )
        hud_scr = ScreenDialog(
            2,
            "hud_panel",
            "Pannello HUD e Outliner",
            True,
            (ScreenZone("main_tabs", "Schede", (WidgetNode(20, "tab_military", "CPdxGuiPushButton", WidgetKind.TAB, "Forza Militare", client_point=ScreenPoint(3800, 300)),)),),
        )
        mil_scr = ScreenDialog(
            3,
            "military_view",
            "Militare",
            False,
            (ScreenZone("main", "Contenuto", (WidgetNode(30, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Raduna tutti gli Eserciti", client_point=ScreenPoint(3400, 300)),)),),
        )
        maa_scr = ScreenDialog(
            4,
            "menatarmstype_view",
            "Reggimento Uomini d'Arme",
            False,
            (ScreenZone("main", "Contenuto", (WidgetNode(40, "select", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cavalieri Leggeri, oro 27", selected=True, client_point=ScreenPoint(2200, 400)),)),),
        )

        now = [100]
        prov = FakeProvider(UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(base_scr,)))
        prov.hud_snapshot = UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(hud_scr, base_scr))
        exe = FakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink, clock_ms=lambda: now[0]), clock_ms=lambda: now[0])

        ctrl.poll_once()
        # Instant feedback on already active TAB (no click sent)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(exe.clicks, [])
        self.assertTrue(any("Già selezionato: Dominio" in m for m, _ in sink.speeches))

        # Open HUD mode -> update HUD only keeps HUD open
        ctrl.dispatch_action("toggle_hud_mode")
        self.assertTrue(ctrl.hud_mode)
        prov.hud_snapshot = UISnapshot(
            ProviderStatus.READY,
            1,
            3840,
            2160,
            2.0,
            screens=(
                ScreenDialog(2, "hud_panel", "Pannello HUD e Outliner", True, (ScreenZone("main_tabs", "Schede", (WidgetNode(20, "tab_military", "CPdxGuiPushButton", WidgetKind.TAB, "Forza Militare", client_point=ScreenPoint(3800, 300)), WidgetNode(21, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fazioni", client_point=ScreenPoint(3800, 400)))),)),
                base_scr,
            ),
        )
        ctrl.poll_once()
        self.assertTrue(ctrl.hud_mode)

        # Clicking HUD tab opens military_view -> auto-closes HUD and lands on Militare!
        prov.hud_snapshot = UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(hud_scr, mil_scr, base_scr))
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(mil_scr, base_scr))
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertFalse(ctrl.hud_mode)
        self.assertEqual(ctrl.active_screen_key, "military_view")
        self.assertTrue(any(m == "Militare" for m, _ in sink.speeches))

        # menatarmstype_view instant feedback when activating already selected unit row
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(maa_scr,))
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(exe.clicks, [])
        self.assertTrue(any("Scorri in basso sul pulsante Recluta" in m for m, _ in sink.speeches))


if __name__ == "__main__":
    unittest.main()
