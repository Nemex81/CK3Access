# -*- coding: UTF-8 -*-
"""Comprehensive Lotto 4 tests: Unified Notifications/Progress Center, Reactive Advice IT, Live Noise Filter, Ruler Designer, and CoA Designer."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
TESTS_ROOT = Path(__file__).resolve().parent
SNAP_DIR_PID4004 = (
    REPO_ROOT
    / "docs"
    / "report"
    / "allegati"
    / "live_snapshots"
    / "sessioni"
    / "sessione_20261207_010718_v1.7.0_pid4004"
)
for p in (ADDON_ROOT, TESTS_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from appModules.ck3_core.coa_catalog import (  # noqa: E402
    COA_LAYOUTS_IT,
    COA_PALETTE_COLORS_IT,
    COA_PATTERNS_IT,
    describe_bgra_color_it,
    format_coa_emblem_texture,
    format_coa_layout,
    format_coa_palette_color,
    format_coa_pattern,
)
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import _WINDOW_FAMILY_TIPS  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    UISnapshot,
    WidgetKind,
)
from appModules.ck3_core.notifications_catalog import (  # noqa: E402
    FeedEntry,
    REACTIVE_ADVICE_LABELS_IT,
    extract_hud_notification_buckets,
    format_alert_key_label,
)
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline, format_widget_announcement  # noqa: E402
from appModules.ck3_core.text_cleaner import resolve_fallback_label  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from test_v150_native_engine_and_schema_verifier import _build_v150_ram_rig  # noqa: E402
from appModules.ck3_core.system_and_notifications_classifier import build_message_feed_dialog  # noqa: E402
from appModules.ck3_core.tactical_map import CombatSnapshot, SiegeSnapshot, TacticalWorldSnapshot  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class _FakeClock:
    def __init__(self, start_ms: int = 1000) -> None:
        self.now_ms = start_ms

    def __call__(self) -> int:
        return self.now_ms


class _FakeWorldReader:
    def __init__(self, tac: TacticalWorldSnapshot) -> None:
        self.tac = tac
        self.tac_calls = 0

    def read_tactical_world(self) -> TacticalWorldSnapshot:
        self.tac_calls += 1
        return self.tac


def _parse_hex_or_int(val: object, default: int = 0) -> int:
    if val is None or val == "":
        return default
    if isinstance(val, str):
        return int(val, 0)
    return int(val)


def _load_snapshot_containers(filename: str) -> tuple[RawContainer, ...]:
    data = json.loads((SNAP_DIR_PID4004 / filename).read_text(encoding="utf-8"))
    out: list[RawContainer] = []
    kind_map = {k.name: k for k in WidgetKind}
    for c in data.get("raw_containers", []):
        nodes: list[RawNode] = []
        for n in c.get("nodes", []):
            pt = n.get("point")
            cpt = ScreenPoint(float(pt[0]), float(pt[1])) if isinstance(pt, (list, tuple)) and len(pt) == 2 else None
            k_raw = str(n.get("kind", "BUTTON"))
            kind = kind_map.get(k_raw.upper(), WidgetKind.BUTTON)
            nodes.append(
                RawNode(
                    widget_id=_parse_hex_or_int(n.get("widget_id", n.get("id")), 0),
                    name=str(n.get("name", "") or ""),
                    class_name=str(n.get("class_name", n.get("class", "")) or ""),
                    kind=kind,
                    label=str(n.get("label", "") or ""),
                    enabled=bool(n.get("enabled", True)),
                    selected=bool(n.get("selected", False)),
                    interactive=bool(n.get("interactive", False)),
                    has_tooltip=bool(n.get("has_tooltip", False)),
                    client_point=cpt,
                    path=str(n.get("path", "") or ""),
                )
            )
        layer_nm = str(c.get("layer_name") or c.get("layer") or "")
        root_nm = str(c.get("root_name") or c.get("root") or "")
        cid = _parse_hex_or_int(c.get("container_id", c.get("id")), 1)
        out.append(RawContainer(cid, layer_nm, root_nm, tuple(nodes)))
    return tuple(out)


class TestLotto4UnifiedNotificationsAndRulerDesigner(unittest.TestCase):
    def test_pilastro1_026_no_decorative_banners_reactive_advice_and_progress_counter(self) -> None:
        raws = _load_snapshot_containers("026_013212_mappa_hud.json")
        buckets = extract_hud_notification_buckets(raws)
        # No coa_shadow / coa_overlay / coa_topframe leaks in banners or progress
        all_labels = [w.label for w in buckets.banner_nodes + buckets.progress_items]
        self.assertFalse(any(lbl == "Banner attivo" for lbl in all_labels), all_labels)
        all_names = {w.name for w in buckets.banner_nodes + buckets.progress_items}
        self.assertFalse(all_names & {"coa_shadow", "coa_overlay", "coa_topframe"})
        # Real war banner enriched instead of raw "0%" and suggestions unread count recovered from label "4"
        self.assertTrue(any("Guerra attiva (0%)" in w.label for w in buckets.progress_items), all_labels)
        self.assertEqual(buckets.unread_suggestions_count, 4)

        # Reactive advice IT translations (separate from 71 ALERT_TYPE_LABELS_IT)
        self.assertGreaterEqual(len(REACTIVE_ADVICE_LABELS_IT), 67)
        self.assertEqual(
            format_alert_key_label("action_reactive_advice_fabricate_claim"),
            "Consiglio tutorial: fabbricare rivendicazione",
        )
        self.assertEqual(
            format_alert_key_label("action_reactive_advice_future_custom_key"),
            "Consiglio tutorial: future custom key",
        )

    def test_pilastro2_unified_4zone_center_on_demand_tactical_and_live_noise_filter(self) -> None:
        raws = _load_snapshot_containers("026_013212_mappa_hud.json")
        tac = TacticalWorldSnapshot(
            sieges=(SiegeSnapshot(siege_id=1, province_id=10, province_key="b_cagliari", progress_pct=42),),
            combats=(CombatSnapshot(combat_id=2, province_id=11, province_key="b_oristano", attacker_men=1200, defender_men=850),),
        )
        wr = _FakeWorldReader(tac)
        snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=4004,
            viewport_w=1920,
            viewport_h=1080,
            screens=(),
            toast_text="Nuova costruzione avviata",
        )

        class _Prov(FakeProvider):
            def last_raw_containers(self):
                return raws

        prov = _Prov(snap)
        sink = FakeSpeechSink()
        clk = _FakeClock(1000)
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink), clock_ms=clk, world_reader=wr)
        ctrl._live_feed_speech = True
        ctrl._war_alerts_enabled = False  # 026_013212_mappa_hud.json contains an active war banner
        ctrl.poll_once()
        # Zero extra RPM for tactical_world while center is closed!
        self.assertEqual(wr.tac_calls, 0)

        # Open 2-zone Notifications & Chronology Center -> reads tactical_world ONCE on open, not on subsequent poll ticks
        self.assertTrue(ctrl.dispatch_action("open_notifications_category:active_actions"))
        self.assertEqual(wr.tac_calls, 1)
        dlg = ctrl._select_active_screen(snap)
        assert dlg is not None
        self.assertEqual([z.key for z in dlg.zones], ["active_actions"])
        prog_lbls = [it.label for it in dlg.zones[0].items]
        self.assertTrue(any("Decisione disponibile" in lbl for lbl in prog_lbls), prog_lbls)

        # Polling while open does NOT re-call read_tactical_world
        clk.now_ms = 1200
        ctrl.poll_once()
        self.assertEqual(wr.tac_calls, 1)

        # Closing with Escape ("back") clears _feed_tactical_world cache
        ctrl.dispatch_action("back")
        self.assertFalse(ctrl._feed_mode)
        self.assertIsNone(ctrl._feed_tactical_world)
        sink.speeches.clear()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=4004, viewport_w=1920, viewport_h=1080, toast_text="...")
        clk.now_ms = 2000
        ctrl.poll_once()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=4004, viewport_w=1920, viewport_h=1080, toast_text="Alleanza firmata")
        clk.now_ms = 3000
        ctrl.poll_once()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=4004, viewport_w=1920, viewport_h=1080, toast_text="")
        clk.now_ms = 4000
        ctrl.poll_once()
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=4004, viewport_w=1920, viewport_h=1080, toast_text="Alleanza firmata")
        clk.now_ms = 5000
        ctrl.poll_once()
        notifs = [t for t, _ in sink.speeches if t.startswith("Notifica:")]
        self.assertEqual(notifs, ["Notifica: Alleanza firmata"])

        # Burst grouping on 3 simultaneous native feed entries: grouped into one concise summary instead of chatter
        sink.speeches.clear()
        wr.read_native_message_feed_entries = lambda: (
            FeedEntry("Evento minore A", category_key="events"),
            FeedEntry("Evento minore B", category_key="events"),
            FeedEntry("Guerra dichiarata contro Cagliari", category_key="war", group_label="Guerra"),
        )
        clk.now_ms = 25000
        ctrl.poll_once()
        feeds_spoken = [t for t, _ in sink.speeches if t.startswith("Feed:")]
        self.assertEqual(len(feeds_spoken), 1)
        self.assertIn("3 nuovi messaggi", feeds_spoken[0])

        # Clean labels without misleading (apribile) tags in build_message_feed_dialog
        custom_dlg = build_message_feed_dialog(
            (FeedEntry("Messaggio apribile", category_key="war", can_open=True), FeedEntry("Messaggio passivo", category_key="events")),
            "1 Gennaio",
            0,
            toast_history=("Toast esempio",),
        )
        msg_lbls = [it.label for it in custom_dlg.zones[0].items]
        self.assertTrue(any("Nessun avviso o azione urgente attiva" in lbl for lbl in msg_lbls))

    def test_pilastro3_ruler_designer_12_skill_buttons_and_authoritative_133_of_400_points(self) -> None:
        raws = _load_snapshot_containers("013_011222_ruler_designer.json")
        scrs, _, _ = classify_containers(list(raws), include_labels=False)
        rd = next(s for s in scrs if s.screen_key == "ruler_designer")
        zones = {z.key: z for z in rd.zones}
        # Points 133/400 (Risultati: Disponibili) instead of 33/100
        card_lbl = zones["main"].items[0].label
        self.assertIn("Punti personalizzazione: 133/400 (Risultati: Disponibili)", card_lbl)
        self.assertIn("133/400", rd.summary_text)

        # All 12 anonymous skill +/- buttons resolved cleanly without any "Opzione" fallback + full identity/culture/faith/traits/confirm fixes
        skill_lbls = [it.label for it in zones["skills_and_traits"].items]
        for expected in (
            "Cambia tratto di educazione",
            "Aggiungi tratto di personalità",
            "Aggiungi altro tratto",
            "Riduci Diplomazia (5, Scarsa)",
            "Aumenta Diplomazia (5, Scarsa)",
            "Riduci Marzialità (5, Scarsa)",
            "Aumenta Marzialità (5, Scarsa)",
            "Riduci Gestione (5, Scarsa)",
            "Aumenta Gestione (5, Scarsa)",
            "Riduci Intrigo (7, Scarsa)",
            "Aumenta Intrigo (7, Scarsa)",
            "Riduci Erudizione (5, Scarsa)",
            "Aumenta Erudizione (5, Scarsa)",
            "Riduci Maestria (5, Scarsa)",
            "Aumenta Maestria (5, Scarsa)",
        ):
            self.assertIn(expected, skill_lbls)
        main_lbls = [it.label for it in zones["main"].items]
        self.assertTrue(any(lbl.startswith("Cambia Fede o Rito (attuale:") for lbl in main_lbls), main_lbls)
        self.assertTrue(any(lbl.startswith("Cambia Cultura (attuale:") for lbl in main_lbls), main_lbls)
        self.assertIn("Nome del sovrano", main_lbls)
        self.assertIn("Nome casuale (Fede: Calcedonia)", main_lbls)
        self.assertIn("Nome casuale (Cultura: Italiana)", main_lbls)
        self.assertIn("Personalizza Dinastia e Stemma", main_lbls)
        self.assertNotIn("search_and_filters", zones)
        self.assertFalse(any(it.label.startswith("Opzione ") or it.label == "Casella di testo" for z in rd.zones for it in z.items))

        conf_lbls = [it.label for it in zones["confirm_and_save"].items]
        self.assertIn("Conferma", conf_lbls)
        self.assertIn("Salva", conf_lbls)
        self.assertIn("Carica", conf_lbls)
        self.assertIn("Indietro", conf_lbls)

        app_items = zones["appearance_and_dna"].items
        self.assertIn("Randomizza Aspetto", [it.label for it in app_items])
        self.assertIn("Modifica Aspetto", [it.label for it in app_items])
        self.assertFalse(any(it.name == "dice_icon" for it in app_items))
        self.assertIn("Età del sovrano: 25 Anni (Nato: 842 DC)", [it.label for it in app_items])
        scrs_inc, _, _ = classify_containers(list(raws), include_labels=True)
        rd_inc = next(s for s in scrs_inc if s.screen_key == "ruler_designer")
        self.assertFalse(any(it.name in ("points_bar", "points_bar_over_limit") for it in rd_inc.all_items))
        self.assertIn("ruler_designer", _WINDOW_FAMILY_TIPS)
        self.assertIn("save_ruler_window", _WINDOW_FAMILY_TIPS)
        self.assertIn("load_ruler_window", _WINDOW_FAMILY_TIPS)

    def test_pilastro4_coa_designer_40_emblems_pagination_slots_and_4_zones(self) -> None:
        raws_009 = _load_snapshot_containers("009_011053_ruler_designer.json")
        scrs_009, _, _ = classify_containers(list(raws_009), include_labels=False)
        coa = next(s for s in scrs_009 if s.screen_key == "ruler_designer")
        self.assertEqual(coa.title, "Editor Stemma Dinastia")
        self.assertEqual([z.key for z in coa.zones], ["coa_identity_and_actions", "coa_tabs_and_tools", "coa_gallery", "confirm_and_save"])

        id_lbls = [it.label for it in coa.zones[0].items]
        self.assertIn("Nome dinastia casuale", id_lbls)
        self.assertIn("Copia stemma negli appunti", id_lbls)
        self.assertFalse(any("Nome, Motto, valore" in lbl for lbl in id_lbls))

        gal_lbls = [it.label for it in coa.zones[2].items]
        self.assertIn("Pagina emblemi precedente", gal_lbls)
        self.assertIn("Pagina emblemi successiva", gal_lbls)
        self.assertIn("Slot emblema 1", gal_lbls)
        self.assertIn("Slot emblema 2", gal_lbls)
        emblems = [lbl for lbl in gal_lbls if lbl.startswith("Emblema ")]
        self.assertGreaterEqual(len(emblems), 40)
        self.assertIn("Emblema 1 (Astratto)", emblems)
        self.assertFalse(any(lbl == "Stemma" for lbl in gal_lbls))

        # Check also 002 (Sfondo tab) and pattern/layout/color enrichment on synthetic nodes
        raws_002 = _load_snapshot_containers("002_011012_ruler_designer.json")
        scrs_002, _, _ = classify_containers(list(raws_002), include_labels=False)
        coa_002 = next(s for s in scrs_002 if s.screen_key == "ruler_designer")
        self.assertEqual(coa_002.title, "Editor Stemma Dinastia")

        syn_grid = enrich_and_aggregate_nodes(
            (
                RawNode(1, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/ruler_designer/coat_of_arms_page/patterns_scrollbox/CPdxGuiFixedGridBox/CPdxGuiWidget[0]/CPdxGuiPushButton"),
                RawNode(2, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/ruler_designer/coat_of_arms_page/emblem_layouts_scrollbox/CPdxGuiFixedGridBox/CPdxGuiWidget[2]/CPdxGuiPushButton"),
                RawNode(3, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/ruler_designer/coat_of_arms_page/color_selections/color1_selection/CPdxGuiFixedGridBox/CPdxGuiPushButton[4]"),
            )
        )
        self.assertEqual([n.label for n in syn_grid], ["Modello sfondo 1", "Disposizione emblemi 3", "Colore tavolozza 5"])

    def test_pilastro5_ruler_designer_subpanels_family_realm_sliders_and_save_load(self) -> None:
        # 1. Numeric slider announcements (Age 0..120, Weight -100..100, Morph 0..255)
        age_node = RawNode(1, "scrollbar_age", "CPdxGuiScrollBar", WidgetKind.SLIDER, "Età del sovrano: 25 Anni", interactive=True, progress_val=25.0, progress_min=0.0, progress_max=120.0, path="/windows_layer/ruler_designer/main_designer/right_panel/physical/age/scrollbar_age")
        wt_node = RawNode(2, "scrollbar_weight", "CPdxGuiScrollBar", WidgetKind.SLIDER, "Peso corporeo", interactive=True, progress_val=0.0, progress_min=-100.0, progress_max=100.0, path="/windows_layer/ruler_designer/main_designer/right_panel/physical/weight/scrollbar_weight")
        # classify via container so we test speech on real WidgetNode
        scrs_sl, _, _ = classify_containers([RawContainer(20, "windows_layer", "ruler_designer", (age_node, wt_node))], include_labels=False)
        sl_items = {w.name: w for w in scrs_sl[0].all_items}
        self.assertIn("cursore 25 su 120", format_widget_announcement(sl_items["scrollbar_age"]))
        self.assertIn("cursore 0, da -100 a 100", format_widget_announcement(sl_items["scrollbar_weight"]))

        # 2. Landed family (+/- sons/daughters) & realm title buttons & CoA title_detail_input editboxes
        landed_nodes = (
            RawNode(10, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=100, width=80, height=40, interactive=True, path="/windows_layer/ruler_designer/main_designer/left_panel/realm/title_and_government/title/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(11, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=160, width=80, height=40, interactive=True, path="/windows_layer/ruler_designer/main_designer/left_panel/realm/title_and_government/title/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(12, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=200, width=32, height=32, interactive=True, path="/windows_layer/ruler_designer/main_designer/right_panel/family/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/generate_sons_amount/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(13, "sons_value", "CPdxGuiTextbox", WidgetKind.LABEL, "2", sort_x=240, interactive=False, path="/windows_layer/ruler_designer/main_designer/right_panel/family/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/generate_sons_amount/CPdxGuiHBoxLayout/sons_value"),
            RawNode(14, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=280, width=32, height=32, interactive=True, path="/windows_layer/ruler_designer/main_designer/right_panel/family/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/generate_sons_amount/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(15, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=200, width=32, height=32, interactive=True, path="/windows_layer/ruler_designer/main_designer/right_panel/family/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/generate_daughters_amount/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
            RawNode(16, "daughters_value", "CPdxGuiTextbox", WidgetKind.LABEL, "1", sort_x=240, interactive=False, path="/windows_layer/ruler_designer/main_designer/right_panel/family/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/generate_daughters_amount/CPdxGuiHBoxLayout/daughters_value"),
            RawNode(17, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=280, width=32, height=32, interactive=True, path="/windows_layer/ruler_designer/main_designer/right_panel/family/CPdxGuiHBoxLayout/CPdxGuiVBoxLayout/generate_daughters_amount/CPdxGuiHBoxLayout/CPdxGuiPushButton"),
        )
        scrs_land, _, _ = classify_containers([RawContainer(21, "windows_layer", "ruler_designer", landed_nodes)], include_labels=False)
        land_lbls = [w.label for w in scrs_land[0].all_items]
        for exp in (
            "Personalizza Titolo e Stemma Reame",
            "Ripristina Titolo Storico",
            "Riduci figli maschi (2)",
            "Aumenta figli maschi (2)",
            "Riduci figlie femmine (1)",
            "Aumenta figlie femmine (1)",
        ):
            self.assertIn(exp, land_lbls)

        # 3. Faith selection subpanel promoted first & Dynasty/Title CoA editboxes
        faith_open_nodes = (
            RawNode(20, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cristianesimo", interactive=True, selected=True, path="/windows_layer/ruler_designer/main_designer/faith_selection/religion_item/CPdxGuiPushButton"),
            RawNode(21, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cattolicesimo", interactive=True, selected=False, path="/windows_layer/ruler_designer/main_designer/faith_selection/faith_item/CPdxGuiPushButton"),
            RawNode(22, "male", "CPdxGuiPushButton", WidgetKind.BUTTON, "Uomo", interactive=True, path="/windows_layer/ruler_designer/main_designer/left_panel/sex_customization/sex/male"),
        )
        scrs_faith, _, _ = classify_containers([RawContainer(22, "windows_layer", "ruler_designer", faith_open_nodes)], include_labels=False)
        self.assertEqual(scrs_faith[0].zones[0].key, "faith_selection")
        self.assertEqual([w.label for w in scrs_faith[0].zones[0].items], ["Cristianesimo", "Cattolicesimo"])

        # 4. Appearance Customizer view (gene sliders, copy/paste DNA, camera rotate) & Title CoA editboxes
        app_nodes = (
            RawNode(30, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Altezza fronte", interactive=False, path="/windows_layer/ruler_designer/appearance_customizer_view/gene_editor/gene_sliders/gene_entry/CPdxGuiTextbox"),
            RawNode(31, "", "CPdxGuiTextbox", WidgetKind.LABEL, "140", interactive=False, path="/windows_layer/ruler_designer/appearance_customizer_view/gene_editor/gene_sliders/gene_entry/CPdxGuiTextbox"),
            RawNode(32, "scrollbar_morph_gene", "CPdxGuiScrollBar", WidgetKind.SLIDER, "Parametro aspetto", interactive=True, progress_val=140.0, progress_min=0.0, progress_max=255.0, path="/windows_layer/ruler_designer/appearance_customizer_view/gene_editor/gene_sliders/gene_entry/scrollbar_morph_gene"),
            RawNode(33, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=100, interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/main_customizer/copy_paste_dna/CPdxGuiPushButton"),
            RawNode(34, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=160, interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/main_customizer/copy_paste_dna/CPdxGuiPushButton"),
            RawNode(36, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", shortcut_hint="", static_tooltip="Ruotare a sinistra", interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton"),
            RawNode(37, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", shortcut_hint="", static_tooltip="Ruotare a destra", interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton"),
            RawNode(38, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", shortcut_hint="", static_tooltip="Ruotare su", interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton"),
            RawNode(39, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", shortcut_hint="", static_tooltip="Ruotare verso il basso", interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton"),
            RawNode(43, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", shortcut_hint="", static_tooltip="Ruotare visuale", interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/CPdxGuiWidget/CPdxGuiFlowContainer/CPdxGuiPushButton"),
            RawNode(35, "finish_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fine", interactive=True, path="/windows_layer/ruler_designer/appearance_customizer_view/main_customizer/finish_button"),
        )
        scrs_app, _, _ = classify_containers([RawContainer(23, "windows_layer", "ruler_designer", app_nodes)], include_labels=False)
        self.assertEqual(scrs_app[0].title, "Personalizza Aspetto e DNA")
        app_lbls = [w.label for w in scrs_app[0].all_items]
        self.assertIn("Altezza fronte: 140", app_lbls)
        self.assertIn("Copia DNA negli appunti", app_lbls)
        self.assertIn("Incolla DNA dagli appunti", app_lbls)
        self.assertIn("Ruota a sinistra", app_lbls)
        self.assertIn("Ruota a destra", app_lbls)
        self.assertIn("Ruota in alto", app_lbls)
        self.assertIn("Ruota in basso", app_lbls)
        self.assertIn("Ruota visuale 1", app_lbls)
        self.assertEqual(resolve_fallback_label("rd_rotate_left"), "Ruota a sinistra")
        self.assertEqual(resolve_fallback_label("rd_rotate_right"), "Ruota a destra")
        self.assertEqual(resolve_fallback_label("rd_rotate_up"), "Ruota in alto")
        self.assertEqual(resolve_fallback_label("rd_rotate_down"), "Ruota in basso")

        coa_title_nodes = (
            RawNode(40, "", "CPdxGuiEditbox", WidgetKind.EDIT, "Casella di testo", interactive=True, path="/windows_layer/ruler_designer/coat_of_arms_page/title_detail_input/name/CPdxGuiEditbox"),
            RawNode(41, "", "CPdxGuiEditbox", WidgetKind.EDIT, "Casella di testo", interactive=True, path="/windows_layer/ruler_designer/coat_of_arms_page/title_detail_input/adj/CPdxGuiEditbox"),
            RawNode(42, "title_finish_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fine", interactive=True, path="/windows_layer/ruler_designer/coat_of_arms_page/finish_buttons/title_finish_button"),
        )
        scrs_tcoa, _, _ = classify_containers([RawContainer(24, "windows_layer", "ruler_designer", coa_title_nodes)], include_labels=False)
        self.assertEqual(scrs_tcoa[0].title, "Editor Stemma Titolo")
        self.assertEqual([w.label for w in scrs_tcoa[0].zones[0].items], ["Nome del titolo", "Aggettivo del titolo"])

        # 5. save_ruler_window & load_ruler_window dedicated classifiers
        save_nodes = (
            RawNode(50, "save_name", "CPdxGuiEditbox", WidgetKind.EDIT, "", interactive=True, path="/windows_layer/save_ruler_window/save_name"),
            RawNode(51, "save_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Salva", interactive=True, path="/windows_layer/save_ruler_window/save_button"),
        )
        load_nodes = (
            RawNode(60, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Sovrano Sardo", interactive=True, path="/windows_layer/load_ruler_window/list/ruler_item/CPdxGuiPushButton"),
            RawNode(61, "load_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Carica", interactive=True, path="/windows_layer/load_ruler_window/load_button"),
        )
        scrs_slw, _, _ = classify_containers(
            [RawContainer(25, "confirmation", "save_ruler_window", save_nodes), RawContainer(26, "confirmation", "load_ruler_window", load_nodes)],
            include_labels=False,
        )
        by_key = {s.screen_key: s for s in scrs_slw}
        self.assertEqual(by_key["save_ruler_window"].zones[0].items[0].label, "Nome salvataggio sovrano")
        self.assertEqual([z.key for z in by_key["load_ruler_window"].zones], ["saved_rulers", "load_actions"])

    def test_pilastro6_ram_ruler_designer_sex_buttons_and_rotate_shortcuts(self) -> None:
        for female_selected in (True, False):
            _s150, be, vts, _gui_mgr, main_root, mk_w, mk_gfx, _mk_tt, _mk_dh, link, _ev = _build_v150_ram_rig(
                strict_tooltip=False
            )
            toggle_vt = vts["CPdxGuiGfxTypeTogglePushButton"]
            gfx_male = mk_gfx(toggle_vt, toggle_down=0 if female_selected else 1)
            gfx_female = mk_gfx(toggle_vt, toggle_down=1 if female_selected else 0)

            win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
            rd_win = mk_w("CPdxGuiWindow", "ruler_designer", x=0, y=0, w=1920, h=1080)
            app_view = mk_w("CPdxGuiWidget", "appearance_customizer_view", x=20, y=20, w=800, h=900, flags_d0=0x20)

            male_outer = mk_w("CPdxGuiPushButton", "", x=30, y=40, w=140, h=40, flags_d0=0x20)
            male_flow = mk_w("CPdxGuiFlowContainer", "male", x=30, y=40, w=140, h=40, flags_d0=0x20)
            male_inner = mk_w("CPdxGuiPushButton", "", x=30, y=40, w=32, h=32, flags_d0=0x20, gfx_ptr=gfx_male)
            male_txt = mk_w("CPdxGuiTextbox", "", text="Uomo", x=70, y=45, w=80, h=24)
            link(male_flow, [male_inner, male_txt])
            link(male_outer, [male_flow])

            female_outer = mk_w("CPdxGuiPushButton", "", x=180, y=40, w=140, h=40, flags_d0=0x20)
            female_flow = mk_w("CPdxGuiFlowContainer", "female", x=180, y=40, w=140, h=40, flags_d0=0x20)
            female_inner = mk_w("CPdxGuiPushButton", "female", x=180, y=40, w=32, h=32, flags_d0=0x20, gfx_ptr=gfx_female)
            female_txt = mk_w("CPdxGuiTextbox", "", text="Donna", x=220, y=45, w=80, h=24)
            link(female_flow, [female_inner, female_txt])
            link(female_outer, [female_flow])

            rot_btns = [
                mk_w("CPdxGuiPushButton", "", x=40 + idx * 40, y=200, w=32, h=32, sc_name=sc)
                for idx, sc in enumerate(("rd_rotate_left", "rd_rotate_right", "rd_rotate_up", "rd_rotate_down"))
            ]
            link(app_view, [male_outer, female_outer, *rot_btns])
            link(rd_win, [app_view])
            link(win_layer, [rd_win])
            link(main_root, [win_layer])

            prov = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be, hwnd_getter=lambda: 0)
            try:
                prov.read_snapshot(include_map_pins=False)
                rd_c = next(c for c in prov.last_raw_containers() if c.root_name == "ruler_designer")
            finally:
                prov.close()

            sex_nodes = [n for n in rd_c.nodes if n.label in ("Uomo", "Donna")]
            self.assertEqual(len(sex_nodes), 2)
            by_sex = {n.label: n.selected for n in sex_nodes}
            self.assertEqual(by_sex["Uomo"], not female_selected)
            self.assertEqual(by_sex["Donna"], female_selected)
            self.assertFalse(any(n.name == "female" and "/female/female" in n.path.lower() for n in rd_c.nodes))

            rot_lbls = [n.label for n in rd_c.nodes if n.label.startswith("Ruota ")]
            self.assertEqual(rot_lbls, ["Ruota a sinistra", "Ruota a destra", "Ruota in alto", "Ruota in basso"])

        # Fallback has_coa_editor con solo /coat_of_arms_page/ (es. patterns_scrollbox)
        coa_page_only = (
            RawNode(70, "toggle_match_scale", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "Mantieni proporzioni scala", interactive=True, path="/windows_layer/ruler_designer/coat_of_arms_page/patterns_scrollbox/toggle_match_scale"),
            RawNode(71, "title_finish_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fine", interactive=True, path="/windows_layer/ruler_designer/coat_of_arms_page/title_finish_button"),
        )
        scrs_cpage, _, _ = classify_containers([RawContainer(27, "windows_layer", "ruler_designer", coa_page_only)], include_labels=False)
        self.assertEqual(scrs_cpage[0].title, "Editor Stemma Titolo")

        # Controller: bordi e conferma C-06 numerica reale per slider Creatore di Sovrani
        def _mk_slider_snap(weight_val: float, age_val: float) -> UISnapshot:
            nodes = (
                RawNode(
                    80,
                    "scrollbar_weight",
                    "CPdxGuiScrollBar",
                    WidgetKind.SLIDER,
                    "Peso corporeo",
                    interactive=True,
                    progress_val=weight_val,
                    progress_min=-100.0,
                    progress_max=100.0,
                    path="/windows_layer/ruler_designer/main_designer/body_sliders/scrollbar_weight",
                ),
                RawNode(
                    81,
                    "scrollbar_age",
                    "CPdxGuiScrollBar",
                    WidgetKind.SLIDER,
                    f"Età del sovrano: {int(age_val)} Anni",
                    interactive=True,
                    progress_val=age_val,
                    progress_min=0.0,
                    progress_max=120.0,
                    path="/windows_layer/ruler_designer/main_designer/age/scrollbar_age",
                ),
            )
            scrs, _, _ = classify_containers([RawContainer(28, "windows_layer", "ruler_designer", nodes)], include_labels=False)
            return UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=scrs)

        clk = _FakeClock(1000)
        sink = FakeSpeechSink()
        exe = FakeExecutor()
        prov = FakeProvider(_mk_slider_snap(-100.0, 25.0))
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=clk)
        ctrl.poll_once()
        # Focus su Peso corporeo (-100) -> bordo minimo -100
        for _ in range(5):
            _, cur_it, _, _ = ctrl._current_zone_and_item(ctrl._select_active_screen(ctrl._last_snapshot))
            if cur_it is not None and cur_it.name == "scrollbar_weight":
                break
            ctrl.dispatch_action("next_item")
        sink.speeches.clear()
        ctrl.dispatch_action("left_item")
        self.assertEqual(sink.speeches[-1][0], "Peso corporeo, minimo -100")

        # Bordo massimo 100 su scrollbar_weight
        prov.snapshot = _mk_slider_snap(100.0, 25.0)
        ctrl.poll_once()
        sink.speeches.clear()
        ctrl.dispatch_action("right_item")
        self.assertEqual(sink.speeches[-1][0], "Peso corporeo, massimo 100")

        # Conferma C-06 su scrollbar_weight da 0 -> 10 ("10, da -100 a 100", niente "percento")
        prov.snapshot = _mk_slider_snap(0.0, 25.0)
        ctrl.poll_once()
        sink.speeches.clear()
        ctrl.dispatch_action("right_item")
        prov.snapshot = _mk_slider_snap(10.0, 25.0)
        clk.now_ms += 100
        ctrl.poll_once()
        self.assertEqual(sink.speeches[-1][0], "Peso corporeo, 10, da -100 a 100")

        # Conferma C-06 su scrollbar_age da 25 -> 26 ("26 su 120", niente "percento")
        for _ in range(5):
            _, cur_it, _, _ = ctrl._current_zone_and_item(ctrl._select_active_screen(ctrl._last_snapshot))
            if cur_it is not None and cur_it.name == "scrollbar_age":
                break
            ctrl.dispatch_action("next_item")
        sink.speeches.clear()
        ctrl.dispatch_action("right_item")
        prov.snapshot = _mk_slider_snap(10.0, 26.0)
        clk.now_ms += 100
        ctrl.poll_once()
        self.assertIn("26 su 120", sink.speeches[-1][0])
        self.assertNotIn("percento", sink.speeches[-1][0])

    def test_pilastro7_coa_designer_catalog_ram_datacontext_and_detail_mode(self) -> None:
        # 1. Pure catalog coverage (13 palette colors, 42 patterns, 35 layouts, emblem tokens)
        self.assertGreaterEqual(len(COA_PALETTE_COLORS_IT), 13)
        self.assertEqual(len(COA_PATTERNS_IT), 42)
        self.assertEqual(len(COA_LAYOUTS_IT), 35)
        self.assertEqual(format_coa_palette_color("blue_light"), "Azzurro")
        self.assertEqual(describe_bgra_color_it(20, 20, 220), "Rosso")
        self.assertEqual(format_coa_pattern("pattern_quarter.dds"), "Inquartato a 4 quadranti (2 colori)")
        self.assertEqual(format_coa_layout("coa_designer_diagonal_trio"), "3 emblemi in diagonale")
        self.assertEqual(format_coa_layout("coa_designer_layout_18"), "Disposizione 18 (7 emblemi)")
        self.assertEqual(format_coa_layout("coa_designer_layout_19"), "Disposizione 19 (4 emblemi)")
        self.assertEqual(format_coa_layout("coa_designer_layout_21"), "Disposizione 21 (5 emblemi)")
        self.assertEqual(format_coa_layout("coa_designer_layout_25"), "Disposizione 25 (3 emblemi)")
        self.assertEqual(format_coa_layout("coa_designer_layout_27"), "Disposizione 27 (4 emblemi)")
        self.assertEqual(format_coa_emblem_texture("ce__empty_designer.dds"), "Nessun emblema (vuoto)")
        self.assertEqual(format_coa_emblem_texture("ce_lion_rampant.dds"), "Leone rampante")
        self.assertEqual(format_coa_emblem_texture("ce_eagle_double.dds"), "Aquila bicipite")
        self.assertEqual(format_coa_emblem_texture("ce_fleur.dds"), "Giglio araldico")
        self.assertEqual(format_coa_emblem_texture("ce_cross_pattee.dds"), "Croce patente")
        self.assertEqual(format_coa_emblem_texture("ce_kamon_wisteria_01.dds"), "Kamon glicine 1")
        self.assertIn("Sigillo cinese", format_coa_emblem_texture("ce_chinese_seal_yan.dds"))

        # 2. Binary RAM reading of all 5 CoatOfArmsDesigner* DataContexts on PdxGuiMemoryProvider
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        dcs = schema["datacontext_schema"]
        dc_off = dcs["offsets"]
        gdo_vt = dcs["gdo_vtables_rva"]
        ent_off = dcs["entity_offsets"]

        _s150, be, _vts, _gui_mgr, main_root, mk_w, _mgfx, _mk_tt, _mk_dh, link, _ev = _build_v150_ram_rig(
            strict_tooltip=False
        )
        base = be.exe_base
        type_names = (
            "CoatOfArmsDesignerPaletteColor",
            "CoatOfArmsDesignerPattern",
            "CoatOfArmsDesignerEmblemTexture",
            "CoatOfArmsDesignerEmblemLayout",
            "CoatOfArmsDesignerEmblemInstance",
        )

        def pack_s(buf: bytearray, off_s: int, txt: str) -> None:
            raw = txt.encode("utf-8")
            if len(raw) <= 15:
                buf[off_s : off_s + 32] = b"\x00" * 32
                buf[off_s : off_s + len(raw)] = raw
                struct.pack_into("<QQ", buf, off_s + 16, len(raw), 15)
            else:
                ha = be.alloc(len(raw) + 1)
                be._mem[ha][: len(raw)] = raw
                struct.pack_into("<QQQQ", buf, off_s, ha, 0, len(raw), max(31, len(raw)))

        stride = int(dc_off["type_name_stride"], 16)
        arr_a = be.alloc(len(type_names) * stride)
        for i, tn in enumerate(type_names):
            pack_s(be._mem[arr_a], i * stride, tn)
        be.write_at(base + int(dcs["globals_rva"]["g_DataContextTypeNames_arr"], 16), struct.pack("<Q", arr_a))
        be.write_at(base + int(dcs["globals_rva"]["g_DataContextTypeNames_cnt"], 16), struct.pack("<I", len(type_names)))

        tidx = {tn: i for i, tn in enumerate(type_names)}

        def mk_dc_dh(bindings: list[tuple[str, int]]) -> int:
            dha = be.alloc(0xD0)
            stride_ctx = int(dc_off["ctx_stride"], 16)
            ca = be.alloc(len(bindings) * stride_ctx)
            for idx_b, (tname, rptr) in enumerate(bindings):
                base_off = idx_b * stride_ctx
                be.write_u64(ca, base_off + int(dc_off["ctx_raw_ptr"], 16), rptr)
                be.write_u64(ca, base_off + int(dc_off["ctx_type_id"], 16), tidx[tname])
            be.write_u64(dha, int(dc_off["dh_ctx_arr"], 16), ca)
            be.write_u32(dha, int(dc_off["dh_ctx_cnt"], 16), len(bindings))
            return dha

        # Palette Color object -> color_ptr at +0x00, BGRA at +0x00..0x03, std::string at +0x08
        col_entry = be.alloc(0x40)
        be._mem[col_entry][0:4] = bytes((255, 190, 90, 255))
        pack_s(be._mem[col_entry], int(ent_off["coa_palette_name_off"], 16), "blue_light")
        pal_dc = be.alloc(0x20)
        be.write_u64(pal_dc, int(ent_off["coa_palette_entry_ptr_off"], 16), col_entry)

        col_custom = be.alloc(0x40)
        be._mem[col_custom][0:4] = bytes((20, 20, 220, 255))
        pal_custom_dc = be.alloc(0x20)
        be.write_u64(pal_custom_dc, int(ent_off["coa_palette_entry_ptr_off"], 16), col_custom)

        # Pattern object -> std::string at +0x08
        pat_dc = be.alloc(0x40)
        pack_s(be._mem[pat_dc], int(ent_off["coa_pattern_name_off"], 16), "pattern_quarter.dds")

        # Emblem Texture object -> std::string at +0x08
        tex_dc = be.alloc(0x40)
        pack_s(be._mem[tex_dc], int(ent_off["coa_emblem_tex_name_off"], 16), "ce_lion_rampant.dds")

        # Emblem Layout wrapper -> GDO ptr at +0x08
        lay_gdo = be.alloc(0x60)
        struct.pack_into("<Q", be._mem[lay_gdo], 0, base + int(gdo_vt["CCoatOfArmsDesignerEmblemLayout"], 16))
        pack_s(be._mem[lay_gdo], int(ent_off["gdo_key_stdstr"], 16), "coa_designer_single_centre")
        struct.pack_into("<I", be._mem[lay_gdo], int(ent_off["gdo_magic"], 16), int(ent_off["gdo_magic_val"], 16))
        lay_dc = be.alloc(0x20)
        be.write_u64(lay_dc, int(ent_off["coa_layout_gdo_ptr_off"], 16), lay_gdo)

        # Emblem Instance object -> int32 index at +0x08
        inst_dc = be.alloc(0x20)
        struct.pack_into("<i", be._mem[inst_dc], int(ent_off["coa_instance_idx_off"], 16), 0)

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080, flags_d0=0x20)
        rd_win = mk_w("CPdxGuiWindow", "ruler_designer", x=0, y=0, w=1920, h=1080)
        coa_page = mk_w("CPdxGuiWidget", "coat_of_arms_page", x=20, y=20, w=1000, h=900, flags_d0=0x20)

        coa_tabs = mk_w("CPdxGuiVBoxLayout", "coa_designer_tabs", x=20, y=40, w=120, h=120)
        main_emblem_tab = mk_w("CPdxGuiPushButton", "", x=20, y=40, w=100, h=30)
        main_emblem_txt = mk_w("CPdxGuiTextbox", "", text="Emblemi", x=22, y=42, w=90, h=24)
        link(main_emblem_tab, [main_emblem_txt])
        link(coa_tabs, [main_emblem_tab])

        emb_panel = mk_w("CPdxGuiVBoxLayout", "emblem_instances_panel", x=150, y=40, w=700, h=800)
        cbtabs = mk_w("CPdxGuiHBoxLayout", "color_button_tabs", x=150, y=40, w=300, h=30)
        sub_emblem_tab = mk_w("CPdxGuiPushButton", "", x=150, y=40, w=100, h=30)
        sub_emblem_txt = mk_w("CPdxGuiTextbox", "", text="Emblemi", x=152, y=42, w=90, h=24)
        link(sub_emblem_tab, [sub_emblem_txt])
        link(cbtabs, [sub_emblem_tab])

        col_sel = mk_w("CPdxGuiWidget", "color_selections", x=150, y=80, w=300, h=60)
        pal_btn1 = mk_w("CPdxGuiPushButton", "", x=150, y=80, w=40, h=40, dh_ptr=mk_dc_dh([("CoatOfArmsDesignerPaletteColor", pal_dc)]))
        pal_btn2 = mk_w("CPdxGuiPushButton", "", x=200, y=80, w=40, h=40, dh_ptr=mk_dc_dh([("CoatOfArmsDesignerPaletteColor", pal_custom_dc)]))
        link(col_sel, [pal_btn1, pal_btn2])

        pat_box = mk_w("CPdxGuiWidget", "patterns_scrollbox", x=150, y=150, w=300, h=80, flags_d0=0x20)
        pat_wrap = mk_w("CPdxGuiWidget", "", x=150, y=150, w=60, h=60, flags_d0=0x20, dh_ptr=mk_dc_dh([("CoatOfArmsDesignerPattern", pat_dc)]))
        pat_btn = mk_w("CPdxGuiPushButton", "", x=150, y=150, w=60, h=60)
        link(pat_wrap, [pat_btn])
        link(pat_box, [pat_wrap])

        lay_box = mk_w("CPdxGuiWidget", "emblem_layouts_scrollbox", x=150, y=240, w=300, h=80, flags_d0=0x20)
        lay_wrap = mk_w("CPdxGuiWidget", "", x=150, y=240, w=60, h=60, flags_d0=0x20, dh_ptr=mk_dc_dh([("CoatOfArmsDesignerEmblemLayout", lay_dc)]))
        lay_btn = mk_w("CPdxGuiPushButton", "", x=150, y=240, w=60, h=60)
        link(lay_wrap, [lay_btn])
        link(lay_box, [lay_wrap])

        tex_box = mk_w("CPdxGuiWidget", "emblem_textures_scrollbox", x=150, y=330, w=300, h=80, flags_d0=0x20)
        tex_wrap = mk_w("CPdxGuiWidget", "", x=150, y=330, w=60, h=60, flags_d0=0x20, dh_ptr=mk_dc_dh([("CoatOfArmsDesignerEmblemTexture", tex_dc)]))
        tex_btn = mk_w("CPdxGuiPushButton", "", x=150, y=330, w=60, h=60)
        link(tex_wrap, [tex_btn])
        link(tex_box, [tex_wrap])

        inst_box = mk_w("CPdxGuiFixedGridBox", "emblem_instances", x=150, y=420, w=300, h=60)
        inst_wrap = mk_w("CPdxGuiWidget", "", x=150, y=420, w=50, h=50, flags_d0=0x20, dh_ptr=mk_dc_dh([("CoatOfArmsDesignerEmblemInstance", inst_dc)]))
        inst_btn = mk_w("CPdxGuiPushButton", "", x=150, y=420, w=50, h=50)
        link(inst_wrap, [inst_btn])
        link(inst_box, [inst_wrap])

        det_list = mk_w("CPdxGuiVBoxLayout", "detail_emblem_list", x=150, y=490, w=300, h=140)
        add_inst_btn = mk_w("CPdxGuiPushButton", "", x=150, y=490, w=200, h=30)
        det_scroll = mk_w("CPdxGuiWidget", "emblem_instances_scrollbox", x=150, y=530, w=300, h=90, flags_d0=0x20)
        det_wrap = mk_w("CPdxGuiWidget", "", x=150, y=530, w=200, h=30, flags_d0=0x20, dh_ptr=mk_dc_dh([("CoatOfArmsDesignerEmblemInstance", inst_dc)]))
        det_btn = mk_w("CPdxGuiPushButton", "", x=150, y=530, w=200, h=30)
        link(det_wrap, [det_btn])
        link(det_scroll, [det_wrap])
        link(det_list, [add_inst_btn, det_scroll])

        link(emb_panel, [cbtabs, col_sel, pat_box, lay_box, tex_box, inst_box, det_list])
        link(coa_page, [coa_tabs, emb_panel])
        link(rd_win, [coa_page])
        link(win_layer, [rd_win])
        link(main_root, [win_layer])

        ram_prov = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=be, hwnd_getter=lambda: 0)
        try:
            snap_ram = ram_prov.read_snapshot(include_labels=False)
        finally:
            ram_prov.close()

        rd_dlg = next(s for s in snap_ram.screens if s.screen_key == "ruler_designer")
        zones_ram = {z.key: z for z in rd_dlg.zones}
        tools_lbls = [w.label for w in zones_ram["coa_tabs_and_tools"].items]
        self.assertIn("Emblemi", tools_lbls)
        self.assertIn("Galleria emblemi", tools_lbls)
        gal_ram_lbls = [w.label for w in zones_ram["coa_gallery"].items]
        for exp in (
            "Azzurro",
            "Rosso",
            "Inquartato a 4 quadranti (2 colori)",
            "1 emblema al centro",
            "Leone rampante",
            "Slot emblema 1",
            "Aggiungi livello emblema",
            "Livello emblema 1 (Invio modifica, Maiusc+Invio rimuovi)",
        ):
            self.assertIn(exp, gal_ram_lbls)

        # 3. In-game CoA host windows (anonymous details_input + coa_designer without /ruler_designer/) & rotation slider degrees
        for root_nm, exp_title, exp_edits in (
            ("dynasty_customization_window", "Personalizza Dinastia e Stemma", ["Nome della dinastia"]),
            ("dynasty_house_customization_window", "Personalizza Casata e Stemma", ["Nome della casata", "Motto della casata"]),
            ("title_customization_window", "Personalizza Titolo e Stemma", ["Nome del titolo", "Aggettivo del titolo"]),
        ):
            host_nodes = [
                RawNode(idx_e + 1, "", "CPdxGuiEditbox", WidgetKind.EDIT, "Casella di testo", interactive=True, path=f"/windows_layer/{root_nm}/content/details_input/field_{idx_e}/CPdxGuiEditbox")
                for idx_e in range(len(exp_edits))
            ]
            host_nodes.extend(
                [
                    RawNode(10, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/coa_designer_top_left_buttons/CPdxGuiPushButton"),
                    RawNode(11, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Emblemi", interactive=True, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/coa_designer_tabs/CPdxGuiPushButton"),
                    RawNode(12, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Emblemi", interactive=True, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/emblem_instances_panel/color_button_tabs/CPdxGuiPushButton"),
                    RawNode(13, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=100.0, interactive=True, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/emblem_instances_panel/emblem_selection/CPdxGuiPushButton"),
                    RawNode(14, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", sort_x=300.0, interactive=True, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/emblem_instances_panel/emblem_selection/CPdxGuiPushButton"),
                    RawNode(15, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/detail_emblem_instances/detail_emblem_list/CPdxGuiPushButton"),
                    RawNode(16, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "Livello emblema 1", interactive=True, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/detail_emblem_instances/detail_emblem_list/emblem_instances_scrollbox/CPdxGuiWidget[0]/CPdxGuiPushButton"),
                    RawNode(17, "scrollbar_rotation", "CPdxGuiScrollBar", WidgetKind.SLIDER, "Rotazione emblema", interactive=True, progress_val=90.0, progress_min=0.0, progress_max=360.0, path=f"/windows_layer/{root_nm}/content/vbox_coa_designer/detail_edit_scrollbars/scrollbar_rotation"),
                    RawNode(18, "finish_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Fine", interactive=True, path=f"/windows_layer/{root_nm}/finish_button"),
                ]
            )
            scrs_host, _, _ = classify_containers([RawContainer(40, "windows_layer", root_nm, tuple(host_nodes))], include_labels=False)
            self.assertEqual(scrs_host[0].screen_key, root_nm)
            self.assertEqual(scrs_host[0].title, exp_title)
            self.assertIn(root_nm, _WINDOW_FAMILY_TIPS)
            host_z = {z.key: [w.label for w in z.items] for z in scrs_host[0].zones}
            for ed_lbl in exp_edits:
                self.assertIn(ed_lbl, host_z["coa_identity_and_actions"])
            self.assertIn("Copia stemma negli appunti", host_z["coa_identity_and_actions"])
            self.assertIn("Emblemi", host_z["coa_tabs_and_tools"])
            self.assertIn("Galleria emblemi", host_z["coa_tabs_and_tools"])
            for g_lbl in (
                "Pagina emblemi precedente",
                "Pagina emblemi successiva",
                "Aggiungi livello emblema",
                "Livello emblema 1 (Invio modifica, Maiusc+Invio rimuovi)",
            ):
                self.assertIn(g_lbl, host_z["coa_gallery"])
            all_host_lbls = [w.label for w in scrs_host[0].all_items]
            self.assertFalse(any(lbl == "Casella di testo" or lbl.startswith("Opzione ") for lbl in all_host_lbls))
            rot_w = next(w for w in scrs_host[0].zones[2].items if w.name == "scrollbar_rotation")
            self.assertEqual(format_widget_announcement(rot_w), "Rotazione emblema, cursore 90 gradi su 360")

        def _mk_rot_snap(deg_val: float) -> UISnapshot:
            nodes_r = (
                RawNode(
                    90,
                    "scrollbar_rotation",
                    "CPdxGuiScrollBar",
                    WidgetKind.SLIDER,
                    "Rotazione emblema",
                    interactive=True,
                    progress_val=deg_val,
                    progress_min=0.0,
                    progress_max=360.0,
                    path="/windows_layer/dynasty_customization_window/vbox_coa_designer/detail_edit_scrollbars/scrollbar_rotation",
                ),
            )
            scrs_r, _, _ = classify_containers([RawContainer(41, "windows_layer", "dynasty_customization_window", nodes_r)], include_labels=False)
            return UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=scrs_r)

        clk_r = _FakeClock(5000)
        sink_r = FakeSpeechSink()
        prov_r = FakeProvider(_mk_rot_snap(0.0))
        ctrl_r = AccessibilityController(prov_r, FakeExecutor(), SpeechPipeline(sink_r), clock_ms=clk_r)
        ctrl_r.poll_once()
        sink_r.speeches.clear()
        ctrl_r.dispatch_action("left_item")
        self.assertEqual(sink_r.speeches[-1][0], "Rotazione emblema, minimo 0 gradi")

        prov_r.snapshot = _mk_rot_snap(360.0)
        ctrl_r.poll_once()
        sink_r.speeches.clear()
        ctrl_r.dispatch_action("right_item")
        self.assertEqual(sink_r.speeches[-1][0], "Rotazione emblema, massimo 360 gradi")

        prov_r.snapshot = _mk_rot_snap(90.0)
        ctrl_r.poll_once()
        sink_r.speeches.clear()
        ctrl_r.dispatch_action("right_item")
        prov_r.snapshot = _mk_rot_snap(135.0)
        clk_r.now_ms += 100
        ctrl_r.poll_once()
        self.assertEqual(sink_r.speeches[-1][0], "Rotazione emblema, 135 gradi su 360")


if __name__ == "__main__":
    unittest.main()
