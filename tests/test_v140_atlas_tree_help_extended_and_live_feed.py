# -*- coding: UTF-8 -*-
"""Tests for Block D (v1.4.0): Hierarchical Atlas Tree Explorer, Help Dialog, 16 Extended Classifiers, Event Editboxes, and Live Feed Speech."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.atlas_explorer import AtlasExplorerModel  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.quick_navigator import build_quick_nav_model  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline, format_widget_announcement  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class TestV140AtlasTreeHelpExtendedAndLiveFeed(unittest.TestCase):
    def test_atlas_explorer_continents_all_43_empires_lazy_tree_search_and_details(self) -> None:
        atlas = MapAtlas()
        self.assertTrue(atlas.is_available())
        model = AtlasExplorerModel(atlas)

        roots = model.root_nodes()
        continents = [n for n in roots if n.tier == "continent"]
        self.assertEqual(len(continents), 7)

        total_empires = 0
        for cont in continents:
            emps = model.children_of(cont.node_id)
            self.assertGreater(len(emps), 0, f"Empty continent {cont.label}")
            total_empires += len(emps)
        self.assertEqual(total_empires, 43)

        # Lazy descent into Italia
        italia_k = model.children_of("title:e_italy")
        self.assertGreater(len(italia_k), 0)
        chain = model.ancestor_chain("c_roma")
        self.assertEqual(chain[0], "continent:europa")
        self.assertIn("title:e_italy", chain)
        self.assertEqual(chain[-1], "title:c_roma")

        # Accent-insensitive search
        hits = model.search("roma")
        self.assertGreater(len(hits), 0)
        self.assertEqual(hits[0].title_id, "c_roma")
        self.assertIn("Roma", hits[0].search_display)

        # Format details with hierarchy, distance, and neighbors
        details = model.format_details("title:c_napoli", current_atlas_id="c_roma") if atlas.get_title("c_napoli") else model.format_details("title:c_roma", current_atlas_id="c_middlesex")
        self.assertIn("Europa", details)
        self.assertIn("Rispetto alla posizione attuale", details)
        self.assertIn("Vicini dello stesso livello:", details)
        self.assertNotIn("->", details)
        self.assertNotIn("→", details)

    def test_controller_atlas_explorer_and_structured_help(self) -> None:
        atlas = MapAtlas()
        sink = FakeSpeechSink()
        exe = FakeExecutor()
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080)
        ctrl = AccessibilityController(FakeProvider(snap), exe, SpeechPipeline(sink), map_atlas=atlas)

        ctx = ctrl.get_atlas_explorer_context()
        self.assertIsNotNone(ctx)
        assert ctx is not None
        model, start_tid = ctx
        self.assertGreater(len(model.root_nodes()), 0)
        self.assertTrue(bool(start_tid))

        self.assertTrue(ctrl.execute_atlas_choice("c_roma", mode="set_atlas_cursor"))
        self.assertEqual(ctrl._map_cursor_id, "c_roma")
        self.assertTrue(any("Posizione Atlante impostata" in t for t, _ in sink.speeches))

        self.assertTrue(ctrl.execute_atlas_choice("c_roma", mode="center_in_game"))
        self.assertEqual(exe.find_titles, ["Roma"])

        help_txt = ctrl.get_structured_help_text()
        self.assertIn(f"CK3 Next Gen {ADDON_VERSION}", help_txt)
        self.assertIn("NVDA più Shift più A", help_txt)
        self.assertIn("Alt più Shift più F", help_txt)
        self.assertIn("NVDA più Shift più H", help_txt)
        self.assertNotIn("->", help_txt)
        self.assertNotIn("→", help_txt)

    def test_live_feed_speech_quiet_queue_burst_limit_and_suppression(self) -> None:
        s0 = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Messaggio storico",),
        )
        s1 = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Messaggio storico", "Guerra dichiarata", "Assedio finito", "Terzo evento"),
        )
        prov = FakeProvider(s0)
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink))

        # Standard live feed speech profile is enabled by default
        self.assertTrue(ctrl.live_feed_speech)

        # First poll should NOT announce pre-existing history
        ctrl.poll_once()
        self.assertEqual([t for t, _ in sink.speeches if t.startswith("Feed:")], [])

        # Second poll with 3 new messages groups into 1 queued burst summary (no spam)
        prov.snapshot = s1
        ctrl.poll_once()
        feed_spoken = [(t, intr) for t, intr in sink.speeches if t.startswith("Feed:")]
        self.assertEqual(len(feed_spoken), 1)
        self.assertFalse(feed_spoken[0][1])
        self.assertIn("3 nuovi messaggi", feed_spoken[0][0])

        # Third poll with 2 messages queues both with interrupt=False
        sink.speeches.clear()
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Messaggio quarto", "Messaggio quinto"),
        )
        ctrl.poll_once()
        feed_two = [(t, intr) for t, intr in sink.speeches if t.startswith("Feed:")]
        self.assertEqual(len(feed_two), 2)
        self.assertTrue(all(not intr for _, intr in feed_two))

        # Repeating same snapshot does not speak again
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertEqual([t for t, _ in sink.speeches if t.startswith("Feed:")], [])

        # Suppress in editing_mode
        ctrl._editing_mode = True
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, feed_messages=("Nuovo evento in edit",))
        ctrl.poll_once()
        self.assertEqual([t for t, _ in sink.speeches if t.startswith("Feed:")], [])

    def test_event_window_editbox_subwidgets_named_and_prioritized(self) -> None:
        scrs, _, _ = classify_containers(
            [
                RawContainer(
                    201,
                    "events",
                    "character_event",
                    (
                        RawNode(1, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Nascita Reale", interactive=False),
                        RawNode(2, "opt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Conferma nome", interactive=True, sort_y=400, path="/events/character_event/options/opt"),
                        RawNode(3, "no_name_needed", "CPdxGuiEditbox", WidgetKind.EDIT, "no name needed", interactive=True, sort_y=500, path="/events/character_event/event_window_widget_name_child/no_name_needed"),
                    ),
                ),
                RawContainer(
                    202,
                    "events",
                    "character_event",
                    (
                        RawNode(11, "no_name_needed", "CPdxGuiEditbox", WidgetKind.EDIT, "", interactive=True, sort_y=450, path="/events/character_event/event_window_widget_name_pope/no_name_needed"),
                    ),
                ),
                RawContainer(
                    203,
                    "events",
                    "big_event_window",
                    (
                        RawNode(21, "enter_text", "CPdxGuiEditbox", WidgetKind.EDIT, "", interactive=True, sort_y=450, path="/events/big_event_window/event_window_widget_enter_text/enter_text"),
                    ),
                ),
            ],
            include_labels=False,
        )
        self.assertEqual(scrs[0].zones[0].items[0].kind, WidgetKind.EDIT)
        self.assertEqual(scrs[0].zones[0].items[0].label, "Nome del neonato")
        self.assertEqual(scrs[1].zones[0].items[0].label, "Nome papale")
        self.assertEqual(scrs[2].zones[0].items[0].label, "Inserisci testo")

    def test_all_16_extended_specialized_classifiers(self) -> None:
        cases = [
            ("ledger_window", "windows_layer", "Elenco Voci", (
                RawNode(1, "t1", "CPdxGuiPushButton", WidgetKind.TAB, "Sovrani", interactive=True),
                RawNode(2, "rulers", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/ledger_window/sort_buttons/rulers"),
                RawNode(3, "row1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Re di Francia", interactive=True, path="/windows_layer/ledger_window/gridbox/row1"),
            )),
            ("dynasty_house_view", "windows_layer", "Casata, Retaggi e Aspirazioni", (
                RawNode(4, "company_direction_tab_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.TAB, "Direzione", interactive=True),
                RawNode(40, "open_legacy", "CPdxGuiPushButton", WidgetKind.BUTTON, "Apri Retaggi Dinastici", interactive=True),
                RawNode(5, "member1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Capo Casata", interactive=True, path="/windows_layer/dynasty_house_view/houses/member1"),
            )),
            ("activity_window", "windows_layer", "Stato Attività e Scelte", (
                RawNode(6, "opt1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Avanza", interactive=True, path="/windows_layer/activity_window/option_grid/opt1"),
                RawNode(7, "ph1", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/activity_window/planned_phases/activity_phase"),
            )),
            ("activity_locale_window", "windows_layer", "Stato Attività e Scelte", (
                RawNode(8, "p1", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Ospite", interactive=True),
                RawNode(80, "loc_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Visita Accampamento", interactive=True),
            )),
            ("battle_summary", "middle", "Esito Battaglia e Bottino", (
                RawNode(9, "left_ratio", "CPdxGuiProgressBar", WidgetKind.LABEL, "Rapporto forze attaccante: 70%", interactive=False, progress_val=70.0, progress_min=0.0, progress_max=100.0),
                RawNode(10, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True),
            )),
            ("great_holy_war_window", "windows_layer", "Stato Grande Guerra Santa e Cassa", (
                RawNode(11, "change_beneficiary", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
                RawNode(110, "pledge_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Aderisci alla Crociata", interactive=True),
            )),
            ("succession_event_window", "events", "Successione e Nuovo Destino", (
                RawNode(12, "t_item", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ducato di Spoleto", interactive=True, path="/events/succession_event_window/inherited/t_item"),
                RawNode(13, "confirm_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Continua", interactive=True),
            )),
            ("succession_select_destiny_window", "events", "Successione e Nuovo Destino", (
                RawNode(14, "d_opt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Nuovo Avventuriero", interactive=True),
            )),
            ("character_finder_window", "windows_layer", "Risultati Personaggi", (
                RawNode(15, "filters", "CPdxGuiPushButton", WidgetKind.BUTTON, "Filtri", interactive=True),
                RawNode(16, "cand", "CPdxGuiPushButton", WidgetKind.BUTTON, "Maestro Ugo", interactive=True),
            )),
            ("JominiMultiplayerView", "frontend", "Partite, Lobby e Giocatori", (
                RawNode(17, "scan_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
            )),
            ("mainmenu_mp_game_setup", "frontend", "Partite, Lobby e Giocatori", (
                RawNode(18, "public", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "", interactive=True),
            )),
            ("window_tgp_dynastic_cycle", "windows_layer", "Stato, Fasi e Azioni Principali", (
                RawNode(19, "open_dynastic_cyle_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Ciclo Dinastico", interactive=True),
                RawNode(190, "eras_and_movements_toggle", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
            )),
            ("confederation_window", "windows_layer", "Stato, Fasi e Azioni Principali", (
                RawNode(20, "elevate_confederation_decision", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
            )),
            ("struggle_window", "windows_layer", "Stato, Fasi e Azioni Principali", (
                RawNode(21, "cat1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Catalizzatore", interactive=True, path="/windows_layer/struggle_window/catalyst_entries/cat1"),
                RawNode(210, "phase_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fase Ostilità", interactive=True),
            )),
            ("window_migration", "windows_layer", "Stato, Fasi e Azioni Principali", (
                RawNode(22, "button_migrate", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
            )),
            ("legends_window", "windows_layer", "Stato, Fasi e Azioni Principali", (
                RawNode(23, "realm_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Leggende nel Reame", interactive=True),
                RawNode(230, "promote_legend", "CPdxGuiPushButton", WidgetKind.BUTTON, "Promuovi Leggenda", interactive=True),
            )),
        ]
        for idx, (root, layer, expected_first_zone, nodes) in enumerate(cases, 1):
            scrs, _, _ = classify_containers([RawContainer(300 + idx, layer, root, nodes)], include_labels=False)
            self.assertEqual(len(scrs), 1, f"Expected 1 ScreenDialog for {root}")
            scr = scrs[0]
            self.assertEqual(scr.screen_key, root)
            zone_titles = [z.title for z in scr.zones]
            self.assertIn(expected_first_zone, zone_titles, f"Missing zone {expected_first_zone!r} in {root}: {zone_titles}")
            qn = build_quick_nav_model(scr)
            self.assertGreater(len(qn.entries), 0)
            for w in scr.all_items:
                self.assertTrue(bool(format_widget_announcement(w).strip()))

    def test_ck3_appmodule_v140_no_duplicate_gestures_and_dialog_lifecycle(self) -> None:
        ck3_src = (ADDON_ROOT / "appModules" / "ck3.py").read_text(encoding="utf-8")
        tree = ast.parse(ck3_src)
        gestures_seen: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call) and getattr(dec.func, "id", "") == "script":
                        for kw in dec.keywords:
                            if kw.arg == "gesture" and isinstance(kw.value, ast.Constant):
                                g = str(kw.value.value)
                                self.assertNotIn(g, gestures_seen, f"Duplicate gesture {g}")
                                gestures_seen[g] = node.name
                            elif kw.arg == "gestures" and isinstance(kw.value, ast.List):
                                for elt in kw.value.elts:
                                    if isinstance(elt, ast.Constant):
                                        g = str(elt.value)
                                        self.assertNotIn(g, gestures_seen, f"Duplicate gesture {g}")
                                        gestures_seen[g] = node.name

        self.assertEqual(gestures_seen.get("kb:NVDA+shift+a"), "script_openAtlasExplorer")
        self.assertEqual(gestures_seen.get("kb:alt+shift+m"), "script_openAtlasExplorer")
        self.assertEqual(gestures_seen.get("kb:alt+shift+f"), "script_toggleLiveFeedSpeech")
        self.assertEqual(gestures_seen.get("kb:NVDA+shift+e"), "script_toggleEnabled")
        self.assertEqual(gestures_seen.get("kb:alt+shift+e"), "script_toggleEnabled")
        self.assertEqual(gestures_seen.get("kb:NVDA+shift+h"), "script_quickHelp")
        self.assertEqual(gestures_seen.get("kb:alt+h"), "script_quickHelp")
        self.assertEqual(gestures_seen.get("kb:alt+shift+f1"), "script_quickHelp")
        self.assertEqual(gestures_seen.get("kb:alt+shift+h"), "script_contextHelp")
        self.assertEqual(gestures_seen.get("kb:alt+shift+f2"), "script_contextHelp")
        self.assertEqual(gestures_seen.get("kb:backspace"), "script_helpBack")

        for attr in ("_quick_nav_dlg", "_atlas_dlg"):
            self.assertIn(attr, ck3_src)
        self.assertFalse((ADDON_ROOT / "appModules" / "ck3_platform" / "help_dialog.py").exists())

        for rel in (
            "appModules/ck3_platform/quick_navigator_dialog.py",
            "appModules/ck3_platform/atlas_explorer_dialog.py",
        ):
            src = (ADDON_ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(src.count("prePopup()"), 1, rel)
            self.assertEqual(src.count("postPopup()"), 1, rel)

        stub_mods: dict[str, object] = {}
        for mod_name in ("api", "appModuleHandler", "gui", "wx"):
            stub_mods[mod_name] = types.ModuleType(mod_name)
        stub_mods["appModuleHandler"].AppModule = object
        stub_mods["wx"].Dialog = object
        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3_platform.atlas_explorer_dialog", None)
            import appModules.ck3_platform.atlas_explorer_dialog as aed  # noqa: E402
            import appModules.ck3_core.help_catalog as hc  # noqa: E402

            self.assertTrue(hasattr(aed, "CK3AtlasExplorerDialog"))
            self.assertTrue(hasattr(hc, "HelpOverlaySession"))


if __name__ == "__main__":
    unittest.main()
