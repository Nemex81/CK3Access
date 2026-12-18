# -*- coding: UTF-8 -*-
"""Tests for Phase 0 closure fixes and Phase 1 universal UI controls & system windows."""

from __future__ import annotations

from dataclasses import replace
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
from appModules.ck3_core.speech_pipeline import SpeechPipeline, format_widget_announcement  # noqa: E402
from appModules.ck3_core.text_cleaner import clean_jomini_text  # noqa: E402
from appModules.ck3_core.window_catalog import SCREEN_TITLES  # noqa: E402
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402

from test_pdxgui_reader_mock import FakeMemoryBackend, _write_msvc_std_str  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class _SliderExecutor(FakeExecutor):
    def __init__(self) -> None:
        super().__init__()
        self.slider_adjustments: list[tuple[int, float]] = []

    def adjust_slider(self, widget, delta_ratio: float) -> bool:
        self.slider_adjustments.append((widget.widget_id, delta_ratio))
        return True


def _build_phase1_ram_rig():
    schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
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

    def mk_widget(cls_name: str, wname: str, *, x=0.0, y=0.0, w=100.0, h=40.0, flags=0x00, text="", extra_size=0x480):
        ptr = be.alloc(extra_size)
        be.write_u64(ptr, 0, vtables[cls_name])
        be._mem[ptr][0xD0] = flags
        struct.pack_into("<ffff", be._mem[ptr], 0x120, float(x), float(y), float(w), float(h))
        _write_msvc_std_str(be, ptr, 0x1B8, wname)
        if text:
            _write_msvc_std_str(be, ptr, 0x450, text)
        return ptr

    def set_children(parent: int, children: list[int]) -> None:
        if not children:
            return
        arr = be.alloc(len(children) * 8)
        for i, ch in enumerate(children):
            be.write_u64(arr, i * 8, ch)
        be.write_u64(parent, 0xF0, arr)
        be.write_u32(parent, 0xF8, len(children))
        be.write_u32(parent, 0xFC, len(children))

    layer_sentinel = mk_widget("CPdxGuiWidget", "_layer_")
    root = mk_widget("CPdxGuiWidget", "_root_", w=1920, h=1080)
    struct.pack_into("<f", be._mem[root], 0x110, 1.0)
    tt_root = mk_widget("CPdxGuiWidget", "_tooltip_root_")
    be.write_u64(gui_mgr, 0xC8, layer_sentinel)
    be.write_u64(gui_mgr, 0xD0, root)
    be.write_u64(gui_mgr, 0xD8, tt_root)

    win_layer = mk_widget("CPdxGuiWidget", "windows_layer", w=1920, h=1080)
    settings_win = mk_widget("CPdxGuiWindow", "jomini_settings_window", w=1200, h=800)

    # 1. Slider (setting_value_scrollbar) — MUST NOT be ignored even though name contains 'scrollbar'
    slider = mk_widget("CPdxGuiScrollBar", "setting_value_scrollbar", x=100, y=100, w=300, h=28, flags=0x00)
    struct.pack_into("<fff", be._mem[slider], 0x418, 75.0, 0.0, 100.0)

    # 2. Vertical scrollbar inside ScrollArea — MUST still be ignored
    scrollarea = mk_widget("CPdxGuiScrollArea", "settings_scroll", x=50, y=150, w=500, h=400, flags=0x00)
    vscroll = mk_widget("CPdxGuiScrollBar", "vertical_scrollbar", x=480, y=0, w=16, h=400, flags=0x00)
    set_children(scrollarea, [vscroll])

    # 3. ProgressBar with flags=0x20 (alwaystransparent)
    pbar = mk_widget("CPdxGuiProgressBar", "legitimacy_progress", x=100, y=220, w=200, h=16, flags=0x20)
    struct.pack_into("<fff", be._mem[pbar], 0x3B8, 45.0, 0.0, 100.0)

    # 4. Open Dropdown with visible ScrollArea child + option buttons
    dd = mk_widget("CPdxGuiDropdown", "setting_enum_dropdown", x=100, y=280, w=240, h=36, flags=0x00)
    dd_lbl = mk_widget("CPdxGuiTextbox", "", x=8, y=4, w=200, h=28, flags=0x00, text="Italiano")
    dd_list = mk_widget("CPdxGuiScrollArea", "active_listbox", x=0, y=38, w=240, h=120, flags=0x00)
    dd_opt1 = mk_widget("CPdxGuiPushButton", "", x=4, y=4, w=230, h=32, flags=0x00)
    dd_opt1_t = mk_widget("CPdxGuiTextbox", "", x=4, y=4, w=200, h=24, flags=0x00, text="Italiano")
    dd_opt2 = mk_widget("CPdxGuiPushButton", "", x=4, y=40, w=230, h=32, flags=0x00)
    dd_opt2_t = mk_widget("CPdxGuiTextbox", "", x=4, y=4, w=200, h=24, flags=0x00, text="Inglese")
    set_children(dd_opt1, [dd_opt1_t])
    set_children(dd_opt2, [dd_opt2_t])
    set_children(dd_list, [dd_opt1, dd_opt2])
    set_children(dd, [dd_lbl, dd_list])

    set_children(settings_win, [slider, scrollarea, pbar, dd])
    set_children(win_layer, [settings_win])
    set_children(root, [win_layer])
    return PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)


class TestPhase0AndPhase1Controls(unittest.TestCase):
    def test_clean_style_residuals_and_real_snapshot_dlc_isolation(self) -> None:
        cleaned = clean_jomini_text(":TitleFont :15 Leggende di Crusader Kings III")
        self.assertEqual(cleaned, "Leggende di Crusader Kings III")
        self.assertEqual(clean_jomini_text("Oro: 100, Ora 15:30"), "Oro: 100, Ora 15:30")

        # Verify missing 13 CK3 1.21 windows are now registered
        for key in ("window_message_popup", "jomini_message", "court_task_interaction_window", "window_gdp_guelph_ghibelline"):
            self.assertIn(key, SCREEN_TITLES)

        # Replay real snapshot 2026-11-25 15:29 where dlc_list_overlay overlapped frontend_bookmarks
        snap_path = (
            (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
            / "docs"
            / "report"
            / "allegati"
            / "live_snapshots"
            / "ck3_snapshot_20261125_152942.json"
        )
        if snap_path.exists():
            data = json.loads(snap_path.read_text(encoding="utf-8"))
            raw_nodes = []
            for z in data["screens"][0]["zones"]:
                for idx, it in enumerate(z["items"]):
                    pt = ScreenPoint(it["point"][0], it["point"][1]) if it.get("point") else None
                    raw_nodes.append(
                        RawNode(
                            widget_id=0x5000 + idx,
                            name=it["name"],
                            class_name=it["class_name"],
                            kind=WidgetKind(it["kind"]),
                            label=it["label"],
                            enabled=it["enabled"],
                            selected=it["selected"],
                            interactive=(it["kind"] != "label"),
                            client_point=pt,
                            width=it["size"][0],
                            height=it["size"][1],
                            path=it["path"],
                        )
                    )
            scrs, _, _ = classify_containers(
                [RawContainer(container_id=0xF001, layer_name="frontend", root_name="frontend_bookmarks", nodes=tuple(raw_nodes))],
                include_labels=False,
            )
            self.assertEqual(scrs[0].screen_key, "dlc_list_overlay")
            self.assertTrue(scrs[0].is_modal)
            self.assertFalse(any("3840" in it.label or it.width >= 1500.0 for it in scrs[0].all_items))

    def test_ram_reads_slider_progressbar_and_open_dropdown(self) -> None:
        prov = _build_phase1_ram_rig()
        try:
            snap = prov.read_snapshot(include_labels=True)
        finally:
            prov.close()

        self.assertEqual(snap.status, ProviderStatus.READY)
        # Open dropdown promoted to top modal priority 0!
        self.assertEqual(snap.screens[0].screen_key, "dropdown_popup_jomini_settings_window")
        self.assertEqual([w.label for w in snap.screens[0].all_items], ["Italiano", "Inglese"])

        sys_scr = snap.find_screen("jomini_settings_window")
        self.assertIsNotNone(sys_scr)
        sliders = [w for w in sys_scr.all_items if w.kind == WidgetKind.SLIDER]
        self.assertEqual(len(sliders), 1)  # setting_value_scrollbar included, vertical_scrollbar ignored
        self.assertEqual(sliders[0].progress_val, 75.0)
        self.assertIn("75 percento", format_widget_announcement(sliders[0]))

        pbars = [w for w in sys_scr.all_items if w.class_name == "CPdxGuiProgressBar"]
        self.assertEqual(len(pbars), 1)
        self.assertIn("45%", pbars[0].label)

    def test_controller_slider_adjustment_and_camera_only_no_timeout(self) -> None:
        slider_w = RawNode(
            widget_id=101,
            name="setting_value_scrollbar",
            class_name="CPdxGuiScrollBar",
            kind=WidgetKind.SLIDER,
            label="Volume Master",
            enabled=True,
            interactive=True,
            client_point=ScreenPoint(300.0, 200.0),
            width=200.0,
            height=24.0,
            progress_val=50.0,
            progress_min=0.0,
            progress_max=100.0,
        )
        cam_btn = RawNode(
            widget_id=102,
            name="button_go_to",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Centra visuale sulla mappa",
            enabled=True,
            interactive=True,
            client_point=ScreenPoint(500.0, 200.0),
            width=40.0,
            height=40.0,
        )
        scrs, _, _ = classify_containers(
            [RawContainer(container_id=1, layer_name="windows_layer", root_name="jomini_settings_window", nodes=(slider_w, cam_btn))],
            include_labels=False,
        )
        snap = UISnapshot(status=ProviderStatus.READY, viewport_w=1920, viewport_h=1080, screens=scrs)
        sink = FakeSpeechSink()
        exe = _SliderExecutor()
        ctrl = AccessibilityController(FakeProvider(snap), exe, SpeechPipeline(sink))
        ctrl.poll_once()

        # Find slider zone/item & adjust right/left
        self.assertTrue(ctrl.dispatch_action("right_item"))
        self.assertEqual(exe.slider_adjustments, [(101, 0.1)])
        self.assertTrue(ctrl.dispatch_action("page_down"))
        self.assertEqual(exe.slider_adjustments[-1], (101, 0.25))

        # Camera button does NOT arm C-06 timeout
        ctrl.dispatch_action("next_zone")
        ctrl.dispatch_action("next_item")
        # Move directly via next_zone/item until button_go_to is focused
        for _ in range(4):
            _, cur, _, _ = ctrl._current_zone_and_item(ctrl._select_active_screen(snap))
            if cur and cur.widget_id == 102:
                break
            if not ctrl.dispatch_action("next_item"):
                ctrl.dispatch_action("next_zone")
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertIsNone(ctrl._pending)
        self.assertIn("Visuale centrata sulla mappa", sink.speeches[-1][0])

        # Smoke test adjust_slider clamping on Win32ActionExecutor with off-viewport check
        wexec = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=True)
        self.assertFalse(wexec.adjust_slider(replace(scrs[0].all_items[0], client_point=None), 0.1))

    def test_ingame_pausemenu_keeps_all_six_main_actions_in_zone1_and_tools_in_zone2(self) -> None:
        pause_nodes = (
            RawNode(1, "resume_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Riprendi", interactive=True, sort_y=682.0),
            RawNode(2, "save_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salva Partita", interactive=True, sort_y=858.0),
            RawNode(3, "load_ingame_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Carica Partita", interactive=True, sort_y=982.0),
            RawNode(4, "open_lobby_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Apri per giocare in Multiplayer", interactive=True, sort_y=1106.0),
            RawNode(5, "switch_character_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cambia Personaggio", interactive=True, sort_y=1230.0),
            RawNode(6, "exit_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Esci dalla Partita", interactive=True, sort_y=1354.0),
            RawNode(7, "account", "CPdxGuiPushButton", WidgetKind.BUTTON, "Account", interactive=True, sort_y=1566.0, sort_x=100.0),
            RawNode(8, "settings", "CPdxGuiPushButton", WidgetKind.BUTTON, "Impostazioni", interactive=True, sort_y=1566.0, sort_x=200.0),
            RawNode(9, "achievements", "CPdxGuiPushButton", WidgetKind.BUTTON, "Obiettivi", interactive=True, sort_y=1566.0, sort_x=300.0),
            RawNode(10, "game_rules", "CPdxGuiPushButton", WidgetKind.BUTTON, "Regole di Gioco", interactive=True, sort_y=1566.0, sort_x=400.0),
            RawNode(11, "copy_build_version", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Florin (1.21.0.3), Checksum: 876e", interactive=True, sort_y=1710.0),
        )
        resign_nodes = (
            RawNode(20, "save_checkbox", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Salva prima di uscire", interactive=True, sort_y=300.0),
            RawNode(21, "confirm", "CPdxGuiPushButton", WidgetKind.BUTTON, "Torna al Menù Principale", interactive=True, sort_y=400.0),
            RawNode(22, "cancel", "CPdxGuiPushButton", WidgetKind.BUTTON, "Annulla", interactive=True, sort_y=500.0),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(10, "confirmation", "ingame_pausemenu", pause_nodes),
                RawContainer(11, "confirmation", "ingame_resign_confirmation", resign_nodes),
            ],
            include_labels=False,
        )
        pause_scr = [s for s in scrs if s.screen_key == "ingame_pausemenu"][0]
        resign_scr = [s for s in scrs if s.screen_key == "ingame_resign_confirmation"][0]
        self.assertEqual(len(pause_scr.zones), 2)
        self.assertEqual(
            [w.label for w in pause_scr.zones[0].items],
            [
                "Riprendi",
                "Salva Partita",
                "Carica Partita",
                "Apri per giocare in Multiplayer",
                "Cambia Personaggio",
                "Esci dalla Partita",
            ],
        )
        self.assertEqual(
            [w.label for w in pause_scr.zones[1].items],
            ["Account", "Impostazioni", "Obiettivi", "Regole di Gioco", "Florin (1.21.0.3), Checksum: 876e"],
        )
        self.assertEqual(len(resign_scr.zones), 1)
        self.assertEqual([w.label for w in resign_scr.zones[0].items], ["Salva prima di uscire", "Torna al Menù Principale", "Annulla"])


if __name__ == "__main__":
    unittest.main()
