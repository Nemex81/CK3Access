# -*- coding: UTF-8 -*-
"""Regression & live-replay tests for v1.1.0 Block A (Universal Engine Fixes + Key Classifiers)."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.text_cleaner import (  # noqa: E402
    clean_jomini_text,
    needs_tooltip_enrichment,
    strip_synthetic_index,
)
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_v071_interaction_menu import _setup_ram_builder  # noqa: E402


class TestV110UniversalEngineFixes(unittest.TestCase):
    def test_ram_resolves_attachto_action_items_and_suppresses_nested_empty_button_group(self) -> None:
        schema, base, be, make_w = _setup_ram_builder()

        # Simulate ingame_topbar with alerts + 80x80 suggestions_placer (at x=1120) + spacer + top_bar (x=1215)
        placer = make_w("CPdxGuiWidget", "", x=1120, y=0, w=80, h=80)
        top_bar = make_w("CPdxGuiWidget", "top_bar", x=1215, y=0, w=640, h=88)
        hbox = make_w("CPdxGuiHBoxLayout", "", x=0, y=0, w=1920, h=88, children=[placer, top_bar])
        topbar_wrap = make_w("CPdxGuiWidget", "", x=0, y=0, w=1920, h=88, children=[hbox])
        ingame_topbar = make_w("CPdxGuiWidget", "ingame_topbar", x=0, y=0, w=1920, h=88, children=[topbar_wrap])

        # action_items attached logically at (0, 0) with negative local-left children (reset_dismissed at x=-266)
        sugg_txt = make_w("CPdxGuiTextbox", "", x=20, y=20, w=30, h=20, text="2")
        sugg_btn = make_w("CPdxGuiPushButton", "suggestions_button", x=0, y=0, w=79, h=69, children=[sugg_txt])
        reset_btn = make_w("CPdxGuiPushButton", "reset_dismissed", x=-266, y=109, w=30, h=30)
        mark_read = make_w("CPdxGuiPushButton", "", x=45, y=109, w=28, h=28)
        item_lbl = make_w("CPdxGuiTextbox", "", x=10, y=5, w=320, h=30, text="Pochi Cavalieri (3/9)")
        item_btn = make_w("CPdxGuiPushButton", "", x=-103, y=154, w=360, h=40, children=[item_lbl])
        scroll_area = make_w("CPdxGuiScrollArea", "", x=0, y=0, w=384, h=400, children=[item_btn])
        act_box = make_w("CPdxGuiVBoxLayout", "action_items_container", x=0, y=0, w=384, h=400, children=[reset_btn, mark_read, scroll_area])
        action_items = make_w("CPdxGuiWidget", "action_items", x=0, y=0, w=79, h=69, children=[sugg_btn, act_box])

        # find_title_view row: title_button containing an unnamed empty CPdxGuiButtonGroup (coa_title_tiny_crown) + a valid standalone button_checkbox_label
        coa_nested = make_w("CPdxGuiButtonGroup", "", x=5, y=5, w=32, h=32)
        title_txt = make_w("CPdxGuiTextbox", "", x=45, y=10, w=220, h=24, text="Ducato di Cosenza")
        title_btn = make_w("CPdxGuiPushButton", "title_button", x=10, y=100, w=320, h=50, children=[title_txt, coa_nested])
        ed = make_w("CPdxGuiEditbox", "input", x=10, y=40, w=300, h=32, text="Cosenza")
        find_win = make_w("CPdxGuiWindow", "find_title_view", x=1400, y=100, w=450, h=700, children=[ed, title_btn])

        hud_layer = make_w("CPdxGuiWidget", "hud_layer", w=1920, h=1080, children=[ingame_topbar, action_items])
        mid_layer = make_w("CPdxGuiWidget", "middle", w=1920, h=1080, children=[find_win])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=2.0, w=1920, h=1080, children=[hud_layer, mid_layer])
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

        act_scr = snap.find_screen("action_items")
        self.assertIsNotNone(act_scr)
        # All interactive points in action_items MUST be positive inside viewport (anchor x=1120*2=2240)!
        for it in act_scr.all_items:
            if it.client_point is not None:
                self.assertGreater(it.client_point.x, 1000.0, f"Unshifted action_items point for {it.label}: {it.client_point}")
        sugg_item = next(it for it in act_scr.all_items if "Pochi Cavalieri" in it.label)
        self.assertGreater(sugg_item.client_point.x, 2000.0)

        ft_scr = snap.find_screen("find_title_view")
        self.assertIsNotNone(ft_scr)
        # No nested empty CPdxGuiButtonGroup leaked as "Opzione 1", constant title avoids editing_mode reset, and results are Zone 0!
        self.assertEqual(ft_scr.title, "Trova Titolo")
        self.assertIn("Cosenza", ft_scr.summary_text)
        self.assertEqual(ft_scr.zones[0].key, "results")
        self.assertEqual(len(ft_scr.zones[0].items), 1)
        self.assertIn("Ducato di Cosenza", ft_scr.zones[0].items[0].label)
        self.assertFalse(any("opzione" in it.label.lower() for it in ft_scr.all_items))

        # Verify anti-double-shift guard leaves already-anchored points untouched
        already_positive = [
            RawContainer(
                1,
                "hud_layer",
                "action_items",
                (RawNode(1, "suggestions_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "2", client_point=ScreenPoint(2319.0, 69.0), sort_x=2240.0, sort_y=0.0),),
            )
        ]
        guarded = PdxGuiMemoryProvider._apply_attached_anchor_offsets(already_positive, {"action_items": (1120.0, 0.0)}, 2.0)
        self.assertEqual(guarded[0].nodes[0].client_point.x, 2319.0)

    def test_text_cleaner_mid_sentence_ids_and_sibling_checkbox_pairing(self) -> None:
        self.assertEqual(
            clean_jomini_text("Proponi un matrimonio tra me e ,20644 Principessa Hildegard nella Casata ,1625 Radelchisidi"),
            "Proponi un matrimonio tra me e Principessa Hildegard nella Casata Radelchisidi",
        )
        self.assertEqual(
            clean_jomini_text("Legge del ,16737 Doux Gregorios con tesoro 1,250 oro"),
            "Legge del Doux Gregorios con tesoro 1,250 oro",
        )
        self.assertEqual(strip_synthetic_index("Erede in successione 3"), "Erede in successione")
        self.assertTrue(needs_tooltip_enrichment("Erede in successione 3", kind_value="portrait"))
        self.assertTrue(needs_tooltip_enrichment("Stemma reame primo coniuge", kind_value="button_group"))

    def test_replay_v102_live_captures_clean_all_anomalies(self) -> None:
        sroot = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager") / "docs" / "report" / "allegati" / "live_snapshots" / "sessioni"
        captures = [
            sroot / "sessione_20261125_194739_v1.0.2_pid23444" / "002_194926_marriage_interaction_window.json",
            sroot / "sessione_20261126_114327_v1.0.2_pid9868" / "002_114505_title_view_window.json",
        ]
        for cap in captures:
            if not cap.is_file():
                self.skipTest(f"Diagnostic fixture missing: {cap}")

        # 1) Replay 002_194926_marriage_interaction_window.json (sibling checkboxes + named portraits/shields + Acceptance +121)
        d_mar = json.loads(captures[0].read_text(encoding="utf-8"))
        rc_mar = []
        for c in d_mar["raw_containers"]:
            nodes = tuple(
                RawNode(
                    widget_id=idx + 1,
                    name=n.get("name") or "",
                    class_name=n.get("class_name") or "",
                    kind=WidgetKind(n.get("kind")),
                    label=n.get("label") or "",
                    enabled=bool(n.get("enabled", True)),
                    selected=bool(n.get("selected", False)),
                    interactive=bool(n.get("interactive", False)),
                    client_point=ScreenPoint(*n["point"]) if n.get("point") else None,
                    width=float((n.get("size") or [0.0, 0.0])[0]),
                    height=float((n.get("size") or [0.0, 0.0])[1]),
                    path=n.get("path") or "",
                    scrollable=bool(n.get("scrollable", False)),
                    sort_y=float((n.get("point") or [0, 0])[1]),
                    sort_x=float((n.get("point") or [0, 0])[0]),
                )
                for idx, n in enumerate(c["nodes"])
            )
            rc_mar.append(RawContainer(int(str(c["container_id"]), 16), c["layer_name"], c["root_name"], nodes))
        scrs_m, _, _ = classify_containers(rc_mar, include_labels=False)
        mar = next(s for s in scrs_m if s.screen_key == "marriage_interaction_window")
        mar_lbls = [it.label for it in mar.all_items]
        self.assertIn("Accetterà +121", mar.summary_text)
        self.assertIn("Matrimonio in Grande", mar_lbls)
        self.assertIn("Matrimonio Matrilineare", mar_lbls)
        self.assertIn("Usa un Gancio", mar_lbls)
        self.assertIn("Cambia o azzera coniuge", mar_lbls)
        self.assertIn("Ritratto: Primo Coniuge", mar_lbls)
        self.assertIn("Stemma reame primo coniuge", mar_lbls)
        self.assertIn("Stemma reame destinatario", mar_lbls)
        self.assertIn("Stemma reame alleato", mar_lbls)
        self.assertFalse(any("casella di spunta" in l.lower() or "opzione " in l.lower() or ",20644" in l or ",1625" in l for l in mar_lbls))
        self.assertEqual(mar.zones[0].key, "proposal_and_send")
        # character_window in the same snapshot must have "Trova Coniuge" for marry_off_button
        ch = next(s for s in scrs_m if s.screen_key == "character_window")
        self.assertIn("Trova Coniuge", [it.label for it in ch.all_items])

        # 2) Replay 002_114505_title_view_window.json (4 clean zones, dynamic title, zero Options, clean succession)
        d_tit = json.loads(captures[1].read_text(encoding="utf-8"))
        rc_tit = []
        for c in d_tit["raw_containers"]:
            nodes = tuple(
                RawNode(
                    widget_id=idx + 1,
                    name=n.get("name") or "",
                    class_name=n.get("class_name") or "",
                    kind=WidgetKind(n.get("kind")),
                    label=n.get("label") or "",
                    enabled=bool(n.get("enabled", True)),
                    selected=bool(n.get("selected", False)),
                    interactive=bool(n.get("interactive", False)),
                    client_point=ScreenPoint(*n["point"]) if n.get("point") else None,
                    width=float((n.get("size") or [0.0, 0.0])[0]),
                    height=float((n.get("size") or [0.0, 0.0])[1]),
                    path=n.get("path") or "",
                    scrollable=bool(n.get("scrollable", False)),
                    sort_y=float((n.get("point") or [0, 0])[1]),
                    sort_x=float((n.get("point") or [0, 0])[0]),
                )
                for idx, n in enumerate(c["nodes"])
            )
            rc_tit.append(RawContainer(int(str(c["container_id"]), 16), c["layer_name"], c["root_name"], nodes))
        scrs_t, _, _ = classify_containers(rc_tit, include_labels=True)
        tit = scrs_t[0]
        self.assertEqual(tit.screen_key, "title_view_window")
        self.assertEqual(tit.title, "Vista Titolo: Contea di Napoli")
        self.assertEqual(
            [z.key for z in tit.zones],
            ["title_actions", "dejure_and_vassals", "holder_and_succession", "window_actions"],
        )
        tit_lbls = [it.label for it in tit.all_items]
        self.assertFalse(any("opzione " in l.lower() or ",16737" in l for l in tit_lbls))
        self.assertIn("Stemma: Contea di Napoli", tit_lbls)
        self.assertIn("Fissa o rimuovi titolo", tit_lbls)
        self.assertIn("Titolo De Iure 1", tit_lbls)
        self.assertIn("Stemma Capitale De Jure: Contea di Napoli", tit_lbls)
        self.assertIn("Ritratto: Attuale Detentore", tit_lbls)
        self.assertIn("Erede in successione 1", tit_lbls)
        self.assertIn("Erede in successione 5", tit_lbls)
        self.assertIn("Stemma reame del detentore", tit_lbls)

    def test_find_title_view_keeps_constant_identity_while_typing(self) -> None:
        base_nodes = [
            RawNode(
                widget_id=10,
                name="find_title_editbox",
                class_name="CPdxGuiEditbox",
                kind=WidgetKind.EDIT,
                label="C",
                enabled=True,
                selected=False,
                interactive=True,
                client_point=ScreenPoint(120, 120),
                width=240.0,
                height=32.0,
                path="/find_title_view/find_title_editbox",
                edit_text="C",
            ),
            RawNode(
                widget_id=11,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Ducato di Cosenza",
                enabled=True,
                selected=False,
                interactive=True,
                client_point=ScreenPoint(120, 220),
                width=300.0,
                height=36.0,
                path="/find_title_view/results/title_button",
            ),
        ]
        s1, _, _ = classify_containers(
            [RawContainer(0x555, "windows", "find_title_view", tuple(base_nodes))],
            include_labels=True,
        )
        updated_nodes = [
            RawNode(
                widget_id=10,
                name="find_title_editbox",
                class_name="CPdxGuiEditbox",
                kind=WidgetKind.EDIT,
                label="Cosenza",
                enabled=True,
                selected=False,
                interactive=True,
                client_point=ScreenPoint(120, 120),
                width=240.0,
                height=32.0,
                path="/find_title_view/find_title_editbox",
                edit_text="Cosenza",
            ),
            base_nodes[1],
        ]
        s2, _, _ = classify_containers(
            [RawContainer(0x555, "windows", "find_title_view", tuple(updated_nodes))],
            include_labels=True,
        )
        self.assertEqual(
            (s1[0].screen_key, s1[0].dialog_id, s1[0].title),
            (s2[0].screen_key, s2[0].dialog_id, s2[0].title),
        )
        self.assertEqual(s2[0].title, "Trova Titolo")
        self.assertIn("Cosenza", s2[0].summary_text)

    def test_attached_anchor_fallback_uses_top_bar_minus_95(self) -> None:
        schema, base, be, make_w = _setup_ram_builder()
        # No 80x80 placer in ingame_topbar: fallback must anchor relative to top_bar.x - 95.0 (1215 - 95 = 1120).
        top_bar = make_w("CPdxGuiWidget", "top_bar", x=1215, y=0, w=640, h=88)
        hbox = make_w("CPdxGuiHBoxLayout", "", x=0, y=0, w=1920, h=88, children=[top_bar])
        ingame_topbar = make_w("CPdxGuiWidget", "ingame_topbar", x=0, y=0, w=1920, h=88, children=[hbox])
        sugg_txt = make_w("CPdxGuiTextbox", "", x=20, y=20, w=30, h=20, text="1")
        sugg_btn = make_w("CPdxGuiPushButton", "suggestions_button", x=0, y=0, w=79, h=69, children=[sugg_txt])
        reset_btn = make_w("CPdxGuiPushButton", "reset_dismissed", x=-266, y=109, w=30, h=30)
        item_lbl = make_w("CPdxGuiTextbox", "", x=10, y=5, w=320, h=30, text="Pochi Cavalieri (3/9)")
        item_btn = make_w("CPdxGuiPushButton", "", x=-103, y=154, w=360, h=40, children=[item_lbl])
        act_box = make_w("CPdxGuiVBoxLayout", "action_items_container", x=0, y=0, w=384, h=400, children=[reset_btn, item_btn])
        action_items = make_w("CPdxGuiWidget", "action_items", x=0, y=0, w=79, h=69, children=[sugg_btn, act_box])
        hud_layer = make_w("CPdxGuiWidget", "hud_layer", w=1920, h=1080, children=[ingame_topbar, action_items])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=2.0, w=1920, h=1080, children=[hud_layer])
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])
        gui_mgr = be.alloc(0x280)
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))
        prov = PdxGuiMemoryProvider(backend=be)
        snap = prov.read_snapshot(include_labels=False)
        act_scr = snap.find_screen("action_items")
        self.assertIsNotNone(act_scr)
        for it in act_scr.all_items:
            if it.client_point is not None:
                self.assertGreater(it.client_point.x, 1000.0)
        sugg_item = next(it for it in act_scr.all_items if "Pochi Cavalieri" in it.label)
        self.assertIsNotNone(sugg_item.client_point)
        # Fallback x offset = 1215 - 95 = 1120 -> item center = (1120 - 103 + 360/2) * 2.0 = 2394
        self.assertGreaterEqual(sugg_item.client_point.x, 2385)
        self.assertLessEqual(sugg_item.client_point.x, 2405)

    def test_pair_checkbox_preserves_existing_real_label(self) -> None:
        cb = RawNode(
            widget_id=1,
            name="cb_named",
            class_name="CPdxGuiCheckbutton",
            kind=WidgetKind.TOGGLE,
            label="Opzione Esplicita",
            enabled=True,
            selected=True,
            interactive=True,
            client_point=ScreenPoint(100, 100),
            width=24.0,
            height=24.0,
            path="/win/hbox_1/cb_named",
        )
        sib = RawNode(
            widget_id=2,
            name="",
            class_name="CPdxGuiTextbox",
            kind=WidgetKind.LABEL,
            label="Altro testo vicino",
            enabled=True,
            selected=False,
            interactive=False,
            client_point=ScreenPoint(180, 100),
            width=120.0,
            height=24.0,
            path="/win/hbox_1/lbl",
        )
        scrs, _, _ = classify_containers([RawContainer(0x901, "windows", "generic_window", (cb, sib))], include_labels=True)
        labels = [it.label for it in scrs[0].all_items]
        self.assertIn("Opzione Esplicita", labels)
        self.assertIn("Altro testo vicino", labels)


if __name__ == "__main__":
    unittest.main()
