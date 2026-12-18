# -*- coding: UTF-8 -*-
"""Coat of Arms (CGameCoatOfArmsManager / CCoatOfArms) reader mixin for PdxGuiMemoryProvider."""

from __future__ import annotations

import struct

from ..ck3_core.coa_catalog import (
    format_coa_heraldic_description,
    format_coa_palette_color,
)
from .pdxgui_structures import extract_widget_datacontext

__all__ = ("PdxGuiCoaReaderMixin",)


class PdxGuiCoaReaderMixin:
    """Mixin encapsulating Coat of Arms hash lookup, struct decoding and DataContext climbing."""

    def _read_coa_mgr_table(self) -> tuple[int, int]:
        """Resolve and cache (buckets_ptr, mask) for CGameCoatOfArmsManager once per snapshot."""
        if self._snap_coa_mgr_table is not None:
            return self._snap_coa_mgr_table
        result = (0, 0)
        if self._coa_gamestate_rva > 0 and self._validated_base > 0:
            gs_ptr = self._read_u64(self._validated_base + self._coa_gamestate_rva)
            if 0x10000 <= gs_ptr <= 0x7FFFFFFFFFFF:
                world_ptr = self._read_u64(gs_ptr + self._coa_world_ptr_off)
                if 0x10000 <= world_ptr <= 0x7FFFFFFFFFFF:
                    mgr_buf = self._backend.read_bytes(world_ptr + self._coa_mgr_off, 0x58)
                    if mgr_buf and len(mgr_buf) >= 0x50:
                        buckets_ptr = struct.unpack_from("<Q", mgr_buf, 0x40)[0]
                        mask = struct.unpack_from("<I", mgr_buf, 0x4C)[0]
                        if (
                            0x10000 <= buckets_ptr <= 0x7FFFFFFFFFFF
                            and 0 < mask <= 0x400000
                            and (mask & (mask + 1)) == 0
                        ):
                            result = (buckets_ptr, mask)
        if self._snap_cache_active:
            self._snap_coa_mgr_table = result
        return result

    def _lookup_coa_by_id(self, coa_id: int) -> int:
        """Resolve a CoatOfArms uint32 ID inside CGameCoatOfArmsManager Robin Hood hash map."""
        cid = coa_id & 0xFFFFFFFF
        if cid <= 0 or cid == 0xFFFFFFFF:
            return 0
        buckets_ptr, mask = self._read_coa_mgr_table()
        if not buckets_ptr or mask <= 0:
            return 0
        h = 0x811C9DC5
        for b in struct.pack("<I", cid):
            h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
        slot = h & mask
        max_probes = min(mask + 1, 48)
        batch_slots = 16
        step = 0
        while step < max_probes:
            chunk_n = min(batch_slots, max_probes - step)
            start_slot = (slot + step) & mask
            contiguous = min(chunk_n, (mask + 1) - start_slot)
            batch_buf = self._backend.read_bytes(buckets_ptr + (start_slot * 0x18), contiguous * 0x18)
            if not batch_buf or len(batch_buf) < 0x18:
                break
            avail = min(contiguous, len(batch_buf) // 0x18)
            for idx in range(avail):
                off = idx * 0x18
                b_id = struct.unpack_from("<I", batch_buf, off + 0x08)[0]
                b_ptr = struct.unpack_from("<Q", batch_buf, off + 0x10)[0]
                if b_id == cid and 0x10000 <= b_ptr <= 0x7FFFFFFFFFFF:
                    return b_ptr
                if b_id == 0 and b_ptr == 0:
                    return 0
            if avail < contiguous:
                break
            step += contiguous
        return 0

    def _read_coa_color(
        self,
        buf: bytes,
        off: int,
        bg_colors: tuple[str, ...] = (),
        *,
        check_ref_token: bool = False,
    ) -> str:
        """Decode CCoatOfArmsColor (0x18 bytes) with optional SColoredEmblem refToken (+0x18) fallback."""
        if not buf or off + 0x18 > len(buf):
            return ""
        b, g, r, _a = buf[off], buf[off + 1], buf[off + 2], buf[off + 3]
        named_ptr = struct.unpack_from("<Q", buf, off + 0x08)[0]
        is_set = buf[off + 0x10]
        if is_set != 0:
            cname = ""
            if 0x10000 <= named_ptr <= 0x7FFFFFFFFFFF:
                nbuf = self._backend.read_bytes(named_ptr + 0x08, 32)
                if nbuf and len(nbuf) >= 32:
                    raw_cn = (self._read_std_str(nbuf, 0) or "").strip()
                    if raw_cn and len(raw_cn) <= 48 and all(0x20 <= ord(ch) <= 0x7E for ch in raw_cn):
                        cname = raw_cn
            return format_coa_palette_color(cname, (b, g, r, 255))
        if check_ref_token and off + 0x1C <= len(buf) and bg_colors:
            ref_tok = struct.unpack_from("<i", buf, off + 0x18)[0]
            if 1 <= ref_tok <= len(bg_colors):
                return bg_colors[ref_tok - 1]
        return ""

    def _read_coa_struct_description(self, coa_ptr: int) -> str:
        """Fail-closed reader for CCoatOfArms (+0x40 data*, +0x4C count) producing Italian heraldry."""
        if not (0x10000 <= coa_ptr <= 0x7FFFFFFFFFFF):
            return ""
        if coa_ptr in self._snap_coa_desc_cache:
            return self._snap_coa_desc_cache[coa_ptr]
        hdr = self._backend.read_bytes(coa_ptr + 0x40, 0x10)
        desc = ""
        if hdr and len(hdr) >= 0x10:
            data_ptr = struct.unpack_from("<Q", hdr, 0)[0]
            data_cnt = struct.unpack_from("<i", hdr, 0x0C)[0]
            if 0x10000 <= data_ptr <= 0x7FFFFFFFFFFF and 1 <= data_cnt <= 16:
                sbuf = self._backend.read_bytes(data_ptr, 0x108)
                if sbuf and len(sbuf) >= 0xE0:
                    pat_raw = (self._read_std_str(sbuf, 0x00) or "").strip()
                    pat_ok = (
                        bool(pat_raw)
                        and len(pat_raw) <= 128
                        and all(0x20 <= ord(ch) <= 0x7E for ch in pat_raw)
                        and (".dds" in pat_raw.lower() or "pattern" in pat_raw.lower())
                    )
                    if pat_raw and not pat_ok:
                        if self._snap_cache_active and len(self._snap_coa_desc_cache) < 2048:
                            self._snap_coa_desc_cache[coa_ptr] = ""
                        return ""
                    pattern = pat_raw if pat_ok else ""
                    bg_colors_raw = [
                        self._read_coa_color(sbuf, c_off)
                        for c_off in (0x20, 0x38, 0x50, 0x68, 0x80)
                    ]
                    bg_tuple = tuple(c for c in bg_colors_raw if c)
                    if pattern or bg_tuple:
                        colored_emblems: list[tuple[str, tuple[str, ...], int]] = []
                        ce_ptr = struct.unpack_from("<Q", sbuf, 0xD0)[0]
                        ce_cnt = struct.unpack_from("<i", sbuf, 0xDC)[0]
                        if 0x10000 <= ce_ptr <= 0x7FFFFFFFFFFF and 1 <= ce_cnt <= 64:
                            n_ce = min(ce_cnt, 8)
                            ce_batch = self._backend.read_bytes(ce_ptr, n_ce * 0xA8)
                            for idx in range(n_ce):
                                if ce_batch and len(ce_batch) >= (idx + 1) * 0xA8:
                                    ebuf = ce_batch[idx * 0xA8 : (idx + 1) * 0xA8]
                                else:
                                    ebuf = self._backend.read_bytes(ce_ptr + (idx * 0xA8), 0xA8)
                                if not ebuf or len(ebuf) < 0xA8:
                                    break
                                tex_raw = (self._read_std_str(ebuf, 0x00) or "").strip()
                                if not (
                                    tex_raw
                                    and len(tex_raw) <= 128
                                    and all(0x20 <= ord(ch) <= 0x7E for ch in tex_raw)
                                    and ".dds" in tex_raw.lower()
                                ):
                                    continue
                                inst_cnt = struct.unpack_from("<i", ebuf, 0x3C)[0]
                                count = inst_cnt if 1 <= inst_cnt <= 64 else 1
                                ecols = tuple(
                                    c
                                    for c in (
                                        self._read_coa_color(ebuf, ec_off, bg_colors=bg_colors_raw, check_ref_token=True)
                                        for ec_off in (0x48, 0x68, 0x88)
                                    )
                                    if c
                                )
                                colored_emblems.append((tex_raw, ecols, count))

                        textured_emblems: list[tuple[str, int]] = []
                        te_ptr = struct.unpack_from("<Q", sbuf, 0xB8)[0]
                        te_cnt = struct.unpack_from("<i", sbuf, 0xC4)[0]
                        if 0x10000 <= te_ptr <= 0x7FFFFFFFFFFF and 1 <= te_cnt <= 32:
                            n_te = min(te_cnt, 6)
                            te_batch = self._backend.read_bytes(te_ptr, n_te * 0x48)
                            for idx in range(n_te):
                                if te_batch and len(te_batch) >= (idx + 1) * 0x48:
                                    tbuf = te_batch[idx * 0x48 : (idx + 1) * 0x48]
                                else:
                                    tbuf = self._backend.read_bytes(te_ptr + (idx * 0x48), 0x48)
                                if not tbuf or len(tbuf) < 0x40:
                                    break
                                tex_raw = (self._read_std_str(tbuf, 0x00) or "").strip()
                                if not (
                                    tex_raw
                                    and len(tex_raw) <= 128
                                    and all(0x20 <= ord(ch) <= 0x7E for ch in tex_raw)
                                    and ".dds" in tex_raw.lower()
                                ):
                                    continue
                                inst_cnt = struct.unpack_from("<i", tbuf, 0x3C)[0]
                                count = inst_cnt if 1 <= inst_cnt <= 64 else 1
                                textured_emblems.append((tex_raw, count))

                        if pattern or colored_emblems or textured_emblems:
                            desc = format_coa_heraldic_description(
                                pattern,
                                bg_tuple,
                                tuple(colored_emblems),
                                tuple(textured_emblems),
                                sub_count=data_cnt,
                            )
        if self._snap_cache_active and len(self._snap_coa_desc_cache) < 2048:
            self._snap_coa_desc_cache[coa_ptr] = desc
        return desc

    def _subtree_has_coa_gfx(self, wptr: int, max_depth: int = 3) -> bool:
        """Return True when a button group wraps a CGuiGfxTypeCoatOfArms descendant."""
        cache_active = bool(getattr(self, "_snap_cache_active", False))
        coa_cache = getattr(self, "_snap_subtree_coa_cache", None) if cache_active else None
        if coa_cache is not None and wptr in coa_cache:
            return coa_cache[wptr]
        stack: list[tuple[int, int]] = [(wptr, 0)]
        visited: set[int] = set()
        found = False
        while stack and len(visited) < 24:
            cur, depth = stack.pop()
            if cur in visited or not (0x10000 <= cur <= 0x7FFFFFFFFFFF):
                continue
            visited.add(cur)
            wb, cls = self._read_widget(cur)
            if not wb:
                continue
            if depth > 0:
                if (wb[self._off_flags] & self._mask_hidden) != 0:
                    continue
                if cls in ("CPdxGuiIcon", "CPdxGuiWidget", "CPdxGuiPushButton", "CPdxGuiButtonBase"):
                    if self._read_gfx_class(wb) == "CGuiGfxTypeCoatOfArms":
                        found = True
                        break
            if depth < max_depth:
                for ch in self._get_children(wb)[:10]:
                    if ch not in visited:
                        stack.append((ch, depth + 1))
        if coa_cache is not None and len(coa_cache) < 8192:
            coa_cache[wptr] = found
        return found

    def _resolve_coa_heraldic_description(self, wb: bytes, max_ancestors: int = 6) -> str:
        """Climb widget ancestors to find CoatOfArms/Designer/House/Title/Dynasty DataContext."""
        if not self._dc_available or not wb or len(wb) < self._off_data_handler + 8:
            return ""
        type_names = self._ensure_dc_type_names()
        if not type_names:
            return ""
        cur_wb: bytes | None = wb
        seen_wbs: set[int] = set()
        for _ in range(max_ancestors + 1):
            if not cur_wb or len(cur_wb) < self._off_data_handler + 8:
                break
            dh_ptr = struct.unpack_from("<Q", cur_wb, self._off_data_handler)[0]
            if 0x10000 <= dh_ptr <= 0x7FFFFFFFFFFF:
                bindings = self._snap_dc_dh_cache.get(dh_ptr) if self._snap_cache_active else None
                if bindings is None:
                    bindings = extract_widget_datacontext(
                        cur_wb,
                        self._backend.read_bytes,
                        type_names,
                        self._dc_offsets,
                        dh_buf_cache=self._snap_dh_buf_cache if self._snap_cache_active else None,
                    )
                    if self._snap_cache_active and len(self._snap_dc_dh_cache) < 4096:
                        self._snap_dc_dh_cache[dh_ptr] = bindings
                for tname, raw_ptr, _handle_id in bindings:
                    if not (0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF):
                        continue
                    coa_ptr = 0
                    if tname == "CoatOfArms":
                        coa_ptr = self._resolve_ptr_at(raw_ptr, 0x10)
                    elif tname == "CoatOfArmsDesigner":
                        coa_ptr = raw_ptr + 0x108
                    elif tname == "DynastyHouse":
                        id_buf = self._backend.read_bytes(raw_ptr + 0x164, 4)
                        if id_buf and len(id_buf) >= 4:
                            coa_ptr = self._lookup_coa_by_id(struct.unpack("<I", id_buf)[0])
                    elif tname == "Title":
                        id_buf = self._backend.read_bytes(raw_ptr + 0x120, 4)
                        if id_buf and len(id_buf) >= 4:
                            coa_ptr = self._lookup_coa_by_id(struct.unpack("<I", id_buf)[0])
                    elif tname == "Dynasty":
                        id_buf = self._backend.read_bytes(raw_ptr + 0xAC, 4)
                        if id_buf and len(id_buf) >= 4:
                            coa_ptr = self._lookup_coa_by_id(struct.unpack("<I", id_buf)[0])
                    if coa_ptr:
                        desc = self._read_coa_struct_description(coa_ptr)
                        if desc:
                            return desc
            if len(cur_wb) < self._off_parent + 8:
                break
            parent_ptr = struct.unpack_from("<Q", cur_wb, self._off_parent)[0]
            if parent_ptr in seen_wbs or not (0x10000 <= parent_ptr <= 0x7FFFFFFFFFFF):
                break
            seen_wbs.add(parent_ptr)
            cur_wb, _ = self._read_widget(parent_ptr)
        return ""
