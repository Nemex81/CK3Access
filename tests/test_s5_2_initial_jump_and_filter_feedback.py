# -*- coding: UTF-8 -*-
"""Unit and controller integration tests for Step S5.2 (initial jump + C-06 toggle/filter/dropdown feedback)."""

from __future__ import annotations

import ast
import pathlib
import sys
import types
import unittest
from unittest.mock import patch

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_ADDON_ROOT = _ROOT / "addon"
_ADDON_APPMODULES = _ADDON_ROOT / "appModules"
for _p in (str(_ADDON_ROOT), str(_ADDON_APPMODULES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ck3_core.controller import AccessibilityController  # noqa: E402
from ck3_core.help_catalog import (  # noqa: E402
    build_context_help_entries,
    build_global_help_categories,
)
from ck3_core.list_navigation import (  # noqa: E402
    InitialJumpResult,
    extract_initial_letter,
    find_next_index_by_initial,
)
from ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from ck3_core.tactical_map import TacticalWorldSnapshot  # noqa: E402


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, *, interrupt: bool = True, **kwargs) -> None:
        self.speeches.append((text, interrupt))

    def silence(self) -> None:
        pass

    def braille(self, text: str) -> None:
        pass

    def tone(self, hz: float, duration_ms: int, volume: int = 20) -> None:
        self.tones.append((hz, duration_ms, volume))


class _FakeExecutor:
    def __init__(self) -> None:
        self.scroll_calls: list[int] = []
        self.hover_calls: int = 0
        self.click_calls: list[int] = []

    def click_widget(self, item: WidgetNode, *, right_click: bool = False) -> bool:
        self.click_calls.append(item.widget_id)
        return True

    def scroll_widget_into_view(self, item: WidgetNode, *args, **kwargs) -> bool:
        self.scroll_calls.append(item.widget_id)
        return True

    def ensure_item_visible(self, item: WidgetNode, *args, **kwargs) -> bool:
        self.scroll_calls.append(item.widget_id)
        return True

    def hover_for_tooltip(self, item: WidgetNode, reader, cb, *args, **kwargs) -> bool:
        self.hover_calls += 1
        return True

    def __getattr__(self, name: str):
        return lambda *a, **kw: True


class _FakeProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self.snap = snap

    def read_snapshot(self, **kwargs) -> UISnapshot:
        return self.snap

    def last_raw_containers(self) -> tuple:
        return ()

    def read_active_shortcuts(self) -> tuple:
        return ()

    def read_tactical_world(self, **kwargs) -> TacticalWorldSnapshot:
        return TacticalWorldSnapshot(
            player_name="Re",
            is_paused=True,
            current_date="1066",
            armies=(),
            sieges=(),
            combats=(),
            wars=(),
        )


def _w(
    wid: int,
    label: str,
    *,
    kind: WidgetKind = WidgetKind.BUTTON,
    zone_key: str = "main",
    group_label: str = "",
    secondary_text: str = "",
    selected: bool = False,
    dropdown_open: bool | None = None,
    dropdown_selected_index: int | None = None,
    has_tooltip: bool = False,
    scrollable: bool = False,
) -> WidgetNode:
    return WidgetNode(
        widget_id=wid,
        name=f"w_{wid}",
        class_name="CPdxGuiWidget",
        kind=kind,
        label=label,
        client_point=ScreenPoint(50.0, 50.0 + wid),
        zone_key=zone_key,
        group_label=group_label,
        secondary_text=secondary_text,
        selected=selected,
        dropdown_open=dropdown_open,
        dropdown_selected_index=dropdown_selected_index,
        has_tooltip=has_tooltip,
        scrollable=scrollable,
    )


def _nvda_stubs() -> dict[str, types.ModuleType]:
    stub_mods: dict[str, types.ModuleType] = {}
    for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler", "tones", "ui", "speech"):
        stub_mods[mn] = types.ModuleType(mn)
    stub_mods["api"].getForegroundObject = lambda: None
    stub_mods["appModuleHandler"].AppModule = object
    stub_mods["NVDAObjects"].NVDAObject = object
    stub_mods["logHandler"].log = types.SimpleNamespace(
        info=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        error=lambda *a, **k: None,
    )
    stub_mods["scriptHandler"].script = lambda **kw: (lambda fn: fn)
    stub_mods["gui"].mainFrame = None
    stub_mods["tones"].beep = lambda *a, **kw: None
    stub_mods["ui"].message = lambda *a, **kw: None
    stub_mods["speech"].speakText = lambda *a, **kw: None
    stub_mods["speech"].cancelSpeech = lambda *a, **kw: None
    stub_mods["wx"].CallAfter = lambda fn, *a, **kw: fn(*a, **kw)
    stub_mods["wx"].Timer = object
    return stub_mods


class TestS52InitialJumpAndFilterFeedback(unittest.TestCase):
    def test_extract_initial_letter_accents_symbols_and_fallback(self) -> None:
        self.assertEqual(extract_initial_letter("Àuguri"), "a")
        self.assertEqual(extract_initial_letter("Èlite"), "e")
        self.assertEqual(extract_initial_letter("Élena"), "e")
        self.assertEqual(extract_initial_letter("Òrdine"), "o")
        self.assertEqual(extract_initial_letter("Ùltimo"), "u")
        self.assertEqual(extract_initial_letter("+50 Oro"), "o")
        self.assertEqual(extract_initial_letter("3° Esercito"), "e")
        self.assertEqual(extract_initial_letter("Vassallo 12"), "v")
        self.assertEqual(extract_initial_letter("Voce 12", group_label="Abate"), "v")
        self.assertEqual(extract_initial_letter("12", group_label="Duca Roberto"), "d")
        self.assertEqual(extract_initial_letter("123", group_label="Duca Roberto"), "d")
        self.assertEqual(extract_initial_letter("   ", group_label="---"), "")

    def test_find_next_index_by_initial_cyclic_only_current_and_not_found(self) -> None:
        items = (
            _w(1, "Alberto"),
            _w(2, "Beatrice"),
            _w(3, "Carlo"),
            _w(4, "Antonio"),
            _w(5, "Davide"),
        )
        res1 = find_next_index_by_initial(items, 0, "a")
        self.assertEqual(
            res1,
            InitialJumpResult(status="found", target_index=3, wrapped=False, matched_letter="A"),
        )
        res_wrap = find_next_index_by_initial(items, 3, "a")
        self.assertEqual(
            res_wrap,
            InitialJumpResult(status="found", target_index=0, wrapped=True, matched_letter="A"),
        )
        res_only = find_next_index_by_initial(items, 1, "b")
        self.assertEqual(
            res_only,
            InitialJumpResult(status="only_current", target_index=1, wrapped=False, matched_letter="B"),
        )
        res_none = find_next_index_by_initial(items, 0, "z")
        self.assertEqual(
            res_none,
            InitialJumpResult(status="not_found", target_index=None, wrapped=False, matched_letter="Z"),
        )
        res_oob = find_next_index_by_initial(items, 99, "c")
        self.assertEqual(
            res_oob,
            InitialJumpResult(status="found", target_index=2, wrapped=False, matched_letter="C"),
        )

    def test_ck3_script_jump_by_initial_extracts_letter_and_passthrough(self) -> None:
        stubs = _nvda_stubs()
        with patch.dict(sys.modules, stubs):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            app = ck3_mod.AppModule.__new__(ck3_mod.AppModule)
            dispatched: list[tuple[str, str]] = []

            class _FakeCtrl:
                def dispatch_action(self, action: str, *, char: str = "", gesture_name: str = "") -> bool:
                    dispatched.append((action, char))
                    return char == "m"

            app._controller = _FakeCtrl()

            class _FakeGesture:
                def __init__(self, key: str) -> None:
                    self.mainKeyName = key
                    self.displayName = f"shift+{key}"
                    self.sent = 0

                def send(self) -> None:
                    self.sent += 1

            g_valid = _FakeGesture("M")
            app.script_jumpByInitial(g_valid)
            self.assertEqual(dispatched[-1], ("jump_initial", "m"))
            self.assertEqual(g_valid.sent, 0)

            g_passthrough = _FakeGesture("q")
            app.script_jumpByInitial(g_passthrough)
            self.assertEqual(g_passthrough.sent, 1)

            g_bad = _FakeGesture("1")
            app.script_jumpByInitial(g_bad)
            self.assertEqual(g_bad.sent, 1)

    def test_controller_jump_initial_sounds_guards_and_virtual_panels(self) -> None:
        scr = ScreenDialog(
            dialog_id=1,
            screen_key="court_window",
            title="Corte",
            is_modal=True,
            zones=(
                ScreenZone(
                    key="courtiers",
                    title="Cortigiani",
                    items=(
                        _w(1, "Alberto", scrollable=True),
                        _w(2, "Beatrice", scrollable=True),
                        _w(3, "Antonio", scrollable=True),
                    ),
                ),
            ),
        )
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr,))
        sink = _FakeSink()
        exe = _FakeExecutor()
        ctrl = AccessibilityController(_FakeProvider(snap), exe, SpeechPipeline(sink))
        ctrl.poll_once()

        # Salto diretto (senza wrap): play_move (520Hz) e seq scroll aggiornato
        sink.tones.clear()
        prev_scroll_seq = ctrl._scroll_seq
        self.assertTrue(ctrl.dispatch_action("jump_initial", char="a"))
        self.assertIn("Antonio", sink.speeches[-1][0])
        self.assertTrue(any(abs(hz - 520.0) < 1.0 for hz, _, _ in sink.tones))
        self.assertGreater(ctrl._scroll_seq, prev_scroll_seq)

        # Salto con wrap-around: play_boundary (330Hz)
        sink.tones.clear()
        self.assertTrue(ctrl.dispatch_action("jump_initial", char="a"))
        self.assertIn("Alberto", sink.speeches[-1][0])
        self.assertTrue(any(abs(hz - 330.0) < 1.0 for hz, _, _ in sink.tones))

        # only_current -> play_boundary (330Hz) + "Unica voce con B"
        self.assertTrue(ctrl.dispatch_action("jump_initial", char="b"))
        sink.tones.clear()
        self.assertTrue(ctrl.dispatch_action("jump_initial", char="b"))
        self.assertEqual(sink.speeches[-1][0], "Unica voce con B")
        self.assertTrue(any(abs(hz - 330.0) < 1.0 for hz, _, _ in sink.tones))

        # not_found -> play_error (220Hz) + "Nessuna voce con Z", consumato (True)
        sink.tones.clear()
        self.assertTrue(ctrl.dispatch_action("jump_initial", char="z"))
        self.assertEqual(sink.speeches[-1][0], "Nessuna voce con Z")
        self.assertTrue(any(abs(hz - 220.0) < 1.0 for hz, _, _ in sink.tones))

        # Guardie passthrough: focused_is_editbox, editing_mode, map_explorer, < 2 items, scr is None, disabled, not READY
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr,), focused_is_editbox=True)
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("jump_initial", char="a"))

        ctrl._provider.snap = snap
        ctrl.poll_once()
        ctrl._editing_mode = True
        self.assertFalse(ctrl.dispatch_action("jump_initial", char="a"))
        ctrl._editing_mode = False

        ctrl._map_explorer_active = True
        self.assertFalse(ctrl.dispatch_action("jump_initial", char="a"))
        ctrl._map_explorer_active = False

        # help_overlay_open -> consumato (True) con annuncio guida
        ctrl.dispatch_action("toggle_context_help")
        self.assertTrue(ctrl.help_overlay_open)
        self.assertTrue(ctrl.dispatch_action("jump_initial", char="a"))
        self.assertIn("Guida comandi aperta", sink.speeches[-1][0])
        ctrl.dispatch_action("toggle_context_help")

        # Zona con < 2 elementi -> False
        one_scr = ScreenDialog(
            dialog_id=2,
            screen_key="court_window",
            title="Corte",
            is_modal=True,
            zones=(ScreenZone(key="courtiers", title="Cortigiani", items=(_w(1, "Solo"),)),),
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(one_scr,))
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("jump_initial", char="s"))

        # Mappa libera (scr is None) -> False
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("jump_initial", char="a"))

        # Pannello virtuale (hud_mode) -> salto funzionante
        hud_scr = ScreenDialog(
            dialog_id=0,
            screen_key="hud_panel",
            title="HUD",
            is_modal=False,
            zones=(ScreenZone(key="hud_top", title="Barra", items=(_w(10, "Consiglio"), _w(11, "Militare"))),),
        )
        ctrl._hud_mode = True
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_scr,))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("jump_initial", char="m"))
        self.assertIn("Militare", sink.speeches[-1][0])
        ctrl._hud_mode = False

        # Disabled e ProviderStatus != READY -> False
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.NOT_RUNNING, pid=0, viewport_w=1920, viewport_h=1080, screens=(scr,))
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("jump_initial", char="a"))
        ctrl._enabled = False
        self.assertFalse(ctrl.dispatch_action("jump_initial", char="a"))

    def test_toggle_immediate_no_defer_cross_zone_and_unchanged_timeout(self) -> None:
        now_ms = [1000]
        t0 = _w(1, "Solo disponibili", kind=WidgetKind.TOGGLE, zone_key="search_and_filters", selected=False, has_tooltip=True)
        scr0 = ScreenDialog(
            dialog_id=10,
            screen_key="decisions_view",
            title="Decisioni",
            is_modal=True,
            summary_text="Decisioni: 2",
            zones=(
                ScreenZone(key="search_and_filters", title="Filtri", items=(t0,)),
                ScreenZone(key="results", title="Elenco Decisioni", items=(_w(2, "Caccia"), _w(3, "Festa"))),
            ),
        )
        snap0 = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr0,))
        sink = _FakeSink()
        exe = _FakeExecutor()
        ctrl = AccessibilityController(_FakeProvider(snap0), exe, SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()
        hover_before = exe.hover_calls
        sink.speeches.clear()

        self.assertTrue(ctrl.dispatch_action("activate"))

        # Cambio toggle a True + risultati azzerati (N -> 0) + summary_text cambiato
        t1 = _w(1, "Solo disponibili", kind=WidgetKind.TOGGLE, zone_key="search_and_filters", selected=True, has_tooltip=True)
        scr1 = ScreenDialog(
            dialog_id=10,
            screen_key="decisions_view",
            title="Decisioni",
            is_modal=True,
            summary_text="Decisioni: 0",
            zones=(ScreenZone(key="search_and_filters", title="Filtri", items=(t1,)),),
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,))
        now_ms[0] += 100
        ctrl.poll_once()
        # Nessun differimento tooltip sul toggle confermato
        self.assertEqual(exe.hover_calls, hover_before)
        joined = " | ".join(s for s, _ in sink.speeches)
        self.assertIn("attivato", joined)
        self.assertIn("Elenco Decisioni: nessun risultato", joined)
        self.assertIn("Decisioni: 0", joined)

        # Passaggio inverso 0 -> N quando il toggle viene disattivato
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        ctrl._provider.snap = snap0
        now_ms[0] += 100
        ctrl.poll_once()
        joined2 = " | ".join(s for s, _ in sink.speeches)
        self.assertIn("disattivato", joined2)
        self.assertIn("Elenco Decisioni: 2", joined2)

        # Timeout toggle_unchanged (False -> invariato, disattivato) + verifica telemetria toggle_unchanged
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        now_ms[0] += 2000
        ctrl.poll_once()
        self.assertIn("Solo disponibili, invariato, disattivato", sink.speeches[-1][0])
        evs = ctrl._diagnostics.recent_events()
        self.assertTrue(any(e["kind"] == "c06_timeout" and "toggle_unchanged:" in e["detail"] for e in evs))

        # Caso speculare timeout toggle_unchanged (True -> invariato, attivato)
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,))
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        now_ms[0] += 2000
        ctrl.poll_once()
        self.assertIn("Solo disponibili, invariato, attivato", sink.speeches[-1][0])

    def test_filter_buttons_cross_zone_0_to_n_and_expanded_delta_precedence(self) -> None:
        now_ms = [2000]
        btn_f = _w(10, "Solo alleati", kind=WidgetKind.BUTTON, zone_key="search_and_filters", selected=False)
        btn_s = _w(11, "Ordina per nome", kind=WidgetKind.BUTTON_GROUP, zone_key="search_and_filters", selected=False)
        btn_e = _w(12, "Espandi sezione", kind=WidgetKind.BUTTON, zone_key="main_list", selected=False)
        scr0 = ScreenDialog(
            dialog_id=20,
            screen_key="character_finder_window",
            title="Trova Personaggi",
            is_modal=True,
            summary_text="Trovati 3",
            zones=(
                ScreenZone(key="search_and_filters", title="Ricerca e Filtri", items=(btn_f, btn_s)),
                ScreenZone(key="tabs", title="Schede", items=(_w(99, "Tutti", kind=WidgetKind.TAB, zone_key="tabs"),)),
                ScreenZone(key="main_list", title="Personaggi", items=(btn_e, _w(13, "Marco", zone_key="main_list"), _w(14, "Luca", zone_key="main_list"))),
            ),
        )
        sink = _FakeSink()
        ctrl = AccessibilityController(
            _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr0,))),
            _FakeExecutor(),
            SpeechPipeline(sink),
            clock_ms=lambda: now_ms[0],
        )
        ctrl.poll_once()

        # Pulsante filtro cambia selected + risultati tra zone + summary_text (non soppresso) + zone servizio tabs ignorate
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        btn_f1 = _w(10, "Solo alleati", kind=WidgetKind.BUTTON, zone_key="search_and_filters", selected=True)
        scr1 = ScreenDialog(
            dialog_id=20,
            screen_key="character_finder_window",
            title="Trova Personaggi",
            is_modal=True,
            summary_text="Trovati 0",
            zones=(
                ScreenZone(key="search_and_filters", title="Ricerca e Filtri", items=(btn_f1, btn_s)),
                ScreenZone(key="tabs", title="Schede", items=(_w(99, "Tutti", kind=WidgetKind.TAB, zone_key="tabs"), _w(98, "Extra", kind=WidgetKind.TAB, zone_key="tabs"))),
            ),
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,))
        now_ms[0] += 100
        ctrl.poll_once()
        joined = " | ".join(s for s, _ in sink.speeches)
        self.assertIn("Solo alleati, attivato, Personaggi: nessun risultato", joined)
        self.assertIn("Trovati 0", joined)
        self.assertNotIn("Schede", joined)

        # Disattivazione pulsante filtro (True -> False) -> "disattivato"
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr0,))
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertIn("Solo alleati, disattivato", sink.speeches[0][0])

        # Passaggio inverso 0 -> N con selected invariato in search_and_filters (partendo da scr1 senza risultati)
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,))
        ctrl.poll_once()
        ctrl._set_cursor("character_finder_window", 0, 1)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        scr2 = ScreenDialog(
            dialog_id=20,
            screen_key="character_finder_window",
            title="Trova Personaggi",
            is_modal=True,
            summary_text="Trovati 3",
            zones=scr0.zones,
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr2,))
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertIn("Ordina per nome, Personaggi: 3", sink.speeches[0][0])

        # Passaggio N -> 0 con selected invariato in search_and_filters
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,))
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertIn("Ordina per nome, Personaggi: nessun risultato", sink.speeches[0][0])

        # Precedenza expanded_delta nella stessa zona main_list (partendo da scr0 con summary_text="Trovati 3")
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr0,))
        ctrl.poll_once()
        ctrl._set_cursor("character_finder_window", 2, 0)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        scr3 = ScreenDialog(
            dialog_id=20,
            screen_key="character_finder_window",
            title="Trova Personaggi",
            is_modal=True,
            summary_text="Trovati 3",
            zones=(
                scr0.zones[0],
                scr0.zones[1],
                ScreenZone(
                    key="main_list",
                    title="Personaggi",
                    items=(btn_e, _w(13, "Marco", zone_key="main_list"), _w(14, "Luca", zone_key="main_list"), _w(15, "Giulia", zone_key="main_list")),
                ),
            ),
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr3,))
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertIn("Espandi sezione, espanso, 1 voce aggiunta", sink.speeches[0][0])

    def test_dropdown_inline_and_secondary_text_signatures(self) -> None:
        now_ms = [3000]
        dd0 = _w(20, "Ordinamento", kind=WidgetKind.DROPDOWN, zone_key="search_and_filters", secondary_text="Nome", dropdown_open=False, dropdown_selected_index=0, has_tooltip=True)
        scr0 = ScreenDialog(
            dialog_id=30,
            screen_key="ledger_window",
            title="Libro Mastro",
            is_modal=True,
            summary_text="Voci: 4",
            zones=(
                ScreenZone(key="search_and_filters", title="Filtri", items=(dd0,)),
                ScreenZone(key="rows", title="Righe", items=(_w(21, "A"), _w(22, "B"))),
            ),
        )
        snap0 = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr0,))
        sink = _FakeSink()
        exe = _FakeExecutor()
        ctrl = AccessibilityController(_FakeProvider(snap0), exe, SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()
        hover_before = exe.hover_calls
        sink.speeches.clear()

        self.assertTrue(ctrl.dispatch_action("activate"))
        dd1 = _w(20, "Ordinamento", kind=WidgetKind.DROPDOWN, zone_key="search_and_filters", secondary_text="Rango", dropdown_open=True, dropdown_selected_index=1, has_tooltip=True)
        scr1 = ScreenDialog(
            dialog_id=30,
            screen_key="ledger_window",
            title="Libro Mastro",
            is_modal=True,
            summary_text="Voci: 1",
            zones=(
                ScreenZone(key="search_and_filters", title="Filtri", items=(dd1,)),
                ScreenZone(key="rows", title="Righe", items=(_w(21, "A"),)),
            ),
        )
        snap1 = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr1,))
        snap_sec_only = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(
                ScreenDialog(
                    dialog_id=30,
                    screen_key="ledger_window",
                    title="Libro Mastro",
                    is_modal=True,
                    summary_text="Voci: 4",
                    zones=(
                        ScreenZone(
                            key="search_and_filters",
                            title="Filtri",
                            items=(
                                _w(
                                    20,
                                    "Ordinamento",
                                    kind=WidgetKind.DROPDOWN,
                                    zone_key="search_and_filters",
                                    secondary_text="Rango",
                                    dropdown_open=False,
                                    dropdown_selected_index=0,
                                    has_tooltip=True,
                                ),
                            ),
                        ),
                        scr0.zones[1],
                    ),
                ),
            ),
        )
        self.assertNotEqual(snap0.scoped_signature("ledger_window"), snap_sec_only.scoped_signature("ledger_window"))
        self.assertNotEqual(snap0.scoped_signature("ledger_window"), snap1.scoped_signature("ledger_window"))
        ctrl._provider.snap = snap1
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertEqual(exe.hover_calls, hover_before)
        joined = " | ".join(s for s, _ in sink.speeches)
        self.assertIn("menu a tendina aperto", joined)
        self.assertIn("Rango", joined)
        self.assertIn("Righe: 1", joined)
        self.assertIn("Voci: 1", joined)

        # Non-regressione apertura e chiusura modale dropdown_popup_*
        popup_scr = ScreenDialog(
            dialog_id=31,
            screen_key="dropdown_popup_ledger_window",
            title="Scegli Ordinamento",
            is_modal=True,
            zones=(ScreenZone(key="options", title="Opzioni", items=(_w(31, "Rango"), _w(32, "Età"))),),
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(popup_scr, scr1))
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "dropdown_popup_ledger_window")
        ctrl._provider.snap = snap1
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "ledger_window")

        # DROPDOWN inline fuori da search_and_filters con cambio label senza variazione risultati
        dd_plain0 = _w(40, "Filtro Lingua", kind=WidgetKind.DROPDOWN, zone_key="options", dropdown_open=False, dropdown_selected_index=0)
        scr_plain0 = ScreenDialog(
            dialog_id=32,
            screen_key="settings_window",
            title="Impostazioni",
            is_modal=True,
            zones=(ScreenZone(key="options", title="Opzioni", items=(dd_plain0,)),),
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_plain0,))
        now_ms[0] += 100
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        dd_plain1 = _w(40, "Filtro Lingua: Italiano", kind=WidgetKind.DROPDOWN, zone_key="options", dropdown_open=False, dropdown_selected_index=1)
        scr_plain1 = ScreenDialog(
            dialog_id=32,
            screen_key="settings_window",
            title="Impostazioni",
            is_modal=True,
            zones=(ScreenZone(key="options", title="Opzioni", items=(dd_plain1,)),),
        )
        ctrl._provider.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_plain1,))
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertIn("Filtro Lingua: Italiano", sink.speeches[0][0])

        # _hud_filtered_signature: cambia su secondary_text di nodo non volatile, stabile su nodo volatile
        hud_a = ScreenDialog(
            dialog_id=0,
            screen_key="hud_panel",
            title="HUD",
            is_modal=False,
            zones=(
                ScreenZone(
                    key="hud",
                    title="HUD",
                    items=(
                        WidgetNode(1, "hud_summary_card", "W", WidgetKind.LABEL, "Data", secondary_text="1066"),
                        WidgetNode(2, "gold_btn", "B", WidgetKind.BUTTON, "Oro", secondary_text="100"),
                    ),
                ),
            ),
        )
        hud_vol = ScreenDialog(
            dialog_id=0,
            screen_key="hud_panel",
            title="HUD",
            is_modal=False,
            zones=(
                ScreenZone(
                    key="hud",
                    title="HUD",
                    items=(
                        WidgetNode(1, "hud_summary_card", "W", WidgetKind.LABEL, "Data", secondary_text="1067"),
                        WidgetNode(2, "gold_btn", "B", WidgetKind.BUTTON, "Oro", secondary_text="100"),
                    ),
                ),
            ),
        )
        hud_sec = ScreenDialog(
            dialog_id=0,
            screen_key="hud_panel",
            title="HUD",
            is_modal=False,
            zones=(
                ScreenZone(
                    key="hud",
                    title="HUD",
                    items=(
                        WidgetNode(1, "hud_summary_card", "W", WidgetKind.LABEL, "Data", secondary_text="1066"),
                        WidgetNode(2, "gold_btn", "B", WidgetKind.BUTTON, "Oro", secondary_text="250"),
                    ),
                ),
            ),
        )
        self.assertEqual(AccessibilityController._hud_filtered_signature(hud_a), AccessibilityController._hud_filtered_signature(hud_vol))
        self.assertNotEqual(AccessibilityController._hud_filtered_signature(hud_a), AccessibilityController._hud_filtered_signature(hud_sec))

    def test_help_catalog_navigation_and_context_entries(self) -> None:
        cats = {c.key: c for c in build_global_help_categories()}
        nav_keys = [e.keys for e in cats["navigation"].entries]
        self.assertIn("Shift più A..Z", nav_keys)

        for kw in ("tactical_war_mode", "map_radar_mode", "feed_mode", "hud_mode"):
            _, entries = build_context_help_entries(None, **{kw: True})
            self.assertTrue(any(e.keys == "Shift più A..Z" for e in entries), kw)

        scr_list = ScreenDialog(
            dialog_id=40,
            screen_key="court_window",
            title="Corte",
            is_modal=True,
            zones=(ScreenZone(key="entity_focus", title="Dettaglio", items=(_w(1, "A"), _w(2, "B"))),),
        )
        _, entries_list = build_context_help_entries(scr_list)
        self.assertTrue(any(e.keys == "Shift più A..Z" for e in entries_list))

        scr_single = ScreenDialog(
            dialog_id=41,
            screen_key="court_window",
            title="Corte",
            is_modal=True,
            zones=(ScreenZone(key="entity_focus", title="Dettaglio", items=(_w(1, "A"),)),),
        )
        _, entries_single = build_context_help_entries(scr_single)
        self.assertFalse(any(e.keys == "Shift più A..Z" for e in entries_single))

    def test_ast_purity_and_utf8_crlf_invariants(self) -> None:
        list_nav_path = _ADDON_APPMODULES / "ck3_core" / "list_navigation.py"
        tree = ast.parse(list_nav_path.read_text(encoding="utf-8"))
        forbidden = {"logging", "ctypes", "wx", "api", "gui", "ui", "speech", "ck3_platform", "tones", "logHandler"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)

        for p in (
            list_nav_path,
            _ADDON_APPMODULES / "ck3.py",
            _ADDON_APPMODULES / "ck3_core" / "models.py",
            _ADDON_APPMODULES / "ck3_core" / "controller.py",
            _ADDON_APPMODULES / "ck3_core" / "help_catalog.py",
            pathlib.Path(__file__).resolve(),
        ):
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM trovato in {p}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"LF isolato trovato in {p}")


if __name__ == "__main__":
    unittest.main()
