# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.8: persistent NVDA settings model, config bridge, live sync and dialog."""

from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_ROOT.parent
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.i18n import get_language, use_language  # noqa: E402
from appModules.ck3_core.models import ProviderStatus, UISnapshot  # noqa: E402
from appModules.ck3_core.settings_model import (  # noqa: E402
    AddonSettings,
    DEFAULT_SETTINGS,
    apply_settings_to_controller,
    coerce_settings,
    resolve_effective_language,
    settings_to_dict,
)
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.speech_priority import LiveFeedProfile  # noqa: E402
from appModules.ck3_core.war_command_flow import WarFeedLevel  # noqa: E402
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.nvda_settings import (  # noqa: E402
    CONFIG_SECTION,
    SettingsManager,
    ensure_config_spec,
)
from appModules.ck3_platform.nvda_speech import NvdaSpeechSink  # noqa: E402
from appModules.ck3_platform.runtime_logger import RuntimeLogLevel  # noqa: E402
from appModules.ck3_platform.settings_dialog import close_settings_dialog, collect_settings_from_values  # noqa: E402


class _FakeConf(dict):
    def __init__(self) -> None:
        super().__init__()
        self.spec: dict = {}


class _FakeAction:
    def __init__(self) -> None:
        self.handlers: list = []

    def register(self, cb) -> None:
        self.handlers.append(cb)

    def unregister(self, cb) -> None:
        if cb in self.handlers:
            self.handlers.remove(cb)

    def notify(self) -> None:
        for cb in list(self.handlers):
            cb()


class _FakeSink:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.tones: list[tuple[float, int, int]] = []
        self.braille_enabled = True

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.spoken.append(text)

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        self.tones.append((hz, duration_ms, volume))


class _FakeProvider:
    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return UISnapshot(status=ProviderStatus.READY, pid=1, hwnd=1)

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def last_status(self) -> ProviderStatus:
        return ProviderStatus.READY

    def last_hwnd(self) -> int:
        return 1

    def last_viewport(self) -> tuple[int, int]:
        return (1920, 1080)

    def close(self) -> None:
        return None


class _FakeExecutor:
    def __init__(self) -> None:
        self.auto_park_edge_enabled = True
        self.tooltip_wait_ms = 550

    def click_widget(self, *args, **kwargs) -> bool:
        return True

    def click_screen_center(self, *args, **kwargs) -> bool:
        return True

    def scroll_widget(self, *args, **kwargs) -> bool:
        return True

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def open_find_title(self, *args, **kwargs) -> bool:
        return True


class TestS108SettingsAndPersistence(unittest.TestCase):
    def test_coerce_settings_fail_closed_and_volume_cap(self) -> None:
        self.assertEqual(len(settings_to_dict(DEFAULT_SETTINGS)), 15)
        self.assertEqual(coerce_settings(None), DEFAULT_SETTINGS)
        corrupt = {
            "language": "fr",
            "include_labels": "yes",
            "live_feed_profile": "invalid",
            "war_feed_level": 999,
            "opening_summary_enabled": "0",
            "braille_enabled": "maybe",
            "earcons_enabled": True,
            "earcon_volume": 999,
            "auto_park_edge_enabled": "false",
            "auto_load_territories": 2,
            "tooltip_wait_ms": float("nan"),
            "poll_interval_ms": 220,
            "check_updates_on_startup": "no",
            "ignored_update_version": "bad\nversion",
            "log_level": "verbose",
        }
        got = coerce_settings(corrupt)
        self.assertEqual(got.language, "auto")
        self.assertTrue(got.include_labels)
        self.assertEqual(got.live_feed_profile, "standard")
        self.assertEqual(got.war_feed_level, "essential")
        self.assertFalse(got.opening_summary_enabled)
        self.assertTrue(got.braille_enabled)
        self.assertEqual(got.earcon_volume, 40)
        self.assertFalse(got.auto_park_edge_enabled)
        self.assertTrue(got.auto_load_territories)
        self.assertEqual(got.tooltip_wait_ms, 550)
        self.assertEqual(got.poll_interval_ms, 200)
        self.assertFalse(got.check_updates_on_startup)
        self.assertEqual(got.ignored_update_version, "")
        self.assertEqual(got.log_level, "light")

        self.assertEqual(coerce_settings({"earcon_volume": -50}).earcon_volume, 5)
        self.assertEqual(coerce_settings({"earcon_volume": 27}).earcon_volume, 25)
        self.assertEqual(collect_settings_from_values({"earcon_volume": 100}).earcon_volume, 40)
        self.assertEqual(resolve_effective_language("auto", "it_IT"), "it")
        self.assertEqual(resolve_effective_language("auto", "en_US"), "en")
        self.assertEqual(resolve_effective_language("auto", "de_DE"), "en")
        self.assertEqual(resolve_effective_language("auto", None), "it")

    def test_settings_manager_persistence_migration_and_profile_switch(self) -> None:
        conf = _FakeConf()
        action = _FakeAction()
        legacy_saved: list[str] = []
        mgr = SettingsManager(
            conf_obj=conf,
            nvda_lang_getter=lambda: "it",
            profile_switch_action=action,
            legacy_ignored_loader=lambda: "2.1.0",
            legacy_ignored_saver=lambda v: (legacy_saved.append(v) or True),
        )
        self.assertTrue(ensure_config_spec(conf))
        self.assertIn(CONFIG_SECTION, conf.spec)
        loaded = mgr.load()
        self.assertEqual(loaded.ignored_update_version, "2.1.0")
        self.assertEqual(conf[CONFIG_SECTION]["ignored_update_version"], "2.1.0")

        updated = mgr.update_field("earcon_volume", 35)
        self.assertEqual(updated.earcon_volume, 35)
        self.assertEqual(conf[CONFIG_SECTION]["earcon_volume"], 35)

        mgr.update_field("ignored_update_version", "2.2.0")
        self.assertEqual(legacy_saved[-1], "2.2.0")

        # Invalid version (including whitespace-only CR/LF) MUST NOT overwrite stored ignored_update_version
        for bad_ver in ("bad\nver", "\n", "\r\n", "   \n  "):
            self.assertFalse(mgr.persist_ignored_version(bad_ver))
            self.assertEqual(conf[CONFIG_SECTION]["ignored_update_version"], "2.2.0")
            self.assertEqual(mgr.load().ignored_update_version, "2.2.0")

        # Failure in legacy saver MUST return False and preserve unrelated settings
        mgr_fail = SettingsManager(
            conf_obj=conf,
            nvda_lang_getter=lambda: "it",
            legacy_ignored_loader=lambda: "",
            legacy_ignored_saver=lambda _v: False,
        )
        self.assertFalse(mgr_fail.persist_ignored_version("2.3.0"))
        self.assertEqual(conf[CONFIG_SECTION]["earcon_volume"], 35)

        # Read-only conf failure MUST NOT mutate _cached or call legacy saver
        class _ReadOnlyConf(dict):
            def __setitem__(self, k, v):
                raise PermissionError("read-only")

        ro_legacy: list[str] = []
        mgr_ro = SettingsManager(
            conf_obj=_ReadOnlyConf(),
            nvda_lang_getter=lambda: "it",
            legacy_ignored_loader=lambda: "",
            legacy_ignored_saver=lambda v: (ro_legacy.append(v) or True),
        )
        self.assertFalse(mgr_ro.persist_ignored_version("2.4.0"))
        self.assertEqual(mgr_ro._cached.ignored_update_version, "")
        self.assertEqual(ro_legacy, [])

        seen: list[AddonSettings] = []
        self.assertTrue(mgr.subscribe_profile_switch(seen.append))
        conf[CONFIG_SECTION]["language"] = "en"
        action.notify()
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].language, "en")

        mgr.shutdown()
        self.assertEqual(action.handlers, [])

    def test_live_application_and_bidirectional_shortcuts(self) -> None:
        conf = _FakeConf()
        mgr = SettingsManager(
            conf_obj=conf,
            nvda_lang_getter=lambda: "it",
            legacy_ignored_loader=lambda: "",
            legacy_ignored_saver=lambda _v: True,
        )
        sink = _FakeSink()
        speech = SpeechPipeline(sink=sink)
        exe = _FakeExecutor()
        ctrl = AccessibilityController(
            _FakeProvider(),
            exe,
            speech,
            on_setting_changed=lambda k, v: mgr.update_field(k, v),
        )

        # Default earcon scaling matches historical values 26/28/30/32/34
        speech.play_move()
        speech.play_open()
        speech.play_boundary()
        speech.play_activate()
        speech.play_error()
        self.assertEqual([t[2] for t in sink.tones], [26, 28, 30, 32, 34])

        with use_language("it"):
            custom = AddonSettings(
                language="en",
                include_labels=True,
                live_feed_profile="essential",
                war_feed_level="detailed",
                opening_summary_enabled=False,
                braille_enabled=False,
                earcons_enabled=True,
                earcon_volume=40,
                auto_park_edge_enabled=False,
                auto_load_territories=False,
                tooltip_wait_ms=800,
                poll_interval_ms=300,
                check_updates_on_startup=False,
                ignored_update_version="2.0.1",
                log_level="debug",
            )
            apply_settings_to_controller(ctrl, custom, nvda_lang="it")
            self.assertEqual(get_language(), "en")
            self.assertTrue(ctrl.include_labels)
            self.assertEqual(ctrl._live_feed_profile, LiveFeedProfile.ESSENTIAL)
            self.assertEqual(ctrl._war_feed_level, WarFeedLevel.DETAILED)
            self.assertFalse(ctrl._opening_summary_enabled)
            self.assertFalse(ctrl._auto_load_territories)
            self.assertFalse(sink.braille_enabled)
            self.assertFalse(exe.auto_park_edge_enabled)
            self.assertEqual(exe.tooltip_wait_ms, 800)

            sink.tones.clear()
            speech.play_error()
            self.assertEqual(sink.tones[-1][2], 40)

        # Bidirectional sync from quick shortcuts persists immediately
        ctrl.dispatch_action("toggle_labels")
        self.assertFalse(conf[CONFIG_SECTION]["include_labels"])
        ctrl.toggle_live_feed_speech()
        self.assertEqual(conf[CONFIG_SECTION]["live_feed_profile"], "silent")
        ctrl.dispatch_action("toggle_war_alerts")
        self.assertEqual(conf[CONFIG_SECTION]["war_feed_level"], "off")

        # NvdaSpeechSink honors braille_enabled=False
        nsink = NvdaSpeechSink()
        nsink.braille_enabled = False
        nsink._emit_braille("test", interrupt=True)

        # Win32ActionExecutor honors auto_park_edge_enabled=False
        wex = Win32ActionExecutor(hwnd_getter=lambda: 123, async_mode=False)
        wex.auto_park_edge_enabled = False
        self.assertFalse(wex.park_if_on_edge())

        # apply_to_app updates base poll interval & runtime logger level
        class _FakeLogger:
            def __init__(self) -> None:
                self.level = RuntimeLogLevel.LIGHT

            def set_level(self, lvl) -> None:
                self.level = lvl

        app = SimpleNamespace(
            _terminated=False,
            _controller=ctrl,
            _runtime_logger=_FakeLogger(),
            _base_poll_interval_ms=150,
            _current_poll_interval_ms=150,
            _fast_poll_streak=3,
            _apply_timer_interval=lambda: None,
        )
        with use_language("it"):
            mgr.apply_to_app(app, custom)
        self.assertEqual(app._base_poll_interval_ms, 300)
        self.assertEqual(app._current_poll_interval_ms, 300)
        self.assertEqual(app._fast_poll_streak, 0)
        self.assertEqual(app._runtime_logger.level, RuntimeLogLevel.DEBUG)

        # close_settings_dialog is safe when no wx dialog is open
        close_settings_dialog()

    def test_deferred_update_prompt_respects_saved_ignore_and_manual_check(self) -> None:
        from unittest.mock import patch
        from appModules.ck3_core.update_model import ReleaseInfo
        from appModules.ck3_platform.update_manager import UpdateManager

        rel = ReleaseInfo(
            version="2.1.0",
            tag_name="v2.1.0",
            download_url="https://github.com/Nemex81/CK3Access/releases/download/v2.1.0/ck3-2.1.0.nvda-addon",
            asset_name="ck3-2.1.0.nvda-addon",
            sha256_url="https://github.com/Nemex81/CK3Access/releases/download/v2.1.0/ck3-2.1.0.nvda-addon.sha256",
        )
        fake_app = SimpleNamespace(_terminated=False, _speech=None, _runtime_logger=None)
        mgr = UpdateManager(fake_app, current_version="1.9.3")
        with patch("appModules.ck3_platform.settings_dialog.is_settings_dialog_open", return_value=True), patch(
            "appModules.ck3_platform.update_manager.show_update_dialog"
        ) as mock_dlg:
            mgr._prompt_user(rel)
            mock_dlg.assert_not_called()
            mgr.flush_deferred_prompt(ignored_version="2.1.0", check_enabled=True)
            mock_dlg.assert_not_called()

        with patch("appModules.ck3_platform.settings_dialog.is_settings_dialog_open", return_value=True), patch(
            "appModules.ck3_platform.update_manager.show_update_dialog"
        ) as mock_dlg2:
            mgr._prompt_user(rel)
            mgr.flush_deferred_prompt(ignored_version="", check_enabled=False)
            mock_dlg2.assert_not_called()

        with patch("appModules.ck3_platform.settings_dialog.is_settings_dialog_open", return_value=False), patch(
            "appModules.ck3_platform.update_manager.show_update_dialog"
        ) as mock_dlg3:
            mgr._deferred_release = rel
            mgr.flush_deferred_prompt(ignored_version="", check_enabled=True)
            mock_dlg3.assert_called_once()

        # check_now_interactive clears _deferred_release
        mgr._deferred_release = rel
        with patch.object(mgr, "_check_worker"):
            mgr.check_now_interactive(ignored_version="")
        self.assertIsNone(mgr._deferred_release)

    def test_open_settings_dialog_pairing_save_failure_and_deferred_flush(self) -> None:
        from unittest.mock import patch
        from appModules.ck3_core.update_model import ReleaseInfo
        from appModules.ck3_platform import nvda_settings as ns_mod
        from appModules.ck3_platform.update_manager import UpdateManager

        class _FakeParent:
            def __init__(self) -> None:
                self.pre_calls = 0
                self.post_calls = 0

            def prePopup(self) -> None:
                self.pre_calls += 1

            def postPopup(self) -> None:
                self.post_calls += 1

        class _FakeWx:
            def __init__(self) -> None:
                self.queue: list = []

            def CallAfter(self, fn, *args, **kwargs) -> None:
                self.queue.append(lambda: fn(*args, **kwargs))

            def drain(self) -> None:
                while self.queue:
                    cb = self.queue.pop(0)
                    cb()

        class _ReadOnlyConf(dict):
            def __setitem__(self, k, v):
                raise PermissionError("read-only")

        rel = ReleaseInfo(
            version="2.5.0",
            tag_name="v2.5.0",
            download_url="https://github.com/Nemex81/CK3Access/releases/download/v2.5.0/ck3-2.5.0.nvda-addon",
            asset_name="ck3-2.5.0.nvda-addon",
            sha256_url="https://github.com/Nemex81/CK3Access/releases/download/v2.5.0/ck3-2.5.0.nvda-addon.sha256",
        )

        # 1) Already open -> focuses without calling prePopup / postPopup
        parent = _FakeParent()
        fwx = _FakeWx()
        fake_gui = SimpleNamespace(mainFrame=parent)
        app = SimpleNamespace(_terminated=False, _speech=None, _settings_manager=None, _update_manager=None)
        with patch.object(ns_mod, "_nvda_gui", fake_gui), patch.object(ns_mod, "_wx", fwx), patch.object(
            ns_mod, "focus_settings_dialog_if_open", return_value=True
        ):
            ns_mod.open_settings_dialog_for_app(app)
            fwx.drain()
        self.assertEqual((parent.pre_calls, parent.post_calls), (0, 0))

        # 2) Writable conf: _on_save persists + mirrors legacy; _flush_after_close reads freshly saved ignored version
        conf = _FakeConf()
        mirrored: list[str] = []
        smgr = SettingsManager(
            conf_obj=conf,
            nvda_lang_getter=lambda: "it",
            legacy_ignored_loader=lambda: "",
            legacy_ignored_saver=lambda v: (mirrored.append(v) or True),
        )
        smgr.load()
        sink = _FakeSink()
        speech = SpeechPipeline(sink=sink)
        ctrl = AccessibilityController(_FakeProvider(), _FakeExecutor(), speech)
        umgr = UpdateManager(SimpleNamespace(_terminated=False, _speech=None, _runtime_logger=None), current_version="1.9.3")
        umgr._deferred_release = rel
        app2 = SimpleNamespace(
            _terminated=False,
            _speech=speech,
            _controller=ctrl,
            _runtime_logger=None,
            _settings_manager=smgr,
            _update_manager=umgr,
            _base_poll_interval_ms=150,
            _current_poll_interval_ms=150,
            _fast_poll_streak=0,
            _apply_timer_interval=lambda: None,
        )
        parent2 = _FakeParent()
        fwx2 = _FakeWx()

        def _fake_show(_p, _cur, on_save, _on_logs, _on_upd):
            fwx2.CallAfter(on_save, DEFAULT_SETTINGS.with_field("ignored_update_version", "2.5.0"))

        with use_language("it"), patch.object(ns_mod, "_nvda_gui", SimpleNamespace(mainFrame=parent2)), patch.object(
            ns_mod, "_wx", fwx2
        ), patch.object(ns_mod, "focus_settings_dialog_if_open", return_value=False), patch.object(
            ns_mod, "show_settings_dialog", side_effect=_fake_show
        ), patch("appModules.ck3_platform.update_manager.show_update_dialog") as mock_upd_dlg:
            ns_mod.open_settings_dialog_for_app(app2)
            fwx2.drain()
            mock_upd_dlg.assert_not_called()
        self.assertEqual((parent2.pre_calls, parent2.post_calls), (1, 1))
        self.assertEqual(conf[CONFIG_SECTION]["ignored_update_version"], "2.5.0")
        self.assertEqual(mirrored, ["2.5.0"])
        self.assertEqual(sink.spoken[-1], "Impostazioni salvate.")

        # 3) Read-only conf: applies for session, does NOT mirror legacy, announces failure explicitly
        ro_mirrored: list[str] = []
        smgr_ro = SettingsManager(
            conf_obj=_ReadOnlyConf(),
            nvda_lang_getter=lambda: "it",
            legacy_ignored_loader=lambda: "",
            legacy_ignored_saver=lambda v: (ro_mirrored.append(v) or True),
        )
        sink_ro = _FakeSink()
        speech_ro = SpeechPipeline(sink=sink_ro)
        ctrl_ro = AccessibilityController(_FakeProvider(), _FakeExecutor(), speech_ro)
        app_ro = SimpleNamespace(
            _terminated=False,
            _speech=speech_ro,
            _controller=ctrl_ro,
            _runtime_logger=None,
            _settings_manager=smgr_ro,
            _update_manager=None,
            _base_poll_interval_ms=150,
            _current_poll_interval_ms=150,
            _fast_poll_streak=0,
            _apply_timer_interval=lambda: None,
        )
        fwx3 = _FakeWx()

        def _fake_show_ro(_p, _cur, on_save, _on_logs, _on_upd):
            fwx3.CallAfter(on_save, DEFAULT_SETTINGS.with_field("ignored_update_version", "2.6.0"))

        with use_language("it"), patch.object(ns_mod, "_nvda_gui", SimpleNamespace(mainFrame=_FakeParent())), patch.object(
            ns_mod, "_wx", fwx3
        ), patch.object(ns_mod, "focus_settings_dialog_if_open", return_value=False), patch.object(
            ns_mod, "show_settings_dialog", side_effect=_fake_show_ro
        ):
            ns_mod.open_settings_dialog_for_app(app_ro)
            fwx3.drain()
        self.assertEqual(ro_mirrored, [])
        self.assertEqual(smgr_ro._cached.ignored_update_version, "2.6.0")
        self.assertIn("salvataggio non riuscito", sink_ro.spoken[-1])

        # update_field and reset_defaults skip legacy mirror on read-only conf
        smgr_ro.update_field("ignored_update_version", "2.7.0")
        smgr_ro.reset_defaults()
        self.assertEqual(ro_mirrored, [])

        # _migrated_legacy_ignored remains False on read-only conf or conf=None
        smgr_none = SettingsManager(conf_obj=None, legacy_ignored_loader=lambda: "2.8.0")
        smgr_none.load()
        self.assertFalse(smgr_none._migrated_legacy_ignored)
        smgr_ro2 = SettingsManager(conf_obj=_ReadOnlyConf(), legacy_ignored_loader=lambda: "2.8.0")
        smgr_ro2.load()
        self.assertFalse(smgr_ro2._migrated_legacy_ignored)

        # _on_save with mgr is None announces settings.msg.unavailable
        sink_nm = _FakeSink()
        speech_nm = SpeechPipeline(sink=sink_nm)
        app_nm = SimpleNamespace(_terminated=False, _speech=speech_nm, _settings_manager=None, _update_manager=None)
        fwx_nm = _FakeWx()

        def _fake_show_nm(_p, _cur, on_save, _on_logs, _on_upd):
            fwx_nm.CallAfter(on_save, DEFAULT_SETTINGS)

        with use_language("it"), patch.object(ns_mod, "_nvda_gui", SimpleNamespace(mainFrame=_FakeParent())), patch.object(
            ns_mod, "_wx", fwx_nm
        ), patch.object(ns_mod, "focus_settings_dialog_if_open", return_value=False), patch.object(
            ns_mod, "show_settings_dialog", side_effect=_fake_show_nm
        ):
            ns_mod.open_settings_dialog_for_app(app_nm)
            fwx_nm.drain()
        self.assertEqual(sink_nm.spoken[-1], "Finestra impostazioni non disponibile.")

    def test_sidecar_persistence_logger_migration_profiles_and_guards(self) -> None:
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from appModules.ck3_platform import nvda_settings as ns_mod
        from appModules.ck3_core import i18n as i18n_mod
        from appModules.ck3_core.coa_catalog import format_coa_heraldic_description
        from appModules.ck3_core.update_model import parse_github_release_payload, validate_addon_manifest_text

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            ns_mod, "load_ignored_update_version", return_value=""
        ), patch.object(ns_mod, "save_ignored_update_version", return_value=True):
            sidecar = Path(tmp) / "settings.json"
            legacy_log = Path(tmp) / "logger_config.json"
            legacy_log.write_text(json.dumps({"level": "debug"}), encoding="utf-8")

            # 1) First boot migrates logger_config.json ("debug") without wiping it
            class _AggConf:
                def __init__(self) -> None:
                    self.spec = {}
                    # Simulates NVDA AggregatedSection with synthetic spec default "light"
                    self.profiles = [{}]

                def __getitem__(self, k):
                    return self.profiles[-1][k]

                def __setitem__(self, k, v):
                    self.profiles[-1][k] = v

            conf = _AggConf()
            mgr = SettingsManager(
                conf_obj=conf,
                settings_file_path=sidecar,
                legacy_logger_config_path=legacy_log,
            )
            loaded = mgr.load()
            self.assertEqual(loaded.log_level, "debug")

            # Pre-populated base profile[0] ("light") still migrates logger_config.json="debug" on first boot,
            # while explicit overlay profile[1] ("light") wins.
            fresh_sidecar = Path(tmp) / "fresh_settings.json"
            conf_mig = _AggConf()
            conf_mig.profiles = [{CONFIG_SECTION: {"log_level": "light"}}]
            mgr_mig = SettingsManager(conf_obj=conf_mig, settings_file_path=fresh_sidecar, legacy_logger_config_path=legacy_log)
            self.assertEqual(mgr_mig.load().log_level, "debug")
            conf_mig.profiles.append({CONFIG_SECTION: {"log_level": "light"}})
            self.assertEqual(mgr_mig.load().log_level, "light")

            # Corrupted existing sidecar sets _sidecar_unreadable and blocks persist_ignored_version
            bad_sidecar = Path(tmp) / "bad_settings.json"
            bad_sidecar.write_text("{corrupt", encoding="utf-8")
            mgr_bad = SettingsManager(conf_obj=_AggConf(), settings_file_path=bad_sidecar)
            mgr_bad.load()
            self.assertTrue(mgr_bad._sidecar_unreadable)
            self.assertFalse(mgr_bad.persist_ignored_version("3.0.0"))
            self.assertEqual(bad_sidecar.read_text(encoding="utf-8"), "{corrupt")
            # update_field must not overwrite a corrupt sidecar (session-only in-memory toggle)
            toggled = mgr_bad.update_field("include_labels", True)
            self.assertTrue(toggled.include_labels)
            self.assertTrue(mgr_bad._cached.include_labels)
            self.assertTrue(mgr_bad._sidecar_unreadable)
            self.assertEqual(bad_sidecar.read_text(encoding="utf-8"), "{corrupt")
            # Explicit save rewriting valid JSON clears _sidecar_unreadable latch
            mgr_bad.save(DEFAULT_SETTINGS)
            self.assertFalse(mgr_bad._sidecar_unreadable)
            self.assertTrue(mgr_bad.persist_ignored_version("3.0.0"))

            # Recovery 1: unlinking a corrupt sidecar after load() allows persist_ignored_version to recover
            unlink_sidecar = Path(tmp) / "unlink_settings.json"
            unlink_sidecar.write_text("{broken", encoding="utf-8")
            mgr_unlink = SettingsManager(conf_obj=_AggConf(), settings_file_path=unlink_sidecar)
            mgr_unlink.load()
            self.assertTrue(mgr_unlink._sidecar_unreadable)
            unlink_sidecar.unlink()
            self.assertTrue(mgr_unlink.persist_ignored_version("3.0.1"))
            self.assertFalse(mgr_unlink._sidecar_unreadable)
            self.assertEqual(json.loads(unlink_sidecar.read_text(encoding="utf-8"))["ignored_update_version"], "3.0.1")

            # Recovery 2: corrupt -> load -> repair JSON on disk -> persist_ignored_version reloads repaired values
            repair_sidecar = Path(tmp) / "repair_settings.json"
            repair_sidecar.write_text(json.dumps({"language": "it"}), encoding="utf-8")
            mgr_repair = SettingsManager(conf_obj=_AggConf(), settings_file_path=repair_sidecar)
            self.assertEqual(mgr_repair.load().language, "it")
            self.assertTrue(mgr_repair._loaded_once)
            repair_sidecar.write_text("{corrupt", encoding="utf-8")
            mgr_repair.load()
            self.assertTrue(mgr_repair._sidecar_unreadable)
            repair_sidecar.write_text(json.dumps({"language": "en"}), encoding="utf-8")
            self.assertTrue(mgr_repair.persist_ignored_version("3.0.2"))
            self.assertFalse(mgr_repair._sidecar_unreadable)
            self.assertEqual(mgr_repair._cached.language, "en")
            repaired_disk = json.loads(repair_sidecar.read_text(encoding="utf-8"))
            self.assertEqual(repaired_disk["language"], "en")
            self.assertEqual(repaired_disk["ignored_update_version"], "3.0.2")

            # 0-byte zip returns empty_file
            from appModules.ck3_platform.update_manager import verify_downloaded_addon_zip
            empty_zip = Path(tmp) / "empty.nvda-addon"
            empty_zip.write_bytes(b"")
            ok_e, reason_e = verify_downloaded_addon_zip(empty_zip, "2.0.1", "0" * 64)
            self.assertFalse(ok_e)
            self.assertEqual(reason_e, "empty_file")

            # 2) Saving writes atomic sidecar JSON even with saveConfigurationOnExit=False
            updated = loaded.with_field("language", "en").with_field("earcon_volume", 35)
            saved, ok = mgr._save_with_status(updated)
            self.assertTrue(ok)
            self.assertTrue(sidecar.is_file())
            self.assertEqual(saved.language, "en")

            # New NVDA session with fresh empty conf.profiles still loads sidecar values!
            conf2 = _AggConf()
            mgr2 = SettingsManager(
                conf_obj=conf2,
                settings_file_path=sidecar,
                legacy_logger_config_path=legacy_log,
            )
            reloaded = mgr2.load()
            self.assertEqual(reloaded.language, "en")
            self.assertEqual(reloaded.earcon_volume, 35)
            self.assertEqual(reloaded.log_level, "debug")

            # Option A: once sidecar exists, it is authoritative over stale [ck3Access] in profiles[1:]
            conf2.profiles.append({CONFIG_SECTION: {"language": "it"}})
            self.assertEqual(mgr2.load().language, "en")

            # Exact app:ck3 trigger sync: updates ONLY exact 'app:ck3' profiles in _profileCache;
            # never touches substring-matching 'CK3-OCR-3.0' (app:paradox launcher) or unrelated profiles.
            base_prof: dict = {CONFIG_SECTION: {"language": "auto", "log_level": "debug"}}
            ck3_prof: dict = {CONFIG_SECTION: {"language": "auto", "log_level": "debug"}}
            launcher_prof: dict = {CONFIG_SECTION: {"language": "it", "poll_interval_ms": 300}}
            other_prof: dict = {CONFIG_SECTION: {"language": "it", "poll_interval_ms": 300}}
            conf_pc = _AggConf()
            conf_pc.profiles = [base_prof]
            conf_pc.triggersToProfiles = {
                "app:ck3": "ck3access",
                "app:paradox launcher": "CK3-OCR-3.0",
                "app:notepad": "other_profile",
            }
            conf_pc._profileCache = {
                "ck3access": ck3_prof,
                "CK3-OCR-3.0": launcher_prof,
                "other_profile": other_prof,
            }
            mgr_pc = SettingsManager(conf_obj=conf_pc, settings_file_path=sidecar)
            mgr_pc.save(mgr_pc.load().with_field("language", "en"))
            self.assertEqual(ck3_prof[CONFIG_SECTION]["language"], "en")
            self.assertEqual(launcher_prof[CONFIG_SECTION]["language"], "it")
            self.assertEqual(launcher_prof[CONFIG_SECTION]["poll_interval_ms"], 300)
            self.assertEqual(other_prof[CONFIG_SECTION]["language"], "it")
            self.assertEqual(other_prof[CONFIG_SECTION]["poll_interval_ms"], 300)
            conf_pc.profiles.append(ck3_prof)
            self.assertEqual(mgr_pc.load().language, "en")

            # Non-"ck3"-named trigger profile mapped by exact 'app:ck3' is also synced safely
            custom_prof: dict = {CONFIG_SECTION: {"language": "auto"}}
            conf_trig = _AggConf()
            conf_trig.profiles = [base_prof]
            conf_trig.triggersToProfiles = {"app:ck3": "mio_profilo_gioco", "app:notepad": "other_profile"}
            conf_trig._profileCache = {"mio_profilo_gioco": custom_prof, "other_profile": other_prof}
            mgr_trig = SettingsManager(conf_obj=conf_trig, settings_file_path=sidecar)
            mgr_trig.save(mgr_trig.load().with_field("language", "en"))
            self.assertEqual(custom_prof[CONFIG_SECTION]["language"], "en")
            self.assertEqual(other_prof[CONFIG_SECTION]["language"], "it")

            # Foreign active top profile: save(), update_field(), and persist_ignored_version()
            # MUST NOT create or mutate [ck3Access] inside the foreign overlay profile.
            class _NamedProfile(dict):
                def __init__(self, name: str, *args, **kwargs) -> None:
                    super().__init__(*args, **kwargs)
                    self.name = name

            foreign_prof = _NamedProfile("other_app")
            conf_foreign = _AggConf()
            conf_foreign.profiles = [_NamedProfile("default", {CONFIG_SECTION: {"language": "en"}}), foreign_prof]
            conf_foreign.triggersToProfiles = {"app:ck3": "ck3access"}
            mgr_foreign = SettingsManager(
                conf_obj=conf_foreign,
                settings_file_path=sidecar,
                app_focus_getter=lambda: False,
            )
            mgr_foreign.save(mgr_foreign.load().with_field("earcon_volume", 30))
            mgr_foreign.update_field("include_labels", True)
            self.assertTrue(mgr_foreign.persist_ignored_version("2.1.0"))
            self.assertNotIn(CONFIG_SECTION, foreign_prof)
            saved_disk = json.loads(sidecar.read_text(encoding="utf-8"))
            self.assertEqual(saved_disk["earcon_volume"], 30)
            self.assertTrue(saved_disk["include_labels"])
            self.assertEqual(saved_disk["ignored_update_version"], "2.1.0")
            # Restore sidecar values expected by the subsequent assertions below
            mgr_foreign.save(mgr_foreign.load().with_field("earcon_volume", 35).with_field("include_labels", False).with_field("ignored_update_version", ""))

            # Pre-populated base profile[0] (historical nvda.ini) must NOT override saved sidecar
            conf_base = _AggConf()
            conf_base.profiles = [{CONFIG_SECTION: {"language": "it", "earcon_volume": 15}}]
            mgr_base = SettingsManager(conf_obj=conf_base, settings_file_path=sidecar)
            self.assertEqual(mgr_base.load().language, "en")
            self.assertEqual(mgr_base.load().earcon_volume, 35)

            # Sidecar write failure must NOT mutate self._cached in persist_ignored_version
            prev_ver = mgr_base._cached.ignored_update_version
            with patch.object(ns_mod, "_write_json_atomic", return_value=False):
                self.assertFalse(mgr_base.persist_ignored_version("9.9.9"))
            self.assertEqual(mgr_base._cached.ignored_update_version, prev_ver)

            # 3) _on_profile_switch ignores transient switches when dialog open or unfocused
            events: list[AddonSettings] = []
            act = _FakeAction()
            focus_state = {"focused": False}
            mgr3 = SettingsManager(
                conf_obj=conf2,
                settings_file_path=sidecar,
                profile_switch_action=act,
                app_focus_getter=lambda: focus_state["focused"],
            )
            mgr3.subscribe_profile_switch(lambda s: events.append(s))
            act.notify()
            self.assertEqual(events, [])
            focus_state["focused"] = True
            with patch.object(ns_mod, "is_settings_dialog_open", return_value=True):
                act.notify()
                self.assertEqual(events, [])
            with patch.object(ns_mod, "is_settings_dialog_open", return_value=False):
                act.notify()
                self.assertEqual(len(events), 1)
            mgr3.shutdown()

            # 4) Non-Mapping duck-typed section works
            class _NonMappingSection:
                def __init__(self, d: dict) -> None:
                    self._d = d

                def __contains__(self, k: object) -> bool:
                    return k in self._d

                def __getitem__(self, k: str):
                    return self._d[k]

            class _DuckConf:
                def __init__(self, sec) -> None:
                    self.spec = {}
                    self._sec = sec

                def __getitem__(self, k: str):
                    if k == CONFIG_SECTION:
                        return self._sec
                    raise KeyError(k)

            mgr_duck = SettingsManager(conf_obj=_DuckConf(_NonMappingSection({"poll_interval_ms": 300})))
            self.assertEqual(mgr_duck.load().poll_interval_ms, 300)

        # 5) Leading 'v' accepted in ignored_update_version
        self.assertEqual(coerce_settings({"ignored_update_version": "v2.1.0"}).ignored_update_version, "2.1.0")

        # 6) Numbered actor CoA labels translate cleanly in EN (S10.2/S10.5)
        with use_language("en"):
            self.assertEqual(
                i18n_mod._localize_synthetic_label("Stemma reame destinatario 1", interactive=True),
                "Recipient realm coat of arms 1",
            )
            # 7) No double 'Coat of arms:' prefix in EN quartered CoAs (S10.4/S10.5)
            desc = format_coa_heraldic_description(
                "pattern_solid.dds",
                ("yellow",),
                (),
                (),
                sub_descriptions=("Coat of arms: Tinta unita, colors Rosso; no emblem",),
            )
            self.assertNotIn("Q1: Coat of arms:", desc)

        # 8) Pre-release/build tags rejected & manifest [extra] cannot shadow root version
        for bad_tag in ("v2.0.0-rc.1", "v2.0.0rc1", "v2.0.0a1", "v2.0.0+build"):
            rel_bad = parse_github_release_payload(
                {
                    "draft": False,
                    "prerelease": False,
                    "tag_name": bad_tag,
                    "assets": [
                        {
                            "name": f"ck3-{bad_tag.lstrip('v')}.nvda-addon",
                            "browser_download_url": f"https://github.com/Nemex81/CK3Access/releases/download/{bad_tag}/ck3-2.0.0.nvda-addon",
                        }
                    ],
                },
                "2.0.0",
            )
            self.assertIsNone(rel_bad, f"Should reject {bad_tag}")
        ok_m, reason_m = validate_addon_manifest_text("name = ck3\nversion = 2.0.0\n[extra]\nversion = 2.0.1\n", "2.0.1")
        self.assertFalse(ok_m)
        self.assertIn("version_mismatch", reason_m)


if __name__ == "__main__":
    unittest.main()
