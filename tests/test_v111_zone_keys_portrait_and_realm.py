# -*- coding: UTF-8 -*-
"""Regression and live-replay tests for v1.1.1 (Alt+Arrows zones, Shift+Enter release, overflowing portraits, my_realm CoAs)."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import types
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
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.text_cleaner import clean_jomini_text  # noqa: E402
from appModules.ck3_platform import action_executor  # noqa: E402
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_v071_interaction_menu import _setup_ram_builder  # noqa: E402


class _FakeProvider:
    def read_snapshot(self, include_labels: bool = False):  # pragma: no cover
        return None


class _FakeExecutor:
    def click_widget(self, widget, right_click: bool = False) -> bool:
        return True

    def adjust_slider(self, widget, delta_ratio: float) -> bool:
        return True

    def click_screen_center(self, right_click: bool = False) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        return True

    def scroll_widget(self, widget, delta_steps: int) -> bool:
        return True

    def hover_widget(self, widget, request_id: int, delay_s: float, on_tooltip) -> bool:
        return True


class _SilentSink:
    def speak(self, text: str, interrupt: bool = True) -> None:
        pass

    def play_earcon(self, name: str) -> None:
        pass


class TestV111ZoneKeysPortraitAndRealm(unittest.TestCase):
    def test_ck3_appmodule_binds_alt_arrows_for_zones_and_frees_tab(self) -> None:
        stub_mods: dict[str, object] = {}
        for mod_name in ("api", "appModuleHandler", "gui", "wx"):
            stub_mods[mod_name] = types.ModuleType(mod_name)
        stub_mods["appModuleHandler"].AppModule = object

        log_mod = types.ModuleType("logHandler")
        log_mod.log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)
        stub_mods["logHandler"] = log_mod

        nvda_mod = types.ModuleType("NVDAObjects")
        nvda_mod.NVDAObject = object
        stub_mods["NVDAObjects"] = nvda_mod

        scr_mod = types.ModuleType("scriptHandler")

        def _script(**kwargs):
            def _dec(fn):
                fn._gesture_meta = kwargs
                return fn

            return _dec

        scr_mod.script = _script
        stub_mods["scriptHandler"] = scr_mod

        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            gestures_next = ck3_mod.AppModule.script_nextZone._gesture_meta
            gestures_prev = ck3_mod.AppModule.script_prevZone._gesture_meta
            self.assertEqual(gestures_next.get("gesture"), "kb:alt+rightArrow")
            self.assertEqual(gestures_prev.get("gesture"), "kb:alt+leftArrow")

            all_bound: list[str] = []
            for attr_val in vars(ck3_mod.AppModule).values():
                meta = getattr(attr_val, "_gesture_meta", None)
                if meta:
                    if meta.get("gesture"):
                        all_bound.append(meta["gesture"])
                    all_bound.extend(meta.get("gestures") or [])
            self.assertNotIn("kb:tab", all_bound)
            self.assertNotIn("kb:shift+tab", all_bound)
            self.assertIn("kb:control+tab", all_bound)

        ctrl = AccessibilityController(
            provider=_FakeProvider(),
            executor=_FakeExecutor(),
            speech=SpeechPipeline(_SilentSink()),
        )
        help_txt = ctrl.get_help_text()
        self.assertIn("Alt più Freccia Destra", help_txt)
        self.assertIn("Tab nativo", help_txt)
        self.assertNotIn("Tab e Shift più Tab", help_txt)

    def test_wait_modifiers_release_polls_until_shift_up_and_right_click_calls_it(self) -> None:
        calls: list[int] = []
        # First 2 polls of (VK_SHIFT, VK_CONTROL, VK_MENU) see VK_SHIFT down, 3rd sees all released
        state_seq = iter([0x8000, 0x8000, 0, 0, 0, 0])

        def _fake_async_key(vk: int) -> int:
            calls.append(vk)
            if vk == action_executor.VK_SHIFT:
                return next(state_seq, 0)
            return 0

        ex = Win32ActionExecutor(hwnd_getter=lambda: 0, async_mode=True)
        with patch.object(action_executor._U32, "GetAsyncKeyState", side_effect=_fake_async_key), patch.object(
            action_executor.time, "sleep", return_value=None
        ):
            ex._wait_modifiers_release(max_wait_s=0.20)
        self.assertGreaterEqual(calls.count(action_executor.VK_SHIFT), 3)

        # Fail-operational bound check: if Shift stays stuck down, wait terminates cleanly at deadline
        tick = iter([0.0, 0.05, 0.10, 0.25])
        with patch.object(action_executor._U32, "GetAsyncKeyState", return_value=0x8000), patch.object(
            action_executor.time, "monotonic", side_effect=lambda: next(tick, 1.0)
        ), patch.object(action_executor.time, "sleep", return_value=None):
            ex._wait_modifiers_release(max_wait_s=0.20)

        # Dispatch with async_mode=False calling _click_point(right_click=True) invokes _wait_modifiers_release
        sync_ex = Win32ActionExecutor(hwnd_getter=lambda: 0, async_mode=False)
        waited: list[bool] = []
        with patch.object(sync_ex, "_wait_modifiers_release", side_effect=lambda: waited.append(True)), patch.object(
            action_executor._U32, "SetCursorPos", return_value=1
        ), patch.object(sync_ex, "_send_mouse", return_value=1), patch.object(action_executor.time, "sleep", return_value=None):
            ok = sync_ex._click_point(ScreenPoint(310.0, 317.0), right_click=True)
        self.assertTrue(ok)
        self.assertEqual(waited, [True])

    def test_ram_overflowing_portrait_clamps_visible_center(self) -> None:
        schema, base, be, make_w = _setup_ram_builder()
        # Synthetic MSVC RTTI block for CGuiPortraitButton (discovered dynamically by pdxgui_reader)
        td_rva = 0x05200000
        td_buf = bytearray(128)
        raw_rtti = b".?AVCGuiPortraitButton@@\x00"
        td_buf[16 : 16 + len(raw_rtti)] = raw_rtti
        be.write_at(base + td_rva, bytes(td_buf))
        col_addr = base + 0x05200100
        be.write_at(col_addr, struct.pack("<IIIIII", 1, 0, 0, td_rva, 0, 0x05200100))
        portrait_meta_addr = base + 0x05200200
        be.write_at(portrait_meta_addr, struct.pack("<QQ", col_addr, 0))
        portrait_vt = portrait_meta_addr + 8

        # Overflowing main character portrait (top at y=-104, size 380x421 at scale=2.0 -> visible center (310, 317))
        overflow_p = make_w("CPdxGuiWidget", "", x=-70, y=-104, w=380, h=421)
        be.write_u64(overflow_p, 0, portrait_vt)
        # Regular on-screen portrait (x=100, y=100, w=80, h=100 at scale=2.0 -> center (280, 300))
        normal_p = make_w("CPdxGuiWidget", "heir_portrait", x=100, y=100, w=80, h=100)
        be.write_u64(normal_p, 0, portrait_vt)
        char_win = make_w("CPdxGuiWindow", "character_window", x=0, y=0, w=600, h=1080, children=[overflow_p, normal_p])
        mid_layer = make_w("CPdxGuiWidget", "middle", w=1920, h=1080, children=[char_win])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=2.0, w=1920, h=1080, children=[mid_layer])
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
        portraits = [n for n in prov._last_raw_containers[0].nodes if n.kind == WidgetKind.PORTRAIT]
        self.assertEqual(len(portraits), 2)
        self.assertAlmostEqual(portraits[0].client_point.x, 310.0, places=1)
        self.assertAlmostEqual(portraits[0].client_point.y, 317.0, places=1)
        self.assertAlmostEqual(portraits[1].client_point.x, 280.0, places=1)
        self.assertAlmostEqual(portraits[1].client_point.y, 300.0, places=1)

    def test_clean_jomini_text_strips_trailing_comma(self) -> None:
        self.assertEqual(
            clean_jomini_text("Re Louis II 'il Giovane' di Italia,"),
            "Re Louis II 'il Giovane' di Italia",
        )
        self.assertEqual(clean_jomini_text("Oro 1,250, Prestigio 750"), "Oro 1,250, Prestigio 750")

    def test_replay_pid4548_captures_v111_fixes(self) -> None:
        sdir = (
            (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
            / "docs"
            / "report"
            / "allegati"
            / "live_snapshots"
            / "sessioni"
            / "sessione_20261126_130416_v1.0.2_pid4548"
        )
        req_files = [
            sdir / "001_130416_marriage_interaction_window.json",
            sdir / "004_130516_title_view_window.json",
            sdir / "006_133949_character_window.json",
        ]
        for rf in req_files:
            if not rf.is_file():
                self.skipTest(f"Diagnostic fixture missing: {rf}")

        def _load_rc(path: Path) -> list[RawContainer]:
            data = json.loads(path.read_text(encoding="utf-8"))
            out = []
            for c in data["raw_containers"]:
                nodes = tuple(
                    RawNode(
                        widget_id=idx + 1,
                        name=n.get("name") or "",
                        class_name=n.get("class_name") or "",
                        kind=WidgetKind(n.get("kind")),
                        label=n.get("label") or "",
                        enabled=bool(n.get("enabled", True)),
                        selected=bool(n.get("selected", False)),
                        interactive=bool(n.get("interactive", False)),
                        client_point=ScreenPoint(*n["point"]) if n.get("point") else None,
                        width=float((n.get("size") or [0.0, 0.0])[0]),
                        height=float((n.get("size") or [0.0, 0.0])[1]),
                        path=n.get("path") or "",
                        scrollable=bool(n.get("scrollable", False)),
                        sort_y=float((n.get("point") or [0, 0])[1]),
                        sort_x=float((n.get("point") or [0, 0])[0]),
                        edit_text=n.get("edit_text") or "",
                    )
                    for idx, n in enumerate(c["nodes"])
                )
                out.append(RawContainer(int(str(c["container_id"]), 16), c["layer_name"], c["root_name"], nodes))
            return out

        # 001: marriage_interaction_window clean summary without bare opinions (-26/-36) or stray Alleanze
        scrs1, _, _ = classify_containers(_load_rc(req_files[0]), include_labels=False)
        mar = next(s for s in scrs1 if s.screen_key == "marriage_interaction_window")
        self.assertTrue(mar.summary_text.startswith("Accetterà +84"))
        self.assertNotIn("-26", mar.summary_text)
        self.assertNotIn("-36", mar.summary_text)
        self.assertFalse(mar.summary_text.endswith("Alleanze"))
        self.assertNotIn(",20374", mar.summary_text)
        self.assertNotIn(",1625", mar.summary_text)
        self.assertFalse(any("casella di spunta" in it.label.lower() for it in mar.all_items))

        # 004: my_realm_window has zero "Opzione N" and names realm + county shields cleanly
        scrs4, _, _ = classify_containers(_load_rc(req_files[1]), include_labels=False)
        mr = next(s for s in scrs4 if s.screen_key == "my_realm_window")
        mr_lbls = [it.label for it in mr.all_items]
        self.assertFalse(any(l.lower().startswith("opzione ") for l in mr_lbls), f"Leaked Opzione in my_realm: {mr_lbls}")
        self.assertIn("Stemma Reame: Principato di Benevento", mr_lbls)
        self.assertTrue(any(l.startswith("Stemma Contea: Contea di Teate") for l in mr_lbls))
        self.assertTrue(any(l.startswith("Stemma Contea: Contea di Acerenza") for l in mr_lbls))

        # 006: character_window with include_labels=True strips trailing comma from character_name
        scrs6, _, _ = classify_containers(_load_rc(req_files[2]), include_labels=True)
        ch = next(s for s in scrs6 if s.screen_key == "character_window")
        ch_lbls = [it.label for it in ch.all_items]
        self.assertIn("Re Louis II 'il Giovane' di Italia", ch_lbls)
        self.assertFalse(any(it.label.endswith(",") for it in ch.all_items))

    def test_status_text_includes_addon_version_and_purge_submodules_clears_cache(self) -> None:
        from appModules.ck3_core.models import ScreenDialog, ScreenZone, UISnapshot, WidgetNode  # noqa: E402

        ctrl = AccessibilityController(
            provider=_FakeProvider(),
            executor=_FakeExecutor(),
            speech=SpeechPipeline(_SilentSink()),
        )
        expected_prefix = f"CK3 Next Gen {ctrl._addon_version}"
        # 1) snap is None branch includes addon_version
        self.assertIn(expected_prefix, ctrl.get_status_text())
        # 2) scr is None branch includes addon_version
        ctrl._last_snapshot = UISnapshot(status=ProviderStatus.READY, pid=240, scale=2.0, screens=())
        self.assertIn(expected_prefix, ctrl.get_status_text())
        self.assertIn("PID 240", ctrl.get_status_text())
        # 3) Active screen branch includes addon_version
        w_btn = WidgetNode(
            1, "btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Apri", True, True, True, False, None, 40.0, 30.0
        )
        scr = ScreenDialog(10, "my_realm_window", "Il Mio Reame", False, (ScreenZone("main", "Principale", (w_btn,)),))
        ctrl._last_snapshot = UISnapshot(status=ProviderStatus.READY, pid=240, scale=2.0, screens=(scr,))
        ctrl._active_screen_key = "my_realm_window"
        st_active = ctrl.get_status_text()
        self.assertIn(expected_prefix, st_active)
        self.assertIn("Il Mio Reame", st_active)
        # 4) Disabled branch includes addon_version
        ctrl._enabled = False
        self.assertIn(expected_prefix, ctrl.get_status_text())

        # 5) Submodule purge clears synthetic ck3_core/ck3_platform entries only when forced or outside unittest
        stub_mods: dict[str, object] = {}
        for mod_name in ("api", "appModuleHandler", "gui", "wx"):
            stub_mods[mod_name] = types.ModuleType(mod_name)
        stub_mods["appModuleHandler"].AppModule = object
        log_mod = types.ModuleType("logHandler")
        log_mod.log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)
        stub_mods["logHandler"] = log_mod
        nvda_mod = types.ModuleType("NVDAObjects")
        nvda_mod.NVDAObject = object
        stub_mods["NVDAObjects"] = nvda_mod
        scr_mod = types.ModuleType("scriptHandler")
        scr_mod.script = lambda **kw: (lambda fn: fn)
        stub_mods["scriptHandler"] = scr_mod

        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            # Under unittest without force=True it must be a safe no-op
            self.assertEqual(ck3_mod._purge_submodules(force=False), 0)
            sys.modules["fake_pkg.ck3_core.dummy"] = types.ModuleType("fake_pkg.ck3_core.dummy")
            sys.modules["fake_pkg.ck3_platform.dummy"] = types.ModuleType("fake_pkg.ck3_platform.dummy")
            sys.modules["unrelated.mod"] = types.ModuleType("unrelated.mod")
            try:
                removed = ck3_mod._purge_submodules(force=True)
                self.assertGreaterEqual(removed, 2)
                self.assertNotIn("fake_pkg.ck3_core.dummy", sys.modules)
                self.assertNotIn("fake_pkg.ck3_platform.dummy", sys.modules)
                self.assertIn("unrelated.mod", sys.modules)
            finally:
                sys.modules.pop("fake_pkg.ck3_core.dummy", None)
                sys.modules.pop("fake_pkg.ck3_platform.dummy", None)
                sys.modules.pop("unrelated.mod", None)


if __name__ == "__main__":
    unittest.main()
