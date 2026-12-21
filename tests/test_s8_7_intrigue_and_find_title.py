# -*- coding: UTF-8 -*-
"""Test di contratto e integrazione per S8.7 — Intrigo (F7) Master-Detail e find_title_view Opzione 1."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import character_realm_flow  # noqa: E402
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
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform.pdxgui_datacontext_reader import _GDO_LOCALIZATION_IT  # noqa: E402


class _DummySink:
    def __init__(self, spoken: list[str]) -> None:
        self._spoken = spoken

    def speak(self, text: str, interrupt: bool = False) -> None:
        self._spoken.append(text)

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        return None


class _DummyProvider:
    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return UISnapshot(status=ProviderStatus.READY, pid=1, hwnd=1)

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def read_hovered_widget_id(self) -> int:
        return 0

    def is_widget_or_descendant(self, candidate_ptr: int, target_ptr: int, max_depth: int = 8) -> bool:
        return False

    def set_map_pins_enabled(self, enabled: bool) -> None:
        return None

    def close(self) -> None:
        return None


class _DummyExecutor:
    def click_widget(self, *args, **kwargs) -> bool:
        return True

    def click_screen_center(self, *args, **kwargs) -> bool:
        return True

    def scroll_widget(self, *args, **kwargs) -> bool:
        return True

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        return True


class TestS87IntrigueAndFindTitle(unittest.TestCase):
    def test_countermeasures_italian_localization_loaded(self) -> None:
        self.assertEqual(_GDO_LOCALIZATION_IT.get("bounties_for_whispers_t1"), "Ricompense per i Sussurri")
        self.assertEqual(_GDO_LOCALIZATION_IT.get("arbitrary_arrests_t2"), "Arresti Arbitrari")
        self.assertEqual(_GDO_LOCALIZATION_IT.get("strengthen_sentries_t3"), "Rafforza le Sentinelle")
        self.assertEqual(_GDO_LOCALIZATION_IT.get("redouble_guards_t4"), "Raddoppia le Guardie")
        self.assertEqual(_GDO_LOCALIZATION_IT.get("withdraw_from_view_t1"), "Ritiro dalla Vita Pubblica")
        self.assertEqual(_GDO_LOCALIZATION_IT.get("bribe_officials_t1"), "Corruzione degli Ufficiali")

    def test_row_aggregator_preserves_datacontext_and_fallback_labels(self) -> None:
        raw = (
            RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Raddoppia le Guardie", interactive=True, path="/windows_layer/intrigue_window/_icons/cm1"),
            RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/intrigue_window/_icons/cm2"),
            RawNode(3, "scheme_modifier_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Spia Esperta", interactive=True, path="/windows_layer/intrigue_window/my_own_scheme/scheme_modifier_icon"),
            RawNode(4, "scheme_modifier_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/intrigue_window/my_own_scheme/scheme_modifier_icon"),
        )
        by_id = {n.widget_id: n for n in enrich_and_aggregate_nodes(raw)}
        self.assertEqual(by_id[1].label, "Raddoppia le Guardie")
        self.assertEqual(by_id[2].label, "Contromisura intrigo 1")
        self.assertEqual(by_id[3].label, "Spia Esperta")
        self.assertEqual(by_id[4].label, "Modificatore complotto 1")

    def test_intrigue_schemes_tab_master_detail_and_cancel_button_inside_scheme(self) -> None:
        nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Intrigo", interactive=False),
            RawNode(2, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path="/windows_layer/intrigue_window/button_close"),
            RawNode(3, "open_scheme_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Complotti", selected=True, interactive=True, path="/windows_layer/intrigue_window/tabs/open_scheme_tab"),
            RawNode(4, "open_hooks_and_secrets_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Ganci e Segreti", selected=False, interactive=True, path="/windows_layer/intrigue_window/tabs/open_hooks_and_secrets_tab"),
            # Countermeasure + auto-assign
            RawNode(10, "cm_btn_active", "CPdxGuiPushButton", WidgetKind.BUTTON, "Raddoppia le Guardie", selected=True, interactive=True, sort_y=120, path="/windows_layer/intrigue_window/scheme_countermeasure_icons/cm_btn_active"),
            RawNode(11, "auto_assign", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Invita Automaticamente degli agenti", selected=False, interactive=True, sort_y=140, path="/windows_layer/intrigue_window/schemes_tab_vbox/auto_assign"),
            # Hostile advanced scheme
            RawNode(20, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Assassinio su Duca Guglielmo", interactive=False, sort_y=200, path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/my_own_scheme_header/title"),
            RawNode(21, "cancel_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Abbandona", interactive=True, sort_y=200, client_point=ScreenPoint(400, 200), path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/my_own_scheme_header/cancel_button"),
            RawNode(22, "marker0", "CPdxGuiTextbox", WidgetKind.LABEL, "0%", interactive=False, sort_y=220, path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/scheme_success_progressbar/marker0"),
            RawNode(23, "scheme_success_progressbar", "CPdxGuiProgressBar", WidgetKind.LABEL, "Successo", interactive=False, progress_val=65.0, progress_min=0.0, progress_max=100.0, sort_y=220, path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/scheme_success_progressbar"),
            RawNode(24, "secrecy", "CPdxGuiTextbox", WidgetKind.LABEL, "80% di segretezza", interactive=False, sort_y=240, path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/secrecy"),
            RawNode(25, "speed", "CPdxGuiTextbox", WidgetKind.LABEL, "40 giorni fino alla prossima fase", interactive=False, sort_y=250, path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/speed"),
            RawNode(26, "open_scheme_prep", "CPdxGuiPushButton", WidgetKind.BUTTON, "Apri preparazione", interactive=True, sort_y=260, client_point=ScreenPoint(200, 260), path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/open_scheme_prep"),
            RawNode(27, "my_own_scheme_buttons", "CPdxGuiPushButton", WidgetKind.BUTTON, "2 su 5", interactive=True, sort_y=270, client_point=ScreenPoint(200, 270), path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/my_own_scheme_buttons"),
            RawNode(28, "scheme_modifier_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Rete di Spie", interactive=True, sort_y=280, client_point=ScreenPoint(200, 280), path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/scheme_modifier_icon"),
            RawNode(29, "target_portrait", "CPdxGuiPortrait", WidgetKind.PORTRAIT, "Duca Guglielmo", interactive=True, sort_y=230, client_point=ScreenPoint(100, 230), path="/windows_layer/intrigue_window/my_hostile_schemes/my_own_scheme[0]/scheme_target_portrait_and_countermeasure/target_portrait"),
            # Personal basic scheme
            RawNode(40, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Influenzare su Papa Alessandro II", interactive=False, sort_y=400, path="/windows_layer/intrigue_window/my_personal_schemes/my_own_scheme[1]/my_own_scheme_header/title"),
            RawNode(41, "success_chance", "CPdxGuiTextbox", WidgetKind.LABEL, "78% di successo", interactive=False, sort_y=420, path="/windows_layer/intrigue_window/my_personal_schemes/my_own_scheme[1]/success_chance"),
            RawNode(42, "speed", "CPdxGuiTextbox", WidgetKind.LABEL, "6 mesi al completamento", interactive=False, sort_y=430, path="/windows_layer/intrigue_window/my_personal_schemes/my_own_scheme[1]/speed"),
            RawNode(43, "cancel_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Abbandona", interactive=True, sort_y=400, client_point=ScreenPoint(400, 400), path="/windows_layer/intrigue_window/my_personal_schemes/my_own_scheme[1]/my_own_scheme_header/cancel_button"),
        )
        scrs, _, _ = classify_containers((RawContainer(500, "windows_layer", "intrigue_window", nodes),), include_labels=True)
        scr = scrs[0]
        self.assertEqual([z.key for z in scr.zones], ["tabs", "countermeasures", "schemes", "discovered_schemes", "window_actions"])
        self.assertEqual(scr.summary_text, "Complotti: 1 ostile, 1 personale, 0 scoperti. Contromisura: Raddoppia le Guardie.")

        # window_actions must ONLY contain button_close (NO cancel_button!)
        wa_zone = next(z for z in scr.zones if z.key == "window_actions")
        self.assertEqual([w.name for w in wa_zone.items], ["button_close"])

        # discovered_schemes always emitted with empty message
        disc_zone = next(z for z in scr.zones if z.key == "discovered_schemes")
        self.assertEqual([w.label for w in disc_zone.items], ["Nessun complotto scoperto"])

        # schemes zone has 2 Master rows
        sch_zone = next(z for z in scr.zones if z.key == "schemes")
        self.assertEqual(len(sch_zone.items), 2)
        hostile_master = sch_zone.items[0]
        self.assertIn("Ostile: Assassinio su Duca Guglielmo", hostile_master.label)
        self.assertIn("successo 65%", hostile_master.label)
        self.assertNotIn("successo 0%", hostile_master.label)
        self.assertIn("80% di segretezza", hostile_master.label)

        personal_master = sch_zone.items[1]
        self.assertIn("Personale: Influenzare su Papa Alessandro II", personal_master.label)
        self.assertIn("78% di successo", personal_master.label)

        # Detail view for hostile scheme includes prep, agents, modifier, target, and cancel_button
        det = scr.detail_items_for_group(hostile_master.group_key)
        det_labels = [d.label for d in det]
        self.assertTrue(any(lbl == "Apri preparazione" for lbl in det_labels))
        self.assertTrue(any("Agenti:" in lbl for lbl in det_labels))
        self.assertTrue(any("Modificatore: Rete di Spie" in lbl for lbl in det_labels))
        self.assertTrue(any("Apri bersaglio: Duca Guglielmo" in lbl for lbl in det_labels))
        self.assertTrue(any("Abbandona complotto: Assassinio su Duca Guglielmo" in lbl for lbl in det_labels))

    def test_intrigue_empty_schemes_and_hooks_tab(self) -> None:
        empty_nodes = (
            RawNode(1, "open_scheme_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Complotti", selected=True, interactive=True),
            RawNode(2, "open_hooks_and_secrets_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Ganci e Segreti", selected=False, interactive=True),
            RawNode(3, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True),
        )
        scr_empty = classify_containers((RawContainer(501, "windows_layer", "intrigue_window", empty_nodes),), include_labels=False)[0][0]
        self.assertEqual([z.key for z in scr_empty.zones], ["tabs", "schemes", "discovered_schemes", "window_actions"])
        self.assertEqual(scr_empty.zones[1].items[0].label, "Nessun complotto attivo")
        self.assertEqual(scr_empty.zones[2].items[0].label, "Nessun complotto scoperto")
        self.assertEqual(scr_empty.summary_text, "Complotti: nessun complotto attivo, 0 scoperti. Contromisura: Nessuna.")

        hooks_nodes = (
            RawNode(1, "open_scheme_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Complotti", selected=False, interactive=True),
            RawNode(2, "open_hooks_and_secrets_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Ganci e Segreti", selected=True, interactive=True),
            RawNode(10, "hook_char", "CPdxGuiPortrait", WidgetKind.PORTRAIT, "Conte Matteo", interactive=True, path="/windows_layer/intrigue_window/my_hooks/hook_char"),
            RawNode(11, "blackmail_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ricatta", interactive=True, path="/windows_layer/intrigue_window/secrets_known_to_me/blackmail_button"),
            RawNode(12, "hook_me", "CPdxGuiPortrait", WidgetKind.PORTRAIT, "Duca Alberto", interactive=True, path="/windows_layer/intrigue_window/hooks_on_me/hook_me"),
        )
        scr_hooks = classify_containers((RawContainer(502, "windows_layer", "intrigue_window", hooks_nodes),), include_labels=True)[0][0]
        self.assertEqual([z.key for z in scr_hooks.zones], ["tabs", "my_hooks", "secrets_known_to_me", "hooks_on_me", "my_secrets"])
        self.assertIn("1 ganci tuoi, 1 segreti conosciuti, 1 ganci su di te, 0 segreti tuoi", scr_hooks.summary_text)
        self.assertEqual(scr_hooks.zones[4].items[0].label, "Nessun segreto tuo")

        # Test tab-switch contextual announcement
        spoken: list[str] = []
        ctrl = AccessibilityController(_DummyProvider(), _DummyExecutor(), SpeechPipeline(_DummySink(spoken)))
        character_realm_flow.announce_tab_switch(ctrl, scr_hooks, ("tabs", "open_hooks_and_secrets_tab", "Ganci e Segreti"), 1000)
        self.assertTrue(spoken)
        self.assertIn("1 ganci tuoi", spoken[-1])

    def test_intrigue_discovered_scheme_master_detail(self) -> None:
        nodes = (
            RawNode(1, "open_scheme_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Complotti", selected=True, interactive=True),
            RawNode(10, "disc_title", "CPdxGuiTextbox", WidgetKind.LABEL, "Assassinio contro di te", interactive=False, sort_y=200, path="/windows_layer/intrigue_window/discovered_schemes/known_schemes_grid/known_scheme[0]/disc_title"),
            RawNode(11, "disc_owner", "CPdxGuiPortrait", WidgetKind.PORTRAIT, "Conte Corso", interactive=True, sort_y=210, client_point=ScreenPoint(120, 210), path="/windows_layer/intrigue_window/discovered_schemes/known_schemes_grid/known_scheme[0]/disc_owner"),
        )
        scr = classify_containers((RawContainer(503, "windows_layer", "intrigue_window", nodes),), include_labels=True)[0][0]
        disc_zone = next(z for z in scr.zones if z.key == "discovered_schemes")
        self.assertEqual(len(disc_zone.items), 1)
        self.assertIn("Scoperto:", disc_zone.items[0].label)
        self.assertIn("Assassinio contro di te", disc_zone.items[0].label)
        self.assertIn("Conte Corso", disc_zone.items[0].label)
        self.assertIn("1 scoperto", scr.summary_text)
        self.assertGreaterEqual(len(scr.detail_items_for_group(disc_zone.items[0].group_key)), 1)

    def test_find_title_view_option_1_autofocus_and_timeout(self) -> None:
        spoken: list[str] = []
        ctrl = AccessibilityController(_DummyProvider(), _DummyExecutor(), SpeechPipeline(_DummySink(spoken)), clock_ms=lambda: 1000)
        ctrl._editing_mode = True
        character_realm_flow.arm_find_title_prefill(ctrl, "Nîmes", timeout_ms=2000)

        results_zone = ScreenZone(
            "results",
            "Risultati Titoli (2)",
            (
                WidgetNode(101, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Contea di Nîmes", interactive=True, zone_key="results"),
                WidgetNode(102, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Baronia di Nîmes", interactive=True, zone_key="results"),
            ),
        )
        search_zone = ScreenZone(
            "search_box",
            "Ricerca Titolo",
            (
                WidgetNode(100, "input", "CPdxGuiEditbox", WidgetKind.EDIT, "Cerca titolo", edit_text="Nîmes", has_native_focus=True, interactive=True, zone_key="search_box"),
            ),
        )
        scr = ScreenDialog(99, "find_title_view", "Trova Titolo", False, (search_zone, results_zone))
        handled = character_realm_flow.handle_find_title_prefill(ctrl, scr, 1200)
        self.assertTrue(handled)
        self.assertFalse(ctrl._editing_mode)
        self.assertEqual(ctrl._cursor_by_screen["find_title_view"], (1, 0))
        self.assertIn("Trovati 2 risultati.", spoken[-1])
        self.assertIn("Contea di Nîmes", spoken[-1])

        # Timeout with 0 results
        spoken.clear()
        ctrl._editing_mode = True
        character_realm_flow.arm_find_title_prefill(ctrl, "Atlantide", timeout_ms=500)
        empty_scr = ScreenDialog(99, "find_title_view", "Trova Titolo", False, (search_zone,))
        self.assertFalse(character_realm_flow.handle_find_title_prefill(ctrl, empty_scr, 1200))
        self.assertTrue(character_realm_flow.handle_find_title_prefill(ctrl, empty_scr, 1600))
        self.assertFalse(ctrl._editing_mode)
        self.assertIn("Nessun risultato trovato per Atlantide.", spoken[-1])


if __name__ == "__main__":
    unittest.main()
