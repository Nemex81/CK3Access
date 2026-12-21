# -*- coding: UTF-8 -*-
"""Build coastal_provinces and sea_adjacencies from CK3 map_data without Pillow.

Updates addon/appModules/ck3_platform/province_adjacencies.json while preserving
schema_version=1 and the existing land `adjacencies` dictionary verbatim.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
import struct
import zlib

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CK3_MAP_DIR = Path(r"c:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III\game\map_data")
DEFAULT_ADJ_JSON = PROJECT_ROOT / "addon" / "appModules" / "ck3_platform" / "province_adjacencies.json"


def _parse_sea_zones(default_map_path: Path) -> set[int]:
    sea_zones: set[int] = set()
    impassable: set[int] = set()
    text = default_map_path.read_text(encoding="utf-8-sig", errors="ignore")
    for m in re.finditer(r"^\s*(sea_zones|impassable_seas)\s*=\s*(RANGE|LIST)\s*\{([^}]+)\}", text, flags=re.MULTILINE):
        bucket, kind, body = m.group(1), m.group(2), m.group(3)
        nums = [int(x) for x in re.findall(r"\d+", body)]
        target = sea_zones if bucket == "sea_zones" else impassable
        if kind == "RANGE" and len(nums) >= 2:
            target.update(range(nums[0], nums[1] + 1))
        else:
            target.update(nums)
    return sea_zones - impassable


def _parse_color_to_prov(definition_csv: Path) -> dict[int, int]:
    color_to_id: dict[int, int] = {}
    with definition_csv.open("r", encoding="utf-8-sig", errors="ignore", newline="") as fh:
        reader = csv.reader(fh, delimiter=";")
        for row in reader:
            if len(row) < 4:
                continue
            try:
                pid = int(row[0].strip())
                r = int(row[1].strip())
                g = int(row[2].strip())
                b = int(row[3].strip())
            except ValueError:
                continue
            if pid > 0:
                color_to_id[(r << 16) | (g << 8) | b] = pid
    return color_to_id


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _iter_png_rgb_rows(png_path: Path):
    """Stream decoded 8-bit RGB scanlines from a non-interlaced PNG using stdlib zlib."""
    raw = png_path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a valid PNG file")
    pos = 8
    w = h = bit_depth = color_type = interlace = 0
    idat_parts: list[bytes] = []
    while pos < len(raw):
        length = struct.unpack_from(">I", raw, pos)[0]
        ctype = raw[pos + 4 : pos + 8]
        data = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            w, h, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", data)
        elif ctype == b"IDAT":
            idat_parts.append(data)
        elif ctype == b"IEND":
            break
    if bit_depth != 8 or color_type != 2 or interlace != 0:
        raise ValueError(f"Unsupported PNG format: depth={bit_depth} color={color_type} interlace={interlace}")
    decompressed = zlib.decompress(b"".join(idat_parts))
    stride = w * 3
    prev = bytearray(stride)
    offset = 0
    for _ in range(h):
        ftype = decompressed[offset]
        offset += 1
        cur = bytearray(decompressed[offset : offset + stride])
        offset += stride
        if ftype == 1:  # Sub
            for i in range(3, stride):
                cur[i] = (cur[i] + cur[i - 3]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                a = cur[i - 3] if i >= 3 else 0
                cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                a = cur[i - 3] if i >= 3 else 0
                b = prev[i]
                c = prev[i - 3] if i >= 3 else 0
                cur[i] = (cur[i] + _paeth(a, b, c)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"Unsupported PNG filter {ftype}")
        prev = cur
        yield w, cur


def build_maritime(map_dir: Path, adj_json: Path, max_per_prov: int = 24) -> None:
    adj_data = json.loads(adj_json.read_text(encoding="utf-8"))
    land_ids = {int(k) for k in adj_data["adjacencies"].keys()}
    sea_zones = _parse_sea_zones(map_dir / "default.map")
    color_to_id = _parse_color_to_prov(map_dir / "definition.csv")

    sea_to_coasts: dict[int, set[int]] = defaultdict(set)
    sea_to_seas: dict[int, set[int]] = defaultdict(set)
    coastal_set: set[int] = set()
    prev_row_ids: list[int] | None = None

    for y, (w, row) in enumerate(_iter_png_rgb_rows(map_dir / "provinces.png")):
        cur_ids = [0] * w
        # Fast horizontal scan + vertical comparison
        for x in range(w):
            o = x * 3
            key = (row[o] << 16) | (row[o + 1] << 8) | row[o + 2]
            pid = color_to_id.get(key, 0)
            cur_ids[x] = pid
            if x > 0:
                left = cur_ids[x - 1]
                if pid != left and pid and left:
                    p_sea = pid in sea_zones
                    l_sea = left in sea_zones
                    if p_sea != l_sea:
                        sea_p, land_p = (pid, left) if p_sea else (left, pid)
                        if land_p in land_ids:
                            sea_to_coasts[sea_p].add(land_p)
                            coastal_set.add(land_p)
                    elif p_sea and l_sea:
                        sea_to_seas[pid].add(left)
                        sea_to_seas[left].add(pid)
            if prev_row_ids is not None:
                up = prev_row_ids[x]
                if pid != up and pid and up:
                    p_sea = pid in sea_zones
                    u_sea = up in sea_zones
                    if p_sea != u_sea:
                        sea_p, land_p = (pid, up) if p_sea else (up, pid)
                        if land_p in land_ids:
                            sea_to_coasts[sea_p].add(land_p)
                            coastal_set.add(land_p)
                    elif p_sea and u_sea:
                        sea_to_seas[pid].add(up)
                        sea_to_seas[up].add(pid)
        prev_row_ids = cur_ids
        if y % 1024 == 0:
            print(f"Scanned row {y}...")

    # Build sea adjacencies per coastal province via shared sea_zones, expanding up to
    # 2 sea-zone hops when a coastal sea zone touches too few other coastlines (e.g. Sardinia).
    land_adj = {int(k): set(v) for k, v in adj_data["adjacencies"].items()}
    prov_to_seas: dict[int, set[int]] = defaultdict(set)
    for sz, coasts in sea_to_coasts.items():
        for p in coasts:
            prov_to_seas[p].add(sz)

    sea_adjacencies: dict[str, list[int]] = {}
    for p in sorted(coastal_set):
        excl = land_adj.get(p, set()) | {p}
        frontier = set(prov_to_seas[p])
        visited_seas = set(frontier)
        shared: set[int] = set()
        for sz in frontier:
            shared.update(sea_to_coasts[sz])
        shared -= excl
        hops = 0
        while len(shared) < 4 and frontier and hops < 2:
            hops += 1
            nxt_frontier: set[int] = set()
            for sz in frontier:
                for nsz in sea_to_seas.get(sz, ()):
                    if nsz not in visited_seas:
                        visited_seas.add(nsz)
                        nxt_frontier.add(nsz)
                        shared.update(sea_to_coasts[nsz])
            shared -= excl
            frontier = nxt_frontier
        if shared:
            ordered = sorted(shared)
            if len(ordered) > max_per_prov:
                step = len(ordered) / max_per_prov
                ordered = [ordered[int(i * step)] for i in range(max_per_prov)]
            sea_adjacencies[str(p)] = ordered

    adj_data["coastal_provinces"] = sorted(coastal_set)
    adj_data["sea_adjacencies"] = sea_adjacencies
    out_txt = json.dumps(adj_data, ensure_ascii=False, separators=(",", ":")) + "\n"
    adj_json.write_bytes(out_txt.replace("\n", "\r\n").encode("utf-8"))
    print(
        f"Done! coastal_provinces={len(coastal_set)}, "
        f"sea_adjacencies_nodes={len(sea_adjacencies)}, "
        f"size_bytes={adj_json.stat().st_size}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build maritime adjacencies for province_adjacencies.json")
    parser.add_argument("--map-dir", type=Path, default=DEFAULT_CK3_MAP_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_ADJ_JSON)
    parser.add_argument("--max-per-prov", type=int, default=24)
    args = parser.parse_args()
    build_maritime(args.map_dir, args.out, max_per_prov=args.max_per_prov)


if __name__ == "__main__":
    main()
