# -*- coding: UTF-8 -*-
"""Static PE/RTTI extractor for Crusader Kings III CPdxGuiWidget hierarchy."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import string
import struct
from typing import Any


def _resolve_default_ck3_dir() -> Path:
    """Resolve CK3 install directory across standard Steam and SteamLibrary drives."""
    primary = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III")
    candidates: list[Path] = [primary]
    seen_drives: set[str] = set()
    for drive in ("E", "D", *string.ascii_uppercase):
        if drive in seen_drives:
            continue
        seen_drives.add(drive)
        root = Path(f"{drive}:\\")
        try:
            exists = root.exists()
        except OSError:
            exists = False
        if exists:
            candidates.append(root / "SteamLibrary" / "steamapps" / "common" / "Crusader Kings III")
    for cand in candidates:
        if (cand / "binaries" / "ck3.exe").is_file():
            return cand
    return primary


DEFAULT_CK3_DIR = _resolve_default_ck3_dir()
DEFAULT_OUT_PATH = (
    Path(__file__).resolve().parent.parent
    / "addon"
    / "appModules"
    / "ck3_platform"
    / "pdxgui_schema.json"
)

TARGET_CLASSES = (
    "CPdxGuiWidget",
    "CPdxGuiWindow",
    "CPdxGuiContainer",
    "CPdxGuiFlowContainer",
    "CPdxGuiMarginWidget",
    "CPdxGuiHBoxLayout",
    "CPdxGuiVBoxLayout",
    "CPdxGuiGridBox",
    "CPdxGuiScrollArea",
    "CPdxGuiScrollBar",
    "CPdxGuiDynamicGridBox",
    "CPdxGuiFixedGridBox",
    "CPdxGuiStackedWidget",
    "CPdxGuiTabBar",
    "CPdxGuiTabWidget",
    "CPdxGuiContextMenu",
    "CPdxGuiZoomArea",
    "CPdxGuiButtonBase",
    "CPdxGuiPushButton",
    "CPdxGuiCheckButton",
    "CPdxGuiButtonGroup",
    "CPdxGuiTextbox",
    "CPdxGuiTextWidget",
    "CPdxGuiEditbox",
    "CPdxGuiTooltipText",
    "CPdxGuiDropdown",
    "CPdxGuiProgressBar",
    "CPdxGuiIcon",
    "CGuiPortraitButton",
    "CGuiGfxTypePortraitButton",
    "CGuiGfxTypeCoatOfArms",
    "CGuiGfxTypeCoatOfArmsButton",
    "CGuiGfxTypeProgressPie",
    "CPdxGuiGfxTypePushButton",
    "CPdxGuiGfxTypeFramedPushButton",
    "CPdxGuiGfxTypeCheckButton",
    "CPdxGuiGfxTypeUpDownFramedPushButton",
    "CPdxGuiGfxTypeTogglePushButton",
    "CPdxGuiGfxTypeAnimatedPushButton",
    "CPdxGuiGfxTypeImageSprite",
    "CPdxGuiLocalizeDataCallback",
)

# Byte signature around MOV RCX, [RIP + disp32] loading the global CPdxGui manager
GUI_MGR_SIG = re.compile(
    rb"\x48\x89\x5c\x24\x08\x48\x89\x74\x24\x10\x57\x48\x83\xec\x20"
    rb"\x48\x8b\xf1\x48\x8b\xfa\x48\x8b\x0d(....)\x48\x8d\x15(....)\x45\x33\xc0",
    re.DOTALL,
)


class PeImageInfo:
    """Minimal PE32+ parser for offline RVA/offset translation and RTTI extraction."""

    def __init__(self, data: bytes) -> None:
        if len(data) < 0x100 or data[:2] != b"MZ":
            raise ValueError("Invalid PE file: missing MZ header")
        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if data[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
            raise ValueError("Invalid PE file: missing PE signature")
        coff_off = e_lfanew + 4
        machine, num_sections, time_date_stamp, _, _, opt_hdr_size, _ = struct.unpack_from(
            "<HHIIIHH", data, coff_off
        )
        if machine != 0x8664:
            raise ValueError(f"Unsupported PE architecture: {hex(machine)} (expected x64)")
        opt_off = coff_off + 20
        magic = struct.unpack_from("<H", data, opt_off)[0]
        if magic != 0x20B:
            raise ValueError(f"Unsupported PE optional header magic: {hex(magic)}")

        self.data = data
        self.time_date_stamp = int(time_date_stamp)
        self.image_base = int(struct.unpack_from("<Q", data, opt_off + 24)[0])
        self.size_of_image = int(struct.unpack_from("<I", data, opt_off + 56)[0])
        self.entry_point_rva = int(struct.unpack_from("<I", data, opt_off + 16)[0])
        self.sections: list[dict[str, Any]] = []
        sec_table = opt_off + opt_hdr_size
        for i in range(num_sections):
            s = sec_table + i * 40
            name = data[s : s + 8].rstrip(b"\x00").decode("ascii", errors="ignore")
            vsize, vrva, rsize, rptr = struct.unpack_from("<IIII", data, s + 8)
            self.sections.append(
                {"name": name, "vrva": vrva, "vsize": vsize, "rptr": rptr, "rsize": rsize}
            )

    def get_section(self, name: str) -> dict[str, Any] | None:
        for sec in self.sections:
            if sec["name"] == name:
                return sec
        return None

    def off_to_rva(self, off: int) -> int | None:
        for sec in self.sections:
            rptr = sec["rptr"]
            rsize = sec["rsize"]
            if rptr <= off < rptr + rsize:
                return sec["vrva"] + (off - rptr)
        return None

    def rva_to_off(self, rva: int) -> int | None:
        for sec in self.sections:
            vrva = sec["vrva"]
            span = max(sec["vsize"], sec["rsize"])
            if vrva <= rva < vrva + span:
                off = sec["rptr"] + (rva - vrva)
                if off < sec["rptr"] + sec["rsize"] and off < len(self.data):
                    return off
        return None


def _resolve_primary_vtable_rva(pe: PeImageInfo, class_name: str) -> int | None:
    pos = -1
    for prefix in (".?AV", ".?AU"):
        needle = f"{prefix}{class_name}@@\x00".encode("ascii")
        pos = pe.data.find(needle)
        if pos != -1:
            break
    if pos == -1:
        return None
    td_rva = pe.off_to_rva(pos - 0x10)
    if td_rva is None:
        return None
    col_pat = struct.pack("<IIII", 1, 0, 0, td_rva)
    col_off = pe.data.find(col_pat)
    if col_off == -1:
        return None
    col_rva = pe.off_to_rva(col_off)
    if col_rva is None:
        return None
    col_va_disk = pe.image_base + col_rva
    vt_meta_off = pe.data.find(struct.pack("<Q", col_va_disk))
    if vt_meta_off == -1:
        return None
    return pe.off_to_rva(vt_meta_off + 8)


def _find_gui_mgr_rva(pe: PeImageInfo) -> int | None:
    text_sec = pe.get_section(".text")
    data_sec = pe.get_section(".data")
    if not text_sec or not data_sec:
        return None
    text_bytes = pe.data[text_sec["rptr"] : text_sec["rptr"] + text_sec["rsize"]]
    text_vrva = text_sec["vrva"]
    data_start = data_sec["vrva"]
    data_end = data_start + data_sec["vsize"]

    candidates: dict[int, int] = {}
    for m in GUI_MGR_SIG.finditer(text_bytes):
        disp = struct.unpack("<i", m.group(1))[0]
        # m.start(1) + 4 is immediately after the 4-byte disp32 in `48 8b 0d <disp32>`
        next_rip_rva = text_vrva + m.start(1) + 4
        target_rva = next_rip_rva + disp
        if data_start <= target_rva < data_end:
            candidates[target_rva] = candidates.get(target_rva, 0) + 1
    if not candidates:
        return None
    return max(candidates.items(), key=lambda kv: kv[1])[0]


def _read_optional_text(path: Path) -> str:
    if path.exists():
        return path.read_text(encoding="utf-8", errors="replace").strip()
    return ""


def _read_rdata_ascii(pe: PeImageInfo, va: int, va_start: int, va_end: int) -> str | None:
    if not (va_start <= va < va_end):
        return None
    off = pe.rva_to_off(va - pe.image_base)
    if off is None:
        return None
    end = pe.data.find(b"\x00", off, off + 128)
    if end == -1 or end == off:
        return None
    raw = pe.data[off:end]
    if all(0x20 <= b < 0x7F for b in raw):
        return raw.decode("ascii")
    return None


def extract_clausewitz_token_map(pe: PeImageInfo) -> dict[str, int]:
    """Extract Clausewitz script/GUI token IDs from .rdata token tables (stdlib only)."""
    rdata = pe.get_section(".rdata")
    if not rdata:
        raise RuntimeError("Missing .rdata section in PE image")
    r_start = rdata["rptr"]
    r_end = r_start + rdata["rsize"]
    va_start = pe.image_base + rdata["vrva"]
    va_end = va_start + rdata["vsize"]

    tokens: dict[str, int] = {}
    anchors = (b"alwaystransparent\x00", b"wheelstep\x00", b"progresstexture\x00")
    for anchor in anchors:
        idx = r_start
        while True:
            pos = pe.data.find(anchor, idx, r_end)
            if pos == -1:
                break
            if pos == r_start or pe.data[pos - 1] == 0:
                str_rva = pe.off_to_rva(pos)
                if str_rva is not None:
                    ptr_bytes = struct.pack("<Q", pe.image_base + str_rva)
                    p_idx = r_start
                    while True:
                        p = pe.data.find(ptr_bytes, p_idx, r_end)
                        if p == -1:
                            break
                        entry_off = p - 8
                        if entry_off >= r_start:
                            tid0, ptr0 = struct.unpack_from("<QQ", pe.data, entry_off)
                            if 0 < tid0 < 0x20000 and _read_rdata_ascii(pe, ptr0, va_start, va_end):
                                cur = entry_off
                                while cur >= r_start:
                                    tid, ptr = struct.unpack_from("<QQ", pe.data, cur)
                                    name = _read_rdata_ascii(pe, ptr, va_start, va_end)
                                    if not (0 < tid < 0x20000 and name):
                                        break
                                    tokens.setdefault(name, tid)
                                    cur -= 16
                                cur = entry_off + 16
                                while cur + 16 <= r_end:
                                    tid, ptr = struct.unpack_from("<QQ", pe.data, cur)
                                    name = _read_rdata_ascii(pe, ptr, va_start, va_end)
                                    if not (0 < tid < 0x20000 and name):
                                        break
                                    tokens.setdefault(name, tid)
                                    cur += 16
                        p_idx = p + 8
            idx = pos + 1

    required = ("visible", "enabled", "alwaystransparent", "min", "max", "value", "checked")
    missing = [name for name in required if name not in tokens]
    if missing:
        raise RuntimeError(f"Clausewitz token extraction failed; missing required tokens: {missing}")
    return tokens


def _read_vtable_slots(pe: PeImageInfo, vtable_rvas: dict[str, str], cls: str, max_slots: int = 80) -> list[int]:
    if cls not in vtable_rvas:
        raise RuntimeError(f"Missing required RTTI vtable for {cls}")
    text_sec = pe.get_section(".text")
    if not text_sec:
        raise RuntimeError("Missing .text section in PE image")
    t_va_start = pe.image_base + text_sec["vrva"]
    t_va_end = t_va_start + text_sec["vsize"]
    vt_off = pe.rva_to_off(int(vtable_rvas[cls], 16))
    if vt_off is None:
        raise RuntimeError(f"Invalid vtable RVA for {cls}: {vtable_rvas[cls]}")

    slots: list[int] = []
    for i in range(max_slots):
        if vt_off + i * 8 + 8 > len(pe.data):
            break
        va = struct.unpack_from("<Q", pe.data, vt_off + i * 8)[0]
        if not (t_va_start <= va < t_va_end):
            break
        slots.append(va - pe.image_base)
    if not slots:
        raise RuntimeError(f"Empty vtable for {cls}")
    return slots


def _read_code_slice(pe: PeImageInfo, func_rva: int, max_bytes: int = 1024) -> bytes:
    text_sec = pe.get_section(".text")
    if not text_sec:
        return b""
    off = pe.rva_to_off(func_rva)
    if off is None:
        return b""
    text_end_off = text_sec["rptr"] + text_sec["rsize"]
    return pe.data[off : min(off + max_bytes, text_end_off)]


def _find_leaf_disp32(pe: PeImageInfo, slots: list[int], prefix3: bytes) -> set[int]:
    """Find disp32 values in leaf getters/accessors matching `<prefix3> <disp32> c3`."""
    found: set[int] = set()
    for srva in slots:
        code = _read_code_slice(pe, srva, 16)
        if len(code) >= 8 and code[:3] == prefix3 and code[7] == 0xC3:
            found.add(struct.unpack_from("<i", code, 3)[0])
    return found


def _collect_movss_rcx_stores(code: bytes) -> set[int]:
    """Extract disp32 from `movss [rcx + disp32], xmm*` (`F3 0F 11 <modrm> <disp32>`)."""
    stores: set[int] = set()
    for i in range(len(code) - 7):
        if code[i : i + 3] == b"\xf3\x0f\x11" and (code[i + 3] & 0xC7) == 0x81:
            stores.add(struct.unpack_from("<i", code, i + 4)[0])
    return stores


def _collect_reachable_movss_stores(pe: PeImageInfo, root_rva: int, max_depth: int = 2) -> set[int]:
    """Walk direct E8 calls and E9 tail-jumps up to `max_depth` to gather `movss [rcx+disp32]` stores."""
    text_sec = pe.get_section(".text")
    if not text_sec:
        return set()
    t_rva_start = text_sec["vrva"]
    t_rva_end = t_rva_start + text_sec["vsize"]

    stores: set[int] = set()
    visited: set[int] = set()
    queue: list[tuple[int, int]] = [(root_rva, 0)]
    while queue:
        rva, depth = queue.pop(0)
        if rva in visited or not (t_rva_start <= rva < t_rva_end):
            continue
        visited.add(rva)
        code = _read_code_slice(pe, rva, 1024 if depth == 0 else 256)
        stores.update(_collect_movss_rcx_stores(code))
        if depth >= max_depth:
            continue
        for i in range(len(code) - 5):
            if code[i] in (0xE8, 0xE9):
                rel = struct.unpack_from("<i", code, i + 1)[0]
                target = rva + i + 5 + rel
                if t_rva_start <= target < t_rva_end and target not in visited:
                    queue.append((target, depth + 1))
    return stores


def _has_mov_disp32_access(code: bytes, disp: int) -> bool:
    """Return True when code accesses `[reg + disp32]` via REX/32-bit mov or movsxd."""
    pat = struct.pack("<I", disp)
    idx = 0
    while True:
        pos = code.find(pat, idx)
        if pos == -1:
            return False
        if pos >= 2 and (code[pos - 1] & 0xC0) == 0x80 and code[pos - 2] in (0x8B, 0x63):
            return True
        idx = pos + 1


def verify_and_extract_offsets(
    pe: PeImageInfo, vtable_rvas: dict[str, str], token_map: dict[str, int]
) -> dict[str, Any]:
    """Fail-closed verification of key CPdxGuiWidget/control offsets directly against ck3.exe code."""
    w_slots = _read_vtable_slots(pe, vtable_rvas, "CPdxGuiWidget")
    gfx_candidates = _find_leaf_disp32(pe, w_slots, b"\x48\x8b\x81")
    if 0xC8 not in gfx_candidates:
        raise RuntimeError(f"CPdxGuiWidget::GetGraphics offset 0xc8 not confirmed (found {[hex(x) for x in sorted(gfx_candidates)]})")

    has_parent_cmp = False
    has_flags_test = False
    has_children_ptr = False
    has_children_cnt = False
    for srva in w_slots:
        code = _read_code_slice(pe, srva, 768)
        if b"\x48\x83\xb9\xe8\x00\x00\x00\x00" in code:
            has_parent_cmp = True
        if b"\xf6\x81\xd0\x00\x00\x00\x02" in code:
            has_flags_test = True
        if _has_mov_disp32_access(code, 0xF0):
            has_children_ptr = True
        if _has_mov_disp32_access(code, 0xFC):
            has_children_cnt = True

    if not (has_parent_cmp and has_flags_test and has_children_ptr and has_children_cnt):
        raise RuntimeError(
            "CPdxGuiWidget core field verification failed: "
            f"parent={has_parent_cmp}, flags_d0={has_flags_test}, "
            f"children_ptr={has_children_ptr}, children_count={has_children_cnt}"
        )

    for text_cls in ("CPdxGuiTextbox", "CPdxGuiTextWidget"):
        t_slots = _read_vtable_slots(pe, vtable_rvas, text_cls)
        lea_disps = _find_leaf_disp32(pe, t_slots, b"\x48\x8d\x81")
        if 0x450 not in lea_disps:
            raise RuntimeError(f"{text_cls} textbox_text_stdstr 0x450 not confirmed (found {[hex(x) for x in sorted(lea_disps)]})")

    sb_slots = _read_vtable_slots(pe, vtable_rvas, "CPdxGuiScrollBar")
    if len(sb_slots) <= 15:
        raise RuntimeError("CPdxGuiScrollBar vtable too short for SetProperty verification")
    sb_setprop = _read_code_slice(pe, sb_slots[14], 1024)
    for tok_name in ("value", "min"):
        if struct.pack("<I", token_map[tok_name]) not in sb_setprop:
            raise RuntimeError(f"CPdxGuiScrollBar::SetProperty missing token '{tok_name}' ({hex(token_map[tok_name])})")
    sb_stores = _collect_reachable_movss_stores(pe, sb_slots[14], max_depth=2)
    for req_sb in (0x418, 0x41C, 0x420, 0x424, 0x428, 0x42C):
        if req_sb not in sb_stores:
            raise RuntimeError(
                f"CPdxGuiScrollBar offset {hex(req_sb)} not confirmed via SetProperty movss stores "
                f"(found {[hex(x) for x in sorted(sb_stores)]})"
            )

    sa_slots = _read_vtable_slots(pe, vtable_rvas, "CPdxGuiScrollArea")
    if len(sa_slots) <= 14:
        raise RuntimeError("CPdxGuiScrollArea vtable too short for SetProperty verification")
    sa_setprop = _read_code_slice(pe, sa_slots[14], 1536)
    if "scrollwidget" in token_map and struct.pack("<I", token_map["scrollwidget"]) not in sa_setprop:
        raise RuntimeError(f"CPdxGuiScrollArea::SetProperty missing token 'scrollwidget' ({hex(token_map['scrollwidget'])})")
    sa_hits = {off: False for off in (0x3E8, 0x3F0, 0x3F8, 0x400)}
    for srva in sa_slots:
        scode = _read_code_slice(pe, srva, 1024)
        for off in sa_hits:
            if not sa_hits[off] and struct.pack("<I", off) in scode:
                sa_hits[off] = True
    missing_sa = [hex(off) for off, ok in sa_hits.items() if not ok]
    if missing_sa:
        raise RuntimeError(f"CPdxGuiScrollArea offsets not confirmed in vtable slots: {missing_sa}")

    pb_slots = _read_vtable_slots(pe, vtable_rvas, "CPdxGuiProgressBar")
    if len(pb_slots) <= 15:
        raise RuntimeError("CPdxGuiProgressBar vtable too short for SetProperty verification")
    pb_getprop = _read_code_slice(pe, pb_slots[15], 512)
    if struct.pack("<I", token_map["value"]) not in pb_getprop:
        raise RuntimeError("CPdxGuiProgressBar::GetProperty missing 'value' token dispatch")
    pb_stores = _collect_reachable_movss_stores(pe, pb_slots[14], max_depth=2)
    for req_pb in (0x3B8, 0x3BC, 0x3C0):
        if req_pb not in pb_stores:
            raise RuntimeError(
                f"CPdxGuiProgressBar offset {hex(req_pb)} not confirmed via SetProperty movss stores "
                f"(found {[hex(x) for x in sorted(pb_stores)]})"
            )

    cb_slots = _read_vtable_slots(pe, vtable_rvas, "CPdxGuiCheckButton")
    if len(cb_slots) <= 14:
        raise RuntimeError("CPdxGuiCheckButton vtable too short for SetProperty verification")
    cb_setprop = _read_code_slice(pe, cb_slots[14], 512)
    if struct.pack("<I", token_map["checked"]) not in cb_setprop:
        raise RuntimeError("CPdxGuiCheckButton::SetProperty missing 'checked' token dispatch")
    cb_checked_confirmed = any(
        b"\x80\xb9\x18\x09\x00\x00\x00" in _read_code_slice(pe, srva, 512)
        or b"\x48\x8d\x96\x18\x09\x00\x00" in _read_code_slice(pe, srva, 512)
        for srva in cb_slots
    )
    if not cb_checked_confirmed:
        # Also follow direct E8 calls inside SetProperty (slot 14) to catch helper check at 0x918
        for i in range(len(cb_setprop) - 5):
            if cb_setprop[i] == 0xE8:
                target = cb_slots[14] + i + 5 + struct.unpack_from("<i", cb_setprop, i + 1)[0]
                if b"\x80\xb9\x18\x09\x00\x00\x00" in _read_code_slice(pe, target, 128):
                    cb_checked_confirmed = True
                    break
    if not cb_checked_confirmed:
        raise RuntimeError("CPdxGuiCheckButton checked offset 0x918 not confirmed")

    if "on_escape_pressed" not in token_map:
        raise RuntimeError("Clausewitz token 'on_escape_pressed' missing from token map")
    ed_slots = _read_vtable_slots(pe, vtable_rvas, "CPdxGuiEditbox")
    if len(ed_slots) <= 42:
        raise RuntimeError("CPdxGuiEditbox vtable too short for OnKeyDown verification")
    ed_onkeydown = _read_code_slice(pe, ed_slots[42], 1536)
    if b"\x48\x8d\x8f\x60\x05\x00\x00\x39\x71\x0c" not in ed_onkeydown:
        raise RuntimeError("CPdxGuiEditbox::OnKeyDown (slot 42) 0x560/0x56c on_escape_pressed check not confirmed")
    ed_hits = {off: False for off in (0x440, 0x448, 0x44C, 0x4AF, 0x5C0, 0x60B)}
    for srva in ed_slots:
        ecode = _read_code_slice(pe, srva, 1536)
        for off in ed_hits:
            if not ed_hits[off] and struct.pack("<I", off) in ecode:
                ed_hits[off] = True
    missing_ed = [hex(off) for off, ok in ed_hits.items() if not ok]
    if missing_ed:
        raise RuntimeError(f"CPdxGuiEditbox offsets not confirmed in vtable slots: {missing_ed}")

    return {
        "gfx_ptr": 0xC8,
        "parent_ptr": 0xE8,
        "children_ptr": 0xF0,
        "children_count": 0xFC,
        "flags_d0": 0xD0,
        "textbox_text_stdstr": 0x450,
        "scrollbar_val": 0x418,
        "scrollbar_min": 0x41C,
        "scrollbar_max": 0x420,
        "scrollbar_step": 0x424,
        "scrollbar_page_step": 0x428,
        "scrollbar_wheelstep": 0x42C,
        "scrollbar_direction": 0x430,
        "progressbar_val": 0x3B8,
        "progressbar_min": 0x3BC,
        "progressbar_max": 0x3C0,
        "checkbutton_checked_bool": 0x918,
        "editbox_caret_pos": 0x440,
        "editbox_sel_start": 0x448,
        "editbox_sel_len": 0x44C,
        "editbox_focused_bool": 0x4AF,
        "editbox_onescape_cb_array": 0x560,
        "editbox_onescape_cb_cnt": 0x56C,
        "editbox_real_text_stdstr": 0x5C0,
        "editbox_password_bool": 0x60B,
    }


def _find_rdata_string_rva(pe: PeImageInfo, text: bytes) -> int | None:
    rdata = pe.get_section(".rdata")
    if not rdata:
        return None
    r_start = rdata["rptr"]
    r_end = r_start + rdata["rsize"]
    pos = pe.data.find(b"\x00" + text + b"\x00", r_start, r_end)
    if pos != -1:
        return pe.off_to_rva(pos + 1)
    if pe.data[r_start : r_start + len(text) + 1] == text + b"\x00":
        return pe.off_to_rva(r_start)
    return None


def _find_rip_string_refs(pe: PeImageInfo, target_rva: int) -> list[int]:
    """Find code RVAs referencing target_rva via LEA/MOV or MSVC SBO MOVSD/MOVUPS."""
    text_sec = pe.get_section(".text")
    if not text_sec:
        return []
    tb = pe.data[text_sec["rptr"] : text_sec["rptr"] + text_sec["rsize"]]
    tv = text_sec["vrva"]
    hits: list[int] = []
    for m in re.finditer(rb"(?:\x8d|\x8b|\x0f\x10)[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]", tb):
        end = m.end() + 4
        if end > len(tb):
            continue
        disp = struct.unpack_from("<i", tb, m.end())[0]
        if tv + end + disp == target_rva:
            hits.append(tv + m.start())
    return hits


def _scan_rip_targets(pe: PeImageInfo, func_rva: int, span: int = 256) -> tuple[list[tuple[int, int, int]], list[int]]:
    """Return (data_or_text_rip_ops[(op_byte, modrm, target_rva)], direct_calls_rva)."""
    text_sec = pe.get_section(".text")
    if not text_sec:
        return [], []
    tv = text_sec["vrva"]
    tv_end = tv + text_sec["rsize"]
    code = _read_code_slice(pe, func_rva, span)
    rip_ops: list[tuple[int, int, int]] = []
    for m in re.finditer(rb"(?:\x8d|\x8b|\x89)[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]", code):
        end = m.end() + 4
        if end > len(code):
            continue
        op = code[m.start()]
        modrm = code[m.start() + 1]
        disp = struct.unpack_from("<i", code, m.end())[0]
        rip_ops.append((op, modrm, func_rva + end + disp))
    calls: list[int] = []
    for i in range(max(0, len(code) - 5)):
        if code[i] in (0xE8, 0xE9):
            rel = struct.unpack_from("<i", code, i + 1)[0]
            tgt = func_rva + i + 5 + rel
            if tv <= tgt < tv_end and tgt not in calls:
                calls.append(tgt)
    return rip_ops, calls


def extract_world_map_schema(pe: PeImageInfo) -> dict[str, Any]:
    """Extract anchored live camera, map grid, and world-state globals/vtables via pure stdlib."""
    text_sec = pe.get_section(".text")
    data_sec = pe.get_section(".data")
    if not text_sec or not data_sec:
        return {"available": False, "tactical_available": False, "feed_available": False, "warnings": ["Missing .text or .data section"]}
    tv, tv_end = text_sec["vrva"], text_sec["vrva"] + text_sec["rsize"]
    ds, de = data_sec["vrva"], data_sec["vrva"] + data_sec["vsize"]

    warnings: list[str] = []
    world_vtable_names = (
        "CIngameInterfaceIdlerGfx",
        "CGameCamera",
        "CMap",
        "CJominiMap",
        "CGameState",
    )
    tactical_vtable_names = (
        "CIngameIdlerLogic",
        "CArmyWindow",
        "CHoldingView",
        "CMessageFeedHandler",
        "CMapIconLayer",
        "CArmyManager",
        "CUnitManager",
        "CSiegeManager",
        "CCombatManager",
        "CArmy",
        "CUnit",
        "CSiege",
        "CCombat",
        "CWarManager",
        "CWar",
        "CWarParticipant",
    )
    vtables_rva: dict[str, str] = {}
    for cls in (*world_vtable_names, *tactical_vtable_names):
        rva = _resolve_primary_vtable_rva(pe, cls)
        if rva is not None:
            vtables_rva[cls] = hex(rva)
        else:
            warnings.append(f"Missing world vtable RTTI: {cls}")

    globals_rva: dict[str, int] = {}

    def _collect_callbacks_from_string(anchor: bytes) -> list[int]:
        srva = _find_rdata_string_rva(pe, anchor)
        if srva is None:
            return []
        cbs: list[int] = []
        for reg_rva in _find_rip_string_refs(pe, srva):
            ops, _ = _scan_rip_targets(pe, reg_rva, 220)
            for op, _m, tgt in ops:
                if op == 0x8D and tv <= tgt < tv_end and tgt not in cbs:
                    cbs.append(tgt)
        return cbs

    def _resolve_pool_pair(anchor: bytes, sentinel_delta: int, exclude: set[int] | None = None) -> int | None:
        ex = exclude or set()
        votes: dict[int, int] = {}
        for cb in _collect_callbacks_from_string(anchor):
            _, callees = _scan_rip_targets(pe, cb, 220)
            for fn in [cb, *callees[:5]]:
                ops2, _ = _scan_rip_targets(pe, fn, 240)
                dloads = [tgt for op, _m, tgt in ops2 if op == 0x8B and ds <= tgt < de]
                for idx in range(len(dloads) - 1):
                    cand, sent = dloads[idx], dloads[idx + 1]
                    if cand in ex:
                        continue
                    diff = cand - sent
                    if diff == sentinel_delta:
                        return cand
                    if 0 < diff <= 0x100:
                        votes[cand] = votes.get(cand, 0) + 1
        if votes:
            best_cand, best_cnt = max(votes.items(), key=lambda kv: kv[1])
            if best_cnt >= 2:
                return best_cand
        return None

    # 1. g_GameState via "GetCurrentDate"
    for cb in _collect_callbacks_from_string(b"GetCurrentDate"):
        ops, _ = _scan_rip_targets(pe, cb, 128)
        data_loads = [tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de]
        if data_loads:
            globals_rva["g_GameState"] = data_loads[0]
            break

    # 2. g_CharPool and g_PlayerCharID via "GetPlayer"
    for cb in _collect_callbacks_from_string(b"GetPlayer"):
        ops, _ = _scan_rip_targets(pe, cb, 160)
        data_loads = [tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de]
        if len(data_loads) >= 3 and data_loads[1] == data_loads[0] + 8:
            globals_rva["g_CharPool"] = data_loads[0]
            globals_rva["g_PlayerCharID"] = data_loads[2]
            break

    char_pool = globals_rva.get("g_CharPool")
    if char_pool is None:
        warnings.append("Missing g_CharPool: skipped g_TitlePool resolution")
    else:
        title_loads = []
        for cb in _collect_callbacks_from_string(b"GetHolder"):
            _, callees = _scan_rip_targets(pe, cb, 220)
            for fn in [cb, *callees[:5]]:
                ops, _ = _scan_rip_targets(pe, fn, 240)
                title_loads.append([tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de])
        try:
            globals_rva["g_TitlePool"] = _select_title_pool(title_loads, char_pool)
        except ValueError as exc:
            warnings.append(f"Unresolved g_TitlePool: {exc}")

    # 4. g_ActiveIdler via "PanCameraTo"
    for cb in _collect_callbacks_from_string(b"PanCameraTo"):
        _, callees = _scan_rip_targets(pe, cb, 160)
        for fn in [cb, *callees[:3]]:
            ops, _ = _scan_rip_targets(pe, fn, 160)
            code = _read_code_slice(pe, fn, 160)
            if b"\x76\x6f\x72\x50" in code or struct.pack("<I", 0x50726F76) in code:
                dloads = [tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de]
                if dloads:
                    globals_rva["g_ActiveIdler"] = dloads[0]
                    break
        if "g_ActiveIdler" in globals_rva:
            break

    # 5. g_JominiMap via "default.map"
    dmap_rva = _find_rdata_string_rva(pe, b"default.map")
    if dmap_rva is not None:
        for ref in _find_rip_string_refs(pe, dmap_rva):
            ops, _ = _scan_rip_targets(pe, ref, 0x600)
            dstores = [tgt for op, _m, tgt in ops if op == 0x89 and ds <= tgt < de]
            if dstores:
                globals_rva["g_JominiMap"] = dstores[0]
                break

    # 6. Tactical pools (Unit, Army, ArmyRegiment, Combat, Siege)
    unit_pool = _resolve_pool_pair(b"IsRetreating", 8)
    if unit_pool is not None:
        globals_rva["g_UnitPool"] = unit_pool

    excl_unit = {unit_pool} if unit_pool is not None else set()
    army_pool = _resolve_pool_pair(b"GetArmy", 0x70, exclude=excl_unit)
    if army_pool is not None:
        globals_rva["g_ArmyPool"] = army_pool

    reg_pool = _resolve_pool_pair(b"GetSoldierCount", 8, exclude=excl_unit)
    if reg_pool is not None:
        globals_rva["g_ArmyRegimentPool"] = reg_pool

    excl_unit_and_army = set(excl_unit)
    if army_pool is not None:
        excl_unit_and_army.add(army_pool)
    combat_pool = _resolve_pool_pair(b"GetCombat", 0x68, exclude=excl_unit_and_army)
    if combat_pool is not None:
        globals_rva["g_CombatPool"] = combat_pool

    # SiegePool via magic 0x53696765 ('Sige') majority vote in .text
    tb = pe.data[text_sec["rptr"] : text_sec["rptr"] + text_sec["rsize"]]
    sige_pat = struct.pack("<I", 0x53696765)
    sige_votes: dict[int, int] = {}
    pos = 0
    while True:
        idx = tb.find(sige_pat, pos)
        if idx == -1:
            break
        pos = idx + 1
        win_rva = tv + max(0, idx - 0x60)
        ops, _ = _scan_rip_targets(pe, win_rva, 0x60)
        dloads = [tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de]
        paired = False
        for i in range(len(dloads) - 1):
            hi, lo = (dloads[i], dloads[i + 1]) if dloads[i] > dloads[i + 1] else (dloads[i + 1], dloads[i])
            if hi - lo in (0x50, 0x58):
                sige_votes[hi] = sige_votes.get(hi, 0) + 2
                paired = True
        if not paired and dloads:
            for cand in dloads:
                sige_votes[cand] = sige_votes.get(cand, 0) + 1
    if sige_votes:
        globals_rva["g_SiegePool"] = max(sige_votes.items(), key=lambda kv: kv[1])[0]

    # WarPool via magic 0x5761725f ('War_') paired vote in .text (pool sits +0x28 above helper global)
    war_pat = struct.pack("<I", 0x5761725F)
    war_votes: dict[int, int] = {}
    pos = 0
    while True:
        idx = tb.find(war_pat, pos)
        if idx == -1:
            break
        pos = idx + 1
        win_rva = tv + max(0, idx - 0x60)
        ops, _ = _scan_rip_targets(pe, win_rva, 0x60)
        dloads = [tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de]
        for i in range(len(dloads) - 1):
            hi, lo = (dloads[i], dloads[i + 1]) if dloads[i] > dloads[i + 1] else (dloads[i + 1], dloads[i])
            if hi - lo == 0x28:
                war_votes[hi] = war_votes.get(hi, 0) + 1
    if war_votes:
        globals_rva["g_WarPool"] = max(war_votes.items(), key=lambda kv: kv[1])[0]

    req_globals = ("g_GameState", "g_PlayerCharID", "g_ActiveIdler", "g_JominiMap", "g_CharPool", "g_TitlePool")
    req_tactical_globals = ("g_UnitPool", "g_ArmyPool", "g_ArmyRegimentPool", "g_CombatPool", "g_SiegePool")
    req_tactical_vtables = ("CArmyWindow", "CUnitManager", "CSiegeManager", "CCombatManager", "CArmy", "CUnit", "CSiege", "CCombat")
    for gname in (*req_globals, *req_tactical_globals):
        if gname not in globals_rva:
            warnings.append(f"Unresolved anchored global: {gname}")

    available = all(cls in vtables_rva for cls in world_vtable_names) and all(g in globals_rva for g in req_globals)
    tactical_available = (
        available
        and all(cls in vtables_rva for cls in req_tactical_vtables)
        and all(g in globals_rva for g in req_tactical_globals)
    )
    feed_available = available and ("CMessageFeedHandler" in vtables_rva)

    if available:
        for off_label, off_val in (
            ("world_prov_arr", 0x4140),
            ("camera_vp_matrix", 0xA0),
            ("handler_camera_ptr", 0x6D0),
        ):
            if struct.pack("<I", off_val) not in tb:
                warnings.append(f"Missing core world struct offset immediate {off_label} ({hex(off_val)})")
                available = False
                tactical_available = False
                break
        if "CGameCamera" in vtables_rva:
            cam_slots = _read_vtable_slots(pe, vtables_rva, "CGameCamera")
            if not any(struct.pack("<I", 0x728) in _read_code_slice(pe, s, 1024) for s in cam_slots):
                warnings.append("CGameCamera vtable missing 0x728 target look offset")
                available = False
                tactical_available = False

    def _resolve_world_manager_array_offset(cls_name: str) -> int | None:
        vt_hex = vtables_rva.get(cls_name)
        if not vt_hex:
            return None
        vt_rva = int(vt_hex, 16)
        for ref in _find_rip_string_refs(pe, vt_rva):
            pre = _read_code_slice(pe, max(tv, ref - 64), min(64, ref - tv))
            mgr_base: int | None = None
            for i in range(len(pre) - 6):
                if pre[i] in (0x48, 0x49) and pre[i + 1] == 0x8D and (pre[i + 2] & 0xC0) == 0x80:
                    disp = struct.unpack_from("<I", pre, i + 3)[0]
                    if 0x1000 <= disp <= 0x80000:
                        mgr_base = disp
            if mgr_base is None:
                continue
            post = _read_code_slice(pe, ref, 48)
            for j in range(len(post) - 4):
                if post[j : j + 3] == b"\x48\x8d\x4b" and post[j + 4] == 0xE8:
                    arr_rel = post[j + 3]
                    if 0x08 <= arr_rel <= 0x60:
                        # CK3 1.21.2 embeds CPdxPool* at arr_rel and CPdxArray<uint32> at arr_rel + 0x08 across all 4 managers.
                        return mgr_base + arr_rel + 0x08
        return None

    unit_arr_off: int | None = None
    combat_arr_off: int | None = None
    siege_arr_off: int | None = None
    war_arr_off: int | None = None
    if tactical_available:
        unit_arr_off = _resolve_world_manager_array_offset("CUnitManager")
        combat_arr_off = _resolve_world_manager_array_offset("CCombatManager")
        siege_arr_off = _resolve_world_manager_array_offset("CSiegeManager")
        if (
            unit_arr_off is None
            or combat_arr_off is None
            or siege_arr_off is None
            or not (0x10000 <= unit_arr_off < combat_arr_off < siege_arr_off)
            or (siege_arr_off - combat_arr_off) > 0x200
        ):
            warnings.append(
                f"Tactical manager array offset resolution failed (unit={unit_arr_off}, combat={combat_arr_off}, siege={siege_arr_off})"
            )
            tactical_available = False

    war_mgr_arr_resolved = _resolve_world_manager_array_offset("CWarManager")
    if war_mgr_arr_resolved is not None and 0x10000 <= war_mgr_arr_resolved <= 0x80000:
        war_arr_off = war_mgr_arr_resolved
    war_available = (
        tactical_available
        and ("g_WarPool" in globals_rva)
        and all(cls in vtables_rva for cls in ("CWarManager", "CWar", "CWarParticipant"))
        and (war_arr_off is not None)
    )

    if feed_available:
        feed_slots = _read_vtable_slots(pe, vtables_rva, "CMessageFeedHandler")
        if not any(struct.pack("<I", 0xE8) in _read_code_slice(pe, s, 1024) for s in feed_slots) or struct.pack("<I", 0x478) not in tb:
            warnings.append("CMessageFeedHandler 0xe8 / 0x478 offset cross-check failed")
            feed_available = False

    if not available:
        return {
            "available": False,
            "tactical_available": False,
            "feed_available": False,
            "war_available": False,
            "pixel_grid_z_flipped": False,
            "globals_rva": {k: hex(v) for k, v in globals_rva.items()},
            "vtables_rva": vtables_rva,
            "warnings": warnings,
        }

    return {
        "available": True,
        "tactical_available": tactical_available,
        "feed_available": feed_available,
        "war_available": war_available,
        "pixel_grid_z_flipped": False,
        "globals_rva": {k: hex(v) for k, v in globals_rva.items()},
        "vtables_rva": vtables_rva,
        "offsets": {
            "idler_logic_ptr": "0x08",
            "idler_gfx_ptr": "0x10",
            "idler_paused": "0x20",
            "idler_handler_ptr": "0x88",
            "handler_army_window_ptr": "0xc8",
            "handler_holding_view_ptr": "0xd0",
            "handler_message_feed_ptr": "0x478",
            "handler_map_icon_layer_ptr": "0x6c8",
            "handler_camera_ptr": "0x6d0",
            "army_window_selected_unit_id": "0xe8",
            "camera_vp_matrix": "0xa0",
            "camera_cur_look_x": "0x710",
            "camera_cur_look_y": "0x714",
            "camera_cur_look_z": "0x718",
            "camera_cur_zoom": "0x71c",
            "camera_look_x": "0x728",
            "camera_look_y": "0x72c",
            "camera_look_z": "0x730",
            "camera_zoom": "0x734",
            "camera_zoom_step": "0x744",
            "jmap_width": "0x08",
            "jmap_height": "0x0c",
            "jmap_generator_ptr": "0x240",
            "mapgen_pixel_grid_ptr": "0x20",
            "gamestate_date_hours": "0x08",
            "gamestate_date_cached_year": "0x0e",
            "gamestate_speed": "0x70",
            "gamestate_world_ptr": "0xa0",
            "world_prov_arr": "0x4140",
            "world_prov_cnt": "0x414c",
            "world_unit_arr": hex(unit_arr_off if unit_arr_off is not None else 0x3AC58),
            "world_unit_cnt": hex((unit_arr_off + 0x0C) if unit_arr_off is not None else 0x3AC64),
            "world_combat_arr": hex(combat_arr_off if combat_arr_off is not None else 0x3F128),
            "world_combat_cnt": hex((combat_arr_off + 0x0C) if combat_arr_off is not None else 0x3F134),
            "world_siege_arr": hex(siege_arr_off if siege_arr_off is not None else 0x3F198),
            "world_siege_cnt": hex((siege_arr_off + 0x0C) if siege_arr_off is not None else 0x3F1A4),
            "world_war_arr": hex(war_arr_off if war_arr_off is not None else 0x3F350),
            "world_war_cnt": hex((war_arr_off + 0x0C) if war_arr_off is not None else 0x3F35C),
            "prov_template_ptr": "0x08",
            "prov_tmpl_world_x": "0x10",
            "prov_tmpl_world_z": "0x14",
            "prov_template_key_stdstr": "0x28",
            "prov_id": "0x10",
            "prov_title_id": "0x9c0",
            "prov_siege_id": "0xa20",
            "prov_fort_level": "0xb18",
            "prov_magic_off": "0xb24",
            "prov_magic_val": "0x50726f76",
            "unit_id_off": "0x10",
            "unit_type_off": "0x18",
            "unit_prov_ptr": "0x20",
            "unit_path_arr": "0x38",
            "unit_path_cnt": "0x44",
            "unit_move_progress": "0x168",
            "unit_retreating": "0x170",
            "unit_owner_id": "0x174",
            "unit_army_id": "0x178",
            "army_id_off": "0x10",
            "army_reg_arr": "0x38",
            "army_reg_cnt": "0x44",
            "army_gathering": "0x5c",
            "army_commander_id": "0x120",
            "army_unit_id": "0x124",
            "army_fleet_id": "0x12c",
            "army_supply": "0x180",
            "army_custom_name_stdstr": "0x198",
            "army_ordinal": "0x1b8",
            "army_is_raid": "0x1d4",
            "reg_id_off": "0x10",
            "reg_magic_off": "0x14",
            "reg_magic_val": "0x41725267",
            "reg_soldiers_off": "0x38",
            "siege_id_off": "0x08",
            "siege_magic_off": "0x0c",
            "siege_magic_val": "0x53696765",
            "siege_prov_ptr": "0x210",
            "siege_progress": "0x3f0",
            "siege_assaulting": "0x46c",
            "combat_id_off": "0x08",
            "combat_attacker_off": "0x20",
            "combat_defender_off": "0x378",
            "combat_side_men_off": "0x98",
            "combat_phase_off": "0x6d0",
            "combat_prov_ptr": "0x6d8",
            "war_id_off": "0x08",
            "war_magic_off": "0x0c",
            "war_magic_val": "0x5761725f",
            "war_atk_arr": "0x28",
            "war_def_arr": "0x88",
            "war_part_char_id": "0x08",
            "war_target_titles_arr": "0x278",
            "title_id_off": "0x10",
            "title_magic_off": "0x14",
            "title_magic_val": "0x4c616e64",
            "title_template_ptr": "0x50",
            "title_template_tier_off": "0x6c",
            "title_liege_id": "0x128",
            "title_holder_id": "0x168",
            "char_id_off": "0x18",
            "char_magic_off": "0x1c",
            "char_magic_val": "0x43686172",
            "title_template_key_stdstr": "0x18",
            "char_first_name_stdstr": "0x20",
            "char_birth_date_hours": "0x64",
            "char_birth_date_cached_year": "0x6a",
            "pool_table_ptr": "0x20",
            "pool_cap": "0x2c",
        },
        "warnings": warnings,
    }


def extract_message_feed_schema(
    world_map_schema: dict[str, Any],
    pe: PeImageInfo | None = None,
) -> dict[str, Any]:
    """Build native CMessageFeedHandler and SPlayerMessageType schema metadata."""
    vt = (world_map_schema.get("vtables_rva") or {}).get("CMessageFeedHandler", "")
    available = bool(world_map_schema.get("feed_available") and vt)
    vt_msg_type = _resolve_primary_vtable_rva(pe, "SPlayerMessageType") if pe is not None else None
    vt_flt = _resolve_primary_vtable_rva(pe, "CMessageFilterType") if pe is not None else None
    vt_grp = _resolve_primary_vtable_rva(pe, "SMessageGroupType") if pe is not None else None
    type_vtables = {
        k: hex(v)
        for k, v in (
            ("SPlayerMessageType", vt_msg_type),
            ("CMessageFilterType", vt_flt),
            ("SMessageGroupType", vt_grp),
        )
        if v is not None
    }
    return {
        "available": available,
        "type_available": bool(vt_msg_type and vt_flt and vt_grp),
        "vtable_rva": vt,
        "type_vtables_rva": type_vtables,
        "offsets": {
            "handler_ptr": "0x478",
            "queued_cnt": "0xe4",
            "items_arr": "0xe8",
            "items_cnt": "0xf4",
            "item_type_ptr": "0x08",
            "item_date_hours": "0x1178",
            "item_date_cached_year": "0x117e",
            "item_title_stdstr": "0x11d0",
            "item_desc_stdstr": "0x11f0",
            "item_tooltip_stdstr": "0x1210",
            "item_should_show": "0x1240",
            "item_should_hide": "0x1241",
            "item_is_expanded": "0x1244",
            "item_is_set_to_delete": "0x1245",
            "gdo_key_stdstr": "0x18",
            "gdo_magic": "0x38",
            "gdo_magic_val": "0x4744624f",
            "msg_type_filter_ptr": "0xa0",
            "msg_type_icon_stdstr": "0xd0",
            "msg_type_style": "0x10c",
            "msg_filter_group_ptr": "0x48",
        },
    }


def extract_datacontext_schema(pe: PeImageInfo) -> dict[str, Any]:
    """Extract anchored CPdxGui DataContext type-name table globals and SDataContext offsets."""
    text_sec = pe.get_section(".text")
    data_sec = pe.get_section(".data")
    if not text_sec or not data_sec:
        return {"available": False, "warnings": ["Missing .text or .data section"]}
    tv = text_sec["vrva"]
    ds, de = data_sec["vrva"], data_sec["vrva"] + data_sec["vsize"]

    arr_rva: int | None = None
    cnt_rva: int | None = None
    null_rva = _find_rdata_string_rva(pe, b"_null_type_")
    if null_rva is not None:
        for ref in _find_rip_string_refs(pe, null_rva):
            win = max(tv, ref - 0x60)
            ops, _ = _scan_rip_targets(pe, win, 0x80)
            dloads = [tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de]
            for i in range(len(dloads) - 1):
                a, b = dloads[i], dloads[i + 1]
                if a == b + 0x0C:
                    cnt_rva, arr_rva = a, b
                    break
                if b == a + 0x0C:
                    arr_rva, cnt_rva = a, b
                    break
            if arr_rva is not None:
                break

    vt_cb = _resolve_primary_vtable_rva(pe, "CPdxGuiDataContextCallback")
    vt_dm = _resolve_primary_vtable_rva(pe, "CPdxGuiDataModel")
    vt_imp = _resolve_primary_vtable_rva(pe, "CImportantActionType")

    gdo_vtables = {
        k: hex(v)
        for k, v in (
            ("STradeGoodType", _resolve_primary_vtable_rva(pe, "STradeGoodType")),
            ("STradeGoodCategoryType", _resolve_primary_vtable_rva(pe, "STradeGoodCategoryType")),
            ("CBuildingType", _resolve_primary_vtable_rva(pe, "CBuildingType")),
            ("CDistrictType", _resolve_primary_vtable_rva(pe, "CDistrictType")),
            ("CBuilding", _resolve_primary_vtable_rva(pe, "CBuilding")),
            ("CDistrict", _resolve_primary_vtable_rva(pe, "CDistrict")),
            ("CCoatOfArmsDesignerEmblemLayout", _resolve_primary_vtable_rva(pe, "CCoatOfArmsDesignerEmblemLayout")),
        )
        if v is not None
    }

    tb = pe.data[text_sec["rptr"] : text_sec["rptr"] + text_sec["rsize"]]

    def _resolve_pool_by_magic(magic_val: int, sentinel_delta: int) -> int | None:
        pat = struct.pack("<I", magic_val)
        votes: dict[int, int] = {}
        pos = 0
        while True:
            idx = tb.find(pat, pos)
            if idx == -1:
                break
            pos = idx + 1
            win_rva = tv + max(0, idx - 0x60)
            ops, _ = _scan_rip_targets(pe, win_rva, 0x60)
            dloads = [tgt for op, _m, tgt in ops if op == 0x8B and ds <= tgt < de]
            paired = False
            for i in range(len(dloads) - 1):
                if dloads[i + 1] == dloads[i] - sentinel_delta:
                    votes[dloads[i]] = votes.get(dloads[i], 0) + 2
                    paired = True
            if not paired and dloads:
                for cand in dloads:
                    votes[cand] = votes.get(cand, 0) + 1
        if not votes:
            return None
        return max(votes.items(), key=lambda kv: kv[1])[0]

    entity_pools: dict[str, str] = {}
    bld_pool = _resolve_pool_by_magic(0x426C646E, 0x48)
    if bld_pool is not None:
        entity_pools["g_BuildingPool"] = hex(bld_pool)
    dst_pool = _resolve_pool_by_magic(0x44737472, 0x58)
    if dst_pool is not None:
        entity_pools["g_DistrictPool"] = hex(dst_pool)

    available = arr_rva is not None and cnt_rva is not None
    warnings: list[str] = []
    if not available:
        warnings.append("Unresolved DataContext type-name globals via '_null_type_'")
    for req_gdo in ("STradeGoodType", "STradeGoodCategoryType", "CBuildingType", "CDistrictType"):
        if req_gdo not in gdo_vtables:
            warnings.append(f"Unresolved GDO vtable: {req_gdo}")
    for req_pool in ("g_BuildingPool", "g_DistrictPool"):
        if req_pool not in entity_pools:
            warnings.append(f"Unresolved entity pool: {req_pool}")

    return {
        "available": available,
        "globals_rva": (
            {
                "g_DataContextTypeNames_arr": hex(arr_rva),
                "g_DataContextTypeNames_cnt": hex(cnt_rva),
            }
            if available and arr_rva is not None and cnt_rva is not None
            else {}
        ),
        "vtables_rva": {
            k: hex(v)
            for k, v in (
                ("CPdxGuiDataContextCallback", vt_cb),
                ("CPdxGuiDataModel", vt_dm),
                ("CImportantActionType", vt_imp),
            )
            if v is not None
        },
        "gdo_vtables_rva": gdo_vtables,
        "entity_pools_rva": entity_pools,
        "offsets": {
            "dh_ctx_arr": "0xa8",
            "dh_ctx_cnt": "0xb4",
            "ctx_stride": "0x50",
            "ctx_raw_ptr": "0x00",
            "ctx_func_impl_ptr": "0x38",
            "ctx_func_handle_off": "0x18",
            "ctx_var_idx": "0x40",
            "ctx_type_id": "0x48",
            "type_name_stride": "0x20",
        },
        "alert_offsets": {
            "gui_alert_type_ptr": "0x08",
            "gdo_key_stdstr": "0x18",
            "gdo_magic": "0x38",
            "gdo_magic_val": "0x4744624f",
            "imp_action_is_dangerous": "0x41",
        },
        "entity_offsets": {
            "gdo_key_stdstr": "0x18",
            "gdo_magic": "0x38",
            "gdo_magic_val": "0x4744624f",
            "building_id_off": "0x08",
            "building_magic_off": "0x0c",
            "building_magic_val": "0x426c646e",
            "building_type_ptr": "0x4c0",
            "district_id_off": "0x08",
            "district_magic_off": "0x0c",
            "district_magic_val": "0x44737472",
            "district_type_ptr": "0x28",
            "gui_building_item_building_ptr": "0x10",
            "gui_district_item_district_ptr": "0x08",
            "gui_potential_item_building_ptr": "0x08",
            "gui_potential_district_type_ptr": "0x3b8",
            "gui_track_item_selected_ptr": "0x480",
            "gui_track_item_current_ptr": "0x470",
            "gui_track_item_next_ptr": "0x478",
            "coa_palette_entry_ptr_off": "0x00",
            "coa_palette_name_off": "0x08",
            "coa_pattern_name_off": "0x08",
            "coa_emblem_tex_name_off": "0x08",
            "coa_layout_gdo_ptr_off": "0x08",
            "coa_instance_idx_off": "0x08",
            "trade_market_good_type_ptr": "0x08",
            "trade_market_share_good_ptr": "0x00",
            "gui_production_item_good_ptr": "0x00",
            "trade_market_realm_need_good_ptr": "0x10",
            "trade_market_realm_need_cat_ptr": "0x18",
            "trade_market_unmet_need_good_ptr": "0x38",
            "trade_market_unmet_need_cat_ptr": "0x40",
        },
        "warnings": warnings,
    }


def _select_title_pool(loads: list[list[int]], char_pool: int) -> int:
    excluded = {char_pool, char_pool + 8}
    for delta in (0x18, 8):
        candidates = {cand for seq in loads for cand, sent in zip(seq, seq[1:])
                      if cand not in excluded and cand - sent == delta}
        selected = _unique_exact_pool(candidates)
        if selected is not None:
            return selected
    raise ValueError("No exact title pool pair")


def _unique_exact_pool(candidates: set[int]) -> int | None:
    if len(candidates) > 1:
        raise ValueError("Ambiguous title pool")
    return next(iter(candidates), None)


def extract_coa_schema(pe: PeImageInfo, world_map_schema: dict[str, Any]) -> dict[str, Any]:
    """Extract Coat of Arms RTTI vtables, CWorld manager offset and Robin Hood layout anchors."""
    text_sec = pe.get_section(".text")
    if not text_sec:
        return {"available": False, "vtables_rva": {}, "offsets": {}, "warnings": ["Missing .text section"]}
    tv = text_sec["vrva"]
    tb = pe.data[text_sec["rptr"] : text_sec["rptr"] + text_sec["rsize"]]

    warnings: list[str] = []
    coa_classes = (
        "CGameCoatOfArmsManager",
        "CCoatOfArms",
        "CCoatOfArmsSprite",
        "CLandedTitle",
        "CDynastyHouse",
        "CDynasty",
    )
    vtables_rva: dict[str, str] = {}
    for cls in coa_classes:
        rva = _resolve_primary_vtable_rva(pe, cls)
        if rva is not None:
            vtables_rva[cls] = hex(rva)
        else:
            warnings.append(f"Missing CoA vtable RTTI: {cls}")

    world_coa_mgr_off: int | None = None
    mgr_vt_hex = vtables_rva.get("CGameCoatOfArmsManager")
    if mgr_vt_hex:
        mgr_vt_rva = int(mgr_vt_hex, 16)
        found_offs: set[int] = set()
        for ref in _find_rip_string_refs(pe, mgr_vt_rva):
            ref_off = ref - tv
            if not (0 <= ref_off < len(tb)):
                continue
            start_off = ref_off
            while start_off > max(0, ref_off - 0x80) and tb[start_off - 1] != 0xCC:
                start_off -= 1
            ctor_rva = tv + start_off
            for i in range(len(tb) - 5):
                if tb[i] == 0xE8:
                    rel = struct.unpack_from("<i", tb, i + 1)[0]
                    if tv + i + 5 + rel == ctor_rva:
                        pre = tb[max(0, i - 32) : i]
                        for j in range(len(pre) - 6):
                            if pre[j] in (0x48, 0x49) and pre[j + 1] == 0x8D and (pre[j + 2] & 0xF8) == 0x88:
                                disp = struct.unpack_from("<I", pre, j + 3)[0]
                                if 0x1000 <= disp <= 0x100000:
                                    found_offs.add(disp)
        if len(found_offs) == 1:
            world_coa_mgr_off = next(iter(found_offs))
        elif len(found_offs) == 0:
            warnings.append("Unresolved world_coa_mgr_off from CGameCoatOfArmsManager ctor callers")
        else:
            warnings.append(f"Ambiguous world_coa_mgr_off candidates: {sorted(hex(x) for x in found_offs)}")

    sig1 = b"\x4c\x8b\x49\x40\x4c\x63\x51\x4c"
    sig2 = b"\x48\x83\xc0\x18\xfe\xc1\x3a\x48\x04"
    sig1_pos = tb.find(sig1)
    if sig1_pos == -1:
        warnings.append("Missing Robin Hood buckets (+0x40) / mask (+0x4c) instruction signature in .text")
    elif tb.find(sig1, sig1_pos + 1) != -1:
        warnings.append("Ambiguous Robin Hood buckets/mask signature sig1 in .text")
    else:
        fn_slice = tb[sig1_pos : sig1_pos + 0x100]
        if sig2 not in fn_slice:
            warnings.append("Missing Robin Hood linear probe (+0x18) / uint8 psl (+0x04) signature anchored to lookup")
        if b"\x0f\xb6\x43\x50" not in fn_slice:
            warnings.append("Missing Robin Hood uint8 max_probe_dist (+0x50) signature anchored to lookup")

    wm_offsets = world_map_schema.get("offsets")
    world_coa_mgr_hex = hex(world_coa_mgr_off) if world_coa_mgr_off is not None else ""
    if world_coa_mgr_off is not None and isinstance(wm_offsets, dict):
        wm_offsets["world_coa_mgr_off"] = world_coa_mgr_hex

    gs_world_off = (wm_offsets or {}).get("gamestate_world_ptr", "0xa0") if isinstance(wm_offsets, dict) else "0xa0"
    available = (
        bool(world_map_schema.get("available"))
        and len(warnings) == 0
        and len(vtables_rva) == len(coa_classes)
        and world_coa_mgr_off is not None
    )

    return {
        "available": available,
        "vtables_rva": vtables_rva,
        "offsets": {
            "gamestate_world_ptr": gs_world_off,
            "world_coa_mgr_off": world_coa_mgr_hex,
            "coa_mgr_buckets_off": "0x40",
            "coa_mgr_mask_off": "0x4c",
            "coa_mgr_max_probe_off": "0x50",
            "coa_bucket_stride": "0x18",
            "coa_bucket_psl_off": "0x04",
            "coa_bucket_id_off": "0x08",
            "coa_bucket_ptr_off": "0x10",
            "coa_data_arr_off": "0x40",
            "coa_data_cnt_off": "0x4c",
            "coa_data_stride": "0x108",
            "coa_data_parent_off": "0x98",
            "coa_data_te_arr_off": "0xb8",
            "coa_data_te_cnt_off": "0xc4",
            "coa_data_ce_arr_off": "0xd0",
            "coa_data_ce_cnt_off": "0xdc",
            "coa_ce_stride": "0xa8",
            "coa_te_stride": "0x48",
            "coa_sprite_coa_ptr_off": "0x10",
            "coa_designer_editing_off": "0x108",
            "dynasty_house_coa_id_off": "0x164",
            "title_coa_id_off": "0x120",
            "dynasty_coa_id_off": "0xac",
        },
        "warnings": warnings,
    }


def extract_schema(ck3_dir: Path, *, skip_offset_verify: bool = False) -> dict[str, Any]:
    exe_path = ck3_dir / "binaries" / "ck3.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"ck3.exe not found at {exe_path}")

    pe = PeImageInfo(exe_path.read_bytes())
    vtable_rvas: dict[str, str] = {}
    missing_classes: list[str] = []
    for cname in TARGET_CLASSES:
        rva = _resolve_primary_vtable_rva(pe, cname)
        if rva is not None:
            vtable_rvas[cname] = hex(rva)
        else:
            missing_classes.append(cname)

    verified: dict[str, Any] = {}
    if not skip_offset_verify:
        token_map = extract_clausewitz_token_map(pe)
        verified = verify_and_extract_offsets(pe, vtable_rvas, token_map)
    world_map_schema = extract_world_map_schema(pe)
    coa_schema = extract_coa_schema(pe, world_map_schema)
    message_feed_schema = extract_message_feed_schema(world_map_schema, pe=pe)
    datacontext_schema = extract_datacontext_schema(pe)

    gui_mgr_rva = _find_gui_mgr_rva(pe)
    data_sec = pe.get_section(".data")

    version_str = ""
    launcher_settings = ck3_dir / "launcher" / "launcher-settings.json"
    if launcher_settings.exists():
        try:
            meta = json.loads(launcher_settings.read_text(encoding="utf-8"))
            version_str = str(meta.get("version") or meta.get("rawVersion") or "")
        except Exception:
            version_str = ""

    schema: dict[str, Any] = {
        "schema_version": 4,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "game_version": version_str or "1.21.1.1 (Florin)",
        "titus_branch": _read_optional_text(ck3_dir / "titus_branch.txt"),
        "titus_rev": _read_optional_text(ck3_dir / "titus_rev.txt"),
        "pe_metadata": {
            "time_date_stamp": hex(pe.time_date_stamp),
            "size_of_image": hex(pe.size_of_image),
            "entry_point_rva": hex(pe.entry_point_rva),
            "image_base": hex(pe.image_base),
            "data_section_rva": hex(data_sec["vrva"]) if data_sec else "0x0",
            "data_section_vsize": hex(data_sec["vsize"]) if data_sec else "0x0",
        },
        "gui_mgr_rva": hex(gui_mgr_rva) if gui_mgr_rva is not None else "",
        "gui_mgr_offsets": {
            "layer_root": "0xc8",
            "main_root": "0xd0",
            "tooltip_root": "0xd8",
            "tools_layer": "0xe0",
            "hovered_widget": "0xf8",
            "focused_widget": "0x100",
            "mouse_grab_widget": "0x108",
            "default_tooltip_vec": "0x220",
            "modal_stack_vec": "0x298",
            "shortcut_mgr": "0x3e8",
        },
        "widget_offsets": {
            "vtable": "0x00",
            "gfx_ptr": hex(verified.get("gfx_ptr", 0xC8)),
            "flags_d0": hex(verified.get("flags_d0", 0xD0)),
            "flags_d1": "0xd1",
            "hidden_mask": "0x08",
            "disabled_mask": "0x06",
            "transparent_mask": "0x20",
            "tooltip_enabled_mask": "0x40",
            "widget_pre_cb_ptr": "0x88",
            "widget_pre_cb_cnt": "0x94",
            "data_handler_ptr": "0xe0",
            "parent_ptr": hex(verified.get("parent_ptr", 0xE8)),
            "children_ptr": hex(verified.get("children_ptr", 0xF0)),
            "children_cap": "0xf8",
            "children_count": hex(verified.get("children_count", 0xFC)),
            "root_scale": "0x110",
            "child_scale": "0x114",
            "local_x": "0x120",
            "local_y": "0x124",
            "logical_w": "0x128",
            "logical_h": "0x12c",
            "fallback_w": "0x180",
            "fallback_h": "0x184",
            "widget_name_stdstr": "0x1b8",
            "tooltip_text_ptr": "0x200",
            "tooltip_widget_desc_ptr": "0x208",
            "shortcut_name_stdstr": "0x338",
            "shortcut_id_i32": "0x358",
            "textbox_text_stdstr": hex(verified.get("textbox_text_stdstr", 0x450)),
        },
        "scrollarea_offsets": {
            "scrollwidget_ptr": "0x3e8",
            "viewportwidget_ptr": "0x3f0",
            "scrollbar_vertical_ptr": "0x3f8",
            "scrollbar_horizontal_ptr": "0x400",
        },
        "control_offsets": {
            "button_gframe": "0x11c",
            "icon_gframe": "0xe4",
            "updown_gfx_down_bool": "0x270",
            "toggle_gfx_down_bool": "0x27c",
            "button_hovered_bool": "0x8d9",
            "button_pressed_bool": "0x8da",
            "checkbutton_checked_bool": hex(verified.get("checkbutton_checked_bool", 0x918)),
            "scrollbar_val": hex(verified.get("scrollbar_val", 0x418)),
            "scrollbar_min": hex(verified.get("scrollbar_min", 0x41C)),
            "scrollbar_max": hex(verified.get("scrollbar_max", 0x420)),
            "scrollbar_step": hex(verified.get("scrollbar_step", 0x424)),
            "scrollbar_page_step": hex(verified.get("scrollbar_page_step", 0x428)),
            "scrollbar_wheelstep": hex(verified.get("scrollbar_wheelstep", 0x42C)),
            "scrollbar_direction": hex(verified.get("scrollbar_direction", 0x430)),
            "scrollbar_dec_button_ptr": "0x438",
            "scrollbar_inc_button_ptr": "0x440",
            "scrollbar_slider_ptr": "0x448",
            "progressbar_val": hex(verified.get("progressbar_val", 0x3B8)),
            "progressbar_min": hex(verified.get("progressbar_min", 0x3BC)),
            "progressbar_max": hex(verified.get("progressbar_max", 0x3C0)),
            "dropdown_scrollarea_ptr": "0x3f8",
            "dropdown_gridbox_ptr": "0x400",
            "dropdown_active_item_ptr": "0x408",
            "dropdown_open_bool": "0x410",
            "dropdown_selected_index": "0x42c",
            "editbox_caret_pos": hex(verified.get("editbox_caret_pos", 0x440)),
            "editbox_sel_start": hex(verified.get("editbox_sel_start", 0x448)),
            "editbox_sel_len": hex(verified.get("editbox_sel_len", 0x44C)),
            "editbox_focused_bool": hex(verified.get("editbox_focused_bool", 0x4AF)),
            "editbox_onescape_cb_array": hex(verified.get("editbox_onescape_cb_array", 0x560)),
            "editbox_onescape_cb_cnt": hex(verified.get("editbox_onescape_cb_cnt", 0x56C)),
            "editbox_real_text_stdstr": hex(verified.get("editbox_real_text_stdstr", 0x5C0)),
            "editbox_password_bool": hex(verified.get("editbox_password_bool", 0x60B)),
            "widget_pre_cb_ptr": "0x88",
            "widget_pre_cb_cnt": "0x94",
            "widget_transparent_mask": "0x20",
            "tooltip_obj_main_stdstr": "0x10",
            "tooltip_obj_delayed_stdstr": "0x30",
            "tooltip_obj_disabled_stdstr": "0x50",
            "data_handler_lazy_tt_count": "0x54",
            "shortcut_mgr_entries_ptr": "0x68",
            "shortcut_mgr_entries_count": "0x74",
        },
        "world_map_schema": world_map_schema,
        "coa_schema": coa_schema,
        "message_feed_schema": message_feed_schema,
        "datacontext_schema": datacontext_schema,
        "vtable_rvas": vtable_rvas,
        "missing_classes": missing_classes,
    }
    return schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract CK3 CPdxGuiWidget RTTI/offset schema.")
    parser.add_argument("--ck3-dir", type=Path, default=DEFAULT_CK3_DIR, help="Path to CK3 install directory")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH, help="Output JSON schema path")
    parser.add_argument(
        "--skip-offset-verify",
        action="store_true",
        help="Skip fail-closed binary offset verification (debug only)",
    )
    args = parser.parse_args(argv)

    schema = extract_schema(args.ck3_dir, skip_offset_verify=args.skip_offset_verify)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(schema, indent=2, ensure_ascii=False) + "\n").replace("\r\n", "\n").replace("\n", "\r\n")
    args.out.write_bytes(payload.encode("utf-8"))
    print(f"Schema written to {args.out}")
    print(f"  schema_version: {schema['schema_version']}")
    print(f"  titus_rev: {schema['titus_rev']}")
    print(f"  gui_mgr_rva: {schema['gui_mgr_rva']}")
    print(f"  vtable_rvas resolved: {len(schema['vtable_rvas'])}")
    if schema["missing_classes"]:
        print(f"  missing_classes: {schema['missing_classes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
