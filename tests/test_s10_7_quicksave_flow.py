# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.7: manual Quick Save (Control+S) state machine and anti Ctrl+Esc safety."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

TESTS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_ROOT.parent
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.i18n import use_language  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.quicksave_flow import QuickSaveState  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform import action_executor as ae_mod  # noqa: E402


class _FakeClock:
    def __init__(self, start_ms: int = 1000) -> None:
        self.now_ms = start_ms

    def __call__(self) -> int:
        return self.now_ms


class _FakeSink:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.spoken.append((text, interrupt))

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        self.tones.append((hz, duration_ms, volume))


class _FakeProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self.snap = snap

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snap

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def last_status(self) -> ProviderStatus:
        return self.snap.status

    def last_hwnd(self) -> int:
        return self.snap.hwnd

    def last_viewport(self) -> tuple[int, int]:
        return (self.snap.viewport_w, self.snap.viewport_h)

    def close(self) -> None:
        return None


class _FakeExecutor:
    def __init__(self) -> None:
        self.modifiers_down = False
        self.clicks: list[tuple[str, bool]] = []
        self.keys: list[int] = []

    def are_modifiers_down(self) -> bool:
        return self.modifiers_down

    def send_key_vk(self, vk_code: int, *, wait_modifiers_sec: float = 0.25) -> bool:
        if self.modifiers_down:
            return False
        self.keys.append(int(vk_code))
        return True

    def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
        self.clicks.append((widget.name, right_click))
        return True

    def click_screen_center(self, right_click: bool = False) -> bool:
        return True

    def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
        return True

    def hover_for_tooltip(self, widget, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        return True


def _btn(wid: int, name: str, label: str, *, enabled: bool = True, zone: str = "main") -> WidgetNode:
    return WidgetNode(
        widget_id=wid,
        name=name,
        class_name="CPdxGuiPushButton",
        kind=WidgetKind.BUTTON,
        label=label,
        enabled=enabled,
        visible=True,
        interactive=True,
        client_point=ScreenPoint(200.0, 200.0),
        zone_key=zone,
    )


def _pause_screen(*, save_enabled: bool = True, include_save: bool = True) -> ScreenDialog:
    items = []
    if include_save:
        items.append(_btn(10, "save_button", "Salva Partita", enabled=save_enabled))
    items.append(_btn(11, "resume_button", "Riprendi"))
    return ScreenDialog(
        dialog_id=1,
        screen_key="ingame_pausemenu",
        title="Menu di Pausa",
        is_modal=True,
        zones=(ScreenZone(key="main", title="Menu", items=tuple(items)),),
    )


def _save_screen(
    default_name: str = "Test_Realm_1066",
    *,
    include_save_button: bool = True,
    save_enabled: bool = True,
) -> ScreenDialog:
    name_edit = WidgetNode(
        widget_id=20,
        name="save_name",
        class_name="CPdxGuiEditbox",
        kind=WidgetKind.EDIT,
        label="Nome salvataggio",
        edit_text=default_name,
        enabled=True,
        visible=True,
        interactive=True,
        client_point=ScreenPoint(200.0, 150.0),
        zone_key="save_primary",
    )
    items = [name_edit]
    if include_save_button:
        items.append(_btn(21, "save_button", "Salva Partita", enabled=save_enabled, zone="save_primary"))
    return ScreenDialog(
        dialog_id=2,
        screen_key="save_game_window",
        title="Salva Partita",
        is_modal=True,
        zones=(ScreenZone(key="save_primary", title="Salvataggio", items=tuple(items)),),
    )


def _overwrite_popup() -> ScreenDialog:
    return ScreenDialog(
        dialog_id=3,
        screen_key="basic_confirmation_popup",
        title="Conferma",
        is_modal=True,
        zones=(
            ScreenZone(
                key="main",
                title="Azioni",
                items=(_btn(30, "accept_button", "Sovrascrivi"),),
            ),
        ),
    )


def _snap(*screens: ScreenDialog, status: ProviderStatus = ProviderStatus.READY) -> UISnapshot:
    return UISnapshot(status=status, pid=42, hwnd=99, viewport_w=1920, viewport_h=1080, screens=screens)


def _make_ctrl(snap: UISnapshot):
    clock = _FakeClock()
    prov = _FakeProvider(snap)
    exe = _FakeExecutor()
    sink = _FakeSink()
    ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink, clock_ms=clock), clock_ms=clock)
    ctrl.poll_once()
    sink.spoken.clear()
    sink.tones.clear()
    return ctrl, prov, exe, sink, clock


class TestS107QuickSaveFlow(unittest.TestCase):
    def test_happy_path_defers_escape_until_ctrl_released_and_silences_transitions(self) -> None:
        ctrl, prov, exe, sink, clock = _make_ctrl(_snap())
        exe.modifiers_down = True
        with use_language("it"):
            self.assertTrue(ctrl.trigger_quicksave())
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.PENDING_OPEN_PAUSE)
            self.assertIn("Salvataggio rapido in corso.", sink.spoken[-1][0])

            # Still holding Ctrl after defer window -> must NOT send VK_ESCAPE
            clock.now_ms += 250
            ctrl.poll_once()
            self.assertEqual(exe.keys, [])
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.PENDING_OPEN_PAUSE)

            # User releases Ctrl -> sends VK_ESCAPE
            exe.modifiers_down = False
            clock.now_ms += 50
            ctrl.poll_once()
            self.assertEqual(exe.keys, [0x1B])
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_PAUSE_MENU)

            # Pause menu opens -> silenced (no "Menu di Pausa" announcement), clicks save_button
            prov.snap = _snap(_pause_screen())
            clock.now_ms += 100
            ctrl.poll_once()
            self.assertEqual(exe.clicks[-1], ("save_button", False))
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_WINDOW)
            self.assertFalse(any("Menu di Pausa" in msg for msg, _ in sink.spoken))

            # Save window opens -> extracts edit_text (not overwritten label!), clicks save_button
            prov.snap = _snap(_pause_screen(), _save_screen("Duca_Sardegna_1066"))
            clock.now_ms += 100
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.save_name, "Duca_Sardegna_1066")
            self.assertEqual(exe.clicks[-1], ("save_button", False))
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)

            # Overwrite confirmation popup appears -> clicks accept_button and renews step timeout
            prov.snap = _snap(_pause_screen(), _save_screen("Duca_Sardegna_1066"), _overwrite_popup())
            clock.now_ms += 450
            ctrl.poll_once()
            self.assertEqual(exe.clicks[-1], ("accept_button", False))
            self.assertEqual(ctrl._quicksave.step_started_ms, clock.now_ms)

            # Popup and save window close -> clicks resume_button
            prov.snap = _snap(_pause_screen())
            clock.now_ms += 450
            ctrl.poll_once()
            self.assertEqual(exe.clicks[-1], ("resume_button", False))
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_RESUME)

            # Pause menu closes -> announces saved game, plays activate tone, records notification history
            prov.snap = _snap()
            clock.now_ms += 100
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.IDLE)
            self.assertIn("Partita salvata: Duca_Sardegna_1066.", sink.spoken[-1][0])
            self.assertTrue(len(sink.tones) >= 1)
            self.assertEqual(sink.tones[-1][0], 740.0)
            self.assertTrue(len(ctrl._notification_history.filtered_entries()) >= 1)

    def test_ironman_detection_disabled_or_missing_save_button_closes_pause(self) -> None:
        for include_save, save_enabled in ((True, False), (False, False)):
            ctrl, prov, exe, sink, clock = _make_ctrl(_snap())
            with use_language("en"):
                self.assertTrue(ctrl.trigger_quicksave())
                clock.now_ms += 250
                ctrl.poll_once()
                prov.snap = _snap(_pause_screen(save_enabled=save_enabled, include_save=include_save))
                clock.now_ms += 100
                ctrl.poll_once()
                self.assertEqual(exe.clicks[-1], ("resume_button", False))
                self.assertTrue(ctrl._quicksave.ironman_detected)
                prov.snap = _snap()
                clock.now_ms += 100
                ctrl.poll_once()
                self.assertEqual(ctrl._quicksave.state, QuickSaveState.IDLE)
                self.assertEqual(sink.spoken[-1][0], "Manual saving is not available in Ironman mode.")
                self.assertEqual(sink.tones[-1][0], 220.0)

    def test_guards_frontend_modal_editing_and_timeout(self) -> None:
        # Frontend blocked
        fe_scr = ScreenDialog(dialog_id=1, screen_key="mainmenu_panel_bottom", title="Menu", is_modal=False)
        ctrl_fe, _, _, sink_fe, _ = _make_ctrl(_snap(fe_scr))
        with use_language("en"):
            self.assertTrue(ctrl_fe.trigger_quicksave())
        self.assertEqual(sink_fe.spoken[-1][0], "Quick save is only available during an active game.")
        self.assertFalse(ctrl_fe._quicksave.active)

        # Foreign modal blocked
        ev_scr = ScreenDialog(dialog_id=2, screen_key="character_event", title="Evento", is_modal=True)
        ctrl_m, _, _, sink_m, _ = _make_ctrl(_snap(ev_scr))
        with use_language("it"):
            self.assertTrue(ctrl_m.trigger_quicksave())
        self.assertEqual(sink_m.spoken[-1][0], "Chiudi prima la finestra di conferma aperta.")

        # Editing mode returns False (passthrough)
        ctrl_e, _, _, _, _ = _make_ctrl(_snap())
        ctrl_e._editing_mode = True
        self.assertFalse(ctrl_e.trigger_quicksave())

        # Timeout while modifiers remain held emits explicit modifiers_held error
        ctrl_t, _, exe_t, sink_t, clock_t = _make_ctrl(_snap())
        exe_t.modifiers_down = True
        with use_language("it"):
            ctrl_t.trigger_quicksave()
            clock_t.now_ms += 4000
            ctrl_t.poll_once()
        self.assertEqual(ctrl_t._quicksave.state, QuickSaveState.IDLE)
        self.assertIn("Rilascia Control, Alt e Shift", sink_t.spoken[-1][0])

    def test_action_executor_send_key_vk_blocks_ctrl_esc_and_wrong_foreground(self) -> None:
        ex = ae_mod.Win32ActionExecutor(hwnd_getter=lambda: 123, async_mode=False)

        class _FakeU32:
            def __init__(self, *, fg: int, ctrl_down: bool) -> None:
                self.fg = fg
                self.ctrl_down = ctrl_down
                self.send_calls = 0

            def IsWindow(self, _h) -> int:
                return 1

            def GetForegroundWindow(self) -> int:
                return self.fg

            def GetAsyncKeyState(self, vk: int) -> int:
                return 0x8000 if (self.ctrl_down and vk == ae_mod.VK_CONTROL) else 0

            def MapVirtualKeyW(self, _vk: int, _t: int) -> int:
                return 1

            def SendInput(self, _n: int, _arr, _sz: int) -> int:
                self.send_calls += 1
                return 1

        # Ctrl held -> MUST refuse SendInput (anti Ctrl+Esc)
        u_ctrl = _FakeU32(fg=123, ctrl_down=True)
        with patch.object(ae_mod, "_U32", u_ctrl):
            self.assertTrue(ex.are_modifiers_down())
            self.assertFalse(ex.send_key_vk(ae_mod.VK_ESCAPE))
            self.assertEqual(u_ctrl.send_calls, 0)

        # Wrong foreground hwnd -> MUST refuse SendInput
        u_bg = _FakeU32(fg=999, ctrl_down=False)
        with patch.object(ae_mod, "_U32", u_bg):
            self.assertFalse(ex.send_key_vk(ae_mod.VK_ESCAPE))
            self.assertEqual(u_bg.send_calls, 0)

        # Zero hwnd -> MUST fail closed
        ex_no_hwnd = ae_mod.Win32ActionExecutor(hwnd_getter=lambda: 0, async_mode=False)
        u_zero = _FakeU32(fg=123, ctrl_down=False)
        with patch.object(ae_mod, "_U32", u_zero):
            self.assertFalse(ex_no_hwnd.send_key_vk(ae_mod.VK_ESCAPE))
            self.assertEqual(u_zero.send_calls, 0)

        # Clean foreground & no modifiers -> sends keydown + keyup
        u_ok = _FakeU32(fg=123, ctrl_down=False)
        with patch.object(ae_mod, "_U32", u_ok):
            self.assertTrue(ex.send_key_vk(ae_mod.VK_ESCAPE))
            self.assertEqual(u_ok.send_calls, 2)

    def test_slow_save_write_timeout_ironman_and_foreign_modal_guards(self) -> None:
        # S10.10: save writing takes ~4.5s (must NOT time out at 3.5s)
        ctrl, prov, exe, sink, clock = _make_ctrl(_snap())
        with use_language("it"):
            self.assertTrue(ctrl.trigger_quicksave())
            clock.now_ms += 250
            ctrl.poll_once()
            prov.snap = _snap(_pause_screen())
            clock.now_ms += 100
            ctrl.poll_once()
            prov.snap = _snap(_save_screen("S10_10_Slow_Test"))
            clock.now_ms += 100
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)
            # Still writing after 4500ms -> stays in WAIT_SAVE_RESULT
            clock.now_ms += 4500
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)
            # Returns to pause menu after 15000ms total (< 20000ms cap) -> completes!
            prov.snap = _snap(_pause_screen())
            clock.now_ms += 10500
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_RESUME)
            prov.snap = _snap()
            clock.now_ms += 100
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.IDLE)
            self.assertEqual(sink.spoken[-1][0], "Partita salvata: S10_10_Slow_Test.")

        # S10.10: WAIT_RESUME timeout after Ironman detection reports Ironman reason
        ctrl_im, prov_im, _, sink_im, clock_im = _make_ctrl(_snap())
        with use_language("it"):
            ctrl_im.trigger_quicksave()
            clock_im.now_ms += 250
            ctrl_im.poll_once()
            prov_im.snap = _snap(_pause_screen(save_enabled=False))
            clock_im.now_ms += 100
            ctrl_im.poll_once()
            self.assertTrue(ctrl_im._quicksave.ironman_detected)
            clock_im.now_ms += 7000
            ctrl_im.poll_once()
            self.assertEqual(ctrl_im._quicksave.state, QuickSaveState.IDLE)
            self.assertEqual(sink_im.spoken[-1][0], "Salvataggio manuale non disponibile in modalità Ironman.")

        # S10.10: foreign modal blocks even when pause menu is also present
        ev_scr = ScreenDialog(dialog_id=9, screen_key="character_event", title="Evento", is_modal=True)
        ctrl_fm, _, _, sink_fm, _ = _make_ctrl(_snap(_pause_screen(), ev_scr))
        with use_language("it"):
            self.assertTrue(ctrl_fm.trigger_quicksave())
        self.assertEqual(sink_fm.spoken[-1][0], "Chiudi prima la finestra di conferma aperta.")

        # S10.10: transient empty screens after a slow save (>= 500ms) still wait full grace window
        ctrl_tr, prov_tr, _, _, clock_tr = _make_ctrl(_snap())
        with use_language("it"):
            ctrl_tr.trigger_quicksave()
            clock_tr.now_ms += 250
            ctrl_tr.poll_once()
            prov_tr.snap = _snap(_pause_screen())
            clock_tr.now_ms += 100
            ctrl_tr.poll_once()
            prov_tr.snap = _snap(_save_screen("GraceTest"))
            clock_tr.now_ms += 100
            ctrl_tr.poll_once()
            # Save window remains visible for 1000ms (> 500ms grace)
            clock_tr.now_ms += 1000
            ctrl_tr.poll_once()
            self.assertEqual(ctrl_tr._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)
            # First empty frame starts the 500ms grace timer from now_ms, not action_sent_ms
            prov_tr.snap = _snap()
            clock_tr.now_ms += 100
            ctrl_tr.poll_once()
            self.assertEqual(ctrl_tr._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)
            clock_tr.now_ms += 499
            ctrl_tr.poll_once()
            self.assertEqual(ctrl_tr._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)
            clock_tr.now_ms += 1
            ctrl_tr.poll_once()
            self.assertEqual(ctrl_tr._quicksave.state, QuickSaveState.IDLE)

    def test_bug_s10_7b_waits_for_save_button_on_initial_save_window_frames(self) -> None:
        # Case A: save_game_window opens with save_button missing, then disabled, then enabled
        ctrl, prov, exe, sink, clock = _make_ctrl(_snap())
        with use_language("it"):
            self.assertTrue(ctrl.trigger_quicksave())
            clock.now_ms += 250
            ctrl.poll_once()
            prov.snap = _snap(_pause_screen())
            clock.now_ms += 100
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_WINDOW)
            start_wait = ctrl._quicksave.step_started_ms

            # Frame 1: save_button absent while CK3 loads previous saves
            prov.snap = _snap(_save_screen("Akos_1066", include_save_button=False))
            clock.now_ms += 150
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_WINDOW)
            self.assertEqual(ctrl._quicksave.step_started_ms, start_wait)
            self.assertEqual(ctrl._quicksave.save_name, "Akos_1066")

            # Frame 2: save_button present but temporarily disabled
            prov.snap = _snap(_save_screen("Akos_1066", include_save_button=True, save_enabled=False))
            clock.now_ms += 150
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_WINDOW)
            self.assertEqual(ctrl._quicksave.step_started_ms, start_wait)

            # Frame 3: save_button becomes enabled -> clicks and advances to WAIT_SAVE_RESULT
            prov.snap = _snap(_save_screen("Akos_1066", include_save_button=True, save_enabled=True))
            clock.now_ms += 150
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)
            self.assertEqual(exe.clicks[-1], ("save_button", False))

            prov.snap = _snap(_pause_screen())
            clock.now_ms += 500
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.WAIT_RESUME)
            prov.snap = _snap()
            clock.now_ms += 100
            ctrl.poll_once()
            self.assertEqual(ctrl._quicksave.state, QuickSaveState.IDLE)
            self.assertEqual(sink.spoken[-1][0], "Partita salvata: Akos_1066.")

        # Case B: triggered while save_game_window is already open with save_button disabled -> waits and clicks
        ctrl_b, prov_b, exe_b, sink_b, clock_b = _make_ctrl(
            _snap(_save_screen("AlreadyOpen_1066", save_enabled=False))
        )
        with use_language("it"):
            self.assertTrue(ctrl_b.trigger_quicksave())
            self.assertEqual(ctrl_b._quicksave.state, QuickSaveState.WAIT_SAVE_WINDOW)
            prov_b.snap = _snap(_save_screen("AlreadyOpen_1066", save_enabled=True))
            clock_b.now_ms += 200
            ctrl_b.poll_once()
            self.assertEqual(ctrl_b._quicksave.state, QuickSaveState.WAIT_SAVE_RESULT)
            self.assertEqual(exe_b.clicks[-1], ("save_button", False))

        # Case C: save_button stays disabled past _STEP_TIMEOUT_MS -> clean timeout failure
        ctrl_c, _prov_c, _exe_c, sink_c, clock_c = _make_ctrl(
            _snap(_save_screen("Stuck_1066", save_enabled=False))
        )
        with use_language("it"):
            self.assertTrue(ctrl_c.trigger_quicksave())
            self.assertEqual(ctrl_c._quicksave.state, QuickSaveState.WAIT_SAVE_WINDOW)
            clock_c.now_ms += 4000
            ctrl_c.poll_once()
            self.assertEqual(ctrl_c._quicksave.state, QuickSaveState.IDLE)
            self.assertIn("tempo scaduto", sink_c.spoken[-1][0].lower())


if __name__ == "__main__":
    unittest.main()
