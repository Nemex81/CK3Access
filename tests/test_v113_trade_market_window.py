# -*- coding: UTF-8 -*-
"""Regression, Smart Hover, and live-replay tests for v1.1.3 trade_market_window classifier."""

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
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.text_cleaner import (  # noqa: E402
    needs_tooltip_enrichment,
    summarize_tooltip_for_item,
)


def _to_rc(cap_path: Path) -> list[RawContainer]:
    data = json.loads(cap_path.read_text(encoding="utf-8"))
    out = []
    for c in data["raw_containers"]:
        nodes = tuple(
            RawNode(
                widget_id=idx + 1,
                name=n.get("name") or "",
                class_name=n.get("class_name") or "",
                kind=WidgetKind(n.get("kind")),
                label=n.get("label") or "",
                enabled=bool(n.get("enabled", True)),
                selected=bool(n.get("selected", False)),
                interactive=bool(n.get("interactive", False)),
                client_point=ScreenPoint(*n["point"]) if n.get("point") else None,
                width=float((n.get("size") or [0.0, 0.0])[0]),
                height=float((n.get("size") or [0.0, 0.0])[1]),
                path=n.get("path") or "",
                scrollable=bool(n.get("scrollable", False)),
                sort_y=float((n.get("point") or [0, 0])[1]),
                sort_x=float((n.get("point") or [0, 0])[0]),
                edit_text=n.get("edit_text") or "",
            )
            for idx, n in enumerate(c["nodes"])
        )
        out.append(RawContainer(int(str(c["container_id"]), 16), c["layer_name"], c["root_name"], nodes))
    return out


class TestV113TradeMarketWindow(unittest.TestCase):
    def test_trade_goods_and_owner_smart_hover_merging(self) -> None:
        self.assertTrue(needs_tooltip_enrichment("Merce di base 1", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Merce di base, saldo +135", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Merce commerciale, saldo -6", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Stemma reame proprietario: Emiro Sawdan", kind_value="button_group"))
        self.assertTrue(
            needs_tooltip_enrichment("Ritratto: Proprietario del mercato, Emiro Sawdan (opinione -53)", kind_value="portrait")
        )

        lbl_saldo, _ = summarize_tooltip_for_item("Merce di base, saldo +135", "Grano. Merce commerciale. Eccedenza")
        self.assertEqual(lbl_saldo, "Grano (saldo +135). Merce commerciale. Eccedenza")

        lbl_empty, _ = summarize_tooltip_for_item("Merce commerciale 34", "Incenso. Merce commerciale.")
        self.assertEqual(lbl_empty, "Incenso. Merce commerciale")

    def test_replay_pid240_trade_market_captures_clean_4_zones(self) -> None:
        sdir = (
            (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
            / "docs"
            / "report"
            / "allegati"
            / "live_snapshots"
            / "sessioni"
            / "sessione_20261126_191852_v1.1.1_pid240"
        )
        files = [
            sdir / "001_191852_trade_market_window.json",
            sdir / "002_191901_trade_market_window.json",
            sdir / "003_191932_trade_market_window.json",
        ]
        for rf in files:
            if not rf.is_file():
                self.skipTest(f"Diagnostic fixture missing: {rf}")

        for rf in files:
            rc = _to_rc(rf)
            for inc in (False, True):
                scrs, _, _ = classify_containers(rc, include_labels=inc)
                tm = next(s for s in scrs if s.screen_key == "trade_market_window")
                self.assertEqual(tm.title, "Mercato Commerciale: Mercato Calabrese")
                self.assertEqual(
                    [z.key for z in tm.zones],
                    ["market_management", "market_deficits", "market_surpluses", "market_balanced", "window_actions"],
                )
                all_lbls = [it.label for it in tm.all_items]
                self.assertFalse(any(l.lower().startswith("opzione ") for l in all_lbls), f"Leaked Opzione in {rf.name}: {all_lbls}")
                for txt in all_lbls + [tm.summary_text]:
                    self.assertNotIn("-30,", txt)
                    self.assertNotIn(" -5,", txt)
                for it in tm.all_items:
                    self.assertFalse(
                        it.label.strip().lstrip("+-").isdigit(),
                        f"Bare numeric item in {rf.name} (inc={inc}): {it.label!r}",
                    )
                z1_lbls = [it.label for it in tm.zones[0].items]
                self.assertIn("Modalità vista: Quantità scambiabili", z1_lbls)
                self.assertIn("Avamposti commerciali: 0/3", z1_lbls)
                self.assertIn("Rotte di profitto: 0", z1_lbls)
                self.assertIn("Rotte di distribuzione: 0", z1_lbls)
                self.assertIn("Ritratto: Proprietario del mercato, Emiro Sawdan (opinione -53)", z1_lbls)
                self.assertIn("Stemma reame proprietario: Emiro Sawdan", z1_lbls)
                def_lbls = [it.label for it in tm.zones[1].items]
                sur_lbls = [it.label for it in tm.zones[2].items]
                self.assertIn("Merce di base: -15 (Base)", def_lbls)
                self.assertTrue(any("-6 (Varie)" in lbl for lbl in def_lbls), f"Missing -6 in deficits: {def_lbls}")
                self.assertIn("Merce di base: +135 (Base)", sur_lbls)
                self.assertIn("Merce commerciale: +100 (Commerciale)", sur_lbls)
                self.assertEqual(
                    [it.label for it in tm.zones[4].items],
                    ["Centra visuale sulla mappa", "Indietro", "Chiudi"],
                )

    def test_trade_market_scale_independence_1080p(self) -> None:
        base_pfx = "/middle/trade_market_window/main_content/CPdxGuiVBoxLayout"
        bal_pfx = f"{base_pfx}/market_balances_tutorial_uses_this"
        nodes = (
            RawNode(1, "button_go_to", "CPdxGuiPushButton", WidgetKind.BUTTON, "", enabled=True, interactive=True, client_point=ScreenPoint(513, 23), width=30, height=30, path=f"{base_pfx}/market_header/button_go_to", sort_x=513, sort_y=23),
            RawNode(2, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", enabled=True, interactive=True, client_point=ScreenPoint(573, 23), width=30, height=30, path=f"{base_pfx}/market_header/button_close", sort_x=573, sort_y=23),
            RawNode(3, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Mercato Napoletano", enabled=True, interactive=False, client_point=ScreenPoint(200, 30), width=300, height=32, path=f"{base_pfx}/market_header/lbl", sort_x=200, sort_y=30),
            RawNode(4, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Bilancio dei Merce commerciale di base", enabled=True, interactive=False, client_point=ScreenPoint(298, 472), width=500, height=32, path=f"{bal_pfx}/CPdxGuiVBoxLayout/CPdxGuiTextbox", sort_x=298, sort_y=472),
            RawNode(5, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", enabled=True, interactive=True, client_point=ScreenPoint(566, 472), width=32, height=32, path=f"{bal_pfx}/CPdxGuiVBoxLayout/CPdxGuiPushButton", sort_x=566, sort_y=472),
            RawNode(6, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "+15", enabled=True, interactive=True, client_point=ScreenPoint(110, 513), width=72, height=30, path=f"{bal_pfx}/CPdxGuiFlowContainer/CPdxGuiPushButton", sort_x=110, sort_y=513),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Bilancio dei Merce commerciale", enabled=True, interactive=False, client_point=ScreenPoint(298, 668), width=500, height=32, path=f"{bal_pfx}/CPdxGuiVBoxLayout/CPdxGuiTextbox", sort_x=298, sort_y=668),
            RawNode(8, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "-4", enabled=True, interactive=True, client_point=ScreenPoint(110, 709), width=72, height=30, path=f"{bal_pfx}/CPdxGuiFlowContainer/CPdxGuiPushButton", sort_x=110, sort_y=709),
        )
        scrs, _, _ = classify_containers([RawContainer(901, "middle", "trade_market_window", nodes)], include_labels=False)
        tm = scrs[0]
        self.assertEqual(tm.title, "Mercato Commerciale: Mercato Napoletano")
        self.assertEqual([z.key for z in tm.zones], ["market_management", "market_deficits", "market_surpluses", "window_actions"])
        self.assertEqual([it.label for it in tm.zones[1].items], ["Merce commerciale: -4 (Commerciale)"])
        self.assertEqual([it.label for it in tm.zones[2].items], ["Merce di base: +15 (Base)"])


if __name__ == "__main__":
    unittest.main()
