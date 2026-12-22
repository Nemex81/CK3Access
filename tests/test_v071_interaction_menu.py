# -*- coding: UTF-8 -*-
"""Adversarial tests for v0.7.1: character_interaction_menu_window, More submenu, markers, and F1 quick portrait."""

from __future__ import annotations

import json
from pathlib import Path
import struct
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
    ScreenPoint,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend, _write_cpdxarray, _write_msvc_std_str  # noqa: E402


def _setup_ram_builder():
    schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
    base = 0x140000000
    be = FakeMemoryBackend(exe_base=base)

    hdr = bytearray(0x1000)
    hdr[0:2] = b"MZ"
    e_lfanew = 0x100
    struct.pack_into("<I", hdr, 0x3C, e_lfanew)
    hdr[e_lfanew : e_lfanew + 4] = b"PE\x00\x00"
    struct.pack_into("<I", hdr, e_lfanew + 8, int(schema["pe_metadata"]["time_date_stamp"], 16))
    struct.pack_into("<I", hdr, e_lfanew + 4 + 20 + 56, int(schema["pe_metadata"]["size_of_image"], 16))
    be.write_at(base, bytes(hdr))

    vts = {k: base + int(v, 16) for k, v in schema["vtable_rvas"].items()}

    def make_gfx(gframe: int) -> int:
        gptr = be.alloc(0x140)
        be.write_u32(gptr, 0x11C, gframe)
        return gptr

    def make_w(
        cls_name: str,
        name: str,
        *,
        flags: int = 0x00,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 40.0,
        h: float = 30.0,
        scale: float = 1.0,
        text: str | None = None,
        gfx_frame: int | None = None,
        children: list[int] | None = None,
    ) -> int:
        sz = 0x490 if cls_name in ("CPdxGuiTextbox", "CPdxGuiEditbox") else 0x240
        wptr = be.alloc(sz)
        be.write_u64(wptr, 0, vts[cls_name])
        be._mem[wptr][0xD0] = flags
        if gfx_frame is not None:
            be.write_u64(wptr, 0xC8, make_gfx(gfx_frame))
        be.write_f32(wptr, 0x110, scale)
        be.write_f32(wptr, 0x120, x)
        be.write_f32(wptr, 0x124, y)
        be.write_f32(wptr, 0x128, w)
        be.write_f32(wptr, 0x12C, h)
        _write_msvc_std_str(be, wptr, 0x1B8, name)
        if text is not None:
            _write_msvc_std_str(be, wptr, 0x450, text)
        if children is not None:
            _write_cpdxarray(be, wptr, 0xF0, children)
        return wptr

    return schema, base, be, make_w


class TestV071InteractionMenu(unittest.TestCase):
    def _build_interaction_ram(self, *, show_more: bool = False):
        schema, base, be, make_w = _setup_ram_builder()

        def make_interaction_row(
            y: float,
            text: str,
            *,
            enabled_row: bool = True,
            has_dont_accept: bool = False,
            has_warning: bool = False,
            favorite_visible: bool = False,
        ) -> int:
            tb = make_w("CPdxGuiTextbox", "", text=text, x=10, y=5, w=200, h=20)
            btn_flags = 0x00 if enabled_row else 0x06
            ibtn = make_w("CPdxGuiPushButton", "interaction_button", flags=btn_flags, x=8, y=0, w=250, h=30, children=[tb])
            hover_deco = make_w("CPdxGuiPushButton", "", x=0, y=0, w=317, h=30)
            fav_btn = make_w("CPdxGuiPushButton", "button_favorite", x=255, y=0, w=30 if favorite_visible else 0, h=30)
            children_outer = [hover_deco, ibtn, fav_btn]
            if has_dont_accept:
                da_ic = make_w("CPdxGuiIcon", "dont_accept", x=275, y=0, w=30, h=30)
                da_btn = make_w("CPdxGuiPushButton", "", x=275, y=0, w=30, h=30, children=[da_ic])
                children_outer.append(da_btn)
            if has_warning:
                warn_ic = make_w("CPdxGuiIcon", "warning_icon", x=290, y=2, w=25, h=25)
                warn_btn = make_w("CPdxGuiPushButton", "", x=285, y=0, w=30, h=30, children=[warn_ic])
                children_outer.append(warn_btn)
            outer_btn = make_w("CPdxGuiPushButton", "", x=0, y=y, w=317, h=30, children=children_outer)
            return make_w("CPdxGuiWidget", "interaction_widget", x=500, y=y, w=317, h=30, children=[outer_btn])

        # Character header info
        char_name = make_w("CPdxGuiTextbox", "character_name", x=510, y=80, w=200, h=24, text="Contessa Vigdis")
        pin_b = make_w("CPdxGuiPushButton", "button_pin", x=710, y=80, w=25, h=25)
        barb_b = make_w("CPdxGuiPushButton", "customize_portrait", x=738, y=80, w=25, h=25)
        ren_b = make_w("CPdxGuiPushButton", "button_rename", x=766, y=80, w=25, h=25)
        goto_b = make_w("CPdxGuiPushButton", "button_go_to_my_location", x=794, y=80, w=25, h=25)
        char_info = make_w(
            "CPdxGuiWidget",
            "character_info",
            x=500,
            y=75,
            w=317,
            h=32,
            children=[char_name, pin_b, barb_b, ren_b, goto_b],
        )

        # Category 1: Diplomazia
        cat1_lbl = make_w("CPdxGuiTextbox", "category_name", x=510, y=120, w=200, h=24, text="Diplomazia")
        cat1_hdr = make_w("CPdxGuiWidget", "category_gridbox_container", x=500, y=120, w=317, h=30, children=[cat1_lbl])
        row_gift = make_interaction_row(155.0, "Invia Dono", favorite_visible=True)
        row_marry = make_interaction_row(190.0, "Organizza Matrimonio", has_dont_accept=True)
        row_more1 = make_interaction_row(225.0, "Altro...")
        grid1 = make_w("CPdxGuiDynamicGridBox", "interaction_list", x=500, y=155, w=317, h=120, children=[row_gift, row_marry, row_more1])
        grp1 = make_w("CPdxGuiFlowContainer", "", x=500, y=120, w=317, h=160, children=[cat1_hdr, grid1])

        # Category 2: Ostile + Marriage checkbox row (button_standard_hover wrapping button_checkbox_label flags=0x20)
        cat2_lbl = make_w("CPdxGuiTextbox", "category_name", x=510, y=290, w=200, h=24, text="Ostile")
        cat2_hdr = make_w("CPdxGuiWidget", "category_gridbox_container", x=500, y=290, w=317, h=30, children=[cat2_lbl])
        row_imprison = make_interaction_row(325.0, "Imprigiona", has_warning=True)
        row_war = make_interaction_row(360.0, "Dichiara Guerra", enabled_row=False)
        chk_lbl = make_w("CPdxGuiTextbox", "", x=20, y=5, w=220, h=20, text="Autorizzato a sposarsi")
        chk_inner = make_w("CPdxGuiPushButton", "button", flags=0x20, x=12, y=0, w=280, h=30, children=[chk_lbl])
        row_marry_chk = make_w("CPdxGuiPushButton", "", x=0, y=395, w=317, h=30, children=[chk_inner])
        row_marry_wrap = make_w("CPdxGuiWidget", "interaction_widget", x=500, y=395, w=317, h=30, children=[row_marry_chk])
        grid2 = make_w("CPdxGuiDynamicGridBox", "interaction_list", x=500, y=325, w=317, h=120, children=[row_imprison, row_war, row_marry_wrap])
        grp2 = make_w("CPdxGuiFlowContainer", "", x=500, y=290, w=317, h=160, children=[cat2_hdr, grid2])

        cat_list = make_w("CPdxGuiFlowContainer", "category_interaction_list", x=500, y=120, w=317, h=360, children=[grp1, grp2])

        # More submenu (shares overlapping Y=160..220 alongside main menu horizontally at X=830)
        more_r1 = make_interaction_row(160.0, "Scambia Ostaggi")
        more_r2 = make_interaction_row(195.0, "Chiedi Conversione", has_dont_accept=True)
        more_grid = make_w("CPdxGuiDynamicGridBox", "interaction_list", x=830, y=160, w=317, h=100, children=[more_r1, more_r2])
        more_flags = 0x00 if show_more else 0x08
        more_box = make_w("CPdxGuiContainer", "more_interactions_container", flags=more_flags, x=830, y=130, w=317, h=150, children=[more_grid])

        close_hidden = make_w("CPdxGuiPushButton", "button_close", flags=0x00, w=0, h=0)
        menu_root = make_w(
            "CPdxGuiWidget",
            "character_interaction_menu_window",
            w=1200,
            h=900,
            children=[close_hidden, char_info, cat_list, more_box],
        )

        # Lower-priority background window behind modal menu
        bg_char = make_w("CPdxGuiWidget", "character_window", w=600, h=800, children=[make_w("CPdxGuiPushButton", "button_close", x=550, y=20, w=30, h=30)])
        top_layer = make_w("CPdxGuiWidget", "top", children=[menu_root])
        mid_layer = make_w("CPdxGuiWidget", "middle", children=[bg_char])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=1.0, w=1920, h=1080, children=[top_layer, mid_layer])
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])

        gui_mgr = be.alloc(0x280)
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))
        return be, more_box

    def test_pdxgui_reader_and_classifier_deduplicate_interaction_rows_with_markers_and_categories(self) -> None:
        be, _ = self._build_interaction_ram(show_more=False)
        prov = PdxGuiMemoryProvider(backend=be)
        snap = prov.read_snapshot(include_labels=False)
        self.assertEqual(snap.status, ProviderStatus.READY)
        self.assertEqual(snap.screens[0].screen_key, "character_interaction_menu_window")

        menu = snap.screens[0]
        self.assertTrue(menu.is_modal)
        self.assertEqual(menu.title, "Interazioni: Contessa Vigdis")
        self.assertEqual([z.key for z in menu.zones], ["main_interactions", "character_actions"])

        main_items = menu.zones[0].items
        self.assertEqual(
            [it.label for it in main_items],
            [
                "Invia Dono, Diplomazia",
                "Organizza Matrimonio, Diplomazia, probabile rifiuto",
                "Altro..., Diplomazia",
                "Imprigiona, Ostile, avviso",
                "Dichiara Guerra, Ostile",
                "Autorizzato a sposarsi, Ostile",
            ],
        )
        # Zero generic Option labels, zero button_favorite duplicates, real enabled state from interaction_button
        self.assertFalse(any("Opzione" in it.label for it in main_items))
        self.assertTrue(all(it.scrollable for it in main_items))
        self.assertFalse(main_items[4].enabled)
        self.assertTrue(main_items[0].enabled)

        action_lbls = [it.label for it in menu.zones[1].items]
        self.assertEqual(
            action_lbls,
            [
                "Fissa o rimuovi personaggio",
                "Barbiere",
                "Rinomina personaggio",
                "Centra visuale sul personaggio",
            ],
        )

    def test_more_interactions_opens_foreground_zone_and_controller_auto_focuses_first_item(self) -> None:
        be, more_box = self._build_interaction_ram(show_more=False)
        prov = PdxGuiMemoryProvider(backend=be)
        exe = FakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))

        # Open main menu and move down to "Altro..., Diplomazia"
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "character_interaction_menu_window")
        ctrl.dispatch_action("next_item")
        ctrl.dispatch_action("next_item")
        self.assertIn("Altro...", ctrl.get_status_text())

        # Reveal more_interactions_container -> zones swap, title changes -> C-06 auto-resets cursor to first More option!
        be._mem[more_box][0xD0] = 0x00
        sink.speeches.clear()
        ctrl.poll_once()
        scr_more = ctrl.last_snapshot.screens[0]
        self.assertEqual(scr_more.title, "Altre Interazioni: Contessa Vigdis")
        self.assertEqual([z.key for z in scr_more.zones], ["more_interactions", "main_interactions", "character_actions"])
        self.assertEqual(
            [it.label for it in scr_more.zones[0].items],
            ["Scambia Ostaggi", "Chiedi Conversione, probabile rifiuto"],
        )
        # No generic interleaved items and cursor reset to item 0 of Altre Interazioni
        self.assertTrue(any(m == "Altre Interazioni: Contessa Vigdis" and intr for m, intr in sink.speeches))
        self.assertTrue(any("Scambia Ostaggi, 1 di 2" in m and not intr for m, intr in sink.speeches))

    def test_character_window_places_main_portrait_in_zone1_for_quick_right_click(self) -> None:
        base = "/middle/character_window"
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Conte Hæsteinn di Montaigu", interactive=False, path=f"{base}/character_name"),
            RawNode(
                2,
                "",
                "CGuiPortraitButton",
                WidgetKind.PORTRAIT,
                "",
                interactive=True,
                client_point=ScreenPoint(220, 320),
                sort_y=320,
                sort_x=220,
                path=f"{base}/main_characters/tutorial_highlight_main_character_button/CGuiPortraitButton",
            ),
            RawNode(
                3,
                "",
                "CGuiPortraitButton",
                WidgetKind.PORTRAIT,
                "",
                interactive=True,
                client_point=ScreenPoint(420, 720),
                sort_y=720,
                sort_x=420,
                path=f"{base}/children/CGuiPortraitButton",
            ),
            RawNode(4, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(580, 60)),
        )
        scr = classify_containers([RawContainer(10, "middle", "character_window", nodes)], include_labels=False)[0][0]
        by_zone = {z.key: z for z in scr.zones}
        z1_lbls = [it.label for it in by_zone["stats_and_traits"].items]
        z_rel_lbls = [it.label for it in by_zone["relations_and_court"].items]
        self.assertTrue(any("Conte Hæsteinn di Montaigu" in lbl and "Shift più Invio per interazioni" in lbl for lbl in z1_lbls))
        self.assertIn("Ritratto: Figlio o Figlia", z_rel_lbls)
        self.assertFalse(any("Shift più Invio per interazioni" in lbl for lbl in z_rel_lbls))

    def test_puppet_filter_button_transparent_active_and_out_of_range_notice(self) -> None:
        _, base, be, make_w = _setup_ram_builder()
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))

        p_cnt_lbl = make_w("CPdxGuiTextbox", "", x=10, y=20, w=20, h=15, text="3")
        puppet_active = make_w("CPdxGuiPushButton", "", flags=0x20, x=20, y=80, w=80, h=60, gfx_frame=2, children=[p_cnt_lbl])
        puppet_flow = make_w("CPdxGuiFlowContainer", "", x=10, y=40, w=80, h=160, children=[puppet_active])

        cname = make_w("CPdxGuiTextbox", "character_name", x=100, y=50, w=200, h=24, text="Basileus Michele")
        cinfo = make_w("CPdxGuiWidget", "character_info", x=90, y=40, w=317, h=32, children=[cname])
        oor_lbl = make_w("CPdxGuiTextbox", "label", x=100, y=85, w=280, h=24, text="Fuori portata diplomatica")
        oor_box = make_w("CPdxGuiWidget", "", x=90, y=80, w=317, h=40, children=[oor_lbl])
        menu = make_w("CPdxGuiWidget", "character_interaction_menu_window", w=500, h=400, children=[puppet_flow, cinfo, oor_box])

        top_layer = make_w("CPdxGuiWidget", "top", children=[menu])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=1.0, w=1920, h=1080, children=[top_layer])
        be.write_u64(be.alloc(0x280), 0, 0)  # no-op offset alignment
        gui_mgr = be.alloc(0x280)
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

        prov = PdxGuiMemoryProvider(backend=be)
        snap = prov.read_snapshot(include_labels=False)
        scr = snap.find_screen("character_interaction_menu_window")
        self.assertIsNotNone(scr)
        by_zone = {z.key: z for z in scr.zones}
        self.assertIn("Fuori portata diplomatica", by_zone["main_interactions"].items[0].label)
        p_tab = by_zone["puppet_filters"].items[0]
        self.assertEqual(p_tab.kind, WidgetKind.TAB)
        self.assertTrue(p_tab.selected)
        self.assertEqual(p_tab.label, "Opzione burattino 1 (3 azioni)")


if __name__ == "__main__":
    unittest.main()
