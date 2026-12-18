# -*- coding: UTF-8 -*-
"""Tests for Lotto R4 (R4.1 11 event windows and R4.2 16 interaction step-model windows)."""

from __future__ import annotations

from pathlib import Path
import re
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.interaction_classifier import INTERACTION_SCREEN_ROOTS  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.window_catalog import EVENT_SCREEN_KEYS  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v072_traits_coverage import _setup_ram_builder  # noqa: E402


class TestR4EventsAndInteractions(unittest.TestCase):
    def test_r41_all_11_event_windows_story_card_enriched_options_and_actors(self) -> None:
        self.assertEqual(len(EVENT_SCREEN_KEYS), 11)
        for idx, ev_key in enumerate(sorted(EVENT_SCREEN_KEYS)):
            nodes = [
                RawNode(10 + idx, "title", "CPdxGuiTextbox", WidgetKind.LABEL, f"Titolo {ev_key}", interactive=False),
                RawNode(20 + idx, "opening", "CPdxGuiTextbox", WidgetKind.LABEL, "Mio caro signore", interactive=False),
                RawNode(30 + idx, "description", "CPdxGuiTextbox", WidgetKind.LABEL, "Corpo narrativo completo dell'evento.", interactive=False, path=f"/events/{ev_key}/description"),
                RawNode(40 + idx, "description", "CPdxGuiTextbox", WidgetKind.LABEL, "Corpo narrativo completo dell'evento.", interactive=False, path=f"/events/{ev_key}/contract_reward_description/description"),
                RawNode(50 + idx, "bottom_info_lbl", "CPdxGuiTextbox", WidgetKind.LABEL, "Duca Ugo (Alleato)", interactive=False, path=f"/events/{ev_key}/bottom_info/left_character_info_container/name"),
                RawNode(60 + idx, "is_dead", "CPdxGuiIcon", WidgetKind.LABEL, "CHARACTER_DEAD_TOOLTIP", interactive=False, path=f"/events/{ev_key}/bottom_info/left_character_info_container/is_dead"),
                RawNode(70 + idx, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path=f"/events/{ev_key}/portrait_left/CGuiPortraitButton", client_point=ScreenPoint(300, 400)),
                RawNode(80 + idx, "event_option_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Accetta sfida", interactive=True, enabled=True, path=f"/events/{ev_key}/option_grid/item0/event_option_button", static_tooltip="Ottieni +150 Prestigio " + "-" + "> Scelta eroica", client_point=ScreenPoint(1100, 700), sort_y=700),
                RawNode(90 + idx, "dangerous_option", "CPdxGuiWidget", WidgetKind.LABEL, "", interactive=False, path=f"/events/{ev_key}/option_grid/item1/dangerous_option"),
                RawNode(100 + idx, "event_option_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Affronta il rischio", interactive=True, enabled=False, path=f"/events/{ev_key}/option_grid/item1/event_option_button", static_tooltip="Richiede Valore 12", client_point=ScreenPoint(1100, 760), sort_y=760),
            ]
            if ev_key == "scheme_preparations_event":
                nodes.append(
                    RawNode(110 + idx, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path=f"/events/{ev_key}/button_close", client_point=ScreenPoint(1300, 200))
                )
            scrs, _, _ = classify_containers([RawContainer(1000 + idx, "events", ev_key, tuple(nodes))], include_labels=False)
            self.assertEqual(len(scrs), 1)
            scr = scrs[0]
            self.assertEqual(scr.screen_key, ev_key)
            zkeys = [z.key for z in scr.zones]
            self.assertEqual(zkeys[0], "options")
            self.assertIn("actors_and_portraits", zkeys)
            opt_items = scr.zones[0].items
            self.assertEqual(opt_items[0].name, "event_story_card")
            self.assertIn("Testo evento:", opt_items[0].label)
            self.assertIn("Mio caro signore", opt_items[0].label)
            self.assertEqual(opt_items[0].label.count("Corpo narrativo completo dell'evento."), 1)
            self.assertNotIn("Duca Ugo (Alleato)", opt_items[0].label)

            btn0 = opt_items[1]
            self.assertIn("Accetta sfida", btn0.label)
            self.assertIn("Ottieni +150 Prestigio", btn0.label)
            self.assertNotIn("->", btn0.label)

            btn1 = opt_items[2]
            self.assertIn("Non disponibile", btn1.label)
            self.assertIn("Opzione rischiosa", btn1.label)
            self.assertIn("Richiede Valore 12", btn1.label)

            actors_z = next(z for z in scr.zones if z.key == "actors_and_portraits")
            self.assertTrue(any(it.label.startswith("Ritratto:") for it in actors_z.items))
            self.assertTrue(any("Personaggio deceduto" in it.label for it in actors_z.items))
            self.assertTrue(any("Duca Ugo" in it.label for it in actors_z.items))
            if ev_key == "scheme_preparations_event":
                self.assertIn("window_actions", zkeys)
                w_act = next(z for z in scr.zones if z.key == "window_actions")
                self.assertIn("ultima opzione", w_act.items[0].label.lower())

    def test_r41_pdxgui_reader_collects_event_option_badges_and_controller_label_guard(self) -> None:
        _schema, base, be, make_w = _setup_ram_builder()
        spec = make_w("CPdxGuiWidget", "special_option", flags=0x00, x=0, y=0, w=340, h=45)
        dang_hidden = make_w("CPdxGuiWidget", "dangerous_option", flags=0x08, x=0, y=0, w=340, h=45)
        # Simulate 60 hidden reason icons (like real shared/event_windows.gui) before visible effects_grid
        hidden_reason_icons = [make_w("CPdxGuiIcon", "skill_icon", flags=0x08, x=0, y=0, w=34, h=34) for _ in range(60)]
        reason_box = make_w("CPdxGuiFixedGridBox", "reason_icons", flags=0x00, x=10, y=5, w=34, h=34, children=hidden_reason_icons)
        gain_ic = make_w("CPdxGuiIcon", "gain", flags=0x20, x=10, y=5, w=20, h=20)
        eff_grid = make_w("CPdxGuiWidget", "effects_grid", flags=0x00, x=240, y=5, w=80, h=30, children=[gain_ic])
        txt_lbl = make_w("CPdxGuiTextbox", "", flags=0x20, x=60, y=8, w=160, h=20, text="Scegli destino")
        opt_btn = make_w("CPdxGuiPushButton", "event_option_button", flags=0x00, x=100, y=500, w=340, h=45, children=[spec, dang_hidden, reason_box, eff_grid, txt_lbl])
        opt_grid = make_w("CPdxGuiFixedGridBox", "option_grid", x=100, y=500, w=400, h=120, children=[opt_btn])
        story_lbl = make_w("CPdxGuiTextbox", "description", x=100, y=200, w=400, h=100, text="Un messaggero entra nella sala.")
        ev_win = make_w("CPdxGuiWidget", "character_event", w=900, h=700, children=[story_lbl, opt_grid])
        ev_layer = make_w("CPdxGuiWidget", "events", children=[ev_win])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=1.0, w=1920, h=1080, children=[ev_layer])
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])

        gui_mgr = be.alloc(0x280)
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(_schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

        prov = PdxGuiMemoryProvider(backend=be)
        snap = prov.read_snapshot(include_labels=False)
        ev_scr = snap.find_screen("character_event")
        self.assertIsNotNone(ev_scr)
        items = ev_scr.zones[0].items
        self.assertEqual(items[0].name, "event_story_card")
        self.assertEqual(items[0].kind, WidgetKind.LABEL)
        self.assertIsNone(items[0].client_point)
        self.assertIn("Scegli destino", items[1].label)
        self.assertIn("Opzione speciale", items[1].label)
        self.assertIn("Guadagno", items[1].label)
        self.assertNotIn("Opzione rischiosa", items[1].label)

        # Pressing Enter on non-interactive event_story_card must explain instead of mouse-click error
        sink = FakeSpeechSink()
        exec_ = FakeExecutor()
        ctrl = AccessibilityController(FakeProvider(snap), exec_, SpeechPipeline(sink))
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(exec_.clicks, [])
        self.assertTrue(any("Testo informativo" in txt for txt, _ in sink.speeches))

    def test_r42_all_16_interactions_step_model_zero_opzione_and_send_detection(self) -> None:
        self.assertEqual(len(INTERACTION_SCREEN_ROOTS), 16)
        step_roots = (
            "grant_titles_interaction_window",
            "revoke_titles_interaction_window",
            "call_ally_interaction_window",
            "blackmail_interaction_window",
            "concubine_interaction_window",
            "transfer_vassal_interaction_window",
            "interfere_in_war_interaction_window",
            "court_task_interaction_window",
            "create_claimant_faction_against_interaction_window",
            "create_ceremonial_claimant_faction_against_interaction_window",
            "character_interaction_confirmation_window",
        )
        for idx, root in enumerate(step_roots):
            send_name = "" if root in ("concubine_interaction_window", "character_interaction_confirmation_window") else "send_offer_button"
            send_path = (
                f"/middle/{root}/info_and_send_offer/button_primary"
                if root == "concubine_interaction_window"
                else (
                    f"/middle/{root}/button/CPdxGuiPushButton"
                    if root == "character_interaction_confirmation_window"
                    else f"/middle/{root}/send_offer_button"
                )
            )
            send_lbl = (
                "Prendi come concubina"
                if root == "concubine_interaction_window"
                else ("Imprigiona" if root == "character_interaction_confirmation_window" else "Invia Proposta")
            )
            choice_path = (
                f"/middle/{root}/characters_grid/cand_btn"
                if root == "concubine_interaction_window"
                else f"/middle/{root}/titles_list/choice_1"
            )
            choice_lbl = "Contessa Beatrice, 24, 10, 8, 9, 11, 7, 1500" if root == "concubine_interaction_window" else ""
            # Step 1 active while send is disabled
            nodes_step1: list[RawNode] = [
                RawNode(1, "answer", "CPdxGuiTextbox", WidgetKind.LABEL, "Rifiuterà", interactive=False),
            ]
            if root == "concubine_interaction_window":
                nodes_step1.append(
                    RawNode(19, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path=f"/middle/{root}/characters_grid/portrait", client_point=ScreenPoint(200, 320), width=80, height=100, sort_x=200, sort_y=320)
                )
            nodes_step1.extend([
                RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, choice_lbl, interactive=True, path=choice_path, client_point=ScreenPoint(300, 320), width=400, height=90, sort_x=260, sort_y=320),
                RawNode(3, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path=f"/middle/{root}/left_main_portrait/portrait", client_point=ScreenPoint(200, 200)),
                RawNode(4, send_name, "CPdxGuiPushButton", WidgetKind.BUTTON, send_lbl, enabled=False, interactive=True, path=send_path, client_point=ScreenPoint(500, 700)),
                RawNode(5, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path=f"/middle/{root}/button_close", client_point=ScreenPoint(800, 100)),
            ])
            scrs1, _, _ = classify_containers([RawContainer(2000 + idx, "middle", root, tuple(nodes_step1))], include_labels=False)
            self.assertEqual(len(scrs1), 1, root)
            zkeys1 = [z.key for z in scrs1[0].zones]
            self.assertEqual(zkeys1[0], "choices_and_candidates", f"{root}: {zkeys1}")
            self.assertEqual(zkeys1[1], "proposal_and_send", f"{root}: {zkeys1}")
            self.assertIn("Passo 1:", scrs1[0].zones[0].title)
            self.assertIn("Passo 2:", scrs1[0].zones[1].title)
            for item in scrs1[0].all_items:
                self.assertFalse(re.fullmatch(r"opzione\s+\d+", item.label.strip(), re.IGNORECASE), f"{root}: {item.label}")
            actors_z = next(z for z in scrs1[0].zones if z.key == "actors_and_portraits")
            self.assertTrue(all(it.label.strip() and not it.label.strip().lower().startswith("opzione") for it in actors_z.items))
            if root == "concubine_interaction_window":
                self.assertTrue(scrs1[0].zones[0].items[0].label.startswith("Seleziona candidato:"))

            # Step 2 promoted when send becomes enabled
            nodes_step2 = tuple(
                RawNode(n.widget_id, n.name, n.class_name, n.kind, n.label, enabled=True, interactive=n.interactive, path=n.path, client_point=n.client_point)
                if n.widget_id == 4 else n
                for n in nodes_step1
            )
            scrs2, _, _ = classify_containers([RawContainer(2100 + idx, "middle", root, nodes_step2)], include_labels=False)
            self.assertEqual([z.key for z in scrs2[0].zones[:2]], ["proposal_and_send", "choices_and_candidates"], root)
            self.assertEqual(scrs2[0].zones[0].title, "Accettazione, Opzioni e Invio")

        # Pure selector window_puppet_selection: no fake Passo 2
        puppet_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Selezione Burattino", interactive=False),
            RawNode(19, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, path="/middle/window_puppet_selection/characters_grid/portrait", client_point=ScreenPoint(200, 340), width=80, height=100, sort_x=200, sort_y=340),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Barone Rodolfo, 30, 8, 9, 10, 7, 6, 400", interactive=True, path="/middle/window_puppet_selection/characters_grid/cand0", client_point=ScreenPoint(320, 340), width=400, height=90, sort_x=260, sort_y=340),
        )
        scrs_pup, _, _ = classify_containers([RawContainer(2200, "middle", "window_puppet_selection", puppet_nodes)], include_labels=False)
        self.assertEqual([z.key for z in scrs_pup[0].zones], ["choices_and_candidates", "actors_and_portraits"])
        self.assertEqual(scrs_pup[0].zones[0].title, "Scelta Candidato Burattino")
        self.assertTrue(scrs_pup[0].zones[0].items[0].label.startswith("Seleziona candidato: Barone Rodolfo"))


if __name__ == "__main__":
    unittest.main()
