# -*- coding: UTF-8 -*-
"""Tests for Phase 4 tactical war panels, Find Title right-click pan, Outliner focus, and Zero-Mod Map Radar."""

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
from appModules.ck3_core.models import ProviderStatus, RawContainer, RawNode, ScreenPoint, UISnapshot, WidgetKind  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend, _write_msvc_std_str  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class TestPhase4MilitaryAndMapRadar(unittest.TestCase):
    def test_ram_extracts_distinct_middle_layer_map_pins_and_radar_executes_right_click_march(self) -> None:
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

        def mk(cls_name: str, name: str, x=0.0, y=0.0, w=80.0, h=40.0, flags=0x00, text=""):
            p = be.alloc(0x480)
            be.write_u64(p, 0, vtables[cls_name])
            be._mem[p][0xD0] = flags
            struct.pack_into("<ffff", be._mem[p], 0x120, float(x), float(y), float(w), float(h))
            _write_msvc_std_str(be, p, 0x1B8, name)
            if text:
                _write_msvc_std_str(be, p, 0x450, text)
            return p

        def link(p, chs):
            arr = be.alloc(len(chs) * 8)
            for i, c in enumerate(chs):
                be.write_u64(arr, i * 8, c)
            be.write_u64(p, 0xF0, arr)
            be.write_u32(p, 0xF8, len(chs))
            be.write_u32(p, 0xFC, len(chs))

        be.write_u64(gui_mgr, 0xC8, mk("CPdxGuiWidget", "_layer_"))
        root = mk("CPdxGuiWidget", "_root_", w=1920, h=1080)
        struct.pack_into("<f", be._mem[root], 0x110, 1.0)
        be.write_u64(gui_mgr, 0xD0, root)
        be.write_u64(gui_mgr, 0xD8, mk("CPdxGuiWidget", "_tooltip_root_"))

        l_layer = mk("CPdxGuiWidget", "_layer_", w=1920, h=1080)
        lhbox = mk("CPdxGuiHBoxLayout", "layer_hbox", w=1920, h=1080, flags=0x20)
        lwin = mk("CPdxGuiWindow", "layer_window", w=1920, h=1080, flags=0x20)
        mid = mk("CPdxGuiWidget", "middle_layer", w=1920, h=1080, flags=0x20)

        p1 = mk("CPdxGuiWidget", "province_map_icon", x=900, y=500, w=80, h=30, flags=0x20)
        p1t = mk("CPdxGuiTextbox", "", x=0, y=0, w=80, h=30, text="Lanciano")
        link(p1, [p1t])

        p2 = mk("CPdxGuiWidget", "province_map_icon", x=1200, y=400, w=80, h=30, flags=0x20)
        p2t = mk("CPdxGuiTextbox", "", x=0, y=0, w=80, h=30, text="Lucera")
        link(p2, [p2t])

        army_pin = mk("CPdxGuiWidget", "unit_widget", x=400, y=400, w=60, h=40, flags=0x00)
        army_txt = mk("CPdxGuiTextbox", "", x=0, y=0, w=60, h=24, text="1200")
        link(army_pin, [army_txt])

        link(mid, [p1, p2, army_pin])
        link(lwin, [mid])
        link(lhbox, [lwin])
        link(l_layer, [lhbox])
        link(root, [l_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot()
        finally:
            prov.close()

        self.assertEqual(len(snap.map_pins), 3)
        self.assertTrue(snap.map_pins[0].label.startswith("Armata: 1200"))
        self.assertIn("Provincia: Lanciano", [p.label for p in snap.map_pins])
        self.assertIn("Provincia: Lucera", [p.label for p in snap.map_pins])

        # Test Radar controller flow + right-click march command without C-06 timeout
        sink = FakeSpeechSink()
        exe = FakeExecutor()
        ctrl = AccessibilityController(FakeProvider(snap), exe, SpeechPipeline(sink))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("toggle_map_radar"))
        self.assertTrue(ctrl._map_radar_mode)
        ctrl.dispatch_action("next_zone")  # Jump to provinces
        self.assertTrue(ctrl.dispatch_action("context_click"))
        self.assertFalse(ctrl._map_radar_mode)
        self.assertIsNone(ctrl._pending)
        self.assertEqual(len(exe.clicks), 1)
        self.assertTrue(exe.clicks[0][1])

    def test_find_title_right_click_and_war_army_siege_classifiers(self) -> None:
        ft_nodes = (
            RawNode(1, "input", "CPdxGuiEditbox", WidgetKind.EDIT, "input", interactive=True, client_point=ScreenPoint(300, 180), width=300, height=32),
            RawNode(2, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Contea di Napoli", interactive=True, client_point=ScreenPoint(300, 260), width=350, height=50),
        )
        war_nodes = (
            RawNode(10, "warscore", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso: 62%", interactive=False, progress_val=62.0, progress_min=0.0, progress_max=100.0),
            RawNode(11, "white_peace_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, client_point=ScreenPoint(400, 700), width=180, height=40),
        )
        army_nodes = (
            RawNode(20, "merge_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, client_point=ScreenPoint(100, 600), width=40, height=40),
            RawNode(21, "split_in_half_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, client_point=ScreenPoint(150, 600), width=40, height=40),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(10, "middle", "find_title_view", ft_nodes),
                RawContainer(11, "middle", "war_overview_window", war_nodes),
                RawContainer(12, "middle", "army_window", army_nodes),
            ],
            include_labels=False,
        )
        ft = [s for s in scrs if s.screen_key == "find_title_view"][0]
        war = [s for s in scrs if s.screen_key == "war_overview_window"][0]
        army = [s for s in scrs if s.screen_key == "army_window"][0]
        self.assertIn("Shift più Invio centra mappa", ft.zones[1].items[0].label)
        self.assertIn("Progresso: 62%", war.summary_text)
        self.assertIn("Unisci Armate", [w.label for w in army.all_items])
        self.assertIn("Dividi Armata a Metà", [w.label for w in army.all_items])


if __name__ == "__main__":
    unittest.main()
