# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.1: radio buttons, exclusive_options, button_radio_label and locked checkboxes."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_ROOT.parent
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from appModules.ck3_core.controller import AccessibilityController
from appModules.ck3_core.models import (
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.speech_pipeline import (
    SpeechPipeline,
    format_disabled_activation_feedback,
    format_widget_announcement,
    is_radio_toggle,
)
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig


class _FakeSink:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.spoken.append((text, interrupt))

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        self.tones.append((hz, duration_ms, volume))


class _FakeProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self._snap = snap

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self._snap

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def last_status(self) -> ProviderStatus:
        return ProviderStatus.READY

    def last_hwnd(self) -> int:
        return 1

    def last_viewport(self) -> tuple[int, int]:
        return (1920, 1080)

    def close(self) -> None:
        pass


class _FakeExecutor:
    def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
        return True

    def click_screen_center(self, right_click: bool = False) -> bool:
        return True

    def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
        return True

    def hover_for_tooltip(self, widget, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        return False

    def open_find_title(self, query: str) -> bool:
        return False


class TestS101RadioAndExclusiveOptions(unittest.TestCase):
    def test_ram_radio_exclusive_options_label_group_and_decorators(self) -> None:
        _schema, be, vts, _gui_mgr, main_root, mk_w, mk_gfx, _mk_tt_obj, _mk_dh, link, _extra = _build_v150_ram_rig()
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, size=0x360)
        dlg = mk_w("CPdxGuiWidget", "character_interaction_confirmation_window", x=10, y=10, w=700, h=800, size=0x360)
        opt_grid = mk_w("CPdxGuiVBoxLayout", "options_grid", x=20, y=100, w=400, h=200, size=0x360)
        excl = mk_w("CPdxGuiVBoxLayout", "exclusive_options", x=20, y=120, w=400, h=160, size=0x360)

        g_on = mk_gfx(vts["CPdxGuiGfxTypePushButton"], gframe=2) if "CPdxGuiGfxTypePushButton" in vts else mk_gfx(vts["CPdxGuiGfxTypeCheckButton"], gframe=2)
        g_off = mk_gfx(vts["CPdxGuiGfxTypePushButton"], gframe=1) if "CPdxGuiGfxTypePushButton" in vts else mk_gfx(vts["CPdxGuiGfxTypeCheckButton"], gframe=1)

        # Exclusive option radio selected (disabled because HasOption == true)
        row_sel = mk_w("CPdxGuiHBoxLayout", "", x=20, y=120, w=380, h=32, size=0x360)
        rad_sel = mk_w("CPdxGuiPushButton", "button_checkbox", x=20, y=120, w=30, h=30, size=0x900, flags_d0=0x02, gfx_ptr=g_on)
        lbl_sel = mk_w("CPdxGuiTextbox", "", x=60, y=120, w=300, h=30, size=0x360, text="Concentrati sugli Agenti che aumentano la Segretezza")
        link(row_sel, [rad_sel, lbl_sel])

        # Exclusive option radio unselected and disabled (IsValid == false)
        row_off = mk_w("CPdxGuiHBoxLayout", "", x=20, y=160, w=380, h=32, size=0x360)
        rad_off = mk_w("CPdxGuiPushButton", "button_checkbox", x=20, y=160, w=30, h=30, size=0x900, flags_d0=0x02, gfx_ptr=g_off)
        lbl_off = mk_w("CPdxGuiTextbox", "", x=60, y=160, w=300, h=30, size=0x360, text="Equilibrio tra gli Agenti")
        link(row_off, [rad_off, lbl_off])
        link(excl, [row_sel, row_off])
        link(opt_grid, [excl])

        # button_radio_label (CPdxGuiButtonGroup wrapping non-transparent CPdxGuiPushButton name="button_checkbox")
        grp_radio = mk_w("CPdxGuiButtonGroup", "photo_preset", x=20, y=300, w=200, h=30, size=0x900)
        child_radio = mk_w("CPdxGuiPushButton", "button_checkbox", x=20, y=300, w=30, h=30, size=0x900, gfx_ptr=g_on)
        lbl_grp = mk_w("CPdxGuiTextbox", "", x=60, y=300, w=120, h=30, size=0x360, text="Preset foto")
        link(grp_radio, [child_radio, lbl_grp])

        # Decorative nested transparent radio (window_court_amenities.gui pattern: in_button=True, transparent=True, frame=2)
        grp_dec = mk_w("CPdxGuiButtonGroup", "amenity_outer", x=20, y=350, w=200, h=30, size=0x900)
        child_dec = mk_w("CPdxGuiPushButton", "button_checkbox", x=20, y=350, w=30, h=30, size=0x900, flags_d0=0x20, gfx_ptr=g_on)
        link(grp_dec, [child_dec])

        # Standalone transparent selected radio (window_activity_planner.gui: in_button=False, transparent=True, frame=2)
        act_wrap = mk_w("CPdxGuiWidget", "activity_planner", x=20, y=400, w=200, h=40, size=0x360)
        rad_planner = mk_w("CPdxGuiPushButton", "button_checkbox", x=20, y=400, w=30, h=30, size=0x900, flags_d0=0x20, gfx_ptr=g_on)
        link(act_wrap, [rad_planner])

        link(dlg, [opt_grid, grp_radio, grp_dec, act_wrap])
        link(win_layer, [dlg])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, schema_path=DEFAULT_SCHEMA_PATH, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot(include_labels=True)
            scr = snap.find_screen("character_interaction_confirmation_window")
            assert scr is not None

            it_sel = next(it for it in scr.all_items if it.widget_id == rad_sel)
            it_off = next(it for it in scr.all_items if it.widget_id == rad_off)
            it_grp = next(it for it in scr.all_items if it.widget_id == grp_radio)
            it_plan = next(it for it in scr.all_items if it.widget_id == rad_planner)

            self.assertEqual(it_sel.kind, WidgetKind.TOGGLE)
            self.assertTrue(it_sel.selected)
            self.assertFalse(it_sel.enabled)
            self.assertTrue(it_sel.is_radio)

            self.assertEqual(it_off.kind, WidgetKind.TOGGLE)
            self.assertFalse(it_off.selected)
            self.assertFalse(it_off.enabled)
            self.assertTrue(it_off.is_radio)

            self.assertEqual(it_grp.kind, WidgetKind.TOGGLE)
            self.assertTrue(it_grp.selected)
            self.assertTrue(it_grp.is_radio)

            self.assertTrue(it_plan.selected)
            self.assertTrue(it_plan.is_radio)

            # Direct method checks for decorative nested transparent radio vs standalone transparent radio
            wb_dec, cls_dec = prov._read_widget(child_dec, 0x900)
            assert wb_dec is not None
            self.assertFalse(
                prov._read_button_selected(
                    wb_dec,
                    "/windows_layer/window_court_amenities/button_radio",
                    name="button_checkbox",
                    cls=cls_dec,
                    is_transparent=True,
                    in_button=True,
                )
            )
            self.assertEqual(prov._inspect_button_group_checkbox(grp_dec), (False, False, False))
            self.assertEqual(prov._inspect_button_group_checkbox(grp_radio), (True, True, True))
        finally:
            prov.close()

    def test_speech_and_activation_feedback_distinguish_radio_vs_locked_checkbox(self) -> None:
        rad_sel = WidgetNode(
            widget_id=101,
            name="button_checkbox",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.TOGGLE,
            label="Segretezza",
            enabled=False,
            selected=True,
            is_radio=True,
            client_point=ScreenPoint(100, 100),
            path="/character_interaction_confirmation_window/options_grid/exclusive_options/button_checkbox",
        )
        rad_off = WidgetNode(
            widget_id=102,
            name="button_checkbox",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.TOGGLE,
            label="Equilibrio",
            enabled=False,
            selected=False,
            is_radio=True,
            client_point=ScreenPoint(100, 140),
            path="/character_interaction_confirmation_window/options_grid/exclusive_options/button_checkbox",
        )
        cb_locked = WidgetNode(
            widget_id=103,
            name="button_checkbox",
            class_name="CPdxGuiCheckButton",
            kind=WidgetKind.TOGGLE,
            label="Clausola feudale",
            tooltip="Imposta dal contratto",
            enabled=False,
            selected=True,
            is_radio=False,
            client_point=ScreenPoint(100, 180),
            path="/modify_vassal_contract_interaction_window/button_checkbox",
        )
        non_radio_path = WidgetNode(
            widget_id=104,
            name="radiology_note",
            class_name="CPdxGuiCheckButton",
            kind=WidgetKind.TOGGLE,
            label="Nota",
            enabled=False,
            selected=True,
            is_radio=False,
            path="/some_window/radiology_note",
        )
        indexed_radio_path = WidgetNode(
            widget_id=105,
            name="opt",
            class_name="CPdxGuiButtonGroup",
            kind=WidgetKind.TOGGLE,
            label="Opzione radio",
            enabled=False,
            selected=True,
            is_radio=False,
            path="/some_window/button_radio[0]/opt",
        )

        name_only_radio = WidgetNode(
            widget_id=106,
            name="button_radio",
            class_name="CPdxGuiButtonGroup",
            kind=WidgetKind.TOGGLE,
            label="Radio solo nome",
            enabled=False,
            selected=True,
            is_radio=False,
            path="",
        )

        self.assertTrue(is_radio_toggle(rad_sel))
        self.assertTrue(is_radio_toggle(indexed_radio_path))
        self.assertTrue(is_radio_toggle(name_only_radio))
        self.assertFalse(is_radio_toggle(cb_locked))
        self.assertFalse(is_radio_toggle(non_radio_path))

        ann_sel = format_widget_announcement(rad_sel)
        self.assertIn("attivato", ann_sel)
        self.assertNotIn("non disponibile", ann_sel)
        self.assertNotIn("bloccato", ann_sel)

        ann_off = format_widget_announcement(rad_off)
        self.assertIn("disattivato", ann_off)
        self.assertIn("non disponibile", ann_off)

        ann_cb = format_widget_announcement(cb_locked)
        self.assertIn("attivato", ann_cb)
        self.assertIn("bloccato", ann_cb)
        self.assertNotIn("non disponibile", ann_cb)

        self.assertEqual(format_disabled_activation_feedback(rad_sel, "Segretezza"), "Già selezionato, Segretezza")
        self.assertEqual(format_disabled_activation_feedback(cb_locked, "Clausola feudale"), "Bloccato (già attivato), Clausola feudale")
        self.assertEqual(format_disabled_activation_feedback(rad_off, "Equilibrio"), "Non disponibile, Equilibrio")

        scr = ScreenDialog(
            dialog_id=1,
            screen_key="character_interaction_confirmation_window",
            title="Conferma Interazione",
            is_modal=True,
            zones=(ScreenZone(key="proposal_and_send", title="Opzioni", items=(rad_sel, cb_locked)),),
        )
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr,))
        sink = _FakeSink()
        ctrl = AccessibilityController(_FakeProvider(snap), _FakeExecutor(), SpeechPipeline(sink=sink))
        ctrl._activate_item(snap, scr, rad_sel)
        self.assertIn("Già selezionato, Segretezza", sink.spoken[-1][0])
        self.assertTrue(len(sink.tones) >= 1 and sink.tones[-1][0] > 400.0)

        sink.spoken.clear()
        sink.tones.clear()
        ctrl._activate_item(snap, scr, rad_off)
        self.assertIn("Non disponibile, Equilibrio", sink.spoken[-1][0])
        self.assertTrue(len(sink.tones) >= 1 and sink.tones[-1][0] < 350.0)

        sink.spoken.clear()
        sink.tones.clear()
        ctrl._activate_item(snap, scr, cb_locked)
        joined = " | ".join(msg for msg, _ in sink.spoken)
        self.assertIn("Bloccato (già attivato), Clausola feudale", joined)
        self.assertIn("Motivo: Imposta dal contratto", joined)
        self.assertTrue(len(sink.tones) >= 1 and sink.tones[-1][0] < 350.0)


if __name__ == "__main__":
    unittest.main()
