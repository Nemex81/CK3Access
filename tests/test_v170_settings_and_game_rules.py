# -*- coding: UTF-8 -*-
"""Tests for Settings (jomini_settings_window), Game Rules (2-col, presets, read-only), Confirmations, and Message Settings."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import build_context_help_entries  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    ScrollAreaState,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeSpeechSink  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend, _write_msvc_std_str  # noqa: E402


def _make_ram_helpers():
    schema = json.loads((ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_schema.json").read_text(encoding="utf-8"))
    be = FakeMemoryBackend()
    base = be.exe_base
    dos_hdr = bytearray(0x1000)
    dos_hdr[:2] = b"MZ"
    struct.pack_into("<I", dos_hdr, 0x3C, 0x80)
    dos_hdr[0x80:0x84] = b"PE\x00\x00"
    struct.pack_into("<I", dos_hdr, 0x80 + 8, int(schema["pe_metadata"]["time_date_stamp"], 16))
    struct.pack_into("<I", dos_hdr, 0x80 + 4 + 20 + 56, int(schema["pe_metadata"]["size_of_image"], 16))
    be.write_at(base, bytes(dos_hdr))
    vtables = {name: base + int(rva, 16) for name, rva in schema["vtable_rvas"].items()}
    gui_mgr = be.alloc(0x280)
    be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

    def mk_widget(
        cls_name: str,
        wname: str,
        *,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 100.0,
        h: float = 30.0,
        flags: int = 0x00,
        text: str = "",
        extra_size: int = 0x960,
    ) -> int:
        ptr = be.alloc(extra_size)
        be.write_u64(ptr, 0, vtables[cls_name])
        be._mem[ptr][0xD0] = flags
        struct.pack_into("<ffff", be._mem[ptr], 0x120, float(x), float(y), float(w), float(h))
        _write_msvc_std_str(be, ptr, 0x1B8, wname)
        if text:
            _write_msvc_std_str(be, ptr, 0x450, text)
        return ptr

    def set_children(parent: int, children: list[int]) -> None:
        arr = be.alloc(max(1, len(children)) * 8)
        for i, ch in enumerate(children):
            be.write_u64(arr, i * 8, ch)
        be.write_u64(parent, 0xF0, arr)
        be.write_u32(parent, 0xF8, len(children))
        be.write_u32(parent, 0xFC, len(children))

    return schema, be, gui_mgr, vtables, mk_widget, set_children


class TestV170SettingsAndGameRules(unittest.TestCase):
    def test_ram_settings_closed_open_dropdown_slider_buttons_segmented_and_footer(self) -> None:
        _schema, be, gui_mgr, vtables, mk_w, set_children = _make_ram_helpers()

        layer_sentinel = mk_w("CPdxGuiWidget", "_layer_")
        root = mk_w("CPdxGuiWidget", "_root_", w=1280, h=720)
        struct.pack_into("<f", be._mem[root], 0x110, 1.0)
        tt_root = mk_w("CPdxGuiWidget", "_tooltip_root_")
        be.write_u64(gui_mgr, 0xC8, layer_sentinel)
        be.write_u64(gui_mgr, 0xD0, root)
        be.write_u64(gui_mgr, 0xD8, tt_root)

        # Backdrop 1280x720 must be filtered even below 1500x800
        backdrop = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=1280, h=720)
        hdr = mk_w("CPdxGuiTextbox", "header_text", x=40, y=10, w=300, h=30, text="Impostazioni")

        # Tabs (Gioco active, Audio inactive)
        tab1_gfx = be.alloc(0x290)
        be.write_u64(tab1_gfx, 0, vtables["CPdxGuiGfxTypeTogglePushButton"])
        be._mem[tab1_gfx][0x27C] = 1
        tab1 = mk_w("CPdxGuiPushButton", "", x=60, y=60, w=140, h=32)
        be.write_u64(tab1, 0xC8, tab1_gfx)
        tab1_txt = mk_w("CPdxGuiTextbox", "tab_name", x=10, y=4, w=100, h=24, text="Gioco")
        set_children(tab1, [tab1_txt])

        tab2_gfx = be.alloc(0x290)
        be.write_u64(tab2_gfx, 0, vtables["CPdxGuiGfxTypeTogglePushButton"])
        be._mem[tab2_gfx][0x27C] = 0
        tab2 = mk_w("CPdxGuiPushButton", "", x=210, y=60, w=140, h=32)
        be.write_u64(tab2, 0xC8, tab2_gfx)
        tab2_txt = mk_w("CPdxGuiTextbox", "tab_name", x=10, y=4, w=100, h=24, text="Audio")
        set_children(tab2, [tab2_txt])
        tab_bar = mk_w("CPdxGuiHBoxLayout", "", x=0, y=0, w=600, h=40)
        set_children(tab_bar, [tab1, tab2])

        # Category + grouping_gridbox inside settings_grouping
        cat_lbl = mk_w("CPdxGuiTextbox", "", x=60, y=110, w=200, h=26, text="Audio e Video")

        # Row 1: Slider with 4 anonymous sub-buttons + formatted value text "70%"
        r1_title = mk_w("CPdxGuiTextbox", "setting_title", x=60, y=150, w=260, h=24, text="Volume Principale")
        r1_slider = mk_w("CPdxGuiScrollBar", "setting_value_scrollbar", x=0, y=0, w=300, h=20)
        struct.pack_into("<fffff", be._mem[r1_slider], 0x418, 70.0, 0.0, 100.0, 5.0, 20.0)
        dec_btn = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=20, h=20)
        inc_btn = mk_w("CPdxGuiPushButton", "", x=280, y=0, w=20, h=20)
        knob_btn = mk_w("CPdxGuiPushButton", "", x=180, y=0, w=12, h=20)
        track_btn = mk_w("CPdxGuiPushButton", "", x=20, y=0, w=260, h=20, flags=0x20)
        set_children(r1_slider, [track_btn, dec_btn, inc_btn, knob_btn])
        be.write_u64(r1_slider, 0x438, dec_btn)
        be.write_u64(r1_slider, 0x440, inc_btn)
        be.write_u64(r1_slider, 0x448, knob_btn)
        be.write_u64(r1_slider, 0x450, track_btn)
        r1_fmt = mk_w("CPdxGuiTextbox", "", x=310, y=3, w=60, h=20, text="70%")
        r1_wrap = mk_w("CPdxGuiContainer", "setting_value", x=360, y=150, w=460, h=30)
        set_children(r1_wrap, [r1_slider, r1_fmt])

        # Row 2: Checkbox + restart "*"
        r2_title = mk_w("CPdxGuiTextbox", "setting_title", x=60, y=195, w=240, h=24, text="Compressione Salvataggi")
        r2_star = mk_w("CPdxGuiTextbox", "", x=305, y=195, w=14, h=20, text="*")
        r2_cb = mk_w("CPdxGuiCheckButton", "setting_bool_cb", x=0, y=0, w=28, h=28)
        be._mem[r2_cb][0x918] = 1
        r2_hbox = mk_w("CPdxGuiHBoxLayout", "", x=0, y=0, w=100, h=30)
        set_children(r2_hbox, [r2_cb])
        r2_bool = mk_w("CPdxGuiWidget", "setting_bool", x=360, y=195, w=100, h=30)
        set_children(r2_bool, [r2_hbox])

        # Row 3: CLOSED dropdown with visible active_item (CPdxGuiContainer -> button_drop) + hidden list (CPdxGuiScrollArea)
        r3_title = mk_w("CPdxGuiTextbox", "setting_title", x=60, y=240, w=240, h=24, text="Lingua")
        dd = mk_w("CPdxGuiDropdown", "setting_enum_dropdown", x=360, y=240, w=240, h=32)
        active_box = mk_w("CPdxGuiContainer", "", x=0, y=0, w=240, h=32, flags=0x00)
        btn_drop = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=240, h=32)
        btn_drop_txt = mk_w("CPdxGuiTextbox", "", x=8, y=4, w=200, h=24, text="Italiano")
        set_children(btn_drop, [btn_drop_txt])
        set_children(active_box, [btn_drop])

        dd_opt1_t = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=180, h=22, text="Italiano")
        dd_opt1 = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=200, h=28)
        set_children(dd_opt1, [dd_opt1_t])
        dd_opt2_t = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=180, h=22, text="Inglese")
        dd_opt2 = mk_w("CPdxGuiPushButton", "", x=0, y=30, w=200, h=28)
        set_children(dd_opt2, [dd_opt2_t])
        dd_grid = mk_w("CPdxGuiDynamicGridBox", "", x=0, y=0, w=200, h=70)
        set_children(dd_grid, [dd_opt1, dd_opt2])
        dd_list = mk_w("CPdxGuiScrollArea", "", x=5, y=32, w=200, h=90, flags=0x08)
        set_children(dd_list, [dd_grid])
        set_children(dd, [active_box, dd_list])
        be.write_u64(dd, 0x3F8, dd_list)
        be.write_u64(dd, 0x400, dd_grid)
        be.write_u64(dd, 0x408, active_box)
        be._mem[dd][0x410] = 0
        struct.pack_into("<i", be._mem[dd], 0x42C, 1)

        # Row 4: Segmented control (Bassa inactive, Alta active via children[1] visible)
        r4_title = mk_w("CPdxGuiTextbox", "setting_title", x=60, y=290, w=240, h=24, text="Qualità Ombre")
        seg0_inact_t = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=100, h=22, text="Bassa")
        seg0_inact = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=120, h=30, flags=0x00)
        set_children(seg0_inact, [seg0_inact_t])
        seg0_act_t = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=100, h=22, text="Bassa")
        seg0_act = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=120, h=30, flags=0x08)
        set_children(seg0_act, [seg0_act_t])
        seg0 = mk_w("CPdxGuiContainer", "", x=0, y=0, w=120, h=30)
        set_children(seg0, [seg0_inact, seg0_act])

        seg1_inact_t = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=100, h=22, text="Alta")
        seg1_inact = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=120, h=30, flags=0x08)
        set_children(seg1_inact, [seg1_inact_t])
        seg1_act_t = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=100, h=22, text="Alta")
        seg1_act = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=120, h=30, flags=0x00)
        set_children(seg1_act, [seg1_act_t])
        seg1 = mk_w("CPdxGuiContainer", "", x=130, y=0, w=120, h=30)
        set_children(seg1, [seg1_inact, seg1_act])

        seg_grid = mk_w("CPdxGuiDynamicGridBox", "segmented_control", x=360, y=290, w=260, h=32)
        set_children(seg_grid, [seg0, seg1])

        group_grid = mk_w("CPdxGuiDynamicGridBox", "grouping_gridbox", x=0, y=40, w=900, h=360)
        set_children(group_grid, [r1_title, r1_wrap, r2_title, r2_star, r2_bool, r3_title, dd, r4_title, seg_grid])
        grp = mk_w("CPdxGuiContainer", "settings_grouping", x=40, y=110, w=920, h=420)
        set_children(grp, [cat_lbl, group_grid])

        # Second unindexed settings_grouping category ("Salvataggi") inside dynamicgridbox "settings"
        cat2_lbl = mk_w("CPdxGuiTextbox", "", x=60, y=340, w=200, h=26, text="Salvataggi")
        r5_title = mk_w("CPdxGuiTextbox", "setting_title", x=60, y=380, w=240, h=24, text="Salvataggio Cloud")
        r5_cb = mk_w("CPdxGuiCheckButton", "setting_bool_cb", x=0, y=0, w=28, h=28)
        be._mem[r5_cb][0x918] = 0
        r5_hbox = mk_w("CPdxGuiHBoxLayout", "", x=0, y=0, w=100, h=30)
        set_children(r5_hbox, [r5_cb])
        r5_bool = mk_w("CPdxGuiWidget", "setting_bool", x=360, y=380, w=100, h=30)
        set_children(r5_bool, [r5_hbox])
        group_grid2 = mk_w("CPdxGuiDynamicGridBox", "grouping_gridbox", x=0, y=40, w=900, h=80)
        set_children(group_grid2, [r5_title, r5_bool])
        grp2 = mk_w("CPdxGuiContainer", "settings_grouping", x=40, y=340, w=920, h=140)
        set_children(grp2, [cat2_lbl, group_grid2])
        settings_dyn = mk_w("CPdxGuiDynamicGridBox", "settings", x=0, y=0, w=960, h=520)
        set_children(settings_dyn, [grp, grp2])

        # Anonymous footer buttons & Italian restart banner ("riavvii")
        restart_lbl = mk_w("CPdxGuiTextbox", "", x=60, y=640, w=500, h=24, text="Alcune impostazioni non avranno effetto finché non riavvii il gioco.")
        discard_btn = mk_w("CPdxGuiPushButton", "", x=620, y=640, w=180, h=36)
        discard_txt = mk_w("CPdxGuiTextbox", "", x=10, y=6, w=160, h=24, text="Annulla Modifiche")
        set_children(discard_btn, [discard_txt])
        save_btn = mk_w("CPdxGuiPushButton", "", x=820, y=640, w=180, h=36)
        save_txt = mk_w("CPdxGuiTextbox", "", x=10, y=6, w=160, h=24, text="OK")
        set_children(save_btn, [save_txt])

        settings_win = mk_w("CPdxGuiWindow", "jomini_settings_window", x=0, y=0, w=1280, h=720)
        set_children(settings_win, [backdrop, hdr, tab_bar, settings_dyn, restart_lbl, discard_btn, save_btn])
        conf_layer = mk_w("CPdxGuiWidget", "confirmation", w=1280, h=720)
        set_children(conf_layer, [settings_win])
        set_children(root, [conf_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap_closed = prov.read_snapshot(include_labels=False)
            self.assertEqual(snap_closed.screens[0].screen_key, "jomini_settings_window")
            scr = snap_closed.screens[0]

            all_lbls = [it.label for it in scr.all_items]
            self.assertFalse(any(lbl.startswith("Opzione") for lbl in all_lbls))

            slider_it = next(it for it in scr.all_items if it.kind == WidgetKind.SLIDER)
            self.assertEqual(slider_it.label, "Volume Principale")
            self.assertIn("70%", slider_it.secondary_text)
            self.assertIn("Audio e Video", slider_it.secondary_text)
            self.assertEqual(slider_it.progress_step, 5.0)
            self.assertEqual(slider_it.progress_page_step, 20.0)
            self.assertIsNotNone(slider_it.prev_point)
            self.assertIsNotNone(slider_it.next_point)
            self.assertLess(slider_it.prev_point.x, slider_it.next_point.x)

            toggles = [it for it in scr.all_items if it.kind == WidgetKind.TOGGLE]
            cb_it = next(it for it in toggles if it.label == "Compressione Salvataggi")
            self.assertTrue(cb_it.selected)
            self.assertIn("richiede riavvio", cb_it.secondary_text)
            self.assertIn("Audio e Video", cb_it.secondary_text)
            cb2_it = next(it for it in toggles if it.label == "Salvataggio Cloud")
            self.assertFalse(cb2_it.selected)
            self.assertIn("Salvataggi", cb2_it.secondary_text)
            self.assertNotIn("Audio e Video", cb2_it.secondary_text)

            dd_it = next(it for it in scr.all_items if it.kind == WidgetKind.DROPDOWN)
            self.assertEqual(dd_it.label, "Lingua: Italiano")
            self.assertFalse(dd_it.dropdown_open)

            seg_items = [it for it in scr.all_items if "Qualità Ombre" in it.label]
            self.assertEqual([it.label for it in seg_items], ["Qualità Ombre: Bassa", "Qualità Ombre: Alta"])
            self.assertFalse(seg_items[0].selected)
            self.assertTrue(seg_items[1].selected)

            primary_zone = next(z for z in scr.zones if z.key == "primary")
            self.assertEqual([it.label for it in primary_zone.items], [
                "Alcune impostazioni non avranno effetto finché non riavvii il gioco.",
                "Annulla Modifiche",
                "OK",
            ])
            self.assertIn("riavvii", scr.summary_text.lower())

            # Open the dropdown natively (+0x410 = 1, list flags = 0x00, selected_index = 1)
            be._mem[dd][0x410] = 1
            be._mem[dd_list][0xD0] = 0x00
            snap_open = prov.read_snapshot(include_labels=False)
            self.assertEqual(snap_open.screens[0].screen_key, "dropdown_popup_jomini_settings_window")
            dd_opts = snap_open.screens[0].all_items
            self.assertEqual([o.label for o in dd_opts], ["Italiano", "Inglese"])
            self.assertFalse(dd_opts[0].selected)
            self.assertTrue(dd_opts[1].selected)
        finally:
            prov.close()

    def test_executor_step_aware_slider_scroll_point_and_timeout_announcement(self) -> None:
        wexec = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=False)
        sa = ScrollAreaState(
            clip_left=100.0,
            clip_top=100.0,
            clip_right=900.0,
            clip_bottom=700.0,
            anchor_point=ScreenPoint(500.0, 400.0),
            v_value=0.0,
            v_min=0.0,
            v_max=1000.0,
            v_wheelstep=60.0,
            has_v_scroll=True,
        )
        slider_w = RawNode(
            widget_id=501,
            name="setting_value_scrollbar",
            class_name="CPdxGuiScrollBar",
            kind=WidgetKind.SLIDER,
            label="Volume Master",
            client_point=ScreenPoint(510.0, 200.0),
            prev_point=ScreenPoint(370.0, 200.0),
            next_point=ScreenPoint(650.0, 200.0),
            width=300.0,
            height=20.0,
            progress_val=50.0,
            progress_min=0.0,
            progress_max=100.0,
            progress_step=5.0,
            progress_page_step=20.0,
            scroll_area=sa,
        )
        scrs, _, _ = classify_containers(
            [RawContainer(container_id=1, layer_name="confirmation", root_name="jomini_settings_window", nodes=(slider_w,))],
            include_labels=False,
        )
        wn = scrs[0].all_items[0]

        with patch.object(wexec, "click_point_repeat", return_value=True) as mock_repeat:
            self.assertTrue(wexec.adjust_slider(wn, 0.1))
            mock_repeat.assert_called_once_with(ScreenPoint(650.0, 200.0), count=1)

        with patch.object(wexec, "click_point_repeat", return_value=True) as mock_repeat:
            self.assertTrue(wexec.adjust_slider(wn, -0.25))
            mock_repeat.assert_called_once_with(ScreenPoint(370.0, 200.0), count=4)

        with patch.object(wexec, "_resolve_screen_point", side_effect=lambda pt, _h: pt) as mock_res, patch.object(
            wexec, "_dispatch_worker"
        ):
            self.assertTrue(wexec.scroll_widget_async(wn, -3))
            used_pt = mock_res.call_args[0][0]
            self.assertLess(used_pt.x, 150.0)

        # Controller C-06 slider timeout must announce instead of failing silently
        class _StaticProv:
            def __init__(self, s: UISnapshot) -> None:
                self.snap = s

            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                return self.snap

        now_ms = [1000]
        snap = UISnapshot(status=ProviderStatus.READY, viewport_w=1920, viewport_h=1080, screens=scrs)
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(_StaticProv(snap), FakeExecutor(), SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()
        sink.speeches.clear()
        ctrl.dispatch_action("right_item")
        now_ms[0] = 2200
        ctrl.poll_once()
        self.assertTrue(any("Volume Master, nessuna variazione." in m for m, _ in sink.speeches))

    def test_game_rules_2col_ram_stepper_achievements_autoscroll_and_pause_readonly(self) -> None:
        _schema, be, gui_mgr, _vt, mk_w, set_children = _make_ram_helpers()
        layer_sentinel = mk_w("CPdxGuiWidget", "_layer_")
        root = mk_w("CPdxGuiWidget", "_root_", w=1280, h=720)
        struct.pack_into("<f", be._mem[root], 0x110, 1.0)
        tt_root = mk_w("CPdxGuiWidget", "_tooltip_root_")
        be.write_u64(gui_mgr, 0xC8, layer_sentinel)
        be.write_u64(gui_mgr, 0xD0, root)
        be.write_u64(gui_mgr, 0xD8, tt_root)

        backdrop = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=1280, h=720)
        hdr = mk_w("CPdxGuiTextbox", "header_text", x=40, y=10, w=300, h=30, text="Regole di Gioco")

        # Ironman + Achievements header block using real icons.gui names + children
        iron_en = mk_w("CPdxGuiPushButton", "enable", x=60, y=55, w=90, h=28)
        iron_en_t = mk_w("CPdxGuiTextbox", "", x=4, y=4, w=80, h=20, text="Abilita")
        set_children(iron_en, [iron_en_t])
        iron_btns = mk_w("CPdxGuiHBoxLayout", "buttons", x=0, y=0, w=100, h=28)
        set_children(iron_btns, [iron_en])
        iron_cross = mk_w("CPdxGuiIcon", "", x=20, y=20, w=20, h=20)
        iron_ico = mk_w("CPdxGuiIcon", "ironman_icon", x=10, y=55, w=40, h=40)
        set_children(iron_ico, [iron_cross])
        iron_box = mk_w("CPdxGuiHBoxLayout", "ironman", x=40, y=55, w=220, h=40)
        set_children(iron_box, [iron_ico, iron_btns])

        ach_debug_hidden = mk_w("CPdxGuiIcon", "", x=20, y=0, w=18, h=18, flags=0x08)
        ach_ico_en = mk_w("CPdxGuiIcon", "", x=280, y=55, w=40, h=40, flags=0x00)
        set_children(ach_ico_en, [ach_debug_hidden])
        ach_cross = mk_w("CPdxGuiIcon", "", x=20, y=20, w=20, h=20, flags=0x00)
        ach_ico_dis = mk_w("CPdxGuiIcon", "", x=280, y=55, w=40, h=40, flags=0x08)
        set_children(ach_ico_dis, [ach_cross])
        ach_lbl_hdr = mk_w("CPdxGuiTextbox", "", x=330, y=55, w=150, h=20, text="Risultati")
        ach_lbl_val = mk_w("CPdxGuiTextbox", "", x=330, y=76, w=150, h=20, text="Disponibili")
        ach_box = mk_w("CPdxGuiHBoxLayout", "achievements", x=270, y=55, w=240, h=45)
        set_children(ach_box, [ach_ico_en, ach_ico_dis, ach_lbl_hdr, ach_lbl_val])

        # Preset dropdown + Salva/Elimina spaced < 200px from Category at 720p (scale invariant test)
        preset_dd = mk_w("CPdxGuiDropdown", "", x=530, y=74, w=133, h=24)
        preset_dd_box = mk_w("CPdxGuiContainer", "", x=0, y=0, w=133, h=24)
        preset_dd_btn = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=133, h=24)
        preset_dd_txt = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=115, h=18, text="Nessun preset")
        set_children(preset_dd_btn, [preset_dd_txt])
        set_children(preset_dd_box, [preset_dd_btn])
        set_children(preset_dd, [preset_dd_box])
        preset_save_btn = mk_w("CPdxGuiPushButton", "", x=530, y=100, w=64, h=22)
        set_children(preset_save_btn, [mk_w("CPdxGuiTextbox", "", x=4, y=2, w=56, h=18, text="Salva")])

        # Category filter header ("Filtri delle Regole di Gioco") + dropdown within 160px of Preset at 720p
        cat_hdr_lbl = mk_w("CPdxGuiTextbox", "", x=690, y=50, w=200, h=20, text="Filtri delle Regole di Gioco")
        cat_dd = mk_w("CPdxGuiDropdown", "", x=690, y=74, w=133, h=24)
        cat_dd_box = mk_w("CPdxGuiContainer", "", x=0, y=0, w=133, h=24)
        cat_dd_btn = mk_w("CPdxGuiPushButton", "", x=0, y=0, w=133, h=24)
        cat_dd_txt = mk_w("CPdxGuiTextbox", "", x=6, y=4, w=115, h=18, text="Tutte")
        set_children(cat_dd_btn, [cat_dd_txt])
        set_children(cat_dd_box, [cat_dd_btn])
        set_children(cat_dd, [cat_dd_box])

        # 2-column fixedgridbox with 4 anonymous rule cards (2 rows x 2 cols)
        rule_specs = [
            (0, 0, "Difficoltà", "Normale", "Impostazione standard equilibrata.", False),
            (450, 0, "Dominio AI", "Molto Facile", "Riduce le limitazioni giocatore.", True),
            (0, 170, "Epidemie", "Storiche", "Focolai secondo il periodo storico.", False),
            (450, 170, "Matrimoni Matti", "Disattivati", "Mantiene regole dinastiche classiche.", False),
        ]
        card_ptrs: list[int] = []
        rule1_val_ptr = 0
        for idx, (rx, ry, rname, rval, rdesc, blocks_ach) in enumerate(rule_specs):
            t_lbl = mk_w("CPdxGuiTextbox", "", x=10, y=8, w=380, h=24, text=rname)
            prev_b = mk_w("CPdxGuiPushButton", "", x=10, y=44, w=25, h=25)
            v_lbl = mk_w("CPdxGuiTextbox", "", x=45, y=44, w=150, h=24, text=rval)
            if idx == 1:
                rule1_val_ptr = v_lbl
            next_b = mk_w("CPdxGuiPushButton", "", x=210, y=44, w=25, h=25)
            d_lbl = mk_w("CPdxGuiTextbox", "", x=10, y=82, w=390, h=60, text=rdesc)
            children = [t_lbl, prev_b, v_lbl, next_b, d_lbl]
            if blocks_ach:
                blk_cross = mk_w("CPdxGuiIcon", "", x=11, y=11, w=11, h=11)
                blk_ico = mk_w("CPdxGuiIcon", "", x=180, y=44, w=22, h=22)
                set_children(blk_ico, [blk_cross])
                children.append(blk_ico)
            card = mk_w("CPdxGuiWidget", "", x=rx, y=ry, w=420, h=165)
            set_children(card, children)
            card_ptrs.append(card)

        rules_grid = mk_w("CPdxGuiFixedGridBox", "", x=40, y=120, w=920, h=360)
        set_children(rules_grid, card_ptrs)

        apply_btn = mk_w("CPdxGuiPushButton", "", x=760, y=640, w=160, h=36)
        apply_t = mk_w("CPdxGuiTextbox", "", x=10, y=6, w=140, h=24, text="Applica")
        set_children(apply_btn, [apply_t])
        close_btn = mk_w("CPdxGuiPushButton", "button_close", x=940, y=640, w=120, h=36)

        gr_win = mk_w("CPdxGuiWindow", "game_rules", x=0, y=0, w=1280, h=720)
        set_children(gr_win, [backdrop, hdr, iron_box, ach_box, preset_dd, preset_save_btn, cat_hdr_lbl, cat_dd, rules_grid, apply_btn, close_btn])
        conf_layer = mk_w("CPdxGuiWidget", "confirmation", w=1280, h=720)
        set_children(conf_layer, [gr_win])
        set_children(root, [conf_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot(include_labels=False)
            self.assertEqual(snap.screens[0].screen_key, "game_rules")
            scr = snap.screens[0]
            self.assertTrue(scr.is_modal)

            rules_z = next(z for z in scr.zones if z.key == "rules")
            self.assertEqual(
                [r.label for r in rules_z.items],
                [
                    "Difficoltà: Normale",
                    "Dominio AI: Molto Facile, blocca obiettivi",
                    "Epidemie: Storiche",
                    "Matrimoni Matti: Disattivati",
                ],
            )
            self.assertEqual(rules_z.items[0].secondary_text, "Impostazione standard equilibrata.")
            self.assertIsNotNone(rules_z.items[0].prev_point)
            self.assertIsNotNone(rules_z.items[0].next_point)
            self.assertLess(rules_z.items[0].prev_point.x, rules_z.items[0].next_point.x)

            iron_z = next(z for z in scr.zones if z.key == "ironman_achievements")
            self.assertTrue(any("Obiettivi disponibili" in x.label for x in iron_z.items))
            self.assertTrue(any("Modalità Ironman: Abilita" == x.label for x in iron_z.items))
            self.assertTrue(any("Modalità Ironman disattivata" in x.label for x in iron_z.items))
            filt_z = next(z for z in scr.zones if z.key == "presets_and_filters")
            self.assertIn("Preset regole: Nessun preset", [x.label for x in filt_z.items])
            self.assertIn("Categoria regole: Tutte", [x.label for x in filt_z.items])

            # Verify controller navigation + stepper right_item + C-06 achievement alert
            class _StepperExecutor(FakeExecutor):
                def __init__(self) -> None:
                    super().__init__()
                    self.click_points: list[tuple[ScreenPoint, bool]] = []

                def click_point(self, pt: ScreenPoint, right_click: bool = False) -> bool:
                    self.click_points.append((pt, right_click))
                    return True

            exe = _StepperExecutor()
            sink = FakeSpeechSink()
            now_ms = [1000]
            ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
            ctrl.poll_once()
            ctrl.dispatch_action("next_item")
            sink.speeches.clear()
            self.assertTrue(ctrl.dispatch_action("right_item"))
            self.assertEqual(len(exe.click_points), 1)
            self.assertAlmostEqual(exe.click_points[0][0].x, rules_z.items[1].next_point.x, places=1)

            # Mutate rule 1 value & toggle real achievement icons + localized text -> C-06 reads updated value + warns!
            _write_msvc_std_str(be, rule1_val_ptr, 0x450, "Predefinito")
            be._mem[ach_ico_en][0xD0] = 0x08
            be._mem[ach_ico_dis][0xD0] = 0x00
            _write_msvc_std_str(be, ach_lbl_val, 0x450, "Non disponibili")
            now_ms[0] = 1200
            ctrl.poll_once()
            self.assertTrue(any("Dominio AI: Predefinito" in m for m, _ in sink.speeches))
            self.assertTrue(any("Attenzione: obiettivi disattivati." in m for m, _ in sink.speeches))
            # Verify child icon_cross 20x20 inside achievements_disabled_icon 40x40 does NOT emit a false "Obiettivi disponibili"
            ro_iron = next(z for z in ctrl.last_snapshot.screens[0].zones if z.key == "ironman_achievements")
            self.assertFalse(any("Obiettivi disponibili" in x.label for x in ro_iron.items))

            # Pause menu read-only mode (hide all arrows, keep rules visible)
            for c_ptr in card_ptrs:
                c_ch_ptr = struct.unpack_from("<Q", be._mem[c_ptr], 0xF0)[0]
                for b_off in (8, 24):
                    b_ptr = struct.unpack_from("<Q", be._mem[c_ch_ptr], b_off)[0]
                    be._mem[b_ptr][0xD0] = 0x08
            snap_ro = prov.read_snapshot(include_labels=False)
            ro_rules = next(z for z in snap_ro.screens[0].zones if z.key == "rules").items
            self.assertEqual(len(ro_rules), 4)
            self.assertFalse(any(r.interactive for r in ro_rules))
            ctrl2 = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
            ctrl2.poll_once()
            sink.speeches.clear()
            self.assertTrue(ctrl2.dispatch_action("right_item"))
            self.assertTrue(any("sola lettura" in m.lower() for m, _ in sink.speeches))
            sink.speeches.clear()
            self.assertTrue(ctrl2.dispatch_action("activate"))
            self.assertTrue(any("Impostazione standard equilibrata." in m for m, _ in sink.speeches))
        finally:
            prov.close()

        # Verify multi-hop auto-scroll up to 8 hops covers bottom rules (~5500px logical)
        sa_far = ScrollAreaState(
            clip_left=40.0,
            clip_top=120.0,
            clip_right=960.0,
            clip_bottom=600.0,
            anchor_point=ScreenPoint(500.0, 360.0),
            v_value=0.0,
            v_min=0.0,
            v_max=7340.0,
            v_wheelstep=60.0,
            has_v_scroll=True,
        )
        # Single-rule category (e.g. multiplayer filter) without [0] at UI scale 1.5x (dx>240) stays 1 unified card
        single_rule_nodes = (
            RawNode(910, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Regola Multiplayer", interactive=False, path="/confirmation/game_rules/CPdxGuiFixedGridBox/CPdxGuiTextbox", sort_y=120.0, sort_x=40.0),
            RawNode(911, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path="/confirmation/game_rules/CPdxGuiFixedGridBox/CPdxGuiPushButton", client_point=ScreenPoint(50.0, 170.0), sort_y=170.0, sort_x=40.0, width=25.0, height=25.0),
            RawNode(912, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Attiva", interactive=False, path="/confirmation/game_rules/CPdxGuiFixedGridBox/CPdxGuiTextbox", sort_y=170.0, sort_x=100.0),
            RawNode(913, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path="/confirmation/game_rules/CPdxGuiFixedGridBox/CPdxGuiPushButton", client_point=ScreenPoint(320.0, 170.0), sort_y=170.0, sort_x=310.0, width=25.0, height=25.0),
            RawNode(914, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Descrizione lunga in basso", interactive=False, path="/confirmation/game_rules/CPdxGuiFixedGridBox/CPdxGuiTextbox", sort_y=270.0, sort_x=40.0),
        )
        single_rule_scrs, _, _ = classify_containers(
            [RawContainer(container_id=9, layer_name="confirmation", root_name="game_rules", nodes=single_rule_nodes)],
            include_labels=False,
        )
        single_rules_z = next(z for z in single_rule_scrs[0].zones if z.key == "rules")
        self.assertEqual([r.label for r in single_rules_z.items], ["Regola Multiplayer: Attiva"])
        self.assertEqual(single_rules_z.items[0].secondary_text, "Descrizione lunga in basso")

        far_rule = RawNode(
            widget_id=999,
            name="game_rule_option",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Regola Lontana: Attiva",
            client_point=ScreenPoint(240.0, 5500.0),
            prev_point=ScreenPoint(60.0, 5500.0),
            next_point=ScreenPoint(240.0, 5500.0),
            width=25.0,
            height=25.0,
            path="/confirmation/game_rules/CPdxGuiFixedGridBox/CPdxGuiWidget[85]/CPdxGuiPushButton",
            scrollable=True,
            scroll_area=sa_far,
        )
        far_scrs, _, _ = classify_containers(
            [RawContainer(container_id=2, layer_name="confirmation", root_name="game_rules", nodes=(far_rule,))],
            include_labels=False,
        )
        req = AccessibilityController._compute_autoscroll_request(
            far_scrs[0].all_items[0],
            UISnapshot(status=ProviderStatus.READY, viewport_w=1920, viewport_h=1080, screens=far_scrs),
        )
        self.assertEqual(req, (-20, False))

    def test_game_rules_preset_confirmation_popup_message_settings_mainmenu_and_context_help(self) -> None:
        # 1. Nested game_rules_preset must isolate cleanly above game_rules
        preset_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Regole di Gioco", interactive=False, path="/game_rules/header_text"),
            RawNode(2, "preset_name_edit", "CPdxGuiEditbox", WidgetKind.EDIT, "Nome preset regole", edit_text="MioPreset", path="/game_rules/game_rules_window/game_rules_preset/preset_name_edit", client_point=ScreenPoint(500, 300), width=300, height=32),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "MioPreset, Normale", path="/game_rules/game_rules_window/game_rules_preset/CPdxGuiScrollArea/CPdxGuiFixedGridBox/CPdxGuiWidget[0]/CPdxGuiPushButton", client_point=ScreenPoint(500, 360), width=300, height=34),
            RawNode(4, "achievements_disabled_icon", "CPdxGuiIcon", WidgetKind.LABEL, "Obiettivi disattivati", interactive=False, path="/game_rules/game_rules_window/game_rules_preset/CPdxGuiScrollArea/CPdxGuiFixedGridBox/CPdxGuiWidget[0]/CPdxGuiIcon", sort_y=360.0),
            RawNode(5, "save_preset", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salva", path="/game_rules/game_rules_window/game_rules_preset/save_preset", client_point=ScreenPoint(520, 500), width=120, height=36),
            RawNode(6, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", path="/game_rules/game_rules_window/button_close", client_point=ScreenPoint(900, 50), width=32, height=32),
        )
        confirm_nodes = (
            RawNode(20, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Sovrascrivere il Preset?", interactive=False),
            RawNode(21, "description", "CPdxGuiTextbox", WidgetKind.LABEL, "Vuoi davvero sovrascrivere MioPreset?", interactive=False),
            RawNode(22, "decline_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Annulla", client_point=ScreenPoint(420, 480), width=120, height=36),
            RawNode(23, "accept_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Sovrascrivi", client_point=ScreenPoint(580, 480), width=120, height=36),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(container_id=1, layer_name="confirmation", root_name="game_rules", nodes=preset_nodes),
                RawContainer(container_id=2, layer_name="confirmation", root_name="basic_confirmation_popup", nodes=confirm_nodes),
            ],
            include_labels=False,
        )
        self.assertEqual(scrs[0].screen_key, "basic_confirmation_popup")
        self.assertTrue(scrs[0].is_modal)
        self.assertEqual(scrs[0].zones[0].items[0].kind, WidgetKind.LABEL)
        self.assertIn("MioPreset", scrs[0].zones[0].items[0].label)

        preset_only, _, _ = classify_containers(
            [RawContainer(container_id=1, layer_name="confirmation", root_name="game_rules", nodes=preset_nodes)],
            include_labels=False,
        )
        self.assertEqual(preset_only[0].screen_key, "game_rules_preset")
        self.assertTrue(preset_only[0].is_modal)
        self.assertEqual(next(z for z in preset_only[0].zones if z.key == "presets_list").items[0].label, "MioPreset, Normale, Obiettivi disattivati")

        # 1b. Single saved preset without [0] grid index still lands in presets_list preserving label + achievement icon
        single_preset_nodes = (
            RawNode(1, "preset_name_edit", "CPdxGuiEditbox", WidgetKind.EDIT, "Nome preset regole", edit_text="Unico", path="/game_rules/game_rules_window/game_rules_preset/preset_name_edit", client_point=ScreenPoint(500, 300), width=300, height=32),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Unico, Normale", path="/game_rules/game_rules_window/game_rules_preset/CPdxGuiScrollArea/CPdxGuiFixedGridBox/CPdxGuiPushButton", client_point=ScreenPoint(500, 360), width=300, height=34, sort_y=360.0),
            RawNode(3, "achievements_disabled_icon", "CPdxGuiIcon", WidgetKind.LABEL, "Obiettivi disattivati", interactive=False, path="/game_rules/game_rules_window/game_rules_preset/CPdxGuiScrollArea/CPdxGuiFixedGridBox/CPdxGuiIcon", sort_y=360.0),
        )
        single_preset_scr, _, _ = classify_containers(
            [RawContainer(container_id=1, layer_name="confirmation", root_name="game_rules", nodes=single_preset_nodes)],
            include_labels=False,
        )
        self.assertEqual(next(z for z in single_preset_scr[0].zones if z.key == "presets_list").items[0].label, "Unico, Normale, Obiettivi disattivati")

        # 2. Main menu exposes game_rules_button
        mm_nodes = (
            RawNode(1, "new_game_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Nuova Partita", client_point=ScreenPoint(200, 300), width=220, height=44),
            RawNode(2, "game_rules_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Regole di Gioco", client_point=ScreenPoint(200, 500), width=220, height=36),
        )
        mm_scrs, _, _ = classify_containers([RawContainer(10, "frontend", "mainmenu_panel_bottom", mm_nodes)], include_labels=False)
        self.assertIn("Regole di Gioco", [w.label for w in mm_scrs[0].all_items])

        # 3. window_message_settings pairs row title to dropdown Appearance & Auto-pause, plus search & anonymous header tools
        msg_nodes = (
            RawNode(28, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Opzione 1", path="/window_message_settings/header/CPdxGuiPushButton", sort_y=40.0, sort_x=580.0, client_point=ScreenPoint(595, 55), width=30, height=30, shortcut_hint="New Custom Message"),
            RawNode(27, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Opzione 2", path="/window_message_settings/header/CPdxGuiPushButton", sort_y=40.0, sort_x=60.0, client_point=ScreenPoint(75, 55), width=30, height=30, shortcut_hint="Alt più F", static_tooltip="Toggle compact list"),
            RawNode(29, "", "CPdxGuiEditbox", WidgetKind.EDIT, "Casella di testo", path="/window_message_settings/CPdxGuiEditbox", sort_y=150.0, sort_x=150.0, client_point=ScreenPoint(220, 165), width=200, height=30),
            RawNode(30, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Dichiarazione di Guerra", interactive=False, path="/window_message_settings/filters_in_group/CPdxGuiVBoxLayout[0]/CPdxGuiTextbox", sort_y=220.0, sort_x=100.0),
            RawNode(31, "", "CPdxGuiDropdown", WidgetKind.DROPDOWN, "Popup", path="/window_message_settings/filters_in_group/CPdxGuiVBoxLayout[0]/CPdxGuiDropdown", sort_y=220.0, sort_x=380.0, client_point=ScreenPoint(420, 220), width=150, height=32),
            RawNode(32, "toggle_auto_pause", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Pausa automatica", path="/window_message_settings/filters_in_group/CPdxGuiVBoxLayout[0]/toggle_auto_pause", sort_y=220.0, sort_x=560.0, client_point=ScreenPoint(570, 220), width=28, height=28),
            RawNode(33, "apply_settings_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Applica modifiche", path="/window_message_settings/footer/apply_settings_button", sort_y=700.0, sort_x=450.0, client_point=ScreenPoint(450, 700), width=150, height=36),
        )
        msg_scrs, _, _ = classify_containers([RawContainer(20, "middle", "window_message_settings", msg_nodes)], include_labels=False)
        msg_search_lbls = [w.label for w in next(z for z in msg_scrs[0].zones if z.key == "search_and_filters").items]
        self.assertEqual(msg_search_lbls, ["Vista compatta registro", "Cerca messaggio", "Nuovo messaggio personalizzato"])
        msg_opt_lbls = [w.label for w in next(z for z in msg_scrs[0].zones if z.key == "options").items]
        self.assertEqual(msg_opt_lbls, ["Dichiarazione di Guerra, Aspetto: Popup", "Dichiarazione di Guerra, Pausa automatica"])

        # 4. Context help entries exist for all new families
        for key in ("jomini_settings_window", "game_rules", "game_rules_preset", "window_message_settings", "basic_confirmation_popup"):
            t_ctx, entries = build_context_help_entries(
                replace(scrs[0], screen_key=key, title=key)
            )
            self.assertIn(key, t_ctx)
            self.assertGreaterEqual(len(entries), 6)


if __name__ == "__main__":
    unittest.main()
