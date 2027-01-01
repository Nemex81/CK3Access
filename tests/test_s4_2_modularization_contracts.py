# -*- coding: UTF-8 -*-
"""Test di contratto per S4.2 — Modularizzazione controllata (PT-CK3-NG-S4.2-20261217)."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import controller as ctrl_mod  # noqa: E402
from appModules.ck3_core import hud_and_feed_flow  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController, IActionExecutor  # noqa: E402
from appModules.ck3_core.models import ProviderStatus, UISnapshot  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.speech_priority import LiveFeedProfile  # noqa: E402
from appModules.ck3_platform import pdxgui_reader as pr_mod  # noqa: E402
from appModules.ck3_platform.pdxgui_coa_reader import PdxGuiCoaReaderMixin  # noqa: E402
from appModules.ck3_platform.pdxgui_datacontext_reader import PdxGuiDataContextMixin  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import (  # noqa: E402
    DEFAULT_GDO_LOC_PATH,
    DEFAULT_SCHEMA_PATH,
    PdxGuiMemoryProvider,
    Win32MemoryBackend,
    _GDO_LOCALIZATION_IT,
    _RE_TRADE_VALUE_ONLY,
    find_ck3_hwnd,
    find_ck3_pid,
)


class _DummySink:
    def __init__(self, spoken: list[str]) -> None:
        self._spoken = spoken

    def speak(self, text: str, interrupt: bool = False) -> None:
        self._spoken.append(text)

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        return None


class _DummyProvider:
    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return UISnapshot(status=ProviderStatus.READY, pid=0, hwnd=0)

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

    def open_find_title(self, *args, **kwargs) -> bool:
        return True


class TestS42ModularizationContracts(unittest.TestCase):
    """Copertura dei 4 gruppi di test del piano S4.2."""

    def test_1_ck3_core_new_modules_ast_purity_and_zero_unused_imports(self) -> None:
        forbidden = {"ctypes", "wx", "gui", "api", "appModuleHandler", "winreg", "subprocess", "ui", "speech", "tones", "ck3_platform"}
        files = [
            ADDON_ROOT / "appModules" / "ck3_core" / "scroll_and_controls.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "map_camera_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "hud_and_feed_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "character_realm_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "intrigue_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "war_command_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "multiplayer_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "controller.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_reader.py",
        ]
        for path in files:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(path))
            is_new_core = path.parent.name == "ck3_core" and path.name != "controller.py"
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
                for field in ("annotation", "returns"):
                    ann = getattr(node, field, None)
                    if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
                        ann_names.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", ann.value))
                    elif ann is not None:
                        for sub in ast.walk(ann):
                            if isinstance(sub, ast.Name):
                                ann_names.add(sub.id)
            for stmt in ast.walk(tree):
                if isinstance(stmt, ast.Import):
                    for al in stmt.names:
                        top = al.name.split(".")[0]
                        if is_new_core:
                            self.assertNotIn(top, forbidden)
                        if stmt in tree.body:
                            imported[al.asname or top] = stmt.lineno
                elif isinstance(stmt, ast.ImportFrom) and stmt.module != "__future__":
                    if is_new_core and stmt.module:
                        self.assertNotIn(stmt.module.split(".")[0], forbidden)
                        self.assertNotEqual(stmt.module, "controller")
                    if stmt in tree.body:
                        for al in stmt.names:
                            imported[al.asname or al.name] = stmt.lineno
            unused = [n for n in imported if n not in used and n not in all_exports and n not in ann_names]
            self.assertEqual(unused, [], f"Unused imports in {path.name}: {unused}")

    def test_2_ck3_platform_mro_reexports_and_shortcut_patch(self) -> None:
        self.assertTrue(issubclass(PdxGuiMemoryProvider, PdxGuiCoaReaderMixin))
        self.assertTrue(issubclass(PdxGuiMemoryProvider, PdxGuiDataContextMixin))
        self.assertTrue(callable(Win32MemoryBackend))
        self.assertTrue(callable(find_ck3_pid))
        self.assertTrue(callable(find_ck3_hwnd))
        self.assertTrue(callable(PdxGuiMemoryProvider._format_gdo_key_label))
        self.assertIsNotNone(_RE_TRADE_VALUE_ONLY)
        self.assertIsInstance(_GDO_LOCALIZATION_IT, dict)
        self.assertTrue(DEFAULT_SCHEMA_PATH.name == "pdxgui_schema.json")
        self.assertTrue(DEFAULT_GDO_LOC_PATH.name == "gdo_localization_it.json")
        self.assertTrue(hasattr(pr_mod, "_U32"))
        self.assertTrue(hasattr(pr_mod, "read_shortcut_table"))

    def test_3_ck3_core_thin_wrappers_staticmethods_and_patch_routing(self) -> None:
        self.assertIsInstance(AccessibilityController.__dict__["_compute_autoscroll_request"], staticmethod)
        self.assertIsInstance(AccessibilityController.__dict__["_find_center_occluding_dialog"], staticmethod)
        self.assertIsInstance(AccessibilityController.__dict__["_is_hud_quick_open_confirmed"], staticmethod)
        self.assertIsInstance(AccessibilityController.__dict__["_resolve_effective_hud_toggle"], staticmethod)
        self.assertTrue(callable(getattr(ctrl_mod, "_camera_matches_screen_target", None)))

        spoken: list[str] = []
        exec_dummy = _DummyExecutor()
        self.assertIsInstance(exec_dummy, IActionExecutor)
        ctrl = AccessibilityController(_DummyProvider(), exec_dummy, SpeechPipeline(_DummySink(spoken)))
        snap = UISnapshot(status=ProviderStatus.READY, pid=0, hwnd=0)
        ctrl._last_snapshot = snap
        ctrl._live_feed_profile = LiveFeedProfile.SILENT
        with mock.patch.object(ctrl, "_sync_feed_entries", return_value=[]) as mocked_sync:
            hud_and_feed_flow.navigate_notification_history(ctrl, "prev")
            mocked_sync.assert_called_once_with(snap, read_native=True)

        # Verifica delega scroll_and_controls e map_camera_flow
        ctrl._clear_slider_pending()
        self.assertEqual(ctrl._sync_atlas_cursor_from_snap(snap), "")

        self.assertIsNone(ctrl._pending)
        self.assertFalse(ctrl._feed_mode)
        self.assertFalse(ctrl._map_explorer_active)

    def test_4_line_counts_encoding_and_deploy_coverage(self) -> None:
        ctrl_lines = len((ADDON_ROOT / "appModules" / "ck3_core" / "controller.py").read_text(encoding="utf-8").splitlines())
        pr_lines = len((ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_reader.py").read_text(encoding="utf-8").splitlines())
        self.assertLess(ctrl_lines, 4500)
        self.assertLess(pr_lines, 3600)

        new_modules = [
            ADDON_ROOT / "appModules" / "ck3_core" / "scroll_and_controls.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "map_camera_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "hud_and_feed_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "character_realm_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "intrigue_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "war_command_flow.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "multiplayer_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "win32_memory_backend.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_coa_reader.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_datacontext_reader.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "realm_reader.py",
        ]
        for mod_p in new_modules:
            raw = mod_p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {mod_p}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Lone LF in {mod_p}")

        ps_src = (PROJECT_ROOT / "scripts" / "deploy_nvda_addon.ps1").read_text(encoding="utf-8")
        checked = re.findall(r'@\("([^"]+)",\s*"([^"]+)"\)', ps_src)
        self.assertEqual(len(checked), 83)


if __name__ == "__main__":
    unittest.main()
