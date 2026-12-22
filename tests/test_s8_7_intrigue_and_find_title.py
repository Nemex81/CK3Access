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
        self.assertEqual([z.key for z in scr.zones], ["tabs", "schemes", "discovered_schemes", "countermeasures", "window_actions"])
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

    def test_s8_8_live_4k_intrigue_snapshot_no_fragmentation_and_clean_details(self) -> None:
        base = "/windows_layer/intrigue_window/CPdxGuiMarginWidget/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout/schemes/CPdxGuiVBoxLayout/my_own_schemes"
        h = base + "/my_hostile_schemes/my_own_hostile_schemes/my_own_scheme/CPdxGuiVBoxLayout"
        p = base + "/my_personal_schemes/my_own_personal_schemes/my_own_scheme/CPdxGuiVBoxLayout"
        cm_base = "/windows_layer/intrigue_window/scheme_countermeasure_icons/CPdxGuiContainer/CPdxGuiWidget"
        nodes = (
            RawNode(1, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/intrigue_window/header/button_close"),
            RawNode(2, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Intrigo", interactive=False),
            RawNode(3, "open_scheme_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Complotti", selected=True, interactive=True, path="/windows_layer/intrigue_window/tabs/open_scheme_tab"),
            RawNode(4, "open_hooks_and_secrets_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Ganci e Segreti", interactive=True, path="/windows_layer/intrigue_window/tabs/open_hooks_and_secrets_tab"),
            RawNode(5, "open_puppets_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Marionette", interactive=True, path="/windows_layer/intrigue_window/tabs/open_puppets_tab"),
            # 5 named countermeasures + 1 invalid/empty (Nessuna contromisura, active)
            RawNode(10, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ricompense per i Sussurri", interactive=True, path=cm_base + "/CPdxGuiPushButton"),
            RawNode(11, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Arresti Arbitrari", interactive=True, path=cm_base + "/CPdxGuiPushButton"),
            RawNode(12, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Rafforza le Sentinelle", interactive=True, path=cm_base + "/CPdxGuiPushButton"),
            RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Raddoppia le Guardie", interactive=True, path=cm_base + "/CPdxGuiPushButton"),
            RawNode(14, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ritiro dalla Vita Pubblica", interactive=True, path=cm_base + "/CPdxGuiPushButton"),
            RawNode(15, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, interactive=True, path=cm_base + "/CPdxGuiPushButton"),
            # Hostile advanced scheme WITHOUT [0] index (simulating legacy path) and huge vertical span (4K)
            RawNode(20, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Uccidere il Doux Gregorios", interactive=False, sort_y=200, path=h + "/my_own_scheme_header/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(21, "cancel_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, sort_y=200, path=h + "/my_own_scheme_header/cancel_button"),
            RawNode(22, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, sort_y=260, path=h + "/CPdxGuiHBoxLayout/scheme_target_portrait_and_countermeasure/CPdxGuiContainer/CPdxGuiContainer/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(23, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", interactive=True, sort_y=260, path=h + "/CPdxGuiHBoxLayout/scheme_target_portrait_and_countermeasure/CPdxGuiContainer/CPdxGuiContainer/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(24, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "-25", interactive=False, sort_y=320, path=h + "/CPdxGuiHBoxLayout/scheme_target_portrait_and_countermeasure/CPdxGuiContainer/CPdxGuiContainer/CPdxGuiWidget/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            RawNode(25, "", "CPdxGuiTextbox", WidgetKind.LABEL, "10%", interactive=False, sort_y=350, path=h + "/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/scheme_success_progressbar/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(26, "", "CPdxGuiTextbox", WidgetKind.LABEL, "30%", interactive=False, sort_y=350, path=h + "/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/scheme_success_progressbar/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(27, "speed", "CPdxGuiTextbox", WidgetKind.LABEL, "4 mesi fino alla prossima Fase", interactive=False, sort_y=400, path=h + "/CPdxGuiHBoxLayout/speed"),
            RawNode(28, "secrecy", "CPdxGuiTextbox", WidgetKind.LABEL, "3% di Segretezza (6 mese(i) di Grazia rimasto(i))", interactive=False, sort_y=450, path=h + "/CPdxGuiHBoxLayout/secrecy"),
            RawNode(29, "breaches", "CPdxGuiTextbox", WidgetKind.LABEL, "0 Falle su 5", interactive=False, sort_y=500, path=h + "/CPdxGuiHBoxLayout/breaches"),
            RawNode(30, "open_scheme_prep", "CPdxGuiPushButton", WidgetKind.BUTTON, "Esegui il Complotto, 0", interactive=True, sort_y=580, path=h + "/open_scheme_prep"),
            RawNode(31, "my_own_scheme_buttons", "CPdxGuiPushButton", WidgetKind.BUTTON, "0 su 5 spazi per agenti occupati", interactive=True, sort_y=660, path=h + "/my_own_scheme_buttons"),
            RawNode(32, "empty_slot", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, sort_y=760, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[0]/portrait_area/empty_slot"),
            RawNode(33, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Alibi", interactive=False, sort_y=800, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[0]/scheme_agent_info/CPdxGuiTextbox"),
            RawNode(34, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0", interactive=False, sort_y=820, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[0]/scheme_agent_info/scheme_agent_contribution/CPdxGuiTextbox"),
            RawNode(35, "empty_slot", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, sort_y=760, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[1]/portrait_area/empty_slot"),
            RawNode(36, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Vedetta", interactive=False, sort_y=800, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[1]/scheme_agent_info/CPdxGuiTextbox"),
            RawNode(37, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0", interactive=False, sort_y=820, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[1]/scheme_agent_info/scheme_agent_contribution/CPdxGuiTextbox"),
            RawNode(38, "empty_slot", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, sort_y=760, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[2]/portrait_area/empty_slot"),
            RawNode(39, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Assassino", interactive=False, sort_y=800, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[2]/scheme_agent_info/CPdxGuiTextbox"),
            RawNode(40, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0", interactive=False, sort_y=820, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[2]/scheme_agent_info/scheme_agent_contribution/CPdxGuiTextbox"),
            RawNode(41, "empty_slot", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, sort_y=760, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[3]/portrait_area/empty_slot"),
            RawNode(42, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Infiltrato", interactive=False, sort_y=800, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[3]/scheme_agent_info/CPdxGuiTextbox"),
            RawNode(43, "", "CPdxGuiTextbox", WidgetKind.LABEL, "0", interactive=False, sort_y=820, path=h + "/my_own_scheme_members/owner_member_grid/CPdxGuiWidget[3]/scheme_agent_info/scheme_agent_contribution/CPdxGuiTextbox"),
            # Personal basic scheme
            RawNode(50, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Corteggiare la Contessa Eufèmia", interactive=False, sort_y=1100, path=p + "/my_own_scheme_header/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(51, "cancel_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, sort_y=1100, path=p + "/my_own_scheme_header/cancel_button"),
            RawNode(52, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", interactive=True, sort_y=1180, path=p + "/CPdxGuiHBoxLayout/scheme_target_portrait_and_countermeasure/CPdxGuiContainer/CPdxGuiContainer/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(53, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "0", interactive=False, sort_y=1240, path=p + "/CPdxGuiHBoxLayout/scheme_target_portrait_and_countermeasure/CPdxGuiContainer/CPdxGuiContainer/CPdxGuiWidget/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            RawNode(54, "success_chance", "CPdxGuiTextbox", WidgetKind.LABEL, "13% di Probabilità di Successo", interactive=False, sort_y=1260, path=p + "/CPdxGuiHBoxLayout/success_chance"),
            RawNode(55, "speed", "CPdxGuiTextbox", WidgetKind.LABEL, "11 mesi al completamento", interactive=False, sort_y=1300, path=p + "/CPdxGuiHBoxLayout/speed"),
        )
        scr = classify_containers((RawContainer(600, "windows_layer", "intrigue_window", nodes),), include_labels=False)[0][0]
        self.assertEqual([z.key for z in scr.zones], ["tabs", "schemes", "discovered_schemes", "countermeasures", "window_actions"])
        self.assertEqual(scr.summary_text, "Complotti: 1 ostile, 1 personale, 0 scoperti. Contromisura: Nessuna contromisura.")

        sch_zone = next(z for z in scr.zones if z.key == "schemes")
        self.assertEqual(len(sch_zone.items), 2)
        hostile_lbl = sch_zone.items[0].label
        personal_lbl = sch_zone.items[1].label
        self.assertIn("Ostile: Uccidere il Doux Gregorios", hostile_lbl)
        self.assertIn("successo 10% (max 30%)", hostile_lbl)
        self.assertIn("3% di Segretezza", hostile_lbl)
        self.assertIn("0 su 5 agenti", hostile_lbl)
        self.assertNotIn("Ritratto personaggio", hostile_lbl)
        self.assertNotIn("Opzione 1", hostile_lbl)
        self.assertNotIn("Protetto da contromisura", hostile_lbl)

        self.assertIn("Personale: Corteggiare la Contessa Eufèmia", personal_lbl)
        self.assertIn("13% di Probabilità di Successo", personal_lbl)
        self.assertNotIn("Ritratto personaggio", personal_lbl)
        self.assertNotIn("Protetto da contromisura", personal_lbl)

        det_h = [d.label for d in scr.detail_items_for_group(sch_zone.items[0].group_key)]
        self.assertIn("Opinione bersaglio: -25", det_h[0])
        self.assertIn("0 Falle su 5", det_h[0])
        self.assertIn("Esegui il Complotto (0 vantaggi)", det_h)
        self.assertIn("0 su 5 spazi per agenti occupati", det_h)
        self.assertIn("Slot vuoto: Alibi, contributo 0 (Invio per assegnare agente)", det_h)
        self.assertIn("Slot vuoto: Vedetta, contributo 0 (Invio per assegnare agente)", det_h)
        self.assertIn("Slot vuoto: Assassino, contributo 0 (Invio per assegnare agente)", det_h)
        self.assertIn("Slot vuoto: Infiltrato, contributo 0 (Invio per assegnare agente)", det_h)
        self.assertEqual(sum(1 for x in det_h if x == "Apri scheda bersaglio"), 1)
        self.assertIn("Abbandona complotto: Uccidere il Doux Gregorios", det_h)

        cm_zone = next(z for z in scr.zones if z.key == "countermeasures")
        self.assertEqual(cm_zone.items[-1].label, "Nessuna contromisura (Attiva)")

    def test_s8_8_pdxgui_reader_indexes_scheme_vbox_and_propagates_countermeasure_parent_wb(self) -> None:
        import json
        import struct
        from unittest.mock import patch
        from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider
        from tests.test_v070_deferred_choice_options import FakeMemoryBackend, _write_cpdxarray, _write_msvc_std_str

        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        base = 0x140000000
        be = FakeMemoryBackend(exe_base=base)
        hdr = bytearray(0x1000)
        hdr[0:2] = b"MZ"
        e_lfanew = 0x100
        struct.pack_into("<I", hdr, 0x3C, e_lfanew)
        hdr[e_lfanew : e_lfanew + 4] = b"PE\x00\x00"
        struct.pack_into("<I", hdr, e_lfanew + 8, int(schema["pe_metadata"]["time_date_stamp"], 16))
        struct.pack_into("<I", hdr, e_lfanew + 4 + 20 + 56, int(schema["pe_metadata"]["size_of_image"], 16))
        be.write_at(base, bytes(hdr))
        vts = {k: base + int(v, 16) for k, v in schema["vtable_rvas"].items()}

        def make_w(cls_name: str, name: str, *, flags: int = 0x00, x: float = 10.0, y: float = 10.0, w: float = 48.0, h: float = 48.0, scale: float = 1.0, text: str | None = None, children: list[int] | None = None) -> int:
            sz = 0x490 if cls_name in ("CPdxGuiTextbox", "CPdxGuiEditbox") else 0x240
            wptr = be.alloc(sz)
            be.write_u64(wptr, 0, vts[cls_name])
            be._mem[wptr][0xD0] = flags
            be.write_f32(wptr, 0x110, scale)
            be.write_f32(wptr, 0x120, x)
            be.write_f32(wptr, 0x124, y)
            be.write_f32(wptr, 0x128, w)
            be.write_f32(wptr, 0x12C, h)
            _write_msvc_std_str(be, wptr, 0x1B8, name)
            if text is not None:
                _write_msvc_std_str(be, wptr, 0x450, text)
            if children is not None:
                _write_cpdxarray(be, wptr, 0xF0, children)
            return wptr

        # Scheme vbox with a single child MUST still emit my_own_scheme[0]
        s_title = make_w("CPdxGuiTextbox", "title", text="Assassinio", w=200, h=30)
        s_hdr = make_w("CPdxGuiHBoxLayout", "my_own_scheme_header", w=300, h=40, children=[s_title])
        s_card = make_w("CPdxGuiWidget", "my_own_scheme", w=300, h=200, children=[s_hdr])
        hostile_list = make_w("CPdxGuiVBoxLayout", "my_own_hostile_schemes", w=300, h=200, children=[s_card])

        # Countermeasure: CPdxGuiContainer (grandparent with DataContext) -> CPdxGuiWidget -> CPdxGuiPushButton
        cm_btn = make_w("CPdxGuiPushButton", "", flags=0x20, w=48, h=48)
        cm_mid = make_w("CPdxGuiWidget", "", w=50, h=50, children=[cm_btn])
        cm_container = make_w("CPdxGuiContainer", "", w=50, h=50, children=[cm_mid])
        cm_row = make_w("CPdxGuiHBoxLayout", "scheme_countermeasure_icons", w=200, h=60, children=[cm_container])

        intrigue_win = make_w("CPdxGuiWidget", "intrigue_window", w=800, h=600, children=[cm_row, hostile_list])
        win_layer = make_w("CPdxGuiWidget", "windows_layer", children=[intrigue_win])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=1.0, w=1920, h=1080, children=[win_layer])
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])
        gui_mgr = be.alloc(0x280)
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

        prov = PdxGuiMemoryProvider(backend=be)
        seen_ptrs: list[int] = []

        def fake_dc(wb: bytes, **kwargs) -> str:
            if struct.unpack_from("<Q", wb, 0)[0] == vts["CPdxGuiContainer"]:
                seen_ptrs.append(1)
                return "Arresti Arbitrari"
            return ""

        with patch.object(prov, "_resolve_datacontext_label", side_effect=fake_dc):
            snap = prov.read_snapshot(include_labels=False)
        self.assertEqual(snap.status, ProviderStatus.READY)
        raw_i = next(c for c in prov._last_raw_containers if c.root_name == "intrigue_window")
        self.assertTrue(any("/my_own_hostile_schemes/my_own_scheme[0]/" in n.path for n in raw_i.nodes))
        self.assertTrue(seen_ptrs)
        i_scr = snap.find_screen("intrigue_window")
        self.assertIsNotNone(i_scr)
        cm_zone = next(z for z in i_scr.zones if z.key == "countermeasures")
        self.assertEqual(cm_zone.items[0].label, "Arresti Arbitrari (Attiva)")


if __name__ == "__main__":
    unittest.main()
