# -*- coding: UTF-8 -*-
"""Adversarial tests for v0.7.2: complete traits coverage, dedupe, traits_expanded, faith sins/virtues, and Enter inspect."""

from __future__ import annotations

import struct
import unittest
from pathlib import Path
import sys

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
from appModules.ck3_core.text_cleaner import (  # noqa: E402
    needs_tooltip_enrichment,
    strip_synthetic_index,
    summarize_tooltip_for_item,
)
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeProvider, FakeSpeechSink  # noqa: E402
from test_pdxgui_reader_mock import _write_cpdxarray  # noqa: E402
from test_v060_semantic_labels_and_autohover import DeferredHoverExecutor  # noqa: E402
from test_v071_interaction_menu import _setup_ram_builder  # noqa: E402


class TestV072TraitsCoverage(unittest.TestCase):
    def test_pdxgui_reader_suppresses_nested_trait_icons_inside_buttons_and_exposes_faith_traits(self) -> None:
        schema, base, be, make_w = _setup_ram_builder()

        # 1) Event option button wrapping a nested trait_icon reason -> must NOT emit duplicate trait_icon!
        ev_reason_ic = make_w("CPdxGuiIcon", "trait_icon", flags=0x20, x=15, y=5, w=34, h=34)
        ev_btn_lbl = make_w("CPdxGuiTextbox", "", x=60, y=8, w=200, h=20, text="Carica al galoppo")
        ev_opt_btn = make_w("CPdxGuiPushButton", "", flags=0x00, x=100, y=500, w=340, h=45, children=[ev_reason_ic, ev_btn_lbl])
        ev_opt_grid = make_w("CPdxGuiFixedGridBox", "option_grid", x=100, y=500, w=400, h=120, children=[ev_opt_btn])
        ev_win = make_w("CPdxGuiWidget", "character_event", w=900, h=700, children=[ev_opt_grid])

        # 2) Ruler designer trait_item button wrapping icon_trait -> must NOT emit duplicate trait_icon!
        rd_ic = make_w("CPdxGuiIcon", "trait_icon", flags=0x20, x=10, y=5, w=45, h=45)
        rd_lbl = make_w("CPdxGuiTextbox", "", x=65, y=10, w=150, h=22, text="Coraggioso")
        rd_cost = make_w("CPdxGuiTextbox", "point_cost", x=240, y=10, w=40, h=22, text="30")
        rd_btn = make_w("CPdxGuiPushButton", "trait_item", flags=0x00, x=100, y=200, w=320, h=50, children=[rd_ic, rd_lbl, rd_cost])
        rd_list = make_w("CPdxGuiScrollArea", "personality_trait_selection_list", x=100, y=200, w=380, h=400, children=[rd_btn])
        rd_win = make_w("CPdxGuiWidget", "ruler_designer", w=1200, h=900, children=[rd_list])

        # 3) Faith window sins & virtues CPdxGuiIcon (alwaystransparent=yes, 45x45, name="")
        sin_ic = make_w("CPdxGuiIcon", "", flags=0x20, x=300, y=400, w=45, h=45)
        sins_box = make_w("CPdxGuiWidget", "sins", x=300, y=400, w=285, h=45, children=[sin_ic])
        virt_ic = make_w("CPdxGuiIcon", "", flags=0x20, x=620, y=400, w=45, h=45)
        virt_box = make_w("CPdxGuiWidget", "virtues", x=620, y=400, w=285, h=45, children=[virt_ic])
        faith_win = make_w("CPdxGuiWidget", "faith_window", w=950, h=800, children=[sins_box, virt_box])

        ev_layer = make_w("CPdxGuiWidget", "events", children=[ev_win])
        top_layer = make_w("CPdxGuiWidget", "top", children=[rd_win])
        win_layer = make_w("CPdxGuiWidget", "windows_layer", children=[faith_win])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=1.0, w=1920, h=1080, children=[ev_layer, top_layer, win_layer])
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])

        gui_mgr = be.alloc(0x280)
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

        prov = PdxGuiMemoryProvider(backend=be)
        snap = prov.read_snapshot(include_labels=False)
        self.assertEqual(snap.status, ProviderStatus.READY)

        ev_scr = snap.find_screen("character_event")
        self.assertIsNotNone(ev_scr)
        self.assertEqual([it.label for it in ev_scr.zones[0].items], ["Carica al galoppo"])
        self.assertFalse(any(it.name == "trait_icon" for it in ev_scr.all_items))

        rd_scr = snap.find_screen("ruler_designer")
        self.assertIsNotNone(rd_scr)
        self.assertEqual([it.label for it in rd_scr.all_items], ["Coraggioso, 30"])

        faith_scr = snap.find_screen("faith_window")
        self.assertIsNotNone(faith_scr)
        faith_lbls = [it.label for it in faith_scr.all_items]
        self.assertIn("Tratto peccato fede 1", faith_lbls)
        self.assertIn("Tratto virtù fede 1", faith_lbls)

    def test_dedupe_overlapping_inheritable_and_virtue_or_sin_trait_icons(self) -> None:
        base = "/middle/character_window/personality_traits"
        grid_base = "/middle/character_window/court/characters_grid/CPdxGuiWidget"
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Magnús", interactive=False, path="/middle/character_window/character_name"),
            # Same icon_trait at (120, 420) emits both inheritable_trait and virtue_trait!
            RawNode(10, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", client_point=ScreenPoint(120, 420), sort_x=120.0, sort_y=420.0, path=f"{base}/icon_trait/inheritable_trait/trait_icon"),
            RawNode(11, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", client_point=ScreenPoint(120, 420), sort_x=120.0, sort_y=420.0, path=f"{base}/icon_trait/virtue_trait/trait_icon"),
            RawNode(12, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", client_point=ScreenPoint(175, 420), sort_x=175.0, sort_y=420.0, path=f"{base}/icon_trait/sin_trait/trait_icon"),
            # Overlapping traits inside characters_grid card
            RawNode(20, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", sort_x=800.0, sort_y=500.0, client_point=ScreenPoint(820, 520), path=f"{grid_base}/CGuiPortraitButton"),
            RawNode(21, "name", "CPdxGuiTextbox", WidgetKind.LABEL, "Ragnarr", interactive=False, sort_x=900.0, sort_y=500.0, path=f"{grid_base}/name"),
            RawNode(22, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", sort_x=950.0, sort_y=560.0, client_point=ScreenPoint(950, 560), path=f"{grid_base}/traits_grid_five/icon_trait/inheritable_trait/trait_icon"),
            RawNode(23, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", sort_x=950.0, sort_y=560.0, client_point=ScreenPoint(950, 560), path=f"{grid_base}/traits_grid_five/icon_trait/sin_trait/trait_icon"),
            RawNode(99, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(580, 60)),
        )
        scr = classify_containers([RawContainer(10, "middle", "character_window", nodes)], include_labels=False)[0][0]
        by_zone = {z.key: z for z in scr.zones}
        stat_traits = [it for it in by_zone["stats_and_traits"].items if it.name == "trait_icon"]
        self.assertEqual(len(stat_traits), 2)
        self.assertEqual(stat_traits[0].label, "Tratto personalità 1 (ereditario, virtù), premi Diviso per dettagli")
        self.assertEqual(stat_traits[1].label, "Tratto personalità 2 (peccato)")

        grid_traits = [it for it in by_zone["character_grid_details"].items if it.name == "trait_icon"]
        self.assertEqual([it.label for it in grid_traits], ["Ragnarr: Tratto 1 (ereditario, peccato)"])

    def test_character_window_traits_expanded_zero_latency_names_and_ai_personality(self) -> None:
        base_exp = "/middle/character_window/traits_expanded"
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Conte Hæsteinn", interactive=False, path="/middle/character_window/character_name"),
            RawNode(2, "ai_personality", "CPdxGuiTextbox", WidgetKind.LABEL, " • Arrogante Espansionista", interactive=False, path="/middle/character_window/ai_personality"),
            # Header label inside traits_expanded must NOT be absorbed onto traits
            RawNode(3, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Tratti caratteriali", interactive=False, sort_x=300.0, sort_y=360.0, path=f"{base_exp}/vbox/text_label_center"),
            # Two side-by-side expanded personality traits on same Y row
            RawNode(10, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", scrollable=True, sort_x=220.0, sort_y=410.0, client_point=ScreenPoint(255, 445), path=f"{base_exp}/personality_traits_grid/CPdxGuiWidget/virtue_trait/trait_icon"),
            RawNode(11, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Impavido", interactive=False, scrollable=True, sort_x=220.0, sort_y=495.0, path=f"{base_exp}/personality_traits_grid/CPdxGuiWidget/text_multi"),
            RawNode(12, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", scrollable=True, sort_x=320.0, sort_y=410.0, client_point=ScreenPoint(355, 445), path=f"{base_exp}/personality_traits_grid/CPdxGuiWidget/normal_trait/trait_icon"),
            RawNode(13, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Ambizioso", interactive=False, scrollable=True, sort_x=320.0, sort_y=495.0, path=f"{base_exp}/personality_traits_grid/CPdxGuiWidget/text_multi"),
            # Expanded other trait
            RawNode(14, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", scrollable=True, sort_x=220.0, sort_y=590.0, client_point=ScreenPoint(255, 625), path=f"{base_exp}/traits_grid/CPdxGuiWidget/normal_trait/trait_icon"),
            RawNode(15, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Tattico Brillante", interactive=False, scrollable=True, sort_x=220.0, sort_y=675.0, path=f"{base_exp}/traits_grid/CPdxGuiWidget/text_multi"),
            RawNode(99, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(580, 60)),
        )
        scr = classify_containers([RawContainer(10, "middle", "character_window", nodes)], include_labels=False)[0][0]
        self.assertIn("Personalità Arrogante Espansionista", scr.summary_text)

        stat_items = scr.zones[0].items
        self.assertIn("Personalità Arrogante Espansionista", stat_items[0].label)
        trait_items = [it for it in stat_items if it.name == "trait_icon"]
        self.assertEqual(
            [it.label for it in trait_items],
            [
                "Impavido, Tratto personalità (virtù)",
                "Ambizioso, Tratto personalità",
                "Tattico Brillante, Tratto",
            ],
        )
        # Already resolved from RAM -> 0ms direct speech without Deferred hover wait!
        for t in trait_items:
            self.assertFalse(needs_tooltip_enrichment(t.label, name=t.name, kind_value=t.kind.value, path=t.path, interactive=t.interactive))

    def test_activate_enter_on_trait_icon_reads_full_tooltip_without_c06_timeout(self) -> None:
        w_trait = WidgetNode(
            501,
            "trait_icon",
            "CPdxGuiIcon",
            WidgetKind.BUTTON,
            "Impavido, Tratto personalità (virtù)",
            client_point=ScreenPoint(255, 445),
        )
        scr = ScreenDialog(
            1,
            "character_window",
            "Conte Hæsteinn",
            False,
            (ScreenZone("stats_and_traits", "Sintesi, Tratti e Statistiche", (w_trait,)),),
        )
        prov = FakeProvider(
            UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(scr,)),
            tooltip="Impavido. Virtù Ásatrú. Marziale +2, Maestria +3.",
        )
        exe = DeferredHoverExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))

        ctrl.poll_once()
        sink.speeches.clear()
        exe.hovers.clear()
        exe.hover_modes.clear()

        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(exe.clicks, [])
        self.assertIsNone(ctrl._pending)
        self.assertEqual(exe.hovers, [501])
        self.assertEqual(exe.hover_modes, [False])
        exe.flush_one()
        self.assertEqual(sink.speeches, [("Impavido. Virtù Ásatrú. Marziale +2, Maestria +3.", True)])

    def test_faith_virtues_sins_and_ruler_designer_slot_enrichment(self) -> None:
        self.assertEqual(strip_synthetic_index("Tratto virtù fede 2"), "Tratto virtù fede")
        self.assertEqual(strip_synthetic_index("Tratto peccato fede 1"), "Tratto peccato fede")
        self.assertEqual(strip_synthetic_index("Slot tratto sovrano 3"), "Slot tratto sovrano")

        self.assertTrue(needs_tooltip_enrichment("Tratto virtù fede 2", name="faith_virtue_trait", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Tratto peccato fede 1", name="faith_sin_trait", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Slot tratto sovrano 3", kind_value="button"))

        merged_v, _ = summarize_tooltip_for_item("Tratto virtù fede 2", "Impavido. Opinione clero +10")
        self.assertEqual(merged_v, "Impavido. Opinione clero +10, Tratto virtù fede")
        merged_s, _ = summarize_tooltip_for_item("Slot tratto sovrano 1", "Genio. Tutte le abilità +5")
        self.assertEqual(merged_s, "Genio. Tutte le abilità +5, Slot tratto sovrano")


if __name__ == "__main__":
    unittest.main()
