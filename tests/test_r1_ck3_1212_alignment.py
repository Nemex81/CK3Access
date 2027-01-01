# -*- coding: UTF-8 -*-
"""Tests for Lotto R1 (PT-CK3-NG-R1): CK3 1.21.2 (Florin) functional alignment."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
NEXTGEN_ROOT = TESTS_ROOT.parent
ADDON_ROOT = NEXTGEN_ROOT / "addon"
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

import gui_offline_simulator as gs  # noqa: E402
from appModules.ck3_core.help_catalog import build_context_help_entries  # noqa: E402
from appModules.ck3_core.holding_classifier import _annotate_district_track  # noqa: E402
from appModules.ck3_core.models import RawContainer, RawNode, ScreenDialog, WidgetKind  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.text_cleaner import resolve_fallback_label  # noqa: E402


def _make_trade_window_container(*, auto_selected: bool, include_tab: bool = True, tab_label: str = "Rotte commerciali") -> RawContainer:
    nodes: list[RawNode] = []
    if include_tab:
        nodes.append(
            RawNode(
                widget_id=10,
                name="tab_trade_routes",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.TAB,
                label=tab_label,
                enabled=True,
                selected=True,
                interactive=True,
                sort_x=10.0,
                sort_y=10.0,
                path="/windows_layer/trade_window/tabs/tab_trade_routes",
            )
        )
    nodes.extend(
        [
            RawNode(
                widget_id=11,
                name="open_competitors_button",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Classifica concorrenti",
                enabled=True,
                selected=False,
                interactive=True,
                sort_x=50.0,
                sort_y=80.0,
                path="/windows_layer/trade_window/open_competitors_button",
            ),
            RawNode(
                widget_id=12,
                name="route_row_1",
                class_name="CPdxGuiButtonGroup",
                kind=WidgetKind.BUTTON_GROUP,
                label="Rotta: Cagliari - Genova, +2.4 oro",
                enabled=True,
                selected=False,
                interactive=True,
                sort_x=20.0,
                sort_y=200.0,
                path="/windows_layer/trade_window/routes_area/CPdxGuiScrollArea/route_row_1",
            ),
            RawNode(
                widget_id=13,
                name="automate_distribution_routes",
                class_name="CPdxGuiGfxTypeTogglePushButton",
                kind=WidgetKind.BUTTON,
                label="",
                enabled=True,
                selected=auto_selected,
                interactive=True,
                sort_x=20.0,
                sort_y=260.0,
                path="/windows_layer/trade_window/routes_area/automate_distribution_routes",
            ),
        ]
    )
    return RawContainer(1001, "windows_layer", "trade_window", tuple(nodes))


def _make_holding_with_districts_and_taxes() -> RawContainer:
    nodes = [
        RawNode(
            widget_id=201,
            name="header_county",
            class_name="CPdxGuiTextbox",
            kind=WidgetKind.LABEL,
            label="Contea di Cagliari",
            enabled=True,
            selected=False,
            interactive=False,
            sort_x=20.0,
            sort_y=10.0,
            path="/windows_layer/holding_view/county_header/header_county",
        ),
        RawNode(
            widget_id=202,
            name="tax_value_1",
            class_name="CPdxGuiTextbox",
            kind=WidgetKind.LABEL,
            label="oro 3.4",
            enabled=True,
            selected=False,
            interactive=False,
            sort_x=40.0,
            sort_y=60.0,
            path="/windows_layer/holding_view/holding_stats_sidebar/tutorial_highlight_holding_view_taxes_box/tax_value_1",
        ),
        RawNode(
            widget_id=203,
            name="tax_value_dup",
            class_name="CPdxGuiTextbox",
            kind=WidgetKind.LABEL,
            label="oro 5.0",
            enabled=True,
            selected=False,
            interactive=False,
            sort_x=40.0,
            sort_y=70.0,
            path="/windows_layer/holding_view/holding_stats_sidebar/tutorial_highlight_holding_view_taxes_box/tax_value_dup",
        ),
        RawNode(
            widget_id=204,
            name="district_button",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Distretto del Mercato",
            enabled=True,
            selected=False,
            interactive=True,
            sort_x=50.0,
            sort_y=120.0,
            path="/windows_layer/holding_view/holding_view_buildings_area/regular_districts/item_0/district_button",
        ),
        RawNode(
            widget_id=205,
            name="non_operational_district_button",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Distretto dei Villaggi",
            enabled=True,
            selected=False,
            interactive=True,
            sort_x=50.0,
            sort_y=180.0,
            path="/windows_layer/holding_view/holding_view_buildings_area/regular_districts/item_1/non_operational_district_button",
        ),
        RawNode(
            widget_id=206,
            name="district_button",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Chiesa enclave",
            enabled=True,
            selected=False,
            interactive=True,
            sort_x=50.0,
            sort_y=240.0,
            path="/windows_layer/holding_view/holding_view_buildings_area/regular_districts/item_2/district_button",
        ),
        RawNode(
            widget_id=207,
            name="district_button",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Distretto delle Mura",
            enabled=True,
            selected=False,
            interactive=True,
            sort_x=50.0,
            sort_y=300.0,
            path="/windows_layer/holding_view/holding_view_buildings_area/regular_districts/item_3/district_button",
        ),
    ]
    return RawContainer(2001, "windows_layer", "holding_view", tuple(nodes))


class TestR1Ck31212Alignment(unittest.TestCase):
    def test_automate_distribution_routes_off_and_on_with_guide_notice(self) -> None:
        self.assertEqual(resolve_fallback_label("automate_distribution_routes"), "Automatizza rotte di distribuzione")

        screens_off, _, _ = classify_containers([_make_trade_window_container(auto_selected=False)], include_labels=False)
        tw_off = next(s for s in screens_off if s.screen_key == "trade_window")
        routes_off = next(z for z in tw_off.zones if z.key == "routes_and_markets")
        first_off = next(it for it in routes_off.items if it.interactive)
        self.assertEqual(
            first_off.label,
            "Automatizza rotte di distribuzione: Disattiva (attiva per gestione mensile automatica)",
        )
        self.assertNotIn("selezionato", first_off.label.lower())

        # When active (IT tab, EN tab "Trade Routes", or without explicit TAB), it leads routes_and_markets and adds notice to guide
        for has_tab, t_lbl in ((True, "Rotte commerciali"), (True, "Trade Routes"), (False, "")):
            screens_on, _, _ = classify_containers(
                [_make_trade_window_container(auto_selected=True, include_tab=has_tab, tab_label=t_lbl)],
                include_labels=False,
            )
            tw_on = next(s for s in screens_on if s.screen_key == "trade_window")
            routes_on = next(z for z in tw_on.zones if z.key == "routes_and_markets")
            first_ctrl = next(it for it in routes_on.items if it.interactive)
            self.assertEqual(
                first_ctrl.label,
                "Automatizza rotte di distribuzione: Attiva (gestione manuale bloccata)",
            )
            self.assertNotIn("selezionato", first_ctrl.label.lower())
            all_labels = " | ".join(it.label for it in tw_on.all_items)
            self.assertIn("Automazione rotte di distribuzione attiva: creazione e modifica manuale bloccate.", all_labels)

    def test_district_urban_rural_annotation_idempotency_and_tax_dedupe(self) -> None:
        urban_samples = (
            "Distretto delle Gilde",
            "Guild District",
            "Sezione 3",
            "Distretto del Mercato",
            "Distretto di mercato",
            "Market District",
            "Distretto Portuale",
            "Enclave Religiosa",
            "Chiesa enclave",
            "Church Enclave",
            "Distretto delle moschee",
            "Mosque District",
            "Distretto Patrizio",
            "Distretto dei genitori",
            "Distretto dello Svago",
            "Distretto di intrattenimento",
            "Quartiere Residenziale",
        )
        rural_samples = (
            "Distretto della Comunità Religiosa",
            "Religious Community District",
            "Distretto delle Case Signorili",
            "Distretto delle case del maestro",
            "Manor Houses District",
            "Distretto dei Villaggi",
            "Distretto di Villaggio",
            "Villages District",
        )
        for name in urban_samples:
            out = _annotate_district_track(name)
            self.assertEqual(out, f"{name} (Urbano)")
            self.assertEqual(_annotate_district_track(out), out)
        for name in rural_samples:
            out = _annotate_district_track(name)
            self.assertEqual(out, f"{name} (Rurale)")
            self.assertEqual(_annotate_district_track(out), out)

        # Unknown / special districts remain untouched
        self.assertEqual(_annotate_district_track("Distretto delle Mura"), "Distretto delle Mura")
        self.assertEqual(_annotate_district_track("Governance District"), "Governance District")

        screens, _, _ = classify_containers([_make_holding_with_districts_and_taxes()], include_labels=False)
        hv = next(s for s in screens if s.screen_key == "holding_view")
        info_zone = next(z for z in hv.zones if z.key == "county_and_holding_info")
        holding_card = next(it for it in info_zone.items if it.name == "holding_summary_card")
        self.assertIn("Tasse 3.4", holding_card.label)
        self.assertNotIn("5.0", holding_card.label)

        dist_zone = next(z for z in hv.zones if z.key == "districts_and_buildings")
        labels = [it.label for it in dist_zone.items]
        self.assertIn("Distretto del Mercato (Urbano)", labels)
        self.assertIn("Distretto dei Villaggi (Rurale) (non operativo)", labels)
        self.assertIn("Chiesa enclave (Urbano)", labels)
        self.assertIn("Distretto delle Mura", labels)

    def test_holding_district_subwindow_modes_a_and_b_skip_subheader_and_annotate(self) -> None:
        # Mode B: potential_districts selection with district_type_subheader and right-side duplicate title
        mode_b = RawContainer(
            3001,
            "windows_layer",
            "holding_view",
            (
                RawNode(
                    widget_id=301,
                    name="header_text",
                    class_name="CPdxGuiTextbox",
                    kind=WidgetKind.LABEL,
                    label="Nuovo Distretto",
                    enabled=True,
                    selected=False,
                    interactive=False,
                    sort_x=10.0,
                    sort_y=10.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/header_text",
                ),
                RawNode(
                    widget_id=302,
                    name="cand_0",
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.BUTTON,
                    label="Distretto di mercato",
                    enabled=True,
                    selected=True,
                    interactive=True,
                    sort_x=20.0,
                    sort_y=60.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/potential_district_icons/cand_0",
                ),
                RawNode(
                    widget_id=303,
                    name="cand_1",
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.BUTTON,
                    label="Distretto dei Villaggi",
                    enabled=True,
                    selected=False,
                    interactive=True,
                    sort_x=20.0,
                    sort_y=110.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/potential_district_icons/cand_1",
                ),
                RawNode(
                    widget_id=304,
                    name="right_title",
                    class_name="CPdxGuiTextbox",
                    kind=WidgetKind.LABEL,
                    label="Distretto di mercato",
                    enabled=True,
                    selected=False,
                    interactive=False,
                    sort_x=200.0,
                    sort_y=60.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/right_panel/right_title",
                ),
                RawNode(
                    widget_id=305,
                    name="start_btn",
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.BUTTON,
                    label="Costruzioni",
                    enabled=True,
                    selected=False,
                    interactive=True,
                    sort_x=200.0,
                    sort_y=200.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/main_construction_button/start_btn",
                ),
            ),
        )
        screens_b, _, _ = classify_containers([mode_b], include_labels=False)
        hd_b = next(s for s in screens_b if s.screen_key == "holding_district_view")
        cands = next(z for z in hd_b.zones if z.key == "potential_districts")
        self.assertEqual([it.label for it in cands.items], ["Distretto di mercato (Urbano)", "Distretto dei Villaggi (Rurale)"])
        det_b = next(z for z in hd_b.zones if z.key == "district_selection_detail")
        sum_b = det_b.items[0].label
        self.assertEqual(sum_b.count("Distretto di mercato"), 1)
        self.assertIn("Selezionato: Distretto di mercato (Urbano)", sum_b)

        # Mode A: district_type_subheader must not overwrite building_name
        mode_a = RawContainer(
            3002,
            "windows_layer",
            "holding_view",
            (
                RawNode(
                    widget_id=401,
                    name="header_text",
                    class_name="CPdxGuiTextbox",
                    kind=WidgetKind.LABEL,
                    label="Distretto delle Gilde",
                    enabled=True,
                    selected=False,
                    interactive=False,
                    sort_x=10.0,
                    sort_y=10.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/header_text",
                ),
                RawNode(
                    widget_id=402,
                    name="district_type_subheader",
                    class_name="CPdxGuiTextbox",
                    kind=WidgetKind.LABEL,
                    label="Distretto urbano",
                    enabled=True,
                    selected=False,
                    interactive=False,
                    sort_x=10.0,
                    sort_y=35.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/district_type_subheader",
                ),
                RawNode(
                    widget_id=403,
                    name="building_name_lbl",
                    class_name="CPdxGuiTextbox",
                    kind=WidgetKind.LABEL,
                    label="Botteghe Artigiane",
                    enabled=True,
                    selected=False,
                    interactive=False,
                    sort_x=200.0,
                    sort_y=70.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/building_name_lbl",
                ),
                RawNode(
                    widget_id=404,
                    name="building_button",
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.BUTTON,
                    label="Botteghe Artigiane",
                    enabled=True,
                    selected=False,
                    interactive=True,
                    sort_x=20.0,
                    sort_y=100.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/buildings_grid/building_button",
                ),
                RawNode(
                    widget_id=405,
                    name="start_btn",
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.BUTTON,
                    label="Avvia costruzione",
                    enabled=True,
                    selected=False,
                    interactive=True,
                    sort_x=200.0,
                    sort_y=200.0,
                    path="/windows_layer/holding_view/CPdxGuiWindow/main_construction_button/start_btn",
                ),
            ),
        )
        screens_a, _, _ = classify_containers([mode_a], include_labels=False)
        hd_a = next(s for s in screens_a if s.screen_key == "holding_district_view")
        b_zone = next(z for z in hd_a.zones if z.key == "building_construction")
        self.assertIn("Distretto delle Gilde (Urbano)", b_zone.items[0].label)
        self.assertIn("Botteghe Artigiane", b_zone.items[0].label)
        btn_labels = [it.label for it in b_zone.items if it.interactive]
        self.assertTrue(any("Botteghe Artigiane" in lbl for lbl in btn_labels))
        self.assertFalse(any("Avvia costruzione: Distretto urbano" in lbl for lbl in btn_labels))

    def test_help_catalog_offline_1212_guis_ast_purity_and_bom_crlf(self) -> None:
        _, tw_entries = build_context_help_entries(
            ScreenDialog(dialog_id=1, screen_key="trade_window", title="Commercio", is_modal=False)
        )
        self.assertIn("Automatizza rotte di distribuzione", "\n".join(e.format_speech() for e in tw_entries))
        _, hv_entries = build_context_help_entries(
            ScreenDialog(dialog_id=2, screen_key="holding_view", title="Vista Contea e Dominio", is_modal=False)
        )
        self.assertIn("Urbano o Rurale", "\n".join(e.format_speech() for e in hv_entries))
        _, hd_entries = build_context_help_entries(
            ScreenDialog(dialog_id=3, screen_key="holding_district_view", title="Costruzione Distretto ed Edificio", is_modal=False)
        )
        self.assertIn("Urbano o Rurale", "\n".join(e.format_speech() for e in hd_entries))

        if gs.STEAM_CK3_GUI_DIR.is_dir():
            loc = gs.load_localization_map()
            for name in (
                "window_trade.gui",
                "window_trade_market.gui",
                "window_trade_route_planner.gui",
                "window_county_view.gui",
                "window_army.gui",
                "window_domicile.gui",
                "window_task_contract.gui",
                "interaction_declare_war.gui",
            ):
                conts = gs.simulate_gui_file(gs.STEAM_CK3_GUI_DIR / name, loc_map=loc)
                screens, _, _ = classify_containers(conts, include_labels=False)
                self.assertTrue(len(screens) >= 1, f"Empty classification on {name}")

        forbidden = ("ctypes", "win32", "wx", "api", "ui", "speech", "gui")
        for pyf in (ADDON_ROOT / "appModules" / "ck3_core").rglob("*.py"):
            tree = ast.parse(pyf.read_text(encoding="utf-8"), filename=str(pyf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0].lower()
                        self.assertNotIn(top, forbidden, f"Forbidden import {alias.name} in {pyf.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".", 1)[0].lower()
                    self.assertNotIn(top, forbidden, f"Forbidden import-from {node.module} in {pyf.name}")

        for p in (
            ADDON_ROOT / "appModules" / "ck3_core" / "text_cleaner.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "trade_windows_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "holding_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "help_catalog.py",
            REPO_ROOT / "docs" / "piani" / "completati" / "PIANO_CK3_NEXTGEN_R1_ALLINEAMENTO_1212.md",
            Path(__file__),
        ):
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {p}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Solo LF found in {p}")


if __name__ == "__main__":
    unittest.main()
