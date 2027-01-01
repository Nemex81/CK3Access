# -*- coding: UTF-8 -*-
"""Regression tests for v1.4.2 live PID 24568 fixes and 4K Smart Hover tuning."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
SESSION_24568_DIR = (
    REPO_ROOT
    / "docs"
    / "report"
    / "allegati"
    / "live_snapshots"
    / "sessioni"
    / "sessione_20261202_191846_v1.4.1_pid24568"
)
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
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
from appModules.ck3_core.quick_navigator import build_quick_nav_model  # noqa: E402
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.text_cleaner import needs_tooltip_enrichment, summarize_tooltip_for_item  # noqa: E402
import appModules.ck3_platform.action_executor as action_executor_mod  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


def _parse_hex_or_int(value: object) -> int:
    return value if isinstance(value, int) else int(str(value), 0)


def _replay_live_capture(capture_path: Path) -> ScreenDialog:
    payload = json.loads(capture_path.read_text(encoding="utf-8"))
    containers: list[RawContainer] = []
    for rc in payload.get("raw_containers", []):
        raw_nodes = tuple(
            RawNode(
                widget_id=_parse_hex_or_int(n["widget_id"]),
                name=n.get("name", ""),
                class_name=n.get("class_name", ""),
                kind=WidgetKind(n["kind"]),
                label=n.get("label", ""),
                enabled=bool(n.get("enabled", True)),
                selected=bool(n.get("selected", False)),
                interactive=bool(n.get("interactive", False)),
                client_point=ScreenPoint(*n["point"]) if n.get("point") else None,
                width=float(n["size"][0]) if n.get("size") else 0.0,
                height=float(n["size"][1]) if n.get("size") else 0.0,
                edit_text=n.get("edit_text", ""),
                path=n.get("path", ""),
                sort_x=float(n["point"][0]) if n.get("point") else 0.0,
                sort_y=float(n["point"][1]) if n.get("point") else 0.0,
                progress_val=n.get("progress_val"),
                is_dropdown_option=bool(n.get("is_dropdown_option", False)),
            )
            for n in rc.get("nodes", [])
        )
        enriched = enrich_and_aggregate_nodes(raw_nodes)
        containers.append(
            RawContainer(
                container_id=_parse_hex_or_int(rc["container_id"]),
                layer_name=rc.get("layer_name", ""),
                root_name=rc.get("root_name", ""),
                nodes=enriched,
                active_shortcuts=tuple(rc.get("active_shortcuts", [])),
            )
        )
    screens, _, _ = classify_containers(tuple(containers), include_labels=False)
    assert screens, f"No primary screens classified for {capture_path.name}"
    return screens[0]


class TestV142LivePid24568Fixes(unittest.TestCase):
    def test_pid24568_all_7_captures_have_zero_opzione_and_clean_zones(self) -> None:
        self.assertEqual(ADDON_VERSION, "2.1.0")
        capture_files = sorted(SESSION_24568_DIR.glob("00*.json"))
        self.assertEqual(len(capture_files), 7)

        for cap in capture_files:
            scr = _replay_live_capture(cap)
            all_labels = [w.label for z in scr.zones for w in z.items]
            opzione_hits = [lbl for lbl in all_labels if "opzione" in lbl.lower()]
            self.assertEqual(opzione_hits, [], msg=f"Residual Opzione in {cap.name}: {opzione_hits}")

            qn = build_quick_nav_model(scr)
            self.assertGreaterEqual(len(qn.entries), 30, msg=f"Too few QuickNav entries in {cap.name}")
            qn_opzione = [e.display_label for e in qn.entries if "opzione" in e.display_label.lower()]
            self.assertEqual(qn_opzione, [], msg=f"QuickNav Opzione in {cap.name}: {qn_opzione}")

            zone_keys = [z.key for z in scr.zones]
            if "frontend_bookmarks" in cap.name:
                self.assertEqual(zone_keys, ["epochs_and_bookmarks", "characters", "actions", "dlc_bar"])
                z_epoch, _, z_act, z_dlc = scr.zones
                self.assertEqual(z_epoch.items[0].name, "selected_epoch_summary")
                self.assertTrue(z_epoch.items[0].label.startswith("Epoca selezionata:"))
                act_labels = [w.label for w in z_act.items]
                self.assertIn("Difficoltà, Molto Facile, valore precedente", act_labels)
                self.assertIn("Difficoltà, Molto Facile, valore successivo", act_labels)
                dlc_labels = [w.label for w in z_dlc.items]
                self.assertEqual(dlc_labels, [f"DLC {i}" for i in range(1, 11)] + ["Elenco completo DLC"])
            else:
                self.assertEqual(zone_keys, ["lobby_actions", "selected_ruler", "tabs_and_map", "dlc_bar"])
                z_act, z_ruler, z_tabs, z_dlc = scr.zones
                act_labels = [w.label for w in z_act.items]
                self.assertIn("Crea il tuo Avventuriero", act_labels)
                self.assertIn("Crea la tua Famiglia Nobile", act_labels)
                self.assertIn("Difficoltà, Molto Facile, valore precedente", act_labels)
                self.assertIn("Difficoltà, Molto Facile, valore successivo", act_labels)
                tabs_labels = [w.label for w in z_tabs.items]
                self.assertIn("Altre modalità mappa (espandi o comprimi)", tabs_labels)
                self.assertEqual([w.label for w in z_dlc.items], [f"DLC {i}" for i in range(1, 9)] + ["Elenco completo DLC"])

                ruler_labels = [w.label for w in z_ruler.items]
                if "007_" in cap.name:
                    self.assertTrue(ruler_labels[0].startswith("Sovrano selezionato:"))
                    self.assertIn("Casata Ruzhe", ruler_labels[0])
                    self.assertIn("Stemma Casata: Ruzhe", ruler_labels)
                    self.assertIn("Ritratto: Erede", ruler_labels)
                    self.assertIn("Ritratto: Grande Capo Fuguzhi di Ruzheguo, 32", ruler_labels)
                    self.assertTrue(any(lbl.startswith("Tratto personalità 1") for lbl in ruler_labels))
                    self.assertIn("Tratto personalità 2 (virtù)", ruler_labels)
                    self.assertIn("Tratto personalità 3 (peccato)", ruler_labels)
                else:
                    self.assertEqual(len(ruler_labels), 1)
                    self.assertTrue(ruler_labels[0].startswith("Nessun sovrano selezionato sulla mappa (1 Gennaio, 867)"))

    def test_text_cleaner_dlc_custom_ruler_and_house_enrichment(self) -> None:
        self.assertTrue(needs_tooltip_enrichment("DLC 1"))
        self.assertTrue(needs_tooltip_enrichment("Crea sovrano speciale 1"))
        self.assertTrue(needs_tooltip_enrichment("Stemma Casata"))
        self.assertFalse(needs_tooltip_enrichment("Elenco completo DLC"))
        self.assertFalse(needs_tooltip_enrichment("Stemma Casata: Ruzhe"))

        merged_dlc, concise_dlc = summarize_tooltip_for_item(
            "DLC 1",
            "Tour e tornei\nEspansione principale\nClicca per visitare il negozio",
        )
        self.assertEqual(merged_dlc, "Tour e tornei. Espansione principale")
        self.assertEqual(concise_dlc, "Tour e tornei. Espansione principale")

        merged_cr, _ = summarize_tooltip_for_item(
            "Crea sovrano speciale 1",
            "Crea un avventuriero senza terra\nClicca per aprire il creatore",
        )
        self.assertEqual(merged_cr, "Crea un avventuriero senza terra")

    def test_hover_for_tooltip_fast_mode_captures_delayed_4k_tooltip_within_budget(self) -> None:
        class _DummyU32:
            def IsWindow(self, _hwnd) -> int:
                return 0

            def GetSystemMetrics(self, idx) -> int:
                return 3840 if idx in (0, 78) else 2160

            def SetCursorPos(self, _x, _y) -> int:
                return 1

            def SendInput(self, _n, _arr, _sz) -> int:
                return 1

            def PostMessageW(self, *_a) -> int:
                return 1

            def ClientToScreen(self, _hwnd, _pt) -> int:
                return 0

        orig_u32 = action_executor_mod._U32
        action_executor_mod._U32 = _DummyU32()
        try:
            exe = action_executor_mod.Win32ActionExecutor(viewport_getter=lambda: (3840, 2160), async_mode=False)
            w = WidgetNode(8801, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "DLC 1", client_point=ScreenPoint(2835, 2103))

            # Delayed 4K tooltip arriving around 190ms must succeed in fast_mode
            t_start = time.monotonic()

            def _delayed_tip() -> str:
                return "Tour e tornei" if (time.monotonic() - t_start) >= 0.19 else ""

            out_delayed: list[str] = []
            ok = exe.hover_for_tooltip(w, _delayed_tip, out_delayed.append, fast_mode=True)
            self.assertTrue(ok)
            self.assertEqual(out_delayed, ["Tour e tornei"])

            # Empty reads stay safely below the 0.30s fast-navigation budget across repeated runs
            for run_idx in range(3):
                out_empty: list[str] = []
                t0 = time.monotonic()
                ok_empty = exe.hover_for_tooltip(
                    WidgetNode(8810 + run_idx, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "DLC 2", client_point=ScreenPoint(2935, 2103)),
                    lambda: "",
                    out_empty.append,
                    fast_mode=True,
                )
                dt = time.monotonic() - t0
                self.assertTrue(ok_empty)
                self.assertEqual(out_empty, [""])
                self.assertLess(dt, 0.30)
        finally:
            action_executor_mod._U32 = orig_u32

    def test_cycle_screen_hints_zone_shortcut_only_when_multiple_zones(self) -> None:
        z1 = ScreenZone("lobby_actions", "Azioni Partita e Regole", (WidgetNode(1, "b1", "", WidgetKind.BUTTON, "Inizia"),))
        z2 = ScreenZone("selected_ruler", "Scheda Sovrano", (WidgetNode(2, "l1", "", WidgetKind.LABEL, "Nessun sovrano", interactive=False),))

        snap_multi_zone = UISnapshot(
            status=ProviderStatus.READY,
            screens=(ScreenDialog(1, "lobbyview", "Selezione Sovrano su Mappa", is_modal=False, zones=(z1, z2)),),
        )
        sink = FakeSpeechSink()
        speech = SpeechPipeline(sink)
        ctrl = AccessibilityController(FakeProvider(snap_multi_zone), FakeExecutor(), speech)
        ctrl._cycle_screen(snap_multi_zone)
        self.assertTrue(any("Alt più Freccia Destra o Sinistra" in msg for msg, _ in sink.speeches))

        sink.speeches.clear()
        snap_single_zone = UISnapshot(
            status=ProviderStatus.READY,
            screens=(ScreenDialog(2, "mainmenu", "Menu Principale", is_modal=False, zones=(z1,)),),
        )
        ctrl._cycle_screen(snap_single_zone)
        self.assertTrue(sink.speeches)
        self.assertFalse(any("Alt più Freccia Destra o Sinistra" in msg for msg, _ in sink.speeches))

    def test_label_stepper_pairs_skips_pair_without_contextual_label(self) -> None:
        raw_nodes = (
            RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", True, False, True, None, 80.0, 80.0, path="/_layer_/test/pair/a", sort_x=100.0, sort_y=500.0),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", True, False, True, None, 80.0, 80.0, path="/_layer_/test/pair/b", sort_x=190.0, sort_y=500.0),
        )
        enriched = enrich_and_aggregate_nodes(raw_nodes)
        labels = [n.label for n in enriched]
        self.assertFalse(any("valore precedente" in lbl or "valore successivo" in lbl for lbl in labels))


if __name__ == "__main__":
    unittest.main()
