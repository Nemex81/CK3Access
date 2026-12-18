# -*- coding: UTF-8 -*-
"""Tests for SpeechPipeline, AccessibilityController v0.3.0, MapExplorer, HUD, C-06, Win64 INPUT, and NVDA loader."""

from __future__ import annotations

import ctypes
import importlib
from pathlib import Path
import sys
import types
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.speech_pipeline import (  # noqa: E402
    MAX_EARCON_VOLUME,
    SpeechPipeline,
    format_widget_announcement,
)
from appModules.ck3_platform.action_executor import _INPUT  # noqa: E402
from appModules.ck3_platform.nvda_speech import NvdaSpeechSink  # noqa: E402


class FakeSpeechSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.speeches.append((text, interrupt))

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        self.tones.append((hz, duration_ms, volume))


class FakeProvider:
    def __init__(self, snapshot: UISnapshot, tooltip: str = "") -> None:
        self.snapshot = snapshot
        self.hud_snapshot: UISnapshot | None = None
        self.tooltip = tooltip

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        if hud_mode and self.hud_snapshot is not None:
            return self.hud_snapshot
        return self.snapshot

    def read_tooltip_only(self) -> str:
        return self.tooltip

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return out_dir

    def last_status(self) -> ProviderStatus:
        return self.snapshot.status

    def last_hwnd(self) -> int:
        return self.snapshot.hwnd

    def last_viewport(self) -> tuple[int, int]:
        return (self.snapshot.viewport_w, self.snapshot.viewport_h)

    def close(self) -> None:
        pass


class FakeExecutor:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, bool]] = []
        self.center_clicks: list[bool] = []
        self.scrolls: list[tuple[int, int]] = []
        self.hovers: list[int] = []
        self.find_titles: list[str] = []

    def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
        self.clicks.append((widget.widget_id, right_click))
        return True

    def click_screen_center(self, right_click: bool = False) -> bool:
        self.center_clicks.append(right_click)
        return True

    def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
        self.scrolls.append((widget.widget_id, delta_steps))
        return True

    def hover_for_tooltip(self, widget: WidgetNode, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        self.hovers.append(widget.widget_id)
        on_result_cb(tooltip_reader_fn())
        return True

    def open_find_title(self, query: str) -> bool:
        self.find_titles.append(query)
        return True


def _make_lobby_snapshot(*, ruler_summary: str = "Conte Gundakar di Innsbruck, 28, Contea di Innsbruck") -> UISnapshot:
    w_start = WidgetNode(101, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Inizia", enabled=True, client_point=ScreenPoint(3430, 2090))
    w_rand = WidgetNode(102, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Personaggio casuale", enabled=True, client_point=ScreenPoint(1080, 2020))
    w_tab1 = WidgetNode(201, "", "CPdxGuiPushButton", WidgetKind.TAB, "Personaggio", enabled=True, selected=True, client_point=ScreenPoint(3240, 138))
    w_search = WidgetNode(202, "search_box", "CPdxGuiEditbox", WidgetKind.EDIT, "Ricerca", enabled=True, client_point=ScreenPoint(700, 300))

    scr = ScreenDialog(
        dialog_id=10,
        screen_key="lobbyview",
        title="Selezione Sovrano su Mappa",
        is_modal=False,
        zones=(
            ScreenZone("lobby_actions", "Azioni Partita", (w_start, w_rand)),
            ScreenZone("tabs_and_map", "Schede", (w_tab1, w_search)),
        ),
        summary_text=ruler_summary,
        active_shortcuts=("Trova Titolo: tasto V", "Trova Personaggio: tasto C"),
    )
    return UISnapshot(status=ProviderStatus.READY, pid=32488, viewport_w=3840, viewport_h=2160, scale=2.0, screens=(scr,))


class TestControllerAndC06(unittest.TestCase):
    def test_speech_pipeline_and_portrait_formatting(self) -> None:
        now = [1000]
        sink = FakeSpeechSink()
        sp = SpeechPipeline(sink=sink, clock_ms=lambda: now[0])
        sp.announce_screen_opened("Selezione Sovrano su Mappa", "Inizia, 1 di 2")
        self.assertEqual(sink.speeches[0], ("Selezione Sovrano su Mappa", True))
        self.assertEqual(sink.speeches[1], ("Inizia, 1 di 2", False))
        self.assertLessEqual(sink.tones[0][2], MAX_EARCON_VOLUME)
        self.assertEqual(NvdaSpeechSink.MAX_EARCON_VOLUME, 40)

        p1 = WidgetNode(1, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Ritratto: Signore")
        self.assertEqual(format_widget_announcement(p1), "Ritratto: Signore")
        p2 = WidgetNode(2, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Re Carlo")
        self.assertEqual(format_widget_announcement(p2), "Re Carlo, ritratto")

    def test_c06_summary_update_tab_timeout_and_scrollable_edge(self) -> None:
        now = [100]
        prov = FakeProvider(_make_lobby_snapshot())
        exe = FakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink, clock_ms=lambda: now[0]), clock_ms=lambda: now[0])

        ctrl.poll_once()
        # Activate "Personaggio casuale" -> summary changes on same screen -> C-06 reads new ruler!
        ctrl.dispatch_action("next_item")
        ctrl.dispatch_action("activate")
        now[0] += 80
        prov.snapshot = _make_lobby_snapshot(ruler_summary="Duca Alberto di Milano, 34, Ducato di Lombardia")
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertTrue(any("Duca Alberto di Milano" in msg for msg, _ in sink.speeches))

        # Switch to active tab "Personaggio" (selected=True) -> click timeout announces "Già selezionato"
        ctrl.dispatch_action("next_zone")
        sink.speeches.clear()
        ctrl.dispatch_action("activate")
        now[0] += 1600
        ctrl.poll_once()
        self.assertTrue(any("Già selezionato: Personaggio" in msg for msg, _ in sink.speeches))

        # Scrollable list zone boundary scrolls on first hit, wraps on second hit
        rows = tuple(
            WidgetNode(500 + i, "", "CPdxGuiPushButton", WidgetKind.BUTTON, f"Riga {i}", scrollable=True, client_point=ScreenPoint(500, 300 + i * 50))
            for i in range(2)
        )
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=32488,
            viewport_w=3840,
            viewport_h=2160,
            screens=(ScreenDialog(1, "find_title_view", "Trova Titolo", False, (ScreenZone("main", "Elenco", rows, scrollable=True),)),),
        )
        ctrl.poll_once()
        ctrl.dispatch_action("next_item")  # Riga 1 (index 1, last)
        sink.speeches.clear()
        ctrl.dispatch_action("next_item")  # First boundary hit -> scroll_widget
        self.assertEqual(exe.scrolls, [(501, -3)])
        self.assertTrue(any("Scorrimento elenco" in msg for msg, _ in sink.speeches))
        ctrl.dispatch_action("next_item")  # Second hit wraps to Riga 0
        self.assertTrue(any("Riga 0" in msg for msg, _ in sink.speeches))

    def test_map_explorer_hud_mode_and_passthrough(self) -> None:
        atlas = MapAtlas()
        prov = FakeProvider(_make_lobby_snapshot())
        prov.hud_snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=32488,
            viewport_w=3840,
            viewport_h=2160,
            screens=(ScreenDialog(99, "hud_panel", "Pannello HUD e Outliner", True, (ScreenZone("outliner", "Outliner", (WidgetNode(9, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Prima Armata", client_point=ScreenPoint(3600, 400)),)),)),),
        )
        exe = FakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), map_atlas=atlas)
        ctrl.poll_once()

        # Outside MapExplorer, left/right arrows always pass through to CK3!
        self.assertFalse(ctrl.dispatch_action("left_item"))
        self.assertFalse(ctrl.dispatch_action("right_item"))

        # Read shortcuts & center click
        self.assertTrue(ctrl.dispatch_action("read_shortcuts"))
        self.assertTrue(any("Trova Titolo: tasto V" in m for m, _ in sink.speeches))
        self.assertTrue(ctrl.dispatch_action("click_map_center"))
        self.assertEqual(exe.center_clicks, [False])

        # Open HUD mode and close with Escape (consumed without Escape loop)
        ctrl.dispatch_action("toggle_hud_mode")
        self.assertTrue(ctrl.hud_mode)
        self.assertEqual(ctrl.active_screen_key, "hud_panel")
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertFalse(ctrl.hud_mode)

        # Open MapExplorer -> auto-syncs to c_innsbruck from lobbyview summary!
        sink.speeches.clear()
        ctrl.dispatch_action("toggle_map_explorer")
        self.assertTrue(ctrl.map_explorer_active)
        self.assertIn("Innsbruck", sink.speeches[-1][0])

        # Step up parent de jure (d_tyrol -> k_bavaria), then activate -> opens Find Title
        ctrl.dispatch_action("page_up")
        self.assertIn("Tyrol", sink.speeches[-1][0])
        ctrl.dispatch_action("activate")
        self.assertFalse(ctrl.map_explorer_active)
        self.assertEqual(exe.find_titles, ["Tyrol"])

    def test_coexisting_windows_autofocus_cycle_and_passive_toast(self) -> None:
        realm_scr = ScreenDialog(
            dialog_id=10,
            screen_key="my_realm_window",
            title="Il Mio Reame",
            is_modal=False,
            zones=(ScreenZone("main", "Contenuto", (WidgetNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Montaigu"),)),),
        )
        char_scr = ScreenDialog(
            dialog_id=20,
            screen_key="character_window",
            title="Conte Hæsteinn",
            is_modal=False,
            zones=(ScreenZone("stats_and_traits", "Sintesi", (WidgetNode(2, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Tratto personalità 1"),)),),
        )

        prov = FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=3840, viewport_h=2160, screens=(realm_scr,)))
        exe = FakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))

        # First open my_realm_window
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "my_realm_window")

        # Now open character_window (lower static layer priority) alongside my_realm_window + emit toast
        sink.speeches.clear()
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=3840,
            viewport_h=2160,
            screens=(realm_scr, char_scr),
            toast_text="Alleanza stipulata",
        )
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "character_window")
        self.assertTrue(any("Notifica: Alleanza stipulata" in m for m, _ in sink.speeches))
        self.assertTrue(any("Conte Hæsteinn" in m for m, _ in sink.speeches))

        # Control+Tab switches back to my_realm_window
        ctrl.dispatch_action("cycle_screen")
        self.assertEqual(ctrl.active_screen_key, "my_realm_window")

        # Closing character_window resets preference and returns cleanly to my_realm_window
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=3840, viewport_h=2160, screens=(realm_scr,))
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "my_realm_window")

    def test_win64_input_struct_size(self) -> None:
        if sys.maxsize > 2**32:
            self.assertEqual(ctypes.sizeof(_INPUT), 40)

    def test_nvda_appmodule_package_import_and_terminate(self) -> None:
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

            class _FakeLog:
                def info(self, *a, **kw): pass
                def warning(self, *a, **kw): pass
                def error(self, *a, **kw): pass

            log_m.log = _FakeLog()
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
            mod = importlib.import_module("appModules.ck3")
            app = mod.AppModule()
            app.terminate()
            self.assertEqual(app.scriptCategory, "CK3 Next Gen")
        finally:
            sys.modules.pop("appModules.ck3", None)
            for name, orig in saved.items():
                if orig is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = orig


if __name__ == "__main__":
    unittest.main()
