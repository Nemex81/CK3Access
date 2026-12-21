# -*- coding: UTF-8 -*-
"""Test unitari e di integrazione per S8.3 — Incarico attivo / badge Consiglio e vista dedicata Corte."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import RawContainer, RawNode, ScreenPoint, WidgetKind  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402


class _FakeIconBackend:
    """Minimal read-only fake backend for testing CPdxGuiIcon badge extraction."""

    def __init__(self, mem: dict[int, bytes]) -> None:
        self._mem = mem
        self.strict_tooltip_presence = False

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        for base, buf in self._mem.items():
            if base <= addr < base + len(buf):
                off = addr - base
                return buf[off : off + size]
        return None


def _make_fake_reader_for_icons(gframes: dict[int, int], names: dict[int, str], classes: dict[int, str]) -> PdxGuiMemoryProvider:
    r = PdxGuiMemoryProvider(pid=0)
    r._off_flags = 0x10
    r._mask_hidden = 0x01
    r._mask_disabled = 0x02
    r._mask_transparent = 0x04
    r._off_name = 0x20
    r._off_gfx_frame = 0x11C
    mem: dict[int, bytes] = {}
    widgets: dict[int, bytes] = {}
    gfx_bufs: dict[int, bytes] = {}
    for wptr, wname in names.items():
        wb = bytearray(0x200)
        wb[r._off_flags] = 0
        widgets[wptr] = bytes(wb)
        mem[wptr] = bytes(wb)
        gb = bytearray(0x130)
        struct.pack_into("<I", gb, r._off_gfx_frame, gframes.get(wptr, 0))
        gfx_bufs[wptr] = bytes(gb)
    r._backend = _FakeIconBackend(mem)
    r._read_widget = lambda p: (widgets.get(p), classes.get(p, "CPdxGuiIcon"))
    r._read_std_str = lambda wb, off: next((names[p] for p, b in widgets.items() if b is wb), "")
    r._read_local_rect = lambda wb: (10.0, 10.0, 32.0, 32.0)
    r._get_children = lambda wb: []
    r._read_gfx_info = lambda wb: next(((gfx_bufs[p], "CPdxGuiGfxTypeIcon") for p, b in widgets.items() if b is wb), (None, ""))
    return r


class TestS83CouncilAndCourtEnhancements(unittest.TestCase):
    def test_council_active_task_and_badges_for_all_councillors(self) -> None:
        base = "/windows_layer/council_window/my_council"
        c0 = f"{base}/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[0]"
        c1 = f"{base}/CPdxGuiHBoxLayout[0]/CPdxGuiWidget[1]"
        c2 = f"{base}/CPdxGuiHBoxLayout[1]/CPdxGuiWidget[0]"
        nodes = (
            # Spouse with collapsed assist toggle
            RawNode(10, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{c0}/councillor_portrait/CGuiPortraitButton", character_age=25),
            RawNode(11, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Contessa", interactive=False, path=f"{c0}/title"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Eufèmia", interactive=False, path=f"{c0}/name"),
            RawNode(13, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "6", interactive=False, path=f"{c0}/skill_value"),
            RawNode(14, "show_tasks", "CPdxGuiPushButton", WidgetKind.BUTTON, "Occuparsi della Cavalleria", path=f"{c0}/hbox_council_task_assist/show_tasks"),
            # Bishop with church_approval_icon (approva) and active task
            RawNode(20, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{c1}/councillor_portrait/CGuiPortraitButton", character_age=29),
            RawNode(21, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Vescovo Suffraganeo", interactive=False, path=f"{c1}/title"),
            RawNode(22, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Gonàriu", interactive=False, path=f"{c1}/name"),
            RawNode(23, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "4", interactive=False, path=f"{c1}/skill_value"),
            RawNode(24, "church_approval_icon", "CPdxGuiIcon", WidgetKind.LABEL, "approva i templi", interactive=False, path=f"{c1}/church_approval_icon"),
            RawNode(25, "task_rel_1", "CPdxGuiPushButton", WidgetKind.BUTTON, "Relazioni religiose", selected=True, static_tooltip="Relazioni religiose. Migliora opinione", path=f"{c1}/council_position_tasks/task_rel_1"),
            RawNode(26, "task_conv", "CPdxGuiPushButton", WidgetKind.BUTTON, "Convertire contea", selected=False, path=f"{c1}/council_position_tasks/task_conv"),
            # Marshal with powerful_vassal badge and active task
            RawNode(30, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{c2}/councillor_portrait/CGuiPortraitButton", character_age=31),
            RawNode(31, "title", "CPdxGuiTextbox", WidgetKind.LABEL, "Maresciallo", interactive=False, path=f"{c2}/title"),
            RawNode(32, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Samaritanu", interactive=False, path=f"{c2}/name"),
            RawNode(33, "skill_value", "CPdxGuiTextbox", WidgetKind.LABEL, "12", interactive=False, path=f"{c2}/skill_value"),
            RawNode(34, "powerful_vassal", "CPdxGuiIcon", WidgetKind.LABEL, "vassallo potente", interactive=False, path=f"{c2}/powerful_vassal"),
            RawNode(35, "task_levies", "CPdxGuiPushButton", WidgetKind.BUTTON, "Incarico Consiglio", selected=True, static_tooltip="Organizzare leve\nAumenta le leve", path=f"{c2}/council_position_tasks/task_levies"),
            RawNode(36, "task_train", "CPdxGuiPushButton", WidgetKind.BUTTON, "Addestrare comandanti", selected=False, path=f"{c2}/council_position_tasks/task_train"),
        )
        screen = classify_containers((RawContainer(100, "windows_layer", "council_window", nodes),), include_labels=False)[0][0]
        councillors = [w for w in screen.all_items if w.zone_key == "councillors"]
        self.assertEqual(len(councillors), 3)

        spouse_lbl = councillors[0].label
        self.assertIn("25 anni", spouse_lbl)
        self.assertIn("incarico Occuparsi della Cavalleria", spouse_lbl)
        self.assertEqual(spouse_lbl.lower().count("occuparsi della cavalleria"), 1)

        bishop_lbl = councillors[1].label
        self.assertIn("29 anni", bishop_lbl)
        self.assertIn("approva i templi", bishop_lbl)
        self.assertIn("incarico Relazioni religiose", bishop_lbl)

        marshal_lbl = councillors[2].label
        self.assertIn("31 anni", marshal_lbl)
        self.assertIn("vassallo potente", marshal_lbl)
        self.assertIn("incarico Organizzare leve", marshal_lbl)

    def test_pdxgui_reader_emits_church_approval_and_powerful_vassal_icons(self) -> None:
        names = {1: "church_approval_icon", 2: "church_approval_icon", 3: "powerful_vassal"}
        gframes = {1: 1, 2: 2, 3: 0}
        classes = {1: "CPdxGuiIcon", 2: "CPdxGuiIcon", 3: "CPdxGuiIcon"}
        r = _make_fake_reader_for_icons(gframes, names, classes)

        out1: list[RawNode] = []
        r._walk_container_nodes(1, 1.0, 0.0, 0.0, "/windows_layer/council_window/my_council", out1, [], set(), set())
        self.assertEqual(out1[0].name, "church_approval_icon")
        self.assertEqual(out1[0].label, "approva i templi")

        out2: list[RawNode] = []
        r._walk_container_nodes(2, 1.0, 0.0, 0.0, "/windows_layer/council_window/my_council", out2, [], set(), set())
        self.assertEqual(out2[0].label, "non approva i templi")

        out3: list[RawNode] = []
        r._walk_container_nodes(3, 1.0, 0.0, 0.0, "/windows_layer/court_window/characters_grid", out3, [], set(), set())
        self.assertEqual(out3[0].name, "powerful_vassal")
        self.assertEqual(out3[0].label, "vassallo potente")

    def test_image_sprite_frame_0xa8_and_gui_potential_council_task_resolution(self) -> None:
        # 1) CPdxGuiGfxTypeImageSprite uses frame offset 0xA8 instead of 0x11C
        names = {1: "church_approval_icon", 2: "church_approval_icon"}
        r = _make_fake_reader_for_icons({1: 0, 2: 0}, names, {1: "CPdxGuiIcon", 2: "CPdxGuiIcon"})
        gb_ok = bytearray(0x130)
        struct.pack_into("<I", gb_ok, 0xA8, 1)
        gb_no = bytearray(0x130)
        struct.pack_into("<I", gb_no, 0xA8, 2)
        orig_read_gfx = r._read_gfx_info
        r._read_gfx_info = lambda wb: (
            (bytes(gb_ok), "CPdxGuiGfxTypeImageSprite") if r._read_std_str(wb, r._off_name) == "church_approval_icon" and wb is r._read_widget(1)[0]
            else (bytes(gb_no), "CPdxGuiGfxTypeImageSprite") if r._read_std_str(wb, r._off_name) == "church_approval_icon" and wb is r._read_widget(2)[0]
            else orig_read_gfx(wb)
        )
        out1: list[RawNode] = []
        r._walk_container_nodes(1, 1.0, 0.0, 0.0, "/windows_layer/council_window/my_council", out1, [], set(), set())
        self.assertEqual(out1[0].label, "approva i templi")
        out2: list[RawNode] = []
        r._walk_container_nodes(2, 1.0, 0.0, 0.0, "/windows_layer/council_window/my_council", out2, [], set(), set())
        self.assertEqual(out2[0].label, "non approva i templi")

        # 2) GuiPotentialCouncilTask (+0x0 -> CCouncilTaskType*) resolves to Italian name in gdo_localization_it.json
        r2 = PdxGuiMemoryProvider(pid=0)
        r2._validated_base = 0x100000
        r2._dc_available = True
        r2._dc_gdo_key_off = 0x10
        r2._dc_gdo_mag_off = 0x08
        r2._dc_gdo_mag_val = 0x4F624447
        r2._dc_type_names = ("_null_type_", "GuiPotentialCouncilTask")
        r2._ensure_dc_type_names = lambda: r2._dc_type_names
        r2._dc_offsets = {
            "data_handler_ptr": 0,
            "dh_ctx_arr": 0,
            "dh_ctx_cnt": 8,
            "ctx_stride": 0x50,
            "ctx_raw_ptr": 0x00,
            "ctx_func_impl_ptr": 0x38,
            "ctx_func_handle_off": 0x18,
            "ctx_var_idx": 0x40,
            "ctx_type_id": 0x48,
        }
        task_type_ptr = 0x500000
        gpt_ptr = 0x510000
        dh_ptr = 0x520000
        ctx_ptr = 0x530000
        # Build GDO with magic and inline/heap key 'task_religious_relations'
        key_bytes = b"task_religious_relations"
        key_heap = 0x540000
        gdo_buf = bytearray(0x40)
        struct.pack_into("<I", gdo_buf, 0x08, r2._dc_gdo_mag_val)
        struct.pack_into("<QQQ", gdo_buf, 0x10, key_heap, len(key_bytes), len(key_bytes))
        ctx_buf = bytearray(0x50)
        struct.pack_into("<Q", ctx_buf, 0x00, gpt_ptr)
        struct.pack_into("<b", ctx_buf, 0x40, 0)
        struct.pack_into("<i", ctx_buf, 0x48, 1)
        mem2 = {
            dh_ptr: struct.pack("<Qi", ctx_ptr, 1),
            ctx_ptr: bytes(ctx_buf),
            gpt_ptr: struct.pack("<Q", task_type_ptr),
            task_type_ptr: bytes(gdo_buf),
            key_heap: key_bytes,
        }
        r2._backend = _FakeIconBackend(mem2)
        r2._read_std_str = lambda buf, off: key_bytes.decode("ascii") if off == 0x10 else ""
        r2._off_data_handler = 0
        self.assertEqual(r2._resolve_datacontext_label(struct.pack("<Q", dh_ptr)), "Relazioni Religiose")

    def test_court_positions_master_detail_and_summary(self) -> None:
        cp_root = "/windows_layer/court_window/court_position_items"
        nodes = (
            RawNode(1, "salary_lbl", "CPdxGuiTextbox", WidgetKind.LABEL, "Salari mensili:", interactive=False, path="/windows_layer/court_window/salaries_tutorial_uses_this/salary_lbl"),
            RawNode(2, "salary_val", "CPdxGuiTextbox", WidgetKind.LABEL, "-1,5 oro", interactive=False, path="/windows_layer/court_window/salaries_tutorial_uses_this/salary_val"),
            # Occupied court position
            RawNode(10, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{cp_root}/pos_0/CGuiPortraitButton", character_age=42, width=60, height=60),
            RawNode(11, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Medico di Corte", interactive=False, path=f"{cp_root}/pos_0/title"),
            RawNode(12, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Elena", interactive=False, path=f"{cp_root}/pos_0/holder"),
            RawNode(13, "opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "+24", interactive=False, path=f"{cp_root}/pos_0/opinion"),
            RawNode(14, "task_a", "CPdxGuiPushButton", WidgetKind.BUTTON, "", selected=True, static_tooltip="Cura epidemie\nRiduce mortalità", path=f"{cp_root}/pos_0/task_items/task_a"),
            RawNode(15, "fire_courtier", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path=f"{cp_root}/pos_0/fire_courtier"),
            RawNode(16, "replace_courtier", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path=f"{cp_root}/pos_0/replace_courtier"),
            RawNode(17, "automate_position", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path=f"{cp_root}/pos_0/automate_position"),
            # Vacant court position
            RawNode(20, "", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path=f"{cp_root}/pos_1/appoint", width=220, height=130),
            RawNode(21, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Architetto Reale", interactive=False, path=f"{cp_root}/pos_1/title"),
        )
        screen = classify_containers((RawContainer(200, "windows_layer", "court_window", nodes),), include_labels=False)[0][0]
        main_items = [w for w in screen.all_items if w.zone_key == "main"]
        self.assertEqual(len(main_items), 3)
        self.assertIn("1 posizioni occupate, 1 vacanti", main_items[0].label)
        self.assertIn("-1,5 oro", main_items[0].label)

        occ = main_items[1]
        self.assertIn("Posizione di Corte: Medico di Corte", occ.label)
        self.assertIn("42 anni", occ.label)
        self.assertIn("opinione +24", occ.label)
        self.assertIn("incarico Cura epidemie", occ.label)
        self.assertEqual(occ.group_key, "court_pos_0")

        details = screen.detail_items_for_group("court_pos_0")
        self.assertEqual(len(details), 5)
        self.assertIn("Cura epidemie (attivo)", details[0].label)
        self.assertIn("Sostituisci", details[1].label)
        self.assertIn("Licenzia", details[2].label)
        self.assertIn("Automazione", details[3].label)
        self.assertIn("Apri scheda personaggio: Elena", details[4].label)

        vac = main_items[2]
        self.assertIn("Posizione di Corte vacante: Architetto Reale", vac.label)

    def test_court_courtiers_and_prisoners_enriched_fields(self) -> None:
        grid = "/windows_layer/court_window/characters_grid"
        courtier_nodes = (
            RawNode(1, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{grid}/item_0/CGuiPortraitButton", character_age=33, client_point=ScreenPoint(10, 10)),
            RawNode(2, "", "CPdxGuiTextbox", WidgetKind.LABEL, "Marco", interactive=False, path=f"{grid}/item_0/name"),
            RawNode(3, "rite_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Cattolica", path=f"{grid}/item_0/rite_button"),
            RawNode(4, "powerful_vassal", "CPdxGuiIcon", WidgetKind.LABEL, "vassallo potente", interactive=False, path=f"{grid}/item_0/powerful_vassal"),
            RawNode(5, "type", "CPdxGuiTextbox", WidgetKind.LABEL, "Agli arresti domiciliari", interactive=False, path=f"{grid}/item_0/prisoner_data/type"),
            RawNode(6, "imprisoned_time", "CPdxGuiTextbox", WidgetKind.LABEL, "2 anni in prigione", interactive=False, path=f"{grid}/item_0/prisoner_data/imprisoned_time"),
            RawNode(7, "lock_from_mass_actions", "CPdxGuiCheckButton", WidgetKind.TOGGLE, "", selected=True, path=f"{grid}/item_0/prisoner_data/lock_from_mass_actions"),
            # Mass prison buttons outside /characters_grid/
            RawNode(10, "ransom", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path="/windows_layer/court_window/bottom_bar/ransom"),
            RawNode(11, "release", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path="/windows_layer/court_window/bottom_bar/release"),
            RawNode(12, "execute", "CPdxGuiPushButton", WidgetKind.BUTTON, "", path="/windows_layer/court_window/bottom_bar/execute"),
        )
        screen = classify_containers((RawContainer(300, "windows_layer", "court_window", courtier_nodes),), include_labels=False)[0][0]
        main_labels = [w.label for w in screen.all_items if w.zone_key == "main"]
        portrait_lbl = next(l for l in main_labels if l.startswith("Marco"))
        self.assertIn("33 anni", portrait_lbl)
        self.assertIn("Fede Cattolica", portrait_lbl)
        self.assertIn("Agli arresti domiciliari", portrait_lbl)
        self.assertIn("2 anni in prigione", portrait_lbl)
        self.assertIn("escluso da azioni di massa", portrait_lbl)
        self.assertIn("vassallo potente", portrait_lbl)
        self.assertIn("Escludi Marco dalle azioni di massa", main_labels)
        self.assertIn("Riscatta tutti", main_labels)
        self.assertIn("Libera tutti", main_labels)
        self.assertIn("Giustizia tutti", main_labels)


if __name__ == "__main__":
    unittest.main()
