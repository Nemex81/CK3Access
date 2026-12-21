# -*- coding: UTF-8 -*-
"""Test unitari per S8.6 — Razionalizzazione zona Scheda Elenco, parentela esatta, 1 anno, open_find_title(query)."""

from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import character_realm_flow  # noqa: E402
from appModules.ck3_core.character_realm_flow import (  # noqa: E402
    CharacterRealmIntel,
    RealmBorderEntry,
    VassalTerritoryEntry,
    enrich_character_window_realm_intel,
)
from appModules.ck3_core.gameplay_classifier import inject_age_into_label  # noqa: E402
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


class TestS86CharacterUXAndDirectNavigation(unittest.TestCase):
    def test_singular_age_one_year(self) -> None:
        self.assertEqual(inject_age_into_label("Ritratto: Erede (opinione -5)", 1), "Ritratto: Erede (opinione -5), 1 anno")
        self.assertEqual(inject_age_into_label("Ritratto: Erede (opinione -5), 1 anno", 1), "Ritratto: Erede (opinione -5), 1 anno")
        self.assertEqual(inject_age_into_label("Ritratto: Coniuge", 37), "Ritratto: Coniuge, 37 anni")

    def test_unified_tabs_and_family_kinship_labels(self) -> None:
        base = "/windows_layer/character_window/main_content"
        fam = f"{base}/CPdxGuiWidget/family/family_main_view"
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Re Louis II", interactive=False, path=f"{base}/character_name"),
            RawNode(2, "character_age", "CPdxGuiTextbox", WidgetKind.LABEL, "36", interactive=False, path=f"{base}/character_age"),
            RawNode(10, "family_button", "CPdxGuiPushButton", WidgetKind.TAB, "Famiglia, 12", selected=True, sort_x=10, client_point=ScreenPoint(10, 10)),
            RawNode(11, "relations_button", "CPdxGuiPushButton", WidgetKind.TAB, "Relazioni, 1", selected=False, sort_x=20, client_point=ScreenPoint(20, 10)),
            RawNode(12, "court_button", "CPdxGuiPushButton", WidgetKind.TAB, "Cortigiani, 9", selected=False, sort_x=30, client_point=ScreenPoint(30, 10)),
            RawNode(13, "vassals_button", "CPdxGuiPushButton", WidgetKind.TAB, "Sudditi, 31", selected=False, sort_x=40, client_point=ScreenPoint(40, 10)),
            RawNode(20, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{base}/main_characters/heir_primary/CPdxGuiWidget/CGuiPortraitButton", character_age=1),
            RawNode(21, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{fam}/parents_grandparents_spouses/CPdxGuiHBoxLayout/children/CPdxGuiHBoxLayout/CPdxGuiFixedGridBox/CPdxGuiWidget[0]/CGuiPortraitButton", character_age=76),
            RawNode(22, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{fam}/parents_grandparents_spouses/CPdxGuiHBoxLayout/grandparents/CPdxGuiHBoxLayout/CPdxGuiFixedGridBox/CPdxGuiWidget[0]/CGuiPortraitButton", character_age=93),
            RawNode(23, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{fam}/children/children/CPdxGuiHBoxLayout/CPdxGuiFixedGridBox/CPdxGuiWidget[0]/CGuiPortraitButton", character_age=1),
            RawNode(24, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{fam}/siblings/siblings/CPdxGuiHBoxLayout/CPdxGuiFixedGridBox/CPdxGuiWidget[0]/CGuiPortraitButton", character_age=41),
        )
        screen = classify_containers((RawContainer(800, "windows_layer", "character_window", nodes, subject_char_id=18278),), include_labels=False)[0][0]
        zone_keys = [z.key for z in screen.zones]
        self.assertNotIn("tabs", zone_keys)
        self.assertNotIn("vassals", zone_keys)
        self.assertIn("relations_and_court", zone_keys)

        rc_zone = next(z for z in screen.zones if z.key == "relations_and_court")
        self.assertEqual(rc_zone.title, "Scheda Elenco (Famiglia, 12)")
        self.assertEqual([w.kind for w in rc_zone.items[:4]], [WidgetKind.TAB] * 4)
        self.assertEqual([w.label for w in rc_zone.items[:4]], ["Famiglia, 12", "Relazioni, 1", "Cortigiani, 9", "Sudditi, 31"])

        fam_labels = [w.label for w in rc_zone.items[4:]]
        self.assertIn("Ritratto: Genitore, 76 anni", fam_labels)
        self.assertIn("Ritratto: Nonno o Nonna, 93 anni", fam_labels)
        self.assertIn("Ritratto: Figlio o Figlia, 1 anno", fam_labels)
        self.assertIn("Ritratto: Fratello o Sorella, 41 anni", fam_labels)

        kt_labels = [w.label for w in next(z for z in screen.zones if z.key == "key_ties").items]
        self.assertIn("Ritratto: Erede, 1 anno", kt_labels)

    def test_activate_prefills_open_find_title_with_county_or_ruler_title(self) -> None:
        base_dlg = ScreenDialog(
            dialog_id=100,
            screen_key="character_window",
            subject_char_id=43617,
            title="Giudice",
            is_modal=False,
            zones=(
                ScreenZone(
                    "relations_and_court",
                    "Scheda Elenco (Sudditi, 1)",
                    (WidgetNode(5, "vassal_p", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Barone Pietro", character_id=301, zone_key="relations_and_court"),),
                ),
            ),
        )
        intel = CharacterRealmIntel(
            subject_char_id=43617,
            borders=(RealmBorderEntry(201, "Louis", "k_italy", "Italia", ("c_ajaccio",), ("Ajaccio",)),),
            vassals=(VassalTerritoryEntry(301, "Barone Pietro", ("c_arborea",), ("Arborea",)),),
        )
        enriched = enrich_character_window_realm_intel(base_dlg, intel)
        # Vassal territory enrichment now works on unified relations_and_court zone
        rc_zone = next(z for z in enriched.zones if z.key == "relations_and_court")
        self.assertIn("Territori: Arborea", rc_zone.items[0].label)

        border_btn = next(w for w in enriched.all_items if w.name.startswith("synthetic_border:"))
        opened: list[str] = []
        spoken: list[str] = []
        ctrl = SimpleNamespace(
            _world_reader=SimpleNamespace(realm_context=lambda cid: (1, 2, 3, 4)),
            _map_atlas=None,
            _speech=SimpleNamespace(speak_interrupt=lambda m, **kw: spoken.append(m), play_activate=lambda: None, record_error=lambda *a, **kw: None),
            _executor=SimpleNamespace(open_find_title=lambda q: (opened.append(q), True)[1]),
            _realm_session=SimpleNamespace(key=(1, 100, 43617), intel=intel, token=(1, 2, 3, 4), expires=1e12, last_check=1e12, rendered=enriched),
        )
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(enriched,))

        # Enter -> county name pre-filled
        self.assertTrue(character_realm_flow.activate(ctrl, snap, enriched, border_btn, False))
        self.assertEqual(opened[-1], "Ajaccio")
        self.assertIn("Apro Trova Titolo per Ajaccio.", spoken[-1])

        # Shift+Enter -> ruler title pre-filled
        self.assertTrue(character_realm_flow.activate(ctrl, snap, enriched, border_btn, True))
        self.assertEqual(opened[-1], "Italia")
        self.assertIn("Apro Trova Titolo per Italia.", spoken[-1])


if __name__ == "__main__":
    unittest.main()
