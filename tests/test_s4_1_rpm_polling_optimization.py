# -*- coding: UTF-8 -*-
"""Test unitari per S4.1 — Ottimizzazione prestazioni interrogazione RAM (PT-CK3-NG-S4.1-20261217)."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_platform.pdxgui_reader import (  # noqa: E402
    DEFAULT_SCHEMA_PATH,
    PdxGuiMemoryProvider,
)
from appModules.ck3_platform.pdxgui_structures import (  # noqa: E402
    extract_tooltip_metadata,
    extract_widget_datacontext,
)


class CountingMemoryBackend:
    """Fake backend in-memory con contatore granulare di chiamate read_bytes."""

    def __init__(self, *, pid: int = 4242, exe_base: int = 0x140000000) -> None:
        self.pid = pid
        self.exe_base = exe_base
        self.exe_path = ""
        self.attached = True
        self.closed = False
        self.strict_tooltip_presence = True
        self._mem: dict[int, bytearray] = {}
        self._next_heap = 0x22000000000
        self.reads: list[tuple[int, int]] = []

    def ensure_attached(self) -> bool:
        return self.attached

    def close(self) -> None:
        self.closed = True

    def alloc(self, size: int) -> int:
        addr = self._next_heap
        self._mem[addr] = bytearray(size)
        self._next_heap += (size + 0xFF) & ~0xFF
        return addr

    def write_u64(self, addr: int, off: int, val: int) -> None:
        struct.pack_into("<Q", self._mem[addr], off, val)

    def write_u32(self, addr: int, off: int, val: int) -> None:
        struct.pack_into("<I", self._mem[addr], off, val)

    def write_i32(self, addr: int, off: int, val: int) -> None:
        struct.pack_into("<i", self._mem[addr], off, val)

    def write_f32(self, addr: int, off: int, val: float) -> None:
        struct.pack_into("<f", self._mem[addr], off, val)

    def write_u8(self, addr: int, off: int, val: int) -> None:
        self._mem[addr][off] = val & 0xFF

    def write_std_str(self, addr: int, off: int, text: str) -> None:
        raw = text.encode("utf-8")
        if len(raw) <= 15:
            self._mem[addr][off : off + len(raw)] = raw
            self._mem[addr][off + len(raw)] = 0
            struct.pack_into("<Q", self._mem[addr], off + 0x10, len(raw))
            struct.pack_into("<Q", self._mem[addr], off + 0x18, 15)
        else:
            buf_ptr = self.alloc(len(raw) + 16)
            self._mem[buf_ptr][: len(raw)] = raw
            self._mem[buf_ptr][len(raw)] = 0
            struct.pack_into("<Q", self._mem[addr], off, buf_ptr)
            struct.pack_into("<Q", self._mem[addr], off + 0x10, len(raw))
            struct.pack_into("<Q", self._mem[addr], off + 0x18, len(raw) + 15)

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        self.reads.append((addr, size))
        for base, buf in self._mem.items():
            if base <= addr < base + len(buf):
                off = addr - base
                end = min(len(buf), off + size)
                return bytes(buf[off:end])
        return None


def _read_std_str(buf: bytes, off: int) -> str | None:
    if len(buf) < off + 0x20:
        return None
    length, cap = struct.unpack_from("<QQ", buf, off + 0x10)
    if length == 0 or length > 512 or cap < length:
        return ""
    if cap <= 15:
        return buf[off : off + length].decode("utf-8", errors="ignore")
    return None


def _make_provider() -> tuple[PdxGuiMemoryProvider, CountingMemoryBackend]:
    backend = CountingMemoryBackend()
    provider = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, backend=backend)
    return provider, backend


class TestS41RpmPollingOptimization(unittest.TestCase):
    """Copertura completa degli 8 gruppi di test del piano S4.1."""

    def test_1_dh_buf_cache_reused_between_tooltip_and_datacontext(self) -> None:
        backend = CountingMemoryBackend()
        dh_ptr = backend.alloc(0x100)
        ctx_arr = backend.alloc(0x100)
        tt_ptr = backend.alloc(0x80)
        wb = bytearray(0x220)

        struct.pack_into("<Q", wb, 0xE0, dh_ptr)
        struct.pack_into("<Q", wb, 0x200, tt_ptr)
        wb[0xD1] = 0x40  # flags_d1 & tooltip_enabled_mask

        backend.write_u32(dh_ptr, 0x40, 0)
        backend.write_u64(dh_ptr, 0xA8, ctx_arr)
        backend.write_i32(dh_ptr, 0xB4, 1)

        raw_ctx = 0x23000010000
        backend.write_u64(ctx_arr, 0x00, raw_ctx)
        backend.write_i32(ctx_arr, 0x40, 0)  # var_idx = 0 (raw_ptr)
        backend.write_i32(ctx_arr, 0x48, 0)

        raw_tip = b"Tooltip attivo"
        backend._mem[tt_ptr][0x10 : 0x10 + len(raw_tip)] = raw_tip
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x20, len(raw_tip))
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x28, 15)

        tt_offsets = {
            "flags_d1": 0xD1,
            "tooltip_enabled_mask": 0x40,
            "tooltip_info_ptr": 0x200,
            "tooltip_desc_ptr": 0x208,
            "data_handler_ptr": 0xE0,
            "data_handler_lazy_tt_count": 0x40,
            "tooltip_obj_main_stdstr": 0x10,
            "tooltip_obj_delayed_stdstr": 0x30,
            "tooltip_obj_disabled_stdstr": 0x50,
        }
        dc_offsets = {
            "data_handler_ptr": 0xE0,
            "dh_ctx_arr": 0xA8,
            "dh_ctx_cnt": 0xB4,
            "ctx_stride": 0x50,
            "ctx_raw_ptr": 0x00,
            "ctx_func_impl_ptr": 0x38,
            "ctx_func_handle_off": 0x18,
            "ctx_var_idx": 0x40,
            "ctx_type_id": 0x48,
        }
        dh_lazy_cache: dict[int, int] = {}
        dh_buf_cache: dict[int, bytes] = {}
        tt_cache: dict[tuple[int, bool], str] = {}

        tip, has_tt = extract_tooltip_metadata(
            bytes(wb),
            True,
            True,
            backend.read_bytes,
            _read_std_str,
            tt_offsets,
            dh_lazy_cache=dh_lazy_cache,
            dh_buf_cache=dh_buf_cache,
            tt_cache=tt_cache,
        )
        entries = extract_widget_datacontext(
            bytes(wb),
            backend.read_bytes,
            ("Character",),
            dc_offsets,
            dh_buf_cache=dh_buf_cache,
        )

        self.assertEqual(tip, "Tooltip attivo")
        self.assertTrue(has_tt)
        self.assertEqual(entries, [("Character", raw_ctx, 0)])
        dh_reads = [(a, s) for a, s in backend.reads if a == dh_ptr]
        self.assertEqual(len(dh_reads), 1)
        self.assertGreaterEqual(dh_reads[0][1], 0xB8)
        self.assertEqual(dh_lazy_cache.get(dh_ptr), 0)

    def test_2_tt_cache_hits_and_preserves_own_has_tt_by_widget_flags(self) -> None:
        backend = CountingMemoryBackend()
        tt_ptr = backend.alloc(0x80)
        main_txt = b"Azione valida"
        dis_txt = b"Bloccata"
        backend._mem[tt_ptr][0x10 : 0x10 + len(main_txt)] = main_txt
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x20, len(main_txt))
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x28, 15)
        backend._mem[tt_ptr][0x50 : 0x50 + len(dis_txt)] = dis_txt
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x60, len(dis_txt))
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x68, 15)

        tt_offsets = {
            "flags_d1": 0xD1,
            "tooltip_enabled_mask": 0x40,
            "tooltip_info_ptr": 0x200,
            "tooltip_desc_ptr": 0x208,
            "data_handler_ptr": 0xE0,
            "data_handler_lazy_tt_count": 0x40,
            "tooltip_obj_main_stdstr": 0x10,
            "tooltip_obj_delayed_stdstr": 0x30,
            "tooltip_obj_disabled_stdstr": 0x50,
        }
        wb_on = bytearray(0x220)
        struct.pack_into("<Q", wb_on, 0x200, tt_ptr)
        wb_on[0xD1] = 0x40

        wb_off = bytearray(0x220)
        struct.pack_into("<Q", wb_off, 0x200, tt_ptr)
        wb_off[0xD1] = 0x00  # tt_enabled False sul secondo widget

        tt_cache: dict[tuple[int, bool], str] = {}
        tip1, has1 = extract_tooltip_metadata(
            bytes(wb_on), True, False, backend.read_bytes, _read_std_str, tt_offsets, tt_cache=tt_cache
        )
        tip2, has2 = extract_tooltip_metadata(
            bytes(wb_off), True, False, backend.read_bytes, _read_std_str, tt_offsets, tt_cache=tt_cache
        )
        tip3, has3 = extract_tooltip_metadata(
            bytes(wb_on), False, False, backend.read_bytes, _read_std_str, tt_offsets, tt_cache=tt_cache
        )

        self.assertEqual((tip1, has1), ("Azione valida", True))
        self.assertEqual((tip2, has2), ("Azione valida", False))
        self.assertEqual((tip3, has3), ("Bloccata", True))
        tt_reads = [a for a, _ in backend.reads if a == tt_ptr]
        self.assertEqual(len(tt_reads), 2)

    def test_3_lookup_coa_by_id_batch_probe_and_wrap_around(self) -> None:
        provider, backend = _make_provider()
        mask = 15  # 16 slot primari + coda lineare overflow
        max_probe_dist = 4
        buckets = backend.alloc((16 + max_probe_dist) * 0x18)
        provider._snap_coa_mgr_table = (buckets, mask, max_probe_dist)
        target_coa = 0x24000050000

        def _fnv_slot(c: int) -> int:
            h = 0x811C9DC5
            for b in struct.pack("<I", c):
                h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
            return h & mask

        cid = next(c for c in range(1, 500) if _fnv_slot(c) == 15)  # home slot 15 -> overflow lineare su 16 e 17

        backend.write_u8(buckets, 15 * 0x18 + 0x04, 1)
        backend.write_u32(buckets, 15 * 0x18 + 0x08, 99)
        backend.write_u64(buckets, 15 * 0x18 + 0x10, 0x24000010000)
        backend.write_u8(buckets, 16 * 0x18 + 0x04, 2)
        backend.write_u32(buckets, 16 * 0x18 + 0x08, 88)
        backend.write_u64(buckets, 16 * 0x18 + 0x10, 0x24000020000)
        backend.write_u8(buckets, 17 * 0x18 + 0x04, 3)
        backend.write_u32(buckets, 17 * 0x18 + 0x08, cid)
        backend.write_u64(buckets, 17 * 0x18 + 0x10, target_coa)

        found = provider._lookup_coa_by_id(cid)
        self.assertEqual(found, target_coa)
        self.assertLessEqual(len(backend.reads), 2)

    def test_4_read_coa_struct_description_batch_and_fallback(self) -> None:
        provider, backend = _make_provider()
        coa_ptr = backend.alloc(0x80)
        data_ptr = backend.alloc(0x120)
        ce_ptr = backend.alloc(3 * 0xA8)
        te_ptr = backend.alloc(2 * 0x48)

        backend.write_u64(coa_ptr, 0x40, data_ptr)
        backend.write_i32(coa_ptr, 0x4C, 1)

        backend.write_std_str(data_ptr, 0x00, "pattern.dds")
        backend.write_u64(data_ptr, 0xD0, ce_ptr)
        backend.write_i32(data_ptr, 0xDC, 2)
        backend.write_u64(data_ptr, 0xB8, te_ptr)
        backend.write_i32(data_ptr, 0xC4, 1)

        for i in range(2):
            backend.write_std_str(ce_ptr, i * 0xA8 + 0x00, f"lion_{i}.dds")
            backend.write_i32(ce_ptr, i * 0xA8 + 0x3C, 1)
        backend.write_std_str(te_ptr, 0x00, "cross.dds")
        backend.write_i32(te_ptr, 0x3C, 1)

        desc_batch = provider._read_coa_struct_description(coa_ptr)
        self.assertTrue(desc_batch)
        ce_reads = [s for a, s in backend.reads if a == ce_ptr]
        self.assertEqual(ce_reads, [2 * 0xA8])

        orig_read = backend.read_bytes

        def _truncated_batch_read(addr: int, size: int) -> bytes | None:
            if addr == ce_ptr and size > 0xA8:
                return orig_read(addr, 0x40)
            return orig_read(addr, size)

        backend.read_bytes = _truncated_batch_read  # type: ignore[method-assign]
        desc_fallback = provider._read_coa_struct_description(coa_ptr)
        self.assertEqual(desc_fallback, desc_batch)

    def test_5_subtree_has_coa_gfx_pre_filter_and_memoization(self) -> None:
        provider, backend = _make_provider()
        provider._snap_cache_active = True

        root = backend.alloc(0x200)
        child_text = backend.alloc(0x200)
        child_icon = backend.alloc(0x200)
        children_arr = backend.alloc(0x10)

        backend.write_u64(children_arr, 0x00, child_text)
        backend.write_u64(children_arr, 0x08, child_icon)
        backend.write_u64(root, provider._off_children_ptr, children_arr)
        backend.write_i32(root, provider._off_children_cap, 2)
        backend.write_i32(root, provider._off_children_cnt, 2)

        backend.write_u64(root, 0x00, 0x141000010)
        backend.write_u64(child_text, 0x00, 0x141000020)
        backend.write_u64(child_icon, 0x00, 0x141000030)

        gfx_calls: list[int] = []

        def _fake_rtti(vt: int) -> str:
            if vt == 0x141000020:
                return "CPdxGuiTextBox"
            return "CPdxGuiWidget"

        def _fake_gfx_cls(wb: bytes) -> str:
            vt = struct.unpack_from("<Q", wb, 0)[0]
            gfx_calls.append(vt)
            return "CGuiGfxTypeCoatOfArms" if vt == 0x141000030 else ""

        provider._resolve_rtti_class = _fake_rtti  # type: ignore[method-assign]
        provider._read_gfx_class = _fake_gfx_cls  # type: ignore[method-assign]

        self.assertTrue(provider._subtree_has_coa_gfx(root))
        self.assertEqual(gfx_calls, [0x141000030])
        self.assertTrue(provider._subtree_has_coa_gfx(root))
        self.assertEqual(gfx_calls, [0x141000030])

    def test_6_walk_container_nodes_lazy_gfx_and_absorbed_tooltip_exceptions(self) -> None:
        provider, backend = _make_provider()
        provider._snap_cache_active = True

        tt_ptr = backend.alloc(0x80)
        raw_tip = b"Statistica"
        backend._mem[tt_ptr][0x10 : 0x10 + len(raw_tip)] = raw_tip
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x20, len(raw_tip))
        struct.pack_into("<Q", backend._mem[tt_ptr], 0x28, 15)

        btn_ptr = backend.alloc(0x240)
        backend.write_u64(btn_ptr, 0x00, 0x141000100)
        backend.write_u8(btn_ptr, provider._off_flags, provider._mask_transparent)
        backend.write_f32(btn_ptr, provider._off_logical_w, 0.0)
        backend.write_f32(btn_ptr, provider._off_logical_h, 0.0)
        backend.write_std_str(btn_ptr, provider._off_name, "btn")

        stat_ptr = backend.alloc(0x240)
        backend.write_u64(stat_ptr, 0x00, 0x141000200)
        backend.write_u8(stat_ptr, provider._off_flags_d1, provider._mask_tooltip_enabled)
        backend.write_u64(stat_ptr, provider._off_tooltip_info, tt_ptr)
        backend.write_f32(stat_ptr, provider._off_logical_w, 100.0)
        backend.write_f32(stat_ptr, provider._off_logical_h, 30.0)
        backend.write_std_str(stat_ptr, provider._off_name, "stat")

        gfx_calls: list[int] = []
        provider._read_gfx_info = lambda wb: (gfx_calls.append(1), (None, ""))[1]  # type: ignore[method-assign]
        provider._resolve_rtti_class = lambda vt: (  # type: ignore[method-assign]
            "CPdxGuiPushButton" if vt == 0x141000100 else "CPdxGuiWidget"
        )

        nodes: list = []
        provider._walk_container_nodes(
            btn_ptr,
            1.0,
            0.0,
            0.0,
            "/root",
            nodes,
            [],
            {btn_ptr},
            set(),
            ancestor_has_tooltip=True,
        )
        self.assertEqual(gfx_calls, [])
        self.assertEqual([a for a, _ in backend.reads if a == tt_ptr], [])

        provider._collect_textbox_labels = lambda *args, **kwargs: ["Controllo 100"]  # type: ignore[method-assign]
        provider._walk_container_nodes(
            stat_ptr,
            1.0,
            0.0,
            0.0,
            "/holding_view/main/county_stats",
            nodes,
            [],
            {stat_ptr},
            set(),
            ancestor_has_tooltip=True,
        )
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0].name, "county_stat_card")
        self.assertEqual(nodes[0].static_tooltip, "Statistica")
        self.assertTrue(nodes[0].has_tooltip)

        # 3) CPdxGuiWidget non-county_stat_card (es. pillar_icon) preserva static_tooltip quando has_hitbox=True
        provider._snap_widget_cache.pop(stat_ptr, None)
        backend.write_std_str(stat_ptr, provider._off_name, "ethos")
        nodes_pillar: list = []
        provider._walk_container_nodes(
            stat_ptr,
            1.0,
            0.0,
            0.0,
            "/culture_window/cultural_pillars_block",
            nodes_pillar,
            [],
            set(),
            set(),
        )
        self.assertEqual(len(nodes_pillar), 1)
        self.assertEqual(nodes_pillar[0].name, "pillar_icon")
        self.assertEqual(nodes_pillar[0].static_tooltip, "Statistica")

    def test_7_read_scrollbar_metrics_hidden_skips_second_read(self) -> None:
        provider, backend = _make_provider()
        sb_ptr = backend.alloc(0x200)
        backend.write_u8(sb_ptr, provider._off_flags, provider._mask_hidden)

        short_wb = bytes(backend._mem[sb_ptr][:0x180])
        provider._read_widget = lambda ptr, max_size=0x200: (short_wb, "CPdxGuiScrollBar")  # type: ignore[method-assign]

        res = provider._read_scrollbar_metrics(sb_ptr)
        self.assertEqual(res, (False, 0.0, 0.0, 0.0, 0.0))
        self.assertEqual(backend.reads, [])

    def test_8_read_button_selected_checkbutton_skips_gfx_when_checked(self) -> None:
        provider, _backend = _make_provider()
        wb = bytearray(max(0x500, provider._off_checkbutton_checked + 8))
        wb[provider._off_checkbutton_checked] = 1
        gfx_called = False

        def _fail_if_gfx(_wb: bytes) -> tuple[bytes | None, str]:
            nonlocal gfx_called
            gfx_called = True
            return None, ""

        provider._read_gfx_info = _fail_if_gfx  # type: ignore[method-assign]
        selected = provider._read_button_selected(bytes(wb), "/win/chk", name="chk", cls="CPdxGuiCheckButton")
        self.assertTrue(selected)
        self.assertFalse(gfx_called)


if __name__ == "__main__":
    unittest.main()
