# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.5: AST-pure bilingual IT/EN localization for CK3 Next Gen exclusive strings."""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

TESTS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_ROOT.parent
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.coa_catalog import format_coa_heraldic_description  # noqa: E402
from appModules.ck3_core.help_catalog import (  # noqa: E402
    HelpOverlaySession,
    build_context_help_entries,
    build_global_help_categories,
    format_global_help_structured,
    format_global_help_summary,
)
from appModules.ck3_core.i18n import (  # noqa: E402
    CATALOG_EN,
    CATALOG_IT,
    get_language,
    is_english,
    localize_addon_utterance,
    localize_hud_or_banner_text,
    localize_screen_dialog,
    t,
    tr,
    use_language,
)
from appModules.ck3_core.models import ScreenDialog, ScreenZone, WidgetKind, WidgetNode  # noqa: E402
from appModules.ck3_core.speech_pipeline import (  # noqa: E402
    SpeechPipeline,
    format_disabled_activation_feedback,
    format_slider_boundary_text,
    format_slider_value_text,
    format_widget_announcement,
)

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")


class _FakeSink:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.spoken.append((text, interrupt))

    def tone(self, hz: float, duration_ms: int, volume: int = 30) -> None:
        self.tones.append((hz, duration_ms, volume))


class TestS105BilingualI18n(unittest.TestCase):
    def test_catalog_key_and_placeholder_parity(self) -> None:
        self.assertEqual(get_language(), "it")
        self.assertFalse(is_english())
        self.assertEqual(set(CATALOG_IT.keys()), set(CATALOG_EN.keys()))
        for key in CATALOG_IT:
            val_it = CATALOG_IT[key]
            val_en = CATALOG_EN[key]
            self.assertTrue(val_it.strip(), f"Empty IT string for {key}")
            self.assertTrue(val_en.strip(), f"Empty EN string for {key}")
            self.assertEqual(
                set(_PLACEHOLDER_RE.findall(val_it)),
                set(_PLACEHOLDER_RE.findall(val_en)),
                f"Placeholder mismatch for {key}",
            )
        # Missing key falls back cleanly without raising
        self.assertEqual(t("nonexistent.key"), "nonexistent.key")
        self.assertEqual(tr("Ciao", "Hello", lang="en"), "Hello")
        self.assertEqual(tr("Ciao", "Hello", lang="it"), "Ciao")

    def test_speech_pipeline_bilingual_and_post_localization_dedupe(self) -> None:
        w = WidgetNode(
            widget_id=101,
            name="button_checkbox",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.TOGGLE,
            label="Opzione Pace",
            enabled=False,
            selected=True,
            shortcut_hint="Alt più P",
            path="/exclusive_options/button_checkbox",
        )
        sl = WidgetNode(
            widget_id=102,
            name="scrollbar_rotation",
            class_name="CPdxGuiScrollbar",
            kind=WidgetKind.SLIDER,
            label="Rotazione",
            progress_val=90.0,
            progress_min=0.0,
            progress_max=360.0,
        )
        with use_language("it"):
            self.assertIn("casella, attivato", format_widget_announcement(w, index=0, total=3))
            self.assertIn("Già selezionato", format_disabled_activation_feedback(w, "Opzione Pace"))
            self.assertIn("90 gradi su 360", format_slider_value_text(sl))
            self.assertEqual(format_slider_boundary_text(sl, is_min=True), "minimo 0 gradi")

        with use_language("en"):
            ann = format_widget_announcement(w, index=0, total=3)
            self.assertIn("Opzione Pace", ann)  # CK3 text untouched
            self.assertIn("checkbox, checked", ann)
            self.assertIn("1 of 3", ann)
            self.assertIn("Already selected, Opzione Pace", format_disabled_activation_feedback(w, "Opzione Pace"))
            self.assertIn("90 degrees of 360", format_slider_value_text(sl))
            self.assertEqual(format_slider_boundary_text(sl, is_min=True), "minimum 0 degrees")
            self.assertEqual(format_slider_boundary_text(sl, is_min=False), "maximum 360 degrees")

            # Dedupe runs AFTER localization so IT input and identical EN input coalesce cleanly
            now = [1000]
            sink = _FakeSink()
            pipe = SpeechPipeline(sink=sink, clock_ms=lambda: now[0])
            pipe.say("Nessuna finestra aperta, tasti mappa attivi.")
            now[0] += 10
            pipe.say("No window open, map keys active.")
            self.assertEqual(len(sink.spoken), 1)
            self.assertEqual(sink.spoken[0][0], "No window open, map keys active.")
            now[0] += 100
            pipe.say("Accessibilità CK3 sospesa")
            pipe.say("Etichette informative incluse")
            self.assertEqual(sink.spoken[-2][0], "CK3 accessibility suspended")
            self.assertEqual(sink.spoken[-1][0], "Informational labels included")

    def test_screen_dialog_localization_preserves_ck3_game_text(self) -> None:
        dlg = ScreenDialog(
            dialog_id=1,
            screen_key="domicile_window",
            title="Domicilio",
            is_modal=False,
            narrative_texts=("Il tuo campo è pronto presso Cagliari.",),
            zones=(
                ScreenZone(
                    key="main",
                    title="Edifici e Slot Domicilio",
                    items=(
                        WidgetNode(
                            widget_id=1,
                            name="building_banner",
                            class_name="CPdxGuiPushButton",
                            kind=WidgetKind.BUTTON,
                            label="Padiglione, Livello 1",
                        ),
                        WidgetNode(
                            widget_id=2,
                            name="",
                            class_name="CPdxGuiTextbox",
                            kind=WidgetKind.LABEL,
                            label="Guardia Cagliaritano",
                            interactive=False,
                        ),
                        WidgetNode(
                            widget_id=3,
                            name="",
                            class_name="CPdxGuiTextbox",
                            kind=WidgetKind.LABEL,
                            label="Chiudi",
                            interactive=False,
                        ),
                        WidgetNode(
                            widget_id=4,
                            name="building_slot_empty",
                            class_name="CPdxGuiPushButton",
                            kind=WidgetKind.BUTTON,
                            label="Slot edificio vuoto 2 (disponibile)",
                        ),
                        WidgetNode(
                            widget_id=5,
                            name="close_window",
                            class_name="CPdxGuiPushButton",
                            kind=WidgetKind.BUTTON,
                            label="Chiudi",
                        ),
                        WidgetNode(
                            widget_id=6,
                            name="custom_mod_btn",
                            class_name="CPdxGuiPushButton",
                            kind=WidgetKind.BUTTON,
                            label="Nuova Partita",
                        ),
                    ),
                ),
            ),
        )
        with use_language("en"):
            loc = localize_screen_dialog(dlg)
            self.assertEqual(loc.title, "Domicile")
            self.assertEqual(loc.zones[0].title, "Domicile Buildings and Slots")
            self.assertEqual(loc.narrative_texts, ("Il tuo campo è pronto presso Cagliari.",))
            labels = [it.label for it in loc.zones[0].items]
            self.assertEqual(labels[0], "Padiglione, Livello 1")
            self.assertEqual(labels[1], "Guardia Cagliaritano")
            self.assertEqual(labels[2], "Chiudi")  # non-interactive label preserved
            self.assertEqual(labels[3], "Empty building slot 2 (available)")
            self.assertEqual(labels[4], "Close")  # interactive fallback button translated
            self.assertEqual(labels[5], "Nuova Partita")  # unknown CK3 widget name preserved
            self.assertEqual(
                localize_hud_or_banner_text("Oro 150, Fama 20, Dominio 4/6, In pausa, Sovrano Barisone, Competitività commerciale 12"),
                "Gold 150, Renown 20, Domain 4/6, Paused, Ruler Barisone, Trade competitiveness 12",
            )
            self.assertEqual(localize_addon_utterance("Testo libero CK3"), "Testo libero CK3")

    def test_help_catalog_and_coa_bilingual_output(self) -> None:
        scr = ScreenDialog(dialog_id=1, screen_key="intrigue_window", title="Intrigue", is_modal=False)
        with use_language("en"):
            cats = build_global_help_categories()
            self.assertEqual(len(cats), 6)
            for cat in cats:
                self.assertIn(cat.title, (
                    "Screen, Zone and Text Navigation",
                    "Tooltips, Details and Quick Navigator",
                    "Map, Geographic Atlas and Camera",
                    "Tactical War, Armies and Map Radar",
                    "HUD, Message History and Game Windows",
                    "Help, Diagnostics and Service",
                ))
            from appModules.ck3_core.i18n import localize_key_combo
            self.assertEqual(localize_key_combo("Finestra Home e Fine"), "Finestra Home and End")
            self.assertIn("CK3 Next Gen Commands", format_global_help_summary(cats))
            structured = format_global_help_structured(cats, addon_version="1.9.3")
            self.assertIn("Quick Command Guide", structured)
            ctx_title, entries = build_context_help_entries(scr)
            self.assertEqual(ctx_title, "Contextual Help: Intrigue")
            self.assertTrue(any("plus" in e.keys.lower() or "arrow" in e.keys.lower() for e in entries))
            sess = HelpOverlaySession()
            opened, msg = sess.toggle_catalog(cats)
            self.assertTrue(opened)
            self.assertIn("Command Catalog", msg)
            self.assertEqual(sess.close(), "Command catalog closed.")

            coa = format_coa_heraldic_description(
                "pattern_solid.dds",
                ("red", "white"),
                sub_count=6,
                sub_descriptions=("A", "B", "C", "D"),
            )
            self.assertTrue(coa.startswith("Coat of arms:"))
            self.assertIn("quartered in 6 sections", coa)
            self.assertIn("and 1 more section", coa)

        with use_language("it"):
            self.assertTrue(format_coa_heraldic_description("pattern_solid.dds", ("red",)).startswith("Stemma:"))


if __name__ == "__main__":
    unittest.main()
