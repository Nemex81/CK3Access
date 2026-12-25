# -*- coding: UTF-8 -*-
"""Comprehensive unit tests for S9.4: dedicated accessible Save/Load game windows."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import RawContainer, RawNode, WidgetKind  # noqa: E402
from appModules.ck3_core.system_and_notifications_classifier import classify_system_window  # noqa: E402


class TestS94SaveLoadWindows(unittest.TestCase):
    def test_mainmenu_load_zones_preview_alerts_nvda_d_and_isolated_delete_all(self) -> None:
        base = "/windows_layer/mainmenu_load"
        raw_nodes = (
            RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salvataggio Roma 1090", interactive=True, path=f"{base}/scrollbox/button_saved_games[0]", sort_y=100.0),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salvataggio Milano 1095", interactive=True, path=f"{base}/scrollbox/button_saved_games[1]", sort_y=190.0),
            RawNode(10, "character", "CPdxGuiTextbox", WidgetKind.LABEL, "Duca Goffredo", interactive=False, path=f"{base}/load_info/character", sort_y=100.0),
            RawNode(11, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Casata d'Ardenne", interactive=False, path=f"{base}/load_info/house", sort_y=120.0),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Ducato della Bassa Lorena", interactive=False, path=f"{base}/load_info/title", sort_y=140.0),
            RawNode(13, "", "CPdxGuiTextbox", WidgetKind.LABEL, "15 marzo 1090", interactive=False, path=f"{base}/load_info/date", sort_y=160.0),
            RawNode(14, "real_date", "CPdxGuiTextbox", WidgetKind.LABEL, "Salvato il 23 dic 2026", interactive=False, path=f"{base}/load_info/real_date", sort_y=180.0),
            RawNode(15, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Ironman attivo", interactive=False, path=f"{base}/load_info/ironman", sort_y=210.0),
            RawNode(16, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Obiettivi disabilitati per regole", interactive=False, path=f"{base}/load_info/ach", sort_y=230.0),
            RawNode(20, "load_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Carica", interactive=True, path=f"{base}/load_button", sort_y=500.0, sort_x=200.0),
            RawNode(21, "delete_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Elimina", interactive=True, path=f"{base}/delete_button", sort_y=500.0, sort_x=50.0),
            RawNode(30, "", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Mostra salvataggi non validi", interactive=True, path=f"{base}/button_checkbox_label", sort_y=550.0),
            RawNode(40, "button_back", "CPdxGuiPushButton", WidgetKind.BUTTON, "Indietro", interactive=True, path=f"{base}/button_back", sort_y=600.0, sort_x=20.0),
            RawNode(41, "delete_all", "CPdxGuiPushButton", WidgetKind.BUTTON, "Elimina tutto", interactive=True, path=f"{base}/delete_all", sort_y=600.0, sort_x=150.0),
        )
        scr = classify_system_window(RawContainer(100, "middle", "mainmenu_load", raw_nodes), raw_nodes, raw_nodes, include_labels=False)
        self.assertFalse(scr.is_modal)
        self.assertEqual([z.key for z in scr.zones], ["save_list", "selected_save", "save_options", "window_actions"])
        self.assertEqual(len(scr.zones[0].items), 2)
        self.assertFalse(any("elimina" in w.label.lower() for w in scr.zones[0].items))

        sel_items = scr.zones[1].items
        self.assertEqual(sel_items[0].name, "selected_save_preview_card")
        self.assertIn("Duca Goffredo", sel_items[0].label)
        self.assertIn("Casata d'Ardenne", sel_items[0].label)
        self.assertEqual(sel_items[1].name, "selected_save_alerts_card")
        self.assertIn("Ironman attivo", sel_items[1].label)
        self.assertIn("Obiettivi disabilitati per regole", sel_items[1].label)
        self.assertEqual([w.label for w in sel_items[2:]], ["Carica Partita", "Elimina questo salvataggio"])

        self.assertEqual(scr.zones[2].title, "Opzioni e Filtri")
        self.assertEqual(scr.zones[3].items[-1].label, "Elimina tutti i salvataggi (attenzione: azione irreversibile)")
        self.assertIn("Duca Goffredo", " ".join(scr.narrative_texts))
        self.assertIn("Ironman attivo", " ".join(scr.narrative_texts))
        self.assertIn("2 salvataggi", scr.summary_text)
        self.assertIn("Alt più Freccia Destra", scr.summary_text)

    def test_ingame_load_modal_disabled_missing_dlc_and_backdrop_filtered(self) -> None:
        base = "/confirmation/ingame_load_ingame"
        raw_nodes = (
            RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, width=1920.0, height=1080.0, path=f"{base}/backdrop"),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salvataggio A", interactive=True, path=f"{base}/scrollbox/button_saved_games[0]", sort_y=120.0),
            RawNode(3, "load_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Carica", enabled=False, static_tooltip="DLC mancante: Roads to Power", interactive=True, path=f"{base}/load_button", sort_y=500.0),
        )
        scr = classify_system_window(RawContainer(101, "confirmation", "ingame_load_ingame", raw_nodes), raw_nodes, raw_nodes, include_labels=False)
        self.assertTrue(scr.is_modal)
        self.assertEqual(len(scr.zones[0].items), 1)
        load_btn = scr.zones[1].items[0]
        self.assertFalse(load_btn.enabled)
        self.assertIn("Roads to Power", load_btn.tooltip)

    def test_save_game_window_zones_clean_label_warnings_and_backdrop_filtered(self) -> None:
        base = "/confirmation/save_game_window"
        raw_nodes = (
            RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, width=1920.0, height=1080.0, path=f"{base}/backdrop"),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Nome file non valido", interactive=False, path=f"{base}/invalid_label"),
            RawNode(3, "save_name", "CPdxGuiEditbox", WidgetKind.EDIT, "Nome salvataggio sovrano", edit_text="Lorena_1090", interactive=True, path=f"{base}/save_name", sort_y=120.0),
            RawNode(4, "cloud_save", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Cloud", interactive=True, path=f"{base}/cloud_save_area/cloud_save", sort_y=160.0),
            RawNode(5, "save_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salva", interactive=True, path=f"{base}/save_button", sort_y=600.0),
            RawNode(6, "cancel_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Annulla", interactive=True, path=f"{base}/cancel_button", sort_y=600.0),
            RawNode(7, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Lorena_1086", interactive=True, path=f"{base}/scrollbox/button_saved_games[0]", sort_y=250.0),
            RawNode(8, "", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Mostra salvataggi non validi", interactive=True, path=f"{base}/show_invalid", sort_y=550.0),
            RawNode(9, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path=f"{base}/header/button_close", sort_y=40.0),
        )
        scr = classify_system_window(RawContainer(102, "confirmation", "save_game_window", raw_nodes), raw_nodes, raw_nodes, include_labels=False)
        self.assertTrue(scr.is_modal)
        self.assertEqual([z.key for z in scr.zones], ["save_primary", "save_list", "save_options", "window_actions"])
        prim = scr.zones[0].items
        self.assertEqual(prim[0].name, "save_warning_card")
        self.assertIn("Nome file non valido", prim[0].label)
        self.assertEqual([w.label for w in prim[1:]], ["Nome salvataggio", "Salva Partita", "Salva su Cloud", "Annulla"])
        self.assertEqual(len(scr.zones[1].items), 1)
        self.assertEqual(scr.zones[1].title, "Salvataggi Precedenti (Invio per sovrascrivere)")
        self.assertIn("nome proposto Lorena_1090", scr.summary_text)
        self.assertIn("1 salvataggio precedente", scr.summary_text)
        self.assertIn("Nome file non valido", scr.summary_text)

    def test_load_game_window_empty_list_clean_summary(self) -> None:
        base = "/windows_layer/load_game_window"
        raw_nodes = (
            RawNode(1, "button_back", "CPdxGuiPushButton", WidgetKind.BUTTON, "Indietro", interactive=True, path=f"{base}/button_back"),
        )
        scr = classify_system_window(RawContainer(103, "middle", "load_game_window", raw_nodes), raw_nodes, raw_nodes, include_labels=False)
        self.assertEqual(scr.zones[0].key, "save_list")
        self.assertEqual(scr.zones[0].items[0].label, "Nessun salvataggio disponibile")
        self.assertEqual(scr.summary_text, "Carica Partita: nessun salvataggio disponibile.")


if __name__ == "__main__":
    unittest.main()
