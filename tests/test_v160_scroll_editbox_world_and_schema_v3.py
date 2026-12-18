# -*- coding: UTF-8 -*-
"""Comprehensive regression and unit tests for CK3 Next Gen v1.6.0 (Workstreams A-D)."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import types
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = PROJECT_ROOT / "tools"
for p in (str(ADDON_ROOT), str(TESTS_DIR), str(TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.gameplay_classifier import node_to_widget  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    ScrollAreaState,
    UISnapshot,
    WidgetKind,
    WidgetNode,
    is_widget_clickable_in_clip,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.tactical_map import (  # noqa: E402
    WorldCameraSnapshot,
    format_camera_province_announcement,
)
from appModules.ck3_platform.action_executor import MOUSEEVENTF_WHEEL, Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from appModules.ck3_platform.pdxgui_structures import extract_tooltip_metadata, read_shortcut_table  # noqa: E402
from appModules.ck3_platform.world_state_reader import WorldStateReader  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402


class _V160Executor(FakeExecutor):
    def __init__(self) -> None:
        super().__init__()
        self.async_scrolls: list[tuple[int, int, bool]] = []
        self.point_clicks: list[tuple[float, float, bool]] = []
        self.center_clicks: list[bool] = []
        self.auto_fire_scroll_done: bool = True

    def scroll_widget_async(self, widget, delta_steps: int, *, horizontal: bool = False, on_done=None) -> bool:
        self.async_scrolls.append((widget.widget_id, delta_steps, horizontal))
        self.scrolls.append((widget.widget_id, delta_steps))
        if self.auto_fire_scroll_done and on_done is not None:
            on_done()
        return True

    def click_point(self, cl_pt: ScreenPoint, right_click: bool = False) -> bool:
        self.point_clicks.append((cl_pt.x, cl_pt.y, right_click))
        return True

    def click_screen_center(self, right_click: bool = False) -> bool:
        self.center_clicks.append(right_click)
        return True


class _FakeWorldReader:
    def __init__(self, state: WorldCameraSnapshot) -> None:
        self.state = state
        self.invalidated = 0
        self.closed = False

    def invalidate_cache(self) -> None:
        self.invalidated += 1

    def close(self) -> None:
        self.closed = True
        self.invalidated += 1

    def read_camera_province(self) -> WorldCameraSnapshot:
        return self.state


class TestV160ScrollEditboxWorldAndSchemaV3(unittest.TestCase):
    def test_schema_v3_layout_and_high_shortcut_cap(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["schema_version"], 4)
        self.assertIn("CPdxGuiScrollArea", schema["vtable_rvas"])
        self.assertNotIn("CPdxGuiBoxLayout", schema["vtable_rvas"])
        self.assertNotIn("CPdxGuiBoxLayout", schema["missing_classes"])
        self.assertEqual(schema["control_offsets"]["editbox_caret_pos"], "0x440")
        self.assertEqual(schema["control_offsets"]["editbox_sel_start"], "0x448")
        self.assertEqual(schema["control_offsets"]["editbox_sel_len"], "0x44c")
        self.assertEqual(schema["control_offsets"]["editbox_onescape_cb_cnt"], "0x56c")
        self.assertEqual(schema["scrollarea_offsets"]["viewportwidget_ptr"], "0x3f0")
        wms = schema["world_map_schema"]
        self.assertTrue(wms["available"])
        self.assertEqual(wms["offsets"]["title_template_tier_off"], "0x6c")

        # Shortcut table limit raised above 512 up to 4096
        mem: dict[int, bytes] = {}
        mgr_ptr = 0x50000
        arr_ptr = 0x60000
        mgr_buf = bytearray(0x80)
        struct.pack_into("<QII", mgr_buf, 0x68, arr_ptr, 650, 620)
        mem[mgr_ptr] = bytes(mgr_buf)
        arr_buf = bytearray(620 * 8)
        for i in range(620):
            ep = 0x70000 + i * 0x20
            cp = 0x90000 + i * 0x10
            struct.pack_into("<Q", arr_buf, i * 8, ep)
            eb = bytearray(0x14)
            struct.pack_into("<QII", eb, 0x00, cp, 1, 1)
            mem[ep] = bytes(eb)
            mem[cp] = struct.pack("<iI", ord("a"), 0)
        mem[arr_ptr] = bytes(arr_buf)

        def _rb(addr: int, size: int) -> bytes | None:
            for base_a, blob in mem.items():
                if base_a <= addr < base_a + len(blob):
                    off = addr - base_a
                    if off + size <= len(blob):
                        return blob[off : off + size]
            return None

        table = read_shortcut_table(_rb, mgr_ptr)
        self.assertIn(619, table)
        self.assertEqual(table[619], "A")

    def test_ram_scrollarea_clipping_and_action_items_translation(self) -> None:
        schema, be, vts, _gm, main_root, mk_w, _mg, _mt, _mdh, link, _ext = _build_v150_ram_rig()
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "military_view", x=100, y=100, w=800, h=600)
        sa = mk_w("CPdxGuiScrollArea", "maa_scroll", x=20, y=50, w=400, h=300)
        vp = mk_w("CPdxGuiWidget", "viewport", x=0, y=0, w=400, h=300)
        sw = mk_w("CPdxGuiWidget", "scrollwidget", x=0, y=-150, w=400, h=900)
        sb_v = mk_w("CPdxGuiScrollBar", "vertical_scrollbar", x=385, y=0, w=15, h=300)
        struct.pack_into("<ffffff", be._mem[sb_v], 0x418, 150.0, 0.0, 600.0, 5.0, 50.0, 20.0)
        sb_h = mk_w("CPdxGuiScrollBar", "horizontal_scrollbar", x=0, y=285, w=385, h=15)
        struct.pack_into("<ffffff", be._mem[sb_h], 0x418, 0.0, 0.0, 200.0, 5.0, 50.0, 25.0)
        struct.pack_into("<QQQQ", be._mem[sa], 0x3E8, sw, vp, sb_v, sb_h)

        in_btn = mk_w("CPdxGuiPushButton", "visible_opt", x=20, y=220, w=300, h=40)
        off_btn = mk_w("CPdxGuiPushButton", "offscreen_opt", x=20, y=620, w=300, h=40)
        link(main_root, [win_layer])
        link(win_layer, [panel])
        link(panel, [sa])
        link(sa, [vp, sb_v, sb_h])
        link(vp, [sw])
        link(sw, [in_btn, off_btn])

        prov = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be)
        snap = prov.read_snapshot(include_labels=False)
        scr = snap.find_screen("military_view")
        assert scr is not None
        vis_w = next(w for w in scr.all_items if w.name == "visible_opt")
        off_w = next(w for w in scr.all_items if w.name == "offscreen_opt")
        assert vis_w.scroll_area is not None
        self.assertAlmostEqual(vis_w.scroll_area.v_value, 150.0)
        self.assertAlmostEqual(vis_w.scroll_area.v_wheelstep, 20.0)
        self.assertTrue(vis_w.scroll_area.has_h_scroll)
        self.assertTrue(is_widget_clickable_in_clip(vis_w, 1920, 1080))
        self.assertFalse(is_widget_clickable_in_clip(off_w, 1920, 1080))

        # Verify action_items attached anchor shifts ScrollAreaState & window_rect cleanly
        sa_action = ScrollAreaState(
            clip_left=-140.0,
            clip_top=100.0,
            clip_right=244.0,
            clip_bottom=500.0,
            anchor_point=ScreenPoint(52.0, 300.0),
            v_value=0.0,
            v_min=0.0,
            v_max=400.0,
            v_wheelstep=20.0,
            has_v_scroll=True,
        )
        raw_act = RawNode(
            widget_id=55,
            name="item_btn",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Suggerimento Guerra",
            client_point=ScreenPoint(-103.0, 220.0),
            scroll_area=sa_action,
        )
        cont = RawContainer(
            container_id=9,
            layer_name="ingame_hud",
            root_name="action_items",
            nodes=(raw_act,),
            window_rect=(-140.0, 100.0, 244.0, 500.0),
        )
        shifted = PdxGuiMemoryProvider._apply_attached_anchor_offsets(
            [cont], {"action_items": (1120.0, 0.0)}, 2.0, 3840.0, 2160.0
        )[0]
        w_shifted = node_to_widget(shifted.nodes[0], "alerts_and_wars")
        assert w_shifted.scroll_area is not None
        self.assertAlmostEqual(w_shifted.scroll_area.clip_left, 2100.0)
        self.assertAlmostEqual(w_shifted.scroll_area.clip_right, 2484.0)
        self.assertAlmostEqual(w_shifted.scroll_area.anchor_point.x, 2292.0)
        self.assertEqual(shifted.window_rect, (2100.0, 100.0, 2484.0, 500.0))
        self.assertTrue(is_widget_clickable_in_clip(w_shifted, 3840, 2160))

    def test_executor_multi_notch_wheel_and_horizontal_shift_wrapper(self) -> None:
        exe = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=False)
        sent: list[tuple[int, int]] = []

        def _fake_send_mouse(_ax: int, _ay: int, _af: int, flags: int, mouse_data: int = 0) -> int:
            if flags & MOUSEEVENTF_WHEEL:
                val = struct.unpack("<i", struct.pack("<I", mouse_data & 0xFFFFFFFF))[0]
                sent.append((flags, val))
            return 1

        exe._send_mouse = _fake_send_mouse  # type: ignore[method-assign]
        sa = ScrollAreaState(
            clip_left=100.0,
            clip_top=100.0,
            clip_right=500.0,
            clip_bottom=400.0,
            anchor_point=ScreenPoint(300.0, 250.0),
            v_wheelstep=10.0,
            has_v_scroll=True,
            h_wheelstep=10.0,
            has_h_scroll=True,
        )
        w = WidgetNode(
            1,
            "off",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Offscreen",
            client_point=ScreenPoint(300.0, 900.0),
            scroll_area=sa,
        )
        done_calls: list[int] = []
        self.assertTrue(exe.scroll_widget_async(w, -4, horizontal=False, on_done=lambda: done_calls.append(1)))
        self.assertEqual(len(sent), 4)
        self.assertTrue(all(v == -120 for _f, v in sent))
        self.assertEqual(done_calls, [1])

    def test_controller_autoscroll_manual_percent_and_edge_scroll_guard(self) -> None:
        sa_edge = ScrollAreaState(
            clip_left=100.0,
            clip_top=100.0,
            clip_right=600.0,
            clip_bottom=400.0,
            anchor_point=ScreenPoint(350.0, 250.0),
            v_value=20.0,
            v_min=0.0,
            v_max=100.0,
            v_wheelstep=10.0,
            has_v_scroll=True,
        )
        w1 = WidgetNode(
            1,
            "b1",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Primo",
            client_point=ScreenPoint(200.0, 150.0),
            scroll_area=sa_edge,
        )
        w2 = WidgetNode(
            2,
            "b2",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Secondo fuori",
            client_point=ScreenPoint(200.0, 480.0),
            scroll_area=sa_edge,
        )
        scr = ScreenDialog(10, "my_realm_window", "Reame", False, (ScreenZone("main", "Azioni", (w1, w2), scrollable=True),))
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, scale=1.0, screens=(scr,))

        prov = FakeProvider(snap)
        exe = _V160Executor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        ctrl.poll_once()
        sink.speeches.clear()

        # Navigating onto off-clip w2 speaks immediately + triggers background scroll
        ctrl.dispatch_action("next_item")
        self.assertTrue(any("Secondo fuori" in t for t, _ in sink.speeches))
        self.assertEqual(len(exe.async_scrolls), 1)
        self.assertEqual(exe.async_scrolls[0][0], 2)
        self.assertFalse(exe.async_scrolls[0][2])

        # Manual Alt+Down announces real percentage from refreshed snapshot
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("scroll_down"))
        self.assertTrue(any("Scorrimento 20 percento" in t for t, _ in sink.speeches))

        # Edge scroll: first hit at bottom scrolls, second hit with unchanged v_value unlocks wrap-around!
        ctrl.dispatch_action("next_item")
        self.assertIsNotNone(ctrl._scroll_edge_armed)
        ctrl.dispatch_action("next_item")
        self.assertIsNone(ctrl._scroll_edge_armed)
        _, cur, _, idx = ctrl._current_zone_and_item(scr)
        self.assertEqual(idx, 0)
        assert cur is not None and cur.widget_id == 1

    def test_editbox_caret_diff_safe_escape_defocus_and_native_null_sync(self) -> None:
        schema, be, _vts, gm, main_root, mk_w, _mg, _mt, _mdh, link, _ext = _build_v150_ram_rig()
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "find_title_view", x=200, y=100, w=600, h=500)
        hdr = mk_w("CPdxGuiTextbox", "header_text", x=20, y=10, w=200, h=24, text="Trova Titolo")
        eb = mk_w("CPdxGuiEditbox", "search_input", x=20, y=60, w=300, h=30, text="Rom")
        struct.pack_into("<IIi", be._mem[eb], 0x440, 3, 3, 0)
        struct.pack_into("<i", be._mem[eb], 0x56C, 0)  # No on_escape_pressed callback
        be._mem[eb][0x4AF] = 1
        struct.pack_into("<Q", be._mem[gm], 0x100, eb)
        link(main_root, [win_layer])
        link(win_layer, [panel])
        link(panel, [hdr, eb])

        prov = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be)
        exe = _V160Executor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        snap1 = ctrl.poll_once()
        assert snap1 is not None
        self.assertFalse(ctrl.editing_mode)  # Must NOT auto-enter _editing_mode

        # Activate editbox and enter editing mode
        scr = snap1.find_screen("find_title_view")
        assert scr is not None
        ctrl._set_cursor("find_title_view", 0, 0)
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertTrue(ctrl.editing_mode)
        ctrl.poll_once()
        self.assertTrue(ctrl._editing_saw_native_focus)

        # Simulate typing 'a' at caret 4 -> diff announcer speaks 'a'
        sink.speeches.clear()
        eb_buf = be._mem[eb]
        struct.pack_into("<16sQQ", eb_buf, 0x450, b"Roma", 4, 15)
        struct.pack_into("<IIi", eb_buf, 0x440, 4, 4, 0)
        ctrl.poll_once()
        self.assertEqual(sink.speeches[-1][0], "a")

        # NVDA+Tab (read_current) inside editing mode announces content & caret position
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("read_current"))
        self.assertIn("Roma", sink.speeches[-1][0])
        self.assertIn("cursore a 4 su 4", sink.speeches[-1][0])

        # Escape when edit_has_escape_cb=False consumes Escape and performs safe click_point defocus
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertFalse(ctrl.editing_mode)
        self.assertTrue(exe.point_clicks)

        # Re-enter editing mode, then CK3 calls SetFocusedWidget(NULL) -> _editing_saw_native_focus exits cleanly
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertTrue(ctrl.editing_mode)
        ctrl.poll_once()
        be._mem[eb][0x4AF] = 0
        struct.pack_into("<Q", be._mem[gm], 0x100, 0)
        ctrl.poll_once()
        self.assertFalse(ctrl.editing_mode)

    def test_pre_cb_blocks_static_tip_verified_reader_prevents_poison_and_outliner_closed_keeps_hud_off(self) -> None:
        # 1. pre_cb blocks can_static
        wb = bytearray(0x210)
        wb[0xD1] = 0x40
        struct.pack_into("<Q", wb, 0x200, 0x90000)
        struct.pack_into("<Q", wb, 0x88, 0xA0000)
        struct.pack_into("<I", wb, 0x94, 1)
        tt_obj = bytearray(0x70)
        struct.pack_into("<16sQQ", tt_obj, 0x10, b"Dynamic Base", 12, 15)
        offsets = {
            "flags_d1": 0xD1,
            "tooltip_enabled_mask": 0x40,
            "tooltip_info_ptr": 0x200,
            "tooltip_desc_ptr": 0x208,
            "data_handler_ptr": 0xE0,
            "data_handler_lazy_tt_count": 0x54,
            "widget_pre_cb_ptr": 0x88,
            "widget_pre_cb_cnt": 0x94,
        }

        def _rb(addr: int, sz: int) -> bytes | None:
            if addr == 0x90000:
                return bytes(tt_obj[:sz])
            return None

        def _rstr(buf: bytes, off: int) -> str:
            ln, cap = struct.unpack_from("<QQ", buf, off + 16)
            return buf[off : off + ln].decode("utf-8") if cap == 15 else ""

        static_tip, own_has = extract_tooltip_metadata(bytes(wb), True, True, _rb, _rstr, offsets)
        self.assertEqual(static_tip, "")
        self.assertTrue(own_has)

        # 2. Occluded hover when initial_hov == 0 does NOT poison _tooltip_label_cache
        class _OccludedProv(FakeProvider):
            def read_hovered_widget_id(self) -> int:
                return 0  # Target 99 never actually hovered (window occlusion)

            def is_widget_or_descendant(self, cand: int, tgt: int, max_depth: int = 8) -> bool:
                return cand == tgt

            def read_tooltip_only(self) -> str:
                return "Tooltip sbagliato di sottofondo"

        w_occ = WidgetNode(
            99,
            "claim",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Rivendicazione",
            client_point=ScreenPoint(500.0, 500.0),
        )
        hud_no_outliner = ScreenDialog(
            2,
            "hud_panel",
            "HUD",
            True,
            (ScreenZone("resources_and_time", "Risorse", (w_occ,)),),
        )
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_no_outliner,))
        prov = _OccludedProv(snap)
        sink = FakeSpeechSink()

        class _FastHoverExe(_V160Executor):
            def hover_for_tooltip(self, widget, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
                on_result_cb(tooltip_reader_fn())
                return True

        ctrl = AccessibilityController(prov, _FastHoverExe(), SpeechPipeline(sink))
        ctrl.poll_once()
        self.assertTrue(ctrl._trigger_smart_hover(w_occ))
        self.assertNotIn((99, "Rivendicazione"), ctrl._tooltip_label_cache)

        # 3. Alt+U when outliner is closed announces message and keeps hud_mode=False
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("toggle_outliner_focus"))
        self.assertFalse(ctrl.hud_mode)
        self.assertIn("Outliner chiuso, premi Q per aprirlo", sink.speeches[-1][0])

        # 4. _dispatch_map_explorer unhandled action returns False
        ctrl._map_explorer_active = True
        ctrl._map_cursor_id = "c_roma"
        ctrl._map_atlas = MapAtlas()
        self.assertFalse(ctrl.dispatch_action("unknown_action_xyz"))

    def test_slider_c06_confirmation_and_bounds(self) -> None:
        w_min = WidgetNode(
            10,
            "vol",
            "CPdxGuiScrollBar",
            WidgetKind.SLIDER,
            "Volume",
            progress_val=0.0,
            progress_min=0.0,
            progress_max=100.0,
            client_point=ScreenPoint(400.0, 300.0),
            width=200.0,
        )
        scr0 = ScreenDialog(1, "jomini_settings_window", "Opzioni", False, (ScreenZone("main", "Audio", (w_min,)),))
        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr0,)))
        sink = FakeSpeechSink()
        now = [1000]
        ctrl = AccessibilityController(prov, _V160Executor(), SpeechPipeline(sink), clock_ms=lambda: now[0])
        ctrl.poll_once()
        sink.speeches.clear()
        ctrl.dispatch_action("left_item")
        self.assertIn("minimo 0 percento", sink.speeches[-1][0])
        self.assertIsNone(ctrl._pending)

        # Increase slider -> confirms updated percentage via C-06
        ctrl.dispatch_action("right_item")
        self.assertIsNotNone(ctrl._pending)
        assert ctrl._pending is not None
        self.assertEqual(ctrl._pending.action_type, "slider")

        w_upd = WidgetNode(
            10,
            "vol",
            "CPdxGuiScrollBar",
            WidgetKind.SLIDER,
            "Volume",
            progress_val=60.0,
            progress_min=0.0,
            progress_max=100.0,
            client_point=ScreenPoint(400.0, 300.0),
            width=200.0,
        )
        scr1 = ScreenDialog(1, "jomini_settings_window", "Opzioni", False, (ScreenZone("main", "Audio", (w_upd,)),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,))
        now[0] = 1100
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Volume, 60 percento", sink.speeches[-1][0])

    def test_world_state_reader_o1_province_sea_guard_occlusion_and_alt_shift_c(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        wms = schema["world_map_schema"]
        g = wms["globals_rva"]
        vt = wms["vtables_rva"]
        off = wms["offsets"]
        base = 0x140000000
        mem: dict[int, bytearray] = {}

        def _alloc(addr: int, size: int) -> bytearray:
            buf = bytearray(size)
            mem[addr] = buf
            return buf

        _alloc(base + int(g["g_ActiveIdler"], 16), 8)
        struct.pack_into("<Q", mem[base + int(g["g_ActiveIdler"], 16)], 0, 0x20000)
        _alloc(0x20000, 0x20)
        struct.pack_into("<Q", mem[0x20000], int(off["idler_gfx_ptr"], 16), 0x21000)
        igfx = _alloc(0x21000, 0xA0)
        struct.pack_into("<Q", igfx, 0, base + int(vt["CIngameInterfaceIdlerGfx"], 16))
        struct.pack_into("<Q", igfx, int(off["idler_handler_ptr"], 16), 0x22000)
        hdl = _alloc(0x22000, 0x700)
        struct.pack_into("<Q", hdl, int(off["handler_camera_ptr"], 16), 0x23000)
        cam = _alloc(0x23000, 0x760)
        struct.pack_into("<Q", cam, 0, base + int(vt["CGameCamera"], 16))
        struct.pack_into("<ffff", cam, int(off["camera_look_x"], 16), 4474.0, 50.0, 1474.0, 120.0)
        struct.pack_into("<i", cam, int(off["camera_zoom_step"], 16), 3)

        # JominiMap & 2-byte O(1) pixel_grid read
        _alloc(base + int(g["g_JominiMap"], 16), 8)
        struct.pack_into("<Q", mem[base + int(g["g_JominiMap"], 16)], 0, 0x30000)
        jmap = _alloc(0x30000, 0x260)
        struct.pack_into("<Q", jmap, 0, base + int(vt["CJominiMap"], 16))
        struct.pack_into("<ii", jmap, int(off["jmap_width"], 16), 9216, 4608)
        struct.pack_into("<Q", jmap, int(off["jmap_generator_ptr"], 16), 0x31000)
        mgen = _alloc(0x31000, 0x40)
        pixel_grid_addr = 0x5000000
        struct.pack_into("<Q", mgen, int(off["mapgen_pixel_grid_ptr"], 16), pixel_grid_addr)
        target_px_off = (1474 * 9216 + 4474) * 2
        _alloc(pixel_grid_addr + target_px_off, 2)
        struct.pack_into("<H", mem[pixel_grid_addr + target_px_off], 0, 12)

        # GameState -> World -> CProvinceManager -> CProvince[12] -> CLandedTitle
        _alloc(base + int(g["g_GameState"], 16), 8)
        struct.pack_into("<Q", mem[base + int(g["g_GameState"], 16)], 0, 0x40000)
        gs = _alloc(0x40000, 0xB0)
        struct.pack_into("<Q", gs, int(off["gamestate_world_ptr"], 16), 0x41000)
        world = _alloc(0x41000, 0x4200)
        struct.pack_into("<QII", world, int(off["world_prov_arr"], 16), 0x48000, 100, 50)
        parr = _alloc(0x48000, 50 * 8)
        struct.pack_into("<Q", parr, 12 * 8, 0x60000)
        prov = _alloc(0x60000, 0xB40)
        struct.pack_into("<Q", prov, int(off["prov_template_ptr"], 16), 0x62000)
        struct.pack_into("<I", prov, int(off["prov_title_id"], 16), 0x01000005)
        struct.pack_into("<i", prov, int(off["prov_siege_id"], 16), 7)
        struct.pack_into("<i", prov, int(off["prov_fort_level"], 16), 4)
        struct.pack_into("<I", prov, int(off["prov_magic_off"], 16), int(off["prov_magic_val"], 16))
        ptmpl = _alloc(0x62000, 0x60)
        struct.pack_into("<16sQQ", ptmpl, int(off["prov_template_key_stdstr"], 16), b"roma", 4, 15)

        _alloc(base + int(g["g_PlayerCharID"], 16), 4)
        struct.pack_into("<I", mem[base + int(g["g_PlayerCharID"], 16)], 0, 0x02000001)
        _alloc(base + int(g["g_CharPool"], 16), 8)
        struct.pack_into("<Q", mem[base + int(g["g_CharPool"], 16)], 0, 0x70000)
        _alloc(base + int(g["g_TitlePool"], 16), 8)
        struct.pack_into("<Q", mem[base + int(g["g_TitlePool"], 16)], 0, 0x80000)
        tpool = _alloc(0x80000, 0x40)
        struct.pack_into("<Q", tpool, 0x20, 0x81000)
        struct.pack_into("<I", tpool, 0x2C, 16)
        ttbl = _alloc(0x81000, 16 * 16)
        struct.pack_into("<Q", ttbl, 5 * 16 + 8, 0x85000)
        tobj = _alloc(0x85000, 0x180)
        struct.pack_into("<II", tobj, 0x10, 0x01000005, int(off["title_magic_val"], 16))
        struct.pack_into("<Q", tobj, int(off["title_template_ptr"], 16), 0x86000)
        struct.pack_into("<I", tobj, int(off["title_liege_id"], 16), 0xFFFFFFFF)
        struct.pack_into("<I", tobj, int(off["title_holder_id"], 16), 0x02000001)
        ttmpl = _alloc(0x86000, 0x80)
        struct.pack_into("<i", ttmpl, int(off["title_template_tier_off"], 16), 1)

        class _SharedMemProv:
            def get_validated_process_info(self):
                return 777, base, schema

            def read_process_bytes(self, addr: int, size: int) -> bytes | None:
                for baddr, buf in mem.items():
                    if baddr <= addr and addr + size <= baddr + len(buf):
                        s = addr - baddr
                        return bytes(buf[s : s + size])
                return None

        wr = WorldStateReader(_SharedMemProv())
        ws = wr.read_camera_province()
        self.assertTrue(ws.in_game)
        self.assertEqual(ws.province_id, 12)
        self.assertTrue(ws.is_player_owned)
        self.assertEqual(ws.fort_level, 4)
        self.assertTrue(ws.under_siege)
        msg = format_camera_province_announcement(ws, MapAtlas())
        self.assertIn("tuo territorio", msg)
        self.assertIn("fortezza livello 4", msg)
        self.assertIn("sotto assedio", msg)

        # Sea / unowned explicit handling (never forced into "territorio altrui")
        sea_state = WorldCameraSnapshot(in_game=True, province_id=99, province_key="sea_tyrrhenian", title_id=0xFFFFFFFF)
        sea_msg = format_camera_province_announcement(sea_state, MapAtlas())
        self.assertIn("Zona marittima o territorio non posseduto", sea_msg)
        self.assertNotIn("territorio altrui", sea_msg)

        # Anti-occlusion window_rect including holding_view & excluding lobbyview/hud_panel/load_screen
        h_btn = RawNode(1, "build_new_holding", "CPdxGuiPushButton", WidgetKind.BUTTON, "Costruisci", interactive=True, client_point=ScreenPoint(100.0, 200.0))
        scrs, _, _ = classify_containers(
            (
                RawContainer(10, "windows_layer", "holding_view", (h_btn,), window_rect=(700.0, 400.0, 1220.0, 800.0)),
                RawContainer(11, "windows_layer", "lobbyview", (h_btn,), window_rect=(0.0, 0.0, 1920.0, 1080.0)),
            )
        )
        h_scr = next(s for s in scrs if s.screen_key == "holding_view")
        self.assertEqual(h_scr.window_rect, (700.0, 400.0, 1220.0, 800.0))

        prov_ui = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(h_scr,)))
        exe = _V160Executor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov_ui, exe, SpeechPipeline(sink), map_atlas=MapAtlas(), world_reader=_FakeWorldReader(ws))
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("right_click_map_center"))
        self.assertEqual(exe.center_clicks, [])
        self.assertIn("Centro mappa coperto da", sink.speeches[-1][0])

        # Open 3D map with zero UI screens -> Alt+Shift+C still reads province!
        prov_ui.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("announce_camera_province"))
        self.assertIn("tuo territorio", sink.speeches[-1][0])

        # Verify ck3.py exposes Alt+Shift+C / NVDA+Shift+C script
        stub_mods: dict[str, object] = {}
        for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler"):
            stub_mods[mn] = types.ModuleType(mn)
        stub_mods["appModuleHandler"].AppModule = object
        stub_mods["NVDAObjects"].NVDAObject = object
        stub_mods["wx"].Dialog = object
        stub_mods["logHandler"].log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)
        stub_mods["scriptHandler"].script = lambda **_kw: (lambda fn: fn)
        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            self.assertTrue(hasattr(ck3_mod.AppModule, "script_announceCameraProvince"))

    def test_r1_regressions_empty_password_reordered_editbox_scroll_fail_and_barony_fallback(self) -> None:
        # 1. Empty password field announces 0 characters (not 15) and diffs first char as asterisk
        pw0 = WidgetNode(
            10,
            "pw_box",
            "CPdxGuiEditbox",
            WidgetKind.EDIT,
            "Password",
            edit_text="protetto, vuoto",
            edit_raw_text="",
            edit_caret_pos=0,
            edit_is_password=True,
            has_native_focus=True,
            client_point=ScreenPoint(300.0, 200.0),
        )
        scr_pw0 = ScreenDialog(1, "mp_pw", "Accesso", False, (ScreenZone("main", "Dati", (pw0,)),))
        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, focused_widget_id=10, focused_is_editbox=True, screens=(scr_pw0,)))
        exe = _V160Executor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        ctrl.poll_once()
        ctrl.dispatch_action("activate")
        sink.speeches.clear()
        ctrl.dispatch_action("read_current")
        self.assertIn("0 caratteri", sink.speeches[-1][0])

        pw1 = WidgetNode(
            10,
            "pw_box",
            "CPdxGuiEditbox",
            WidgetKind.EDIT,
            "Password",
            edit_text="protetto, 1 caratteri",
            edit_raw_text="*",
            edit_caret_pos=1,
            edit_is_password=True,
            has_native_focus=True,
            client_point=ScreenPoint(300.0, 200.0),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, focused_widget_id=10, focused_is_editbox=True, screens=(ScreenDialog(1, "mp_pw", "Accesso", False, (ScreenZone("main", "Dati", (pw1,)),)),))
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertEqual(sink.speeches[-1][0], "asterisco")

        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, focused_widget_id=10, focused_is_editbox=True, screens=(scr_pw0,))
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertIn("cancellato asterisco", sink.speeches[-1][0])

        # 2. Reordered zones in find_title_view keep read_current targeting focused Editbox
        res_btn = WidgetNode(20, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Contea di Roma", client_point=ScreenPoint(400.0, 300.0))
        eb_search = WidgetNode(
            21,
            "search",
            "CPdxGuiEditbox",
            WidgetKind.EDIT,
            "Cerca titolo",
            edit_raw_text="Rom",
            edit_caret_pos=3,
            has_native_focus=True,
            client_point=ScreenPoint(400.0, 120.0),
        )
        scr_reordered = ScreenDialog(
            2,
            "find_title_view",
            "Trova Titolo",
            False,
            (ScreenZone("results", "Risultati", (res_btn,)), ScreenZone("search_box", "Ricerca", (eb_search,))),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, focused_widget_id=21, focused_is_editbox=True, screens=(scr_reordered,))
        ctrl._editing_mode = False
        ctrl.poll_once()
        ctrl._editing_mode = True
        ctrl._set_cursor("find_title_view", 0, 0)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("read_current"))
        self.assertIn("Campo testo Cerca titolo: Rom, cursore a 3 su 3", sink.speeches[-1][0])

        # 3. _auto_scroll_then_activate consumes Enter when scroll fails (never passthrough)
        class _FailScrollExe(_V160Executor):
            def scroll_widget_async(self, widget, delta_steps: int, *, horizontal: bool = False, on_done=None) -> bool:
                return False

        sa_off = ScrollAreaState(
            clip_left=100.0,
            clip_top=100.0,
            clip_right=400.0,
            clip_bottom=300.0,
            anchor_point=ScreenPoint(250.0, 200.0),
            v_wheelstep=10.0,
            has_v_scroll=True,
        )
        off_btn = WidgetNode(30, "off", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fuori", client_point=ScreenPoint(250.0, 700.0), scroll_area=sa_off)
        ctrl_fail = AccessibilityController(prov, _FailScrollExe(), SpeechPipeline(sink))
        sink.speeches.clear()
        scr_fail = ScreenDialog(3, "test_w", "Test", False, (ScreenZone("main", "Azioni", (off_btn,)),))
        self.assertTrue(ctrl_fail._auto_scroll_then_activate(prov.snapshot, scr_fail, off_btn))
        self.assertIn("impossibile scorrere automaticamente", sink.speeches[-1][0])

        # 4. Non-exact barony substring (Ostia vs d_cd_ostia is not exact) falls back geometrically to nearest_county
        # (1660, 2505) is right at c_roma (1657.0, 2508.3)
        barony_state = WorldCameraSnapshot(
            in_game=True,
            cam_x=1660.0,
            cam_y=50.0,
            cam_z=2505.0,
            province_id=55,
            province_key="b_ostia",
            title_id=1234,
            title_tier=0,
            is_player_owned=True,
        )
        msg = format_camera_province_announcement(barony_state, MapAtlas())
        self.assertIn("contea di Roma", msg)


if __name__ == "__main__":
    unittest.main()
