# -*- coding: UTF-8 -*-
"""AST-pure immutable settings model, fail-closed coercion and live application for CK3 Next Gen."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Mapping

from .i18n import set_language
from .speech_priority import LiveFeedProfile
from .war_command_flow import WarFeedLevel

SUPPORTED_LANGUAGES: tuple[str, ...] = ("auto", "it", "en")
SUPPORTED_FEED_PROFILES: tuple[str, ...] = ("standard", "essential", "silent")
SUPPORTED_WAR_LEVELS: tuple[str, ...] = ("essential", "extended", "detailed", "off")
SUPPORTED_LOG_LEVELS: tuple[str, ...] = ("light", "debug")
POLL_INTERVAL_CHOICES: tuple[int, ...] = (150, 200, 300)

EARCON_VOLUME_MIN = 5
EARCON_VOLUME_MAX = 40
EARCON_VOLUME_STEP = 5

TOOLTIP_WAIT_MIN_MS = 350
TOOLTIP_WAIT_MAX_MS = 1000
TOOLTIP_WAIT_STEP_MS = 50

_SAFE_VERSION_RE = re.compile(r"^[0-9A-Za-z._\-+]{1,32}$")

_FEED_PROFILE_MAP: dict[str, LiveFeedProfile] = {
    "standard": LiveFeedProfile.STANDARD,
    "essential": LiveFeedProfile.ESSENTIAL,
    "silent": LiveFeedProfile.SILENT,
}

_WAR_LEVEL_MAP: dict[str, WarFeedLevel] = {
    "essential": WarFeedLevel.ESSENTIAL,
    "extended": WarFeedLevel.EXTENDED,
    "detailed": WarFeedLevel.DETAILED,
    "off": WarFeedLevel.OFF,
}

WAR_FEED_LEVEL_TO_KEY: dict[WarFeedLevel, str] = {
    WarFeedLevel.ESSENTIAL: "essential",
    WarFeedLevel.EXTENDED: "extended",
    WarFeedLevel.DETAILED: "detailed",
    WarFeedLevel.OFF: "off",
}


def resolve_effective_language(setting_lang: str, nvda_lang: str | None) -> str:
    """Resolve effective add-on language ('it' or 'en') from setting and NVDA locale."""
    sel = str(setting_lang or "").strip().lower()
    if sel in ("it", "en"):
        return sel
    if nvda_lang is None:
        return "it"
    raw = str(nvda_lang).strip().lower().replace("-", "_")
    if not raw:
        return "it"
    if raw == "it" or raw.startswith("it_"):
        return "it"
    return "en"


def _coerce_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        if value in (0, 1):
            return bool(value)
        return default
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("1", "true", "yes", "on", "si", "sì"):
            return True
        if low in ("0", "false", "no", "off"):
            return False
    return default


def _coerce_int(value: object, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            return default
        return int(round(value))
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return default
        try:
            return int(raw)
        except ValueError:
            try:
                fval = float(raw)
                if not math.isfinite(fval):
                    return default
                return int(round(fval))
            except (ValueError, OverflowError):
                return default
    return default


def _coerce_choice(value: object, choices: tuple[str, ...], default: str) -> str:
    if not isinstance(value, str):
        return default
    raw = value.strip().lower()
    return raw if raw in choices else default


def _coerce_stepped_int(
    value: object,
    minimum: int,
    maximum: int,
    step: int,
    default: int,
) -> int:
    raw = _coerce_int(value, default)
    clamped = max(minimum, min(maximum, raw))
    if step > 1:
        offset = clamped - minimum
        snapped = minimum + int(round(offset / float(step))) * step
        clamped = max(minimum, min(maximum, snapped))
    return clamped


def _coerce_poll_interval(value: object, default: int) -> int:
    raw = _coerce_int(value, default)
    if raw in POLL_INTERVAL_CHOICES:
        return raw
    clamped = max(min(POLL_INTERVAL_CHOICES), min(max(POLL_INTERVAL_CHOICES), raw))
    return min(POLL_INTERVAL_CHOICES, key=lambda c: abs(c - clamped))


def _coerce_version_str(value: object) -> str:
    if not isinstance(value, str):
        return ""
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        return ""
    cleaned = value.strip().lstrip("vV").strip()
    if not cleaned:
        return ""
    if not _SAFE_VERSION_RE.fullmatch(cleaned):
        return ""
    return cleaned


@dataclass(frozen=True)
class AddonSettings:
    """Immutable 15 user preferences persisted via NVDA config.conf['ck3Access']."""

    language: str = "auto"
    include_labels: bool = False
    live_feed_profile: str = "standard"
    war_feed_level: str = "essential"
    opening_summary_enabled: bool = True
    braille_enabled: bool = True
    earcons_enabled: bool = True
    earcon_volume: int = 25
    auto_park_edge_enabled: bool = True
    auto_load_territories: bool = True
    tooltip_wait_ms: int = 550
    poll_interval_ms: int = 150
    check_updates_on_startup: bool = True
    ignored_update_version: str = ""
    log_level: str = "light"

    def with_field(self, key: str, value: object) -> "AddonSettings":
        """Return a strictly validated copy with one field updated."""
        if key not in self.__dataclass_fields__:
            return self
        data = self.to_dict()
        data[key] = value
        return coerce_settings(data)

    def to_dict(self) -> dict[str, object]:
        """Serialize all 15 preferences to a plain dictionary for config.conf."""
        return settings_to_dict(self)


DEFAULT_SETTINGS = AddonSettings()


def settings_to_dict(settings: AddonSettings) -> dict[str, object]:
    """Serialize AddonSettings into a plain dict compatible with config.conf."""
    return {
        "language": settings.language,
        "include_labels": settings.include_labels,
        "live_feed_profile": settings.live_feed_profile,
        "war_feed_level": settings.war_feed_level,
        "opening_summary_enabled": settings.opening_summary_enabled,
        "braille_enabled": settings.braille_enabled,
        "earcons_enabled": settings.earcons_enabled,
        "earcon_volume": settings.earcon_volume,
        "auto_park_edge_enabled": settings.auto_park_edge_enabled,
        "auto_load_territories": settings.auto_load_territories,
        "tooltip_wait_ms": settings.tooltip_wait_ms,
        "poll_interval_ms": settings.poll_interval_ms,
        "check_updates_on_startup": settings.check_updates_on_startup,
        "ignored_update_version": settings.ignored_update_version,
        "log_level": settings.log_level,
    }


def coerce_settings(raw: Mapping[str, object] | None) -> AddonSettings:
    """Validate arbitrary input into a fail-closed AddonSettings without raising."""
    if not raw or not isinstance(raw, Mapping):
        return DEFAULT_SETTINGS
    try:
        return AddonSettings(
            language=_coerce_choice(raw.get("language"), SUPPORTED_LANGUAGES, DEFAULT_SETTINGS.language),
            include_labels=_coerce_bool(raw.get("include_labels"), DEFAULT_SETTINGS.include_labels),
            live_feed_profile=_coerce_choice(
                raw.get("live_feed_profile"), SUPPORTED_FEED_PROFILES, DEFAULT_SETTINGS.live_feed_profile
            ),
            war_feed_level=_coerce_choice(
                raw.get("war_feed_level"), SUPPORTED_WAR_LEVELS, DEFAULT_SETTINGS.war_feed_level
            ),
            opening_summary_enabled=_coerce_bool(
                raw.get("opening_summary_enabled"), DEFAULT_SETTINGS.opening_summary_enabled
            ),
            braille_enabled=_coerce_bool(raw.get("braille_enabled"), DEFAULT_SETTINGS.braille_enabled),
            earcons_enabled=_coerce_bool(raw.get("earcons_enabled"), DEFAULT_SETTINGS.earcons_enabled),
            earcon_volume=_coerce_stepped_int(
                raw.get("earcon_volume"),
                EARCON_VOLUME_MIN,
                EARCON_VOLUME_MAX,
                EARCON_VOLUME_STEP,
                DEFAULT_SETTINGS.earcon_volume,
            ),
            auto_park_edge_enabled=_coerce_bool(
                raw.get("auto_park_edge_enabled"), DEFAULT_SETTINGS.auto_park_edge_enabled
            ),
            auto_load_territories=_coerce_bool(
                raw.get("auto_load_territories"), DEFAULT_SETTINGS.auto_load_territories
            ),
            tooltip_wait_ms=_coerce_stepped_int(
                raw.get("tooltip_wait_ms"),
                TOOLTIP_WAIT_MIN_MS,
                TOOLTIP_WAIT_MAX_MS,
                TOOLTIP_WAIT_STEP_MS,
                DEFAULT_SETTINGS.tooltip_wait_ms,
            ),
            poll_interval_ms=_coerce_poll_interval(
                raw.get("poll_interval_ms"), DEFAULT_SETTINGS.poll_interval_ms
            ),
            check_updates_on_startup=_coerce_bool(
                raw.get("check_updates_on_startup"), DEFAULT_SETTINGS.check_updates_on_startup
            ),
            ignored_update_version=_coerce_version_str(raw.get("ignored_update_version")),
            log_level=_coerce_choice(raw.get("log_level"), SUPPORTED_LOG_LEVELS, DEFAULT_SETTINGS.log_level),
        )
    except Exception:
        return DEFAULT_SETTINGS


def apply_settings_to_controller(
    controller: Any,
    settings: AddonSettings,
    *,
    nvda_lang: str | None = None,
) -> None:
    """Apply validated AddonSettings live onto AccessibilityController, speech, sink and executor."""
    set_language(resolve_effective_language(settings.language, nvda_lang))
    if controller is None:
        return
    controller._include_labels = bool(settings.include_labels)
    feed_prof = _FEED_PROFILE_MAP.get(settings.live_feed_profile, LiveFeedProfile.STANDARD)
    if getattr(controller, "_live_feed_profile", None) == LiveFeedProfile.SILENT and feed_prof != LiveFeedProfile.SILENT:
        controller._feed_baseline_pending = True
    controller._live_feed_profile = feed_prof
    war_lvl = _WAR_LEVEL_MAP.get(settings.war_feed_level, WarFeedLevel.ESSENTIAL)
    if getattr(controller, "_war_feed_level", None) != war_lvl:
        controller._war_feed_level = war_lvl
        mon = getattr(controller, "_war_alert_monitor", None)
        if mon is not None and callable(getattr(mon, "reset", None)):
            mon.reset()
    controller._opening_summary_enabled = bool(settings.opening_summary_enabled)
    controller._auto_load_territories = bool(settings.auto_load_territories)

    speech = getattr(controller, "_speech", None)
    if speech is not None:
        speech.earcons_enabled = bool(settings.earcons_enabled)
        speech.earcon_volume = max(EARCON_VOLUME_MIN, min(EARCON_VOLUME_MAX, int(settings.earcon_volume)))
        sink = getattr(speech, "sink", None)
        if sink is not None and hasattr(sink, "braille_enabled"):
            sink.braille_enabled = bool(settings.braille_enabled)

    executor = getattr(controller, "_executor", None)
    if executor is not None:
        if hasattr(executor, "auto_park_edge_enabled"):
            executor.auto_park_edge_enabled = bool(settings.auto_park_edge_enabled)
        if hasattr(executor, "tooltip_wait_ms"):
            executor.tooltip_wait_ms = max(
                TOOLTIP_WAIT_MIN_MS,
                min(TOOLTIP_WAIT_MAX_MS, int(settings.tooltip_wait_ms)),
            )


__all__ = [
    "AddonSettings",
    "DEFAULT_SETTINGS",
    "EARCON_VOLUME_MAX",
    "EARCON_VOLUME_MIN",
    "EARCON_VOLUME_STEP",
    "POLL_INTERVAL_CHOICES",
    "SUPPORTED_FEED_PROFILES",
    "SUPPORTED_LANGUAGES",
    "SUPPORTED_LOG_LEVELS",
    "SUPPORTED_WAR_LEVELS",
    "TOOLTIP_WAIT_MAX_MS",
    "TOOLTIP_WAIT_MIN_MS",
    "TOOLTIP_WAIT_STEP_MS",
    "WAR_FEED_LEVEL_TO_KEY",
    "apply_settings_to_controller",
    "coerce_settings",
    "resolve_effective_language",
    "settings_to_dict",
]
