# -*- coding: UTF-8 -*-
"""HUD quick-open, notifications history/feed, radar and tactical war flow delegated by AccessibilityController."""

from __future__ import annotations

from typing import Any

from .hud_quick_actions import (
    HudQuickTarget,
    find_extra_buttons_expander,
    find_hud_quick_node,
    get_hud_quick_target,
    has_in_game_hud,
)
from .military_war_classifier import tactical_snapshot_to_radar_pins
from .models import (
    PendingActivation,
    ProviderStatus,
    ScreenDialog,
    UISnapshot,
    WidgetNode,
    is_widget_clickable_in_clip,
)
from .notifications_catalog import (
    NATIVE_ALT_F_SCREEN_KEYS,
    FeedEntry,
    extract_hud_notification_buckets,
    has_exact_native_alt_f_shortcut,
)
from .speech_pipeline import format_widget_announcement
from .speech_priority import (
    LiveFeedProfile,
    classify_feed_entry_priority,
    next_profile,
    profile_label_it,
)

__all__ = (
    "blocking_modal_screen",
    "complete_extra_menu_step2",
    "cycle_notification_history_filter",
    "execute_hud_quick_click",
    "is_hud_quick_open_confirmed",
    "is_notification_dismiss_confirmed",
    "navigate_notification_history",
    "open_hud_window",
    "open_notifications_category",
    "refresh_feed_history",
    "refresh_feed_tactical_world",
    "reject_if_blocking_modal",
    "reject_if_editing_mode",
    "resolve_effective_hud_toggle",
    "sync_feed_entries",
    "toggle_feed_mode",
    "toggle_hud_mode",
    "toggle_live_feed_speech",
    "toggle_map_radar",
    "toggle_outliner_focus",
    "toggle_tactical_war",
)


def sync_feed_entries(ctrl: Any, snap: UISnapshot, *, read_native: bool) -> list[FeedEntry]:
    """Refresh feed history and record newly seen entries into NotificationHistoryBuffer."""
    new_feed_msgs = ctrl._refresh_feed_history(snap, read_native=read_native)
    added = (
        list(reversed(ctrl._feed_entries[: min(len(new_feed_msgs), len(ctrl._feed_entries))]))
        if new_feed_msgs
        else []
    )
    for fe in added:
        fe_lbl = fe.format_display_label()
        ctrl._notification_history.record(
            fe_lbl,
            source="feed",
            priority=classify_feed_entry_priority(fe.category_key, fe_lbl),
            category_key=fe.category_key,
        )
        ctrl._diagnostics.record_event("feed_delta", f"feed[{fe.category_key}]: {fe_lbl}")
    return added


def toggle_live_feed_speech(ctrl: Any) -> bool:
    """Cycle automatic live-feed vocalization profile (Standard, Essential, Silent)."""
    was_silent = ctrl._live_feed_profile == LiveFeedProfile.SILENT
    ctrl._live_feed_profile = next_profile(ctrl._live_feed_profile)
    if was_silent and ctrl._live_feed_profile != LiveFeedProfile.SILENT and not ctrl._feed_mode:
        ctrl._feed_baseline_pending = True
    msg = f"Profilo feed vocali: {profile_label_it(ctrl._live_feed_profile)}."
    ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
    cb = getattr(ctrl, "_on_setting_changed", None)
    if callable(cb):
        try:
            cb("live_feed_profile", ctrl._live_feed_profile.value)
        except Exception:
            pass
    return ctrl._live_feed_speech


def navigate_notification_history(ctrl: Any, cmd: str) -> bool:
    """Read circular 100-entry notification history on the fly (prev/next/first/last)."""
    if ctrl._editing_mode:
        return ctrl._reject_if_editing_mode()
    snap = ctrl._last_snapshot
    if snap is None or snap.status != ProviderStatus.READY:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Gioco non pronto.", allow_duplicate=True)
        return True
    now = int(ctrl._clock_ms())
    if ctrl._speech.priority_engine.is_critical_speaking(now):
        return True
    if ctrl._live_feed_profile == LiveFeedProfile.SILENT and not ctrl._feed_mode:
        ctrl._sync_feed_entries(snap, read_native=True)
    outcome, msg = ctrl._notification_history.navigate(cmd)
    ctrl._speech.notify_user_action()
    if outcome in ("boundary_start", "boundary_end", "empty"):
        ctrl._speech.play_boundary()
    else:
        ctrl._speech.play_move()
    if msg:
        ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
    return True


def cycle_notification_history_filter(ctrl: Any, step: int) -> bool:
    """Cycle circular notification history category filter (Shift+PageUp/PageDown)."""
    if ctrl._editing_mode:
        return False
    snap = ctrl._last_snapshot
    if snap is None or snap.status != ProviderStatus.READY:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Gioco non pronto.", allow_duplicate=True)
        return True
    now = int(ctrl._clock_ms())
    if ctrl._speech.priority_engine.is_critical_speaking(now):
        return True
    if ctrl._live_feed_profile == LiveFeedProfile.SILENT and not ctrl._feed_mode:
        ctrl._sync_feed_entries(snap, read_native=True)
    _, label, count = ctrl._notification_history.cycle_filter(step)
    ctrl._diagnostics.record_event("history_filter", f"{label} ({count})")
    ctrl._speech.notify_user_action()
    if count == 0:
        ctrl._speech.play_boundary()
        msg = f"Filtro cronologia: {label}, nessuna notifica."
    elif count == 1:
        ctrl._speech.play_activate()
        msg = f"Filtro cronologia: {label}, 1 notifica."
    else:
        ctrl._speech.play_activate()
        msg = f"Filtro cronologia: {label}, {count} notifiche."
    ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
    return True


def toggle_hud_mode(ctrl: Any) -> bool:
    if not ctrl._hud_mode:
        if ctrl._reject_if_editing_mode() or ctrl._reject_if_blocking_modal():
            return True
    ctrl._hud_mode = not ctrl._hud_mode
    if ctrl._hud_mode:
        ctrl._map_explorer_active = False
        ctrl._map_radar_mode = False
        ctrl._sync_map_pins_mode()
        ctrl._tactical_war_mode = False
        ctrl._tactical_cache = None
        ctrl._radar_extra_pins = ()
        ctrl._feed_mode = False
        ctrl._feed_tactical_world = None
        ctrl._active_screen_key = ""
        ctrl._preferred_screen_key = ""
        ctrl._preferred_overrides_modal = False
        ctrl._transition_guard.disarm()
        snap = ctrl.poll_once()
        if snap is None or not snap.find_screen("hud_panel"):
            ctrl._speech.speak_interrupt("Pannello HUD non disponibile in questa schermata.", allow_duplicate=True)
            ctrl._hud_mode = False
    else:
        ctrl._active_screen_key = ""
        ctrl._transition_guard.disarm()
        ctrl._sync_map_pins_mode()
        ctrl._safe_park_cursor(force=False)
        ctrl._speech.speak_interrupt("Pannello HUD chiuso.", allow_duplicate=True)
        ctrl.poll_once()
    return True


def blocking_modal_screen(ctrl: Any, snapshot: UISnapshot | None = None) -> ScreenDialog | None:
    snap = snapshot if snapshot is not None else ctrl._last_snapshot
    if snap is None or snap.status != ProviderStatus.READY or not snap.screens:
        return None
    for scr in snap.screens:
        if scr.screen_key.startswith("dropdown_popup_"):
            return scr
        if scr.is_modal and scr.screen_key not in (
            "hud_panel",
            "map_radar_panel",
            "tactical_war_panel",
            "message_feed_panel",
        ):
            return scr
    return None


def reject_if_editing_mode(ctrl: Any) -> bool:
    if not ctrl._editing_mode:
        return False
    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt("Esci prima dal campo testo con Escape o Invio.", allow_duplicate=True)
    return True


def reject_if_blocking_modal(ctrl: Any, snapshot: UISnapshot | None = None) -> bool:
    modal_scr = ctrl._blocking_modal_screen(snapshot)
    if modal_scr is None:
        return False
    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt(
        f"Chiudi prima la finestra modale attiva: {modal_scr.title}",
        allow_duplicate=True,
    )
    return True


def toggle_map_radar(ctrl: Any) -> bool:
    if ctrl._map_radar_mode:
        ctrl._map_radar_mode = False
        ctrl._sync_map_pins_mode()
        ctrl._radar_extra_pins = ()
        ctrl._active_screen_key = ""
        ctrl._safe_park_cursor(force=False)
        ctrl._speech.speak_interrupt("Radar mappa chiuso.", allow_duplicate=True)
        ctrl.poll_once()
        return True
    modal_scr = ctrl._blocking_modal_screen()
    if modal_scr is not None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(f"Chiudi prima la finestra modale attiva: {modal_scr.title}", allow_duplicate=True)
        return True
    ctrl._map_radar_mode = True
    ctrl._sync_map_pins_mode()
    ctrl._map_explorer_active = False
    ctrl._hud_mode = False
    ctrl._tactical_war_mode = False
    ctrl._tactical_cache = None
    ctrl._feed_mode = False
    ctrl._feed_tactical_world = None
    ctrl._active_screen_key = ""
    ctrl._preferred_screen_key = ""
    ctrl._preferred_overrides_modal = False
    ctrl._radar_extra_pins = ()
    if ctrl._world_reader is not None and ctrl._last_snapshot is not None:
        tac_fn = getattr(ctrl._world_reader, "read_tactical_world", None)
        if callable(tac_fn):
            try:
                tw = tac_fn(max_armies=64)
                if tw is not None and getattr(tw, "in_game", False):
                    ctrl._radar_extra_pins = tactical_snapshot_to_radar_pins(
                        tw,
                        ctrl._last_snapshot.viewport_w,
                        ctrl._last_snapshot.viewport_h,
                        ctrl._map_atlas,
                    )
            except Exception:
                ctrl._radar_extra_pins = ()
    ctrl.poll_once()
    return True


def toggle_tactical_war(ctrl: Any) -> bool:
    if ctrl._tactical_war_mode:
        ctrl._tactical_war_mode = False
        ctrl._tactical_cache = None
        ctrl._active_screen_key = ""
        ctrl._safe_park_cursor(force=False)
        ctrl._speech.speak_interrupt("Vista tattica chiusa.", allow_duplicate=True)
        ctrl.poll_once()
        return True
    modal_scr = ctrl._blocking_modal_screen()
    if modal_scr is not None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(f"Chiudi prima la finestra modale attiva: {modal_scr.title}", allow_duplicate=True)
        return True
    if ctrl._world_reader is None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Lettore mondo tattico non disponibile.", allow_duplicate=True)
        return True
    tac_fn = getattr(ctrl._world_reader, "read_tactical_world", None)
    if not callable(tac_fn):
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Vista tattica non supportata da questo lettore.", allow_duplicate=True)
        return True
    tactical = tac_fn()
    if tactical is None or not tactical.in_game:
        ctrl._speech.play_error()
        reason = getattr(tactical, "error_reason", "") if tactical is not None else ""
        ctrl._speech.speak_interrupt(reason or "Vista tattica disponibile solo in partita attiva.", allow_duplicate=True)
        return True
    ctrl._tactical_war_mode = True
    ctrl._tactical_cache = tactical
    ctrl._map_explorer_active = False
    ctrl._hud_mode = False
    ctrl._map_radar_mode = False
    ctrl._sync_map_pins_mode()
    ctrl._radar_extra_pins = ()
    ctrl._feed_mode = False
    ctrl._feed_tactical_world = None
    ctrl._active_screen_key = ""
    ctrl._preferred_screen_key = ""
    ctrl._preferred_overrides_modal = False
    ctrl.poll_once()
    return True


def is_hud_quick_open_confirmed(
    snap: UISnapshot,
    pend: PendingActivation,
    bg_updated_keys: set[str],
) -> bool:
    """Return True when a HUD quick/alert activation opened/updated a window or consumed an alert."""
    if pend.screen_key not in ("", "__any_new_screen__") and snap.find_screen(pend.screen_key) is not None:
        return True
    if any(k not in ("hud_panel", "message_feed_panel") for k in bg_updated_keys):
        return True
    if pend.target_name == "action_icon" and pend.before_sig:
        parts = pend.before_sig.split(":", 2)
        try:
            old_alerts = int(parts[0]) if len(parts) >= 1 and parts[0].isdigit() else 0
            old_diplo = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
        except ValueError:
            old_alerts, old_diplo = 0, 0
        if snap.alert_count < old_alerts or snap.diplomatic_count < old_diplo:
            return True
    return False


def is_notification_dismiss_confirmed(ctrl: Any, snap: UISnapshot, pend: PendingActivation) -> bool:
    """Check whether an active alert or diplomatic item disappeared after Shift+Enter dismiss."""
    parts = (pend.before_sig or "").split(":", 2)
    try:
        old_alerts = int(parts[0]) if len(parts) >= 1 and parts[0].isdigit() else 0
        old_diplo = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    except ValueError:
        old_alerts, old_diplo = 0, 0
    if snap.alert_count < old_alerts or snap.diplomatic_count < old_diplo:
        return True
    raw_getter = getattr(ctrl._provider, "last_raw_containers", None)
    if callable(raw_getter):
        buckets = extract_hud_notification_buckets(tuple(raw_getter()))
        present_ids = {w.widget_id for w in (buckets.alert_nodes + buckets.diplomatic_nodes)}
        if pend.widget_id not in present_ids:
            return True
    return False


def refresh_feed_tactical_world(ctrl: Any) -> None:
    """Read TacticalWorldSnapshot once on Unified Center open (zero-RPM at rest)."""
    read_fn = getattr(ctrl._world_reader, "read_tactical_world", None) if ctrl._world_reader is not None else None
    if callable(read_fn):
        try:
            ctrl._feed_tactical_world = read_fn()
            return
        except Exception:
            pass
    ctrl._feed_tactical_world = None


def refresh_feed_history(ctrl: Any, snap: UISnapshot, *, read_native: bool) -> list[str]:
    """Synchronize structured native/GUI feed entries into history and return newly seen formatted labels."""
    entries_fn = (
        getattr(ctrl._world_reader, "read_native_message_feed_entries", None)
        if ctrl._world_reader is not None
        else None
    )
    legacy_fn = (
        getattr(ctrl._world_reader, "read_native_message_feed", None)
        if ctrl._world_reader is not None
        else None
    )
    has_native_feed = callable(entries_fn) or callable(legacy_fn)
    feed_entries_src: list[FeedEntry] = (
        []
        if has_native_feed
        else [FeedEntry(text=str(m)) for m in snap.feed_messages if str(m).strip()]
    )
    if has_native_feed and read_native:
        try:
            if callable(legacy_fn):
                native_msgs = legacy_fn()
                if native_msgs is not None:
                    cached_fn = getattr(ctrl._world_reader, "last_cached_feed_entries", None)
                    cached_entries = cached_fn() if callable(cached_fn) else None
                    if cached_entries is not None and tuple(e.text for e in cached_entries) == tuple(native_msgs):
                        feed_entries_src = list(cached_entries)
                    else:
                        feed_entries_src = [FeedEntry(text=str(m)) for m in native_msgs if str(m).strip()]
                else:
                    feed_entries_src = [FeedEntry(text=str(m)) for m in snap.feed_messages if str(m).strip()]
            elif callable(entries_fn):
                native_entries = entries_fn()
                if native_entries is not None:
                    feed_entries_src = list(native_entries)
                else:
                    feed_entries_src = [FeedEntry(text=str(m)) for m in snap.feed_messages if str(m).strip()]
        except Exception:
            feed_entries_src = [FeedEntry(text=str(m)) for m in snap.feed_messages if str(m).strip()]
    new_feed_msgs: list[str] = []
    for fe in feed_entries_src:
        if fe.text and fe.text not in ctrl._feed_history:
            ctrl._feed_history.insert(0, fe.text)
            ctrl._feed_entries.insert(0, fe)
            new_feed_msgs.append(fe.format_display_label())
    if len(ctrl._feed_history) > 40:
        del ctrl._feed_history[40:]
    if len(ctrl._feed_entries) > 40:
        del ctrl._feed_entries[40:]
    return new_feed_msgs


def toggle_feed_mode(ctrl: Any, *, from_alt_f: bool = False) -> bool:
    if from_alt_f and not ctrl._feed_mode:
        live_snap = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
        snap = live_snap if (live_snap is not None and live_snap.status == ProviderStatus.READY) else ctrl._last_snapshot
        if snap is not None and snap.status == ProviderStatus.READY:
            ctrl._last_snapshot = snap
            cur_scr = ctrl._select_active_screen(snap)
            if cur_scr is not None and (
                cur_scr.screen_key in NATIVE_ALT_F_SCREEN_KEYS
                or has_exact_native_alt_f_shortcut(cur_scr.active_shortcuts)
            ):
                return False
    ctrl._hud_quick_seq += 1
    if ctrl._feed_mode:
        ctrl._feed_mode = False
        ctrl._feed_tactical_world = None
        ctrl._active_screen_key = ""
        ctrl._safe_park_cursor(force=False)
        ctrl._speech.speak_interrupt("Cronologia messaggi chiusa.", allow_duplicate=True)
        ctrl.poll_once()
        return True
    modal_scr = ctrl._blocking_modal_screen()
    if modal_scr is not None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(f"Chiudi prima la finestra modale attiva: {modal_scr.title}", allow_duplicate=True)
        return True
    try:
        ctrl._feed_mode = True
        ctrl._map_explorer_active = False
        ctrl._hud_mode = False
        ctrl._map_radar_mode = False
        ctrl._sync_map_pins_mode()
        ctrl._tactical_war_mode = False
        ctrl._tactical_cache = None
        ctrl._refresh_feed_tactical_world()
        ctrl._radar_extra_pins = ()
        ctrl._active_screen_key = ""
        ctrl._preferred_screen_key = ""
        ctrl._preferred_overrides_modal = False
        ctrl.poll_once()
    except Exception:
        ctrl._feed_mode = False
        ctrl._feed_tactical_world = None
        ctrl._active_screen_key = ""
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            "Errore nell'apertura del pannello avvisi, stato ripristinato.",
            allow_duplicate=True,
        )
    return True


def toggle_outliner_focus(ctrl: Any) -> bool:
    if ctrl._reject_if_editing_mode():
        return True
    snap = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=True)
    if ctrl._reject_if_blocking_modal(snap):
        return True
    hud_scr = snap.find_screen("hud_panel") if snap else None
    if hud_scr is None:
        ctrl._speech.speak_interrupt("Outliner e HUD non disponibili.", allow_duplicate=True)
        return True
    out_idx = next((idx for idx, z in enumerate(hud_scr.zones) if z.key == "outliner"), None)
    if out_idx is None:
        ctrl._speech.speak_interrupt("Outliner chiuso, premi Q per aprirlo", allow_duplicate=True)
        return True
    ctrl._map_explorer_active = False
    ctrl._map_radar_mode = False
    ctrl._sync_map_pins_mode()
    ctrl._tactical_war_mode = False
    ctrl._tactical_cache = None
    ctrl._feed_tactical_world = None
    ctrl._radar_extra_pins = ()
    ctrl._feed_mode = False
    ctrl._clear_entity_focus()
    ctrl._hud_mode = True
    ctrl._preferred_screen_key = ""
    ctrl._preferred_overrides_modal = False
    ctrl._scroll_seq += 1
    ctrl._scroll_edge_armed = None
    ctrl._last_snapshot = snap
    ctrl._set_cursor("hud_panel", out_idx, 0)
    ctrl._active_screen_key = "hud_panel"
    ctrl._active_screen_identity = ("hud_panel", hud_scr.dialog_id, hud_scr.title)
    zone = hud_scr.zones[out_idx]
    first_txt = format_widget_announcement(zone.items[0], index=0, total=len(zone.items)) if zone.items else ""
    ctrl._speech.announce_screen_opened(f"Accesso rapido: {zone.title}", first_txt)
    return True


def resolve_effective_hud_toggle(
    target: HudQuickTarget,
    node: WidgetNode | None,
) -> tuple[bool, tuple[str, ...]]:
    if node is not None and node.name == "tehocratic_lowborn_button":
        return True, ("decisiondetail_view",)
    if node is not None and node.name == "education_button":
        return True, ("character_focus_window",)
    return target.toggle_view, target.expected_screen_keys


def execute_hud_quick_click(
    ctrl: Any,
    snap: UISnapshot,
    target: HudQuickTarget,
    node: WidgetNode,
    spoken_title: str,
) -> bool:
    if not node.enabled:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(f"Non disponibile, {spoken_title}", allow_duplicate=True)
        if node.tooltip.strip():
            ctrl._speech.speak_queue(f"Motivo: {node.tooltip}", allow_duplicate=True)
        return True
    if node.client_point is None or not is_widget_clickable_in_clip(node, snap.viewport_w, snap.viewport_h):
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            f"{spoken_title} non raggiungibile sullo schermo in questo momento.",
            allow_duplicate=True,
        )
        return True
    cur_active = ctrl._select_active_screen(snap)
    eff_toggle, eff_keys = ctrl._resolve_effective_hud_toggle(target, node)
    is_open_in_bg = any(snap.find_screen(k) is not None for k in eff_keys)
    closing_active = bool(eff_toggle and is_open_in_bg)
    close_key = (
        cur_active.screen_key
        if (cur_active is not None and cur_active.screen_key in eff_keys)
        else next(
            (k for k in eff_keys if snap.find_screen(k) is not None),
            eff_keys[0],
        )
    )
    ctrl._hud_quick_seq += 1
    ctrl._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
    if ctrl._active_screen_key in ("hud_panel", "map_radar_panel", "tactical_war_panel", "message_feed_panel"):
        ctrl._active_screen_key = ""
        ctrl._active_screen_identity = ("", 0, "")
    ctrl._preferred_screen_key = ""
    ctrl._preferred_overrides_modal = False
    ctrl._auto_hover_seq += 1
    now = int(ctrl._clock_ms())
    ctrl._pending = PendingActivation(
        action_type="hud_quick_close" if closing_active else "hud_quick_open",
        widget_id=node.widget_id,
        widget_label=spoken_title,
        screen_key=close_key if closing_active else eff_keys[0],
        before_sig=snap.scoped_signature(close_key) if closing_active else "",
        created_ms=now,
        min_confirm_ms=now + 60,
        timeout_ms=1500,
        before_open_keys=tuple(s.screen_key for s in snap.screens if s.screen_key != "hud_panel"),
        target_name=node.name,
        target_path=node.path,
    )
    ok = bool(ctrl._executor.click_widget(node, right_click=False))
    if not ok:
        ctrl._pending = None
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(f"Impossibile attivare {spoken_title}", allow_duplicate=True)
        return True
    ctrl._speech.play_activate()
    return True


def complete_extra_menu_step2(
    ctrl: Any,
    target: HudQuickTarget,
    expected_seq: int,
    retries_left: int = 1,
) -> None:
    if (
        not ctrl._enabled
        or expected_seq != ctrl._hud_quick_seq
        or ctrl._help_session.is_open
        or ctrl._editing_mode
    ):
        return
    snap = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
    if snap is None or snap.status != ProviderStatus.READY:
        return
    if ctrl._blocking_modal_screen(snap) is not None:
        return
    ctrl._last_snapshot = snap
    raw_getter = getattr(ctrl._provider, "last_raw_containers", None)
    raw_containers = tuple(raw_getter()) if callable(raw_getter) else ()
    hud_scr = snap.find_screen("hud_panel")
    node, resolved_title = find_hud_quick_node(target.key, raw_containers, hud_scr)
    if node is not None:
        ctrl._execute_hud_quick_click(snap, target, node, resolved_title or target.title_it)
        return
    if retries_left > 0:
        sched_fn = getattr(ctrl._executor, "schedule_after_delay", None)
        if callable(sched_fn):
            sched_fn(
                0.14,
                lambda: ctrl._complete_extra_menu_step2(target, expected_seq, retries_left=retries_left - 1),
            )
            return
    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt(target.unavailable_reason_it, allow_duplicate=True)


def open_hud_window(ctrl: Any, target_key: str) -> bool:
    if ctrl._editing_mode:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Esci prima dal campo testo con Escape o Invio.", allow_duplicate=True)
        return True
    target = get_hud_quick_target(target_key)
    if target is None:
        return False
    snap = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
    if snap is not None and snap.status == ProviderStatus.READY:
        ctrl._last_snapshot = snap
    else:
        snap = ctrl._last_snapshot
    if snap is None or snap.status != ProviderStatus.READY:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Gioco non pronto.", allow_duplicate=True)
        return True
    modal_scr = ctrl._blocking_modal_screen()
    if modal_scr is not None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            f"Chiudi prima la finestra modale attiva: {modal_scr.title}",
            allow_duplicate=True,
        )
        return True
    raw_getter = getattr(ctrl._provider, "last_raw_containers", None)
    raw_containers = tuple(raw_getter()) if callable(raw_getter) else ()
    hud_scr = snap.find_screen("hud_panel")
    if not has_in_game_hud(raw_containers, hud_scr is not None):
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            "Comando HUD rapido disponibile solo in partita attiva.",
            allow_duplicate=True,
        )
        return True

    node, resolved_title = find_hud_quick_node(target_key, raw_containers, hud_scr)
    eff_toggle, eff_keys = ctrl._resolve_effective_hud_toggle(target, node)
    if not eff_toggle:
        existing = next(
            (snap.find_screen(k) for k in eff_keys if snap.find_screen(k) is not None),
            None,
        )
        if existing is not None:
            cur_active = ctrl._select_active_screen(snap)
            if cur_active is not None and cur_active.screen_key == existing.screen_key:
                ctrl._speech.play_boundary()
                ctrl._speech.speak_interrupt(f"{existing.title} già aperta", allow_duplicate=True)
                return True
            ctrl._hud_quick_seq += 1
            ctrl._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
            ctrl._preferred_screen_key = existing.screen_key
            ctrl._preferred_overrides_modal = True
            ctrl._active_screen_key = existing.screen_key
            ctrl._active_screen_identity = (existing.screen_key, existing.dialog_id, existing.title)
            ctrl._last_selected_tabs_by_screen[existing.screen_key] = ctrl._selected_tab_signature(existing)
            ctrl._announce_screen_with_current(snap, existing)
            return True

    if node is not None:
        return ctrl._execute_hud_quick_click(snap, target, node, resolved_title or target.title_it)

    if target.two_step_extra_menu:
        expander = find_extra_buttons_expander(raw_containers, hud_scr)
        if (
            expander is None
            or not expander.enabled
            or expander.client_point is None
            or not is_widget_clickable_in_clip(expander, snap.viewport_w, snap.viewport_h)
        ):
            ctrl._speech.play_error()
            ctrl._speech.speak_interrupt(target.unavailable_reason_it, allow_duplicate=True)
            return True
        ctrl._hud_quick_seq += 1
        my_seq = ctrl._hud_quick_seq
        ctrl._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
        if ctrl._active_screen_key in ("hud_panel", "map_radar_panel", "tactical_war_panel", "message_feed_panel"):
            ctrl._active_screen_key = ""
            ctrl._active_screen_identity = ("", 0, "")
        ctrl._preferred_screen_key = ""
        ctrl._preferred_overrides_modal = False
        ok_exp = bool(ctrl._executor.click_widget(expander, right_click=False))
        if not ok_exp:
            ctrl._speech.play_error()
            ctrl._speech.speak_interrupt(target.unavailable_reason_it, allow_duplicate=True)
            return True
        ctrl._speech.play_activate()
        sched_fn = getattr(ctrl._executor, "schedule_after_delay", None)
        if callable(sched_fn):
            sched_fn(
                0.14,
                lambda: ctrl._complete_extra_menu_step2(target, my_seq, retries_left=1),
            )
        else:
            ctrl._complete_extra_menu_step2(target, my_seq, retries_left=1)
        return True

    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt(target.unavailable_reason_it, allow_duplicate=True)
    return True


def open_notifications_category(ctrl: Any, category: str) -> bool:
    """Open/toggle the simplified 2-zone Notifications & Chronology Center on a target zone."""
    cat = (category or "").strip().lower()
    zone_map = {
        "alerts": "active_actions",
        "priorities": "active_actions",
        "suggestions": "active_actions",
        "active_actions": "active_actions",
    }
    if cat not in zone_map:
        return False
    if ctrl._editing_mode:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Esci prima dal campo testo con Escape o Invio.", allow_duplicate=True)
        return True
    snap = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
    if snap is not None and snap.status == ProviderStatus.READY:
        ctrl._last_snapshot = snap
    else:
        snap = ctrl._last_snapshot
    if snap is None or snap.status != ProviderStatus.READY:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Gioco non pronto.", allow_duplicate=True)
        return True
    modal_scr = ctrl._blocking_modal_screen()
    if modal_scr is not None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            f"Chiudi prima la finestra modale attiva: {modal_scr.title}",
            allow_duplicate=True,
        )
        return True
    raw_getter = getattr(ctrl._provider, "last_raw_containers", None)
    raw_containers = tuple(raw_getter()) if callable(raw_getter) else ()
    hud_scr = snap.find_screen("hud_panel")
    act_scr = snap.find_screen("action_items")
    if not has_in_game_hud(raw_containers, hud_scr is not None) and act_scr is None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            "Avvisi e notifiche disponibili solo in partita attiva.",
            allow_duplicate=True,
        )
        return True

    target_zone_key = zone_map[cat]
    if ctrl._feed_mode:
        cur_scr = ctrl._select_active_screen(snap)
        cur_z, _, _, _ = ctrl._current_zone_and_item(cur_scr) if cur_scr is not None else (None, None, 0, 0)
        if cur_z is not None and cur_z.key == target_zone_key:
            ctrl._hud_quick_seq += 1
            ctrl._feed_mode = False
            ctrl._feed_tactical_world = None
            ctrl._active_screen_key = ""
            ctrl._safe_park_cursor(force=False)
            ctrl._speech.speak_interrupt("Centro avvisi chiuso.", allow_duplicate=True)
            ctrl.poll_once()
            return True

    ctrl._hud_quick_seq += 1
    try:
        ctrl._feed_mode = True
        ctrl._map_explorer_active = False
        ctrl._hud_mode = False
        ctrl._map_radar_mode = False
        ctrl._sync_map_pins_mode()
        ctrl._tactical_war_mode = False
        ctrl._tactical_cache = None
        ctrl._refresh_feed_tactical_world()
        ctrl._radar_extra_pins = ()
        ctrl._preferred_screen_key = ""
        ctrl._preferred_overrides_modal = False
        non_hud = tuple(s for s in snap.screens if s.screen_key != "hud_panel")
        ctrl._prev_open_keys = {s.screen_key for s in non_hud}
        ctrl._prev_open_instances = {s.screen_key: ctrl._norm_screen_instance(s) for s in non_hud}
        ctrl._sync_feed_entries(snap, read_native=True)
        feed_scr = ctrl._select_active_screen(snap)
    except Exception:
        ctrl._feed_mode = False
        ctrl._feed_tactical_world = None
        ctrl._active_screen_key = ""
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            "Errore nell'apertura del pannello avvisi, stato ripristinato.",
            allow_duplicate=True,
        )
        return True
    if feed_scr is None:
        return False
    z_idx = next((idx for idx, z in enumerate(feed_scr.zones) if z.key == target_zone_key), 0)
    ctrl._cursor_by_screen["message_feed_panel"] = (z_idx, 0)
    ctrl._active_screen_key = "message_feed_panel"
    ctrl._active_screen_identity = ("message_feed_panel", feed_scr.dialog_id, feed_scr.title)
    z = feed_scr.zones[z_idx]
    first_txt = format_widget_announcement(z.items[0], index=0, total=len(z.items)) if z.items else ""
    ctrl._speech.announce_screen_opened(f"{feed_scr.title}: {z.title}", first_txt)
    return True
