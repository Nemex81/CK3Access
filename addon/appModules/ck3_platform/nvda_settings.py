# -*- coding: UTF-8 -*-
"""NVDA config.conf['ck3Access'] persistence bridge with profile-switch sync and S10.6 migration."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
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
from .settings_dialog import (
    close_settings_dialog,
    focus_settings_dialog_if_open,
    is_settings_dialog_open,
    show_settings_dialog,
)
from .update_manager import load_ignored_update_version, save_ignored_update_version

CONFIG_SECTION = "ck3Access"


def resolve_settings_file_path() -> Path:
    """Resolve atomic sidecar JSON path preserving settings when saveConfigurationOnExit=False."""
    local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
    if local_app:
        return Path(local_app) / "CK3NextGen" / "settings.json"
    return Path.home() / ".ck3_nextgen" / "settings.json"


def _resolve_legacy_logger_config_path() -> Path:
    return resolve_runtime_log_dir() / "logger_config.json"


def _read_json_dict(path: Path) -> dict[str, object] | None:
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_json_atomic(path: Path, data: dict[str, object]) -> bool:
    tmp_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").replace("\n", "\r\n")
        fd, raw_tmp = tempfile.mkstemp(prefix=".settings_", suffix=".tmp", dir=str(path.parent))
        tmp_path = Path(raw_tmp)
        with os.fdopen(fd, "wb") as fp:
            fp.write(payload.encode("utf-8"))
            fp.flush()
            try:
                os.fsync(fp.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
        return True
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
        return False


def _extract_section_explicit_keys(section: object) -> dict[str, object]:
    """Read known CONF_SPEC keys from a ConfigObj/AggregatedSection or Mapping via duck-typing."""
    out: dict[str, object] = {}
    if section is None:
        return out
    for key in CONF_SPEC:
        try:
            present = key in section  # type: ignore[operator]
        except Exception:
            present = False
        if not present:
            continue
        try:
            out[key] = section[key]  # type: ignore[index]
        except Exception:
            continue
    return out


def _read_conf_overrides(conf: object, *, include_base_profile: bool = True) -> dict[str, object]:
    """Read only explicit keys from NVDA conf.profiles (skipping base profile when sidecar exists) or mock conf."""
    profiles = getattr(conf, "profiles", None)
    if isinstance(profiles, (list, tuple)) and profiles:
        merged: dict[str, object] = {}
        start_idx = 0 if include_base_profile else 1
        for prof in profiles[start_idx:]:
            try:
                has_sec = CONFIG_SECTION in prof  # type: ignore[operator]
            except Exception:
                has_sec = False
            if not has_sec:
                continue
            try:
                sec = prof[CONFIG_SECTION]  # type: ignore[index]
            except Exception:
                continue
            merged.update(_extract_section_explicit_keys(sec))
        return merged

    if not include_base_profile:
        return {}

    raw_section = None
    try:
        raw_section = conf[CONFIG_SECTION]  # type: ignore[index]
    except Exception:
        try:
            raw_section = conf.get(CONFIG_SECTION) if hasattr(conf, "get") else None
        except Exception:
            raw_section = None
    if isinstance(raw_section, Mapping) or (
        raw_section is not None and hasattr(raw_section, "__contains__") and hasattr(raw_section, "__getitem__")
    ):
        return _extract_section_explicit_keys(raw_section)
    return {}


def _exact_ck3_profile_names(conf: object) -> set[str]:
    """Return profile names mapped strictly by the exact NVDA trigger 'app:ck3'."""
    names: set[str] = set()
    triggers = getattr(conf, "triggersToProfiles", None)
    if not isinstance(triggers, Mapping):
        return names
    for trig, pname in triggers.items():
        if str(trig).strip().lower() == "app:ck3" and isinstance(pname, str):
            clean = pname.strip().lower()
            if clean:
                names.add(clean)
    return names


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
        settings_file_path: Path | str | None = None,
        legacy_logger_config_path: Path | str | None = None,
        app_focus_getter: Callable[[], bool] | None = None,
    ) -> None:
        self._explicit_conf = conf_obj
        self._nvda_lang_getter = nvda_lang_getter
        self._explicit_profile_action = profile_switch_action
        self._legacy_ignored_loader = legacy_ignored_loader if legacy_ignored_loader is not None else load_ignored_update_version
        self._legacy_ignored_saver = legacy_ignored_saver if legacy_ignored_saver is not None else save_ignored_update_version
        self._app_focus_getter = app_focus_getter
        if settings_file_path is not None:
            self._settings_path: Path | None = Path(settings_file_path)
        elif conf_obj is None and _nvda_config is not None:
            self._settings_path = resolve_settings_file_path()
        else:
            # Keep offline unit tests and injected conf_obj isolated from real %LOCALAPPDATA%.
            self._settings_path = None
        if legacy_logger_config_path is not None:
            self._legacy_logger_cfg_path: Path | None = Path(legacy_logger_config_path)
        elif conf_obj is None and settings_file_path is None and _nvda_config is not None:
            self._legacy_logger_cfg_path = _resolve_legacy_logger_config_path()
        else:
            self._legacy_logger_cfg_path = None
        self._cached: AddonSettings = DEFAULT_SETTINGS
        self._profile_callback: Callable[[AddonSettings], None] | None = None
        # Keep a strong reference because NVDA extensionPoints.Action stores weakrefs.
        self._profile_switch_cb: Callable[..., None] | None = None
        self._registered_action = None
        self._migrated_legacy_ignored = False
        self._sidecar_unreadable = False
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
        """Load validated settings from sidecar JSON + explicit config.conf overrides with one-shot migration."""
        conf = self._get_conf()
        data: dict[str, object] = DEFAULT_SETTINGS.to_dict()
        sidecar_loaded = False
        legacy_logger_lvl: str | None = None
        if self._settings_path is not None:
            sidecar_exists = False
            sidecar_stat_err = False
            try:
                sidecar_exists = self._settings_path.exists()
            except OSError:
                sidecar_stat_err = True
            sidecar_data = _read_json_dict(self._settings_path) if (sidecar_exists and not sidecar_stat_err) else None
            if sidecar_stat_err or (sidecar_exists and sidecar_data is None):
                self._sidecar_unreadable = True
                return self._cached
            self._sidecar_unreadable = False
            if sidecar_data is not None:
                sidecar_loaded = True
                for key in CONF_SPEC:
                    if key in sidecar_data:
                        data[key] = sidecar_data[key]
            elif not sidecar_exists and self._legacy_logger_cfg_path is not None:
                lcfg = _read_json_dict(self._legacy_logger_cfg_path)
                if lcfg is not None:
                    lvl = str(lcfg.get("level") or "").strip().lower()
                    if lvl in ("debug", "light"):
                        legacy_logger_lvl = lvl
                        data["log_level"] = lvl

        if conf is not None:
            self._ensure_spec()
            if not sidecar_loaded:
                data.update(_read_conf_overrides(conf, include_base_profile=True))
                # First bootstrap migration: preserve explicit logger_config.json="debug" over stale S10.8 base profile default,
                # without overriding explicit overlay profiles[1:].
                if legacy_logger_lvl == "debug":
                    overlay_keys = _read_conf_overrides(conf, include_base_profile=False)
                    if "log_level" not in overlay_keys:
                        data["log_level"] = "debug"
        elif not sidecar_loaded and self._settings_path is None:
            data = self._cached.to_dict()

        loaded = coerce_settings(data)

        if not self._migrated_legacy_ignored and (conf is not None or self._settings_path is not None):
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
        """Validate and persist AddonSettings into config.conf['ck3Access'] and sidecar JSON."""
        valid, _ok = self._save_with_status(settings)
        return valid

    def _save_with_status(self, settings: AddonSettings) -> tuple[AddonSettings, bool]:
        valid = coerce_settings(settings.to_dict() if isinstance(settings, AddonSettings) else None)
        payload = valid.to_dict()
        sidecar_ok = False
        if self._settings_path is not None:
            sidecar_ok = _write_json_atomic(self._settings_path, payload)
            if not sidecar_ok:
                return (valid, False)
            self._sidecar_unreadable = False

        conf_ok = False
        conf = self._get_conf()
        if conf is not None:
            self._ensure_spec()
            profiles = getattr(conf, "profiles", None)
            has_profiles = isinstance(profiles, (list, tuple))
            ck3_names = _exact_ck3_profile_names(conf) if has_profiles else set()
            if has_profiles:
                top_name = getattr(profiles[-1], "name", None) if profiles else None
                top_is_ck3 = isinstance(top_name, str) and top_name.strip().lower() in ck3_names
                can_write_active = len(profiles) == 1 or (len(profiles) > 1 and top_is_ck3)
            else:
                can_write_active = True

            if can_write_active:
                try:
                    section = conf[CONFIG_SECTION]
                except Exception:
                    try:
                        conf[CONFIG_SECTION] = {}
                        section = conf[CONFIG_SECTION]
                    except Exception:
                        section = None
                if section is not None:
                    try:
                        for key, val in payload.items():
                            section[key] = val
                        conf_ok = True
                    except Exception:
                        conf_ok = False
            elif has_profiles and profiles:
                base_prof = profiles[0]
                if isinstance(base_prof, Mapping) and (self._settings_path is None or CONFIG_SECTION in base_prof):
                    try:
                        if CONFIG_SECTION not in base_prof and self._settings_path is None:
                            base_prof[CONFIG_SECTION] = {}  # type: ignore[index]
                        bsec = base_prof[CONFIG_SECTION]
                        for key, val in payload.items():
                            bsec[key] = val
                        conf_ok = True
                    except Exception:
                        conf_ok = False

            # Mirror only into exact 'app:ck3' profiles (never touching unrelated overlays or foreign apps).
            if has_profiles and ck3_names and (conf_ok or sidecar_ok):
                for prof in profiles[1:]:
                    try:
                        pname = getattr(prof, "name", None)
                        if not isinstance(pname, str) or pname.strip().lower() not in ck3_names:
                            continue
                        if not isinstance(prof, Mapping) or CONFIG_SECTION not in prof:
                            continue
                        psec = prof[CONFIG_SECTION]
                        for key, val in payload.items():
                            psec[key] = val
                    except Exception:
                        pass
                pcache = getattr(conf, "_profileCache", None)
                if isinstance(pcache, Mapping):
                    for cname, cprof in pcache.items():
                        try:
                            key_low = cname.strip().lower() if isinstance(cname, str) else ""
                            pname = getattr(cprof, "name", None)
                            pname_low = pname.strip().lower() if isinstance(pname, str) else ""
                            if key_low not in ck3_names and pname_low not in ck3_names:
                                continue
                            if not isinstance(cprof, Mapping) or CONFIG_SECTION not in cprof:
                                continue
                            csec = cprof[CONFIG_SECTION]
                            for key, val in payload.items():
                                csec[key] = val
                        except Exception:
                            pass

        persisted = bool(sidecar_ok if self._settings_path is not None else conf_ok)
        if persisted:
            self._cached = valid
        return (valid, persisted)

    def _ensure_sidecar_writable(self) -> bool:
        """Guard sidecar writes against overwriting corrupt or temporarily locked JSON."""
        if (not self._loaded_once or self._sidecar_unreadable) and (
            self._get_conf() is not None or self._settings_path is not None
        ):
            self.load()
        elif self._settings_path is not None:
            try:
                if self._settings_path.exists() and _read_json_dict(self._settings_path) is None:
                    self._sidecar_unreadable = True
            except OSError:
                self._sidecar_unreadable = True
        return not (self._settings_path is not None and self._sidecar_unreadable)

    def persist_ignored_version(self, version: str) -> bool:
        """Persist ignored_update_version safely; never mutates state on invalid version or conf failure."""
        if not isinstance(version, str):
            return False
        if any(ch in version for ch in ("\r", "\n", "\x00")):
            return False
        raw = version.strip()
        if raw and not _coerce_version_str(version):
            return False
        if not self._ensure_sidecar_writable():
            return False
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
        if not self._ensure_sidecar_writable():
            updated = self._cached.with_field(key, value)
            self._cached = updated
            return updated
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
        if is_settings_dialog_open():
            return
        if self._app_focus_getter is not None:
            try:
                if not self._app_focus_getter():
                    return
            except Exception:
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
        did_pre = False
        try:
            if callable(pre_popup):
                pre_popup()
                did_pre = True
            show_settings_dialog(parent, cur, _on_save, _on_open_logs, _on_check_updates)
        finally:
            if did_pre and callable(post_popup):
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
    "resolve_settings_file_path",
    "shutdown_settings_for_app",
]
