"""S7.2 — binding Character, identità del soggetto e dei ritratti."""
from pathlib import Path
import struct
import sys
import unittest
from types import SimpleNamespace

addon = str(Path(__file__).resolve().parents[1] / "addon")
if addon not in sys.path:
    sys.path.insert(0, addon)

from appModules.ck3_core.models import RawContainer, RawNode, WidgetKind
from appModules.ck3_core.screen_classifier import classify_containers
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider


class TestCharacterIdentity(unittest.TestCase):
    def test_pooled_identity_and_conflicts(self):
        reader = object.__new__(PdxGuiMemoryProvider)
        reader._validated_base = 0x100000
        reader._dc_available = reader._snap_cache_active = True
        reader._off_data_handler = 0
        reader._dc_char_id_off = 24
        reader._dc_char_mag_off = 28
        reader._dc_char_mag_val = magic = 0x43686172
        reader._dc_char_pool_rva = 100
        reader._snap_dc_pools = {100: (0x200000, 10)}
        reader._snap_dc_dh_cache = {}
        handle = 0x01000002
        obj = 0x300000
        data = {
            0x200020: bytes(8) + struct.pack("<Q", obj),
            obj: bytes(24) + struct.pack("<II", handle, magic),
            obj + 24: struct.pack("<I", handle),
            obj + 1024 + 24: struct.pack("<I", handle),
        }
        reader._backend = SimpleNamespace(read_bytes=lambda ptr, n: data.get(ptr, b"")[:n])

        def resolve(*bindings):
            reader._snap_dc_dh_cache[0x400000] = bindings
            return reader._widget_character_id(struct.pack("<Q", 0x400000))

        self.assertIsNone(resolve(("Title", 0, handle)))
        self.assertEqual(resolve(("Character", obj, 0), ("Character", 0, handle)), handle)
        self.assertEqual(resolve(("Character", 0, 2)), 0)
        self.assertEqual(resolve(("Character", obj + 1024, 0)), 0)
        self.assertEqual(resolve(("Character", 0, 0xFFFFFFFF)), 0)
        data[obj] = bytes(24) + struct.pack("<II", handle, 0)
        self.assertEqual(resolve(("Character", obj, 0)), 0)
        self.assertEqual(reader._unique_character_id([handle, handle]), handle)
        self.assertEqual(reader._unique_character_id([handle, 0]), 0)
        self.assertEqual(reader._unique_character_id([handle, 3]), 0)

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
