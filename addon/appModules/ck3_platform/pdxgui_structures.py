# -*- coding: UTF-8 -*-
"""Binary structure decoders for CK3 native CPdxGui widgets, shortcuts, and tooltips."""

from __future__ import annotations

import struct
from typing import Callable

from ..ck3_core.text_cleaner import clean_jomini_text

_MIN_USER_PTR = 0x10000
_MAX_USER_PTR = 0x7FFFFFFFFFFF

_SPECIAL_SDL_KEYS: dict[int, str] = {
    0x08: "Backspace",
    0x09: "Tab",
    0x0D: "Invio",
    0x1B: "Esc",
    0x20: "Spazio",
    0x7F: "Canc",
}

_SDL_SCANCODE_NAMES: dict[int, str] = {
    74: "Home",
    75: "PagSu",
    77: "Fine",
    78: "PagGiù",
    79: "Freccia Destra",
    80: "Freccia Sinistra",
    81: "Freccia Giù",
    82: "Freccia Su",
}

SHORTCUT_NAME_FALLBACKS: dict[str, str] = {
    "close_window": "Esc",
    "go_back": "B",
    "confirm": "Invio",
    "find_title": "V",
    "find_character": "C",
}


def _is_valid_ptr(ptr: int) -> bool:
    return _MIN_USER_PTR <= ptr <= _MAX_USER_PTR


def format_sdl_key_combo(keycode: int, modifiers: int) -> str:
    """Format an SDL2 keycode and modifier mask as an NVDA-friendly Italian combo string."""
    if keycode <= 0 or (keycode & 0x80000000) != 0:
        return ""

    if keycode in _SPECIAL_SDL_KEYS:
        key_name = _SPECIAL_SDL_KEYS[keycode]
    elif 0x21 <= keycode <= 0x7E:
        key_name = chr(keycode).upper()
    elif (keycode & 0x40000000) != 0:
        sc = keycode & 0x3FFFFFFF
        if 58 <= sc <= 69:
            key_name = f"F{sc - 57}"
        else:
            key_name = _SDL_SCANCODE_NAMES.get(sc, "")
    else:
        key_name = ""

    if not key_name:
        return ""

    if 0 < modifiers <= 0x0F:
        shift = bool(modifiers & 0x01)
        ctrl = bool(modifiers & 0x02)
        alt = bool(modifiers & 0x04)
    else:
        ctrl = bool(modifiers & 0x00C0)
        alt = bool(modifiers & 0x0300)
        shift = bool(modifiers & 0x0003)

    parts = [name for active, name in ((ctrl, "Control"), (alt, "Alt"), (shift, "Shift")) if active]
    parts.append(key_name)
    return " più ".join(parts)


def read_shortcut_table(
    read_bytes_fn: Callable[[int, int], bytes | None],
    shortcut_mgr_ptr: int,
    entries_off: int = 0x68,
    count_off: int = 0x74,
    entry_cache: dict[int, str] | None = None,
) -> dict[int, str]:
    """Read ShortcutManager entries and return {shortcut_id: formatted_combo}."""
    if not _is_valid_ptr(shortcut_mgr_ptr):
        return {}
    mgr_buf = read_bytes_fn(shortcut_mgr_ptr, count_off + 4)
    if not mgr_buf or len(mgr_buf) < count_off + 4:
        return {}

    arr_ptr = struct.unpack_from("<Q", mgr_buf, entries_off)[0]
    cap = struct.unpack_from("<I", mgr_buf, entries_off + 8)[0] if entries_off + 12 <= len(mgr_buf) else 0
    count = struct.unpack_from("<I", mgr_buf, count_off)[0]
    if not _is_valid_ptr(arr_ptr) or count == 0 or count > 65536:
        return {}
    if cap != 0 and (count > cap or cap > 65536):
        return {}

    if entry_cache is not None and len(entry_cache) >= 8192:
        entry_cache.clear()

    entry_limit = min(count, 4096)
    ptrs_raw = read_bytes_fn(arr_ptr, entry_limit * 8)
    if not ptrs_raw or len(ptrs_raw) < entry_limit * 8:
        return {}

    table: dict[int, str] = {}
    for idx in range(entry_limit):
        entry_ptr = struct.unpack_from("<Q", ptrs_raw, idx * 8)[0]
        if not _is_valid_ptr(entry_ptr):
            continue
        if entry_cache is not None and entry_ptr in entry_cache:
            cached_combo = entry_cache[entry_ptr]
            if cached_combo:
                table[idx] = cached_combo
            continue
        ebuf = read_bytes_fn(entry_ptr, 0x14)
        if not ebuf or len(ebuf) < 0x10:
            continue
        combo_ptr = struct.unpack_from("<Q", ebuf, 0x00)[0]
        combo_cap = struct.unpack_from("<I", ebuf, 0x08)[0]
        combo_cnt = struct.unpack_from("<I", ebuf, 0x0C)[0]
        combo_found = ""
        if _is_valid_ptr(combo_ptr) and 0 < combo_cnt <= 256 and (combo_cap == 0 or combo_cnt <= combo_cap):
            k_limit = min(combo_cnt, 8)
            combos_raw = read_bytes_fn(combo_ptr, k_limit * 8)
            if combos_raw and len(combos_raw) >= k_limit * 8:
                for j in range(k_limit):
                    keycode, modifiers = struct.unpack_from("<iI", combos_raw, j * 8)
                    combo = format_sdl_key_combo(keycode, modifiers)
                    if combo:
                        combo_found = combo
                        break
        if entry_cache is not None:
            entry_cache[entry_ptr] = combo_found
        if combo_found:
            table[idx] = combo_found
    return table


def extract_widget_shortcut(
    wb: bytes,
    read_std_str_fn: Callable[[bytes, int], str | None],
    shortcut_table: dict[int, str],
    name_off: int = 0x338,
    id_off: int = 0x358,
) -> tuple[str, str]:
    """Extract (shortcut_name, shortcut_hint) from widget buffer and shortcut table."""
    if not wb or len(wb) < id_off + 4:
        return "", ""
    sc_name = (read_std_str_fn(wb, name_off) or "").strip()
    sc_id = struct.unpack_from("<i", wb, id_off)[0]
    if sc_id >= 0 and sc_id in shortcut_table:
        return sc_name, shortcut_table[sc_id]
    return sc_name, SHORTCUT_NAME_FALLBACKS.get(sc_name, "")


def extract_tooltip_metadata(
    wb: bytes,
    enabled: bool,
    strict_presence: bool,
    read_bytes_fn: Callable[[int, int], bytes | None],
    read_std_str_fn: Callable[[bytes, int], str | None],
    offsets: dict[str, int],
    *,
    need_text: bool = True,
    dh_lazy_cache: dict[int, int] | None = None,
    dh_buf_cache: dict[int, bytes] | None = None,
    tt_cache: dict[tuple[int, bool], str] | None = None,
    dh_hdr_size: int = 0xB8,
) -> tuple[str, bool]:
    """Extract (static_tooltip, own_has_tooltip) from native widget tooltip metadata."""
    if not wb or len(wb) < 0x210:
        return "", True

    flags_d1 = wb[offsets["flags_d1"]]
    tt_enabled = (flags_d1 & offsets["tooltip_enabled_mask"]) != 0

    tt_ptr = struct.unpack_from("<Q", wb, offsets.get("tooltip_info_ptr", 0x200))[0]
    tt_desc = struct.unpack_from("<Q", wb, offsets.get("tooltip_desc_ptr", 0x208))[0]
    dh_ptr = struct.unpack_from("<Q", wb, offsets.get("data_handler_ptr", 0xE0))[0]

    pre_cb_ptr_off = offsets.get("widget_pre_cb_ptr", 0x88)
    pre_cb_cnt_off = offsets.get("widget_pre_cb_cnt", 0x94)
    pre_cb_ptr = struct.unpack_from("<Q", wb, pre_cb_ptr_off)[0] if len(wb) >= pre_cb_ptr_off + 8 else 0
    pre_cb_cnt = struct.unpack_from("<I", wb, pre_cb_cnt_off)[0] if len(wb) >= pre_cb_cnt_off + 4 else 0
    if _is_valid_ptr(pre_cb_ptr) and (0 < pre_cb_cnt <= 64):
        return "", True
    if not strict_presence and flags_d1 == 0 and tt_ptr == 0 and tt_desc == 0 and dh_ptr == 0:
        return "", True
    if strict_presence and not tt_enabled:
        return "", False
    if tt_desc != 0:
        return "", bool(tt_enabled)

    if _is_valid_ptr(dh_ptr):
        cnt = dh_lazy_cache.get(dh_ptr, -1) if dh_lazy_cache is not None else -1
        if cnt < 0:
            dh_off = offsets["data_handler_lazy_tt_count"]
            dh_buf = dh_buf_cache.get(dh_ptr) if dh_buf_cache is not None else None
            if not dh_buf or len(dh_buf) < dh_off + 4:
                min_sz = max(0x60, dh_off + 4)
                read_sz = max(dh_hdr_size, dh_off + 4) if dh_buf_cache is not None else min_sz
                dh_buf = read_bytes_fn(dh_ptr, read_sz)
                if (not dh_buf or len(dh_buf) < dh_off + 4) and read_sz > min_sz:
                    dh_buf = read_bytes_fn(dh_ptr, min_sz)
                if dh_buf and dh_buf_cache is not None and len(dh_buf_cache) < 8192:
                    dh_buf_cache[dh_ptr] = dh_buf
            if dh_buf and len(dh_buf) >= dh_off + 4:
                cnt = struct.unpack_from("<I", dh_buf, dh_off)[0]
                if dh_lazy_cache is not None and len(dh_lazy_cache) < 8192:
                    dh_lazy_cache[dh_ptr] = cnt
        if 0 < cnt <= 256:
            return "", bool(tt_enabled)

    if not _is_valid_ptr(tt_ptr):
        return "", False
    if not need_text:
        return "", bool(tt_enabled)

    own_has_tt = bool(tt_enabled and tt_ptr != 0)
    tt_key = (tt_ptr, bool(enabled))
    if tt_cache is not None and tt_key in tt_cache:
        return tt_cache[tt_key], own_has_tt

    chosen = ""
    tt_buf = read_bytes_fn(tt_ptr, 0x70)
    if tt_buf:
        main_off = offsets.get("tooltip_obj_main_stdstr", 0x10)
        delayed_off = offsets.get("tooltip_obj_delayed_stdstr", 0x30)
        disabled_off = offsets.get("tooltip_obj_disabled_stdstr", 0x50)
        if not enabled:
            chosen = (read_std_str_fn(tt_buf, disabled_off) or "").strip()
        if not chosen:
            chosen = (read_std_str_fn(tt_buf, main_off) or "").strip()
        if not chosen:
            chosen = (read_std_str_fn(tt_buf, delayed_off) or "").strip()

    static_tip = clean_jomini_text(chosen) if chosen else ""
    if tt_cache is not None and len(tt_cache) < 8192:
        tt_cache[tt_key] = static_tip
    return static_tip, own_has_tt


def read_datacontext_type_names(
    read_bytes_fn: Callable[[int, int], bytes | None],
    read_std_str_fn: Callable[[bytes, int], str | None],
    arr_addr: int,
    cnt_addr: int,
    stride: int = 0x20,
    max_types: int = 2048,
) -> tuple[str, ...]:
    """Read g_DataContextTypeNames std::string array (da type_id a type_name) fail-safely."""
    if not _is_valid_ptr(arr_addr) or not _is_valid_ptr(cnt_addr) or stride < 32:
        return ()
    arr_raw = read_bytes_fn(arr_addr, 8)
    cnt_raw = read_bytes_fn(cnt_addr, 4)
    if not arr_raw or len(arr_raw) < 8 or not cnt_raw or len(cnt_raw) < 4:
        return ()
    arr_ptr = struct.unpack("<Q", arr_raw)[0]
    cnt = struct.unpack("<i", cnt_raw)[0]
    if not _is_valid_ptr(arr_ptr) or cnt <= 0 or cnt > max_types:
        return ()
    table_raw = read_bytes_fn(arr_ptr, cnt * stride)
    if not table_raw or len(table_raw) < cnt * stride:
        return ()
    names: list[str] = []
    for idx in range(cnt):
        name = (read_std_str_fn(table_raw, idx * stride) or "").strip()
        names.append(name)
    return tuple(names)


def extract_widget_datacontext(
    wb: bytes,
    read_bytes_fn: Callable[[int, int], bytes | None],
    type_names: tuple[str, ...],
    offsets: dict[str, int],
    *,
    dh_buf_cache: dict[int, bytes] | None = None,
    dh_hdr_size: int = 0xB8,
    include_invalid: bool = False,
) -> list[tuple[str, int, int]]:
    """Extract bound (type_name, raw_ptr, handle_id) entries from widget +0xE0 DataHandler."""
    if not wb or not type_names:
        return []
    dh_off = offsets.get("data_handler_ptr", 0xE0)
    if len(wb) < dh_off + 8:
        return []
    dh_ptr = struct.unpack_from("<Q", wb, dh_off)[0]
    if not _is_valid_ptr(dh_ptr):
        return []

    ctx_arr_off = offsets.get("dh_ctx_arr", 0xA8)
    ctx_cnt_off = offsets.get("dh_ctx_cnt", 0xB4)
    hdr_sz = max(ctx_arr_off + 8, ctx_cnt_off + 4)
    dh_buf = dh_buf_cache.get(dh_ptr) if dh_buf_cache is not None else None
    if not dh_buf or len(dh_buf) < hdr_sz:
        read_sz = max(dh_hdr_size, hdr_sz) if dh_buf_cache is not None else hdr_sz
        dh_buf = read_bytes_fn(dh_ptr, read_sz)
        if dh_buf and dh_buf_cache is not None and len(dh_buf_cache) < 8192:
            dh_buf_cache[dh_ptr] = dh_buf
    if not dh_buf or len(dh_buf) < hdr_sz:
        return []

    ctx_arr = struct.unpack_from("<Q", dh_buf, ctx_arr_off)[0]
    ctx_cnt = struct.unpack_from("<i", dh_buf, ctx_cnt_off)[0]
    if not _is_valid_ptr(ctx_arr) or ctx_cnt <= 0 or ctx_cnt > 16:
        return []

    stride = max(0x50, offsets.get("ctx_stride", 0x50))
    ctx_buf = read_bytes_fn(ctx_arr, ctx_cnt * stride)
    if not ctx_buf or len(ctx_buf) < ctx_cnt * stride:
        return []

    raw_ptr_off = offsets.get("ctx_raw_ptr", 0x00)
    func_impl_off = offsets.get("ctx_func_impl_ptr", 0x38)
    func_handle_off = offsets.get("ctx_func_handle_off", 0x18)
    var_idx_off = offsets.get("ctx_var_idx", 0x40)
    type_id_off = offsets.get("ctx_type_id", 0x48)

    out: list[tuple[str, int, int]] = []
    for idx in range(ctx_cnt):
        base = idx * stride
        var_idx = struct.unpack_from("<b", ctx_buf, base + var_idx_off)[0]
        type_id = struct.unpack_from("<i", ctx_buf, base + type_id_off)[0]
        if type_id < 0 or type_id >= len(type_names):
            continue
        tname = type_names[type_id]
        if not tname or tname == "_null_type_":
            continue
        added = False
        inherited_ref = False
        if var_idx in (0, 1):
            raw_ptr = struct.unpack_from("<Q", ctx_buf, base + raw_ptr_off)[0]
            if _is_valid_ptr(raw_ptr):
                out.append((tname, raw_ptr, 0))
                added = True
            elif var_idx == 0 and raw_ptr == 0:
                inherited_ref = True
        elif var_idx in (2, 3):
            func_impl = struct.unpack_from("<Q", ctx_buf, base + func_impl_off)[0]
            if _is_valid_ptr(func_impl):
                fbuf = read_bytes_fn(func_impl, func_handle_off + 4)
                if fbuf and len(fbuf) >= func_handle_off + 4:
                    handle_id = struct.unpack_from("<I", fbuf, func_handle_off)[0]
                    if handle_id not in (0, 0xFFFFFFFF):
                        out.append((tname, 0, handle_id))
                        added = True
        if not added and not inherited_ref and include_invalid and tname == "Character":
            out.append(("Character", 0, 0))
    return out
