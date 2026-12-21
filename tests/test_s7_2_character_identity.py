"""S7.2 — binding Character, identità del soggetto e dei ritratti."""
from pathlib import Path
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

addon = str(Path(__file__).resolve().parents[1] / "addon")
if addon not in sys.path:
    sys.path.insert(0, addon)

from appModules.ck3_core.models import RawContainer, RawNode, WidgetKind
from appModules.ck3_core.screen_classifier import classify_containers
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider
from appModules.ck3_platform.pdxgui_structures import extract_widget_datacontext


def _make_reader_stub(data: dict[int, bytes], pool_objs: dict[int, int]) -> PdxGuiMemoryProvider:
    reader = PdxGuiMemoryProvider(pid=0)
    reader._validated_base = 0x100000
    reader._dc_available = reader._snap_cache_active = True
    reader._off_data_handler = 0
    reader._off_flags = 8
    reader._mask_hidden = 1
    reader._mask_disabled = 2
    reader._mask_transparent = 4
    reader._off_name = 16
    reader._off_local_x = 48
    reader._dc_char_id_off = 24
    reader._dc_char_mag_off = 28
    reader._dc_char_mag_val = 0x43686172
    reader._dc_char_pool_rva = 100
    reader._dc_offsets = {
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
    reader._dc_type_names = ("_null_type_", "Character", "Title")
    reader._ensure_dc_type_names = lambda: reader._dc_type_names
    reader._snap_dc_pools = {100: (0x200000, 200)}
    reader._backend = SimpleNamespace(read_bytes=lambda ptr, n: data.get(ptr, b"")[:n])
    reader._resolve_dc_pool_obj = lambda rva, h, *_: pool_objs.get(h, 0)
    return reader


class TestCharacterIdentity(unittest.TestCase):
    def test_pooled_identity_and_conflicts(self):
        handle = 0x01000002
        obj = 0x300000
        magic = 0x43686172
        data = {
            obj: bytes(24) + struct.pack("<II", handle, magic),
            obj + 24: struct.pack("<I", handle),
            obj + 1024 + 24: struct.pack("<I", handle),
        }
        reader = _make_reader_stub(data, {handle: obj})

        def resolve(*bindings):
            reader._snap_dc_char_id_cache.clear()
            reader._snap_dh_buf_cache.clear()
            with patch("appModules.ck3_platform.pdxgui_reader.extract_widget_datacontext", return_value=list(bindings)):
                return reader._widget_character_id(struct.pack("<Q", 0x400000))

        self.assertIsNone(resolve(("Title", 0, handle)))
        self.assertEqual(resolve(("Character", obj, 0), ("Character", 0, handle)), handle)
        self.assertEqual(resolve(("Character", 0, 2)), 0)
        self.assertEqual(resolve(("Character", obj + 1024, 0)), 0)
        self.assertEqual(resolve(("Character", 0, 0xFFFFFFFF)), 0)
        self.assertEqual(resolve(("Character", 0, 0)), 0)
        reader._resolve_dc_pool_obj = lambda *_: 0
        self.assertEqual(resolve(("Character", obj, 0)), 0)
        self.assertEqual(reader._unique_character_id([handle, handle]), handle)
        self.assertEqual(reader._unique_character_id([handle, 0]), 0)
        self.assertEqual(reader._unique_character_id([handle, 3]), 0)

    def test_walk_container_inherits_character_window_root_and_vassal_rows(self):
        # Struttura fedele a window_character.gui:
        # character_window (depth=0, Character=61052)
        #   -> tutorial_highlight_main_character_button (no own binding)
        #      -> portrait_btn (CGuiPortraitButton, no own binding -> eredita 61052)
        #   -> widget_vassal_list_item (Character=77)
        #      -> vassal_portrait (CGuiPortraitButton, no own binding -> eredita 77)
        #   -> empty_slot (Character=0 invalido via include_invalid -> 0, NON eredita 61052)
        #      -> empty_portrait (CGuiPortraitButton -> 0)
        subj_id, vassal_id = 61052, 77
        subj_obj, vassal_obj = 0x500000, 0x510000
        magic = 0x43686172

        def make_ctx(entries):
            buf = bytearray(len(entries) * 0x50)
            for idx, (var_idx, ptr_or_fn, tid) in enumerate(entries):
                base = idx * 0x50
                struct.pack_into("<b", buf, base + 0x40, var_idx)
                struct.pack_into("<i", buf, base + 0x48, tid)
                if var_idx in (0, 1):
                    struct.pack_into("<Q", buf, base + 0x00, ptr_or_fn)
                else:
                    struct.pack_into("<Q", buf, base + 0x38, ptr_or_fn)
            return bytes(buf)

        data = {
            subj_obj + 24: struct.pack("<I", subj_id),
            vassal_obj + 24: struct.pack("<I", vassal_id),
            0x600000: struct.pack("<Qi", 0x600100, 1),
            0x600100: make_ctx([(0, subj_obj, 1)]),
            0x610000: struct.pack("<Qi", 0x610100, 1),
            0x610100: make_ctx([(0, vassal_obj, 1)]),
            # Slot vuoto reale CK3 1.21.2: var_idx=2 con func_impl che punta a handle=0xFFFFFFFF
            0x620000: struct.pack("<Qi", 0x620100, 1),
            0x620100: make_ctx([(2, 0x620200, 1)]),
            0x620200: bytes(0x18) + struct.pack("<I", 0xFFFFFFFF),
            # Slot esplicito nullo: var_idx=1 con raw_ptr=0
            0x630000: struct.pack("<Qi", 0x630100, 1),
            0x630100: make_ctx([(1, 0, 1)]),
            # Riferimento ereditato (es. CGuiPortraitButton): var_idx=0 con raw_ptr=0
            0x640000: struct.pack("<Qi", 0x640100, 1),
            0x640100: make_ctx([(0, 0, 1)]),
        }
        # Verifica anche extract_widget_datacontext(..., include_invalid=True) su slot nullo vs ereditato
        invalid_ctx = extract_widget_datacontext(
            struct.pack("<Q", 0x620000),
            lambda p, n: data.get(p, b"")[:n],
            ("_null_type_", "Character", "Title"),
            {"data_handler_ptr": 0, "dh_ctx_arr": 0, "dh_ctx_cnt": 8},
            include_invalid=True,
        )
        self.assertEqual(invalid_ctx, [("Character", 0, 0)])
        explicit_null_ctx = extract_widget_datacontext(
            struct.pack("<Q", 0x630000),
            lambda p, n: data.get(p, b"")[:n],
            ("_null_type_", "Character", "Title"),
            {"data_handler_ptr": 0, "dh_ctx_arr": 0, "dh_ctx_cnt": 8},
            include_invalid=True,
        )
        self.assertEqual(explicit_null_ctx, [("Character", 0, 0)])
        inherited_ref_ctx = extract_widget_datacontext(
            struct.pack("<Q", 0x640000),
            lambda p, n: data.get(p, b"")[:n],
            ("_null_type_", "Character", "Title"),
            {"data_handler_ptr": 0, "dh_ctx_arr": 0, "dh_ctx_cnt": 8},
            include_invalid=True,
        )
        self.assertEqual(inherited_ref_ctx, [])

        reader = _make_reader_stub(data, {subj_id: subj_obj, vassal_id: vassal_obj})
        widgets = {
            1: (struct.pack("<Q", 0x600000), "CPdxGuiWidget", "character_window", [2, 4, 6, 8]),
            2: (struct.pack("<Q", 0), "CPdxGuiWidget", "tutorial_highlight_main_character_button", [3]),
            3: (struct.pack("<Q", 0), "CGuiPortraitButton", "main_portrait", []),
            4: (struct.pack("<Q", 0x610000), "CPdxGuiWidget", "widget_vassal_list_item", [5, 9]),
            5: (struct.pack("<Q", 0), "CGuiPortraitButton", "vassal_portrait", []),
            6: (struct.pack("<Q", 0x620000), "CPdxGuiWidget", "empty_slot", [7]),
            7: (struct.pack("<Q", 0), "CGuiPortraitButton", "empty_portrait", []),
            8: (struct.pack("<Q", 0x640000), "CGuiPortraitButton", "main_inherited_portrait", []),
            9: (struct.pack("<Q", 0x640000), "CGuiPortraitButton", "vassal_inherited_portrait", []),
        }
        reader._read_widget = lambda p: (widgets[p][0], widgets[p][1])
        reader._read_std_str = lambda wb, off: next(
            (v[2] for v in widgets.values() if v[0] is wb), ""
        )
        reader._read_local_rect = lambda wb: (0.0, 0.0, 40.0, 40.0)
        reader._get_children = lambda wb: next(
            (v[3] for v in widgets.values() if v[0] is wb), []
        )
        reader._read_widget_tooltip = lambda *a, **kw: ("", False)
        reader._read_widget_shortcut = lambda *a, **kw: ""
        reader._is_widget_selected = lambda *a, **kw: False
        reader._read_widget_coa = lambda *a, **kw: None
        reader._read_widget_datacontext = lambda *a, **kw: ""

        # Riscriviamo _read_widget per restituire buffer >= 64 byte con flags=0
        padded = {
            k: (wb + bytes(64 - len(wb)), cls, nm, ch)
            for k, (wb, cls, nm, ch) in widgets.items()
        }
        reader._read_widget = lambda p: (padded[p][0], padded[p][1])
        reader._read_std_str = lambda wb, off: next((v[2] for v in padded.values() if v[0] is wb), "")
        reader._get_children = lambda wb: next((v[3] for v in padded.values() if v[0] is wb), [])

        nodes, shortcuts, absorbed, visited = [], [], set(), set()
        subj_out, fb_out = [], []
        reader._walk_container_nodes(
            1, 1.0, 0.0, 0.0, "/middle", nodes, shortcuts, absorbed, visited,
            subject_char_out=subj_out, fallback_subject_ids=fb_out, depth=0,
        )
        self.assertEqual(reader._unique_character_id(subj_out or fb_out), subj_id)
        by_name = {n.name: n for n in nodes}
        self.assertEqual(by_name["main_portrait"].character_id, subj_id)
        self.assertEqual(by_name["main_inherited_portrait"].character_id, subj_id)
        self.assertEqual(by_name["vassal_portrait"].character_id, vassal_id)
        self.assertEqual(by_name["vassal_inherited_portrait"].character_id, vassal_id)
        self.assertEqual(by_name["empty_portrait"].character_id, 0)

    def test_subject_separate_from_vassal(self):
        path = "/middle/character_window"
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextBox", WidgetKind.LABEL, "Re", interactive=False, path=path + "/character_info/character_name"),
            RawNode(2, "vassals_button", "CPdxGuiPushButton", WidgetKind.TAB, "Sudditi", selected=True, path=path + "/tabs/vassals_button"),
            RawNode(3, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Duca Ugo", path=path + "/character_list/CPdxGuiFixedGridBox/CGuiPortraitButton", character_id=77),
        )
        container = RawContainer(30, "middle", "character_window", nodes, subject_char_id=42)
        screen = classify_containers((container,), include_labels=False)[0][0]
        self.assertEqual(screen.subject_char_id, 42)
        self.assertEqual(next(w for w in screen.all_items if w.widget_id == 3).character_id, 77)
