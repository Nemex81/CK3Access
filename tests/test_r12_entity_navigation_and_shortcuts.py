# -*- coding: UTF-8 -*-
"""Regression suite for Lotto R12: entity navigation, single-entity focus view, cleaner layouts, and Jomini shortcuts."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import (  # noqa: E402
    build_context_help_entries,
    build_global_help_categories,
)
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.quick_navigator import (  # noqa: E402
    build_quick_nav_model,
    filter_quick_nav_entries,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform.pdxgui_structures import format_sdl_key_combo  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


def _make_council_snapshot() -> UISnapshot:
    base = "/windows_layer/council_window/my_council"
    raw_nodes = (
        RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Consiglio", interactive=False),
        RawNode(
            10,
            "",
            "CGuiPortraitButton",
            WidgetKind.PORTRAIT,
            "Consigliere: Vescovo Suffraganeo Basiliu",
            client_point=ScreenPoint(120, 200),
            sort_x=120,
            sort_y=200,
            path=f"{base}/councillor_portrait/p1",
        ),
        RawNode(
            11,
            "councillor_realm",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            client_point=ScreenPoint(220, 200),
            sort_x=220,
            sort_y=200,
            path=f"{base}/councillor_realm",
        ),
        RawNode(
            20,
            "",
            "CGuiPortraitButton",
            WidgetKind.PORTRAIT,
            "Consigliere: Maresciallo Arzoccu",
            client_point=ScreenPoint(120, 360),
            sort_x=120,
            sort_y=360,
            path=f"{base}/councillor_portrait/p2",
        ),
        RawNode(
            21,
            "replace",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Sostituisci Maresciallo",
            client_point=ScreenPoint(220, 360),
            sort_x=220,
            sort_y=360,
            path=f"{base}/replace",
        ),
        RawNode(
            30,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Incarico Vescovo Suffraganeo 1",
            static_tooltip="Sostegno religioso\nAumenta opinione e tasse del clero.",
            client_point=ScreenPoint(420, 200),
            sort_x=420,
            sort_y=200,
            path=f"{base}/council_position_tasks/t1",
        ),
        RawNode(
            31,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Incarico Maresciallo 1",
            static_tooltip="Organizza esercito",
            client_point=ScreenPoint(420, 360),
            sort_x=420,
            sort_y=360,
            path=f"{base}/council_position_tasks/t2",
        ),
        RawNode(
            32,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Incarico Maresciallo 2",
            static_tooltip="Aumenta Controllo nella contea",
            client_point=ScreenPoint(480, 360),
            sort_x=480,
            sort_y=360,
            path=f"{base}/council_position_tasks/t3",
        ),
        RawNode(
            99,
            "button_close",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Chiudi",
            client_point=ScreenPoint(900, 80),
            sort_x=900,
            sort_y=80,
            path="/windows_layer/council_window/button_close",
        ),
    )
    scrs, _, _ = classify_containers(
        (RawContainer(10, "windows_layer", "council_window", raw_nodes, active_shortcuts=("Alt più F",)),),
        include_labels=False,
        hud_mode=False,
    )
    return UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=scrs)


def _make_court_snapshot() -> UISnapshot:
    base = "/windows_layer/court_window/court/character_list/characters_grid/CPdxGuiWidget"
    raw_nodes = (
        RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Corte", interactive=False),
        RawNode(2, "tab_courtiers", "CPdxGuiButtonBase", WidgetKind.TAB, "I Tuoi Cortigiani", selected=True, client_point=ScreenPoint(100, 120), sort_x=100, sort_y=120),
        RawNode(3, "tab_guests", "CPdxGuiButtonBase", WidgetKind.TAB, "Ospiti", selected=False, client_point=ScreenPoint(220, 120), sort_x=220, sort_y=120),
        RawNode(10, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Judesa Fidula di Arborea, Cortigiana", client_point=ScreenPoint(120, 260), sort_x=120, sort_y=260, path=f"{base}/p1"),
        RawNode(20, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Casata di Judesa Fidula", client_point=ScreenPoint(260, 260), sort_x=260, sort_y=260, path=f"{base}/house1"),
        RawNode(21, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Casata di Judesa Fidula", client_point=ScreenPoint(270, 260), sort_x=270, sort_y=260, path=f"{base}/house1_dup"),
        RawNode(22, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Judesa Fidula: Tratto 1", client_point=ScreenPoint(340, 260), sort_x=340, sort_y=260, path=f"{base}/traits/t1"),
        RawNode(23, "rite_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fede e rito di Judesa Fidula", client_point=ScreenPoint(420, 260), sort_x=420, sort_y=260, path=f"{base}/rite1"),
        RawNode(11, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Barone Torbenu de Serra, Campione", client_point=ScreenPoint(120, 420), sort_x=120, sort_y=420, path=f"{base}/p2"),
        RawNode(24, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Barone Torbenu: Tratto 1", client_point=ScreenPoint(340, 420), sort_x=340, sort_y=420, path=f"{base}/traits/t2"),
    )
    scrs, _, _ = classify_containers(
        (RawContainer(20, "windows_layer", "court_window", raw_nodes),),
        include_labels=False,
        hud_mode=False,
    )
    return UISnapshot(status=ProviderStatus.READY, pid=2, viewport_w=1920, viewport_h=1080, screens=scrs)


class TestR12EntityNavigationAndShortcuts(unittest.TestCase):
    def test_jomini_and_sdl2_key_combo_bitmask_decoding(self) -> None:
        # Jomini compact modifier bits observed in CK3 1.21.2 RAM: 0x01=Shift, 0x02=Control, 0x04=Alt
        self.assertEqual(format_sdl_key_combo(ord("q"), 0x01), "Shift più Q")
        self.assertEqual(format_sdl_key_combo(ord("1"), 0x02), "Control più 1")
        self.assertEqual(format_sdl_key_combo(ord("p"), 0x03), "Control più Shift più P")
        self.assertEqual(format_sdl_key_combo(ord("f"), 0x04), "Alt più F")
        self.assertEqual(format_sdl_key_combo(ord("r"), 0x06), "Control più Alt più R")
        self.assertEqual(format_sdl_key_combo(ord("x"), 0x07), "Control più Alt più Shift più X")
        # Legacy SDL2 full KMOD bitmasks still work seamlessly
        self.assertEqual(format_sdl_key_combo(ord("s"), 0x00C0), "Control più S")
        self.assertEqual(format_sdl_key_combo(ord("a"), 0x0300), "Alt più A")
        self.assertEqual(format_sdl_key_combo(ord("z"), 0x0001), "Shift più Z")

    def test_council_and_court_layout_cleanups_and_grouping(self) -> None:
        council_snap = _make_council_snapshot()
        c_scr = council_snap.screens[0]
        by_zone = {z.key: z for z in c_scr.zones}
        councillor_items = by_zone["councillors"].items
        self.assertNotIn("council_tasks", by_zone)
        self.assertEqual(len(councillor_items), 2)

        bishop_p = councillor_items[0]
        bishop_det = c_scr.detail_items_for_group(bishop_p.group_key)
        self.assertTrue(any(it.label.endswith(": Sostegno religioso") for it in bishop_det))
        self.assertTrue(any(it.label == "Azioni reame consigliere: Vescovo Suffraganeo Basiliu" for it in bishop_det))

        marshal_p = next(it for it in councillor_items if "Maresciallo Arzoccu" in it.label)
        marshal_det = c_scr.detail_items_for_group(marshal_p.group_key)
        marshal_tasks = [it for it in marshal_det if it.label.startswith("Incarico ")]
        self.assertEqual(marshal_p.group_key, "council_maresciallo")
        self.assertEqual(len(marshal_tasks), 2)
        self.assertTrue(any(it.label.endswith(": Organizza esercito") for it in marshal_tasks))
        self.assertTrue(any("Sostituisci" in it.label for it in marshal_det))

        court_snap = _make_court_snapshot()
        ct_scr = court_snap.screens[0]
        self.assertEqual(ct_scr.zones[0].key, "main")
        self.assertEqual(ct_scr.zones[1].key, "tabs")
        self.assertEqual(ct_scr.zones[2].key, "character_grid_details")
        house_items = [it for it in ct_scr.zones[2].items if it.kind == WidgetKind.BUTTON_GROUP]
        self.assertEqual(len(house_items), 1)

        fidula_portrait = ct_scr.zones[0].items[0]
        fidula_details = [it for it in ct_scr.zones[2].items if it.group_key == fidula_portrait.group_key]
        self.assertEqual(len(fidula_details), 3)

    def test_controller_entity_jump_and_single_entity_focus_view(self) -> None:
        snap = _make_court_snapshot()
        prov = FakeProvider(snap)
        exe = FakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink=sink))
        ctrl.poll_once()

        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("next_entity"))
        self.assertTrue(any("Barone Torbenu" in t for t, _ in sink.speeches))

        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("prev_entity"))
        self.assertTrue(any("Judesa Fidula" in t for t, _ in sink.speeches))

        # Enter single-entity detail focus via Control+RightArrow
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("enter_entity_focus"))
        self.assertTrue(any("Dettaglio Judesa Fidula di Arborea, 4 voci." in t for t, _ in sink.speeches))

        # Navigate items inside focused entity (portrait + Casata + Tratto 1 + Fede)
        sink.speeches.clear()
        ctrl.dispatch_action("next_item")
        ctrl.dispatch_action("next_item")
        self.assertTrue(any("Tratto" in t and "3 di 4" in t for t, _ in sink.speeches))

        # Jump directly to next entity while remaining inside detail view
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("next_entity"))
        self.assertTrue(any("Dettaglio Barone Torbenu de Serra, 2 voci." in t for t, _ in sink.speeches))

        # Escape exits detail view without passing Escape to CK3
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("back"))
        self.assertTrue(any("Uscito dal dettaglio Barone Torbenu de Serra" in t for t, _ in sink.speeches))

        # Control+LeftArrow when no entity focus is open gives boundary feedback instead of silence
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("exit_entity_focus"))
        self.assertTrue(any("Nessun dettaglio entità aperto" in t for t, _ in sink.speeches))

    def test_editing_mode_passes_control_arrows_through_to_ck3(self) -> None:
        base = "/windows_layer/character_finder_window"
        raw_nodes = (
            RawNode(
                1,
                "search_box",
                "CPdxGuiEditbox",
                WidgetKind.EDIT,
                "Cerca",
                edit_text="Arborea",
                has_native_focus=True,
                client_point=ScreenPoint(300, 120),
                path=f"{base}/search_box",
            ),
            RawNode(
                2,
                "",
                "CGuiPortraitButton",
                WidgetKind.PORTRAIT,
                "Judesa Fidula di Arborea",
                client_point=ScreenPoint(200, 300),
                path=f"{base}/characters/p1",
            ),
        )
        scrs, _, _ = classify_containers((RawContainer(30, "windows_layer", "character_finder_window", raw_nodes),), hud_mode=False)
        snap = UISnapshot(status=ProviderStatus.READY, pid=3, viewport_w=1920, viewport_h=1080, screens=scrs, focused_is_editbox=True)
        prov = FakeProvider(snap)
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink=FakeSpeechSink()))
        ctrl.poll_once()
        ctrl._editing_mode = True
        for act in ("next_entity", "prev_entity", "enter_entity_focus", "exit_entity_focus"):
            self.assertFalse(ctrl.dispatch_action(act))

    def test_quick_nav_finds_items_by_entity_group_and_help_mentions_commands(self) -> None:
        c_scr = _make_council_snapshot().screens[0]
        qn = build_quick_nav_model(c_scr)
        maresciallo_hits = filter_quick_nav_entries(qn.entries, query="maresciallo")
        self.assertEqual(len(maresciallo_hits), 1)
        self.assertGreaterEqual(len(c_scr.detail_items_for_group("council_maresciallo")), 4)

        court_scr = _make_court_snapshot().screens[0]
        qn_court = build_quick_nav_model(court_scr)
        fidula_hits = filter_quick_nav_entries(qn_court.entries, query="arborea")
        self.assertTrue(any("Tratto 1" in e.display_label for e in fidula_hits))
        self.assertTrue(any("Fede e rito" in e.display_label for e in fidula_hits))

        cats = {c.key: c for c in build_global_help_categories()}
        nav_keys = [e.keys for e in cats["navigation"].entries]
        self.assertTrue(any("Control più Freccia Destra" in k for k in nav_keys))
        self.assertTrue(any("Control più Freccia Sinistra" in k for k in nav_keys))

        _, ctx_entries = build_context_help_entries(court_scr)
        self.assertTrue(any("Control più Freccia Destra" in e.keys for e in ctx_entries))

    def test_entity_grouping_across_intrigue_factions_and_my_realm(self) -> None:
        # 1) Intrigue schemes grouped by scheme row container
        int_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Intrigo", interactive=False),
            RawNode(
                10,
                "scheme_btn",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Complotto Omicidio su Conte Ugu",
                client_point=ScreenPoint(120, 220),
                sort_y=220,
                path="/windows_layer/intrigue_window/schemes_list/scheme_item_1/open",
            ),
            RawNode(
                11,
                "scheme_agents",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Invita Agenti (3)",
                client_point=ScreenPoint(220, 220),
                sort_y=220,
                path="/windows_layer/intrigue_window/schemes_list/scheme_item_1/agents",
            ),
            RawNode(
                20,
                "scheme_btn",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Seduci Contessa Alenia",
                client_point=ScreenPoint(120, 340),
                sort_y=340,
                path="/windows_layer/intrigue_window/schemes_list/scheme_item_2/open",
            ),
            RawNode(
                21,
                "scheme_stop",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Abbandona Complotto",
                client_point=ScreenPoint(220, 340),
                sort_y=340,
                path="/windows_layer/intrigue_window/schemes_list/scheme_item_2/stop",
            ),
        )
        int_scrs, _, _ = classify_containers((RawContainer(40, "windows_layer", "intrigue_window", int_nodes),), hud_mode=False)
        int_items = next(z.items for z in int_scrs[0].zones if z.key == "schemes")
        int_groups = {it.group_key for it in int_items if it.group_key}
        self.assertEqual(len(int_groups), 2)

        # 2) Factions grouped by faction row container
        fac_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Fazioni", interactive=False),
            RawNode(
                10,
                "faction_btn",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Fazione Indipendenza (120%)",
                client_point=ScreenPoint(120, 240),
                sort_y=240,
                path="/windows_layer/factions_window/faction_item_1/header",
            ),
            RawNode(
                11,
                "faction_members",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Membri (4)",
                client_point=ScreenPoint(260, 240),
                sort_y=240,
                path="/windows_layer/factions_window/faction_item_1/members",
            ),
        )
        fac_scrs, _, _ = classify_containers((RawContainer(41, "windows_layer", "factions_window", fac_nodes),), hud_mode=False)
        fac_items = next(z.items for z in fac_scrs[0].zones if z.key == "main")
        self.assertEqual(len({it.group_key for it in fac_items if it.group_key}), 1)

        # 3) My Realm domain_holdings grouped by county_group
        realm_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Il Mio Reame", interactive=False),
            RawNode(
                10,
                "county_title",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Contea di Arborea",
                client_point=ScreenPoint(120, 220),
                sort_y=220,
                path="/windows_layer/my_realm_window/domain/county_group/arborea/title",
            ),
            RawNode(
                11,
                "tutorial_highlight_control",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Controllo Arborea: 100",
                client_point=ScreenPoint(260, 220),
                sort_y=220,
                path="/windows_layer/my_realm_window/domain/county_group/arborea/control",
            ),
        )
        realm_scrs, _, _ = classify_containers((RawContainer(42, "windows_layer", "my_realm_window", realm_nodes),), hud_mode=False)
        dom_items = next(z.items for z in realm_scrs[0].zones if z.key == "domain_holdings")
        self.assertEqual(len(dom_items), 2)
        self.assertTrue(bool(dom_items[0].group_key))
        self.assertEqual(dom_items[0].group_key, dom_items[1].group_key)

    def test_r12_audit_edge_cases_court_positions_quicknav_and_modal_restore(self) -> None:
        # 1) Casata, rivendicazioni (2) e cultura (Sarda) di ... + Posizione di Corte (Licenzia/Sostituisci/Automazione)
        court_pos_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Corte", interactive=False),
            RawNode(
                10,
                "",
                "CGuiPortraitButton",
                WidgetKind.PORTRAIT,
                "Posizione di Corte: Medico di Corte, Torbenu, Buono",
                client_point=ScreenPoint(120, 240),
                sort_y=240,
                path="/windows_layer/court_window/court_positions/scrollbox/court_position_items/pos1/portrait_button",
            ),
            RawNode(
                11,
                "revoke",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Licenzia Medico di Corte",
                client_point=ScreenPoint(240, 240),
                sort_y=240,
                path="/windows_layer/court_window/court_positions/scrollbox/court_position_items/pos1/revoke",
            ),
            RawNode(
                12,
                "replace",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Sostituisci Medico di Corte",
                client_point=ScreenPoint(320, 240),
                sort_y=240,
                path="/windows_layer/court_window/court_positions/scrollbox/court_position_items/pos1/replace",
            ),
            RawNode(
                13,
                "auto_btn",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Automazione Medico di Corte",
                client_point=ScreenPoint(400, 240),
                sort_y=240,
                path="/windows_layer/court_window/court_positions/scrollbox/court_position_items/pos1/auto_btn",
            ),
            RawNode(
                14,
                "",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Incarico Medico di Corte 1",
                client_point=ScreenPoint(480, 240),
                sort_y=240,
                path="/windows_layer/court_window/court_positions/scrollbox/court_position_items/pos1/task_items/btn1",
            ),
            RawNode(
                20,
                "",
                "CGuiPortraitButton",
                WidgetKind.PORTRAIT,
                "Judesa Fidula di Arborea, Cortigiana",
                client_point=ScreenPoint(120, 420),
                sort_y=420,
                path="/windows_layer/court_window/characters_grid/c1/p",
            ),
            RawNode(
                21,
                "",
                "CPdxGuiButtonGroup",
                WidgetKind.BUTTON_GROUP,
                "Casata, rivendicazioni (2) e cultura (Sarda) di Judesa Fidula",
                client_point=ScreenPoint(260, 420),
                sort_y=420,
                path="/windows_layer/court_window/characters_grid/c1/house",
            ),
        )
        scrs, _, _ = classify_containers((RawContainer(50, "windows_layer", "court_window", court_pos_nodes),), hud_mode=False)
        items = scrs[0].all_items
        med_anchor = next(w for w in items if w.group_key == "court_pos_0")
        med_det = scrs[0].detail_items_for_group(med_anchor.group_key)
        self.assertEqual(len(med_det), 5)

        fid_p = next(w for w in items if "Judesa Fidula di Arborea" in w.label)
        fid_house = next(w for w in items if "Casata, rivendicazioni (2)" in w.label)
        self.assertTrue(bool(fid_p.group_key))
        self.assertEqual(fid_p.group_key, fid_house.group_key)

        # 2) QuickNav focus_only from entity_focus resolves real multi-zone indices & modal arrival restores saved cursor
        court_snap = _make_court_snapshot()
        prov = FakeProvider(court_snap)
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink=sink))
        ctrl.poll_once()
        # Move to item index 1 in zone 0 (Barone Torbenu), enter entity_focus, then open QuickNav on Tratto 1
        ctrl.dispatch_action("next_item")
        self.assertEqual(ctrl._get_cursor(court_snap.screens[0]), (0, 1))
        ctrl.dispatch_action("enter_entity_focus")
        qn = ctrl.get_quick_nav_model()
        self.assertIsNotNone(qn)
        tratto_entry = next(e for e in qn.entries if "Tratto" in e.widget.label)
        self.assertTrue(ctrl.execute_quick_nav_choice(tratto_entry, mode="focus_only"))
        self.assertEqual(ctrl._get_cursor(court_snap.screens[0]), (2, 3))

        # Now re-enter entity_focus on Barone Torbenu from (0, 1), simulate modal arrival + closure
        ctrl._set_cursor("court_window", 0, 1)
        ctrl.dispatch_action("enter_entity_focus")
        modal_node = RawNode(900, "accept_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Conferma", client_point=ScreenPoint(500, 500))
        modal_scrs, _, _ = classify_containers(
            (RawContainer(99, "confirmation", "basic_confirmation_popup", (modal_node,), is_native_modal=True),),
            hud_mode=False,
        )
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=2,
            viewport_w=1920,
            viewport_h=1080,
            screens=modal_scrs + court_snap.screens,
        )
        ctrl.poll_once()
        self.assertEqual(ctrl._entity_focus_group_key, "")
        # Closing modal returns to exact original item (0, 1) rather than stale (0, 0)
        prov.snapshot = court_snap
        ctrl.poll_once()
        self.assertEqual(ctrl._get_cursor(court_snap.screens[0]), (0, 1))

        # 3) Council unknown portrait resets last_role (no bleed into next seat buttons)
        unk_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Consiglio", interactive=False),
            RawNode(
                10,
                "",
                "CGuiPortraitButton",
                WidgetKind.PORTRAIT,
                "Consigliere: Maresciallo Arzoccu",
                client_point=ScreenPoint(120, 200),
                path="/windows_layer/council_window/my_council/councillor_portrait/p1",
            ),
            RawNode(
                20,
                "",
                "CGuiPortraitButton",
                WidgetKind.PORTRAIT,
                "Membro Kurultai Sconosciuto",
                client_point=ScreenPoint(120, 360),
                path="/windows_layer/council_window/kurultai/councillor_portrait/p2",
            ),
            RawNode(
                21,
                "councillor_realm",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Opzione Seggio Kurultai",
                client_point=ScreenPoint(220, 360),
                path="/windows_layer/council_window/kurultai/councillor_realm",
            ),
        )
        k_scrs, _, _ = classify_containers((RawContainer(51, "windows_layer", "council_window", unk_nodes),), hud_mode=False)
        k_rows = k_scrs[0].zones[0].items
        self.assertEqual(len(k_rows), 2)
        k_det = k_scrs[0].detail_items_for_group(k_rows[1].group_key)
        self.assertTrue(any(w.name == "councillor_realm" for w in k_det))

        # 4) Indexed container segment county_group[2] keeps sub-containers in same group
        idx_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Il Mio Reame", interactive=False),
            RawNode(
                10,
                "county_title",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Contea di Cagliari",
                client_point=ScreenPoint(120, 220),
                path="/windows_layer/my_realm_window/domain/county_group[2]/header/title",
            ),
            RawNode(
                11,
                "tutorial_highlight_control",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Controllo Cagliari: 100",
                client_point=ScreenPoint(260, 220),
                path="/windows_layer/my_realm_window/domain/county_group[2]/controls/control",
            ),
        )
        idx_scrs, _, _ = classify_containers((RawContainer(52, "windows_layer", "my_realm_window", idx_nodes),), hud_mode=False)
        idx_dom = next(z.items for z in idx_scrs[0].zones if z.key == "domain_holdings")
        self.assertEqual(len(idx_dom), 2)
        self.assertTrue(bool(idx_dom[0].group_key))
        self.assertEqual(idx_dom[0].group_key, idx_dom[1].group_key)


if __name__ == "__main__":
    unittest.main()
