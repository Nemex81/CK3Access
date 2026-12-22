# -*- coding: UTF-8 -*-
"""Out-of-process reader for CK3 live camera, clock, tactical world, and native feed."""

from __future__ import annotations

from .realm_reader import RealmReaderMixin, camera_tier

import math
import struct
import threading
from typing import Any

from ..ck3_core.notifications_catalog import FeedEntry, classify_feed_metadata
from ..ck3_core.tactical_map import (
    ArmySnapshot,
    CombatSnapshot,
    SiegeSnapshot,
    TacticalWorldSnapshot,
    WarSnapshot,
    WorldCameraSnapshot,
    decode_jomini_date,
    format_jomini_date_it,
)
from ..ck3_core.text_cleaner import clean_jomini_text

_MIN_PTR = 0x10000
_MAX_PTR = 0x7FFFFFFFFFFF
_INVALID_HANDLE = 0xFFFFFFFF


def _is_valid_ptr(ptr: int) -> bool:
    return _MIN_PTR <= ptr <= _MAX_PTR


def _hex_int(val: Any, default: int = 0) -> int:
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip():
        return int(val, 16)
    return default


class WorldStateReader(RealmReaderMixin):
    """Thread-safe world reader sharing PdxGuiMemoryProvider lock and backend."""

    def __init__(self, provider: Any) -> None:
        self._provider = provider
        self._cache_lock = threading.Lock()
        self._tls = threading.local()
        self._init_realm()
        # 24-byte-equivalent scalar cache only: (pid, jmap_ptr, pixel_grid_ptr, map_w, map_h)
        self._grid_cache: tuple[int, int, int, int, int] | None = None
        # Native message feed header cache: (pid, cnt, top_item_ptr, entries)
        self._feed_cache: tuple[int, int, int, tuple[FeedEntry, ...]] | None = None

    def invalidate_cache(self) -> None:
        """Clear cached pixel_grid pointer, dimensions, and native feed cache."""
        with self._cache_lock:
            self._grid_cache = None
            self._feed_cache = None
        self.invalidate_realm_cache()

    def close(self) -> None:
        """Invalidate state cleanly on add-on termination."""
        self.invalidate_cache()

    def _read_bytes(self, addr: int, size: int) -> bytes | None:
        if not _is_valid_ptr(addr) or size <= 0:
            return None
        scan_pid = getattr(self._tls, "pid", 0)
        if scan_pid > 0 and getattr(self._provider, "_backend", None) is not None and hasattr(self._provider, "_lock"):
            return self._realm_bytes(scan_pid, addr, size)
        return self._provider.read_process_bytes(addr, size)

    def _read_u64(self, addr: int) -> int:
        raw = self._read_bytes(addr, 8)
        return struct.unpack("<Q", raw)[0] if raw and len(raw) >= 8 else 0

    def _read_u32(self, addr: int) -> int:
        raw = self._read_bytes(addr, 4)
        return struct.unpack("<I", raw)[0] if raw and len(raw) >= 4 else 0

    def _read_i32(self, addr: int, default: int = 0) -> int:
        raw = self._read_bytes(addr, 4)
        return struct.unpack("<i", raw)[0] if raw and len(raw) >= 4 else default

    def _read_std_str_at(self, addr: int) -> str:
        raw = self._read_bytes(addr, 32)
        if not raw or len(raw) < 32:
            return ""
        return self._decode_std_str_buf(raw, 0)

    def _decode_std_str_buf(self, buf: bytes, off: int) -> str:
        if not buf or off < 0 or off + 32 > len(buf):
            return ""
        sz, cap = struct.unpack_from("<QQ", buf, off + 16)
        if cap < 15 or sz > cap or sz > 2048 or cap > 65536 or sz == 0:
            return ""
        if cap == 15:
            str_bytes = buf[off : off + sz]
        else:
            ptr = struct.unpack_from("<Q", buf, off)[0]
            str_bytes = self._read_bytes(ptr, sz) or b""
        return str_bytes.decode("utf-8", errors="replace")

    def _read_u32_array(self, arr_ptr: int, count: int, max_items: int) -> list[int]:
        if not _is_valid_ptr(arr_ptr) or count <= 0 or count > max_items:
            return []
        raw = self._read_bytes(arr_ptr, count * 4)
        if not raw or len(raw) < count * 4:
            return []
        return list(struct.unpack_from(f"<{count}I", raw, 0))

    def _resolve_pool_obj(
        self,
        pool_ptr: int,
        handle_id: int,
        id_off: int,
        magic_off: int,
        magic_val: int,
        table_off: int,
        cap_off: int,
    ) -> int:
        if not _is_valid_ptr(pool_ptr) or handle_id in (0, _INVALID_HANDLE):
            return 0
        pool_heads = getattr(self._tls, "pool_heads", None)
        if pool_heads is not None and pool_ptr in pool_heads:
            table_ptr, cap = pool_heads[pool_ptr]
        else:
            head = self._read_bytes(pool_ptr, max(table_off + 8, cap_off + 4))
            if not head or len(head) < max(table_off + 8, cap_off + 4):
                return 0
            table_ptr = struct.unpack_from("<Q", head, table_off)[0]
            cap = struct.unpack_from("<I", head, cap_off)[0]
            if pool_heads is not None and _is_valid_ptr(table_ptr) and 0 < cap <= 2_000_000:
                pool_heads[pool_ptr] = (table_ptr, cap)
        slot = handle_id & 0x00FFFFFF
        if not _is_valid_ptr(table_ptr) or cap == 0 or slot >= cap or cap > 2_000_000:
            return 0
        entry = self._read_bytes(table_ptr + slot * 16, 16)
        if not entry or len(entry) < 16:
            return 0
        obj_ptr = struct.unpack_from("<Q", entry, 8)[0]
        if not _is_valid_ptr(obj_ptr):
            return 0
        meta = self._read_bytes(obj_ptr, max(id_off, magic_off) + 4)
        if not meta or len(meta) < max(id_off, magic_off) + 4:
            return 0
        if struct.unpack_from("<I", meta, id_off)[0] != handle_id:
            return 0
        if magic_val and struct.unpack_from("<I", meta, magic_off)[0] != magic_val:
            return 0
        return obj_ptr

    def _resolve_active_handler_and_camera(
        self,
        base: int,
        wms: dict[str, Any],
    ) -> tuple[int, int, int, int, str]:
        """Resolve (idler_ptr, idler_gfx_ptr, handler_ptr, cam_ptr, err_reason) with strict vtable checks."""
        globals_rva = wms.get("globals_rva") or {}
        vtables_rva = wms.get("vtables_rva") or {}
        off = wms.get("offsets") or {}

        rva_idler = _hex_int(globals_rva.get("g_ActiveIdler"))
        vt_idler_gfx = base + _hex_int(vtables_rva.get("CIngameInterfaceIdlerGfx"))
        vt_cam = base + _hex_int(vtables_rva.get("CGameCamera"))

        idler_ptr = self._read_u64(base + rva_idler)
        if not _is_valid_ptr(idler_ptr):
            return 0, 0, 0, 0, "Mappa tattica disponibile solo in partita attiva."

        idler_gfx_ptr = self._read_u64(idler_ptr + _hex_int(off.get("idler_gfx_ptr"), 0x10))
        if not _is_valid_ptr(idler_gfx_ptr) or self._read_u64(idler_gfx_ptr) != vt_idler_gfx:
            return 0, 0, 0, 0, "Mappa tattica disponibile solo in partita attiva."

        handler_ptr = self._read_u64(idler_gfx_ptr + _hex_int(off.get("idler_handler_ptr"), 0x88))
        if not _is_valid_ptr(handler_ptr):
            return 0, 0, 0, 0, "Mappa tattica disponibile solo in partita attiva."

        cam_ptr = self._read_u64(handler_ptr + _hex_int(off.get("handler_camera_ptr"), 0x6D0))
        if not _is_valid_ptr(cam_ptr) or self._read_u64(cam_ptr) != vt_cam:
            return idler_ptr, idler_gfx_ptr, handler_ptr, 0, "Camera di gioco non attiva."

        return idler_ptr, idler_gfx_ptr, handler_ptr, cam_ptr, ""

    def _read_clock_from_addrs(
        self,
        gs_ptr: int,
        idler_ptr: int,
        off: dict[str, Any],
    ) -> tuple[str, bool, int]:
        """Read (formatted_date_it, is_paused, game_speed 0..5) fail-safely."""
        if not _is_valid_ptr(gs_ptr):
            return "", False, 0
        date_off = _hex_int(off.get("gamestate_date_hours"), 0x08)
        cached_off = _hex_int(off.get("gamestate_date_cached_year"), 0x0E)
        speed_off = _hex_int(off.get("gamestate_speed"), 0x70)
        gs_buf = self._read_bytes(gs_ptr, max(speed_off + 4, cached_off + 2))
        date_text = ""
        game_speed = 0
        if gs_buf and len(gs_buf) >= max(speed_off + 4, cached_off + 2):
            raw_hours = struct.unpack_from("<i", gs_buf, date_off)[0]
            cached_yr = struct.unpack_from("<h", gs_buf, cached_off)[0]
            yr, mo, dy = decode_jomini_date(raw_hours, cached_yr)
            date_text = format_jomini_date_it(yr, mo, dy)
            raw_spd = struct.unpack_from("<i", gs_buf, speed_off)[0]
            if 0 <= raw_spd <= 4:
                game_speed = raw_spd + 1

        is_paused = False
        if _is_valid_ptr(idler_ptr):
            logic_off = _hex_int(off.get("idler_logic_ptr"), 0x08)
            paused_off = _hex_int(off.get("idler_paused"), 0x20)
            req_sz = max(logic_off + 8, paused_off + 1)
            ibuf = self._read_bytes(idler_ptr, req_sz)
            if ibuf and len(ibuf) >= req_sz:
                logic_ptr = struct.unpack_from("<Q", ibuf, logic_off)[0]
                if not _is_valid_ptr(logic_ptr):
                    game_speed = 0
                is_paused = ibuf[paused_off] != 0
        return date_text, is_paused, game_speed

    def read_game_clock(self) -> tuple[str, bool, int]:
        """Read current live game date, pause state, and game speed (1..5)."""
        pid, base, schema = self._provider.get_validated_process_info()
        if pid <= 0 or not _is_valid_ptr(base):
            return "", False, 0
        wms = schema.get("world_map_schema") or {}
        if not wms.get("available"):
            return "", False, 0
        globals_rva = wms.get("globals_rva") or {}
        off = wms.get("offsets") or {}
        gs_ptr = self._read_u64(base + _hex_int(globals_rva.get("g_GameState")))
        idler_ptr = self._read_u64(base + _hex_int(globals_rva.get("g_ActiveIdler")))
        return self._read_clock_from_addrs(gs_ptr, idler_ptr, off)

    def is_camera_moving(self) -> bool | None:
        """Return True if live camera is panning/zooming, False if settled, None if unavailable."""
        pid, base, schema = self._provider.get_validated_process_info()
        if pid <= 0 or not _is_valid_ptr(base):
            return None
        wms = schema.get("world_map_schema") or {}
        if not wms.get("available"):
            return None
        _idler, _gfx, _handler, cam_ptr, err = self._resolve_active_handler_and_camera(base, wms)
        if err or not cam_ptr:
            return None
        off = wms.get("offsets") or {}
        off_cur = _hex_int(off.get("camera_cur_look_x"), 0x710)
        off_tgt_zoom = _hex_int(off.get("camera_zoom"), 0x734)
        if off_tgt_zoom < off_cur:
            return None
        buf = self._read_bytes(cam_ptr + off_cur, (off_tgt_zoom - off_cur) + 4)
        if not buf or len(buf) < (off_tgt_zoom - off_cur) + 4:
            return None
        cur_x, _cur_y, cur_z, cur_zoom = struct.unpack_from("<ffff", buf, 0)
        tgt_off = _hex_int(off.get("camera_look_x"), 0x728) - off_cur
        if tgt_off < 0 or tgt_off + 16 > len(buf):
            return None
        tgt_x, _tgt_y, tgt_z, tgt_zoom = struct.unpack_from("<ffff", buf, tgt_off)
        vals = (cur_x, cur_z, cur_zoom, tgt_x, tgt_z, tgt_zoom)
        if not all(math.isfinite(v) for v in vals):
            return None
        if cur_x == 0.0 and cur_z == 0.0 and tgt_x == 0.0 and tgt_z == 0.0:
            return None
        return math.hypot(cur_x - tgt_x, cur_z - tgt_z) > 0.5 or abs(cur_zoom - tgt_zoom) > 0.5

    def _read_province_brief(
        self,
        prov_ptr: int,
        off: dict[str, Any],
    ) -> tuple[int, str, float, float, int, int, int] | None:
        """Validate CProvince magic and return (prov_id, prov_key, world_x, world_z, title_id, siege_id, fort_level)."""
        if not _is_valid_ptr(prov_ptr):
            return None
        off_pmagic = _hex_int(off.get("prov_magic_off"), 0xB24)
        prov_buf = self._read_bytes(prov_ptr, off_pmagic + 4)
        if not prov_buf or len(prov_buf) < off_pmagic + 4:
            return None
        if struct.unpack_from("<I", prov_buf, off_pmagic)[0] != _hex_int(off.get("prov_magic_val"), 0x50726F76):
            return None
        prov_id = struct.unpack_from("<I", prov_buf, _hex_int(off.get("prov_id"), 0x10))[0]
        tmpl_ptr = struct.unpack_from("<Q", prov_buf, _hex_int(off.get("prov_template_ptr"), 0x08))[0]
        prov_key = ""
        world_x = 0.0
        world_z = 0.0
        if _is_valid_ptr(tmpl_ptr):
            wx_off = _hex_int(off.get("prov_tmpl_world_x"), 0x10)
            wz_off = _hex_int(off.get("prov_tmpl_world_z"), 0x14)
            key_off = _hex_int(off.get("prov_template_key_stdstr"), 0x28)
            t_buf = self._read_bytes(tmpl_ptr, max(key_off + 32, wz_off + 4))
            if t_buf and len(t_buf) >= key_off + 32:
                world_x = float(struct.unpack_from("<i", t_buf, wx_off)[0])
                world_z = float(struct.unpack_from("<i", t_buf, wz_off)[0])
                prov_key = self._decode_std_str_buf(t_buf, key_off)
        title_id = struct.unpack_from("<I", prov_buf, _hex_int(off.get("prov_title_id"), 0x9C0))[0]
        siege_id = struct.unpack_from("<i", prov_buf, _hex_int(off.get("prov_siege_id"), 0xA20))[0]
        fort_level = struct.unpack_from("<i", prov_buf, _hex_int(off.get("prov_fort_level"), 0xB18))[0]
        return int(prov_id), prov_key, world_x, world_z, int(title_id), int(siege_id), max(0, int(fort_level))

    def _read_army_soldiers(
        self,
        army_buf: bytes,
        reg_pool_ptr: int,
        off: dict[str, Any],
    ) -> int:
        if not _is_valid_ptr(reg_pool_ptr):
            return 0
        arr_ptr = struct.unpack_from("<Q", army_buf, _hex_int(off.get("army_reg_arr"), 0x38))[0]
        arr_cnt = struct.unpack_from("<i", army_buf, _hex_int(off.get("army_reg_cnt"), 0x44))[0]
        reg_ids = self._read_u32_array(arr_ptr, arr_cnt, max_items=64)
        if not reg_ids:
            return 0
        pool_tbl = _hex_int(off.get("pool_table_ptr"), 0x20)
        pool_cap = _hex_int(off.get("pool_cap"), 0x2C)
        r_id_off = _hex_int(off.get("reg_id_off"), 0x10)
        r_mag_off = _hex_int(off.get("reg_magic_off"), 0x14)
        r_mag_val = _hex_int(off.get("reg_magic_val"), 0x41725267)
        r_sol_off = _hex_int(off.get("reg_soldiers_off"), 0x38)
        total = 0
        for rid in reg_ids:
            robj = self._resolve_pool_obj(reg_pool_ptr, rid, r_id_off, r_mag_off, r_mag_val, pool_tbl, pool_cap)
            if robj:
                s = self._read_i32(robj + r_sol_off, default=0)
                if 0 < s <= 10_000_000:
                    total += s
        return total

    def _resolve_army_name(self, army_buf: bytes, off: dict[str, Any]) -> str:
        custom_off = _hex_int(off.get("army_custom_name_stdstr"), 0x198)
        custom = clean_jomini_text(self._decode_std_str_buf(army_buf, custom_off))
        if custom:
            return custom
        ord_val = struct.unpack_from("<i", army_buf, _hex_int(off.get("army_ordinal"), 0x1B8))[0]
        if 0 <= ord_val <= 999:
            return f"Armata {ord_val + 1}"
        return "Armata"

    def _read_selected_army_brief(
        self,
        base: int,
        handler_ptr: int,
        wms: dict[str, Any],
    ) -> tuple[int, str, int]:
        """Return (selected_unit_id, selected_army_name, soldiers) if CArmyWindow has selection."""
        vtables_rva = wms.get("vtables_rva") or {}
        globals_rva = wms.get("globals_rva") or {}
        off = wms.get("offsets") or {}
        vt_aw_hex = vtables_rva.get("CArmyWindow")
        rva_upool = globals_rva.get("g_UnitPool")
        rva_apool = globals_rva.get("g_ArmyPool")
        rva_rpool = globals_rva.get("g_ArmyRegimentPool")
        if not (vt_aw_hex and rva_upool and rva_apool):
            return 0, "", 0
        aw_ptr = self._read_u64(handler_ptr + _hex_int(off.get("handler_army_window_ptr"), 0xC8))
        if not _is_valid_ptr(aw_ptr) or self._read_u64(aw_ptr) != base + _hex_int(vt_aw_hex):
            return 0, "", 0
        sel_uid = self._read_u32(aw_ptr + _hex_int(off.get("army_window_selected_unit_id"), 0xE8))
        if sel_uid in (0, _INVALID_HANDLE):
            return 0, "", 0
        pool_tbl = _hex_int(off.get("pool_table_ptr"), 0x20)
        pool_cap = _hex_int(off.get("pool_cap"), 0x2C)
        unit_pool = self._read_u64(base + _hex_int(rva_upool))
        army_pool = self._read_u64(base + _hex_int(rva_apool))
        reg_pool = self._read_u64(base + _hex_int(rva_rpool)) if rva_rpool else 0

        uobj = self._resolve_pool_obj(
            unit_pool,
            sel_uid,
            _hex_int(off.get("unit_id_off"), 0x10),
            _hex_int(off.get("unit_id_off"), 0x10),
            sel_uid,
            pool_tbl,
            pool_cap,
        )
        if not uobj:
            return int(sel_uid), "", 0
        army_id = self._read_u32(uobj + _hex_int(off.get("unit_army_id"), 0x178))
        aobj = self._resolve_pool_obj(
            army_pool,
            army_id,
            _hex_int(off.get("army_id_off"), 0x10),
            _hex_int(off.get("army_id_off"), 0x10),
            army_id,
            pool_tbl,
            pool_cap,
        )
        if not aobj:
            return int(sel_uid), "", 0
        req_abuf = _hex_int(off.get("army_is_raid"), 0x1D4) + 1
        abuf = self._read_bytes(aobj, req_abuf)
        if not abuf or len(abuf) < req_abuf:
            return int(sel_uid), "", 0
        name = self._resolve_army_name(abuf, off)
        soldiers = self._read_army_soldiers(abuf, reg_pool, off)
        return int(sel_uid), name, soldiers

    def _read_native_feed_type_metadata(
        self,
        type_ptr: int,
        base: int,
        vt_msg_type: int,
        vt_flt: int,
        vt_grp: int,
        moff: dict[str, Any],
    ) -> tuple[str, str, str, int]:
        """Safely read (group_key, type_key, icon_key, style) from SPlayerMessageType chain."""
        if not _is_valid_ptr(type_ptr) or vt_msg_type <= 0:
            return ("", "", "", 0)
        off_gdo_key = _hex_int(moff.get("gdo_key_stdstr"), 0x18)
        off_gdo_mag = _hex_int(moff.get("gdo_magic"), 0x38)
        gdo_mag_val = _hex_int(moff.get("gdo_magic_val"), 0x4744624F)
        off_flt_ptr = _hex_int(moff.get("msg_type_filter_ptr"), 0xA0)
        off_icon = _hex_int(moff.get("msg_type_icon_stdstr"), 0xD0)
        off_style = _hex_int(moff.get("msg_type_style"), 0x10C)
        off_grp_ptr = _hex_int(moff.get("msg_filter_group_ptr"), 0x48)

        tspan = max(off_style + 4, off_icon + 32, off_flt_ptr + 8, off_gdo_mag + 4)
        tbuf = self._read_bytes(type_ptr, tspan)
        if not tbuf or len(tbuf) < tspan:
            return ("", "", "", 0)
        if struct.unpack_from("<Q", tbuf, 0)[0] != base + vt_msg_type:
            return ("", "", "", 0)
        if struct.unpack_from("<I", tbuf, off_gdo_mag)[0] != gdo_mag_val:
            return ("", "", "", 0)

        type_key = self._decode_std_str_buf(tbuf, off_gdo_key).strip()
        icon_key = self._decode_std_str_buf(tbuf, off_icon).strip()
        style = struct.unpack_from("<i", tbuf, off_style)[0]
        if style < 0 or style > 4:
            style = 0
        group_key = ""

        flt_ptr = struct.unpack_from("<Q", tbuf, off_flt_ptr)[0]
        if _is_valid_ptr(flt_ptr) and vt_flt > 0:
            fspan = max(off_grp_ptr + 8, off_gdo_mag + 4)
            fbuf = self._read_bytes(flt_ptr, fspan)
            if (
                fbuf
                and len(fbuf) >= fspan
                and struct.unpack_from("<Q", fbuf, 0)[0] == base + vt_flt
                and struct.unpack_from("<I", fbuf, off_gdo_mag)[0] == gdo_mag_val
            ):
                grp_ptr = struct.unpack_from("<Q", fbuf, off_grp_ptr)[0]
                if _is_valid_ptr(grp_ptr) and vt_grp > 0:
                    gspan = max(off_gdo_key + 32, off_gdo_mag + 4)
                    gbuf = self._read_bytes(grp_ptr, gspan)
                    if (
                        gbuf
                        and len(gbuf) >= gspan
                        and struct.unpack_from("<Q", gbuf, 0)[0] == base + vt_grp
                        and struct.unpack_from("<I", gbuf, off_gdo_mag)[0] == gdo_mag_val
                    ):
                        group_key = self._decode_std_str_buf(gbuf, off_gdo_key).strip()
        return (group_key, type_key, icon_key, style)

    def read_native_message_feed_entries(self, limit: int = 30) -> tuple[FeedEntry, ...] | None:
        """Read structured native feed entries with category, group, style, and tooltip."""
        pid, base, schema = self._provider.get_validated_process_info()
        if pid <= 0 or not _is_valid_ptr(base):
            return None
        wms = schema.get("world_map_schema") or {}
        mfs = schema.get("message_feed_schema") or {}
        if not wms.get("available") or not mfs.get("available"):
            return None

        vt_feed_hex = mfs.get("vtable_rva") or (wms.get("vtables_rva") or {}).get("CMessageFeedHandler")
        if not vt_feed_hex:
            return None
        _idler, _gfx, handler_ptr, _cam, err = self._resolve_active_handler_and_camera(base, wms)
        if not _is_valid_ptr(handler_ptr) or err == "Mappa tattica disponibile solo in partita attiva.":
            return None

        moff = mfs.get("offsets") or {}
        feed_ptr = self._read_u64(handler_ptr + _hex_int(moff.get("handler_ptr"), 0x478))
        if not _is_valid_ptr(feed_ptr) or self._read_u64(feed_ptr) != base + _hex_int(vt_feed_hex):
            return None

        off_arr = _hex_int(moff.get("items_arr"), 0xE8)
        off_cnt = _hex_int(moff.get("items_cnt"), 0xF4)
        hdr = self._read_bytes(feed_ptr + off_arr, (off_cnt - off_arr) + 4)
        if not hdr or len(hdr) < (off_cnt - off_arr) + 4:
            return None
        arr_ptr = struct.unpack_from("<Q", hdr, 0)[0]
        cnt = struct.unpack_from("<i", hdr, off_cnt - off_arr)[0]
        if cnt < 0 or cnt > 128:
            return None
        if cnt == 0:
            with self._cache_lock:
                self._feed_cache = (pid, 0, 0, ())
            return ()
        if not _is_valid_ptr(arr_ptr):
            return None

        ptrs_raw = self._read_bytes(arr_ptr, cnt * 8)
        if not ptrs_raw or len(ptrs_raw) < cnt * 8:
            return None
        top_ptr = struct.unpack_from("<Q", ptrs_raw, (cnt - 1) * 8)[0]
        with self._cache_lock:
            fc = self._feed_cache
            if fc is not None and fc[0] == pid and fc[1] == cnt and fc[2] == top_ptr:
                return fc[3]

        off_type = _hex_int(moff.get("item_type_ptr"), 0x08)
        off_date = _hex_int(moff.get("item_date_hours"), 0x1178)
        off_yr = _hex_int(moff.get("item_date_cached_year"), 0x117E)
        off_title = _hex_int(moff.get("item_title_stdstr"), 0x11D0)
        off_desc = _hex_int(moff.get("item_desc_stdstr"), 0x11F0)
        off_tip = _hex_int(moff.get("item_tooltip_stdstr"), 0x1210)
        off_hide = _hex_int(moff.get("item_should_hide"), 0x1241)
        off_del = _hex_int(moff.get("item_is_set_to_delete"), 0x1245)
        span_end = max(off_del + 1, off_tip + 32)
        item_span = span_end - off_date

        type_vts = mfs.get("type_vtables_rva") or {}
        type_ok = bool(mfs.get("type_available"))
        vt_msg_type = _hex_int(type_vts.get("SPlayerMessageType"), 0) if type_ok else 0
        vt_flt = _hex_int(type_vts.get("CMessageFilterType"), 0) if type_ok else 0
        vt_grp = _hex_int(type_vts.get("SMessageGroupType"), 0) if type_ok else 0

        out: list[FeedEntry] = []
        seen: set[str] = set()
        start_idx = max(0, cnt - max(1, min(limit, 64)))
        for idx in range(start_idx, cnt):
            item_ptr = struct.unpack_from("<Q", ptrs_raw, idx * 8)[0]
            if not _is_valid_ptr(item_ptr):
                continue
            ibuf = self._read_bytes(item_ptr + off_date, item_span)
            if not ibuf or len(ibuf) < item_span:
                continue
            if ibuf[off_del - off_date] != 0 or ibuf[off_hide - off_date] != 0:
                continue
            title = clean_jomini_text(self._decode_std_str_buf(ibuf, off_title - off_date))
            desc = clean_jomini_text(self._decode_std_str_buf(ibuf, off_desc - off_date))
            tip_txt = clean_jomini_text(self._decode_std_str_buf(ibuf, off_tip - off_date))
            if title and desc:
                msg = desc if desc.lower().startswith(title.lower()) else f"{title}: {desc}"
            else:
                msg = title or desc
            if not msg:
                continue
            raw_h = struct.unpack_from("<i", ibuf, 0)[0]
            cached_y = struct.unpack_from("<h", ibuf, off_yr - off_date)[0]
            yr, mo, dy = decode_jomini_date(raw_h, cached_y)
            d_txt = format_jomini_date_it(yr, mo, dy)
            if d_txt and d_txt not in msg:
                msg = f"{msg} ({d_txt})"
            if msg in seen:
                continue
            seen.add(msg)

            group_key = ""
            type_key = ""
            icon_key = ""
            style = 0
            if vt_msg_type > 0:
                type_ptr = self._read_u64(item_ptr + off_type)
                group_key, type_key, icon_key, style = self._read_native_feed_type_metadata(
                    type_ptr,
                    base,
                    vt_msg_type,
                    vt_flt,
                    vt_grp,
                    moff,
                )
            macro_key, group_lbl, _style_lbl = classify_feed_metadata(
                group_key=group_key,
                type_key=type_key,
                icon_key=icon_key,
                style=style,
            )
            out.append(
                FeedEntry(
                    text=msg,
                    category_key=macro_key,
                    group_key=group_key or "default",
                    group_label=group_lbl,
                    style=style,
                    tooltip="" if tip_txt in (msg, desc, title) else tip_txt,
                )
            )
        res = tuple(out)
        with self._cache_lock:
            self._feed_cache = (pid, cnt, top_ptr, res)
        return res

    def last_cached_feed_entries(self) -> tuple[FeedEntry, ...] | None:
        """Return structured feed entries already decoded in the latest cache entry (0 RPM)."""
        with self._cache_lock:
            fc = self._feed_cache
            return fc[3] if fc is not None else None

    def read_native_message_feed(self, limit: int = 30) -> tuple[str, ...] | None:
        """Read active native message feed items directly from CMessageFeedHandler RAM.

        Returns None when unavailable/invalid so callers can fall back to GUI feed extraction.
        """
        entries = self.read_native_message_feed_entries(limit=limit)
        if entries is None:
            return None
        return tuple(e.text for e in entries)

    def read_tactical_world(self, max_armies: int = 128, *, only_player_relevant: bool = False) -> TacticalWorldSnapshot:
        """Read active armies, sieges, battles, game clock, and VP matrix from ck3.exe RAM."""
        pid, base, schema = self._provider.get_validated_process_info()
        if pid <= 0 or not _is_valid_ptr(base):
            return TacticalWorldSnapshot(in_game=False, error_reason="Gioco non attivo.")
        wms = schema.get("world_map_schema") or {}
        if not wms.get("available") or not wms.get("tactical_available"):
            return TacticalWorldSnapshot(
                in_game=False,
                error_reason="Vista tattica non disponibile per questa build di CK3.",
            )

        prev_pid = getattr(self._tls, "pid", 0)
        prev_heads = getattr(self._tls, "pool_heads", None)
        self._tls.pid = pid
        self._tls.pool_heads = {}
        try:
            return self._read_tactical_world_scoped(
                base,
                wms,
                max_armies=max_armies,
                only_player_relevant=only_player_relevant,
            )
        finally:
            self._tls.pid = prev_pid
            self._tls.pool_heads = prev_heads

    def _read_tactical_world_scoped(
        self,
        base: int,
        wms: dict[str, Any],
        max_armies: int = 128,
        only_player_relevant: bool = False,
    ) -> TacticalWorldSnapshot:
        idler_ptr, _gfx, handler_ptr, cam_ptr, err = self._resolve_active_handler_and_camera(base, wms)
        if err:
            return TacticalWorldSnapshot(in_game=False, error_reason=err)

        globals_rva = wms.get("globals_rva") or {}
        off = wms.get("offsets") or {}

        gs_ptr = self._read_u64(base + _hex_int(globals_rva.get("g_GameState")))
        world_ptr = self._read_u64(gs_ptr + _hex_int(off.get("gamestate_world_ptr"), 0xA0)) if _is_valid_ptr(gs_ptr) else 0
        if not _is_valid_ptr(world_ptr):
            return TacticalWorldSnapshot(in_game=False, error_reason="Mondo di gioco non disponibile.")

        date_text, is_paused, game_speed = self._read_clock_from_addrs(gs_ptr, idler_ptr, off)
        player_char_id = self._read_u32(base + _hex_int(globals_rva.get("g_PlayerCharID")))
        sel_unit_id, _sel_name, _sel_sol = self._read_selected_army_brief(base, handler_ptr, wms)

        vp_raw = self._read_bytes(cam_ptr + _hex_int(off.get("camera_vp_matrix"), 0xA0), 64)
        vp_matrix: tuple[float, ...] = ()
        if vp_raw and len(vp_raw) == 64:
            cand_vp = struct.unpack("<16f", vp_raw)
            if all(math.isfinite(v) for v in cand_vp):
                vp_matrix = cand_vp

        # Province array for destination province resolution
        pm_buf = self._read_bytes(world_ptr + _hex_int(off.get("world_prov_arr"), 0x4140), 16)
        prov_arr_ptr = 0
        prov_cnt = 0
        if pm_buf and len(pm_buf) >= 16:
            prov_arr_ptr = struct.unpack_from("<Q", pm_buf, 0)[0]
            prov_cnt_off = _hex_int(off.get("world_prov_cnt"), 0x414C) - _hex_int(off.get("world_prov_arr"), 0x4140)
            prov_cnt = struct.unpack_from("<i", pm_buf, prov_cnt_off)[0]

        prov_cache: dict[int, tuple[int, str, float, float, int, int]] = {}
        realm_title_cache: dict[int, bool] = {}

        def _brief_for_prov_ptr(pptr: int) -> tuple[int, str, float, float, int, int]:
            if pptr in prov_cache:
                return prov_cache[pptr]
            b = self._read_province_brief(pptr, off)
            res = (b[0], b[1], b[2], b[3], b[6], b[4]) if b is not None else (0, "", 0.0, 0.0, 0, 0)
            prov_cache[pptr] = res
            return res

        def _brief_for_prov_id(pid_val: int) -> tuple[int, str, float, float, int, int]:
            if pid_val <= 0 or pid_val >= prov_cnt or not _is_valid_ptr(prov_arr_ptr):
                return 0, "", 0.0, 0.0, 0, 0
            pptr = self._read_u64(prov_arr_ptr + pid_val * 8)
            return _brief_for_prov_ptr(pptr)

        pool_tbl = _hex_int(off.get("pool_table_ptr"), 0x20)
        pool_cap = _hex_int(off.get("pool_cap"), 0x2C)
        unit_pool = self._read_u64(base + _hex_int(globals_rva.get("g_UnitPool")))
        army_pool = self._read_u64(base + _hex_int(globals_rva.get("g_ArmyPool")))
        reg_pool = self._read_u64(base + _hex_int(globals_rva.get("g_ArmyRegimentPool")))
        siege_pool = self._read_u64(base + _hex_int(globals_rva.get("g_SiegePool")))
        combat_pool = self._read_u64(base + _hex_int(globals_rva.get("g_CombatPool")))
        title_pool_ptr = self._read_u64(base + _hex_int(globals_rva.get("g_TitlePool")))
        char_pool_ptr = self._read_u64(base + _hex_int(globals_rva.get("g_CharPool")))
        char_name_cache: dict[int, str] = {}

        player_wars, world_wars, enemy_char_ids, ally_char_ids = self._read_player_wars(
            base,
            world_ptr,
            player_char_id,
            wms,
            off,
            pool_tbl,
            pool_cap,
            title_pool_ptr,
            include_world_wars=not only_player_relevant,
            char_pool_ptr=char_pool_ptr,
            char_name_cache=char_name_cache,
        )

        armies: list[ArmySnapshot] = []
        player_army_provs: set[int] = set()
        ally_army_provs: set[int] = set()
        enemy_army_provs: set[int] = set()
        um_arr_off = _hex_int(off.get("world_unit_arr"), 0x3AC58)
        um_cnt_off = _hex_int(off.get("world_unit_cnt"), 0x3AC64)
        um_hdr = self._read_bytes(world_ptr + um_arr_off, (um_cnt_off - um_arr_off) + 4)
        if um_hdr and len(um_hdr) >= (um_cnt_off - um_arr_off) + 4 and _is_valid_ptr(unit_pool) and _is_valid_ptr(army_pool):
            u_arr_ptr = struct.unpack_from("<Q", um_hdr, 0)[0]
            u_cnt = struct.unpack_from("<i", um_hdr, um_cnt_off - um_arr_off)[0]
            unit_ids = self._read_u32_array(u_arr_ptr, u_cnt, max_items=512)
            u_id_off = _hex_int(off.get("unit_id_off"), 0x10)
            u_type_off = _hex_int(off.get("unit_type_off"), 0x18)
            u_prov_off = _hex_int(off.get("unit_prov_ptr"), 0x20)
            u_parr_off = _hex_int(off.get("unit_path_arr"), 0x38)
            u_pcnt_off = _hex_int(off.get("unit_path_cnt"), 0x44)
            u_mprog_off = _hex_int(off.get("unit_move_progress"), 0x168)
            u_ret_off = _hex_int(off.get("unit_retreating"), 0x170)
            u_own_off = _hex_int(off.get("unit_owner_id"), 0x174)
            u_arm_off = _hex_int(off.get("unit_army_id"), 0x178)

            a_id_off = _hex_int(off.get("army_id_off"), 0x10)
            a_gath_off = _hex_int(off.get("army_gathering"), 0x5C)
            a_cmd_off = _hex_int(off.get("army_commander_id"), 0x120)
            a_flt_off = _hex_int(off.get("army_fleet_id"), 0x12C)
            a_sup_off = _hex_int(off.get("army_supply"), 0x180)
            a_raid_off = _hex_int(off.get("army_is_raid"), 0x1D4)

            for uid in unit_ids:
                uobj = self._resolve_pool_obj(unit_pool, uid, u_id_off, u_id_off, uid, pool_tbl, pool_cap)
                if not uobj:
                    continue
                ubuf = self._read_bytes(uobj, u_arm_off + 4)
                if not ubuf or len(ubuf) < u_arm_off + 4:
                    continue
                if struct.unpack_from("<i", ubuf, u_type_off)[0] != 0:
                    continue
                army_id = struct.unpack_from("<I", ubuf, u_arm_off)[0]
                if army_id in (0, _INVALID_HANDLE):
                    continue
                aobj = self._resolve_pool_obj(army_pool, army_id, a_id_off, a_id_off, army_id, pool_tbl, pool_cap)
                if not aobj:
                    continue
                abuf = self._read_bytes(aobj, a_raid_off + 1)
                if not abuf or len(abuf) < a_raid_off + 1:
                    continue

                owner_id = struct.unpack_from("<I", ubuf, u_own_off)[0]
                is_player = player_char_id not in (0, _INVALID_HANDLE) and owner_id == player_char_id
                is_raiding = abuf[a_raid_off] != 0
                if only_player_relevant and not is_player and owner_id not in enemy_char_ids and owner_id not in ally_char_ids and not is_raiding:
                    continue
                loc_ptr = struct.unpack_from("<Q", ubuf, u_prov_off)[0]
                p_id, p_key, wx, wz, _pfort, p_tid = _brief_for_prov_ptr(loc_ptr)
                in_realm = self._is_province_in_player_realm(
                    p_tid, player_char_id, title_pool_ptr, off, realm_title_cache
                )
                if only_player_relevant and not is_player and owner_id not in enemy_char_ids and owner_id not in ally_char_ids and not (is_raiding and in_realm):
                    continue
                soldiers = self._read_army_soldiers(abuf, reg_pool, off)
                if soldiers <= 0 and not is_player:
                    continue
                if is_player:
                    relation = "player"
                    if p_id > 0:
                        player_army_provs.add(p_id)
                elif owner_id in enemy_char_ids:
                    relation = "enemy"
                    if p_id > 0:
                        enemy_army_provs.add(p_id)
                elif owner_id in ally_char_ids:
                    relation = "ally"
                    if p_id > 0:
                        ally_army_provs.add(p_id)
                elif is_raiding and in_realm:
                    relation = "raider"
                    if p_id > 0:
                        enemy_army_provs.add(p_id)
                else:
                    relation = "neutral"

                dst_id = 0
                dst_key = ""
                path_ptr = struct.unpack_from("<Q", ubuf, u_parr_off)[0]
                path_cnt = struct.unpack_from("<i", ubuf, u_pcnt_off)[0]
                if _is_valid_ptr(path_ptr) and 0 < path_cnt <= 256:
                    last_step_ptr = self._read_u64(path_ptr + (path_cnt - 1) * 8)
                    if _is_valid_ptr(last_step_ptr):
                        dst_pid_raw = self._read_i32(last_step_ptr, default=0)
                        if dst_pid_raw > 0:
                            dst_id, dst_key, _, _, _, _ = _brief_for_prov_id(dst_pid_raw)

                move_fp = struct.unpack_from("<q", ubuf, u_mprog_off)[0]
                move_pct = max(0, min(100, int(move_fp // 1000))) if (dst_id > 0 and 0 < move_fp <= 100_000) else 0
                sup_fp = struct.unpack_from("<q", abuf, a_sup_off)[0]
                sup_pct = max(0, min(300, int(sup_fp // 100_000)))
                owner_name = ""
                commander_name = ""
                if relation in ("player", "enemy", "ally", "raider") and _is_valid_ptr(char_pool_ptr):
                    cmd_id = struct.unpack_from("<I", abuf, a_cmd_off)[0]
                    commander_name = self._read_char_display_name(
                        char_pool_ptr, cmd_id, off, pool_tbl, pool_cap, char_name_cache
                    )
                    if not is_player:
                        owner_name = self._read_char_display_name(
                            char_pool_ptr, owner_id, off, pool_tbl, pool_cap, char_name_cache
                        )
                armies.append(
                    ArmySnapshot(
                        unit_id=int(uid),
                        army_id=int(army_id),
                        name=self._resolve_army_name(abuf, off),
                        soldiers=int(soldiers),
                        owner_id=int(owner_id),
                        is_player=is_player,
                        is_selected=(uid == sel_unit_id),
                        province_id=p_id,
                        province_key=p_key,
                        world_x=wx,
                        world_z=wz,
                        dest_province_id=dst_id,
                        dest_province_key=dst_key,
                        move_progress_pct=move_pct,
                        supply_pct=sup_pct,
                        is_retreating=(struct.unpack_from("<i", ubuf, u_ret_off)[0] > 0),
                        is_gathering=(struct.unpack_from("<i", abuf, a_gath_off)[0] != 0),
                        is_raiding=is_raiding,
                        is_embarked=(struct.unpack_from("<I", abuf, a_flt_off)[0] not in (0, _INVALID_HANDLE)),
                        relation=relation,
                        in_player_realm=in_realm,
                        owner_name=owner_name,
                        commander_name=commander_name,
                    )
                )

        def _army_sort_key(a: ArmySnapshot) -> tuple[int, int, int, int]:
            if a.is_selected:
                prio = 0
            elif a.is_player:
                prio = 1
            elif a.relation in ("enemy", "raider") and a.in_player_realm:
                prio = 2
            elif a.relation == "enemy":
                prio = 3
            elif a.relation == "ally":
                prio = 4
            else:
                prio = 5
            return (prio, 0 if a.is_player else 1, -a.soldiers, a.unit_id)

        armies.sort(key=_army_sort_key)
        if len(armies) > max_armies:
            armies = armies[:max_armies]

        sieges: list[SiegeSnapshot] = []
        sm_arr_off = _hex_int(off.get("world_siege_arr"), 0x3F198)
        sm_cnt_off = _hex_int(off.get("world_siege_cnt"), 0x3F1A4)
        sm_hdr = self._read_bytes(world_ptr + sm_arr_off, (sm_cnt_off - sm_arr_off) + 4)
        if sm_hdr and len(sm_hdr) >= (sm_cnt_off - sm_arr_off) + 4 and _is_valid_ptr(siege_pool):
            s_arr_ptr = struct.unpack_from("<Q", sm_hdr, 0)[0]
            s_cnt = struct.unpack_from("<i", sm_hdr, sm_cnt_off - sm_arr_off)[0]
            siege_ids = self._read_u32_array(s_arr_ptr, s_cnt, max_items=128)
            s_id_off = _hex_int(off.get("siege_id_off"), 0x08)
            s_mag_off = _hex_int(off.get("siege_magic_off"), 0x0C)
            s_mag_val = _hex_int(off.get("siege_magic_val"), 0x53696765)
            s_prov_off = _hex_int(off.get("siege_prov_ptr"), 0x210)
            s_prog_off = _hex_int(off.get("siege_progress"), 0x3F0)
            s_ass_off = _hex_int(off.get("siege_assaulting"), 0x46C)
            for sid in siege_ids:
                sobj = self._resolve_pool_obj(siege_pool, sid, s_id_off, s_mag_off, s_mag_val, pool_tbl, pool_cap)
                if not sobj:
                    continue
                sbuf = self._read_bytes(sobj, s_ass_off + 1)
                if not sbuf or len(sbuf) < s_ass_off + 1:
                    continue
                spptr = struct.unpack_from("<Q", sbuf, s_prov_off)[0]
                p_id, p_key, wx, wz, s_fort, p_tid = _brief_for_prov_ptr(spptr)
                if p_id <= 0:
                    continue
                in_realm = self._is_province_in_player_realm(
                    p_tid, player_char_id, title_pool_ptr, off, realm_title_cache
                )
                if in_realm:
                    s_rel = (
                        "enemy_on_us"
                        if (p_id in enemy_army_provs or p_id in player_army_provs or player_wars)
                        else "vassal_war"
                    )
                elif p_id in player_army_provs:
                    s_rel = "player"
                elif p_id in ally_army_provs:
                    s_rel = "ally"
                else:
                    s_rel = "other"
                prog_fp = struct.unpack_from("<q", sbuf, s_prog_off)[0]
                sieges.append(
                    SiegeSnapshot(
                        siege_id=int(sid),
                        province_id=p_id,
                        province_key=p_key,
                        world_x=wx,
                        world_z=wz,
                        progress_pct=self._siege_progress_pct(prog_fp, s_fort),
                        is_assaulting=(sbuf[s_ass_off] != 0),
                        relation=s_rel,
                        in_player_realm=in_realm,
                    )
                )

        combats: list[CombatSnapshot] = []
        cm_arr_off = _hex_int(off.get("world_combat_arr"), 0x3F128)
        cm_cnt_off = _hex_int(off.get("world_combat_cnt"), 0x3F134)
        cm_hdr = self._read_bytes(world_ptr + cm_arr_off, (cm_cnt_off - cm_arr_off) + 4)
        if cm_hdr and len(cm_hdr) >= (cm_cnt_off - cm_arr_off) + 4 and _is_valid_ptr(combat_pool):
            c_arr_ptr = struct.unpack_from("<Q", cm_hdr, 0)[0]
            c_cnt = struct.unpack_from("<i", cm_hdr, cm_cnt_off - cm_arr_off)[0]
            combat_ids = self._read_u32_array(c_arr_ptr, c_cnt, max_items=64)
            c_id_off = _hex_int(off.get("combat_id_off"), 0x08)
            c_atk_off = _hex_int(off.get("combat_attacker_off"), 0x20)
            c_def_off = _hex_int(off.get("combat_defender_off"), 0x378)
            c_men_off = _hex_int(off.get("combat_side_men_off"), 0x98)
            c_phase_off = _hex_int(off.get("combat_phase_off"), 0x6D0)
            c_prov_off = _hex_int(off.get("combat_prov_ptr"), 0x6D8)
            for cid in combat_ids:
                cobj = self._resolve_pool_obj(combat_pool, cid, c_id_off, c_id_off, cid, pool_tbl, pool_cap)
                if not cobj:
                    continue
                cbuf = self._read_bytes(cobj, c_prov_off + 8)
                if not cbuf or len(cbuf) < c_prov_off + 8:
                    continue
                cpptr = struct.unpack_from("<Q", cbuf, c_prov_off)[0]
                p_id, p_key, wx, wz, _, p_tid = _brief_for_prov_ptr(cpptr)
                if p_id <= 0:
                    continue
                in_realm = self._is_province_in_player_realm(
                    p_tid, player_char_id, title_pool_ptr, off, realm_title_cache
                )
                if p_id in player_army_provs:
                    c_rel = "player"
                elif p_id in ally_army_provs or p_id in enemy_army_provs or in_realm:
                    c_rel = "ally_or_war"
                else:
                    c_rel = "other"
                atk_fp = struct.unpack_from("<q", cbuf, c_atk_off + c_men_off)[0]
                def_fp = struct.unpack_from("<q", cbuf, c_def_off + c_men_off)[0]
                phase = struct.unpack_from("<i", cbuf, c_phase_off)[0]
                combats.append(
                    CombatSnapshot(
                        combat_id=int(cid),
                        province_id=p_id,
                        province_key=p_key,
                        world_x=wx,
                        world_z=wz,
                        attacker_men=max(0, int(atk_fp // 100_000)),
                        defender_men=max(0, int(def_fp // 100_000)),
                        is_pursuit=(phase == 2),
                        relation=c_rel,
                        in_player_realm=in_realm,
                    )
                )

        return TacticalWorldSnapshot(
            in_game=True,
            date_text=date_text,
            is_paused=is_paused,
            game_speed=game_speed,
            player_char_id=int(player_char_id),
            selected_unit_id=int(sel_unit_id),
            vp_matrix=vp_matrix,
            armies=tuple(armies),
            sieges=tuple(sieges),
            combats=tuple(combats),
            wars=player_wars,
            world_wars=world_wars,
        )

    def _is_province_in_player_realm(
        self,
        title_id: int,
        player_char_id: int,
        title_pool_ptr: int,
        off: dict[str, Any],
        cache: dict[int, bool],
    ) -> bool:
        if (
            title_id in (0, _INVALID_HANDLE)
            or player_char_id in (0, _INVALID_HANDLE)
            or not _is_valid_ptr(title_pool_ptr)
        ):
            return False
        if title_id in cache:
            return cache[title_id]
        t_id_off = _hex_int(off.get("title_id_off"), 0x10)
        t_mag_off = _hex_int(off.get("title_magic_off"), 0x14)
        t_mag_val = _hex_int(off.get("title_magic_val"), 0x4C616E64)
        t_liege_off = _hex_int(off.get("title_liege_id"), 0x128)
        t_holder_off = _hex_int(off.get("title_holder_id"), 0x168)
        pool_tbl = _hex_int(off.get("pool_table_ptr"), 0x20)
        pool_cap = _hex_int(off.get("pool_cap"), 0x2C)
        seen: set[int] = set()
        cur_tid = title_id
        found = False
        for _ in range(6):
            if cur_tid in (0, _INVALID_HANDLE) or cur_tid in seen:
                break
            seen.add(cur_tid)
            if cur_tid in cache:
                found = cache[cur_tid]
                break
            tobj = self._resolve_pool_obj(title_pool_ptr, cur_tid, t_id_off, t_mag_off, t_mag_val, pool_tbl, pool_cap)
            if not tobj:
                break
            tbuf = self._read_bytes(tobj, t_holder_off + 4)
            if not tbuf or len(tbuf) < t_holder_off + 4:
                break
            if struct.unpack_from("<I", tbuf, t_holder_off)[0] == player_char_id:
                found = True
                break
            cur_tid = struct.unpack_from("<I", tbuf, t_liege_off)[0]
        cache[title_id] = found
        return found

    def _read_char_display_name(
        self,
        char_pool_ptr: int,
        char_id: int,
        off: dict[str, Any],
        pool_tbl: int,
        pool_cap: int,
        cache: dict[int, str],
    ) -> str:
        if char_id in (0, _INVALID_HANDLE) or not _is_valid_ptr(char_pool_ptr):
            return ""
        if char_id in cache:
            return cache[char_id]
        c_id_off = _hex_int(off.get("char_id_off"), 0x18)
        c_mag_off = _hex_int(off.get("char_magic_off"), 0x1C)
        c_mag_val = _hex_int(off.get("char_magic_val"), 0x43686172)
        c_name_off = _hex_int(off.get("char_first_name_stdstr"), 0x20)
        cobj = self._resolve_pool_obj(char_pool_ptr, char_id, c_id_off, c_mag_off, c_mag_val, pool_tbl, pool_cap)
        name = ""
        if cobj:
            raw = self._read_std_str_at(cobj + c_name_off)
            if raw:
                name = clean_jomini_text(" ".join(raw.replace("_", " ").split()))
        cache[char_id] = name
        return name

    def _read_player_wars(
        self,
        base: int,
        world_ptr: int,
        player_char_id: int,
        wms: dict[str, Any],
        off: dict[str, Any],
        pool_tbl: int,
        pool_cap: int,
        title_pool_ptr: int,
        *,
        include_world_wars: bool = True,
        char_pool_ptr: int = 0,
        char_name_cache: dict[int, str] | None = None,
    ) -> tuple[tuple[WarSnapshot, ...], tuple[WarSnapshot, ...], set[int], set[int]]:
        """Read active player wars, optional world wars, and allied/enemy character ID sets fail-closed."""
        if player_char_id in (0, _INVALID_HANDLE) or not wms.get("war_available"):
            return (), (), set(), set()
        globals_rva = wms.get("globals_rva") or {}
        vtables_rva = wms.get("vtables_rva") or {}
        rva_wpool = globals_rva.get("g_WarPool")
        if not rva_wpool:
            return (), (), set(), set()
        war_pool = self._read_u64(base + _hex_int(rva_wpool))
        if not _is_valid_ptr(war_pool):
            return (), (), set(), set()

        wm_arr_off = _hex_int(off.get("world_war_arr"), 0x3F350)
        wm_cnt_off = _hex_int(off.get("world_war_cnt"), 0x3F35C)
        wm_hdr = self._read_bytes(world_ptr + wm_arr_off, (wm_cnt_off - wm_arr_off) + 4)
        if not wm_hdr or len(wm_hdr) < (wm_cnt_off - wm_arr_off) + 4:
            return (), (), set(), set()
        w_arr_ptr = struct.unpack_from("<Q", wm_hdr, 0)[0]
        w_cnt = struct.unpack_from("<i", wm_hdr, wm_cnt_off - wm_arr_off)[0]
        war_ids = self._read_u32_array(w_arr_ptr, w_cnt, max_items=256)
        if not war_ids:
            return (), (), set(), set()

        w_id_off = _hex_int(off.get("war_id_off"), 0x08)
        w_mag_off = _hex_int(off.get("war_magic_off"), 0x0C)
        w_mag_val = _hex_int(off.get("war_magic_val"), 0x5761725F)
        w_atk_off = _hex_int(off.get("war_atk_arr"), 0x28)
        w_def_off = _hex_int(off.get("war_def_arr"), 0x88)
        w_part_cid_off = _hex_int(off.get("war_part_char_id"), 0x08)
        w_titles_off = _hex_int(off.get("war_target_titles_arr"), 0x278)
        vt_war0 = base + _hex_int(vtables_rva.get("CWar")) if vtables_rva.get("CWar") else 0
        vt_part = base + _hex_int(vtables_rva.get("CWarParticipant")) if vtables_rva.get("CWarParticipant") else 0
        t_id_off = _hex_int(off.get("title_id_off"), 0x10)
        t_mag_off = _hex_int(off.get("title_magic_off"), 0x14)
        t_mag_val = _hex_int(off.get("title_magic_val"), 0x4C616E64)
        t_tmpl_off = _hex_int(off.get("title_template_ptr"), 0x50)
        t_key_off = _hex_int(off.get("title_template_key_stdstr"), 0x18)
        name_cache = char_name_cache if char_name_cache is not None else {}

        def _read_side_cids(wbuf: bytes, arr_off: int) -> tuple[int, ...]:
            p_arr, _cap, p_cnt = struct.unpack_from("<Qii", wbuf, arr_off)
            if not _is_valid_ptr(p_arr) or not (0 < p_cnt <= 64):
                return ()
            raw_ptrs = self._read_bytes(p_arr, p_cnt * 8)
            if not raw_ptrs or len(raw_ptrs) < p_cnt * 8:
                return ()
            cids: list[int] = []
            for i in range(p_cnt):
                pp = struct.unpack_from("<Q", raw_ptrs, i * 8)[0]
                if not _is_valid_ptr(pp):
                    continue
                pbuf = self._read_bytes(pp, max(w_part_cid_off + 4, 8))
                if not pbuf or len(pbuf) < w_part_cid_off + 4:
                    continue
                if vt_part and struct.unpack_from("<Q", pbuf, 0)[0] != vt_part:
                    continue
                cid = struct.unpack_from("<I", pbuf, w_part_cid_off)[0]
                if cid not in (0, _INVALID_HANDLE) and cid not in cids:
                    cids.append(int(cid))
            return tuple(cids)

        wars_out: list[WarSnapshot] = []
        world_wars_out: list[WarSnapshot] = []
        enemies: set[int] = set()
        allies: set[int] = set()
        req_wbuf = max(w_titles_off + 16, w_def_off + 16, 0xE0)
        for wid in war_ids:
            wobj = self._resolve_pool_obj(war_pool, wid, w_id_off, w_mag_off, w_mag_val, pool_tbl, pool_cap)
            if not wobj:
                continue
            wbuf = self._read_bytes(wobj, req_wbuf)
            if not wbuf or len(wbuf) < req_wbuf:
                continue
            if vt_war0 and struct.unpack_from("<Q", wbuf, 0)[0] != vt_war0:
                continue
            atk_ids = _read_side_cids(wbuf, w_atk_off)
            def_ids = _read_side_cids(wbuf, w_def_off)
            is_player_war = False
            is_attacker = False
            is_leader = False
            if player_char_id in atk_ids:
                is_player_war = True
                is_attacker = True
                is_leader = bool(atk_ids and atk_ids[0] == player_char_id)
                allies.update(c for c in atk_ids if c != player_char_id)
                enemies.update(def_ids)
            elif player_char_id in def_ids:
                is_player_war = True
                is_attacker = False
                is_leader = bool(def_ids and def_ids[0] == player_char_id)
                allies.update(c for c in def_ids if c != player_char_id)
                enemies.update(atk_ids)
            elif not include_world_wars or len(world_wars_out) >= 128:
                continue

            # Verified CK3 1.21.2 CWar ticking warscore sub-structs (+0x20 atk, +0x80 def)
            atk_tick = int(struct.unpack_from("<q", wbuf, 0x40)[0] // 100_000) if wbuf[0x78] != 0 else 0
            def_tick = int(struct.unpack_from("<q", wbuf, 0xA0)[0] // 100_000) if wbuf[0xD8] != 0 else 0
            ticking_pct = max(-100, min(100, atk_tick - def_tick))

            target_keys: list[str] = []
            if _is_valid_ptr(title_pool_ptr):
                tp_ptr, _tcap, tp_cnt = struct.unpack_from("<Qii", wbuf, w_titles_off)
                max_tgts = 4 if is_player_war else 2
                for tid in self._read_u32_array(tp_ptr, min(max(tp_cnt, 0), max_tgts), max_items=max_tgts):
                    tobj = self._resolve_pool_obj(title_pool_ptr, tid, t_id_off, t_mag_off, t_mag_val, pool_tbl, pool_cap)
                    if not tobj:
                        continue
                    tmpl = self._read_u64(tobj + t_tmpl_off)
                    if _is_valid_ptr(tmpl):
                        tkey = self._read_std_str_at(tmpl + t_key_off).strip()
                        if tkey:
                            target_keys.append(tkey)
            p_atk_id = atk_ids[0] if atk_ids else 0
            p_def_id = def_ids[0] if def_ids else 0
            p_atk_name = ""
            p_def_name = ""
            if _is_valid_ptr(char_pool_ptr):
                p_atk_name = self._read_char_display_name(
                    char_pool_ptr, p_atk_id, off, pool_tbl, pool_cap, name_cache
                )
                p_def_name = self._read_char_display_name(
                    char_pool_ptr, p_def_id, off, pool_tbl, pool_cap, name_cache
                )
            ws = WarSnapshot(
                war_id=int(wid),
                is_attacker=is_attacker,
                is_leader=is_leader,
                primary_attacker_id=p_atk_id,
                primary_defender_id=p_def_id,
                attacker_ids=atk_ids,
                defender_ids=def_ids,
                target_title_keys=tuple(target_keys),
                primary_attacker_name=p_atk_name,
                primary_defender_name=p_def_name,
                attacker_count=len(atk_ids),
                defender_count=len(def_ids),
                is_player_war=is_player_war,
                ticking_score_pct=ticking_pct,
            )
            if is_player_war:
                wars_out.append(ws)
            else:
                world_wars_out.append(ws)
        return tuple(wars_out), tuple(world_wars_out), enemies, allies

    def read_camera_province(self) -> WorldCameraSnapshot:
        """Read live camera position and O(1) center-map province state from ck3.exe."""
        pid, base, schema = self._provider.get_validated_process_info()
        if pid <= 0 or not _is_valid_ptr(base):
            self.invalidate_cache()
            return WorldCameraSnapshot(in_game=False, error_reason="Gioco non attivo.")

        wms = schema.get("world_map_schema") or {}
        if not wms.get("available"):
            self.invalidate_cache()
            return WorldCameraSnapshot(
                in_game=False,
                error_reason="Mappa live disabilitata: schema mondo non disponibile per questa build.",
            )

        globals_rva = wms.get("globals_rva") or {}
        vtables_rva = wms.get("vtables_rva") or {}
        off = wms.get("offsets") or {}

        rva_jmap = _hex_int(globals_rva.get("g_JominiMap"))
        rva_gs = _hex_int(globals_rva.get("g_GameState"))
        rva_player = _hex_int(globals_rva.get("g_PlayerCharID"))
        rva_char_pool = _hex_int(globals_rva.get("g_CharPool"))
        rva_title_pool = _hex_int(globals_rva.get("g_TitlePool"))
        rva_siege_pool = _hex_int(globals_rva.get("g_SiegePool"))

        valid_jmap_vts = {
            base + rva
            for rva in (
                _hex_int(vtables_rva.get("CMap")),
                _hex_int(vtables_rva.get("CJominiMap")),
            )
            if rva > 0
        }

        idler_ptr, _gfx, handler_ptr, cam_ptr, cam_err = self._resolve_active_handler_and_camera(base, wms)
        if cam_err:
            self.invalidate_cache()
            return WorldCameraSnapshot(in_game=False, error_reason=cam_err)

        off_lx = _hex_int(off.get("camera_look_x"), 0x728)
        off_zstep = _hex_int(off.get("camera_zoom_step"), 0x744)
        cam_buf = self._read_bytes(cam_ptr + off_lx, (off_zstep - off_lx) + 4)
        if not cam_buf or len(cam_buf) < (off_zstep - off_lx) + 4:
            return WorldCameraSnapshot(in_game=False, error_reason="Errore lettura coordinate camera.")

        cam_x, cam_y, cam_z, zoom_dist = struct.unpack_from("<ffff", cam_buf, 0)
        zoom_step = struct.unpack_from("<i", cam_buf, off_zstep - off_lx)[0]
        if not (math.isfinite(cam_x) and math.isfinite(cam_z) and math.isfinite(zoom_dist)):
            return WorldCameraSnapshot(in_game=False, error_reason="Coordinate camera non valide.")

        cur_x, cur_y, cur_z, cur_zoom = cam_x, cam_y, cam_z, zoom_dist
        is_moving = False
        off_cur = _hex_int(off.get("camera_cur_look_x"), 0x710)
        if off_cur < off_lx:
            cb_cur = self._read_bytes(cam_ptr + off_cur, 16)
            if cb_cur and len(cb_cur) == 16:
                cx0, cy0, cz0, czoom0 = struct.unpack("<ffff", cb_cur)
                if all(math.isfinite(v) for v in (cx0, cy0, cz0, czoom0)) and not (cx0 == 0.0 and cz0 == 0.0 and cam_x != 0.0):
                    cur_x, cur_y, cur_z, cur_zoom = cx0, cy0, cz0, czoom0
                    is_moving = math.hypot(cur_x - cam_x, cur_z - cam_z) > 0.5 or abs(cur_zoom - zoom_dist) > 0.5

        jmap_ptr = self._read_u64(base + rva_jmap)
        if not _is_valid_ptr(jmap_ptr) or not valid_jmap_vts or self._read_u64(jmap_ptr) not in valid_jmap_vts:
            self.invalidate_cache()
            return WorldCameraSnapshot(in_game=False, error_reason="Griglia mappa non disponibile.")

        pixel_grid_ptr = 0
        map_w = 0
        map_h = 0
        with self._cache_lock:
            cached_grid = self._grid_cache
        if cached_grid is not None and cached_grid[0] == pid and cached_grid[1] == jmap_ptr:
            _, _, pixel_grid_ptr, map_w, map_h = cached_grid
        else:
            jmap_hdr = self._read_bytes(jmap_ptr, 0x20)
            if not jmap_hdr or len(jmap_hdr) < 0x10:
                self.invalidate_cache()
                return WorldCameraSnapshot(in_game=False, error_reason="Intestazione CJominiMap illeggibile.")
            map_w = struct.unpack_from("<i", jmap_hdr, _hex_int(off.get("jmap_width"), 0x08))[0]
            map_h = struct.unpack_from("<i", jmap_hdr, _hex_int(off.get("jmap_height"), 0x0C))[0]
            map_gen_ptr = self._read_u64(jmap_ptr + _hex_int(off.get("jmap_generator_ptr"), 0x240))
            if (map_w <= 0 or map_h <= 0) and _is_valid_ptr(map_gen_ptr):
                mg_dim = self._read_bytes(map_gen_ptr + 0x50, 8)
                if mg_dim and len(mg_dim) == 8:
                    map_w, map_h = struct.unpack("<ii", mg_dim)
            pixel_grid_ptr = self._read_u64(map_gen_ptr + _hex_int(off.get("mapgen_pixel_grid_ptr"), 0x20)) if _is_valid_ptr(map_gen_ptr) else 0
            if not _is_valid_ptr(pixel_grid_ptr) or not (256 <= map_w <= 65536) or not (256 <= map_h <= 65536):
                self.invalidate_cache()
                return WorldCameraSnapshot(in_game=False, error_reason="Griglia pixel province non valida.")
            with self._cache_lock:
                self._grid_cache = (pid, jmap_ptr, pixel_grid_ptr, map_w, map_h)

        px = max(0, min(map_w - 1, int(cam_x)))
        raw_pz = max(0, min(map_h - 1, int(cam_z)))
        pz = (map_h - 1 - raw_pz) if bool(wms.get("pixel_grid_z_flipped", False)) else raw_pz
        px_bytes = self._read_bytes(pixel_grid_ptr + (pz * map_w + px) * 2, 2)
        if not px_bytes or len(px_bytes) < 2:
            return WorldCameraSnapshot(in_game=False, error_reason="Errore lettura indice provincia.")
        prov_id = struct.unpack("<H", px_bytes)[0]

        gs_ptr = self._read_u64(base + rva_gs)
        world_ptr = self._read_u64(gs_ptr + _hex_int(off.get("gamestate_world_ptr"), 0xA0)) if _is_valid_ptr(gs_ptr) else 0
        if not _is_valid_ptr(world_ptr):
            return WorldCameraSnapshot(in_game=False, error_reason="Mondo di gioco non disponibile.")

        date_text, is_paused, game_speed = self._read_clock_from_addrs(gs_ptr, idler_ptr, off)
        _sel_uid, sel_army_name, sel_army_soldiers = self._read_selected_army_brief(base, handler_ptr, wms)

        # Read strictly 16 bytes at CProvinceManager array + count (world + 0x4140 .. +0x4150)
        pm_buf = self._read_bytes(world_ptr + _hex_int(off.get("world_prov_arr"), 0x4140), 16)
        if not pm_buf or len(pm_buf) < 16:
            return WorldCameraSnapshot(in_game=False, error_reason="CProvinceManager non leggibile.")
        prov_arr_ptr = struct.unpack_from("<Q", pm_buf, 0)[0]
        prov_cnt_off = _hex_int(off.get("world_prov_cnt"), 0x414C) - _hex_int(off.get("world_prov_arr"), 0x4140)
        prov_cnt = struct.unpack_from("<i", pm_buf, prov_cnt_off)[0]
        if not _is_valid_ptr(prov_arr_ptr) or prov_id <= 0 or prov_id >= prov_cnt:
            return WorldCameraSnapshot(
                in_game=True,
                cam_x=cam_x,
                cam_y=cam_y,
                cam_z=cam_z,
                zoom_dist=zoom_dist,
                zoom_step=zoom_step,
                province_id=prov_id,
                cur_cam_x=cur_x,
                cur_cam_y=cur_y,
                cur_cam_z=cur_z,
                cur_zoom_dist=cur_zoom,
                is_camera_moving=is_moving,
                date_text=date_text,
                is_paused=is_paused,
                game_speed=game_speed,
                selected_army_name=sel_army_name,
                selected_army_soldiers=sel_army_soldiers,
            )

        prov_ptr = self._read_u64(prov_arr_ptr + prov_id * 8)
        off_pmagic = _hex_int(off.get("prov_magic_off"), 0xB24)
        prov_buf = self._read_bytes(prov_ptr, off_pmagic + 4) if _is_valid_ptr(prov_ptr) else None
        if not prov_buf or len(prov_buf) < off_pmagic + 4:
            return WorldCameraSnapshot(
                in_game=True,
                cam_x=cam_x,
                cam_y=cam_y,
                cam_z=cam_z,
                zoom_dist=zoom_dist,
                zoom_step=zoom_step,
                province_id=prov_id,
                cur_cam_x=cur_x,
                cur_cam_y=cur_y,
                cur_cam_z=cur_z,
                cur_zoom_dist=cur_zoom,
                is_camera_moving=is_moving,
                date_text=date_text,
                is_paused=is_paused,
                game_speed=game_speed,
                selected_army_name=sel_army_name,
                selected_army_soldiers=sel_army_soldiers,
            )

        if struct.unpack_from("<I", prov_buf, off_pmagic)[0] != _hex_int(off.get("prov_magic_val"), 0x50726F76):
            return WorldCameraSnapshot(in_game=True, cam_x=cam_x, cam_y=cam_y, cam_z=cam_z, zoom_dist=zoom_dist, zoom_step=zoom_step, province_id=prov_id)

        tmpl_ptr = struct.unpack_from("<Q", prov_buf, _hex_int(off.get("prov_template_ptr"), 0x08))[0]
        prov_key = (
            self._read_std_str_at(tmpl_ptr + _hex_int(off.get("prov_template_key_stdstr"), 0x28))
            if _is_valid_ptr(tmpl_ptr)
            else ""
        )
        title_id = struct.unpack_from("<I", prov_buf, _hex_int(off.get("prov_title_id"), 0x9C0))[0]
        siege_id = struct.unpack_from("<i", prov_buf, _hex_int(off.get("prov_siege_id"), 0xA20))[0]
        fort_level = struct.unpack_from("<i", prov_buf, _hex_int(off.get("prov_fort_level"), 0xB18))[0]

        siege_progress_pct = -1
        siege_assaulting = False
        if siege_id != -1 and siege_id >= 0 and rva_siege_pool:
            siege_pool = self._read_u64(base + rva_siege_pool)
            sobj = self._resolve_pool_obj(
                siege_pool,
                int(siege_id),
                _hex_int(off.get("siege_id_off"), 0x08),
                _hex_int(off.get("siege_magic_off"), 0x0C),
                _hex_int(off.get("siege_magic_val"), 0x53696765),
                _hex_int(off.get("pool_table_ptr"), 0x20),
                _hex_int(off.get("pool_cap"), 0x2C),
            )
            if sobj:
                s_prog_off = _hex_int(off.get("siege_progress"), 0x3F0)
                s_ass_off = _hex_int(off.get("siege_assaulting"), 0x46C)
                sbuf = self._read_bytes(sobj + s_prog_off, (s_ass_off - s_prog_off) + 1)
                if sbuf and len(sbuf) >= (s_ass_off - s_prog_off) + 1:
                    prog_fp = struct.unpack_from("<q", sbuf, 0)[0]
                    siege_progress_pct = self._siege_progress_pct(prog_fp, fort_level)
                    siege_assaulting = sbuf[s_ass_off - s_prog_off] != 0

        player_char_id = self._read_u32(base + rva_player)
        title_pool_ptr = self._read_u64(base + rva_title_pool)
        _ = self._read_u64(base + rva_char_pool)

        title_tier = -1
        holder_id = 0
        is_player_owned = False
        is_vassal_realm = False

        if title_id not in (0, _INVALID_HANDLE) and _is_valid_ptr(title_pool_ptr):
            t_id_off = _hex_int(off.get("title_id_off"), 0x10)
            t_mag_off = _hex_int(off.get("title_magic_off"), 0x14)
            t_mag_val = _hex_int(off.get("title_magic_val"), 0x4C616E64)
            t_tmpl_off = _hex_int(off.get("title_template_ptr"), 0x50)
            t_tier_off = _hex_int(off.get("title_template_tier_off"), 0x6C)
            t_liege_off = _hex_int(off.get("title_liege_id"), 0x128)
            t_holder_off = _hex_int(off.get("title_holder_id"), 0x168)
            pool_tbl = _hex_int(off.get("pool_table_ptr"), 0x20)
            pool_cap = _hex_int(off.get("pool_cap"), 0x2C)

            seen_titles: set[int] = set()
            cur_tid = title_id
            for step_idx in range(6):
                if cur_tid in (0, _INVALID_HANDLE) or cur_tid in seen_titles:
                    break
                seen_titles.add(cur_tid)
                tobj = self._resolve_pool_obj(title_pool_ptr, cur_tid, t_id_off, t_mag_off, t_mag_val, pool_tbl, pool_cap)
                if not tobj:
                    break
                tbuf = self._read_bytes(tobj, t_holder_off + 4)
                if not tbuf or len(tbuf) < t_holder_off + 4:
                    break
                if step_idx == 0:
                    t_tmpl = struct.unpack_from("<Q", tbuf, t_tmpl_off)[0]
                    if _is_valid_ptr(t_tmpl):
                        tier_bytes = self._read_bytes(t_tmpl + t_tier_off, 4)
                        if tier_bytes and len(tier_bytes) >= 4:
                            key_addr = t_tmpl + _hex_int(off.get("title_template_key_stdstr"), 0x18)
                            title_tier = camera_tier(struct.unpack("<i", tier_bytes)[0], self._read_std_str_at(key_addr))
                cur_holder = struct.unpack_from("<I", tbuf, t_holder_off)[0]
                if step_idx == 0:
                    holder_id = cur_holder
                if player_char_id not in (0, _INVALID_HANDLE) and cur_holder == player_char_id:
                    if step_idx == 0:
                        is_player_owned = True
                    else:
                        is_vassal_realm = True
                    break
                cur_tid = struct.unpack_from("<I", tbuf, t_liege_off)[0]

        return WorldCameraSnapshot(
            in_game=True,
            cam_x=cam_x,
            cam_y=cam_y,
            cam_z=cam_z,
            zoom_dist=zoom_dist,
            zoom_step=int(zoom_step),
            province_id=int(prov_id),
            province_key=prov_key,
            title_id=int(title_id),
            title_tier=int(title_tier),
            holder_id=int(holder_id),
            is_player_owned=is_player_owned,
            is_vassal_realm=is_vassal_realm,
            fort_level=max(0, int(fort_level)),
            under_siege=(siege_id != -1 and siege_id >= 0),
            cur_cam_x=cur_x,
            cur_cam_y=cur_y,
            cur_cam_z=cur_z,
            cur_zoom_dist=cur_zoom,
            is_camera_moving=is_moving,
            date_text=date_text,
            is_paused=is_paused,
            game_speed=game_speed,
            selected_army_name=sel_army_name,
            selected_army_soldiers=sel_army_soldiers,
            siege_progress_pct=siege_progress_pct,
            siege_assaulting=siege_assaulting,
        )

    @staticmethod
    def _siege_progress_pct(prog_fp: int, fort_level: int) -> int:
        prog_pts = max(0, int(prog_fp // 100_000))
        max_pts = max(200, 200 * (1 + max(0, int(fort_level))))
        return max(0, min(100, (prog_pts * 100) // max_pts))
