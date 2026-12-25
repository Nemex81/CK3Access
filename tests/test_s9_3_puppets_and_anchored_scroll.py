# -*- coding: UTF-8 -*-
"""Comprehensive tests for S9.3: accessible puppet interactions and universal anchored list scrolling."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
for p in (str(ADDON_ROOT), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.gameplay_classifier import classify_interaction_menu_window  # noqa: E402
from appModules.ck3_core.intrigue_classifier import classify_intrigue_window  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    ScrollAreaState,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.scroll_and_controls import (  # noqa: E402
    compute_page_scroll_steps,
    find_matching_widget,
    find_next_visible_after_scroll,
    item_scroll_identity,
)
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.text_cleaner import needs_tooltip_enrichment  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeSpeechSink  # noqa: E402


class _VirtualizedCourtProvider:
    """Simulates a virtualized CK3 court list (15 courtiers, page size 6) recycling widget_ids 1001..1006."""

    def __init__(self, total: int = 15, page_size: int = 6) -> None:
        self.total = total
        self.page_size = page_size
        self.offset = 0
        self.sa_max = 300.0
        self.sa_wheel = 25.0
        self.reads = 0

    def scroll_by_steps(self, delta_steps: int) -> None:
        # Negative wheel steps scroll down (increase offset)
        step_px = -delta_steps * self.sa_wheel
        row_h = 50.0
        delta_rows = int(round(step_px / row_h))
        if delta_rows == 0:
            delta_rows = 1 if delta_steps < 0 else -1
        self.offset = max(0, min(max(0, self.total - self.page_size), self.offset + delta_rows))

    def _build_snap(self) -> UISnapshot:
        max_off = max(1, self.total - self.page_size)
        v_val = (self.offset / max_off) * self.sa_max
        sa = ScrollAreaState(
            clip_left=100.0,
            clip_top=100.0,
            clip_right=600.0,
            clip_bottom=400.0,
            anchor_point=ScreenPoint(350.0, 250.0),
            v_value=v_val,
            v_min=0.0,
            v_max=self.sa_max,
            v_wheelstep=self.sa_wheel,
            has_v_scroll=True,
        )
        items: list[WidgetNode] = []
        for slot in range(self.page_size):
            idx = self.offset + slot
            if idx >= self.total:
                break
            num = idx + 1
            items.append(
                WidgetNode(
                    widget_id=1001 + slot,  # Recycled RAM pointer!
                    name="courtier_row",
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.BUTTON,
                    label=f"Cortigiano {num}",
                    client_point=ScreenPoint(220.0, 125.0 + slot * 45.0),
                    zone_key="courtiers",
                    scrollable=True,
                    scroll_area=sa,
                    character_id=100 + num,
                )
            )
        scr = ScreenDialog(
            dialog_id=77,
            screen_key="court_window",
            title="Corte",
            is_modal=False,
            zones=(ScreenZone("courtiers", "Cortigiani", tuple(items), scrollable=True),),
        )
        return UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            hwnd=1,
            viewport_w=1920,
            viewport_h=1080,
            scale=1.0,
            screens=(scr,),
        )

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        del include_labels, hud_mode
        self.reads += 1
        return self._build_snap()

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def read_hovered_widget_id(self) -> int:
        return 0

    def is_widget_or_descendant(self, candidate_ptr: int, target_ptr: int, max_depth: int = 8) -> bool:
        return candidate_ptr == target_ptr

    def close(self) -> None:
        return None


class _RecyclingExecutor(FakeExecutor):
    def __init__(self, on_scroll=None) -> None:
        super().__init__()
        self._on_scroll = on_scroll
        self.async_scrolls: list[tuple[int, int, bool]] = []
        self.hovers: list[int] = []

    def scroll_widget_async(self, widget, delta_steps: int, *, horizontal: bool = False, on_done=None) -> bool:
        self.async_scrolls.append((widget.widget_id, delta_steps, horizontal))
        self.scrolls.append((widget.widget_id, delta_steps))
        if self._on_scroll is not None:
            self._on_scroll(delta_steps, horizontal)
        if on_done is not None:
            on_done()
        return True

    def hover_for_tooltip(self, widget, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        self.hovers.append(widget.widget_id)
        on_result_cb(tooltip_reader_fn())
        return True


class _SingleSnapProvider:
    def __init__(self, snaps: list[UISnapshot]) -> None:
        self._snaps = snaps
        self._idx = 0

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        del include_labels, hud_mode
        cur = self._snaps[min(self._idx, len(self._snaps) - 1)]
        return cur

    def advance(self) -> None:
        if self._idx + 1 < len(self._snaps):
            self._idx += 1

    def read_tooltip_only(self) -> str:
        return "Descrizione estesa tooltip"

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""

    def read_hovered_widget_id(self) -> int:
        return 9999

    def is_widget_or_descendant(self, candidate_ptr: int, target_ptr: int, max_depth: int = 8) -> bool:
        return candidate_ptr == target_ptr

    def close(self) -> None:
        return None


class TestS93PuppetsAndAnchoredScroll(unittest.TestCase):
    def test_interaction_menu_puppet_tooltip_label_zone_order_exit_and_summary(self) -> None:
        base = "/top/character_interaction_menu_window"
        raw_nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Re Federico", interactive=False, path=f"{base}/character_info/character_name"),
            RawNode(2, "button_pin", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fissa", interactive=True, path=f"{base}/character_info/button_pin", sort_y=10.0),
            RawNode(
                3,
                "interaction_button",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "Invia Dono",
                interactive=True,
                path=f"{base}/category_interaction_list/interaction_widget/interaction_button",
                sort_y=50.0,
            ),
            RawNode(
                4,
                "",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "4",
                interactive=True,
                path=f"{base}/puppet_item_selection_flowcontainer/available_puppet_button",
                static_tooltip="Interazioni Agente Teologico\nBurattino: Vescovo Anselmo",
                sort_y=80.0,
                sort_x=10.0,
            ),
        )
        cont = RawContainer(10, "top", "character_interaction_menu_window", raw_nodes)
        scr = classify_interaction_menu_window(cont, raw_nodes, raw_nodes, include_labels=False)
        self.assertEqual([z.key for z in scr.zones], ["main_interactions", "puppet_filters", "character_actions"])
        p_zone = scr.zones[1]
        self.assertEqual(p_zone.title, "Filtri Burattino")
        self.assertEqual(
            p_zone.items[0].label,
            "Agisci come Burattino: Vescovo Anselmo, Interazioni Agente Teologico (4 azioni)",
        )
        self.assertIn("1 burattino disponibile, premi Alt più Freccia Destra per Filtri Burattino", scr.summary_text)

        # Active puppet mode places "Esci da modalità burattino" first in puppet_filters and updates summary
        raw_active = raw_nodes + (
            RawNode(5, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Agendo come Vescovo Anselmo", interactive=False, path=f"{base}/puppet_info/character_name"),
            RawNode(6, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", interactive=True, path=f"{base}/puppet_info/button_close"),
        )
        cont_active = RawContainer(11, "top", "character_interaction_menu_window", raw_active)
        scr_active = classify_interaction_menu_window(cont_active, raw_active, raw_active, include_labels=False)
        self.assertEqual(scr_active.zones[1].items[0].label, "Esci da modalità burattino")
        self.assertIn("Modalità burattino attiva: Agendo come Vescovo Anselmo", scr_active.summary_text)

        # Fallback without tooltip stays backward-compatible and triggers lazy smart hover
        raw_no_tt = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Re Federico", interactive=False, path=f"{base}/character_info/character_name"),
            RawNode(
                4,
                "",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                "3",
                interactive=True,
                path=f"{base}/puppet_item_selection_flowcontainer/available_puppet_button",
                static_tooltip="",
                has_tooltip=True,
            ),
        )
        scr_no_tt = classify_interaction_menu_window(
            RawContainer(12, "top", "character_interaction_menu_window", raw_no_tt),
            raw_no_tt,
            raw_no_tt,
            include_labels=False,
        )
        lbl_fb = scr_no_tt.zones[0].items[0].label
        self.assertEqual(lbl_fb, "Opzione burattino 1 (3 azioni)")
        self.assertTrue(needs_tooltip_enrichment(lbl_fb, kind_value="tab", interactive=True))

    def test_intrigue_puppets_tab_master_detail_and_empty(self) -> None:
        base = "/windows_layer/intrigue_window"
        tabs = (
            RawNode(1, "open_scheme_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Complotti", interactive=True, selected=False, path=f"{base}/tabs/open_scheme_tab"),
            RawNode(2, "open_hooks_and_secrets_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Ganci", interactive=True, selected=False, path=f"{base}/tabs/open_hooks_and_secrets_tab"),
            RawNode(3, "open_puppets_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Burattini", interactive=True, selected=True, path=f"{base}/tabs/open_puppets_tab"),
        )
        p_base = f"{base}/vbox_puppet_section/scroll_puppet_decisions"
        p_nodes = tabs + (
            RawNode(10, "puppet_portrait", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Vescovo Anselmo", interactive=True, path=f"{p_base}/widget_puppet_entry[0]/puppet_portrait", sort_y=100.0),
            RawNode(11, "gold_label", "CPdxGuiTextbox", WidgetKind.LABEL, "Oro 120", interactive=False, path=f"{p_base}/widget_puppet_entry[0]/gold_label", sort_y=110.0),
            RawNode(12, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path=f"{p_base}/widget_puppet_entry[0]/schemes/button_close", sort_y=140.0),
            RawNode(20, "choose_puppet", "CPdxGuiPushButton", WidgetKind.BUTTON, "Scegli burattino", interactive=True, path=f"{p_base}/widget_puppet_entry[1]/choose_puppet", sort_y=420.0),
        )
        scr = classify_intrigue_window(RawContainer(50, "middle", "intrigue_window", p_nodes), p_nodes, p_nodes, include_labels=True)
        by_zone = {z.key: z for z in scr.zones}
        self.assertIn("puppets", by_zone)
        self.assertEqual(len(by_zone["puppets"].items), 2)
        self.assertIn("Vescovo Anselmo", by_zone["puppets"].items[0].label)
        self.assertIn("1 complotto attivo", by_zone["puppets"].items[0].label)
        self.assertEqual(scr.summary_text, "Burattini: 2 burattini.")
        det0 = scr.detail_items_for_group(by_zone["puppets"].items[0].group_key)
        self.assertTrue(any("Annulla complotto del burattino" in d.label for d in det0))

        # Empty puppets tab
        scr_empty = classify_intrigue_window(RawContainer(51, "middle", "intrigue_window", tabs), tabs, tabs, include_labels=True)
        self.assertEqual(scr_empty.summary_text, "Burattini: nessun burattino attivo.")
        empty_zone = next(z for z in scr_empty.zones if z.key == "puppets")
        self.assertEqual(empty_zone.items[0].label, "Nessun burattino attivo")

    def test_anchored_edge_scroll_virtualized_court_list_down_up_and_true_end(self) -> None:
        prov = _VirtualizedCourtProvider(total=15, page_size=6)
        exe = _RecyclingExecutor(on_scroll=lambda steps, _h: prov.scroll_by_steps(steps))
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        ctrl.poll_once()

        # Verify proportional scroll steps from viewport geometry (300 / 25 * 0.72 = ~9 notches)
        sa0 = ctrl.last_snapshot.screens[0].zones[0].items[0].scroll_area
        self.assertEqual(compute_page_scroll_steps(sa0, edge_dir=1, scale=1.0), -9)

        # Move to courtier 6 (index 5)
        for _ in range(5):
            ctrl.dispatch_action("next_item")
        _, cur, _, idx = ctrl._current_zone_and_item(ctrl.last_snapshot.screens[0])
        self.assertEqual(idx, 5)
        self.assertEqual(cur.label, "Cortigiano 6")

        # Next item at bottom edge must scroll, refresh, anchor cursor on Cortigiano 7 and speak it!
        sink.speeches.clear()
        ctrl.dispatch_action("next_item")
        self.assertTrue(exe.async_scrolls)
        _, cur_after, _, _ = ctrl._current_zone_and_item(ctrl.last_snapshot.screens[0])
        self.assertEqual(cur_after.label, "Cortigiano 7")
        self.assertTrue(any("Cortigiano 7" in msg for msg, _ in sink.speeches))

        # Jump to top edge of current page and press prev_item -> re-anchors on previous courtier
        ctrl._set_cursor("court_window", 0, 0)
        cur_top_lbl = ctrl.last_snapshot.screens[0].zones[0].items[0].label
        cur_top_num = int(cur_top_lbl.split()[-1])
        sink.speeches.clear()
        ctrl.dispatch_action("prev_item")
        _, cur_up, _, _ = ctrl._current_zone_and_item(ctrl.last_snapshot.screens[0])
        self.assertEqual(cur_up.label, f"Cortigiano {cur_top_num - 1}")
        self.assertTrue(any(cur_up.label in msg for msg, _ in sink.speeches))

        # Scroll to real bottom (courtier 15) and verify no premature wrap-around
        prov.offset = prov.total - prov.page_size - 1
        ctrl.poll_once()
        cur_scr = ctrl.last_snapshot.screens[0]
        ctrl._set_cursor("court_window", 0, len(cur_scr.zones[0].items) - 1)
        sink.speeches.clear()
        ctrl.dispatch_action("next_item")
        # Either anchors onto newly revealed Cortigiano 15 or announces Fine elenco at v_max
        _, cur_end, _, _ = ctrl._current_zone_and_item(ctrl.last_snapshot.screens[0])
        self.assertEqual(cur_end.label, "Cortigiano 15")
        self.assertNotEqual(cur_end.label, "Cortigiano 1")

    def test_auto_scroll_then_activate_recovers_after_widget_id_recycling(self) -> None:
        sa = ScrollAreaState(
            clip_left=100.0,
            clip_top=100.0,
            clip_right=600.0,
            clip_bottom=400.0,
            anchor_point=ScreenPoint(350.0, 250.0),
            v_value=0.0,
            v_min=0.0,
            v_max=200.0,
            v_wheelstep=25.0,
            has_v_scroll=True,
        )
        before_char = WidgetNode(
            2001, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Duca Goffredo",
            client_point=ScreenPoint(220.0, 520.0), zone_key="courtiers", scrollable=True, scroll_area=sa, character_id=505,
        )
        after_char = WidgetNode(
            9999, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Duca Goffredo",
            client_point=ScreenPoint(220.0, 250.0), zone_key="courtiers", scrollable=True, scroll_area=sa, character_id=505,
        )
        before_grp = WidgetNode(
            2002, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Decisione Festa",
            client_point=ScreenPoint(220.0, 540.0), zone_key="decisions", scrollable=True, scroll_area=sa, group_key="dec_feast",
        )
        after_grp = WidgetNode(
            9998, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Decisione Festa",
            client_point=ScreenPoint(220.0, 260.0), zone_key="decisions", scrollable=True, scroll_area=sa, group_key="dec_feast",
        )
        snap0 = UISnapshot(
            status=ProviderStatus.READY, pid=1, hwnd=1, viewport_w=1920, viewport_h=1080,
            screens=(ScreenDialog(1, "court_window", "Corte", False, (ScreenZone("courtiers", "Cortigiani", (before_char, before_grp), scrollable=True),)),),
        )
        snap1 = UISnapshot(
            status=ProviderStatus.READY, pid=1, hwnd=1, viewport_w=1920, viewport_h=1080,
            screens=(ScreenDialog(1, "court_window", "Corte", False, (ScreenZone("courtiers", "Cortigiani", (after_char, after_grp), scrollable=True),)),),
        )

        # Case 1: recovery via character_id
        prov = _SingleSnapProvider([snap0, snap1])
        exe = _RecyclingExecutor(on_scroll=lambda _s, _h: prov.advance())
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(FakeSpeechSink()))
        ctrl.poll_once()
        ctrl.dispatch_action("activate")
        self.assertEqual(len(exe.clicks), 1)
        self.assertEqual(exe.clicks[0][0], 9999)

        # Case 2: recovery via group_key without character_id
        matched_grp = find_matching_widget(snap1.screens[0], before_grp, preferred_zone_key="courtiers")
        self.assertIsNotNone(matched_grp)
        self.assertEqual(matched_grp[2].widget_id, 9998)

    def test_manual_scroll_list_repositions_cursor_and_read_tooltip_autoscrolls(self) -> None:
        prov = _VirtualizedCourtProvider(total=15, page_size=6)
        exe = _RecyclingExecutor(on_scroll=lambda steps, _h: prov.scroll_by_steps(steps))
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        ctrl.poll_once()
        sink.speeches.clear()

        self.assertTrue(ctrl.dispatch_action("scroll_down"))
        _, cur, _, _ = ctrl._current_zone_and_item(ctrl.last_snapshot.screens[0])
        self.assertNotEqual(cur.label, "Cortigiano 1")
        self.assertTrue(any("percento," in msg and cur.label in msg for msg, _ in sink.speeches))

        # read_tooltip on offscreen item with scroll_area triggers auto-scroll + smart hover
        sa = ScrollAreaState(
            clip_left=100.0, clip_top=100.0, clip_right=600.0, clip_bottom=400.0,
            anchor_point=ScreenPoint(350.0, 250.0), v_value=0.0, v_min=0.0, v_max=200.0, v_wheelstep=25.0, has_v_scroll=True,
        )
        w_off = WidgetNode(
            3001, "item_tt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Reliquia",
            client_point=ScreenPoint(220.0, 560.0), zone_key="main", scrollable=True, scroll_area=sa, has_tooltip=True,
        )
        w_on = WidgetNode(
            9999, "item_tt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Reliquia",
            client_point=ScreenPoint(220.0, 240.0), zone_key="main", scrollable=True, scroll_area=sa, has_tooltip=True,
        )
        s0 = UISnapshot(status=ProviderStatus.READY, pid=1, hwnd=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(2, "artifacts", "Artefatti", False, (ScreenZone("main", "Lista", (w_off,), scrollable=True),)),))
        s1 = UISnapshot(status=ProviderStatus.READY, pid=1, hwnd=1, viewport_w=1920, viewport_h=1080, screens=(ScreenDialog(2, "artifacts", "Artefatti", False, (ScreenZone("main", "Lista", (w_on,), scrollable=True),)),))
        p_tt = _SingleSnapProvider([s0, s1])
        exe_tt = _RecyclingExecutor(on_scroll=lambda _s, _h: p_tt.advance())
        sink_tt = FakeSpeechSink()
        ctrl_tt = AccessibilityController(p_tt, exe_tt, SpeechPipeline(sink_tt))
        ctrl_tt.poll_once()
        self.assertTrue(ctrl_tt.dispatch_action("read_tooltip"))
        self.assertEqual(len(exe_tt.async_scrolls), 1)
        self.assertEqual(exe_tt.hovers, [9999])
        self.assertFalse(any("Elemento fuori schermo" in m for m, _ in sink_tt.speeches))

    def test_homonyms_disambiguation_in_find_next_visible_after_scroll(self) -> None:
        w1 = WidgetNode(1, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cavaliere Giovanni", zone_key="z")
        w2 = WidgetNode(2, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cavaliere Marco", zone_key="z")
        w3 = WidgetNode(3, "row", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cavaliere Giovanni", zone_key="z")
        before_ids = [item_scroll_identity(w1), item_scroll_identity(w2)]
        after_items = (w2, w3)
        nxt = find_next_visible_after_scroll(before_ids, after_items, item_scroll_identity(w2), edge_dir=1)
        self.assertEqual(nxt, 1)


if __name__ == "__main__":
    unittest.main()
