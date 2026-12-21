"""S7.2 — Test UI, AccessibilityController reale, ciclo asincrono e ergonomia NVDA."""
from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from appModules.ck3_core import character_realm_flow
from appModules.ck3_core.character_realm_flow import (
    CharacterRealmIntel,
    RealmBorderEntry,
    VassalTerritoryEntry,
    activate,
    enrich_character_window_realm_intel,
    maybe_enrich_character_snapshot,
)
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
from appModules.ck3_core.speech_pipeline import SpeechPipeline


class _FakeSink:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, str]] = []
        self.tones: list[str] = []

    def speak(self, text: str, *, interrupt: bool = False) -> None:
        self.spoken.append(("speak", text))

    def cancel(self) -> None:
        self.spoken.append(("cancel", ""))

    def tone(self, hz: float, duration_ms: int, volume: int = 50) -> None:
        self.tones.append((float(hz), int(duration_ms)))


class _FakeProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self.snap = snap

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snap


class _FakeExecutor:
    def __init__(self, open_ok: bool = True) -> None:
        self.open_ok = open_ok
        self.find_title_calls: list[str] = []

    def open_find_title(self, query: str) -> bool:
        self.find_title_calls.append(query)
        return self.open_ok

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def park_cursor(self, *args, **kwargs) -> bool:
        return True

    def activate_widget(self, *args, **kwargs) -> bool:
        return True


class _FakeWorldReader:
    def __init__(self, intel: CharacterRealmIntel | None = None) -> None:
        self.intel = intel
        self.context: tuple | None = (1, 200, 300, 1)
        self.context_calls = 0
        self.invalidate_calls = 0
        self.close_calls = 0
        self.read_calls = 0
        self.started_ev: threading.Event | None = None
        self.release_ev: threading.Event | None = None
        self.seen_cancel_ev = None

    def realm_context(self, cid: int):
        self.context_calls += 1
        return self.context

    def read_character_realm_intel(self, cid: int, atlas, *, cancel_event=None):
        self.read_calls += 1
        self.seen_cancel_ev = cancel_event
        if self.started_ev is not None:
            self.started_ev.set()
        if self.release_ev is not None:
            self.release_ev.wait(timeout=2.0)
        if cancel_event is not None and cancel_event.is_set():
            return None
        return self.intel

    def invalidate_cache(self) -> None:
        self.invalidate_calls += 1

    def invalidate_realm_cache(self) -> None:
        self.invalidate_calls += 1

    def close(self) -> None:
        self.close_calls += 1


class _FakeAtlas:
    def __init__(self, available: bool = True) -> None:
        self._available = available

    def is_available(self) -> bool:
        return self._available


def _make_character_dialog(subject_id: int = 10, dialog_id: int = 100) -> ScreenDialog:
    def card(i, cid, name="Ugo"):
        return WidgetNode(
            i,
            f"portrait_{i}",
            "CPdxGuiWidget",
            WidgetKind.BUTTON,
            name,
            character_id=cid,
            client_point=ScreenPoint(10.0 * i, 10.0),
            group_key=f"char:{cid}" if cid else "",
            group_label=name if cid else "",
        )

    proxy = WidgetNode(
        9,
        "open_vassals_tab_proxy:1",
        "CPdxGuiPushButton",
        WidgetKind.BUTTON,
        "Vassalli e Sottoposti",
        tooltip="Apri scheda vassalli.",
        has_tooltip=True,
        client_point=ScreenPoint(5.0, 5.0),
    )
    return ScreenDialog(
        dialog_id,
        "character_window",
        "Personaggio",
        False,
        (
            ScreenZone("vassals", "Vassalli", (proxy, card(1, 21), card(2, 22))),
            ScreenZone("relations_and_court", "Relazioni", (card(3, 33, "Ada"),)),
            ScreenZone("window_actions", "Azioni", (card(4, 0, "Chiudi"),)),
        ),
        subject_char_id=subject_id,
    )


class TestRealmUI(unittest.TestCase):
    def setUp(self) -> None:
        self.dialog = _make_character_dialog(10, 100)
        self.intel = CharacterRealmIntel(
            10,
            (RealmBorderEntry(30, "Ada", "k_ada", "Regno di Ada", ("c_b",), ("B",)),),
            (VassalTerritoryEntry(21, "Ugo", ("c_malta",), ("Malta",)),),
        )

    def _make_controller(self, snap: UISnapshot, reader=None, atlas=None, executor=None):
        sink = _FakeSink()
        clock = [10000]
        def next_ms():
            clock[0] += 1000
            return clock[0]
        speech = SpeechPipeline(sink=sink, clock_ms=next_ms)
        provider = _FakeProvider(snap)
        ctrl = AccessibilityController(
            provider=provider,
            executor=executor or _FakeExecutor(),
            speech=speech,
            map_atlas=atlas if atlas is not None else _FakeAtlas(True),
            world_reader=reader,
        )
        return ctrl, sink, provider

    def test_identity_and_idempotence(self):
        result = enrich_character_window_realm_intel(self.dialog, self.intel)
        vassals_z = next(z for z in result.zones if z.key == "vassals")
        self.assertIn("1 vassalli con territori mappati", vassals_z.items[0].label)
        self.assertIn("Malta", vassals_z.items[1].label)
        self.assertEqual(vassals_z.items[2].label, "Ugo")
        self.assertEqual(result.zones[-1].key, "window_actions")
        self.assertEqual(result, enrich_character_window_realm_intel(result, self.intel))
        self.assertEqual(self.dialog, enrich_character_window_realm_intel(self.dialog, replace(self.intel, subject_char_id=99)))

    def test_separate_unavailable_errors_and_no_auto_scan(self):
        for sid, reader, atlas, expected in (
            (0, _FakeWorldReader(self.intel), _FakeAtlas(True), "Identificativo del personaggio"),
            (10, None, _FakeAtlas(True), "Lettore stato mondo"),
            (10, _FakeWorldReader(self.intel), _FakeAtlas(False), "Atlante geografico"),
        ):
            with self.subTest(expected=expected):
                dlg = _make_character_dialog(sid, 100)
                snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg,))
                ctrl, sink, _ = self._make_controller(snap, reader=reader, atlas=atlas)
                ctrl.poll_once()
                qnav = ctrl.get_quick_nav_model()
                load_item = next(e.widget for e in qnav.entries if e.widget.name == "synthetic_realm_load")
                ctrl._activate_item(ctrl._last_snapshot, ctrl._select_active_screen(ctrl._last_snapshot), load_item, False)
                self.assertIn(expected, sink.spoken[-1][1])
                self.assertTrue(any(hz < 300.0 for hz, _ in sink.tones))
                if reader is not None:
                    self.assertEqual(reader.read_calls, 0)

    def test_real_controller_async_load_quick_nav_search_and_throttling(self):
        reader = _FakeWorldReader(self.intel)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(self.dialog,))
        ctrl, sink, provider = self._make_controller(snap, reader=reader)
        ctrl.poll_once()

        # QuickNav + activate su synthetic_realm_load
        qnav = ctrl.get_quick_nav_model()
        load_entry = next(e for e in qnav.entries if e.widget.name == "synthetic_realm_load")
        sink.spoken.clear()
        ctrl.execute_quick_nav_choice(load_entry)
        self.assertIn("Caricamento confini", sink.spoken[-1][1])

        # Attesa completamento thread reale
        for _ in range(50):
            if ctrl._realm_job is not None and ctrl._realm_job.done():
                break
            time.sleep(0.02)
        ctrl.poll_once()
        self.assertTrue(any("1 vicini, 1 vassalli mappati" in t for _, t in sink.spoken))

        # Verifica assenza chiamate realm_context() ad ogni tick entro 2.0s
        calls_after_pub = reader.context_calls
        ctrl.poll_once()
        ctrl.poll_once()
        self.assertEqual(reader.context_calls, calls_after_pub)

        # Shift+Invio su confine (titolo presente) e Invio (contea)
        scr = ctrl._select_active_screen(ctrl._last_snapshot)
        border = next(w for w in scr.all_items if w.name.startswith("synthetic_border:"))
        ctrl._activate_item(ctrl._last_snapshot, scr, border, True)
        self.assertEqual(ctrl._executor.find_title_calls[-1], "Regno di Ada")
        self.assertIn("Apro Trova Titolo per Regno di Ada", sink.spoken[-1][1])
        ctrl._activate_item(ctrl._last_snapshot, scr, border, False)
        self.assertEqual(ctrl._executor.find_title_calls[-1], "B")
        self.assertIn("Apro Trova Titolo per B", sink.spoken[-1][1])

        # right_click=True su synthetic_realm_load annuncia guida senza avviare scan
        load_item = next(w for w in scr.all_items if w.name == "synthetic_realm_load")
        reads_before = reader.read_calls
        ctrl._activate_item(ctrl._last_snapshot, scr, load_item, True)
        self.assertEqual(reader.read_calls, reads_before)
        self.assertIn("Premi Invio", sink.spoken[-1][1])

        # Refresh manuale forzato (session.intel is not None) invalida la cache
        inv_before_refresh = reader.invalidate_calls
        ctrl._activate_item(ctrl._last_snapshot, scr, load_item, False)
        self.assertGreater(reader.invalidate_calls, inv_before_refresh)
        for _ in range(50):
            if ctrl._realm_job is not None and ctrl._realm_job.done():
                break
            time.sleep(0.02)
        ctrl.poll_once()

        # Border con titolo assente (fallback contea), query vuota e fallimento open_find_title
        no_title_border = WidgetNode(500, "synthetic_border:B|", "CPdxGuiPushButton", WidgetKind.BUTTON, "Confine", zone_key="realm_controls")
        fake_scr = replace(scr, zones=scr.zones + (ScreenZone("realm_controls_extra", "B2", (no_title_border, WidgetNode(501, "synthetic_border:|", "CPdxGuiPushButton", WidgetKind.BUTTON, "Vuoto", zone_key="realm_controls"))),))
        ctrl._realm_session.rendered = fake_scr
        ctrl._activate_item(ctrl._last_snapshot, fake_scr, no_title_border, True)
        self.assertIn("Titolo assente, uso la contea", sink.spoken[-1][1])
        empty_border = fake_scr.zones[-1].items[1]
        ctrl._activate_item(ctrl._last_snapshot, fake_scr, empty_border, False)
        self.assertIn("Bersaglio confine non disponibile", sink.spoken[-1][1])
        ctrl._executor.open_ok = False
        ctrl._activate_item(ctrl._last_snapshot, fake_scr, no_title_border, False)
        self.assertIn("Ricerca del confine non disponibile", sink.spoken[-1][1])
        ctrl._executor.open_ok = True

        # Cambio personaggio B preserva cache LRU (non chiama invalidate_realm_cache in reset)
        inv_before = reader.invalidate_calls
        provider.snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(_make_character_dialog(20, 101),))
        ctrl.poll_once()
        self.assertEqual(reader.invalidate_calls, inv_before)

        # toggle_enabled() disabilita e invalida cache
        ctrl.toggle_enabled()
        self.assertGreater(reader.invalidate_calls, inv_before)

    def test_cooperative_cancel_and_overlay_suppression(self):
        reader = _FakeWorldReader(self.intel)
        reader.started_ev = threading.Event()
        reader.release_ev = threading.Event()
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(self.dialog,))
        ctrl, sink, provider = self._make_controller(snap, reader=reader)
        ctrl.poll_once()

        scr = ctrl._select_active_screen(ctrl._last_snapshot)
        load = next(w for w in scr.all_items if w.name == "synthetic_realm_load")
        ctrl._activate_item(ctrl._last_snapshot, scr, load, False)
        self.assertTrue(reader.started_ev.wait(timeout=1.0))

        # Cambio personaggio durante lettura attiva cancel_event
        provider.snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(_make_character_dialog(20, 101),))
        ctrl.poll_once()
        self.assertTrue(reader.seen_cancel_ev.is_set())
        scr_b = ctrl._select_active_screen(ctrl._last_snapshot)
        load_b = next(w for w in scr_b.all_items if w.name == "synthetic_realm_load")
        ctrl._activate_item(ctrl._last_snapshot, scr_b, load_b, False)
        self.assertIn("Chiusura lettura precedente", sink.spoken[-1][1])
        reader.release_ev.set()

        # Soppressione completa _say_async quando help_overlay è aperto
        ctrl._toggle_context_help()
        sink.spoken.clear()
        session = ctrl._realm_session
        session.job = Future()
        session.job.set_result(((1, 200, 300, 1), replace(self.intel, subject_char_id=20), time.monotonic() + 30))
        ctrl.poll_once()
        self.assertEqual(sink.spoken, [])

    def test_zero_borders_over_25_partial_and_entity_focus_remap(self):
        # 0 confini + partial=True
        empty_intel = CharacterRealmIntel(10, (), (), partial=True)
        res_empty = enrich_character_window_realm_intel(self.dialog, empty_intel)
        empty_item = next(w for w in res_empty.all_items if w.name == "synthetic_borders_empty")
        self.assertEqual(empty_item.kind, WidgetKind.LABEL)
        self.assertFalse(empty_item.interactive)
        self.assertIsNone(empty_item.client_point)
        self.assertIn("dati parziali", empty_item.label)

        # >25 vicini dentro zona unica realm_controls (mai zona borders separata)
        many = tuple(
            RealmBorderEntry(100 + i, f"V{i}", f"c_v{i}", f"T{i}", (f"c_x{i}",), (f"X{i}",))
            for i in range(28)
        )
        res_many = enrich_character_window_realm_intel(self.dialog, CharacterRealmIntel(10, many, (), partial=False))
        self.assertNotIn("borders", [z.key for z in res_many.zones])
        rc_z = next(z for z in res_many.zones if z.key == "realm_controls")
        self.assertEqual(len(rc_z.items), 25)
        self.assertTrue(all(w.zone_key == "realm_controls" and "/realm_controls/" in w.path for w in rc_z.items))
        self.assertIn("Mostrati i primi 25 di 28 vicini", rc_z.items[-1].label)

        # Invarianza ordine chiavi di zona e _entity_focus_saved_cursor (zona unica realm_controls)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(self.dialog,))
        reader = _FakeWorldReader(self.intel)
        ctrl, sink, _ = self._make_controller(snap, reader=reader)
        ctrl.poll_once()
        keys_before = tuple(z.key for z in ctrl._select_active_screen(ctrl._last_snapshot).zones)
        self.assertIn("realm_controls", keys_before)
        self.assertNotIn("borders", keys_before)
        ctrl._entity_focus_group_key = "char:33"
        ctrl._entity_focus_screen_key = "character_window"
        ctrl._entity_focus_saved_cursor = (1, 0)
        session = ctrl._realm_session
        session.job = Future()
        session.job.set_result(((1, 200, 300, 1), self.intel, time.monotonic() + 30))
        ctrl.poll_once()
        keys_after = tuple(z.key for z in ctrl._select_active_base_screen(ctrl._last_snapshot).zones)
        self.assertEqual(keys_after, keys_before)
        self.assertEqual(ctrl._entity_focus_saved_cursor, (1, 0))
        self.assertIn("Control più Freccia Sinistra", sink.spoken[-1][1])
