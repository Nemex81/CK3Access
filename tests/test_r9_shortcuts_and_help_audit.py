# -*- coding: UTF-8 -*-
"""Lotto R9 tests: complete shortcut audit, editing/modal/suspended guards, 100% help coverage, and manuals."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = ROOT / "addon"
DOC_IT = ADDON_ROOT / "doc" / "it" / "readme.html"
DOC_EN = ADDON_ROOT / "doc" / "en" / "readme.html"
MANUAL_DIR = ROOT / "docs" / "manuale_utente"

if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import (  # noqa: E402
    _CATEGORY_SPEC,
    _COA_HERALDIC_SCREEN_KEYS,
    _MODAL_EVENT_KEYS,
    _WINDOW_FAMILY_TIPS,
    build_context_help_entries,
    build_global_help_categories,
    format_global_help_summary,
)
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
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
from appModules.ck3_core.notifications_catalog import NATIVE_ALT_F_SCREEN_KEYS  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.tactical_map import TacticalWorldSnapshot  # noqa: E402
from appModules.ck3_core.window_catalog import SCREEN_TITLES  # noqa: E402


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


class _FakeProvider:
    def __init__(self, snapshot: UISnapshot, raw_containers: tuple[RawContainer, ...] = ()) -> None:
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
    def click_widget(self, node: WidgetNode, *, right_click: bool = False, pre_hover: bool = False, hover_wait_s: float = 0.0) -> bool:
        return True

    def click_screen_center(self, *, right_click: bool = False) -> bool:
        return True

    def defocus_widget(self, node: WidgetNode) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        return True

    def park_cursor(self, force: bool = False) -> bool:
        return True


class _FakeWorldReader:
    def read_camera_province(self):
        return None

    def read_game_clock(self):
        return ("15 settembre 1066", True, 3)

    def read_native_message_feed(self):
        return None

    def read_tactical_world(self, max_armies: int = 128) -> TacticalWorldSnapshot:
        return TacticalWorldSnapshot(in_game=True, date_text="15 settembre 1066", is_paused=True, game_speed=3)


class _FakeGesture:
    def __init__(self, display_name: str = "kb:test") -> None:
        self.displayName = display_name
        self.modifierNames: tuple[str, ...] = ()
        self.sent = 0

    def send(self) -> None:
        self.sent += 1


def _import_ck3_with_stubs():
    stub_mods: dict[str, object] = {}
    for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler"):
        stub_mods[mn] = types.ModuleType(mn)
    stub_mods["api"].getForegroundObject = lambda: None
    stub_mods["appModuleHandler"].AppModule = object
    stub_mods["NVDAObjects"].NVDAObject = object
    stub_mods["logHandler"].log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)

    def _capture_script(**kw):
        def _dec(fn):
            fn._gesture_meta = kw
            return fn

        return _dec

    stub_mods["scriptHandler"].script = _capture_script
    return stub_mods


class R9ShortcutsAndHelpAuditTests(unittest.TestCase):
    def test_r91_ck3_script_gestures_exact_and_duplicate_free(self) -> None:
        ck3_src = (ADDON_ROOT / "appModules" / "ck3.py").read_text(encoding="utf-8")
        tree = ast.parse(ck3_src)
        all_gestures: list[str] = []
        script_count = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("script_"):
                script_count += 1
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call):
                        for kw in dec.keywords:
                            if kw.arg == "gesture":
                                all_gestures.append(ast.literal_eval(kw.value))
                            elif kw.arg == "gestures":
                                all_gestures.extend(ast.literal_eval(kw.value))
        self.assertEqual(script_count, 79)
        self.assertEqual(len(all_gestures), 141)
        self.assertEqual(len(set(all_gestures)), 141)

    def test_r91_auxiliary_dialogs_and_backspace_guards(self) -> None:
        stubs = _import_ck3_with_stubs()
        with patch.dict(sys.modules, stubs):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            fake_app = ck3_mod.AppModule.__new__(ck3_mod.AppModule)
            sink = _FakeSink()
            snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
            ctrl = AccessibilityController(_FakeProvider(snap), _FakeExecutor(), SpeechPipeline(sink))
            ctrl.poll_once()
            fake_app._controller = ctrl
            fake_app._executor = _FakeExecutor()
            fake_app._speech = ctrl._speech
            fake_app._diag_note_dlg = None
            fake_app._quick_nav_dlg = None
            fake_app._atlas_dlg = None
            fake_app._close_auxiliary_dialogs = lambda except_attr="": None

            # 1) Backspace fast-passthrough when help is closed -> zero command spam in diagnostics
            g_bs = _FakeGesture("kb:backspace")
            before_cmds = len(ctrl._diagnostics.recent_commands())
            fake_app.script_helpBack(g_bs)
            self.assertEqual(g_bs.sent, 1)
            self.assertEqual(len(ctrl._diagnostics.recent_commands()), before_cmds)

            # Backspace inside help overlay goes through dispatch_action -> navigates back cleanly
            ctrl.dispatch_action("toggle_help_catalog")
            ctrl.dispatch_action("activate")
            self.assertEqual(ctrl._help_session.mode, "catalog_items")
            g_bs2 = _FakeGesture("kb:backspace")
            fake_app.script_helpBack(g_bs2)
            self.assertEqual(g_bs2.sent, 0)
            self.assertEqual(ctrl._help_session.mode, "catalog_categories")

            # 2) QuickNav, Atlas, DiagNote respect open help overlay (do NOT silently discard help)
            for fn_name in ("script_openQuickNavigator", "script_openAtlasExplorer", "script_addDiagnosticNote"):
                g = _FakeGesture(fn_name)
                sink.speeches.clear()
                getattr(fake_app, fn_name)(g)
                self.assertEqual(g.sent, 0)
                self.assertTrue(ctrl.help_overlay_open)
                self.assertIn("Guida comandi aperta", sink.speeches[-1][0])
            ctrl.dispatch_action("back")
            self.assertFalse(ctrl.help_overlay_open)

            # 3) Respect editing_mode
            ctrl._editing_mode = True
            for fn_name in ("script_openQuickNavigator", "script_openAtlasExplorer", "script_addDiagnosticNote"):
                g = _FakeGesture(fn_name)
                sink.speeches.clear()
                getattr(fake_app, fn_name)(g)
                self.assertEqual(g.sent, 0)
                self.assertIn("Esci prima dal campo testo", sink.speeches[-1][0])
            ctrl._editing_mode = False

            # 4) Passthrough cleanly when suspended (enabled=False)
            ctrl.toggle_enabled()
            self.assertFalse(ctrl.enabled)
            for fn_name in ("script_openQuickNavigator", "script_openAtlasExplorer", "script_addDiagnosticNote", "script_helpBack"):
                g = _FakeGesture(fn_name)
                getattr(fake_app, fn_name)(g)
                self.assertEqual(g.sent, 1, f"{fn_name} non ha fatto passthrough da sospeso")

    def test_r91_controller_editing_mode_modal_and_fresh_alt_f_guards(self) -> None:
        hud_btn = WidgetNode(1, "btn_hud", "CPdxGuiPushButton", WidgetKind.BUTTON, "Consiglio", client_point=ScreenPoint(10, 10))
        hud_scr = ScreenDialog(
            10,
            "hud_panel",
            "HUD",
            False,
            (ScreenZone("outliner", "Outliner", (hud_btn,)),),
        )
        feed_msg = WidgetNode(2, "feed_msg_0", "CPdxGuiText", WidgetKind.LABEL, "Messaggio di prova", zone_key="messages_and_toasts")
        modal_scr = ScreenDialog(
            20,
            "character_event",
            "Evento Reale",
            True,
            (ScreenZone("main", "Testo e Opzioni Evento", (WidgetNode(3, "opt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Va bene", client_point=ScreenPoint(100, 100)),)),),
        )
        realm_scr = ScreenDialog(
            30,
            "my_realm_window",
            "Il Mio Reame",
            False,
            (ScreenZone("main", "Dominio", (WidgetNode(4, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Contea", client_point=ScreenPoint(100, 100)),)),),
        )

        sink = _FakeSink()
        prov = _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(realm_scr, hud_scr)))
        ctrl = AccessibilityController(prov, _FakeExecutor(), SpeechPipeline(sink), map_atlas=MapAtlas(), world_reader=_FakeWorldReader())
        ctrl.poll_once()

        # 1) editing_mode blocks overlays, quick actions, map clicks, summary/shortcuts, labels and passes left/right arrows
        ctrl._editing_mode = True
        blocked_actions = (
            "toggle_labels",
            "toggle_live_feed_speech",
            "park_cursor",
            "toggle_map_explorer",
            "toggle_hud_mode",
            "toggle_map_radar",
            "toggle_tactical_war",
            "toggle_feed_mode",
            "toggle_outliner_focus",
            "open_hud_window:faith",
            "open_notifications_category:priorities",
            "click_map_center",
            "right_click_map_center",
            "announce_camera_province",
            "read_summary",
            "read_shortcuts",
        )
        for act in blocked_actions:
            sink.speeches.clear()
            self.assertTrue(ctrl.dispatch_action(act), f"{act} doveva essere bloccato in editing_mode")
            self.assertIn("Esci prima dal campo testo", sink.speeches[-1][0], f"{act} senza annuncio esplicito in editing_mode")
            self.assertFalse(ctrl._hud_mode)
            self.assertFalse(ctrl._map_explorer_active)
            self.assertFalse(ctrl._map_radar_mode)
            self.assertFalse(ctrl._tactical_war_mode)
            self.assertFalse(ctrl._feed_mode)

        ctrl._feed_mode = True
        self.assertFalse(ctrl.dispatch_action("left_item"))
        self.assertFalse(ctrl.dispatch_action("right_item"))
        ctrl._feed_mode = False
        ctrl._editing_mode = False

        # 2) Modal blocks _toggle_hud_mode, _toggle_outliner_focus, _toggle_map_explorer
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(modal_scr, hud_scr))
        ctrl.poll_once()
        for act in ("toggle_hud_mode", "toggle_outliner_focus", "toggle_map_explorer"):
            sink.speeches.clear()
            self.assertTrue(ctrl.dispatch_action(act))
            self.assertIn("Chiudi prima la finestra modale attiva", sink.speeches[-1][0])
            self.assertFalse(ctrl._hud_mode)
            self.assertFalse(ctrl._map_explorer_active)

        # 3) _toggle_feed_mode(from_alt_f=True) reads live snapshot even if _last_snapshot still showed map/other screen
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl.poll_once()
        # Simulate user opening army_window just before the 150ms poll_once runs
        army_scr = ScreenDialog(
            40,
            "army_window",
            "Armata",
            False,
            (ScreenZone("main", "Ordini", ()),),
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(army_scr,))
        self.assertFalse(ctrl.dispatch_action("toggle_feed_mode", char="alt"))
        self.assertFalse(ctrl._feed_mode)

    def test_r93_window_tips_100_percent_modal_and_dynamic_context_help(self) -> None:
        missing = sorted(set(SCREEN_TITLES) - set(_WINDOW_FAMILY_TIPS))
        self.assertEqual(missing, [], f"Mancano chiavi in _WINDOW_FAMILY_TIPS: {missing}")
        self.assertEqual(len(set(SCREEN_TITLES) & set(_WINDOW_FAMILY_TIPS)), len(SCREEN_TITLES))
        self.assertIn("activity_event", _MODAL_EVENT_KEYS)

        # Verify all _CATEGORY_SPEC and global summary completeness
        cats = build_global_help_categories()
        self.assertEqual(len(cats), 6)
        cat_joined = "\n".join(e.format_speech() for c in cats for e in c.entries)
        summary = format_global_help_summary(cats)
        for token in ("Backspace", "Shift+F2", "Alt più F oppure NVDA più Shift più F", "Control più Alt più Pagina Su", "Control più Shift più 8", "NVDA più Shift più K", "Alt più Shift più L"):
            self.assertIn(token, cat_joined)
        self.assertIn("Backspace", summary)
        self.assertIn("Shift più F2", summary)

        # Dynamic NVDA+Shift+F tip on all 8 NATIVE_ALT_F_SCREEN_KEYS screens
        for sk in sorted(NATIVE_ALT_F_SCREEN_KEYS):
            scr = ScreenDialog(1, sk, SCREEN_TITLES.get(sk, sk), False, (ScreenZone("main", "Corpo", ()),))
            _, entries = build_context_help_entries(scr)
            joined = "\n".join(e.format_speech() for e in entries)
            self.assertIn("NVDA più Shift più F", joined, f"Manca avviso NVDA+Shift+F su {sk}")

        # Dynamic CoA heraldic tip on all _COA_HERALDIC_SCREEN_KEYS
        for sk in sorted(_COA_HERALDIC_SCREEN_KEYS):
            scr = ScreenDialog(2, sk, SCREEN_TITLES.get(sk, sk), False, (ScreenZone("main", "Corpo", ()),))
            _, entries = build_context_help_entries(scr)
            joined = "\n".join(e.format_speech() for e in entries)
            self.assertIn("composizione araldica", joined.lower(), f"Manca araldica NVDA+D su {sk}")

        # military_window mentions Control+1..3 just like military_view
        mil_scr = ScreenDialog(3, "military_window", "Militare", False, (ScreenZone("main", "Corpo", ()),))
        _, mil_entries = build_context_help_entries(mil_scr)
        self.assertIn("Control più 1..3", "\n".join(e.format_speech() for e in mil_entries))

        # Generic stepper outside game_rules must not say "della regola selezionata"
        stepper_scr = ScreenDialog(
            4,
            "knight_view",
            "Cavalieri",
            False,
            (ScreenZone("main", "Soglie", (WidgetNode(1, "perm", "CPdxGuiWidget", WidgetKind.BUTTON, "Soglia", prev_point=ScreenPoint(10, 10)),)),),
        )
        _, st_entries = build_context_help_entries(stepper_scr)
        st_joined = "\n".join(e.format_speech() for e in st_entries)
        self.assertIn("dell'opzione o regola selezionata", st_joined)

        # All 5 virtual modes covered richly
        for flag in ("tactical_war_mode", "map_radar_mode", "feed_mode", "map_explorer_active", "hud_mode"):
            _, v_entries = build_context_help_entries(None, **{flag: True})
            v_joined = "\n".join(e.format_speech() for e in v_entries)
            self.assertGreaterEqual(len(v_entries), 8, f"Poche voci in {flag}")
            self.assertIn("NVDA più Tab", v_joined)

    def test_r94_readmes_and_manuals_updated_to_190_and_1212(self) -> None:
        for html_path in (DOC_IT, DOC_EN):
            raw = html_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM presente in {html_path}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Solo LF presente in {html_path}")
            txt = raw.decode("utf-8")
            self.assertIn("1.9.3", txt)
            self.assertIn("1.21.2", txt)
            self.assertIn("Alt+Shift+B", txt)
            self.assertIn("Control+Shift+W", txt)
            self.assertIn("NVDA+Shift+K", txt)
            self.assertIn("Alt+Shift+L", txt)
            self.assertNotIn("Alt+Shift+A", txt)
            self.assertIn("Control+Alt+Pagina Su" if html_path == DOC_IT else "Control+Alt+PageUp", txt)
            self.assertIn("Control+Shift+V", txt)
            self.assertNotIn("1.8.0", txt)
            self.assertNotIn("1.21.1.1", txt)

        m00 = (MANUAL_DIR / "00_indice_generale_e_primi_passi.md").read_text(encoding="utf-8")
        m05 = (MANUAL_DIR / "05_hud_cronologia_messaggi_e_finestre_di_gioco.md").read_text(encoding="utf-8")
        m06 = (MANUAL_DIR / "06_diagnostica_servizio_e_risoluzione_problemi.md").read_text(encoding="utf-8")
        self.assertIn("1.21.2 Florin", m00)
        self.assertNotIn("1.21.1.1", m00)
        self.assertIn("1.21.2", m05)
        self.assertNotIn("1.21.1.1", m05)
        self.assertIn("NVDA + Shift + K", m06)
        self.assertIn("Alt + Shift + L", m06)


if __name__ == "__main__":
    unittest.main()
