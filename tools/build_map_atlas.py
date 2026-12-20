# -*- coding: UTF-8 -*-
"""Offline builder extracting landed title hierarchy, coordinates, and Italian names into map_atlas.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any

def _resolve_default_ck3_dir() -> Path:
    candidates = [
        Path(r"E:\SteamLibrary\steamapps\common\Crusader Kings III"),
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III"),
        Path(r"D:\SteamLibrary\steamapps\common\Crusader Kings III"),
    ]
    for cand in candidates:
        if (cand / "game" / "map_data").exists():
            return cand
    return candidates[1]


DEFAULT_CK3_DIR = _resolve_default_ck3_dir()
DEFAULT_BIG_ITA_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\workshop\content\1158310\3833184790")
DEFAULT_OUT_PATH = (
    Path(__file__).resolve().parent.parent
    / "addon"
    / "appModules"
    / "ck3_platform"
    / "map_atlas.json"
)

_TITLE_PREFIXES = ("h_", "e_", "k_", "d_", "c_", "b_")

_RE_POS_PROV = re.compile(
    r"(?m)^\s*(\d+)\s*=\s*\{\s*position\s*=\s*\{\s*([-0-9.]+)\s+([-0-9.]+)",
    re.DOTALL,
)
_RE_LOCATOR = re.compile(
    r"\bid\s*=\s*(\d+)\s+position\s*=\s*\{\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s*\}"
)
_RE_YML_LINE = re.compile(r'^\s*([hekdc]_[A-Za-z0-9_]+):\d*\s+"([^"]*)"', re.MULTILINE)
_RE_MARKUP = re.compile(r"#[A-Za-z0-9_!]+|\$[A-Za-z0-9_|]+\$")


def _strip_comments(text: str) -> str:
    out_lines: list[str] = []
    for line in text.splitlines():
        in_q = False
        cut = len(line)
        for i, ch in enumerate(line):
            if ch == '"' and (i == 0 or line[i - 1] != "\\"):
                in_q = not in_q
            elif ch == "#" and not in_q:
                cut = i
                break
        out_lines.append(line[:cut])
    return "\n".join(out_lines)


def _tokenize_pdx_script(text: str) -> list[str]:
    clean = _strip_comments(text)
    return re.findall(r'"[^"]*"|\{|\}|=|[^\s\{\}=]+', clean)


def load_province_positions(ck3_dir: Path) -> dict[int, tuple[float, float]]:
    """Load province map (X, Z) coordinates where +X is East and +Z is North."""
    positions: dict[int, tuple[float, float]] = {}

    pos_path = ck3_dir / "game" / "map_data" / "positions.txt"
    if pos_path.exists():
        txt = pos_path.read_text(encoding="utf-8-sig", errors="replace")
        for m in _RE_POS_PROV.finditer(txt):
            positions[int(m.group(1))] = (float(m.group(2)), float(m.group(3)))

    stack_loc = ck3_dir / "game" / "gfx" / "map" / "map_object_data" / "player_stack_locators.txt"
    if stack_loc.exists():
        txt = stack_loc.read_text(encoding="utf-8-sig", errors="replace")
        for m in _RE_LOCATOR.finditer(txt):
            positions[int(m.group(1))] = (float(m.group(2)), float(m.group(4)))

    bldg_loc = ck3_dir / "game" / "gfx" / "map" / "map_object_data" / "building_locators.txt"
    if bldg_loc.exists():
        txt = bldg_loc.read_text(encoding="utf-8-sig", errors="replace")
        for m in _RE_LOCATOR.finditer(txt):
            positions[int(m.group(1))] = (float(m.group(2)), float(m.group(4)))

    if not positions:
        raise FileNotFoundError(f"No province coordinates found under {ck3_dir}")
    return positions


def parse_landed_titles(titles_dir: Path) -> dict[str, dict[str, Any]]:
    if not titles_dir.exists():
        raise FileNotFoundError(f"landed_titles dir not found: {titles_dir}")
    nodes: dict[str, dict[str, Any]] = {}

    for fp in sorted(titles_dir.glob("*.txt")):
        tokens = _tokenize_pdx_script(fp.read_text(encoding="utf-8-sig", errors="replace"))
        n = len(tokens)
        idx = 0
        # Stack of open brace scopes: title_id or None for non-title blocks
        scope_stack: list[str | None] = []
        title_stack: list[str] = []

        while idx < n:
            tok = tokens[idx]
            if tok == "{":
                scope_stack.append(None)
                idx += 1
                continue
            if tok == "}":
                if scope_stack:
                    popped = scope_stack.pop()
                    if popped is not None and title_stack and title_stack[-1] == popped:
                        title_stack.pop()
                idx += 1
                continue

            if idx + 2 < n and tokens[idx + 1] == "=":
                key = tok.strip('"')
                val = tokens[idx + 2]
                if val == "{":
                    if key.startswith(_TITLE_PREFIXES) and key not in (
                        "cultural_names",
                        "color",
                        "color2",
                        "can_create",
                        "can_create_on_partition",
                        "destroy_if_invalid",
                    ):
                        parent_id = title_stack[-1] if title_stack else ""
                        if key not in nodes:
                            nodes[key] = {
                                "tier": key[0],
                                "parent": parent_id,
                                "children": [],
                                "province": None,
                                "capital": "",
                            }
                        if parent_id and parent_id in nodes and key not in nodes[parent_id]["children"]:
                            nodes[parent_id]["children"].append(key)
                        scope_stack.append(key)
                        title_stack.append(key)
                    else:
                        scope_stack.append(None)
                    idx += 3
                    continue
                else:
                    clean_val = val.strip('"')
                    if title_stack:
                        cur = title_stack[-1]
                        # Direct attributes inside the title scope only (not inside nested color/ai blocks)
                        if scope_stack and scope_stack[-1] == cur:
                            if key == "province":
                                try:
                                    nodes[cur]["province"] = int(clean_val)
                                except ValueError:
                                    pass
                            elif key == "capital" and clean_val.startswith("c_"):
                                nodes[cur]["capital"] = clean_val
                    idx += 3
                    continue
            idx += 1

    return nodes


def load_title_localizations(ck3_dir: Path, big_ita_dir: Path | None) -> dict[str, str]:
    names: dict[str, str] = {}

    # 1) English fallback from game/localization/english
    en_dir = ck3_dir / "game" / "localization" / "english"
    if en_dir.exists():
        for yml in sorted(en_dir.rglob("*.yml")):
            if "title" not in yml.name.lower() and "cultural_name" not in yml.name.lower():
                continue
            txt = yml.read_text(encoding="utf-8-sig", errors="replace")
            for m in _RE_YML_LINE.finditer(txt):
                tid, label = m.group(1), _RE_MARKUP.sub("", m.group(2)).strip()
                if label:
                    names[tid] = label

    # 2) Italian override from BIG ITA (uses spanish localization directory)
    if big_ita_dir and big_ita_dir.exists():
        es_dir = big_ita_dir / "localization" / "spanish"
        if es_dir.exists():
            # Read non-titles first, then *titles* so title entries take precedence
            ymls = sorted(es_dir.rglob("*.yml"), key=lambda p: (1 if "title" in p.name.lower() else 0, p.name))
            for yml in ymls:
                txt = yml.read_text(encoding="utf-8-sig", errors="replace")
                for m in _RE_YML_LINE.finditer(txt):
                    tid, label = m.group(1), _RE_MARKUP.sub("", m.group(2)).strip()
                    if label:
                        names[tid] = label

    return names


def _resolve_coords(
    tid: str,
    nodes: dict[str, dict[str, Any]],
    prov_pos: dict[int, tuple[float, float]],
    cache: dict[str, tuple[float, float] | None],
    visiting: set[str],
) -> tuple[float, float] | None:
    if tid in cache:
        return cache[tid]
    if tid in visiting or tid not in nodes:
        return None
    visiting.add(tid)

    info = nodes[tid]
    prov = info.get("province")
    if isinstance(prov, int) and prov in prov_pos:
        res = prov_pos[prov]
        cache[tid] = res
        visiting.remove(tid)
        return res

    # Counties MUST resolve from landed barony children only (never `capital` which links c_nf_* to c_byzantion)
    if info["tier"] != "c":
        cap = info.get("capital") or ""
        if cap and cap in nodes:
            cap_xy = _resolve_coords(cap, nodes, prov_pos, cache, visiting)
            if cap_xy is not None:
                cache[tid] = cap_xy
                visiting.remove(tid)
                return cap_xy

    pts: list[tuple[float, float]] = []
    for ch in info.get("children", ()):
        ch_xy = _resolve_coords(ch, nodes, prov_pos, cache, visiting)
        if ch_xy is not None:
            pts.append(ch_xy)
    if pts:
        # For counties use first barony capital (more exact than centroid on islands/elongated shapes); for higher tiers average
        res = pts[0] if info["tier"] == "c" else (
            sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts),
        )
    else:
        res = None
    cache[tid] = res
    visiting.remove(tid)
    return res


def _pretty_id_fallback(tid: str) -> str:
    body = tid[2:] if len(tid) > 2 and tid[1] == "_" else tid
    return body.replace("_", " ").title()


def build_atlas(ck3_dir: Path, big_ita_dir: Path | None) -> dict[str, Any]:
    prov_pos = load_province_positions(ck3_dir)
    nodes = parse_landed_titles(ck3_dir / "game" / "common" / "landed_titles")
    loc_names = load_title_localizations(ck3_dir, big_ita_dir)

    coord_cache: dict[str, tuple[float, float] | None] = {}
    visiting: set[str] = set()
    for tid in nodes:
        _resolve_coords(tid, nodes, prov_pos, coord_cache, visiting)

    valid_tiers = {"h", "e", "k", "d", "c"}
    kept_ids = {
        tid
        for tid, info in nodes.items()
        if info["tier"] in valid_tiers and coord_cache.get(tid) is not None
    }

    titles_out: dict[str, dict[str, Any]] = {}
    counts_by_tier = {"h": 0, "e": 0, "k": 0, "d": 0, "c": 0}
    for tid, info in nodes.items():
        if tid not in kept_ids:
            continue
        tier = info["tier"]
        xy = coord_cache[tid]
        assert xy is not None
        non_barony_children = [ch for ch in info["children"] if ch in kept_ids]
        entry: dict[str, Any] = {
            "n": loc_names.get(tid) or _pretty_id_fallback(tid),
            "t": tier,
            "x": round(xy[0], 1),
            "y": round(xy[1], 1),
        }
        if info["parent"] and info["parent"] in kept_ids:
            entry["p"] = info["parent"]
        if non_barony_children:
            entry["c"] = non_barony_children
        titles_out[tid] = entry
        counts_by_tier[tier] += 1

    return {
        "atlas_version": 1,
        "province_count": len(prov_pos),
        "counts_by_tier": counts_by_tier,
        "titles": titles_out,
    }


def build_province_adjacencies(ck3_dir: Path) -> dict[str, list[int]]:
    """Build the land graph offline, retaining land with no passable borders."""
    from PIL import Image

    base = ck3_dir / "game" / "map_data"
    settings = _strip_comments((base / "default.map").read_text(encoding="utf-8-sig"))
    blocks = re.compile(
        r"\b(?:sea_zones|river_provinces|lakes|impassable_seas|impassable_mountains)"
        r"\s*=\s*(RANGE|LIST)\s*\{([^{}]*)\}", re.IGNORECASE,
    )
    excluded: set[int] = set()
    for kind, body in blocks.findall(settings):
        ids = [int(value) for value in body.split()]
        if kind.lower() == "range":
            first, last = ids
            excluded.update(range(first, last + 1))
        else:
            excluded.update(ids)

    colors: dict[tuple[int, int, int], int] = {}
    for row in (base / "definition.csv").read_text(encoding="utf-8-sig").splitlines():
        fields = row.partition("#")[0].strip().split(";")
        if not fields[0].isdigit():
            continue
        pid = int(fields[0])
        if pid <= 0 or pid in excluded:
            continue
        r, g, b = map(int, fields[1:4])
        if (r, g, b) in colors and colors[r, g, b] != pid:
            raise ValueError(f"Colore ambiguo per la provincia {pid}")
        colors[r, g, b] = pid
    if not colors:
        raise ValueError("Nessuna provincia terrestre in definition.csv")
    graph: dict[int, set[int]] = {pid: set() for pid in colors.values()}

    # Compare each row to its left and upper neighbours, without a map seam.
    with Image.open(base / "provinces.png") as source:
        image = source.convert("RGB")
    pixels = image.load()
    above = [0] * image.width
    for y in range(image.height):
        left = 0
        for x in range(image.width):
            pid = colors.get(pixels[x, y], 0)
            up = above[x]
            if pid:
                if left and pid != left:
                    graph[pid].add(left)
                    graph[left].add(pid)
                if up and pid != up:
                    graph[pid].add(up)
                    graph[up].add(pid)
            above[x] = left = pid

    for row in (base / "adjacencies.csv").read_text(encoding="utf-8-sig").splitlines():
        fields = row.partition("#")[0].split(";")
        if len(fields) < 3 or fields[2].strip().lower() not in ("sea", "river_large"):
            continue
        try:
            a, b = map(int, fields[:2])
        except ValueError:
            continue
        if a != b and a in graph and b in graph:
            graph[a].add(b)
            graph[b].add(a)
    return {str(pid): sorted(graph[pid]) for pid in sorted(graph)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build CK3 offline geographical title atlas.")
    parser.add_argument("--ck3-dir", type=Path, default=DEFAULT_CK3_DIR)
    parser.add_argument("--big-ita-dir", type=Path, default=DEFAULT_BIG_ITA_DIR)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--adjacencies-only", action="store_true", help="Build just the province graph.")
    args = parser.parse_args(argv)

    if args.adjacencies_only:
        target = args.out or DEFAULT_OUT_PATH.with_name("province_adjacencies.json")
        if target.name.casefold() == "map_atlas.json" or target.resolve() == DEFAULT_OUT_PATH.resolve():
            parser.error("Il grafo non può sovrascrivere map_atlas.json")
        graph = build_province_adjacencies(args.ck3_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema_version": 1, "adjacencies": graph}
        target.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print(f"Province graph written to {target} ({len(graph)} provinces)")
        return 0

    args.out = args.out or DEFAULT_OUT_PATH
    atlas = build_atlas(args.ck3_dir, args.big_ita_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(atlas, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Map atlas written to {args.out} ({args.out.stat().st_size} bytes)")
    print(f"Provinces loaded: {atlas['province_count']}, Counts by tier: {atlas['counts_by_tier']}")
    for sample in ("c_innsbruck", "d_tyrol", "c_roma", "k_italy"):
        print(f"  {sample}: {atlas['titles'].get(sample)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
