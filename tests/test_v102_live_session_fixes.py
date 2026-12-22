# -*- coding: UTF-8 -*-
"""Regression tests for v1.0.2 fixes derived from live diagnostic session PID 23444."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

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
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.text_cleaner import (  # noqa: E402
    clean_jomini_text,
    needs_tooltip_enrichment,
    strip_synthetic_index,
)
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v071_interaction_menu import _setup_ram_builder  # noqa: E402


class TestV102LiveSessionFixes(unittest.TestCase):
    def test_open_find_title_uses_worker_scancode_and_skips_sync_send_key(self) -> None:
        sync_calls: list[str] = []
        sent_inputs: list[tuple[int, int, int, int]] = []
        vk_calls: list[int] = []

        exe = Win32ActionExecutor(
            hwnd_getter=lambda: 0,
            viewport_getter=lambda: (3840, 2160),
            send_key_fn=lambda k: sync_calls.append(k),
            async_mode=False,
        )

        def fake_send_vk(vk: int) -> None:
            vk_calls.append(vk)

        def fake_unicode(text: str) -> None:
            sent_inputs.append((len(text), 0, 0, 0))

        with patch.object(exe, "_send_vk", side_effect=fake_send_vk), patch.object(
            exe, "_send_unicode_text", side_effect=fake_unicode
        ):
            ok = exe.open_find_title("Reggio Calabria")

        self.assertTrue(ok)
        self.assertEqual(sync_calls, [])
        self.assertEqual(vk_calls, [0x56])
        self.assertEqual(len(sent_inputs), 1)
        self.assertEqual(sent_inputs[0][0], len("Reggio Calabria"))

    def test_send_vk_populates_hardware_scancode_keydown_then_keyup(self) -> None:
        recorded: list[tuple[int, int, int]] = []

        def fake_send_input(count, arr, size):
            # ctypes.byref(_INPUT) passes single _INPUT CArgObject
            inp = arr._obj
            recorded.append((inp.u.ki.wVk, inp.u.ki.wScan, inp.u.ki.dwFlags))
            return 1

        with patch("appModules.ck3_platform.action_executor._U32.MapVirtualKeyW", return_value=0x2F), patch(
            "appModules.ck3_platform.action_executor._U32.SendInput", side_effect=fake_send_input
        ), patch("appModules.ck3_platform.action_executor.time.sleep"):
            Win32ActionExecutor._send_vk(0x56)

        self.assertEqual(recorded, [(0x56, 0x2F, 0), (0x56, 0x2F, 0x0002)])

    def test_ram_checkbox_standalone_button_group_wrapper_and_duplicate_skills(self) -> None:
        schema, base, be, make_w = _setup_ram_builder()
        td_rva = 0x05200000
        td_buf = bytearray(128)
        raw_rtti = b".?AVCGuiPortraitButton@@\x00"
        td_buf[16 : 16 + len(raw_rtti)] = raw_rtti
        be.write_at(base + td_rva, bytes(td_buf))
        col_addr = base + 0x05200100
        be.write_at(col_addr, struct.pack("<IIIIII", 1, 0, 0, td_rva, 0, 0x05200100))
        port_meta = base + 0x05200200
        be.write_at(port_meta, struct.pack("<QQ", col_addr, 0))
        portrait_vt = port_meta + 8

        # 1) Standalone CPdxGuiCheckButton (gframe=2 -> selected=True)
        cb_solo = make_w("CPdxGuiCheckButton", "save_checkbox", x=10, y=10, w=30, h=30, gfx_frame=2)

        # 2) button_checkbox_label wrapper (CPdxGuiButtonGroup -> CPdxGuiFlowContainer -> button_checkbox + textbox)
        inner_cb = make_w("CPdxGuiCheckButton", "button_checkbox", x=0, y=0, w=30, h=30, gfx_frame=2)
        inner_txt = make_w("CPdxGuiTextbox", "", x=35, y=0, w=300, h=30, text="Avvisa quando la decisione è disponibile")
        flow = make_w("CPdxGuiFlowContainer", "", x=0, y=0, w=340, h=30, children=[inner_cb, inner_txt])
        cb_wrap = make_w("CPdxGuiButtonGroup", "", x=10, y=60, w=340, h=30, children=[flow])

        # Unchecked wrapper (gframe=1 -> selected=False)
        inner_cb_off = make_w("CPdxGuiCheckButton", "button_checkbox", x=0, y=0, w=30, h=30, gfx_frame=1)
        inner_txt_off = make_w("CPdxGuiTextbox", "", x=35, y=0, w=200, h=30, text="Matrilineare")
        flow_off = make_w("CPdxGuiFlowContainer", "", x=0, y=0, w=250, h=30, children=[inner_cb_off, inner_txt_off])
        cb_wrap_off = make_w("CPdxGuiButtonGroup", "", x=10, y=100, w=250, h=30, children=[flow_off])

        # 3) Candidate card inside marriage_interaction_window/characters_grid with duplicate skill values + age 33
        cand_name = make_w("CPdxGuiTextbox", "", x=10, y=5, w=220, h=24, text="Marguerite Bosonid")
        cand_age = make_w("CPdxGuiTextbox", "", x=10, y=30, w=40, h=20, text="33")
        sk_nodes = [
            make_w("CPdxGuiTextbox", "", x=280 + i * 25, y=10, w=24, h=20, text=val)
            for i, val in enumerate(("10", "11", "10", "6", "12"))
        ]
        sk_grid = make_w("CPdxGuiHBoxLayout", "skills_grid", x=280, y=10, w=150, h=24, children=sk_nodes)
        cult_txt = make_w("CPdxGuiTextbox", "", x=40, y=60, w=120, h=20, text="Francese")
        mil_txt = make_w("CPdxGuiTextbox", "", x=420, y=60, w=80, h=20, text="679")
        cand_btn = make_w(
            "CPdxGuiPushButton",
            "",
            x=90,
            y=0,
            w=500,
            h=95,
            children=[cand_name, cand_age, sk_grid, cult_txt, mil_txt],
        )
        cand_port = make_w("CPdxGuiWidget", "", x=0, y=0, w=80, h=95)
        be.write_u64(cand_port, 0, portrait_vt)
        card_wrap = make_w("CPdxGuiWidget", "", x=20, y=160, w=600, h=100, children=[cand_port, cand_btn])
        char_grid = make_w("CPdxGuiFixedGridBox", "characters_grid", x=20, y=160, w=620, h=120, children=[card_wrap])

        win = make_w(
            "CPdxGuiWidget",
            "marriage_interaction_window",
            w=900,
            h=700,
            children=[cb_solo, cb_wrap, cb_wrap_off, char_grid],
        )
        mid = make_w("CPdxGuiWidget", "middle", children=[win])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=1.0, w=1920, h=1080, children=[mid])
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])

        gui_mgr = be.alloc(0x280)
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

        prov = PdxGuiMemoryProvider(backend=be)
        snap = prov.read_snapshot(include_labels=False)
        scr = snap.screens[0]
        by_lbl = {it.label: it for it in scr.all_items}

        self.assertEqual(by_lbl["Avvisa quando la decisione è disponibile"].kind, WidgetKind.TOGGLE)
        self.assertTrue(by_lbl["Avvisa quando la decisione è disponibile"].selected)
        self.assertEqual(by_lbl["Matrilineare"].kind, WidgetKind.TOGGLE)
        self.assertFalse(by_lbl["Matrilineare"].selected)
        self.assertTrue(by_lbl["Salva prima di uscire"].selected)

        cand_item = next(it for it in scr.all_items if "Marguerite Bosonid" in it.label)
        self.assertIn("Età 33", cand_item.label)
        self.assertIn("Abilità: Diplomazia 10, Marziale 11, Amministrazione 10, Intrigo 6, Erudizione 12", cand_item.label)
        self.assertIn("Forza militare 679", cand_item.label)

    def test_holding_view_live_trace_has_zero_options_and_correct_culture_faith(self) -> None:
        base = "/windows_layer/holding_view/CPdxGuiVBoxLayout/window_content/CPdxGuiVBoxLayout"
        nodes = (
            RawNode(1, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(62, 910), width=60, height=60, path=f"{base}/county_header/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Contea di Benevento", interactive=False, path=f"{base}/county_header/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(574, 886), width=28, height=28, path=f"{base}/county_header/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(4, "your_county", "CPdxGuiTextbox", WidgetKind.LABEL, "La tua Contea", interactive=False, path=f"{base}/county_header/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiVBoxLayout/your_county"),
            RawNode(5, "button_go_to", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(1056, 910), width=40, height=40, path=f"{base}/county_header/CPdxGuiHBoxLayout/CPdxGuiFlowContainer/button_go_to"),
            RawNode(6, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(1236, 910), width=40, height=40, path=f"{base}/county_header/CPdxGuiHBoxLayout/CPdxGuiFlowContainer/button_close"),
            RawNode(7, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(52, 1036), width=36, height=36, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(8, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(124, 1036), width=36, height=36, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(9, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(196, 1036), width=36, height=36, path=f"{base}/CPdxGuiWidget/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(10, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(102, 1224), width=100, height=120, path=f"{base}/county_info/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/holder_info/CPdxGuiHBoxLayout/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(11, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(54, 1288), width=40, height=40, path=f"{base}/county_info/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/holder_info/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(12, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Lombarda", client_point=ScreenPoint(324, 1187), width=140, height=32, path=f"{base}/county_info/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(13, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Rito beneventano", client_point=ScreenPoint(381, 1241), width=180, height=32, path=f"{base}/county_info/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiButtonGroup"),
            RawNode(14, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, client_point=ScreenPoint(72, 1393), width=80, height=48, path=f"{base}/holding_info/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(15, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=False, client_point=ScreenPoint(200, 1393), width=80, height=48, path=f"{base}/holding_info/CPdxGuiHBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(16, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Benevento", interactive=False, path=f"{base}/holding_info/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiTextbox"),
            RawNode(17, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(493, 1487), width=28, height=28, path=f"{base}/holding_info/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(18, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(546, 1492), width=24, height=24, path=f"{base}/holding_info/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiWidget/CPdxGuiPushButton"),
            RawNode(19, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(88, 1518), width=76, height=76, path=f"{base}/holding_info/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/CPdxGuiWidget/CPdxGuiWidget/CPdxGuiButtonGroup"),
        )
        scrs, _, _ = classify_containers([RawContainer(1, "windows_layer", "holding_view", nodes)], include_labels=True)
        h = scrs[0]
        all_lbls = [it.label for it in h.all_items]
        self.assertFalse(any("opzione" in lbl.lower() for lbl in all_lbls))
        by_zone = {z.key: z for z in h.zones}
        info_lbls = [it.label for it in by_zone["county_and_holding_info"].items]
        self.assertIn("Cultura contea: Lombarda", info_lbls)
        self.assertIn("Fede contea: Rito beneventano", info_lbls)
        self.assertIn("Stemma reame del detentore", info_lbls)
        self.assertIn("Stemma: Contea di Benevento", info_lbls)
        self.assertIn("Personalizza nome e stemma contea", info_lbls)
        self.assertIn("Titolo De Iure 1", info_lbls)
        self.assertIn("Titolo De Iure 3", info_lbls)
        self.assertIn("Personalizza nome possedimento", info_lbls)
        self.assertIn("Fissa o rimuovi provincia", info_lbls)
        self.assertIn("Stemma possedimento: Benevento", info_lbls)

        tab_items = by_zone["tabs"].items
        self.assertEqual([it.label for it in tab_items], ["Possedimento 1", "Possedimento 2"])
        self.assertTrue(tab_items[0].selected)
        self.assertTrue(all(it.kind == WidgetKind.TAB for it in tab_items))
        self.assertTrue(needs_tooltip_enrichment("Possedimento 1", kind_value="tab"))
        self.assertFalse(needs_tooltip_enrichment("Possedimento: Benevento", interactive=False))

    def test_character_window_action_items_and_cursor_reset_on_character_change(self) -> None:
        cp = "/middle/character_window/main_content"
        char_nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Re Louis II di Italia", interactive=False, path=f"{cp}/character_info/name_and_traits/character_name"),
            RawNode(2, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(120, 200), width=120, height=150, path=f"{cp}/main_characters/tutorial_highlight_main_character_button/CPdxGuiWidget/CGuiPortraitButton"),
            RawNode(3, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "-36", interactive=False, path=f"{cp}/main_characters/tutorial_highlight_main_character_button/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            RawNode(30, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(220, 200), width=100, height=120, path=f"{cp}/main_characters/CPdxGuiContainer/CGuiPortraitButton"),
            RawNode(31, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "-18", interactive=False, path=f"{cp}/main_characters/CPdxGuiWidget/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            RawNode(4, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "+", client_point=ScreenPoint(320, 400), width=24, height=24, path=f"{cp}/CPdxGuiWidget/realm_info/char_view_titles/claims/CPdxGuiPushButton"),
            RawNode(5, "claim", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(360, 430), width=40, height=40, path=f"{cp}/CPdxGuiWidget/realm_info/claims/claims_box/claim"),
            RawNode(6, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(420, 480), width=40, height=40, path=f"{cp}/CPdxGuiWidget/realm_info/diplomacy_items/diplomacy/CPdxGuiButtonGroup"),
            RawNode(7, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(140, 720), width=32, height=32, path=f"{cp}/CPdxGuiWidget/family/family_main_view/parents_grandparents_spouses/grandparents/CPdxGuiFixedGridBox/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(8, "", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "", client_point=ScreenPoint(200, 720), width=32, height=32, path=f"{cp}/CPdxGuiWidget/family/family_main_view/parents_grandparents_spouses/grandparents/CPdxGuiFixedGridBox/CPdxGuiWidget/CPdxGuiButtonGroup"),
            RawNode(9, "family_button", "CPdxGuiPushButton", WidgetKind.TAB, "Famiglia, 11", client_point=ScreenPoint(200, 1466), path=f"{cp}/tabs/family_button"),
            RawNode(10, "vassals_button", "CPdxGuiPushButton", WidgetKind.TAB, "Sudditi, 26", client_point=ScreenPoint(600, 1466), path=f"{cp}/tabs/vassals_button"),
        )
        act_base = "/hud_layer/action_items/CPdxGuiWidget/action_items_container/actions"
        act_nodes = (
            RawNode(20, "suggestions_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "6", client_point=ScreenPoint(900, 60), path="/hud_layer/action_items/suggestions_button"),
            RawNode(21, "reset_dismissed", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(840, 120), width=32, height=32, path=f"{act_base}/CPdxGuiHBoxLayout/reset_dismissed"),
            RawNode(22, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(1080, 120), width=28, height=28, path=f"{act_base}/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(23, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Pochi Cavalieri (3/9)", client_point=ScreenPoint(950, 220), width=320, height=40, scrollable=True, path=f"{act_base}/CPdxGuiScrollArea/current_situation/CPdxGuiFlowContainer/CPdxGuiPushButton"),
            RawNode(24, "button_dismiss", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(1090, 220), width=24, height=24, scrollable=True, path=f"{act_base}/CPdxGuiScrollArea/current_situation/CPdxGuiFlowContainer/CPdxGuiPushButton/CPdxGuiHBoxLayout/button_dismiss"),
        )
        scrs, _, _ = classify_containers(
            [
                RawContainer(1, "middle", "character_window", char_nodes),
                RawContainer(2, "hud_layer", "action_items", act_nodes),
            ],
            include_labels=True,
        )
        c_scr = scrs[0]
        c_lbls = [it.label for it in c_scr.all_items]
        self.assertTrue(any("Sua opinione verso di te: -36" in l for l in c_lbls))
        self.assertNotIn("Opinione: -18", [it.label for it in c_scr.zones[0].items])
        rel_zone = next(z for z in c_scr.zones if z.key == "relations_and_court")
        self.assertIn("-18", [it.label for it in rel_zone.items])
        self.assertFalse(any("-36" in l and "interazioni" in l.lower() for l in c_lbls))
        self.assertIn("Espandi o comprimi rivendicazioni", c_lbls)
        self.assertIn("Rivendicazione 1", c_lbls)
        self.assertTrue(needs_tooltip_enrichment("Rivendicazione 1", kind_value="button_group"))
        self.assertIn("Relazione diplomatica 1", c_lbls)
        self.assertTrue(needs_tooltip_enrichment("Relazione diplomatica 1", kind_value="button_group"))
        self.assertIn("Stemma titolo familiare 1", c_lbls)
        self.assertIn("Stemma titolo familiare 2", c_lbls)
        self.assertFalse(any("valore precedente" in l or "opzione" in l.lower() for l in c_lbls))

        a_scr = scrs[1]
        a_lbls = [it.label for it in a_scr.all_items]
        self.assertIn("Ripristina suggerimenti ignorati", a_lbls)
        self.assertIn("Segna tutti i suggerimenti come letti", a_lbls)
        self.assertIn("Ignora suggerimento: Pochi Cavalieri (3/9)", a_lbls)

        # Controller cursor resets when character_window opens for a DIFFERENT character after switching away
        def make_char_snap(name: str) -> UISnapshot:
            scr = ScreenDialog(
                dialog_id=10,
                screen_key="character_window",
                title=name,
                is_modal=False,
                zones=(
                    ScreenZone("stats", "Sintesi", (WidgetNode(1, "id", "SummaryLabel", WidgetKind.LABEL, f"Identità: {name}"),)),
                    ScreenZone(
                        "tabs",
                        "Schede",
                        (
                            WidgetNode(2, "family_button", "CPdxGuiPushButton", WidgetKind.TAB, "Famiglia"),
                            WidgetNode(3, "vassals_button", "CPdxGuiPushButton", WidgetKind.TAB, "Sudditi"),
                        ),
                    ),
                ),
            )
            return UISnapshot(ProviderStatus.READY, 1, 3840, 2160, screens=(scr,))

        prov = FakeProvider(make_char_snap("Principe Adelchis"))
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink))
        ctrl.poll_once()
        ctrl.dispatch_action("next_zone")
        ctrl.dispatch_action("next_item")
        self.assertIn("Sudditi", ctrl.get_status_text())

        # Switch away to action_items
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 3840, 2160, screens=(a_scr,))
        ctrl.poll_once()
        # Return to SAME character -> cursor preserved on Sudditi
        prov.snapshot = make_char_snap("Principe Adelchis")
        ctrl.poll_once()
        self.assertIn("Sudditi", ctrl.get_status_text())

        # Switch away, then open DIFFERENT character -> cursor resets to Identità (0, 0)
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 3840, 2160, screens=(a_scr,))
        ctrl.poll_once()
        prov.snapshot = make_char_snap("Re Louis II di Italia")
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertIn("Identità: Re Louis II di Italia", ctrl.get_status_text())
        self.assertTrue(any("Identità: Re Louis II di Italia" in s for s, _ in sink.speeches))

    def test_text_cleaner_strips_province_id_residual(self) -> None:
        self.assertEqual(clean_jomini_text("Località: ,2609 Benevento"), "Località: Benevento")
        self.assertEqual(clean_jomini_text("\x15PROVINCE,2609 Benevento"), "Benevento")
        self.assertEqual(clean_jomini_text("\x15TAG,12,34; Roma"), "Roma")
        self.assertEqual(strip_synthetic_index("Titolo De Iure 2"), "Titolo De Iure")
        self.assertEqual(strip_synthetic_index("Possedimento 3"), "Possedimento")


if __name__ == "__main__":
    unittest.main()
