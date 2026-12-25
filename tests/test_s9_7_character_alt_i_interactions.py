# -*- coding: UTF-8 -*-
"""Tests for S9.7: contextual Alt+I opening the Character Interaction Menu inside character_window."""

from __future__ import annotations

from pathlib import Path
import sys
import types
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
for p in (str(ADDON_ROOT), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import build_context_help_entries  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


def _make_character_window(
    *,
    include_tutorial_path: bool = True,
    summary_text: str = "Duca Matteo di Toscana, 42 anni",
) -> ScreenDialog:
    main_portrait = WidgetNode(
        widget_id=501,
        name="portrait_main",
        class_name="CPdxGuiPushButton",
        kind=WidgetKind.PORTRAIT,
        label="Ritratto: Duca Matteo, Shift più Invio per interazioni",
        client_point=ScreenPoint(160.0, 220.0),
        zone_key="stats_and_traits",
        path=(
            "/character_window/tutorial_highlight_main_character_button/portrait_main"
            if include_tutorial_path
            else "/character_window/main_box/portrait_main"
        ),
        character_id=101,
    )
    spouse_portrait = WidgetNode(
        widget_id=502,
        name="portrait_spouse",
        class_name="CPdxGuiPushButton",
        kind=WidgetKind.PORTRAIT,
        label="Coniuge: Duchessa Elena",
        client_point=ScreenPoint(320.0, 420.0),
        zone_key="relations_and_court",
        path="/character_window/relations/portrait_spouse",
        group_key="char_spouse",
        group_label="Duchessa Elena",
        character_id=102,
    )
    close_btn = WidgetNode(
        widget_id=503,
        name="close_button",
        class_name="CPdxGuiPushButton",
        kind=WidgetKind.BUTTON,
        label="Chiudi",
        client_point=ScreenPoint(600.0, 80.0),
        zone_key="window_actions",
        path="/character_window/close_button",
    )
    spouse_detail = WidgetNode(
        widget_id=504,
        name="trait_icon",
        class_name="CPdxGuiPushButton",
        kind=WidgetKind.BUTTON,
        label="Tratto: Giusta",
        client_point=ScreenPoint(360.0, 460.0),
        zone_key="relations_and_court",
        path="/character_window/relations/spouse_trait",
        group_key="char_spouse",
        group_label="Duchessa Elena",
    )
    return ScreenDialog(
        dialog_id=10,
        screen_key="character_window",
        title="Personaggio: Duca Matteo",
        is_modal=False,
        summary_text=summary_text,
        subject_char_id=101,
        zones=(
            ScreenZone("stats_and_traits", "Sintesi e Tratti", (main_portrait,)),
            ScreenZone("relations_and_court", "Famiglia e Corte", (spouse_portrait,)),
            ScreenZone("window_actions", "Azioni Finestra", (close_btn,)),
        ),
        entity_details=(("char_spouse", (spouse_portrait, spouse_detail)),),
    )


def _make_snap(*screens: ScreenDialog, version_banner: str = "CK3 1.21.2") -> UISnapshot:
    return UISnapshot(
        status=ProviderStatus.READY,
        pid=1000,
        hwnd=2000,
        viewport_w=1920,
        viewport_h=1080,
        scale=1.0,
        version_banner=version_banner,
        screens=tuple(screens),
    )


def _make_controller(snap: UISnapshot) -> tuple[AccessibilityController, FakeExecutor, FakeSpeechSink]:
    sink = FakeSpeechSink()
    speech = SpeechPipeline(sink, clock_ms=lambda: 1000)
    provider = FakeProvider(snap)
    executor = FakeExecutor()
    clock = {"now": 1000}
    ctrl = AccessibilityController(
        provider=provider,
        executor=executor,
        speech=speech,
        clock_ms=lambda: clock["now"],
    )
    ctrl.poll_once()
    sink.speeches.clear()
    executor.clicks.clear()
    return ctrl, executor, sink


class CharacterAltIInteractionsTests(unittest.TestCase):
    def test_alt_i_from_non_first_zone_right_clicks_main_portrait(self) -> None:
        scr = _make_character_window()
        ctrl, executor, _ = _make_controller(_make_snap(scr))
        # Move cursor to window_actions (zone 2)
        ctrl._set_cursor("character_window", 2, 0)
        handled = ctrl.dispatch_action("read_summary", char="alt_i")
        self.assertTrue(handled)
        self.assertEqual(executor.clicks, [(501, True)])

    def test_alt_i_from_entity_focus_right_clicks_main_portrait(self) -> None:
        scr = _make_character_window()
        ctrl, executor, _ = _make_controller(_make_snap(scr))
        # Enter Master-Detail focus on spouse inside relations_and_court
        ctrl._set_cursor("character_window", 1, 0)
        self.assertTrue(ctrl.dispatch_action("enter_entity_focus"))
        self.assertEqual(ctrl._entity_focus_group_key, "char_spouse")
        executor.clicks.clear()

        handled = ctrl.dispatch_action("read_summary", char="alt_i")
        self.assertTrue(handled)
        self.assertEqual(executor.clicks, [(501, True)])

    def test_nvda_shift_i_in_character_window_reads_summary_without_clicking(self) -> None:
        scr = _make_character_window(summary_text="Duca Matteo di Toscana, 42 anni")
        ctrl, executor, sink = _make_controller(_make_snap(scr))
        ctrl._set_cursor("character_window", 1, 0)

        handled = ctrl.dispatch_action("read_summary", char="")
        self.assertTrue(handled)
        self.assertEqual(executor.clicks, [])
        spoken = " ".join(t for t, _ in sink.speeches)
        self.assertIn("Duca Matteo di Toscana", spoken)

    def test_alt_i_outside_character_window_preserves_read_summary(self) -> None:
        # 1) Free map (no screens)
        ctrl_map, exec_map, sink_map = _make_controller(_make_snap(version_banner="CK3 1.21.2"))
        ctrl_map._last_hud_summary = "Oro 250, Prestigio 120"
        self.assertTrue(ctrl_map.dispatch_action("read_summary", char="alt_i"))
        self.assertEqual(exec_map.clicks, [])
        self.assertIn("Oro 250", " ".join(t for t, _ in sink_map.speeches))

        # 2) Another screen (council_window)
        council = ScreenDialog(
            dialog_id=20,
            screen_key="council_window",
            title="Consiglio",
            is_modal=False,
            summary_text="Consiglio del Ducato, 5 posti occupati",
            zones=(
                ScreenZone(
                    "members",
                    "Membri",
                    (
                        WidgetNode(
                            widget_id=601,
                            name="councillor_portrait",
                            class_name="CPdxGuiPushButton",
                            kind=WidgetKind.PORTRAIT,
                            label="Cancelliere",
                            client_point=ScreenPoint(200.0, 200.0),
                            zone_key="members",
                            path="/council_window/tutorial_highlight_main_character_button/p",
                        ),
                    ),
                ),
            ),
        )
        ctrl_c, exec_c, sink_c = _make_controller(_make_snap(council))
        self.assertTrue(ctrl_c.dispatch_action("read_summary", char="alt_i"))
        self.assertEqual(exec_c.clicks, [])
        self.assertIn("Consiglio del Ducato", " ".join(t for t, _ in sink_c.speeches))

    def test_alt_i_respects_overlays_and_editing_mode(self) -> None:
        scr = _make_character_window()
        for flag in ("_hud_mode", "_map_radar_mode", "_feed_mode", "_editing_mode"):
            ctrl, executor, sink = _make_controller(_make_snap(scr))
            setattr(ctrl, flag, True)
            self.assertTrue(ctrl.dispatch_action("read_summary", char="alt_i"), msg=flag)
            self.assertEqual(executor.clicks, [], msg=flag)
            self.assertTrue(len(sink.speeches) > 0, msg=flag)

    def test_alt_i_fallback_portrait_without_tutorial_path(self) -> None:
        scr = _make_character_window(include_tutorial_path=False)
        ctrl, executor, _ = _make_controller(_make_snap(scr))
        ctrl._set_cursor("character_window", 2, 0)
        self.assertTrue(ctrl.dispatch_action("read_summary", char="alt_i"))
        self.assertEqual(executor.clicks, [(501, True)])

    def test_context_help_documents_alt_i_in_character_window(self) -> None:
        scr = _make_character_window()
        _, entries = build_context_help_entries(scr)
        joined = " | ".join(f"{e.keys}: {e.description}" for e in entries)
        self.assertIn("Alt più I", joined)
        self.assertIn("Menu Interazioni", joined)
        self.assertIn("NVDA più Shift più I", joined)

    def test_script_read_summary_distinguishes_alt_i_from_nvda_shift_i(self) -> None:
        # Stub minimal NVDA modules to import ck3.AppModule.script_readSummary safely.
        import importlib

        fake_api = types.ModuleType("api")
        fake_app_mod = types.ModuleType("appModuleHandler")
        fake_app_mod.AppModule = object
        fake_gui = types.ModuleType("gui")
        fake_nvda_objs = types.ModuleType("NVDAObjects")
        fake_nvda_objs.NVDAObject = object
        fake_script_h = types.ModuleType("scriptHandler")
        fake_script_h.script = lambda **kw: (lambda fn: fn)
        fake_wx = types.ModuleType("wx")
        fake_log = types.ModuleType("logHandler")
        fake_log.log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None, debug=lambda *a, **k: None)

        stubs = {
            "api": fake_api,
            "appModuleHandler": fake_app_mod,
            "gui": fake_gui,
            "NVDAObjects": fake_nvda_objs,
            "scriptHandler": fake_script_h,
            "wx": fake_wx,
            "logHandler": fake_log,
        }
        saved = {k: sys.modules.get(k) for k in stubs}
        sys.modules.update(stubs)
        try:
            sys.modules.pop("appModules.ck3", None)
            ck3_mod = importlib.import_module("appModules.ck3")
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

        calls: list[tuple[str, str]] = []
        dummy = types.SimpleNamespace(
            _dispatch_or_passthrough=lambda action, gesture, char="": calls.append((action, char))
        )
        ck3_mod.AppModule.script_readSummary(dummy, types.SimpleNamespace(identifiers=["kb:alt+i"]))
        ck3_mod.AppModule.script_readSummary(dummy, types.SimpleNamespace(identifiers=["kb:nvda+shift+i"]))
        ck3_mod.AppModule.script_readSummary(dummy, types.SimpleNamespace(identifiers=[]))
        self.assertEqual(
            calls,
            [
                ("read_summary", "alt_i"),
                ("read_summary", ""),
                ("read_summary", ""),
            ],
        )


if __name__ == "__main__":
    unittest.main()
