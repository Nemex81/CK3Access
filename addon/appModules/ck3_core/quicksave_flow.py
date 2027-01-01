# -*- coding: UTF-8 -*-
"""AST-pure state machine for manual Quick Save (Control+S) with Ironman detection."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from .i18n import t
from .models import ProviderStatus, ScreenDialog, UISnapshot, WidgetKind, WidgetNode
from .speech_priority import SpeechPriority

VK_ESCAPE = 0x1B

_ESCAPE_DEFER_MS = 180
_STEP_TIMEOUT_MS = 3500
_SAVE_WRITE_TIMEOUT_MS = 20000
_RESUME_TIMEOUT_MS = 6000
_MISSING_SCREENS_FINISH_MS = 500
_PAUSE_RETRY_MS = 1500
_RESUME_RETRY_MS = 1200
_MIN_ACTION_GAP_MS = 400
_POST_DONE_SILENCE_MS = 450

_FRONTEND_SCREENS: frozenset[str] = frozenset(
    {
        "mainmenu_panel_bottom",
        "frontend_bookmarks",
        "lobbyview",
        "load_screen",
        "tutorial_prompt_overlay",
        "mainmenu_load",
        "JominiMultiplayerView",
        "JominiServerBrowser",
        "JominiMultiplayerSetupWindow",
        "JominiJoinServerDialog",
        "login_window",
        "mainmenu_mp_game_setup",
        "ruler_designer",
        "save_ruler_window",
        "load_ruler_window",
        "window_lobby_helper",
    }
)

_CONFIRM_POPUP_SCREENS: frozenset[str] = frozenset(
    {
        "basic_confirmation_popup",
        "confirmation",
    }
)

_POSITIVE_BUTTON_NAMES: frozenset[str] = frozenset(
    {
        "accept_button",
        "confirm_button",
        "agree_button",
    }
)

_POSITIVE_BUTTON_LABELS: frozenset[str] = frozenset(
    {
        "sovrascrivi",
        "conferma",
        "accetta",
        "si",
        "ok",
        "overwrite",
        "confirm",
        "accept",
        "yes",
    }
)

_VIRTUAL_OVERLAY_KEYS: frozenset[str] = frozenset(
    {
        "hud_panel",
        "map_radar_panel",
        "tactical_war_panel",
        "message_feed_panel",
    }
)


class QuickSaveState(str, Enum):
    IDLE = "idle"
    PENDING_OPEN_PAUSE = "pending_open_pause"
    WAIT_PAUSE_MENU = "wait_pause_menu"
    WAIT_SAVE_WINDOW = "wait_save_window"
    WAIT_SAVE_RESULT = "wait_save_result"
    WAIT_RESUME = "wait_resume"


def _normalize_label(raw: str) -> str:
    txt = " ".join((raw or "").strip().lower().split())
    return txt.replace("\u00ec", "i")


def _find_screen(snap: UISnapshot, screen_key: str) -> ScreenDialog | None:
    for scr in snap.screens:
        if scr.screen_key == screen_key:
            return scr
    return None


def _find_confirm_popup(snap: UISnapshot) -> ScreenDialog | None:
    for scr in snap.screens:
        if scr.screen_key in _CONFIRM_POPUP_SCREENS:
            return scr
    return None


def _find_blocking_foreign_modal(snap: UISnapshot) -> ScreenDialog | None:
    for scr in snap.screens:
        sk = scr.screen_key
        if sk in ("ingame_pausemenu", "save_game_window"):
            continue
        if sk in _VIRTUAL_OVERLAY_KEYS:
            continue
        if sk.startswith("dropdown_popup_") or sk in _CONFIRM_POPUP_SCREENS or scr.is_modal:
            return scr
    return None


def _find_pause_save_button(scr: ScreenDialog) -> WidgetNode | None:
    for w in scr.all_items:
        nm = (w.name or "").lower()
        if nm in ("save_button", "menu_save"):
            return w
    for w in scr.all_items:
        if w.kind not in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            continue
        lbl = _normalize_label(w.label)
        if ("salva" in lbl or "save" in lbl) and not any(
            bad in lbl for bad in ("carica", "load", "esci", "exit", "quit")
        ):
            return w
    return None


def _find_pause_resume_button(scr: ScreenDialog) -> WidgetNode | None:
    for w in scr.all_items:
        nm = (w.name or "").lower()
        if nm in ("resume_button", "menu_resume"):
            return w
    for w in scr.all_items:
        if w.kind not in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            continue
        if _normalize_label(w.label) in ("riprendi", "resume"):
            return w
    return None


def _find_save_window_button(scr: ScreenDialog) -> WidgetNode | None:
    for w in scr.all_items:
        if (w.name or "").lower() == "save_button":
            return w
    for w in scr.all_items:
        if w.kind not in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            continue
        nm = (w.name or "").lower()
        if any(bad in nm for bad in ("delete", "cancel", "close", "cloud")):
            continue
        if _normalize_label(w.label) in ("salva partita", "salva", "save game", "save"):
            return w
    return None


def _extract_default_save_name(scr: ScreenDialog) -> str:
    for w in scr.all_items:
        if (w.name or "").lower() == "save_name":
            val = (w.edit_text or w.edit_raw_text or "").strip()
            if val:
                return val
    for w in scr.all_items:
        nm = (w.name or "").lower()
        if w.kind == WidgetKind.EDIT and (not nm or "save" in nm):
            val = (w.edit_text or w.edit_raw_text or "").strip()
            if val:
                return val
    return ""


def _find_confirm_positive_button(scr: ScreenDialog) -> WidgetNode | None:
    for w in scr.all_items:
        if (w.name or "").lower() in _POSITIVE_BUTTON_NAMES and w.enabled:
            return w
    for w in scr.all_items:
        if w.kind not in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP) or not w.enabled:
            continue
        if _normalize_label(w.label) in _POSITIVE_BUTTON_LABELS:
            return w
    return None


def _click_widget(ctrl: Any, widget: WidgetNode) -> bool:
    if not widget.enabled:
        return False
    click_fn = getattr(ctrl._executor, "click_widget", None)
    if not callable(click_fn):
        return False
    return bool(click_fn(widget, right_click=False))


def _send_escape(ctrl: Any) -> bool:
    vk_fn = getattr(ctrl._executor, "send_key_vk", None)
    if not callable(vk_fn):
        return False
    return bool(vk_fn(VK_ESCAPE, wait_modifiers_sec=0.0))


def _modifiers_down(ctrl: Any) -> bool:
    mods_fn = getattr(ctrl._executor, "are_modifiers_down", None)
    if not callable(mods_fn):
        return False
    try:
        return bool(mods_fn())
    except Exception:
        return False


def _record_diag(ctrl: Any, kind: str, detail: str) -> None:
    diag = getattr(ctrl, "_diagnostics", None)
    rec = getattr(diag, "record_event", None)
    if callable(rec):
        rec(kind, detail)


@dataclass
class QuickSaveFlow:
    """Deterministic state machine coordinating CK3 manual save flow."""

    state: QuickSaveState = QuickSaveState.IDLE
    step_started_ms: int = 0
    action_sent_ms: int = 0
    silence_until_ms: int = 0
    save_name: str = ""
    opened_pause: bool = False
    ironman_detected: bool = False
    retried_pause: bool = False
    retried_resume: bool = False
    overwrite_clicked: bool = False
    missing_screens_since_ms: int | None = None

    @property
    def active(self) -> bool:
        return self.state != QuickSaveState.IDLE

    def is_silencing(self, now_ms: int | None = None) -> bool:
        if self.active:
            return True
        if now_ms is None:
            return False
        return int(now_ms) < self.silence_until_ms

    def _enter(self, new_state: QuickSaveState, now_ms: int) -> None:
        self.state = new_state
        self.step_started_ms = int(now_ms)
        self.action_sent_ms = int(now_ms)
        self.missing_screens_since_ms = None

    def _reset(self, *, silence_until_ms: int = 0) -> None:
        self.state = QuickSaveState.IDLE
        self.step_started_ms = 0
        self.action_sent_ms = 0
        self.silence_until_ms = int(silence_until_ms)
        self.save_name = ""
        self.opened_pause = False
        self.ironman_detected = False
        self.retried_pause = False
        self.retried_resume = False
        self.overwrite_clicked = False
        self.missing_screens_since_ms = None

    def cancel(self, reason: str = "") -> None:
        self._reset(silence_until_ms=0)


def _fail(ctrl: Any, flow: QuickSaveFlow, msg_key: str, *, detail: str = "") -> None:
    prev = flow.state.value
    flow._reset(silence_until_ms=0)
    msg = t(msg_key)
    ctrl._speech.play_error()
    _record_diag(ctrl, "quicksave_failed", f"{msg} [stage={prev}{(' ' + detail) if detail else ''}]")
    ctrl._speech.speak_interrupt(msg, allow_duplicate=True)


def _finish(ctrl: Any, flow: QuickSaveFlow, now_ms: int) -> None:
    ironman = flow.ironman_detected
    name = flow.save_name.strip()
    flow._reset(silence_until_ms=now_ms + _POST_DONE_SILENCE_MS)
    if ironman:
        msg = t("quicksave.ironman")
        ctrl._speech.play_error()
        _record_diag(ctrl, "quicksave_ironman", msg)
        ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
        return
    msg = t("quicksave.saved", name=name) if name else t("quicksave.saved_generic")
    ctrl._speech.play_activate()
    hist = getattr(ctrl, "_notification_history", None)
    if hist is not None and callable(getattr(hist, "record", None)):
        hist.record(
            msg,
            source="system",
            priority=SpeechPriority.ALERT,
            category_key="events",
        )
    _record_diag(ctrl, "quicksave", msg)
    ctrl._speech.speak_interrupt(msg, allow_duplicate=True)


def _click_save_in_pause(ctrl: Any, flow: QuickSaveFlow, pause_scr: ScreenDialog, now_ms: int) -> None:
    btn = _find_pause_save_button(pause_scr)
    if btn is None or not btn.enabled:
        flow.ironman_detected = True
        if flow.opened_pause:
            resume_btn = _find_pause_resume_button(pause_scr)
            if resume_btn is None or not _click_widget(ctrl, resume_btn):
                _send_escape(ctrl)
            flow._enter(QuickSaveState.WAIT_RESUME, now_ms)
            return
        _finish(ctrl, flow, now_ms)
        return
    if not _click_widget(ctrl, btn):
        _fail(ctrl, flow, "quicksave.failed", detail="pause_save_click")
        return
    flow._enter(QuickSaveState.WAIT_SAVE_WINDOW, now_ms)


def _click_confirm_in_save_window(ctrl: Any, flow: QuickSaveFlow, save_scr: ScreenDialog, now_ms: int) -> None:
    extracted = _extract_default_save_name(save_scr)
    if extracted:
        flow.save_name = extracted
    btn = _find_save_window_button(save_scr)
    if btn is None or not btn.enabled:
        if flow.state != QuickSaveState.WAIT_SAVE_WINDOW:
            flow._enter(QuickSaveState.WAIT_SAVE_WINDOW, now_ms)
        return
    if not _click_widget(ctrl, btn):
        _fail(ctrl, flow, "quicksave.failed", detail="save_confirm_click")
        return
    flow.overwrite_clicked = False
    flow._enter(QuickSaveState.WAIT_SAVE_RESULT, now_ms)


def trigger_quicksave(ctrl: Any) -> bool:
    """Start manual Quick Save (Control+S); returns False when editing_mode requires passthrough."""
    if getattr(ctrl, "_editing_mode", False):
        return False
    if getattr(ctrl, "help_overlay_open", False):
        ann = getattr(ctrl, "announce_help_overlay_active", None)
        if callable(ann):
            ann()
        return True
    flow: QuickSaveFlow = ctrl._quicksave
    if flow.active:
        ctrl._speech.play_boundary()
        ctrl._speech.speak_interrupt(t("quicksave.busy"), allow_duplicate=True)
        return True

    snap = getattr(ctrl, "_last_snapshot", None)
    if snap is None or snap.status != ProviderStatus.READY:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(t("quicksave.unavailable"), allow_duplicate=True)
        return True

    if any(s.screen_key in _FRONTEND_SCREENS for s in snap.screens):
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(t("quicksave.unavailable"), allow_duplicate=True)
        return True

    save_scr = _find_screen(snap, "save_game_window")
    pause_scr = _find_screen(snap, "ingame_pausemenu")
    if _find_blocking_foreign_modal(snap) is not None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(t("quicksave.modal_blocked"), allow_duplicate=True)
        return True

    clear_vm = getattr(ctrl, "_clear_virtual_modes", None)
    if callable(clear_vm):
        clear_vm(clear_hud=True, clear_map_explorer=True)
    ctrl._pending = None

    now_ms = int(ctrl._clock_ms())
    flow._reset(silence_until_ms=0)
    ctrl._speech.speak_interrupt(t("quicksave.started"), allow_duplicate=True)

    if save_scr is not None:
        flow.opened_pause = False
        _click_confirm_in_save_window(ctrl, flow, save_scr, now_ms)
        return True

    if pause_scr is not None:
        flow.opened_pause = False
        _click_save_in_pause(ctrl, flow, pause_scr, now_ms)
        return True

    flow.opened_pause = True
    flow._enter(QuickSaveState.PENDING_OPEN_PAUSE, now_ms)
    return True


def tick_quicksave_controller(ctrl: Any, snap: UISnapshot, now_ms: int) -> None:
    """Advance the Quick Save state machine on each READY controller snapshot."""
    flow: QuickSaveFlow = ctrl._quicksave
    if not flow.active:
        return
    if any(s.screen_key in _FRONTEND_SCREENS for s in snap.screens):
        _fail(ctrl, flow, "quicksave.unavailable", detail="left_gameplay")
        return

    if flow.state == QuickSaveState.WAIT_RESUME:
        timeout_ms = _RESUME_TIMEOUT_MS
    elif flow.state == QuickSaveState.WAIT_SAVE_RESULT:
        timeout_ms = _SAVE_WRITE_TIMEOUT_MS
    else:
        timeout_ms = _STEP_TIMEOUT_MS
    if (int(now_ms) - flow.step_started_ms) > timeout_ms:
        if flow.state == QuickSaveState.WAIT_RESUME and flow.ironman_detected:
            _finish(ctrl, flow, now_ms)
        elif flow.state == QuickSaveState.PENDING_OPEN_PAUSE and _modifiers_down(ctrl):
            _fail(ctrl, flow, "quicksave.modifiers_held", detail="modifiers_timeout")
        else:
            _fail(ctrl, flow, "quicksave.timeout")
        return

    pause_scr = _find_screen(snap, "ingame_pausemenu")
    save_scr = _find_screen(snap, "save_game_window")

    if flow.state == QuickSaveState.PENDING_OPEN_PAUSE:
        if pause_scr is not None:
            _click_save_in_pause(ctrl, flow, pause_scr, now_ms)
            return
        if (int(now_ms) - flow.step_started_ms) < _ESCAPE_DEFER_MS:
            return
        if _modifiers_down(ctrl):
            return
        if not _send_escape(ctrl):
            err_key = "quicksave.modifiers_held" if _modifiers_down(ctrl) else "quicksave.failed"
            _fail(ctrl, flow, err_key, detail="send_escape_refused")
            return
        flow._enter(QuickSaveState.WAIT_PAUSE_MENU, now_ms)
        return

    if flow.state == QuickSaveState.WAIT_PAUSE_MENU:
        if pause_scr is not None:
            _click_save_in_pause(ctrl, flow, pause_scr, now_ms)
            return
        if save_scr is not None:
            _click_confirm_in_save_window(ctrl, flow, save_scr, now_ms)
            return
        if not flow.retried_pause and (int(now_ms) - flow.action_sent_ms) >= _PAUSE_RETRY_MS:
            if not _modifiers_down(ctrl):
                flow.retried_pause = True
                flow.action_sent_ms = int(now_ms)
                _send_escape(ctrl)
        return

    if flow.state == QuickSaveState.WAIT_SAVE_WINDOW:
        if save_scr is not None:
            _click_confirm_in_save_window(ctrl, flow, save_scr, now_ms)
        return

    if flow.state == QuickSaveState.WAIT_SAVE_RESULT:
        confirm_scr = _find_confirm_popup(snap)
        if confirm_scr is not None:
            flow.missing_screens_since_ms = None
            if not flow.overwrite_clicked and (int(now_ms) - flow.action_sent_ms) >= _MIN_ACTION_GAP_MS:
                pos_btn = _find_confirm_positive_button(confirm_scr)
                if pos_btn is not None and _click_widget(ctrl, pos_btn):
                    flow.overwrite_clicked = True
                    flow.step_started_ms = int(now_ms)
                    flow.action_sent_ms = int(now_ms)
            return
        if save_scr is not None:
            flow.missing_screens_since_ms = None
            return
        if pause_scr is not None and flow.opened_pause:
            flow.missing_screens_since_ms = None
            if (int(now_ms) - flow.action_sent_ms) < _MIN_ACTION_GAP_MS:
                return
            resume_btn = _find_pause_resume_button(pause_scr)
            if resume_btn is None or not _click_widget(ctrl, resume_btn):
                _send_escape(ctrl)
            flow._enter(QuickSaveState.WAIT_RESUME, now_ms)
            return
        if flow.missing_screens_since_ms is None:
            flow.missing_screens_since_ms = int(now_ms)
            return
        if (int(now_ms) - flow.missing_screens_since_ms) < _MISSING_SCREENS_FINISH_MS:
            return
        _finish(ctrl, flow, now_ms)
        return

    if flow.state == QuickSaveState.WAIT_RESUME:
        if pause_scr is None and save_scr is None:
            _finish(ctrl, flow, now_ms)
            return
        if not flow.retried_resume and (int(now_ms) - flow.action_sent_ms) >= _RESUME_RETRY_MS:
            flow.retried_resume = True
            flow.action_sent_ms = int(now_ms)
            if pause_scr is not None:
                resume_btn = _find_pause_resume_button(pause_scr)
                if resume_btn is None or not _click_widget(ctrl, resume_btn):
                    _send_escape(ctrl)
            else:
                _send_escape(ctrl)


__all__ = [
    "QuickSaveFlow",
    "QuickSaveState",
    "VK_ESCAPE",
    "tick_quicksave_controller",
    "trigger_quicksave",
]
