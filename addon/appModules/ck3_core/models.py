# -*- coding: UTF-8 -*-
"""Immutable UI models and deterministic snapshot signatures for CK3 Next Gen."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
import math


class WidgetKind(str, Enum):
    """Semantic control roles mapped from CPdxGui* / CGui* widgets."""

    BUTTON = "button"
    BUTTON_GROUP = "button_group"
    PORTRAIT = "portrait"
    TOGGLE = "toggle"
    TAB = "tab"
    EDIT = "edit"
    DROPDOWN = "dropdown"
    SLIDER = "slider"
    LABEL = "label"
    LIST_ITEM = "list_item"


class ProviderStatus(str, Enum):
    """Engine lifecycle and memory validation states (Contract C-03)."""

    NOT_RUNNING = "not_running"
    INITIALIZING = "initializing"
    UNPACKING = "unpacking"
    UNSUPPORTED_VERSION = "unsupported_version"
    READ_ERROR = "read_error"
    READY = "ready"


@dataclass(frozen=True)
class ScreenPoint:
    """2D screen or client coordinate."""

    x: float
    y: float


@dataclass(frozen=True)
class ScrollAreaState:
    """Viewport clipping rectangle and native scrollbars for a CPdxGuiScrollArea descendant."""

    clip_left: float
    clip_top: float
    clip_right: float
    clip_bottom: float
    anchor_point: ScreenPoint
    v_value: float = 0.0
    v_min: float = 0.0
    v_max: float = 0.0
    v_wheelstep: float = 0.0
    has_v_scroll: bool = False
    h_value: float = 0.0
    h_min: float = 0.0
    h_max: float = 0.0
    h_wheelstep: float = 0.0
    has_h_scroll: bool = False


def is_point_in_viewport(pt: ScreenPoint | None, vp_w: int, vp_h: int) -> bool:
    """Return True when point is finite and falls within [0..vp_w, 0..vp_h]."""
    if pt is None or not math.isfinite(pt.x) or not math.isfinite(pt.y):
        return False
    if vp_w > 0 and not (0.0 <= pt.x < float(vp_w)):
        return False
    if vp_h > 0 and not (0.0 <= pt.y < float(vp_h)):
        return False
    return True


def is_widget_clickable_in_clip(
    widget: WidgetNode, vp_w: int, vp_h: int, margin: float = 2.0
) -> bool:
    """Return True when widget client_point fits both viewport and its enclosing ScrollArea clip."""
    pt = widget.client_point
    if not is_point_in_viewport(pt, vp_w, vp_h):
        return False
    sa = widget.scroll_area
    if sa is None or pt is None:
        return True
    if not (sa.clip_left + margin <= pt.x <= sa.clip_right - margin):
        return False
    if not (sa.clip_top + margin <= pt.y <= sa.clip_bottom - margin):
        return False
    return True


@dataclass(frozen=True)
class WidgetNode:
    """Normalized UI node extracted from CK3 CPdxGuiWidget memory."""

    widget_id: int
    name: str
    class_name: str
    kind: WidgetKind
    label: str
    secondary_text: str = ""
    tooltip: str = ""
    enabled: bool = True
    visible: bool = True
    interactive: bool = True
    selected: bool = False
    client_point: ScreenPoint | None = None
    width: float = 0.0
    height: float = 0.0
    zone_key: str = "default"
    edit_text: str = ""
    path: str = ""
    scrollable: bool = False
    sort_y: float = 0.0
    sort_x: float = 0.0
    progress_val: float | None = None
    progress_min: float = 0.0
    progress_max: float = 0.0
    is_dropdown_option: bool = False
    shortcut_hint: str = ""
    has_tooltip: bool = True
    dropdown_open: bool | None = None
    dropdown_selected_index: int | None = None
    has_native_focus: bool = False
    scroll_area: ScrollAreaState | None = None
    edit_raw_text: str = ""
    edit_caret_pos: int = 0
    edit_sel_start: int = 0
    edit_sel_len: int = 0
    edit_has_escape_cb: bool = False
    edit_is_password: bool = False
    prev_point: ScreenPoint | None = None
    next_point: ScreenPoint | None = None
    progress_step: float = 0.0
    progress_page_step: float = 0.0
    group_key: str = ""
    group_label: str = ""
    character_id: int = 0
    character_age: int | None = None
    is_radio: bool = False


@dataclass(frozen=True)
class ScreenZone:
    """Logical group of widgets inside an active screen."""

    key: str
    title: str
    items: tuple[WidgetNode, ...] = ()
    narrative_texts: tuple[str, ...] = ()
    scrollable: bool = False


@dataclass(frozen=True)
class ScreenDialog:
    """Classified screen or modal window with ordered navigation zones."""

    dialog_id: int
    screen_key: str
    title: str
    is_modal: bool
    zones: tuple[ScreenZone, ...] = ()
    narrative_texts: tuple[str, ...] = ()
    raw_root_name: str = ""
    summary_text: str = ""
    active_shortcuts: tuple[str, ...] = ()
    window_rect: tuple[float, float, float, float] | None = None
    subject_char_id: int = 0
    entity_details: tuple[tuple[str, tuple[WidgetNode, ...]], ...] = ()

    @property
    def all_items(self) -> tuple[WidgetNode, ...]:
        items: list[WidgetNode] = []
        for z in self.zones:
            items.extend(z.items)
        return tuple(items)

    def detail_items_for_group(self, group_key: str) -> tuple[WidgetNode, ...]:
        if not group_key or not self.entity_details:
            return ()
        for gk, items in self.entity_details:
            if gk == group_key:
                return items
        return ()


@dataclass(frozen=True)
class UISnapshot:
    """Immutable snapshot of CK3 active UI screens."""

    status: ProviderStatus
    pid: int = 0
    viewport_w: int = 0
    viewport_h: int = 0
    scale: float = 1.0
    screens: tuple[ScreenDialog, ...] = ()
    tooltip_text: str = ""
    version_banner: str = ""
    error_detail: str = ""
    hwnd: int = 0
    toast_text: str = ""
    map_pins: tuple[WidgetNode, ...] = ()
    feed_messages: tuple[str, ...] = ()
    alert_count: int = 0
    focused_widget_id: int = 0
    hovered_widget_id: int = 0
    focused_is_editbox: bool = False
    diplomatic_count: int = 0
    alert_labels: tuple[str, ...] = ()
    diplomatic_labels: tuple[str, ...] = ()

    @property
    def active_screen(self) -> ScreenDialog | None:
        return self.screens[0] if self.screens else None

    def find_screen(self, screen_key: str) -> ScreenDialog | None:
        for scr in self.screens:
            if scr.screen_key == screen_key:
                return scr
        return None

    def scoped_signature(self, screen_key: str | None = None) -> str:
        """Compute deterministic signature of active/target screen ignoring background noise."""
        target = self.find_screen(screen_key) if screen_key else self.active_screen
        h = hashlib.sha1()
        h.update(self.status.value.encode("utf-8"))
        if target is None:
            h.update(b"|NO_SCREEN")
            return h.hexdigest()[:16]
        h.update(f"|{target.screen_key}|{target.title}|{int(target.is_modal)}|{target.summary_text}".encode("utf-8", errors="ignore"))
        for z in target.zones:
            h.update(f"|Z:{z.key}:{len(z.items)}".encode("utf-8"))
            for it in z.items:
                pval = f"{it.progress_val:.2f}" if it.progress_val is not None else ""
                dopen = "" if it.dropdown_open is None else str(int(it.dropdown_open))
                dsel = "" if it.dropdown_selected_index is None else str(it.dropdown_selected_index)
                h.update(
                    f"|{it.widget_id}:{it.label}:{it.secondary_text}:{int(it.enabled)}:{int(it.selected)}:{it.edit_text}:{pval}:{dopen}:{dsel}".encode(
                        "utf-8", errors="ignore"
                    )
                )
        return h.hexdigest()[:16]


@dataclass(frozen=True)
class RawNode:
    """Raw visible CPdxGui node extracted from memory before semantic zoning."""

    widget_id: int
    name: str
    class_name: str
    kind: WidgetKind
    label: str
    enabled: bool = True
    selected: bool = False
    interactive: bool = True
    client_point: ScreenPoint | None = None
    width: float = 0.0
    height: float = 0.0
    edit_text: str = ""
    path: str = ""
    scrollable: bool = False
    sort_y: float = 0.0
    sort_x: float = 0.0
    progress_val: float | None = None
    progress_min: float = 0.0
    progress_max: float = 0.0
    is_dropdown_option: bool = False
    shortcut_hint: str = ""
    static_tooltip: str = ""
    has_tooltip: bool = True
    dropdown_open: bool | None = None
    dropdown_selected_index: int | None = None
    has_native_focus: bool = False
    scroll_area: ScrollAreaState | None = None
    edit_raw_text: str = ""
    edit_caret_pos: int = 0
    edit_sel_start: int = 0
    edit_sel_len: int = 0
    edit_has_escape_cb: bool = False
    edit_is_password: bool = False
    prev_point: ScreenPoint | None = None
    next_point: ScreenPoint | None = None
    progress_step: float = 0.0
    progress_page_step: float = 0.0
    character_id: int = 0
    character_age: int | None = None
    is_radio: bool = False


@dataclass(frozen=True)
class RawContainer:
    """Top-level visible layer container (e.g. mainmenu_panel_bottom, frontend_bookmarks)."""

    container_id: int
    layer_name: str
    root_name: str
    nodes: tuple[RawNode, ...] = ()
    active_shortcuts: tuple[str, ...] = ()
    is_native_modal: bool = False
    window_rect: tuple[float, float, float, float] | None = None
    subject_char_id: int = 0


@dataclass(frozen=True)
class PendingActivation:
    """Pending UI action awaiting asynchronous confirmation (Contract C-06)."""

    action_type: str
    widget_id: int
    widget_label: str
    screen_key: str
    before_sig: str
    created_ms: int
    min_confirm_ms: int
    timeout_ms: int = 1500
    before_summary: str = ""
    before_selected: bool | None = None
    before_enabled: bool | None = None
    before_label: str = ""
    before_progress_val: float | None = None
    before_dropdown_open: bool | None = None
    before_open_keys: tuple[str, ...] = ()
    target_name: str = ""
    target_path: str = ""
    command_id: int = 0
    is_camera_pan: bool = False
    before_cam_pos: tuple[float, float, float] | None = None
    before_province_id: int = 0
    camera_saw_motion: bool = False
    is_toggle: bool = False
    before_zone_key: str = ""
    before_zone_count: int = -1
    widget_kind: WidgetKind | None = None
    before_secondary_text: str = ""
    before_dropdown_selected_index: int | None = None
    before_zone_counts: tuple[tuple[str, str, int], ...] = ()
