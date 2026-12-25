# -*- coding: UTF-8 -*-
"""Comprehensive unit tests for S9.6: dedicated Master-Detail classifier for window_personal_beliefs."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.faith_culture_secondary_classifier import (  # noqa: E402
    classify_faith_or_culture_secondary_window,
)
from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenPoint,
    ScrollAreaState,
    WidgetKind,
)


def _node(
    wid: int,
    name: str,
    kind: WidgetKind,
    path: str,
    label: str = "",
    *,
    cls: str = "CPdxGuiPushButton",
    interactive: bool = True,
    enabled: bool = True,
    selected: bool = False,
    y: float = 0.0,
    x: float = 0.0,
    w: float = 100.0,
    h: float = 40.0,
    tip: str = "",
    sa: ScrollAreaState | None = None,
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
        client_point=ScreenPoint(x + w * 0.5, y + h * 0.5),
        width=w,
        height=h,
        path=path,
        scrollable=sa is not None,
        sort_y=y,
        sort_x=x,
        static_tooltip=tip,
        has_tooltip=bool(tip),
        scroll_area=sa,
    )


class TestS96PersonalBeliefsWindow(unittest.TestCase):
    def _sa(self) -> ScrollAreaState:
        return ScrollAreaState(
            clip_left=2450.0,
            clip_top=450.0,
            clip_right=3350.0,
            clip_bottom=1650.0,
            anchor_point=ScreenPoint(2900.0, 1050.0),
            v_value=0.0,
            v_min=0.0,
            v_max=8000.0,
            v_wheelstep=50.0,
            has_v_scroll=True,
        )

    def test_consultation_live_geometry_hides_sinometer_cleans_effects_and_exposes_master_detail(self) -> None:
        sa = self._sa()
        base = "/middle/window_personal_beliefs"
        left_fulfill = f"{base}/spiritual_fulfillment_tutorial_uses_this/CPdxGuiTextbox"
        right_sa = f"{base}/personal_beliefs_right_side_tutorial_uses_this/CPdxGuiVBoxLayout/CPdxGuiScrollArea/CPdxGuiVBoxLayout"
        card_lbl = f"{right_sa}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"
        banner_lbl = f"{right_sa}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiTextbox"

        nodes = (
            _node(1, "header_text", WidgetKind.LABEL, f"{base}/header/header_text", "Credenze Personali", cls="CPdxGuiTextbox", interactive=False, y=192, x=2142),
            _node(2, "button_close", WidgetKind.BUTTON, f"{base}/header/button_close", "Chiudi", y=192, x=3284, w=60, h=60),
            _node(3, "", WidgetKind.LABEL, f"{base}/left/rite", "Segui il rito Cattolico", cls="CPdxGuiTextbox", interactive=False, y=306, x=1420),
            _node(4, "", WidgetKind.LABEL, f"{base}/left/faith", "Fa parte della Fede Cattolica", cls="CPdxGuiTextbox", interactive=False, y=348, x=1420),
            _node(5, "", WidgetKind.LABEL, f"{base}/left/slots_hdr", "I tuoi Principi Personali", cls="CPdxGuiTextbox", interactive=False, y=428, x=1330),
            _node(6, "", WidgetKind.LABEL, f"{base}/left/slots", "(0/1)", cls="CPdxGuiTextbox", interactive=False, y=428, x=2360),
            _node(7, "", WidgetKind.BUTTON, f"{base}/personal_tenets_tutorial_uses_this/CPdxGuiScrollArea/CPdxGuiPushButton", "Adotta il Principio Personale", y=520, x=1330, w=1094, h=160),
            _node(10, "", WidgetKind.LABEL, left_fulfill, "Appagamento Spirituale: -82", cls="CPdxGuiTextbox", interactive=False, y=1588, x=1708),
            _node(11, "", WidgetKind.LABEL, left_fulfill, "Sei: Abbandonato", cls="CPdxGuiTextbox", interactive=False, y=1638, x=1708),
            # 7 sinometer ticks to suppress
            _node(12, "", WidgetKind.LABEL, left_fulfill, "-95", cls="CPdxGuiTextbox", interactive=False, y=1790, x=1388),
            _node(13, "", WidgetKind.LABEL, left_fulfill, "-65", cls="CPdxGuiTextbox", interactive=False, y=1790, x=1538),
            _node(14, "", WidgetKind.LABEL, left_fulfill, "-30", cls="CPdxGuiTextbox", interactive=False, y=1790, x=1714),
            _node(15, "", WidgetKind.LABEL, left_fulfill, "0", cls="CPdxGuiTextbox", interactive=False, y=1790, x=1876),
            _node(16, "", WidgetKind.LABEL, left_fulfill, "30", cls="CPdxGuiTextbox", interactive=False, y=1790, x=2018),
            _node(17, "", WidgetKind.LABEL, left_fulfill, "65", cls="CPdxGuiTextbox", interactive=False, y=1790, x=2196),
            _node(18, "", WidgetKind.LABEL, left_fulfill, "95", cls="CPdxGuiTextbox", interactive=False, y=1790, x=2342),
            # Tabs & Sort
            _node(20, "", WidgetKind.TAB, f"{base}/personal_beliefs_right_side_tutorial_uses_this/tabs/CPdxGuiPushButton", "Principi", selected=True, y=288, x=2470),
            _node(21, "", WidgetKind.TAB, f"{base}/personal_beliefs_right_side_tutorial_uses_this/tabs/CPdxGuiPushButton", "Dottrine", selected=False, y=288, x=2916),
            _node(22, "", WidgetKind.BUTTON, f"{base}/personal_beliefs_right_side_tutorial_uses_this/sort_options/CPdxGuiPushButton", "Nome", y=372, x=2662),
            _node(23, "sort_order", WidgetKind.BUTTON, f"{base}/personal_beliefs_right_side_tutorial_uses_this/sort_order", "Inverti ordine elenco", y=380, x=3052),
            # Foldout group button
            _node(30, "", WidgetKind.BUTTON, f"{right_sa}/CPdxGuiVBoxLayout/CPdxGuiPushButton", "Principi che conosci", y=478, x=2500, w=824, h=66, sa=sa),
            # Tall card: Adattabile (height 842px)
            _node(31, "", WidgetKind.LABEL, card_lbl, "Adattabile", cls="CPdxGuiTextbox", interactive=False, y=572, x=2664, w=640, h=50, sa=sa),
            _node(32, "", WidgetKind.LABEL, card_lbl, "• Competitività Commerciale : +5%, • Prezzo di Vendita della ,Birra : oro +3.00%, • Permette la Decisione ,become_landless_adventurer_decision Diventa un Avventuriero, • Conoscenza di ,tenet_astrology Astrologia e ,tenet_esotericism Esoterismo", cls="CPdxGuiTextbox", interactive=False, y=622, x=2664, w=640, h=792, sa=sa),
            _node(33, "", WidgetKind.LABEL, banner_lbl, "0", cls="CPdxGuiTextbox", interactive=False, y=705, x=2550, w=65, h=47, sa=sa),
            # Short card: Aniconismo (height 237px)
            _node(41, "", WidgetKind.LABEL, card_lbl, "Aniconismo", cls="CPdxGuiTextbox", interactive=False, y=1454, x=2664, w=640, h=50, sa=sa),
            _node(42, "", WidgetKind.LABEL, card_lbl, "• Ottieni Appagamento Spirituale quando distruggi Manufatti", cls="CPdxGuiTextbox", interactive=False, y=1504, x=2664, w=640, h=187, sa=sa),
            _node(43, "", WidgetKind.LABEL, banner_lbl, "0", cls="CPdxGuiTextbox", interactive=False, y=1587, x=2550, w=65, h=47, sa=sa),
        )
        for inc_lbl in (False, True):
            scr = classify_faith_or_culture_secondary_window(
                RawContainer(10, "middle", "window_personal_beliefs", nodes), nodes, nodes, include_labels=inc_lbl
            )
            self.assertEqual(scr.title, "Convinzioni Personali")
            self.assertEqual([z.key for z in scr.zones], ["my_beliefs", "browse_tenets", "tabs", "search_and_filters", "window_actions"])
            self.assertNotIn("-95", scr.summary_text)
            self.assertIn("0 su 1", scr.summary_text)
            self.assertIn("Adotta il Principio Personale", scr.summary_text)

            z1_lbls = [w.label for w in scr.zones[0].items]
            self.assertFalse(any(lbl in ("-95", "-65", "-30", "30", "65", "95") for lbl in z1_lbls))
            self.assertTrue(any(lbl == "Adotta il Principio Personale" for lbl in z1_lbls))

            z2 = scr.zones[1].items
            self.assertEqual(z2[0].label, "Principi che conosci")
            self.assertIn("Adattabile", z2[1].label)
            self.assertIn("Appagamento 0", z2[1].label)
            self.assertIn("4 effetti", z2[1].label)
            self.assertTrue(z2[1].scrollable)
            self.assertIsNotNone(z2[1].scroll_area)
            self.assertIn("Aniconismo", z2[2].label)
            self.assertIn("1 effetto", z2[2].label)

            det_adapt = [d.label for d in scr.detail_items_for_group(z2[1].group_key)]
            joined = " | ".join(det_adapt)
            self.assertNotIn("become_landless_adventurer_decision", joined)
            self.assertNotIn("tenet_astrology", joined)
            self.assertNotIn(",Birra", joined)
            self.assertIn("della Birra: oro +3.00%", joined)
            self.assertIn("Diventa un Avventuriero", joined)
            self.assertIn("Astrologia e Esoterismo", joined)

    def test_picking_add_mode_merges_sibling_buttons_promotes_zone1_and_changes_title(self) -> None:
        sa = self._sa()
        base = "/middle/window_personal_beliefs"
        right = f"{base}/personal_beliefs_right_side_tutorial_uses_this"
        right_sa = f"{right}/CPdxGuiScrollArea/CPdxGuiVBoxLayout"
        card_lbl = f"{right_sa}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"
        nodes = (
            _node(1, "", WidgetKind.LABEL, f"{right}/picking_hdr/CPdxGuiTextbox", "Scegli un Principio Personale da adottare", cls="CPdxGuiTextbox", interactive=False, y=288, x=2470),
            _node(2, "button_cancel", WidgetKind.BUTTON, f"{right}/picking_hdr/button_cancel", "", y=288, x=3250, tip="Annulla selezione"),
            _node(10, "", WidgetKind.BUTTON, f"{right_sa}/CPdxGuiWidget/CPdxGuiPushButton", "", y=572, x=2500, w=824, h=842, enabled=True, sa=sa),
            _node(11, "", WidgetKind.LABEL, card_lbl, "Adattabile", cls="CPdxGuiTextbox", interactive=False, y=572, x=2664, w=640, h=50, sa=sa),
            _node(12, "", WidgetKind.LABEL, card_lbl, "• Competitività Commerciale: +5%", cls="CPdxGuiTextbox", interactive=False, y=622, x=2664, w=640, h=792, sa=sa),
            _node(20, "", WidgetKind.BUTTON, f"{right_sa}/CPdxGuiWidget/CPdxGuiPushButton", "", y=1454, x=2500, w=824, h=237, enabled=False, sa=sa),
            _node(21, "", WidgetKind.LABEL, card_lbl, "Ascetismo", cls="CPdxGuiTextbox", interactive=False, y=1454, x=2664, w=640, h=50, sa=sa),
            _node(22, "", WidgetKind.LABEL, card_lbl, "• Guadagno Appagamento: +15%", cls="CPdxGuiTextbox", interactive=False, y=1504, x=2664, w=640, h=187, sa=sa),
        )
        scr = classify_faith_or_culture_secondary_window(
            RawContainer(11, "middle", "window_personal_beliefs", nodes), nodes, nodes, include_labels=False
        )
        self.assertEqual(scr.title, "Scegli Principio Personale")
        self.assertEqual(scr.zones[0].key, "pick_tenets")
        items = scr.zones[0].items
        self.assertEqual(items[1].label, "Annulla selezione")
        self.assertTrue(items[2].interactive)
        self.assertTrue(items[2].enabled)
        self.assertIn("Adattabile", items[2].label)
        self.assertIsNotNone(items[2].scroll_area)
        self.assertTrue(items[3].interactive)
        self.assertFalse(items[3].enabled)
        self.assertIn("Ascetismo", items[3].label)
        det0 = scr.detail_items_for_group(items[2].group_key)
        self.assertEqual(det0[0].label, "Adotta Adattabile")

    def test_picking_swap_mode_title_and_button_labels(self) -> None:
        sa = self._sa()
        base = "/middle/window_personal_beliefs"
        right = f"{base}/personal_beliefs_right_side_tutorial_uses_this"
        right_sa = f"{right}/CPdxGuiScrollArea/CPdxGuiVBoxLayout"
        card_lbl = f"{right_sa}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"
        nodes = (
            _node(1, "", WidgetKind.LABEL, f"{right}/picking_hdr/CPdxGuiTextbox", "Scegli un Principio Personale per sostituire Ascetismo", cls="CPdxGuiTextbox", interactive=False, y=288, x=2470),
            _node(10, "", WidgetKind.BUTTON, f"{right_sa}/CPdxGuiWidget/CPdxGuiPushButton", "", y=572, x=2500, w=824, h=200, sa=sa),
            _node(11, "", WidgetKind.LABEL, card_lbl, "Esoterismo", cls="CPdxGuiTextbox", interactive=False, y=572, x=2664, w=640, h=50, sa=sa),
            _node(12, "", WidgetKind.LABEL, card_lbl, "• Erudito: +10%", cls="CPdxGuiTextbox", interactive=False, y=622, x=2664, w=640, h=150, sa=sa),
        )
        scr = classify_faith_or_culture_secondary_window(
            RawContainer(12, "middle", "window_personal_beliefs", nodes), nodes, nodes, include_labels=False
        )
        self.assertEqual(scr.title, "Scambia Principio Personale")
        det0 = scr.detail_items_for_group(scr.zones[0].items[1].group_key)
        self.assertEqual(det0[0].label, "Scambia con Esoterismo")

    def test_adopted_slot_with_remove_swap_buttons_and_cooldown(self) -> None:
        base = "/middle/window_personal_beliefs"
        pt = f"{base}/personal_tenets_tutorial_uses_this/CPdxGuiScrollArea"
        nodes = (
            _node(1, "", WidgetKind.LABEL, f"{pt}/CPdxGuiTextbox", "Ascetismo", cls="CPdxGuiTextbox", interactive=False, y=520, x=1420),
            _node(2, "", WidgetKind.LABEL, f"{pt}/CPdxGuiTextbox", "• Guadagno Appagamento: +15%", cls="CPdxGuiTextbox", interactive=False, y=570, x=1420, h=80),
            _node(3, "button_cancel", WidgetKind.BUTTON, f"{pt}/button_cancel", "", y=530, x=2300, enabled=False, tip="Rimuovi principio (in ricarica)"),
            _node(4, "button_change", WidgetKind.BUTTON, f"{pt}/button_change", "", y=580, x=2300, enabled=False, tip="Scambia principio (in ricarica)"),
        )
        scr = classify_faith_or_culture_secondary_window(
            RawContainer(13, "middle", "window_personal_beliefs", nodes), nodes, nodes, include_labels=False
        )
        z_my = scr.zones[0].items
        self.assertTrue(any("Adottato: Ascetismo" in w.label for w in z_my))
        rem = next(w for w in z_my if w.label == "Rimuovi principio: Ascetismo")
        swp = next(w for w in z_my if w.label == "Scambia principio: Ascetismo")
        self.assertFalse(rem.enabled)
        self.assertFalse(swp.enabled)

        # Live-like case: raw_nodes have empty name/label, refined has spurious adjacent-column text
        raw_live = (
            _node(11, "", WidgetKind.LABEL, f"{pt}/CPdxGuiTextbox", "Esoterismo", cls="CPdxGuiTextbox", interactive=False, y=520, x=1420),
            _node(12, "", WidgetKind.LABEL, f"{pt}/CPdxGuiTextbox", "• Erudito: +10%", cls="CPdxGuiTextbox", interactive=False, y=570, x=1420, h=80),
            _node(13, "", WidgetKind.BUTTON, f"{pt}/CPdxGuiPushButton", "", y=530, x=2300, enabled=True),
            _node(14, "", WidgetKind.BUTTON, f"{pt}/CPdxGuiPushButton", "", y=580, x=2300, enabled=True),
        )
        refined_spurious = (
            raw_live[0],
            raw_live[1],
            _node(13, "", WidgetKind.BUTTON, f"{pt}/CPdxGuiPushButton", "• Guadagno di Perizia Commerciale nei Coloranti: +20%", y=530, x=2300, enabled=True),
            _node(14, "", WidgetKind.BUTTON, f"{pt}/CPdxGuiPushButton", "0", y=580, x=2300, enabled=True),
        )
        scr_live = classify_faith_or_culture_secondary_window(
            RawContainer(16, "middle", "window_personal_beliefs", raw_live), raw_live, refined_spurious, include_labels=False
        )
        z_live = scr_live.zones[0].items
        self.assertTrue(any(w.label == "Rimuovi principio: Esoterismo" for w in z_live))
        self.assertTrue(any(w.label == "Scambia principio: Esoterismo" for w in z_live))
        master_live = next(w for w in z_live if w.group_label == "Esoterismo" and not w.interactive)
        det_lbls = [d.label for d in scr_live.detail_items_for_group(master_live.group_key)]
        self.assertIn("Rimuovi principio: Esoterismo", det_lbls)
        self.assertIn("Scambia principio: Esoterismo", det_lbls)

    def test_doctrines_tab_populates_rite_doctrines_zone_without_include_labels(self) -> None:
        base = "/middle/window_personal_beliefs"
        right = f"{base}/personal_beliefs_right_side_tutorial_uses_this"
        nodes = (
            _node(1, "", WidgetKind.TAB, f"{right}/tabs/CPdxGuiPushButton", "Principi", selected=False, y=288, x=2470),
            _node(2, "", WidgetKind.TAB, f"{right}/tabs/CPdxGuiPushButton", "Dottrine", selected=True, y=288, x=2916),
            _node(3, "", WidgetKind.LABEL, f"{right}/doctrines/CPdxGuiTextbox", "Dottrine del Rito Cattolico", cls="CPdxGuiTextbox", interactive=False, y=400, x=2500),
            _node(4, "", WidgetKind.LABEL, f"{right}/doctrines/CPdxGuiTextbox", "Matrimonio: Monogamia", cls="CPdxGuiTextbox", interactive=False, y=460, x=2500),
        )
        scr = classify_faith_or_culture_secondary_window(
            RawContainer(14, "middle", "window_personal_beliefs", nodes), nodes, nodes, include_labels=False
        )
        self.assertEqual([z.key for z in scr.zones], ["rite_doctrines", "tabs"])
        lbls = [w.label for w in scr.zones[0].items]
        self.assertIn("Dottrine del Rito Cattolico", lbls)
        self.assertIn("Matrimonio: Monogamia", lbls)

    def test_r7_minimal_synthetic_tabs_compatibility(self) -> None:
        nodes = (
            _node(40, "", WidgetKind.TAB, "/window_personal_beliefs/tabs/tab_1", "", y=80, x=100),
            _node(41, "", WidgetKind.TAB, "/window_personal_beliefs/tabs/tab_2", "", y=80, x=260),
            _node(42, "slot_1", WidgetKind.BUTTON, "/window_personal_beliefs/personal_tenets_tutorial_uses_this/slot_1", "Ascetismo", y=180),
            _node(43, "button_close", WidgetKind.BUTTON, "/window_personal_beliefs/header_pattern/button_close", "Chiudi", y=20),
        )
        scr = classify_faith_or_culture_secondary_window(
            RawContainer(15, "middle", "window_personal_beliefs", nodes), nodes, nodes, include_labels=False
        )
        by_key = {z.key: z for z in scr.zones}
        self.assertEqual([w.label for w in by_key["tabs"].items], ["Scheda Dogmi personali", "Scheda Dottrine personali"])


if __name__ == "__main__":
    unittest.main()
