# -*- coding: UTF-8 -*-
"""NVDA config.conf['ck3Access'] persistence bridge with profile-switch sync and S10.6 migration."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Mapping

try:
    import config as _nvda_config
except Exception:
    _nvda_config = None

try:
    import languageHandler as _language_handler
except Exception:
    _language_handler = None

try:
    import gui as _nvda_gui
except Exception:
    _nvda_gui = None

try:
    import wx as _wx
except Exception:
    _wx = None

from ..ck3_core import i18n as _i18n
from ..ck3_core.settings_model import (
    AddonSettings,
    DEFAULT_SETTINGS,
    EARCON_VOLUME_MAX,
    EARCON_VOLUME_MIN,
    TOOLTIP_WAIT_MAX_MS,
    TOOLTIP_WAIT_MIN_MS,
    _coerce_version_str,
    apply_settings_to_controller,
    coerce_settings,
)
from .runtime_logger import RuntimeLogLevel, resolve_runtime_log_dir
from .settings_dialog import close_settings_dialog, focus_settings_dialog_if_open, show_settings_dialog
from .update_manager import load_ignored_update_version, save_ignored_update_version

CONFIG_SECTION = "ck3Access"

CONF_SPEC: dict[str, str] = {
    "language": 'string(default="auto")',
    "include_labels": "boolean(default=False)",
    "live_feed_profile": 'string(default="standard")',
    "war_feed_level": 'string(default="essential")',
    "opening_summary_enabled": "boolean(default=True)",
    "braille_enabled": "boolean(default=True)",
    "earcons_enabled": "boolean(default=True)",
    "earcon_volume": f"integer(min={EARCON_VOLUME_MIN}, max={EARCON_VOLUME_MAX}, default=25)",
    "auto_park_edge_enabled": "boolean(default=True)",
    "auto_load_territories": "boolean(default=True)",
    "tooltip_wait_ms": f"integer(min={TOOLTIP_WAIT_MIN_MS}, max={TOOLTIP_WAIT_MAX_MS}, default=550)",
    "poll_interval_ms": "integer(min=150, max=300, default=150)",
    "check_updates_on_startup": "boolean(default=True)",
    "ignored_update_version": 'string(default="")',
    "log_level": 'string(default="light")',
}


def ensure_config_spec(conf_obj=None) -> bool:
    """Lazily and idempotently register config.conf.spec['ck3Access']."""
    conf = conf_obj if conf_obj is not None else (getattr(_nvda_config, "conf", None) if _nvda_config is not None else None)
    if conf is None:
        return False
    spec = getattr(conf, "spec", None)
    if not isinstance(spec, dict):
        return False
    existing = spec.get(CONFIG_SECTION)
    if isinstance(existing, dict):
        for key, rule in CONF_SPEC.items():
            existing.setdefault(key, rule)
    else:
        spec[CONFIG_SECTION] = dict(CONF_SPEC)
    return True


def _detect_nvda_lang() -> str | None:
    if _language_handler is None:
        return None
    getter = getattr(_language_handler, "getLanguage", None)
    if not callable(getter):
        return None
    try:
        raw = getter()
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    except Exception:
        return None
    return None


class SettingsManager:
    """Loads, validates, saves and hot-applies AddonSettings via NVDA config.conf."""

    def __init__(
        self,
        *,
        conf_obj=None,
        nvda_lang_getter: Callable[[], str | None] | None = None,
        profile_switch_action=None,
        legacy_ignored_loader: Callable[[], str] | None = None,
        legacy_ignored_saver: Callable[[str], bool] | None = None,
    ) -> None:
        self._explicit_conf = conf_obj
        self._nvda_lang_getter = nvda_lang_getter
        self._explicit_profile_action = profile_switch_action
        self._legacy_ignored_loader = legacy_ignored_loader if legacy_ignored_loader is not None else load_ignored_update_version
        self._legacy_ignored_saver = legacy_ignored_saver if legacy_ignored_saver is not None else save_ignored_update_version
        self._cached: AddonSettings = DEFAULT_SETTINGS
        self._profile_callback: Callable[[AddonSettings], None] | None = None
        # Keep a strong reference because NVDA extensionPoints.Action stores weakrefs.
        self._profile_switch_cb: Callable[..., None] | None = None
        self._registered_action = None
        self._migrated_legacy_ignored = False
        self._loaded_once = False
        self._closed = False
        self._ensure_spec()

    def _get_conf(self):
        if self._explicit_conf is not None:
            return self._explicit_conf
        if _nvda_config is not None:
            return getattr(_nvda_config, "conf", None)
        return None

    def _get_profile_action(self):
        if self._explicit_profile_action is not None:
            return self._explicit_profile_action
        if _nvda_config is not None:
            return getattr(_nvda_config, "post_configProfileSwitch", None)
        return None

    def _ensure_spec(self) -> bool:
        return ensure_config_spec(self._get_conf())

    def _get_nvda_lang(self) -> str | None:
        if self._nvda_lang_getter is not None:
            try:
                return self._nvda_lang_getter()
            except Exception:
                return None
        return _detect_nvda_lang()

    def load(self) -> AddonSettings:
        """Load validated settings from config.conf with one-shot migration of legacy updater_state.json."""
        conf = self._get_conf()
        if conf is None:
            loaded = self._cached
        else:
            self._ensure_spec()
            raw_section = None
            try:
                raw_section = conf[CONFIG_SECTION]
            except Exception:
                try:
                    raw_section = conf.get(CONFIG_SECTION) if hasattr(conf, "get") else None
                except Exception:
                    raw_section = None
            if isinstance(raw_section, Mapping):
                try:
                    data = {key: raw_section.get(key) for key in CONF_SPEC if key in raw_section}
                except Exception:
                    data = {}
                loaded = coerce_settings(data)
            else:
                loaded = DEFAULT_SETTINGS

        if not self._migrated_legacy_ignored and conf is not None:
            if not loaded.ignored_update_version:
                try:
                    legacy_ver = str(self._legacy_ignored_loader() or "").strip()
                except Exception:
                    legacy_ver = ""
                if legacy_ver:
                    migrated = loaded.with_field("ignored_update_version", legacy_ver)
                    if migrated.ignored_update_version:
                        saved_m, m_ok = self._save_with_status(migrated)
                        if m_ok:
                            loaded = saved_m
                            self._migrated_legacy_ignored = True
                    else:
                        self._migrated_legacy_ignored = True
                else:
                    self._migrated_legacy_ignored = True
            else:
                self._migrated_legacy_ignored = True
        self._cached = loaded
        self._loaded_once = True
        return loaded

    def save(self, settings: AddonSettings) -> AddonSettings:
        """Validate and persist AddonSettings into config.conf['ck3Access']."""
        valid, _ok = self._save_with_status(settings)
        return valid

    def _save_with_status(self, settings: AddonSettings) -> tuple[AddonSettings, bool]:
        valid = coerce_settings(settings.to_dict() if isinstance(settings, AddonSettings) else None)
        conf = self._get_conf()
        if conf is None:
            return (valid, False)
        self._ensure_spec()
        try:
            section = conf[CONFIG_SECTION]
        except Exception:
            try:
                conf[CONFIG_SECTION] = {}
                section = conf[CONFIG_SECTION]
            except Exception:
                return (valid, False)
        try:
            for key, val in valid.to_dict().items():
                section[key] = val
        except Exception:
            return (valid, False)
        self._cached = valid
        return (valid, True)

    def persist_ignored_version(self, version: str) -> bool:
        """Persist ignored_update_version safely; never mutates state on invalid version or conf failure."""
        if not isinstance(version, str):
            return False
        if any(ch in version for ch in ("\r", "\n", "\x00")):
            return False
        raw = version.strip()
        if raw and not _coerce_version_str(version):
            return False
        if not self._loaded_once and self._get_conf() is not None:
            self.load()
        prev_cached = self._cached
        updated = prev_cached.with_field("ignored_update_version", raw)
        saved, conf_ok = self._save_with_status(updated)
        if not conf_ok:
            return False
        legacy_ok = True
        try:
            res = self._legacy_ignored_saver(saved.ignored_update_version)
            if res is False:
                legacy_ok = False
        except Exception:
            legacy_ok = False
        return bool(conf_ok and legacy_ok)

    def mirror_ignored_version(self, version: str) -> None:
        try:
            self._legacy_ignored_saver(str(version or ""))
        except Exception:
            pass

    def update_field(self, key: str, value: object) -> AddonSettings:
        """Persist one changed setting and mirror ignored_update_version only on conf success."""
        updated = self._cached.with_field(key, value)
        saved, conf_ok = self._save_with_status(updated)
        if conf_ok and key == "ignored_update_version":
            self.mirror_ignored_version(saved.ignored_update_version)
        return saved

    def reset_defaults(self) -> AddonSettings:
        """Reset all stored preferences to DEFAULT_SETTINGS."""
        saved, conf_ok = self._save_with_status(DEFAULT_SETTINGS)
        if conf_ok:
            self.mirror_ignored_version("")
        return saved

    def _on_profile_switch(self, **_kwargs) -> None:
        if self._closed or self._profile_callback is None:
            return
        new_settings = self.load()
        try:
            self._profile_callback(new_settings)
        except Exception:
            pass

    def subscribe_profile_switch(self, callback: Callable[[AddonSettings], None]) -> bool:
        """Register strong-referenced handler on config.post_configProfileSwitch."""
        self.unsubscribe_profile_switch()
        if self._closed:
            return False
        action = self._get_profile_action()
        register = getattr(action, "register", None)
        if not callable(register):
            return False
        self._profile_callback = callback
        self._profile_switch_cb = self._on_profile_switch
        try:
            register(self._profile_switch_cb)
            self._registered_action = action
            return True
        except Exception:
            self._profile_callback = None
            self._profile_switch_cb = None
            self._registered_action = None
            return False

    def unsubscribe_profile_switch(self) -> None:
        """Detach profile-switch callback if registered."""
        action = self._registered_action
        handler = self._profile_switch_cb
        self._registered_action = None
        self._profile_switch_cb = None
        self._profile_callback = None
        if action is not None and handler is not None:
            unregister = getattr(action, "unregister", None)
            if callable(unregister):
                try:
                    unregister(handler)
                except Exception:
                    pass

    def apply_to_app(self, app, settings: AddonSettings | None = None) -> AddonSettings:
        """Apply settings live onto app, controller, logger, speech, executor and poll timer."""
        cfg = settings if settings is not None else self._cached
        if getattr(app, "_terminated", False):
            return cfg
        controller = getattr(app, "_controller", None)
        prev_lang = _i18n.get_language()
        prev_labels = getattr(controller, "_include_labels", None) if controller is not None else None
        apply_settings_to_controller(controller, cfg, nvda_lang=self._get_nvda_lang())

        rlogger = getattr(app, "_runtime_logger", None)
        if rlogger is not None:
            target_lvl = RuntimeLogLevel.DEBUG if cfg.log_level == "debug" else RuntimeLogLevel.LIGHT
            if getattr(rlogger, "level", None) != target_lvl:
                try:
                    rlogger.set_level(target_lvl)
                except Exception:
                    pass

        app._base_poll_interval_ms = int(cfg.poll_interval_ms)
        app._current_poll_interval_ms = int(cfg.poll_interval_ms)
        app._fast_poll_streak = 0
        apply_timer = getattr(app, "_apply_timer_interval", None)
        if callable(apply_timer):
            try:
                apply_timer()
            except Exception:
                pass
        if (
            controller is not None
            and getattr(app, "_has_app_focus", False)
            and (prev_lang != _i18n.get_language() or prev_labels != cfg.include_labels)
            and callable(getattr(controller, "poll_once", None))
        ):
            try:
                controller.poll_once()
            except Exception:
                pass
        return cfg

    def shutdown(self) -> None:
        """Close dialog and detach profile switch hook before AppModule purge."""
        self._closed = True
        self.unsubscribe_profile_switch()


def open_log_folder_for_app(app) -> bool:
    """Create (if needed) and open CK3 Next Gen runtime log directory in Explorer."""
    if getattr(app, "_terminated", False):
        return False
    rlogger = getattr(app, "_runtime_logger", None)
    log_path = getattr(rlogger, "log_file_path", None) if rlogger is not None else None
    log_dir: Path = Path(log_path).parent if log_path is not None else resolve_runtime_log_dir()
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(log_dir))  # type: ignore[attr-defined]
        return True
    except Exception:
        speech = getattr(app, "_speech", None)
        if speech is not None:
            speech.speak_interrupt(_i18n.t("settings.msg.open_logs_failed"), allow_duplicate=True)
        return False


def open_settings_dialog_for_app(app) -> None:
    """Open the accessible Settings wx.Dialog on the main wx thread."""
    if getattr(app, "_terminated", False):
        return
    closer = getattr(app, "_close_auxiliary_dialogs", None)
    if callable(closer):
        try:
            closer()
        except Exception:
            pass
    parent = getattr(_nvda_gui, "mainFrame", None) if _nvda_gui is not None else None
    if parent is None or _wx is None or not hasattr(_wx, "CallAfter"):
        speech = getattr(app, "_speech", None)
        if speech is not None:
            speech.speak_interrupt(_i18n.t("settings.msg.unavailable"), allow_duplicate=True)
        return

    def _on_save(new_settings: AddonSettings) -> None:
        if getattr(app, "_terminated", False):
            return
        mgr = getattr(app, "_settings_manager", None)
        speech = getattr(app, "_speech", None)
        if mgr is None:
            if speech is not None:
                speech.speak_interrupt(_i18n.t("settings.msg.unavailable"), allow_duplicate=True)
            return
        saved, conf_ok = mgr._save_with_status(new_settings)
        mgr._cached = saved
        mgr.apply_to_app(app, saved)
        if conf_ok:
            mgr.mirror_ignored_version(saved.ignored_update_version)
        if speech is not None:
            if conf_ok:
                msg = _i18n.t("settings.msg.saved")
            else:
                msg = _i18n.tr(
                    "Impostazioni applicate solo per questa sessione: salvataggio non riuscito.",
                    "Settings applied for this session only: saving failed.",
                )
            speech.speak_interrupt(msg, allow_duplicate=True)

    def _on_open_logs() -> None:
        if getattr(app, "_terminated", False):
            return
        open_log_folder_for_app(app)

    def _on_check_updates() -> None:
        if getattr(app, "_terminated", False):
            return
        upd = getattr(app, "_update_manager", None)
        if upd is None or not callable(getattr(upd, "check_now_interactive", None)):
            speech = getattr(app, "_speech", None)
            if speech is not None:
                speech.speak_interrupt(_i18n.t("settings.msg.updates_unavailable"), allow_duplicate=True)
            return
        upd.check_now_interactive(ignored_version="")

    def _launch() -> None:
        if getattr(app, "_terminated", False):
            return
        if focus_settings_dialog_if_open():
            return
        mgr = getattr(app, "_settings_manager", None)
        cur = mgr.load() if mgr is not None else DEFAULT_SETTINGS
        pre_popup = getattr(parent, "prePopup", None)
        post_popup = getattr(parent, "postPopup", None)
        try:
            if callable(pre_popup):
                pre_popup()
            show_settings_dialog(parent, cur, _on_save, _on_open_logs, _on_check_updates)
        finally:
            if callable(post_popup):
                post_popup()
            upd = getattr(app, "_update_manager", None)
            flush_fn = getattr(upd, "flush_deferred_prompt", None)
            if callable(flush_fn):
                def _flush_after_close() -> None:
                    if getattr(app, "_terminated", False):
                        return
                    mgr_now = getattr(app, "_settings_manager", None)
                    cfg_now = mgr_now._cached if mgr_now is not None else DEFAULT_SETTINGS
                    flush_fn(
                        ignored_version=cfg_now.ignored_update_version,
                        check_enabled=bool(cfg_now.check_updates_on_startup),
                    )

                try:
                    _wx.CallAfter(_flush_after_close)
                except Exception:
                    pass

    _wx.CallAfter(_launch)


def shutdown_settings_for_app(app) -> None:
    """Close any open Settings dialog and detach config profile callbacks cleanly."""
    close_settings_dialog()
    mgr = getattr(app, "_settings_manager", None)
    if mgr is not None:
        mgr.shutdown()


__all__ = [
    "CONFIG_SECTION",
    "CONF_SPEC",
    "SettingsManager",
    "ensure_config_spec",
    "open_log_folder_for_app",
    "open_settings_dialog_for_app",
    "shutdown_settings_for_app",
]
