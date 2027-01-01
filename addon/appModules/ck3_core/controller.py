# -*- coding: UTF-8 -*-
"""Main orchestrator synchronizing CPdxGui UISnapshots, MapAtlas, HUD/Outliner, and Contract C-06."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
import re
import time
import traceback
from typing import Any, Callable, Protocol, runtime_checkable

from . import ADDON_VERSION
from .atlas_explorer import AtlasExplorerModel
from .diagnostics_session import CaptureResult, DiagnosticSessionManager, NoteAttachResult, _safe_float
from .help_catalog import (
    HelpOverlaySession,
    build_context_help_entries,
    build_global_help_categories,
    format_global_help_structured,
    format_global_help_summary,
)
from .hud_quick_actions import HudQuickTarget
import hashlib
from .list_navigation import find_next_index_by_initial
from .map_atlas import MapAtlas
from .opening_summary import (
    TransitionBurstGuard,
    build_opening_summary,
    is_heavy_transition_action,
    is_redundant_summary_or_zone,
)
from .quicksave_flow import QuickSaveFlow, tick_quicksave_controller, trigger_quicksave
from .row_actions import format_row_actions_announcement, resolve_row_actions
from .military_war_classifier import (
    build_map_radar_dialog,
    build_tactical_war_dialog,
)
from . import character_realm_flow as _character_realm_flow
from . import war_command_flow as _war_command_flow
from .gameplay_classifier import is_masked_password_placeholder
from .models import (
    PendingActivation,
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
    is_widget_clickable_in_clip,
)
from .quick_navigator import QuickNavEntry, QuickNavModel, build_quick_nav_model
from .notifications_catalog import (
    FeedEntry,
    extract_hud_notification_buckets,
)
from .speech_pipeline import (
    SpeechPipeline,
    format_disabled_activation_feedback,
    format_slider_value_text,
    format_widget_announcement,
    is_radio_toggle,
)
from .speech_priority import (
    LiveFeedProfile,
    NotificationHistoryBuffer,
    SpeechPolicy,
    SpeechPriority,
    classify_alert_priority,
    classify_feed_entry_priority,
)
from .system_and_notifications_classifier import NOTIFICATION_SCREEN_ROOTS, build_message_feed_dialog
from .tactical_map import (
    format_game_clock_status,
    short_province_target_name,
)
from .text_cleaner import (
    needs_tooltip_enrichment,
    strip_synthetic_index,
    summarize_tooltip_for_item,
)
from .window_actions_flow import (
    ensure_synthetic_center_map,
    handle_jump_to_zone,
    handle_jump_window_actions,
    handle_window_back,
    handle_window_center_map,
    handle_window_close,
)
from .window_catalog import CAMERA_ONLY_ACTION_NAMES, EVENT_SCREEN_KEYS

HEAVY_TRANSITION_TIMEOUT_MS = 12000
_TELEMETRY_TRANSITION_GRACE_MS = 1500
_ASYNC_POPUP_SCREEN_KEYS: frozenset[str] = EVENT_SCREEN_KEYS | NOTIFICATION_SCREEN_ROOTS | frozenset({"achievement_popup_window"})
_EVENT_OR_DECISION_FLOW_SCREENS: frozenset[str] = frozenset(
    {
        "decisiondetail_view",
        "decisions_view",
        "character_event",
        "letter_event",
        "activity_event",
        "marriage_interaction_window",
    }
)
_SPEED_BUTTON_NAMES: frozenset[str] = frozenset({"speed_1", "speed_2", "speed_3", "speed_4", "speed_5"})
_PASSIVE_USER_ACTIONS: frozenset[str] = frozenset(
    {
        "toggle_enabled",
        "report_status",
        "history_prev",
        "history_next",
        "history_first",
        "history_last",
        "history_filter_prev",
        "history_filter_next",
    }
)
_HUD_VOLATILE_WIDGET_NAMES: frozenset[str] = frozenset({"hud_summary_card", "play_pause_button_tutorial_uses_this"})
_SERVICE_FILTER_ZONE_SKIP: frozenset[str] = frozenset({"tabs", "tabs_and_map", "window_actions", "search_and_filters"})
_FRONTEND_OR_LOADING_SCREENS: frozenset[str] = frozenset(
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
        "mainmenu_mp_game_setup",
        "ruler_designer",
        "save_ruler_window",
        "load_ruler_window",
        "window_lobby_helper",
    }
)


from . import (
    hud_and_feed_flow as _hud_and_feed_flow,
    map_camera_flow as _map_camera_flow,
    scroll_and_controls as _scroll_and_controls,
)
from .map_camera_flow import (
    camera_matches_screen_target as _camera_matches_screen_target,
)

__all__ = (
    "AccessibilityController",
    "IActionExecutor",
    "IGameUIProvider",
    "_camera_matches_screen_target",
)


@runtime_checkable
class IGameUIProvider(Protocol):
    """Read-only memory snapshot provider contract (Contract C-03 & C-04)."""

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        ...

    def read_tooltip_only(self) -> str:
        ...

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        ...

    def last_status(self) -> ProviderStatus:
        ...

    def last_hwnd(self) -> int:
        ...

    def last_viewport(self) -> tuple[int, int]:
        ...

    def close(self) -> None:
        ...


@runtime_checkable
class IActionExecutor(Protocol):
    """Non-blocking Win32 input and Smart Hover executor (Contract C-06)."""

    def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
        ...

    def click_screen_center(self, right_click: bool = False) -> bool:
        ...

    def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
        ...

    def hover_for_tooltip(
        self,
        widget: WidgetNode,
        tooltip_reader_fn: Callable[[], str],
        on_result_cb: Callable[[str], None],
        fast_mode: bool = False,
    ) -> bool:
        ...

    def open_find_title(self, query: str) -> bool:
        ...




class AccessibilityController:
    """Coordinates read-only snapshots, cursor memory per screen, MapAtlas, and NVDA actions."""

    def __init__(
        self,
        provider: IGameUIProvider,
        executor: IActionExecutor,
        speech: SpeechPipeline,
        *,
        map_atlas: MapAtlas | None = None,
        world_reader: Any | None = None,
        clock_ms: Callable[[], int] = lambda: int(time.monotonic() * 1000),
        on_log: Callable[[str], None] | None = None,
        on_debug_event: Callable[[str, str], None] | None = None,
        addon_version: str = ADDON_VERSION,
        on_setting_changed: Callable[[str, object], None] | None = None,
    ) -> None:
        self._provider = provider
        self._executor = executor
        self._speech = speech
        self._map_atlas = map_atlas
        self._world_reader = world_reader
        self._clock_ms = clock_ms
        self._on_log = on_log
        self._on_setting_changed = on_setting_changed
        self._addon_version: str = addon_version
        self._diagnostics = DiagnosticSessionManager(addon_version=addon_version, on_event=on_debug_event)
        if getattr(self._speech, "on_speak", None) is None:
            self._speech.on_speak = lambda text, interrupt: self._diagnostics.record_event(
                "speech",
                f"{'I' if interrupt else 'Q'}: {self._sanitize_speech_for_diagnostics(text)}",
            )

        self._enabled: bool = True
        self._include_labels: bool = False
        self._opening_summary_enabled: bool = True
        self._auto_load_territories: bool = True
        self._hud_mode: bool = False
        self._map_radar_mode: bool = False
        self._tactical_war_mode: bool = False
        self._tactical_cache: Any = None
        self._world_war_menu: ScreenDialog | None = None
        self._war_feed_level = _war_command_flow.WarFeedLevel.ESSENTIAL
        self._war_alert_monitor = _war_command_flow.WarAlertMonitor()
        self._radar_extra_pins: tuple[WidgetNode, ...] = ()
        self._feed_mode: bool = False
        self._feed_tactical_world: Any = None
        self._entity_focus_screen_key: str = ""
        self._entity_focus_group_key: str = ""
        self._entity_focus_group_label: str = ""
        self._entity_focus_saved_cursor: tuple[int, int] | None = None
        self._live_feed_profile: LiveFeedProfile = LiveFeedProfile.STANDARD
        self._feed_baseline_pending: bool = False
        self._notification_history: NotificationHistoryBuffer = NotificationHistoryBuffer(capacity=100)
        self._feed_history: list[str] = []
        self._feed_entries: list[FeedEntry] = []
        self._feed_filter_key: str = "all"
        self._toast_history: list[str] = []
        self._last_alert_count: int = 0
        self._last_alert_labels: tuple[str, ...] = ()
        self._last_diplomatic_count: int = 0
        self._last_diplomatic_labels: tuple[str, ...] = ()
        self._editing_mode: bool = False
        self._editing_grace_until_ms: int = 0
        self._editing_saw_native_focus: bool = False
        self._awaiting_native_edit_escape: bool = False
        self._last_edit_state: tuple[int, str, int, int, int] | None = None
        self._map_explorer_active: bool = False
        self._map_cursor_id: str = ""
        self._map_list_ids: list[str] = []
        self._map_list_idx: int = 0
        self._map_list_label: str = ""
        self._scroll_edge_armed: tuple[Any, ...] | None = None
        self._scroll_seq: int = 0

        self._last_snapshot: UISnapshot | None = None
        self._last_status: ProviderStatus | None = None
        self._active_screen_key: str = ""
        self._preferred_screen_key: str = ""
        self._preferred_overrides_modal: bool = False
        self._prev_open_keys: set[str] = set()
        self._prev_open_instances: dict[str, tuple[int, str]] = {}
        self._last_selected_tabs_by_screen: dict[str, tuple[tuple[str, str, str], ...]] = {}
        self._quicksave = QuickSaveFlow()
        self._transition_guard = TransitionBurstGuard()
        self._cursor_by_screen: dict[str, tuple[int, int]] = {}
        self._screen_history: list[str] = []
        self._pending: PendingActivation | None = None
        self._last_hud_summary: str = ""
        self._last_toast_text: str = ""
        self._tooltip_label_cache: dict[tuple[int, str], str] = {}
        self._center_map_query_cache: dict[tuple[str, tuple[str, ...]], str] = {}
        self._active_screen_identity: tuple[str, int, str] = ("", 0, "")
        self._last_title_by_screen: dict[str, str] = {}
        self._auto_hover_seq: int = 0
        self._last_ready_pid: int = 0
        self._atlas_explorer_model: AtlasExplorerModel | None = None
        self._telemetry_silence_until_ms: int = 0
        self._hud_quick_seq: int = 0
        self._help_session: HelpOverlaySession = HelpOverlaySession()
        self._last_snapshot_ts_ms: int = 0
        self._last_poll_error: dict[str, Any] | None = None
        self._current_dispatch_cmd_id: int = 0
        self._suppress_edit_speech_diag: bool = False
        self._sync_map_pins_mode()

    def _sync_map_pins_mode(self) -> None:
        setter = getattr(self._provider, "set_map_pins_enabled", None)
        if callable(setter):
            try:
                setter(bool(self._map_radar_mode))
            except Exception:
                pass

    def _safe_park_cursor(self, force: bool = False) -> bool:
        park_fn = getattr(self._executor, "park_cursor", None)
        if not callable(park_fn):
            return False
        try:
            return bool(park_fn(force=force))
        except Exception:
            return False

    def _enrich_snapshot_window_actions(self, snap: UISnapshot) -> UISnapshot:
        """Apply fail-closed synthetic center-map fallback to eligible screens in a READY snapshot."""
        snap = _character_realm_flow.maybe_enrich_character_snapshot(self, snap)
        if (
            self._map_atlas is None
            or snap is None
            or snap.status != ProviderStatus.READY
            or not snap.screens
        ):
            return snap
        new_screens = tuple(
            ensure_synthetic_center_map(s, self._map_atlas, cache=self._center_map_query_cache)
            for s in snap.screens
        )
        if all(ns is os for ns, os in zip(new_screens, snap.screens)):
            return snap
        return replace(snap, screens=new_screens)

    def _clear_entity_focus(self, *, restore_cursor: bool = True) -> None:
        """Reset single-entity focus view state, restoring the original screen cursor when saved."""
        if (
            restore_cursor
            and self._entity_focus_screen_key
            and self._entity_focus_saved_cursor is not None
        ):
            self._cursor_by_screen[self._entity_focus_screen_key] = self._entity_focus_saved_cursor
        self._entity_focus_screen_key = ""
        self._entity_focus_group_key = ""
        self._entity_focus_group_label = ""
        self._entity_focus_saved_cursor = None

    def _clear_virtual_modes(
        self,
        *,
        clear_hud: bool = True,
        clear_map_explorer: bool = True,
    ) -> None:
        """Reset all virtual overlay and map explorer mode flags consistently."""
        if clear_hud:
            self._hud_mode = False
        self._map_radar_mode = False
        self._tactical_war_mode = False
        self._tactical_cache = None
        self._world_war_menu = None
        self._feed_tactical_world = None
        self._radar_extra_pins = ()
        self._feed_mode = False
        self._clear_entity_focus()
        self._awaiting_native_edit_escape = False
        if clear_map_explorer:
            self._map_explorer_active = False
            self._map_list_ids = []
            self._map_list_idx = 0
        self._sync_map_pins_mode()

    def _reset_session_state(self) -> None:
        """Clear transient navigation, feed, and screen caches on disconnect or PID change."""
        self._feed_history.clear()
        self._feed_entries.clear()
        self._feed_filter_key = "all"
        self._toast_history.clear()
        self._feed_baseline_pending = False
        self._notification_history.clear()
        self._speech.priority_engine.reset()
        self._feed_tactical_world = None
        self._cursor_by_screen.clear()
        self._screen_history.clear()
        self._last_title_by_screen.clear()
        self._last_hud_summary = ""
        self._last_toast_text = ""
        self._prev_open_keys.clear()
        self._prev_open_instances.clear()
        self._last_selected_tabs_by_screen.clear()
        self._scroll_edge_armed = None
        self._scroll_seq += 1
        self._active_screen_key = ""
        self._preferred_screen_key = ""
        self._preferred_overrides_modal = False
        self._active_screen_identity = ("", 0, "")
        self._editing_mode = False
        self._editing_grace_until_ms = 0
        self._editing_saw_native_focus = False
        self._last_edit_state = None
        self._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
        self._quicksave.cancel()
        self._transition_guard.reset()
        if self._world_reader is not None:
            inv_fn = getattr(self._world_reader, "invalidate_cache", None)
            if callable(inv_fn):
                inv_fn()
        self._last_alert_count = 0
        self._last_alert_labels = ()
        self._last_diplomatic_count = 0
        self._last_diplomatic_labels = ()
        self._telemetry_silence_until_ms = 0
        self._hud_quick_seq += 1
        self._pending = None
        self._help_session.reset()
        self._reset_tooltip_cache()
        _character_realm_flow.reset(self)

    @staticmethod
    def _is_heavy_transition_action(screen_key: str, item: WidgetNode) -> bool:
        """Return True for resign/exit/start/load actions whose UI transition takes several seconds."""
        return is_heavy_transition_action(screen_key, item, _FRONTEND_OR_LOADING_SCREENS)

    def _reset_tooltip_cache(self) -> None:
        self._tooltip_label_cache.clear()
        self._auto_hover_seq += 1

    def _enrich_item_for_speech(self, item: WidgetNode) -> tuple[WidgetNode, bool]:
        cache_key = (item.widget_id, item.label)
        cached = self._tooltip_label_cache.get(cache_key)
        if cached:
            return (replace(item, label=cached), True)
        if needs_tooltip_enrichment(
            item.label,
            name=item.name,
            kind_value=item.kind.value,
            path=item.path,
            interactive=item.interactive,
        ):
            static_tip = item.tooltip.strip()
            if static_tip:
                merged, _ = summarize_tooltip_for_item(item.label, item.tooltip)
                if merged:
                    self._tooltip_label_cache[cache_key] = merged
                    return (replace(item, label=merged), True)
            stripped = strip_synthetic_index(item.label)
            if stripped and stripped != item.label:
                return (replace(item, label=stripped), False)
            return (item, False)
        return (item, True)

    def _can_defer_item_speech(self, snap: UISnapshot | None, item: WidgetNode | None) -> bool:
        if snap is None or item is None:
            return False
        if self._pending is not None or self._map_explorer_active or self._editing_mode:
            return False
        if bool(item.tooltip.strip()):
            return False
        if (item.widget_id, item.label) in self._tooltip_label_cache:
            return False
        if not needs_tooltip_enrichment(
            item.label,
            name=item.name,
            kind_value=item.kind.value,
            path=item.path,
            interactive=item.interactive,
        ):
            return False
        return is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h)

    def _emit_item_announcement(
        self,
        item: WidgetNode,
        *,
        index: int,
        total: int,
        use_queue: bool,
        prefix: str = "",
        resolved_label: str = "",
    ) -> None:
        if resolved_label:
            spoken_item = replace(item, label=resolved_label)
        else:
            spoken_item, _ = self._enrich_item_for_speech(item)
        text = format_widget_announcement(spoken_item, index=index, total=total)
        if prefix:
            text = f"{prefix}, {text}"
        if use_queue:
            self._speech.speak_queue(text, allow_duplicate=True)
        else:
            self._speech.speak_interrupt(text, allow_duplicate=True)

    def _request_deferred_item_speech(
        self,
        snap: UISnapshot | None,
        scr: ScreenDialog,
        zone: ScreenZone,
        item: WidgetNode,
        *,
        index: int,
        use_queue: bool = False,
        zone_prefix: str = "",
    ) -> None:
        self._auto_hover_seq += 1
        req_seq = self._auto_hover_seq
        orig_key = (item.widget_id, item.label)
        target_screen_key = scr.screen_key
        target_widget_id = item.widget_id
        orig_label = item.label
        total = len(zone.items)

        def _on_auto_tooltip(raw_tip: str) -> None:
            merged_lbl, _ = summarize_tooltip_for_item(orig_label, raw_tip)
            matched_hover = bool(getattr(reader, "last_hover_matched", True))
            cur_snap = self._last_snapshot
            in_clip = True if cur_snap is None else is_widget_clickable_in_clip(item, cur_snap.viewport_w, cur_snap.viewport_h)
            if merged_lbl and matched_hover and in_clip and self._active_screen_key == target_screen_key:
                self._tooltip_label_cache[orig_key] = merged_lbl
            if (
                not self._enabled
                or req_seq != self._auto_hover_seq
                or self._pending is not None
                or self._map_explorer_active
                or self._editing_mode
                or self._active_screen_key != target_screen_key
            ):
                return
            cur_snap = self._last_snapshot
            cur_scr = self._select_active_screen(cur_snap) if cur_snap is not None else None
            cur_zone, cur_item, _, cur_idx = self._current_zone_and_item(cur_scr)
            if cur_zone is None or cur_item is None or cur_item.widget_id != target_widget_id:
                return
            self._emit_item_announcement(
                cur_item,
                index=cur_idx,
                total=len(cur_zone.items),
                use_queue=use_queue,
                prefix=zone_prefix,
                resolved_label=merged_lbl,
            )

        reader = self._make_verified_tooltip_reader(item.widget_id)
        started = self._executor.hover_for_tooltip(
            item,
            reader,
            _on_auto_tooltip,
            fast_mode=True,
        )
        if not started:
            self._emit_item_announcement(
                item,
                index=index,
                total=total,
                use_queue=use_queue,
                prefix=zone_prefix,
            )

    def _speak_item_or_defer(
        self,
        snap: UISnapshot | None,
        scr: ScreenDialog,
        zone: ScreenZone,
        item: WidgetNode,
        *,
        index: int,
        use_queue: bool = False,
        text_prefix: str = "",
    ) -> None:
        if self._can_defer_item_speech(snap, item):
            self._request_deferred_item_speech(
                snap,
                scr,
                zone,
                item,
                index=index,
                use_queue=use_queue,
                zone_prefix="" if use_queue else text_prefix,
            )
            return
        self._auto_hover_seq += 1
        self._emit_item_announcement(
            item,
            index=index,
            total=len(zone.items),
            use_queue=use_queue,
            prefix=text_prefix,
        )

    @staticmethod
    def _norm_screen_instance(scr: ScreenDialog) -> tuple[int, str]:
        if scr.screen_key == "load_screen":
            return (0, "")
        return (scr.dialog_id, scr.title)

    @staticmethod
    def _selected_tab_signature(scr: ScreenDialog) -> tuple[tuple[str, str, str], ...]:
        all_tabs = [w for w in scr.all_items if w.kind == WidgetKind.TAB]
        name_counts = Counter((w.zone_key, w.name) for w in all_tabs if w.name)
        sig: list[tuple[str, str, str]] = []
        for tab_idx, w in enumerate(all_tabs):
            if not w.selected:
                continue
            if w.name and name_counts[(w.zone_key, w.name)] == 1:
                ident = w.name
            else:
                ident = f"{tab_idx}:{w.label or w.name}"
            sig.append((w.zone_key, ident, w.label))
        return tuple(sig)

    @staticmethod
    def _resolve_tab_target_zone(scr: ScreenDialog, tab_entry: tuple[str, str, str]) -> int:
        return _character_realm_flow.resolve_tab_target_zone(scr, tab_entry)

    def _announce_screen_with_current(self, snap: UISnapshot, scr: ScreenDialog) -> None:
        if scr.screen_key == "load_screen":
            self._auto_hover_seq += 1
            self._speech.announce_screen_opened(scr.title, "")
            return
        zone, first_it, _, i_idx = self._current_zone_and_item(scr)
        summary = build_opening_summary(scr) if self._opening_summary_enabled else ""
        if zone is not None and first_it is not None and self._can_defer_item_speech(snap, first_it):
            z_pfx = zone.title if (len(scr.zones) > 1 and i_idx == 0) else ""
            deferred_ctx = " ".join(
                p for p in (z_pfx, first_it.label, first_it.secondary_text) if p
            )
            if summary and not is_redundant_summary_or_zone(summary, scr.title, deferred_ctx):
                self._speech.announce_screen_opened(scr.title, summary)
            else:
                self._speech.announce_screen_opened(scr.title, "")
            self._request_deferred_item_speech(
                snap,
                scr,
                zone,
                first_it,
                index=i_idx,
                use_queue=True,
                zone_prefix=z_pfx,
            )
        else:
            self._auto_hover_seq += 1
            current_txt = self._format_current(scr)
            if summary and not is_redundant_summary_or_zone(summary, scr.title, current_txt):
                detail = f"{summary}. {current_txt}" if current_txt else summary
            else:
                detail = current_txt
            self._speech.announce_screen_opened(scr.title, detail)

    def trigger_quicksave(self) -> bool:
        return trigger_quicksave(self)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def include_labels(self) -> bool:
        return self._include_labels

    @property
    def editing_mode(self) -> bool:
        return self._editing_mode

    @property
    def help_overlay_open(self) -> bool:
        return self._help_session.is_open

    def announce_help_overlay_active(self) -> None:
        self._speech.speak_interrupt(
            "Guida comandi aperta. Usa Frecce Su e Giù, Invio, Backspace oppure Escape per chiudere.",
            allow_duplicate=True,
        )

    @property
    def hud_mode(self) -> bool:
        return self._hud_mode

    @property
    def map_explorer_active(self) -> bool:
        return self._map_explorer_active

    @property
    def _live_feed_speech(self) -> bool:
        return self._live_feed_profile != LiveFeedProfile.SILENT

    @_live_feed_speech.setter
    def _live_feed_speech(self, enabled: bool) -> None:
        was_silent = self._live_feed_profile == LiveFeedProfile.SILENT
        self._live_feed_profile = LiveFeedProfile.STANDARD if enabled else LiveFeedProfile.SILENT
        if was_silent and enabled and not self._feed_mode:
            self._feed_baseline_pending = True

    @property
    def _war_alerts_enabled(self) -> bool:
        return self._war_feed_level != _war_command_flow.WarFeedLevel.OFF

    @_war_alerts_enabled.setter
    def _war_alerts_enabled(self, enabled: bool) -> None:
        self._war_feed_level = (
            _war_command_flow.WarFeedLevel.ESSENTIAL
            if enabled
            else _war_command_flow.WarFeedLevel.OFF
        )

    @property
    def live_feed_profile(self) -> LiveFeedProfile:
        return self._live_feed_profile

    @property
    def live_feed_speech(self) -> bool:
        return self._live_feed_speech

    @property
    def last_snapshot(self) -> UISnapshot | None:
        return self._last_snapshot

    @property
    def active_screen_key(self) -> str:
        return self._active_screen_key

    def _log(self, msg: str) -> None:
        if self._on_log is not None:
            self._on_log(msg)

    def _build_entity_focus_screen(self, base_scr: ScreenDialog) -> ScreenDialog | None:
        """Return a virtual single-zone ScreenDialog isolating widgets of the focused entity."""
        if not self._entity_focus_group_key or base_scr.screen_key != self._entity_focus_screen_key:
            return None
        pre_items = base_scr.detail_items_for_group(self._entity_focus_group_key)
        src = pre_items if pre_items else tuple(
            w for z in base_scr.zones for w in z.items if w.group_key == self._entity_focus_group_key
        )
        seen_ids: set[int] = set()
        matched = [w for w in src if w.widget_id not in seen_ids and not seen_ids.add(w.widget_id)]
        if not matched:
            return None
        lbl = self._entity_focus_group_label or matched[0].group_label or "Entità"
        focus_zone = ScreenZone("entity_focus", f"Dettaglio {lbl}", tuple(matched), scrollable=any(w.scrollable for w in matched))
        return replace(base_scr, zones=(focus_zone,))

    def _select_active_base_screen(self, snap: UISnapshot) -> ScreenDialog | None:
        top = snap.screens[0] if snap.screens else None
        if top is not None and top.screen_key.startswith("dropdown_popup_"):
            return top
        if top is not None and top.is_modal and top.screen_key not in (
            "hud_panel",
            "map_radar_panel",
            "tactical_war_panel",
            "message_feed_panel",
        ):
            if self._preferred_overrides_modal and self._preferred_screen_key:
                chosen = snap.find_screen(self._preferred_screen_key)
                if chosen is not None:
                    return chosen
            return top
        if self._world_war_menu is not None:
            return self._world_war_menu
        if self._tactical_war_mode and self._tactical_cache is not None:
            raw_getter = getattr(self._provider, "last_raw_containers", None)
            wb, qa = _war_command_flow.extract_hud_war_banners_and_actions(tuple(raw_getter())) if callable(raw_getter) else ((), ())
            return build_tactical_war_dialog(
                self._tactical_cache, snap.viewport_w, snap.viewport_h, self._map_atlas,
                hud_war_banners=wb, hud_quick_actions=qa,
            )
        if self._map_radar_mode:
            return build_map_radar_dialog(
                snap.map_pins,
                snap.viewport_w,
                snap.viewport_h,
                extra_pins=self._radar_extra_pins,
            )
        if self._feed_mode:
            act_scr = snap.find_screen("action_items")
            act_nodes = tuple(w for w in act_scr.all_items if w.interactive) if act_scr else ()
            raw_getter = getattr(self._provider, "last_raw_containers", None)
            raws = tuple(raw_getter()) if callable(raw_getter) else ()
            buckets = extract_hud_notification_buckets(raws)
            feed_payload = tuple(self._feed_entries) if self._feed_entries else tuple(self._feed_history)
            return build_message_feed_dialog(
                feed_payload,
                self._last_hud_summary,
                snap.alert_count,
                action_nodes=act_nodes,
                alert_nodes=buckets.alert_nodes,
                diplomatic_nodes=buckets.diplomatic_nodes,
                suggestions_button=buckets.suggestions_button,
                unread_suggestions_count=buckets.unread_suggestions_count,
                has_dangerous_suggestion=buckets.has_dangerous_suggestion,
                banner_nodes=buckets.banner_nodes,
                progress_items=buckets.progress_items,
                tactical_world=self._feed_tactical_world,
                toast_history=tuple(self._toast_history),
                feed_filter_key=self._feed_filter_key,
            )
        if top is None:
            return None
        if top.screen_key == "hud_panel":
            return top
        if self._preferred_screen_key:
            chosen = snap.find_screen(self._preferred_screen_key)
            if chosen is not None and (chosen.is_modal or not top.is_modal or self._preferred_overrides_modal):
                return chosen
        return top

    def _select_active_screen(self, snap: UISnapshot) -> ScreenDialog | None:
        base_scr = self._select_active_base_screen(snap)
        if base_scr is None:
            return None
        if self._entity_focus_group_key and not base_scr.screen_key.startswith("dropdown_popup_"):
            focused = self._build_entity_focus_screen(base_scr)
            if focused is not None:
                return focused
        return base_scr

    def _get_cursor(self, scr: ScreenDialog) -> tuple[int, int]:
        if not scr.zones:
            return (0, 0)
        z_idx, i_idx = self._cursor_by_screen.get(scr.screen_key, (0, 0))
        z_idx = max(0, min(z_idx, len(scr.zones) - 1))
        items = scr.zones[z_idx].items
        if not items:
            for alt_z, z in enumerate(scr.zones):
                if z.items:
                    return (alt_z, 0)
            return (z_idx, 0)
        i_idx = max(0, min(i_idx, len(items) - 1))
        return (z_idx, i_idx)

    def _set_cursor(self, screen_key: str, z_idx: int, i_idx: int) -> None:
        self._cursor_by_screen[screen_key] = (z_idx, i_idx)

    def _focus_lobby_selected_ruler(self, scr: ScreenDialog) -> None:
        """Move cursor to the selected_ruler card on lobbyview after ruler selection."""
        if scr.screen_key != "lobbyview":
            return
        ruler_z_idx = next(
            (idx for idx, z in enumerate(scr.zones) if z.key == "selected_ruler" and z.items),
            None,
        )
        if ruler_z_idx is not None:
            self._set_cursor("lobbyview", ruler_z_idx, 0)

    def _current_zone_and_item(self, scr: ScreenDialog | None) -> tuple[ScreenZone | None, WidgetNode | None, int, int]:
        if scr is None or not scr.zones:
            return (None, None, 0, 0)
        z_idx, i_idx = self._get_cursor(scr)
        zone = scr.zones[z_idx]
        if not zone.items:
            return (zone, None, z_idx, 0)
        return (zone, zone.items[i_idx], z_idx, i_idx)

    def _format_current(self, scr: ScreenDialog) -> str:
        zone, item, _, i_idx = self._current_zone_and_item(scr)
        if zone is None or item is None:
            return "Nessun controllo disponibile"
        spoken_item, _ = self._enrich_item_for_speech(item)
        text = format_widget_announcement(spoken_item, index=i_idx, total=len(zone.items))
        if len(scr.zones) > 1 and i_idx == 0:
            return f"{zone.title}, {text}"
        return text

    @staticmethod
    def _find_widget_in_screen(scr: ScreenDialog, widget_id: int) -> WidgetNode | None:
        for it in scr.all_items:
            if it.widget_id == widget_id:
                return it
        return None

    def _resolve_active_editbox(
        self, snap: UISnapshot | None, active_scr: ScreenDialog | None
    ) -> WidgetNode | None:
        """Resolve active EDIT widget prioritizing native focus over reordered zone cursors."""
        if snap is not None and snap.focused_widget_id > 0 and active_scr is not None:
            cand = self._find_widget_in_screen(active_scr, snap.focused_widget_id)
            if cand is not None and cand.kind == WidgetKind.EDIT:
                return cand
        if active_scr is not None:
            foc = next(
                (w for w in active_scr.all_items if w.kind == WidgetKind.EDIT and w.has_native_focus),
                None,
            )
            if foc is not None:
                return foc
            _, cur_it, _, _ = self._current_zone_and_item(active_scr)
            if cur_it is not None and cur_it.kind == WidgetKind.EDIT:
                return cur_it
        return None

    @staticmethod
    def _editbox_raw_value(ed: WidgetNode) -> str:
        """Return raw text string without falling back to synthetic mask placeholders on passwords."""
        if ed.edit_is_password:
            return ed.edit_raw_text
        return ed.edit_raw_text if (ed.edit_raw_text or not ed.edit_text) else ed.edit_text

    def _sanitize_speech_for_diagnostics(self, text: str) -> str:
        """Redact non-password user editbox contents from diagnostic ring buffer."""
        raw = str(text or "")
        if not raw:
            return ""
        if getattr(self, "_editing_mode", False) or getattr(self, "_suppress_edit_speech_diag", False):
            return "[modifica testo redatta]"
        snap = getattr(self, "_last_snapshot", None)
        if snap is None:
            return raw
        tokens: list[str] = []
        for s in snap.screens:
            for it in s.all_items:
                if it.kind == WidgetKind.EDIT:
                    for cand in (it.edit_text, it.edit_raw_text):
                        val = (cand or "").strip()
                        if len(val) >= 3 and not (it.edit_is_password and is_masked_password_placeholder(val)):
                            tokens.append(val)
        if not tokens:
            return raw
        pattern = re.compile("|".join(re.escape(t) for t in sorted(set(tokens), key=len, reverse=True)))
        return pattern.sub(lambda m: f"[redatto, {len(m.group(0))} caratteri]", raw)

    @staticmethod
    def _hud_filtered_signature(scr: ScreenDialog) -> str:
        """Compute HUD signature excluding volatile clock/resource nodes."""
        h = hashlib.sha1()
        h.update(f"|{scr.screen_key}|{scr.title}|{int(scr.is_modal)}".encode("utf-8", errors="ignore"))
        for z in scr.zones:
            filtered = [it for it in z.items if it.name not in _HUD_VOLATILE_WIDGET_NAMES]
            h.update(f"|Z:{z.key}:{len(filtered)}".encode("utf-8"))
            for it in filtered:
                pval = f"{it.progress_val:.2f}" if it.progress_val is not None else ""
                dopen = "" if it.dropdown_open is None else str(int(it.dropdown_open))
                dsel = "" if it.dropdown_selected_index is None else str(it.dropdown_selected_index)
                h.update(
                    f"|{it.widget_id}:{it.label}:{it.secondary_text}:{int(it.enabled)}:{int(it.selected)}:{it.edit_text}:{pval}:{dopen}:{dsel}".encode(
                        "utf-8", errors="ignore"
                    )
                )
        return h.hexdigest()[:16]

    def _poll_editbox_live_diff(self, snap: UISnapshot, active_scr: ScreenDialog | None) -> None:
        """Announce incremental typing, deletion, caret movement, and selection on focused editbox."""
        self._suppress_edit_speech_diag = True
        try:
            self._poll_editbox_live_diff_inner(snap, active_scr)
        finally:
            self._suppress_edit_speech_diag = False

    def _poll_editbox_live_diff_inner(self, snap: UISnapshot, active_scr: ScreenDialog | None) -> None:
        if not snap.focused_is_editbox:
            self._last_edit_state = None
            return
        ed = self._resolve_active_editbox(snap, active_scr)
        if ed is None:
            return
        txt = self._editbox_raw_value(ed)
        caret = max(0, min(len(txt), ed.edit_caret_pos))
        sel_s = max(0, min(len(txt), ed.edit_sel_start))
        sel_l = ed.edit_sel_len
        cur_state = (ed.widget_id, txt, caret, sel_s, sel_l)
        prev = self._last_edit_state
        self._last_edit_state = cur_state
        if prev is None or prev[0] != ed.widget_id:
            return
        _, prev_txt, prev_c, prev_ss, prev_sl = prev
        if txt != prev_txt:
            pref = 0
            min_len = min(len(prev_txt), len(txt))
            while pref < min_len and prev_txt[pref] == txt[pref]:
                pref += 1
            suff = 0
            while (pref + suff) < len(prev_txt) and (pref + suff) < len(txt) and prev_txt[len(prev_txt) - 1 - suff] == txt[len(txt) - 1 - suff]:
                suff += 1
            removed = prev_txt[pref : len(prev_txt) - suff]
            added = txt[pref : len(txt) - suff]
            if added and not removed:
                if ed.edit_is_password:
                    msg_add = "asterisco" if len(added) == 1 else f"{len(added)} asterischi"
                else:
                    msg_add = "spazio" if added == " " else added
                self._speech.speak_interrupt(msg_add, allow_duplicate=True)
            elif removed and not added and (len(removed) == 1 or txt):
                if ed.edit_is_password:
                    msg_rem = "asterisco" if len(removed) == 1 else f"{len(removed)} asterischi"
                else:
                    msg_rem = "spazio" if removed == " " else removed
                verb = "cancellato" if len(removed) == 1 else "cancellati"
                self._speech.speak_interrupt(f"{verb} {msg_rem}", allow_duplicate=True)
            elif not txt:
                self._speech.speak_interrupt("campo svuotato", allow_duplicate=True)
            else:
                out_t = f"{len(txt)} caratteri" if ed.edit_is_password else added
                self._speech.speak_interrupt(out_t, allow_duplicate=True)
            return
        if sel_l != 0 and (sel_s, sel_l) != (prev_ss, prev_sl):
            a = max(0, min(len(txt), min(sel_s, sel_s + sel_l)))
            b = max(0, min(len(txt), max(sel_s, sel_s + sel_l)))
            if b > a:
                sel_txt = f"{b - a} caratteri selezionati" if ed.edit_is_password else f"selezionato {txt[a:b]}"
                self._speech.speak_interrupt(sel_txt, allow_duplicate=True)
            return
        if prev_sl != 0 and sel_l == 0:
            self._speech.speak_interrupt("selezione annullata", allow_duplicate=True)
            return
        if caret != prev_c:
            if caret >= len(txt):
                self._speech.speak_interrupt("fine riga", allow_duplicate=True)
            else:
                ch = txt[caret]
                ch_msg = "asterisco" if ed.edit_is_password else ("spazio" if ch == " " else ch)
                self._speech.speak_interrupt(ch_msg, allow_duplicate=True)

    def poll_once(self) -> UISnapshot | None:
        """Read live UI snapshot and detect screen transitions or pending action confirmations."""
        if not self._enabled:
            return None
        prev_snap = self._last_snapshot
        self._sync_map_pins_mode()
        snap = self._provider.read_snapshot(include_labels=self._include_labels, hud_mode=self._hud_mode)
        snap = self._enrich_snapshot_window_actions(snap)
        self._last_snapshot = snap
        if snap.status == ProviderStatus.READY:
            self._last_snapshot_ts_ms = int(self._clock_ms())

        if snap.version_banner:
            self._last_hud_summary = snap.version_banner

        if snap.status != self._last_status:
            self._last_status = snap.status
            detail_suf = f" ({snap.error_detail})" if snap.error_detail else ""
            self._log(f"Provider status verso {snap.status.value}{detail_suf}")
            self._diagnostics.record_event("status", f"Stato lettore: {snap.status.value}{detail_suf}")

        if self._help_session.is_open:
            if snap.status == ProviderStatus.NOT_RUNNING or (
                snap.status != ProviderStatus.READY and self._help_session.mode == "context_items"
            ):
                self._help_session.reset()
        if snap.status != ProviderStatus.READY:
            self._active_screen_key = ""
            self._preferred_screen_key = ""
            self._preferred_overrides_modal = False
            self._active_screen_identity = ("", 0, "")
            self._last_title_by_screen.clear()
            self._reset_tooltip_cache()
            self._center_map_query_cache.clear()
            self._prev_open_keys.clear()
            self._prev_open_instances.clear()
            self._last_selected_tabs_by_screen.clear()
            self._scroll_edge_armed = None
            self._scroll_seq += 1
            self._last_toast_text = ""
            self._toast_history.clear()
            self._feed_entries.clear()
            self._feed_filter_key = "all"
            self._notification_history.clear()
            self._speech.priority_engine.reset()
            self._editing_mode = False
            self._editing_grace_until_ms = 0
            self._editing_saw_native_focus = False
            self._last_edit_state = None
            self._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
            self._last_alert_count = 0
            self._last_alert_labels = ()
            self._last_diplomatic_count = 0
            self._last_diplomatic_labels = ()
            self._telemetry_silence_until_ms = 0
            self._hud_quick_seq += 1
            self._pending = None
            self._quicksave.cancel()
            self._transition_guard.reset()
            _character_realm_flow.reset(self)
            self._war_alert_monitor.reset()
            if self._world_reader is not None:
                inv_fn = getattr(self._world_reader, "invalidate_cache", None)
                if callable(inv_fn):
                    inv_fn()
            return snap

        now = int(self._clock_ms())
        if snap.pid > 0 and self._last_ready_pid > 0 and snap.pid != self._last_ready_pid:
            self._reset_session_state()
            prev_snap = None
        if snap.pid > 0:
            self._last_ready_pid = snap.pid
        if self._quicksave.active:
            tick_quicksave_controller(self, snap, now)
        if not self._quicksave.is_silencing(now):
            _war_command_flow.poll_war_alerts(self, snap, now)
        if self._editing_mode:
            if snap.focused_is_editbox:
                self._editing_saw_native_focus = True
                self._editing_grace_until_ms = 0
            elif (snap.focused_widget_id > 0 or self._editing_saw_native_focus) and now >= self._editing_grace_until_ms:
                self._editing_mode = False
                self._editing_grace_until_ms = 0
                self._editing_saw_native_focus = False
                if self._awaiting_native_edit_escape:
                    self._awaiting_native_edit_escape = False
                    self._speech.speak_interrupt("Modifica testo terminata", allow_duplicate=True)
        elif self._awaiting_native_edit_escape and not snap.focused_is_editbox:
            self._awaiting_native_edit_escape = False
            self._speech.speak_interrupt("Modifica testo terminata", allow_duplicate=True)

        same_live_session = (
            prev_snap is not None
            and prev_snap.status == ProviderStatus.READY
            and prev_snap.pid == snap.pid
        )
        in_frontend_or_loading = any(s.screen_key in _FRONTEND_OR_LOADING_SCREENS for s in snap.screens)
        if in_frontend_or_loading:
            self._feed_history.clear()
            self._feed_entries.clear()
            self._feed_filter_key = "all"
            self._toast_history.clear()
            self._notification_history.clear()
            self._speech.priority_engine.reset()
            self._last_alert_count = snap.alert_count
            self._last_alert_labels = snap.alert_labels
            self._last_diplomatic_count = snap.diplomatic_count
            self._last_diplomatic_labels = snap.diplomatic_labels
            self._last_toast_text = snap.toast_text
            self._feed_baseline_pending = False
            self._telemetry_silence_until_ms = now + _TELEMETRY_TRANSITION_GRACE_MS
        else:
            telemetry_silenced = now < self._telemetry_silence_until_ms or self._quicksave.is_silencing(now)
            modal_open_for_feed = self._blocking_modal_screen(snap) is not None
            newly_added_entries = self._sync_feed_entries(snap, read_native=(self._feed_mode or self._live_feed_speech))
            skip_baseline_burst = self._feed_baseline_pending
            if (self._feed_mode or self._live_feed_speech) and self._feed_baseline_pending:
                self._feed_baseline_pending = False

            if (
                not telemetry_silenced
                and same_live_session
                and not skip_baseline_burst
                and newly_added_entries
                and not self._map_explorer_active
            ):
                critical_feeds: list[FeedEntry] = []
                relevant_feeds: list[FeedEntry] = []
                for fe in newly_added_entries:
                    fe_lbl = fe.format_display_label()
                    fe_prio = classify_feed_entry_priority(fe.category_key, fe_lbl)
                    if fe_prio == SpeechPriority.CRITICAL:
                        critical_feeds.append(fe)
                    elif fe_prio >= SpeechPriority.FEED:
                        relevant_feeds.append(fe)
                for fe in critical_feeds:
                    fm = fe.format_display_label()
                    self._speech.speak_prioritized(
                        f"Feed urgente: {fm}",
                        SpeechPriority.CRITICAL,
                        SpeechPolicy.INTERRUPT_LOWER_OR_EQUAL,
                        editing_mode=self._editing_mode,
                        modal_open=modal_open_for_feed,
                        help_open=self._help_session.is_open,
                        profile=self._live_feed_profile,
                        dedupe_key=fm,
                    )
                if len(relevant_feeds) >= 3:
                    first_fm = relevant_feeds[0].format_display_label()
                    burst_msg = f"Feed: {len(relevant_feeds)} nuovi messaggi di gioco, primo: {first_fm}"
                    self._speech.speak_prioritized(
                        burst_msg,
                        SpeechPriority.FEED,
                        SpeechPolicy.QUEUE_IF_BUSY,
                        editing_mode=self._editing_mode,
                        modal_open=modal_open_for_feed,
                        help_open=self._help_session.is_open,
                        profile=self._live_feed_profile,
                        dedupe_key=f"burst:{first_fm}",
                    )
                else:
                    for fe in relevant_feeds:
                        fm = fe.format_display_label()
                        self._speech.speak_prioritized(
                            f"Feed: {fm}",
                            SpeechPriority.FEED,
                            SpeechPolicy.QUEUE_IF_BUSY,
                            editing_mode=self._editing_mode,
                            modal_open=modal_open_for_feed,
                            help_open=self._help_session.is_open,
                            profile=self._live_feed_profile,
                            dedupe_key=fm,
                        )

            if snap.alert_count > self._last_alert_count:
                new_al = list((Counter(snap.alert_labels) - Counter(self._last_alert_labels)).elements())
                for lbl in new_al:
                    self._notification_history.record(
                        f"Avviso importante: {lbl}",
                        source="alert",
                        priority=classify_alert_priority(lbl),
                        category_key="events",
                    )
                    self._diagnostics.record_event("feed_delta", f"alert: {lbl}")
                if not new_al:
                    self._notification_history.record(
                        f"Nuovo avviso importante, {snap.alert_count} totali",
                        source="alert",
                        priority=SpeechPriority.ALERT,
                        category_key="events",
                    )
                if (
                    not telemetry_silenced
                    and same_live_session
                    and not self._map_explorer_active
                ):
                    is_crit = any(classify_alert_priority(lbl) == SpeechPriority.CRITICAL for lbl in new_al)
                    al_prio = SpeechPriority.CRITICAL if is_crit else SpeechPriority.ALERT
                    al_pol = SpeechPolicy.INTERRUPT_LOWER_OR_EQUAL if is_crit else SpeechPolicy.INTERRUPT_LOWER_ONLY
                    al_msg = (
                        f"Nuovo avviso importante: {', '.join(new_al[:2])}, {snap.alert_count} totali"
                        if new_al
                        else f"Nuovo avviso importante, {snap.alert_count} totali"
                    )
                    al_dedupe = f"alert:{'|'.join(new_al[:2])}" if new_al else f"alert_cnt:{snap.alert_count}"
                    self._speech.speak_prioritized(
                        al_msg,
                        al_prio,
                        al_pol,
                        editing_mode=self._editing_mode,
                        modal_open=modal_open_for_feed,
                        help_open=self._help_session.is_open,
                        profile=self._live_feed_profile,
                        dedupe_key=al_dedupe,
                    )
            self._last_alert_count = snap.alert_count
            self._last_alert_labels = snap.alert_labels

            if snap.diplomatic_count > self._last_diplomatic_count:
                new_dp = list((Counter(snap.diplomatic_labels) - Counter(self._last_diplomatic_labels)).elements())
                for lbl in new_dp:
                    self._notification_history.record(
                        f"Offerta diplomatica: {lbl}",
                        source="diplomacy",
                        priority=SpeechPriority.ALERT,
                        category_key="diplomacy",
                    )
                    self._diagnostics.record_event("feed_delta", f"diplomacy: {lbl}")
                if not new_dp:
                    self._notification_history.record(
                        f"Nuova offerta diplomatica, {snap.diplomatic_count} totali",
                        source="diplomacy",
                        priority=SpeechPriority.ALERT,
                        category_key="diplomacy",
                    )
                if (
                    not telemetry_silenced
                    and same_live_session
                    and not self._map_explorer_active
                ):
                    dp_msg = (
                        f"Nuova offerta diplomatica: {', '.join(new_dp[:2])}, {snap.diplomatic_count} totali"
                        if new_dp
                        else f"Nuova offerta diplomatica, {snap.diplomatic_count} totali"
                    )
                    dp_dedupe = f"diplo:{'|'.join(new_dp[:2])}" if new_dp else f"diplo_cnt:{snap.diplomatic_count}"
                    self._speech.speak_prioritized(
                        dp_msg,
                        SpeechPriority.ALERT,
                        SpeechPolicy.INTERRUPT_LOWER_ONLY,
                        editing_mode=self._editing_mode,
                        modal_open=modal_open_for_feed,
                        help_open=self._help_session.is_open,
                        profile=self._live_feed_profile,
                        dedupe_key=dp_dedupe,
                    )
            self._last_diplomatic_count = snap.diplomatic_count
            self._last_diplomatic_labels = snap.diplomatic_labels

            if snap.toast_text:
                if snap.toast_text != self._last_toast_text:
                    self._last_toast_text = snap.toast_text
                    if snap.toast_text not in self._toast_history:
                        self._toast_history.insert(0, snap.toast_text)
                        if len(self._toast_history) > 15:
                            del self._toast_history[15:]
                    self._notification_history.record(
                        f"Notifica: {snap.toast_text}",
                        source="toast",
                        priority=SpeechPriority.FEED,
                        category_key="events",
                    )
                    self._diagnostics.record_event("feed_delta", f"toast: {snap.toast_text}")
                    if not telemetry_silenced and not self._map_explorer_active:
                        self._speech.speak_prioritized(
                            f"Notifica: {snap.toast_text}",
                            SpeechPriority.FEED,
                            SpeechPolicy.QUEUE_IF_BUSY,
                            editing_mode=self._editing_mode,
                            modal_open=modal_open_for_feed,
                            help_open=self._help_session.is_open,
                            profile=self._live_feed_profile,
                            dedupe_key=snap.toast_text,
                        )
            else:
                self._last_toast_text = ""

            if (
                not telemetry_silenced
                and same_live_session
                and not self._editing_mode
                and not self._help_session.is_open
                and not self._map_explorer_active
            ):
                for deferred_msg in self._speech.priority_engine.pop_deferred_critical():
                    self._speech.speak_prioritized(
                        deferred_msg,
                        SpeechPriority.CRITICAL,
                        SpeechPolicy.QUEUE_IF_BUSY,
                        editing_mode=False,
                        modal_open=modal_open_for_feed,
                        help_open=False,
                        profile=self._live_feed_profile,
                        dedupe_key=f"deferred:{deferred_msg}",
                    )

        if self._help_session.is_open:
            return snap
        prev_open_keys_before = set(self._prev_open_keys)
        prev_open_instances_before = dict(self._prev_open_instances)
        non_hud_screens = tuple(s for s in snap.screens if s.screen_key != "hud_panel")
        cur_open_keys = {s.screen_key for s in non_hud_screens}
        cur_open_instances = {
            s.screen_key: self._norm_screen_instance(s) for s in non_hud_screens
        }
        prev_active_scr = snap.find_screen(self._active_screen_key) if self._active_screen_key else None
        prev_active_is_blocking_modal = bool(
            prev_active_scr is not None
            and (
                prev_active_scr.screen_key.startswith("dropdown_popup_")
                or (
                    prev_active_scr.is_modal
                    and prev_active_scr.screen_key
                    not in ("hud_panel", "map_radar_panel", "tactical_war_panel", "message_feed_panel")
                )
            )
        )
        truly_new = [
            s
            for s in non_hud_screens
            if s.screen_key not in prev_open_keys_before
            and not (s.screen_key == "load_screen" and prev_active_is_blocking_modal)
        ]
        hud_pending_target = (
            self._pending.screen_key
            if self._pending is not None and self._pending.action_type == "hud_quick_open"
            else ""
        )
        bg_updated = []
        if not truly_new:
            for s in non_hud_screens:
                if s.screen_key not in prev_open_keys_before:
                    continue
                if s.screen_key == self._active_screen_key:
                    continue
                if hud_pending_target and s.screen_key != hud_pending_target:
                    continue
                if self._norm_screen_instance(s) == prev_open_instances_before.get(s.screen_key):
                    continue
                if prev_active_is_blocking_modal and not (s.is_modal or s.screen_key.startswith("dropdown_popup_")):
                    continue
                bg_updated.append(s)
        newly_opened = truly_new + bg_updated
        bg_updated_keys = {x.screen_key for x in bg_updated}
        self._prev_open_keys = cur_open_keys
        self._prev_open_instances = cur_open_instances
        if self._hud_mode and newly_opened:
            self._hud_mode = False
            snap = replace(snap, screens=non_hud_screens)
            self._last_snapshot = snap
        if self._preferred_screen_key and self._preferred_screen_key not in cur_open_keys:
            self._preferred_screen_key = ""
            self._preferred_overrides_modal = False
        if newly_opened:
            self._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
            target_new = next(
                (s for s in newly_opened if s.screen_key.startswith("dropdown_popup_")),
                next((s for s in newly_opened if s.is_modal), newly_opened[0]),
            )
            self._preferred_screen_key = target_new.screen_key
            self._preferred_overrides_modal = bool(
                target_new.screen_key not in prev_open_keys_before
                or target_new.is_modal
                or target_new.screen_key.startswith("dropdown_popup_")
                or not prev_active_is_blocking_modal
            )
            for s in newly_opened:
                if s.screen_key == "load_screen":
                    continue
                prev_t = self._last_title_by_screen.get(s.screen_key, "")
                if (
                    s.is_modal
                    or s.screen_key.startswith("dropdown_popup_")
                    or s.screen_key in bg_updated_keys
                    or (bool(s.title) and bool(prev_t) and s.title != prev_t)
                ):
                    self._set_cursor(s.screen_key, 0, 0)

        active_scr = self._select_active_screen(snap)
        if active_scr is None:
            self._poll_editbox_live_diff(snap, None)
            pend = self._pending
            parked_now = False
            if pend is not None:
                if getattr(pend, "is_camera_pan", False):
                    self._resolve_camera_pan_pending(pend, now)
                    pend = self._pending
                elif pend.action_type == "hud_quick_open":
                    if now >= pend.min_confirm_ms and self._is_hud_quick_open_confirmed(snap, pend, bg_updated_keys):
                        self._pending = None
                        self._log(f"C-06 confirmed hud_quick_open without foreground switch: {pend.widget_label}")
                        self._diagnostics.record_event("c06_ok", f"{pend.screen_key}: {pend.widget_label}")
                        self._diagnostics.update_command_outcome(
                            getattr(pend, "command_id", 0),
                            outcome="verificato_ok",
                            detail=f"avviso gestito: {pend.widget_label}",
                        )
                        self._speech.play_activate()
                        self._speech.speak_interrupt(f"Avviso attivato: {pend.widget_label}.", allow_duplicate=True)
                    elif (now - pend.created_ms) >= pend.timeout_ms:
                        self._pending = None
                        if pend.target_name == "action_icon":
                            self._log(f"C-06 action_icon completed without new window: '{pend.widget_label}'")
                            self._diagnostics.record_event("c06_ok", f"action_icon_pan_or_focus: {pend.widget_label}")
                            self._diagnostics.update_command_outcome(
                                getattr(pend, "command_id", 0),
                                outcome="verificato_ok",
                                detail=f"attivazione avviso inviata: {pend.widget_label}",
                            )
                            self._speech.play_activate()
                            self._speech.speak_interrupt(f"Avviso attivato: {pend.widget_label}.", allow_duplicate=True)
                        else:
                            self._log(f"C-06 pending timeout waiting to open '{pend.widget_label}'")
                            self._diagnostics.record_event("c06_timeout", f"{pend.screen_key}: {pend.widget_label}")
                            self._diagnostics.update_command_outcome(
                                getattr(pend, "command_id", 0),
                                outcome="verificato_fallito",
                                detail=f"timeout apertura {pend.widget_label}",
                            )
                            self._speech.play_error()
                            self._speech.speak_interrupt(f"Impossibile aprire {pend.widget_label}.", allow_duplicate=True)
                elif snap.find_screen(pend.screen_key) is None:
                    self._log(f"C-06 confirmed screen closed: {pend.screen_key} ({pend.widget_label})")
                    self._diagnostics.record_event("c06_ok", f"{pend.screen_key}: {pend.widget_label}")
                    self._diagnostics.update_command_outcome(
                        getattr(pend, "command_id", 0),
                        outcome="verificato_ok",
                        detail=f"finestra chiusa: {pend.screen_key}",
                    )
                    self._pending = None
                    self._scroll_edge_armed = None
                    self._scroll_seq += 1
                    self._safe_park_cursor(force=True)
                    parked_now = True
                    self._speech.play_activate()
                    lbl_low = (pend.widget_label or "").lower()
                    if pend.screen_key == "marriage_interaction_window" or "invia proposta" in lbl_low:
                        self._speech.speak_interrupt("Proposta inviata", allow_duplicate=True)
                    else:
                        self._speech.speak_interrupt("Confermato, finestra chiusa", allow_duplicate=True)
            if self._active_screen_key == "load_screen":
                self._transition_guard.begin_exit_hold(now, "", ("", 0, ""), origin_screen_key="load_screen")
            elif self._transition_guard.is_holding:
                self._transition_guard.observe(now, "", ("", 0, ""))
            if self._active_screen_key:
                self._active_screen_key = ""
                self._active_screen_identity = ("", 0, "")
                if not parked_now:
                    self._safe_park_cursor(force=True)
                self._reset_tooltip_cache()
                self._center_map_query_cache.clear()
                self._scroll_edge_armed = None
                self._scroll_seq += 1
                self._editing_mode = False
                self._editing_saw_native_focus = False
                self._awaiting_native_edit_escape = False
                if pend is None or (
                    pend.action_type not in ("hud_quick_open", "hud_quick_close")
                    and not getattr(pend, "is_camera_pan", False)
                ):
                    if pend is not None:
                        self._diagnostics.update_command_outcome(
                            getattr(pend, "command_id", 0),
                            outcome="indeterminato",
                            detail="nessuna schermata attiva",
                        )
                    self._pending = None
            return snap

        cur_identity = (
            ("load_screen", 0, "")
            if active_scr.screen_key == "load_screen"
            else (active_scr.screen_key, active_scr.dialog_id, active_scr.title)
        )
        identity_changed = cur_identity != self._active_screen_identity
        if identity_changed:
            self._active_screen_identity = cur_identity
            self._reset_tooltip_cache()
            self._center_map_query_cache.clear()

        prev_key = self._active_screen_key
        new_key = active_scr.screen_key

        if new_key != prev_key or identity_changed:
            parked_on_change = False
            self._editing_mode = False
            self._editing_saw_native_focus = False
            self._awaiting_native_edit_escape = False
            self._last_edit_state = None
            self._scroll_edge_armed = None
            self._scroll_seq += 1
            prev_saved_title = self._last_title_by_screen.get(new_key, "")
            same_screen_title_changed = bool(
                active_scr.title and prev_saved_title and active_scr.title != prev_saved_title
            )
            if new_key != prev_key:
                if prev_key:
                    self._safe_park_cursor(force=True)
                    parked_on_change = True
                if prev_key and (not self._screen_history or self._screen_history[-1] != prev_key):
                    self._screen_history.append(prev_key)
                if new_key in self._screen_history:
                    idx = self._screen_history.index(new_key)
                    self._screen_history = self._screen_history[:idx]
                if same_screen_title_changed:
                    self._set_cursor(new_key, 0, 0)
            else:
                self._set_cursor(new_key, 0, 0)
            if active_scr.title:
                self._last_title_by_screen[new_key] = active_scr.title
            self._active_screen_key = new_key
            self._last_selected_tabs_by_screen[new_key] = self._selected_tab_signature(active_scr)

            if new_key == "load_screen":
                self._transition_guard.arm(now, origin_screen_key=prev_key or "load_screen")
            if (
                self._pending is not None
                and self._pending.action_type == "hud_quick_close"
                and snap.find_screen(self._pending.screen_key) is not None
            ):
                if new_key != "load_screen" and self._transition_guard.is_armed and (prev_key == "load_screen" or self._transition_guard.is_holding):
                    self._transition_guard.begin_exit_hold(now, new_key, cur_identity, origin_screen_key=prev_key or "load_screen")
                self._poll_editbox_live_diff(snap, active_scr)
                return snap

            if (
                self._pending is not None
                and not getattr(self._pending, "is_camera_pan", False)
                and (
                    self._pending.screen_key in (prev_key, new_key)
                    or (
                        self._pending.action_type == "hud_quick_open"
                        and new_key != prev_key
                        and new_key != "hud_panel"
                        and (new_key not in self._pending.before_open_keys or new_key in bg_updated_keys)
                    )
                    or (self._pending.action_type == "hud_quick_close" and snap.find_screen(self._pending.screen_key) is None)
                )
            ):
                pend = self._pending
                is_async_popup = (
                    new_key != pend.screen_key
                    and new_key in _ASYNC_POPUP_SCREEN_KEYS
                    and prev_key not in _EVENT_OR_DECISION_FLOW_SCREENS
                    and (snap.find_screen(pend.screen_key) is not None or now < pend.min_confirm_ms)
                )
                if is_async_popup:
                    self._log(f"C-06 interrupted by concurrent popup: {prev_key} verso {new_key}")
                    self._diagnostics.record_event("c06_interrupted", f"{pend.screen_key}: {new_key}")
                    self._diagnostics.update_command_outcome(
                        getattr(pend, "command_id", 0),
                        outcome="indeterminato",
                        detail=f"interrotto da popup {new_key}",
                    )
                    self._pending = None
                elif (
                    pend.action_type == "lobby_select_title"
                    and prev_key == "find_title_view"
                    and new_key == "lobbyview"
                ):
                    if snap.scoped_signature("lobbyview") != pend.before_sig:
                        self._log(f"C-06 confirmed screen transition: {prev_key} verso {new_key}")
                        self._diagnostics.update_command_outcome(
                            getattr(pend, "command_id", 0),
                            outcome="verificato_ok",
                            detail=f"transizione {prev_key} verso {new_key}",
                        )
                        self._pending = None
                        if not parked_on_change:
                            self._safe_park_cursor(force=True)
                            parked_on_change = True
                        self._diagnostics.record_event("transition", f"{prev_key or 'mappa'} verso {new_key}")
                        if not self._map_explorer_active:
                            if active_scr.summary_text and active_scr.summary_text != pend.before_summary:
                                self._focus_lobby_selected_ruler(active_scr)
                                self._speech.play_activate()
                                self._speech.speak_interrupt(
                                    f"Sovrano selezionato: {active_scr.summary_text}",
                                    allow_duplicate=True,
                                )
                            else:
                                if not self._quicksave.is_silencing(now):
                                    self._announce_screen_with_current(snap, active_scr)
                        self._poll_editbox_live_diff(snap, active_scr)
                        return snap
                    self._diagnostics.record_event("transition", f"{prev_key or 'mappa'} verso {new_key}")
                    if not self._map_explorer_active and now >= pend.min_confirm_ms and not self._quicksave.is_silencing(now):
                        self._announce_screen_with_current(snap, active_scr)
                    self._poll_editbox_live_diff(snap, active_scr)
                    return snap
                else:
                    if prev_key == new_key:
                        self._log(f"C-06 confirmed screen update: {new_key}")
                    else:
                        self._log(f"C-06 confirmed screen transition: {prev_key} verso {new_key}")
                    self._diagnostics.update_command_outcome(
                        getattr(pend, "command_id", 0),
                        outcome="verificato_ok",
                        detail=f"transizione {prev_key or 'mappa'} verso {new_key}",
                    )
                    self._pending = None
                    if not parked_on_change:
                        self._safe_park_cursor(force=True)
                        parked_on_change = True
                    if not in_frontend_or_loading and self._telemetry_silence_until_ms > now + _TELEMETRY_TRANSITION_GRACE_MS:
                        self._telemetry_silence_until_ms = now + _TELEMETRY_TRANSITION_GRACE_MS
            if new_key != "load_screen" and self._transition_guard.is_armed and (prev_key == "load_screen" or self._transition_guard.is_holding):
                if not self._transition_guard.begin_exit_hold(now, new_key, cur_identity, origin_screen_key=prev_key or "load_screen"):
                    if self._pending is not None:
                        if getattr(self._pending, "is_camera_pan", False):
                            self._resolve_camera_pan_pending(self._pending, now)
                        elif (now - self._pending.created_ms) >= self._pending.timeout_ms:
                            self._diagnostics.record_event("c06_timeout", f"{self._pending.screen_key}: {self._pending.widget_label}")
                            self._diagnostics.update_command_outcome(
                                getattr(self._pending, "command_id", 0),
                                outcome="indeterminato",
                                detail=f"timeout C-06 durante transizione ({self._pending.widget_label})",
                            )
                            self._pending = None
                    self._poll_editbox_live_diff(snap, active_scr)
                    return snap
                prev_key = self._transition_guard.origin_screen_key or prev_key
            if prev_key == new_key:
                self._diagnostics.record_event("screen_update", new_key)
            else:
                self._diagnostics.record_event("transition", f"{prev_key or 'mappa'} verso {new_key}")

            if not self._map_explorer_active and not self._quicksave.is_silencing(now):
                self._announce_screen_with_current(snap, active_scr)
            if self._pending is not None and getattr(self._pending, "is_camera_pan", False):
                self._resolve_camera_pan_pending(self._pending, now)
            self._poll_editbox_live_diff(snap, active_scr)
            return snap

        # Same screen: advance post-load burst hold without starving C-06 pending verification
        if self._transition_guard.is_holding:
            if self._transition_guard.observe(now, new_key, cur_identity):
                orig = self._transition_guard.origin_screen_key or "load_screen"
                if orig == new_key:
                    self._diagnostics.record_event("screen_update", new_key)
                else:
                    self._diagnostics.record_event("transition", f"{orig} verso {new_key}")
                if not self._map_explorer_active and not self._quicksave.is_silencing(now):
                    self._announce_screen_with_current(snap, active_scr)
        self._poll_editbox_live_diff(snap, active_scr)
        had_pending = self._pending is not None
        if self._pending is not None:
            pend = self._pending
            if getattr(pend, "is_camera_pan", False):
                self._resolve_camera_pan_pending(pend, now)
            elif now >= pend.min_confirm_ms:
                changed = False
                if pend.action_type == "cosmetic":
                    changed = False
                elif pend.action_type == "hud_quick_open":
                    changed = self._is_hud_quick_open_confirmed(snap, pend, bg_updated_keys)
                elif pend.action_type == "hud_quick_close":
                    changed = snap.find_screen(pend.screen_key) is None
                elif pend.action_type == "notification_dismiss":
                    changed = self._is_notification_dismiss_confirmed(snap, pend)
                elif pend.target_name in _SPEED_BUTTON_NAMES:
                    tw = self._find_widget_in_screen(active_scr, pend.widget_id)
                    if tw is None:
                        tw = next((x for x in active_scr.all_items if x.name == pend.target_name), None)
                    changed = bool(tw is not None and tw.selected and not pend.before_selected)
                elif pend.target_name == "mark_all_actions_read":
                    sb = next((x for x in active_scr.all_items if x.name == "suggestions_button"), None)
                    changed = (
                        sb is None
                        or (bool(sb.label) and sb.label != pend.before_label and sb.label.endswith(": 0"))
                        or (bool(sb.label) and sb.label != pend.before_label)
                    )
                elif pend.target_name == "play_pause_button_tutorial_uses_this":
                    pause_w = next(
                        (x for x in active_scr.all_items if x.name == "paused_by_player_text_used_by_tutorial"),
                        None,
                    )
                    was_paused = "pausa" in (pend.before_summary or "").lower() or "in pausa" in (pend.before_label or "").lower()
                    changed = (pause_w is not None) != was_paused
                elif pend.screen_key == "hud_panel":
                    tw = self._find_widget_in_screen(active_scr, pend.widget_id)
                    direct_chg = (
                        tw is None
                        or tw.enabled != pend.before_enabled
                        or tw.selected != pend.before_selected
                        or tw.label != pend.before_label
                        or tw.progress_val != pend.before_progress_val
                        or tw.dropdown_open != pend.before_dropdown_open
                    )
                    changed = direct_chg or (self._hud_filtered_signature(active_scr) != pend.before_sig)
                else:
                    changed = snap.scoped_signature(pend.screen_key) != pend.before_sig

                if changed:
                    self._log(f"C-06 confirmed state update on {pend.screen_key} ({pend.widget_label})")
                    self._diagnostics.record_event("c06_ok", f"{pend.screen_key}: {pend.widget_label}")
                    self._diagnostics.update_command_outcome(
                        getattr(pend, "command_id", 0),
                        outcome="verificato_ok",
                        detail=f"{pend.screen_key}: {pend.widget_label}",
                    )
                    self._pending = None
                    self._scroll_edge_armed = None
                    self._reset_tooltip_cache()
                    self._center_map_query_cache.clear()
                    self._safe_park_cursor(force=True)
                    self._speech.play_activate()
                    if pend.action_type == "slider":
                        sw = self._find_widget_in_screen(active_scr, pend.widget_id)
                        if sw is not None and sw.progress_val is not None and sw.progress_max > sw.progress_min:
                            val_txt = format_slider_value_text(sw, with_prefix=False)
                            fmt_head = (sw.secondary_text or "").split(",")[0].strip()
                            if fmt_head and not fmt_head.lower().startswith("categoria ") and "riavvio" not in fmt_head.lower():
                                self._speech.speak_interrupt(f"{sw.label}, {fmt_head}, {val_txt}", allow_duplicate=True)
                            else:
                                self._speech.speak_interrupt(f"{sw.label}, {val_txt}", allow_duplicate=True)
                        else:
                            self._speech.speak_interrupt(f"{pend.widget_label}, aggiornato", allow_duplicate=True)
                    elif pend.action_type == "stepper":
                        zone, item, _, i_idx = self._current_zone_and_item(active_scr)
                        if item is not None and zone is not None:
                            self._speak_item_or_defer(snap, active_scr, zone, item, index=i_idx)
                        else:
                            self._speech.speak_interrupt(f"{pend.widget_label}, aggiornato", allow_duplicate=True)
                        old_sum = (pend.before_summary or "").lower()
                        new_sum = (active_scr.summary_text or "").lower()
                        if new_sum and new_sum != old_sum and any(k in new_sum or k in old_sum for k in ("obiettiv", "risultat", "achiev")):
                            ach_disabled_tokens = (
                                "obiettivi disattivat",
                                "obiettivi: disattivat",
                                "obiettivi: non disponibili",
                                "risultati: non disponibili",
                                "risultati, non disponibili",
                                "achievements: not available",
                                "achievements, not available",
                                "achievements disabled",
                            )
                            old_dis = any(tok in old_sum for tok in ach_disabled_tokens)
                            new_dis = any(tok in new_sum for tok in ach_disabled_tokens)
                            if old_dis != new_dis:
                                msg_ach = (
                                    "Attenzione: obiettivi disattivati."
                                    if new_dis
                                    else "Obiettivi nuovamente disponibili."
                                )
                                self._speech.speak_queue(msg_ach, allow_duplicate=True)
                    elif pend.target_name == "mark_all_actions_read":
                        self._speech.speak_interrupt("Tutti i suggerimenti segnati come letti", allow_duplicate=True)
                    elif pend.action_type == "hud_quick_open":
                        self._speech.speak_interrupt(f"Avviso attivato: {pend.widget_label}.", allow_duplicate=True)
                    elif pend.action_type == "hud_quick_close":
                        self._speech.speak_interrupt("Confermato, finestra chiusa", allow_duplicate=True)
                    elif pend.action_type == "notification_dismiss":
                        self._speech.speak_interrupt("Avviso scartato.", allow_duplicate=True)
                        zone, item, _, i_idx = self._current_zone_and_item(active_scr)
                        if item is not None and zone is not None:
                            self._speak_item_or_defer(snap, active_scr, zone, item, index=i_idx, use_queue=True)
                    elif pend.is_toggle:
                        tz, ti, ti_idx = self._resolve_updated_toggle_target(active_scr, pend)
                        if tz is not None and ti is not None:
                            self._auto_hover_seq += 1
                            self._emit_item_announcement(
                                ti,
                                index=ti_idx,
                                total=len(tz.items),
                                use_queue=False,
                            )
                            if ti.selected != pend.before_selected:
                                deltas = self._compute_cross_zone_result_deltas(active_scr, pend)
                                if deltas:
                                    self._speech.speak_queue(
                                        ", ".join(self._format_cross_zone_deltas(deltas)),
                                        allow_duplicate=True,
                                    )
                                if (
                                    active_scr.screen_key != "hud_panel"
                                    and active_scr.summary_text
                                    and active_scr.summary_text != pend.before_summary
                                ):
                                    self._speech.speak_queue(active_scr.summary_text, allow_duplicate=True)
                        elif active_scr.screen_key != "hud_panel" and active_scr.summary_text and active_scr.summary_text != pend.before_summary:
                            self._speech.speak_interrupt(active_scr.summary_text, allow_duplicate=True)
                        else:
                            zone, item, _, i_idx = self._current_zone_and_item(active_scr)
                            if item is not None and zone is not None:
                                self._speak_item_or_defer(snap, active_scr, zone, item, index=i_idx)
                    else:
                        zone, item, _, i_idx = self._current_zone_and_item(active_scr)
                        pend_item = self._find_widget_in_screen(active_scr, pend.widget_id)
                        expanded_delta = 0
                        if (
                            pend.action_type == "click"
                            and not pend.is_toggle
                            and not pend.before_dropdown_open
                            and pend.before_zone_key
                            and pend.before_zone_count >= 0
                            and pend_item is not None
                            and pend_item.zone_key == pend.before_zone_key
                            and pend_item.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP)
                            and zone is not None
                            and zone.key == pend.before_zone_key
                            and len(zone.items) != pend.before_zone_count
                        ):
                            expanded_delta = len(zone.items) - pend.before_zone_count
                        handled_priority_feedback = False
                        if expanded_delta == 0:
                            is_btn_click = (
                                pend.action_type == "click"
                                and not pend.is_toggle
                                and not pend.before_dropdown_open
                                and (
                                    pend.widget_kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP)
                                    or (pend_item is not None and pend_item.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP))
                                )
                            )
                            if is_btn_click:
                                deltas = self._compute_cross_zone_result_deltas(active_scr, pend)
                                selected_changed = (
                                    pend_item is not None
                                    and pend.before_selected is not None
                                    and pend_item.selected != pend.before_selected
                                )
                                in_search_filters = (
                                    pend.before_zone_key == "search_and_filters"
                                    or (pend_item is not None and pend_item.zone_key == "search_and_filters")
                                )
                                if selected_changed and pend_item is not None:
                                    base_lbl = (pend_item.label or pend.widget_label or "Filtro").strip()
                                    state_word = "attivato" if pend_item.selected else "disattivato"
                                    msg = f"{base_lbl}, {state_word}"
                                    if deltas:
                                        msg = f"{msg}, {', '.join(self._format_cross_zone_deltas(deltas))}"
                                    self._speech.speak_interrupt(msg, allow_duplicate=True)
                                    if (
                                        active_scr.screen_key != "hud_panel"
                                        and active_scr.summary_text
                                        and active_scr.summary_text != pend.before_summary
                                    ):
                                        self._speech.speak_queue(active_scr.summary_text, allow_duplicate=True)
                                    handled_priority_feedback = True
                                elif in_search_filters and deltas:
                                    base_lbl = (
                                        (pend_item.label if pend_item is not None else "")
                                        or pend.widget_label
                                        or "Filtro"
                                    ).strip()
                                    msg = f"{base_lbl}, {', '.join(self._format_cross_zone_deltas(deltas))}"
                                    self._speech.speak_interrupt(msg, allow_duplicate=True)
                                    if (
                                        active_scr.screen_key != "hud_panel"
                                        and active_scr.summary_text
                                        and active_scr.summary_text != pend.before_summary
                                    ):
                                        self._speech.speak_queue(active_scr.summary_text, allow_duplicate=True)
                                    handled_priority_feedback = True
                            if (
                                not handled_priority_feedback
                                and pend.widget_kind == WidgetKind.DROPDOWN
                                and active_scr.screen_key == pend.screen_key
                                and not pend.before_dropdown_open
                                and pend_item is not None
                            ):
                                dd_changed = (
                                    pend_item.dropdown_selected_index != pend.before_dropdown_selected_index
                                    or pend_item.label != pend.before_label
                                    or pend_item.secondary_text != pend.before_secondary_text
                                    or pend_item.dropdown_open != pend.before_dropdown_open
                                )
                                if dd_changed:
                                    self._auto_hover_seq += 1
                                    dd_zone = next(
                                        (z for z in active_scr.zones if any(it.widget_id == pend_item.widget_id for it in z.items)),
                                        zone,
                                    )
                                    dd_idx = (
                                        next(
                                            (idx for idx, it in enumerate(dd_zone.items) if it.widget_id == pend_item.widget_id),
                                            0,
                                        )
                                        if dd_zone is not None
                                        else 0
                                    )
                                    dd_total = len(dd_zone.items) if dd_zone is not None else 1
                                    spoken_dd, _ = self._enrich_item_for_speech(pend_item)
                                    dd_msg = format_widget_announcement(spoken_dd, index=dd_idx, total=dd_total)
                                    in_search_filters = (
                                        pend.before_zone_key == "search_and_filters"
                                        or pend_item.zone_key == "search_and_filters"
                                    )
                                    deltas = self._compute_cross_zone_result_deltas(active_scr, pend) if in_search_filters else []
                                    if deltas:
                                        dd_msg = f"{dd_msg}, {', '.join(self._format_cross_zone_deltas(deltas))}"
                                    self._speech.speak_interrupt(dd_msg, allow_duplicate=True)
                                    if (
                                        active_scr.screen_key != "hud_panel"
                                        and active_scr.summary_text
                                        and active_scr.summary_text != pend.before_summary
                                    ):
                                        self._speech.speak_queue(active_scr.summary_text, allow_duplicate=True)
                                    handled_priority_feedback = True

                        if handled_priority_feedback:
                            pass
                        elif active_scr.screen_key != "hud_panel" and active_scr.summary_text and active_scr.summary_text != pend.before_summary:
                            if pend.action_type in ("lobby_select_title", "lobby_map_click"):
                                self._focus_lobby_selected_ruler(active_scr)
                            msg_ok = (
                                f"Sovrano selezionato: {active_scr.summary_text}"
                                if pend.action_type in ("lobby_select_title", "lobby_map_click")
                                else active_scr.summary_text
                            )
                            self._speech.speak_interrupt(msg_ok, allow_duplicate=True)
                        elif expanded_delta != 0 and pend_item is not None:
                            delta_tag = f"espanso +{expanded_delta}" if expanded_delta > 0 else f"compresso -{abs(expanded_delta)}"
                            self._diagnostics.update_command_outcome(
                                getattr(pend, "command_id", 0),
                                outcome="verificato_ok",
                                detail=f"{pend.screen_key}: {pend.widget_label} ({delta_tag})",
                            )
                            base_lbl = (pend_item.label or pend.widget_label or "Sezione").strip()
                            if expanded_delta > 0:
                                noun = "voce aggiunta" if expanded_delta == 1 else "voci aggiunte"
                                exp_msg = f"{base_lbl}, espanso, {expanded_delta} {noun}"
                            else:
                                abs_d = abs(expanded_delta)
                                noun = "voce nascosta" if abs_d == 1 else "voci nascoste"
                                exp_msg = f"{base_lbl}, compresso, {abs_d} {noun}"
                            self._speech.speak_interrupt(exp_msg, allow_duplicate=True)
                        elif (
                            pend_item is not None
                            and (item is None or pend_item.widget_id != item.widget_id)
                            and (
                                item is None
                                or (pend_item.group_key and pend_item.group_key == item.group_key)
                            )
                        ):
                            pend_zone = next(
                                (z for z in active_scr.zones if any(it.widget_id == pend_item.widget_id for it in z.items)),
                                None,
                            )
                            if pend_zone is not None:
                                pend_idx = next(
                                    (idx for idx, it in enumerate(pend_zone.items) if it.widget_id == pend_item.widget_id),
                                    0,
                                )
                                self._speak_item_or_defer(snap, active_scr, pend_zone, pend_item, index=pend_idx)
                            elif item is not None and zone is not None:
                                self._speak_item_or_defer(snap, active_scr, zone, item, index=i_idx)
                        elif item is not None and zone is not None:
                            self._speak_item_or_defer(snap, active_scr, zone, item, index=i_idx)
                    if active_scr.screen_key == "trade_market_interaction_window":
                        pend_item = self._find_widget_in_screen(active_scr, pend.widget_id)
                        cur_zone, _, _, _ = self._current_zone_and_item(active_scr)
                        if (
                            (pend_item is not None and pend_item.zone_key == "goods_or_categories")
                            or (cur_zone is not None and cur_zone.key == "goods_or_categories")
                        ):
                            self._speech.speak_queue(
                                self._trade_interaction_confirm_hint(active_scr),
                                allow_duplicate=True,
                            )
                elif (now - pend.created_ms) >= pend.timeout_ms:
                    self._pending = None
                    if pend.action_type == "cosmetic":
                        self._log(f"C-06 cosmetic confirmed for '{pend.widget_label}'")
                        self._diagnostics.record_event("c06_ok", f"{pend.screen_key}: {pend.widget_label}")
                        self._diagnostics.update_command_outcome(
                            getattr(pend, "command_id", 0),
                            outcome="verificato_ok",
                            detail="aspetto randomizzato",
                        )
                        self._speech.speak_queue("Comando inviato: aspetto randomizzato", allow_duplicate=True)
                    elif pend.action_type == "hud_quick_open" and pend.target_name == "action_icon":
                        self._log(f"C-06 action_icon completed on same screen: '{pend.widget_label}'")
                        self._diagnostics.record_event("c06_ok", f"action_icon_pan_or_focus: {pend.widget_label}")
                        self._diagnostics.update_command_outcome(
                            getattr(pend, "command_id", 0),
                            outcome="verificato_ok",
                            detail=f"attivazione avviso inviata: {pend.widget_label}",
                        )
                        self._speech.play_activate()
                        self._speech.speak_interrupt(f"Avviso attivato: {pend.widget_label}.", allow_duplicate=True)
                    else:
                        self._log(f"C-06 pending timeout without UI diff for '{pend.widget_label}'")
                        ev_detail = (
                            f"toggle_unchanged: {pend.screen_key}: {pend.widget_label}"
                            if pend.is_toggle
                            else f"{pend.screen_key}: {pend.widget_label}"
                        )
                        self._diagnostics.record_event("c06_timeout", ev_detail)
                        c06_outcome = "verificato_fallito" if pend.action_type == "hud_quick_open" else "indeterminato"
                        cmd_detail = (
                            f"toggle_unchanged: {pend.widget_label}"
                            if pend.is_toggle
                            else f"timeout senza diff su {pend.widget_label}"
                        )
                        self._diagnostics.update_command_outcome(
                            getattr(pend, "command_id", 0),
                            outcome=c06_outcome,
                            detail=cmd_detail,
                        )
                        w = self._find_widget_in_screen(active_scr, pend.widget_id)
                        if pend.action_type == "hud_quick_open":
                            self._speech.play_error()
                            self._speech.speak_interrupt(f"Impossibile aprire {pend.widget_label}.", allow_duplicate=True)
                        elif pend.action_type == "slider":
                            self._speech.speak_queue(f"{pend.widget_label}, nessuna variazione.", allow_duplicate=True)
                        elif pend.action_type == "lobby_select_title":
                            self._speech.speak_queue(
                                f"Visuale centrata su {pend.widget_label}, ma nessun sovrano selezionato al centro. "
                                "Premi Control più Invio per ritentare sulla mappa, oppure usa la scheda Governanti Senza Terra.",
                                allow_duplicate=True,
                            )
                        elif pend.action_type == "lobby_map_click":
                            self._speech.speak_queue(
                                "Nessun sovrano selezionato in questo punto della mappa.",
                                allow_duplicate=True,
                            )
                        elif pend.is_toggle and w is not None:
                            base_lbl = (w.label or pend.widget_label or "Casella").strip()
                            state_lbl = "attivato" if w.selected else "disattivato"
                            self._speech.speak_queue(f"{base_lbl}, invariato, {state_lbl}", allow_duplicate=True)
                        elif w is not None and w.selected and w.kind in (WidgetKind.TAB, WidgetKind.BUTTON):
                            self._speech.speak_queue(f"Già selezionato: {w.label}", allow_duplicate=True)
                        else:
                            self._speech.speak_queue("Nessuna modifica nella finestra.", allow_duplicate=True)
        if self._entity_focus_group_key and (
            active_scr.screen_key != self._entity_focus_screen_key
            or not active_scr.zones
            or active_scr.zones[0].key != "entity_focus"
        ):
            if (
                self._entity_focus_saved_cursor is not None
                and self._entity_focus_screen_key
                and snap.find_screen(self._entity_focus_screen_key) is not None
            ):
                self._cursor_by_screen[self._entity_focus_screen_key] = self._entity_focus_saved_cursor
            self._clear_entity_focus()
        cur_tabs = self._selected_tab_signature(active_scr)
        if had_pending:
            if cur_tabs:
                self._last_selected_tabs_by_screen[active_scr.screen_key] = cur_tabs
        else:
            prev_tabs = self._last_selected_tabs_by_screen.get(active_scr.screen_key)
            if cur_tabs:
                if not prev_tabs:
                    self._last_selected_tabs_by_screen[active_scr.screen_key] = cur_tabs
                else:
                    cur_ids = tuple((z, ident) for z, ident, _ in cur_tabs)
                    prev_ids = tuple((z, ident) for z, ident, _ in prev_tabs)
                    if cur_ids != prev_ids:
                        if (
                            not self._editing_mode
                            and not self._help_session.is_open
                            and not self._map_explorer_active
                        ):
                            self._last_selected_tabs_by_screen[active_scr.screen_key] = cur_tabs
                            self._reset_tooltip_cache()
                            self._center_map_query_cache.clear()
                            prev_id_set = set(prev_ids)
                            changed_entry = next(
                                (t for t in cur_tabs if (t[0], t[1]) not in prev_id_set),
                                cur_tabs[0],
                            )
                            _character_realm_flow.announce_tab_switch(self, active_scr, changed_entry, now)
                    elif cur_tabs != prev_tabs:
                        self._last_selected_tabs_by_screen[active_scr.screen_key] = cur_tabs
        _character_realm_flow.handle_find_title_prefill(self, active_scr, now)
        return snap

    @staticmethod
    def _trade_interaction_confirm_hint(scr: ScreenDialog) -> str:
        """Build concise NVDA guidance toward summary_and_confirm after good/category selection."""
        summary_zone = next((z for z in scr.zones if z.key == "summary_and_confirm"), None)
        dest_title = summary_zone.title if summary_zone is not None else "Opzioni e Conferma"
        cost_lbl = ""
        confirm_lbl = ""
        disabled_send_lbl = ""
        fallback_btn_lbl = ""
        if summary_zone is not None:
            for it in summary_zone.items:
                lbl = (it.label or "").strip()
                low = lbl.lower()
                if not cost_lbl:
                    m_cost = re.search(r"Costo:\s*.*?(?=\.\s|[;\n]|$)", lbl, re.IGNORECASE)
                    if m_cost:
                        cost_lbl = m_cost.group(0).strip()
                if it.kind == WidgetKind.BUTTON:
                    if it.enabled:
                        if it.name in ("send_offer_button", "send_button"):
                            if not confirm_lbl:
                                confirm_lbl = lbl
                        elif not fallback_btn_lbl and "chiudi" not in low and "annulla" not in low:
                            fallback_btn_lbl = lbl
                    elif it.name in ("send_offer_button", "send_button") and not disabled_send_lbl:
                        disabled_send_lbl = lbl
        if not confirm_lbl and not disabled_send_lbl:
            confirm_lbl = fallback_btn_lbl
        if not cost_lbl and scr.summary_text:
            m_sum = re.search(r"Costo:\s*.*?(?=\.\s|[;\n]|$)", scr.summary_text, re.IGNORECASE)
            if m_sum:
                cost_lbl = m_sum.group(0).strip()
        if confirm_lbl:
            if cost_lbl:
                return f"{cost_lbl}. {confirm_lbl} disponibile in {dest_title}."
            return f"{confirm_lbl} disponibile in {dest_title}."
        if disabled_send_lbl:
            msg_dis = f"{disabled_send_lbl} non ancora disponibile in {dest_title}: premi NVDA più D sul pulsante per il motivo."
            return f"{cost_lbl}. {msg_dis}" if cost_lbl else msg_dis
        if cost_lbl:
            return f"{cost_lbl}. Passa a {dest_title} per inviare."
        return f"Passa a {dest_title} per inviare."

    def _resolve_updated_toggle_target(
        self, scr: ScreenDialog, pend: PendingActivation
    ) -> tuple[ScreenZone | None, WidgetNode | None, int]:
        """Resolve an updated checkbox after C-06, handling index shifts and DOM-swapped toggles."""
        for z_idx, zone in enumerate(scr.zones):
            for i_idx, it in enumerate(zone.items):
                if it.widget_id == pend.widget_id:
                    self._set_cursor(scr.screen_key, z_idx, i_idx)
                    return (zone, it, i_idx)

        zone_order: list[tuple[int, ScreenZone]] = []
        if pend.before_zone_key:
            zone_order.extend((zi, z) for zi, z in enumerate(scr.zones) if z.key == pend.before_zone_key)
        zone_order.extend((zi, z) for zi, z in enumerate(scr.zones) if z.key != pend.before_zone_key)

        lbl_tgt = (pend.widget_label or "").strip().lower()
        name_tgt = (pend.target_name or "").strip()
        path_tgt = (pend.target_path or "").strip()

        for z_idx, zone in zone_order:
            toggles = [(i_idx, it) for i_idx, it in enumerate(zone.items) if it.kind == WidgetKind.TOGGLE]
            if not toggles:
                continue
            for pred in (
                lambda it: bool(path_tgt) and it.path == path_tgt and (not lbl_tgt or it.label.strip().lower() == lbl_tgt),
                lambda it: bool(name_tgt) and bool(lbl_tgt) and it.name == name_tgt and it.label.strip().lower() == lbl_tgt,
                lambda it: bool(path_tgt) and it.path == path_tgt,
                lambda it: bool(lbl_tgt) and it.label.strip().lower() == lbl_tgt,
                lambda it: (
                    bool(name_tgt)
                    and name_tgt != "button_checkbox"
                    and sum(1 for _, t in toggles if t.name == name_tgt) == 1
                    and it.name == name_tgt
                ),
            ):
                for i_idx, it in toggles:
                    if pred(it):
                        self._set_cursor(scr.screen_key, z_idx, i_idx)
                        return (zone, it, i_idx)

        cur_z, cur_it, _, cur_i = self._current_zone_and_item(scr)
        if cur_z is not None and cur_it is not None and cur_it.kind == WidgetKind.TOGGLE:
            return (cur_z, cur_it, cur_i)
        return (None, None, 0)

    def _resolve_camera_pan_pending(self, pend: PendingActivation, now: int) -> bool:
        return _map_camera_flow.resolve_camera_pan_pending(self, pend, now)

    def _make_verified_tooltip_reader(self, target_widget_id: int) -> Callable[[], str]:
        read_hov = getattr(self._provider, "read_hovered_widget_id", None)
        is_desc = getattr(self._provider, "is_widget_or_descendant", None)
        if not callable(read_hov) or not callable(is_desc):
            return self._provider.read_tooltip_only

        initial_hov = int(read_hov() or 0)
        wait_stale = initial_hov > 0 and not bool(is_desc(initial_hov, target_widget_id))
        deadline_ms = 0
        calls = 0

        def _verified_read() -> str:
            nonlocal calls, deadline_ms
            calls += 1
            if deadline_ms == 0:
                deadline_ms = int(self._clock_ms()) + 220
            cur_hov = int(read_hov() or 0)
            if (
                wait_stale
                and cur_hov > 0
                and cur_hov == initial_hov
                and not bool(is_desc(cur_hov, target_widget_id))
                and calls <= 5
                and int(self._clock_ms()) < deadline_ms
            ):
                _verified_read.last_hover_matched = False  # type: ignore[attr-defined]
                return ""
            tip = self._provider.read_tooltip_only()
            if tip:
                cur_after = int(read_hov() or 0)
                _verified_read.last_hover_matched = bool(cur_after > 0 and is_desc(cur_after, target_widget_id))  # type: ignore[attr-defined]
            else:
                _verified_read.last_hover_matched = False  # type: ignore[attr-defined]
            return tip

        _verified_read.read_stale = self._provider.read_tooltip_only  # type: ignore[attr-defined]
        _verified_read.last_hover_matched = False  # type: ignore[attr-defined]
        return _verified_read

    def _trigger_smart_hover(self, item: WidgetNode, prefix: str = "", interrupt: bool = True) -> bool:
        self._auto_hover_seq += 1
        reader = self._make_verified_tooltip_reader(item.widget_id)

        def _on_tooltip(tip_text: str) -> None:
            cleaned = (tip_text or "").strip()
            say_fn = self._speech.speak_interrupt if interrupt else self._speech.speak_queue
            if cleaned:
                matched_hover = bool(getattr(reader, "last_hover_matched", True))
                cur_snap = self._last_snapshot
                in_clip = True if cur_snap is None else is_widget_clickable_in_clip(item, cur_snap.viewport_w, cur_snap.viewport_h)
                if not prefix and matched_hover and in_clip and needs_tooltip_enrichment(
                    item.label,
                    name=item.name,
                    kind_value=item.kind.value,
                    path=item.path,
                    interactive=item.interactive,
                ):
                    merged_lbl, _ = summarize_tooltip_for_item(item.label, cleaned)
                    if merged_lbl:
                        self._tooltip_label_cache[(item.widget_id, item.label)] = merged_lbl
                msg = f"{prefix}{cleaned}" if prefix else cleaned
                say_fn(msg, allow_duplicate=True)
            else:
                say_fn("Nessun tooltip disponibile per questo elemento.", allow_duplicate=True)

        return self._executor.hover_for_tooltip(
            item,
            reader,
            _on_tooltip,
        )

    def get_focus_state(self) -> dict[str, Any]:
        """Return current cursor screen, zone, focused item, and controller modes from _last_snapshot."""
        state: dict[str, Any] = {
            "enabled": self._enabled,
            "include_labels": self._include_labels,
            "hud_mode": self._hud_mode,
            "map_radar_mode": self._map_radar_mode,
            "tactical_war_mode": self._tactical_war_mode,
            "feed_mode": self._feed_mode,
            "live_feed_speech": self._live_feed_speech,
            "map_explorer_active": self._map_explorer_active,
            "editing_mode": self._editing_mode,
            "active_screen_key": self._active_screen_key,
            "screen_title": "",
            "zone_index": 0,
            "zones_total": 0,
            "zone_key": "",
            "zone_title": "",
            "item_index": 0,
            "items_total": 0,
            "item_label": "",
            "resolved_label": "",
            "item_name": "",
            "item_kind": "",
            "item_enabled": None,
            "item_selected": None,
            "item_point": None,
            "item_path": "",
        }
        snap = self._last_snapshot
        if snap is None or snap.status != ProviderStatus.READY:
            return state
        scr = self._select_active_screen(snap)
        if scr is None:
            return state
        state["active_screen_key"] = scr.screen_key
        state["screen_title"] = scr.title
        state["zones_total"] = len(scr.zones)
        zone, item, z_idx, i_idx = self._current_zone_and_item(scr)
        state["zone_index"] = z_idx
        if zone is not None:
            state["zone_key"] = zone.key
            state["zone_title"] = zone.title
            state["items_total"] = len(zone.items)
        state["item_index"] = i_idx
        if item is not None:
            spoken_item, _ = self._enrich_item_for_speech(item)
            state["item_label"] = item.label
            state["resolved_label"] = spoken_item.label
            state["item_name"] = item.name
            state["item_kind"] = item.kind.value
            state["item_enabled"] = item.enabled
            state["item_selected"] = item.selected
            state["item_point"] = (
                [_safe_float(item.client_point.x, 1), _safe_float(item.client_point.y, 1)]
                if item.client_point is not None
                else None
            )
            state["item_path"] = item.path
        return state

    @staticmethod
    def _format_stage_exception(stage: str, exc: Exception) -> dict[str, Any]:
        tb_lines: list[str] = []
        if exc.__traceback__ is not None:
            for frame in traceback.extract_tb(exc.__traceback__)[-5:]:
                fname = frame.filename.replace("\\", "/").rsplit("/", 1)[-1]
                tb_lines.append(f"{fname}:{frame.lineno} in {frame.name}")
        return {
            "stage": stage,
            "error_type": type(exc).__name__,
            "message": str(exc)[:300],
            "traceback_tail": tb_lines,
        }

    def record_poll_error(self, exc: Exception) -> None:
        """Record an unhandled exception from _safe_poll into diagnostic history."""
        err_rec = self._format_stage_exception("safe_poll", exc)
        err_rec["ts_ms"] = int(self._clock_ms())
        self._last_poll_error = err_rec
        self._diagnostics.record_event("poll_error", f"{err_rec['error_type']}: {err_rec['message'][:180]}")

    def has_diagnostic_capture(self) -> bool:
        return self._diagnostics.has_capture()

    def last_diagnostic_seq(self) -> int:
        return self._diagnostics.last_capture_seq()

    def attach_diagnostic_note(self, note_text: str, *, seq: int | None = None) -> NoteAttachResult:
        """Attach an optional user note to the latest (or specified) diagnostic capture."""
        env_meta: dict[str, Any] | None = None
        meta_getter = getattr(self._provider, "get_diagnostic_metadata", None)
        if callable(meta_getter):
            try:
                env_meta = meta_getter()
            except Exception:
                env_meta = None
        return self._diagnostics.attach_note(note_text, seq=seq, env_meta=env_meta)

    def capture_diagnostic_snapshot(self, base_dir: str, *, fallback_dir: str = "") -> CaptureResult:
        """Capture staged diagnostic state safely without mutating _last_snapshot or stealing focus."""
        stage_errors: list[dict[str, Any]] = []
        capture_status = "completa"

        focus_state: dict[str, Any] = {}
        try:
            focus_state = self.get_focus_state()
        except Exception as exc:
            stage_errors.append(self._format_stage_exception("focus_state", exc))
            capture_status = "parziale"

        now_ms = int(self._clock_ms())
        focus_age_ms = (
            max(0, now_ms - self._last_snapshot_ts_ms)
            if self._last_snapshot_ts_ms > 0
            else None
        )
        focus_is_stale = bool(focus_age_ms is not None and focus_age_ms > 1000)

        pending_action: dict[str, Any] | None = None
        pend = self._pending
        if pend is not None:
            pending_action = {
                "command_id": pend.command_id,
                "action_type": pend.action_type,
                "screen_key": pend.screen_key,
                "widget_label": pend.widget_label,
                "elapsed_ms": max(0, now_ms - pend.created_ms),
                "timeout_ms": pend.timeout_ms,
            }

        meta_getter = getattr(self._provider, "get_diagnostic_metadata", None)
        raw_seq_before: int | None = None
        if callable(meta_getter):
            try:
                raw_seq_before = meta_getter().get("raw_containers_seq")
            except Exception:
                raw_seq_before = None

        full_snap: UISnapshot
        try:
            full_snap = self._provider.read_snapshot(include_labels=True, hud_mode=self._hud_mode)
        except Exception as exc:
            stage_errors.append(self._format_stage_exception("read_snapshot", exc))
            capture_status = "parziale"
            focus_is_stale = True
            prev = self._last_snapshot
            pid_fb = int(getattr(prev, "pid", 0) or 0)
            vp_w, vp_h = 0, 0
            vp_getter = getattr(self._provider, "last_viewport", None)
            if callable(vp_getter):
                try:
                    vp_w, vp_h = vp_getter()
                except Exception:
                    vp_w, vp_h = 0, 0
            hwnd_fb = 0
            hwnd_getter = getattr(self._provider, "last_hwnd", None)
            if callable(hwnd_getter):
                try:
                    hwnd_fb = int(hwnd_getter() or 0)
                except Exception:
                    hwnd_fb = 0
            full_snap = UISnapshot(
                status=ProviderStatus.READ_ERROR,
                pid=pid_fb,
                viewport_w=vp_w or int(getattr(prev, "viewport_w", 0) or 0),
                viewport_h=vp_h or int(getattr(prev, "viewport_h", 0) or 0),
                scale=float(getattr(prev, "scale", 1.0) or 1.0),
                hwnd=hwnd_fb or int(getattr(prev, "hwnd", 0) or 0),
                version_banner=str(getattr(prev, "version_banner", "") or self._last_hud_summary or ""),
                error_detail=f"{type(exc).__name__}: {exc}",
            )

        live_tip = ""
        try:
            live_tip = self._provider.read_tooltip_only() or ""
        except Exception as exc:
            stage_errors.append(self._format_stage_exception("read_tooltip_only", exc))

        raw_containers: tuple[Any, ...] = ()
        raw_getter = getattr(self._provider, "last_raw_containers", None)
        if callable(raw_getter):
            try:
                raw_containers = tuple(raw_getter())
            except Exception as exc:
                stage_errors.append(self._format_stage_exception("last_raw_containers", exc))

        perf_stats: dict[str, Any] | None = None
        perf_getter = getattr(self._provider, "get_last_perf_stats", None)
        if callable(perf_getter):
            try:
                perf_stats = perf_getter()
            except Exception as exc:
                stage_errors.append(self._format_stage_exception("perf_stats", exc))

        env_meta: dict[str, Any] | None = None
        raw_containers_stale = False
        if callable(meta_getter):
            try:
                env_meta = meta_getter()
                raw_seq_after = env_meta.get("raw_containers_seq")
                if raw_seq_before is not None and raw_seq_after == raw_seq_before and capture_status == "parziale":
                    raw_containers_stale = True
            except Exception as exc:
                stage_errors.append(self._format_stage_exception("env_meta", exc))

        world_state: dict[str, Any] | None = None
        if self._world_reader is not None:
            try:
                ws = self._world_reader.read_camera_province()
                if ws is not None:
                    world_state = {
                        "in_game": bool(getattr(ws, "in_game", False)),
                        "province_id": int(getattr(ws, "province_id", 0)),
                        "province_key": str(getattr(ws, "province_key", "")),
                        "title_id": int(getattr(ws, "title_id", 0)),
                        "title_tier": int(getattr(ws, "title_tier", 0)),
                        "zoom_step": int(getattr(ws, "zoom_step", -1)),
                        "error_reason": str(getattr(ws, "error_reason", "")),
                    }
            except Exception as exc:
                stage_errors.append(self._format_stage_exception("world_state", exc))

        res = self._diagnostics.save_capture(
            base_dir=base_dir,
            full_snapshot=full_snap,
            focus_state=focus_state,
            live_tooltip=live_tip,
            raw_containers=raw_containers,
            perf_stats=perf_stats,
            world_state=world_state,
            capture_status=capture_status,
            stage_errors=stage_errors,
            focus_is_stale=focus_is_stale,
            focus_age_ms=focus_age_ms,
            raw_containers_stale=raw_containers_stale,
            last_poll_error=self._last_poll_error,
            env_meta=env_meta,
            pending_action=pending_action,
            fallback_dir=fallback_dir,
        )
        self._diagnostics.record_event("capture", f"Segnalazione {res.seq} ({res.capture_status}): {res.announcement}")
        return res

    def shutdown(self) -> None:
        """Disable controller and invalidate pending hover/activation callbacks on unload."""
        self._enabled = False
        self._auto_hover_seq += 1
        self._scroll_seq += 1
        self._hud_quick_seq += 1
        self._pending = None
        self._quicksave.cancel()
        self._transition_guard.reset()
        self._editing_mode = False
        self._editing_grace_until_ms = 0
        self._editing_saw_native_focus = False
        self._awaiting_native_edit_escape = False
        self._last_edit_state = None
        self._help_session.reset()
        _character_realm_flow.reset(self)
        if self._world_reader is not None:
            close_fn = getattr(self._world_reader, "close", None)
            if callable(close_fn):
                close_fn()

    def toggle_enabled(self) -> bool:
        self._enabled = not self._enabled
        if not self._enabled:
            self._editing_mode = False
            self._editing_grace_until_ms = 0
            self._editing_saw_native_focus = False
            self._last_edit_state = None
            self._scroll_seq += 1
            self._hud_quick_seq += 1
            self._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
            self._preferred_screen_key = ""
            self._preferred_overrides_modal = False
            self._active_screen_identity = ("", 0, "")
            self._reset_tooltip_cache()
            self._center_map_query_cache.clear()
            self._prev_open_keys.clear()
            self._prev_open_instances.clear()
            self._last_selected_tabs_by_screen.clear()
            self._last_toast_text = ""
            self._last_alert_count = 0
            self._pending = None
            self._quicksave.cancel()
            self._transition_guard.reset()
            self._help_session.reset()
            _character_realm_flow.reset(self, invalidate_cache=True)
            self._safe_park_cursor(force=True)
            self._speech.speak_interrupt("Accessibilità CK3 sospesa", allow_duplicate=True)
        else:
            self._active_screen_key = ""
            self._speech.speak_interrupt("Accessibilità CK3 attivata", allow_duplicate=True)
        return self._enabled

    def get_status_text(self) -> str:
        prefix = f"CK3 Next Gen {self._addon_version}"
        if not self._enabled:
            return f"{prefix}, accessibilità CK3 sospesa. Premi NVDA più Shift più E per riattivarla."
        if self._map_explorer_active and self._map_atlas is not None:
            return f"{prefix}, esploratore mappa attivo su: {self._map_atlas.format_title(self._map_cursor_id)}"
        snap = self._last_snapshot
        if snap is None:
            return f"{prefix}, nessuna lettura effettuata dal processo ck3.exe."
        if self._help_session.is_open:
            if snap.status == ProviderStatus.NOT_RUNNING or (
                snap.status != ProviderStatus.READY and self._help_session.mode == "context_items"
            ):
                self._help_session.reset()
        if snap.status != ProviderStatus.READY:
            detail = f" Dettaglio: {snap.error_detail}" if snap.error_detail else ""
            return f"{prefix}, stato lettore: {snap.status.value}.{detail}"
        scr = self._select_active_screen(snap)
        if scr is None:
            return f"{prefix}, connesso a CK3 PID {snap.pid}. Nessuna finestra aperta, tasti mappa attivi."
        zone, item, z_idx, i_idx = self._current_zone_and_item(scr)
        z_title = zone.title if zone else ""
        it_label = item.label if item else "nessuno"
        return (
            f"{prefix}, connesso a CK3 PID {snap.pid}, scala {snap.scale:.1f}. "
            f"Schermata: {scr.title}, zona {z_idx + 1} di {len(scr.zones)} ({z_title}), "
            f"voce {i_idx + 1} di {len(zone.items) if zone else 0}: {it_label}."
        )

    def get_help_text(self) -> str:
        return format_global_help_summary(build_global_help_categories())

    def get_structured_help_text(self) -> str:
        """Return line-by-line CRLF categorized guide built from the canonical help catalog."""
        return format_global_help_structured(build_global_help_categories(), self._addon_version)

    def _toggle_help_catalog(self) -> bool:
        _, msg = self._help_session.toggle_catalog(build_global_help_categories())
        self._speech.speak_interrupt(msg, allow_duplicate=True)
        return True

    def _toggle_context_help(self) -> bool:
        if self._help_session.mode == "context_items":
            _, msg = self._help_session.toggle_context("", ())
            self._speech.speak_interrupt(msg, allow_duplicate=True)
            return True
        snap = self._last_snapshot
        if snap is None or snap.status != ProviderStatus.READY:
            fresh = self._provider.read_snapshot(include_labels=self._include_labels, hud_mode=self._hud_mode)
            if fresh is not None and fresh.status == ProviderStatus.READY:
                snap = self._enrich_snapshot_window_actions(fresh)
                self._last_snapshot = snap
        else:
            snap = self._enrich_snapshot_window_actions(snap)
        if snap is None or snap.status != ProviderStatus.READY:
            self._speech.play_error()
            self._speech.speak_interrupt(
                "Gioco non pronto per l'aiuto contestuale. Premi Alt più H o Alt più Shift più F1 per il Catalogo Comandi.",
                allow_duplicate=True,
            )
            return True
        active_scr = self._select_active_screen(snap)
        multi_count = len([s for s in snap.screens if s.screen_key != "hud_panel"])
        ctx_title, ctx_entries = build_context_help_entries(
            active_scr,
            editing_mode=self._editing_mode,
            map_explorer_active=self._map_explorer_active,
            tactical_war_mode=self._tactical_war_mode,
            map_radar_mode=self._map_radar_mode,
            feed_mode=self._feed_mode,
            hud_mode=self._hud_mode,
            multi_screen_count=multi_count,
        )
        _, msg = self._help_session.toggle_context(ctx_title, ctx_entries)
        self._speech.speak_interrupt(msg, allow_duplicate=True)
        return True

    def _dispatch_help_overlay(self, action: str) -> bool:
        if action == "next_item":
            msg = self._help_session.move(1)
        elif action == "prev_item":
            msg = self._help_session.move(-1)
        elif action == "page_down":
            msg = self._help_session.move(5)
        elif action == "page_up":
            msg = self._help_session.move(-5)
        elif action == "first_item":
            msg = self._help_session.move(edge="first")
        elif action == "last_item":
            msg = self._help_session.move(edge="last")
        elif action in ("activate", "right_item"):
            msg = self._help_session.enter_category()
        elif action in ("help_back", "left_item"):
            msg = self._help_session.exit_level()
        elif action == "read_current":
            msg = self._help_session.read_current()
        elif action == "back":
            msg = self._help_session.close()
        else:
            msg = "Guida comandi aperta. Usa Frecce Su e Giù, Invio, Backspace oppure Escape per chiudere."
        if msg:
            self._speech.speak_interrupt(msg, allow_duplicate=True)
        return True

    def _sync_feed_entries(self, snap: UISnapshot, *, read_native: bool) -> list[FeedEntry]:
        return _hud_and_feed_flow.sync_feed_entries(self, snap, read_native=read_native)

    def toggle_live_feed_speech(self) -> bool:
        return _hud_and_feed_flow.toggle_live_feed_speech(self)

    def navigate_notification_history(self, cmd: str) -> bool:
        return _hud_and_feed_flow.navigate_notification_history(self, cmd)

    def cycle_notification_history_filter(self, step: int) -> bool:
        return _hud_and_feed_flow.cycle_notification_history_filter(self, step)

    def _toggle_hud_mode(self) -> bool:
        return _hud_and_feed_flow.toggle_hud_mode(self)

    def _blocking_modal_screen(self, snapshot: UISnapshot | None = None) -> ScreenDialog | None:
        return _hud_and_feed_flow.blocking_modal_screen(self, snapshot)

    def _reject_if_editing_mode(self) -> bool:
        return _hud_and_feed_flow.reject_if_editing_mode(self)

    def _reject_if_blocking_modal(self, snapshot: UISnapshot | None = None) -> bool:
        return _hud_and_feed_flow.reject_if_blocking_modal(self, snapshot)

    def _toggle_map_radar(self) -> bool:
        return _hud_and_feed_flow.toggle_map_radar(self)

    def _toggle_tactical_war(self) -> bool:
        return _hud_and_feed_flow.toggle_tactical_war(self)

    @staticmethod
    def _is_hud_quick_open_confirmed(
        snap: UISnapshot,
        pend: PendingActivation,
        bg_updated_keys: set[str],
    ) -> bool:
        return _hud_and_feed_flow.is_hud_quick_open_confirmed(snap, pend, bg_updated_keys)

    def _is_notification_dismiss_confirmed(self, snap: UISnapshot, pend: PendingActivation) -> bool:
        return _hud_and_feed_flow.is_notification_dismiss_confirmed(self, snap, pend)

    def _refresh_feed_tactical_world(self) -> None:
        _hud_and_feed_flow.refresh_feed_tactical_world(self)

    def _refresh_feed_history(self, snap: UISnapshot, *, read_native: bool) -> list[str]:
        return _hud_and_feed_flow.refresh_feed_history(self, snap, read_native=read_native)

    def _toggle_feed_mode(self, *, from_alt_f: bool = False) -> bool:
        return _hud_and_feed_flow.toggle_feed_mode(self, from_alt_f=from_alt_f)

    def _toggle_outliner_focus(self) -> bool:
        return _hud_and_feed_flow.toggle_outliner_focus(self)

    @staticmethod
    def _resolve_effective_hud_toggle(
        target: HudQuickTarget,
        node: WidgetNode | None,
    ) -> tuple[bool, tuple[str, ...]]:
        return _hud_and_feed_flow.resolve_effective_hud_toggle(target, node)

    def _execute_hud_quick_click(
        self,
        snap: UISnapshot,
        target: HudQuickTarget,
        node: WidgetNode,
        spoken_title: str,
    ) -> bool:
        return _hud_and_feed_flow.execute_hud_quick_click(self, snap, target, node, spoken_title)

    def _complete_extra_menu_step2(
        self,
        target: HudQuickTarget,
        expected_seq: int,
        retries_left: int = 1,
    ) -> None:
        _hud_and_feed_flow.complete_extra_menu_step2(self, target, expected_seq, retries_left)

    def _open_hud_window(self, target_key: str) -> bool:
        return _hud_and_feed_flow.open_hud_window(self, target_key)

    def _open_notifications_category(self, category: str) -> bool:
        return _hud_and_feed_flow.open_notifications_category(self, category)

    def _adjust_slider_item(
        self,
        scr: ScreenDialog,
        item: WidgetNode,
        delta_ratio: float,
        *,
        allow_autoscroll: bool = True,
    ) -> bool:
        return _scroll_and_controls.adjust_slider_item(self, scr, item, delta_ratio, allow_autoscroll=allow_autoscroll)

    def _adjust_stepper_item(
        self,
        scr: ScreenDialog,
        item: WidgetNode,
        *,
        direction: int = 1,
        allow_autoscroll: bool = True,
    ) -> bool:
        return _scroll_and_controls.adjust_stepper_item(self, scr, item, direction=direction, allow_autoscroll=allow_autoscroll)

    def _sync_atlas_cursor_from_snap(self, snap: UISnapshot | None) -> str:
        return _map_camera_flow.sync_atlas_cursor_from_snap(self, snap)

    def _toggle_map_explorer(self, snap: UISnapshot | None) -> bool:
        return _map_camera_flow.toggle_map_explorer(self, snap)

    def _dispatch_map_explorer(self, action: str) -> bool:
        return _map_camera_flow.dispatch_map_explorer(self, action)

    def _clear_slider_pending(self) -> None:
        _scroll_and_controls.clear_slider_pending(self)

    @staticmethod
    def _find_center_occluding_dialog(snap: UISnapshot) -> ScreenDialog | None:
        return _map_camera_flow.find_center_occluding_dialog(snap)

    def _announce_camera_province(self) -> bool:
        return _map_camera_flow.announce_camera_province(self)

    def _defocus_editbox_safely(self, snap: UISnapshot, scr: ScreenDialog) -> bool:
        clk_fn = getattr(self._executor, "click_point", None)
        if not callable(clk_fn):
            return False
        vp_w = float(snap.viewport_w)
        vp_h = float(snap.viewport_h)

        def _overlaps_interactive(pt: ScreenPoint) -> bool:
            if vp_w > 0 and not (2.0 <= pt.x < vp_w - 2.0):
                return True
            if vp_h > 0 and not (2.0 <= pt.y < vp_h - 2.0):
                return True
            for w in scr.all_items:
                if (w.interactive or w.kind == WidgetKind.EDIT) and w.client_point is not None:
                    hw = max(12.0, w.width * 0.5 + 6.0)
                    hh = max(10.0, w.height * 0.5 + 6.0)
                    if abs(pt.x - w.client_point.x) <= hw and abs(pt.y - w.client_point.y) <= hh:
                        return True
            return False

        candidates: list[ScreenPoint] = []
        for w in scr.all_items:
            if not w.interactive and w.kind == WidgetKind.LABEL and w.client_point is not None:
                candidates.append(w.client_point)
        if scr.window_rect is not None:
            l, t, r, b = scr.window_rect
            if r - l >= 60.0 and b - t >= 40.0:
                candidates.extend(
                    (
                        ScreenPoint((l + r) * 0.5, t + 14.0),
                        ScreenPoint(l + 18.0, t + 14.0),
                        ScreenPoint(r - 18.0, t + 14.0),
                    )
                )
        for pt in candidates:
            if not _overlaps_interactive(pt):
                return bool(clk_fn(pt, right_click=False))
        return False

    def _scroll_with_executor(
        self,
        widget: WidgetNode,
        delta_steps: int,
        *,
        horizontal: bool = False,
        on_done: Callable[[], None] | None = None,
    ) -> bool:
        return _scroll_and_controls.scroll_with_executor(self, widget, delta_steps, horizontal=horizontal, on_done=on_done)

    @staticmethod
    def _compute_autoscroll_request(item: WidgetNode, snap: UISnapshot | None) -> tuple[int, bool] | None:
        return _scroll_and_controls.compute_autoscroll_request(item, snap)

    def _scroll_for_item_navigation(self, item: WidgetNode) -> None:
        _scroll_and_controls.scroll_for_item_navigation(self, item)

    def _manual_scroll_list(self, scr: ScreenDialog, item: WidgetNode | None, delta_steps: int) -> bool:
        return _scroll_and_controls.manual_scroll_list(self, scr, item, delta_steps)

    def _auto_scroll_then_run(
        self,
        snap: UISnapshot,
        scr: ScreenDialog,
        item: WidgetNode,
        *,
        on_ready: Callable[[UISnapshot, ScreenDialog, WidgetNode], Any],
        remaining_hops: int = 8,
        target_node: WidgetNode | None = None,
    ) -> bool:
        return _scroll_and_controls.auto_scroll_then_run(self, snap, scr, item, on_ready=on_ready, remaining_hops=remaining_hops, target_node=target_node)

    def _auto_scroll_then_activate(
        self,
        snap: UISnapshot,
        scr: ScreenDialog,
        item: WidgetNode,
        *,
        right_click: bool = False,
        remaining_hops: int = 8,
    ) -> bool:
        return _scroll_and_controls.auto_scroll_then_activate(self, snap, scr, item, right_click=right_click, remaining_hops=remaining_hops)

    def dispatch_action(self, action: str, char: str = "", gesture_name: str = "") -> bool:
        """Handle command; return True if consumed, False to pass gesture through to CK3."""
        focus_ctx = self.get_focus_state()
        is_edit_sensitive = bool(self._editing_mode) or (focus_ctx.get("item_kind") == WidgetKind.EDIT.value)
        safe_gesture = "" if is_edit_sensitive else gesture_name
        raw_item_label = str(focus_ctx.get("resolved_label") or focus_ctx.get("item_label") or "")
        safe_item_label = "[campo testo]" if is_edit_sensitive else raw_item_label
        cmd_id = self._diagnostics.begin_command(
            action,
            gesture=safe_gesture,
            screen_key=str(focus_ctx.get("active_screen_key") or self._active_screen_key or "mappa"),
            zone_title=str(focus_ctx.get("zone_title") or ""),
            item_label=safe_item_label,
            item_name=str(focus_ctx.get("item_name") or ""),
            item_index=focus_ctx.get("item_index") if focus_ctx.get("items_total") else None,
        )
        prev_pending = self._pending
        self._current_dispatch_cmd_id = cmd_id
        handled = False
        try:
            if (
                self._transition_guard.is_holding
                and not self._editing_mode
                and action != "toggle_hud_mode"
                and action not in _PASSIVE_USER_ACTIONS
            ):
                self._transition_guard.disarm()
            handled = self._dispatch_action_core(action, char=char)
            if (
                handled
                and not self._editing_mode
                and action not in _PASSIVE_USER_ACTIONS
            ):
                self._speech.notify_user_action()
            if self._pending is not None and self._pending is not prev_pending and self._pending.command_id == 0:
                self._pending = replace(self._pending, command_id=cmd_id)
            if not handled:
                self._diagnostics.finish_command(cmd_id, outcome="passthrough", detail="passato a CK3")
            elif self._pending is not None and self._pending.command_id == cmd_id:
                self._diagnostics.finish_command(
                    cmd_id,
                    outcome="inviato",
                    detail=f"in attesa conferma C-06 ({self._pending.action_type})",
                )
            elif action in ("click_map_center", "right_click_map_center"):
                self._diagnostics.finish_command(
                    cmd_id,
                    outcome="inviato",
                    detail="clic mappa inviato senza verifica post-clic",
                )
            else:
                self._diagnostics.finish_command(cmd_id, outcome="annunciato")
            return handled
        except Exception as exc:
            self._diagnostics.finish_command(cmd_id, outcome="verificato_fallito", detail=f"{type(exc).__name__}: {exc}")
            raise
        finally:
            self._current_dispatch_cmd_id = 0

    def _dispatch_action_core(self, action: str, char: str = "") -> bool:
        if action == "toggle_enabled":
            self.toggle_enabled()
            return True
        if action == "report_status":
            self._speech.speak_interrupt(self.get_status_text(), allow_duplicate=True)
            return True
        if not self._enabled:
            return False

        if action in (
            "toggle_help_catalog",
            "quick_help",
            "toggle_context_help",
            "toggle_map_explorer",
            "toggle_hud_mode",
            "toggle_map_radar",
            "toggle_tactical_war",
            "toggle_outliner_focus",
            "back",
        ):
            self._hud_quick_seq += 1

        if action in ("toggle_help_catalog", "quick_help"):
            return self._toggle_help_catalog()
        if action == "toggle_context_help":
            return self._toggle_context_help()
        if self._help_session.is_open:
            return self._dispatch_help_overlay(action)
        if action == "help_back":
            return False

        if self._editing_mode:
            if (
                action
                in (
                    "toggle_labels",
                    "toggle_live_feed_speech",
                    "park_cursor",
                    "toggle_map_explorer",
                    "toggle_hud_mode",
                    "toggle_map_radar",
                    "toggle_tactical_war",
                    "announce_war_bulletin",
                    "toggle_war_alerts",
                    "toggle_feed_mode",
                    "toggle_outliner_focus",
                    "click_map_center",
                    "right_click_map_center",
                    "announce_camera_province",
                    "read_summary",
                    "read_shortcuts",
                    "history_prev",
                    "history_next",
                    "history_first",
                    "history_last",
                    "window_close",
                    "window_back",
                    "window_center_map",
                    "jump_window_actions",
                )
                or action.startswith("open_hud_window:")
                or action.startswith("open_notifications_category:")
                or action.startswith("jump_zone:")
            ):
                return self._reject_if_editing_mode()
            snap_ed = self._last_snapshot
            scr_ed = (
                self._select_active_screen(snap_ed)
                if snap_ed is not None and snap_ed.status == ProviderStatus.READY
                else None
            )
            ed_item = self._resolve_active_editbox(snap_ed, scr_ed) if (snap_ed is not None and scr_ed is not None) else None
            if action == "read_current" and ed_item is not None:
                ed_txt = self._editbox_raw_value(ed_item)
                if ed_item.edit_is_password:
                    self._speech.speak_interrupt(
                        f"Campo protetto {ed_item.label}, {len(ed_txt)} caratteri, cursore a {ed_item.edit_caret_pos}",
                        allow_duplicate=True,
                    )
                else:
                    val_desc = ed_txt if ed_txt else "vuoto"
                    self._speech.speak_interrupt(
                        f"Campo testo {ed_item.label}: {val_desc}, cursore a {ed_item.edit_caret_pos} su {len(ed_txt)}",
                        allow_duplicate=True,
                    )
                return True
            if action in ("back", "next_zone", "prev_zone"):
                if snap_ed is None or scr_ed is None:
                    self._editing_mode = False
                    self._editing_saw_native_focus = False
                    self._editing_grace_until_ms = 0
                    self._awaiting_native_edit_escape = False
                    self._speech.speak_interrupt("Modifica testo terminata", allow_duplicate=True)
                    return action != "back"
                has_esc_cb = bool(ed_item.edit_has_escape_cb) if ed_item is not None else False
                if action == "back" and has_esc_cb:
                    self._editing_mode = False
                    self._editing_saw_native_focus = False
                    self._editing_grace_until_ms = 0
                    self._awaiting_native_edit_escape = True
                    return False
                ok_def = self._defocus_editbox_safely(snap_ed, scr_ed)
                if not ok_def and action == "back":
                    self._speech.play_error()
                    self._speech.speak_interrupt("Impossibile rimuovere il focus dal campo testo", allow_duplicate=True)
                    return True
                self._editing_mode = False
                self._editing_saw_native_focus = False
                self._editing_grace_until_ms = 0
                self._awaiting_native_edit_escape = False
                self._speech.speak_interrupt("Modifica testo terminata", allow_duplicate=True)
                if action != "back":
                    return self._move_zone(scr_ed, step=1 if action == "next_zone" else -1)
                return True
            if action == "activate":
                self._editing_mode = False
                self._editing_saw_native_focus = False
                self._editing_grace_until_ms = 0
                self._speech.speak_interrupt("Confermato", allow_duplicate=True)
                return False
            return False

        if action == "toggle_labels":
            self._include_labels = not self._include_labels
            msg = "Etichette informative incluse" if self._include_labels else "Solo controlli interattivi"
            self._speech.speak_interrupt(msg, allow_duplicate=True)
            if callable(self._on_setting_changed):
                try:
                    self._on_setting_changed("include_labels", self._include_labels)
                except Exception:
                    pass
            self.poll_once()
            return True
        if action == "toggle_live_feed_speech":
            self.toggle_live_feed_speech()
            return True
        if action in ("history_prev", "history_next", "history_first", "history_last"):
            return self.navigate_notification_history(action.split("_", 1)[1])
        if action == "history_filter_prev":
            return self.cycle_notification_history_filter(-1)
        if action == "history_filter_next":
            return self.cycle_notification_history_filter(1)
        if action == "park_cursor":
            ok_park = self._safe_park_cursor(force=True)
            if ok_park:
                self._speech.play_activate()
                self._speech.speak_interrupt("Cursore spostato fuori area.", allow_duplicate=True)
            else:
                self._speech.play_error()
                self._speech.speak_interrupt("Spostamento cursore non disponibile.", allow_duplicate=True)
            return True
        if action.startswith("open_hud_window:"):
            return self._open_hud_window(action.split(":", 1)[1])
        if action.startswith("open_notifications_category:"):
            return self._open_notifications_category(action.split(":", 1)[1])

        snap = self._last_snapshot
        if action == "toggle_map_explorer":
            return self._toggle_map_explorer(snap)

        if action == "announce_war_bulletin":
            return _war_command_flow.announce_war_bulletin(self)
        if action == "toggle_war_alerts":
            return _war_command_flow.toggle_war_alerts(self)
        if snap is not None and snap.status == ProviderStatus.READY:
            if action == "toggle_hud_mode":
                return self._toggle_hud_mode()
            if action == "toggle_map_radar":
                return self._toggle_map_radar()
            if action == "toggle_tactical_war":
                return self._toggle_tactical_war()
            if action == "toggle_feed_mode":
                return self._toggle_feed_mode(from_alt_f=(char == "alt"))
            if action == "toggle_outliner_focus":
                return self._toggle_outliner_focus()

        if self._map_explorer_active:
            if action == "window_close":
                return handle_window_close(self, snap)
            if action == "window_back":
                return self._dispatch_map_explorer("back")
            if action == "window_center_map":
                return self._dispatch_map_explorer("activate")
            if action == "jump_window_actions" or action.startswith("jump_zone:"):
                self._speech.speak_interrupt(
                    "Modalità Esploratore Mappa attiva. Premi Alt più Q o Alt più Backspace per uscire.",
                    allow_duplicate=True,
                )
                return True
            return self._dispatch_map_explorer(action)

        if action == "window_close" and (
            self._map_radar_mode or self._tactical_war_mode or self._feed_mode or self._hud_mode
        ):
            return handle_window_close(self, snap)
        if action == "window_back" and (
            self._entity_focus_group_key
            or self._tactical_war_mode
            or self._map_radar_mode
            or self._feed_mode
            or self._hud_mode
        ):
            return handle_window_back(self, snap)

        if snap is None or snap.status != ProviderStatus.READY:
            return False

        if action == "window_close":
            return handle_window_close(self, snap)
        if action == "window_back":
            return handle_window_back(self, snap)
        if action == "window_center_map":
            return handle_window_center_map(self, snap)
        if action == "jump_window_actions":
            return handle_jump_window_actions(self, snap)
        if action.startswith("jump_zone:"):
            try:
                z_idx = int(action.split(":", 1)[1])
            except ValueError:
                return False
            return handle_jump_to_zone(self, snap, z_idx)

        # Left/right arrows adjust focused Slider/Stepper; otherwise pass through to CK3
        if action in ("left_item", "right_item"):
            cur_scr = self._select_active_screen(snap)
            cur_z, cur_it, z_idx, _ = self._current_zone_and_item(cur_scr)
            if cur_scr is not None and cur_it is not None:
                if cur_it.kind == WidgetKind.SLIDER:
                    return self._adjust_slider_item(cur_scr, cur_it, -0.1 if action == "left_item" else 0.1)
                if cur_it.prev_point is not None or cur_it.next_point is not None:
                    return self._adjust_stepper_item(cur_scr, cur_it, direction=-1 if action == "left_item" else 1)
                if cur_scr.screen_key in ("game_rules", "game_rules_window") and cur_it.zone_key == "rules" and not cur_it.interactive:
                    self._speech.play_boundary()
                    self._speech.speak_interrupt("Regola in sola lettura durante la partita.", allow_duplicate=True)
                    return True
            return False

        if action == "click_map_center":
            blocker = self._find_center_occluding_dialog(snap)
            if blocker is not None:
                self._speech.play_error()
                self._speech.speak_interrupt(f"Centro mappa coperto da {blocker.title}", allow_duplicate=True)
                return True
            lobby_scr = next((s for s in snap.screens if s.screen_key == "lobbyview"), None)
            active_scr = self._select_active_screen(snap)
            armed_lobby = False
            if lobby_scr is not None and (active_scr is None or active_scr.screen_key == "lobbyview" or not active_scr.is_modal):
                now = int(self._clock_ms())
                self._pending = PendingActivation(
                    action_type="lobby_map_click",
                    widget_id=0,
                    widget_label="Centro mappa",
                    screen_key="lobbyview",
                    before_sig=snap.scoped_signature("lobbyview"),
                    created_ms=now,
                    min_confirm_ms=now + 80,
                    timeout_ms=1600,
                    before_summary=lobby_scr.summary_text,
                )
                armed_lobby = True
            pname = ""
            if lobby_scr is None and self._world_reader is not None:
                pname = short_province_target_name(self._world_reader.read_camera_province(), self._map_atlas)
            ok_clk = self._executor.click_screen_center(right_click=False)
            if ok_clk:
                self._speech.play_activate()
                if pname:
                    self._speech.speak_interrupt(f"Selezionato su mappa: {pname}", allow_duplicate=True)
            else:
                if armed_lobby:
                    self._pending = None
                self._speech.play_error()
            return ok_clk

        if action == "right_click_map_center":
            blocker = self._find_center_occluding_dialog(snap)
            if blocker is not None:
                self._speech.play_error()
                self._speech.speak_interrupt(f"Centro mappa coperto da {blocker.title}", allow_duplicate=True)
                return True
            pname = ""
            if self._world_reader is not None:
                pname = short_province_target_name(self._world_reader.read_camera_province(), self._map_atlas)
            ok_r = self._executor.click_screen_center(right_click=True)
            if ok_r:
                self._speech.play_activate()
                if pname:
                    self._speech.speak_interrupt(f"Ordine su {pname}", allow_duplicate=True)
            else:
                self._speech.play_error()
            return ok_r

        if action == "announce_camera_province":
            return self._announce_camera_province()

        if action == "read_summary":
            if char == "alt_i" and not self._editing_mode:
                if _character_realm_flow.open_character_interactions(self, snap):
                    return True
            scr = self._select_active_screen(snap)
            summary = ""
            if scr is not None and scr.summary_text and scr.summary_text != scr.title:
                summary = scr.summary_text
            elif scr is not None and self._last_hud_summary:
                summary = f"{scr.title}. {self._last_hud_summary}"
            elif scr is not None and scr.summary_text:
                summary = scr.summary_text
            else:
                summary = self._last_hud_summary or snap.version_banner
                if self._world_reader is not None:
                    clk_fn = getattr(self._world_reader, "read_game_clock", None)
                    if callable(clk_fn):
                        try:
                            d_txt, paused, spd = clk_fn()
                            c_str = format_game_clock_status(d_txt, paused, spd)
                            if c_str:
                                summary = f"{c_str}. {summary}" if summary else c_str
                        except Exception:
                            pass
            if summary:
                self._speech.speak_interrupt(summary, allow_duplicate=True)
            else:
                self._speech.speak_interrupt("Nessun riepilogo di stato disponibile.", allow_duplicate=True)
            return True

        if action == "read_shortcuts":
            scr = self._select_active_screen(snap)
            if scr is not None and scr.active_shortcuts:
                self._speech.speak_interrupt(
                    "Scorciatoie attive: " + ", ".join(scr.active_shortcuts),
                    allow_duplicate=True,
                )
            elif self._last_hud_summary:
                self._speech.speak_interrupt(f"HUD: {self._last_hud_summary}", allow_duplicate=True)
            else:
                self._speech.speak_interrupt("Nessuna scorciatoia rapida esposta in questa finestra.", allow_duplicate=True)
            return True

        scr = self._select_active_screen(snap)
        if scr is None:
            return False

        zone, item, z_idx, i_idx = self._current_zone_and_item(scr)

        if (
            snap.focused_is_editbox
            and item is not None
            and item.kind == WidgetKind.EDIT
            and item.has_native_focus
            and action in ("first_item", "last_item")
        ):
            return False

        if action in ("row_primary_action", "row_secondary_action", "row_list_actions"):
            if snap.focused_is_editbox or item is None:
                return False
            base_scr = (
                self._select_active_base_screen(snap)
                if (scr.zones and scr.zones[0].key == "entity_focus")
                else scr
            )
            if base_scr is None:
                base_scr = scr
            plan = resolve_row_actions(base_scr, item)
            if action == "row_list_actions":
                self._speech.speak_interrupt(
                    format_row_actions_announcement(plan),
                    allow_duplicate=True,
                )
                return True
            choice = plan.primary if action == "row_primary_action" else plan.secondary
            if choice is None:
                self._speech.play_error()
                empty_msg = (
                    "Nessuna azione primaria per questa voce."
                    if action == "row_primary_action"
                    else "Nessuna azione secondaria per questa voce."
                )
                self._speech.speak_interrupt(empty_msg, allow_duplicate=True)
                return True
            had_pending_before = self._pending is not None
            handled = self._activate_item(snap, base_scr, choice.widget, right_click=choice.right_click)
            if (
                not had_pending_before
                and self._pending is not None
                and base_scr.screen_key not in ("message_feed_panel", "tactical_war_panel", "map_radar_panel")
                and (choice.widget.widget_id != item.widget_id or choice.right_click)
            ):
                self._speech.speak_interrupt(
                    f"Eseguo: {choice.display_label}",
                    allow_duplicate=True,
                )
            return handled

        if action == "jump_initial":
            if snap.focused_is_editbox:
                return False
            if zone is None or len(zone.items) < 2:
                return False
            res = find_next_index_by_initial(zone.items, i_idx, char)
            if res.status == "found" and res.target_index is not None:
                return self._jump_item(scr, zone, z_idx, res.target_index, boundary=res.wrapped)
            if res.status == "only_current":
                self._speech.play_boundary()
                self._speech.speak_interrupt(f"Unica voce con {res.matched_letter}", allow_duplicate=True)
                return True
            self._speech.play_error()
            self._speech.speak_interrupt(f"Nessuna voce con {res.matched_letter}", allow_duplicate=True)
            return True

        if action == "next_item":
            return self._move_item(scr, zone, z_idx, i_idx, delta=1)
        if action == "prev_item":
            return self._move_item(scr, zone, z_idx, i_idx, delta=-1)
        if action == "first_item":
            return self._jump_item(scr, zone, z_idx, 0)
        if action == "last_item":
            if zone and zone.items:
                return self._jump_item(scr, zone, z_idx, len(zone.items) - 1)
            return True
        if action == "page_down":
            if item is not None and item.kind == WidgetKind.SLIDER:
                return self._adjust_slider_item(scr, item, 0.25)
            return self._move_item(scr, zone, z_idx, i_idx, delta=5, clamp=True)
        if action == "page_up":
            if item is not None and item.kind == WidgetKind.SLIDER:
                return self._adjust_slider_item(scr, item, -0.25)
            return self._move_item(scr, zone, z_idx, i_idx, delta=-5, clamp=True)
        if action == "next_zone":
            return self._move_zone(scr, step=1)
        if action == "prev_zone":
            return self._move_zone(scr, step=-1)
        if action == "next_entity":
            return self._move_entity(snap, scr, step=1)
        if action == "prev_entity":
            return self._move_entity(snap, scr, step=-1)
        if action == "enter_entity_focus":
            return self._enter_entity_focus(snap, scr)
        if action == "exit_entity_focus":
            return self._exit_entity_focus(snap, announce_if_inactive=True)
        if action == "cycle_screen":
            return self._cycle_screen(snap, reverse=False)
        if action == "cycle_screen_prev":
            return self._cycle_screen(snap, reverse=True)
        if action == "read_current":
            if zone and item:
                if self._can_defer_item_speech(snap, item):
                    self._speech.speak_interrupt(f"{scr.title}, {zone.title}", allow_duplicate=True)
                    self._request_deferred_item_speech(snap, scr, zone, item, index=i_idx, use_queue=True)
                else:
                    self._auto_hover_seq += 1
                    self._emit_item_announcement(
                        item,
                        index=i_idx,
                        total=len(zone.items),
                        use_queue=False,
                        prefix=f"{scr.title}, {zone.title}",
                    )
            else:
                msg = f"{scr.title}, nessun elemento"
                self._speech.speak_interrupt(msg, allow_duplicate=True)
            return True
        if action == "read_details":
            if scr.narrative_texts:
                self._speech.speak_interrupt(". ".join(scr.narrative_texts), allow_duplicate=True)
            else:
                self._speech.speak_interrupt(f"{scr.title}: nessun testo descrittivo aggiuntivo.", allow_duplicate=True)
            return True
        if action == "read_tooltip":
            if item is None:
                self._speech.speak_interrupt("Nessun elemento selezionato.", allow_duplicate=True)
                return True
            if item.tooltip.strip():
                self._speech.speak_interrupt(item.tooltip, allow_duplicate=True)
                return True
            if not item.has_tooltip and not needs_tooltip_enrichment(
                item.label,
                name=item.name,
                kind_value=item.kind.value,
                path=item.path,
                interactive=item.interactive,
            ):
                self._speech.speak_interrupt("Nessun tooltip disponibile per questo elemento.", allow_duplicate=True)
                return True
            if not is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h):
                if item.scroll_area is not None:
                    return self._auto_scroll_then_run(
                        snap,
                        scr,
                        item,
                        on_ready=lambda _f, _s, upd: self._trigger_smart_hover(upd),
                    )
                self._speech.speak_interrupt("Elemento fuori schermo per leggere il tooltip.", allow_duplicate=True)
                return True
            if not self._trigger_smart_hover(item):
                self._speech.speak_interrupt("Impossibile aprire il tooltip per questo elemento.", allow_duplicate=True)
            return True
        if action == "activate":
            return self._activate_item(snap, scr, item, right_click=False)
        if action == "context_click":
            return self._activate_item(snap, scr, item, right_click=True)
        if action == "scroll_up":
            return self._manual_scroll_list(scr, item, 3)
        if action == "scroll_down":
            return self._manual_scroll_list(scr, item, -3)
        if action == "back":
            if self._entity_focus_group_key:
                return self._exit_entity_focus(snap, announce_if_inactive=False)
            if self._world_war_menu is not None:
                self._world_war_menu = None
                self._active_screen_key = "tactical_war_panel"
                self._speech.speak_interrupt("Torno al Centro Comando Guerre.", allow_duplicate=True)
                return True
            if self._tactical_war_mode:
                self._tactical_war_mode = False
                self._tactical_cache = None
                self._active_screen_key = ""
                self._safe_park_cursor(force=False)
                self._speech.speak_interrupt("Vista tattica chiusa.", allow_duplicate=True)
                self.poll_once()
                return True
            if self._map_radar_mode:
                self._map_radar_mode = False
                self._sync_map_pins_mode()
                self._radar_extra_pins = ()
                self._active_screen_key = ""
                self._safe_park_cursor(force=False)
                self._speech.speak_interrupt("Radar mappa chiuso.", allow_duplicate=True)
                self.poll_once()
                return True
            if self._feed_mode:
                self._feed_mode = False
                self._feed_tactical_world = None
                self._active_screen_key = ""
                self._safe_park_cursor(force=False)
                self._speech.speak_interrupt("Cronologia messaggi chiusa.", allow_duplicate=True)
                self.poll_once()
                return True
            if self._hud_mode:
                self._hud_mode = False
                self._active_screen_key = ""
                self._safe_park_cursor(force=False)
                self._speech.speak_interrupt("Pannello HUD chiuso.", allow_duplicate=True)
                self.poll_once()
                return True
            self._preferred_screen_key = ""
            self._preferred_overrides_modal = False
            self._pending = None
            return False

        return False

    def _move_item(
        self,
        scr: ScreenDialog,
        zone: ScreenZone | None,
        z_idx: int,
        i_idx: int,
        delta: int,
        clamp: bool = False,
    ) -> bool:
        self._clear_slider_pending()
        self._scroll_seq += 1
        if zone is None or not zone.items:
            self._speech.play_error()
            self._speech.speak_interrupt("Nessun elemento in questa zona", allow_duplicate=True)
            return True
        total = len(zone.items)
        nxt = i_idx + delta
        edge_dir = 1 if delta > 0 else -1

        if (nxt < 0 or nxt >= total) and zone.scrollable and total > 1:
            if _scroll_and_controls.handle_edge_scroll_move(
                self, scr, zone, z_idx, i_idx, edge_dir, clamp=clamp
            ):
                return True

        self._scroll_edge_armed = None
        if clamp:
            if nxt < 0:
                nxt = 0
                self._speech.play_boundary()
            elif nxt >= total:
                nxt = total - 1
                self._speech.play_boundary()
            else:
                self._speech.play_move()
        else:
            if nxt < 0:
                nxt = total - 1
                self._speech.play_boundary()
            elif nxt >= total:
                nxt = 0
                self._speech.play_boundary()
            else:
                self._speech.play_move()

        self._set_cursor(scr.screen_key, z_idx, nxt)
        it = zone.items[nxt]
        self._speak_item_or_defer(self._last_snapshot, scr, zone, it, index=nxt)
        self._scroll_for_item_navigation(it)
        return True

    @staticmethod
    def _compute_cross_zone_result_deltas(
        active_scr: ScreenDialog,
        pend: PendingActivation,
    ) -> list[tuple[str, str, int, int]]:
        if active_scr.zones and active_scr.zones[0].key == "entity_focus":
            return []
        current_counts = {z.key: len(z.items) for z in active_scr.zones}
        before_keys: set[str] = set()
        deltas: list[tuple[str, str, int, int]] = []
        for z_key, z_title, before_cnt in pend.before_zone_counts:
            before_keys.add(z_key)
            if z_key == pend.before_zone_key or z_key in _SERVICE_FILTER_ZONE_SKIP:
                continue
            after_cnt = current_counts.get(z_key, 0)
            if after_cnt != before_cnt:
                deltas.append((z_key, z_title, before_cnt, after_cnt))
        for z in active_scr.zones:
            if z.key == pend.before_zone_key or z.key in _SERVICE_FILTER_ZONE_SKIP or z.key in before_keys:
                continue
            after_cnt = len(z.items)
            if after_cnt != 0:
                deltas.append((z.key, z.title, 0, after_cnt))
        return deltas

    @staticmethod
    def _format_cross_zone_deltas(deltas: list[tuple[str, str, int, int]]) -> list[str]:
        parts: list[str] = []
        for z_key, z_title, _, after_cnt in deltas:
            label = (z_title or z_key).strip()
            if after_cnt == 0:
                parts.append(f"{label}: nessun risultato")
            else:
                parts.append(f"{label}: {after_cnt}")
        return parts

    def _jump_item(
        self,
        scr: ScreenDialog,
        zone: ScreenZone | None,
        z_idx: int,
        target_idx: int,
        *,
        boundary: bool = True,
    ) -> bool:
        self._clear_slider_pending()
        self._scroll_seq += 1
        if zone is None or not zone.items:
            self._speech.play_error()
            return True
        self._scroll_edge_armed = None
        total = len(zone.items)
        idx = max(0, min(target_idx, total - 1))
        self._set_cursor(scr.screen_key, z_idx, idx)
        if boundary:
            self._speech.play_boundary()
        else:
            self._speech.play_move()
        it = zone.items[idx]
        self._speak_item_or_defer(self._last_snapshot, scr, zone, it, index=idx)
        self._scroll_for_item_navigation(it)
        return True

    def _move_zone(self, scr: ScreenDialog, step: int) -> bool:
        self._clear_slider_pending()
        self._scroll_seq += 1
        self._scroll_edge_armed = None
        if len(scr.zones) <= 1:
            self._speech.play_boundary()
            zone, item, _, i_idx = self._current_zone_and_item(scr)
            if zone and item:
                if self._can_defer_item_speech(self._last_snapshot, item):
                    self._speech.speak_interrupt(f"Zona unica {zone.title}", allow_duplicate=True)
                    self._request_deferred_item_speech(self._last_snapshot, scr, zone, item, index=i_idx, use_queue=True)
                else:
                    self._auto_hover_seq += 1
                    self._emit_item_announcement(
                        item,
                        index=i_idx,
                        total=len(zone.items),
                        use_queue=False,
                        prefix=f"Zona unica {zone.title}",
                    )
            return True
        z_idx, _ = self._get_cursor(scr)
        nxt_z = (z_idx + step) % len(scr.zones)
        self._set_cursor(scr.screen_key, nxt_z, 0)
        zone = scr.zones[nxt_z]
        self._speech.play_move()
        if zone.items:
            first_it = zone.items[0]
            self._scroll_for_item_navigation(first_it)
            self._speech.speak_interrupt(f"Zona {nxt_z + 1} di {len(scr.zones)}: {zone.title}", allow_duplicate=True)
            self._speak_item_or_defer(self._last_snapshot, scr, zone, first_it, index=0, use_queue=True)
        else:
            self._auto_hover_seq += 1
            self._speech.speak_interrupt(f"Zona {nxt_z + 1} di {len(scr.zones)}: {zone.title}, vuota", allow_duplicate=True)
        return True

    @staticmethod
    def _collect_screen_entity_groups(scr: ScreenDialog) -> list[tuple[str, str, list[WidgetNode]]]:
        """Collect distinct entity groups in visual order across all zones of a full ScreenDialog."""
        by_key: dict[str, tuple[str, list[WidgetNode]]] = {}
        order: list[str] = []
        seen_ids: set[int] = set()
        for z in scr.zones:
            for w in z.items:
                gk = w.group_key
                if not gk:
                    continue
                pre_items = scr.detail_items_for_group(gk)
                if pre_items:
                    if gk not in by_key:
                        p_seen: set[int] = set()
                        order.append(gk)
                        by_key[gk] = (w.group_label or w.label or "Entità", [pw for pw in pre_items if pw.widget_id not in p_seen and not p_seen.add(pw.widget_id)])
                    continue
                if w.widget_id in seen_ids:
                    continue
                seen_ids.add(w.widget_id)
                if gk not in by_key:
                    order.append(gk)
                    by_key[gk] = (w.group_label or w.label or "Entità", [w])
                else:
                    by_key[gk][1].append(w)
        return [(gk, by_key[gk][0], by_key[gk][1]) for gk in order]

    def _move_entity(self, snap: UISnapshot, scr: ScreenDialog, step: int) -> bool:
        """Jump to the previous or next entity group in the current zone or in entity focus mode."""
        self._clear_slider_pending()
        self._scroll_seq += 1
        self._scroll_edge_armed = None
        if self._entity_focus_group_key and scr.screen_key == self._entity_focus_screen_key:
            base_scr = self._select_active_base_screen(snap) or snap.find_screen(scr.screen_key) or scr
            groups = self._collect_screen_entity_groups(base_scr)
            if not groups:
                return self._exit_entity_focus(snap, announce_if_inactive=False)
            cur_pos = next((idx for idx, g in enumerate(groups) if g[0] == self._entity_focus_group_key), 0)
            target_pos = cur_pos + step
            if target_pos < 0 or target_pos >= len(groups):
                bound_lbl = groups[cur_pos][1]
                edge_msg = "Prima entità" if step < 0 else "Ultima entità"
                self._speech.play_boundary()
                self._speech.speak_interrupt(f"{edge_msg}: {bound_lbl}", allow_duplicate=True)
                return True
            gk, glbl, items = groups[target_pos]
            self._entity_focus_group_key = gk
            self._entity_focus_group_label = glbl
            self._set_cursor(base_scr.screen_key, 0, 0)
            self._speech.play_move()
            focused_scr = self._build_entity_focus_screen(base_scr) or scr
            first_item = items[0]
            self._scroll_for_item_navigation(first_item)
            self._speech.speak_interrupt(f"Dettaglio {glbl}, {len(items)} voci.", allow_duplicate=True)
            self._speak_item_or_defer(snap, focused_scr, focused_scr.zones[0], first_item, index=0, use_queue=True)
            return True

        zone, item, z_idx, i_idx = self._current_zone_and_item(scr)
        if zone is None or not zone.items:
            self._speech.play_error()
            self._speech.speak_interrupt("Nessun elemento in questa zona.", allow_duplicate=True)
            return True

        zone_groups: list[tuple[str, str, int, int]] = []
        pos_by_key: dict[str, int] = {}
        for idx, w in enumerate(zone.items):
            if not w.group_key:
                continue
            if w.group_key not in pos_by_key:
                pos_by_key[w.group_key] = len(zone_groups)
                zone_groups.append((w.group_key, w.group_label or w.label or "Entità", idx, 1))
            else:
                g_i = pos_by_key[w.group_key]
                gk, glbl, start_i, cnt = zone_groups[g_i]
                zone_groups[g_i] = (gk, glbl, start_i, cnt + 1)

        if not zone_groups:
            self._speech.play_boundary()
            self._speech.speak_interrupt("Nessun raggruppamento per entità in questa zona.", allow_duplicate=True)
            return True

        cur_key = item.group_key if item is not None else ""
        if cur_key and cur_key in pos_by_key:
            cur_pos = pos_by_key[cur_key]
            target_pos = cur_pos + step
        elif step > 0:
            nxt_g = next((pos_by_key[w.group_key] for w in zone.items[i_idx + 1 :] if w.group_key in pos_by_key), 0)
            target_pos = nxt_g
        else:
            prev_g = next(
                (pos_by_key[w.group_key] for w in reversed(zone.items[:i_idx]) if w.group_key in pos_by_key),
                len(zone_groups) - 1,
            )
            target_pos = prev_g

        if target_pos < 0 or target_pos >= len(zone_groups):
            bound_pos = 0 if step < 0 else len(zone_groups) - 1
            bound_lbl = zone_groups[bound_pos][1]
            edge_msg = "Prima entità" if step < 0 else "Ultima entità"
            self._speech.play_boundary()
            self._speech.speak_interrupt(f"{edge_msg}: {bound_lbl}", allow_duplicate=True)
            return True

        target_gk, target_lbl, target_idx, target_cnt = zone_groups[target_pos]
        pre_detail = scr.detail_items_for_group(target_gk)
        if pre_detail:
            target_cnt = len(pre_detail)
        self._set_cursor(scr.screen_key, z_idx, target_idx)
        target_item = zone.items[target_idx]
        self._scroll_for_item_navigation(target_item)
        self._speech.play_move()
        self._speech.speak_interrupt(f"{target_lbl}, {target_cnt} voci.", allow_duplicate=True)
        self._speak_item_or_defer(snap, scr, zone, target_item, index=target_idx, use_queue=True)
        return True

    def _enter_entity_focus(self, snap: UISnapshot, scr: ScreenDialog) -> bool:
        """Open single-entity detail view collecting all controls for the focused character/entity."""
        self._clear_slider_pending()
        self._scroll_seq += 1
        self._scroll_edge_armed = None
        if self._entity_focus_group_key and scr.screen_key == self._entity_focus_screen_key:
            zone, _, _, _ = self._current_zone_and_item(scr)
            cnt = len(zone.items) if zone is not None else 0
            self._speech.play_boundary()
            self._speech.speak_interrupt(
                f"Già nel dettaglio di {self._entity_focus_group_label}, {cnt} voci.",
                allow_duplicate=True,
            )
            return True

        zone, item, z_idx, i_idx = self._current_zone_and_item(scr)
        if zone is None or item is None or not item.group_key:
            self._speech.play_boundary()
            self._speech.speak_interrupt("Nessun dettaglio raggruppato per questa voce.", allow_duplicate=True)
            return True

        entity_lbl = item.group_label or item.label or "Entità"
        self._entity_focus_saved_cursor = (z_idx, i_idx)
        self._entity_focus_screen_key = scr.screen_key
        self._entity_focus_group_key = item.group_key
        self._entity_focus_group_label = entity_lbl

        focused_scr = self._build_entity_focus_screen(scr)
        if focused_scr is None or not focused_scr.zones or not focused_scr.zones[0].items:
            self._clear_entity_focus()
            self._speech.play_error()
            self._speech.speak_interrupt("Impossibile raccogliere i dettagli dell'entità.", allow_duplicate=True)
            return True

        self._set_cursor(scr.screen_key, 0, 0)
        first_item = focused_scr.zones[0].items[0]
        total = len(focused_scr.zones[0].items)
        self._scroll_for_item_navigation(first_item)
        self._speech.play_activate()
        self._speech.speak_interrupt(f"Dettaglio {entity_lbl}, {total} voci.", allow_duplicate=True)
        self._speak_item_or_defer(snap, focused_scr, focused_scr.zones[0], first_item, index=0, use_queue=True)
        return True

    def _exit_entity_focus(self, snap: UISnapshot | None, *, announce_if_inactive: bool = True) -> bool:
        """Close single-entity detail view and restore the exact cursor position in the full screen."""
        self._clear_slider_pending()
        self._scroll_seq += 1
        self._scroll_edge_armed = None
        if not self._entity_focus_group_key:
            if announce_if_inactive:
                self._speech.play_boundary()
                self._speech.speak_interrupt("Nessun dettaglio entità aperto.", allow_duplicate=True)
                return True
            return False

        prev_label = self._entity_focus_group_label or "Entità"
        saved_key = self._entity_focus_screen_key
        saved_cursor = self._entity_focus_saved_cursor
        self._clear_entity_focus(restore_cursor=False)

        if saved_key and saved_cursor is not None:
            self._cursor_by_screen[saved_key] = saved_cursor

        restored_txt = ""
        if snap is not None:
            restored_scr = self._select_active_screen(snap)
            if restored_scr is not None:
                restored_txt = self._format_current(restored_scr)
                _, r_item, _, _ = self._current_zone_and_item(restored_scr)
                if r_item is not None:
                    self._scroll_for_item_navigation(r_item)

        self._speech.play_move()
        if restored_txt:
            self._speech.speak_interrupt(f"Uscito dal dettaglio {prev_label}. {restored_txt}", allow_duplicate=True)
        else:
            self._speech.speak_interrupt(f"Uscito dal dettaglio {prev_label}.", allow_duplicate=True)
        return True

    def _cycle_screen(self, snap: UISnapshot, reverse: bool = False) -> bool:
        if len(snap.screens) <= 1:
            self._speech.play_boundary()
            scr = self._select_active_screen(snap)
            if scr:
                hint = (
                    " Usa Alt più Freccia Destra o Sinistra per cambiare zona."
                    if len(scr.zones) > 1
                    else ""
                )
                self._speech.speak_interrupt(f"Finestra unica: {scr.title}.{hint}", allow_duplicate=True)
            return True
        if snap.screens[0].is_modal and (
            snap.screens[0].screen_key.startswith("dropdown_popup_")
            or not self._preferred_overrides_modal
        ):
            self._speech.play_error()
            self._speech.speak_interrupt(f"Finestra modale attiva: {snap.screens[0].title}", allow_duplicate=True)
            return True
        keys = [s.screen_key for s in snap.screens]
        cur = self._active_screen_key if self._active_screen_key in keys else keys[0]
        idx = keys.index(cur)
        nxt_idx = (idx - 1 if reverse else idx + 1) % len(keys)
        if self._entity_focus_group_key:
            if self._entity_focus_saved_cursor is not None and self._entity_focus_screen_key:
                self._cursor_by_screen[self._entity_focus_screen_key] = self._entity_focus_saved_cursor
            self._clear_entity_focus()
        self._preferred_screen_key = keys[nxt_idx]
        self._preferred_overrides_modal = True
        nxt_scr = snap.screens[nxt_idx]
        self._active_screen_key = nxt_scr.screen_key
        self._active_screen_identity = (nxt_scr.screen_key, nxt_scr.dialog_id, nxt_scr.title)
        self._last_selected_tabs_by_screen[nxt_scr.screen_key] = self._selected_tab_signature(nxt_scr)
        self._scroll_seq += 1
        self._scroll_edge_armed = None
        self._editing_mode = False
        self._editing_saw_native_focus = False
        self._awaiting_native_edit_escape = False
        self._reset_tooltip_cache()
        self._announce_screen_with_current(snap, nxt_scr)
        return True

    def get_quick_nav_model(self) -> QuickNavModel | None:
        """Read current screen state and build a searchable QuickNavModel for the NVDA dialog."""
        if not self._enabled:
            self._speech.speak_interrupt("Accessibilità CK3 sospesa. Premi NVDA più Shift più E per riattivarla.", allow_duplicate=True)
            return None
        if self._help_session.is_open:
            self.announce_help_overlay_active()
            return None
        if self._reject_if_editing_mode():
            return None
        snap = self._provider.read_snapshot(include_labels=self._include_labels, hud_mode=self._hud_mode)
        if snap.status == ProviderStatus.READY:
            snap = self._enrich_snapshot_window_actions(snap)
            self._last_snapshot = snap
        elif self._last_snapshot is not None:
            snap = self._enrich_snapshot_window_actions(self._last_snapshot)
        if snap is None or snap.status != ProviderStatus.READY:
            self._speech.speak_interrupt("Gioco non pronto per aprire il Navigatore Rapido.", allow_duplicate=True)
            return None

        scr = self._select_active_screen(snap)
        if scr is None:
            hud_snap = snap if self._hud_mode else self._provider.read_snapshot(include_labels=self._include_labels, hud_mode=True)
            if hud_snap.status == ProviderStatus.READY:
                scr = hud_snap.find_screen("hud_panel")
        if scr is None:
            self._speech.speak_interrupt("Nessuna schermata attiva da aprire nel Navigatore Rapido.", allow_duplicate=True)
            return None

        z_idx, i_idx = self._get_cursor(scr)
        self._diagnostics.record_event("quick_nav", f"Apertura Navigatore Rapido: {scr.title}")

        def _resolve_qn_label(w: WidgetNode) -> str:
            cached = self._tooltip_label_cache.get((w.widget_id, w.label))
            if cached:
                return cached
            if w.tooltip and needs_tooltip_enrichment(
                w.label,
                name=w.name,
                kind_value=w.kind.value,
                path=w.path,
                interactive=w.interactive,
            ):
                merged, _ = summarize_tooltip_for_item(w.label, w.tooltip)
                if merged:
                    return merged
            return w.label

        return build_quick_nav_model(
            scr,
            active_zone_index=z_idx,
            active_item_index=i_idx,
            resolved_label_fn=_resolve_qn_label,
        )

    def execute_quick_nav_choice(self, entry: QuickNavEntry, mode: str = "activate") -> bool:
        """Apply a chosen QuickNavEntry back inside CK3 (focus_only, activate, or context_click)."""
        if not self._enabled:
            return False
        want_hud = self._hud_mode or (entry.screen_key == "hud_panel")
        snap = self._provider.read_snapshot(include_labels=self._include_labels, hud_mode=want_hud)
        if snap.status == ProviderStatus.READY:
            snap = self._enrich_snapshot_window_actions(snap)
            self._last_snapshot = snap
        elif _character_realm_flow.is_realm_item(entry.widget):
            self._speech.speak_interrupt("Dati territoriali non disponibili. Riapri la ricerca.", allow_duplicate=True)
            return False
        elif self._last_snapshot is not None:
            snap = self._enrich_snapshot_window_actions(self._last_snapshot)
        if snap is None or snap.status != ProviderStatus.READY:
            self._speech.speak_interrupt("Impossibile raggiungere la finestra di gioco.", allow_duplicate=True)
            return False

        scr = snap.find_screen(entry.screen_key)
        if scr is None:
            active_virtual = self._select_active_screen(snap)
            if active_virtual is not None and active_virtual.screen_key == entry.screen_key:
                scr = active_virtual
        if scr is None:
            self._speech.play_error()
            self._speech.speak_interrupt(f"Schermata {entry.screen_title} non più aperta.", allow_duplicate=True)
            return False

        if entry.screen_key == "hud_panel":
            self._clear_virtual_modes(clear_hud=False, clear_map_explorer=True)
            self._hud_mode = True
        elif entry.screen_key not in ("tactical_war_panel", "map_radar_panel", "message_feed_panel"):
            self._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
        self._active_screen_key = scr.screen_key
        self._preferred_screen_key = scr.screen_key
        target_w = self._find_widget_in_screen(scr, entry.widget.widget_id)
        if _character_realm_flow.is_realm_item(entry.widget) and (
            target_w is None or target_w.name != entry.widget.name or target_w.path != entry.widget.path
        ):
            self._speech.speak_interrupt("Dati territoriali cambiati. Riapri la ricerca.", allow_duplicate=True)
            return False
        real_pos: tuple[int, int] | None = None
        if target_w is not None:
            for zi, z in enumerate(scr.zones):
                for ii, w in enumerate(z.items):
                    if w.widget_id == target_w.widget_id:
                        real_pos = (zi, ii)
                        break
                if real_pos is not None:
                    break
        if real_pos is not None:
            z_idx, i_idx = real_pos
        else:
            z_idx = max(0, min(entry.zone_index, max(0, len(scr.zones) - 1)))
            items_tmp = scr.zones[z_idx].items if scr.zones else ()
            i_idx = max(0, min(entry.item_index, max(0, len(items_tmp) - 1)))
        items_in_z = scr.zones[z_idx].items if scr.zones else ()
        self._set_cursor(scr.screen_key, z_idx, i_idx)

        if target_w is None and items_in_z:
            target_w = items_in_z[i_idx]
        if target_w is None:
            target_w = entry.widget

        self._diagnostics.record_event("quick_nav_exec", f"{mode} ({scr.screen_key}): {target_w.label}")
        if mode == "focus_only" or not target_w.interactive:
            self._emit_item_announcement(
                target_w,
                index=i_idx,
                total=max(1, len(items_in_z)),
                use_queue=False,
            )
            return True
        return self._activate_item(snap, scr, target_w, right_click=(mode == "context_click"))

    def get_atlas_explorer_context(self) -> tuple[AtlasExplorerModel, str] | None:
        return _map_camera_flow.get_atlas_explorer_context(self)

    def sync_atlas_from_game(self) -> str:
        return _map_camera_flow.sync_atlas_from_game(self)

    def execute_atlas_choice(self, title_id: str, mode: str = "center_in_game") -> bool:
        return _map_camera_flow.execute_atlas_choice(self, title_id, mode)

    def _activate_item(
        self,
        snap: UISnapshot,
        scr: ScreenDialog,
        item: WidgetNode | None,
        right_click: bool = False,
    ) -> bool:
        self._clear_slider_pending()
        if item is None:
            self._speech.play_error()
            return True

        if not item.enabled:
            spoken_it, _ = self._enrich_item_for_speech(item)
            if is_radio_toggle(item) and item.selected:
                self._speech.play_activate()
            else:
                self._speech.play_error()
            self._speech.speak_interrupt(
                format_disabled_activation_feedback(item, spoken_it.label), allow_duplicate=True
            )
            if item.tooltip.strip():
                self._speech.speak_queue(f"Motivo: {item.tooltip}", allow_duplicate=True)
            elif item.has_tooltip and is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h):
                self._trigger_smart_hover(item, prefix="Motivo: ", interrupt=False)
            return True

        if item.kind == WidgetKind.LABEL and not item.interactive and item.client_point is None:
            self._speech.speak_interrupt(
                "Testo informativo, premi Freccia Giù per le opzioni o i controlli.",
                allow_duplicate=True,
            )
            return True

        if scr.screen_key == "world_war_options_menu":
            return _war_command_flow.handle_world_war_option_activate(self, item)

        if scr.screen_key == "tactical_war_panel":
            if item.name.startswith("world_war_item:"):
                return _war_command_flow.handle_world_war_item_action(self, item, right_click)
            if item.client_point is not None and is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h):
                ok_tac = self._executor.click_widget(item, right_click=right_click)
                self._tactical_war_mode = False
                self._tactical_cache = None
                self._active_screen_key = ""
                if ok_tac:
                    self._speech.play_activate()
                    msg_tac = (
                        f"Ordine inviato su mappa: {item.label}"
                        if right_click
                        else f"Selezionato su mappa: {item.label}"
                    )
                    self._speech.speak_interrupt(msg_tac, allow_duplicate=True)
                else:
                    self._speech.play_error()
                return True
            if item.name.startswith("tactical_prov:"):
                if right_click:
                    self._speech.play_error()
                    self._speech.speak_interrupt(
                        "Elemento fuori schermo: premi Invio per centrare la camera sulla provincia.",
                        allow_duplicate=True,
                    )
                    return True
                query = item.name.split(":", 1)[1].strip()
                if query:
                    self._tactical_war_mode = False
                    self._tactical_cache = None
                    self._active_screen_key = ""
                    self._speech.play_activate()
                    self._speech.speak_interrupt(f"Apro Trova Titolo per centrare su {query}", allow_duplicate=True)
                    if self._executor.open_find_title(query):
                        _character_realm_flow.arm_find_title_prefill(self, query)
                    return True

        if item.prev_point is not None and item.next_point is not None and item.kind != WidgetKind.SLIDER:
            return self._adjust_stepper_item(scr, item, direction=-1 if right_click else 1)

        if (
            not item.interactive
            and scr.screen_key in ("game_rules", "game_rules_window")
            and item.zone_key == "rules"
        ):
            self._speech.play_boundary()
            if item.tooltip.strip():
                self._speech.speak_interrupt(f"Regola in sola lettura. {item.tooltip}", allow_duplicate=True)
            else:
                self._speech.speak_interrupt("Regola in sola lettura durante la partita.", allow_duplicate=True)
            return True

        if item.name == "synthetic_realm_load" or item.name.startswith("synthetic_border:"):
            return _character_realm_flow.activate(self, snap, scr, item, right_click)

        if item.name.startswith("synthetic_center_map:"):
            if right_click:
                self._speech.play_error()
                self._speech.speak_interrupt(
                    "Usa Invio su questo pulsante per aprire Trova Titolo.",
                    allow_duplicate=True,
                )
                return True
            query = item.name.split(":", 1)[1].strip()
            if not query:
                self._speech.play_error()
                self._speech.speak_interrupt("Bersaglio mappa non disponibile.", allow_duplicate=True)
                return True
            self._speech.play_activate()
            self._speech.speak_interrupt(f"Apro Trova Titolo per centrare su {query}", allow_duplicate=True)
            self._pending = None
            if self._executor.open_find_title(query):
                _character_realm_flow.arm_find_title_prefill(self, query)
            return True

        if (
            not right_click
            and not item.interactive
            and item.kind == WidgetKind.LABEL
            and item.client_point is not None
            and (item.tooltip.strip() or item.has_tooltip)
        ):
            if item.tooltip.strip():
                self._speech.speak_interrupt(item.tooltip, allow_duplicate=True)
                return True
            if is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h):
                if not self._trigger_smart_hover(item):
                    self._speech.speak_interrupt("Impossibile aprire il tooltip per questo elemento.", allow_duplicate=True)
                return True

        if not item.interactive or item.client_point is None:
            self._speech.play_error()
            self._speech.speak_interrupt(f"{item.label}, elemento non attivabile", allow_duplicate=True)
            return True

        if not is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h):
            if item.scroll_area is not None:
                return self._auto_scroll_then_activate(snap, scr, item, right_click=right_click)
            self._speech.play_error()
            self._speech.speak_interrupt(
                f"{item.label} è fuori dall'area visibile. Premi Alt più Freccia Giù per scorrere.",
                allow_duplicate=True,
            )
            return True

        if not right_click and item.kind == WidgetKind.TAB and item.selected and scr.screen_key != "hud_panel":
            self._speech.play_boundary()
            self._speech.speak_interrupt(f"Già selezionato: {item.label}, scheda già attiva", allow_duplicate=True)
            return True

        if not right_click and item.name == "perk_unlocked":
            self._speech.play_boundary()
            self._speech.speak_interrupt(f"Già sbloccato: {item.label}", allow_duplicate=True)
            if item.tooltip.strip():
                self._speech.speak_queue(item.tooltip, allow_duplicate=True)
            elif item.has_tooltip:
                self._trigger_smart_hover(item, interrupt=False)
            return True

        if (
            not right_click
            and item.selected
            and (item.name in _SPEED_BUTTON_NAMES or "/focus_area/" in (item.path or "").lower())
        ):
            self._speech.play_boundary()
            self._speech.speak_interrupt(f"Già impostato: {item.label}", allow_duplicate=True)
            return True

        if (
            not right_click
            and scr.screen_key == "action_items"
            and (item.name == "mark_all_actions_read" or "segna tutti i suggerimenti" in (item.label or "").lower())
        ):
            sb = next((x for x in scr.all_items if x.name == "suggestions_button"), None)
            if sb is not None and sb.label.strip().endswith(": 0"):
                self._speech.play_boundary()
                self._speech.speak_interrupt("Tutti i suggerimenti sono già letti", allow_duplicate=True)
                return True

        if not right_click and scr.screen_key == "menatarmstype_view" and item.name == "select" and item.selected:
            self._speech.play_boundary()
            self._speech.speak_interrupt(
                f"Già selezionato: {item.label}. Scorri in basso sul pulsante Recluta per confermare.",
                allow_duplicate=True,
            )
            return True

        if item.kind == WidgetKind.EDIT and not right_click:
            self._clear_slider_pending()
            self._executor.click_widget(item, right_click=False)
            self._editing_mode = True
            self._editing_saw_native_focus = False
            self._editing_grace_until_ms = int(self._clock_ms()) + 350
            ed_txt = self._editbox_raw_value(item)
            ed_c = max(0, min(len(ed_txt), item.edit_caret_pos))
            ed_ss = max(0, min(len(ed_txt), item.edit_sel_start))
            self._last_edit_state = (item.widget_id, ed_txt, ed_c, ed_ss, item.edit_sel_len)
            self._speech.play_activate()
            self._speech.speak_interrupt(
                f"Campo testo {item.label}, digita ora, premi Escape o Invio per terminare.",
                allow_duplicate=True,
            )
            return True

        if not right_click and item.class_name == "CPdxGuiIcon":
            self._speech.play_activate()
            if item.tooltip.strip():
                self._speech.speak_interrupt(item.tooltip, allow_duplicate=True)
            else:
                if not self._trigger_smart_hover(item):
                    self._speech.speak_interrupt("Impossibile aprire il tooltip per questo elemento.", allow_duplicate=True)
            return True

        lobby_scr = next((s for s in snap.screens if s.screen_key == "lobbyview"), None)
        if scr.screen_key == "find_title_view" and item.name == "title_button" and lobby_scr is not None:
            clean_title = item.label.split(",", 1)[0].strip() or item.label
            if right_click:
                ok_cam = self._executor.click_widget(item, right_click=True)
                if ok_cam:
                    self._speech.play_activate()
                    self._speech.speak_interrupt(
                        f"Visuale centrata su {clean_title}. Premi Control più Invio per selezionare sulla mappa.",
                        allow_duplicate=True,
                    )
                else:
                    self._speech.play_error()
                return True
            close_w = next(
                (w for w in scr.all_items if w.name == "button_close" and w.interactive and w.client_point is not None),
                None,
            )
            self._auto_hover_seq += 1
            now = int(self._clock_ms())
            self._pending = PendingActivation(
                action_type="lobby_select_title",
                widget_id=item.widget_id,
                widget_label=clean_title,
                screen_key="lobbyview",
                before_sig=snap.scoped_signature("lobbyview"),
                created_ms=now,
                min_confirm_ms=now + 700,
                timeout_ms=2800,
                before_summary=lobby_scr.summary_text,
            )
            lobby_fn = getattr(self._executor, "lobby_select_from_find_title", None)
            if callable(lobby_fn):
                ok = bool(lobby_fn(item, close_w))
            else:
                ok = bool(self._executor.click_widget(item, right_click=True)) and bool(
                    self._executor.click_screen_center(right_click=False)
                )
            if not ok:
                self._pending = None
                self._speech.play_error()
                self._speech.speak_interrupt(f"Impossibile selezionare {clean_title} sulla mappa", allow_duplicate=True)
                return True
            self._speech.play_activate()
            self._speech.speak_interrupt(f"Selezione di {clean_title} sulla mappa...", allow_duplicate=True)
            return True

        is_camera_only = (
            (not right_click and item.name in CAMERA_ONLY_ACTION_NAMES)
            or (right_click and scr.screen_key == "find_title_view" and item.name == "title_button")
        )
        if is_camera_only:
            self._clear_slider_pending()
            before_cam = None
            if self._world_reader is not None:
                read_cam_fn = getattr(self._world_reader, "read_camera_province", None)
                if callable(read_cam_fn):
                    try:
                        before_cam = read_cam_fn()
                    except Exception:
                        before_cam = None
            use_pan_verify = bool(before_cam is not None and getattr(before_cam, "in_game", False))
            if use_pan_verify:
                now_cam = int(self._clock_ms())
                self._pending = PendingActivation(
                    action_type="camera_pan",
                    widget_id=item.widget_id,
                    widget_label=item.label or "Centra visuale",
                    screen_key=scr.screen_key,
                    before_sig="",
                    created_ms=now_cam,
                    min_confirm_ms=now_cam + 180,
                    timeout_ms=2500,
                    before_summary=scr.summary_text,
                    before_label=scr.title,
                    target_name=item.name,
                    target_path=item.path,
                    is_camera_pan=True,
                    before_cam_pos=(before_cam.cam_x, before_cam.cam_z, before_cam.zoom_dist),
                    before_province_id=before_cam.province_id,
                )
            ok_cam = self._executor.click_widget(item, right_click=right_click)
            if ok_cam:
                self._speech.play_activate()
                if not use_pan_verify:
                    self._speech.speak_interrupt("Visuale centrata sulla mappa", allow_duplicate=True)
            else:
                if use_pan_verify:
                    self._pending = None
                self._speech.play_error()
            return True

        if scr.screen_key == "map_radar_panel":
            ok_rad = self._executor.click_widget(item, right_click=right_click)
            self._map_radar_mode = False
            self._sync_map_pins_mode()
            self._radar_extra_pins = ()
            self._active_screen_key = ""
            self._safe_park_cursor(force=False)
            if ok_rad:
                self._speech.play_activate()
                msg_rad = "Comando marcia inviato su mappa" if right_click else f"Selezionato su mappa: {item.label}"
                self._speech.speak_interrupt(msg_rad, allow_duplicate=True)
            else:
                self._speech.play_error()
            return True

        if scr.screen_key == "message_feed_panel":
            if right_click and (
                item.zone_key != "active_actions"
                or item.name != "action_icon"
            ):
                self._speech.play_boundary()
                self._speech.speak_interrupt(
                    "Premi Invio per aprire; Shift più Invio scarta solo gli avvisi importanti o le offerte diplomatiche.",
                    allow_duplicate=True,
                )
                return True
            self._auto_hover_seq += 1
            now_nf = int(self._clock_ms())
            if right_click:
                self._pending = PendingActivation(
                    action_type="notification_dismiss",
                    widget_id=item.widget_id,
                    widget_label=item.label,
                    screen_key="message_feed_panel",
                    before_sig=f"{snap.alert_count}:{snap.diplomatic_count}:{item.widget_id}",
                    created_ms=now_nf,
                    min_confirm_ms=now_nf + 60,
                    timeout_ms=1500,
                    target_name=item.name,
                    target_path=item.path,
                )
            else:
                self._feed_mode = False
                self._feed_tactical_world = None
                self._active_screen_key = ""
                self._active_screen_identity = ("", 0, "")
                self._preferred_screen_key = ""
                self._preferred_overrides_modal = False
                self._pending = PendingActivation(
                    action_type="hud_quick_open",
                    widget_id=item.widget_id,
                    widget_label=item.label,
                    screen_key="action_items" if item.name == "suggestions_button" else "__any_new_screen__",
                    before_sig=f"{snap.alert_count}:{snap.diplomatic_count}:{item.widget_id}",
                    created_ms=now_nf,
                    min_confirm_ms=now_nf + 60,
                    timeout_ms=1500,
                    before_open_keys=tuple(
                        s.screen_key for s in snap.screens if s.screen_key not in ("hud_panel", "message_feed_panel")
                    ),
                    target_name=item.name,
                    target_path=item.path,
                )
            ok_nf = self._executor.click_widget(item, right_click=right_click)
            if not ok_nf:
                self._pending = None
                self._speech.play_error()
                self._speech.speak_interrupt(f"Impossibile attivare {item.label}", allow_duplicate=True)
                return True
            self._speech.play_activate()
            return True

        if (
            not right_click
            and scr.screen_key == "trade_market_interaction_window"
            and item.selected
            and item.zone_key in ("markets", "goods_or_categories")
        ):
            if item.zone_key == "markets":
                goods_z = next((z for z in scr.zones if z.key == "goods_or_categories"), None)
                unavail_z = next((z for z in scr.zones if z.key == "unavailable_goods"), None)
                sum_z = next((z for z in scr.zones if z.key == "summary_and_confirm"), None)
                has_enabled_send = bool(
                    sum_z is not None
                    and any(it.name in ("send_offer_button", "send_button") and it.enabled for it in sum_z.items)
                )
                if goods_z is not None and not any(g.selected for g in goods_z.items):
                    hint = f"Prossimo passo: premi Alt più Destra per {goods_z.title}."
                elif goods_z is None and unavail_z is not None and not has_enabled_send:
                    hint = f"Nessuna merce disponibile qui. Cambia mercato o consulta {unavail_z.title} con Alt più Destra."
                else:
                    hint = self._trade_interaction_confirm_hint(scr)
            else:
                hint = self._trade_interaction_confirm_hint(scr)
            self._diagnostics.record_event("already_selected", f"{scr.screen_key}: {item.label}")
            self._speech.play_boundary()
            self._speech.speak_interrupt(f"Già selezionato: {item.label}. {hint}", allow_duplicate=True)
            return True

        self._auto_hover_seq += 1
        now = int(self._clock_ms())
        is_cosmetic = (
            not right_click
            and scr.screen_key == "ruler_designer"
            and ("randomizza aspetto" in (item.label or "").lower() or item.name == "randomize_appearance")
        )
        is_heavy = (not is_cosmetic) and self._is_heavy_transition_action(scr.screen_key, item)
        target_name = item.name
        if not target_name and "/action_items/" in (item.path or "").lower() and "/actions/" in (item.path or "").lower():
            target_name = "mark_all_actions_read"
        before_label = item.label
        before_summary = scr.summary_text
        if target_name == "mark_all_actions_read":
            sb = next((x for x in scr.all_items if x.name == "suggestions_button"), None)
            if sb is not None:
                before_label = sb.label
        elif target_name == "play_pause_button_tutorial_uses_this":
            pause_w = next((x for x in scr.all_items if x.name == "paused_by_player_text_used_by_tutorial"), None)
            if pause_w is not None:
                before_label = "in pausa"
        before_sig = (
            self._hud_filtered_signature(scr)
            if scr.screen_key == "hud_panel"
            else snap.scoped_signature(scr.screen_key)
        )
        real_scr = self._select_active_base_screen(snap) if (scr.zones and scr.zones[0].key == "entity_focus") else scr
        zone_ref_scr = real_scr if real_scr is not None else scr
        before_zone = next((z for z in zone_ref_scr.zones if z.key == item.zone_key), None)
        if before_zone is None:
            before_zone = next((z for z in zone_ref_scr.zones if any(it.widget_id == item.widget_id for it in z.items)), None)
        before_zone_key = before_zone.key if before_zone is not None else item.zone_key
        before_zone_count = len(before_zone.items) if before_zone is not None else -1
        self._pending = PendingActivation(
            action_type="cosmetic" if is_cosmetic else ("right_click" if right_click else "click"),
            widget_id=item.widget_id,
            widget_label=item.label,
            screen_key=scr.screen_key,
            before_sig=before_sig,
            created_ms=now,
            min_confirm_ms=now + 60,
            timeout_ms=450 if is_cosmetic else (HEAVY_TRANSITION_TIMEOUT_MS if is_heavy else 1500),
            before_summary=before_summary,
            before_selected=item.selected,
            before_enabled=item.enabled,
            before_label=before_label,
            before_progress_val=item.progress_val,
            before_dropdown_open=item.dropdown_open,
            before_open_keys=tuple(s.screen_key for s in snap.screens if s.screen_key != "hud_panel"),
            target_name=target_name,
            target_path=item.path,
            is_toggle=(item.kind == WidgetKind.TOGGLE),
            before_zone_key=before_zone_key,
            before_zone_count=before_zone_count,
            widget_kind=item.kind,
            before_secondary_text=item.secondary_text,
            before_dropdown_selected_index=item.dropdown_selected_index,
            before_zone_counts=tuple(
                (z.key, z.title, len(z.items))
                for z in zone_ref_scr.zones
                if z.key not in _SERVICE_FILTER_ZONE_SKIP
            ),
        )
        ok = self._executor.click_widget(item, right_click=right_click)
        if not ok:
            self._pending = None
            self._speech.play_error()
            self._speech.speak_interrupt(f"Impossibile cliccare {item.label}", allow_duplicate=True)
            return True

        if is_heavy:
            self._telemetry_silence_until_ms = max(
                self._telemetry_silence_until_ms,
                now + HEAVY_TRANSITION_TIMEOUT_MS,
            )
        self._speech.play_activate()
        return True
