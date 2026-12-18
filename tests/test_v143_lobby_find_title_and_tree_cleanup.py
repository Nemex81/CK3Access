# -*- coding: UTF-8 -*-
"""Regression tests for v1.4.3: wx TreeCtrl destruction guard, Italian Adventurer/Noble Family labels, and lobby find_title selection."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
SESSION_194152_DIR = (
    REPO_ROOT
    / "docs"
    / "report"
    / "allegati"
    / "live_snapshots"
    / "sessioni"
    / "sessione_20261202_194152_v1.4.2_pid24568"
)
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.atlas_explorer import AtlasExplorerModel  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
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
from appModules.ck3_core.text_cleaner import summarize_tooltip_for_item  # noqa: E402
import appModules.ck3_platform.action_executor as action_executor_mod  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_v141_holistic_cleanup_and_hardening import _MiniWidgetStub, _SizerStub, _TreeStub  # noqa: E402


def _parse_hex_or_int(value: object) -> int:
    return value if isinstance(value, int) else int(str(value), 0)


def _containers_from_capture(capture_path: Path) -> tuple[RawContainer, ...]:
    payload = json.loads(capture_path.read_text(encoding="utf-8"))
    out: list[RawContainer] = []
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
        out.append(
            RawContainer(
                container_id=_parse_hex_or_int(rc["container_id"]),
                layer_name=rc.get("layer_name", ""),
                root_name=rc.get("root_name", ""),
                nodes=enrich_and_aggregate_nodes(raw_nodes),
                active_shortcuts=tuple(rc.get("active_shortcuts", [])),
            )
        )
    return tuple(out)


class _LobbyFakeExecutor(FakeExecutor):
    def __init__(self) -> None:
        super().__init__()
        self.lobby_selects: list[tuple[int, int | None]] = []

    def lobby_select_from_find_title(
        self,
        title_widget: WidgetNode,
        close_widget: WidgetNode | None = None,
    ) -> bool:
        self.lobby_selects.append((title_widget.widget_id, close_widget.widget_id if close_widget else None))
        return True


def _make_lobby_snap(summary_text: str, *, include_find_title: bool = False) -> UISnapshot:
    ruler_lbl = f"Sovrano selezionato: {summary_text}" if summary_text else "Nessun sovrano selezionato sulla mappa (1 Gennaio, 867)."
    lobby_scr = ScreenDialog(
        dialog_id=10,
        screen_key="lobbyview",
        title="Selezione Sovrano su Mappa",
        is_modal=False,
        summary_text=summary_text or "1 Gennaio, 867",
        zones=(
            ScreenZone(
                "lobby_actions",
                "Azioni Partita e Regole",
                (WidgetNode(101, "start", "", WidgetKind.BUTTON, "Inizia", enabled=bool(summary_text), client_point=ScreenPoint(3430, 2090)),),
            ),
            ScreenZone(
                "selected_ruler",
                "Scheda Sovrano Selezionato",
                (WidgetNode(102, "card", "", WidgetKind.LABEL, ruler_lbl, interactive=False),),
            ),
        ),
    )
    if not include_find_title:
        return UISnapshot(status=ProviderStatus.READY, pid=24568, viewport_w=3840, viewport_h=2160, screens=(lobby_scr,))
    find_scr = ScreenDialog(
        dialog_id=20,
        screen_key="find_title_view",
        title="Trova Titolo",
        is_modal=True,
        zones=(
            ScreenZone(
                "results",
                "Risultati Titoli (1)",
                (
                    WidgetNode(
                        201,
                        "title_button",
                        "CPdxGuiPushButton",
                        WidgetKind.BUTTON,
                        "Ducato di Sardegna, Invio seleziona sovrano sulla mappa, Shift più Invio centra solo visuale",
                        client_point=ScreenPoint(3225, 666),
                    ),
                ),
            ),
            ScreenZone(
                "window_actions",
                "Azioni Finestra",
                (WidgetNode(202, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(3554, 342)),),
            ),
        ),
    )
    return UISnapshot(status=ProviderStatus.READY, pid=24568, viewport_w=3840, viewport_h=2160, screens=(find_scr, lobby_scr))


class TestV143LobbyFindTitleAndTreeCleanup(unittest.TestCase):
    def test_v142_session_194152_captures_and_find_title_hint_context(self) -> None:
        self.assertEqual(ADDON_VERSION, "1.9.2")
        cap_files = sorted(SESSION_194152_DIR.glob("00*.json"))
        self.assertEqual(len(cap_files), 4)

        for cap in cap_files:
            conts = _containers_from_capture(cap)
            screens, _, _ = classify_containers(conts, include_labels=False)
            for s in screens:
                qn = build_quick_nav_model(s)
                self.assertEqual([e.display_label for e in qn.entries if "opzione" in e.display_label.lower()], [])
                all_labels = [w.label for w in s.all_items]
                self.assertEqual([l for l in all_labels if "opzione" in l.lower()], [])
                if s.screen_key == "lobbyview":
                    self.assertIn("Crea il tuo Avventuriero", all_labels)
                    self.assertIn("Crea la tua Famiglia Nobile", all_labels)
                    self.assertNotIn("Crea sovrano speciale 1", all_labels)
                    self.assertNotIn("Crea sovrano speciale 2", all_labels)
                elif s.screen_key == "find_title_view":
                    self.assertTrue(any("Invio seleziona sovrano sulla mappa" in l for l in all_labels))
                    self.assertFalse(any("Invio apre titolo" in l for l in all_labels))

        # In active gameplay (no lobbyview), find_title_view keeps gameplay hint unchanged
        cap1_conts = _containers_from_capture(cap_files[0])
        only_find = tuple(c for c in cap1_conts if c.root_name == "find_title_view")
        gp_screens, _, _ = classify_containers(only_find, include_labels=False)
        self.assertEqual(len(gp_screens), 1)
        self.assertTrue(any("Invio apre titolo, Shift più Invio centra mappa per marcia" in w.label for w in gp_screens[0].all_items))

    def test_text_cleaner_translates_unlocalized_adventurer_and_noble_family(self) -> None:
        m1, c1 = summarize_tooltip_for_item("Crea sovrano speciale 1", "Create your own Adventurer")
        self.assertEqual(m1, "Crea il tuo Avventuriero")
        self.assertEqual(c1, "Crea il tuo Avventuriero")

        m2, c2 = summarize_tooltip_for_item("Crea sovrano speciale 2", "Create your own Noble Family")
        self.assertEqual(m2, "Crea la tua Famiglia Nobile")
        self.assertEqual(c2, "Crea la tua Famiglia Nobile")

    def test_executor_lobby_select_from_find_title_clicks_and_escape_fallback(self) -> None:
        class _RecordingU32:
            def __init__(self) -> None:
                self.cursors: list[tuple[int, int]] = []
                self.inputs: list[tuple[int, int, int]] = []

            def IsWindow(self, _hwnd) -> int:
                return 0

            def GetSystemMetrics(self, idx) -> int:
                return 3840 if idx in (0, 78) else 2160

            def SetCursorPos(self, x, y) -> int:
                self.cursors.append((x, y))
                return 1

            def SendInput(self, n, arr, _sz) -> int:
                if hasattr(arr, "_obj"):
                    items = [arr._obj]
                else:
                    items = [arr[i] for i in range(n)]
                for inp in items:
                    if inp.type == action_executor_mod.INPUT_MOUSE:
                        self.inputs.append((0, int(inp.u.mi.dwFlags), 0))
                    elif inp.type == action_executor_mod.INPUT_KEYBOARD:
                        self.inputs.append((1, int(inp.u.ki.wVk), int(inp.u.ki.dwFlags)))
                return n

            def PostMessageW(self, *_a) -> int:
                return 1

            def ClientToScreen(self, _hwnd, _pt) -> int:
                return 0

            def MapVirtualKeyW(self, _vk, _mode) -> int:
                return 1

        u32 = _RecordingU32()
        orig_u32 = action_executor_mod._U32
        action_executor_mod._U32 = u32
        try:
            exe = action_executor_mod.Win32ActionExecutor(viewport_getter=lambda: (3840, 2160), async_mode=False)
            title_w = WidgetNode(201, "title_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Ducato di Sardegna", client_point=ScreenPoint(3225, 666))
            close_w = WidgetNode(202, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(3554, 342))

            ok_with_close = exe.lobby_select_from_find_title(title_w, close_w)
            self.assertTrue(ok_with_close)
            self.assertEqual(u32.cursors, [(3225, 666), (3554, 342), (1920, 1080)])
            mouse_flags = [f for kind, f, _ in u32.inputs if kind == 0]
            self.assertTrue(any((f & action_executor_mod.MOUSEEVENTF_RIGHTDOWN) != 0 for f in mouse_flags))
            self.assertTrue(any((f & action_executor_mod.MOUSEEVENTF_LEFTDOWN) != 0 for f in mouse_flags))

            u32.cursors.clear()
            u32.inputs.clear()
            ok_without_close = exe.lobby_select_from_find_title(title_w, None)
            self.assertTrue(ok_without_close)
            self.assertEqual(u32.cursors, [(3225, 666), (1920, 1080)])
            kb_vks = [vk for kind, vk, _ in u32.inputs if kind == 1]
            self.assertIn(action_executor_mod.VK_ESCAPE, kb_vks)
        finally:
            action_executor_mod._U32 = orig_u32

    def test_controller_lobby_find_title_select_shift_timeout_and_control_enter(self) -> None:
        clock = [1000]
        snap_open = _make_lobby_snap("", include_find_title=True)
        prov = FakeProvider(snap_open)
        exe = _LobbyFakeExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: clock[0])

        # Initial poll focuses find_title_view above lobbyview
        ctrl.poll_once()
        sink.speeches.clear()

        # 1) Shift+Enter -> right-click camera pan only, zero C-06 timeout
        ctrl.dispatch_action("context_click")
        self.assertEqual(exe.clicks, [(201, True)])
        self.assertIsNone(ctrl._pending)
        self.assertTrue(any("Visuale centrata su Ducato di Sardegna. Premi Control più Invio" in msg for msg, _ in sink.speeches))

        # 2) Enter -> full lobby_select_from_find_title + preserved _pending across transition
        sink.speeches.clear()
        ctrl.dispatch_action("activate")
        self.assertEqual(exe.lobby_selects, [(201, 202)])
        self.assertIsNotNone(ctrl._pending)
        self.assertEqual(ctrl._pending.action_type, "lobby_select_title")
        self.assertTrue(any("Selezione di Ducato di Sardegna sulla mappa..." in msg for msg, _ in sink.speeches))

        # Intermediate poll at +250ms: find_title_view already closed, sovereign not selected yet
        clock[0] = 1250
        prov.snapshot = _make_lobby_snap("", include_find_title=False)
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertIsNotNone(ctrl._pending)
        self.assertEqual(sink.speeches, [])

        # Confirm poll at +900ms: sovereign now selected on lobbyview
        clock[0] = 1900
        prov.snapshot = _make_lobby_snap("Giudice Mariano di Arborea, 31", include_find_title=False)
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertTrue(any("Sovrano selezionato: Giudice Mariano di Arborea, 31" in msg for msg, _ in sink.speeches))

        # 3) Timeout path when center click lands on sea/unselected area
        clock[0] = 3000
        prov.snapshot = _make_lobby_snap("", include_find_title=True)
        ctrl.poll_once()
        ctrl.dispatch_action("activate")
        clock[0] = 3900
        prov.snapshot = _make_lobby_snap("", include_find_title=False)
        ctrl.poll_once()
        sink.speeches.clear()
        clock[0] = 6000
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertTrue(any("nessun sovrano selezionato al centro" in msg for msg, _ in sink.speeches))

        # 4) Control+Enter (click_map_center) on lobbyview: confirms ruler & handles empty water timeout
        sink.speeches.clear()
        clock[0] = 7000
        ctrl.dispatch_action("click_map_center")
        self.assertEqual(exe.center_clicks, [False])
        self.assertIsNotNone(ctrl._pending)
        self.assertEqual(ctrl._pending.action_type, "lobby_map_click")
        clock[0] = 8700
        ctrl.poll_once()
        self.assertTrue(any("Nessun sovrano selezionato in questo punto della mappa." in msg for msg, _ in sink.speeches))

        clock[0] = 9000
        ctrl.dispatch_action("click_map_center")
        clock[0] = 9200
        prov.snapshot = _make_lobby_snap("Duca Orso di Benevento, 40", include_find_title=False)
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertTrue(any("Sovrano selezionato: Duca Orso di Benevento, 40" in msg for msg, _ in sink.speeches))

    def test_wx_dialogs_unbind_and_survive_deleted_treectrl_during_close(self) -> None:
        unbind_calls: list[tuple[str, int]] = []

        class _TrackingTreeStub(_TreeStub):
            def Unbind(self, evt) -> None:
                unbind_calls.append(("tree", int(evt)))

        class _TrackingWidgetStub(_MiniWidgetStub):
            def Unbind(self, evt) -> None:
                unbind_calls.append(("widget", int(evt)))

        wx_stub = types.ModuleType("wx")
        wx_stub.Dialog = _TrackingWidgetStub
        wx_stub.BoxSizer = _SizerStub
        wx_stub.StaticText = _TrackingWidgetStub
        wx_stub.TextCtrl = _TrackingWidgetStub
        wx_stub.ListBox = _TrackingWidgetStub
        wx_stub.Choice = _TrackingWidgetStub
        wx_stub.TreeCtrl = _TrackingTreeStub
        wx_stub.Button = _TrackingWidgetStub
        for name, val in (
            ("DEFAULT_DIALOG_STYLE", 0), ("RESIZE_BORDER", 0), ("STAY_ON_TOP", 0),
            ("VERTICAL", 0), ("HORIZONTAL", 0), ("TE_PROCESS_ENTER", 0),
            ("TE_MULTILINE", 0), ("TE_READONLY", 0), ("TE_WORDWRAP", 0),
            ("LEFT", 0), ("RIGHT", 0), ("TOP", 0), ("BOTTOM", 0), ("ALL", 0),
            ("EXPAND", 0), ("ALIGN_RIGHT", 0), ("ID_CANCEL", 0),
            ("TR_DEFAULT_STYLE", 0), ("TR_HIDE_ROOT", 0),
            ("EVT_TEXT", 101), ("EVT_TEXT_ENTER", 102), ("EVT_KEY_DOWN", 103),
            ("EVT_LISTBOX", 104), ("EVT_LISTBOX_DCLICK", 105), ("EVT_CHOICE", 106),
            ("EVT_TREE_ITEM_EXPANDING", 107), ("EVT_TREE_SEL_CHANGED", 108),
            ("EVT_TREE_ITEM_ACTIVATED", 109), ("EVT_BUTTON", 110),
            ("EVT_CHAR_HOOK", 111), ("EVT_CLOSE", 112),
        ):
            setattr(wx_stub, name, val)
        wx_stub.NOT_FOUND = -1

        gui_stub = types.ModuleType("gui")
        gui_stub.mainFrame = types.SimpleNamespace(prePopup=lambda: None, postPopup=lambda: None)

        atlas = MapAtlas()
        model = AtlasExplorerModel(atlas)

        with patch.dict(sys.modules, {"wx": wx_stub, "gui": gui_stub}):
            for m in (
                "appModules.ck3_platform.atlas_explorer_dialog",
                "appModules.ck3_platform.quick_navigator_dialog",
            ):
                sys.modules.pop(m, None)
            import appModules.ck3_platform.atlas_explorer_dialog as aed  # noqa: E402
            import appModules.ck3_platform.quick_navigator_dialog as qnd  # noqa: E402

            # Deleted TreeCtrl event raising C++ RuntimeError must be safely ignored
            closed_count = [0]
            dlg = aed.CK3AtlasExplorerDialog(
                None,
                model,
                initial_title_id="c_roma",
                on_action=lambda _t, _m: None,
                on_closed=lambda: closed_count.__setitem__(0, closed_count[0] + 1),
            )

            class _DeletedTree:
                def GetItemData(self, _item):
                    raise RuntimeError("wrapped C/C++ object of type TreeCtrl has been deleted")

                def Unbind(self, evt) -> None:
                    unbind_calls.append(("deleted_tree", int(evt)))

            dlg._tree = _DeletedTree()
            ev = types.SimpleNamespace(GetItem=lambda: types.SimpleNamespace(IsOk=lambda: True))
            dlg._on_tree_sel_changed(ev)
            dlg._on_tree_expanding(ev)

            # _close_and_cleanup must Unbind events before Destroy and remain idempotent
            dlg._close_and_cleanup(notify_closed=True)
            dlg._close_and_cleanup(notify_closed=True)
            self.assertEqual(closed_count[0], 1)
            self.assertIn(("deleted_tree", 108), unbind_calls)
            self.assertIn(("deleted_tree", 107), unbind_calls)

            # QuickNavigatorDialog & HelpDialog idempotent cleanup
            qn_model = build_quick_nav_model(_make_lobby_snap("", include_find_title=False).screens[0])
            qn_closed = [0]
            qdlg = qnd.CK3QuickNavigatorDialog(
                None,
                qn_model,
                on_action=lambda _e, _m: None,
                on_closed=lambda: qn_closed.__setitem__(0, qn_closed[0] + 1),
            )
            qdlg._close_and_cleanup(notify_closed=True)
            qdlg._close_and_cleanup(notify_closed=True)
            self.assertEqual(qn_closed[0], 1)


if __name__ == "__main__":
    unittest.main()
