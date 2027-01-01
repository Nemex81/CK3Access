# -*- coding: UTF-8 -*-
"""Holistic hardening, bugfix, cleanup, and invariant tests for v1.4.1 (Blocks A-D)."""

from __future__ import annotations

import ast
import configparser
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.atlas_explorer import AtlasExplorerModel  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.diagnostics_session import DiagnosticSessionManager  # noqa: E402
from appModules.ck3_core.gameplay_classifier import GAMEPLAY_PANEL_ROOTS, HUD_CONTAINER_ROOTS  # noqa: E402
from appModules.ck3_core.interaction_classifier import INTERACTION_SCREEN_ROOTS  # noqa: E402
from appModules.ck3_core.map_atlas import MapAtlas  # noqa: E402
from appModules.ck3_core.military_war_classifier import MILITARY_WAR_SCREEN_ROOTS  # noqa: E402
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
from appModules.ck3_core.quick_navigator import build_quick_nav_model, filter_quick_nav_entries  # noqa: E402
from appModules.ck3_core.settings_and_rules_classifier import SETTINGS_AND_RULES_ROOTS  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.strategy_and_dlc_classifier import STRATEGY_AND_DLC_ROOTS  # noqa: E402
from appModules.ck3_core.system_and_notifications_classifier import NOTIFICATION_SCREEN_ROOTS, SYSTEM_SCREEN_ROOTS  # noqa: E402
from appModules.ck3_core.extended_windows_classifier import EXTENDED_SPECIALIZED_ROOTS
from appModules.ck3_core.multiplayer_classifier import MULTIPLAYER_SCREEN_ROOTS  # noqa: E402
from appModules.ck3_core.window_catalog import EVENT_SCREEN_KEYS  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class _MiniWidgetStub:
    def __init__(self, *args, **kwargs) -> None:
        self._value = str(kwargs.get("value", ""))
        self._items: list[object] = []
        self._selection = -1

    def Bind(self, *_a, **_k) -> None:
        pass

    def SetName(self, *_a, **_k) -> None:
        pass

    def SetValue(self, val: str) -> None:
        self._value = str(val)

    def GetValue(self) -> str:
        return self._value

    def Set(self, items) -> None:
        self._items = list(items)
        self._selection = -1

    def SetSelection(self, idx: int) -> None:
        self._selection = int(idx)

    def GetSelection(self) -> int:
        return self._selection

    def Enable(self, *_a, **_k) -> None:
        pass

    def SetInsertionPoint(self, *_a, **_k) -> None:
        pass

    def SetFocus(self) -> None:
        pass

    def Show(self) -> None:
        pass

    def Hide(self) -> None:
        pass

    def Raise(self) -> None:
        pass

    def IsShown(self) -> bool:
        return True

    def Destroy(self) -> None:
        pass

    def Close(self) -> None:
        pass

    def SetSizerAndFit(self, *_a, **_k) -> None:
        pass

    def CentreOnScreen(self) -> None:
        pass


class _TreeItemStub:
    def __init__(self, label: str, data=None) -> None:
        self.label = label
        self.data = data
        self.children: list[_TreeItemStub] = []

    def IsOk(self) -> bool:
        return True


class _TreeStub(_MiniWidgetStub):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._root: _TreeItemStub | None = None
        self._sel: _TreeItemStub | None = None

    def AddRoot(self, label: str) -> _TreeItemStub:
        self._root = _TreeItemStub(label)
        return self._root

    def AppendItem(self, parent: _TreeItemStub, label: str, data=None) -> _TreeItemStub:
        child = _TreeItemStub(label, data=data)
        parent.children.append(child)
        return child

    def DeleteChildren(self, item: _TreeItemStub) -> None:
        item.children.clear()

    def Expand(self, _item: _TreeItemStub) -> None:
        pass

    def EnsureVisible(self, _item: _TreeItemStub) -> None:
        pass

    def SelectItem(self, item: _TreeItemStub) -> None:
        self._sel = item

    def GetSelection(self) -> _TreeItemStub | None:
        return self._sel

    def GetItemData(self, item: _TreeItemStub):
        return item.data


class _SizerStub:
    def __init__(self, *_a, **_k) -> None:
        pass

    def Add(self, *_a, **_k) -> None:
        pass


class _DialogStub(_MiniWidgetStub):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.closed_calls = 0

    def _close_and_cleanup(self, *, notify_closed: bool = True) -> None:
        self.closed_calls += 1


class TestV141HolisticCleanupAndHardening(unittest.TestCase):
    def test_single_addon_version_source_across_modules_and_manifest(self) -> None:
        self.assertEqual(ADDON_VERSION, "2.1.0")
        cp = configparser.ConfigParser()
        cp.read_string("[addon]\n" + (ADDON_ROOT / "manifest.ini").read_text(encoding="utf-8"))
        self.assertEqual(cp["addon"]["version"], ADDON_VERSION)

        mgr = DiagnosticSessionManager()
        self.assertEqual(mgr._addon_version, ADDON_VERSION)

        ctrl = AccessibilityController(FakeProvider(UISnapshot(status=ProviderStatus.NOT_RUNNING)), FakeExecutor(), SpeechPipeline(FakeSpeechSink()))
        self.assertEqual(ctrl._addon_version, ADDON_VERSION)
        self.assertEqual(ctrl._diagnostics._addon_version, ADDON_VERSION)

    def test_atlas_dialog_search_updates_active_title_and_prevents_double_dispatch(self) -> None:
        class _NoopWidget:
            def __init__(self, *_a, **_k) -> None:
                self._val = ""

            def __getattr__(self, _name: str):
                return lambda *_a, **_k: None

            def SetValue(self, v: str) -> None:
                self._val = v

            def GetValue(self) -> str:
                return self._val

            def GetSelection(self) -> int:
                return -1

        wx_stub = types.ModuleType("wx")
        wx_stub.Dialog = _MiniWidgetStub
        wx_stub.BoxSizer = _SizerStub
        wx_stub.StaticText = _MiniWidgetStub
        wx_stub.TextCtrl = _MiniWidgetStub
        wx_stub.ListBox = _MiniWidgetStub
        wx_stub.TreeCtrl = _TreeStub
        wx_stub.Button = _MiniWidgetStub
        for name in (
            "DEFAULT_DIALOG_STYLE", "RESIZE_BORDER", "STAY_ON_TOP", "VERTICAL", "HORIZONTAL",
            "TE_PROCESS_ENTER", "TE_MULTILINE", "TE_READONLY", "TE_WORDWRAP",
            "LEFT", "RIGHT", "TOP", "BOTTOM", "ALL", "EXPAND", "ID_CANCEL",
            "TR_DEFAULT_STYLE", "TR_HIDE_ROOT",
            "EVT_TEXT", "EVT_TEXT_ENTER", "EVT_KEY_DOWN", "EVT_LISTBOX",
            "EVT_LISTBOX_DCLICK", "EVT_TREE_ITEM_EXPANDING", "EVT_TREE_SEL_CHANGED",
            "EVT_TREE_ITEM_ACTIVATED", "EVT_BUTTON", "EVT_CHAR_HOOK", "EVT_CLOSE",
        ):
            setattr(wx_stub, name, 0)
        wx_stub.NOT_FOUND = -1

        gui_stub = types.ModuleType("gui")
        gui_stub.mainFrame = types.SimpleNamespace(prePopup=lambda: None, postPopup=lambda: None)

        atlas = MapAtlas()
        model = AtlasExplorerModel(atlas)
        actions: list[tuple[str, str]] = []

        with patch.dict(sys.modules, {"wx": wx_stub, "gui": gui_stub}):
            sys.modules.pop("appModules.ck3_platform.atlas_explorer_dialog", None)
            import appModules.ck3_platform.atlas_explorer_dialog as aed  # noqa: E402

            dlg = aed.CK3AtlasExplorerDialog(
                None,
                model,
                initial_title_id="c_roma",
                on_action=lambda tid, mode: actions.append((tid, mode)),
            )
            self.assertEqual(dlg._selected_title_id(), "c_roma")

            # Typing in search box selects first search hit in _results_list WITHOUT firing EVT_LISTBOX;
            # tree still points to old c_roma, but _active_node_id tracks the search result.
            dlg._search_ctrl.SetValue("firenze")
            dlg._on_search_changed(None)
            self.assertTrue(len(dlg._search_results) > 0)
            expected_tid = dlg._search_results[0].title_id
            self.assertNotEqual(expected_tid, "c_roma")
            self.assertEqual(dlg._selected_title_id(), expected_tid)

            # Second trigger must be ignored once _dispatched_choice is set
            dlg._trigger_current("center_in_game")
            dlg._trigger_current("center_in_game")
            self.assertEqual(actions, [(expected_tid, "center_in_game")])

    def test_atlas_dialog_no_loading_dummy_macro_enter_and_quick_details(self) -> None:
        appended: list[str] = []
        has_children_calls: list[tuple[int, bool]] = []
        expanded_ids: set[int] = set()
        spoken: list[str] = []
        next_id = [1]

        class _Item:
            def __init__(self, iid: int, label: str, data=None) -> None:
                self.iid = iid
                self.label = label
                self.data = data

            def IsOk(self) -> bool:
                return True

        class _FakeTree:
            def __init__(self, *_a, **_k) -> None:
                self._items: dict[int, _Item] = {}
                self._sel: _Item | None = None
                self._children: dict[int, list[_Item]] = {}

            def SetName(self, _n: str) -> None:
                pass

            def Bind(self, *_a) -> None:
                pass

            def AddRoot(self, lbl: str) -> _Item:
                it = _Item(0, lbl)
                self._items[0] = it
                self._children[0] = []
                return it

            def AppendItem(self, parent: _Item, lbl: str, data=None) -> _Item:
                iid = next_id[0]
                next_id[0] += 1
                it = _Item(iid, lbl, data)
                self._items[iid] = it
                self._children.setdefault(parent.iid, []).append(it)
                self._children[iid] = []
                appended.append(lbl)
                return it

            def SetItemHasChildren(self, item: _Item, has: bool) -> None:
                has_children_calls.append((item.iid, has))

            def DeleteChildren(self, item: _Item) -> None:
                self._children[item.iid] = []

            def SelectItem(self, item: _Item) -> None:
                self._sel = item

            def GetSelection(self) -> _Item | None:
                return self._sel

            def GetItemData(self, item: _Item):
                return item.data

            def EnsureVisible(self, _item: _Item) -> None:
                pass

            def IsExpanded(self, item: _Item) -> bool:
                return item.iid in expanded_ids

            def Expand(self, item: _Item) -> None:
                expanded_ids.add(item.iid)

            def Collapse(self, item: _Item) -> None:
                expanded_ids.discard(item.iid)

            def SetFocus(self) -> None:
                pass

        class _FakeDialogBase:
            def __init__(self, *_a, **_k) -> None:
                pass

            def Bind(self, *_a) -> None:
                pass

            def SetSizerAndFit(self, *_a) -> None:
                pass

            def CentreOnScreen(self) -> None:
                pass

            def IsShown(self) -> bool:
                return False

            def Destroy(self) -> None:
                pass

        class _NoopWidget:
            def __init__(self, *_a, **_k) -> None:
                self._val = ""

            def __getattr__(self, _name: str):
                return lambda *_a, **_k: None

            def SetValue(self, v: str) -> None:
                self._val = v

            def GetValue(self) -> str:
                return self._val

            def GetSelection(self) -> int:
                return -1

        wx_stub = types.ModuleType("wx")
        wx_stub.Dialog = _FakeDialogBase
        wx_stub.BoxSizer = lambda *_a, **_k: _NoopWidget()
        wx_stub.StaticText = lambda *_a, **_k: _NoopWidget()
        wx_stub.TextCtrl = lambda *_a, **_k: _NoopWidget()
        wx_stub.ListBox = lambda *_a, **_k: _NoopWidget()
        wx_stub.TreeCtrl = _FakeTree
        wx_stub.Button = lambda *_a, **_k: _NoopWidget()
        for name in (
            "DEFAULT_DIALOG_STYLE", "RESIZE_BORDER", "STAY_ON_TOP", "VERTICAL", "HORIZONTAL",
            "TE_PROCESS_ENTER", "TE_MULTILINE", "TE_READONLY", "TE_WORDWRAP",
            "LEFT", "RIGHT", "TOP", "BOTTOM", "ALL", "EXPAND", "ID_CANCEL",
            "TR_DEFAULT_STYLE", "TR_HIDE_ROOT",
            "EVT_TEXT", "EVT_TEXT_ENTER", "EVT_KEY_DOWN", "EVT_LISTBOX",
            "EVT_LISTBOX_DCLICK", "EVT_TREE_ITEM_EXPANDING", "EVT_TREE_ITEM_EXPANDED",
            "EVT_TREE_SEL_CHANGED", "EVT_TREE_ITEM_ACTIVATED", "EVT_BUTTON",
            "EVT_CHAR_HOOK", "EVT_CLOSE", "WXK_ESCAPE", "WXK_RETURN", "WXK_NUMPAD_ENTER",
            "WXK_DOWN", "WXK_RIGHT", "WXK_F6",
        ):
            setattr(wx_stub, name, hash(name) & 0xFFF)
        wx_stub.NOT_FOUND = -1

        gui_stub = types.ModuleType("gui")
        gui_stub.mainFrame = types.SimpleNamespace(prePopup=lambda: None, postPopup=lambda: None)
        ui_stub = types.ModuleType("ui")
        ui_stub.message = lambda msg: spoken.append(msg)

        atlas = MapAtlas()
        model = AtlasExplorerModel(atlas)
        actions: list[tuple[str, str]] = []
        with patch.dict(sys.modules, {"wx": wx_stub, "gui": gui_stub, "ui": ui_stub}):
            sys.modules.pop("appModules.ck3_platform.atlas_explorer_dialog", None)
            import appModules.ck3_platform.atlas_explorer_dialog as aed  # noqa: E402

            dlg = aed.CK3AtlasExplorerDialog(None, model, on_action=lambda t, m: actions.append((t, m)))
            # 1) Never append fake "Caricamento..." child; use native SetItemHasChildren
            self.assertFalse(any("Caricamento" in lbl for lbl in appended))
            self.assertTrue(any(flag for _iid, flag in has_children_calls))

            # 2) Enter on macro-group toggles expand/collapse instead of silently doing nothing
            root_europa = dlg._item_by_node_id["continent:europa"]
            dlg._update_details("continent:europa")
            dlg._trigger_current("center_in_game")
            self.assertEqual(actions, [])
            self.assertIn(root_europa.iid, expanded_ids)
            self.assertIn("continent:europa", dlg._loaded_nodes)
            dlg._trigger_current("center_in_game")
            self.assertNotIn(root_europa.iid, expanded_ids)

            # 3) _on_tree_expanding calls event.Skip()
            skipped = [False]
            ev = types.SimpleNamespace(GetItem=lambda: root_europa, Skip=lambda: skipped.__setitem__(0, True))
            dlg._on_tree_expanding(ev)
            self.assertTrue(skipped[0])

            # 4) Alt+D speaks current details without closing dialog
            ev_d = types.SimpleNamespace(
                GetKeyCode=lambda: ord("D"),
                AltDown=lambda: True,
                ControlDown=lambda: False,
                GetEventObject=lambda: dlg._tree,
                Skip=lambda: None,
            )
            dlg._on_char_hook(ev_d)
            self.assertTrue(len(spoken) >= 1)
            self.assertFalse(dlg._closing)

    def test_appmodule_mutual_exclusion_and_suspend_cleanup_of_dialogs(self) -> None:
        stub_mods: dict[str, object] = {}
        for mod_name in ("api", "appModuleHandler", "gui", "wx"):
            stub_mods[mod_name] = types.ModuleType(mod_name)
        stub_mods["appModuleHandler"].AppModule = object
        stub_mods["wx"].Dialog = object
        log_mod = types.ModuleType("logHandler")
        log_mod.log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)
        stub_mods["logHandler"] = log_mod
        nvda_mod = types.ModuleType("NVDAObjects")
        nvda_mod.NVDAObject = object
        stub_mods["NVDAObjects"] = nvda_mod
        scr_mod = types.ModuleType("scriptHandler")
        scr_mod.script = lambda **_kw: (lambda fn: fn)
        stub_mods["scriptHandler"] = scr_mod

        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            fake_self = types.SimpleNamespace(
                _quick_nav_dlg=_DialogStub(),
                _atlas_dlg=_DialogStub(),
                _controller=types.SimpleNamespace(toggle_enabled=lambda: False),
                _has_app_focus=True,
                _stop_timer=lambda: None,
                _start_timer=lambda: None,
                _safe_poll=lambda: None,
            )
            fake_self._close_auxiliary_dialogs = lambda **kw: ck3_mod.AppModule._close_auxiliary_dialogs(fake_self, **kw)
            fake_self._close_auxiliary_dialogs(except_attr="_atlas_dlg")
            self.assertIsNone(fake_self._quick_nav_dlg)
            self.assertIsNotNone(fake_self._atlas_dlg)

            ck3_mod.AppModule.script_toggleEnabled(fake_self, None)
            self.assertIsNone(fake_self._atlas_dlg)

    def test_controller_pid_change_reset_no_initial_feed_burst_and_atlas_cache(self) -> None:
        s_pid1 = UISnapshot(
            status=ProviderStatus.READY,
            pid=100,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Vecchio feed PID 100",),
            alert_count=3,
        )
        s_pid2 = UISnapshot(
            status=ProviderStatus.READY,
            pid=200,
            viewport_w=1920,
            viewport_h=1080,
            feed_messages=("Storia iniziale PID 200",),
            alert_count=2,
        )
        prov = FakeProvider(UISnapshot(status=ProviderStatus.NOT_RUNNING))
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink), map_atlas=MapAtlas())
        ctrl.dispatch_action("toggle_live_feed_speech")
        sink.speeches.clear()

        # Transition NOT_RUNNING -> READY(pid=100) must NOT announce pre-existing feed/alerts as new
        prov.snapshot = s_pid1
        ctrl.poll_once()
        self.assertEqual([t for t, _ in sink.speeches if t.startswith(("Feed:", "Nuovo avviso"))], [])
        self.assertEqual(ctrl._feed_history, ["Vecchio feed PID 100"])

        # PID change 100 -> 200 must reset _feed_history and NOT announce initial PID 200 history
        prov.snapshot = s_pid2
        ctrl.poll_once()
        self.assertEqual(ctrl._feed_history, ["Storia iniziale PID 200"])
        self.assertEqual([t for t, _ in sink.speeches if t.startswith(("Feed:", "Nuovo avviso"))], [])

        # Cached AtlasExplorerModel across invocations
        c1 = ctrl.get_atlas_explorer_context()
        c2 = ctrl.get_atlas_explorer_context()
        self.assertIsNotNone(c1)
        self.assertIsNotNone(c2)
        self.assertIs(c1[0], c2[0])

    def test_quick_nav_parity_for_edit_slider_dropdown_and_toggle(self) -> None:
        items = (
            WidgetNode(1, "motto_field", "CPdxGuiEditbox", WidgetKind.EDIT, "Motto", edit_text="Sempre avanti", zone_key="main"),
            WidgetNode(2, "scrollbar_age", "CPdxGuiScrollBar", WidgetKind.SLIDER, "Età", progress_val=25.0, progress_min=0.0, progress_max=100.0, zone_key="main"),
            WidgetNode(3, "sort_options", "CPdxGuiDropdown", WidgetKind.DROPDOWN, "Ordina elenco", zone_key="main"),
            WidgetNode(4, "save_checkbox", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Salva cloud", selected=False, zone_key="main"),
            WidgetNode(5, "ironman_yes", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Ironman", selected=True, zone_key="main"),
        )
        scr = ScreenDialog(10, "test_win", "Test", False, (ScreenZone("main", "Principale", items),))
        qn = build_quick_nav_model(scr)
        displays = [e.display_label for e in qn.entries]
        self.assertIn("Sempre avanti", displays[0])
        self.assertIn("campo testo", displays[0])
        self.assertIn("cursore 25 percento", displays[1])
        self.assertIn("menu a tendina", displays[2])
        self.assertIn("non spuntato", displays[3])
        self.assertIn("spuntato", displays[4])
        self.assertEqual(len(filter_quick_nav_entries(qn.entries, "sempre avanti")), 1)

    def test_map_atlas_tier_index_parity(self) -> None:
        atlas = MapAtlas()
        nbrs = atlas.neighbors_of("c_roma", limit=6)
        self.assertEqual(len(nbrs), 6)
        for tid, dstr, dist in nbrs:
            self.assertEqual(atlas.get_title(tid)["t"], "c")
            self.assertTrue(bool(dstr))
            self.assertGreater(dist, 0.0)
        step = atlas.step_cardinal("c_roma", "N")
        self.assertIsNotNone(step)
        assert step is not None
        self.assertEqual(atlas.get_title(step[0])["t"], "c")

    def test_holistic_static_invariants_routing_purity_arrows_and_deploy_coverage(self) -> None:
        # 1. Zero shadow collisions between top-level mutually exclusive routing sets in screen_classifier
        top_sets = [
            ("EXTENDED_SPECIALIZED_ROOTS", EXTENDED_SPECIALIZED_ROOTS),
            ("MULTIPLAYER_SCREEN_ROOTS", MULTIPLAYER_SCREEN_ROOTS),
            ("EVENT_SCREEN_KEYS", EVENT_SCREEN_KEYS),
            ("NOTIFICATION_SCREEN_ROOTS", NOTIFICATION_SCREEN_ROOTS),
            ("SYSTEM_SCREEN_ROOTS", SYSTEM_SCREEN_ROOTS),
            ("INTERACTION_SCREEN_ROOTS", INTERACTION_SCREEN_ROOTS),
            ("MILITARY_WAR_SCREEN_ROOTS", MILITARY_WAR_SCREEN_ROOTS),
            ("STRATEGY_AND_DLC_ROOTS", STRATEGY_AND_DLC_ROOTS),
            ("SETTINGS_AND_RULES_ROOTS", SETTINGS_AND_RULES_ROOTS),
            ("GAMEPLAY_PANEL_ROOTS", GAMEPLAY_PANEL_ROOTS),
        ]
        for i in range(len(top_sets)):
            for j in range(i + 1, len(top_sets)):
                ni, si = top_sets[i]
                nj, sj = top_sets[j]
                self.assertEqual(sorted(si & sj), [], f"Shadow overlap between {ni} and {nj}")
        # STRATEGY_AND_DLC_ROOTS must also not overlap HUD_CONTAINER_ROOTS
        self.assertEqual(sorted(HUD_CONTAINER_ROOTS & STRATEGY_AND_DLC_ROOTS), [])

        # 2. AST sweep across ALL addon .py files: zero BOM, zero unused imports, zero dup keys/sets, zero arrow strings, strict ck3_core purity
        forbidden_core_imports = {"ctypes", "wx", "gui", "api", "appModuleHandler", "winreg", "subprocess", "ui", "speech", "tones"}
        for path in sorted(ADDON_ROOT.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM in {path}")
            src = raw.decode("utf-8")
            tree = ast.parse(src, filename=str(path))
            is_core = "ck3_core" in path.parts

            imported: dict[str, int] = {}
            used: set[str] = set()
            all_exports: set[str] = set()
            ann_names: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    used.add(node.id)
                elif isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and t.id == "__all__" and isinstance(node.value, (ast.List, ast.Tuple)):
                            for elt in node.value.elts:
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                    all_exports.add(elt.value)
                elif isinstance(node, ast.Dict):
                    keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
                    self.assertEqual(len(keys), len(set(keys)), f"Duplicate dict key in {path}")
                elif isinstance(node, ast.Set):
                    elts = [e.value for e in node.elts if isinstance(e, ast.Constant)]
                    self.assertEqual(len(elts), len(set(elts)), f"Duplicate set element in {path}")
                elif isinstance(node, ast.Constant) and isinstance(node.value, str) and path.name != "diagnostics_session.py":
                    for bad in ("->", "<-", "\u2192", "\u2190", "=>"):
                        self.assertNotIn(bad, node.value, f"Arrow {bad!r} in {path}:{node.lineno}")
                for field in ("annotation", "returns"):
                    ann = getattr(node, field, None)
                    if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
                        ann_names.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", ann.value))
                    elif ann is not None:
                        for sub in ast.walk(ann):
                            if isinstance(sub, ast.Name):
                                ann_names.add(sub.id)

            for stmt in tree.body:
                if isinstance(stmt, ast.Import):
                    for alias in stmt.names:
                        top = alias.name.split(".")[0]
                        if is_core:
                            self.assertNotIn(top, forbidden_core_imports, f"Forbidden core import {top} in {path}")
                        imported[alias.asname or top] = stmt.lineno
                elif isinstance(stmt, ast.ImportFrom) and stmt.module != "__future__":
                    if stmt.module and is_core:
                        self.assertNotIn(stmt.module.split(".")[0], forbidden_core_imports, f"Forbidden core import {stmt.module} in {path}")
                    for alias in stmt.names:
                        if alias.name != "*":
                            imported[alias.asname or alias.name] = stmt.lineno

            unused = [name for name in imported if name not in used and name not in all_exports and name not in ann_names]
            self.assertEqual(unused, [], f"Unused imports in {path}: {unused}")

        # 3. 100% file coverage in deploy_nvda_addon.ps1
        addon_files = {
            str(p.relative_to(ADDON_ROOT))
            for p in ADDON_ROOT.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
        }
        ps_src = (PROJECT_ROOT / "scripts" / "deploy_nvda_addon.ps1").read_text(encoding="utf-8")
        checked = {a for a, _ in re.findall(r'@\("([^"]+)",\s*"([^"]+)"\)', ps_src)}
        self.assertEqual(addon_files, checked)


if __name__ == "__main__":
    unittest.main()
