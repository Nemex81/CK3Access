# -*- coding: UTF-8 -*-
"""Regression and integration tests for CK3 Next Gen v1.6.1 (Mandato A)."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ADDON_ROOT = TESTS_DIR.parent / "addon"
for p_str in (str(ADDON_ROOT), str(TESTS_DIR)):
    if p_str not in sys.path:
        sys.path.insert(0, p_str)

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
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
)
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.tactical_map import WorldCameraSnapshot, format_camera_province_announcement  # noqa: E402
from appModules.ck3_platform import nvda_speech  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend  # noqa: E402


class FakeProvider:
    def __init__(self, snapshot: UISnapshot, raw_containers: tuple[RawContainer, ...] = ()) -> None:
        self.snapshot = snapshot
        self.raw_containers = raw_containers
        self.perf_stats: dict[str, float | int] = {
            "t_attach_bind_ms": 0.4,
            "t_shortcuts_ms": 0.1,
            "t_tree_walk_ms": 4.2,
            "t_classify_ms": 1.1,
            "t_total_ms": 5.8,
            "rpm_calls": 42,
        }
        self.tooltip_text = ""

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snapshot

    def read_tooltip_only(self) -> str:
        return self.tooltip_text

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        return self.raw_containers

    def get_last_perf_stats(self) -> dict[str, float | int]:
        return dict(self.perf_stats)


class FakeSpeechSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.speeches.append((text, interrupt))

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        self.tones.append((hz, duration_ms, volume))


class FakeExecutor:
    def __init__(self, *, scroll_ok: bool = True, click_ok: bool = True, click_pt_ok: bool = True) -> None:
        self.scroll_ok = scroll_ok
        self.click_ok = click_ok
        self.click_pt_ok = click_pt_ok
        self.clicks: list[tuple[int, bool]] = []
        self.scroll_calls: list[tuple[int, int, bool]] = []
        self.pending_scroll_cbs: list[object] = []
        self.auto_invoke_scroll_cb = True
        self.center_clicks: list[bool] = []
        self.point_clicks: list[ScreenPoint] = []

    def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
        self.clicks.append((widget.widget_id, right_click))
        return self.click_ok

    def click_point(self, cl_pt: ScreenPoint, right_click: bool = False) -> bool:
        self.point_clicks.append(cl_pt)
        return self.click_pt_ok

    def click_screen_center(self, right_click: bool = False) -> bool:
        self.center_clicks.append(right_click)
        return self.click_ok

    def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
        self.scroll_calls.append((widget.widget_id, delta_steps, False))
        return self.scroll_ok

    def scroll_widget_async(self, widget: WidgetNode, delta_steps: int, *, horizontal: bool = False, on_done=None) -> bool:
        self.scroll_calls.append((widget.widget_id, delta_steps, horizontal))
        if not self.scroll_ok:
            return False
        if on_done is not None:
            if self.auto_invoke_scroll_cb:
                on_done()
            else:
                self.pending_scroll_cbs.append(on_done)
        return True

    def hover_for_tooltip(self, widget: WidgetNode, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        tip = tooltip_reader_fn()
        if tip:
            on_result_cb(tip)
        return True

    def open_find_title(self, query: str) -> bool:
        return True


def _build_minimal_ram_rig(*, set_gui_mgr: bool = True):
    schema = json.loads((ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_schema.json").read_text(encoding="utf-8"))
    be = FakeMemoryBackend()
    base = 0x140000000
    be.exe_base = base
    be.write_at(base, b"\x00" * 0x1000)
    struct.pack_into("<2s", be._mem[base], 0, b"MZ")
    struct.pack_into("<I", be._mem[base], 0x3C, 0x100)
    struct.pack_into("<4s", be._mem[base], 0x100, b"PE\x00\x00")
    struct.pack_into("<I", be._mem[base], 0x108, int(schema["pe_metadata"]["time_date_stamp"], 16))
    struct.pack_into("<I", be._mem[base], 0x100 + 4 + 20 + 56, int(schema["pe_metadata"]["size_of_image"], 16))

    vts = {cls: base + int(rva, 16) for cls, rva in schema["vtable_rvas"].items()}
    gui_mgr = be.alloc(0x500)

    def write_std_str(addr: int, off: int, text: str) -> None:
        raw = text.encode("utf-8")
        if len(raw) <= 15:
            buf_s = raw.ljust(16, b"\x00") + struct.pack("<QQ", len(raw), 15)
            be._mem[addr][off : off + 32] = buf_s
        else:
            p = be.alloc(len(raw) + 8)
            be._mem[p][: len(raw) + 1] = raw + b"\x00"
            be._mem[addr][off : off + 32] = struct.pack("<QQQQ", p, 0, len(raw), max(31, len(raw) + 1))

    def make_w(cls_name: str, name: str, *, flags: int = 0, x: float = 0.0, y: float = 0.0, w: float = 1920.0, h: float = 1080.0, children: list[int] | None = None, pw: str | None = None) -> int:
        sz = 0x920 if "Button" in cls_name else (0x620 if cls_name == "CPdxGuiEditbox" else 0x480)
        wp = be.alloc(sz)
        be.write_u64(wp, 0, vts[cls_name])
        be._mem[wp][0xD0] = flags
        struct.pack_into("<ffff", be._mem[wp], 0x120, x, y, w, h)
        struct.pack_into("<ff", be._mem[wp], 0x180, w, h)
        write_std_str(wp, 0x1B8, name)
        if pw is not None:
            be._mem[wp][0x60B] = 1
            write_std_str(wp, 0x450, pw)
            write_std_str(wp, 0x5C0, "secret")
        if children:
            arr = be.alloc(len(children) * 8)
            for idx, cp in enumerate(children):
                be.write_u64(arr, idx * 8, cp)
                be.write_u64(cp, 0xE8, wp)
            be.write_u64(wp, 0xF0, arr)
            be.write_u32(wp, 0xF8, len(children))
            be.write_u32(wp, 0xFC, len(children))
        return wp

    if set_gui_mgr:
        hdr = make_w("CPdxGuiWidget", "hdr", flags=0x00, x=20.0, y=20.0, w=200.0, h=90.0)
        deep_body = make_w("CPdxGuiWidget", "body", flags=0x00, x=400.0, y=200.0, w=1100.0, h=700.0)
        wrap2 = make_w("CPdxGuiWidget", "w2", flags=0x20, x=0.0, y=0.0, w=1920.0, h=1080.0, children=[deep_body])
        wrap1 = make_w("CPdxGuiWidget", "w1", flags=0x20, x=0.0, y=0.0, w=1920.0, h=1080.0, children=[hdr, wrap2])
        pw_edit = make_w("CPdxGuiEditbox", "pw1", flags=0x00, x=50.0, y=50.0, w=200.0, h=30.0, pw="*")
        win_root = make_w("CPdxGuiWidget", "test_panel", flags=0x20, x=0.0, y=0.0, w=1920.0, h=1080.0, children=[wrap1, pw_edit])

        layer_mid = make_w("CPdxGuiWidget", "middle", flags=0x20, children=[win_root])
        layer_root = make_w("CPdxGuiWidget", "_layer_")
        main_root = make_w("CPdxGuiWidget", "_root_", flags=0x20, children=[layer_mid])
        be.write_at(main_root + 0x110, struct.pack("<f", 1.0))
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", flags=0x08)
        be.write_u64(gui_mgr, int(schema["gui_mgr_offsets"]["layer_root"], 16), layer_root)
        be.write_u64(gui_mgr, int(schema["gui_mgr_offsets"]["main_root"], 16), main_root)
        be.write_u64(gui_mgr, int(schema["gui_mgr_offsets"]["tooltip_root"], 16), tt_root)
        sc_mgr = be.alloc(0x100)
        sc_arr = be.alloc(16)
        sc_entry = be.alloc(0x20)
        sc_combo = be.alloc(8)
        struct.pack_into("<iI", be._mem[sc_combo], 0, 102, 0)
        struct.pack_into("<QII", be._mem[sc_entry], 0, sc_combo, 1, 1)
        struct.pack_into("<Q", be._mem[sc_arr], 0, sc_entry)
        sc_entries_off = int(schema.get("control_offsets", {}).get("shortcut_mgr_entries_ptr", "0x68"), 16)
        struct.pack_into("<QII", be._mem[sc_mgr], sc_entries_off, sc_arr, 1, 1)
        be.write_u64(gui_mgr, int(schema["gui_mgr_offsets"]["shortcut_mgr"], 16), sc_mgr)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))
    else:
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", 0))

    return be, base, schema


class TestV161C06LatencyPrivacyBrailleAndModAudit(unittest.TestCase):
    def test_version_161_and_bootstrap_initializing_plus_deep_window_rect_and_pw_singular(self) -> None:
        self.assertEqual(ADDON_VERSION, "1.9.2")

        # 1. Bootstrap g_GuiMgr == 0 with valid PE returns INITIALIZING without .data scan
        be_init, _, _ = _build_minimal_ram_rig(set_gui_mgr=False)
        prov_init = PdxGuiMemoryProvider(backend=be_init)
        with mock.patch.object(prov_init, "_scan_data_for_gui_mgr", side_effect=AssertionError("must not scan .data")) as m_scan:
            snap_init = prov_init.read_snapshot()
        self.assertEqual(snap_init.status, ProviderStatus.INITIALIZING)
        self.assertEqual(m_scan.call_count, 0)

        # 2. Largest opaque body at depth 3 beats smaller header bar at depth 1, pw_len=1 says singular
        be_ok, _, _ = _build_minimal_ram_rig(set_gui_mgr=True)
        prov_ok = PdxGuiMemoryProvider(backend=be_ok)
        snap_ok = prov_ok.read_snapshot()
        self.assertEqual(snap_ok.status, ProviderStatus.READY)
        raw_c = prov_ok.last_raw_containers()[0]
        self.assertEqual(raw_c.window_rect, (400.0, 200.0, 1500.0, 900.0))
        pw_nodes = [n for n in raw_c.nodes if n.class_name == "CPdxGuiEditbox"]
        self.assertEqual(len(pw_nodes), 1)
        self.assertEqual(pw_nodes[0].edit_text, "protetto, 1 carattere")
        stats = prov_ok.get_last_perf_stats()
        self.assertIn("t_total_ms", stats)
        self.assertIn("rpm_calls", stats)

    def test_shortcut_table_and_widget_size_caches_work_consistently(self) -> None:
        be_ok, _, _ = _build_minimal_ram_rig(set_gui_mgr=True)
        prov = PdxGuiMemoryProvider(backend=be_ok)
        snap1 = prov.read_snapshot()
        self.assertGreater(len(prov._widget_size_cache), 0)
        self.assertGreater(len(prov._shortcut_cache_table), 0)
        with mock.patch("appModules.ck3_platform.pdxgui_reader.read_shortcut_table", side_effect=AssertionError("must use shortcut cache")):
            snap2 = prov.read_snapshot()
        self.assertEqual(snap2.status, ProviderStatus.READY)
        self.assertEqual(len(snap1.screens), len(snap2.screens))

    def test_c06_idempotency_cosmetic_last_window_close_and_concurrent_popup_matrix(self) -> None:
        # Prepare row_aggregator stability for MarkAllItemsAsRead
        raw_mark = RawNode(
            101,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            client_point=ScreenPoint(100.0, 100.0),
            path="/action_items/actions/CPdxGuiPushButton",
        )
        raw_sug = RawNode(
            100,
            "suggestions_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "0",
            client_point=ScreenPoint(50.0, 50.0),
            path="/action_items/suggestions_button",
        )
        agg = enrich_and_aggregate_nodes((raw_sug, raw_mark))
        self.assertEqual(agg[1].name, "mark_all_actions_read")
        self.assertEqual(agg[1].label, "Segna tutti i suggerimenti come letti")

        # Clock controllable per scenario
        clk = [1000]
        sink = FakeSpeechSink()
        exe = FakeExecutor()

        # Scenario 1 & 3A: speed_1 selected, focus_area selected, perk_unlocked navigable, suggestions 0, cosmetic
        sp1 = WidgetNode(1, "speed_1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Velocita 1", selected=True, client_point=ScreenPoint(1800.0, 1020.0))
        sp2 = WidgetNode(2, "speed_2", "CPdxGuiPushButton", WidgetKind.BUTTON, "Velocita 2", selected=False, client_point=ScreenPoint(1820.0, 1020.0))
        hud_card = WidgetNode(3, "hud_summary_card", "CPdxGuiTextbox", WidgetKind.LABEL, "1 gennaio 1066", interactive=False, client_point=ScreenPoint(1700.0, 20.0))
        hud_scr = ScreenDialog(1, "hud_panel", "HUD", False, (ScreenZone("res", "Tempo", (sp1, sp2, hud_card)),), summary_text="1 gennaio 1066")

        focus_btn = WidgetNode(10, "focus_m", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Focus marziale", selected=True, client_point=ScreenPoint(200.0, 200.0), path="/character_lifestyle_window/focus_area/focus_m")
        perk_ul = WidgetNode(11, "perk_unlocked", "CPdxGuiWidget", WidgetKind.BUTTON, "Stratega (sbloccato)", tooltip="Bonus combattimento +5", selected=True, client_point=ScreenPoint(300.0, 300.0))
        life_scr = ScreenDialog(2, "character_lifestyle_window", "Stile di vita", False, (ScreenZone("main", "Stile", (focus_btn, perk_ul)),))

        sug_btn = WidgetNode(20, "suggestions_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Suggerimenti: 0", client_point=ScreenPoint(500.0, 50.0))
        mark_btn = WidgetNode(21, "mark_all_actions_read", "CPdxGuiPushButton", WidgetKind.BUTTON, "Segna tutti i suggerimenti come letti", client_point=ScreenPoint(520.0, 80.0))
        act_scr = ScreenDialog(3, "action_items", "Suggerimenti", False, (ScreenZone("acts", "Azioni", (sug_btn, mark_btn)),))

        rand_btn = WidgetNode(30, "randomize_appearance", "CPdxGuiPushButton", WidgetKind.BUTTON, "Randomizza Aspetto", client_point=ScreenPoint(400.0, 400.0))
        ruler_scr = ScreenDialog(4, "ruler_designer", "Creatore", False, (ScreenZone("main", "Aspetto", (rand_btn,)),))

        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_scr,)))
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: clk[0])
        ctrl.poll_once()

        # speed_1 already selected -> blocked without click
        sink.speeches.clear()
        exe.clicks.clear()
        ctrl.dispatch_action("activate")
        self.assertEqual(exe.clicks, [])
        self.assertIn("Già impostato", sink.speeches[-1][0])

        # speed_2 clicked -> date changes on hud_summary_card WITHOUT speed_2 becoming selected -> MUST NOT false-confirm!
        ctrl.dispatch_action("next_item")
        ctrl.dispatch_action("activate")
        clk[0] += 100
        hud_tick_only = ScreenDialog(
            1,
            "hud_panel",
            "HUD",
            False,
            (ScreenZone("res", "Tempo", (sp1, sp2, WidgetNode(3, "hud_summary_card", "CPdxGuiTextbox", WidgetKind.LABEL, "2 gennaio 1066", interactive=False, client_point=ScreenPoint(1700.0, 20.0)))),),
            summary_text="2 gennaio 1066",
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_tick_only,))
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)

        # Now speed_2 actually becomes selected -> confirms!
        sp2_on = WidgetNode(2, "speed_2", "CPdxGuiPushButton", WidgetKind.BUTTON, "Velocita 2", selected=True, client_point=ScreenPoint(1820.0, 1020.0))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(1, "hud_panel", "HUD", False, (ScreenZone("res", "Tempo", (sp1, sp2_on, hud_card)),)),))
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)

        # Focus active + perk_unlocked
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(life_scr,))
        ctrl.poll_once()
        sink.speeches.clear()
        exe.clicks.clear()
        ctrl.dispatch_action("activate")
        self.assertEqual(exe.clicks, [])
        self.assertIn("Già impostato", sink.speeches[-1][0])

        ctrl.dispatch_action("next_item")
        sink.speeches.clear()
        ctrl.dispatch_action("activate")
        self.assertEqual(exe.clicks, [])
        self.assertTrue(any("Già sbloccato" in s[0] for s in sink.speeches))
        self.assertTrue(any("Bonus combattimento +5" in s[0] for s in sink.speeches))

        # Mark all read at 0 unread -> blocked cleanly
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(act_scr,))
        ctrl.poll_once()
        ctrl.dispatch_action("next_item")
        sink.speeches.clear()
        exe.clicks.clear()
        ctrl.dispatch_action("activate")
        self.assertEqual(exe.clicks, [])
        self.assertIn("Tutti i suggerimenti sono già letti", sink.speeches[-1][0])

        # Cosmetic Randomizza Aspetto -> no false failure
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ruler_scr,))
        ctrl.poll_once()
        ctrl.dispatch_action("activate")
        sink.speeches.clear()
        clk[0] += 500
        ctrl.poll_once()
        self.assertIn("Comando inviato: aspetto randomizzato", sink.speeches[-1][0])

        # Concurrent async popup (< 60ms) does NOT confirm unrelated pending action
        realm_btn = WidgetNode(40, "levy_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Aumenta coscritti", client_point=ScreenPoint(300.0, 300.0))
        realm_scr = ScreenDialog(5, "my_realm_window", "Reame", False, (ScreenZone("main", "Reame", (realm_btn,)),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(realm_scr,))
        ctrl.poll_once()
        ctrl.dispatch_action("activate")
        clk[0] += 20
        ev_scr = ScreenDialog(6, "character_event", "Evento", False, (ScreenZone("ev", "Testo", (WidgetNode(41, "opt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Bene", client_point=ScreenPoint(500.0, 500.0)),)),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ev_scr, realm_scr))
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        last_ev = ctrl._diagnostics._events[-1] if ctrl._diagnostics._events else {}
        evs_kinds = [e["kind"] for e in ctrl._diagnostics._events]
        self.assertIn("c06_interrupted", evs_kinds)
        self.assertTrue(bool(last_ev))

        # Closing last window (< 60ms) towards active_scr is None announces "Proposta inviata" cleanly
        send_btn = WidgetNode(50, "send", "CPdxGuiPushButton", WidgetKind.BUTTON, "Invia proposta", client_point=ScreenPoint(600.0, 600.0))
        mar_scr = ScreenDialog(7, "marriage_interaction_window", "Matrimonio", False, (ScreenZone("send", "Invio", (send_btn,)),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(mar_scr,))
        ctrl.poll_once()
        ctrl.dispatch_action("activate")
        clk[0] += 15
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Proposta inviata", sink.speeches[-1][0])

    def test_scroll_error_feedback_multihop_scrollseq_editbox_multichar_and_tactical_map(self) -> None:
        # 1. Scroll on non-scrollable / empty zone / failing executor never silent
        sink = FakeSpeechSink()
        exe_fail = FakeExecutor(scroll_ok=False)
        btn_no_sa = WidgetNode(1, "plain", "CPdxGuiPushButton", WidgetKind.BUTTON, "Normale", client_point=ScreenPoint(100.0, 100.0))
        scr1 = ScreenDialog(1, "decisions_view", "Decisioni", False, (ScreenZone("z", "Elenco", (btn_no_sa,)),))
        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,)))
        ctrl = AccessibilityController(prov, exe_fail, SpeechPipeline(sink))
        ctrl.poll_once()

        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("scroll_down"))
        self.assertEqual(exe_fail.scroll_calls, [])
        self.assertIn("Nessun elenco scorrevole", sink.speeches[-1][0])

        # With valid scroll_area but failing executor -> "Impossibile scorrere" + _move_item does not arm edge
        sa = ScrollAreaState(100.0, 100.0, 500.0, 300.0, ScreenPoint(300.0, 200.0), v_value=10.0, v_min=0.0, v_max=100.0, v_wheelstep=10.0, has_v_scroll=True)
        b1 = WidgetNode(1, "b1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Uno", client_point=ScreenPoint(200.0, 150.0), scroll_area=sa)
        b2 = WidgetNode(2, "b2", "CPdxGuiPushButton", WidgetKind.BUTTON, "Due", client_point=ScreenPoint(200.0, 450.0), scroll_area=sa)
        scr2 = ScreenDialog(2, "decisions_view", "Decisioni", False, (ScreenZone("z", "Elenco", (b1, b2), scrollable=True),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr2,))
        ctrl.poll_once()
        sink.speeches.clear()
        ctrl.dispatch_action("scroll_down")
        self.assertIn("Impossibile scorrere", sink.speeches[-1][0])
        ctrl.dispatch_action("prev_item")
        self.assertIsNone(ctrl._scroll_edge_armed)

        # 2. _cycle_screen invalidates pending scroll callback via _scroll_seq
        exe_async = FakeExecutor(scroll_ok=True)
        exe_async.auto_invoke_scroll_cb = False
        scr_other = ScreenDialog(3, "military_view", "Militare", False, (ScreenZone("z", "Z", (btn_no_sa,)),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr2, scr_other))
        ctrl2 = AccessibilityController(prov, exe_async, SpeechPipeline(FakeSpeechSink()))
        ctrl2.poll_once()
        ctrl2.dispatch_action("scroll_down")
        self.assertEqual(len(exe_async.pending_scroll_cbs), 1)
        seq_before = ctrl2._scroll_seq
        ctrl2.dispatch_action("cycle_screen")
        self.assertGreater(ctrl2._scroll_seq, seq_before)

        # 3. Editbox multi-char add/del + selection clear + defocus failure preserves editing_mode
        exe_no_pt = FakeExecutor(click_pt_ok=False)
        sink_ed = FakeSpeechSink()
        ed1 = WidgetNode(70, "search", "CPdxGuiEditbox", WidgetKind.EDIT, "Cerca", edit_raw_text="Ro", edit_caret_pos=2, has_native_focus=True, client_point=ScreenPoint(300.0, 200.0))
        scr_ed1 = ScreenDialog(4, "find_title_view", "Trova Titolo", False, (ScreenZone("s", "Ricerca", (ed1,)),), summary_text="Trova Titolo, ricerca Ro, 1 risultati")
        prov_ed = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, focused_widget_id=70, focused_is_editbox=True, screens=(scr_ed1,)))
        ctrl_ed = AccessibilityController(prov_ed, exe_no_pt, SpeechPipeline(sink_ed))
        ctrl_ed.poll_once()
        ctrl_ed.dispatch_action("activate")

        ed2 = WidgetNode(70, "search", "CPdxGuiEditbox", WidgetKind.EDIT, "Cerca", edit_raw_text="Roma", edit_caret_pos=4, has_native_focus=True, client_point=ScreenPoint(300.0, 200.0))
        prov_ed.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, focused_widget_id=70, focused_is_editbox=True, screens=(ScreenDialog(4, "find_title_view", "Trova Titolo", False, (ScreenZone("s", "Ricerca", (ed2,)),)),))
        sink_ed.speeches.clear()
        ctrl_ed.poll_once()
        self.assertEqual(sink_ed.speeches[-1][0], "ma")

        prov_ed.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, focused_widget_id=70, focused_is_editbox=True, screens=(scr_ed1,))
        sink_ed.speeches.clear()
        ctrl_ed.poll_once()
        self.assertEqual(sink_ed.speeches[-1][0], "cancellati ma")

        # Escape when defocus fails reports error cleanly and keeps editing_mode
        sink_ed.speeches.clear()
        self.assertTrue(ctrl_ed.dispatch_action("back"))
        self.assertIn("Impossibile rimuovere il focus", sink_ed.speeches[-1][0])
        self.assertTrue(ctrl_ed.editing_mode)

        # 4. ocean_/river_ prefix stripping & right_click_map_center failure
        sea_msg = format_camera_province_announcement(WorldCameraSnapshot(in_game=True, province_id=999, province_key="ocean_atlantico", title_id=0))
        self.assertIn("Atlantico", sea_msg)
        self.assertNotIn("Ocean_", sea_msg)
        sink_rc = FakeSpeechSink()
        ctrl_rc = AccessibilityController(FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, screens=())), FakeExecutor(click_ok=False), SpeechPipeline(sink_rc))
        ctrl_rc.poll_once()
        sink_rc.tones.clear()
        self.assertFalse(ctrl_rc.dispatch_action("right_click_map_center"))
        self.assertEqual(sink_rc.tones[-1][0], 220.0)

    def test_integral_privacy_redaction_and_braille_coalescence(self) -> None:
        # 1. Privacy across all JSON and recent_events channels (in & out of editing_mode + summary_text + fallback dump)
        secret_text = "SegretoPrivato123"
        ed = WidgetNode(
            80,
            "search",
            "CPdxGuiEditbox",
            WidgetKind.EDIT,
            "Cerca",
            edit_text=secret_text,
            edit_raw_text=secret_text,
            edit_caret_pos=len(secret_text),
            edit_sel_start=0,
            edit_sel_len=0,
            edit_has_escape_cb=False,
            edit_is_password=False,
            has_native_focus=True,
            client_point=ScreenPoint(300.0, 200.0),
        )
        sa = ScrollAreaState(10.0, 10.0, 500.0, 400.0, ScreenPoint(250.0, 200.0), v_value=25.0, v_min=0.0, v_max=100.0, has_v_scroll=True)
        res_btn = WidgetNode(81, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Contea di Roma", client_point=ScreenPoint(300.0, 300.0), scroll_area=sa)
        scr = ScreenDialog(
            8,
            "find_title_view",
            "Trova Titolo",
            False,
            (ScreenZone("s", "Ricerca", (ed,)), ScreenZone("r", "Risultati", (res_btn,))),
            summary_text=f"Trova Titolo, ricerca {secret_text}, 1 risultati",
            window_rect=(50.0, 50.0, 800.0, 700.0),
        )
        raw_c = RawContainer(
            8,
            "middle",
            "find_title_view",
            (
                RawNode(
                    80,
                    "search",
                    "CPdxGuiEditbox",
                    WidgetKind.EDIT,
                    "Cerca",
                    edit_text=secret_text,
                    edit_raw_text=secret_text,
                    edit_caret_pos=len(secret_text),
                    has_native_focus=True,
                    client_point=ScreenPoint(300.0, 200.0),
                ),
            ),
            window_rect=(50.0, 50.0, 800.0, 700.0),
        )
        snap = UISnapshot(status=ProviderStatus.READY, pid=777, viewport_w=1920, viewport_h=1080, focused_widget_id=80, focused_is_editbox=True, screens=(scr,))
        prov = FakeProvider(snap, raw_containers=(raw_c,))
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink))
        ctrl.poll_once()

        # Trigger live speech in & out of editing mode + read_summary + read_current
        ctrl.dispatch_action("read_summary")  # outside editing_mode -> summary_text contains secret_text
        ctrl.dispatch_action("read_current")  # outside editing_mode -> speech_pipeline includes edit_text
        ctrl.dispatch_action("activate")      # enter editing_mode
        ctrl.dispatch_action("read_current")  # inside editing_mode

        # Live NVDA voice MUST still receive readable text!
        self.assertTrue(any(secret_text in s[0] for s in sink.speeches))

        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            payload_text = Path(res.file_path).read_text(encoding="utf-8")
            self.assertNotIn(secret_text, payload_text)
            payload = json.loads(payload_text)
            self.assertEqual(payload["meta"]["perf_stats"]["rpm_calls"], 42)
            self.assertEqual(payload["screens"][0]["window_rect"], [50.0, 50.0, 800.0, 700.0])
            self.assertEqual(payload["screens"][0]["zones"][0]["items"][0]["edit_caret_pos"], len(secret_text))
            self.assertEqual(payload["screens"][0]["zones"][1]["items"][0]["scroll_area"]["v_value"], 25.0)
            self.assertEqual(payload["raw_containers"][0]["window_rect"], [50.0, 50.0, 800.0, 700.0])

            # Check PdxGuiMemoryProvider fallback serializer does not leak summary_text either
            be_ok, _, _ = _build_minimal_ram_rig(set_gui_mgr=True)
            real_prov = PdxGuiMemoryProvider(backend=be_ok)
            with mock.patch.object(real_prov, "read_snapshot", return_value=snap):
                dump_path = real_prov._dump_diagnostic_snapshot_locked(tmp)
            dump_txt = Path(dump_path).read_text(encoding="utf-8")
            self.assertNotIn(secret_text, dump_txt)
            self.assertIn("[redatto,", dump_txt)

        # 2. Braille dual-track coalescing in NvdaSpeechSink
        braille_msgs: list[str] = []

        class _FakeBrailleHandler:
            enabled = True

            @staticmethod
            def message(msg: str) -> None:
                braille_msgs.append(msg)

        class _FakeBrailleMod:
            handler = _FakeBrailleHandler()

            class BrailleMode:
                FOLLOW_CURSORS = 0
                SPEECH_OUTPUT = 1

        class _FakeSpeechMod:
            @staticmethod
            def cancelSpeech() -> None:
                pass

            @staticmethod
            def speakMessage(msg: str) -> None:
                pass

        with (
            mock.patch.object(nvda_speech, "_nvda_braille", _FakeBrailleMod),
            mock.patch.object(nvda_speech, "_nvda_speech", _FakeSpeechMod),
            mock.patch.object(nvda_speech, "_nvda_config", None),
        ):
            ns = nvda_speech.NvdaSpeechSink()
            ns.speak("Titolo", interrupt=True)
            ns.speak("Primo pulsante", interrupt=False)
            self.assertEqual(braille_msgs[-1], "Titolo, Primo pulsante")
            ns.speak("Altro controllo", interrupt=True)
            self.assertEqual(braille_msgs[-1], "Altro controllo")

    def test_multihop_auto_scroll_then_activate_and_stalled_stop(self) -> None:
        sa0 = ScrollAreaState(100.0, 100.0, 500.0, 300.0, ScreenPoint(300.0, 200.0), v_value=0.0, v_min=0.0, v_max=100.0, v_wheelstep=20.0, has_v_scroll=True)
        b_top = WidgetNode(1, "b_top", "CPdxGuiPushButton", WidgetKind.BUTTON, "Primo", client_point=ScreenPoint(200.0, 150.0), scroll_area=sa0)
        b_far = WidgetNode(2, "b_far", "CPdxGuiPushButton", WidgetKind.BUTTON, "Lontano", client_point=ScreenPoint(200.0, 550.0), scroll_area=sa0)
        scr0 = ScreenDialog(10, "decisions_view", "Decisioni", False, (ScreenZone("z", "Elenco", (b_top, b_far), scrollable=True),))
        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr0,)))
        sink = FakeSpeechSink()

        step = [0]

        class HoppingExecutor(FakeExecutor):
            def scroll_widget_async(self, widget: WidgetNode, delta_steps: int, *, horizontal: bool = False, on_done=None) -> bool:
                self.scroll_calls.append((widget.widget_id, delta_steps, horizontal))
                step[0] += 1
                if step[0] == 1:
                    sa = ScrollAreaState(100.0, 100.0, 500.0, 300.0, ScreenPoint(300.0, 200.0), v_value=20.0, v_min=0.0, v_max=100.0, v_wheelstep=20.0, has_v_scroll=True)
                    bf = WidgetNode(2, "b_far", "CPdxGuiPushButton", WidgetKind.BUTTON, "Lontano", client_point=ScreenPoint(200.0, 480.0), scroll_area=sa)
                    prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(10, "decisions_view", "Decisioni", False, (ScreenZone("z", "Elenco", (b_top, bf), scrollable=True),)),))
                elif step[0] == 2:
                    sa = ScrollAreaState(100.0, 100.0, 500.0, 300.0, ScreenPoint(300.0, 200.0), v_value=45.0, v_min=0.0, v_max=100.0, v_wheelstep=20.0, has_v_scroll=True)
                    bf = WidgetNode(2, "b_far", "CPdxGuiPushButton", WidgetKind.BUTTON, "Lontano", client_point=ScreenPoint(200.0, 430.0), scroll_area=sa)
                    prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(10, "decisions_view", "Decisioni", False, (ScreenZone("z", "Elenco", (b_top, bf), scrollable=True),)),))
                elif step[0] == 3:
                    sa = ScrollAreaState(100.0, 100.0, 500.0, 300.0, ScreenPoint(300.0, 200.0), v_value=70.0, v_min=0.0, v_max=100.0, v_wheelstep=20.0, has_v_scroll=True)
                    bf = WidgetNode(2, "b_far", "CPdxGuiPushButton", WidgetKind.BUTTON, "Lontano", client_point=ScreenPoint(200.0, 200.0), scroll_area=sa)
                    prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(10, "decisions_view", "Decisioni", False, (ScreenZone("z", "Elenco", (b_top, bf), scrollable=True),)),))
                if on_done is not None:
                    on_done()
                return True

        exe = HoppingExecutor()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        ctrl.poll_once()
        ctrl.dispatch_action("next_item")  # cursor on b_far (still off-screen at y=480 after next_item scroll)
        exe.scroll_calls.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(len(exe.scroll_calls), 2)
        self.assertEqual(exe.clicks, [(2, False)])

        # Stalled scrollbar stops cleanly without infinite hops or stray clicks
        sa_stuck = ScrollAreaState(100.0, 100.0, 500.0, 300.0, ScreenPoint(300.0, 200.0), v_value=60.0, v_min=0.0, v_max=100.0, v_wheelstep=20.0, has_v_scroll=True)
        b_stuck = WidgetNode(3, "b_stuck", "CPdxGuiPushButton", WidgetKind.BUTTON, "Bloccato", client_point=ScreenPoint(200.0, 580.0), scroll_area=sa_stuck)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(11, "decisions_view", "Decisioni", False, (ScreenZone("z", "Elenco", (b_stuck,), scrollable=True),)),))
        exe_stuck = FakeExecutor(scroll_ok=True)
        sink_stuck = FakeSpeechSink()
        ctrl_stuck = AccessibilityController(prov, exe_stuck, SpeechPipeline(sink_stuck))
        ctrl_stuck.poll_once()
        self.assertTrue(ctrl_stuck.dispatch_action("activate"))
        self.assertEqual(len(exe_stuck.scroll_calls), 1)
        self.assertEqual(exe_stuck.clicks, [])
        self.assertIn("fuori area visibile", sink_stuck.speeches[-1][0].lower())

    def test_validate_mod_localization_synthetic_and_live_mod(self) -> None:
        tools_dir = TESTS_DIR.parent / "tools"
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        from validate_mod_localization import validate_mod  # noqa: E402

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ck3 = root / "ck3"
            mod = root / "mod"
            (ck3 / "game" / "common" / "game_concepts").mkdir(parents=True)
            (ck3 / "game" / "common" / "customizable_localization").mkdir(parents=True)
            (ck3 / "game" / "common" / "traits").mkdir(parents=True)
            (ck3 / "game" / "common" / "modifiers").mkdir(parents=True)
            (ck3 / "game" / "common" / "script_values").mkdir(parents=True)
            (ck3 / "game" / "common" / "decisions").mkdir(parents=True)
            (ck3 / "game" / "common" / "buildings").mkdir(parents=True)
            (ck3 / "game" / "common" / "landed_titles").mkdir(parents=True)
            (ck3 / "game" / "common" / "religion" / "faith_types").mkdir(parents=True)
            (ck3 / "game" / "common" / "religion" / "rite_types").mkdir(parents=True)
            (ck3 / "game" / "common" / "religion" / "doctrine_types").mkdir(parents=True)
            (ck3 / "game" / "common" / "religion" / "tenet_types").mkdir(parents=True)
            (ck3 / "game" / "common" / "great_projects" / "types").mkdir(parents=True)
            (ck3 / "game" / "common" / "focuses").mkdir(parents=True)
            (ck3 / "game" / "localization" / "english").mkdir(parents=True)
            (ck3 / "game" / "gui").mkdir(parents=True)
            (ck3 / "binaries").mkdir(parents=True)
            (mod / "localization" / "english").mkdir(parents=True)
            (mod / "common" / "customizable_localization").mkdir(parents=True)
            (mod / "gui").mkdir(parents=True)

            mod_cl = mod / "common" / "customizable_localization" / "00_IT_custom_loc.txt"
            mod_cl.write_bytes(b"// broken separator\nDE_CL_OK = {}\n")

            (ck3 / "game" / "common" / "game_concepts" / "00.txt").write_text("gold = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "customizable_localization" / "00.txt").write_text(
                "DE_END_PRO_S_N = {}\n", encoding="utf-8"
            )
            (ck3 / "game" / "common" / "traits" / "00.txt").write_text("brave = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "modifiers" / "00.txt").write_text("good_mod = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "script_values" / "00.txt").write_text("good_sv = 1\n", encoding="utf-8")
            (ck3 / "game" / "common" / "decisions" / "00.txt").write_text("good_decision = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "buildings" / "00.txt").write_text("good_building_1 = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "landed_titles" / "00.txt").write_text("h_good_empire = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "religion" / "faith_types" / "00.txt").write_text("sunni = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "religion" / "rite_types" / "00.txt").write_text("ismaili = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "religion" / "doctrine_types" / "00.txt").write_text("doc_group = {\n\tdoc_ok = {}\n}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "religion" / "tenet_types" / "00.txt").write_text("tenet_ok = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "great_projects" / "types" / "00.txt").write_text("gp_ok = {}\n", encoding="utf-8")
            (ck3 / "game" / "common" / "focuses" / "00.txt").write_text("focus_ok = {}\n", encoding="utf-8")
            (ck3 / "game" / "gui" / "test_bom.gui").write_bytes(b"\xef\xbb\xbfwindow = {}\n")
            (ck3 / "game" / "gui" / "test_drift.gui").write_bytes(
                b"\n".join(f"line_{i} = {{}}".encode("utf-8") for i in range(15)) + b"\n"
            )
            (mod / "gui" / "test_bom.gui").write_bytes(b"window = {}\n")
            (mod / "gui" / "test_drift.gui").write_bytes(
                b"\n".join(f"mod_line_{i} = {{}}".encode("utf-8") for i in range(15)) + b"\n"
            )
            (ck3 / "game" / "localization" / "english" / "moved_van_l_english.yml").write_bytes(
                b"\xef\xbb\xbf" + 'l_english:\n MSG_TRADE_ROUTE_TEST:0 "Route"\n'.encode("utf-8")
            )
            (ck3 / "game" / "localization" / "english" / "core_l_english.yml").write_bytes(
                b"\xef\xbb\xbf"
                + (
                    'l_english:\n'
                    ' GOOD_KEY:0 "You have [gold|E] and [ROOT.Char.GetShortUIName]"\n'
                    ' DOT_METHOD_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' PAREN_KEY:0 "[Select_CString(ROOT.Char.IsFemale,\'she\',\'he\')] won"\n'
                    ' QUOTE_KEY:0 "Hello world"\n'
                    ' DUP_KEY:0 "Unique"\n'
                    ' PIPE_KEY:0 "[gold|E] test"\n'
                    ' PIPE_BAD_FLAG_KEY:0 "[gold|E] follower"\n'
                    ' PIPE_COMPOUND_TYPO_KEY:0 "[gold|El] coins"\n'
                    ' PIPE_I_KEY:0 "[gold|i]"\n'
                    ' MISSING_SHADOW_KEY:0 "Shadowed"\n'
                    ' PAREN_SUF_KEY:0 "[GetTrait(\'brave\').GetName( ROOT.Char )|l]"\n'
                    ' INVERTED_PIPE_KEY:0 "[Select_CString(ROOT.Char.IsFemale,\'she\',\'he\')|U]"\n'
                    ' ARITY_KEY:0 "[Concept(\'gold\',\'Gold\')|E]"\n'
                    ' APOS_KEY:0 "Another"\n'
                    ' DOLLAR_KEY:0 "$GOOD_KEY$"\n'
                    ' SELF_REF_KEY:0 "Self ok"\n'
                    ' TRAIT_KEY:0 "[GetTrait(\'brave\')]"\n'
                    ' BAD_TRAIT_KEY:0 "[GetTrait(\'brave\').GetName( GetNullCharacter )]"\n'
                    ' BAD_MOD_KEY:0 "[GetModifier(\'good_mod\').GetNameWithTooltip]"\n'
                    ' BAD_SV_KEY:0 "[SCOPE.ScriptValue(\'good_sv\')|0V]"\n'
                    ' BAD_DEC_KEY:0 "[GetDecisionWithKey(\'good_decision\').GetName]"\n'
                    ' BAD_BLDG_KEY:0 "[GetBuildingType(\'good_building_1\').GetName]"\n'
                    ' BAD_TITLE_KEY:0 "[GetTitleByKey(\'h_good_empire\').GetName]"\n'
                    ' BAD_FAITH_KEY:0 "[GetFaithByKey(\'sunni\').GetName]"\n'
                    ' BAD_RITE_KEY:0 "[GetRiteByKey(\'ismaili\').GetName]"\n'
                    ' BAD_DOC_KEY:0 "[GetDoctrineType(\'doc_ok\').GetBaseName]"\n'
                    ' BAD_TENET_KEY:0 "[GetTenetType(\'tenet_ok\').GetBaseName]"\n'
                    ' BAD_GP_KEY:0 "[GetGreatProjectType(\'gp_ok\').GetName]"\n'
                    ' BAD_FOCUS_KEY:0 "[GetFocus(\'focus_ok\').GetName]"\n'
                    ' DOT_CALL_PROP_KEY:0 "[ROOT.Char.Custom(\'DE_END_PRO_S_N\')]"\n'
                    ' LOWER_CUSTOM_KEY:0 "[ROOT.Char.Custom(\'DE_END_PRO_S_N\')]"\n'
                    ' DIGIT_CALL_KEY:0 "[ROOT.Char.Custom(\'DE_END_PRO_S_N\')]"\n'
                    ' GLOSS_OK:0 "Definition"\n'
                    ' GLOSS_REF_KEY:0 "[Glossary(\'x\', \'GLOSS_OK\')]"\n'
                    ' EMPTY_KEY:0 "Must not be cleared"\n'
                    ' TAG_KEY:0 "#EMP Bold text#!"\n'
                    ' TAG_DROP_CLOSE_KEY:0 "#!towards [gold|E]"\n'
                    ' TAG_STRAY_CLOSE_KEY:0 "# Not yet implemented#!"\n'
                    ' ASYMM_KEY:0 "He said "hello world""\n'
                    ' MIX_GUIL_KEY:0 ""Hello", he said."\n'
                    ' TRUNC_KEY:0 "The #EMP [new_law.GetName]#! proposal has been approved by the assembly and enacted as law throughout the realm."\n'
                    ' DANGLE_TRUNC_KEY:0 "Along the flat of the blade someone has scrawled the words \\"I am that is.\\""\n'
                    ' NL_TRUNC_KEY:0 "Long description of an event in the hall:\\n\\n\\"Wait for my word!\\""\n'
                    ' TAIL_TRUNC_KEY:0 "[ROOT.Char.GetShortUIName] and [ROOT.Char.GetShortUIName] are standing ready right now"\n'
                    ' BRACKET_KEY:0 "[gold|E]"\n'
                    ' CURLY_KEY:0 "[GetTrait(\'brave\')]"\n'
                    ' DOT_SYNTAX_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' CONCEPT_CALL_KEY:0 "[Concept(\'gold\',\'Gold\')|E]"\n'
                    ' CUSTOM_LOC_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' TOP_CALL_KEY:0 "[Concept(\'gold\',\'Gold\')|E]"\n'
                    ' ROOT_SCOPE_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' DREF_UPPER_KEY:0 "[holding|E] [taxes|E] in Plains"\n'
                    ' DREF_SUBSTR_KEY:0 "Has a $BUILDING_TYPE|V$"\n'
                ).encode("utf-8")
            )
            no_hdr_yml = mod / "localization" / "english" / "no_header_l_english.yml"
            no_hdr_yml.write_bytes(
                b"\xef\xbb\xbf" + ' MSG_TRADE_ROUTE_TEST:0 "Rotta"\n'.encode("utf-8")
            )
            mod_yml = mod / "localization" / "english" / "core_l_english.yml"
            mod_yml.write_bytes(
                'l_english:\n'
                ' GOOD_KEY:0 "Hai [oro immaginario|E]"\n'
                ' DOT_METHOD_KEY:0 "[ROOT.Char.MetodoFake]"\n'
                ' PAREN_KEY:0 "[ROOT.Char.IsFemale,\'vinta\',\'vinto\')]"\n'
                ' QUOTE_KEY:0 "Ciao "mondo""\n'
                ' DUP_KEY:0 "Prima"\n'
                ' DUP_KEY:0 "Seconda"\n'
                ' MALFORMED_KEY "senza due punti"\n'
                ' PIPE_KEY:0 "[gold||E] prova"\n'
                ' EMPTY_PIPE_KEY:0 "[gold|] prova"\n'
                ' PIPE_BAD_FLAG_KEY:0 "[gold|s] seguace"\n'
                ' PIPE_COMPOUND_TYPO_KEY:0 "[gold|Ei] monete"\n'
                ' PAREN_SUF_KEY:0 "[GetTrait(\'brave\').GetName( ROOT.Char )l]"\n'
                ' INVERTED_PIPE_KEY:0 "[Select_CString(ROOT.Char.IsFemale,\'Lei\',\'Lui\')U|]"\n'
                ' ARITY_KEY:0 "[Concept(\'gold\')|E]"\n'
                ' APOS_KEY:0 "[Select_CString(ROOT.Char.IsFemale,\'l\\\'altra\',\'l\\\'altro\')]"\n'
                ' DOLLAR_KEY:0 "$GOOD KEY ROTTA$"\n'
                ' SELF_REF_KEY:0 "SELF_REF_KEY:0 testo doppio"\n'
                ' DREF_KEY:0 "$chiave_inesistente_xyz$"\n'
                ' DREF_UPPER_KEY:0 "$OBSOLETE_UPPER_KEY$ in Plains"\n'
                ' DREF_SUBSTR_KEY:0 "Ha un $BUILDING|V$"\n'
                ' TRAIT_KEY:0 "[GetTrait(\' brave\')]"\n'
                ' BAD_TRAIT_KEY:0 "[GetTrait(\'fake_trait_id\').GetName( GetNullCharacter )]"\n'
                ' BAD_MOD_KEY:0 "[GetModifier(\'fake_mod_id\').GetNameWithTooltip]"\n'
                ' BAD_SV_KEY:0 "[SCOPE.ScriptValue(\'fake_sv_id\')|0V]"\n'
                ' BAD_DEC_KEY:0 "[GetDecisionWithKey(\'fake_dec_id\').GetName]"\n'
                ' BAD_BLDG_KEY:0 "[GetBuildingType(\'fake_bldg_1\').GetName]"\n'
                ' BAD_TITLE_KEY:0 "[GetTitleByKey(\'e_fake_empire\').GetName]"\n'
                ' BAD_FAITH_KEY:0 "[GetFaithByKey(\'ashari\').GetName]"\n'
                ' BAD_RITE_KEY:0 "[GetRiteByKey(\'fake_rite\').GetName]"\n'
                ' BAD_DOC_KEY:0 "[GetDoctrineType(\'tenet_ok\').GetBaseName]"\n'
                ' BAD_TENET_KEY:0 "[GetTenetType(\'fake_tenet\').GetBaseName]"\n'
                ' BAD_GP_KEY:0 "[GetGreatProjectType(\'minister_project_development\').GetName]"\n'
                ' BAD_FOCUS_KEY:0 "[GetFocus(\'intrigue_family_focus\').GetName]"\n'
                ' DOT_CALL_PROP_KEY:0 "[ROOT.Char(\'DE_END_PRO_S_N\')]"\n'
                ' LOWER_CUSTOM_KEY:0 "[ROOT.Char.custom(\'DE_END_PRO_S_N\')]"\n'
                ' DIGIT_CALL_KEY:0 "[1070_target(\'DE_END_PRO_S_N\')]"\n'
                ' GLOSS_OK:0 "Definizione"\n'
                ' GLOSS_REF_KEY:0 "[Glossary(\'x\', \'GLOSS_missing\')]"\n'
                ' EMPTY_KEY:0 ""\n'
                ' MOD_ONLY_EMPTY:0 ""\n'
                ' TAG_KEY:0 "#EMP Solo apertura"\n'
                ' TAG_DROP_CLOSE_KEY:0 "verso [gold|E]"\n'
                ' TAG_STRAY_CLOSE_KEY:0 "#! Non ancora implementato#!"\n'
                ' ASYMM_KEY:0 "\\"Ciao \\"mondo\\""\n'
                ' MIX_GUIL_KEY:0 "«Ciao\\", disse."\n'
                ' TRUNC_KEY:0 "The "\n'
                ' DANGLE_TRUNC_KEY:0 "Lungo la lama piatta qualcuno ha inciso in modo disordinato le parole "\n'
                ' NL_TRUNC_KEY:0 "Lunga descrizione di un evento nella sala:\\n\\n"\n'
                ' TAIL_TRUNC_KEY:0 "[ROOT.Char.GetShortUIName] e"\n'
                ' BRACKET_KEY:0 "[[gold|E]"\n'
                ' CURLY_KEY:0 "[GetTrait(\u2018brave\u2019)]"\n'
                ' DOT_SYNTAX_KEY:0 "[ROOT..Char.GetShortUIName]"\n'
                ' CONCEPT_CALL_KEY:0 "[Concept(\'gold_missing\',\'Oro\')|E]"\n'
                ' CUSTOM_LOC_KEY:0 "[ROOT.Char.Custom(\'MissingCustomLoc\')]"\n'
                ' TOP_CALL_KEY:0 "[FakeTopFunction(\'x\')]"\n'
                ' ROOT_SCOPE_KEY:0 "[FAKE_ROOT.GetShortUIName]"\n'.encode("utf-8")
            )
            res_bad = validate_mod(ck3, mod)
            bad_cats = {item["category"] for item in res_bad["issues"]}
            bad_keys = {item["key"] for item in res_bad["issues"]}
            expected_bad_cats = {
                "missing_gui_utf8_bom",
                "gui_override_drift",
                "missing_utf8_bom",
                "missing_lang_header",
                "missing_shadowed_vanilla_key",
                "missing_custom_loc_bom",
                "malformed_custom_loc_comment",
                "duplicate_key",
                "malformed_line",
                "duplicate_moved_key",
                "empty_override",
                "self_key_in_value",
                "invalid_dollar_var",
                "invalid_dollar_key_ref",
                "unbalanced_format_tags",
                "unescaped_quotes",
                "asymmetric_or_odd_quotes",
                "truncated_override",
                "unbalanced_brackets",
                "curly_quotes_in_expr",
                "syntax_pipe_error",
                "syntax_paren_suffix",
                "unbalanced_parens_or_quotes",
                "invalid_call_arity",
                "syntax_dot_error",
                "invalid_concept",
                "invalid_concept_call",
                "invalid_custom_loc",
                "invalid_dot_method",
                "whitespace_in_id",
                "invalid_trait_id",
                "invalid_modifier_id",
                "invalid_script_value_id",
                "invalid_decision_id",
                "invalid_building_id",
                "invalid_title_id",
                "invalid_faith_id",
                "invalid_rite_id",
                "invalid_doctrine_id",
                "invalid_tenet_id",
                "invalid_great_project_id",
                "invalid_focus_id",
                "invalid_glossary_key",
                "invalid_top_call",
                "invalid_root_scope",
            }
            for exp_cat in sorted(expected_bad_cats):
                self.assertIn(exp_cat, bad_cats, msg=f"Missing synthetic coverage for {exp_cat}")
            for exp_key in (
                "EMPTY_PIPE_KEY",
                "PIPE_BAD_FLAG_KEY",
                "PIPE_COMPOUND_TYPO_KEY",
                "PAREN_SUF_KEY",
                "INVERTED_PIPE_KEY",
                "TAG_DROP_CLOSE_KEY",
                "TAG_STRAY_CLOSE_KEY",
                "DOT_CALL_PROP_KEY",
                "LOWER_CUSTOM_KEY",
                "DIGIT_CALL_KEY",
                "DREF_UPPER_KEY",
                "DREF_SUBSTR_KEY",
                "MOD_ONLY_EMPTY",
                "MIX_GUIL_KEY",
                "TRUNC_KEY",
                "DANGLE_TRUNC_KEY",
                "NL_TRUNC_KEY",
                "TAIL_TRUNC_KEY",
            ):
                self.assertIn(exp_key, bad_keys, msg=f"Missing synthetic key trigger for {exp_key}")

            (mod / "gui" / "test_bom.gui").write_bytes(b"\xef\xbb\xbfwindow = {}\n")
            (mod / "gui" / "test_drift.gui").write_bytes(
                b"\n".join(f"line_{i} = {{}}".encode("utf-8") for i in range(15)) + b"\n"
            )
            mod_cl.write_bytes(b"\xef\xbb\xbf# clean separator\nDE_CL_OK = {}\n")
            no_hdr_yml.unlink()
            (mod / "localization" / "english" / "moved_van_l_english.yml").write_bytes(
                b"\xef\xbb\xbf" + 'l_english:\n MSG_TRADE_ROUTE_TEST:0 "Rotta"\n'.encode("utf-8")
            )
            mod_yml.write_bytes(
                b"\xef\xbb\xbf"
                + (
                    'l_english:\n'
                    ' GOOD_KEY:0 "Hai [Concept(\'gold\', \'oro\')|E] e [ROOT.Char.GetShortUIName]"\n'
                    ' DOT_METHOD_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' PAREN_KEY:0 "[Select_CString(ROOT.Char.IsFemale,\'vinta\',\'vinto\')]"\n'
                    ' QUOTE_KEY:0 "Ciao \\"mondo\\""\n'
                    ' DUP_KEY:0 "Unica"\n'
                    ' PIPE_KEY:0 "[gold|E] prova"\n'
                    ' EMPTY_PIPE_KEY:0 "[gold|E] prova"\n'
                    ' PIPE_BAD_FLAG_KEY:0 "[gold|E] seguace"\n'
                    ' PIPE_COMPOUND_TYPO_KEY:0 "[gold|El] monete"\n'
                    ' PAREN_SUF_KEY:0 "[GetTrait(\'brave\').GetName( ROOT.Char )|l]"\n'
                    ' INVERTED_PIPE_KEY:0 "[Select_CString(ROOT.Char.IsFemale,\'Lei\',\'Lui\')|U]"\n'
                    ' ARITY_KEY:0 "[Concept(\'gold\',\'Oro\')|E]"\n'
                    ' APOS_KEY:0 "l\'[Select_CString(ROOT.Char.IsFemale,\'altra\',\'altro\')]"\n'
                    ' DOLLAR_KEY:0 "$GOOD_KEY$"\n'
                    ' SELF_REF_KEY:0 "Sicuro"\n'
                    ' DREF_KEY:0 "$GOOD_KEY$"\n'
                    ' DREF_UPPER_KEY:0 "[holding|E] [taxes|E] nelle Pianure"\n'
                    ' DREF_SUBSTR_KEY:0 "Ha un $BUILDING_TYPE|V$"\n'
                    ' TRAIT_KEY:0 "[GetTrait(\'brave\')]"\n'
                    ' BAD_TRAIT_KEY:0 "[GetTrait(\'brave\').GetName( GetNullCharacter )]"\n'
                    ' BAD_MOD_KEY:0 "[GetModifier(\'good_mod\').GetNameWithTooltip]"\n'
                    ' BAD_SV_KEY:0 "[SCOPE.ScriptValue(\'good_sv\')|0V]"\n'
                    ' BAD_DEC_KEY:0 "[GetDecisionWithKey(\'good_decision\').GetName]"\n'
                    ' BAD_BLDG_KEY:0 "[GetBuildingType(\'good_building_1\').GetName]"\n'
                    ' BAD_TITLE_KEY:0 "[GetTitleByKey(\'h_good_empire\').GetName]"\n'
                    ' BAD_FAITH_KEY:0 "[GetFaithByKey(\'sunni\').GetName]"\n'
                    ' BAD_RITE_KEY:0 "[GetRiteByKey(\'ismaili\').GetName]"\n'
                    ' BAD_DOC_KEY:0 "[GetDoctrineType(\'doc_ok\').GetBaseName]"\n'
                    ' BAD_TENET_KEY:0 "[GetTenetType(\'tenet_ok\').GetBaseName]"\n'
                    ' BAD_GP_KEY:0 "[GetGreatProjectType(\'gp_ok\').GetName]"\n'
                    ' BAD_FOCUS_KEY:0 "[GetFocus(\'focus_ok\').GetName]"\n'
                    ' DOT_CALL_PROP_KEY:0 "[ROOT.Char.Custom(\'DE_END_PRO_S_N\')]"\n'
                    ' LOWER_CUSTOM_KEY:0 "[ROOT.Char.Custom(\'DE_END_PRO_S_N\')]"\n'
                    ' DIGIT_CALL_KEY:0 "[ROOT.Char.Custom(\'DE_END_PRO_S_N\')]"\n'
                    ' GLOSS_OK:0 "Definizione"\n'
                    ' GLOSS_REF_KEY:0 "[Glossary(\'x\', \'GLOSS_OK\')]"\n'
                    ' EMPTY_KEY:0 "Testo tradotto"\n'
                    ' SUPPRESS:0 ""\n'
                    ' CustomLoc_test:0 ""\n'
                    ' TAG_KEY:0 "#EMP Grassetto#!"\n'
                    ' TAG_DROP_CLOSE_KEY:0 "#!verso [gold|E]"\n'
                    ' TAG_STRAY_CLOSE_KEY:0 "# Non ancora implementato#!"\n'
                    ' ASYMM_KEY:0 "Lui disse \\"ciao mondo\\""\n'
                    ' MIX_GUIL_KEY:0 "«Ciao», disse."\n'
                    ' TRUNC_KEY:0 "La proposta #EMP [new_law.GetName]#! è stata approvata dall\'assemblea e promulgata come legge in tutto il regno."\n'
                    ' DANGLE_TRUNC_KEY:0 "Lungo la lama piatta qualcuno ha inciso in modo disordinato le parole \\"I am that is.\\""\n'
                    ' NL_TRUNC_KEY:0 "Lunga descrizione di un evento nella sala:\\n\\n«Attendi la mia parola!»"\n'
                    ' TAIL_TRUNC_KEY:0 "[ROOT.Char.GetShortUIName] e [ROOT.Char.GetShortUIName] sono pronti adesso"\n'
                    ' BRACKET_KEY:0 "[gold|E]"\n'
                    ' CURLY_KEY:0 "[GetTrait(\'brave\')]"\n'
                    ' DOT_SYNTAX_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' CONCEPT_CALL_KEY:0 "[Concept(\'gold\',\'Oro\')|E]"\n'
                    ' CUSTOM_LOC_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' TOP_CALL_KEY:0 "[Concept(\'gold\',\'Oro\')|E]"\n'
                    ' ROOT_SCOPE_KEY:0 "[ROOT.Char.GetShortUIName]"\n'
                    ' PIPE_I_KEY:0 "[gold|i]"\n'
                    ' MISSING_SHADOW_KEY:0 "Oscurata ripristinata"\n'
                ).encode("utf-8")
            )
            res_ok = validate_mod(ck3, mod)
            self.assertEqual(res_ok["total_issues"], 0, msg=str(res_ok["issues"]))
            self.assertEqual(res_ok["gui_issues"], 0)

        live_ck3 = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III")
        live_mod = Path(r"C:\Users\nemex\OneDrive\Documenti\Paradox Interactive\Crusader Kings III\mod\mod_converted")
        if not (live_ck3.exists() and live_mod.exists()):
            self.skipTest("Live CK3 / mod_converted directory absent")
        live_res = validate_mod(live_ck3, live_mod)
        self.assertEqual(live_res["total_issues"], 0, msg=str(live_res["issues"][:5]))
        self.assertEqual(live_res["gui_issues"], 0)


if __name__ == "__main__":
    unittest.main()
