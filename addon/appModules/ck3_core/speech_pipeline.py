# -*- coding: UTF-8 -*-
"""Centralized speech pipeline enforcing Contract C-01 (Dual-Track, firstRead, safe earcons)."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import time
from typing import Callable, Protocol, runtime_checkable

from .gameplay_classifier import is_masked_password_placeholder
from .i18n import is_english, localize_addon_utterance, t
from .models import WidgetKind, WidgetNode
from .speech_priority import (
    LiveFeedProfile,
    SpeechDecision,
    SpeechPolicy,
    SpeechPriority,
    SpeechPriorityEngine,
    estimate_speech_duration_ms,
)

DEDUPE_WINDOW_MS = 50
MAX_EARCON_VOLUME = 40
_RADIO_TOKEN_RE = re.compile(r"(?:^|[/_-])radio(?:[/_\[\]-]|$)", re.IGNORECASE)
_NUMERIC_SLIDER_NAMES: frozenset[str] = frozenset(
    ("scrollbar_age", "scrollbar_weight", "scrollbar_morph_gene", "scrollbar_rotation")
)


def is_radio_toggle(widget: WidgetNode) -> bool:
    """Return True when a TOGGLE widget represents a radio button option."""
    if widget.kind != WidgetKind.TOGGLE:
        return False
    if widget.is_radio:
        return True
    low_n = (widget.name or "").lower()
    low_p = (widget.path or "").lower()
    if widget.class_name == "CPdxGuiPushButton" and low_n == "button_checkbox":
        return True
    if "/exclusive_options/" in low_p:
        return True
    return bool(_RADIO_TOKEN_RE.search(low_n) or _RADIO_TOKEN_RE.search(low_p))


def format_disabled_activation_feedback(widget: WidgetNode, spoken_label: str) -> str:
    """Format explicit bilingual feedback when Enter is pressed on a disabled control."""
    if widget.kind == WidgetKind.TOGGLE and widget.selected:
        if is_radio_toggle(widget):
            return t("feedback.already_selected", label=spoken_label)
        return t("feedback.locked_checked", label=spoken_label)
    return t("feedback.unavailable", label=spoken_label)


def format_slider_value_text(widget: WidgetNode, *, with_prefix: bool = True) -> str:
    """Format slider value using raw integers for character/CoA designer sliders or percent otherwise."""
    prefix = t("slider.prefix") if with_prefix else ""
    if widget.progress_val is not None and widget.progress_max > widget.progress_min:
        if widget.name in _NUMERIC_SLIDER_NAMES:
            val_num = int(round(widget.progress_val))
            min_num = int(round(widget.progress_min))
            max_num = int(round(widget.progress_max))
            if widget.name == "scrollbar_rotation":
                return t("slider.degrees", prefix=prefix, val=val_num, max=max_num)
            if min_num < 0:
                return t("slider.range", prefix=prefix, val=val_num, min=min_num, max=max_num)
            return t("slider.of", prefix=prefix, val=val_num, max=max_num)
        pct = max(
            0,
            min(
                100,
                int(round((widget.progress_val - widget.progress_min) * 100.0 / (widget.progress_max - widget.progress_min))),
            ),
        )
        return t("slider.percent", prefix=prefix, pct=pct)
    if widget.progress_val is not None:
        return t("slider.single", prefix=prefix, val=f"{round(widget.progress_val, 1):g}")
    return t("role.slider") if with_prefix else t("slider.updated")


def format_slider_boundary_text(widget: WidgetNode, *, is_min: bool) -> str:
    """Format lower or upper slider boundary announcement consistently with slider units."""
    if widget.name in _NUMERIC_SLIDER_NAMES and widget.progress_max > widget.progress_min:
        bound = int(round(widget.progress_min if is_min else widget.progress_max))
        unit = t("slider.unit_degrees") if widget.name == "scrollbar_rotation" else ""
        return t("slider.min_unit" if is_min else "slider.max_unit", bound=bound, unit=unit)
    return t("slider.min_pct" if is_min else "slider.max_pct")


@runtime_checkable
class ISpeechSink(Protocol):
    """Abstract speech and subtle earcon sink for testable NVDA integration."""

    def speak(self, text: str, interrupt: bool = True) -> None:
        ...

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        ...


def format_widget_announcement(
    widget: WidgetNode,
    index: int | None = None,
    total: int | None = None,
    include_tooltip: bool = False,
) -> str:
    """Format a concise, variable-first bilingual announcement for NVDA."""
    parts: list[str] = []
    label = (widget.label or "").strip()
    if label:
        parts.append(label)
    elif widget.name:
        parts.append(widget.name)
    else:
        parts.append(t("role.control_id", id=widget.widget_id))

    secondary = (widget.secondary_text or "").strip()
    if secondary and secondary.lower() != label.lower():
        parts.append(secondary)

    if widget.kind == WidgetKind.TAB:
        parts.append(t("role.tab"))
    elif widget.kind == WidgetKind.PORTRAIT:
        low_l = label.lower()
        if "ritratto" not in low_l and "portrait" not in low_l:
            parts.append(t("role.portrait"))
    elif widget.kind == WidgetKind.EDIT:
        ed = (widget.edit_text or "").strip()
        if widget.edit_is_password and ed and not is_masked_password_placeholder(ed):
            ed = f"protetto, {len(ed)} caratteri"
        if ed and ed.lower() != label.lower():
            parts.append(ed)
        parts.append(t("role.edit_focused" if widget.has_native_focus else "role.edit"))
    elif widget.kind == WidgetKind.TOGGLE:
        parts.append(t("role.checkbox"))
        parts.append(t("state.checked" if widget.selected else "state.unchecked"))
    elif widget.kind == WidgetKind.DROPDOWN:
        parts.append(t("role.dropdown_open" if widget.dropdown_open is True else "role.dropdown"))
    elif widget.kind == WidgetKind.SLIDER:
        parts.append(format_slider_value_text(widget, with_prefix=True))
    elif widget.kind == WidgetKind.LABEL:
        parts.append(t("role.label"))

    if widget.selected and widget.kind != WidgetKind.TOGGLE and (widget.enabled or widget.kind == WidgetKind.TAB):
        parts.append(t("state.selected"))
    if not widget.enabled:
        if widget.kind == WidgetKind.TOGGLE and widget.selected:
            if not is_radio_toggle(widget):
                parts.append(t("state.locked"))
        else:
            parts.append(t("state.unavailable"))

    sc_hint = (widget.shortcut_hint or "").strip()
    if sc_hint:
        sc_low = sc_hint.lower()
        sc_compact = sc_low.replace(" più ", "+").replace(" plus ", "+").replace("control", "ctrl")
        hay = f"{label.lower()} {secondary.lower()}"
        if sc_low not in hay and sc_compact not in hay:
            parts.append(t("state.shortcut", hint=sc_hint))

    if index is not None and total is not None and total > 0:
        parts.append(t("state.position", pos=index + 1, total=total))

    if include_tooltip:
        tip = (widget.tooltip or "").strip()
        if tip and tip.lower() != label.lower():
            parts.append(tip)

    return ", ".join(parts)


@dataclass
class SpeechPipeline:
    """Dual-track speech router preventing title truncation and rapid duplicate chatter."""

    sink: ISpeechSink
    clock_ms: Callable[[], int] = field(default_factory=lambda: lambda: int(time.monotonic() * 1000))
    earcons_enabled: bool = True
    earcon_volume: int = 25
    speech_enabled: bool = True
    on_speak: Callable[[str, bool], None] | None = None
    priority_engine: SpeechPriorityEngine = field(default_factory=SpeechPriorityEngine)
    _last_text: str = ""
    _last_ts_ms: int = -10_000

    def _sync_engine_on_direct_speech(self, cleaned: str, interrupt: bool) -> None:
        now = int(self.clock_ms())
        est_ms = estimate_speech_duration_ms(cleaned)
        if interrupt:
            self.priority_engine.current_priority = SpeechPriority.USER_NAV
            self.priority_engine.speaking_until_ms = now + est_ms
            self.priority_engine.feed_hold_until_ms = 0
        else:
            base = max(self.priority_engine.speaking_until_ms, now)
            self.priority_engine.speaking_until_ms = min(now + 9500, base + min(est_ms, 3000))
            if self.priority_engine.current_priority < SpeechPriority.USER_NAV:
                self.priority_engine.current_priority = SpeechPriority.USER_NAV

    def say(
        self,
        text: str,
        interrupt: bool = True,
        allow_duplicate: bool = False,
        *,
        _from_prioritized: bool = False,
    ) -> None:
        if not self.speech_enabled:
            return
        raw_text = text or ""
        if is_english():
            raw_text = localize_addon_utterance(raw_text)
        cleaned = " ".join(raw_text.split())
        if not cleaned:
            return
        now = int(self.clock_ms())
        if not allow_duplicate and cleaned == self._last_text and (now - self._last_ts_ms) < DEDUPE_WINDOW_MS:
            return
        self._last_text = cleaned
        self._last_ts_ms = now
        if not _from_prioritized:
            self._sync_engine_on_direct_speech(cleaned, interrupt)
        self.sink.speak(cleaned, interrupt=interrupt)
        if self.on_speak is not None:
            try:
                self.on_speak(cleaned, interrupt)
            except Exception:
                pass

    def speak_interrupt(self, text: str, allow_duplicate: bool = False) -> None:
        """Immediate speech for active navigation, screen titles, and errors."""
        self.say(text, interrupt=True, allow_duplicate=allow_duplicate)

    def speak_queue(self, text: str, allow_duplicate: bool = False) -> None:
        """Queued speech for firstRead items and secondary details."""
        self.say(text, interrupt=False, allow_duplicate=allow_duplicate)

    def notify_user_action(self) -> None:
        """Reset live-feed vocal hold when the player invokes an explicit keyboard action."""
        self.priority_engine.reset_feed_hold(int(self.clock_ms()))

    def speak_prioritized(
        self,
        text: str,
        priority: SpeechPriority,
        policy: SpeechPolicy = SpeechPolicy.QUEUE_IF_BUSY,
        *,
        editing_mode: bool = False,
        modal_open: bool = False,
        help_open: bool = False,
        profile: LiveFeedProfile = LiveFeedProfile.STANDARD,
        dedupe_key: str = "",
    ) -> SpeechDecision:
        """Arbitrate live speech via SpeechPriorityEngine and dispatch if admitted."""
        decision = self.priority_engine.evaluate(
            text,
            priority,
            policy,
            int(self.clock_ms()),
            editing_mode=editing_mode,
            modal_open=modal_open,
            help_open=help_open,
            profile=profile,
            dedupe_key=dedupe_key,
        )
        if decision.emit:
            self.say(
                text,
                interrupt=decision.interrupt,
                allow_duplicate=(priority >= SpeechPriority.ALERT),
                _from_prioritized=True,
            )
        return decision

    def announce_screen_opened(self, title: str, first_item_text: str = "") -> None:
        """Contract C-01 firstRead pattern: title interrupts, first item queues."""
        self.speak_interrupt(title, allow_duplicate=True)
        if first_item_text:
            self.speak_queue(first_item_text, allow_duplicate=True)
        self.play_open()

    def _safe_tone(self, hz: float, duration_ms: int, volume: int) -> None:
        if not self.earcons_enabled:
            return
        safe_vol = max(5, min(int(volume), MAX_EARCON_VOLUME))
        self.sink.tone(float(hz), int(duration_ms), volume=safe_vol)

    def _scaled_vol(self, offset: int) -> int:
        base = max(5, min(int(self.earcon_volume), MAX_EARCON_VOLUME))
        return max(5, min(base + offset, MAX_EARCON_VOLUME))

    def play_move(self) -> None:
        self._safe_tone(520.0, 20, self._scaled_vol(1))

    def play_boundary(self) -> None:
        self._safe_tone(330.0, 38, self._scaled_vol(5))

    def play_activate(self) -> None:
        self._safe_tone(740.0, 32, self._scaled_vol(7))

    def play_open(self) -> None:
        self._safe_tone(620.0, 36, self._scaled_vol(3))

    def play_error(self) -> None:
        self._safe_tone(220.0, 75, self._scaled_vol(9))
