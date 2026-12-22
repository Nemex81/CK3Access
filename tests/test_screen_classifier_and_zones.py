# -*- coding: UTF-8 -*-
"""Tests for semantic screen classification: lobbyview, events, HUD mode, and live fixtures."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import (  # noqa: E402
    classify_containers,
    extract_toast_text,
)
from appModules.ck3_core.text_cleaner import clean_jomini_text  # noqa: E402

SNAPSHOT_DIR = (
    (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager") / "docs" / "report" / "allegati" / "live_snapshots"
)


class TestScreenClassifierAndZones(unittest.TestCase):
    def test_frontend_bookmarks_zones_and_modal_override(self) -> None:
        bm_nodes = (
            RawNode(1, "bookmarks_button", "CPdxGuiButtonBase", WidgetKind.BUTTON, "867: L'Ira degli Uomini del Nord", client_point=ScreenPoint(200, 100), sort_y=100, sort_x=200),
            RawNode(2, "bookmark_character_selection_button", "CPdxGuiButtonBase", WidgetKind.BUTTON, "Ivar il Senz'Ossa", client_point=ScreenPoint(500, 300), path="/frontend/frontend_bookmarks/map_characters/bm", sort_y=300, sort_x=500),
            RawNode(3, "game_rules_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Regole di Gioco", client_point=ScreenPoint(100, 900), sort_y=900, sort_x=100),
            RawNode(4, "start_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Avvia Partita", client_point=ScreenPoint(900, 900), sort_y=900, sort_x=900),
        )
        screens, _, _ = classify_containers([RawContainer(10, "frontend", "frontend_bookmarks", bm_nodes)])
        self.assertEqual([z.key for z in screens[0].zones], ["epochs_and_bookmarks", "characters", "actions"])

        modal_nodes = bm_nodes + (
            RawNode(5, "play_tutorial", "CPdxGuiPushButton", WidgetKind.BUTTON, "Gioca Tutorial", client_point=ScreenPoint(600, 500), path="/frontend/frontend_bookmarks/tutorial_prompt_overlay/play_tutorial"),
        )
        screens_m, _, _ = classify_containers([RawContainer(10, "frontend", "frontend_bookmarks", modal_nodes)])
        self.assertEqual(screens_m[0].screen_key, "tutorial_prompt_overlay")
        self.assertTrue(screens_m[0].is_modal)

    def test_lobbyview_three_zones_and_real_fixture_reclassification(self) -> None:
        lobby_snap = SNAPSHOT_DIR / "ck3_snapshot_20261124_170416.json"
        if lobby_snap.exists():
            raw_json = json.loads(lobby_snap.read_text(encoding="utf-8"))
            raw_items = raw_json["screens"][0]["zones"][0]["items"]
            raw_nodes = tuple(
                RawNode(
                    widget_id=int(it["widget_id"], 16),
                    name=it["name"],
                    class_name=it["class_name"],
                    kind=WidgetKind(it["kind"]),
                    label=clean_jomini_text(it["label"]),
                    enabled=it["enabled"],
                    interactive=it["kind"] != "label",
                    client_point=ScreenPoint(*it["point"]) if it["point"] else None,
                    width=it["size"][0],
                    height=it["size"][1],
                    path=it["path"],
                    sort_y=it["point"][1] if it["point"] else 0.0,
                    sort_x=it["point"][0] if it["point"] else 0.0,
                )
                for it in raw_items
            )
            screens, _, _ = classify_containers([RawContainer(100, "_layer_", "lobbyview", raw_nodes)], include_labels=False)
            self.assertEqual(len(screens), 1)
            scr = screens[0]
            self.assertEqual(scr.title, "Selezione Sovrano su Mappa")
            self.assertIn("Conte Gundakar di Innsbruck", scr.summary_text)
            self.assertEqual([z.key for z in scr.zones], ["lobby_actions", "selected_ruler", "tabs_and_map"])
            self.assertEqual(scr.zones[0].items[0].label, "Inizia")
            self.assertTrue(scr.zones[1].items[0].label.startswith("Sovrano selezionato:"))

    def test_event_window_and_hud_mode(self) -> None:
        ev_nodes = (
            RawNode(1, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Un Messaggero Reale", interactive=False),
            RawNode(2, "description", "CPdxGuiTextbox", WidgetKind.LABEL, "Il Duca chiede aiuto militare.", interactive=False),
            RawNode(3, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, client_point=ScreenPoint(400, 400), path="/events/character_event/portrait_left/CGuiPortraitButton"),
            RawNode(4, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Accetta la richiesta", interactive=True, client_point=ScreenPoint(1200, 900), path="/events/character_event/option_grid/btn1"),
        )
        screens, _, _ = classify_containers([RawContainer(50, "events", "character_event", ev_nodes)])
        self.assertEqual(screens[0].title, "Evento")
        self.assertTrue(screens[0].is_modal)
        self.assertEqual([z.key for z in screens[0].zones], ["options", "actors_and_portraits"])
        self.assertEqual(screens[0].zones[0].items[0].name, "event_story_card")
        self.assertIn("Il Duca chiede aiuto militare", screens[0].zones[0].items[0].label)

        hud = RawContainer(1, "hud_layer", "hud_top", (RawNode(11, "gold", "CPdxGuiTextbox", WidgetKind.LABEL, "150", interactive=False),))
        dbg = RawContainer(2, "debug", "ck3_access_beacon_root", (RawNode(12, "ck3_access_beacon_text", "CPdxGuiTextbox", WidgetKind.LABEL, "@@CK3_A11Y_BEACON@@|CHAR:Re Carlo|DATE:1066.9.15|PAUSED:0|SPEED:3", interactive=False),))
        outliner = RawContainer(3, "windows_layer", "outliner_window", (RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Prima Armata (1200)", interactive=True, client_point=ScreenPoint(3600, 400)),))

        # Normal mode: HUD passive
        scr_passive, _, summary = classify_containers([hud, dbg, outliner], hud_mode=False)
        self.assertEqual(scr_passive, ())
        self.assertEqual(summary, "Sovrano Re Carlo, Data 1066.9.15, Tempo attivo, Velocità 3")

        # HUD mode: exposes hud_panel dialog with Outliner and Resources zones
        scr_hud, _, _ = classify_containers([hud, dbg, outliner], hud_mode=True)
        self.assertEqual(len(scr_hud), 1)
        self.assertEqual(scr_hud[0].screen_key, "hud_panel")
        self.assertIn("outliner", [z.key for z in scr_hud[0].zones])

    def test_real_saved_live_snapshot_fixture(self) -> None:
        files = sorted(SNAPSHOT_DIR.glob("ck3_snapshot_*.json"), key=lambda p: p.name, reverse=True)
        populated = [f for f in files if json.loads(f.read_text(encoding="utf-8")).get("screens")]
        self.assertTrue(populated, "Atteso almeno uno snapshot reale popolato")
        data = json.loads(populated[0].read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["viewport"], [3840, 2160])

    def test_gameplay_timeline_and_layer_hbox_do_not_hijack_focus(self) -> None:
        timeline = RawContainer(
            1,
            "top",
            "timeline_widget",
            (
                RawNode(10, "play_pause_button_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.BUTTON, "1 Gennaio, 867 d.C.", client_point=ScreenPoint(3217, 2127)),
                RawNode(11, "speed_3", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, client_point=ScreenPoint(3662, 2127)),
            ),
        )
        hud_bot = RawContainer(
            2,
            "bottom_bottom",
            "hud_bottom",
            (RawNode(12, "paused_by_player_text_used_by_tutorial", "CPdxGuiTextbox", WidgetKind.LABEL, "In Pausa", interactive=False),),
        )
        topbar = RawContainer(
            3,
            "hud_layer",
            "ingame_topbar",
            (
                RawNode(13, "gold_value_positive", "CPdxGuiTextbox", WidgetKind.LABEL, "209", interactive=False, path="/hud_layer/ingame_topbar/resources/spendables/gold/gold_value_positive"),
                RawNode(14, "balance_positive", "CPdxGuiTextbox", WidgetKind.LABEL, "+1.1", interactive=False, path="/hud_layer/ingame_topbar/resources/spendables/gold/balance_positive"),
                RawNode(15, "strength", "CPdxGuiTextbox", WidgetKind.LABEL, "2047", interactive=False, path="/hud_layer/ingame_topbar/resources/spendables/military/strength"),
                RawNode(16, "value", "CPdxGuiTextbox", WidgetKind.LABEL, "1/5", interactive=False, path="/hud_layer/ingame_topbar/resources/spendables/military/domain_limit/value"),
                RawNode(17, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path="/hud_layer/ingame_topbar/main_tabs/tab_my_realm_tutorial_uses_this/CPdxGuiPushButton", client_point=ScreenPoint(3795, 305)),
            ),
        )
        action_items = RawContainer(
            4,
            "hud_layer",
            "action_items",
            (RawNode(18, "suggestions_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "6", client_point=ScreenPoint(79, 59)),),
        )
        bottom_bar = RawContainer(
            5,
            "bottom",
            "bottom_bar",
            (RawNode(19, "faith_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(46, 1680)),),
        )
        map_badges = RawContainer(
            6,
            "_layer_",
            "layer_hbox",
            (RawNode(20, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", path="/_layer_/layer_hbox/realm_capital_widget/CPdxGuiButtonGroup"),),
        )
        toast = RawContainer(
            7,
            "toasts",
            "toast_container_widget",
            (RawNode(21, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Edificio completato", interactive=False),),
        )

        # Bare map with HUD_MODE=False: zero active screens, rich Italian HUD summary, passive toast
        screens_off, _, summary = classify_containers(
            [timeline, hud_bot, topbar, action_items, bottom_bar, map_badges, toast],
            hud_mode=False,
        )
        self.assertEqual(screens_off, ())
        self.assertIn("1 Gennaio, 867 d.C.", summary)
        self.assertIn("In Pausa", summary)
        self.assertIn("Velocità 3", summary)
        self.assertIn("Oro 209 (+1.1)", summary)
        self.assertIn("Soldati 2047", summary)
        self.assertIn("Dominio 1/5", summary)
        self.assertIn("Suggerimenti 6", summary)
        self.assertEqual(extract_toast_text([timeline, toast]), "Edificio completato")

        # HUD_MODE=True exposes 5-zone hud_panel
        screens_on, _, _ = classify_containers(
            [timeline, hud_bot, topbar, action_items, bottom_bar, map_badges],
            hud_mode=True,
        )
        self.assertEqual(len(screens_on), 1)
        self.assertEqual([z.key for z in screens_on[0].zones], ["resources", "time_and_controls", "ruler_and_map", "main_tabs", "alerts_and_wars"])

        # Opening Encyclopedia on 'top' is NOT modal and takes foreground cleanly
        encyc = RawContainer(
            8,
            "top",
            "jomini_encyclopedia",
            (
                RawNode(22, "search", "CPdxGuiEditbox", WidgetKind.EDIT, "search", client_point=ScreenPoint(500, 200)),
                RawNode(23, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(1800, 100)),
            ),
        )
        screens_enc, _, _ = classify_containers([timeline, encyc], hud_mode=False)
        self.assertEqual([s.screen_key for s in screens_enc], ["jomini_encyclopedia"])
        self.assertFalse(screens_enc[0].is_modal)

    def test_character_window_and_factions_classification(self) -> None:
        char_nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Conte Hæsteinn di Montaigu,", interactive=False),
            RawNode(2, "character_age", "CPdxGuiTextbox", WidgetKind.LABEL, "52", interactive=False),
            RawNode(3, "character_title", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Montaigu", interactive=False),
            RawNode(4, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "11", interactive=False),
            RawNode(5, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "27", interactive=False),
            RawNode(6, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "9", interactive=False),
            RawNode(7, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "13", interactive=False),
            RawNode(8, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "9", interactive=False),
            RawNode(9, "prowess_value", "CPdxGuiTextbox", WidgetKind.LABEL, "27", interactive=False),
            RawNode(10, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", path="/middle/character_window/personality_traits/normal_trait/trait_icon", client_point=ScreenPoint(120, 420)),
            RawNode(11, "family_button", "CPdxGuiPushButton", WidgetKind.TAB, "Famiglia, 1", selected=True, client_point=ScreenPoint(100, 620)),
            RawNode(12, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(580, 60)),
        )
        char_scr = classify_containers([RawContainer(10, "middle", "character_window", char_nodes)])[0][0]
        self.assertEqual(char_scr.title, "Conte Hæsteinn di Montaigu")
        self.assertIn("Diplomazia 11", char_scr.summary_text)
        self.assertIn("Prodezza 27", char_scr.summary_text)
        self.assertEqual([z.key for z in char_scr.zones], ["stats_and_traits", "relations_and_court", "window_actions"])
        self.assertEqual(char_scr.zones[1].items[0].kind, WidgetKind.TAB)
        self.assertTrue(char_scr.zones[1].items[0].selected)

        fac_nodes = (
            RawNode(20, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Fazioni", interactive=False),
            RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Non ci sono Fazioni contro di te", interactive=False),
            RawNode(22, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(3780, 80)),
        )
        fac_scr = classify_containers([RawContainer(11, "windows_layer", "factions_window", fac_nodes)])[0][0]
        self.assertEqual(fac_scr.zones[0].key, "main")
        self.assertIn("Non ci sono Fazioni contro di te", fac_scr.zones[0].items[0].label)


if __name__ == "__main__":
    unittest.main()
