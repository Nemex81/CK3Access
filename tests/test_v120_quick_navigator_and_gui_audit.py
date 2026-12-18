# -*- coding: UTF-8 -*-
"""Comprehensive tests for v1.2.0 Block B: NVDA Quick Navigator + Universal CK3 1.21 GUI Audit."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.quick_navigator import (  # noqa: E402
    build_quick_nav_model,
    filter_quick_nav_entries,
)
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.strategy_and_dlc_classifier import STRATEGY_AND_DLC_ROOTS  # noqa: E402
from appModules.ck3_core.text_cleaner import WIDGET_NAME_FALLBACKS  # noqa: E402
from appModules.ck3_core.window_catalog import SCREEN_TITLES  # noqa: E402
from appModules.ck3_platform import action_executor  # noqa: E402
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402


class _MockProvider:
    def __init__(self, screens_normal: tuple[ScreenDialog, ...], screens_hud: tuple[ScreenDialog, ...] = ()) -> None:
        self._screens_normal = screens_normal
        self._screens_hud = screens_hud
        self.last_include_labels = False

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        self.last_include_labels = include_labels
        scrs = self._screens_hud if (hud_mode and not self._screens_normal) else self._screens_normal
        return UISnapshot(status=ProviderStatus.READY, pid=240, scale=2.0, screens=scrs, viewport_w=3840, viewport_h=2160)

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def last_status(self) -> ProviderStatus:
        return ProviderStatus.READY

    def last_hwnd(self) -> int:
        return 0x1234

    def last_viewport(self) -> tuple[int, int]:
        return (3840, 2160)

    def close(self) -> None:
        pass


class _RecordingExecutor:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, bool]] = []

    def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
        self.clicks.append((widget.widget_id, right_click))
        return True

    def click_screen_center(self, right_click: bool = False) -> bool:
        return True

    def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
        return True

    def hover_for_tooltip(self, widget: WidgetNode, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        return True

    def adjust_slider(self, widget: WidgetNode, delta_ratio: float) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        return True


class _RecordingSink:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, bool]] = []

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.spoken.append((text, interrupt))

    def tone(self, hz: float, duration_ms: int, volume: float = 0.75) -> None:
        pass


class TestV120QuickNavigatorAndGuiAudit(unittest.TestCase):
    def test_quick_nav_model_and_accent_insensitive_filtering(self) -> None:
        w1 = WidgetNode(101, "btn_war", "CPdxGuiPushButton", WidgetKind.BUTTON, "Dichiara Guerra", enabled=True, visible=True, interactive=True, selected=False, client_point=ScreenPoint(200, 300), width=120, height=40, zone_key="actions")
        w2 = WidgetNode(102, "cb_tax", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Esenzione Pietà", enabled=True, visible=True, interactive=True, selected=True, client_point=ScreenPoint(200, 360), width=120, height=32, zone_key="actions")
        w3 = WidgetNode(103, "lbl_age", "CPdxGuiTextbox", WidgetKind.LABEL, "Età sovrano: 42", enabled=True, visible=True, interactive=False, selected=False, client_point=None, width=200, height=24, zone_key="info")
        scr = ScreenDialog(
            dialog_id=77,
            screen_key="diplomacy_win",
            title="Diplomazia",
            is_modal=False,
            zones=(
                ScreenZone("actions", "Azioni Principali", (w1, w2)),
                ScreenZone("info", "Dettagli", (w3,)),
            ),
            narrative_texts=("Testo descrittivo della guerra.",),
            summary_text="Riepilogo breve diplomazia",
        )
        model = build_quick_nav_model(
            scr,
            active_zone_index=0,
            active_item_index=1,
            resolved_label_fn=lambda w: "Dichiara Guerra Reale" if w.widget_id == 101 else w.label,
        )
        self.assertEqual(model.initial_index, 1)
        self.assertEqual(model.zone_choices[0], ("", "Tutte le zone (3)"))
        self.assertEqual(model.zone_choices[1], ("actions", "Azioni Principali (2)"))
        self.assertIn("Dichiara Guerra Reale, Azioni Principali", model.entries[0].display_label)
        self.assertIn("spuntato", model.entries[1].display_label)
        self.assertIn("etichetta", model.entries[2].display_label)
        self.assertIn("Testo descrittivo della guerra.", model.details_text)

        # Accent-insensitive multi-token search
        by_pieta = filter_quick_nav_entries(model.entries, query="pieta esenzione")
        self.assertEqual([e.widget.widget_id for e in by_pieta], [102])
        by_age = filter_quick_nav_entries(model.entries, query="eta 42")
        self.assertEqual([e.widget.widget_id for e in by_age], [103])
        by_zone = filter_quick_nav_entries(model.entries, query="", zone_key="info")
        self.assertEqual([e.widget.widget_id for e in by_zone], [103])

    def test_controller_quick_nav_hud_fallback_and_execution_modes(self) -> None:
        w_btn = WidgetNode(201, "go", "CPdxGuiPushButton", WidgetKind.BUTTON, "Apri Consiglio", enabled=True, visible=True, interactive=True, selected=False, client_point=ScreenPoint(400, 400), width=140, height=40, zone_key="main")
        w_lbl = WidgetNode(202, "info", "CPdxGuiTextbox", WidgetKind.LABEL, "Nota informativa", enabled=True, visible=True, interactive=False, selected=False, client_point=None, width=200, height=30, zone_key="main")
        hud_btn = WidgetNode(301, "military_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Militare", enabled=True, visible=True, interactive=True, selected=False, client_point=ScreenPoint(1800, 200), width=60, height=60, zone_key="main_tabs")

        main_scr = ScreenDialog(10, "council_window", "Consiglio", False, (ScreenZone("main", "Principale", (w_btn, w_lbl)),))
        hud_scr = ScreenDialog(20, "hud_panel", "Pannello HUD", False, (ScreenZone("main_tabs", "Pannelli Principali", (hud_btn,)),))

        sink = _RecordingSink()
        exec_rec = _RecordingExecutor()

        # Case A: Map view (no window open) falls back cleanly to HUD model
        prov_map = _MockProvider(screens_normal=(), screens_hud=(hud_scr,))
        ctrl_map = AccessibilityController(provider=prov_map, executor=exec_rec, speech=SpeechPipeline(sink))
        m_hud = ctrl_map.get_quick_nav_model()
        self.assertIsNotNone(m_hud)
        self.assertEqual(m_hud.screen_key, "hud_panel")
        self.assertFalse(ctrl_map._hud_mode)  # must NOT lock HUD mode until entry is chosen!

        ok_hud = ctrl_map.execute_quick_nav_choice(m_hud.entries[0], mode="activate")
        self.assertTrue(ok_hud)
        self.assertTrue(ctrl_map._hud_mode)
        self.assertEqual(exec_rec.clicks, [(301, False)])

        # Case B: Window open -> focus_only, context_click, and non-interactive label handling
        prov_win = _MockProvider(screens_normal=(main_scr,))
        exec_win = _RecordingExecutor()
        sink_win = _RecordingSink()
        ctrl_win = AccessibilityController(provider=prov_win, executor=exec_win, speech=SpeechPipeline(sink_win))
        m_win = ctrl_win.get_quick_nav_model()
        self.assertIsNotNone(m_win)

        # focus_only updates cursor & speaks without clicking
        ctrl_win.execute_quick_nav_choice(m_win.entries[0], mode="focus_only")
        self.assertEqual(exec_win.clicks, [])
        self.assertEqual(ctrl_win._get_cursor(main_scr), (0, 0))
        self.assertTrue(any("Apri Consiglio" in txt for txt, _ in sink_win.spoken))

        # non-interactive label never clicks even in activate mode
        ctrl_win.execute_quick_nav_choice(m_win.entries[1], mode="activate")
        self.assertEqual(exec_win.clicks, [])
        self.assertEqual(ctrl_win._get_cursor(main_scr), (0, 1))

        # context_click triggers right-click on interactive widget
        ctrl_win.execute_quick_nav_choice(m_win.entries[0], mode="context_click")
        self.assertEqual(exec_win.clicks, [(201, True)])

    def test_executor_restore_window_focus_and_schedule_callback_order(self) -> None:
        order: list[str] = []
        fg_calls = [0, 0xABC]

        ex = Win32ActionExecutor(
            hwnd_getter=lambda: 0xABC,
            notify_fn=lambda fn, args: (order.append("notify"), fn(*args)),
            async_mode=True,
        )
        # Override _dispatch_worker to run inline deterministically while keeping _async_mode=True logic
        ex._dispatch_worker = lambda fn: fn()  # type: ignore[method-assign]

        with patch.object(action_executor._U32, "IsWindow", return_value=1), patch.object(
            action_executor._U32, "IsIconic", return_value=1
        ), patch.object(
            action_executor._U32, "ShowWindow", side_effect=lambda *_: order.append("ShowWindow") or 1
        ), patch.object(
            action_executor._U32, "SetForegroundWindow", side_effect=lambda *_: order.append("SetForegroundWindow") or 1
        ), patch.object(
            action_executor._U32, "GetForegroundWindow", side_effect=lambda: fg_calls.pop(0) if fg_calls else 0xABC
        ), patch.object(action_executor.time, "sleep", return_value=None):
            ex.schedule_after_focus_restore(0xABC, lambda: order.append("callback"))

        self.assertEqual(order, ["ShowWindow", "SetForegroundWindow", "notify", "callback"])

    def test_ck3_appmodule_binds_quick_navigator_shortcuts(self) -> None:
        stub_mods: dict[str, object] = {}
        for mod_name in ("api", "appModuleHandler", "gui", "wx"):
            stub_mods[mod_name] = types.ModuleType(mod_name)
        stub_mods["appModuleHandler"].AppModule = object
        stub_mods["wx"].Dialog = object
        log_mod = types.ModuleType("logHandler")
        log_mod.log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)
        stub_mods["logHandler"] = log_mod
        nvda_mod = types.ModuleType("NVDAObjects")
        nvda_mod.NVDAObject = object
        stub_mods["NVDAObjects"] = nvda_mod
        scr_mod = types.ModuleType("scriptHandler")

        def _script(**kwargs):
            def _dec(fn):
                fn._gesture_meta = kwargs
                return fn

            return _dec

        scr_mod.script = _script
        stub_mods["scriptHandler"] = scr_mod

        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            sys.modules.pop("appModules.ck3_platform.quick_navigator_dialog", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            meta = ck3_mod.AppModule.script_openQuickNavigator._gesture_meta
            self.assertEqual(meta.get("gestures"), ["kb:NVDA+shift+g", "kb:alt+shift+g"])

        ctrl = AccessibilityController(
            provider=_MockProvider(()),
            executor=_RecordingExecutor(),
            speech=SpeechPipeline(_RecordingSink()),
        )
        self.assertIn("Navigatore Rapido", ctrl.get_help_text())
        self.assertIn("NVDA più Shift più G", ctrl.get_help_text())

    def test_universal_gui_audit_catalog_fallbacks_and_no_duplicates(self) -> None:
        self.assertEqual(SCREEN_TITLES.get("potential_plan_location_window"), "Selezione Luogo Grande Progetto")
        self.assertEqual(SCREEN_TITLES.get("select_title_troop_assignment_window"), "Assegnazione Truppe Titolo")
        self.assertIn("potential_plan_location_window", STRATEGY_AND_DLC_ROOTS)
        self.assertIn("select_title_troop_assignment_window", STRATEGY_AND_DLC_ROOTS)

        for key in ("button_unpin", "clear_markets", "invite_knights_decision", "epidemics_hud", "scan_button", "tax_relief"):
            self.assertIn(key, WIDGET_NAME_FALLBACKS)
            self.assertTrue(WIDGET_NAME_FALLBACKS[key])

        tc_tree = ast.parse((ADDON_ROOT / "appModules" / "ck3_core" / "text_cleaner.py").read_text(encoding="utf-8"))
        for node in ast.walk(tc_tree):
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "WIDGET_NAME_FALLBACKS":
                keys = [k.value for k in node.value.keys if isinstance(k, ast.Constant)]
                dups = {k for k in keys if keys.count(k) > 1}
                self.assertEqual(dups, set())

    def test_sibling_button_group_pairing_generic_vs_specialized(self) -> None:
        # Generic window HBox row: empty interactive BUTTON_GROUP gets label from sibling LABEL without consuming it
        gen_bg = RawNode(1, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", enabled=True, interactive=True, client_point=ScreenPoint(50, 200), width=40, height=40, path="/win/hbox/bg", sort_x=50, sort_y=200)
        gen_lbl = RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Ducato di Spoleto", enabled=True, interactive=False, client_point=ScreenPoint(140, 200), width=200, height=30, path="/win/hbox/lbl", sort_x=140, sort_y=200)
        out_gen = enrich_and_aggregate_nodes((gen_bg, gen_lbl))
        self.assertEqual(out_gen[0].label, "Ducato di Spoleto")
        self.assertEqual(out_gen[1].label, "Ducato di Spoleto")

        # Specialized path (/my_realm_window/) must NOT be rewritten prematurely by _pair_sibling_button_group_labels
        spec_bg = RawNode(3, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", enabled=True, interactive=True, client_point=ScreenPoint(50, 200), width=40, height=40, path="/windows_layer/my_realm_window/hbox/bg", sort_x=50, sort_y=200)
        spec_lbl = RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Teate", enabled=True, interactive=False, client_point=ScreenPoint(140, 200), width=200, height=30, path="/windows_layer/my_realm_window/hbox/lbl", sort_x=140, sort_y=200)
        out_spec = enrich_and_aggregate_nodes((spec_bg, spec_lbl))
        self.assertNotEqual(out_spec[0].label, "Contea di Teate")


if __name__ == "__main__":
    unittest.main()
