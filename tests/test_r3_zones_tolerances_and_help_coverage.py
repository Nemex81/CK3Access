# -*- coding: UTF-8 -*-
"""Tests for Lotto R3 (PT-CK3-NG-R3): canonical zone order/titles, sort tolerances, and 242/242 help coverage."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import re
import sys
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
NEXTGEN_ROOT = TESTS_ROOT.parent
ADDON_ROOT = NEXTGEN_ROOT / "addon"
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.gameplay_classifier import (  # noqa: E402
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_MAIN,
    CANONICAL_ZONE_TITLE_TABS,
    ROW_SORT_TOL_CARD_PX,
    ROW_SORT_TOL_COMPACT_PX,
    ROW_SORT_TOL_STANDARD_PX,
    reading_order_key,
    sort_by_reading_order,
)
from appModules.ck3_core.help_catalog import (  # noqa: E402
    _WINDOW_FAMILY_TIPS,
    _resolve_family_fallback_tips,
    build_context_help_entries,
)
from appModules.ck3_core.models import (  # noqa: E402
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.window_catalog import SCREEN_TITLES  # noqa: E402


class R3ZonesTolerancesAndHelpCoverageTests(unittest.TestCase):
    def test_r31_r32_canonical_generic_narrative_and_trade_zone_order_and_titles(self) -> None:
        # Generic container with >= 4 items: tabs, main, search_and_filters, window_actions (no "footer")
        gen_nodes = (
            RawNode(1, "btn_ok", "CPdxGuiPushButton", WidgetKind.BUTTON, "Conferma", enabled=True, interactive=True, sort_x=40.0, sort_y=500.0, client_point=ScreenPoint(40, 500)),
            RawNode(2, "search_input", "CPdxGuiEditbox", WidgetKind.EDIT, "Cerca", enabled=True, interactive=True, sort_x=20.0, sort_y=60.0, client_point=ScreenPoint(20, 60)),
            RawNode(3, "item_b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Voce B", enabled=True, interactive=True, sort_x=30.0, sort_y=200.0, client_point=ScreenPoint(30, 200)),
            RawNode(4, "tab_1", "CPdxGuiPushButton", WidgetKind.TAB, "Scheda Uno", enabled=True, selected=True, interactive=True, sort_x=10.0, sort_y=20.0, client_point=ScreenPoint(10, 20)),
            RawNode(5, "item_a", "CPdxGuiPushButton", WidgetKind.BUTTON, "Voce A", enabled=True, interactive=True, sort_x=30.0, sort_y=150.0, client_point=ScreenPoint(30, 150)),
        )
        scrs, _, _ = classify_containers([RawContainer(10, "windows_layer", "unlisted_panel", gen_nodes)], include_labels=False)
        self.assertEqual(len(scrs), 1)
        gen = scrs[0]
        self.assertEqual([z.key for z in gen.zones], ["tabs", "main", "search_and_filters", "window_actions"])
        self.assertEqual(
            [z.title for z in gen.zones],
            [
                CANONICAL_ZONE_TITLE_TABS,
                CANONICAL_ZONE_TITLE_MAIN,
                CANONICAL_ZONE_TITLE_FILTERS,
                CANONICAL_ZONE_TITLE_ACTIONS,
            ],
        )

        # Narrative popup uses window_actions instead of legacy "footer"
        pop_nodes = (
            RawNode(11, "desc", "CPdxGuiTextbox", WidgetKind.LABEL, "Richiesta ricevuta.", interactive=False),
            RawNode(12, "accept", "CPdxGuiPushButton", WidgetKind.BUTTON, "Accetta", enabled=True, interactive=True, client_point=ScreenPoint(50, 200)),
            RawNode(13, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", enabled=True, interactive=True, client_point=ScreenPoint(90, 200)),
        )
        p_scrs, _, _ = classify_containers(
            [RawContainer(11, "confirmation", "call_ally_interaction_notification_window", pop_nodes)],
            include_labels=True,
        )
        p_keys = [z.key for z in p_scrs[0].zones]
        self.assertNotIn("footer", p_keys)
        self.assertEqual(p_keys[-1], "window_actions")

        # trade_market subwindow places main BEFORE search_and_filters BEFORE window_actions
        tm_nodes = (
            RawNode(21, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Mercato", interactive=False, path="/windows_layer/trade_market_window/header_text"),
            RawNode(22, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", enabled=True, interactive=True, path="/windows_layer/trade_market_window/button_close"),
            RawNode(23, "sort_profit", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ordina per profitto", enabled=True, interactive=True, path="/windows_layer/trade_market_window/tolls_subwindow/sort_profit"),
            RawNode(24, "toll_row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Dazio Cagliari +1.2", enabled=True, interactive=True, path="/windows_layer/trade_market_window/tolls_subwindow/toll_row"),
        )
        tm_scrs, _, _ = classify_containers([RawContainer(12, "windows_layer", "trade_market_window", tm_nodes)], include_labels=True)
        tolls = next(s for s in tm_scrs if s.screen_key == "trade_market_tolls_subwindow")
        self.assertEqual([z.key for z in tolls.zones], ["main", "search_and_filters"])
        self.assertEqual(tolls.zones[1].title, CANONICAL_ZONE_TITLE_FILTERS)

        # Verify zero legacy zone keys or non-canonical filter titles remain in ck3_core/
        core_dir = ADDON_ROOT / "appModules" / "ck3_core"
        legacy_patterns = (
            r'make_zone\(\s*["\']footer["\']',
            r'Ordinamento e Filtri',
            r'Ricerca, Filtri e Ordinamento',
            r'Ricerca, Ordinamento e Filtri',
            r'Ricerca e Strumenti',
            r'Ricerca e Preset',
            r'Elenco e Controlli',
            r'Categorie Impostazioni',
        )
        for pyf in core_dir.glob("*.py"):
            txt = pyf.read_text(encoding="utf-8")
            for pat in legacy_patterns:
                self.assertIsNone(re.search(pat, txt), f"Legacy zone pattern {pat!r} found in {pyf.name}")

    def test_r33_unified_reading_order_tolerances_and_nan_inf_safety(self) -> None:
        self.assertEqual(ROW_SORT_TOL_COMPACT_PX, 12.0)
        self.assertEqual(ROW_SORT_TOL_STANDARD_PX, 16.0)
        self.assertEqual(ROW_SORT_TOL_CARD_PX, 48.0)

        # Simulate action_items pair with 0.5px jitter: 16px tolerance preserves left-to-right order
        left = RawNode(1, "a", "CPdxGuiPushButton", WidgetKind.BUTTON, "Sinistra", sort_x=-206.0, sort_y=414.5)
        right = RawNode(2, "b", "CPdxGuiPushButton", WidgetKind.BUTTON, "Destra", sort_x=114.0, sort_y=414.0)
        pair = [right, left]
        sort_by_reading_order(pair, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        self.assertEqual([n.name for n in pair], ["a", "b"])

        # NaN and Inf never raise ValueError or OverflowError
        bad_nan = RawNode(3, "nan", "CPdxGuiPushButton", WidgetKind.BUTTON, "NaN", sort_x=float("nan"), sort_y=float("nan"))
        bad_inf = RawNode(4, "inf", "CPdxGuiPushButton", WidgetKind.BUTTON, "Inf", sort_x=float("-inf"), sort_y=float("inf"))
        self.assertEqual(reading_order_key(bad_nan, row_tol_px=ROW_SORT_TOL_STANDARD_PX), (0, 0.0))
        self.assertEqual(reading_order_key(bad_inf, row_tol_px=ROW_SORT_TOL_STANDARD_PX), (0, 0.0))
        self.assertEqual(reading_order_key(left, row_tol_px=0.0), reading_order_key(left, row_tol_px=ROW_SORT_TOL_STANDARD_PX))

        # No leftover / 14.0, / 20.0, / 24.0, / 45.0 row dividers in ck3_core/
        core_dir = ADDON_ROOT / "appModules" / "ck3_core"
        for pyf in core_dir.glob("*.py"):
            txt = pyf.read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r"sort_y\s*/\s*(?:14|20|24|45)(?:\.0)?\b", txt),
                f"Legacy sort_y tolerance found in {pyf.name}",
            )

    def test_r34_full_242_window_help_catalog_coverage_and_no_arrows(self) -> None:
        self.assertGreaterEqual(len(SCREEN_TITLES), 242)
        baseline_scr = ScreenDialog(dialog_id=0, screen_key="__unlisted_baseline__", title="Base", is_modal=False)
        _, base_entries = build_context_help_entries(baseline_scr)
        base_set = {e.format_speech() for e in base_entries}

        # Every cataloged screen key in SCREEN_TITLES must receive dedicated or family-resolved guidance
        for skey, stitle in SCREEN_TITLES.items():
            scr = ScreenDialog(dialog_id=1, screen_key=skey, title=stitle, is_modal=False)
            ctx_title, entries = build_context_help_entries(scr)
            self.assertTrue(ctx_title.startswith("Aiuto Contestuale:"), skey)
            extra = [e.format_speech() for e in entries if e.format_speech() not in base_set]
            self.assertTrue(len(extra) >= 1, f"Missing contextual help entries for {skey}")
            for e in entries:
                speech = e.format_speech()
                for arrow in ("->", "<-", "\u2192", "\u2190", "\u2194"):
                    self.assertNotIn(arrow, speech, f"Arrow {arrow} in help for {skey}")

        # High/medium priority families must have explicit entries in _WINDOW_FAMILY_TIPS
        for required_key in (
            "character_event",
            "letter_event",
            "duel_event",
            "character_interaction_confirmation_window",
            "declare_war_window",
            "army_window",
            "council_window",
            "war_overview_window",
            "siege_window",
            "menatarms_view",
            "knight_view",
            "title_election",
            "faith_conversion_window",
            "hybridize_culture_window",
            "dynasty_legacy_window",
            "ledger_window",
            "frontend_bookmarks",
            "encyclopedia",
        ):
            self.assertIn(required_key, _WINDOW_FAMILY_TIPS)

        # Fallback resolver also covers arbitrary event/interaction suffixes safely
        self.assertTrue(_resolve_family_fallback_tips("custom_mod_event"))
        self.assertTrue(_resolve_family_fallback_tips("custom_interaction_window"))

    def test_r3_ast_purity_and_bom_crlf_hygiene(self) -> None:
        forbidden = ("ctypes", "win32", "wx", "api", "ui", "speech", "gui", "versioninfo")
        core_dir = ADDON_ROOT / "appModules" / "ck3_core"
        for py in core_dir.rglob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for al in node.names:
                        top = al.name.split(".")[0].lower()
                        self.assertFalse(top in forbidden or top.startswith("win32") or top.startswith("nvda"), f"{py}: {al.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0].lower()
                    self.assertFalse(top in forbidden or top.startswith("win32") or top.startswith("nvda"), f"{py}: {node.module}")

        touched_files = [
            *sorted(core_dir.rglob("*.py")),
            REPO_ROOT / "docs" / "piani" / "completati" / "PIANO_CK3_NEXTGEN_R3_COERENZA_ZONE_TOLLERANZE_AIUTO.md",
            Path(__file__).resolve(),
        ]
        for fp in touched_files:
            raw = fp.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM present in {fp}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Lone LF present in {fp}")
            if fp.suffix == ".md":
                txt = raw.decode("utf-8")
                for arrow in ("->", "<-", "\u2192", "\u2190", "\u2194"):
                    self.assertNotIn(arrow, txt, f"Arrow {arrow} in {fp}")


if __name__ == "__main__":
    unittest.main()
