# -*- coding: UTF-8 -*-
"""Regression tests for CK3 Next Gen v1.6.2 (feed filtering, shortcut/tooltip latency, and size cache)."""

from __future__ import annotations

import configparser
from pathlib import Path
import struct
import sys
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ADDON_ROOT = TESTS_DIR.parent / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.models import RawContainer, RawNode, ScreenPoint, WidgetKind  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from appModules.ck3_platform.pdxgui_structures import extract_tooltip_metadata, read_shortcut_table  # noqa: E402


class FakeMemoryReader:
    """In-memory sparse address reader counting Win32 RPM-equivalent reads."""

    def __init__(self) -> None:
        self.mem: dict[int, bytearray] = {}
        self.reads: int = 0

    def write(self, addr: int, data: bytes) -> None:
        self.mem[addr] = bytearray(data)

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        self.reads += 1
        for base, buf in self.mem.items():
            if base <= addr and addr + size <= base + len(buf):
                off = addr - base
                return bytes(buf[off : off + size])
        return None


def _pack_std_str(text: str, *, heap_ptr: int = 0, mem: FakeMemoryReader | None = None) -> bytes:
    raw = text.encode("utf-8")
    if len(raw) <= 15:
        padded = raw + b"\x00" * (16 - len(raw))
        return padded + struct.pack("<QQ", len(raw), 15)
    assert mem is not None and heap_ptr > 0
    mem.write(heap_ptr, raw + b"\x00")
    return struct.pack("<Q8xQQ", heap_ptr, len(raw), len(raw) + 1)


def _feed_node(
    wid: int,
    name: str,
    label: str,
    path: str,
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name="CPdxGuiTextbox",
        kind=WidgetKind.LABEL,
        label=label,
        client_point=ScreenPoint(100.0, 100.0),
        enabled=True,
        path=path,
    )


class TestV162FeedFilteringLatencyAndShadowedLoc(unittest.TestCase):
    def test_version_162_consistent(self) -> None:
        self.assertEqual(ADDON_VERSION, "2.0.0")
        cp = configparser.ConfigParser()
        cp.read_string("[addon]\n" + (TESTS_DIR.parent / "addon" / "manifest.ini").read_text(encoding="utf-8"))
        self.assertEqual(cp["addon"]["version"], "2.0.0")

    def test_extract_live_hud_telemetry_filters_opinion_badges_and_groups_cards(self) -> None:
        nodes = (
            _feed_node(1, "title", "Matrimonio concluso", "/message_feed_widget/vbox/card_0/header/title"),
            _feed_node(2, "date", "8 Giugno", "/message_feed_widget/vbox/card_0/header/date"),
            _feed_node(
                3,
                "text",
                "Il tuo figlio, Costantzu, ha sposato Zorana Potocnik",
                "/message_feed_widget/vbox/card_0/message_feed_text_area/text_and_icons/text",
            ),
            _feed_node(4, "opinion", "-9", "/message_feed_widget/vbox/card_0/message_feed_text_area/portrait_left/opinion"),
            _feed_node(5, "opinion", "+99", "/message_feed_widget/vbox/card_0/message_feed_text_area/portrait_right/opinion"),
            _feed_node(6, "date", "7 Giugno", "/message_feed_widget/vbox/card_only_date/header/date"),
            _feed_node(7, "loose_badge", "-7", "/message_feed_widget/vbox/loose_badge"),
            _feed_node(8, "loose_badge", "+100", "/message_feed_widget/vbox/loose_badge"),
            _feed_node(9, "loose_msg", "Tregua firmata con Pisa", "/message_feed_widget/vbox/loose_msg"),
            _feed_node(10, "action_icon", "", "/ingame_topbar/alert_items/action_icon"),
        )
        # Re-mark alert node interactive on separate container
        alert_node = RawNode(
            widget_id=10,
            name="action_icon",
            class_name="CPdxGuiButton",
            kind=WidgetKind.BUTTON,
            label="Avviso",
            client_point=ScreenPoint(50.0, 20.0),
            interactive=True,
            enabled=True,
        )
        containers = [
            RawContainer(container_id=100, layer_name="hud", root_name="message_feed_widget", nodes=nodes[:-1]),
            RawContainer(container_id=101, layer_name="hud", root_name="ingame_topbar", nodes=(alert_node,)),
        ]
        feed, alerts = PdxGuiMemoryProvider._extract_live_hud_telemetry(containers)
        self.assertEqual(alerts, 1)
        self.assertEqual(
            feed,
            (
                "Matrimonio concluso: Il tuo figlio, Costantzu, ha sposato Zorana Potocnik (8 Giugno)",
                "Tregua firmata con Pisa",
            ),
        )

    def test_read_shortcut_table_incremental_entry_cache_and_eviction(self) -> None:
        mem = FakeMemoryReader()
        mgr_ptr = 0x100000
        arr_ptr = 0x200000
        e1, c1 = 0x300000, 0x310000
        e2, c2 = 0x300100, 0x310100
        e3, c3 = 0x300200, 0x310200

        # ShortcutManager: entries_off=0x68 (ptr, pad, cap, pad? read arr_ptr at 0x68, count at 0x74)
        mgr_buf = bytearray(0x80)
        struct.pack_into("<QI", mgr_buf, 0x68, arr_ptr, 8)
        struct.pack_into("<I", mgr_buf, 0x74, 2)
        mem.write(mgr_ptr, mgr_buf)

        def write_entry(eptr: int, cptr: int, sdl_key: int, mod_mask: int) -> None:
            eb = bytearray(0x14)
            struct.pack_into("<QII", eb, 0x00, cptr, 1, 1)
            mem.write(eptr, eb)
            mem.write(cptr, struct.pack("<iI", sdl_key, mod_mask))

        write_entry(e1, c1, ord("f"), 0x0100)  # Alt + F
        write_entry(e2, c2, 0x0D, 0)  # Invio
        mem.write(arr_ptr, struct.pack("<QQQ", e1, e2, e3))

        entry_cache: dict[int, str] = {}
        t1 = read_shortcut_table(mem.read_bytes, mgr_ptr, entry_cache=entry_cache)
        self.assertEqual(t1, {0: "Alt più F", 1: "Invio"})
        self.assertEqual(len(entry_cache), 2)
        reads_initial = mem.reads
        self.assertEqual(reads_initial, 6)  # mgr + ptrs + 2*(entry + combos)

        # Simulate sc_cnt growth (3rd dynamic shortcut) while first two entries unchanged
        struct.pack_into("<I", mgr_buf, 0x74, 3)
        mem.write(mgr_ptr, mgr_buf)
        write_entry(e3, c3, ord("r"), 0x0100)  # Alt + R
        mem.reads = 0
        t2 = read_shortcut_table(mem.read_bytes, mgr_ptr, entry_cache=entry_cache)
        self.assertEqual(t2, {0: "Alt più F", 1: "Invio", 2: "Alt più R"})
        # Only mgr, ptrs, and NEW e3 (entry + combo) read -> 4 reads total
        self.assertEqual(mem.reads, 4)

        # Overflow >= 8192 clears entry_cache cleanly before re-populating
        for fake_p in range(0x500000, 0x500000 + 8192):
            entry_cache[fake_p] = "X"
        t3 = read_shortcut_table(mem.read_bytes, mgr_ptr, entry_cache=entry_cache)
        self.assertEqual(t3, {0: "Alt più F", 1: "Invio", 2: "Alt più R"})
        self.assertEqual(len(entry_cache), 3)

    def test_tooltip_metadata_fast_paths_and_widget_size_cache_eviction(self) -> None:
        offsets = {
            "flags_d1": 0xD1,
            "tooltip_enabled_mask": 0x40,
            "tooltip_info_ptr": 0x200,
            "tooltip_desc_ptr": 0x208,
            "data_handler_ptr": 0xE0,
            "widget_pre_cb_ptr": 0x88,
            "widget_pre_cb_cnt": 0x94,
            "data_handler_lazy_tt_count": 0x38,
            "tooltip_obj_main_stdstr": 0x10,
            "tooltip_obj_delayed_stdstr": 0x30,
            "tooltip_obj_disabled_stdstr": 0x50,
        }

        mem = FakeMemoryReader()
        wb = bytearray(0x220)
        # 1. pre_cb active -> 0 reads
        struct.pack_into("<Q", wb, 0x88, 0x400000)
        struct.pack_into("<I", wb, 0x94, 1)
        tip, has_tt = extract_tooltip_metadata(bytes(wb), True, True, mem.read_bytes, lambda b, o: None, offsets)
        self.assertEqual((tip, has_tt, mem.reads), ("", True, 0))

        # 2. strict_presence + tt_enabled=False -> 0 reads even with tt_ptr/dh_ptr set
        wb = bytearray(0x220)
        wb[0xD1] = 0x00
        struct.pack_into("<Q", wb, 0x200, 0x400000)
        struct.pack_into("<Q", wb, 0xE0, 0x500000)
        tip2, has_tt2 = extract_tooltip_metadata(bytes(wb), True, True, mem.read_bytes, lambda b, o: None, offsets)
        self.assertEqual((tip2, has_tt2, mem.reads), ("", False, 0))

        # 3. tt_desc != 0 -> 0 reads
        wb[0xD1] = 0x40
        struct.pack_into("<Q", wb, 0x208, 0x450000)
        tip3, has_tt3 = extract_tooltip_metadata(bytes(wb), True, True, mem.read_bytes, lambda b, o: None, offsets)
        self.assertEqual((tip3, has_tt3, mem.reads), ("", True, 0))

        # 4. lazy_cnt > 0 -> reads dh_ptr only (1 read), skips tt_ptr
        wb = bytearray(0x220)
        wb[0xD1] = 0x40
        struct.pack_into("<Q", wb, 0x200, 0x400000)
        struct.pack_into("<Q", wb, 0xE0, 0x500000)
        dh = bytearray(0x60)
        struct.pack_into("<I", dh, 0x38, 2)
        mem.write(0x500000, dh)
        tip4, has_tt4 = extract_tooltip_metadata(bytes(wb), True, True, mem.read_bytes, lambda b, o: None, offsets)
        self.assertEqual((tip4, has_tt4, mem.reads), ("", True, 1))

        # 5. Static tooltip with enabled=True reads main_str only
        mem.reads = 0
        struct.pack_into("<I", dh, 0x38, 0)
        mem.write(0x500000, dh)
        tt_obj = bytearray(0x70)
        tt_obj[0x10 : 0x10 + 32] = _pack_std_str("Apri Mercato")
        mem.write(0x400000, tt_obj)

        def fake_read_std(buf: bytes, off: int) -> str | None:
            if len(buf) < off + 32:
                return None
            sz, cap = struct.unpack_from("<QQ", buf, off + 16)
            if cap == 15 and sz <= 15:
                return buf[off : off + sz].decode("utf-8")
            return ""

        tip5, has_tt5 = extract_tooltip_metadata(bytes(wb), True, True, mem.read_bytes, fake_read_std, offsets)
        self.assertEqual((tip5, has_tt5, mem.reads), ("Apri Mercato", True, 2))

        # 6. _widget_size_cache eviction at >= 8192
        class StubBackend:
            def __init__(self) -> None:
                self.mem: dict[int, bytes] = {}

            def read_bytes(self, addr: int, size: int) -> bytes | None:
                b = self.mem.get(addr)
                if b is None or len(b) < size:
                    return None
                return b[:size]

        be = StubBackend()
        prov = PdxGuiMemoryProvider(backend=be)
        vt = 0x999000
        prov._vtable_map[vt] = "CPdxGuiTextbox"
        wptr = 0x800000
        wbytes = bytearray(0x480)
        struct.pack_into("<Q", wbytes, 0, vt)
        be.mem[wptr] = bytes(wbytes)
        for idx in range(8192):
            prov._widget_size_cache[0x1000000 + idx] = 0x480
        wb_out, cls_out = prov._read_widget(wptr)
        self.assertIsNotNone(wb_out)
        self.assertEqual(cls_out, "CPdxGuiTextbox")
        self.assertEqual(len(prov._widget_size_cache), 1)
        self.assertEqual(prov._widget_size_cache[wptr], 0x480)


if __name__ == "__main__":
    unittest.main()
