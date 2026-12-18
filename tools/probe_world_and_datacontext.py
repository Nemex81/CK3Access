# -*- coding: UTF-8 -*-
"""Read-only live diagnostic probe for CK3 world coordinates and SDataContext variants."""

from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from appModules.ck3_platform.world_state_reader import WorldStateReader  # noqa: E402


def _sample_datacontext(prov: PdxGuiMemoryProvider, root_limit: int = 12) -> dict[str, dict[str, int]]:
    snap = prov.read_snapshot(include_labels=True, hud_mode=False)
    stats: dict[str, dict[str, int]] = {}
    _, base, schema = prov.get_validated_process_info()
    if not base:
        return stats
    rva_names = 0x5DB6178
    rva_cnt = 0x5DB6184
    raw_names_ptr = prov.read_process_bytes(base + rva_names, 8)
    raw_names_cnt = prov.read_process_bytes(base + rva_cnt, 4)
    if not raw_names_ptr or not raw_names_cnt:
        return stats
    names_arr = struct.unpack("<Q", raw_names_ptr)[0]
    names_cnt = struct.unpack("<I", raw_names_cnt)[0]

    for scr in snap.screens[:root_limit]:
        for item in scr.all_items[:40]:
            wb = prov.read_process_bytes(item.widget_id, 0xE8)
            if not wb or len(wb) < 0xE8:
                continue
            dh_ptr = struct.unpack_from("<Q", wb, 0xE0)[0]
            if dh_ptr < 0x10000 or dh_ptr > 0x7FFFFFFFFFFF:
                continue
            dh = prov.read_process_bytes(dh_ptr, 0xC0)
            if not dh or len(dh) < 0xB8:
                continue
            ctx_ptr = struct.unpack_from("<Q", dh, 0xA8)[0]
            ctx_cnt = struct.unpack_from("<i", dh, 0xB4)[0]
            if ctx_ptr < 0x10000 or not (0 < ctx_cnt <= 32):
                continue
            arr = prov.read_process_bytes(ctx_ptr, ctx_cnt * 0x50)
            if not arr:
                continue
            for idx in range(ctx_cnt):
                base_off = idx * 0x50
                var_idx = struct.unpack_from("<b", arr, base_off + 0x40)[0]
                type_id = struct.unpack_from("<I", arr, base_off + 0x48)[0]
                tname = f"type_{type_id}"
                if names_arr >= 0x10000 and type_id < names_cnt:
                    tbuf = prov.read_process_bytes(names_arr + type_id * 0x20, 32)
                    if tbuf and len(tbuf) == 32:
                        sz, cap = struct.unpack_from("<QQ", tbuf, 16)
                        if cap == 15 and 0 < sz <= 15:
                            tname = tbuf[:sz].decode("utf-8", errors="replace")
                        elif cap > 15 and 0 < sz <= 128:
                            sp = struct.unpack_from("<Q", tbuf, 0)[0]
                            sraw = prov.read_process_bytes(sp, sz)
                            if sraw:
                                tname = sraw.decode("utf-8", errors="replace")
                bucket = stats.setdefault(tname, {})
                key = f"var_{var_idx}"
                bucket[key] = bucket.get(key, 0) + 1
    _ = schema
    return stats


def _sample_armies_and_sieges(prov: PdxGuiMemoryProvider) -> dict[str, int]:
    _, base, schema = prov.get_validated_process_info()
    wms = schema.get("world_map_schema") or {}
    g = wms.get("globals_rva") or {}
    off = wms.get("offsets") or {}
    if not base or not g:
        return {}
    gs_raw = prov.read_process_bytes(base + int(g["g_GameState"], 16), 8)
    if not gs_raw:
        return {}
    gs_ptr = struct.unpack("<Q", gs_raw)[0]
    w_raw = prov.read_process_bytes(gs_ptr + int(off.get("gamestate_world_ptr", "0xa0"), 16), 8) if gs_ptr >= 0x10000 else None
    if not w_raw:
        return {}
    world_ptr = struct.unpack("<Q", w_raw)[0]
    if world_ptr < 0x10000:
        return {}
    out: dict[str, int] = {}
    for label, world_cnt_off in (("units_count", 0x3AC30 + 0x34), ("sieges_count", 0x3F168 + 0x3C)):
        raw = prov.read_process_bytes(world_ptr + world_cnt_off, 4)
        out[label] = struct.unpack("<i", raw)[0] if raw else -1
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only live diagnostic probe for CK3 world state and SDataContext.")
    parser.add_argument("--pid", type=int, default=0, help="Target ck3.exe PID (auto-detect if 0)")
    args = parser.parse_args(argv)

    prov = PdxGuiMemoryProvider(schema_path=DEFAULT_SCHEMA_PATH, pid=args.pid)
    try:
        world = WorldStateReader(prov)
        wstate = world.read_camera_province()
        print("WORLD_CAMERA:", wstate)
        print("PIXEL_GRID_SAMPLE_OK:", bool(wstate.in_game and wstate.province_id > 0))
        print("ARMIES_AND_SIEGES:", _sample_armies_and_sieges(prov))
        print("SDATACONTEXT_VARIANTS:", _sample_datacontext(prov))
    finally:
        prov.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
