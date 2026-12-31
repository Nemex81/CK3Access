# -*- coding: UTF-8 -*-
"""Unit tests for S11.1: Jomini cleaning, load_ruler ratios, HUD badges, and resource routing."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.gameplay_classifier import classify_hud_panel  # noqa: E402
from appModules.ck3_core.i18n import localize_screen_dialog, use_language  # noqa: E402
from appModules.ck3_core.models import RawContainer, RawNode, WidgetKind  # noqa: E402
from appModules.ck3_core.text_cleaner import (  # noqa: E402
    DECORATIVE_WIDGET_NAMES,
    clean_jomini_text,
    deduplicate_widget_labels,
    resolve_fallback_label,
)
from appModules.ck3_core.window_catalog import resolve_path_fallback  # noqa: E402


class TestS111TextCleanerHudAndRatios(unittest.TestCase):
    def test_jomini_control_and_residual_cleanup(self) -> None:
        self.assertEqual(clean_jomini_text("\x15V+5\x15!"), "+5")
        self.assertEqual(
            clean_jomini_text("Opinione del Vassallo: \x15color:{0.56,0.71,0.28,1.00} +8\x15!"),
            "Opinione del Vassallo: +8",
        )
        self.assertEqual(
            clean_jomini_text("Opinione del Vassallo: :{0.56,0.71,0.28,1.00} +8"),
            "Opinione del Vassallo: +8",
        )
        self.assertEqual(
            clean_jomini_text("diminuisce di 15\x15indent_newline:0\nAccettazione: +10"),
            "diminuisce di 15, Accettazione: +10",
        )
        self.assertEqual(
            clean_jomini_text("diminuisce di 15:0,\nAccettazione: +10"),
            "diminuisce di 15, Accettazione: +10",
        )
        self.assertEqual(clean_jomini_text(":0, Testo"), "Testo")
        self.assertEqual(clean_jomini_text("indent_newline:0\nTesto"), "Testo")
        self.assertEqual(
            clean_jomini_text(":GAME_CONCEPT,liege Signore"),
            "Signore",
        )
        self.assertEqual(
            clean_jomini_text(":GAME_CONCEPT,foo,bar Signore"),
            "Signore",
        )
        self.assertEqual(
            clean_jomini_text(":GAME_CONCEPT,my-id Signore"),
            "Signore",
        )
        self.assertEqual(
            clean_jomini_text("Paga 225 oro all\u2019:CHARACTER,61003 Emiro Farrukhshah"),
            "Paga 225 oro all\u2019Emiro Farrukhshah",
        )
        self.assertEqual(
            clean_jomini_text("l':CHARACTER,61003 Emiro Farrukhshah"),
            "l'Emiro Farrukhshah",
        )
        self.assertEqual(clean_jomini_text("15\x15indent_newline:0 Accettazione"), "15 Accettazione")
        self.assertEqual(clean_jomini_text("a\x15 b"), "a b")
        self.assertEqual(clean_jomini_text("Chiave:{0.1,0.2,0.3} val"), "Chiave val")
        self.assertEqual(clean_jomini_text("Risultato 2:0"), "Risultato 2:0")
        self.assertEqual(clean_jomini_text("Punteggio 1:0, vittoria"), "Punteggio 1:0, vittoria")
        self.assertEqual(
            clean_jomini_text("L'edificio \x15L:DOMICILE_BUILDING_TYPE,123,camp_main_01 Padiglione può essere potenziato"),
            "L'edificio Padiglione può essere potenziato",
        )
        self.assertEqual(
            clean_jomini_text("L'edificio ,camp_main_01 Padiglione può essere potenziato"),
            "L'edificio Padiglione può essere potenziato",
        )

    def test_no_regression_on_times_and_zero_values(self) -> None:
        self.assertEqual(clean_jomini_text("Ora 12:00"), "Ora 12:00")
        self.assertEqual(clean_jomini_text("Valore: 0"), "Valore: 0")
        self.assertEqual(clean_jomini_text("Opinione: 0, Oro: 10"), "Opinione: 0, Oro: 10")
        self.assertEqual(clean_jomini_text("2026:01"), "2026:01")

    def test_deduplicate_widget_labels_preserves_ratio_denominator(self) -> None:
        self.assertEqual(
            deduplicate_widget_labels(["gangius", "400", "/", "400", "Punti di Personalizzazione"]),
            ["gangius", "400", "/", "400", "Punti di Personalizzazione"],
        )
        self.assertEqual(
            deduplicate_widget_labels(["Salva", "Salva", "10", "/", "10", "10"]),
            ["Salva", "10", "/", "10"],
        )
        self.assertEqual(
            deduplicate_widget_labels(["10", "/", "20", "20"]),
            ["10", "/", "20"],
        )

    def test_fallbacks_decorative_and_path_fragments(self) -> None:
        self.assertIn("icon_banner", DECORATIVE_WIDGET_NAMES)
        self.assertEqual(resolve_fallback_label("gold"), "Dettaglio Oro")
        self.assertEqual(resolve_fallback_label("prestige"), "Dettaglio Prestigio")
        self.assertEqual(resolve_fallback_label("provisions"), "Dettaglio Provviste")
        self.assertEqual(resolve_fallback_label("barter_goods"), "Dettaglio Merci da Baratto")
        self.assertEqual(resolve_fallback_label("influence"), "Dettaglio Influenza")
        self.assertEqual(resolve_fallback_label("herd"), "Dettaglio Mandria")
        self.assertEqual(resolve_fallback_label("current_value_bar_below_baseline"), "Magnificenza corte attuale")
        self.assertEqual(resolve_fallback_label("current_value_bar_meeting_baseline"), "Magnificenza corte attuale")
        self.assertEqual(resolve_path_fallback("/hud/main_tabs/royal_court_button"), "Corte Reale")
        self.assertEqual(resolve_path_fallback("/hud/main_tabs/tab_government_administration"), "Governo e Amministrazione")
        self.assertEqual(resolve_path_fallback("/hud/main_tabs/republic_hud_button"), "Repubblica")
        self.assertEqual(resolve_path_fallback("/hud/main_tabs/hud_college_of_cardinals_button"), "Collegio dei Cardinali")

    def test_hud_leaf_resource_anchor_and_tab_badges_it_en(self) -> None:
        topbar = RawContainer(container_id=1, root_name="ingame_topbar", layer_name="hud")
        nodes = (
            RawNode(
                widget_id=10,
                name="gold",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Dettaglio Oro",
                interactive=True,
                path="/ingame_topbar/resources/spendables/tutorial_highlight_resources_bar/gold",
            ),
            RawNode(
                widget_id=11,
                name="prestige",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Dettaglio Prestigio",
                interactive=True,
                path="/ingame_topbar/resources/spendables/tutorial_highlight_resources_bar/prestige",
            ),
            RawNode(
                widget_id=20,
                name="royal_court_button",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="1",
                interactive=True,
                path="/hud_sidebars/main_tabs/royal_court_button",
            ),
            RawNode(
                widget_id=21,
                name="tab_situation",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="2",
                interactive=True,
                path="/hud_sidebars/main_tabs/tab_situation",
            ),
            RawNode(
                widget_id=22,
                name="tab_my_realm",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="3",
                interactive=True,
                path="/hud_sidebars/main_tabs/tab_my_realm",
            ),
            RawNode(
                widget_id=23,
                name="tab_contracts",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="1",
                interactive=True,
                path="/hud_sidebars/main_tabs/tab_contracts",
            ),
        )
        dlg = classify_hud_panel([(topbar, nodes)], "", include_labels=False)
        self.assertIsNotNone(dlg)
        assert dlg is not None
        res_zone = next((z for z in dlg.zones if z.key == "resources"), None)
        self.assertIsNotNone(res_zone)
        assert res_zone is not None
        res_names = {w.name for w in res_zone.items}
        self.assertIn("gold", res_names)
        self.assertIn("prestige", res_names)
        time_zone = next((z for z in dlg.zones if z.key == "time_and_controls"), None)
        if time_zone is not None:
            self.assertNotIn("gold", {w.name for w in time_zone.items})
            self.assertNotIn("prestige", {w.name for w in time_zone.items})

        tabs_zone = next((z for z in dlg.zones if z.key == "main_tabs"), None)
        self.assertIsNotNone(tabs_zone)
        assert tabs_zone is not None
        tab_labels_it = [w.label for w in tabs_zone.items]
        self.assertIn("Corte Reale (1 novità)", tab_labels_it)
        self.assertIn("Situazioni (2 novità)", tab_labels_it)
        self.assertIn("Il Mio Reame, 3 novità (tasto F2)", tab_labels_it)
        self.assertIn("Contratti (1 novità)", tab_labels_it)

        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
        res_en = next(z for z in dlg_en.zones if z.key == "resources")
        self.assertIn("Gold", [w.label for w in res_en.items])
        self.assertIn("Prestige", [w.label for w in res_en.items])
        tabs_en = next(z for z in dlg_en.zones if z.key == "main_tabs")
        tab_labels_en = [w.label for w in tabs_en.items]
        self.assertIn("Royal Court (1 new)", tab_labels_en)
        self.assertIn("Situations (2 new)", tab_labels_en)
        self.assertIn("My Realm, 3 new (key F2)", tab_labels_en)
        self.assertIn("Contracts (1 new)", tab_labels_en)


if __name__ == "__main__":
    unittest.main()
