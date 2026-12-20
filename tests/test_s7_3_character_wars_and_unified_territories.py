# -*- coding: UTF-8 -*-
"""Tests for Lotto S7.3: unified Territories & Borders auto-load, active_wars zone, and Control+Alt+1..0 zone jumps."""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import character_realm_flow  # noqa: E402
from appModules.ck3_core.character_realm_flow import (  # noqa: E402
    CharacterRealmIntel,
    RealmBorderEntry,
    VassalTerritoryEntry,
    enrich_character_window_realm_intel,
    maybe_enrich_character_snapshot,
)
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


class _FakeSink:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int]] = []

    def speak(self, text: str, *, interrupt: bool = False) -> None:
        self.spoken.append((text, interrupt))

    def cancel(self) -> None:
        return None

    def tone(self, hz: float, duration_ms: int, volume: int = 50) -> None:
        self.tones.append((float(hz), int(duration_ms)))


class _FakeProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self.snap = snap

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snap

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""


class _FakeExecutor:
    def open_find_title(self, query: str) -> bool:
        return True

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def park_cursor(self, *args, **kwargs) -> bool:
        return True

    def click_widget(self, *args, **kwargs) -> bool:
        return True

    def scroll_widget(self, *args, **kwargs) -> bool:
        return True

    def defocus_widget(self, *args, **kwargs) -> bool:
        return True


class _FakeWorldReader:
    def __init__(self, intel: CharacterRealmIntel | None = None) -> None:
        self.intel = intel
        self.context: tuple | None = (1, 200, 300, 1)
        self.invalidate_calls = 0
        self.read_calls = 0
        self.started_ev: threading.Event | None = None
        self.release_ev: threading.Event | None = None

    def realm_context(self, cid: int):
        return self.context

    def read_character_realm_intel(self, cid: int, atlas, *, cancel_event=None):
        self.read_calls += 1
        if self.started_ev is not None:
            self.started_ev.set()
        if self.release_ev is not None:
            self.release_ev.wait(timeout=2.0)
        if cancel_event is not None and cancel_event.is_set():
            return None
        return self.intel

    def invalidate_realm_cache(self) -> None:
        self.invalidate_calls += 1

    def read_game_clock(self):
        return ("15 settembre 1066", True, 3)

    def read_native_message_feed(self):
        return None


class _FakeAtlas:
    def __init__(self, available: bool = True) -> None:
        self._available = available

    def is_available(self) -> bool:
        return self._available


def _raw(
    wid: int,
    name: str,
    path: str,
    label: str = "",
    *,
    cls: str = "CPdxGuiPushButton",
    kind: WidgetKind = WidgetKind.BUTTON,
    interactive: bool = True,
    selected: bool = False,
    enabled: bool = True,
    point: ScreenPoint | None = ScreenPoint(100, 100),
    static_tooltip: str = "",
    y: float = 100.0,
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name=cls,
        kind=kind,
        label=label,
        enabled=enabled,
        selected=selected,
        interactive=interactive,
        client_point=point if interactive else None,
        path=path,
        sort_y=y,
        static_tooltip=static_tooltip,
        has_tooltip=bool(static_tooltip) or interactive,
    )


def _make_char_dialog(subject_id: int = 10, dialog_id: int = 100, *, with_war: bool = False) -> ScreenDialog:
    def _w(wid: int, name: str, label: str, zone: str, **kw) -> WidgetNode:
        return WidgetNode(
            wid,
            name,
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            label,
            client_point=ScreenPoint(10.0 * wid, 20.0),
            zone_key=zone,
            **kw,
        )

    zones: list[ScreenZone] = [
        ScreenZone("stats_and_traits", "Sintesi", (_w(1, "char_card", "Re Guido", "stats_and_traits"),)),
        ScreenZone("tabs", "Schede", (_w(2, "family_button", "Famiglia", "tabs"),)),
    ]
    if with_war:
        zones.append(
            ScreenZone("active_wars", "Guerre e Conflitti in Corso", (_w(3, "war_btn", "Guerra: Francia, punteggio +40%", "active_wars"),))
        )
    zones.extend(
        [
            ScreenZone("diplomacy", "Diplomazia e Alleanze", (_w(4, "dip_hdr", "Diplomazia (+2 rapporti): espandi o comprimi elenco completo", "diplomacy"),)),
            ScreenZone("vassals", "Vassalli e Sottoposti", (_w(5, "portrait_v", "Duca Ugo", "vassals", character_id=21, group_key="char:21", group_label="Duca Ugo"),)),
            ScreenZone("window_actions", "Azioni Finestra", (_w(6, "button_close", "Chiudi", "window_actions"),)),
        ]
    )
    return ScreenDialog(dialog_id, "character_window", "Re Guido", False, tuple(zones), subject_char_id=subject_id)


def _wait_job(ctrl: AccessibilityController, timeout_s: float = 1.5) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        job = getattr(ctrl, "_realm_job", None)
        if job is not None and job.done():
            return
        time.sleep(0.01)


class TestS73UnifiedTerritoriesAndWars(unittest.TestCase):
    def setUp(self) -> None:
        self.intel = CharacterRealmIntel(
            10,
            (
                RealmBorderEntry(30, "Ada", "k_ada", "Regno di Ada", ("c_b",), ("B",)),
                RealmBorderEntry(31, "Ugo", "k_ugo", "Regno di Ugo", ("c_c",), ("C",)),
            ),
            (VassalTerritoryEntry(21, "Duca Ugo", ("c_malta",), ("Malta",)),),
            partial=False,
        )

    def _make_controller(self, snap: UISnapshot, reader=None, atlas=None):
        sink = _FakeSink()
        clock = [10000]

        def next_ms() -> int:
            clock[0] += 1000
            return clock[0]

        ctrl = AccessibilityController(
            provider=_FakeProvider(snap),
            executor=_FakeExecutor(),
            speech=SpeechPipeline(sink=sink, clock_ms=next_ms),
            map_atlas=atlas if atlas is not None else _FakeAtlas(True),
            world_reader=reader,
        )
        return ctrl, sink

    def test_auto_load_debounce_silent_and_overlay_guards(self) -> None:
        reader = _FakeWorldReader(self.intel)
        dlg = _make_char_dialog(10, 100)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg,))
        ctrl, sink = self._make_controller(snap, reader=reader)

        now = [100.0]
        with patch.object(character_realm_flow, "monotonic", side_effect=lambda: now[0]):
            ctrl.poll_once()
            # Prima dei 400ms nessun avvio
            now[0] = 100.25
            ctrl.poll_once()
            self.assertEqual(reader.read_calls, 0)

            # Con help_overlay aperto nessun avvio anche dopo 400ms
            ctrl._toggle_context_help()
            now[0] = 100.50
            ctrl.poll_once()
            self.assertEqual(reader.read_calls, 0)
            ctrl._help_session.close()

            # Con editing_mode attivo nessun avvio
            ctrl._editing_mode = True
            ctrl.poll_once()
            self.assertEqual(reader.read_calls, 0)
            ctrl._editing_mode = False

            # Con map_explorer attivo nessun avvio
            ctrl._map_explorer_active = True
            ctrl.poll_once()
            self.assertEqual(reader.read_calls, 0)
            ctrl._map_explorer_active = False

            # Con modale coprente nessun avvio
            modal = ScreenDialog(200, "character_event", "Evento", True, (ScreenZone("main", "Evento", ()),))
            ctrl._provider.snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg, modal))
            ctrl.poll_once()
            self.assertEqual(reader.read_calls, 0)

            # Ritorno a character_window attiva (ancora prima di scattare auto-load o con poll di stabilizzazione)
            ctrl._provider.snap = snap
            now[0] = 100.30
            ctrl.poll_once()
            sink.spoken.clear()
            sink.tones.clear()
            # Dopo 400ms avvio silenzioso senza invalidate_realm_cache e senza play_activate
            now[0] = 100.50
            ctrl.poll_once()
            self.assertEqual(reader.invalidate_calls, 0)
            self.assertEqual(sink.tones, [])
            self.assertTrue(ctrl._realm_session.auto_silent)
            self.assertTrue(ctrl._realm_session.auto_triggered)

            _wait_job(ctrl)
            # Utente fermo su stats_and_traits (non realm_controls) -> completamento silenzioso
            ctrl._set_cursor("character_window", 0, 0)
            sink.spoken.clear()
            ctrl.poll_once()
            self.assertEqual(sink.spoken, [])
            scr = ctrl._select_active_screen(ctrl._last_snapshot)
            self.assertNotIn("borders", [z.key for z in scr.zones])
            rc = next(z for z in scr.zones if z.key == "realm_controls")
            self.assertEqual(rc.title, "Territori e Confini")
            self.assertEqual(rc.items[0].label, "Aggiorna confini e territori")
            self.assertTrue(rc.items[1].name.startswith("synthetic_border:"))

            # Scadenza auto-load mentre utente è fuori da realm_controls -> nessun annuncio vocale
            reader.context = (2, 200, 300, 1)
            now[0] = 105.0
            sink.spoken.clear()
            ctrl.poll_once()
            self.assertEqual(sink.spoken, [])
            self.assertIsNone(ctrl._realm_session.intel)

    def test_auto_load_announces_on_realm_controls_and_promotes_on_manual_enter(self) -> None:
        many = tuple(
            RealmBorderEntry(100 + i, f"V{i}", f"k_v{i}", f"T{i}", (f"c_x{i}",), (f"X{i}",))
            for i in range(27)
        )
        partial_many = CharacterRealmIntel(10, many, (), partial=True)
        reader = _FakeWorldReader(partial_many)
        reader.started_ev = threading.Event()
        reader.release_ev = threading.Event()
        dlg = _make_char_dialog(10, 100)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg,))
        ctrl, sink = self._make_controller(snap, reader=reader)

        now = [200.0]
        with patch.object(character_realm_flow, "monotonic", side_effect=lambda: now[0]):
            ctrl.poll_once()
            rc_idx = next(i for i, z in enumerate(ctrl._select_active_screen(ctrl._last_snapshot).zones) if z.key == "realm_controls")
            ctrl._set_cursor("character_window", rc_idx, 0)
            now[0] = 200.5
            ctrl.poll_once()
            self.assertTrue(reader.started_ev.wait(timeout=1.0))

            # Pressione manuale durante auto-load in corso promuove il job e annuncia
            scr = ctrl._select_active_screen(ctrl._last_snapshot)
            load_item = scr.zones[rc_idx].items[0]
            sink.spoken.clear()
            ctrl._activate_item(ctrl._last_snapshot, scr, load_item, False)
            self.assertFalse(ctrl._realm_session.auto_silent)
            self.assertTrue(any("Lettura già in corso." in t for t, _ in sink.spoken))

            reader.release_ev.set()
            _wait_job(ctrl)
            sink.spoken.clear()
            ctrl.poll_once()
            self.assertTrue(any("Dati parziali." in t and "25 di 27" in t for t, _ in sink.spoken))

            # Idempotenza suffisso "(dati parziali)" sul titolo di realm_controls
            scr2 = ctrl._select_active_screen(ctrl._last_snapshot)
            enriched_again = enrich_character_window_realm_intel(scr2, partial_many)
            rc_title = next(z.title for z in enriched_again.zones if z.key == "realm_controls")
            self.assertEqual(rc_title.count("(dati parziali)"), 1)

    def test_auto_load_silent_completion_errors_and_runtime_error(self) -> None:
        reader = _FakeWorldReader(self.intel)
        dlg = _make_char_dialog(10, 100)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg,))
        ctrl, sink = self._make_controller(snap, reader=reader)

        now = [300.0]
        with patch.object(character_realm_flow, "monotonic", side_effect=lambda: now[0]):
            ctrl.poll_once()
            rc_idx = next(i for i, z in enumerate(ctrl._select_active_screen(ctrl._last_snapshot).zones) if z.key == "realm_controls")
            ctrl._set_cursor("character_window", rc_idx, 0)
            now[0] = 300.5
            with patch.object(character_realm_flow, "Thread") as mock_thread:
                mock_thread.return_value.start.side_effect = RuntimeError("no threads")
                sink.spoken.clear()
                ctrl.poll_once()
                self.assertEqual(sink.spoken, [])
                self.assertTrue(ctrl._realm_session.auto_triggered)
                self.assertFalse(ctrl._realm_session.auto_silent)

        # Auto-load silenzioso fallito -> nessun errore vocale
        ctrl2, sink2 = self._make_controller(snap, reader=reader)
        now2 = [400.0]
        with patch.object(character_realm_flow, "monotonic", side_effect=lambda: now2[0]):
            ctrl2.poll_once()
            ctrl2._realm_session.auto_triggered = True
            ctrl2._realm_session.auto_silent = True
            ctrl2._realm_session.job = Future()
            ctrl2._realm_session.job.set_exception(RuntimeError("boom"))
            sink2.spoken.clear()
            ctrl2.poll_once()
            self.assertEqual(sink2.spoken, [])
            self.assertIsNone(ctrl2._realm_session.intel)

        # Auto-load silenzioso valido con utente già su realm_controls -> annuncio discreto con partial e limit
        many = tuple(
            RealmBorderEntry(100 + i, f"V{i}", f"k_v{i}", f"T{i}", (f"c_x{i}",), (f"X{i}",))
            for i in range(26)
        )
        ctrl3, sink3 = self._make_controller(snap, reader=reader)
        with patch.object(character_realm_flow, "monotonic", return_value=500.0):
            ctrl3.poll_once()
            rc_idx3 = next(i for i, z in enumerate(ctrl3._select_active_screen(ctrl3._last_snapshot).zones) if z.key == "realm_controls")
            ctrl3._set_cursor("character_window", rc_idx3, 0)
            ctrl3._realm_session.auto_triggered = True
            ctrl3._realm_session.auto_silent = True
            ctrl3._realm_session.job = Future()
            ctrl3._realm_session.job.set_result(((1, 200, 300, 1), CharacterRealmIntel(10, many, (), partial=True), 530.0))
            sink3.spoken.clear()
            ctrl3.poll_once()
            self.assertTrue(
                any("Dati parziali. Confini pronti: 26 vicini" in t and "25 di 26" in t for t, _ in sink3.spoken)
            )

    def test_persistent_cursor_realignment_on_shrink_and_reopen(self) -> None:
        reader = _FakeWorldReader(self.intel)
        dlg = _make_char_dialog(10, 100)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg,))
        ctrl, _ = self._make_controller(snap, reader=reader)
        ctrl.poll_once()

        # Simula cursore grezzo su confine indice 2 quando realm_controls torna a 1 sola voce (riapertura o scadenza)
        rc_idx = next(i for i, z in enumerate(ctrl._select_active_screen(ctrl._last_snapshot).zones) if z.key == "realm_controls")
        ctrl._cursor_by_screen["character_window"] = (rc_idx, 2)
        maybe_enrich_character_snapshot(ctrl, snap)
        self.assertEqual(ctrl._cursor_by_screen["character_window"], (rc_idx, 0))

    def test_remap_cursor_when_active_wars_disappears_lands_on_diplomacy(self) -> None:
        reader = _FakeWorldReader(self.intel)
        dlg_war = _make_char_dialog(10, 100, with_war=True)
        snap_war = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg_war,))
        ctrl, _ = self._make_controller(snap_war, reader=reader)
        ctrl.poll_once()
        war_idx = next(i for i, z in enumerate(ctrl._select_active_screen(ctrl._last_snapshot).zones) if z.key == "active_wars")
        ctrl._set_cursor("character_window", war_idx, 0)

        # Ultima guerra termina -> active_wars sparisce -> cursore atterra su diplomacy (mai realm_controls)
        dlg_peace = _make_char_dialog(10, 100, with_war=False)
        ctrl._provider.snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg_peace,))
        ctrl.poll_once()
        scr_after = ctrl._select_active_screen(ctrl._last_snapshot)
        z_idx, i_idx = ctrl._get_cursor(scr_after)
        self.assertEqual(scr_after.zones[z_idx].key, "diplomacy")
        self.assertEqual(i_idx, 0)

    def test_compact_and_expanded_active_wars_classification(self) -> None:
        cp = "/middle/character_window/main_content"
        # Vista compatta con doppio /diplomacy_items/ e CPdxGuiContainer[0], warscore in raw_nodes, suffisso araldico
        compact_nodes = (
            _raw(1, "character_name", f"{cp}/character_info/character_name", "Duca Carlo", kind=WidgetKind.LABEL, interactive=False, y=20.0),
            _raw(2, "family_button", f"{cp}/tabs/family_button", "Famiglia", kind=WidgetKind.TAB, selected=True, y=300.0),
            _raw(
                3,
                "",
                f"{cp}/realm_info/diplomacy_items/diplomacy/CPdxGuiPushButton",
                "Diplomazia, +2",
                y=200.0,
            ),
            _raw(
                4,
                "coa_realm_small",
                f"{cp}/realm_info/diplomacy_items/diplomacy/diplomacy_items/CPdxGuiContainer[0]/CPdxGuiButtonGroup",
                "",
                kind=WidgetKind.BUTTON_GROUP,
                point=ScreenPoint(220, 240),
                static_tooltip="Sta attaccando Edward di Warmia. La Guerra è iniziata\n12 aprile 1067. Stemma: d'oro alla croce rossa",
                y=240.0,
            ),
            _raw(
                5,
                "warscore",
                f"{cp}/realm_info/diplomacy_items/diplomacy/diplomacy_items/CPdxGuiContainer[0]/warscore",
                "+42%",
                kind=WidgetKind.LABEL,
                interactive=False,
                y=245.0,
            ),
            _raw(
                6,
                "coa_realm_small",
                f"{cp}/realm_info/diplomacy_items/diplomacy/diplomacy_items/CPdxGuiContainer[1]/CPdxGuiButtonGroup",
                "",
                kind=WidgetKind.BUTTON_GROUP,
                point=ScreenPoint(260, 240),
                static_tooltip="Stemma: d'azzurro al leone d'argento",
                y=240.0,
            ),
            _raw(
                7,
                "warscore",
                f"{cp}/realm_info/diplomacy_items/diplomacy/diplomacy_items/CPdxGuiContainer[1]/warscore",
                "-15%",
                kind=WidgetKind.LABEL,
                interactive=False,
                y=245.0,
            ),
            _raw(
                10,
                "coa_realm_small",
                f"{cp}/realm_info/diplomacy_items/diplomacy/diplomacy_items/CPdxGuiContainer[2]/CPdxGuiButtonGroup",
                "",
                kind=WidgetKind.BUTTON_GROUP,
                point=ScreenPoint(300, 240),
                static_tooltip="Edward di Warmia",
                y=240.0,
            ),
            _raw(
                11,
                "warscore",
                f"{cp}/realm_info/diplomacy_items/diplomacy/diplomacy_items/CPdxGuiContainer[2]/warscore",
                "0%",
                kind=WidgetKind.LABEL,
                interactive=False,
                y=245.0,
            ),
            # Tratto non diplomatico con "Crociata" e tooltip di opinione "in guerra" -> mai in active_wars
            _raw(
                8,
                "trait_icon",
                f"{cp}/character_info/name_and_traits/trait_icon",
                "Crociata",
                static_tooltip="In guerra contro gli infedeli",
                y=50.0,
            ),
            _raw(9, "button_close", f"{cp}/button_close", "Chiudi", y=10.0),
        )
        # Passa nodi grezzi direttamente a classify_containers() come a runtime (senza doppia aggregation) (B5-01)
        scr_c = classify_containers((RawContainer(50, "middle", "character_window", compact_nodes),), include_labels=False)[0][0]
        by_c = {z.key: z for z in scr_c.zones}
        self.assertIn("active_wars", by_c)
        self.assertEqual([z.key for z in scr_c.zones].index("active_wars"), [z.key for z in scr_c.zones].index("diplomacy") - 1)
        self.assertEqual(len(by_c["active_wars"].items), 3)
        w0, w1, w2 = by_c["active_wars"].items
        self.assertEqual(w0.client_point, ScreenPoint(220, 240))
        self.assertIn("Edward di Warmia", w0.label)
        self.assertIn("La Guerra è iniziata", w0.label)
        self.assertIn("punteggio +42%", w0.label)
        self.assertNotIn("Stemma:", w0.label)
        self.assertNotIn("12 aprile 1067", w0.label)
        self.assertEqual(w1.label, "Guerra in corso, punteggio -15%")
        self.assertEqual(w2.label, "Guerra: Edward di Warmia, punteggio 0%")
        self.assertEqual(by_c["diplomacy"].title, "Diplomazia e Alleanze")
        self.assertTrue(all("warscore" not in it.name for it in by_c["active_wars"].items))

        # Vista espansa senza [k]: guerre reali (inclusa Confederazione e finally/personally) separate da tregua/alleanza/allied
        expanded_nodes = (
            _raw(1, "character_name", f"{cp}/character_info/character_name", "Re Marco", kind=WidgetKind.LABEL, interactive=False, y=20.0),
            _raw(2, "family_button", f"{cp}/tabs/family_button", "Famiglia", kind=WidgetKind.TAB, selected=True, y=300.0),
            _raw(
                3,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Trade War between the Baltic Confederation and the Hansa +18%",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking finally personally, War Started",
                y=210.0,
            ),
            _raw(
                4,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Allied to Duke (100%)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Allied to Duke Henry",
                y=230.0,
            ),
            _raw(
                5,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Truce (100%)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Truce signed after Guerra di Pisa, won by Re Marco",
                y=250.0,
            ),
            _raw(
                6,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Alleanza (100%)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Alleanza difensiva",
                y=270.0,
            ),
            # Struggle con percentuale senza segno -> NON deve entrare in active_wars (B-01)
            _raw(
                8,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Iberian Struggle, Current Phase: Opportunity (75%)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Involved in Iberian Struggle\nCurrent Phase: Opportunity (75%)",
                y=290.0,
            ),
            # Guerra con percentuale descrittiva e score iniziale 0% (ordine reale vista espansa: warscore, GetInfo) (B2-01)
            _raw(
                9,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "0%, Attacking King X (100% control)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King X, War Started",
                y=310.0,
            ),
            # Guerra con percentuale descrittiva e score finale 0% (B-02)
            _raw(
                10,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Attacking Queen Y (100% control), 0%",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking Queen Y, War Started",
                y=330.0,
            ),
            # Score iniziale 0% + percentuale firmata interna (B3-01)
            _raw(
                11,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "0%, Attacking King Y (+25% advantage)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King Y, War Started",
                y=350.0,
            ),
            # Stessa percentuale 0% sia come score iniziale sia nel testo descrittivo (B3-02)
            _raw(
                12,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "0%, Attacking King W (0% attrition)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King W, War Started",
                y=370.0,
            ),
            # Nessuno score isolato ma percentuale inline tra parentesi (B3-03)
            _raw(
                13,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Attacking King Z (100% control)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King Z, War Started",
                y=390.0,
            ),
            # Token finale 0% prevale su percentuale firmata interna (B4-01)
            _raw(
                16,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Attacking King Y (+25% advantage), 0%",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King Y, War Started",
                y=400.0,
            ),
            # Rimozione ancorata allo span del punteggio finale senza amputare percentuale uguale nella descrizione (B4-02)
            _raw(
                17,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Attacking King A (25% control), 25%",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King A, War Started",
                y=402.0,
            ),
            _raw(
                18,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Attacking King B (+25% advantage), +25%",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King B, War Started",
                y=404.0,
            ),
            # Modificatore firmato tra parentesi senza warscore autonomo (B6-01)
            _raw(
                19,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Attacking King Q (+25% advantage)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Attacking King Q, War Started",
                y=406.0,
            ),
            # Riga non di guerra con modificatore firmato tra parentesi -> resta in diplomacy (B6-01)
            _raw(
                20,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Member of the Trade League (+15% trade)",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Member of the Trade League",
                y=408.0,
            ),
            # Falsi positivi "Crusader" e "at Warwick" -> devono restare in diplomacy (B3-04)
            _raw(
                14,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Allied to King Baldwin of Crusader Syria",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Allied to King Baldwin of Crusader Syria",
                y=410.0,
            ),
            _raw(
                15,
                "",
                f"{cp}/diplomacy_expanded/diplomacy_items/CPdxGuiVBoxLayout/CPdxGuiButtonGroup",
                "Allied to Duke of Warmia",
                kind=WidgetKind.BUTTON_GROUP,
                static_tooltip="Stationed at Warwick",
                y=430.0,
            ),
            _raw(7, "button_close", f"{cp}/button_close", "Chiudi", y=10.0),
        )
        scr_e = classify_containers((RawContainer(51, "middle", "character_window", expanded_nodes),), include_labels=False)[0][0]
        by_e = {z.key: z for z in scr_e.zones}
        self.assertEqual(len(by_e["active_wars"].items), 10)
        self.assertIn("Baltic Confederation", by_e["active_wars"].items[0].label)
        king_x_lbl = by_e["active_wars"].items[1].label
        self.assertIn("100% control", king_x_lbl)
        self.assertTrue(king_x_lbl.endswith(", punteggio 0%"))
        queen_y_lbl = by_e["active_wars"].items[2].label
        self.assertIn("100% control", queen_y_lbl)
        self.assertTrue(queen_y_lbl.endswith(", punteggio 0%"))
        king_y_lbl = by_e["active_wars"].items[3].label
        self.assertIn("+25% advantage", king_y_lbl)
        self.assertTrue(king_y_lbl.endswith(", punteggio 0%"))
        king_w_lbl = by_e["active_wars"].items[4].label
        self.assertIn("0% attrition", king_w_lbl)
        self.assertTrue(king_w_lbl.endswith(", punteggio 0%"))
        king_z_lbl = by_e["active_wars"].items[5].label
        self.assertIn("100% control", king_z_lbl)
        self.assertNotIn("punteggio 100%", king_z_lbl)
        king_y2_lbl = by_e["active_wars"].items[6].label
        self.assertIn("(+25% advantage)", king_y2_lbl)
        self.assertTrue(king_y2_lbl.endswith(", punteggio 0%"))
        king_a_lbl = by_e["active_wars"].items[7].label
        self.assertIn("(25% control)", king_a_lbl)
        self.assertTrue(king_a_lbl.endswith(", punteggio 25%"))
        king_b_lbl = by_e["active_wars"].items[8].label
        self.assertIn("(+25% advantage)", king_b_lbl)
        self.assertTrue(king_b_lbl.endswith(", punteggio +25%"))
        king_q_lbl = by_e["active_wars"].items[9].label
        self.assertIn("(+25% advantage)", king_q_lbl)
        self.assertNotIn("punteggio +25%", king_q_lbl)
        self.assertEqual(len(by_e["diplomacy"].items), 7)

    def test_war_overview_window_for_third_party_war(self) -> None:
        wp = "/middle/war_overview_window"
        war_nodes = (
            _raw(1, "attacker_warscore", f"{wp}/main_content/warscore/attacker_warscore", "+33%", kind=WidgetKind.LABEL, interactive=False, y=50.0),
            _raw(2, "button_close", f"{wp}/button_close", "Chiudi", y=10.0),
            _raw(3, "", f"{wp}/main_content/attackers/CGuiPortraitButton", "Duca Terzo", kind=WidgetKind.PORTRAIT, y=200.0),
        )
        scr_w = classify_containers((RawContainer(60, "middle", "war_overview_window", war_nodes),), include_labels=False)[0][0]
        keys = [z.key for z in scr_w.zones]
        self.assertIn("main", keys)
        self.assertIn("participants", keys)
        main_z = next(z for z in scr_w.zones if z.key == "main")
        self.assertTrue(any(w.name == "military_war_summary_card" for w in main_z.items))

    def test_control_alt_number_zone_jumps_and_guards(self) -> None:
        dlg = _make_char_dialog(10, 100, with_war=True)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(dlg,))
        ctrl, sink = self._make_controller(snap, reader=_FakeWorldReader(self.intel))
        ctrl.poll_once()

        # Salto valido alla zona 3 (active_wars)
        sink.spoken.clear()
        self.assertTrue(ctrl.dispatch_action("jump_zone:2"))
        self.assertTrue(any("Zona 3 di " in t and "Guerre e Conflitti in Corso" in t for t, _ in sink.spoken))
        scr = ctrl._select_active_screen(ctrl._last_snapshot)
        self.assertEqual(ctrl._get_cursor(scr), (2, 0))

        # Salto out-of-range (zona 10 su finestra con meno zone) -> boundary e cursore invariato
        sink.spoken.clear()
        self.assertTrue(ctrl.dispatch_action("jump_zone:9"))
        self.assertTrue(any("Zona 10 non disponibile" in t for t, _ in sink.spoken))
        self.assertEqual(ctrl._get_cursor(scr), (2, 0))

        # Entity focus attivo: out-of-range lo preserva, in-range lo chiude e salta alla zona base
        ctrl._entity_focus_group_key = "char:21"
        ctrl._entity_focus_screen_key = "character_window"
        self.assertTrue(ctrl.dispatch_action("jump_zone:9"))
        self.assertEqual(ctrl._entity_focus_group_key, "char:21")
        self.assertTrue(ctrl.dispatch_action("jump_zone:0"))
        self.assertEqual(ctrl._entity_focus_group_key, "")
        self.assertEqual(ctrl._get_cursor(scr), (0, 0))

        # editing_mode blocca jump_zone
        ctrl._editing_mode = True
        sink.spoken.clear()
        self.assertTrue(ctrl.dispatch_action("jump_zone:1"))
        self.assertTrue(any("campo testo" in t.lower() or "modifica" in t.lower() for t, _ in sink.spoken))
        ctrl._editing_mode = False

        # map_explorer_active avvisa di uscire con Alt+Q / Alt+Backspace
        ctrl._map_explorer_active = True
        sink.spoken.clear()
        self.assertTrue(ctrl.dispatch_action("jump_zone:1"))
        self.assertTrue(any("Esploratore Mappa" in t for t, _ in sink.spoken))
        ctrl._map_explorer_active = False

        # help_overlay intercetta jump_zone
        ctrl._toggle_context_help()
        sink.spoken.clear()
        self.assertTrue(ctrl.dispatch_action("jump_zone:1"))
        self.assertTrue(any("Guida comandi aperta" in t for t, _ in sink.spoken))
        ctrl._help_session.close()

        # Mappa libera (nessuno screen attivo) -> passthrough False
        ctrl_map, _ = self._make_controller(UISnapshot(ProviderStatus.READY, pid=1, screens=()))
        ctrl_map.poll_once()
        self.assertFalse(ctrl_map.dispatch_action("jump_zone:0"))


if __name__ == "__main__":
    unittest.main()
