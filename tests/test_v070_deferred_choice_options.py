# -*- coding: UTF-8 -*-
"""Adversarial tests for v0.7.0: Deferred First-Speak, Variable-First choices, halo/0x20/locked icons, and universal fallback."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import time
import unittest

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
    needs_tooltip_enrichment,
    strip_synthetic_index,
    summarize_tooltip_for_item,
)
import appModules.ck3_platform.action_executor as action_executor_mod  # noqa: E402
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeProvider, FakeSpeechSink  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend, _write_cpdxarray, _write_msvc_std_str  # noqa: E402
from test_v060_semantic_labels_and_autohover import DeferredHoverExecutor  # noqa: E402


class TestV070DeferredChoiceOptions(unittest.TestCase):
    def test_variable_first_tooltip_formatting_for_choices_traits_and_maa(self) -> None:
        self.assertEqual(strip_synthetic_index("Legge del reame 2"), "Legge del reame")
        self.assertEqual(strip_synthetic_index("Dottrina fede 3"), "Dottrina fede")
        self.assertEqual(strip_synthetic_index("Modificatore complotto 1"), "Modificatore complotto")
        self.assertEqual(strip_synthetic_index("Opzione decisione 4"), "Opzione decisione")
        self.assertEqual(strip_synthetic_index("Opzione 7"), "Opzione")
        self.assertEqual(strip_synthetic_index("Scheda 2"), "Scheda")

        merged_task, _ = summarize_tooltip_for_item(
            "Incarico Cancelliere 1",
            "Affari Esteri. Prestigio +0.5/mese. Fai clic per assegnare.",
        )
        self.assertEqual(merged_task, "Affari Esteri. Prestigio +0.5/mese, Incarico Cancelliere")

        merged_trait, _ = summarize_tooltip_for_item(
            "Magnús: Tratto 1 (peccato)",
            "Lussurioso. Intrigo +2. Fai clic per visualizzare.",
        )
        self.assertEqual(merged_trait, "Magnús: Lussurioso. Intrigo +2, Tratto (peccato)")

        merged_opt, _ = summarize_tooltip_for_item("Opzione 1", "Caccia al Cervo. Riduce stress")
        self.assertEqual(merged_opt, "Caccia al Cervo. Riduce stress")

        self.assertTrue(needs_tooltip_enrichment("300, oro 0.21, Dimensione 3/5", name="maa_entry", kind_value="button"))
        merged_maa, _ = summarize_tooltip_for_item(
            "300, oro 0.21, Dimensione 3/5",
            "Vigmen. Fanteria Pesante",
        )
        self.assertEqual(merged_maa, "Vigmen. Fanteria Pesante, 300, oro 0.21, Dimensione 3/5")

        self.assertFalse(needs_tooltip_enrichment("Attiva o disattiva Automazione Eserciti", kind_value="button"))
        self.assertFalse(needs_tooltip_enrichment("Impostazioni Automazione Eserciti", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Opzione 1", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Scheda 1", kind_value="tab"))
        self.assertFalse(needs_tooltip_enrichment("Schede", kind_value="button"))

    def test_deferred_first_speak_zero_generic_preamble_and_fail_operational_fallback(self) -> None:
        w_task1 = WidgetNode(
            201,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Incarico Cancelliere 1",
            selected=True,
            client_point=ScreenPoint(300, 400),
            path="/windows_layer/council_window/council_position_tasks/btn1",
        )
        w_task2 = WidgetNode(
            202,
            "",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Incarico Cancelliere 2",
            client_point=ScreenPoint(360, 400),
            path="/windows_layer/council_window/council_position_tasks/btn2",
        )
        w_close = WidgetNode(
            203,
            "button_close",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Chiudi",
            client_point=ScreenPoint(580, 60),
        )
        scr = ScreenDialog(
            10,
            "council_window",
            "Consiglio",
            False,
            (ScreenZone("main", "Consiglieri", (w_close, w_task1, w_task2)),),
        )
        prov = FakeProvider(UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(scr,)))
        exe = DeferredHoverExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))

        # Lands on "Chiudi" (no enrichment needed)
        ctrl.poll_once()
        self.assertEqual(exe.hovers, [])

        # Move to w_task1: at t=0ms earcon plays and speech buffer MUST be empty (zero generic preamble!)
        sink.speeches.clear()
        tones_before = len(sink.tones)
        prov.tooltip = "Affari Esteri. Prestigio +0.5/mese"
        ctrl.dispatch_action("next_item")
        self.assertGreater(len(sink.tones), tones_before)
        self.assertEqual(sink.speeches, [])
        self.assertEqual(exe.hovers, [201])
        self.assertEqual(exe.hover_modes, [True])

        # Callback resolves real localized name Variable-First with state & index
        exe.flush_one()
        self.assertEqual(len(sink.speeches), 1)
        msg1, intr1 = sink.speeches[0]
        self.assertTrue(intr1)
        self.assertEqual(msg1, "Affari Esteri. Prestigio +0.5/mese, Incarico Cancelliere, selezionato, 2 di 3")

        # Move to w_task2 where tooltip fails to appear (empty string "") -> Fail-Operational fallback speaks clean label!
        sink.speeches.clear()
        exe.hovers.clear()
        exe.hover_modes.clear()
        prov.tooltip = ""
        ctrl.dispatch_action("next_item")
        self.assertEqual(sink.speeches, [])
        self.assertEqual(exe.hovers, [202])
        self.assertEqual(exe.hover_modes, [True])
        exe.flush_one()
        self.assertEqual(sink.speeches, [("Incarico Cancelliere, 3 di 3", True)])

        # Returning to cached w_task1 speaks immediately at 0ms without re-hovering!
        sink.speeches.clear()
        exe.hovers.clear()
        ctrl.dispatch_action("prev_item")
        self.assertEqual(exe.hovers, [])
        self.assertEqual(
            sink.speeches,
            [("Affari Esteri. Prestigio +0.5/mese, Incarico Cancelliere, selezionato, 2 di 3", True)],
        )

        # Returning to w_task2 must NOT be poisoned by prior empty tooltip; tries fast hover again
        sink.speeches.clear()
        exe.hovers.clear()
        prov.tooltip = "Politica Interna. Controllo contea"
        ctrl.dispatch_action("next_item")
        self.assertEqual(exe.hovers, [202])
        exe.flush_one()
        self.assertEqual(
            sink.speeches,
            [("Politica Interna. Controllo contea, Incarico Cancelliere, 3 di 3", True)],
        )

    def test_dual_track_screen_open_and_tab_zone_switch_preserve_headers(self) -> None:
        w_other = WidgetNode(301, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(580, 60))
        w_law1 = WidgetNode(
            302,
            "camp_purpose_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Legge del reame 1",
            selected=True,
            client_point=ScreenPoint(300, 300),
            path="/windows_layer/my_realm_window/realm_laws/camp_purpose_button",
        )
        scr = ScreenDialog(
            20,
            "my_realm_window",
            "Il Mio Reame",
            False,
            (
                ScreenZone("laws", "Leggi del Reame", (w_law1,)),
                ScreenZone("window_actions", "Azioni Finestra", (w_other,)),
            ),
        )
        prov = FakeProvider(UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(scr,)), tooltip="Autorità della Corona 2")
        exe = DeferredHoverExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))

        # 1) Opening screen speaks screen title at t=0ms with interrupt=True, then queues zone+option!
        ctrl.poll_once()
        self.assertEqual(sink.speeches, [("Il Mio Reame", True)])
        self.assertEqual(exe.hovers, [302])
        exe.flush_one()
        self.assertEqual(
            sink.speeches,
            [
                ("Il Mio Reame", True),
                ("Leggi del Reame, Autorità della Corona 2, Legge del reame, selezionato, 1 di 1", False),
            ],
        )

        # 2) Clear cache and Tab back into zone 1 -> header spoken with interrupt=True, deferred item queued!
        sink.speeches.clear()
        exe.hovers.clear()
        ctrl.dispatch_action("next_zone")  # To window_actions ("Chiudi")
        ctrl._reset_tooltip_cache()
        sink.speeches.clear()
        prov.tooltip = "Autorità della Corona 2"
        ctrl.dispatch_action("next_zone")  # Back to zone 1 ("Leggi del Reame")
        self.assertEqual(sink.speeches, [("Zona 1 di 2: Leggi del Reame", True)])
        exe.flush_one()
        self.assertEqual(
            sink.speeches[-1],
            ("Autorità della Corona 2, Legge del reame, selezionato, 1 di 1", False),
        )

    def test_pdxgui_reader_active_halo_locked_council_icon_and_transparent_active_options(self) -> None:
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

        def make_gfx(gframe: int) -> int:
            gptr = be.alloc(0x140)
            be.write_u32(gptr, 0x11C, gframe)
            return gptr

        def make_w(
            cls_name: str,
            name: str,
            *,
            flags: int = 0x00,
            x: float = 10.0,
            y: float = 10.0,
            w: float = 46.0,
            h: float = 46.0,
            scale: float = 1.0,
            text: str | None = None,
            gfx_frame: int | None = None,
            children: list[int] | None = None,
        ) -> int:
            sz = 0x490 if cls_name in ("CPdxGuiTextbox", "CPdxGuiEditbox") else 0x240
            wptr = be.alloc(sz)
            be.write_u64(wptr, 0, vts[cls_name])
            be._mem[wptr][0xD0] = flags
            if gfx_frame is not None:
                be.write_u64(wptr, 0xC8, make_gfx(gfx_frame))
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

        # 1) Council window tasks: active halo visible + inactive halo hidden + locked CPdxGuiIcon (0x20, 38x38)
        chancellor_title = make_w("CPdxGuiTextbox", "title", x=40, y=40, text="Cancelliere")
        # Task 1 (Active): visible halo (58x58) + upframe/downframe=1 button
        halo_on = make_w("CPdxGuiIcon", "", flags=0x00, x=0, y=0, w=58, h=58)
        t1_inner = make_w("CPdxGuiPushButton", "potential_task", flags=0x20, w=38, h=38)
        t1_btn = make_w("CPdxGuiPushButton", "", flags=0x00, x=100, y=60, w=46, h=46, gfx_frame=1, children=[t1_inner])
        t1_box = make_w("CPdxGuiWidget", "", x=100, y=60, w=42, h=42, children=[halo_on, t1_btn])

        # Task 2 (Inactive): hidden halo (flags=0x08) + gframe=1 button
        halo_off = make_w("CPdxGuiIcon", "", flags=0x08, x=0, y=0, w=58, h=58)
        t2_btn = make_w("CPdxGuiPushButton", "", flags=0x00, x=150, y=60, w=46, h=46, gfx_frame=1)
        t2_box = make_w("CPdxGuiWidget", "", x=150, y=60, w=42, h=42, children=[halo_off, t2_btn])

        # Task 3 (Locked Not(CanSelect)): hidden button + visible 38x38 0x20 CPdxGuiIcon
        t3_btn_hidden = make_w("CPdxGuiPushButton", "", flags=0x08, w=46, h=46)
        t3_locked_icon = make_w("CPdxGuiIcon", "", flags=0x20, x=200, y=60, w=38, h=38)
        t3_locked_wrap = make_w("CPdxGuiWidget", "", flags=0x00, x=200, y=60, w=40, h=40, children=[t3_locked_icon])
        t3_box = make_w("CPdxGuiWidget", "", x=200, y=60, w=42, h=42, children=[t3_btn_hidden, t3_locked_wrap])

        tasks_grid = make_w("CPdxGuiFixedGridBox", "council_position_tasks", x=100, y=60, w=300, h=60, children=[t1_box, t2_box, t3_box])
        council_win = make_w("CPdxGuiWidget", "council_window", w=800, h=600, children=[chancellor_title, tasks_grid])

        # 2) Intrigue active countermeasure (flags=0x20 inside scheme_countermeasure_icons)
        cm1 = make_w("CPdxGuiPushButton", "", flags=0x20, x=100, y=120, w=48, h=48)
        cm_grid = make_w("CPdxGuiFixedGridBox", "scheme_countermeasure_icons", x=100, y=120, w=200, h=60, children=[cm1])
        intrigue_win = make_w("CPdxGuiWidget", "intrigue_window", w=800, h=600, children=[cm_grid])

        # 3) Holding district subwindow disabled+transparent track_icon -> visible, disabled, NOT selected;
        #    Culture static alwaystransparent button NOT selected & NOT leaked!
        track_disabled = make_w("CPdxGuiPushButton", "track_icon", flags=0x26, x=200, y=200, w=64, h=52)
        bldg_active = make_w("CPdxGuiPushButton", "building_button", flags=0x20, x=120, y=200, w=80, h=80)
        dist_sub = make_w("CPdxGuiWidget", "CPdxGuiWindow", w=400, h=400, children=[bldg_active, track_disabled])
        holding_win = make_w("CPdxGuiWidget", "holding_view", w=800, h=600, children=[dist_sub])

        static_cult_btn = make_w("CPdxGuiPushButton", "", flags=0x20, x=100, y=300, w=120, h=50)
        culture_win = make_w("CPdxGuiWidget", "culture_window", w=800, h=600, children=[static_cult_btn])

        win_layer = make_w("CPdxGuiWidget", "windows_layer", children=[council_win, intrigue_win, holding_win, culture_win])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=1.0, w=1920, h=1080, children=[win_layer])
        layer_root = make_w("CPdxGuiWidget", "_layer_", children=[])
        tt_root = make_w("CPdxGuiWidget", "_tooltip_root_", children=[])

        gui_mgr = be.alloc(0x280)
        be.write_u64(gui_mgr, 0xC8, layer_root)
        be.write_u64(gui_mgr, 0xD0, main_root)
        be.write_u64(gui_mgr, 0xD8, tt_root)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

        prov = PdxGuiMemoryProvider(backend=be)
        snap = prov.read_snapshot(include_labels=False)
        self.assertEqual(snap.status, ProviderStatus.READY)

        c_scr = snap.find_screen("council_window")
        self.assertIsNotNone(c_scr)
        c_rows = c_scr.zones[0].items
        self.assertEqual(len(c_rows), 1)
        c_items = [it for it in c_scr.detail_items_for_group(c_rows[0].group_key) if it.interactive]
        self.assertEqual(len(c_items), 3)
        self.assertTrue(c_items[0].label.startswith("Incarico Cancelliere 1"))
        self.assertTrue(c_items[0].selected)
        self.assertTrue(c_items[0].enabled)
        self.assertTrue(c_items[1].label.startswith("Incarico Cancelliere 2"))
        self.assertFalse(c_items[1].selected)
        self.assertTrue(c_items[1].enabled)
        self.assertEqual(c_items[2].name, "locked_council_task")
        self.assertTrue(c_items[2].label.startswith("Incarico Cancelliere 3"))
        self.assertFalse(c_items[2].enabled)

        i_scr = snap.find_screen("intrigue_window")
        self.assertIsNotNone(i_scr)
        cm_zone = next(z for z in i_scr.zones if z.key == "countermeasures")
        self.assertEqual(cm_zone.items[0].label, "Contromisura intrigo 1 (Attiva)")
        self.assertTrue(cm_zone.items[0].selected)

        d_scr = snap.find_screen("holding_district_view")
        self.assertIsNotNone(d_scr)
        by_lbl = {it.label: it for it in d_scr.all_items}
        self.assertTrue(by_lbl["Edificio del distretto selezionato"].selected)
        self.assertIn("Traccia potenziamento livello 1", by_lbl)
        self.assertFalse(by_lbl["Traccia potenziamento livello 1"].enabled)
        self.assertFalse(by_lbl["Traccia potenziamento livello 1"].selected)

        cult_scr = snap.find_screen("culture_window")
        if cult_scr is not None:
            self.assertEqual([it for it in cult_scr.all_items if it.interactive], [])

    def test_static_automation_labels_expand_titles_and_universal_unlabeled_options(self) -> None:
        mil_nodes = (
            RawNode(
                1,
                "",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "",
                client_point=ScreenPoint(3200, 300),
                path="/windows_layer/military_view/header/army_automation_controls_tutorial_uses_this/CPdxGuiPushButton",
            ),
            RawNode(
                2,
                "",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "",
                client_point=ScreenPoint(3260, 300),
                path="/windows_layer/military_view/header/army_automation_controls_tutorial_uses_this/CPdxGuiPushButton",
            ),
        )
        mil_scr = classify_containers([RawContainer(1, "windows_layer", "military_view", mil_nodes)], include_labels=False)[0][0]
        self.assertEqual(
            [it.label for it in mil_scr.zones[0].items],
            ["Attiva o disattiva Automazione Eserciti", "Impostazioni Automazione Eserciti"],
        )

        char_nodes = (
            RawNode(
                10,
                "",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "KEY_KP_PLUS",
                client_point=ScreenPoint(400, 800),
                path="/middle/character_window/char_view_titles/CPdxGuiPushButton",
            ),
        )
        char_scr = classify_containers([RawContainer(2, "middle", "character_window", char_nodes)], include_labels=False)[0][0]
        self.assertIn("Espandi o comprimi titoli posseduti", [it.label for it in char_scr.all_items])

        faith_nodes = (
            RawNode(
                20,
                "doctrine_group_icon",
                "CPdxGuiIcon",
                WidgetKind.BUTTON,
                "",
                width=40,
                height=40,
                client_point=ScreenPoint(500, 500),
                path="/windows_layer/faith_window/doctrines/doctrine_group_icon",
            ),
            RawNode(
                21,
                "",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "",
                width=48,
                height=48,
                client_point=ScreenPoint(560, 500),
                path="/windows_layer/faith_window/mystery_choice_panel/CPdxGuiPushButton",
            ),
        )
        faith_scr = classify_containers([RawContainer(3, "windows_layer", "faith_window", faith_nodes)], include_labels=False)[0][0]
        f_lbls = [it.label for it in faith_scr.all_items]
        self.assertIn("Dottrina fede 1", f_lbls)
        self.assertIn("Opzione 1", f_lbls)

    def test_win32_executor_fast_mode_respects_budget(self) -> None:
        class _DummyU32:
            def IsWindow(self, hwnd) -> int: return 0
            def GetSystemMetrics(self, idx) -> int: return 1920 if idx in (0, 78) else 1080
            def SetCursorPos(self, x, y) -> int: return 1
            def SendInput(self, n, arr, sz) -> int: return 1
            def PostMessageW(self, *a) -> int: return 1
            def ClientToScreen(self, hwnd, pt) -> int: return 0

        orig_u32 = action_executor_mod._U32
        action_executor_mod._U32 = _DummyU32()
        try:
            exe = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=False)
            out_empty: list[str] = []
            w1 = WidgetNode(701, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Incarico Cancelliere 1", client_point=ScreenPoint(200, 200))
            t0 = time.monotonic()
            ok = exe.hover_for_tooltip(w1, lambda: "", out_empty.append, fast_mode=True)
            dt = time.monotonic() - t0
            self.assertTrue(ok)
            self.assertEqual(out_empty, [""])
            self.assertLess(dt, 0.30)

            out_ok: list[str] = []
            ok2 = exe.hover_for_tooltip(w1, lambda: "Affari Esteri", out_ok.append, fast_mode=True)
            self.assertTrue(ok2)
            self.assertEqual(out_ok, ["Affari Esteri"])
        finally:
            action_executor_mod._U32 = orig_u32


if __name__ == "__main__":
    unittest.main()
