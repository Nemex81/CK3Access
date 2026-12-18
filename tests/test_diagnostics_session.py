# -*- coding: UTF-8 -*-
"""Tests for resilient multi-session diagnostic capture, dual-track history, and note attachment."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.diagnostics_session import (  # noqa: E402
    MAX_NOTE_LENGTH,
    DiagnosticSessionManager,
)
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
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeSpeechSink  # noqa: E402


class _DiagnosticFakeProvider:
    def __init__(
        self,
        snap_interactive: UISnapshot,
        snap_full: UISnapshot,
        tooltip: str = "",
        raw_containers: tuple[RawContainer, ...] = (),
        *,
        fail_full_with: Exception | None = None,
        raw_seq_on_full: int | None = None,
    ) -> None:
        self.snap_interactive = snap_interactive
        self.snap_full = snap_full
        self.tooltip = tooltip
        self._raw = raw_containers
        self.fail_full_with = fail_full_with
        self.raw_seq = 1
        self.raw_seq_on_full = raw_seq_on_full

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        del hud_mode
        if include_labels:
            if self.raw_seq_on_full is not None:
                self.raw_seq = self.raw_seq_on_full
            if self.fail_full_with is not None:
                raise self.fail_full_with
            return self.snap_full
        return self.snap_interactive

    def read_tooltip_only(self) -> str:
        return self.tooltip

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return out_dir

    def last_status(self) -> ProviderStatus:
        return self.snap_interactive.status

    def last_hwnd(self) -> int:
        return self.snap_interactive.hwnd

    def last_viewport(self) -> tuple[int, int]:
        return (self.snap_interactive.viewport_w, self.snap_interactive.viewport_h)

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        return self._raw

    def get_diagnostic_metadata(self) -> dict[str, object]:
        return {
            "game_version": "1.21.1.1 (Florin)",
            "schema_version": 4,
            "titus_rev": "test-rev",
            "raw_containers_seq": self.raw_seq,
            "raw_containers_age_ms": 12,
        }

    def close(self) -> None:
        pass


class TestDiagnosticsSession(unittest.TestCase):
    def test_lazy_creation_sequential_files_and_pid_rollover(self) -> None:
        tz = timezone(timedelta(hours=1))
        fixed_now = datetime(2026, 11, 25, 18, 15, 0, tzinfo=tz)

        with tempfile.TemporaryDirectory() as tmp:
            mgr = DiagnosticSessionManager(addon_version="1.0.1", now_fn=lambda: fixed_now)
            self.assertFalse((Path(tmp) / "sessioni").exists())

            item1 = WidgetNode(1, "btn_save", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salva Partita", client_point=ScreenPoint(100, 100), width=120, height=40)
            scr1 = ScreenDialog(10, "save_game_window", "Salva Partita", True, (ScreenZone("primary", "Azioni", (item1,)),))
            snap_p1 = UISnapshot(ProviderStatus.READY, pid=1000, viewport_w=1920, viewport_h=1080, screens=(scr1,))

            r1 = mgr.save_capture(base_dir=tmp, full_snapshot=snap_p1, focus_state={"active_screen_key": "save_game_window", "screen_title": "Salva Partita", "zone_title": "Azioni", "item_label": "Salva Partita"}, live_tooltip="Salva su disco")
            r2 = mgr.save_capture(base_dir=tmp, full_snapshot=snap_p1, focus_state={"active_screen_key": "save_game_window", "screen_title": "Salva Partita", "zone_title": "Azioni", "item_label": "Salva Partita"}, live_tooltip="")
            r3 = mgr.save_capture(base_dir=tmp, full_snapshot=snap_p1, focus_state={"active_screen_key": "marriage_interaction_window", "screen_title": "Organizza Matrimonio", "zone_title": "Candidati", "item_label": "Principessa Hildegard"}, live_tooltip="")

            self.assertEqual(r1.session_dir, r2.session_dir)
            self.assertEqual(r2.session_dir, r3.session_dir)
            self.assertEqual([r1.seq, r2.seq, r3.seq], [1, 2, 3])
            self.assertTrue(Path(r1.file_path).name.startswith("001_181500_save_game_window"))
            self.assertTrue(Path(r2.file_path).name.startswith("002_181500_save_game_window"))
            self.assertTrue(Path(r3.file_path).name.startswith("003_181500_marriage_interaction_window"))
            self.assertEqual(r1.announcement, "Segnalazione 1 salvata: Salva Partita, voce Salva Partita")
            self.assertEqual(r3.announcement, "Segnalazione 3 salvata: Organizza Matrimonio, voce Principessa Hildegard")

            idx_md = Path(r1.session_dir) / "indice_sessione.md"
            raw_md = idx_md.read_bytes()
            self.assertFalse(raw_md.startswith(b"\xef\xbb\xbf"))
            txt_md = raw_md.decode("utf-8")
            self.assertEqual(len(re.findall(r"(?<!\r)\n", txt_md)), 0)
            self.assertNotIn("|", txt_md)
            for arr in ("->", "<-", "=>", "\u2192", "\u2190", "\u21d2"):
                self.assertNotIn(arr, txt_md)
            self.assertIn("Segnalazione 003", txt_md)

            idx_json = json.loads((Path(r1.session_dir) / "indice_sessione.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_json["captures_count"], 3)
            self.assertEqual(idx_json["pid"], 1000)

            snap_p2 = UISnapshot(ProviderStatus.READY, pid=2000, viewport_w=1920, viewport_h=1080, screens=())
            r4 = mgr.save_capture(base_dir=tmp, full_snapshot=snap_p2, focus_state={"active_screen_key": ""}, live_tooltip="")
            self.assertNotEqual(r4.session_dir, r1.session_dir)
            self.assertEqual(r4.seq, 1)
            self.assertIn("pid2000", r4.session_dir)
            self.assertEqual(r4.announcement, "Segnalazione 1 salvata: Mappa e HUD")

    def test_controller_capture_preserves_last_snapshot_and_records_black_box(self) -> None:
        it_btn = WidgetNode(501, "send_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Invia Proposta", client_point=ScreenPoint(200, 300), width=180, height=40)
        it_lbl = WidgetNode(502, "extra_lbl", "CPdxGuiTextbox", WidgetKind.LABEL, "Etichetta nascosta senza include_labels", interactive=False)
        scr_int = ScreenDialog(20, "marriage_interaction_window", "Organizza Matrimonio", True, (ScreenZone("main", "Candidati", (it_btn,)),), summary_text="Matrimonio")
        scr_full = ScreenDialog(20, "marriage_interaction_window", "Organizza Matrimonio", True, (ScreenZone("main", "Candidati", (it_lbl, it_btn)),), summary_text="Matrimonio")
        raw_c = (RawContainer(20, "middle", "marriage_interaction_window", (RawNode(999, "hidden_raw_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", interactive=True, client_point=ScreenPoint(400, 400), width=32, height=32),)),)

        snap_int = UISnapshot(ProviderStatus.READY, pid=28404, viewport_w=1920, viewport_h=1080, screens=(scr_int,), version_banner="1 Gennaio 867")
        snap_full = UISnapshot(ProviderStatus.READY, pid=28404, viewport_w=1920, viewport_h=1080, screens=(scr_full,), version_banner="1 Gennaio 867")

        prov = _DiagnosticFakeProvider(snap_int, snap_full, tooltip="Tooltip vivo matrimonio", raw_containers=raw_c)
        sink = FakeSpeechSink()
        exe = FakeExecutor()
        clock_val = [1000]
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: clock_val[0])

        ctrl.poll_once()
        ctrl.dispatch_action("activate", gesture_name="kb:enter")
        clock_val[0] = 3000
        ctrl.poll_once()

        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            self.assertIs(ctrl.last_snapshot, snap_int)
            data = json.loads(Path(res.file_path).read_text(encoding="utf-8"))
            self.assertEqual(data["meta"]["capture_status"], "completa")
            self.assertEqual(data["meta"]["env_meta"]["game_version"], "1.21.1.1 (Florin)")
            self.assertEqual(data["focus_state"]["item_label"], "Invia Proposta")
            self.assertEqual(data["live_context"]["live_tooltip"], "Tooltip vivo matrimonio")
            ev_kinds = [e["kind"] for e in data["live_context"]["recent_events"]]
            self.assertIn("speech", ev_kinds)
            self.assertIn("action", ev_kinds)
            self.assertIn("transition", ev_kinds)
            self.assertIn("c06_timeout", ev_kinds)
            cmds = data["live_context"]["recent_commands"]
            self.assertTrue(cmds)
            self.assertEqual(cmds[-1]["action"], "activate")
            self.assertEqual(cmds[-1]["gesture"], "kb:enter")
            self.assertEqual(cmds[-1]["outcome"], "indeterminato")
            self.assertEqual(len(data["raw_containers"]), 1)
            self.assertEqual(data["raw_containers"][0]["nodes"][0]["name"], "hidden_raw_icon")

            ctrl.capture_diagnostic_snapshot(tmp)
            idx_data = json.loads((Path(res.session_dir) / "indice_sessione.json").read_text(encoding="utf-8"))
            self.assertTrue(bool(idx_data["captures"][0]["last_c06_timeout"]))
            self.assertEqual(idx_data["captures"][1]["last_c06_timeout"], "")

    def test_capture_handles_not_running_cleanly(self) -> None:
        snap_off = UISnapshot(ProviderStatus.NOT_RUNNING, pid=0, error_detail="ck3.exe non in esecuzione")
        prov = _DiagnosticFakeProvider(snap_off, snap_off)
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(FakeSpeechSink()))
        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            self.assertEqual(res.seq, 1)
            self.assertIn("not_running", res.file_path)

    def test_partial_capture_on_nan_error_saves_fresh_raw_and_valid_json(self) -> None:
        btn_prev = WidgetNode(10, "btn_ok", "CPdxGuiPushButton", WidgetKind.BUTTON, "Apri Corte", client_point=ScreenPoint(100, 100), width=100, height=30)
        scr_prev = ScreenDialog(10, "hud_panel", "Mappa e HUD", False, (ScreenZone("main", "Azioni", (btn_prev,)),))
        snap_prev = UISnapshot(ProviderStatus.READY, pid=4004, viewport_w=1920, viewport_h=1080, hwnd=1234, screens=(scr_prev,))

        nan_node = RawNode(
            widget_id=777,
            name="broken_court_widget",
            class_name="CPdxGuiWidget",
            kind=WidgetKind.LABEL,
            label="Elemento Corte",
            client_point=ScreenPoint(50.0, float("nan")),
            width=120.0,
            height=40.0,
            sort_x=50.0,
            sort_y=float("nan"),
        )
        raw_court = (RawContainer(99, "middle", "royal_court_window", (nan_node,)),)
        prov = _DiagnosticFakeProvider(
            snap_prev,
            snap_prev,
            raw_containers=raw_court,
            fail_full_with=ValueError("cannot convert float NaN to integer"),
            raw_seq_on_full=2,
        )
        clock_val = [1000]
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(FakeSpeechSink()), clock_ms=lambda: clock_val[0])
        ctrl.poll_once()
        clock_val[0] = 2500

        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            self.assertEqual(res.capture_status, "parziale")
            self.assertEqual(res.seq, 1)
            self.assertIn("parziale", res.announcement)
            self.assertIn("classificazione", res.announcement)

            raw_txt = Path(res.file_path).read_text(encoding="utf-8")
            # Must parse cleanly in strict JSON mode (no NaN tokens)
            data = json.loads(raw_txt, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
            self.assertEqual(data["meta"]["capture_status"], "parziale")
            self.assertTrue(data["meta"]["focus_is_stale"])
            self.assertEqual(data["meta"]["focus_age_ms"], 1500)
            self.assertFalse(data["meta"]["raw_containers_stale"])
            self.assertEqual(data["meta"]["stage_errors"][0]["stage"], "read_snapshot")
            self.assertEqual(data["meta"]["stage_errors"][0]["error_type"], "ValueError")
            self.assertTrue(data["meta"]["stage_errors"][0]["traceback_tail"])

            court_nodes = data["raw_containers"][0]["nodes"]
            self.assertEqual(court_nodes[0]["name"], "broken_court_widget")
            self.assertEqual(court_nodes[0]["point"], [50.0, None])
            self.assertIn("sort_y", court_nodes[0]["non_finite_coords"])
            self.assertIn("point.y", court_nodes[0]["non_finite_coords"])

    def test_write_fallback_seq_preservation_and_index_error_visibility(self) -> None:
        snap = UISnapshot(ProviderStatus.READY, pid=500, viewport_w=1920, viewport_h=1080, screens=())
        mgr = DiagnosticSessionManager(addon_version="1.7.0")
        with tempfile.TemporaryDirectory() as bad_dir, tempfile.TemporaryDirectory() as fb_dir:
            orig_atomic = DiagnosticSessionManager._write_utf8_crlf_atomic

            def _fail_primary(path: Path, text: str) -> None:
                if str(bad_dir) in str(path):
                    raise OSError("OneDrive bloccato")
                orig_atomic(path, text)

            with patch.object(DiagnosticSessionManager, "_write_utf8_crlf_atomic", staticmethod(_fail_primary)):
                r1 = mgr.save_capture(base_dir=bad_dir, fallback_dir=fb_dir, full_snapshot=snap, focus_state={}, live_tooltip="")
            self.assertTrue(r1.used_fallback_dir)
            self.assertEqual(r1.seq, 1)
            self.assertIn("cartella locale", r1.announcement)
            self.assertTrue(Path(r1.file_path).exists())

            def _fail_all(_path: Path, _text: str) -> None:
                raise OSError("Disco pieno")

            with patch.object(DiagnosticSessionManager, "_write_utf8_crlf_atomic", staticmethod(_fail_all)):
                with self.assertRaises(OSError):
                    mgr.save_capture(base_dir=bad_dir, fallback_dir=fb_dir, full_snapshot=snap, focus_state={}, live_tooltip="")

            r2 = mgr.save_capture(base_dir=fb_dir, full_snapshot=snap, focus_state={}, live_tooltip="")
            self.assertEqual(r2.seq, 2)

            with patch.object(mgr, "_update_indices", side_effect=OSError("indice bloccato")):
                r3 = mgr.save_capture(base_dir=fb_dir, full_snapshot=snap, focus_state={}, live_tooltip="")
            self.assertIn("indice non aggiornato", r3.announcement)
            self.assertIn("OSError", r3.index_error)

    def test_dual_track_retains_decisive_command_after_50_speeches_and_tracks_outcomes(self) -> None:
        btn = WidgetNode(1, "build_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Costruisci Fattoria", client_point=ScreenPoint(100, 100), width=100, height=30)
        scr = ScreenDialog(1, "holding_view", "Possedimento", False, (ScreenZone("main", "Costruzioni", (btn,)),))
        snap = UISnapshot(ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr,))
        prov = _DiagnosticFakeProvider(snap, snap)
        sink = FakeSpeechSink()
        exe = FakeExecutor()
        clock_val = [1000]
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: clock_val[0])
        ctrl.poll_once()

        ctrl.dispatch_action("activate", gesture_name="kb:enter")
        for idx in range(55):
            ctrl._speech.speak_interrupt(f"Annuncio navigazione {idx}", allow_duplicate=True)

        # Resolve C-06 timeout -> indeterminato
        clock_val[0] = 3000
        ctrl.poll_once()

        # Map click -> inviato; passthrough -> passthrough
        ctrl.dispatch_action("click_map_center", gesture_name="kb:control+enter")
        ctrl.toggle_enabled()
        ctrl.dispatch_action("next_item", gesture_name="kb:downArrow")

        cmds = ctrl._diagnostics.recent_commands()
        self.assertTrue(any(c["action"] == "activate" and c["outcome"] == "indeterminato" for c in cmds))
        self.assertTrue(any(c["action"] == "click_map_center" and c["outcome"] == "inviato" for c in cmds))
        self.assertTrue(any(c["action"] == "next_item" and c["outcome"] == "passthrough" for c in cmds))

        # Check ordering: action event recorded BEFORE the speech it produced
        act_cmd = next(c for c in cmds if c["action"] == "activate")
        self.assertEqual(act_cmd["item_label"], "Costruisci Fattoria")
        self.assertEqual(act_cmd["gesture"], "kb:enter")

        # Verify poll_error recording
        ctrl.record_poll_error(RuntimeError("errore simulato poll"))
        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            data = json.loads(Path(res.file_path).read_text(encoding="utf-8"))
            self.assertEqual(data["live_context"]["last_poll_error"]["error_type"], "RuntimeError")
            self.assertTrue(any(e["kind"] == "poll_error" for e in data["live_context"]["recent_events"]))

    def test_attach_note_truncates_at_1200_updates_index_and_truncates_long_item(self) -> None:
        long_item = "Voce lunghissima " + ("dettaglio " * 20)
        btn = WidgetNode(1, "btn_x", "CPdxGuiPushButton", WidgetKind.BUTTON, long_item, client_point=ScreenPoint(100, 100), width=100, height=30)
        scr = ScreenDialog(1, "royal_court_window", "Corte Reale", False, (ScreenZone("main", "Azioni", (btn,)),))
        snap = UISnapshot(ProviderStatus.READY, pid=900, viewport_w=1920, viewport_h=1080, screens=(scr,))
        prov = _DiagnosticFakeProvider(snap, snap)
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(FakeSpeechSink()))
        ctrl.poll_once()

        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            long_note = "A" * 1350
            note_res = ctrl.attach_diagnostic_note(long_note)
            self.assertTrue(note_res.ok)
            self.assertEqual(note_res.seq, res.seq)
            self.assertEqual(note_res.announcement, f"Nota salvata nella segnalazione {res.seq}")

            data = json.loads(Path(res.file_path).read_text(encoding="utf-8"))
            self.assertEqual(len(data["meta"]["note"]), MAX_NOTE_LENGTH)
            self.assertTrue(bool(data["meta"]["note_timestamp_local"]))

            idx_md_path = Path(res.session_dir) / "indice_sessione.md"
            raw_md = idx_md_path.read_bytes()
            self.assertFalse(raw_md.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(len(re.findall(rb"(?<!\r)\n", raw_md)), 0)
            txt_md = raw_md.decode("utf-8")
            self.assertIn("- **Nota**: ", txt_md)
            self.assertIn("- **Esito Cattura**: completa", txt_md)
            item_line = next(line for line in txt_md.splitlines() if line.startswith("- **Voce Focalizzata**: "))
            val = item_line.split(": ", 1)[1]
            self.assertLessEqual(len(val), 70)

            empty_res = ctrl.attach_diagnostic_note("   ")
            self.assertFalse(empty_res.ok)

    def test_diagnostic_note_dialog_lifecycle_limit_save_and_escape(self) -> None:
        popup_log: list[str] = []

        class _FakeDialogBase:
            def __init__(self, parent, title="", style=0) -> None:
                self.parent = parent
                self.title = title
                self.style = style
                self._shown = False
                self._bindings: dict[str, object] = {}

            def SetSizerAndFit(self, _sizer) -> None:
                pass

            def CentreOnScreen(self) -> None:
                pass

            def Bind(self, evt, fn) -> None:
                self._bindings[evt] = fn

            def Show(self) -> None:
                self._shown = True

            def Hide(self) -> None:
                self._shown = False

            def IsShown(self) -> bool:
                return self._shown

            def Raise(self) -> None:
                pass

            def Destroy(self) -> None:
                pass

            def Close(self) -> None:
                fn = self._bindings.get("EVT_CLOSE")
                if callable(fn):
                    fn(None)

        class _FakeCtrl:
            def __init__(self, *args, **kwargs) -> None:
                self.value = str(kwargs.get("value", ""))
                self.label = str(kwargs.get("label", ""))
                self.focused = False
                self.max_len = None

            def SetName(self, _name: str) -> None:
                pass

            def Wrap(self, _w: int) -> None:
                pass

            def SetMaxLength(self, n: int) -> None:
                self.max_len = n

            def Bind(self, _evt, _fn) -> None:
                pass

            def Unbind(self, _evt) -> None:
                pass

            def SetFocus(self) -> None:
                self.focused = True

            def GetValue(self) -> str:
                return self.value

            def ChangeValue(self, val: str) -> None:
                self.value = val

            def SetInsertionPointEnd(self) -> None:
                pass

            def SetLabel(self, lbl: str) -> None:
                self.label = lbl

        class _FakeSizer:
            def __init__(self, _orient=0) -> None:
                pass

            def Add(self, *args, **kwargs) -> None:
                pass

        fake_wx = types.SimpleNamespace(
            Dialog=_FakeDialogBase,
            BoxSizer=_FakeSizer,
            StaticText=_FakeCtrl,
            TextCtrl=_FakeCtrl,
            Button=_FakeCtrl,
            DEFAULT_DIALOG_STYLE=1,
            RESIZE_BORDER=2,
            STAY_ON_TOP=4,
            VERTICAL=1,
            HORIZONTAL=2,
            TE_MULTILINE=1,
            TE_WORDWRAP=2,
            LEFT=1,
            RIGHT=2,
            TOP=4,
            BOTTOM=8,
            EXPAND=16,
            ALL=31,
            ALIGN_RIGHT=32,
            ID_CANCEL=5101,
            EVT_TEXT="EVT_TEXT",
            EVT_BUTTON="EVT_BUTTON",
            EVT_CHAR_HOOK="EVT_CHAR_HOOK",
            EVT_CLOSE="EVT_CLOSE",
            WXK_ESCAPE=27,
            WXK_RETURN=13,
            WXK_NUMPAD_ENTER=370,
        )
        fake_gui = types.SimpleNamespace(
            mainFrame=types.SimpleNamespace(
                prePopup=lambda: popup_log.append("pre"),
                postPopup=lambda: popup_log.append("post"),
            )
        )

        with patch.dict(sys.modules, {"wx": fake_wx, "gui": fake_gui}):
            sys.modules.pop("appModules.ck3_platform.diagnostic_note_dialog", None)
            from appModules.ck3_platform.diagnostic_note_dialog import CK3DiagnosticNoteDialog

            saved_notes: list[str] = []
            closed_calls: list[str] = []
            dlg1 = CK3DiagnosticNoteDialog(
                None,
                seq=4,
                on_save=saved_notes.append,
                on_closed=lambda: closed_calls.append("closed"),
            )
            dlg1.show_modeless()
            self.assertEqual(popup_log, ["pre"])
            self.assertTrue(dlg1._note_ctrl.focused)
            self.assertEqual(dlg1._note_ctrl.max_len, MAX_NOTE_LENGTH)

            dlg1._note_ctrl.value = "X" * (MAX_NOTE_LENGTH + 50)
            dlg1._on_text_changed(None)
            self.assertEqual(len(dlg1._note_ctrl.value), MAX_NOTE_LENGTH)
            self.assertIn(f"{MAX_NOTE_LENGTH} su {MAX_NOTE_LENGTH}", dlg1._lbl_counter.label)

            dlg1._trigger_save()
            self.assertEqual(len(saved_notes), 1)
            self.assertEqual(len(saved_notes[0]), MAX_NOTE_LENGTH)
            self.assertEqual(closed_calls, [])
            self.assertEqual(popup_log, ["pre", "post"])

            # Escape closes and notifies on_closed without calling on_save
            dlg2 = CK3DiagnosticNoteDialog(
                None,
                seq=5,
                on_save=saved_notes.append,
                on_closed=lambda: closed_calls.append("closed"),
            )
            dlg2.show_modeless()
            esc_ev = types.SimpleNamespace(GetKeyCode=lambda: fake_wx.WXK_ESCAPE, ControlDown=lambda: False, Skip=lambda: None)
            dlg2._on_char_hook(esc_ev)
            self.assertEqual(closed_calls, ["closed"])
            self.assertEqual(len(saved_notes), 1)
            self.assertEqual(popup_log, ["pre", "post", "pre", "post"])

    def test_audit_nan_focus_perf_stats_and_native_editbox_privacy(self) -> None:
        ed = WidgetNode(
            88,
            "search",
            "CPdxGuiEditbox",
            WidgetKind.EDIT,
            "Cerca",
            edit_text="Segreto",
            edit_raw_text="Segreto",
            edit_caret_pos=7,
            has_native_focus=True,
            client_point=ScreenPoint(float("nan"), 100.0),
        )
        scr1 = ScreenDialog(1, "find_title_view", "Trova Titolo", False, (ScreenZone("main", "Ricerca", (ed,)),))
        snap1 = UISnapshot(ProviderStatus.READY, pid=12, viewport_w=1920, viewport_h=1080, focused_widget_id=88, focused_is_editbox=True, screens=(scr1,))

        ed2 = WidgetNode(
            88,
            "search",
            "CPdxGuiEditbox",
            WidgetKind.EDIT,
            "Cerca",
            edit_text="Segret",
            edit_raw_text="Segret",
            edit_caret_pos=6,
            has_native_focus=True,
            client_point=ScreenPoint(float("nan"), 100.0),
        )
        scr2 = ScreenDialog(1, "find_title_view", "Trova Titolo", False, (ScreenZone("main", "Ricerca", (ed2,)),))
        snap2 = UISnapshot(ProviderStatus.READY, pid=12, viewport_w=1920, viewport_h=1080, focused_widget_id=88, focused_is_editbox=True, screens=(scr2,))

        class _ProvWithPerf(_DiagnosticFakeProvider):
            def get_last_perf_stats(self) -> dict[str, object]:
                return {"t_total_ms": float("nan"), "rpm_calls": 5}

        prov = _ProvWithPerf(snap1, snap1)
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink))
        ctrl.poll_once()
        prov.snap_interactive = snap2
        prov.snap_full = snap2
        ctrl.poll_once()  # live diff deletion without _editing_mode!
        ctrl.dispatch_action("help_back", gesture_name="kb:backspace")

        self.assertTrue(any("cancellato o" in s[0] for s in sink.speeches))
        with tempfile.TemporaryDirectory() as tmp:
            res = ctrl.capture_diagnostic_snapshot(tmp)
            raw_txt = Path(res.file_path).read_text(encoding="utf-8")
            self.assertNotIn("cancellato o", raw_txt)
            self.assertIn("[modifica testo redatta]", raw_txt)
            data = json.loads(raw_txt, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
            self.assertEqual(data["focus_state"]["item_point"], [None, 100.0])
            self.assertIsNone(data["meta"]["perf_stats"]["t_total_ms"])
            back_cmd = next(c for c in data["live_context"]["recent_commands"] if c["action"] == "help_back")
            self.assertEqual(back_cmd["gesture"], "")
            self.assertEqual(back_cmd["item_label"], "[campo testo]")


if __name__ == "__main__":
    unittest.main()
