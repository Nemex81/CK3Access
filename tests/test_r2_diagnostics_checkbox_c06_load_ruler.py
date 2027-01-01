# -*- coding: UTF-8 -*-
"""Tests for Lotto R2 (PT-CK3-NG-R2): multi-machine diagnostics, checkboxes, C-06, load_ruler_window."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
NEXTGEN_ROOT = TESTS_ROOT.parent
ADDON_ROOT = NEXTGEN_ROOT / "addon"
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.diagnostics_session import DiagnosticSessionManager  # noqa: E402
from appModules.ck3_core.help_catalog import build_context_help_entries  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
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
from appModules.ck3_core.tactical_map import WorldCameraSnapshot  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeSpeechSink  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402


class _MutableFakeProvider:
    def __init__(self, snapshot: UISnapshot, meta: dict[str, object] | None = None) -> None:
        self.snapshot = snapshot
        self.tooltip = ""
        self.meta: dict[str, object] = dict(meta or {})

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        del include_labels, hud_mode
        return self.snapshot

    def read_tooltip_only(self) -> str:
        return self.tooltip

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return out_dir

    def last_status(self) -> ProviderStatus:
        return self.snapshot.status

    def last_hwnd(self) -> int:
        return self.snapshot.hwnd

    def last_viewport(self) -> tuple[int, int]:
        return (self.snapshot.viewport_w, self.snapshot.viewport_h)

    def get_diagnostic_metadata(self) -> dict[str, object]:
        return dict(self.meta)

    def close(self) -> None:
        pass


class _FakeWorldReader:
    def __init__(self, states: list[WorldCameraSnapshot], moving: list[bool] | None = None) -> None:
        self._states = list(states)
        self._moving = list(moving or [False])

    def read_camera_province(self) -> WorldCameraSnapshot:
        if len(self._states) > 1:
            return self._states.pop(0)
        return self._states[0]

    def is_camera_moving(self) -> bool:
        if len(self._moving) > 1:
            return bool(self._moving.pop(0))
        return bool(self._moving[0]) if self._moving else False


class R2DiagnosticsCheckboxC06LoadRulerTests(unittest.TestCase):
    def test_r21_machine_metadata_dynamic_drive_and_indices_and_note(self) -> None:
        _schema, be, _vts, _gui_mgr, _main_root, _mk_w, _mk_gfx, _mk_tt_obj, _mk_dh, _link, _extra = _build_v150_ram_rig()
        be.exe_path = ""
        prov = PdxGuiMemoryProvider(backend=be, schema_path=DEFAULT_SCHEMA_PATH, hwnd_getter=lambda: 0)
        try:
            meta_before = prov.get_diagnostic_metadata()
            self.assertTrue(bool(meta_before.get("machine_name")))
            self.assertIn("os_version", meta_before)
            self.assertIn("cpu_arch", meta_before)
            self.assertIn("nvda_version", meta_before)
            self.assertEqual(meta_before["ck3_install_drive"], "")

            # Simulate ck3.exe attaching later on D: with \\?\ prefix
            be.exe_path = r"\\?\D:\SteamLibrary\steamapps\common\Crusader Kings III\binaries\ck3.exe"
            meta_after = prov.get_diagnostic_metadata()
            self.assertEqual(meta_after["ck3_install_drive"], "D:")

            # UNC path must never leak server or share names
            self.assertEqual(prov._extract_drive_letter(r"\\?\UNC\fileserver\share\ck3.exe"), "")
        finally:
            prov.close()

        snap = UISnapshot(status=ProviderStatus.READY, pid=1111, viewport_w=1920, viewport_h=1080)
        fake_prov = _MutableFakeProvider(
            snap,
            meta={
                "game_version": "1.21.2 (Florin)",
                "schema_version": 4,
                "machine_name": "nemexMaster",
                "os_version": "Windows-11-SP0",
                "cpu_arch": "AMD64",
                "nvda_version": "2026.1",
                "ck3_install_drive": "C:",
            },
        )
        ctrl = AccessibilityController(fake_prov, FakeExecutor(), SpeechPipeline(FakeSpeechSink()))
        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            self.assertEqual(res.capture_status, "completa")
            cap_json = json.loads(Path(res.file_path).read_text(encoding="utf-8"))
            self.assertEqual(cap_json["meta"]["env_meta"]["machine_name"], "nemexMaster")
            self.assertEqual(cap_json["meta"]["env_meta"]["ck3_install_drive"], "C:")

            idx_json = json.loads((Path(res.session_dir) / "indice_sessione.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_json["machine_name"], "nemexMaster")
            self.assertEqual(idx_json["nvda_version"], "2026.1")
            self.assertEqual(idx_json["ck3_install_drive"], "C:")

            idx_md = (Path(res.session_dir) / "indice_sessione.md").read_text(encoding="utf-8")
            self.assertIn("- **Macchina**: nemexMaster", idx_md)
            self.assertIn("- **Versione NVDA**: 2026.1", idx_md)
            self.assertIn("- **Unità Installazione CK3**: C:", idx_md)
            for forbidden_arrow in ("->", "<-", "\u2192", "\u2190"):
                self.assertNotIn(forbidden_arrow, idx_md)

            fake_prov.meta["machine_name"] = "nemexMaster-Updated"
            e2e_note = ctrl.attach_diagnostic_note("Verifica end-to-end controller", seq=res.seq)
            self.assertTrue(e2e_note.ok)
            e2e_json = json.loads(Path(e2e_note.file_path).read_text(encoding="utf-8"))
            self.assertEqual(e2e_json["meta"]["note"], "Verifica end-to-end controller")
            self.assertEqual(e2e_json["meta"]["env_meta"]["machine_name"], "nemexMaster")

        # Verify attach_note backfills missing env_meta cleanly and resets on PID change
        clock = [datetime(2026, 12, 15, 15, 30, 0, tzinfo=timezone(timedelta(hours=1)))]
        mgr = DiagnosticSessionManager(now_fn=lambda: clock[0])
        with tempfile.TemporaryDirectory() as tmp2:
            snap_p1 = UISnapshot(status=ProviderStatus.READY, pid=2222, viewport_w=1920, viewport_h=1080)
            res1 = mgr.save_capture(base_dir=tmp2, full_snapshot=snap_p1, focus_state={}, live_tooltip="", env_meta={})
            note_res = mgr.attach_note(
                "Nota su portatile",
                seq=res1.seq,
                env_meta={
                    "machine_name": "MSI-Laptop",
                    "os_version": "Windows-11",
                    "cpu_arch": "AMD64",
                    "nvda_version": "2026.1",
                    "ck3_install_drive": "E:",
                },
            )
            self.assertTrue(note_res.ok)
            updated_json = json.loads(Path(note_res.file_path).read_text(encoding="utf-8"))
            self.assertEqual(updated_json["meta"]["env_meta"]["machine_name"], "MSI-Laptop")
            self.assertEqual(updated_json["meta"]["env_meta"]["ck3_install_drive"], "E:")
            idx_json_2 = json.loads((Path(res1.session_dir) / "indice_sessione.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_json_2["machine_name"], "MSI-Laptop")

            # New PID resets _session_env_meta
            snap_p2 = UISnapshot(status=ProviderStatus.READY, pid=3333, viewport_w=1920, viewport_h=1080)
            res2 = mgr.save_capture(base_dir=tmp2, full_snapshot=snap_p2, focus_state={}, live_tooltip="", env_meta={})
            idx_json_new = json.loads((Path(res2.session_dir) / "indice_sessione.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_json_new["machine_name"], "")

    def test_r22_checkbox_gframe2_depth5_and_c06_toggle_priority_and_dom_swap(self) -> None:
        schema, be, vts, gui_mgr, main_root, mk_w, mk_gfx, _mk_tt_obj, _mk_dh, link, _extra = _build_v150_ram_rig()
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, size=0x360)
        dlg = mk_w("CPdxGuiWidget", "marriage_interaction_window", x=10, y=10, w=600, h=600, size=0x360)
        grp = mk_w("CPdxGuiButtonGroup", "nested_cb_group", x=20, y=20, w=200, h=30, size=0x900)
        # Nest 5 levels deep inside CPdxGuiButtonGroup
        d1 = mk_w("CPdxGuiWidget", "d1", x=20, y=20, w=30, h=30, size=0x360)
        d2 = mk_w("CPdxGuiWidget", "d2", x=20, y=20, w=30, h=30, size=0x360)
        d3 = mk_w("CPdxGuiWidget", "d3", x=20, y=20, w=30, h=30, size=0x360)
        d4 = mk_w("CPdxGuiWidget", "d4", x=20, y=20, w=30, h=30, size=0x360)
        chk_gfx_vt = vts["CPdxGuiGfxTypeCheckButton"]
        g_on = mk_gfx(chk_gfx_vt, gframe=2)
        g_off = mk_gfx(chk_gfx_vt, gframe=1)

        cb_gframe2 = mk_w("CPdxGuiCheckButton", "cb_gframe2", x=20, y=20, w=30, h=30, size=0x920, gfx_ptr=g_on)
        cb_off = mk_w("CPdxGuiCheckButton", "cb_off", x=20, y=60, w=30, h=30, size=0x920, gfx_ptr=g_off)
        cb_bool = mk_w("CPdxGuiCheckButton", "cb_bool", x=20, y=100, w=30, h=30, size=0x920, gfx_ptr=g_off)
        cb_off_off = int(schema["control_offsets"]["checkbutton_checked_bool"], 16)
        be._mem[cb_bool][cb_off_off] = 1

        link(cb_gframe2, [])
        link(d4, [cb_gframe2])
        link(d3, [d4])
        link(d2, [d3])
        link(d1, [d2])
        link(grp, [d1])
        link(dlg, [grp, cb_off, cb_bool])
        link(win_layer, [dlg])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, schema_path=DEFAULT_SCHEMA_PATH, hwnd_getter=lambda: 0)
        try:
            # read_snapshot initializes attach/vtable resolution and walks full tree end-to-end
            snap_ram = prov.read_snapshot(include_labels=True)
            scr_ram = snap_ram.find_screen("marriage_interaction_window")
            assert scr_ram is not None
            grp_node = next(it for it in scr_ram.all_items if it.widget_id == grp)
            off_node = next(it for it in scr_ram.all_items if it.widget_id == cb_off)
            bool_node = next(it for it in scr_ram.all_items if it.widget_id == cb_bool)
            self.assertEqual(grp_node.kind, WidgetKind.TOGGLE)
            self.assertTrue(grp_node.selected)
            self.assertFalse(off_node.selected)
            self.assertTrue(bool_node.selected)

            # Direct _read_button_selected with CPdxGuiGfxTypeCheckButton + gframe=2 vs 1
            wb_on, cls_on = prov._read_widget(cb_gframe2, 0x920)
            wb_off, cls_off = prov._read_widget(cb_off, 0x920)
            wb_b, cls_b = prov._read_widget(cb_bool, 0x920)
            assert wb_on is not None and wb_off is not None and wb_b is not None
            self.assertTrue(prov._read_button_selected(wb_on, "", cls=cls_on))
            self.assertFalse(prov._read_button_selected(wb_off, "", cls=cls_off))
            self.assertTrue(prov._read_button_selected(wb_b, "", cls=cls_b))

            has_cb, is_checked, is_radio = prov._inspect_button_group_checkbox(grp)
            self.assertTrue(has_cb)
            self.assertTrue(is_checked)
            self.assertFalse(is_radio)
        finally:
            prov.close()

        # Verify C-06 toggle priority even when summary_text changes + DOM swap (different widget_id)
        t_before = WidgetNode(
            widget_id=501,
            name="",
            class_name="CPdxGuiButtonGroup",
            kind=WidgetKind.TOGGLE,
            label="Modalità Ironman",
            zone_key="options",
            enabled=True,
            selected=False,
            client_point=ScreenPoint(100, 100),
            path="/frontend_bookmarks/buttons/CPdxGuiButtonGroup",
        )
        t_other = WidgetNode(
            widget_id=500,
            name="btn_other",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Altra opzione",
            zone_key="options",
            enabled=True,
            client_point=ScreenPoint(100, 140),
        )
        scr1 = ScreenDialog(
            dialog_id=10,
            screen_key="frontend_bookmarks",
            title="Segnalibri",
            is_modal=False,
            zones=(ScreenZone("options", "Opzioni", (t_before,)),),
            summary_text="Ironman disattivato",
        )
        t_after_swapped = WidgetNode(
            widget_id=999,
            name="",
            class_name="CPdxGuiButtonGroup",
            kind=WidgetKind.TOGGLE,
            label="Modalità Ironman",
            zone_key="options",
            enabled=True,
            selected=True,
            client_point=ScreenPoint(100, 100),
            path="/frontend_bookmarks/buttons/CPdxGuiButtonGroup",
        )
        scr2 = ScreenDialog(
            dialog_id=10,
            screen_key="frontend_bookmarks",
            title="Segnalibri",
            is_modal=False,
            zones=(ScreenZone("options", "Opzioni", (t_other, t_after_swapped)),),
            summary_text="Ironman attivo",
        )
        now_ms = [1000]
        snap1 = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr1,))
        snap2 = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr2,))

        fp = _MutableFakeProvider(snap1)
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(fp, FakeExecutor(), SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()
        sink.speeches.clear()

        self.assertTrue(ctrl.dispatch_action("activate"))
        fp.snapshot = snap2
        now_ms[0] = 1150
        ctrl.poll_once()

        self.assertTrue(any("Modalità Ironman" in txt and "attivato" in txt for txt, _ in sink.speeches), sink.speeches)
        # Cursor updated to swapped widget index 1
        self.assertEqual(ctrl._cursor_by_screen["frontend_bookmarks"], (0, 1))

        # Verify timeout logs toggle_unchanged when toggle never flips
        fp2 = _MutableFakeProvider(snap1)
        sink2 = FakeSpeechSink()
        now2 = [2000]
        ctrl2 = AccessibilityController(fp2, FakeExecutor(), SpeechPipeline(sink2), clock_ms=lambda: now2[0])
        ctrl2.poll_once()
        ctrl2.dispatch_action("activate")
        now2[0] = 4000
        ctrl2.poll_once()
        evs = ctrl2._diagnostics.recent_events()
        self.assertTrue(any(e["kind"] == "c06_timeout" and "toggle_unchanged" in e["detail"] for e in evs))

        # Shared template name ('track_checkbox') with index shift and path change picks matching label
        tb1 = WidgetNode(601, "track_checkbox", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Mostra titoli", zone_key="opts", enabled=True, selected=False, client_point=ScreenPoint(50, 50), path="/w/item[0]/track_checkbox")
        tb2 = WidgetNode(602, "track_checkbox", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Mostra vassalli", zone_key="opts", enabled=True, selected=False, client_point=ScreenPoint(50, 90), path="/w/item[1]/track_checkbox")
        tb1_new = WidgetNode(701, "track_checkbox", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Mostra titoli", zone_key="opts", enabled=True, selected=False, client_point=ScreenPoint(50, 50), path="/w/item[0]/track_checkbox")
        tb2_new = WidgetNode(702, "track_checkbox", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Mostra vassalli", zone_key="opts", enabled=True, selected=True, client_point=ScreenPoint(50, 130), path="/w/item[2]/track_checkbox")
        s_t1 = ScreenDialog(21, "test_win", "Test", False, zones=(ScreenZone("opts", "Opzioni", (tb1, tb2)),))
        s_t2 = ScreenDialog(21, "test_win", "Test", False, zones=(ScreenZone("opts", "Opzioni", (tb1_new, t_other, tb2_new)),))
        now_t = [3000]
        fp_t = _MutableFakeProvider(UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(s_t1,)))
        sink_t = FakeSpeechSink()
        ctrl_t = AccessibilityController(fp_t, FakeExecutor(), SpeechPipeline(sink_t), clock_ms=lambda: now_t[0])
        ctrl_t.poll_once()
        ctrl_t.dispatch_action("next_item")
        sink_t.speeches.clear()
        self.assertTrue(ctrl_t.dispatch_action("activate"))
        fp_t.snapshot = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(s_t2,))
        now_t[0] = 3200
        ctrl_t.poll_once()
        self.assertEqual(ctrl_t._cursor_by_screen["test_win"], (0, 2))
        self.assertTrue(any("Mostra vassalli" in txt and "attivato" in txt for txt, _ in sink_t.speeches), sink_t.speeches)

    def test_r23_trade_expand_collapse_without_delete_false_positive_and_camera_already_centered(self) -> None:
        # Part A: trade_window "Le tue partecipazioni" expand (+3) and collapse (-3)
        btn_part = WidgetNode(
            widget_id=701,
            name="",
            class_name="CPdxGuiButtonGroup",
            kind=WidgetKind.BUTTON_GROUP,
            label="Le tue partecipazioni",
            zone_key="routes_and_markets",
            enabled=True,
            client_point=ScreenPoint(400, 600),
        )
        btn_rm = WidgetNode(
            widget_id=702,
            name="remove_btn",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Rimuovi",
            zone_key="routes_and_markets",
            enabled=True,
            client_point=ScreenPoint(420, 650),
        )
        extras = tuple(
            WidgetNode(800 + i, f"extra_{i}", "CPdxGuiPushButton", WidgetKind.BUTTON, f"Partecipazione {i}", zone_key="routes_and_markets")
            for i in range(3)
        )
        scr_base = ScreenDialog(
            dialog_id=20,
            screen_key="trade_window",
            title="Commercio",
            is_modal=False,
            zones=(ScreenZone("routes_and_markets", "Rotte e Mercati", (btn_part, btn_rm)),),
            summary_text="Commercio; Rotte commerciali",
        )
        scr_exp = ScreenDialog(
            dialog_id=20,
            screen_key="trade_window",
            title="Commercio",
            is_modal=False,
            zones=(ScreenZone("routes_and_markets", "Rotte e Mercati", (btn_part, btn_rm) + extras),),
            summary_text="Commercio; Rotte commerciali",
        )
        scr_deleted = ScreenDialog(
            dialog_id=20,
            screen_key="trade_window",
            title="Commercio",
            is_modal=False,
            zones=(ScreenZone("routes_and_markets", "Rotte e Mercati", (btn_part,)),),
            summary_text="Commercio; Rotte commerciali",
        )

        now_ms = [1000]
        fp = _MutableFakeProvider(UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr_base,)))
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(fp, FakeExecutor(), SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()
        sink.speeches.clear()

        # Expand 2 verso 5 (+3)
        self.assertTrue(ctrl.dispatch_action("activate"))
        fp.snapshot = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr_exp,))
        now_ms[0] = 1150
        ctrl.poll_once()
        self.assertTrue(any("espanso, 3 voci aggiunte" in txt for txt, _ in sink.speeches), sink.speeches)

        # Collapse 5 verso 2 (-3)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        fp.snapshot = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr_base,))
        now_ms[0] = 1400
        ctrl.poll_once()
        self.assertTrue(any("compresso, 3 voci nascoste" in txt for txt, _ in sink.speeches), sink.speeches)

        # Activate "Rimuovi" (702) which removes itself from DOM: must NOT announce "compresso"
        ctrl.dispatch_action("next_item")
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        fp.snapshot = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr_deleted,))
        now_ms[0] = 1700
        ctrl.poll_once()
        self.assertFalse(any("compresso" in txt for txt, _ in sink.speeches), sink.speeches)

        # Part B: holding_view camera already centered on Cagliari
        btn_pan = WidgetNode(
            widget_id=901,
            name="button_go_to",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Centra visuale sulla mappa",
            zone_key="county_actions",
            enabled=True,
            client_point=ScreenPoint(200, 200),
        )
        scr_hold = ScreenDialog(
            dialog_id=30,
            screen_key="holding_view",
            title="Vista Contea e Dominio",
            is_modal=False,
            zones=(ScreenZone("county_actions", "Azioni Contea", (btn_pan,)),),
            summary_text="Giudicazione di Cagliari, Opinione popolare -10, Cagliari, Tasse +1.70",
        )
        cam_cagliari = WorldCameraSnapshot(
            in_game=True,
            province_id=2653,
            province_key="CAGLIARI",
            title_id=2561,
            title_tier=1,
            cam_x=1000.0,
            cam_z=500.0,
            zoom_dist=250.0,
            is_camera_moving=False,
        )
        cam_paris = WorldCameraSnapshot(
            in_game=True,
            province_id=100,
            province_key="ILE_DE_FRANCE",
            title_id=90,
            title_tier=1,
            cam_x=1000.0,
            cam_z=500.0,
            zoom_dist=250.0,
            is_camera_moving=False,
        )
        atlas = MapAtlas()
        now_cam = [5000]
        fp_cam = _MutableFakeProvider(UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr_hold,)))
        wr = _FakeWorldReader([cam_cagliari])
        sink_cam = FakeSpeechSink()
        ctrl_cam = AccessibilityController(
            fp_cam,
            FakeExecutor(),
            SpeechPipeline(sink_cam),
            map_atlas=atlas,
            world_reader=wr,
            clock_ms=lambda: now_cam[0],
        )
        ctrl_cam.poll_once()
        sink_cam.speeches.clear()
        self.assertTrue(ctrl_cam.dispatch_action("activate"))
        # Simulate holding_view closing while camera_pan resolves to still work via before_summary
        fp_cam.snapshot = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=())
        now_cam[0] = 6000
        ctrl_cam.poll_once()
        self.assertTrue(any("Visuale già centrata su" in txt and "Cagliari" in txt for txt, _ in sink_cam.speeches), sink_cam.speeches)
        cmds = ctrl_cam._diagnostics.recent_commands()
        self.assertEqual(cmds[-1]["outcome"], "verificato_ok")

        # When camera is on a different province and did not move expect verificato_fallito
        fp_cam.snapshot = UISnapshot(ProviderStatus.READY, 100, 1920, 1080, screens=(scr_hold,))
        ctrl_cam.poll_once()
        wr._states = [cam_paris]
        sink_cam.speeches.clear()
        self.assertTrue(ctrl_cam.dispatch_action("activate"))
        now_cam[0] = 7000
        ctrl_cam.poll_once()
        self.assertTrue(any("La visuale non si è spostata." in txt for txt, _ in sink_cam.speeches), sink_cam.speeches)
        cmds_fail = ctrl_cam._diagnostics.recent_commands()
        self.assertEqual(cmds_fail[-1]["outcome"], "verificato_fallito")

    def test_r24_load_ruler_window_filters_backdrop_formats_points_and_routes_dropdown(self) -> None:
        raw_nodes = (
            RawNode(
                widget_id=1,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                enabled=True,
                interactive=True,
                width=3840.0,
                height=2160.0,
                path="/confirmation/load_ruler_window/CPdxGuiPushButton",
            ),
            RawNode(
                widget_id=2,
                name="header_text",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Carica Governate",
                enabled=True,
                interactive=False,
                path="/confirmation/load_ruler_window/CPdxGuiWidget/header/header_text",
            ),
            RawNode(
                widget_id=3,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Th1, 399, /, 400, Punti Personalizzazione",
                enabled=True,
                interactive=True,
                path="/confirmation/load_ruler_window/CPdxGuiScrollArea/CPdxGuiPushButton",
            ),
            RawNode(
                widget_id=4,
                name="load_options_dropdown",
                class_name="CPdxGuiDropdown",
                kind=WidgetKind.DROPDOWN,
                label="Sostituisci e Carica",
                enabled=True,
                interactive=True,
                path="/confirmation/load_ruler_window/character_info/footer/load_options_dropdown",
            ),
            RawNode(
                widget_id=40,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Voce menu tendina aperto",
                enabled=True,
                interactive=True,
                is_dropdown_option=True,
                path="/confirmation/load_ruler_window/character_info/footer/load_options_dropdown/list/item",
            ),
            RawNode(
                widget_id=5,
                name="load_button",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Carica",
                enabled=True,
                interactive=True,
                path="/confirmation/load_ruler_window/character_info/footer/load_button",
            ),
            RawNode(
                widget_id=6,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Indietro",
                enabled=True,
                interactive=True,
                path="/confirmation/load_ruler_window/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiPushButton",
            ),
        )
        rc = RawContainer(501, "confirmation", "load_ruler_window", raw_nodes)
        screens, _vb, _hs = classify_containers([rc], include_labels=True)
        scr = next(s for s in screens if s.screen_key == "load_ruler_window")
        self.assertEqual(scr.summary_text, "Carica Sovrano Personalizzato, 1 salvataggio")

        z_map = {z.key: z for z in scr.zones}
        saved_lbls = [it.label for it in z_map["saved_rulers"].items]
        self.assertEqual(saved_lbls, ["Th1, 399 su 400 Punti Personalizzazione"])
        act_names = [it.name for it in z_map["load_actions"].items]
        self.assertIn("load_options_dropdown", act_names)
        self.assertIn("load_button", act_names)

        _, help_entries = build_context_help_entries(scr)
        joined_help = "\n".join(e.format_speech() for e in help_entries)
        self.assertIn("nome del file salvato", joined_help)

    def test_r2_ast_purity_and_bom_crlf_hygiene(self) -> None:
        forbidden = ("ctypes", "win32", "wx", "api", "ui", "speech", "gui", "versioninfo")
        core_dir = ADDON_ROOT / "appModules" / "ck3_core"
        for py in core_dir.rglob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for al in node.names:
                        top = al.name.split(".")[0].lower()
                        self.assertFalse(top in forbidden or top.startswith("win32") or top.startswith("nvda"), f"{py}: {al.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0].lower()
                    self.assertFalse(top in forbidden or top.startswith("win32") or top.startswith("nvda"), f"{py}: {node.module}")

        touched_files = (
            ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_reader.py",
            core_dir / "diagnostics_session.py",
            core_dir / "models.py",
            core_dir / "controller.py",
            core_dir / "activities_and_dlc_classifier.py",
            core_dir / "help_catalog.py",
            REPO_ROOT / "docs" / "piani" / "completati" / "PIANO_CK3_NEXTGEN_R2_DIAGNOSTICA_CHECKBOX_C06_LOADRULER.md",
            Path(__file__).resolve(),
        )
        for fp in touched_files:
            raw = fp.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM present in {fp}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Lone LF present in {fp}")
            if fp.suffix == ".md":
                txt = raw.decode("utf-8")
                for arrow in ("->", "<-", "\u2192", "\u2190", "\u2194"):
                    self.assertNotIn(arrow, txt, f"Arrow {arrow} in {fp}")


if __name__ == "__main__":
    unittest.main()
