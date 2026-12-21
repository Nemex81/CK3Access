# -*- coding: UTF-8 -*-
"""DataContext, entity pool, GDO localization and alert resolver mixin for PdxGuiMemoryProvider."""

from __future__ import annotations

import json
from pathlib import Path
import struct

from ..ck3_core.coa_catalog import (
    format_coa_emblem_texture,
    format_coa_layout,
    format_coa_palette_color,
    format_coa_pattern,
)
from ..ck3_core.notifications_catalog import format_alert_key_label
from ..ck3_core.tactical_map import decode_jomini_date
from ..ck3_core.text_cleaner import clean_jomini_text, resolve_fallback_label
from .pdxgui_structures import (
    extract_widget_datacontext,
    read_datacontext_type_names,
)

__all__ = (
    "DEFAULT_GDO_LOC_PATH",
    "PdxGuiDataContextMixin",
    "_GDO_LOCALIZATION_IT",
)

DEFAULT_GDO_LOC_PATH = Path(__file__).resolve().parent / "gdo_localization_it.json"


def _load_gdo_localization_it(loc_path: Path = DEFAULT_GDO_LOC_PATH) -> dict[str, str]:
    try:
        if not loc_path.is_file():
            return {}
        data = json.loads(loc_path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            return {str(k).strip().lower(): str(v).strip() for k, v in data.items() if k and v}
    except Exception:
        pass
    return {}


_GDO_LOCALIZATION_IT: dict[str, str] = _load_gdo_localization_it()

_HOLDING_DC_PRIORITY_TYPES: frozenset[str] = frozenset(
    {
        "GUIBuildingItem",
        "GUIDistrictItem",
        "GUIPotentialBuildingItem",
        "GUIPotentialItem",
        "GUIPotentialDistrictItem",
        "GUITrackItem",
        "BuildingType",
        "DistrictType",
        "Building",
        "District",
    }
)


class PdxGuiDataContextMixin:
    """Mixin encapsulating DataContext type names, GDO resolution and alert label lookup."""

    def _ensure_dc_type_names(self) -> tuple[str, ...]:
        if self._dc_type_names or not self._dc_available or not self._validated_base:
            return self._dc_type_names
        if self._dc_arr_rva <= 0 or self._dc_cnt_rva <= 0:
            return ()
        self._dc_type_names = read_datacontext_type_names(
            self._backend.read_bytes,
            self._read_std_str,
            self._validated_base + self._dc_arr_rva,
            self._validated_base + self._dc_cnt_rva,
            stride=self._dc_stride,
        )
        return self._dc_type_names

    def _resolve_dc_pool_obj(self, pool_rva: int, handle_id: int, id_off: int, magic_off: int, magic_val: int) -> int:
        if not pool_rva or not self._validated_base or handle_id in (0, 0xFFFFFFFF):
            return 0
        cached_pool = self._snap_dc_pools.get(pool_rva)
        if cached_pool is None:
            pool_ptr = self._read_u64(self._validated_base + pool_rva)
            if not (0x10000 <= pool_ptr <= 0x7FFFFFFFFFFF):
                self._snap_dc_pools[pool_rva] = (0, 0)
                return 0
            head_sz = max(self._dc_pool_tbl_off + 8, self._dc_pool_cap_off + 4)
            head = self._backend.read_bytes(pool_ptr, head_sz)
            if not head or len(head) < head_sz:
                self._snap_dc_pools[pool_rva] = (0, 0)
                return 0
            tbl = struct.unpack_from("<Q", head, self._dc_pool_tbl_off)[0]
            cap = struct.unpack_from("<I", head, self._dc_pool_cap_off)[0]
            if not (0x10000 <= tbl <= 0x7FFFFFFFFFFF) or cap <= 0 or cap > 2_000_000:
                self._snap_dc_pools[pool_rva] = (0, 0)
                return 0
            cached_pool = (tbl, cap)
            self._snap_dc_pools[pool_rva] = cached_pool
        tbl, cap = cached_pool
        slot = handle_id & 0x00FFFFFF
        if tbl == 0 or slot >= cap:
            return 0
        ent = self._backend.read_bytes(tbl + slot * 16, 16)
        if not ent or len(ent) < 16:
            return 0
        obj = struct.unpack_from("<Q", ent, 8)[0]
        if not (0x10000 <= obj <= 0x7FFFFFFFFFFF):
            return 0
        meta = self._backend.read_bytes(obj, max(id_off, magic_off) + 4)
        if not meta or len(meta) < max(id_off, magic_off) + 4:
            return 0
        if struct.unpack_from("<I", meta, id_off)[0] != handle_id:
            return 0
        if magic_val and struct.unpack_from("<I", meta, magic_off)[0] != magic_val:
            return 0
        return obj

    def _resolve_ptr_at(self, base_ptr: int, off: int) -> int:
        if not (0x10000 <= base_ptr <= 0x7FFFFFFFFFFF):
            return 0
        raw = self._backend.read_bytes(base_ptr + off, 8)
        if not raw or len(raw) < 8:
            return 0
        ptr = struct.unpack("<Q", raw)[0]
        return ptr if 0x10000 <= ptr <= 0x7FFFFFFFFFFF else 0

    def _read_gdo_key(self, obj_ptr: int, expected_vt_rva: int = 0) -> str:
        """Read clean _Key from a CGameDatabaseObject verified by optional vtable and 'GDbO' magic."""
        if not (0x10000 <= obj_ptr <= 0x7FFFFFFFFFFF):
            return ""
        gdo_cache = getattr(self, "_gdo_key_cache", None)
        ckey = (obj_ptr, expected_vt_rva)
        if gdo_cache is not None and ckey in gdo_cache:
            return gdo_cache[ckey]
        tspan = max(self._dc_gdo_key_off + 32, self._dc_gdo_mag_off + 4)
        tbuf = self._backend.read_bytes(obj_ptr, tspan)
        if not tbuf or len(tbuf) < tspan:
            return ""
        if expected_vt_rva > 0 and self._validated_base > 0:
            if struct.unpack_from("<Q", tbuf, 0)[0] != self._validated_base + expected_vt_rva:
                return ""
        if struct.unpack_from("<I", tbuf, self._dc_gdo_mag_off)[0] != self._dc_gdo_mag_val:
            return ""
        key = (self._read_std_str(tbuf, self._dc_gdo_key_off) or "").strip()
        if key and gdo_cache is not None and len(gdo_cache) < 4096:
            gdo_cache[ckey] = key
        return key

    @staticmethod
    def _format_gdo_key_label(key: str) -> str:
        k = (key or "").strip()
        if not k:
            return ""
        it_lbl = _GDO_LOCALIZATION_IT.get(k.lower())
        if it_lbl:
            return it_lbl
        fb = resolve_fallback_label(k)
        if fb:
            return fb
        return clean_jomini_text(k.replace("_", " ").replace("-", " ").strip()).title()

    def _resolve_building_label(self, raw_ptr: int, handle_id: int) -> str:
        bobj = 0
        if handle_id:
            bobj = self._resolve_dc_pool_obj(
                self._dc_bldg_pool_rva,
                handle_id,
                self._dc_bldg_id_off,
                self._dc_bldg_mag_off,
                self._dc_bldg_mag_val,
            )
        elif 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
            hdr_sz = max(8, self._dc_bldg_mag_off + 4)
            hdr = self._backend.read_bytes(raw_ptr, hdr_sz)
            if hdr and len(hdr) >= hdr_sz and struct.unpack_from("<I", hdr, self._dc_bldg_mag_off)[0] == self._dc_bldg_mag_val:
                if self._dc_bldg_vt_rva <= 0 or self._validated_base <= 0 or struct.unpack_from("<Q", hdr, 0)[0] == self._validated_base + self._dc_bldg_vt_rva:
                    bobj = raw_ptr
        if not bobj:
            return ""
        btype = self._resolve_ptr_at(bobj, self._dc_bldg_type_ptr_off)
        return self._format_gdo_key_label(self._read_gdo_key(btype, self._dc_bldg_type_vt_rva))

    def _resolve_district_label(self, raw_ptr: int, handle_id: int) -> str:
        dobj = 0
        if handle_id:
            dobj = self._resolve_dc_pool_obj(
                self._dc_dist_pool_rva,
                handle_id,
                self._dc_dist_id_off,
                self._dc_dist_mag_off,
                self._dc_dist_mag_val,
            )
        elif 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
            hdr_sz = max(8, self._dc_dist_mag_off + 4)
            hdr = self._backend.read_bytes(raw_ptr, hdr_sz)
            if hdr and len(hdr) >= hdr_sz and struct.unpack_from("<I", hdr, self._dc_dist_mag_off)[0] == self._dc_dist_mag_val:
                if self._dc_dist_vt_rva <= 0 or self._validated_base <= 0 or struct.unpack_from("<Q", hdr, 0)[0] == self._validated_base + self._dc_dist_vt_rva:
                    dobj = raw_ptr
        if not dobj:
            return ""
        dtype = self._resolve_ptr_at(dobj, self._dc_dist_type_ptr_off)
        return self._format_gdo_key_label(self._read_gdo_key(dtype, self._dc_dist_type_vt_rva))

    def _read_first_gdo_from_offsets(self, raw_ptr: int, pairs: tuple[tuple[int, int], ...]) -> str:
        """Read first non-empty formatted GDO key label across (ptr_offset, vt_rva) pairs."""
        for off, vt_rva in pairs:
            resolved = self._format_gdo_key_label(self._read_gdo_key(self._resolve_ptr_at(raw_ptr, off), vt_rva))
            if resolved:
                return resolved
        return ""

    def _resolve_datacontext_label(
        self,
        wb: bytes,
        prioritize_holding: bool = False,
        cur_path: str = "",
    ) -> str:
        """Resolve concise label for unlabeled widgets directly from SDataContext (+0xE0)."""
        if not self._dc_available or not wb or len(wb) < self._off_data_handler + 8:
            return ""
        dh_ptr = struct.unpack_from("<Q", wb, self._off_data_handler)[0]
        if not (0x10000 <= dh_ptr <= 0x7FFFFFFFFFFF):
            return ""
        type_names = self._ensure_dc_type_names()
        if not type_names:
            return ""
        bindings = self._snap_dc_dh_cache.get(dh_ptr) if self._snap_cache_active else None
        if bindings is None:
            bindings = extract_widget_datacontext(
                wb,
                self._backend.read_bytes,
                type_names,
                self._dc_offsets,
                dh_buf_cache=self._snap_dh_buf_cache if self._snap_cache_active else None,
            )
            if self._snap_cache_active and len(self._snap_dc_dh_cache) < 4096:
                self._snap_dc_dh_cache[dh_ptr] = bindings
        ordered_bindings = (
            [b for b in bindings if b[0] in _HOLDING_DC_PRIORITY_TYPES]
            if prioritize_holding
            else bindings
        )
        low_path = (cur_path or "").lower()
        is_detail_inst_ctx = (
            "/detail_emblem_list/" in low_path or "/emblem_instances_scrollbox/" in low_path
        )
        for tname, raw_ptr, handle_id in ordered_bindings:
            ent_key = (
                (tname, raw_ptr, handle_id, "detail" if is_detail_inst_ctx else "grid")
                if tname == "CoatOfArmsDesignerEmblemInstance"
                else (tname, raw_ptr, handle_id)
            )
            if self._snap_cache_active and ent_key in self._snap_dc_entity_cache:
                cached_lbl = self._snap_dc_entity_cache[ent_key]
                if cached_lbl:
                    return cached_lbl
                continue
            resolved = ""
            if tname == "Character":
                cobj = 0
                if handle_id:
                    cobj = self._resolve_dc_pool_obj(
                        self._dc_char_pool_rva,
                        handle_id,
                        self._dc_char_id_off,
                        self._dc_char_mag_off,
                        self._dc_char_mag_val,
                    )
                elif 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                    mb = self._backend.read_bytes(raw_ptr + self._dc_char_mag_off, 4)
                    if mb and len(mb) >= 4 and struct.unpack("<I", mb)[0] == self._dc_char_mag_val:
                        cobj = raw_ptr
                if cobj:
                    sbuf = self._backend.read_bytes(cobj + self._dc_char_fn_off, 32)
                    txt = clean_jomini_text(self._read_std_str(sbuf, 0) or "") if sbuf and len(sbuf) >= 32 else ""
                    if txt and "_" not in txt and any(ch.isalpha() for ch in txt):
                        resolved = txt
            elif tname == "Province" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                pbuf = self._backend.read_bytes(raw_ptr, self._dc_prov_mag_off + 4)
                if pbuf and len(pbuf) >= self._dc_prov_mag_off + 4 and struct.unpack_from("<I", pbuf, self._dc_prov_mag_off)[0] == self._dc_prov_mag_val:
                    tmpl = struct.unpack_from("<Q", pbuf, self._dc_prov_tmpl_off)[0]
                    if 0x10000 <= tmpl <= 0x7FFFFFFFFFFF:
                        kbuf = self._backend.read_bytes(tmpl + self._dc_prov_key_off, 32)
                        key = (self._read_std_str(kbuf, 0) or "").strip() if kbuf and len(kbuf) >= 32 else ""
                        if key:
                            for pref in ("b_", "c_", "d_", "k_", "e_"):
                                if key.lower().startswith(pref):
                                    key = key[len(pref) :]
                                    break
                            resolved = key.replace("_", " ").replace("-", " ").strip().title()
            elif tname == "Army":
                aobj = 0
                if handle_id:
                    aobj = self._resolve_dc_pool_obj(
                        self._dc_army_pool_rva,
                        handle_id,
                        self._dc_army_id_off,
                        self._dc_army_id_off,
                        handle_id,
                    )
                elif 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF and self._dc_army_vt_rva > 0 and self._validated_base > 0:
                    vt_buf = self._backend.read_bytes(raw_ptr, 8)
                    if vt_buf and len(vt_buf) >= 8 and struct.unpack("<Q", vt_buf)[0] == self._validated_base + self._dc_army_vt_rva:
                        aobj = raw_ptr
                if aobj:
                    abuf = self._backend.read_bytes(aobj, self._dc_army_ord_off + 4)
                    if abuf and len(abuf) >= self._dc_army_ord_off + 4:
                        cname = clean_jomini_text(self._read_std_str(abuf, self._dc_army_name_off) or "")
                        if cname:
                            resolved = cname
                        else:
                            ord_val = struct.unpack_from("<i", abuf, self._dc_army_ord_off)[0]
                            if 0 <= ord_val <= 999:
                                resolved = f"Armata {ord_val + 1}"
            elif tname == "TradeGoodType":
                resolved = self._format_gdo_key_label(self._read_gdo_key(raw_ptr, self._dc_trade_good_vt_rva))
            elif tname == "TradeGoodCategory":
                resolved = self._format_gdo_key_label(self._read_gdo_key(raw_ptr, self._dc_trade_cat_vt_rva))
            elif tname == "GuiPotentialCouncilTask" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                resolved = self._format_gdo_key_label(self._read_gdo_key(self._resolve_ptr_at(raw_ptr, 0)))
            elif tname == "CouncilTaskType" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                resolved = self._format_gdo_key_label(self._read_gdo_key(raw_ptr))
            elif tname == "Trait" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                resolved = self._format_gdo_key_label(self._read_gdo_key(raw_ptr))
            elif tname in ("SchemeCountermeasureType", "StaticModifier") and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                resolved = self._format_gdo_key_label(self._read_gdo_key(raw_ptr))
            elif tname == "BuildingType":
                resolved = self._format_gdo_key_label(self._read_gdo_key(raw_ptr, self._dc_bldg_type_vt_rva))
            elif tname == "DistrictType":
                resolved = self._format_gdo_key_label(self._read_gdo_key(raw_ptr, self._dc_dist_type_vt_rva))
            elif tname == "Building":
                resolved = self._resolve_building_label(raw_ptr, handle_id)
            elif tname == "District":
                resolved = self._resolve_district_label(raw_ptr, handle_id)
            elif tname == "GUIProductionItem":
                resolved = self._format_gdo_key_label(
                    self._read_gdo_key(self._resolve_ptr_at(raw_ptr, self._dc_prod_good_off), self._dc_trade_good_vt_rva)
                )
            elif tname == "TradeMarketShare":
                resolved = self._format_gdo_key_label(
                    self._read_gdo_key(self._resolve_ptr_at(raw_ptr, self._dc_tm_share_good_off), self._dc_trade_good_vt_rva)
                )
            elif tname == "TradeMarketGood":
                resolved = self._format_gdo_key_label(
                    self._read_gdo_key(self._resolve_ptr_at(raw_ptr, self._dc_tm_good_type_off), self._dc_trade_good_vt_rva)
                )
            elif tname == "TradeMarketRealmNeed":
                resolved = self._read_first_gdo_from_offsets(
                    raw_ptr,
                    (
                        (self._dc_tm_rneed_good_off, self._dc_trade_good_vt_rva),
                        (self._dc_tm_rneed_cat_off, self._dc_trade_cat_vt_rva),
                    ),
                )
            elif tname == "TradeMarketUnmetNeed":
                resolved = self._read_first_gdo_from_offsets(
                    raw_ptr,
                    (
                        (self._dc_tm_uneed_good_off, self._dc_trade_good_vt_rva),
                        (self._dc_tm_uneed_cat_off, self._dc_trade_cat_vt_rva),
                    ),
                )
            elif tname == "GUIBuildingItem":
                resolved = self._resolve_building_label(self._resolve_ptr_at(raw_ptr, self._dc_gui_bldg_ptr_off), 0)
            elif tname == "GUIDistrictItem":
                resolved = self._resolve_district_label(self._resolve_ptr_at(raw_ptr, self._dc_gui_dist_ptr_off), 0)
            elif tname in ("GUIPotentialBuildingItem", "GUIPotentialItem"):
                resolved = self._format_gdo_key_label(
                    self._read_gdo_key(self._resolve_ptr_at(raw_ptr, self._dc_gui_pot_bldg_ptr_off), self._dc_bldg_type_vt_rva)
                )
            elif tname == "GUIPotentialDistrictItem":
                resolved = self._format_gdo_key_label(
                    self._read_gdo_key(self._resolve_ptr_at(raw_ptr, self._dc_gui_pot_dist_type_off), self._dc_dist_type_vt_rva)
                )
            elif tname == "GUITrackItem":
                resolved = self._read_first_gdo_from_offsets(
                    raw_ptr,
                    (
                        (self._dc_gui_track_sel_off, self._dc_bldg_type_vt_rva),
                        (self._dc_gui_track_cur_off, self._dc_bldg_type_vt_rva),
                        (self._dc_gui_track_next_off, self._dc_bldg_type_vt_rva),
                    ),
                )
            elif tname == "CoatOfArmsDesignerPaletteColor" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                col_ptr = self._resolve_ptr_at(raw_ptr, self._dc_coa_palette_entry_ptr_off)
                if col_ptr:
                    cbuf = self._backend.read_bytes(col_ptr, max(4, self._dc_coa_palette_name_off + 32))
                    if cbuf and len(cbuf) >= self._dc_coa_palette_name_off + 32:
                        bgra = (cbuf[0], cbuf[1], cbuf[2], cbuf[3])
                        cname = (self._read_std_str(cbuf, self._dc_coa_palette_name_off) or "").strip()
                        resolved = format_coa_palette_color(cname, bgra)
            elif tname == "CoatOfArmsDesignerPattern" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                pbuf = self._backend.read_bytes(raw_ptr + self._dc_coa_pattern_name_off, 32)
                if pbuf and len(pbuf) >= 32:
                    resolved = format_coa_pattern(self._read_std_str(pbuf, 0) or "")
            elif tname == "CoatOfArmsDesignerEmblemTexture" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                tbuf = self._backend.read_bytes(raw_ptr + self._dc_coa_emblem_tex_name_off, 32)
                if tbuf and len(tbuf) >= 32:
                    resolved = format_coa_emblem_texture(self._read_std_str(tbuf, 0) or "")
            elif tname == "CoatOfArmsDesignerEmblemLayout" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                gdo_ptr = self._resolve_ptr_at(raw_ptr, self._dc_coa_layout_gdo_ptr_off)
                if gdo_ptr:
                    lkey = self._read_gdo_key(gdo_ptr, self._dc_coa_layout_vt_rva)
                    resolved = format_coa_layout(lkey)
            elif tname == "CoatOfArmsDesignerEmblemInstance" and 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF:
                ibuf = self._backend.read_bytes(raw_ptr + self._dc_coa_instance_idx_off, 4)
                if ibuf and len(ibuf) >= 4:
                    inst_idx = struct.unpack("<i", ibuf)[0]
                    if 0 <= inst_idx <= 255:
                        resolved = (
                            f"Livello emblema {inst_idx + 1}"
                            if is_detail_inst_ctx
                            else f"Slot emblema {inst_idx + 1}"
                        )
            if self._snap_cache_active and len(self._snap_dc_entity_cache) < 4096:
                self._snap_dc_entity_cache[ent_key] = resolved
            if resolved:
                return resolved
        return ""

    def _resolve_char_status_icon_label(self, wb: bytes, low_p: str) -> tuple[str, str]:
        """Decode health (60x60) and sexuality (40x40) ImageSprite icons in character_window."""
        if "/character_window/" not in low_p or "/name_health_and_relationship/" not in low_p:
            return ("", "")
        gb, gcls = self._read_gfx_info(wb)
        if gcls != "CPdxGuiGfxTypeImageSprite" or not gb or len(gb) < 0xAC:
            return ("", "")
        fw, fh = struct.unpack_from("<II", gb, 0xA0)
        gframe = struct.unpack_from("<I", gb, 0xA8)[0]
        if (fw, fh) == (60, 60) and "/character_relation_and_ai/" not in low_p:
            lbl = {1: "Salute ottima", 2: "Salute discreta", 3: "Salute scarsa", 4: "In fin di vita"}.get(gframe, "")
            return ("character_health_icon", lbl) if lbl else ("", "")
        if (fw, fh) == (40, 40) and "/character_relation_and_ai/" in low_p:
            lbl = {1: "Eterosessuale", 2: "Omosessuale", 3: "Bisessuale", 4: "Asessuale"}.get(gframe, "")
            return ("character_sexuality_icon", lbl) if lbl else ("", "")
        return ("", "")

    def _resolve_alert_datacontext_label(self, wb: bytes, parent_wb: bytes | None = None) -> str:
        """Resolve exact alert label from GUIAlertItem (+0x08 CImportantActionType) DataContext."""
        if not self._dc_available or self._dc_imp_action_vt_rva <= 0 or self._validated_base <= 0:
            return ""
        type_names = self._ensure_dc_type_names()
        if not type_names:
            return ""
        expected_vt = self._validated_base + self._dc_imp_action_vt_rva
        tspan = max(self._dc_gdo_key_off + 32, self._dc_gdo_mag_off + 4, self._dc_imp_dangerous_off + 1)
        for cand_wb in (wb, parent_wb):
            if not cand_wb or len(cand_wb) < self._off_data_handler + 8:
                continue
            dh_ptr = struct.unpack_from("<Q", cand_wb, self._off_data_handler)[0]
            if not (0x10000 <= dh_ptr <= 0x7FFFFFFFFFFF):
                continue
            bindings = self._snap_dc_dh_cache.get(dh_ptr) if self._snap_cache_active else None
            if bindings is None:
                bindings = extract_widget_datacontext(
                    cand_wb,
                    self._backend.read_bytes,
                    type_names,
                    self._dc_offsets,
                    dh_buf_cache=self._snap_dh_buf_cache if self._snap_cache_active else None,
                )
                if self._snap_cache_active and len(self._snap_dc_dh_cache) < 4096:
                    self._snap_dc_dh_cache[dh_ptr] = bindings
            for tname, raw_ptr, _handle_id in bindings:
                if tname != "GUIAlertItem" or not (0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF):
                    continue
                ent_key = ("GUIAlertItem", raw_ptr, 0)
                if self._snap_cache_active and ent_key in self._snap_dc_entity_cache:
                    cached = self._snap_dc_entity_cache[ent_key]
                    if cached:
                        return cached
                    continue
                resolved = ""
                aptr_buf = self._backend.read_bytes(raw_ptr + self._dc_alert_type_ptr_off, 8)
                if aptr_buf and len(aptr_buf) >= 8:
                    type_ptr = struct.unpack("<Q", aptr_buf)[0]
                    if 0x10000 <= type_ptr <= 0x7FFFFFFFFFFF:
                        tbuf = self._backend.read_bytes(type_ptr, tspan)
                        if (
                            tbuf
                            and len(tbuf) >= tspan
                            and struct.unpack_from("<Q", tbuf, 0)[0] == expected_vt
                            and struct.unpack_from("<I", tbuf, self._dc_gdo_mag_off)[0] == self._dc_gdo_mag_val
                        ):
                            key = (self._read_std_str(tbuf, self._dc_gdo_key_off) or "").strip()
                            is_dang = bool(tbuf[self._dc_imp_dangerous_off])
                            if key:
                                resolved = format_alert_key_label(key, is_dangerous=is_dang)
                if self._snap_cache_active and len(self._snap_dc_entity_cache) < 4096:
                    self._snap_dc_entity_cache[ent_key] = resolved
                if resolved:
                    return resolved
        return ""

    def _read_current_game_date_ymd(self) -> tuple[int, int, int, int] | None:
        """Read current CK3 game date as (day_index, year, month, day) fail-closed."""
        wms = self._schema.get("world_map_schema") or {}
        if not wms.get("available") or not self._validated_base:
            return None
        g_rva = int((wms.get("globals_rva") or {}).get("g_GameState", "0x0"), 16)
        off = wms.get("offsets") or {}
        gs_ptr = self._read_u64(self._validated_base + g_rva) if g_rva else 0
        if not gs_ptr:
            return None
        buf = self._backend.read_bytes(gs_ptr, 0x20)
        d_off = int(off.get("gamestate_date_hours", "0x08"), 16)
        cy_off = int(off.get("gamestate_date_cached_year", "0x0e"), 16)
        if not buf or len(buf) < cy_off + 2:
            return None
        raw_h = struct.unpack_from("<i", buf, d_off)[0]
        cy = struct.unpack_from("<h", buf, cy_off)[0]
        yr, mo, dy = decode_jomini_date(raw_h, cy)
        return (raw_h // 24, yr, mo, dy) if yr > 0 else None

    def _read_character_age(self, cid: int, game_ymd: tuple[int, int, int, int] | None) -> int | None:
        """Read exact character age in years from g_CharPool fail-closed with per-day cache."""
        if cid <= 0 or cid >= 0xFFFFFFFF or game_ymd is None or not self._validated_base:
            return None
        cur_day, cur_y, cur_m, cur_d = game_ymd
        if cur_day != self._char_age_cache_day:
            self._char_age_cache.clear()
            self._char_age_cache_day = cur_day
        ck = (self._validated_pid, cid)
        if ck in self._char_age_cache:
            return self._char_age_cache[ck]
        wms = self._schema.get("world_map_schema") or {}
        c_rva = int((wms.get("globals_rva") or {}).get("g_CharPool", "0x0"), 16)
        off = wms.get("offsets") or {}
        cpool = self._read_u64(self._validated_base + c_rva) if c_rva else 0
        tbl_off = int(off.get("pool_table_ptr", "0x20"), 16)
        cap_off = int(off.get("pool_cap", "0x2c"), 16)
        hdr = self._backend.read_bytes(cpool, max(tbl_off + 8, cap_off + 4)) if cpool else None
        slot = cid & 0xFFFFFF
        age: int | None = None
        if hdr and slot < struct.unpack_from("<I", hdr, cap_off)[0] <= 2_000_000:
            tbl = struct.unpack_from("<Q", hdr, tbl_off)[0]
            row = self._backend.read_bytes(tbl + slot * 16, 16) if 0x10000 <= tbl <= 0x7FFFFFFFFFFF else None
            cptr = struct.unpack_from("<Q", row, 8)[0] if row and len(row) == 16 else 0
            bh_off = int(off.get("char_birth_date_hours", "0x64"), 16)
            bcy_off = int(off.get("char_birth_date_cached_year", "0x6a"), 16)
            cbuf = self._backend.read_bytes(cptr, max(bcy_off + 2, 0x70)) if 0x10000 <= cptr <= 0x7FFFFFFFFFFF else None
            id_off = int(off.get("char_id_off", "0x18"), 16)
            mag_off = int(off.get("char_magic_off", "0x1c"), 16)
            mag = int(off.get("char_magic_val", "0x43686172"), 16)
            if cbuf and struct.unpack_from("<I", cbuf, id_off)[0] == cid and struct.unpack_from("<I", cbuf, mag_off)[0] == mag:
                by, bm, bd = decode_jomini_date(
                    struct.unpack_from("<i", cbuf, bh_off)[0],
                    struct.unpack_from("<h", cbuf, bcy_off)[0],
                )
                cand = cur_y - by - (1 if (cur_m, cur_d) < (bm, bd) else 0)
                if by > 0 and 0 <= cand <= 150:
                    age = cand
        if len(self._char_age_cache) < 4096:
            self._char_age_cache[ck] = age
        return age
