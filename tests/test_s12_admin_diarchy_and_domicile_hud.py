# -*- coding: UTF-8 -*-
"""Unit tests for S12: GOV-01..GOV-06 (HUD domicile/republic, Imperial Administration, Admin Vassal Detail, Diarchy)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.activities_and_dlc_classifier import (  # noqa: E402
    classify_activities_or_dlc_window,
)
from appModules.ck3_core.dlc_court_accolades_tax_classifier import (  # noqa: E402
    classify_dlc_court_accolades_tax_window,
)
from appModules.ck3_core.dlc_situations_legends_diarchy_classifier import (  # noqa: E402
    classify_dlc_situations_legends_diarchy_window,
)
from appModules.ck3_core.gameplay_classifier import classify_hud_panel  # noqa: E402
from appModules.ck3_core.i18n import localize_screen_dialog, use_language  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenZone,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.text_cleaner import needs_tooltip_enrichment, resolve_fallback_label  # noqa: E402
from appModules.ck3_core.window_catalog import resolve_path_fallback  # noqa: E402


class TestS12AdminDiarchyAndDomicileHud(unittest.TestCase):
    def test_gov01_hud_domicile_and_republic_button_precedence_it_en(self) -> None:
        self.assertEqual(resolve_fallback_label("hud_camp_button"), "Domicilio")
        rep_path = "/hud/right/tab_government_administration/republic_hud_button_tutorial_uses_this/CPdxGuiPushButton"
        self.assertEqual(resolve_path_fallback(rep_path), "Repubblica")
        adm_path = "/hud/right/tab_government_administration/CPdxGuiPushButton"
        self.assertEqual(resolve_path_fallback(adm_path), "Governo e Amministrazione")

        cont = RawContainer(container_id=10, root_name="hud_panel", layer_name="hud")
        raw = (
            RawNode(
                widget_id=1,
                name="hud_camp_button",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                interactive=True,
                path="/hud/bottom_bar/hud_camp_button",
            ),
            RawNode(
                widget_id=2,
                name="",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="",
                interactive=True,
                path=rep_path,
            ),
        )
        enr = enrich_and_aggregate_nodes(raw)
        dlg = classify_hud_panel([(cont, enr)], "", include_labels=False)
        labels_it = [w.label for w in dlg.all_items]
        self.assertIn("Domicilio", labels_it)
        self.assertNotIn("Campo avventuriero", labels_it)
        self.assertIn("Repubblica", labels_it)

        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
        labels_en = [w.label for w in dlg_en.all_items]
        self.assertIn("Domicile", labels_en)
        self.assertIn("Republic", labels_en)

    def test_gov02_admin_tab1_ranked_neighbors_scale_invariant_and_family_members(self) -> None:
        cont = RawContainer(
            container_id=20,
            root_name="government_administration_window",
            layer_name="windows_layer",
        )
        base = "/windows_layer/government_administration_window/CPdxGuiMarginWidget/CPdxGuiWidget/CPdxGuiVBoxLayout/your_family"
        dyn = f"{base}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiDynamicGridBox"
        lst = f"{base}/CPdxGuiVBoxLayout/admin_panel_your_family_character_list/characters_scroll_area/CPdxGuiVBoxLayout/CPdxGuiFixedGridBox"
        # Use 1.3x scaled sizes (neighbor 72.8 >= 70, player 104.0) to prove scale invariance
        raw = (
            RawNode(
                widget_id=1,
                name="",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Casata Palaiologos",
                interactive=False,
                sort_x=1392.0,
                sort_y=185.0,
                path=f"{base}/CPdxGuiTextbox",
            ),
            RawNode(
                widget_id=2,
                name="",
                class_name="CPdxGuiTextbox",
                kind=WidgetKind.LABEL,
                label="Famiglia Potente",
                interactive=False,
                sort_x=1548.0,
                sort_y=185.5,
                path=f"{base}/CPdxGuiTextbox",
            ),
            # Ranked neighbor 0 (2nd, 119)
            RawNode(widget_id=10, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="2º", interactive=False, sort_x=1400.0, sort_y=250.0, path=f"{dyn}/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=11, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="119", interactive=False, sort_x=1400.0, sort_y=310.0, path=f"{dyn}/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=12, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=72.8, height=72.8, sort_x=1400.0, sort_y=280.0, path=f"{dyn}/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            # Ranked player 1 (3rd, 57, larger 104x104)
            RawNode(widget_id=13, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="3rd", interactive=False, sort_x=1500.0, sort_y=250.0, path=f"{dyn}/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=14, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="57", interactive=False, sort_x=1500.0, sort_y=310.0, path=f"{dyn}/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=15, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=104.0, height=104.0, sort_x=1500.0, sort_y=280.0, path=f"{dyn}/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            # Family member card 0 (player self, no opinion)
            RawNode(widget_id=20, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Strategos Alexios (Bulgaria)", interactive=False, sort_x=1480.0, sort_y=410.0, path=f"{lst}/CPdxGuiWidget[0]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=21, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, width=100.0, height=125.0, sort_x=1370.0, sort_y=440.0, path=f"{lst}/CPdxGuiWidget[0]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=22, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=32.0, height=32.0, sort_x=1339.0, sort_y=496.0, path=f"{lst}/CPdxGuiWidget[0]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(widget_id=23, name="", class_name="CPdxGuiIcon", kind=WidgetKind.LABEL, label="Stemma", interactive=False, sort_x=1806.0, sort_y=425.0, path=f"{lst}/CPdxGuiWidget[0]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiIcon"),
            RawNode(widget_id=24, name="open_detail_button", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, width=62.0, height=62.0, sort_x=1806.0, sort_y=425.0, path=f"{lst}/CPdxGuiWidget[0]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiWidget/open_detail_button"),
            # Family member card 1 (heir with opinion +33)
            RawNode(widget_id=30, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Tourmarchēs Alexios (Naissos)", interactive=False, sort_x=1480.0, sort_y=550.0, path=f"{lst}/CPdxGuiWidget[1]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=31, name="tutorial_highlight_character_view_opinion", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="+33", interactive=False, sort_x=1370.0, sort_y=620.0, path=f"{lst}/CPdxGuiWidget[1]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/tutorial_highlight_character_view_opinion"),
            RawNode(widget_id=32, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, width=100.0, height=125.0, sort_x=1370.0, sort_y=580.0, path=f"{lst}/CPdxGuiWidget[1]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=33, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=32.0, height=32.0, sort_x=1339.0, sort_y=626.0, path=f"{lst}/CPdxGuiWidget[1]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(widget_id=34, name="open_detail_button", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, width=62.0, height=62.0, sort_x=1806.0, sort_y=555.0, path=f"{lst}/CPdxGuiWidget[1]/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiWidget/open_detail_button"),
        )
        enr = enrich_and_aggregate_nodes(raw)
        dlg = classify_activities_or_dlc_window(cont, raw, enr, include_labels=False)
        labels = [w.label for w in dlg.all_items]
        self.assertIn("Stemma Casata in classifica: rango 2º, potenza 119", labels)
        self.assertIn("La tua Casata (Palaiologos): rango 3rd, potenza 57", labels)
        self.assertIn("Stemma reame: Strategos Alexios (Bulgaria)", labels)
        self.assertIn("Stemma reame: Tourmarchēs Alexios (Naissos)", labels)
        self.assertIn("Apri dettagli: Strategos Alexios (Bulgaria)", labels)
        self.assertIn("Apri dettagli: Tourmarchēs Alexios (Naissos)", labels)
        self.assertFalse(any(lbl == "+33" for lbl in labels))
        self.assertFalse(any("opzione " in lbl.lower() for lbl in labels))
        self.assertFalse(any(", stemma" in w.label.lower() for w in dlg.all_items if w.interactive))
        self.assertTrue(any("opinione +33" in lbl for lbl in labels if lbl.startswith("Ritratto: Tourmarchēs")))
        self.assertTrue(
            needs_tooltip_enrichment(
                "Stemma Casata in classifica: rango 2º, potenza 119",
                kind_value="button_group",
            )
        )
        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
        labels_en = [w.label for w in dlg_en.all_items]
        self.assertIn("Ranked House coat of arms: rank 2º, power 119", labels_en)
        self.assertIn("Your House (Palaiologos): rank 3rd, power 57", labels_en)
        self.assertIn("Realm coat of arms: Strategos Alexios (Bulgaria)", labels_en)
        self.assertIn("Open details: Strategos Alexios (Bulgaria)", labels_en)
        self.assertTrue(any(lbl.startswith("Portrait: Tourmarchēs") and "opinion +33" in lbl for lbl in labels_en))
        self.assertFalse(any("personaggio" in lbl.lower() for lbl in labels_en))

    def test_gov03_admin_tab2_imperial_family_and_families_in_group_collision(self) -> None:
        cont = RawContainer(
            container_id=21,
            root_name="government_administration_window",
            layer_name="windows_layer",
        )
        pf = "/windows_layer/government_administration_window/powerful_families"
        feat = f"{pf}/CPdxGuiWidget/CPdxGuiHBoxLayout/government_panel_defacto_ruling_family"
        fg0 = f"{pf}/family_groups_container/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout/families_in_group/CPdxGuiVBoxLayout[0]"
        raw = (
            # Imperial family header (subtitle has y slightly LOWER than house_name -> must sort by X!)
            RawNode(widget_id=1, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Comneni", interactive=False, sort_x=1373.5, sort_y=163.5, path=f"{feat}/CPdxGuiTextbox"),
            RawNode(widget_id=2, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Famiglia Imperiale", interactive=False, sort_x=1774.5, sort_y=163.0, path=f"{feat}/CPdxGuiTextbox"),
            RawNode(widget_id=3, name="tutorial_highlight_character_view_opinion_heir", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="+28", interactive=False, sort_x=1400.0, sort_y=210.0, path=f"{feat}/CPdxGuiHBoxLayout/CPdxGuiWidget/tutorial_highlight_character_view_opinion_heir"),
            RawNode(widget_id=4, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=114.0, height=112.0, sort_x=1320.0, sort_y=220.0, path=f"{feat}/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(widget_id=5, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, width=80.0, height=100.0, sort_x=1500.0, sort_y=220.0, path=f"{feat}/CPdxGuiHBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=6, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=32.0, height=32.0, sort_x=1470.0, sort_y=250.0, path=f"{feat}/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(widget_id=7, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, width=42.0, height=42.0, sort_x=1600.0, sort_y=220.0, path=f"{feat}/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiPushButton"),
            RawNode(widget_id=8, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="5", interactive=True, width=40.0, height=40.0, sort_x=1650.0, sort_y=220.0, path=f"{feat}/CPdxGuiVBoxLayout/CPdxGuiPushButton"),
        # Group 1 card [0]: Casata Angelos (real runtime has name="" on opinion textbox!)
        RawNode(widget_id=20, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Casata Angelos", interactive=False, sort_x=1450.0, sort_y=372.5, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
        RawNode(widget_id=21, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Controlla il 6.5% delle Contee", interactive=False, sort_x=1450.0, sort_y=400.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
        RawNode(widget_id=22, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="2º (119)", interactive=False, sort_x=1350.0, sort_y=446.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiTextbox"),
        RawNode(widget_id=23, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="+18", interactive=False, sort_x=1550.0, sort_y=440.0, path=f"{fg0}/CPdxGuiWidget/CPdxGuiFlowContainer/tutorial_highlight_character_view_opinion_heir/CPdxGuiTextbox"),
            RawNode(widget_id=24, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=80.0, height=80.0, sort_x=1340.0, sort_y=400.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(widget_id=25, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, width=80.0, height=100.0, sort_x=1550.0, sort_y=400.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=26, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=32.0, height=32.0, sort_x=1520.0, sort_y=430.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(widget_id=27, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, width=63.0, height=63.0, sort_x=1700.0, sort_y=400.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiPushButton"),
            RawNode(widget_id=28, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="0", interactive=True, width=40.0, height=40.0, sort_x=1760.0, sort_y=400.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiPushButton"),
            # Group 2 COLLIDING card [0]: Casata Kamateros (no land_share, no opinion, no interactions)
            RawNode(widget_id=40, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Casata Kamateros", interactive=False, sort_x=1450.0, sort_y=1031.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=41, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="7º (51)", interactive=False, sort_x=1350.0, sort_y=1105.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiTextbox"),
            RawNode(widget_id=42, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=80.0, height=80.0, sort_x=1340.0, sort_y=1060.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(widget_id=43, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, width=80.0, height=100.0, sort_x=1550.0, sort_y=1060.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=44, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=32.0, height=32.0, sort_x=1520.0, sort_y=1090.0, path=f"{fg0}/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
        )
        enr = enrich_and_aggregate_nodes(raw)
        dlg = classify_activities_or_dlc_window(cont, raw, enr, include_labels=False)
        labels = [w.label for w in dlg.all_items]
        self.assertIn("Stemma Famiglia Imperiale: Comneni", labels)
        self.assertIn("Capo Famiglia Imperiale: Comneni, opinione +28", labels)
        self.assertIn("Stemma reame Capo Comneni", labels)
        self.assertIn("Domicilio: Comneni", labels)
        self.assertIn("Interazioni Famiglia Imperiale Comneni (5)", labels)
        self.assertIn("Stemma Casata: Angelos, 2º (119), Controlla il 6.5% delle Contee", labels)
        self.assertIn("Capo Casata: Angelos, opinione +18", labels)
        self.assertIn("Stemma reame Capo Angelos", labels)
        self.assertIn("Domicilio: Angelos", labels)
        self.assertIn("Interazioni Capo Angelos (0)", labels)
        self.assertIn("Stemma Casata: Kamateros, 7º (51)", labels)
        self.assertIn("Capo Casata: Kamateros", labels)
        self.assertIn("Stemma reame Capo Kamateros", labels)
        self.assertFalse(any(lbl.startswith("Opzione ") for lbl in labels))
        self.assertTrue(
            needs_tooltip_enrichment(
                "Capo Casata: Angelos, opinione +18",
                kind_value="portrait",
            )
        )
        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
            # Ensure native CK3 text "Capo della Fede" and "Capo di Guerra: 5" are NEVER rewritten
            nat_dlg = ScreenDialog(
                dialog_id=99,
                screen_key="test",
                title="Test",
                is_modal=False,
                zones=(
                    ScreenZone(
                        key="main",
                        title="Main",
                        items=(
                            WidgetNode(widget_id=99, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="Capo della Fede", interactive=True),
                            WidgetNode(widget_id=100, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="Capo di Guerra: 5", interactive=True),
                            WidgetNode(widget_id=101, name="open_detail_button", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="Apri dettagli", interactive=True),
                        ),
                    ),
                ),
            )
            nat_en = localize_screen_dialog(nat_dlg)
        labels_en = [w.label for w in dlg_en.all_items]
        self.assertIn("Head of House: Angelos, opinion +18", labels_en)
        self.assertIn("Head of Imperial Family: Comneni, opinion +28", labels_en)
        self.assertIn("Head of Angelos realm coat of arms", labels_en)
        self.assertIn("Domicile: Angelos", labels_en)
        self.assertIn("Interactions with head of Angelos (0)", labels_en)
        self.assertIn("Interactions with Imperial Family Comneni (5)", labels_en)
        self.assertEqual(nat_en.all_items[0].label, "Capo della Fede")
        self.assertEqual(nat_en.all_items[1].label, "Capo di Guerra: 5")
        self.assertEqual(nat_en.all_items[2].label, "Open details")

    def test_gov04_admin_tab3_themes_routing_coa_and_details(self) -> None:
        cont = RawContainer(
            container_id=22,
            root_name="government_administration_window",
            layer_name="windows_layer",
        )
        row = "/windows_layer/government_administration_window/themes/admin_panel_province_list/CPdxGuiVBoxLayout/themes_list/house_list/CPdxGuiVBoxLayout/assigned_themes_list/CPdxGuiWidget[0]"
        raw = (
            RawNode(widget_id=1, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="Théma di Vidin, -7%, oro 1.11, soldati 31", interactive=True, width=476.0, height=90.0, sort_x=1500.0, sort_y=300.0, path=f"{row}/CPdxGuiPushButton"),
            RawNode(widget_id=2, name="open_detail_button", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, width=68.0, height=68.0, sort_x=1363.0, sort_y=300.0, path=f"{row}/CPdxGuiPushButton/CPdxGuiWidget/open_detail_button"),
            RawNode(widget_id=3, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, width=40.0, height=40.0, sort_x=1826.0, sort_y=300.0, path=f"{row}/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
        )
        enr = enrich_and_aggregate_nodes(raw)
        dlg = classify_activities_or_dlc_window(cont, raw, enr, include_labels=False)
        main_zone = next(z for z in dlg.zones if z.key == "main")
        main_labels = [w.label for w in main_zone.items]
        self.assertIn("Stemma Casata governatore: Théma di Vidin", main_labels)
        self.assertIn("Stemma e dettagli: Théma di Vidin", main_labels)
        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
        en_labels = [w.label for w in dlg_en.all_items]
        self.assertIn("Governor House coat of arms: Théma di Vidin", en_labels)
        self.assertIn("Coat of arms and details: Théma di Vidin", en_labels)

    def test_gov05_admin_vassal_detail_governor_vs_appointment_candidates(self) -> None:
        cont = RawContainer(
            container_id=30,
            root_name="admin_vassal_detail_view",
            layer_name="middle",
        )
        base = "/middle/admin_vassal_detail_view/CPdxGuiMarginWidget/CPdxGuiWidget/CPdxGuiVBoxLayout"
        # Use 2.0x scaled Y coords (> 260) to prove structural extraction
        raw = (
            RawNode(widget_id=1, name="", class_name="CPdxGuiIcon", kind=WidgetKind.LABEL, label="Stemma", interactive=False, sort_x=1658.0, sort_y=440.0, path=f"{base}/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiIcon"),
            RawNode(widget_id=2, name="open_detail_button", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, sort_x=1658.0, sort_y=440.0, path=f"{base}/CPdxGuiWidget/CPdxGuiWidget/open_detail_button"),
            RawNode(widget_id=3, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Théma di Vidin", interactive=False, sort_x=1800.0, sort_y=320.0, path=f"{base}/header/CPdxGuiTextbox"),
            RawNode(widget_id=4, name="tier_info", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Provincia di Livello Ducato", interactive=False, sort_x=1800.0, sort_y=360.0, path=f"{base}/header/tier_info"),
            # Governor block
            RawNode(widget_id=10, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Strategos attuale", interactive=False, sort_x=1800.0, sort_y=1469.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=11, name="character_name", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Strategos Alexios (Vidin)", interactive=False, sort_x=1800.0, sort_y=1510.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/character_name"),
            RawNode(widget_id=12, name="character_relation_to_you", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Maresciallo del Basileus Manuel", interactive=False, sort_x=1800.0, sort_y=1550.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/character_relation_to_you"),
            RawNode(widget_id=13, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Casata Branas", interactive=False, sort_x=1800.0, sort_y=1633.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=14, name="tutorial_highlight_character_view_opinion", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="+28", interactive=False, sort_x=1660.0, sort_y=1650.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiWidget/tutorial_highlight_character_view_opinion"),
            RawNode(widget_id=15, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, sort_x=1660.0, sort_y=1557.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=16, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, sort_x=1588.0, sort_y=1646.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(widget_id=17, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, sort_x=1818.0, sort_y=1636.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(widget_id=18, name="", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="6", interactive=True, width=80.0, height=80.0, sort_x=2476.0, sort_y=1496.0, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiPushButton"),
            # Appointment candidate MUST NOT be overwritten with governor data!
            RawNode(widget_id=30, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="Candidato Nikephoros", interactive=True, sort_x=1600.0, sort_y=1900.0, path=f"{base}/appointment/province_window_succession_info/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=31, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="Stemma Candidato", interactive=True, sort_x=1560.0, sort_y=1940.0, path=f"{base}/appointment/province_window_succession_info/CPdxGuiWidget/CPdxGuiButtonGroup"),
        )
        enr = enrich_and_aggregate_nodes(raw)
        dlg = classify_dlc_court_accolades_tax_window(cont, raw, enr, include_labels=True)
        self.assertFalse(dlg.summary_text.lower().startswith("stemma,"))
        labels = [w.label for w in dlg.all_items]
        self.assertIn("Stemma e vista titolo: Théma di Vidin", labels)
        self.assertIn("Ritratto: Strategos Alexios (Vidin), Maresciallo del Basileus Manuel, opinione +28", labels)
        self.assertIn("Stemma reame: Strategos Alexios (Vidin)", labels)
        self.assertIn("Stemma Casata: Branas", labels)
        self.assertIn("Interazioni con Strategos Alexios (Vidin) (6)", labels)
        self.assertIn("Candidato Nikephoros", labels)
        self.assertIn("Stemma Candidato", labels)
        self.assertNotIn("Stemma Casata: Strategos attuale", labels)

    def test_gov06_diarchy_mandates_displayed_diarch_and_succession_slots(self) -> None:
        cont = RawContainer(container_id=40, root_name="diarchy_window", layer_name="middle")
        base = "/middle/diarchy_window/CPdxGuiVBoxLayout"
        rp = f"{base}/CPdxGuiHBoxLayout/regency_portrait_tutorial_uses_this"
        succ = f"{base}/CPdxGuiVBoxLayout/regent_succession_tutorial_uses_this"
        info_path = f"{base}/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"
        raw = (
            # Mandates
            RawNode(widget_id=1, name="mandate_item", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, sort_x=661.0, sort_y=484.0, path=f"{rp}/CPdxGuiFlowContainer/mandates_tutorial_uses_this/CPdxGuiWidget/mandate_item"),
            RawNode(widget_id=2, name="mandate_item", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, sort_x=661.0, sort_y=392.0, path=f"{rp}/CPdxGuiFlowContainer/mandates_tutorial_uses_this/CPdxGuiWidget/mandate_item"),
            RawNode(widget_id=3, name="mandate_item", class_name="CPdxGuiPushButton", kind=WidgetKind.BUTTON, label="", interactive=True, sort_x=661.0, sort_y=438.0, path=f"{rp}/CPdxGuiFlowContainer/mandates_tutorial_uses_this/CPdxGuiWidget/mandate_item"),
            RawNode(widget_id=4, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Equilibri del Potere", interactive=False, sort_x=1000.0, sort_y=400.0, path=f"{base}/scales_of_power_area_tutorial_uses_this/CPdxGuiTextbox"),
            RawNode(widget_id=401, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Portali dalla tua parte mediante l’Interazione, oppure, come Diarca, adempi al tuo Mandato", interactive=False, sort_x=1000.0, sort_y=504.0, path=f"{base}/scales_of_power_area_tutorial_uses_this/CPdxGuiVBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=5, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Mandati", interactive=False, sort_x=685.0, sort_y=520.0, path=f"{rp}/CPdxGuiFlowContainer/CPdxGuiTextbox"),
            RawNode(widget_id=6, name="tutorial_highlight_character_view_opinion", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="-9", interactive=False, sort_x=760.0, sort_y=520.5, path=f"{rp}/tutorial_highlight_character_view_opinion"),
            RawNode(widget_id=7, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, sort_x=760.0, sort_y=385.0, path=f"{rp}/CGuiPortraitButton"),
            # Displayed diarch info block (role on row 1, name + attitude on row 2, loyalty on row 3)
            RawNode(widget_id=10, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Presunto Reggente del Théma di Philippopolis", interactive=False, sort_x=844.0, sort_y=570.0, path=info_path),
            RawNode(widget_id=11, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Vescovo Photios (Philippopolis)", interactive=False, sort_x=844.0, sort_y=591.5, path=info_path),
            RawNode(widget_id=12, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Attitudine globale: Scarsa", interactive=False, sort_x=1156.0, sort_y=591.5, path=info_path),
            RawNode(widget_id=13, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="Lealtà: Interessato", interactive=False, sort_x=754.0, sort_y=613.5, path=info_path),
            # Succession slots 0 & 1
            RawNode(widget_id=20, name="tutorial_highlight_character_view_opinion", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="+23", interactive=False, sort_x=725.0, sort_y=817.0, path=f"{succ}/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/CPdxGuiWidget/tutorial_highlight_character_view_opinion"),
            RawNode(widget_id=21, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="10", interactive=False, sort_x=725.0, sort_y=860.0, path=f"{succ}/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=22, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, sort_x=725.0, sort_y=769.5, path=f"{succ}/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=23, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, sort_x=689.0, sort_y=814.0, path=f"{succ}/CPdxGuiWidget[0]/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(widget_id=30, name="tutorial_highlight_character_view_opinion", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="+13", interactive=False, sort_x=875.0, sort_y=817.0, path=f"{succ}/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/CPdxGuiWidget/tutorial_highlight_character_view_opinion"),
            RawNode(widget_id=31, name="", class_name="CPdxGuiTextbox", kind=WidgetKind.LABEL, label="8", interactive=False, sort_x=875.0, sort_y=860.0, path=f"{succ}/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(widget_id=32, name="", class_name="CGuiPortraitButton", kind=WidgetKind.PORTRAIT, label="", interactive=True, sort_x=875.0, sort_y=769.5, path=f"{succ}/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(widget_id=33, name="", class_name="CPdxGuiButtonGroup", kind=WidgetKind.BUTTON_GROUP, label="", interactive=True, sort_x=839.0, sort_y=814.0, path=f"{succ}/CPdxGuiWidget[1]/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
        )
        enr = enrich_and_aggregate_nodes(raw)
        dlg = classify_dlc_situations_legends_diarchy_window(cont, raw, enr, include_labels=False)
        main_labels = [w.label for z in dlg.zones if z.key == "main" for w in z.items if w.name != "diarchy_summary_card"]
        diarchs_labels = [w.label for z in dlg.zones if z.key == "diarchs" for w in z.items]
        self.assertIn("Mandato diarchia 1", main_labels)
        self.assertIn("Mandato diarchia 2", main_labels)
        self.assertIn("Mandato diarchia 3", main_labels)
        self.assertFalse(any("equilibri" in lbl.lower() for lbl in main_labels))
        self.assertFalse(any("+23, +13" in lbl for lbl in main_labels + diarchs_labels))
        self.assertIn(
            "Ritratto: Vescovo Photios (Philippopolis), Presunto Reggente del Théma di Philippopolis (opinione -9)",
            diarchs_labels,
        )
        self.assertIn("Successore reggenza 1 (punteggio 10, opinione +23)", diarchs_labels)
        self.assertIn("Stemma reame successore reggenza 1", diarchs_labels)
        self.assertIn("Successore reggenza 2 (punteggio 8, opinione +13)", diarchs_labels)
        self.assertIn("Stemma reame successore reggenza 2", diarchs_labels)
        self.assertTrue(
            needs_tooltip_enrichment(
                "Mandato diarchia 1",
                name="mandate_item",
                kind_value="button",
            )
        )
        self.assertTrue(
            needs_tooltip_enrichment(
                "Successore reggenza 1 (punteggio 10, opinione +23)",
                kind_value="portrait",
            )
        )
        with use_language("en"):
            dlg_en = localize_screen_dialog(dlg)
        en_all = [w.label for w in dlg_en.all_items]
        self.assertIn("Diarchy mandate 1", en_all)
        self.assertIn(
            "Portrait: Vescovo Photios (Philippopolis), Presunto Reggente del Théma di Philippopolis (opinion -9)",
            en_all,
        )
        self.assertIn("Regency successor 1 (score 10, opinion +23)", en_all)
        self.assertIn("Regency successor 1 realm coat of arms", en_all)


if __name__ == "__main__":
    unittest.main()
