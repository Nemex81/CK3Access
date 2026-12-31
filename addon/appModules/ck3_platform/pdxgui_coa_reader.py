# -*- coding: UTF-8 -*-
"""Coat of Arms (CGameCoatOfArmsManager / CCoatOfArms) reader mixin for PdxGuiMemoryProvider."""

from __future__ import annotations

from typing import Any
import struct

from ..ck3_core.coa_catalog import (
    format_coa_heraldic_description,
    format_coa_palette_color,
)
from .pdxgui_structures import extract_widget_datacontext

__all__ = ("PdxGuiCoaReaderMixin",)


class PdxGuiCoaReaderMixin:
    """Mixin encapsulating Coat of Arms hash lookup, struct decoding and DataContext climbing."""

    def _init_coa_schema(self, schema: dict[str, Any]) -> None:
        """Load Coat of Arms offsets from schema with Fail-Closed gate on explicit coa_schema.available=False."""
        wms = schema.get("world_map_schema") or {}
        wms_g = wms.get("globals_rva") or {}
        wms_o = wms.get("offsets") or {}
        cs = schema.get("coa_schema")
        cs_dict = cs if isinstance(cs, dict) else {}
        cs_o = cs_dict.get("offsets") if isinstance(cs_dict.get("offsets"), dict) else {}
        raw_mgr_off = str(cs_o.get("world_coa_mgr_off") or wms_o.get("world_coa_mgr_off") or "").strip()
        try:
            mgr_off_val = int(raw_mgr_off, 16) if raw_mgr_off else 0
        except ValueError:
            mgr_off_val = 0
        if "coa_schema" in schema:
            self._coa_schema_available = isinstance(cs, dict) and bool(cs_dict.get("available")) and mgr_off_val > 0
            self._coa_mgr_off = mgr_off_val if self._coa_schema_available else 0
        else:
            self._coa_schema_available = True
            self._coa_mgr_off = mgr_off_val if mgr_off_val > 0 else 0x46E30
        self._coa_gamestate_rva = int(wms_g.get("g_GameState", "0x0"), 16) if wms_g.get("g_GameState") else 0
        self._coa_world_ptr_off = int(cs_o.get("gamestate_world_ptr") or wms_o.get("gamestate_world_ptr", "0xa0"), 16)
        self._coa_mgr_buckets_off = int(cs_o.get("coa_mgr_buckets_off", "0x40"), 16)
        self._coa_mgr_mask_off = int(cs_o.get("coa_mgr_mask_off", "0x4c"), 16)
        self._coa_mgr_max_probe_off = int(cs_o.get("coa_mgr_max_probe_off", "0x50"), 16)
        self._coa_bucket_stride = int(cs_o.get("coa_bucket_stride", "0x18"), 16)
        self._coa_bucket_psl_off = int(cs_o.get("coa_bucket_psl_off", "0x04"), 16)
        self._coa_bucket_id_off = int(cs_o.get("coa_bucket_id_off", "0x08"), 16)
        self._coa_bucket_ptr_off = int(cs_o.get("coa_bucket_ptr_off", "0x10"), 16)
        self._coa_data_arr_off = int(cs_o.get("coa_data_arr_off", "0x40"), 16)
        self._coa_data_cnt_off = int(cs_o.get("coa_data_cnt_off", "0x4c"), 16)
        self._coa_data_stride = int(cs_o.get("coa_data_stride", "0x108"), 16)
        self._coa_data_parent_off = int(cs_o.get("coa_data_parent_off", "0x98"), 16)
        self._coa_data_te_arr_off = int(cs_o.get("coa_data_te_arr_off", "0xb8"), 16)
        self._coa_data_te_cnt_off = int(cs_o.get("coa_data_te_cnt_off", "0xc4"), 16)
        self._coa_data_ce_arr_off = int(cs_o.get("coa_data_ce_arr_off", "0xd0"), 16)
        self._coa_data_ce_cnt_off = int(cs_o.get("coa_data_ce_cnt_off", "0xdc"), 16)
        self._coa_ce_stride = int(cs_o.get("coa_ce_stride", "0xa8"), 16)
        self._coa_te_stride = int(cs_o.get("coa_te_stride", "0x48"), 16)
        self._coa_sprite_coa_ptr_off = int(cs_o.get("coa_sprite_coa_ptr_off", "0x10"), 16)
        self._coa_designer_editing_off = int(cs_o.get("coa_designer_editing_off", "0x108"), 16)
        self._dynasty_house_coa_id_off = int(cs_o.get("dynasty_house_coa_id_off", "0x164"), 16)
        self._title_coa_id_off = int(cs_o.get("title_coa_id_off", "0x120"), 16)
        self._dynasty_coa_id_off = int(cs_o.get("dynasty_coa_id_off", "0xac"), 16)

    def _read_coa_mgr_table(self) -> tuple[int, int, int]:
        """Resolve and cache (buckets_ptr, mask, max_probe_dist) for CGameCoatOfArmsManager once per snapshot."""
        if self._snap_coa_mgr_table is not None:
            tbl = self._snap_coa_mgr_table
            if len(tbl) == 3:
                return tbl
            return (tbl[0], tbl[1], 0)
        result = (0, 0, 0)
        if (
            getattr(self, "_coa_schema_available", True)
            and self._coa_mgr_off > 0
            and self._coa_gamestate_rva > 0
            and self._validated_base > 0
        ):
            gs_ptr = self._read_u64(self._validated_base + self._coa_gamestate_rva)
            if 0x10000 <= gs_ptr <= 0x7FFFFFFFFFFF:
                world_ptr = self._read_u64(gs_ptr + self._coa_world_ptr_off)
                if 0x10000 <= world_ptr <= 0x7FFFFFFFFFFF:
                    req_sz = max(
                        self._coa_mgr_max_probe_off + 1,
                        self._coa_mgr_mask_off + 4,
                        self._coa_mgr_buckets_off + 8,
                    )
                    mgr_read_sz = max(0x58, req_sz)
                    mgr_buf = self._backend.read_bytes(world_ptr + self._coa_mgr_off, mgr_read_sz)
                    if mgr_buf and len(mgr_buf) >= req_sz:
                        buckets_ptr = struct.unpack_from("<Q", mgr_buf, self._coa_mgr_buckets_off)[0]
                        mask = struct.unpack_from("<I", mgr_buf, self._coa_mgr_mask_off)[0]
                        max_probe_dist = min(int(mgr_buf[self._coa_mgr_max_probe_off]), 63)
                        if (
                            0x10000 <= buckets_ptr <= 0x7FFFFFFFFFFF
                            and 0 < mask <= 0x400000
                            and (mask & (mask + 1)) == 0
                        ):
                            result = (buckets_ptr, mask, max_probe_dist)
        if self._snap_cache_active:
            self._snap_coa_mgr_table = result
        return result

    def _lookup_coa_by_id(self, coa_id: int) -> int:
        """Resolve a CoatOfArms uint32 ID inside CGameCoatOfArmsManager linear-overflow Robin Hood hash map."""
        cid = coa_id & 0xFFFFFFFF
        if cid <= 0 or cid == 0xFFFFFFFF:
            return 0
        tbl = self._read_coa_mgr_table()
        buckets_ptr, mask, max_probe_dist = tbl if len(tbl) == 3 else (tbl[0], tbl[1], 0)
        if not buckets_ptr or mask <= 0:
            return 0
        h = 0x811C9DC5
        for b in struct.pack("<I", cid):
            h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
        slot = h & mask
        total_slots = (mask + 1) + max_probe_dist
        max_probes = min(max_probe_dist + 1, 64)
        stride = self._coa_bucket_stride
        min_bucket_sz = max(
            self._coa_bucket_psl_off + 1,
            self._coa_bucket_id_off + 4,
            self._coa_bucket_ptr_off + 8,
        )
        if stride < min_bucket_sz:
            return 0
        batch_slots = 16
        step = 0
        while step < max_probes:
            start_slot = slot + step
            chunk_n = min(batch_slots, max_probes - step)
            contiguous = min(chunk_n, total_slots - start_slot)
            if start_slot >= total_slots or contiguous <= 0:
                break
            batch_buf = self._backend.read_bytes(buckets_ptr + (start_slot * stride), contiguous * stride)
            if not batch_buf or len(batch_buf) < stride:
                break
            avail = min(contiguous, len(batch_buf) // stride)
            for idx in range(avail):
                off = idx * stride
                psl = batch_buf[off + self._coa_bucket_psl_off]
                if psl < (step + idx + 1):
                    return 0
                b_id = struct.unpack_from("<I", batch_buf, off + self._coa_bucket_id_off)[0]
                b_ptr = struct.unpack_from("<Q", batch_buf, off + self._coa_bucket_ptr_off)[0]
                if b_id == cid and 0x10000 <= b_ptr <= 0x7FFFFFFFFFFF:
                    return b_ptr
            if avail < contiguous:
                break
            step += avail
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

    def _decode_coa_entry(
        self,
        ebuf: bytes,
        *,
        max_ce: int,
        max_te: int,
    ) -> tuple[bool, str, tuple[str, ...], list[tuple[str, tuple[str, ...], int]], list[tuple[str, int]], str]:
        """Decode one CCoatOfArms data entry; returns (valid_pat, pattern, bg_colors, ce, te, parent_key)."""
        req_ebuf_sz = max(
            self._coa_data_ce_arr_off + 8,
            self._coa_data_ce_cnt_off + 4,
            self._coa_data_te_arr_off + 8,
            self._coa_data_te_cnt_off + 4,
            0xE0,
        )
        if not ebuf or len(ebuf) < req_ebuf_sz:
            return False, "", (), [], [], ""
        pat_raw = (self._read_std_str(ebuf, 0x00) or "").strip()
        pat_ok = (
            bool(pat_raw)
            and len(pat_raw) <= 128
            and all(0x20 <= ord(ch) <= 0x7E for ch in pat_raw)
            and (".dds" in pat_raw.lower() or "pattern" in pat_raw.lower())
        )
        if pat_raw and not pat_ok:
            return False, "", (), [], [], ""
        pattern = pat_raw if pat_ok else ""
        bg_colors_raw = [
            self._read_coa_color(ebuf, c_off)
            for c_off in (0x20, 0x38, 0x50, 0x68, 0x80)
        ]
        bg_tuple = tuple(c for c in bg_colors_raw if c)
        parent_key = ""
        if len(ebuf) >= self._coa_data_parent_off + 0x20:
            raw_par = (self._read_std_str(ebuf, self._coa_data_parent_off) or "").strip()
            if raw_par and len(raw_par) <= 128 and all(0x20 <= ord(ch) <= 0x7E for ch in raw_par):
                parent_key = raw_par

        colored_emblems: list[tuple[str, tuple[str, ...], int]] = []
        ce_ptr = struct.unpack_from("<Q", ebuf, self._coa_data_ce_arr_off)[0]
        ce_cnt = struct.unpack_from("<i", ebuf, self._coa_data_ce_cnt_off)[0]
        ce_stride = self._coa_ce_stride
        if 0x10000 <= ce_ptr <= 0x7FFFFFFFFFFF and 1 <= ce_cnt <= 64 and max_ce > 0 and ce_stride >= 0xA8:
            n_ce = min(ce_cnt, max_ce)
            ce_batch = self._backend.read_bytes(ce_ptr, n_ce * ce_stride)
            for idx in range(n_ce):
                if ce_batch and len(ce_batch) >= (idx + 1) * ce_stride:
                    cbuf = ce_batch[idx * ce_stride : (idx + 1) * ce_stride]
                else:
                    cbuf = self._backend.read_bytes(ce_ptr + (idx * ce_stride), ce_stride)
                if not cbuf or len(cbuf) < ce_stride:
                    break
                tex_raw = (self._read_std_str(cbuf, 0x00) or "").strip()
                if not (
                    tex_raw
                    and len(tex_raw) <= 128
                    and all(0x20 <= ord(ch) <= 0x7E for ch in tex_raw)
                    and ".dds" in tex_raw.lower()
                ):
                    continue
                inst_cnt = struct.unpack_from("<i", cbuf, 0x3C)[0]
                count = inst_cnt if 1 <= inst_cnt <= 64 else 1
                ecols = tuple(
                    c
                    for c in (
                        self._read_coa_color(cbuf, ec_off, bg_colors=bg_colors_raw, check_ref_token=True)
                        for ec_off in (0x48, 0x68, 0x88)
                    )
                    if c
                )
                colored_emblems.append((tex_raw, ecols, count))

        textured_emblems: list[tuple[str, int]] = []
        te_ptr = struct.unpack_from("<Q", ebuf, self._coa_data_te_arr_off)[0]
        te_cnt = struct.unpack_from("<i", ebuf, self._coa_data_te_cnt_off)[0]
        te_stride = self._coa_te_stride
        if 0x10000 <= te_ptr <= 0x7FFFFFFFFFFF and 1 <= te_cnt <= 32 and max_te > 0 and te_stride >= 0x40:
            n_te = min(te_cnt, max_te)
            te_batch = self._backend.read_bytes(te_ptr, n_te * te_stride)
            for idx in range(n_te):
                if te_batch and len(te_batch) >= (idx + 1) * te_stride:
                    tbuf = te_batch[idx * te_stride : (idx + 1) * te_stride]
                else:
                    tbuf = self._backend.read_bytes(te_ptr + (idx * te_stride), te_stride)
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

        return True, pattern, bg_tuple, colored_emblems, textured_emblems, parent_key

    def _read_coa_struct_description(self, coa_ptr: int) -> str:
        """Fail-closed reader for CCoatOfArms (+0x40 data*, +0x4C count) decoding root and sub-entries."""
        if not getattr(self, "_coa_schema_available", True):
            return ""
        if not (0x10000 <= coa_ptr <= 0x7FFFFFFFFFFF):
            return ""
        if coa_ptr in self._snap_coa_desc_cache:
            return self._snap_coa_desc_cache[coa_ptr]
        if self._coa_data_cnt_off < self._coa_data_arr_off + 8:
            return ""
        hdr_sz = max(0x10, (self._coa_data_cnt_off - self._coa_data_arr_off) + 4)
        hdr = self._backend.read_bytes(coa_ptr + self._coa_data_arr_off, hdr_sz)
        desc = ""
        if hdr and len(hdr) >= hdr_sz:
            data_ptr = struct.unpack_from("<Q", hdr, 0)[0]
            data_cnt = struct.unpack_from("<i", hdr, self._coa_data_cnt_off - self._coa_data_arr_off)[0]
            if 0x10000 <= data_ptr <= 0x7FFFFFFFFFFF and 1 <= data_cnt <= 16:
                stride = self._coa_data_stride
                max_entries = min(data_cnt, 5)
                min_entry_sz = max(
                    self._coa_data_ce_arr_off + 8,
                    self._coa_data_ce_cnt_off + 4,
                    self._coa_data_te_arr_off + 8,
                    self._coa_data_te_cnt_off + 4,
                    0xE0,
                )
                if stride < min_entry_sz:
                    return ""
                sbuf = self._backend.read_bytes(data_ptr, max_entries * stride)
                if sbuf and len(sbuf) >= min_entry_sz:
                    e0_buf = sbuf[0 : min(len(sbuf), stride)]
                    ok0, pattern, bg_tuple, colored_emblems, textured_emblems, root_parent = self._decode_coa_entry(
                        e0_buf,
                        max_ce=8,
                        max_te=6,
                    )
                    if not ok0:
                        if self._snap_cache_active and len(self._snap_coa_desc_cache) < 2048:
                            self._snap_coa_desc_cache[coa_ptr] = ""
                        return ""

                    sub_descs: list[str] = []
                    for e_idx in range(1, max_entries):
                        base_off = e_idx * stride
                        if len(sbuf) < base_off + min_entry_sz:
                            break
                        ebuf = sbuf[base_off : min(len(sbuf), base_off + stride)]
                        ok_sub, sub_pat, sub_bg, sub_ce, sub_te, sub_parent = self._decode_coa_entry(
                            ebuf,
                            max_ce=4,
                            max_te=3,
                        )
                        if not ok_sub:
                            continue
                        sub_txt = format_coa_heraldic_description(
                            sub_pat,
                            sub_bg,
                            tuple(sub_ce),
                            tuple(sub_te),
                        )
                        if not sub_txt and sub_parent:
                            sub_txt = f"derivato da {sub_parent}"
                        if sub_txt:
                            sub_descs.append(sub_txt)

                    desc = format_coa_heraldic_description(
                        pattern,
                        bg_tuple,
                        tuple(colored_emblems),
                        tuple(textured_emblems),
                        sub_count=data_cnt,
                        sub_descriptions=tuple(sub_descs),
                    )
                    if not desc and root_parent:
                        extra_q = f", inquartato in {int(data_cnt)} sezioni" if data_cnt > 1 else ""
                        desc = f"Stemma: derivato da {root_parent}{extra_q}"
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
        if not getattr(self, "_coa_schema_available", True):
            return ""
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
                        coa_ptr = self._resolve_ptr_at(raw_ptr, self._coa_sprite_coa_ptr_off)
                    elif tname == "CoatOfArmsDesigner":
                        coa_ptr = raw_ptr + self._coa_designer_editing_off
                    elif tname == "DynastyHouse":
                        id_buf = self._backend.read_bytes(raw_ptr + self._dynasty_house_coa_id_off, 4)
                        if id_buf and len(id_buf) >= 4:
                            coa_ptr = self._lookup_coa_by_id(struct.unpack("<I", id_buf)[0])
                    elif tname == "Title":
                        id_buf = self._backend.read_bytes(raw_ptr + self._title_coa_id_off, 4)
                        if id_buf and len(id_buf) >= 4:
                            coa_ptr = self._lookup_coa_by_id(struct.unpack("<I", id_buf)[0])
                    elif tname == "Dynasty":
                        id_buf = self._backend.read_bytes(raw_ptr + self._dynasty_coa_id_off, 4)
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
