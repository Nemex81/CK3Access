from __future__ import annotations

import pathlib
import sys
import unittest

_ADDON_APPMODULES = (
    pathlib.Path(__file__).resolve().parents[1] / "addon" / "appModules"
)
if str(_ADDON_APPMODULES) not in sys.path:
    sys.path.insert(0, str(_ADDON_APPMODULES))

from ck3_core.controller import AccessibilityController  # noqa: E402
from ck3_core.help_catalog import build_context_help_entries  # noqa: E402
from ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from ck3_core.opening_summary import (  # noqa: E402
    MAIN_GAMEPLAY_SCREEN_KEYS,
    build_opening_summary,
)
from ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from ck3_core.window_catalog import EVENT_SCREEN_KEYS  # noqa: E402


class _FakeSpeechSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []

    def speak(self, text: str, *, interrupt: bool = False, **kwargs) -> None:
        self.speeches.append((text, interrupt))

    def braille(self, text: str) -> None:
        pass

    def tone(self, *args, **kwargs) -> None:
        pass


class _FakeExecutor:
    def __getattr__(self, name: str):
        return lambda *a, **kw: True


class _FakeProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self._snap = snap

    def read_snapshot(self, **kwargs) -> UISnapshot:
        return self._snap

    def last_raw_containers(self) -> tuple:
        return ()

    def read_active_shortcuts(self) -> tuple:
        return ()


def _w(
    wid: int,
    label: str,
    *,
    kind: WidgetKind = WidgetKind.BUTTON,
    secondary_text: str = "",
    selected: bool = False,
    edit_is_password: bool = False,
    progress_val: float | None = None,
    progress_min: float = 0.0,
    progress_max: float = 100.0,
) -> WidgetNode:
    return WidgetNode(
        widget_id=wid,
        name=f"w_{wid}",
        class_name="CButton",
        kind=kind,
        label=label,
        client_point=ScreenPoint(10.0, 10.0),
        secondary_text=secondary_text,
        selected=selected,
        edit_is_password=edit_is_password,
        progress_val=progress_val,
        progress_min=progress_min,
        progress_max=progress_max,
    )


class TestS51OpeningSummaryAndHelp(unittest.TestCase):
    def test_main_gameplay_screen_keys_include_events_and_core_windows(self) -> None:
        self.assertTrue(set(EVENT_SCREEN_KEYS).issubset(MAIN_GAMEPLAY_SCREEN_KEYS))
        for key in (
            "war_overview_window",
            "siege_window",
            "combat_window",
            "military_view",
            "my_realm_window",
            "council_window",
            "court_window",
            "decisions_view",
            "intrigue_window",
            "factions_window",
        ):
            self.assertIn(key, MAIN_GAMEPLAY_SCREEN_KEYS)

    def test_existing_summary_strips_title_prefix_and_compacts_without_ellipsis(self) -> None:
        scr = ScreenDialog(
            dialog_id=1,
            screen_key="trade_window",
            title="Commercio",
            is_modal=True,
            zones=(),
            summary_text="Commercio; Rotte commerciali attive 4",
        )
        self.assertEqual(build_opening_summary(scr), "Rotte commerciali attive 4")

        scr2 = ScreenDialog(
            dialog_id=2,
            screen_key="build_queue_window",
            title="Coda Costruzioni",
            is_modal=True,
            zones=(),
            summary_text="Coda Costruzioni: 2 attive, 1 in coda",
        )
        self.assertEqual(build_opening_summary(scr2), "2 attive, 1 in coda")

        long_text = " ".join(f"elemento{i}" for i in range(40))
        scr_long = ScreenDialog(
            dialog_id=3,
            screen_key="council_window",
            title="Consiglio",
            is_modal=True,
            zones=(),
            summary_text=long_text,
        )
        out = build_opening_summary(scr_long)
        self.assertLessEqual(len(out), 160)
        self.assertNotIn("...", out)

    def test_redundant_summary_falls_back_to_priorities_and_skips_sensitive_widgets(self) -> None:
        scr = ScreenDialog(
            dialog_id=10,
            screen_key="siege_window",
            title="Assedio",
            is_modal=True,
            zones=(
                ScreenZone(
                    key="tabs",
                    title="Schede",
                    items=(_w(1, "Riepilogo", kind=WidgetKind.TAB, selected=True),),
                ),
                ScreenZone(
                    key="main",
                    title="Dettagli Assedio",
                    items=(
                        _w(2, "segreto123", kind=WidgetKind.LABEL, edit_is_password=True),
                        _w(3, "999/999", kind=WidgetKind.EDIT),
                        _w(4, "Volume 80%", kind=WidgetKind.SLIDER, progress_val=80.0),
                        _w(5, "Invalido", kind=WidgetKind.LABEL, progress_val=float("nan")),
                        _w(9, "InfMax", kind=WidgetKind.LABEL, progress_val=50.0, progress_min=0.0, progress_max=float("inf")),
                        _w(6, "RangeZero", kind=WidgetKind.LABEL, progress_val=10.0, progress_min=5.0, progress_max=5.0),
                        _w(7, "Progresso assedio", kind=WidgetKind.LABEL, progress_val=65.0),
                        _w(8, "Guarnigione 450/500"),
                    ),
                ),
            ),
            summary_text="Assedio",
        )
        out = build_opening_summary(scr)
        self.assertIn("Progresso assedio 65%", out)
        self.assertIn("Riepilogo", out)
        self.assertIn("Guarnigione 450/500", out)
        self.assertNotIn("segreto123", out)
        self.assertNotIn("999/999", out)
        self.assertNotIn("Volume 80%", out)
        self.assertNotIn("InfMax", out)

    def test_synthetic_index_not_counted_as_numeric_fact(self) -> None:
        scr = ScreenDialog(
            dialog_id=11,
            screen_key="my_realm_window",
            title="Il Mio Reame",
            is_modal=True,
            zones=(
                ScreenZone(
                    key="laws",
                    title="Leggi",
                    items=(_w(101, "Legge del reame 1"),),
                ),
            ),
            summary_text="",
        )
        self.assertEqual(build_opening_summary(scr), "")

    def test_non_gameplay_screen_with_empty_summary_returns_empty(self) -> None:
        scr = ScreenDialog(
            dialog_id=12,
            screen_key="settings_window",
            title="Impostazioni",
            is_modal=True,
            zones=(
                ScreenZone(
                    key="main",
                    title="Opzioni",
                    items=(_w(201, "Audio 80%"), _w(202, "Video 60%")),
                ),
            ),
            summary_text="",
        )
        self.assertEqual(build_opening_summary(scr), "")

    def test_zone_count_fallback_excludes_service_zones(self) -> None:
        scr = ScreenDialog(
            dialog_id=13,
            screen_key="court_window",
            title="Corte",
            is_modal=True,
            zones=(
                ScreenZone(
                    key="window_actions",
                    title="Azioni finestra",
                    items=(_w(301, "Chiudi"), _w(302, "Aiuto")),
                ),
                ScreenZone(
                    key="courtiers",
                    title="Cortigiani",
                    items=(_w(303, "Marco"), _w(304, "Elena"), _w(305, "Luca")),
                ),
            ),
            summary_text="",
        )
        self.assertEqual(build_opening_summary(scr), "Cortigiani 3")

    def test_controller_sync_and_deferred_opening_summary_and_load_screen_silence(self) -> None:
        sink = _FakeSpeechSink()

        # load_screen resta silenzioso su summary
        load_scr = ScreenDialog(
            dialog_id=20,
            screen_key="load_screen",
            title="Caricamento",
            is_modal=True,
            zones=(),
            summary_text="100%",
        )
        load_snap = UISnapshot(
            status=ProviderStatus.READY,
            screens=(load_scr,),
        )
        ctrl = AccessibilityController(
            provider=_FakeProvider(load_snap),
            executor=_FakeExecutor(),
            speech=SpeechPipeline(sink),
        )
        ctrl._announce_screen_with_current(load_snap, load_scr)
        self.assertEqual(build_opening_summary(load_scr), "")
        self.assertEqual(sink.speeches[-1][0], "Caricamento")

        # Ramo sincrono (item non differibile): include il riassunto generato
        sink.speeches.clear()
        war_scr = ScreenDialog(
            dialog_id=21,
            screen_key="war_overview_window",
            title="Panoramica Guerra",
            is_modal=True,
            zones=(
                ScreenZone(
                    key="status",
                    title="Stato",
                    items=(
                        _w(401, "Punteggio di guerra", kind=WidgetKind.LABEL, progress_val=42.0),
                        _w(402, "Offri Pace"),
                    ),
                ),
            ),
            summary_text="",
        )
        war_snap = UISnapshot(
            status=ProviderStatus.READY,
            screens=(war_scr,),
        )
        ctrl._announce_screen_with_current(war_snap, war_scr)
        spoken = " ".join(t for t, _ in sink.speeches)
        self.assertIn("Panoramica Guerra", spoken)
        self.assertIn("Punteggio di guerra 42%", spoken)

    def test_help_catalog_three_fixes(self) -> None:
        mil_scr = ScreenDialog(
            dialog_id=28,
            screen_key="military_view",
            title="Militare",
            is_modal=True,
            zones=(),
        )
        _, mil_entries = build_context_help_entries(mil_scr)
        mil_entry = [e for e in mil_entries if "Alt più 1..4" in e.keys][0]
        self.assertNotIn("Control più 1..4", mil_entry.description)

        court_scr = ScreenDialog(
            dialog_id=29,
            screen_key="court_window",
            title="Corte",
            is_modal=True,
            zones=(),
        )
        _, court_entries = build_context_help_entries(court_scr)
        court_entry = [e for e in court_entries if "Alt più 1..3" in e.keys][0]
        self.assertIn("Cortigiani, Prigionieri", court_entry.description)
        self.assertNotIn("I Tuoi Cortigiani", court_entry.description)

        scr = ScreenDialog(
            dialog_id=30,
            screen_key="character_window",
            title="Personaggio",
            is_modal=True,
            zones=(),
        )
        _, entries = build_context_help_entries(scr, map_explorer_active=True)
        pg_entry = [e for e in entries if "Pagina Giù" in e.keys][0]
        self.assertIn("scorrono anche la scheda attiva", pg_entry.description)


if __name__ == "__main__":
    unittest.main()
