# -*- coding: UTF-8 -*-
"""Unit & hygiene tests for v1.7.0 vocal Help Catalog, Context Help, and User Manual."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
ADDON_ROOT = ROOT / "addon"
MANUAL_DIR = ROOT / "docs" / "manuale_utente"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import (  # noqa: E402
    HelpOverlaySession,
    build_context_help_entries,
    build_global_help_categories,
)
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
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.tactical_map import (  # noqa: E402
    ArmySnapshot,
    CombatSnapshot,
    SiegeSnapshot,
    TacticalWorldSnapshot,
)


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []

    def speak(self, text: str, *, interrupt: bool = True) -> None:
        self.speeches.append((text, interrupt))

    def silence(self) -> None:
        pass

    def play_earcon(self, name: str) -> None:
        pass

    def tone(self, hz: float, duration_ms: int, volume: float = 0.7) -> None:
        pass


class _FakeProvider:
    def __init__(self, snapshot: UISnapshot) -> None:
        self.snapshot = snapshot

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snapshot

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""


class _FakeExecutor:
    def click_widget(self, node: WidgetNode, *, right_click: bool = False, pre_hover: bool = False, hover_wait_s: float = 0.0) -> bool:
        return True

    def hover_for_tooltip(self, node: WidgetNode, *, read_tip_fn, read_stale_fn=None, seq_fn=None, expected_seq=None, on_done=None, wait_s=0.22) -> None:
        pass

    def focus_and_activate_editbox(self, node: WidgetNode, *, on_done=None) -> None:
        if on_done is not None:
            on_done(True)

    def scroll_widget(self, node: WidgetNode, steps: int, *, horizontal: bool = False, on_done=None) -> bool:
        return True

    def click_point(self, client_pt: ScreenPoint, *, right_click: bool = False) -> bool:
        return True

    def lobby_select_from_find_title(self, title_node: WidgetNode, close_btn: WidgetNode | None = None) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        return True


class _FakeWorldReader:
    def read_camera_province(self):
        return None

    def read_game_clock(self):
        return ("15 settembre 1066", True, 3)

    def read_native_message_feed(self):
        return None

    def read_tactical_world(self, max_armies: int = 128) -> TacticalWorldSnapshot:
        return TacticalWorldSnapshot(
            in_game=True,
            date_text="15 settembre 1066",
            is_paused=True,
            game_speed=3,
            armies=(ArmySnapshot(1, 0x101, "Armata 1", 1000, 1, True, False, 10, "b_roma"),),
            sieges=(SiegeSnapshot(2, 10, "b_roma", progress_pct=45, is_assaulting=False),),
            combats=(CombatSnapshot(3, 10, "b_roma", attacker_men=1000, defender_men=700, is_pursuit=False),),
        )

    def invalidate_cache(self) -> None:
        pass

    def close(self) -> None:
        pass


class TestV170HelpCatalogContextAndManual(unittest.TestCase):
    def test_categorized_help_overlay_two_level_navigation_and_safe_escape(self) -> None:
        cats = build_global_help_categories()
        self.assertEqual(len(cats), 6)
        for cat in cats:
            self.assertGreaterEqual(len(cat.entries), 5)

        modal_scr = ScreenDialog(
            99,
            "character_event",
            "Evento Reale",
            True,
            (ScreenZone("main", "Scelte", (WidgetNode(1, "opt_a", "CPdxGuiPushButton", WidgetKind.BUTTON, "Accetta", client_point=ScreenPoint(10, 10)),)),),
        )
        prov = _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(modal_scr,)))
        sink = _FakeSink()
        ctrl = AccessibilityController(prov, _FakeExecutor(), SpeechPipeline(sink), map_atlas=MapAtlas())
        ctrl.poll_once()
        sink.speeches.clear()

        # Open categorized catalog (even over blocking modal) -> SkyrimAccess format with total + count
        self.assertTrue(ctrl.dispatch_action("toggle_help_catalog"))
        self.assertTrue(ctrl._help_session.is_open)
        self.assertEqual(ctrl._help_session.mode, "catalog_categories")
        open_msg = sink.speeches[-1][0]
        self.assertIn("6 categorie", open_msg)
        self.assertIn(f"1 di 6: {cats[0].title}, {len(cats[0].entries)} comandi", open_msg)

        # Arrows move between categories announcing command count; Backspace stays passthrough-blocked at root
        self.assertTrue(ctrl.dispatch_action("next_item"))
        self.assertIn(f"2 di 6: {cats[1].title}, {len(cats[1].entries)} comandi", sink.speeches[-1][0])
        self.assertTrue(ctrl.dispatch_action("help_back"))
        self.assertEqual(ctrl._help_session.mode, "catalog_categories")
        self.assertIn("Premi Escape per chiudere la guida", sink.speeches[-1][0])

        # Enter/Right opens category 2 -> arrows read items -> Backspace preserves category index 2
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(ctrl._help_session.mode, "catalog_items")
        self.assertIn(f"{cats[1].title}, {len(cats[1].entries)} comandi", sink.speeches[-1][0])
        self.assertTrue(ctrl.dispatch_action("next_item"))
        self.assertIn(f"2 di {len(cats[1].entries)}", sink.speeches[-1][0])
        self.assertTrue(ctrl.dispatch_action("help_back"))
        self.assertEqual(ctrl._help_session.mode, "catalog_categories")
        self.assertIn(f"Lista categorie. 2 di 6: {cats[1].title}", sink.speeches[-1][0])

        # Navigation & modal shortcuts do not leak to underlying game while Help is open; Escape closes ONLY Help
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("next_zone"))
        self.assertIn("Guida comandi aperta", sink.speeches[-1][0])
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertFalse(ctrl._help_session.is_open)
        self.assertEqual(sink.speeches[-1][0], "Catalogo comandi chiuso.")

        # With Help closed, Backspace (help_back) passes cleanly through to CK3 (returns False)
        self.assertFalse(ctrl.dispatch_action("help_back"))

    def test_contextual_help_filtering_for_map_windows_shortcuts_and_modes(self) -> None:
        # 1) Map / HUD free mode vs Window with scroll/slider/multi-screen/native shortcuts
        realm_scr = ScreenDialog(
            10,
            "my_realm_window",
            "Il Mio Reame",
            False,
            (
                ScreenZone("hdr", "Schede", (WidgetNode(1, "tab_dom", "CPdxGuiPushButton", WidgetKind.TAB, "Dominio", client_point=ScreenPoint(10, 10)),)),
                ScreenZone(
                    "list",
                    "Vassalli",
                    (
                        WidgetNode(2, "v1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Duca Matilde", scrollable=True, client_point=ScreenPoint(20, 40)),
                        WidgetNode(3, "s1", "CPdxGuiScrollBar", WidgetKind.SLIDER, "Tassa", client_point=ScreenPoint(30, 50)),
                    ),
                ),
            ),
            active_shortcuts=("Apri Capitale: alt+s", "Dominio: alt+1", "Apri Capitale: alt+s"),
        )
        map_title, map_entries = build_context_help_entries(None)
        self.assertIn("Mappa Libera", map_title)
        map_keys = " | ".join(e.keys for e in map_entries)
        self.assertIn("Alt più Shift più T", map_keys)
        self.assertIn("F1 fino a F10", map_keys)

        win_title, win_entries = build_context_help_entries(realm_scr, multi_screen_count=2)
        self.assertEqual(win_title, "Aiuto Contestuale: Il Mio Reame")
        win_joined = "\n".join(e.format_speech() for e in win_entries)
        self.assertIn("Control più Tab", win_joined)
        self.assertIn("Alt più Freccia Su oppure Giù", win_joined)
        self.assertIn("Frecce Sinistra e Destra sul cursore", win_joined)
        self.assertIn("alt+s: Azione nativa finestra: Apri Capitale", win_joined)
        self.assertEqual(win_joined.count("alt+s: Azione nativa finestra: Apri Capitale"), 1)
        self.assertNotIn("F1 fino a F10", win_joined)

        # Editing mode & Tactical War mode contexts
        ed_title, ed_entries = build_context_help_entries(realm_scr, editing_mode=True)
        self.assertEqual(ed_title, "Aiuto Modifica Campo Testo")
        self.assertTrue(any("Backspace" in e.keys for e in ed_entries))

        # Controller integration across map/HUD, real window, and tactical war overlay
        sink = _FakeSink()
        prov = _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=()))
        ctrl = AccessibilityController(prov, _FakeExecutor(), SpeechPipeline(sink), map_atlas=MapAtlas(), world_reader=_FakeWorldReader())
        ctrl.poll_once()
        sink.speeches.clear()

        self.assertTrue(ctrl.dispatch_action("toggle_context_help"))
        self.assertEqual(ctrl._help_session.mode, "context_items")
        self.assertIn("Aiuto Mappa Libera", sink.speeches[-1][0])
        self.assertTrue(ctrl.dispatch_action("toggle_context_help"))
        self.assertFalse(ctrl._help_session.is_open)

        # Open Tactical War -> toggle_context_help reads Tactical War specific help
        self.assertTrue(ctrl.dispatch_action("toggle_tactical_war"))
        self.assertTrue(ctrl._tactical_war_mode)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("toggle_context_help"))
        self.assertIn("Aiuto Vista Tattica di Guerra e Armate", sink.speeches[-1][0])
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertTrue(ctrl._tactical_war_mode)
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertFalse(ctrl._tactical_war_mode)

        # Open real window -> toggle_context_help survives READY poll_once & get_status_text -> UNSUPPORTED closes context -> suspended passes through
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(realm_scr,))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("toggle_help_catalog"))
        self.assertEqual(ctrl._help_session.mode, "catalog_categories")
        self.assertTrue(ctrl.dispatch_action("toggle_context_help"))
        self.assertEqual(ctrl._help_session.mode, "context_items")
        self.assertIn("Aiuto Contestuale: Il Mio Reame", sink.speeches[-1][0])
        ctrl.poll_once()
        self.assertTrue(ctrl._help_session.is_open)
        self.assertEqual(ctrl._help_session.mode, "context_items")
        _ = ctrl.get_status_text()
        self.assertTrue(ctrl._help_session.is_open)
        prov.snapshot = UISnapshot(status=ProviderStatus.UNSUPPORTED_VERSION, error_detail="patch")
        ctrl.poll_once()
        self.assertFalse(ctrl._help_session.is_open)
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(realm_scr,))
        ctrl.poll_once()
        ctrl.toggle_enabled()
        self.assertFalse(ctrl.enabled)
        self.assertFalse(ctrl.dispatch_action("toggle_help_catalog"))
        self.assertFalse(ctrl.dispatch_action("toggle_context_help"))
        self.assertFalse(ctrl.dispatch_action("help_back"))
        self.assertFalse(ctrl._help_session.is_open)

        # C-06 log cleanliness when screen identity changes on the same screen_key (e.g. hud_panel)
        logs: list[str] = []
        hud1 = ScreenDialog(1, "hud_panel", "HUD 1", False, (ScreenZone("main", "Azioni", (WidgetNode(1, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Consiglio", client_point=ScreenPoint(10, 10)),)),))
        hud2 = ScreenDialog(2, "hud_panel", "HUD 2", False, (ScreenZone("main", "Azioni", (WidgetNode(1, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Consiglio", client_point=ScreenPoint(10, 10)),)),))
        prov_log = _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud1,)))
        ctrl_log = AccessibilityController(prov_log, _FakeExecutor(), SpeechPipeline(_FakeSink()), on_log=logs.append)
        ctrl_log.toggle_enabled()
        ctrl_log.toggle_enabled()
        ctrl_log.poll_once()
        ctrl_log._pending = type(
            "_P",
            (),
            {"screen_key": "hud_panel", "widget_id": 1, "widget_label": "Consiglio", "action_type": "click", "target_name": "b", "before_selected": False, "before_sig": "", "created_ms": 0, "min_confirm_ms": 0, "timeout_ms": 500, "before_summary": ""},
        )()
        prov_log.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud2,))
        ctrl_log.poll_once()
        self.assertTrue(any("C-06 confirmed screen update: hud_panel" in m for m in logs))
        self.assertFalse(any("hud_panel verso hud_panel" in m for m in logs))

    def test_manual_files_hygiene_linearity_and_ck3_script_gestures(self) -> None:
        expected_docs = (
            "00_indice_generale_e_primi_passi.md",
            "01_navigazione_schermate_zone_e_testo.md",
            "02_tooltip_dettagli_e_navigatore_rapido.md",
            "03_mappa_atlante_geografico_e_camera.md",
            "04_guerra_tattica_armate_e_radar_mappa.md",
            "05_hud_cronologia_messaggi_e_finestre_di_gioco.md",
            "06_diagnostica_servizio_e_risoluzione_problemi.md",
        )
        for fname in expected_docs:
            fp = MANUAL_DIR / fname
            self.assertTrue(fp.is_file(), f"Manca manuale {fp}")
            raw = fp.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM presente in {fname}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Solo LF presente in {fname}")
            txt = raw.decode("utf-8")
            self.assertNotIn("->", txt, f"Freccia ASCII in {fname}")
            self.assertNotIn("→", txt, f"Freccia Unicode in {fname}")
            # Forbid 2D markdown tables (| col | col |)
            self.assertFalse(re.search(r"^\s*\|.+\|\s*$", txt, flags=re.MULTILINE), f"Tabella 2D in {fname}")

        self.assertIn("manuale_utente/00_indice_generale_e_primi_passi.md", (REPO_ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("manuale_utente/00_indice_generale_e_primi_passi.md", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        self.assertFalse((ADDON_ROOT / "appModules" / "ck3_platform" / "help_dialog.py").exists())

        # ck3.py script bindings parity & ck3_core AST purity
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

            self.assertEqual(ck3_mod.AppModule.script_toggleEnabled._gesture_meta.get("gestures"), ["kb:NVDA+shift+e", "kb:alt+shift+e"])
            self.assertEqual(ck3_mod.AppModule.script_quickHelp._gesture_meta.get("gestures"), ["kb:alt+h", "kb:NVDA+shift+h", "kb:alt+shift+f1"])
            self.assertEqual(ck3_mod.AppModule.script_contextHelp._gesture_meta.get("gestures"), ["kb:alt+shift+h", "kb:alt+shift+f2"])
            self.assertEqual(ck3_mod.AppModule.script_helpBack._gesture_meta.get("gesture"), "kb:backspace")

        hc_tree = ast.parse((ADDON_ROOT / "appModules" / "ck3_core" / "help_catalog.py").read_text(encoding="utf-8"))
        forbidden = {"ctypes", "wx", "api", "gui", "ui", "speech", "appModuleHandler", "scriptHandler", "logHandler"}
        for node in ast.walk(hc_tree):
            if isinstance(node, ast.Import):
                for n in node.names:
                    self.assertNotIn(n.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)


if __name__ == "__main__":
    unittest.main()
