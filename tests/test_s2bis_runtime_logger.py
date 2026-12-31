# -*- coding: UTF-8 -*-
"""Unit and integration tests for Lotto S2-bis dual-level runtime logger."""

from __future__ import annotations

import ast
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import unittest

ADDON_MODULES = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "addon", "appModules")
)
if ADDON_MODULES not in sys.path:
    sys.path.insert(0, ADDON_MODULES)

from ck3_core.controller import AccessibilityController  # noqa: E402
from ck3_core.diagnostics_session import DiagnosticSessionManager  # noqa: E402
from ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from ck3_core.speech_priority import SpeechPriority  # noqa: E402
from ck3_platform.runtime_logger import (  # noqa: E402
    RuntimeFileLogger,
    RuntimeLogLevel,
)


class _DummySink:
    def __init__(self) -> None:
        self.speeches: list[str] = []

    def speak(self, text: str, *, interrupt: bool = True, **kwargs) -> None:
        self.speeches.append(text)

    def braille(self, text: str) -> None:
        pass

    def tone(self, *args, **kwargs) -> None:
        pass


class _DummyExecutor:
    def __getattr__(self, name: str):
        return lambda *a, **kw: True


class _DummyProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self._snap = snap

    def read_snapshot(self, **kwargs) -> UISnapshot:
        return self._snap

    def last_raw_containers(self) -> tuple:
        return ()

    def read_active_shortcuts(self) -> tuple:
        return ()


class TestS2BisRuntimeLogger(unittest.TestCase):
    def test_default_light_corrupt_config_fallback_and_noop_unwritable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "logs"
            logger = RuntimeFileLogger(log_dir=log_dir)
            try:
                self.assertEqual(logger.level, RuntimeLogLevel.LIGHT)
                self.assertFalse(logger.is_debug())
                self.assertIsNotNone(logger.log_file_path)
            finally:
                logger.close()

            # Corrupt JSON config falls back safely to LIGHT
            cfg = log_dir / "logger_config.json"
            cfg.write_text("{corrupt json", encoding="utf-8")
            logger2 = RuntimeFileLogger(log_dir=log_dir)
            try:
                self.assertEqual(logger2.level, RuntimeLogLevel.LIGHT)
            finally:
                logger2.close()

        # Unwritable directory (OSError) degrades safely to no-op without raising
        from unittest.mock import patch as _patch

        with _patch.object(RuntimeFileLogger, "_try_initialize_dir", return_value=False):
            unwritable = RuntimeFileLogger()
            unwritable.log_info("session", "ignored")
            unwritable.log_debug("speech", "ignored")
            self.assertFalse(unwritable.is_debug())
            self.assertEqual(unwritable.toggle_level(), RuntimeLogLevel.LIGHT)
            unwritable.close()
            self.assertIsNone(unwritable.log_file_path)

        # Disabled / no-op mode never creates files or fails
        noop = RuntimeFileLogger(enabled=False)
        noop.log_info("session", "test")
        noop.log_debug("speech", "hidden")
        noop.close()
        noop.close()  # idempotent
        self.assertIsNone(noop.log_file_path)

    def test_light_filters_debug_and_hot_toggle_persists(self) -> None:
        before_dict = set(logging.Logger.manager.loggerDict.keys())
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "logs"
            logger = RuntimeFileLogger(log_dir=log_dir)
            try:
                logger.log_info("session", "avvio light")
                logger.log_warning("poll", "poll lento")
                logger.log_error("poll", "errore finto")
                logger.log_debug("speech", "MESSAGGIO_SOLO_DEBUG")
                logger.flush()

                text1 = logger.log_file_path.read_text(encoding="utf-8")
                self.assertIn("avvio light", text1)
                self.assertIn("poll lento", text1)
                self.assertIn("errore finto", text1)
                self.assertNotIn("MESSAGGIO_SOLO_DEBUG", text1)

                # Hot switch to DEBUG updates rotation params and persists JSON
                lvl = logger.toggle_level()
                self.assertEqual(lvl, RuntimeLogLevel.DEBUG)
                self.assertTrue(logger.is_debug())
                self.assertEqual(logger.max_bytes, 10 * 1024 * 1024)
                self.assertEqual(logger.backup_count, 3)

                logger.log_debug("speech", "MESSAGGIO_VISIBILE_IN_DEBUG")
                logger.flush()
                text2 = logger.log_file_path.read_text(encoding="utf-8")
                self.assertIn("MESSAGGIO_VISIBILE_IN_DEBUG", text2)
            finally:
                logger.close()

            cfg_data = json.loads((log_dir / "logger_config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg_data["level"], "debug")

            # Reloading from persisted config starts directly in DEBUG
            logger2 = RuntimeFileLogger(log_dir=log_dir)
            try:
                self.assertEqual(logger2.level, RuntimeLogLevel.DEBUG)
                self.assertTrue(logger2.is_debug())
                lvl_back = logger2.toggle_level()
                self.assertEqual(lvl_back, RuntimeLogLevel.LIGHT)
                self.assertEqual(logger2.max_bytes, 2 * 1024 * 1024)
                self.assertEqual(logger2.backup_count, 2)
            finally:
                logger2.close()

        after_dict = set(logging.Logger.manager.loggerDict.keys())
        self.assertEqual(before_dict, after_dict)

    def test_diagnostics_and_controller_integration_redacts_passwords_and_tracks_deltas(self) -> None:
        events: list[tuple[str, str]] = []
        mgr = DiagnosticSessionManager(on_event=lambda k, d: events.append((k, d)))
        cid = mgr.begin_command("activate", gesture="enter", screen_key="multiplayer")
        mgr.record_event("speech", "I: ok")
        mgr.finish_command(cid, outcome="annunciato")
        mgr.update_command_outcome(cid, outcome="verificato_ok", detail="done")
        kinds = [k for k, _ in events]
        self.assertIn("action", kinds)
        self.assertIn("speech", kinds)
        self.assertIn("action_outcome", kinds)
        self.assertIn("c06_outcome", kinds)

        with tempfile.TemporaryDirectory() as tmp:
            rlogger = RuntimeFileLogger(log_dir=Path(tmp), default_level=RuntimeLogLevel.DEBUG)
            try:
                rlogger.set_level(RuntimeLogLevel.DEBUG)
                pwd_node = WidgetNode(
                    widget_id=9,
                    name="password_box",
                    class_name="CPdxGuiEditbox",
                    kind=WidgetKind.EDIT,
                    label="Password",
                    edit_text="Segreta123!",
                    edit_is_password=True,
                    interactive=True,
                    enabled=True,
                    visible=True,
                )
                scr = ScreenDialog(
                    dialog_id=1,
                    screen_key="mp_join",
                    title="Partita",
                    is_modal=True,
                    zones=(ScreenZone(key="main", title="Campi", items=(pwd_node,)),),
                )
                snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr,))
                sink = _DummySink()
                ctrl = AccessibilityController(
                    _DummyProvider(snap),
                    _DummyExecutor(),
                    SpeechPipeline(sink),
                    on_debug_event=lambda k, d: rlogger.log_debug(k, d),
                )
                ctrl._last_snapshot = snap
                ctrl._editing_mode = True
                ctrl._speech.speak_interrupt("Password: Segreta123!")
                ctrl._editing_mode = False
                ctrl._notification_history.record("Guerra dichiarata", source="feed", priority=SpeechPriority.FEED, category_key="war")
                ctrl.dispatch_action("history_filter_next")
                ctrl.dispatch_action("history_filter_next")
                rlogger.flush()
                content = rlogger.log_file_path.read_text(encoding="utf-8")
                self.assertNotIn("Segreta123!", content)
                self.assertIn("[history_filter]", content)
            finally:
                rlogger.close()

        # Verify ck3_core AST purity and runtime_logger NVDA-frozen safety (no logging.handlers)
        rt_py = Path(ADDON_MODULES) / "ck3_platform" / "runtime_logger.py"
        rt_tree = ast.parse(rt_py.read_text(encoding="utf-8"), filename=str(rt_py))
        for node in ast.walk(rt_tree):
            if isinstance(node, ast.ImportFrom) and node.module and "logging" in node.module:
                self.fail(f"Forbidden logging import in runtime_logger.py: {node.module}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "logging" in alias.name:
                        self.fail(f"Forbidden logging import in runtime_logger.py: {alias.name}")

        core_dir = Path(ADDON_MODULES) / "ck3_core"
        for py in core_dir.rglob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and "logging" in node.module:
                    self.fail(f"Forbidden logging import in {py.name}: {node.module}")
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if "logging" in alias.name:
                            self.fail(f"Forbidden logging import in {py.name}: {alias.name}")

    def test_appmodule_wiring_event_routing_and_toggle_script(self) -> None:
        import importlib
        import types

        addon_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "addon"))
        if addon_root not in sys.path:
            sys.path.insert(0, addon_root)
        fake_names = ("api", "appModuleHandler", "gui", "logHandler", "NVDAObjects", "scriptHandler", "wx", "speech", "ui", "tones", "keyboardHandler")
        saved = {name: sys.modules.get(name) for name in fake_names}
        try:
            api_m = types.ModuleType("api")
            api_m.getForegroundObject = lambda: None
            sys.modules["api"] = api_m

            class FakeAppModule:
                def __init__(self, *args, **kwargs) -> None:
                    self.processID = 0

                def terminate(self) -> None:
                    pass

            amh_m = types.ModuleType("appModuleHandler")
            amh_m.AppModule = FakeAppModule
            sys.modules["appModuleHandler"] = amh_m

            gui_m = types.ModuleType("gui")
            gui_m.mainFrame = None
            sys.modules["gui"] = gui_m

            log_m = types.ModuleType("logHandler")
            log_m.log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)
            sys.modules["logHandler"] = log_m

            nvda_objs_m = types.ModuleType("NVDAObjects")
            nvda_objs_m.NVDAObject = type("NVDAObject", (), {})
            sys.modules["NVDAObjects"] = nvda_objs_m

            sh_m = types.ModuleType("scriptHandler")
            sh_m.script = lambda **kw: (lambda fn: fn)
            sys.modules["scriptHandler"] = sh_m

            wx_m = types.ModuleType("wx")
            wx_m.EVT_TIMER = object()
            wx_m.CallAfter = lambda fn, *a: fn(*a)
            sys.modules["wx"] = wx_m

            kb_m = types.ModuleType("keyboardHandler")
            kb_m.KeyboardInputGesture = types.SimpleNamespace(fromName=lambda k: types.SimpleNamespace(send=lambda: None))
            sys.modules["keyboardHandler"] = kb_m

            for sp_name in ("speech", "ui", "tones"):
                m = types.ModuleType(sp_name)
                m.speakMessage = lambda *a, **kw: None
                m.cancelSpeech = lambda *a, **kw: None
                m.message = lambda *a, **kw: None
                m.beep = lambda *a, **kw: None
                sys.modules[sp_name] = m

            sys.modules.pop("appModules.ck3", None)
            ck3_mod = importlib.import_module("appModules.ck3")
            app = ck3_mod.AppModule.__new__(ck3_mod.AppModule)
            with tempfile.TemporaryDirectory() as tmp:
                rlogger = RuntimeFileLogger(log_dir=Path(tmp))
                try:
                    sink = _DummySink()
                    app._runtime_logger = rlogger
                    app._speech = SpeechPipeline(sink)
                    app._on_controller_log("core_msg")
                    app._on_controller_event("transition", "map verso council")
                    app._on_controller_event("poll_error", "bad_ptr")
                    app._on_controller_event("speech", "I: nascosto in light")
                    rlogger.flush()
                    txt_light = rlogger.log_file_path.read_text(encoding="utf-8")
                    self.assertIn("core_msg", txt_light)
                    self.assertIn("map verso council", txt_light)
                    self.assertIn("bad_ptr", txt_light)
                    self.assertNotIn("nascosto in light", txt_light)

                    app.script_toggleRuntimeLogLevel(None)
                    self.assertTrue(rlogger.is_debug())
                    self.assertIn("Debug completo attivo", sink.speeches[-1])
                finally:
                    rlogger.close()
        finally:
            sys.modules.pop("appModules.ck3", None)
            for name, orig in saved.items():
                if orig is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = orig


if __name__ == "__main__":
    unittest.main()
