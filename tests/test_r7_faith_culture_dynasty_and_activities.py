# -*- coding: UTF-8 -*-
"""Regression tests for Lotto R7: secondary Faith, Culture, Dynasty, Lists, Activities, Travel & Tournament windows."""

from __future__ import annotations

import pathlib
import re
import sys
import unittest

TESTS_DIR = pathlib.Path(__file__).resolve().parent
ADDON_DIR = TESTS_DIR.parent / "addon" / "appModules"
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))

from ck3_core.dynasty_activities_secondary_classifier import DYNASTY_ACTIVITIES_SECONDARY_ROOTS
from ck3_core.faith_culture_secondary_classifier import FAITH_CULTURE_SECONDARY_ROOTS
from ck3_core.help_catalog import _WINDOW_FAMILY_TIPS, build_context_help_entries
from ck3_core.models import RawContainer, RawNode, ScreenDialog, WidgetKind
from ck3_core.screen_classifier import classify_containers
from ck3_core.strategy_and_dlc_classifier import PHASE6_ACTIVITIES_COURT_ROOTS
from ck3_core.window_catalog import SCREEN_TITLES

_SYNTH_LABEL_RE = re.compile(r"^(?:Opzione|Scheda|Opzione\s+aspirazione\s+casata)\s+\d+$", re.IGNORECASE)


def _node(
    wid: int,
    name: str,
    kind: WidgetKind,
    path: str,
    label: str = "",
    *,
    cls: str = "CPdxGuiPushButton",
    interactive: bool = True,
    x: float = 100.0,
    y: float = 100.0,
    w: float = 200.0,
    h: float = 36.0,
    shortcut: str = "",
    tooltip: str = "",
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name=cls,
        kind=kind,
        path=path,
        label=label,
        enabled=True,
        interactive=interactive,
        sort_x=x,
        sort_y=y,
        width=w,
        height=h,
        shortcut_hint=shortcut,
        static_tooltip=tooltip,
    )


def _classify(root: str, nodes: tuple[RawNode, ...], *, include_labels: bool = False):
    c = RawContainer(
        container_id=0x7000 + abs(hash(root)) % 1000,
        layer_name="windows",
        root_name=root,
        nodes=nodes,
    )
    screens, _, _ = classify_containers((c,), include_labels=include_labels)
    return screens[0]


def _all_widgets(dialog):
    return [item for z in dialog.zones for item in z.items]


class TestR7FaithAndCultureSecondary(unittest.TestCase):
    def test_r7_faith_and_culture_roots_count(self):
        self.assertEqual(len(FAITH_CULTURE_SECONDARY_ROOTS), 10)
        self.assertEqual(len(DYNASTY_ACTIVITIES_SECONDARY_ROOTS), 19)

    def test_holy_site_and_creation_real_buttons_and_slots(self):
        hs_nodes = (
            _node(1, "name_held", WidgetKind.LABEL, "/holy_site_window/name_held", "Sito Sacro di Roma", cls="text_single", interactive=False, y=40),
            _node(2, "faith_name", WidgetKind.LABEL, "/holy_site_window/faith_name", "Cattolicesimo", cls="text_single", interactive=False, y=60),
            _node(3, "enshrined_artifact_button", WidgetKind.BUTTON, "/holy_site_window/holy_site_slots/item_1/enshrined_artifact_button", "Corona Ferrea", y=120),
            _node(4, "", WidgetKind.BUTTON, "/holy_site_window/holy_site_slots/item_1/holy_site_remove_artifact", "holy_site_remove_artifact", y=125),
            _node(5, "remove_button", WidgetKind.LABEL, "/holy_site_window/holy_site_slots/item_1/remove_button", "", cls="icon", interactive=False, y=125),
            _node(6, "artifact_item", WidgetKind.BUTTON, "/holy_site_window/equippable_artifacts_list/artifact_item", "Calice Consacrato", y=240),
            _node(7, "button_close", WidgetKind.BUTTON, "/holy_site_window/header_pattern/button_close", "Chiudi", y=20),
        )
        hs_dlg = _classify("holy_site_window", hs_nodes)
        zones = {z.key: z for z in hs_dlg.zones}
        self.assertIn("holy_slots", zones)
        self.assertIn("candidates_and_artifacts", zones)
        slot_labels = [w.label for w in zones["holy_slots"].items]
        self.assertTrue(any("Rimuovi artefatto consacrato" in lbl for lbl in slot_labels))
        self.assertFalse(any(w.name == "remove_button" for w in _all_widgets(hs_dlg)))

        hsc_nodes = (
            _node(10, "type_btn", WidgetKind.BUTTON, "/holy_site_creation_window/available_holy_site_types_list/type_btn", "Cattedrale Locale", y=110),
            _node(11, "title_button", WidgetKind.BUTTON, "/holy_site_creation_window/equippable_artifacts_list/title_button", "Baronia di Velletri", y=160),
            _node(12, "", WidgetKind.BUTTON, "/holy_site_creation_window/button_primary", "HOLY_SITE_CREATION_ACTION_BUTTON_CREATE", cls="button_primary", y=420),
            _node(13, "button_close", WidgetKind.BUTTON, "/holy_site_creation_window/header_pattern/button_close", "Chiudi", y=20),
        )
        hsc_dlg = _classify("holy_site_creation_window", hsc_nodes)
        hsc_labels = [w.label for w in _all_widgets(hsc_dlg)]
        self.assertIn("Consacra nuovo luogo sacro", hsc_labels)
        self.assertIn("candidates_and_artifacts", {z.key for z in hsc_dlg.zones})

    def test_rite_faith_conversion_personal_beliefs_and_ghw_target(self):
        rite_nodes = (
            _node(20, "faith_name", WidgetKind.LABEL, "/rite_creation_window/left_side/faith_name", "Rito Ambrosiano", cls="text_single", interactive=False, y=50),
            _node(21, "faith_name_edit", WidgetKind.EDIT, "/rite_creation_window/name_selection/faith_name_edit", "Nome Fede", cls="CPdxGuiEditBox", y=100),
            _node(22, "tenet_btn", WidgetKind.BUTTON, "/rite_creation_window/tenets_grid/tenet_btn", "Poverta Monastica", y=140),
            _node(23, "doc_btn", WidgetKind.BUTTON, "/rite_creation_window/doctrines_grid_marriage/doc_btn", "Monogamia", y=200),
            _node(24, "done", WidgetKind.BUTTON, "/rite_creation_window/subpanel/done", "DONE", y=260),
            _node(25, "create_faith", WidgetKind.BUTTON, "/rite_creation_window/right_side/create_faith", "Crea Rito", y=340),
            _node(26, "button_close", WidgetKind.BUTTON, "/rite_creation_window/header_pattern/button_close", "Chiudi", y=20),
        )
        rite_dlg = _classify("rite_creation_window", rite_nodes)
        rite_zones = {z.key: z for z in rite_dlg.zones}
        self.assertNotIn("tabs", rite_zones)
        self.assertNotIn("search_and_filters", rite_zones)
        self.assertIn("naming", rite_zones)
        self.assertEqual([w.name for w in rite_zones["naming"].items], ["faith_name_edit"])
        self.assertIn("tenets_and_doctrines", rite_zones)
        self.assertEqual([w.name for w in rite_zones["window_actions"].items], ["button_close"])

        fc_nodes = (
            _node(30, "old_faith_tolerance", WidgetKind.BUTTON, "/faith_conversion_window/old_faith_tolerance/tol_btn", "Tolleranza Astraea", y=180),
            _node(31, "create_faith", WidgetKind.BUTTON, "/faith_conversion_window/create_faith", "Converti Reame", y=360),
            _node(32, "button_close", WidgetKind.BUTTON, "/faith_conversion_window/header/button_close", "Chiudi", y=20),
        )
        fc_dlg = _classify("faith_conversion_window", fc_nodes)
        self.assertIn("cost_and_consequences", {z.key for z in fc_dlg.zones})

        pb_nodes = (
            _node(40, "", WidgetKind.TAB, "/window_personal_beliefs/tabs/tab_1", "", cls="CPdxGuiPushButton", y=80, x=100),
            _node(41, "", WidgetKind.TAB, "/window_personal_beliefs/tabs/tab_2", "", cls="CPdxGuiPushButton", y=80, x=260),
            _node(42, "slot_1", WidgetKind.BUTTON, "/window_personal_beliefs/personal_tenets_tutorial_uses_this/slot_1", "Ascetismo", y=180),
            _node(43, "button_close", WidgetKind.BUTTON, "/window_personal_beliefs/header_pattern/button_close", "Chiudi", y=20),
        )
        pb_dlg = _classify("window_personal_beliefs", pb_nodes)
        pb_tabs = [w.label for w in dict((z.key, z) for z in pb_dlg.zones)["tabs"].items]
        self.assertEqual(pb_tabs, ["Scheda Dogmi personali", "Scheda Dottrine personali"])

        # Real vbox titles_grid emits unindexed /title_button/ paths across multiple cards
        ghw_nodes = (
            _node(50, "text", WidgetKind.LABEL, "/change_ghw_target_window/titles_scroll_area/titles_grid/title_button/text", "Regno di Gerusalemme", cls="text_single", interactive=False, y=150),
            _node(51, "defenders_label", WidgetKind.LABEL, "/change_ghw_target_window/titles_scroll_area/titles_grid/title_button/defenders_label", "3 difensori", cls="text_single", interactive=False, y=170),
            _node(52, "", WidgetKind.BUTTON, "/change_ghw_target_window/titles_scroll_area/titles_grid/title_button/button_standard", "SELECT", y=215),
            _node(55, "text", WidgetKind.LABEL, "/change_ghw_target_window/titles_scroll_area/titles_grid/title_button/text", "Regno di Siria", cls="text_single", interactive=False, y=310),
            _node(56, "defenders_label", WidgetKind.LABEL, "/change_ghw_target_window/titles_scroll_area/titles_grid/title_button/defenders_label", "5 difensori", cls="text_single", interactive=False, y=330),
            _node(57, "", WidgetKind.BUTTON, "/change_ghw_target_window/titles_scroll_area/titles_grid/title_button/button_standard", "SELECT", y=375),
            _node(53, "confirm_button", WidgetKind.BUTTON, "/change_ghw_target_window/confirm_button", "Conferma cambio", y=480),
            _node(54, "button_close", WidgetKind.BUTTON, "/change_ghw_target_window/header_pattern/button_close", "Chiudi", y=20),
        )
        ghw_dlg = _classify("change_ghw_target_window", ghw_nodes)
        targets = dict((z.key, z) for z in ghw_dlg.zones)["targets"].items
        target_labels = [w.label for w in targets if w.interactive]
        self.assertEqual(len(target_labels), 2)
        self.assertIn("Regno di Gerusalemme", target_labels[0])
        self.assertNotIn("Siria", target_labels[0])
        self.assertIn("Regno di Siria", target_labels[1])
        self.assertNotIn("Gerusalemme", target_labels[1])
        self.assertFalse(any(_SYNTH_LABEL_RE.match(w.label) for w in _all_widgets(ghw_dlg)))

    def test_culture_hybridize_diverge_tradition_and_pillar(self):
        hyb_nodes = (
            _node(60, "", WidgetKind.TAB, "/hybridize_culture_window/tab_buttons/t1", "", cls="button_tab", y=70, x=80),
            _node(61, "", WidgetKind.TAB, "/hybridize_culture_window/tab_buttons/t2", "", cls="button_tab", y=70, x=220),
            _node(62, "culture_name", WidgetKind.BUTTON, "/hybridize_culture_window/left_side/culture_name", "Cultura Normanno-Sicula", y=120),
            _node(63, "reset", WidgetKind.LABEL, "/hybridize_culture_window/left_side/culture_name/reset", "Reset", cls="icon", interactive=False, y=120),
            _node(64, "trad_pick", WidgetKind.BUTTON, "/hybridize_culture_window/tradtions_tab_content/tradtions_scrollbox/trad_pick", "Cavalleria Errante", y=200),
            _node(65, "create_culture", WidgetKind.BUTTON, "/hybridize_culture_window/create_culture", "Forma Cultura Ibrida", y=420),
        )
        hyb_dlg = _classify("hybridize_culture_window", hyb_nodes)
        zones = {z.key: z for z in hyb_dlg.zones}
        self.assertEqual([w.label for w in zones["tabs"].items], ["Scheda Pilastri", "Scheda Tradizioni"])
        self.assertTrue(any(w.name == "trad_pick" for w in zones["pillars_and_traditions"].items))

        div_nodes = (
            _node(70, "pillars_pick", WidgetKind.BUTTON, "/diverge_culture_window/pillars tab/pillars_pick", "Etos Bellicoso", y=180),
            _node(71, "", WidgetKind.BUTTON, "/diverge_culture_window/tradition_selection/vbox/hbox/btn", "Militari", y=220, shortcut="1"),
            _node(72, "done", WidgetKind.BUTTON, "/diverge_culture_window/tradition_selection/done", "CANCEL", y=260),
            _node(73, "create_culture", WidgetKind.BUTTON, "/diverge_culture_window/create_culture", "Divergi Cultura", y=420),
        )
        div_dlg = _classify("diverge_culture_window", div_nodes)
        div_zones = {z.key: z for z in div_dlg.zones}
        self.assertIn("tabs", div_zones)
        self.assertTrue(any(w.label == "Militari" for w in div_zones["tabs"].items))
        self.assertIn("Annulla scelta tradizione", [w.label for w in _all_widgets(div_dlg)])

        add_nodes = (
            _node(80, "cat_1", WidgetKind.TAB, "/add_tradition_window/add_tradition_category", "Militari", cls="button_tab", y=70),
            _node(81, "trad_1", WidgetKind.BUTTON, "/add_tradition_window/tradition_selection/trad_1", "Balestrieri Esperti", y=180),
            _node(82, "done", WidgetKind.BUTTON, "/add_tradition_window/done", "DONE", cls="button_primary", y=380),
            _node(83, "decline_button", WidgetKind.BUTTON, "/add_tradition_window/decline_button", "CANCEL", y=380, x=240),
        )
        add_dlg = _classify("add_tradition_window", add_nodes)
        add_zones = {z.key: z for z in add_dlg.zones}
        self.assertEqual([w.name for w in add_zones["window_actions"].items], ["decline_button"])
        self.assertTrue(any(w.name == "done" and w.label == "Conferma selezione" for w in add_zones["main"].items))

        pil_nodes = (
            _node(90, "pil_1", WidgetKind.BUTTON, "/replace_pillar_window/pillar_selection/pil_1", "Etos Cortese", y=180),
            _node(91, "done", WidgetKind.BUTTON, "/replace_pillar_window/done", "DONE", cls="button_primary", y=380),
            _node(92, "decline_button", WidgetKind.BUTTON, "/replace_pillar_window/decline_button", "CANCEL", y=380, x=240),
        )
        pil_dlg = _classify("replace_pillar_window", pil_nodes)
        self.assertEqual([w.name for w in dict((z.key, z) for z in pil_dlg.zones)["window_actions"].items], ["decline_button"])


class TestR7DynastyAndActivitiesSecondary(unittest.TestCase):
    def test_story_textual_windows_preserve_records_without_include_labels(self):
        # Multiline description > 40px + level label under spacer must stay grouped into one history record
        hrh_nodes = (
            _node(100, "house_relation_change_description", WidgetKind.LABEL, "/window_house_relation_history/house_relation_changes/vbox/hbox/house_relation_change_description", "Alleanza matrimoniale duratura tra le due casate reali", cls="text_multi", interactive=False, x=50, y=120),
            _node(101, "house_relation_change_amount", WidgetKind.LABEL, "/window_house_relation_history/house_relation_changes/vbox/hbox/house_relation_change_amount", "+15%", cls="text_single", interactive=False, x=300, y=120),
            _node(102, "house_relation_change_date", WidgetKind.LABEL, "/window_house_relation_history/house_relation_changes/vbox/vbox/house_relation_change_date", "1071.4.12", cls="text_single", interactive=False, x=420, y=120),
            _node(104, "", WidgetKind.LABEL, "/window_house_relation_history/house_relation_changes/vbox/text_single", "Amicizia", cls="text_single", interactive=False, x=50, y=185),
            _node(103, "button_close", WidgetKind.BUTTON, "/window_house_relation_history/header_pattern/button_close", "Chiudi", y=20),
        )
        hrh_dlg = _classify("window_house_relation_history", hrh_nodes, include_labels=False)
        hrh_items = [w.label for w in dict((z.key, z) for z in hrh_dlg.zones)["history_entries"].items]
        self.assertEqual(len(hrh_items), 1)
        self.assertTrue("Alleanza matrimoniale" in hrh_items[0] and "+15%" in hrh_items[0] and "1071.4.12" in hrh_items[0] and "Amicizia" in hrh_items[0])

        # memory_info_text & button_copy/button_pin stay in main; paper_contract memories go to memories
        mem_nodes = (
            _node(115, "memory_info_text", WidgetKind.LABEL, "/memories_window/memory_info_text", "12 ricordi di Re Ruggero", cls="text_multi", interactive=False, y=90),
            _node(110, "", WidgetKind.LABEL, "/memories_window/paper_contract/text_multi", "Incoronazione a Palermo (1075)", cls="text_multi", interactive=False, y=280),
            _node(111, "is_dead", WidgetKind.LABEL, "/memories_window/is_dead", "Dead", cls="icon", interactive=False, y=140),
            _node(112, "sort_order", WidgetKind.DROPDOWN, "/memories_window/sort_order", "Ordine cronologico", y=80),
            _node(116, "", WidgetKind.BUTTON, "/memories_window/hbox/button_copy", "Copia negli appunti", y=45, x=300),
            _node(113, "button_pin", WidgetKind.BUTTON, "/memories_window/hbox/button_pin", "Fissa ricordo", y=45, x=360),
            _node(114, "button_close", WidgetKind.BUTTON, "/memories_window/header_pattern/button_close", "Chiudi", y=20),
        )
        mem_dlg = _classify("memories_window", mem_nodes, include_labels=False)
        mem_zones = {z.key: z for z in mem_dlg.zones}
        self.assertTrue(any("Incoronazione a Palermo" in w.label for w in mem_zones["memories"].items))
        self.assertTrue(any(w.name == "button_pin" for w in mem_zones["main"].items))
        self.assertEqual([w.name for w in mem_zones["search_and_filters"].items], ["sort_order"])
        self.assertFalse(any(w.name == "is_dead" for w in _all_widgets(mem_dlg)))

        lin_nodes = (
            _node(120, "legacy_name", WidgetKind.LABEL, "/lineage_window/info/vbox_legacy_item/legacy_name", "Re Ruggero I", cls="text_single", interactive=False, x=150, y=180),
            _node(121, "legacy_reign", WidgetKind.LABEL, "/lineage_window/info/vbox_legacy_item/legacy_reign", "1071 - 1101", cls="text_single", interactive=False, x=150, y=210),
            _node(122, "button_close", WidgetKind.BUTTON, "/lineage_window/header/button_close", "Chiudi", y=20),
        )
        lin_dlg = _classify("lineage_window", lin_nodes, include_labels=False)
        self.assertTrue(any("Re Ruggero I" in w.label for w in dict((z.key, z) for z in lin_dlg.zones)["ancestors"].items))

        log_nodes = (
            _node(130, "log_title", WidgetKind.LABEL, "/activity_log/log_entries_list/log_entry/log_title", "Giostra Inaugurale", cls="text_single", interactive=False, y=100),
            _node(131, "log_date", WidgetKind.LABEL, "/activity_log/log_entries_list/log_entry/log_date", "1082.6.1", cls="text_single", interactive=False, x=400, y=100),
            _node(132, "log_desc_only_text", WidgetKind.LABEL, "/activity_log/log_entries_list/log_entry/log_desc_only_text", "Il campione di Puglia ottiene la vittoria.", cls="text_multi", interactive=False, y=130),
            _node(133, "button_close", WidgetKind.BUTTON, "/activity_log/header_pattern/button_close", "Chiudi", y=20),
        )
        log_dlg = _classify("activity_log", log_nodes, include_labels=False)
        self.assertTrue(any("Giostra Inaugurale" in w.label and "1082.6.1" in w.label for w in dict((z.key, z) for z in log_dlg.zones)["log_entries"].items))

    def test_nested_filter_isolation_dynasty_languages_and_activities(self):
        members_nodes = (
            _node(140, "char_1", WidgetKind.PORTRAIT, "/dynasty_house_members_view/characters_grid/char_1", "Tancredi d'Altavilla", y=180),
            _node(141, "filter_edit", WidgetKind.EDIT, "/dynasty_house_members_view/character_filter_window/filter_edit", "Cerca membro", y=90),
            _node(142, "button_close", WidgetKind.BUTTON, "/dynasty_house_members_view/character_filter_window/button_close", "Chiudi", y=80),
            _node(143, "button_close", WidgetKind.BUTTON, "/dynasty_house_members_view/header_pattern/button_close", "Chiudi finestra", y=20),
        )
        m_dlg = _classify("dynasty_house_members_view", members_nodes)
        m_zones = {z.key: z for z in m_dlg.zones}
        self.assertIn("character_filter_close", [w.name for w in m_zones["search_and_filters"].items])
        self.assertEqual([w.name for w in m_zones["window_actions"].items], ["button_close"])

        asp_nodes = (
            _node(150, "lvl_lbl", WidgetKind.LABEL, "/window_house_aspiration/house_aspiration_levels/lvl_lbl", "Livello II: Onore Marziale", cls="text_single", interactive=False, y=180),
            _node(151, "", WidgetKind.BUTTON, "/window_house_aspiration/house_aspiration_levels/button_primary_big", "Opzione aspirazione casata 1", cls="button_primary_big", y=195),
            _node(152, "button_close", WidgetKind.BUTTON, "/window_house_aspiration/header/button_close", "Chiudi", y=20),
        )
        asp_dlg = _classify("window_house_aspiration", asp_nodes)
        self.assertFalse(any("Opzione aspirazione casata 1" in w.label for w in _all_widgets(asp_dlg)))

        # Preserve valid localized Adopt label and never replace it with adjacent ADOPT_COURT_LANGUAGE_INFO cost text
        lang_nodes = (
            _node(160, "", WidgetKind.LABEL, "/languages_window/adopt_as_court_language/text_multi", "Cost: 300 Prestige. After adopting a new court language...", cls="text_multi", interactive=False, y=155),
            _node(161, "", WidgetKind.BUTTON, "/languages_window/adopt_as_court_language/button_standard", "Adotta come Lingua di Corte", y=180),
            _node(162, "button_close", WidgetKind.BUTTON, "/languages_window/header_pattern/button_close", "Chiudi", y=20),
        )
        lang_dlg = _classify("languages_window", lang_nodes)
        lang_labels = [w.label for w in _all_widgets(lang_dlg)]
        self.assertIn("Adotta come Lingua di Corte", lang_labels)
        self.assertFalse(any("Cost: 300" in lbl for lbl in lang_labels if "Adotta" in lbl))

        inv_nodes = (
            _node(170, "confirm", WidgetKind.BUTTON, "/activity_list_detail_invite/confirm", "CONFIRM", cls="button_primary", y=380),
            _node(171, "change_left_character", WidgetKind.BUTTON, "/activity_list_detail_invite/change_left_character", "Cambia personaggio sinistro", y=380, x=260),
            _node(172, "button_close", WidgetKind.BUTTON, "/activity_list_detail_invite/header/button_close", "Chiudi", y=20),
        )
        inv_dlg = _classify("activity_list_detail_invite", inv_nodes)
        inv_labels = [w.label for w in _all_widgets(inv_dlg)]
        self.assertIn("Accetta invito", inv_labels)
        self.assertIn("Rifiuta invito", inv_labels)
        self.assertNotIn("Cambia personaggio sinistro", inv_labels)

        int_nodes = (
            _node(180, "intent_btn", WidgetKind.BUTTON, "/activity_intent_selection/intent_selection_step_1/host_intents/intent_btn", "Cerca Amicizia", y=140),
            _node(181, "target_char", WidgetKind.PORTRAIT, "/activity_intent_selection/intent_selection_step_2_target_character/characters_grid/target_char", "Duca Roberto", y=220),
            _node(182, "", WidgetKind.BUTTON, "/activity_intent_selection/cancel_or_confirm/button_standard", "CANCEL", cls="button_standard", y=380, x=140),
            _node(183, "", WidgetKind.BUTTON, "/activity_intent_selection/cancel_or_confirm/button_primary", "CONFIRM", cls="button_primary", y=380, x=280),
            _node(184, "button_close", WidgetKind.BUTTON, "/activity_intent_selection/character_filter_window/button_close", "Chiudi", y=90),
        )
        int_dlg = _classify("activity_intent_selection", int_nodes)
        int_labels = [w.label for w in _all_widgets(int_dlg)]
        self.assertIn("Annulla selezione intento", int_labels)
        self.assertIn("Conferma intento", int_labels)

    def test_remaining_r7_windows_and_live_activity_locale_tournament(self):
        remaining_samples = {
            # Real dynasty_legacy_window has header labels AND un-named hbox_legacy_item tracks below sort_y=135
            "dynasty_legacy_window": (
                _node(199, "", WidgetKind.LABEL, "/dynasty_legacy_window/header/text_single", "Retaggi Dinastici", cls="text_single", interactive=False, y=40),
                _node(200, "", WidgetKind.LABEL, "/dynasty_legacy_window/vbox/scrollbox/vbox/hbox/text_multi", "Sangue Nobile", cls="text_multi", interactive=False, y=180),
                _node(201, "button_close", WidgetKind.BUTTON, "/dynasty_legacy_window/button_close", "Chiudi", y=20),
            ),
            "dynasty_tree_view": (
                _node(202, "show_hide_parent", WidgetKind.BUTTON, "/dynasty_tree_view/show_hide_parent", "Mostra genitori", y=90),
                _node(203, "node_1", WidgetKind.PORTRAIT, "/dynasty_tree_view/dynasty_tree_item/character_container/node_1", "Guglielmo d'Altavilla", y=180),
                _node(204, "close_button", WidgetKind.BUTTON, "/dynasty_tree_view/close_button", "Chiudi", y=20),
            ),
            "kill_list": (
                _node(205, "victim_1", WidgetKind.PORTRAIT, "/kill_list/characters_grid/victim_1", "Nemico Caduto", y=180),
                _node(206, "button_close", WidgetKind.BUTTON, "/kill_list/header_pattern/button_close", "Chiudi", y=20),
            ),
            "artifact_kill_list": (
                _node(207, "forgotten_soldiers", WidgetKind.LABEL, "/artifact_kill_list/forgotten_soldiers", "14 soldati anonimi", cls="text_single", interactive=False, y=80),
                _node(208, "victim_2", WidgetKind.PORTRAIT, "/artifact_kill_list/characters_grid/victim_2", "Campione Sconfitto", y=180),
                _node(209, "button_close", WidgetKind.BUTTON, "/artifact_kill_list/header_pattern/button_close", "Chiudi", y=20),
            ),
            "activity_list": (
                _node(210, "host_hunt", WidgetKind.BUTTON, "/activity_list/host_scrollbox/activities_container/host_hunt", "Organizza Caccia", y=180),
                _node(211, "button_close", WidgetKind.BUTTON, "/activity_list/header_pattern/button_close", "Chiudi", y=20),
            ),
            "activity_list_detail_host": (
                _node(212, "confirm", WidgetKind.BUTTON, "/activity_list_detail_host/confirm", "CONFIRM", cls="button_primary", y=380),
                _node(213, "button_close", WidgetKind.BUTTON, "/activity_list_detail_host/header_pattern/button_close", "Chiudi", y=20),
            ),
            "activity_guest_list": (
                _node(214, "add_invite_rule", WidgetKind.BUTTON, "/activity_guest_list/left_side_planning_activity/add_invite_rule", "Invita Vassalli", y=160),
                _node(215, "guest_1", WidgetKind.PORTRAIT, "/activity_guest_list/right_side/invited_characters/characters_grid/guest_1", "Conte Boemondo", y=200),
                _node(216, "button_close", WidgetKind.BUTTON, "/activity_guest_list/header_pattern/button_close", "Chiudi", y=20),
            ),
            "travel_option_selection_window": (
                _node(217, "opt_lbl", WidgetKind.LABEL, "/travel_option_selection_window/characters_scroll_area/travel_option_widget/opt_lbl", "Guide Alpine Esperte", cls="text_single", interactive=False, y=160),
                _node(218, "", WidgetKind.BUTTON, "/travel_option_selection_window/characters_scroll_area/travel_option_widget/button_standard", "", y=180),
                _node(219, "button_close", WidgetKind.BUTTON, "/travel_option_selection_window/header_pattern/button_close", "Chiudi", y=20),
            ),
            "tournament_contest_information": (
                _node(220, "contest_info_contents_tabs_overview", WidgetKind.TAB, "/tournament_contest_information/contest_info_contents_tabs/contest_info_contents_tabs_overview", "Panoramica", cls="button_tab", y=80),
                _node(221, "participant_1", WidgetKind.PORTRAIT, "/tournament_contest_information/contest_info_participants/participant_1", "Ser Riccardo", y=180),
                _node(222, "button_close", WidgetKind.BUTTON, "/tournament_contest_information/header/button_close", "Chiudi", y=20),
            ),
            "tournament_my_attending_knights_view": (
                _node(223, "", WidgetKind.LABEL, "/tournament_my_attending_knights_view/tournament_my_attending_knights/attedning_characters_list/knight_name", "Ser Goffredo (Prodezza 18)", cls="text_single", interactive=False, y=160),
                _node(224, "", WidgetKind.BUTTON, "/tournament_my_attending_knights_view/tournament_my_attending_knights/attedning_characters_list/hbox/btn_1", "", y=170, x=120, w=90, h=30),
                _node(226, "", WidgetKind.BUTTON, "/tournament_my_attending_knights_view/tournament_my_attending_knights/attedning_characters_list/hbox/btn_2", "", y=170, x=220, w=90, h=30),
                _node(225, "button_close", WidgetKind.BUTTON, "/tournament_my_attending_knights_view/header/button_close", "Chiudi", y=20),
            ),
        }
        for root, nodes in remaining_samples.items():
            with self.subTest(root=root):
                dlg = _classify(root, nodes, include_labels=False)
                self.assertGreaterEqual(len(dlg.zones), 1)
                self.assertFalse(any(_SYNTH_LABEL_RE.match(w.label) for w in _all_widgets(dlg)))
                if root == "dynasty_legacy_window":
                    self.assertIn("legacy_tracks", {z.key for z in dlg.zones})
                if root == "tournament_my_attending_knights_view":
                    kl_labels = [w.label for w in dict((z.key, z) for z in dlg.zones)["knights_list"].items]
                    self.assertTrue(any("Osserva sfida" in lbl for lbl in kl_labels))
                    self.assertTrue(any("Partecipa alla sfida" in lbl for lbl in kl_labels))

        # Verify embedded anonymous tournament knights buttons inside activity_locale_window
        locale_nodes = (
            _node(300, "", WidgetKind.LABEL, "/activity_locale_window/activity_locale_other_custom_widgets/tournament_my_attending_knights_view/attedning_characters_list/knight_name", "Ser Goffredo", cls="text_single", interactive=False, y=160),
            _node(301, "", WidgetKind.BUTTON, "/activity_locale_window/activity_locale_other_custom_widgets/tournament_my_attending_knights_view/attedning_characters_list/hbox/btn_l", "", y=170, x=120, w=90, h=30),
            _node(303, "", WidgetKind.BUTTON, "/activity_locale_window/activity_locale_other_custom_widgets/tournament_my_attending_knights_view/attedning_characters_list/hbox/btn_r", "", y=170, x=220, w=90, h=30),
            _node(302, "button_close", WidgetKind.BUTTON, "/activity_locale_window/header/button_close", "Chiudi", y=20),
        )
        loc_dlg = _classify("activity_locale_window", locale_nodes)
        part_items = dict((z.key, z) for z in loc_dlg.zones).get("participants")
        self.assertIsNotNone(part_items)
        self.assertTrue(any("Osserva sfida" in w.label for w in part_items.items))
        self.assertTrue(any("Partecipa alla sfida" in w.label for w in part_items.items))

    def test_catalog_and_help_coverage_for_all_29_r7_roots(self):
        self.assertGreaterEqual(len(SCREEN_TITLES), 243)
        self.assertIn("tournament_my_attending_knights_view", SCREEN_TITLES)
        self.assertIn("tournament_my_attending_knights_view", PHASE6_ACTIVITIES_COURT_ROOTS)
        all_r7 = FAITH_CULTURE_SECONDARY_ROOTS | DYNASTY_ACTIVITIES_SECONDARY_ROOTS
        self.assertEqual(len(all_r7), 29)
        arrow = chr(45) + chr(62)
        for root in sorted(all_r7):
            with self.subTest(root=root):
                self.assertIn(root, SCREEN_TITLES)
                self.assertIn(root, _WINDOW_FAMILY_TIPS)
                dlg = ScreenDialog(dialog_id=1, screen_key=root, title=SCREEN_TITLES[root], is_modal=False)
                ctx_title, entries = build_context_help_entries(dlg)
                self.assertTrue(ctx_title)
                self.assertTrue(entries)
                for ent in entries:
                    self.assertNotIn(arrow, ent.keys)
                    self.assertNotIn(arrow, ent.description)


if __name__ == "__main__":
    unittest.main()
