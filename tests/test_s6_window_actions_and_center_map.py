# -*- coding: UTF-8 -*-
"""Tests for Lotto S6: window_actions normalization, synthetic center map, and quick shortcuts."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADDON_APP_MODULES = PROJECT_ROOT / "addon" / "appModules"
if str(ADDON_APP_MODULES) not in sys.path:
    sys.path.insert(0, str(ADDON_APP_MODULES))

from ck3_core.controller import AccessibilityController  # noqa: E402
from ck3_core.help_catalog import build_context_help_entries, build_global_help_categories, format_global_help_summary  # noqa: E402
from ck3_core.models import (  # noqa: E402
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
from ck3_core.screen_classifier import classify_containers  # noqa: E402
from ck3_core.window_actions_flow import (  # noqa: E402
    ensure_synthetic_center_map,
    is_center_map_eligible,
    normalize_window_actions,
)


class _DummyPriorityEngine:
    def pop_deferred_critical(self) -> tuple[str, ...]:
        return ()


class _DummySpeech:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.sounds: list[str] = []
        self.priority_engine = _DummyPriorityEngine()

    def notify_user_action(self) -> None:
        return None

    def speak_interrupt(self, text: str, allow_duplicate: bool = False) -> None:
        self.spoken.append(text)

    def speak_queue(self, text: str, allow_duplicate: bool = False) -> None:
        self.spoken.append(text)

    def speak_prioritized(self, text: str, *args, **kwargs) -> None:
        self.spoken.append(text)

    def play_move(self) -> None:
        self.sounds.append("move")

    def play_boundary(self) -> None:
        self.sounds.append("boundary")

    def play_activate(self) -> None:
        self.sounds.append("activate")

    def play_open(self) -> None:
        self.sounds.append("open")

    def play_error(self) -> None:
        self.sounds.append("error")

    def announce_screen_opened(self, title: str, detail: str = "") -> None:
        self.spoken.append(f"{title}: {detail}" if detail else title)


class _DummyExecutor:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, int, bool]] = []
        self.find_title_queries: list[str] = []
        self.parked: int = 0

    def click(self, x: int, y: int, right_click: bool = False) -> bool:
        self.clicks.append((x, y, right_click))
        return True

    def click_widget(self, item: WidgetNode, right_click: bool = False) -> bool:
        pt = item.client_point
        if pt is None:
            return False
        self.clicks.append((int(pt.x), int(pt.y), right_click))
        return True

    def click_screen_center(self, right_click: bool = False) -> bool:
        return True

    def open_find_title(self, query: str) -> bool:
        self.find_title_queries.append(query)
        return True

    def park_cursor(self, force: bool = False) -> bool:
        self.parked += 1
        return True


class _DummyProvider:
    def __init__(self, snap: UISnapshot | None = None) -> None:
        self.snap = snap or UISnapshot(status=ProviderStatus.READY, screens=())

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snap

    def set_map_pins_enabled(self, enabled: bool) -> None:
        return None


class _FakeAtlas:
    def __init__(self, mapping: dict[str, tuple[str, str]]) -> None:
        self._mapping = mapping

    def sync_from_text(self, text: str) -> str:
        low = (text or "").strip().casefold()
        for k, (tid, _) in self._mapping.items():
            if k.casefold() in low:
                return tid
        return ""

    def get_title(self, title_id: str) -> dict[str, str] | None:
        for _, (tid, name) in self._mapping.items():
            if tid == title_id:
                return {"n": name}
        return None


def _w(
    wid: int,
    name: str,
    label: str,
    *,
    zone_key: str = "summary",
    kind: WidgetKind = WidgetKind.BUTTON,
    interactive: bool = True,
    enabled: bool = True,
    scrollable: bool = False,
    point: ScreenPoint | None = ScreenPoint(100, 100),
) -> WidgetNode:
    return WidgetNode(
        widget_id=wid,
        name=name,
        class_name="CPdxGuiPushButton",
        kind=kind,
        label=label,
        enabled=enabled,
        interactive=interactive,
        scrollable=scrollable,
        client_point=point,
        zone_key=zone_key,
        path=f"/root/{zone_key}/{name}",
    )


def _make_ctrl(snap: UISnapshot | None = None, atlas: _FakeAtlas | None = None) -> tuple[AccessibilityController, _DummySpeech, _DummyExecutor, _DummyProvider]:
    speech = _DummySpeech()
    executor = _DummyExecutor()
    provider = _DummyProvider(snap)
    ctrl = AccessibilityController(
        provider=provider,
        executor=executor,
        speech=speech,
        map_atlas=atlas,
    )
    if snap is not None:
        ctrl._last_snapshot = snap
    return ctrl, speech, executor, provider


def _dlg(
    dialog_id: int,
    screen_key: str,
    title: str,
    zones: tuple[ScreenZone, ...] = (),
    *,
    is_modal: bool = False,
) -> ScreenDialog:
    return ScreenDialog(
        dialog_id=dialog_id,
        screen_key=screen_key,
        title=title,
        is_modal=is_modal,
        zones=zones,
    )


class TestS6WindowActionsAndCenterMap(unittest.TestCase):
    def test_1_normalize_window_actions_promotes_global_camera_and_keeps_zone_last(self) -> None:
        btn_go = _w(10, "button_go_to", "Centra visuale", zone_key="header", point=ScreenPoint(200, 50))
        btn_row_go = _w(11, "button_go_to", "Vai a provincia riga", zone_key="main", scrollable=True, point=ScreenPoint(210, 80))
        btn_close = _w(12, "button_close", "Chiudi", zone_key="window_actions", point=ScreenPoint(300, 30))
        btn_back = _w(13, "button_back", "Indietro", zone_key="window_actions", point=ScreenPoint(280, 30))
        btn_confirm = _w(14, "button_confirm", "Conferma", zone_key="window_actions", point=ScreenPoint(260, 30))
        dlg = _dlg(
            100,
            "county_view",
            "Contea di Roma",
            zones=(
                ScreenZone(key="window_actions", title="Azioni Finestra", items=(btn_close, btn_back, btn_confirm)),
                ScreenZone(key="header", title="Intestazione", items=(btn_go,)),
                ScreenZone(key="main", title="Elenco", items=(btn_row_go,)),
            ),
        )
        norm = normalize_window_actions(dlg)
        self.assertEqual(norm.zones[-1].key, "window_actions")
        self.assertEqual([z.key for z in norm.zones], ["main", "window_actions"])
        wa_names = [w.name for w in norm.zones[-1].items]
        self.assertEqual(wa_names, ["button_confirm", "button_go_to", "button_back", "button_close"])
        self.assertEqual(sum(1 for w in norm.all_items if w.widget_id == 10), 1)
        self.assertEqual(norm.zones[0].items[0].widget_id, 11)

    def test_1b_classify_containers_runs_normalize_window_actions(self) -> None:
        raw_nodes = (
            RawNode(
                widget_id=2,
                name="button_goto",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Vai",
                enabled=True,
                interactive=True,
                client_point=ScreenPoint(10, 10),
                path="/county_view/button_goto",
            ),
            RawNode(
                widget_id=3,
                name="button_close",
                class_name="CPdxGuiPushButton",
                kind=WidgetKind.BUTTON,
                label="Chiudi",
                enabled=True,
                interactive=True,
                client_point=ScreenPoint(300, 10),
                path="/county_view/button_close",
            ),
        )
        cont = RawContainer(
            container_id=1,
            layer_name="ingame_windows",
            root_name="county_view",
            nodes=raw_nodes,
        )
        dialogs, _, _ = classify_containers((cont,))
        self.assertEqual(len(dialogs), 1)
        self.assertEqual(dialogs[0].zones[-1].key, "window_actions")
        self.assertTrue(any(w.name == "button_goto" for w in dialogs[0].zones[-1].items))

    def test_2_synthetic_center_map_fail_closed_and_propagation(self) -> None:
        atlas = _FakeAtlas(
            {
                "Roma": ("c_roma", "Roma"),
                "Confederazione": ("k_magyar", "Confederazione"),
            }
        )
        self.assertFalse(is_center_map_eligible("settings_window"))
        self.assertFalse(is_center_map_eligible("dropdown_popup_test"))
        self.assertTrue(is_center_map_eligible("siege_window"))

        siege_dlg = _dlg(
            200,
            "siege_window",
            "Assedio: Roma",
            zones=(
                ScreenZone(
                    key="main",
                    title="Assedio",
                    items=(_w(21, "button_go_to", "Riga", zone_key="main", scrollable=True),),
                ),
            ),
        )
        enriched = ensure_synthetic_center_map(siege_dlg, atlas)
        self.assertEqual(enriched.zones[-1].key, "window_actions")
        synth = enriched.zones[-1].items[0]
        self.assertEqual(synth.name, "synthetic_center_map:Roma")
        self.assertEqual(synth.label, "Centra nella mappa: Roma")
        self.assertTrue(synth.has_tooltip)
        self.assertIn("Roma", synth.tooltip)

        # Generic title collision guard: confederation_window -> "Confederazione" rejected
        confed_dlg = _dlg(
            201,
            "confederation_window",
            "Confederazione, 3 membri",
            zones=(ScreenZone(key="main", title="Membri", items=(_w(22, "item", "Membro 1", zone_key="main"),)),),
        )
        self.assertIs(ensure_synthetic_center_map(confed_dlg, atlas), confed_dlg)

        # Blacklisted screen remains untouched
        settings_dlg = _dlg(202, "settings_window", "Roma", zones=())
        self.assertIs(ensure_synthetic_center_map(settings_dlg, atlas), settings_dlg)

        # Propagation in poll_once, get_quick_nav_model, execute_quick_nav_choice, _toggle_context_help
        snap = UISnapshot(status=ProviderStatus.READY, screens=(siege_dlg,))
        ctrl, speech, executor, _ = _make_ctrl(snap, atlas)
        polled = ctrl.poll_once()
        assert polled is not None
        self.assertTrue(any(w.name == "synthetic_center_map:Roma" for w in polled.screens[0].all_items))
        qn = ctrl.get_quick_nav_model()
        assert qn is not None
        qn_entry = next(e for e in qn.entries if e.widget.name == "synthetic_center_map:Roma")
        self.assertTrue(ctrl.execute_quick_nav_choice(qn_entry, mode="activate"))
        self.assertEqual(executor.find_title_queries, ["Roma"])
        ctrl._toggle_context_help()
        self.assertTrue(ctrl._help_session.is_open)

    def test_3_synthetic_activation_and_read_tooltip(self) -> None:
        atlas = _FakeAtlas({"Roma": ("c_roma", "Roma")})
        siege_dlg = ensure_synthetic_center_map(
            _dlg(300, "siege_window", "Assedio: Roma", zones=()),
            atlas,
        )
        snap = UISnapshot(status=ProviderStatus.READY, screens=(siege_dlg,))
        ctrl, speech, executor, _ = _make_ctrl(snap, atlas)
        ctrl._active_screen_key = "siege_window"
        ctrl._set_cursor("siege_window", 0, 0)

        self.assertTrue(ctrl.dispatch_action("read_tooltip"))
        self.assertTrue(any("Trova Titolo" in s for s in speech.spoken))

        self.assertTrue(ctrl.dispatch_action("context_click"))
        self.assertIn("error", speech.sounds)
        self.assertEqual(executor.find_title_queries, [])

        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(executor.find_title_queries, ["Roma"])

    def test_4_window_close_and_back_virtual_real_and_build_queue_guard(self) -> None:
        # Virtual modes close with Alt+Q even when snap is NOT_RUNNING
        not_ready = UISnapshot(status=ProviderStatus.NOT_RUNNING, screens=())
        ctrl, speech, _, _ = _make_ctrl(not_ready)
        for flag in ("_map_explorer_active", "_map_radar_mode", "_tactical_war_mode", "_feed_mode", "_hud_mode"):
            setattr(ctrl, flag, True)
            ctrl._last_snapshot = UISnapshot(
                status=ProviderStatus.NOT_RUNNING,
                screens=(_dlg(1, "hud_panel", "HUD", zones=()),),
            )
            self.assertTrue(ctrl.dispatch_action("window_close"))
            self.assertFalse(getattr(ctrl, flag))
            self.assertEqual(ctrl._last_snapshot.screens, ())

        # Alt+Q on real window clears entity_focus and clicks safe close button
        close_btn = _w(401, "button_close", "Chiudi", zone_key="window_actions", point=ScreenPoint(500, 20))
        back_btn = _w(402, "button_back", "Indietro", zone_key="window_actions", point=ScreenPoint(460, 20))
        real_dlg = _dlg(
            400,
            "character_window",
            "Re",
            zones=(ScreenZone(key="window_actions", title="Azioni Finestra", items=(back_btn, close_btn)),),
        )
        snap_real = UISnapshot(status=ProviderStatus.READY, screens=(real_dlg,))
        ctrl2, speech2, exec2, _ = _make_ctrl(snap_real)
        ctrl2._active_screen_key = "character_window"
        ctrl2._entity_focus_group_key = "char:1"
        self.assertTrue(ctrl2.dispatch_action("window_close"))
        self.assertEqual(ctrl2._entity_focus_group_key, "")
        self.assertEqual(exec2.clicks[-1], (500, 20, False))

        # Alt+Backspace exits entity_focus first, or clicks back_btn on normal window
        ctrl2._entity_focus_group_key = "char:1"
        with patch.object(ctrl2, "_exit_entity_focus", return_value=True) as mock_exit:
            self.assertTrue(ctrl2.dispatch_action("window_back"))
            mock_exit.assert_called_once()
        ctrl2._entity_focus_group_key = ""
        self.assertTrue(ctrl2.dispatch_action("window_back"))
        self.assertEqual(exec2.clicks[-1], (460, 20, False))

        # Guard on build_queue_window: must NOT click destructive button_close in queued_constructions
        cancel_btn = _w(403, "button_close", "Annulla costruzione", zone_key="queued_constructions", point=ScreenPoint(120, 120))
        bq_dlg = _dlg(
            410,
            "build_queue_window",
            "Coda Costruzioni",
            zones=(ScreenZone(key="queued_constructions", title="In coda", items=(cancel_btn,)),),
        )
        ctrl3, speech3, exec3, _ = _make_ctrl(UISnapshot(status=ProviderStatus.READY, screens=(bq_dlg,)))
        ctrl3._active_screen_key = "build_queue_window"
        ctrl3._entity_focus_group_key = "keep:me"
        self.assertTrue(ctrl3.dispatch_action("window_close"))
        self.assertEqual(exec3.clicks, [])
        self.assertEqual(ctrl3._entity_focus_group_key, "keep:me")
        self.assertIn("error", speech3.sounds)

        # Open map passthrough
        ctrl_map, _, _, _ = _make_ctrl(UISnapshot(status=ProviderStatus.READY, screens=()))
        self.assertFalse(ctrl_map.dispatch_action("window_close"))
        self.assertFalse(ctrl_map.dispatch_action("window_back"))

    def test_5_window_center_map_and_jump_window_actions(self) -> None:
        atlas = _FakeAtlas({"Roma": ("c_roma", "Roma")})
        # Open map -> Alt+G passthrough (False) for Cardinal College
        ctrl_map, _, _, _ = _make_ctrl(UISnapshot(status=ProviderStatus.READY, screens=()), atlas)
        self.assertFalse(ctrl_map.dispatch_action("window_center_map"))
        self.assertFalse(ctrl_map.dispatch_action("jump_window_actions"))

        # Virtual panel with no underlying real window -> Alt+G passthrough (False)
        hud_only = UISnapshot(
            status=ProviderStatus.READY,
            screens=(_dlg(501, "hud_panel", "HUD", zones=()),),
        )
        ctrl_hud, _, _, _ = _make_ctrl(hud_only, atlas)
        ctrl_hud._hud_mode = True
        self.assertFalse(ctrl_hud.dispatch_action("window_center_map"))

        # Real window with synthetic center map -> Alt+End jumps to window_actions, Alt+G centers
        siege_dlg = _dlg(
            502,
            "siege_window",
            "Assedio: Roma",
            zones=(ScreenZone(key="main", title="Stato", items=(_w(510, "info", "Forte 2", zone_key="main"),)),),
        )
        ctrl_win, speech_win, exec_win, _ = _make_ctrl(
            UISnapshot(status=ProviderStatus.READY, screens=(siege_dlg,)),
            atlas,
        )
        ctrl_win._active_screen_key = "siege_window"
        ctrl_win._entity_focus_group_key = "ef:1"
        self.assertTrue(ctrl_win.dispatch_action("jump_window_actions"))
        self.assertEqual(ctrl_win._entity_focus_group_key, "")
        self.assertTrue(any("Azioni Finestra" in s for s in speech_win.spoken))
        self.assertTrue(ctrl_win.dispatch_action("window_center_map"))
        self.assertEqual(exec_win.find_title_queries, ["Roma"])

        # _map_explorer_active delegates Alt+G to activate
        ctrl_exp, _, _, _ = _make_ctrl(UISnapshot(status=ProviderStatus.READY, screens=()), atlas)
        ctrl_exp._map_explorer_active = True
        with patch.object(ctrl_exp, "_dispatch_map_explorer", return_value=True) as mock_exp:
            self.assertTrue(ctrl_exp.dispatch_action("window_center_map"))
            mock_exp.assert_called_once_with("activate")

    def test_6_ast_purity_help_and_encoding_contracts(self) -> None:
        waf_path = ADDON_APP_MODULES / "ck3_core" / "window_actions_flow.py"
        raw = waf_path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
        src = raw.decode("utf-8")
        for arrow in ("->", "<-", "\u2192", "\u2190", "=>"):
            if arrow == "->":
                # Ignore Python return type annotations by checking string literals only
                tree_chk = ast.parse(src)
                for node in ast.walk(tree_chk):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        self.assertNotIn(arrow, node.value)
            else:
                self.assertNotIn(arrow, src)

        tree = ast.parse(src)
        forbidden = {"ctypes", "wx", "gui", "api", "appModuleHandler", "winreg", "subprocess", "ui", "speech", "tones", "ck3_platform"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)

        cats = build_global_help_categories()
        self.assertEqual(len(cats), 6)
        summary = format_global_help_summary(cats)
        self.assertIn("Alt più Q", summary)
        self.assertIn("Alt più G", summary)

        sample_dlg = _dlg(
            600,
            "county_view",
            "Roma",
            zones=(ScreenZone(key="window_actions", title="Azioni Finestra", items=(_w(601, "button_close", "Chiudi", zone_key="window_actions"),)),),
        )
        _, ctx_entries = build_context_help_entries(sample_dlg)
        ctx_text = " ".join(f"{e.keys} {e.description}" for e in ctx_entries)
        self.assertNotIn("F1 fino a F10", ctx_text)
        self.assertIn("Alt più Fine", ctx_text)


if __name__ == "__main__":
    unittest.main()
