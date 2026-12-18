# -*- coding: UTF-8 -*-
"""Unit & hygiene tests for v1.7.0 HUD quick-open shortcuts ecosystem and Alt+R liberation."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = ROOT / "addon"
MANUAL_DIR = ROOT / "docs" / "manuale_utente"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.gameplay_classifier import classify_hud_panel  # noqa: E402
from appModules.ck3_core.help_catalog import (  # noqa: E402
    build_context_help_entries,
    build_global_help_categories,
    format_global_help_summary,
)
from appModules.ck3_core.hud_quick_actions import (  # noqa: E402
    HUD_QUICK_TARGETS,
    find_hud_quick_node,
    get_hud_quick_target,
    has_in_game_hud,
)
from appModules.ck3_core.military_war_classifier import build_map_radar_dialog  # noqa: E402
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
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.text_cleaner import resolve_fallback_label  # noqa: E402
from appModules.ck3_core.window_catalog import PATH_FRAGMENT_FALLBACKS, resolve_path_fallback  # noqa: E402


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []
        self.earcons: list[str] = []

    def speak(self, text: str, *, interrupt: bool = True) -> None:
        self.speeches.append((text, interrupt))

    def silence(self) -> None:
        pass

    def play_earcon(self, name: str) -> None:
        self.earcons.append(name)

    def tone(self, hz: float, duration_ms: int, volume: float = 0.7) -> None:
        pass


class _FakeClock:
    def __init__(self, start_ms: int = 1000) -> None:
        self.now = start_ms

    def __call__(self) -> int:
        return self.now


class _FakeProvider:
    def __init__(
        self,
        snapshot: UISnapshot,
        raw_containers: tuple[RawContainer, ...] = (),
    ) -> None:
        self.snapshot = snapshot
        self.raw_containers = raw_containers

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snapshot

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        return self.raw_containers

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""


class _FakeExecutor:
    def __init__(self, *, click_ok: bool = True) -> None:
        self.clicks: list[tuple[int, str, bool]] = []
        self.click_ok = click_ok
        self.scheduled: list[tuple[float, object]] = []
        self.on_click_hook = None

    def click_widget(self, node: WidgetNode, *, right_click: bool = False, **kwargs) -> bool:
        self.clicks.append((node.widget_id, node.name, right_click))
        if callable(self.on_click_hook):
            self.on_click_hook(node)
        return self.click_ok

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def scroll_widget(self, *args, **kwargs) -> bool:
        return True

    def click_point(self, *args, **kwargs) -> bool:
        return True

    def schedule_after_delay(self, delay_s: float, callback) -> None:
        self.scheduled.append((delay_s, callback))

    def run_next_scheduled(self) -> bool:
        if not self.scheduled:
            return False
        _, cb = self.scheduled.pop(0)
        cb()
        return True


def _mk_hud_raw_containers(*, adult: bool = True, extra_open: bool = False, ruler_obj_open: bool = False) -> tuple[RawContainer, ...]:
    bottom_nodes: list[RawNode] = [
        RawNode(
            101,
            "lifestyle_button" if adult else "education_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "2" if adult else "",
            interactive=True,
            client_point=ScreenPoint(544.0, 1000.0),
            width=48.0,
            height=48.0,
            path="/bottom/bottom_bar/bottom_left_bar/CPdxGuiFlowContainer/" + ("lifestyle_button" if adult else "education_button"),
        ),
        RawNode(
            102,
            "house_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(46.0, 920.0),
            width=48.0,
            height=48.0,
            path="/bottom/bottom_bar/side_bottom_left_tabs/left_edge_buttons/house_button",
        ),
        RawNode(
            103,
            "faith_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(160.0, 1000.0),
            width=48.0,
            height=48.0,
            path="/bottom/bottom_bar/bottom_left_bar/faith_button",
        ),
        RawNode(
            104,
            "player_culture_button_tutorial_uses_this",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(220.0, 1000.0),
            width=48.0,
            height=48.0,
            path="/bottom/bottom_bar/bottom_left_bar/player_culture_button_tutorial_uses_this",
        ),
        RawNode(
            105,
            "open_inventory_tutorial_uses_this",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(663.0, 1000.0),
            width=48.0,
            height=48.0,
            path="/bottom/bottom_bar/bottom_left_bar/CPdxGuiWidget/open_inventory_tutorial_uses_this",
        ),
        RawNode(
            106,
            "",
            "CPdxGuiButtonGroup",
            WidgetKind.BUTTON_GROUP,
            "",
            interactive=True,
            client_point=ScreenPoint(78.0, 1020.0),
            width=64.0,
            height=64.0,
            path="/bottom/bottom_bar/bottom_left_bar/CPdxGuiWidget/CPdxGuiButtonGroup",
        ),
        RawNode(
            107,
            "royal_court_button_tutorial_uses_this",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(1840.0, 620.0),
            width=50.0,
            height=50.0,
            path="/bottom/bottom_bar/right_bar/royal_court_button_tutorial_uses_this",
        ),
        RawNode(
            108,
            "activity_travel_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(420.0, 1010.0),
            width=44.0,
            height=44.0,
            path="/bottom/bottom_bar/CPdxGuiFlowContainer/in_progress_systems/activity_travel_button",
        ),
        RawNode(
            109,
            "open_diarchy_tutorial_uses_this",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "25",
            interactive=True,
            client_point=ScreenPoint(470.0, 1010.0),
            width=44.0,
            height=44.0,
            path="/bottom/bottom_bar/CPdxGuiFlowContainer/in_progress_systems/open_diarchy_tutorial_uses_this",
        ),
    ]
    topbar_nodes: list[RawNode] = [
        RawNode(
            201,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(1860.0, 520.0),
            width=46.0,
            height=46.0,
            path="/hud_layer/ingame_topbar/main_tabs/CPdxGuiVBoxLayout/tab_activities/CPdxGuiPushButton",
        ),
        RawNode(
            202,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(1860.0, 580.0),
            width=46.0,
            height=46.0,
            path="/hud_layer/ingame_topbar/main_tabs/CPdxGuiVBoxLayout/tab_tax_jurisdiction/CPdxGuiPushButton",
        ),
    ]
    if not ruler_obj_open:
        topbar_nodes.append(
            RawNode(
                203,
                "ruler_objective_button",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "",
                interactive=True,
                client_point=ScreenPoint(320.0, 48.0),
                width=42.0,
                height=42.0,
                path="/hud_layer/ingame_topbar/CPdxGuiContainer/ruler_objective_button",
            )
        )
    timeline_nodes: list[RawNode] = [
        RawNode(
            301,
            "button_hud_extra_buttons",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(1750.0, 1040.0),
            width=36.0,
            height=36.0,
            path="/top/timeline_widget/button_hud_extra_buttons",
        )
    ]
    if extra_open:
        timeline_nodes.extend(
            [
                RawNode(
                    302,
                    "legacy_button",
                    "CPdxGuiPushButton",
                    WidgetKind.BUTTON,
                    "Discendenza",
                    interactive=True,
                    client_point=ScreenPoint(1720.0, 960.0),
                    width=140.0,
                    height=34.0,
                    path="/top/timeline_widget/CPdxGuiWidget/extra_buttons_menu/legacy_button",
                ),
                RawNode(
                    303,
                    "toggle_music_player_button",
                    "CPdxGuiPushButton",
                    WidgetKind.BUTTON,
                    "Lettore Musicale",
                    interactive=True,
                    client_point=ScreenPoint(1720.0, 920.0),
                    width=140.0,
                    height=34.0,
                    path="/top/timeline_widget/CPdxGuiWidget/extra_buttons_menu/toggle_music_player_button",
                ),
            ]
        )
    out = [
        RawContainer(10, "bottom", "bottom_bar", tuple(bottom_nodes)),
        RawContainer(20, "hud_layer", "ingame_topbar", tuple(topbar_nodes)),
        RawContainer(30, "top", "timeline_widget", tuple(timeline_nodes)),
    ]
    if ruler_obj_open:
        out.append(
            RawContainer(
                40,
                "hud_layer",
                "hud_ruler_objective",
                (
                    RawNode(401, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Obiettivo del Sovrano", interactive=False, path="/hud_ruler_objective/header_text"),
                    RawNode(402, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, client_point=ScreenPoint(480.0, 40.0), width=32.0, height=32.0, path="/hud_ruler_objective/button_close"),
                ),
            )
        )
    return tuple(out)


class TestV170HudQuickShortcuts(unittest.TestCase):
    def test_ck3_py_gestures_unique_alt_r_freed_and_14_hud_scripts_registered(self) -> None:
        stub_mods: dict[str, object] = {}
        for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler"):
            stub_mods[mn] = types.ModuleType(mn)
        stub_mods["appModuleHandler"].AppModule = object
        stub_mods["NVDAObjects"].NVDAObject = object
        stub_mods["logHandler"].log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)

        def _capture_script(**kw):
            def _dec(fn):
                fn._gesture_meta = kw
                return fn

            return _dec

        stub_mods["scriptHandler"].script = _capture_script
        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            # Map Radar freed Alt+R for CK3 native Faith
            radar_meta = ck3_mod.AppModule.script_toggleMapRadar._gesture_meta
            self.assertEqual(radar_meta.get("gesture"), "kb:NVDA+shift+r")
            self.assertNotIn("gestures", radar_meta)

            seen_gestures: dict[str, str] = {}
            hud_scripts: list[str] = []
            for attr_name in dir(ck3_mod.AppModule):
                if not attr_name.startswith("script_"):
                    continue
                fn = getattr(ck3_mod.AppModule, attr_name)
                meta = getattr(fn, "_gesture_meta", None)
                if not meta:
                    continue
                g_list = list(meta.get("gestures") or ([] if meta.get("gesture") is None else [meta.get("gesture")]))
                for g in g_list:
                    norm = g.lower()
                    self.assertNotIn(norm, seen_gestures, f"Gesto duplicato {g} in {attr_name} e {seen_gestures.get(norm)}")
                    seen_gestures[norm] = attr_name
                if attr_name.startswith("script_quickHud"):
                    hud_scripts.append(attr_name)

            self.assertNotIn("kb:alt+r", seen_gestures)
            self.assertEqual(len(hud_scripts), len(HUD_QUICK_TARGETS))
            expected_gestures = {
                "kb:control+shift+1",
                "kb:control+shift+2",
                "kb:control+shift+3",
                "kb:control+shift+4",
                "kb:control+shift+5",
                "kb:control+shift+6",
                "kb:control+shift+7",
                "kb:control+shift+8",
                "kb:control+shift+9",
                "kb:control+shift+0",
                "kb:control+shift+v",
                "kb:control+shift+y",
                "kb:control+shift+e",
                "kb:control+shift+o",
            }
            for eg in expected_gestures:
                self.assertIn(eg, seen_gestures)

    def test_all_direct_and_fallback_targets_work_without_alt_o_and_c06_lifecycle(self) -> None:
        raws = _mk_hud_raw_containers(adult=True)
        clock = _FakeClock(1000)
        snap_map = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        prov = _FakeProvider(snap_map, raw_containers=raws)
        exe = _FakeExecutor()
        sink = _FakeSink()
        logs: list[str] = []
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), on_log=logs.append, clock_ms=clock)
        ctrl.poll_once()

        # Verify each non-two-step target clicks its exact HUD widget with hud_mode=False
        direct_cases = [
            ("lifestyle", 101, "lifestyle_button", "character_lifestyle_window", "Stile di Vita"),
            ("house", 102, "house_button", "dynasty_house_view", "Casata e Dinastia"),
            ("faith", 103, "faith_button", "faith_window", "Fede"),
            ("culture", 104, "player_culture_button_tutorial_uses_this", "culture_window", "Cultura"),
            ("inventory", 105, "open_inventory_tutorial_uses_this", "inventory_view", "Inventario Manufatti"),
            ("activities", 201, "", "activity_list", "Elenco Attività"),
            ("primary_title", 106, "", "title_view_window", "Titolo Primario"),
            ("royal_court", 107, "royal_court_button_tutorial_uses_this", "royal_court_window", "Corte Reale"),
            ("travel", 108, "activity_travel_button", "travel_planner_window", "Pianifica Viaggio"),
            ("diarchy", 109, "open_diarchy_tutorial_uses_this", "diarchy_window", "Diarchia"),
            ("tax_jurisdiction", 202, "", "window_manage_tax_slots", "Gestione Esattorie"),
            ("ruler_objective", 203, "ruler_objective_button", "hud_ruler_objective", "Obiettivo del Sovrano"),
        ]
        for key, exp_id, exp_name, exp_screen, exp_title in direct_cases:
            exe.clicks.clear()
            sink.speeches.clear()
            logs.clear()
            prov.snapshot = snap_map
            ctrl.poll_once()
            self.assertTrue(ctrl.dispatch_action(f"open_hud_window:{key}"), f"Fallito dispatch {key}")
            self.assertFalse(ctrl.hud_mode)
            self.assertEqual(exe.clicks, [(exp_id, exp_name, False)], f"Click errato per {key}")
            self.assertIsNotNone(ctrl._pending)
            self.assertEqual(ctrl._pending.action_type, "hud_quick_open")

            # Intermediate tick with active_scr is None MUST NOT emit false "Confermato, finestra chiusa"
            clock.now += 150
            ctrl.poll_once()
            self.assertIsNotNone(ctrl._pending)
            self.assertFalse(any("finestra chiusa" in s[0].lower() for s in sink.speeches), f"Falso chiusa su {key}")

            # Target window opens -> C-06 confirms transition cleanly
            opened_scr = ScreenDialog(
                900 + exp_id,
                exp_screen,
                exp_title,
                False,
                (ScreenZone("main", "Contenuto", (WidgetNode(1, "ok", "CPdxGuiPushButton", WidgetKind.BUTTON, "Azione", client_point=ScreenPoint(100, 100)),)),),
            )
            prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(opened_scr,))
            clock.now += 150
            ctrl.poll_once()
            self.assertIsNone(ctrl._pending)
            self.assertTrue(any("C-06 confirmed screen transition" in m for m in logs))
            self.assertTrue(any(exp_title in s[0] for s in sink.speeches))

            # Check non-toggle already-active vs toggle close
            tgt = get_hud_quick_target(key)
            assert tgt is not None
            if not tgt.toggle_view:
                sink.speeches.clear()
                exe.clicks.clear()
                self.assertTrue(ctrl.dispatch_action(f"open_hud_window:{key}"))
                self.assertEqual(exe.clicks, [])
                self.assertIn("già aperta", sink.speeches[-1][0])

        # Child ruler fallback (lifestyle -> education_button) and house fallback (/renown/ and tehocratic_lowborn_button)
        child_raws = _mk_hud_raw_containers(adult=False)
        node_child, title_child = find_hud_quick_node("lifestyle", child_raws)
        self.assertIsNotNone(node_child)
        self.assertEqual(node_child.name, "education_button")
        self.assertEqual(title_child, "Focus ed Educazione")

        renown_only = (
            RawContainer(
                20,
                "hud_layer",
                "ingame_topbar",
                (
                    RawNode(
                        555,
                        "",
                        "CPdxGuiPushButton",
                        WidgetKind.BUTTON,
                        "",
                        interactive=True,
                        client_point=ScreenPoint(1300.0, 20.0),
                        path="/hud_layer/ingame_topbar/resources/tutorial_highlight_resources_bar/renown/CPdxGuiPushButton",
                    ),
                ),
            ),
        )
        node_ren, _ = find_hud_quick_node("house", renown_only)
        self.assertIsNotNone(node_ren)
        self.assertEqual(node_ren.widget_id, 555)

        theo_plus_renown = (
            RawContainer(
                10,
                "bottom",
                "bottom_bar",
                (
                    RawNode(
                        556,
                        "tehocratic_lowborn_button",
                        "CPdxGuiPushButton",
                        WidgetKind.BUTTON,
                        "",
                        interactive=True,
                        client_point=ScreenPoint(46.0, 920.0),
                        path="/bottom/bottom_bar/side_bottom_left_tabs/left_edge_buttons/tehocratic_lowborn_button",
                    ),
                ),
            ),
            renown_only[0],
        )
        node_theo, title_theo = find_hud_quick_node("house", theo_plus_renown)
        self.assertIsNotNone(node_theo)
        self.assertEqual(node_theo.widget_id, 556)
        self.assertEqual(title_theo, "Decisione Dinastia Teocratica")

        # Timeout test on hud_quick_open from free map AND from another open window
        prov.snapshot = snap_map
        prov.raw_containers = raws
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:faith"))
        self.assertIsNotNone(ctrl._pending)
        clock.now += 1600
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Impossibile aprire Fede", sink.speeches[-1][0])

        other_scr = ScreenDialog(
            777,
            "character_window",
            "Finestra Personaggio",
            False,
            (ScreenZone("main", "Sintesi", (WidgetNode(1, "x", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ok", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(other_scr,))
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:faith"))
        clock.now += 150
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)  # Did NOT false-confirm on character_window scoped_signature!
        clock.now += 1600
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Impossibile aprire Fede", sink.speeches[-1][0])

        # Same-screen title/dialog_id update while waiting for hud_quick_open MUST NOT false-confirm!
        other_scr2 = ScreenDialog(
            778,
            "character_window",
            "Finestra Personaggio Aggiornata",
            False,
            (ScreenZone("main", "Sintesi", (WidgetNode(1, "x", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ok", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(other_scr,))
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:faith"))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(other_scr2,))
        clock.now += 150
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)  # Still waiting for faith_window despite character_window title/dialog change!
        clock.now += 1600
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Impossibile aprire Fede", sink.speeches[-1][0])

        # Virtual view active (prev_key="") + background character_window MUST NOT false-confirm on character_window!
        prov.raw_containers = raws
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(other_scr,))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("toggle_map_radar"))
        self.assertEqual(ctrl._active_screen_key, "map_radar_panel")
        sink.speeches.clear()
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:faith"))
        self.assertEqual(ctrl._active_screen_key, "")
        self.assertEqual(ctrl._pending.before_open_keys, ("character_window",))
        clock.now += 150
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)  # Did NOT false-confirm on background character_window!
        self.assertFalse(any("C-06 confirmed screen transition" in m and "character_window" in m for m in logs))
        clock.now += 1600
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Impossibile aprire Fede", sink.speeches[-1][0])

        # Verify actual target faith_window arriving later still confirms cleanly after intermediate character_window tick
        self.assertTrue(ctrl.dispatch_action("toggle_map_radar"))
        self.assertEqual(ctrl._active_screen_key, "map_radar_panel")
        sink.speeches.clear()
        logs.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:faith"))
        clock.now += 150
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)
        faith_scr = ScreenDialog(
            779,
            "faith_window",
            "Fede",
            False,
            (ScreenZone("main", "Dottrine", (WidgetNode(1, "f", "CPdxGuiPushButton", WidgetKind.BUTTON, "Azione", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(other_scr, faith_scr))
        clock.now += 150
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertTrue(any("C-06 confirmed screen transition" in m and "faith_window" in m for m in logs))
        self.assertTrue(any("Fede" in s[0] for s in sink.speeches))

        # Theocratic lowborn fallback closes decisiondetail_view cleanly on second press
        prov.raw_containers = theo_plus_renown
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl.poll_once()
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:house"))
        self.assertEqual(exe.clicks, [(556, "tehocratic_lowborn_button", False)])
        dec_scr = ScreenDialog(
            557,
            "decisiondetail_view",
            "Dettaglio Decisione",
            False,
            (ScreenZone("main", "Azioni", (WidgetNode(1, "act", "CPdxGuiPushButton", WidgetKind.BUTTON, "Adotta", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(dec_scr,))
        clock.now += 100
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        exe.clicks.clear()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:house"))
        self.assertEqual(exe.clicks, [(556, "tehocratic_lowborn_button", False)])
        self.assertEqual(ctrl._pending.action_type, "hud_quick_close")
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        clock.now += 100
        ctrl.poll_once()
        self.assertIn("Confermato, finestra chiusa", sink.speeches[-1][0])

        # Background toggle_view behind character_window sets hud_quick_close and confirms when closed
        inv_bg_scr = ScreenDialog(
            905,
            "inventory_view",
            "Inventario Manufatti",
            False,
            (ScreenZone("main", "Oggetti", (WidgetNode(1, "spada", "CPdxGuiPushButton", WidgetKind.BUTTON, "Spada", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.raw_containers = raws
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(other_scr, inv_bg_scr))
        ctrl.poll_once()
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:inventory"))
        self.assertEqual(exe.clicks, [(105, "open_inventory_tutorial_uses_this", False)])
        self.assertIsNotNone(ctrl._pending)
        self.assertEqual(ctrl._pending.action_type, "hud_quick_close")
        self.assertEqual(ctrl._pending.screen_key, "inventory_view")
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(other_scr,))
        clock.now += 100
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)

        # Background toggle_view behind hud_panel (Alt+O) waits past intermediate tick and confirms close (never false-opens)
        hud_panel_scr = ScreenDialog(
            10,
            "hud_panel",
            "Pannello HUD e Outliner",
            True,
            (ScreenZone("main_tabs", "Schede Principali", (WidgetNode(105, "open_inventory_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "Inventario Manufatti", client_point=ScreenPoint(663.0, 1000.0)),)),),
        )
        ctrl._hud_mode = True
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_panel_scr, inv_bg_scr))
        ctrl.poll_once()
        exe.clicks.clear()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:inventory"))
        self.assertEqual(ctrl._pending.action_type, "hud_quick_close")
        # Intermediate tick before Win32 click lands: inv_bg_scr still open -> MUST NOT clear _pending or announce open!
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(inv_bg_scr,))
        clock.now += 80
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)
        self.assertFalse(any("Inventario Manufatti" in s[0] for s in sink.speeches))
        # Now inv_bg_scr closes -> confirms "Confermato, finestra chiusa"
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        clock.now += 80
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Confermato, finestra chiusa", sink.speeches[-1][0])

        # Child ruler (education_button) toggles character_focus_window closed on second Ctrl+Shift+1
        prov.raw_containers = child_raws
        focus_scr = ScreenDialog(
            1011,
            "character_focus_window",
            "Focus Personaggio",
            False,
            (ScreenZone("main", "Educazione", (WidgetNode(1, "edu", "CPdxGuiPushButton", WidgetKind.BUTTON, "Diplomazia", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(focus_scr,))
        ctrl.poll_once()
        exe.clicks.clear()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:lifestyle"))
        self.assertEqual(exe.clicks, [(101, "education_button", False)])
        self.assertEqual(ctrl._pending.action_type, "hud_quick_close")
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        clock.now += 100
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertIn("Confermato, finestra chiusa", sink.speeches[-1][0])

        # Launching HUD shortcut from virtual mode (e.g. map_radar_mode) preserves _pending and avoids virtual _screen_history
        prov.raw_containers = raws
        prov.snapshot = snap_map
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("toggle_map_radar"))
        self.assertEqual(ctrl.active_screen_key, "map_radar_panel")
        ctrl._screen_history.clear()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:culture"))
        self.assertFalse(ctrl._map_radar_mode)
        self.assertEqual(ctrl.active_screen_key, "")
        self.assertIsNotNone(ctrl._pending)
        clock.now += 150
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)  # Survives intermediate active_scr is None tick
        cult_scr = ScreenDialog(
            999,
            "culture_window",
            "Cultura",
            False,
            (ScreenZone("main", "Pilastri", (WidgetNode(1, "p", "CPdxGuiPushButton", WidgetKind.BUTTON, "Pilastro", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(cult_scr,))
        clock.now += 150
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertNotIn("map_radar_panel", ctrl._screen_history)

    def test_hud_ruler_objective_visibility_and_two_step_extra_menu_and_guards(self) -> None:
        # 1. hud_ruler_objective is exposed in snap.screens when open and closed on second Control+Shift+O
        raw_obj_open = _mk_hud_raw_containers(ruler_obj_open=True)
        screens, _, _ = classify_containers(raw_obj_open, include_labels=False, hud_mode=False)
        obj_scr = next((s for s in screens if s.screen_key == "hud_ruler_objective"), None)
        self.assertIsNotNone(obj_scr)
        assert obj_scr is not None
        self.assertEqual(obj_scr.title, "Obiettivo del Sovrano")

        clock = _FakeClock(2000)
        prov = _FakeProvider(
            UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=screens),
            raw_containers=raw_obj_open,
        )
        exe = _FakeExecutor()
        sink = _FakeSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=clock)
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:ruler_objective"))
        self.assertEqual(exe.clicks, [(402, "button_close", False)])
        self.assertEqual(ctrl._pending.action_type, "hud_quick_close")
        prov.raw_containers = _mk_hud_raw_containers(ruler_obj_open=False)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        clock.now += 100
        ctrl.poll_once()
        self.assertIn("Confermato, finestra chiusa", sink.speeches[-1][0])

        # 2. Two-step extra menu for lineage (Ctrl+Shift+9) and music_player (Ctrl+Shift+0) + retry + cancellation
        prov.raw_containers = _mk_hud_raw_containers(extra_open=False)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl.poll_once()
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:lineage"))
        self.assertEqual(exe.clicks, [(301, "button_hud_extra_buttons", False)])
        self.assertEqual(len(exe.scheduled), 1)
        # First scheduled attempt while still closed -> schedules 1 retry
        self.assertTrue(exe.run_next_scheduled())
        self.assertEqual(len(exe.scheduled), 1)
        # Now extra menu is expanded -> second step clicks legacy_button
        prov.raw_containers = _mk_hud_raw_containers(extra_open=True)
        self.assertTrue(exe.run_next_scheduled())
        self.assertEqual(exe.clicks[-1], (302, "legacy_button", False))

        # Test sequence invalidation (Escape / Help / overlay toggle cancels pending step 2, and modal arrival aborts step 2)
        prov.raw_containers = _mk_hud_raw_containers(extra_open=False)
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:music_player"))
        ctrl.dispatch_action("back")  # Escape during 140ms wait
        prov.raw_containers = _mk_hud_raw_containers(extra_open=True)
        self.assertTrue(exe.run_next_scheduled())
        self.assertEqual(len(exe.clicks), 1)  # Stale step 2 aborted cleanly!

        prov.raw_containers = _mk_hud_raw_containers(extra_open=False)
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:music_player"))
        modal_during_wait = ScreenDialog(
            89,
            "character_event",
            "Evento Improvviso",
            True,
            (ScreenZone("main", "Scelte", (WidgetNode(1, "opt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ok", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(modal_during_wait,))
        prov.raw_containers = _mk_hud_raw_containers(extra_open=True)
        self.assertTrue(exe.run_next_scheduled())
        self.assertEqual(len(exe.clicks), 1)  # Modal arrival aborted step 2 without clicking!

        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        prov.raw_containers = _mk_hud_raw_containers(extra_open=False)
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:music_player"))
        ctrl.toggle_enabled()  # disable
        ctrl.toggle_enabled()  # re-enable
        prov.raw_containers = _mk_hud_raw_containers(extra_open=True)
        self.assertTrue(exe.run_next_scheduled())
        self.assertEqual(len(exe.clicks), 1)  # ONLY expander was clicked, stale step2 ignored!

        # 3. Missing conditional announces fail-operational message
        prov.raw_containers = (RawContainer(10, "bottom", "bottom_bar", ()),)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:travel"))
        self.assertIn("Nessun viaggio in corso", sink.speeches[-1][0])

        # 4. Blocking modal, edit mode, and outside-game guards
        modal_scr = ScreenDialog(
            88,
            "character_event",
            "Evento Reale",
            True,
            (ScreenZone("main", "Scelte", (WidgetNode(1, "opt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ok", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(modal_scr,))
        prov.raw_containers = _mk_hud_raw_containers()
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:faith"))
        self.assertIn("Chiudi prima la finestra modale attiva", sink.speeches[-1][0])

        ctrl._editing_mode = True
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:faith"))
        self.assertIn("Esci prima dal campo testo", sink.speeches[-1][0])
        ctrl._editing_mode = False

        menu_scr = ScreenDialog(
            1,
            "mainmenu_panel_bottom",
            "Menu Principale",
            False,
            (ScreenZone("main", "Menu", (WidgetNode(1, "new_game_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Nuova Partita", client_point=ScreenPoint(100, 100)),)),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(menu_scr,))
        prov.raw_containers = ()
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("open_hud_window:lifestyle"))
        self.assertIn("solo in partita attiva", sink.speeches[-1][0])

    def test_labels_help_catalog_manual_hygiene_and_ast_purity(self) -> None:
        # Fallback & classifier updates
        self.assertEqual(resolve_path_fallback("/hud_layer/ingame_topbar/main_tabs/tab_activities/CPdxGuiPushButton"), "Attività")
        self.assertNotIn("Alt+A", dict(PATH_FRAGMENT_FALLBACKS)["tab_activities"])
        self.assertEqual(resolve_path_fallback("/bottom/bottom_bar/bottom_left_bar/CPdxGuiWidget/CPdxGuiButtonGroup"), "Titolo Primario del Sovrano")
        self.assertEqual(resolve_path_fallback("/hud_layer/ingame_topbar/main_tabs/tab_tax_jurisdiction/CPdxGuiPushButton"), "Gestione Esattorie")
        self.assertEqual(resolve_path_fallback("/hud_layer/ingame_topbar/resources/spendables/tutorial_highlight_resources_bar/treasury/CPdxGuiPushButton"), "Bilancio Tesoreria")
        self.assertEqual(resolve_fallback_label("voting_session_item"), "Sessione di Votazione")
        self.assertEqual(resolve_fallback_label("struggle_banner_tutorial_uses_this"), "Conflitto Storico")
        self.assertEqual(resolve_fallback_label("dynastic_cycle_highlight"), "Ciclo Dinastico")
        self.assertEqual(resolve_fallback_label("legacy_button"), "Discendenza")
        self.assertEqual(resolve_fallback_label("toggle_music_player_button"), "Lettore Musicale")

        _, _, _ = classify_containers(_mk_hud_raw_containers(), include_labels=False, hud_mode=False)
        hud_screens, _, _ = classify_containers(_mk_hud_raw_containers(), include_labels=False, hud_mode=True)
        hud_dlg = next((s for s in hud_screens if s.screen_key == "hud_panel"), None)
        self.assertIsNotNone(hud_dlg)
        assert hud_dlg is not None
        ruler_zone = next(z for z in hud_dlg.zones if z.key == "ruler_and_map")
        self.assertTrue(any(w.label == "Titolo Primario del Sovrano" for w in ruler_zone.items))
        alerts_zone = next(z for z in hud_dlg.zones if z.key == "alerts_and_wars")
        self.assertTrue(any(w.name == "open_diarchy_tutorial_uses_this" for w in alerts_zone.items))
        main_tabs_zone = next(z for z in hud_dlg.zones if z.key == "main_tabs")
        self.assertTrue(any(w.label == "Attività" for w in main_tabs_zone.items))
        self.assertTrue(any(w.label == "Gestione Esattorie" for w in main_tabs_zone.items))

        # Map radar shortcuts updated to NVDA+Shift+R
        radar = build_map_radar_dialog((), 1920, 1080)
        self.assertIn("NVDA più Shift più R", " ".join(radar.active_shortcuts))
        self.assertNotIn("Alt più R", " ".join(radar.active_shortcuts))

        # Help catalog & context help parity
        cats = build_global_help_categories()
        self.assertEqual(len(cats), 6)
        cat_text = "\n".join(e.format_speech() for c in cats for e in c.entries)
        self.assertNotIn("Alt più R per", cat_text)
        self.assertIn("Control più Shift più 1 fino a 5", cat_text)
        self.assertIn("Control più Shift più 6 fino a 0", cat_text)
        self.assertIn("Control più Shift più V, Y, E, O", cat_text)
        self.assertIn("Fede (Alt+R)", cat_text)

        summary = format_global_help_summary(cats)
        self.assertIn("NVDA più Shift più R per Radar", summary)
        self.assertIn("Control più Shift più 1..0", summary)

        _, ctx_entries = build_context_help_entries(None)
        ctx_joined = "\n".join(e.format_speech() for e in ctx_entries)
        self.assertIn("NVDA più Shift più R", ctx_joined)
        self.assertIn("Control più Shift più 1..0", ctx_joined)
        self.assertIn("Control più Shift più V, Y, E, O", ctx_joined)
        self.assertIn("Fede (Alt+R)", ctx_joined)
        self.assertNotIn("Alt più R: Apre il Radar", ctx_joined)

        # AST purity of hud_quick_actions.py
        tree = ast.parse((ADDON_ROOT / "appModules" / "ck3_core" / "hud_quick_actions.py").read_text(encoding="utf-8"))
        forbidden = {"ctypes", "wx", "api", "gui", "ui", "speech", "appModuleHandler", "scriptHandler", "logHandler"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for n in node.names:
                    self.assertNotIn(n.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)

        # Manual updates & UTF-8 no BOM + CRLF check on touched artifacts
        m04 = (MANUAL_DIR / "04_guerra_tattica_armate_e_radar_mappa.md").read_text(encoding="utf-8")
        m05 = (MANUAL_DIR / "05_hud_cronologia_messaggi_e_finestre_di_gioco.md").read_text(encoding="utf-8")
        self.assertIn("NVDA + Shift + R", m04)
        self.assertIn("Control + Shift + 1", m05)
        self.assertIn("Control + Shift + V / Y / E / O", m05)
        self.assertIn("Alt + R", m05)

        py_and_docs = [
            ADDON_ROOT / "appModules" / "ck3.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "hud_quick_actions.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "screen_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "gameplay_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "help_catalog.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "controller.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "action_executor.py",
            ROOT / "CHANGELOG.md",
            (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager") / "docs" / "piani" / "completati" / "ROADMAP_GENERALE_CK3_NEXTGEN.md",
            Path(__file__),
        ]
        for p in py_and_docs:
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM presente in {p}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Solo LF presente in {p}")
        for md in (ROOT / "CHANGELOG.md", (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager") / "docs" / "piani" / "completati" / "ROADMAP_GENERALE_CK3_NEXTGEN.md"):
            txt = md.read_text(encoding="utf-8")
            self.assertNotIn("->", txt, f"Freccia ASCII in {md}")
            self.assertNotIn("→", txt, f"Freccia Unicode in {md}")
            self.assertFalse(re.search(r"^\s*\|.+\|\s*$", txt, flags=re.MULTILINE), f"Tabella 2D in {md}")

    def test_hud_layer_isolation_and_closed_outliner_parity(self) -> None:
        landless_filter = RawContainer(
            401,
            "bottom",
            "window_landless_ruler_filter",
            (
                RawNode(
                    4011,
                    "close_button",
                    "CPdxGuiPushButton",
                    WidgetKind.BUTTON,
                    "Chiudi",
                    interactive=True,
                    client_point=ScreenPoint(500.0, 400.0),
                    path="/bottom/window_landless_ruler_filter/close_button",
                ),
            ),
        )
        trade_good = RawContainer(
            402,
            "hud_layer",
            "window_trade_good",
            (
                RawNode(
                    4021,
                    "close_button",
                    "CPdxGuiPushButton",
                    WidgetKind.BUTTON,
                    "Chiudi",
                    interactive=True,
                    client_point=ScreenPoint(600.0, 400.0),
                    path="/hud_layer/window_trade_good/close_button",
                ),
            ),
        )
        screens_filter, _, _ = classify_containers((landless_filter,), include_labels=False, hud_mode=False)
        self.assertTrue(any(s.screen_key == "window_landless_ruler_filter" for s in screens_filter))
        self.assertFalse(has_in_game_hud((landless_filter,)))

        screens_trade, _, _ = classify_containers((trade_good,), include_labels=False, hud_mode=False)
        self.assertTrue(any(s.screen_key == "window_trade_good" for s in screens_trade))

        # Closed Outliner: topbar contains outliner_button, build_queue_button_tutorial_uses_this,
        # and ruler_objective_button, without outliner_window or build_queue_window containers.
        topbar_closed = RawContainer(
            501,
            "hud_layer",
            "ingame_topbar",
            (
                RawNode(
                    5011,
                    "outliner_button",
                    "CPdxGuiPushButton",
                    WidgetKind.BUTTON,
                    "Outliner",
                    interactive=True,
                    client_point=ScreenPoint(1880.0, 120.0),
                    path="/hud_layer/ingame_topbar/outliner_button",
                ),
                RawNode(
                    5012,
                    "build_queue_button_tutorial_uses_this",
                    "CPdxGuiPushButton",
                    WidgetKind.BUTTON,
                    "Coda costruzioni",
                    interactive=True,
                    client_point=ScreenPoint(1880.0, 160.0),
                    path="/hud_layer/ingame_topbar/build_queue_button_tutorial_uses_this",
                ),
                RawNode(
                    5013,
                    "ruler_objective_button",
                    "CPdxGuiPushButton",
                    WidgetKind.BUTTON,
                    "Obiettivo",
                    interactive=True,
                    client_point=ScreenPoint(1880.0, 200.0),
                    path="/hud_layer/ingame_topbar/ruler_objective_button",
                ),
            ),
        )
        hud_only_screens, _, _ = classify_containers((topbar_closed,), include_labels=False, hud_mode=True)
        hud_dlg = next(s for s in hud_only_screens if s.screen_key == "hud_panel")
        self.assertFalse(any(z.key == "outliner" for z in hud_dlg.zones))
        res_zone = next(z for z in hud_dlg.zones if z.key == "time_and_controls")
        self.assertTrue(any(w.name == "outliner_button" for w in res_zone.items))

        sink = _FakeSink()
        exec_ = _FakeExecutor()
        prov = _FakeProvider(
            UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=hud_only_screens),
            raw_containers=(topbar_closed,),
        )
        ctrl = AccessibilityController(prov, exec_, SpeechPipeline(sink), clock_ms=_FakeClock())
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("toggle_outliner_focus"))
        self.assertIn("Outliner chiuso, premi Q per aprirlo", sink.speeches[-1][0])


if __name__ == "__main__":
    unittest.main()
