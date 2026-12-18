# -*- coding: UTF-8 -*-
"""Adversarial regression tests for v0.6.0: semantic NPC/option labels, bookmarks bio, encyclopedia & auto-hover cache."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import threading
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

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
from appModules.ck3_core.speech_pipeline import (  # noqa: E402
    SpeechPipeline,
    format_widget_announcement,
)
from appModules.ck3_core.text_cleaner import (  # noqa: E402
    needs_tooltip_enrichment,
    strip_synthetic_index,
    summarize_tooltip_for_item,
)
import appModules.ck3_platform.action_executor as action_executor_mod  # noqa: E402
from appModules.ck3_platform.action_executor import Win32ActionExecutor  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend, _write_cpdxarray, _write_msvc_std_str  # noqa: E402


class DeferredHoverExecutor(FakeExecutor):
    """FakeExecutor capturing hover callbacks to simulate slow or rapid-scroll async completion."""

    def __init__(self) -> None:
        super().__init__()
        self.pending_callbacks: list[tuple[int, object, object]] = []
        self.hover_modes: list[bool] = []

    def hover_for_tooltip(self, widget: WidgetNode, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        self.hovers.append(widget.widget_id)
        self.hover_modes.append(fast_mode)
        self.pending_callbacks.append((widget.widget_id, tooltip_reader_fn, on_result_cb))
        return True

    def flush_one(self, index: int = -1, text_override: str | None = None) -> None:
        _, reader_fn, cb = self.pending_callbacks.pop(index)
        val = text_override if text_override is not None else reader_fn()
        cb(val)


class TestV060SemanticLabelsAndAutoHover(unittest.TestCase):
    def test_strip_synthetic_index_and_tooltip_summarizer(self) -> None:
        self.assertEqual(
            strip_synthetic_index("Tratto personalità 1 (virtù), premi Diviso per dettagli"),
            "Tratto personalità (virtù)",
        )
        self.assertEqual(strip_synthetic_index("Magnús: Tratto 2 (peccato)"), "Magnús: Tratto (peccato)")
        self.assertEqual(strip_synthetic_index("Incarico Medico di Corte 1"), "Incarico Medico di Corte")
        self.assertEqual(strip_synthetic_index("Titolo posseduto 3"), "Titolo posseduto")
        self.assertEqual(strip_synthetic_index("Rivendicazione 2"), "Rivendicazione")
        self.assertEqual(strip_synthetic_index("Contromisura intrigo 1"), "Contromisura intrigo")
        self.assertEqual(strip_synthetic_index("Controllo automazione esercito 2"), "Controllo automazione esercito")
        self.assertEqual(strip_synthetic_index("Traccia potenziamento livello 2"), "Traccia potenziamento")
        self.assertEqual(strip_synthetic_index("Distretto Regolare 1 (non operativo)"), "Distretto Regolare (non operativo)")
        # Real game numbers must NEVER be stripped
        self.assertEqual(strip_synthetic_index("Velocità 3"), "Velocità 3")
        self.assertEqual(strip_synthetic_index("Suggerimenti: 6"), "Suggerimenti: 6")
        self.assertEqual(strip_synthetic_index("Conte Gundakar di Innsbruck, 28"), "Conte Gundakar di Innsbruck, 28")

        self.assertTrue(needs_tooltip_enrichment("Ritratto: Familiare", kind_value="portrait"))
        self.assertTrue(needs_tooltip_enrichment("Incarico Medico di Corte 1", kind_value="button"))
        self.assertTrue(needs_tooltip_enrichment("Magnús: Tratto 1", name="trait_icon", kind_value="button"))
        self.assertFalse(needs_tooltip_enrichment("Chiudi", name="button_close", kind_value="button"))
        self.assertFalse(needs_tooltip_enrichment("Ritratto: Familiare", kind_value="label", interactive=False))
        self.assertFalse(
            needs_tooltip_enrichment("Posizione di Corte: Medico di Corte, Hrafna-Flóki Þyli", kind_value="portrait")
        )

        merged, concise = summarize_tooltip_for_item(
            "Ritratto: Erede (opinione +15)",
            "Ragnarr Hæsteinnsson, Età 2. Tuo Figlio ed Erede, Opinione +15. Fai clic per visualizzare. Fai clic con il pulsante destro per interagire.",
        )
        self.assertEqual(concise, "Ragnarr Hæsteinnsson, Età 2. Tuo Figlio ed Erede, Opinione +15")
        self.assertEqual(merged, "Erede: Ragnarr Hæsteinnsson, Età 2. Tuo Figlio ed Erede, Opinione +15")

        # Disabled buttons must never announce "selezionato"
        disabled_next = WidgetNode(
            1, "button_next", "CPdxGuiPushButton", WidgetKind.BUTTON, "Successivo", enabled=False, selected=True
        )
        self.assertEqual(format_widget_announcement(disabled_next), "Successivo, non disponibile")

    def test_court_positions_filled_and_vacant_cards_with_tasks(self) -> None:
        base = "/windows_layer/court_window/CPdxGuiWidget/court_positions/scrollbox/court_position_items/CPdxGuiWidget"
        nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Corte", interactive=False),
            # Filled position: Medico di Corte -> Hrafna-Flóki Þyli + Buono + oro 0.25/mese + +15
            RawNode(10, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(2750, 500), sort_y=400, sort_x=2700, path=f"{base}/portrait_button"),
            RawNode(11, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Medico di Corte", interactive=False, sort_y=410, sort_x=2900, path=f"{base}/vbox/CPdxGuiTextbox"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Hrafna-Flóki Þyli", interactive=False, sort_y=440, sort_x=2900, path=f"{base}/vbox/CPdxGuiTextbox"),
            RawNode(13, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Buono", interactive=False, sort_y=470, sort_x=2900, path=f"{base}/vbox/aptitude"),
            RawNode(14, "", "CPdxGuiTextbox", WidgetKind.LABEL, "oro 0.25/mese", interactive=False, sort_y=495, sort_x=2900, path=f"{base}/vbox/salary"),
            RawNode(15, "portrait_opinion_small", "CPdxGuiTextbox", WidgetKind.LABEL, "+15", interactive=False, sort_y=520, sort_x=2760, path=f"{base}/vbox/portrait_opinion_small"),
            RawNode(16, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(2950, 560), sort_y=550, sort_x=2950, path=f"{base}/vbox/task_items/btn1"),
            RawNode(17, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(3000, 560), sort_y=550, sort_x=3000, path=f"{base}/vbox/task_items/btn2"),
            # Vacant position: shadow portrait + clickable appoint button + position name + task
            RawNode(20, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(2750, 760), sort_y=660, sort_x=2700, path=f"{base}/portrait_button"),
            RawNode(21, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", width=336, height=440, client_point=ScreenPoint(2750, 760), sort_y=660, sort_x=2700, path=f"{base}/CPdxGuiPushButton"),
            RawNode(22, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Guardia del Corpo", interactive=False, sort_y=670, sort_x=2900, path=f"{base}/vbox/CPdxGuiTextbox"),
            RawNode(23, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(2950, 810), sort_y=800, sort_x=2950, path=f"{base}/vbox/task_items/btn1"),
            RawNode(99, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(3700, 140)),
        )
        screens, _, _ = classify_containers([RawContainer(1, "windows_layer", "court_window", nodes)], include_labels=True)
        scr = screens[0]
        main_lbls = [it.label for it in scr.zones[0].items]

        self.assertIn(
            "Posizione di Corte: Medico di Corte, Hrafna-Flóki Þyli, Buono, oro 0.25/mese, opinione +15",
            main_lbls,
        )
        self.assertIn("Incarico Medico di Corte 1", main_lbls)
        self.assertIn("Incarico Medico di Corte 2", main_lbls)
        self.assertIn("Posizione di Corte vacante: Guardia del Corpo, assegna personaggio", main_lbls)
        self.assertIn("Incarico Guardia del Corpo 1", main_lbls)
        # Shadow vacant portrait & duplicate fragments must not clutter Zona 1
        self.assertNotIn("Hrafna-Flóki Þyli", main_lbls)
        self.assertNotIn("+15", main_lbls)
        self.assertNotIn("Guardia del Corpo", main_lbls)

    def test_frontend_bookmarks_selected_bio_and_c06_update(self) -> None:
        base_sel = "/frontend/frontend_bookmarks/selected_character_info"
        bm_nodes = (
            RawNode(1, "bookmarks_button", "CPdxGuiButtonBase", WidgetKind.BUTTON, "867: L'Ira degli Uomini del Nord", client_point=ScreenPoint(200, 100), sort_y=100, sort_x=200),
            RawNode(2, "bookmark_character_selection_button", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Conte Hæsteinn, Hæsteining", selected=True, client_point=ScreenPoint(700, 420), sort_y=420, sort_x=700, path="/frontend/frontend_bookmarks/map_characters/bookmark_character_selection_button"),
            RawNode(3, "bookmark_character_selection_button", "CPdxGuiButtonGroup", WidgetKind.BUTTON_GROUP, "Ivar il Senz'Ossa, Ívaring", client_point=ScreenPoint(900, 320), sort_y=320, sort_x=900, path="/frontend/frontend_bookmarks/map_characters/bookmark_character_selection_button"),
            RawNode(4, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", client_point=ScreenPoint(3400, 500), sort_y=480, sort_x=3400, path=f"{base_sel}/bm_portrait"),
            RawNode(5, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Conte Hæsteinn di Montaigu, 52", interactive=False, path=f"{base_sel}/character_name"),
            RawNode(6, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Conte di Montaigu, Feudale", interactive=False, path=f"{base_sel}/subheading"),
            RawNode(7, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Cultura: Norrena", interactive=False, path=f"{base_sel}/culture"),
            RawNode(8, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Fede: Ásatrú non riformato", interactive=False, path=f"{base_sel}/religion"),
            RawNode(9, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Difficoltà: Facile", interactive=False, path=f"{base_sel}/difficulty"),
            RawNode(10, "character_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Un celebre incursore vichingo pronto a conquistare qualsiasi regno.", interactive=False, path=f"{base_sel}/character_text_scroll/character_text"),
            RawNode(11, "start_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Avvia Partita", client_point=ScreenPoint(3500, 1950), sort_y=1950, sort_x=3500),
        )
        screens, _, _ = classify_containers([RawContainer(10, "frontend", "frontend_bookmarks", bm_nodes)], include_labels=False)
        scr = screens[0]
        by_zone = {z.key: z for z in scr.zones}
        self.assertEqual([z.key for z in scr.zones], ["epochs_and_bookmarks", "characters", "actions"])
        char_zone = by_zone["characters"]
        self.assertEqual(char_zone.items[0].name, "selected_character_bio_card")
        self.assertIn("Conte Hæsteinn di Montaigu, 52", char_zone.items[0].label)
        self.assertIn("Cultura: Norrena", char_zone.items[0].label)
        self.assertIn("Un celebre incursore vichingo pronto a conquistare qualsiasi regno", char_zone.items[0].label)
        self.assertTrue(any(it.selected and "Hæsteinn" in it.label for it in char_zone.items))
        self.assertIn("Un celebre incursore vichingo", scr.summary_text)
        # Actions must stay clean without anonymous generic portraits
        self.assertEqual([it.label for it in by_zone["actions"].items], ["Avvia Partita"])

    def test_encyclopedia_exposes_entries_categories_and_history_buttons(self) -> None:
        base = "/top/jomini_encyclopedia/main"
        nodes = (
            RawNode(1, "header_text", "CPdxGuiTextbox", WidgetKind.LABEL, "Enciclopedia", interactive=False, path="/top/jomini_encyclopedia/header/header_text"),
            RawNode(2, "select_page", "CPdxGuiPushButton", WidgetKind.TAB, "Tutti", selected=False, client_point=ScreenPoint(1200, 400), sort_y=400, sort_x=1200, path=f"{base}/select_page"),
            RawNode(3, "select_page", "CPdxGuiPushButton", WidgetKind.TAB, "Governi", selected=True, client_point=ScreenPoint(1200, 460), sort_y=460, sort_x=1200, path=f"{base}/entries/select_page"),
            RawNode(4, "search_input", "CPdxGuiEditbox", WidgetKind.EDIT, "Casella di testo", client_point=ScreenPoint(1800, 360), sort_y=360, sort_x=1800, path=f"{base}/current/search_controls/search_input"),
            RawNode(5, "search_for_input", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cerca", client_point=ScreenPoint(2100, 360), sort_y=360, sort_x=2100, path=f"{base}/current/search_controls/search_for_input"),
            RawNode(6, "reset_input", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(2200, 360), sort_y=360, sort_x=2200, path=f"{base}/current/search_controls/reset_input"),
            RawNode(7, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", client_point=ScreenPoint(2250, 360), sort_y=360, sort_x=2250, path=f"{base}/current/search_controls/CPdxGuiPushButton"),
            RawNode(8, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", enabled=False, client_point=ScreenPoint(2300, 360), sort_y=360, sort_x=2300, path=f"{base}/current/search_controls/CPdxGuiPushButton"),
            RawNode(20, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Feudale", interactive=False, scrollable=True, sort_y=500, sort_x=1800, path=f"{base}/current/scrollbox/entries/vbox/title"),
            RawNode(21, "body", "CPdxGuiTextbox", WidgetKind.LABEL, "I governanti feudali riscuotono tasse e leve tramite contratti vassallatici.", interactive=False, scrollable=True, sort_y=540, sort_x=1800, path=f"{base}/current/scrollbox/entries/vbox/body"),
            RawNode(22, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Clan", interactive=False, scrollable=True, sort_y=700, sort_x=1800, path=f"{base}/current/scrollbox/entries/vbox/title"),
            RawNode(23, "body", "CPdxGuiTextbox", WidgetKind.LABEL, "I clan si basano sull'Armonia della Casata e sugli Esattori.", interactive=False, scrollable=True, sort_y=740, sort_x=1800, path=f"{base}/current/scrollbox/entries/vbox/body"),
            RawNode(30, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(2700, 260), sort_y=260, sort_x=2700, path="/top/jomini_encyclopedia/header/button_close"),
        )
        screens, _, _ = classify_containers([RawContainer(50, "top", "jomini_encyclopedia", nodes)], include_labels=False)
        scr = screens[0]
        self.assertEqual([z.key for z in scr.zones], ["entries", "categories", "search_and_filters", "window_actions"])
        self.assertEqual(
            [it.label for it in scr.zones[0].items],
            [
                "Feudale: I governanti feudali riscuotono tasse e leve tramite contratti vassallatici.",
                "Clan: I clan si basano sull'Armonia della Casata e sugli Esattori.",
            ],
        )
        self.assertEqual([it.label for it in scr.zones[1].items], ["Tutti", "Governi"])
        self.assertTrue(scr.zones[1].items[1].selected)
        search_lbls = [it.label for it in scr.zones[2].items]
        self.assertIn("Azzera ricerca", search_lbls)
        self.assertIn("Pagina precedente cronologia", search_lbls)
        self.assertIn("Pagina successiva cronologia", search_lbls)
        self.assertIn("Feudale: I governanti feudali", scr.summary_text)

    def test_controller_autohover_cache_fast_scroll_cancellation_and_invalidation(self) -> None:
        w_fam1 = WidgetNode(
            101, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Ritratto: Familiare", client_point=ScreenPoint(200, 400)
        )
        w_trait1 = WidgetNode(
            102,
            "trait_icon",
            "CPdxGuiIcon",
            WidgetKind.BUTTON,
            "Tratto personalità 1 (virtù), premi Diviso per dettagli",
            client_point=ScreenPoint(260, 400),
            path="/middle/character_window/personality_traits/virtue_trait/trait_icon",
        )
        w_close = WidgetNode(103, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(580, 60))

        scr_char1 = ScreenDialog(
            10,
            "character_window",
            "Conte Hæsteinn",
            False,
            (ScreenZone("relations", "Famiglia e Tratti", (w_fam1, w_trait1, w_close)),),
        )
        prov = FakeProvider(UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(scr_char1,)))
        prov.tooltip = "Ragnarr Hæsteinnsson, Età 2. Tuo Figlio ed Erede. Fai clic per visualizzare"
        exe = DeferredHoverExecutor()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))

        # 1. Opening screen triggers auto-hover on first generic item (w_fam1)
        ctrl.poll_once()
        self.assertEqual(exe.hovers, [101])
        exe.flush_one()
        self.assertTrue(any("Ragnarr Hæsteinnsson, Età 2. Tuo Figlio ed Erede" in m and not intr for m, intr in sink.speeches))

        # 2. Rapid navigation (v0.7.0 Deferred First-Speak): at t=0ms on w_trait1, no generic speech yet;
        # moving immediately onto close BEFORE hover returns -> stale callback ignored!
        sink.speeches.clear()
        tones_before = len(sink.tones)
        ctrl.dispatch_action("next_item")
        self.assertGreater(len(sink.tones), tones_before)
        self.assertEqual(sink.speeches, [])
        self.assertEqual(exe.hovers, [101, 102])
        prov.tooltip = "Impavido. Marziale +2"
        ctrl.dispatch_action("next_item")  # Moves onto "Chiudi" (no hover needed)
        sink.speeches.clear()
        exe.flush_one()  # Delayed callback for trait1 arrives after user already left it -> MUST NOT SPEAK
        self.assertEqual(sink.speeches, [])

        # 3. Return back to w_fam1 -> instant 0ms cached NPC name+description, NO new hover executed!
        sink.speeches.clear()
        exe.hovers.clear()
        ctrl.dispatch_action("first_item")
        self.assertEqual(exe.hovers, [])
        self.assertIn("Familiare: Ragnarr Hæsteinnsson, Età 2. Tuo Figlio ed Erede", sink.speeches[-1][0])

        # 4. Switching character inside character_window clears cache deterministically
        scr_char2 = ScreenDialog(
            10,
            "character_window",
            "Contessa Vigdis",
            False,
            (ScreenZone("relations", "Famiglia e Tratti", (w_fam1, w_trait1, w_close)),),
        )
        prov.snapshot = UISnapshot(ProviderStatus.READY, 1, 3840, 2160, 2.0, screens=(scr_char2,))
        prov.tooltip = "Eysteinn Hæsteinnsson, Età 0. Figlio"
        sink.speeches.clear()
        ctrl.poll_once()
        self.assertEqual(exe.hovers, [101])
        exe.flush_one()
        self.assertTrue(any("Eysteinn Hæsteinnsson" in m for m, _ in sink.speeches))

    def test_win32_executor_ignores_stale_tooltip_and_cancels_on_bump(self) -> None:
        class _DummyPoint:
            def __init__(self, x: int = 0, y: int = 0) -> None:
                self.x = x
                self.y = y

        class _DummyU32:
            def IsWindow(self, hwnd) -> int: return 0
            def GetSystemMetrics(self, idx) -> int: return 1920 if idx in (0, 78) else 1080
            def SetCursorPos(self, x, y) -> int: return 1
            def SendInput(self, n, arr, sz) -> int: return 1
            def PostMessageW(self, *a) -> int: return 1
            def ClientToScreen(self, hwnd, pt) -> int: return 0

        orig_u32 = action_executor_mod._U32
        action_executor_mod._U32 = _DummyU32()
        try:
            exe = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=False)
            reads = iter(["Vecchio Tooltip", "Vecchio Tooltip", "Nuovo NPC: Contessa Vigdis"])
            out: list[str] = []
            w1 = WidgetNode(501, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Coniuge", client_point=ScreenPoint(100, 200))
            ok = exe.hover_for_tooltip(w1, lambda: next(reads, "Nuovo NPC: Contessa Vigdis"), out.append)
            self.assertTrue(ok)
            self.assertEqual(out, ["Nuovo NPC: Contessa Vigdis"])

            # Async cancellation via click/scroll bump drops pending hover callback
            got_stale: list[str] = []
            done = threading.Event()
            w2 = WidgetNode(502, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Erede", client_point=ScreenPoint(200, 200))
            exe_async = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=True)
            exe_async.hover_for_tooltip(w2, lambda: "Tooltip ritardato", lambda txt: (got_stale.append(txt), done.set()))
            exe_async.click_widget(WidgetNode(503, "btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Azione", client_point=ScreenPoint(300, 300)))
            done.wait(timeout=0.35)
            self.assertEqual(got_stale, [])
        finally:
            action_executor_mod._U32 = orig_u32

    def test_pdxgui_reader_selected_bookmark_char_and_disabled_not_selected(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        base = 0x140000000
        be = FakeMemoryBackend(exe_base=base)

        hdr = bytearray(0x1000)
        hdr[0:2] = b"MZ"
        e_lfanew = 0x100
        struct.pack_into("<I", hdr, 0x3C, e_lfanew)
        hdr[e_lfanew : e_lfanew + 4] = b"PE\x00\x00"
        ts = int(schema["pe_metadata"]["time_date_stamp"], 16)
        sz_img = int(schema["pe_metadata"]["size_of_image"], 16)
        struct.pack_into("<I", hdr, e_lfanew + 8, ts)
        struct.pack_into("<I", hdr, e_lfanew + 4 + 20 + 56, sz_img)
        be.write_at(base, bytes(hdr))

        vts = {k: base + int(v, 16) for k, v in schema["vtable_rvas"].items()}

        def make_gfx(gframe: int) -> int:
            gptr = be.alloc(0x140)
            be.write_u32(gptr, 0x11C, gframe)
            return gptr

        def make_w(
            cls_name: str,
            name: str,
            *,
            flags: int = 0x00,
            x: float = 0.0,
            y: float = 0.0,
            w: float = 120.0,
            h: float = 50.0,
            scale: float = 1.0,
            text: str | None = None,
            gfx_frame: int | None = None,
            children: list[int] | None = None,
        ) -> int:
            sz = 0x490 if cls_name in ("CPdxGuiTextbox", "CPdxGuiEditbox") else 0x240
            wptr = be.alloc(sz)
            be.write_u64(wptr, 0, vts[cls_name])
            be._mem[wptr][0xD0] = flags
            if gfx_frame is not None:
                be.write_u64(wptr, 0xC8, make_gfx(gfx_frame))
            be.write_f32(wptr, 0x110, scale)
            be.write_f32(wptr, 0x120, x)
            be.write_f32(wptr, 0x124, y)
            be.write_f32(wptr, 0x128, w)
            be.write_f32(wptr, 0x12C, h)
            _write_msvc_std_str(be, wptr, 0x1B8, name)
            if text is not None:
                _write_msvc_std_str(be, wptr, 0x450, text)
            if children is not None:
                _write_cpdxarray(be, wptr, 0xF0, children)
            return wptr

        # 1) Selected bookmark character with alwaystransparent=yes (0x20) and no explicit name inside map_characters
        bm_name = make_w("CPdxGuiTextbox", "", text="Conte Hæsteinn")
        bm_sel_grp = make_w("CPdxGuiButtonGroup", "", flags=0x20, x=200, y=300, w=200, h=90, children=[bm_name])
        map_chars = make_w("CPdxGuiWidget", "map_characters", w=1200, h=900, children=[bm_sel_grp])
        bm_root = make_w("CPdxGuiWidget", "frontend_bookmarks", w=1920, h=1080, children=[map_chars])

        # 2) Disabled pushButton with gframe=4 MUST NOT set selected=True; select_page MUST be WidgetKind.TAB
        next_btn = make_w(
            "CPdxGuiPushButton",
            "button_next",
            flags=0x06,
            x=100,
            y=100,
            w=60,
            h=40,
            gfx_frame=4,
            children=[make_w("CPdxGuiTextbox", "", text="Successivo")],
        )
        cat_tab = make_w(
            "CPdxGuiPushButton",
            "select_page",
            flags=0x00,
            x=200,
            y=200,
            w=175,
            h=35,
            gfx_frame=4,
            children=[make_w("CPdxGuiTextbox", "", text="Governi")],
        )
        encyc_root = make_w("CPdxGuiWidget", "jomini_encyclopedia", w=1920, h=1080, children=[next_btn, cat_tab])

        front_layer = make_w("CPdxGuiWidget", "frontend", children=[bm_root])
        top_layer = make_w("CPdxGuiWidget", "top", children=[encyc_root])
        main_root = make_w("CPdxGuiWidget", "_root_", scale=2.0, w=1920, h=1080, children=[top_layer, front_layer])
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

        encyc_scr = snap.find_screen("jomini_encyclopedia")
        bm_scr = snap.find_screen("frontend_bookmarks")
        self.assertIsNotNone(encyc_scr)
        self.assertIsNotNone(bm_scr)

        cat_item = next(it for it in encyc_scr.all_items if it.name == "select_page")
        self.assertEqual(cat_item.kind, WidgetKind.TAB)
        self.assertTrue(cat_item.selected)

        next_item = next(it for it in encyc_scr.all_items if it.name == "button_next")
        self.assertFalse(next_item.enabled)
        self.assertFalse(next_item.selected)

        sel_char = next(it for it in bm_scr.all_items if it.name == "bookmark_character_selection_button")
        self.assertEqual(sel_char.label, "Conte Hæsteinn")
        self.assertTrue(sel_char.selected)


if __name__ == "__main__":
    unittest.main()
