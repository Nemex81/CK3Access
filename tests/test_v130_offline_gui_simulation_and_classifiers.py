# -*- coding: UTF-8 -*-
"""Tests for Block C (v1.3.0): localized progressbars/sliders/edits/dropdowns, specialized Phase 4-8 classifiers, and offline .gui simulation."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
TESTS_DIR = Path(__file__).resolve().parent
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from appModules.ck3_core.models import RawContainer, RawNode, ScreenPoint, WidgetKind  # noqa: E402
from appModules.ck3_core.quick_navigator import build_quick_nav_model, filter_quick_nav_entries  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import format_widget_announcement  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from gui_offline_simulator import (  # noqa: E402
    STEAM_CK3_GUI_DIR,
    load_localization_map,
    parse_gui_text_to_containers,
    simulate_gui_file,
)
from test_pdxgui_reader_mock import FakeMemoryBackend, _write_cpdxarray, _write_msvc_std_str  # noqa: E402


class TestV130OfflineGuiSimulationAndClassifiers(unittest.TestCase):
    def test_ast_no_duplicate_keys_in_fallbacks_and_catalog(self) -> None:
        for rel, var_name in (
            ("appModules/ck3_core/text_cleaner.py", "WIDGET_NAME_FALLBACKS"),
            ("appModules/ck3_core/window_catalog.py", "SCREEN_TITLES"),
        ):
            src = (ADDON_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src)
            found = False
            for node in tree.body:
                if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == var_name:
                    found = True
                    keys = [k.value for k in node.value.keys if isinstance(k, ast.Constant)]
                    self.assertEqual(len(keys), len(set(keys)), f"Duplicate keys in {var_name}")
            self.assertTrue(found, f"{var_name} not found in {rel}")

    def test_ram_reader_localizes_progressbars_sliders_editboxes_and_dropdowns(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        be = FakeMemoryBackend()
        base = be.exe_base
        dos_hdr = bytearray(0x1000)
        dos_hdr[:2] = b"MZ"
        struct.pack_into("<I", dos_hdr, 0x3C, 0x80)
        dos_hdr[0x80:0x84] = b"PE\x00\x00"
        struct.pack_into("<I", dos_hdr, 0x80 + 8, int(schema["pe_metadata"]["time_date_stamp"], 16))
        struct.pack_into("<I", dos_hdr, 0x80 + 4 + 20 + 56, int(schema["pe_metadata"]["size_of_image"], 16))
        be.write_at(base, bytes(dos_hdr))
        vtables = {name: base + int(rva, 16) for name, rva in schema["vtable_rvas"].items()}
        gui_mgr = be.alloc(0x280)
        be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

        def mk(cls_name: str, name: str, *, x: float = 40.0, y: float = 40.0, w: float = 160.0, h: float = 36.0, flags: int = 0, text: str = "") -> int:
            p = be.alloc(0x480)
            be.write_u64(p, 0, vtables[cls_name])
            be._mem[p][0xD0] = flags
            struct.pack_into("<ffff", be._mem[p], 0x120, float(x), float(y), float(w), float(h))
            _write_msvc_std_str(be, p, 0x1B8, name)
            if text:
                _write_msvc_std_str(be, p, 0x450, text)
            return p

        def link(p: int, chs: list[int]) -> None:
            _write_cpdxarray(be, p, 0xF0, chs)

        be.write_u64(gui_mgr, 0xC8, mk("CPdxGuiWidget", "_layer_"))
        root = mk("CPdxGuiWidget", "_root_", x=0, y=0, w=1920, h=1080)
        struct.pack_into("<f", be._mem[root], 0x110, 1.0)
        be.write_u64(gui_mgr, 0xD0, root)
        be.write_u64(gui_mgr, 0xD8, mk("CPdxGuiWidget", "_tooltip_root_"))

        win_layer = mk("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        rd = mk("CPdxGuiWindow", "ruler_designer", x=100, y=80, w=1200, h=800)

        pbar_pts = mk("CPdxGuiProgressBar", "points_bar", y=100)
        struct.pack_into("<fff", be._mem[pbar_pts], 0x3B8, 320.0, 0.0, 400.0)
        pbar_levies = mk("CPdxGuiProgressBar", "levies_max", y=130)
        struct.pack_into("<fff", be._mem[pbar_levies], 0x3B8, 850.0, 0.0, 1000.0)
        pbar_pat = mk("CPdxGuiProgressBar", "patrician_rating_bar_tutorial_uses_this", y=160)
        struct.pack_into("<fff", be._mem[pbar_pat], 0x3B8, 60.0, 0.0, 100.0)
        sldr_age = mk("CPdxGuiScrollBar", "scrollbar_age", y=200)
        struct.pack_into("<fff", be._mem[sldr_age], 0x418, 28.0, 16.0, 99.0)
        eb_motto = mk("CPdxGuiEditbox", "motto_field", y=240, text="Sempre avanti")
        dd_sort = mk("CPdxGuiDropdown", "court_sort_options", y=280)
        btn_trait = mk("CPdxGuiPushButton", "add_trait_button", y=320)

        link(rd, [pbar_pts, pbar_levies, pbar_pat, sldr_age, eb_motto, dd_sort, btn_trait])
        link(win_layer, [rd])
        link(root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot(include_labels=True)
        finally:
            prov.close()

        scr = [s for s in snap.screens if s.screen_key == "ruler_designer"][0]
        all_labels = [w.label for w in scr.all_items]
        self.assertIn("Punti personalizzazione: 320/400", scr.summary_text)
        self.assertIn("Leve 850/1000", scr.summary_text)
        self.assertIn("Valutazione patrizia: 60%", scr.summary_text)
        self.assertIn("Età del sovrano", all_labels)
        self.assertIn("Motto della casata", all_labels)
        self.assertIn("Ordina cortigiani", all_labels)
        self.assertIn("Aggiungi tratto", all_labels)

    def test_all_specialized_phase4_to_8_classifiers_partition_cleanly(self) -> None:
        containers = [
            RawContainer(
                101,
                "windows_layer",
                "intrigue_window",
                (
                    RawNode(1, "open_scheme_tab", "CPdxGuiPushButton", WidgetKind.TAB, "Complotti", interactive=True),
                    RawNode(2, "scheme_item", "CPdxGuiPushButton", WidgetKind.BUTTON, "Complotto Assassinio 75%", interactive=True, path="/windows_layer/intrigue_window/schemes/my_own_schemes/scheme_item"),
                    RawNode(3, "scheme_mod", "CPdxGuiIcon", WidgetKind.BUTTON, "Contromisura Attiva", interactive=True, path="/windows_layer/intrigue_window/discovered_schemes/scheme_countermeasure_icons/scheme_mod"),
                    RawNode(4, "blackmail_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/intrigue_window/my_hooks/blackmail_button"),
                ),
            ),
            RawContainer(
                102,
                "windows_layer",
                "army_window",
                (
                    RawNode(11, "soldiers_max", "CPdxGuiProgressBar", WidgetKind.LABEL, "Soldati 1500/2000", interactive=False, progress_val=1500.0, progress_min=0.0, progress_max=2000.0),
                    RawNode(12, "merge_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/army_window/left_buttons/merge_button"),
                    RawNode(13, "regiment_item", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/army_window/troops/regiment_item"),
                    RawNode(14, "change_commander", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/army_window/martial_skill_commander/change_commander"),
                ),
            ),
            RawContainer(
                103,
                "windows_layer",
                "siege_window",
                (
                    RawNode(21, "progress_bar", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso: 48%", interactive=False, progress_val=48.0, progress_min=0.0, progress_max=100.0),
                    RawNode(22, "assault_attacker", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
                ),
            ),
            RawContainer(
                104,
                "windows_layer",
                "inventory_view",
                (
                    RawNode(31, "durability_low", "CPdxGuiProgressBar", WidgetKind.LABEL, "Durabilità manufatto bassa: 18%", interactive=False, progress_val=18.0, progress_min=0.0, progress_max=100.0),
                    RawNode(32, "equipped_artifact_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/inventory_view/artifact_slot_tabs/equipped_artifact_button"),
                    RawNode(33, "reforge", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True, path="/windows_layer/inventory_view/artifacts_list/reforge"),
                ),
            ),
            RawContainer(
                105,
                "windows_layer",
                "government_republic_window",
                (
                    RawNode(41, "patrician_rating_bar_tutorial_uses_this", "CPdxGuiProgressBar", WidgetKind.LABEL, "Valutazione patrizia: 80%", interactive=False, progress_val=80.0, progress_min=0.0, progress_max=100.0),
                    RawNode(42, "republic_assembly_tab_tutorial_uses_this", "CPdxGuiPushButton", WidgetKind.TAB, "Assemblea", interactive=True),
                    RawNode(43, "banishment_permission_decree", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
                ),
            ),
            RawContainer(
                106,
                "windows_layer",
                "domicile_window",
                (
                    RawNode(51, "construct_progressbar", "CPdxGuiProgressBar", WidgetKind.LABEL, "Progresso costruzione: 33%", interactive=False, progress_val=33.0, progress_min=0.0, progress_max=100.0),
                    RawNode(52, "building_slot_empty", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
                    RawNode(53, "follower_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Capitano Carovana", interactive=True, path="/windows_layer/domicile_window/follower_cards_container/follower_btn"),
                ),
            ),
            RawContainer(
                107,
                "windows_layer",
                "travel_planner_window",
                (
                    RawNode(61, "change_destination", "CPdxGuiPushButton", WidgetKind.BUTTON, "", interactive=True),
                    RawNode(62, "route_opt", "CPdxGuiPushButton", WidgetKind.BUTTON, "Scorta Armata", interactive=True, path="/windows_layer/travel_planner_window/options/route_opt"),
                ),
            ),
        ]
        scrs, _, _ = classify_containers(containers, include_labels=False)
        by_key = {s.screen_key: s for s in scrs}

        int_zone_keys = [z.key for z in by_key["intrigue_window"].zones]
        self.assertEqual(int_zone_keys, ["tabs", "countermeasures", "schemes", "discovered_schemes", "my_hooks"])
        self.assertIn("Ricatta", [w.label for w in by_key["intrigue_window"].zones[4].items])

        self.assertEqual([z.key for z in by_key["army_window"].zones], ["main", "regiments_and_troops", "commander_and_traits"])
        self.assertIn("Soldati 1500/2000", by_key["army_window"].summary_text)
        self.assertEqual([w.label for w in by_key["army_window"].zones[1].items], ["Dettaglio reggimento"])

        self.assertIn("Progresso: 48%", by_key["siege_window"].summary_text)
        self.assertIn("Assalta Fortezza", [w.label for w in by_key["siege_window"].all_items])

        self.assertEqual([z.key for z in by_key["inventory_view"].zones], ["equipped_slots", "artifacts_list"])
        self.assertIn("Durabilità manufatto bassa: 18%", by_key["inventory_view"].summary_text)

        self.assertIn("Valutazione patrizia: 80%", by_key["government_republic_window"].summary_text)
        self.assertIn("Decreto Permesso Esilio", [w.label for w in by_key["government_republic_window"].all_items])

        self.assertEqual([z.key for z in by_key["domicile_window"].zones], ["main", "followers_and_patrons"])
        self.assertEqual([z.key for z in by_key["travel_planner_window"].zones], ["main", "options_and_stops"])

        for s in scrs:
            qn = build_quick_nav_model(s)
            self.assertGreater(len(qn.entries), 0, f"Empty QuickNav for {s.screen_key}")
            for it in s.all_items:
                spoken = format_widget_announcement(it)
                self.assertTrue(bool(spoken.strip()))

    def test_synthetic_gui_parser_handles_types_blocks_and_controls(self) -> None:
        sample_gui = """
        types SampleTypes {
            type ignored_btn = button_standard { name = "should_ignore" }
        }
        window = {
            name = "window_ruler_designer"
            progressbar = { name = "points_bar" }
            editbox = { name = "motto_field" }
            scrollbar = { name = "scrollbar_age" }
            button_plus = { name = "add_trait_button" }
        }
        """
        c_list = parse_gui_text_to_containers(sample_gui)
        self.assertEqual(len(c_list), 1)
        c = c_list[0]
        self.assertEqual(c.root_name, "window_ruler_designer")
        self.assertNotIn("should_ignore", [n.name for n in c.nodes])
        scrs, _, _ = classify_containers(c_list, include_labels=True)
        self.assertEqual(len(scrs), 1)
        labels = [w.label for w in scrs[0].all_items]
        self.assertIn("Età del sovrano", labels)
        self.assertIn("Aggiungi tratto", labels)
        qn = build_quick_nav_model(scrs[0])
        self.assertGreaterEqual(len(filter_quick_nav_entries(qn.entries, "tratto")), 1)

    def test_offline_ck3_121_full_gui_simulation_sweep(self) -> None:
        if not STEAM_CK3_GUI_DIR.is_dir():
            self.skipTest("Steam CK3 1.21 gui folder not present on this machine")

        loc_map = load_localization_map(include_english=True)
        flagship_files = [
            "window_character_lifestyle.gui",
            "window_intrigue.gui",
            "window_factions.gui",
            "window_faith.gui",
            "window_culture.gui",
            "window_dynasty_house.gui",
            "window_army.gui",
            "window_siege.gui",
            "window_combat.gui",
            "window_war_overview.gui",
            "window_activity_planner.gui",
            "window_travel_planner.gui",
            "window_royal_court.gui",
            "window_inventory.gui",
            "window_trade.gui",
            "window_trade_route_planner.gui",
            "window_government_republic.gui",
            "window_gdp_guelph_ghibelline.gui",
            "window_pam_christian_church.gui",
            "window_cardinals.gui",
            "window_domicile.gui",
            "window_government_administration.gui",
            "window_ruler_designer.gui",
            "window_ledger.gui",
        ]

        simulated_flagship = 0
        for fn in flagship_files:
            fp = STEAM_CK3_GUI_DIR / fn
            self.assertTrue(fp.is_file(), f"Missing {fn}")
            containers = simulate_gui_file(fp, loc_map=loc_map)
            self.assertGreater(len(containers), 0, f"No containers extracted from {fn}")
            for inc in (False, True):
                scrs, _, _ = classify_containers(containers, include_labels=inc)
                self.assertGreater(len(scrs), 0, f"No classified ScreenDialog for {fn} (include_labels={inc})")
                for scr in scrs:
                    qn = build_quick_nav_model(scr)
                    self.assertIsNotNone(qn)
                    for w in scr.all_items:
                        if w.interactive and w.name and w.kind == WidgetKind.BUTTON:
                            self.assertFalse(
                                w.label.startswith("Opzione "),
                                f"Button {w.name!r} in {fn} ({scr.screen_key}) fell back to {w.label!r}",
                            )
                        if w.class_name == "CPdxGuiProgressBar" and w.name and "tutorial_uses_this" in w.name:
                            self.assertNotIn("tutorial uses this", w.label.lower(), f"Raw internal name in {fn}: {w.label!r}")
            simulated_flagship += 1

        self.assertEqual(simulated_flagship, len(flagship_files))

        # Full non-debug .gui folder sweep: zero crashes, zero Opzione-N named controls, valid QuickNav
        total_files = 0
        total_screens = 0
        for fp in sorted(STEAM_CK3_GUI_DIR.rglob("*.gui")):
            rel = fp.relative_to(STEAM_CK3_GUI_DIR)
            if rel.parts[0] == "debug":
                continue
            total_files += 1
            containers = simulate_gui_file(fp, loc_map=loc_map)
            if not containers:
                continue
            scrs, _, _ = classify_containers(containers, include_labels=True)
            total_screens += len(scrs)
            for scr in scrs:
                qn = build_quick_nav_model(scr)
                self.assertIsNotNone(qn)
                for w in scr.all_items:
                    if (
                        w.interactive
                        and w.name
                        and w.name != "title_button"
                        and w.kind in (WidgetKind.BUTTON, WidgetKind.TAB, WidgetKind.TOGGLE)
                    ):
                        self.assertFalse(
                            bool(re.match(r"^Opzione\s+\d+$", w.label)),
                            f"Named control {w.name!r} in {rel} ({scr.screen_key}) fell back to {w.label!r}",
                        )

        self.assertGreaterEqual(total_files, 400)
        self.assertGreaterEqual(total_screens, 150)


if __name__ == "__main__":
    unittest.main()
