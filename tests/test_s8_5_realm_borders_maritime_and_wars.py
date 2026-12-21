# -*- coding: UTF-8 -*-
"""Test unitari per S8.5 — Confini territoriali, confini marittimi, vicini oltremare Master-Detail e sintesi guerre."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import character_realm_flow  # noqa: E402
from appModules.ck3_core.character_realm_flow import (  # noqa: E402
    CharacterRealmIntel,
    RealmBorderEntry,
    VassalTerritoryEntry,
    enrich_character_window_realm_intel,
    is_realm_item,
)
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_platform.realm_reader import RealmReaderMixin  # noqa: E402


class TestS85RealmBordersMaritimeAndWars(unittest.TestCase):
    def test_cardinal_direction_orientation_ck3_atlas(self) -> None:
        self.assertEqual(RealmReaderMixin._cardinal_direction((1484.0, 2300.0), (1657.0, 2508.0)), "Nord-Est")  # Cagliari -> Roma
        self.assertEqual(RealmReaderMixin._cardinal_direction((1484.0, 2300.0), (1557.0, 2116.0)), "Sud")  # Cagliari -> Tunisi
        self.assertEqual(RealmReaderMixin._cardinal_direction((1484.0, 2300.0), (1478.0, 2429.0)), "Nord")  # Cagliari -> Gallura
        self.assertEqual(RealmReaderMixin._cardinal_direction((1484.0, 2300.0), (1452.0, 2332.0)), "Nord-Ovest")  # Cagliari -> Arborea

    def test_enrich_realm_intel_master_detail_maritime_and_activate(self) -> None:
        base_dlg = ScreenDialog(
            dialog_id=100,
            screen_key="character_window",
            subject_char_id=43617,
            title="Giudice",
            is_modal=False,
            zones=(
                ScreenZone(
                    "stats_and_traits",
                    "Sintesi",
                    (WidgetNode(1, "char_identity_card", "SummaryLabel", WidgetKind.LABEL, "Identità: Giudice", interactive=False, zone_key="stats_and_traits"),),
                ),
            ),
        )
        intel = CharacterRealmIntel(
            subject_char_id=43617,
            borders=(
                RealmBorderEntry(
                    201,
                    "Conte Ugo",
                    "c_gallura",
                    "Gallura",
                    ("c_gallura", "c_logudoro"),
                    ("Gallura", "Logudoro"),
                    neighbor_realm_size=2,
                    neighbor_age=34,
                    relation_kind="vassallo stesso signore",
                    direction="Nord",
                ),
            ),
            vassals=(VassalTerritoryEntry(301, "Barone Pietro", ("c_arborea",), ("Arborea",)),),
            sea_borders=(
                RealmBorderEntry(
                    401,
                    "Emiro Hasan",
                    "d_tunis",
                    "Tunisia",
                    ("c_tunis", "c_bizerte"),
                    ("Tunisi", "Biserta"),
                    neighbor_realm_size=6,
                    neighbor_age=48,
                    relation_kind="indipendente",
                    is_maritime=True,
                    direction="Sud",
                ),
            ),
            own_county_keys=("c_cagliari", "c_arborea"),
            own_county_names=("Cagliari", "Arborea"),
            coastal_county_names=("Cagliari", "Arborea"),
            total_realm_counties=2,
        )
        enriched = enrich_character_window_realm_intel(base_dlg, intel)
        rc_zone = next(z for z in enriched.zones if z.key == "realm_controls")
        rc_labels = [w.label for w in rc_zone.items]

        self.assertTrue(any("Riepilogo Territori: 2 contee totali (2 personali, 0 vassalli), 2 contee costiere, 1 vicini terrestri, 1 vicini oltremare" in l for l in rc_labels))
        self.assertTrue(any("Confini marittimi del reame: 2 contee costiere (Cagliari, Arborea)" in l for l in rc_labels))
        land_btn = next(w for w in rc_zone.items if w.name.startswith("synthetic_border:"))
        self.assertIn("vassallo stesso signore, 34 anni, 2 contee, a Nord", land_btn.label)
        sea_btn = next(w for w in rc_zone.items if w.name.startswith("synthetic_sea_border:"))
        self.assertIn("Vicino oltremare: Emiro Hasan, Tunisia", sea_btn.label)
        self.assertIn("indipendente, 48 anni, 6 contee, a Sud", sea_btn.label)

        # Master-Detail groups
        coast_det = enriched.detail_items_for_group("realm_coastal")
        self.assertEqual(len(coast_det), 2)
        land_det = enriched.detail_items_for_group("realm_border_0")
        self.assertEqual(len(land_det), 3)  # 2 counties + ruler title
        sea_det = enriched.detail_items_for_group("realm_sea_0")
        self.assertEqual(len(sea_det), 3)  # 2 coastal counties + ruler title

        # is_realm_item recognizes all new synthetic prefixes
        self.assertTrue(is_realm_item(sea_btn))
        self.assertTrue(is_realm_item(land_det[0]))
        self.assertTrue(is_realm_item(coast_det[0]))

        # activate() works on an entity_details item (not only top-level all_items)
        opened_queries: list[str] = []
        ctrl = SimpleNamespace(
            _world_reader=SimpleNamespace(realm_context=lambda cid: (1, 2, 3, 4)),
            _map_atlas=None,
            _speech=SimpleNamespace(speak_interrupt=lambda *a, **kw: None, play_activate=lambda: None, record_error=lambda *a, **kw: None),
            _executor=SimpleNamespace(open_find_title=lambda q: (opened_queries.append(q), True)[1]),
            _realm_session=SimpleNamespace(
                key=(1, 100, 43617),
                intel=intel,
                token=(1, 2, 3, 4),
                expires=1e12,
                last_check=1e12,
                rendered=enriched,
            ),
        )
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, screens=(enriched,))
        self.assertTrue(character_realm_flow.activate(ctrl, snap, enriched, sea_det[0], False))
        self.assertEqual(opened_queries, ["Tunisi"])

    def test_character_window_war_summary_in_identity_card(self) -> None:
        base = "/windows_layer/character_window/main_content"
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Re Pietro", interactive=False, path=f"{base}/character_name"),
            RawNode(2, "character_age", "CPdxGuiTextbox", WidgetKind.LABEL, "40", interactive=False, path=f"{base}/character_age"),
            RawNode(3, "war_0", "CPdxGuiPushButton", WidgetKind.BUTTON, "Guerra per Corsica +25%", path=f"{base}/diplomacy_items/item_0/war_0"),
            RawNode(4, "war_1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Guerra di difesa -10%", path=f"{base}/diplomacy_items/item_1/war_1"),
        )
        screen = classify_containers((RawContainer(700, "windows_layer", "character_window", nodes, subject_char_id=42),), include_labels=False)[0][0]
        id_card = next(w.label for w in screen.all_items if w.name == "char_identity_card")
        self.assertIn("In guerra (2 conflitti)", id_card)
        self.assertIn("In guerra (2 conflitti)", screen.summary_text)


if __name__ == "__main__":
    unittest.main()
