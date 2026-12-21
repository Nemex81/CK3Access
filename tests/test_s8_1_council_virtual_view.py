# -*- coding: UTF-8 -*-
"""Tests for S8.1 — Council window virtual view rationalization (Master-Detail)."""

from __future__ import annotations

from pathlib import Path
import json
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.quick_navigator import build_quick_nav_model  # noqa: E402
from appModules.ck3_core.row_actions import resolve_row_actions  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v070_deferred_choice_options import (  # noqa: E402
    FakeMemoryBackend,
    _write_cpdxarray,
    _write_msvc_std_str,
)


def _make_full_1212_council_nodes(*, spouse_expanded: bool = False) -> tuple[RawNode, ...]:
    base = "/windows_layer/council_window/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiWidget/my_council/CPdxGuiVBoxLayout[3]"
    spouse_card = f"{base}/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[1]"
    chaplain_card = f"{base}/CPdxGuiHBoxLayout[0]/tutorial_court_chaplain"
    chancellor_card = f"{base}/CPdxGuiHBoxLayout[1]/CPdxGuiWidget[0]"
    steward_card = f"{base}/CPdxGuiHBoxLayout[1]/CPdxGuiWidget[1]"
    marshal_card = f"{base}/CPdxGuiHBoxLayout[2]/CPdxGuiWidget[0]"
    spy_card = f"{base}/CPdxGuiHBoxLayout[2]/CPdxGuiWidget[1]"

    nodes: list[RawNode] = [
        RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Consiglio", interactive=False, path="/windows_layer/council_window/header_text"),
        RawNode(2, "button_tab", "CPdxGuiButtonBase", WidgetKind.TAB, "Il tuo Consiglio", selected=True, client_point=ScreenPoint(120, 80), sort_x=120, sort_y=80, path="/windows_layer/council_window/CPdxGuiHBoxLayout/tab1"),
        RawNode(3, "button_tab", "CPdxGuiButtonBase", WidgetKind.TAB, "Consiglio del Signore", selected=False, client_point=ScreenPoint(320, 80), sort_x=320, sort_y=80, path="/windows_layer/council_window/CPdxGuiHBoxLayout/tab2"),
    ]

    # Spouse card (localized "Moglie", NO replace, uses hbox_council_task_assist)
    if not spouse_expanded:
        nodes.extend([
            RawNode(10, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(120, 200), path=f"{spouse_card}/CPdxGuiWidget/councillor_portrait"),
            RawNode(11, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Moglie", interactive=False, path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/title"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Caterina", interactive=False, path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/name"),
            RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Assisti governante", selected=False, client_point=ScreenPoint(200, 280), path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
        ])
    else:
        nodes.extend([
            RawNode(11, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Moglie", interactive=False, path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/title"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Caterina", interactive=False, path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/name"),
            RawNode(14, "potential_task", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cavalleria", static_tooltip="Aumenta Marziale", client_point=ScreenPoint(200, 220), path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiWidget/potential_council_position_tasks/potential_task[0]"),
            RawNode(15, "potential_task", "CPdxGuiPushButton", WidgetKind.BUTTON, "Gestisci il dominio", static_tooltip="Aumenta Amministrazione", client_point=ScreenPoint(200, 250), path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiWidget/potential_council_position_tasks/potential_task[1]"),
            RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Assisti governante", selected=True, client_point=ScreenPoint(200, 290), path=f"{spouse_card}/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
        ])

    # Court Chaplain (localized plain "Vescovo")
    nodes.extend([
        RawNode(20, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(420, 200), path=f"{chaplain_card}/CPdxGuiWidget/councillor_portrait"),
        RawNode(21, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Vescovo", interactive=False, path=f"{chaplain_card}/CPdxGuiVBoxLayout/title"),
        RawNode(22, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Anselmo", interactive=False, path=f"{chaplain_card}/CPdxGuiVBoxLayout/name"),
        RawNode(23, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "14", interactive=False, path=f"{chaplain_card}/CPdxGuiVBoxLayout/skill_value"),
        RawNode(24, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", static_tooltip="Sostegno religioso\nAumenta opinione del clero.", selected=True, client_point=ScreenPoint(430, 270), path=f"{chaplain_card}/CPdxGuiVBoxLayout/council_position_tasks/t1"),
        RawNode(25, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", static_tooltip="Converti fede nella contea", enabled=True, client_point=ScreenPoint(470, 270), path=f"{chaplain_card}/CPdxGuiVBoxLayout/council_position_tasks/t2"),
        RawNode(26, "location", "CPdxGuiTextbox", WidgetKind.LABEL, "Cagliari", interactive=False, path=f"{chaplain_card}/CPdxGuiVBoxLayout/task/location"),
        RawNode(27, "eta", "CPdxGuiTextbox", WidgetKind.LABEL, "18 mesi", interactive=False, path=f"{chaplain_card}/CPdxGuiVBoxLayout/task/eta"),
    ])

    # Chancellor (occupied)
    nodes.extend([
        RawNode(30, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(120, 420), path=f"{chancellor_card}/CPdxGuiWidget/councillor_portrait"),
        RawNode(31, "replace", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(160, 390), path=f"{chancellor_card}/CPdxGuiVBoxLayout/replace"),
        RawNode(32, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Cancelliere", interactive=False, path=f"{chancellor_card}/CPdxGuiVBoxLayout/title"),
        RawNode(33, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Uberto", interactive=False, path=f"{chancellor_card}/CPdxGuiVBoxLayout/name"),
        RawNode(34, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "11", interactive=False, path=f"{chancellor_card}/CPdxGuiVBoxLayout/skill_value"),
        RawNode(35, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", static_tooltip="Affari esteri", selected=True, client_point=ScreenPoint(130, 490), path=f"{chancellor_card}/CPdxGuiVBoxLayout/council_position_tasks/t1"),
    ])

    # Steward (blank vacant seat)
    nodes.extend([
        RawNode(40, "councillor_portrait_blank", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(420, 420), path=f"{steward_card}/CPdxGuiWidget/councillor_portrait_blank"),
        RawNode(41, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Amministratore", interactive=False, path=f"{steward_card}/CPdxGuiVBoxLayout/title"),
    ])

    # Marshal (occupied, with council_task_info AFTER council_position_tasks)
    nodes.extend([
        RawNode(50, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(120, 640), path=f"{marshal_card}/CPdxGuiWidget/councillor_portrait"),
        RawNode(51, "replace", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(160, 610), path=f"{marshal_card}/CPdxGuiVBoxLayout/replace"),
        RawNode(52, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Maresciallo", interactive=False, path=f"{marshal_card}/CPdxGuiVBoxLayout/title"),
        RawNode(53, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Arzoccu", interactive=False, path=f"{marshal_card}/CPdxGuiVBoxLayout/name"),
        RawNode(54, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "16", interactive=False, path=f"{marshal_card}/CPdxGuiVBoxLayout/skill_value"),
        RawNode(55, "opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "+35", interactive=False, path=f"{marshal_card}/CPdxGuiVBoxLayout/opinion"),
        RawNode(56, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", static_tooltip="Organizza esercito", enabled=True, client_point=ScreenPoint(130, 710), path=f"{marshal_card}/CPdxGuiVBoxLayout/council_position_tasks/t1"),
        RawNode(57, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", static_tooltip="Aumenta controllo", selected=True, client_point=ScreenPoint(170, 710), path=f"{marshal_card}/CPdxGuiVBoxLayout/council_position_tasks/t2"),
        RawNode(58, "location", "CPdxGuiTextbox", WidgetKind.LABEL, "Oristano", interactive=False, path=f"{marshal_card}/CPdxGuiVBoxLayout/task/location"),
        RawNode(59, "eta", "CPdxGuiTextbox", WidgetKind.LABEL, "12 mesi", interactive=False, path=f"{marshal_card}/CPdxGuiVBoxLayout/task/eta"),
    ])

    # Spymaster (with councillor_realm CoA)
    nodes.extend([
        RawNode(60, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(420, 640), path=f"{spy_card}/CPdxGuiWidget/councillor_portrait"),
        RawNode(61, "replace", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(460, 610), path=f"{spy_card}/CPdxGuiVBoxLayout/replace"),
        RawNode(62, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Capo delle Spie", interactive=False, path=f"{spy_card}/CPdxGuiVBoxLayout/title"),
        RawNode(63, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Corrado", interactive=False, path=f"{spy_card}/CPdxGuiVBoxLayout/name"),
        RawNode(64, "councillor_realm", "CGuiGfxTypeCoatOfArmsButton", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(520, 690), path=f"{spy_card}/CPdxGuiVBoxLayout/councillor_realm"),
        RawNode(65, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", static_tooltip="Sventa complotti", selected=True, client_point=ScreenPoint(430, 710), path=f"{spy_card}/CPdxGuiVBoxLayout/council_position_tasks/t1"),
    ])

    # Close button
    nodes.append(
        RawNode(99, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(900, 60), sort_x=900, sort_y=60, path="/windows_layer/council_window/button_close")
    )
    return tuple(nodes)


class TestS81CouncilVirtualView(unittest.TestCase):
    def test_one_row_per_councillor_no_flat_tasks_zone_and_active_eta_summary(self) -> None:
        raw_nodes = _make_full_1212_council_nodes(spouse_expanded=False)
        scrs, _, _ = classify_containers(
            (RawContainer(10, "windows_layer", "council_window", raw_nodes),),
            include_labels=False,
            hud_mode=False,
        )
        scr = scrs[0]
        self.assertEqual([z.key for z in scr.zones], ["councillors", "tabs", "window_actions"])
        self.assertEqual(scr.zones[0].title, "Consiglieri")

        rows = scr.zones[0].items
        self.assertEqual(len(rows), 6)

        spouse_row = rows[0]
        chaplain_row = rows[1]
        steward_row = rows[3]
        marshal_row = rows[4]
        spy_row = rows[5]

        self.assertIn("Moglie", spouse_row.label)
        self.assertIn("Caterina", spouse_row.label)
        self.assertIn("Assisti governante", spouse_row.label)
        self.assertEqual(spouse_row.group_key, "council_coniuge")

        self.assertIn("Vescovo", chaplain_row.label)
        self.assertIn("Cagliari", chaplain_row.label)
        self.assertIn("18 mesi", chaplain_row.label)
        self.assertEqual(chaplain_row.group_key, "council_vescovo_suffraganeo")

        self.assertIn("seggio vacante", steward_row.label.lower())
        self.assertIn("Oristano", marshal_row.label)
        self.assertIn("12 mesi", marshal_row.label)
        self.assertIn("Corrado", spy_row.label)

        # Detail order for spouse (collapsed): explicit toggle first, then character sheet portrait
        spouse_det = scr.detail_items_for_group("council_coniuge")
        self.assertEqual(len(spouse_det), 2)
        self.assertEqual(spouse_det[0].label, "Cambia incarico Moglie (attuale: Assisti governante)")
        self.assertEqual(spouse_det[1].label, "Apri scheda personaggio: Caterina")

        # Detail order for marshal: tasks (with attivo), replace, character sheet portrait
        marshal_det = scr.detail_items_for_group("council_maresciallo")
        self.assertEqual(len(marshal_det), 4)
        self.assertIn("Organizza esercito", marshal_det[0].label)
        self.assertIn("Aumenta controllo", marshal_det[1].label)
        self.assertIn("(attivo)", marshal_det[1].label)
        self.assertIn("Sostituisci", marshal_det[2].label)
        self.assertEqual(marshal_det[3].label, "Apri scheda personaggio: Arzoccu")

        # Spymaster includes realm CoA in detail
        spy_det = scr.detail_items_for_group("council_capo_delle_spie")
        self.assertTrue(any("Azioni reame consigliere: Corrado" == it.label for it in spy_det))

    def test_controller_navigation_and_spouse_expand_keeps_focus(self) -> None:
        scrs_collapsed, _, _ = classify_containers(
            (RawContainer(10, "windows_layer", "council_window", _make_full_1212_council_nodes(spouse_expanded=False)),),
            include_labels=False,
            hud_mode=False,
        )
        snap_collapsed = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=scrs_collapsed)
        prov = FakeProvider(snap_collapsed)
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink=sink))
        ctrl.poll_once()

        # Enter Spouse detail via Control+RightArrow
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("enter_entity_focus"))
        self.assertTrue(any("Dettaglio Moglie, 2 voci." in t for t, _ in sink.speeches))
        self.assertTrue(any("Cambia incarico Moglie (attuale: Assisti governante)" in t for t, _ in sink.speeches))

        # Simulate clicking ShowHideTasks -> CK3 hides portrait & expands potential_tasks
        scrs_expanded, _, _ = classify_containers(
            (RawContainer(10, "windows_layer", "council_window", _make_full_1212_council_nodes(spouse_expanded=True)),),
            include_labels=False,
            hud_mode=False,
        )
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=scrs_expanded)
        ctrl.poll_once()

        # Entity focus MUST stay open on Spouse with expanded tasks + close toggle
        self.assertEqual(ctrl._entity_focus_group_key, "council_coniuge")
        active = ctrl._select_active_screen(prov.snapshot)
        self.assertIsNotNone(active)
        assert active is not None
        self.assertEqual(active.zones[0].key, "entity_focus")
        exp_labels = [w.label for w in active.zones[0].items]
        self.assertTrue(any("Cavalleria" in lbl for lbl in exp_labels))
        self.assertTrue(any("Gestisci il dominio" in lbl for lbl in exp_labels))
        self.assertTrue(any("Chiudi selezione incarichi Moglie" == lbl for lbl in exp_labels))

        # Control+Down jumps to Chaplain detail; Control+Left restores cursor on list
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("next_entity"))
        self.assertEqual(ctrl._entity_focus_group_key, "council_vescovo_suffraganeo")
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("exit_entity_focus"))
        self.assertEqual(ctrl._entity_focus_group_key, "")
        self.assertTrue(any("Uscito dal dettaglio" in t for t, _ in sink.speeches))

        # Row direct actions & Quick Navigator resolve details cleanly
        marshal_row = scrs_collapsed[0].zones[0].items[4]
        plan = resolve_row_actions(scrs_collapsed[0], marshal_row)
        self.assertIsNotNone(plan.primary)
        assert plan.primary is not None
        self.assertIn("Sostituisci", plan.primary.display_label)
        qnav = build_quick_nav_model(scrs_collapsed[0])
        self.assertEqual([zk for zk, _ in qnav.zone_choices], ["", "councillors", "tabs", "window_actions"])

    def test_missing_spouse_kurultai_and_ministry_variants(self) -> None:
        base = "/windows_layer/council_window/CPdxGuiWidget/my_council/CPdxGuiVBoxLayout[2]"
        nomad_nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Consiglio", interactive=False),
            RawNode(10, "", "CPdxGuiTextbox", WidgetKind.LABEL, "COUNCILLOR_MISSING_SPOUSE", interactive=False, path=f"{base}/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[1]/text"),
            RawNode(20, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(120, 320), path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[0]/councillor_portrait"),
            RawNode(21, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Kurultai", interactive=False, path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[0]/title"),
            RawNode(22, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Batu", interactive=False, path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[0]/name"),
            RawNode(23, "councillor_realm", "CGuiGfxTypeCoatOfArmsButton", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(220, 380), path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[0]/councillor_realm"),
            RawNode(30, "councillor_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(420, 320), path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[1]/councillor_portrait"),
            RawNode(31, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Kurultai", interactive=False, path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[1]/title"),
            RawNode(32, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Subutai", interactive=False, path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[1]/name"),
            RawNode(33, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "2", static_tooltip="Show Interactions with Minister", client_point=ScreenPoint(520, 360), path=f"{base}/kurultai_council_first/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[1]/btn_min"),
        )
        scrs, _, _ = classify_containers(
            (RawContainer(20, "windows_layer", "council_window", nomad_nodes),),
            include_labels=False,
            hud_mode=False,
        )
        rows = scrs[0].zones[0].items
        self.assertEqual(len(rows), 3)
        self.assertIn("assente", rows[0].label.lower())
        self.assertNotEqual(rows[1].group_key, rows[2].group_key)
        self.assertIn("Batu", rows[1].label)
        self.assertIn("Subutai", rows[2].label)
        subutai_det = scrs[0].detail_items_for_group(rows[2].group_key)
        self.assertTrue(any(it.label == "Apri Ministero Celeste (2)" for it in subutai_det))

    def test_pdxgui_reader_indexes_hbox_vbox_only_inside_council_window(self) -> None:
        schema_path = ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        base = 0x140000000
        be = FakeMemoryBackend()
        hdr = bytearray(0x400)
        hdr[0:2] = b"MZ"
        e_lfanew = 0x80
        struct.pack_into("<I", hdr, 0x3C, e_lfanew)
        hdr[e_lfanew : e_lfanew + 4] = b"PE\x00\x00"
        struct.pack_into("<I", hdr, e_lfanew + 8, int(schema["pe_metadata"]["time_date_stamp"], 16))
        struct.pack_into("<I", hdr, e_lfanew + 4 + 20 + 56, int(schema["pe_metadata"]["size_of_image"], 16))
        be.write_at(base, bytes(hdr))
        vts = {k: base + int(v, 16) for k, v in schema["vtable_rvas"].items()}
        prov = PdxGuiMemoryProvider(schema_path=schema_path, backend=be)
        prov._pid = 1
        prov._base_addr = base
        prov._vtable_map = {vt: cls_name for cls_name, vt in vts.items()}

        def make_w(cls_name: str, name: str, children: list[int] | None = None) -> int:
            wptr = be.alloc(0x240)
            be.write_u64(wptr, 0, vts[cls_name])
            be._mem[wptr][0xD0] = 0x00
            be.write_f32(wptr, 0x110, 1.0)
            be.write_f32(wptr, 0x120, 0.0)
            be.write_f32(wptr, 0x124, 0.0)
            be.write_f32(wptr, 0x128, 100.0)
            be.write_f32(wptr, 0x12C, 100.0)
            _write_msvc_std_str(be, wptr, 0x1B8, name)
            if children is not None:
                _write_cpdxarray(be, wptr, 0xF0, children)
            return wptr

        # Council window: HBox with 2 unnamed CPdxGuiWidget cards containing buttons
        b1 = make_w("CPdxGuiPushButton", "b1")
        b2 = make_w("CPdxGuiPushButton", "b2")
        card1 = make_w("CPdxGuiWidget", "", [b1])
        card2 = make_w("CPdxGuiWidget", "", [b2])
        hbox_c = make_w("CPdxGuiHBoxLayout", "", [card1, card2])
        c_win = make_w("CPdxGuiWidget", "council_window", [hbox_c])

        out_c: list[RawNode] = []
        prov._walk_container_nodes(c_win, 1.0, 0.0, 0.0, "/windows_layer", out_c, [], set(), set())
        c_paths = {n.name: n.path for n in out_c if n.name in ("b1", "b2")}
        self.assertIn("/CPdxGuiWidget[0]/", c_paths["b1"])
        self.assertIn("/CPdxGuiWidget[1]/", c_paths["b2"])

        # Other window: HBox MUST NOT add [0]/[1] indices
        ob1 = make_w("CPdxGuiPushButton", "ob1")
        ob2 = make_w("CPdxGuiPushButton", "ob2")
        ocard1 = make_w("CPdxGuiWidget", "", [ob1])
        ocard2 = make_w("CPdxGuiWidget", "", [ob2])
        hbox_o = make_w("CPdxGuiHBoxLayout", "", [ocard1, ocard2])
        o_win = make_w("CPdxGuiWidget", "court_window", [hbox_o])

        out_o: list[RawNode] = []
        prov._walk_container_nodes(o_win, 1.0, 0.0, 0.0, "/windows_layer", out_o, [], set(), set())
        o_paths = {n.name: n.path for n in out_o if n.name in ("ob1", "ob2")}
        self.assertNotIn("[0]", o_paths["ob1"])
        self.assertNotIn("[1]", o_paths["ob2"])


if __name__ == "__main__":
    unittest.main()
