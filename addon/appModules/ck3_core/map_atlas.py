# -*- coding: UTF-8 -*-
"""Offline geographical title navigator for zero-vision CK3 map exploration."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

DEFAULT_MAP_ATLAS_PATH = (
    Path(__file__).resolve().parent.parent / "ck3_platform" / "map_atlas.json"
)

_TIER_ITALIAN: dict[str, str] = {
    "h": "Egemonia",
    "e": "Impero",
    "k": "Regno",
    "d": "Ducato",
    "c": "Contea",
}

_STRIP_PREFIXES: tuple[str, ...] = (
    "contea di ",
    "contea d'",
    "ducato di ",
    "ducato d'",
    "regno di ",
    "regno d'",
    "impero di ",
    "impero d'",
    "principato di ",
    "granducato di ",
    "sceiccato di ",
    "emirato di ",
    "sultanato di ",
    "county of ",
    "duchy of ",
    "kingdom of ",
    "empire of ",
)

_DIR_VECTORS: dict[str, tuple[float, float]] = {
    "N": (0.0, 1.0),
    "S": (0.0, -1.0),
    "E": (1.0, 0.0),
    "W": (-1.0, 0.0),
}


def compass_direction_it(dx: float, dy: float) -> str:
    """Convert CK3 (+X East, +Y North) delta vector into Italian cardinal phrase."""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return "stessa posizione"
    angle = math.degrees(math.atan2(dy, dx))
    if -22.5 <= angle < 22.5:
        return "a Est"
    if 22.5 <= angle < 67.5:
        return "a Nord-Est"
    if 67.5 <= angle < 112.5:
        return "a Nord"
    if 112.5 <= angle < 157.5:
        return "a Nord-Ovest"
    if angle >= 157.5 or angle < -157.5:
        return "a Ovest"
    if -157.5 <= angle < -112.5:
        return "a Sud-Ovest"
    if -112.5 <= angle < -67.5:
        return "a Sud"
    return "a Sud-Est"


def _normalize_query(text: str) -> str:
    low = " ".join((text or "").strip().lower().split())
    for pref in _STRIP_PREFIXES:
        if low.startswith(pref):
            low = low[len(pref) :].strip()
            break
    return low


class MapAtlas:
    """Lazy-loaded offline atlas supporting cardinal stepping and de jure traversal."""

    def __init__(self, atlas_path: Path | None = None, *, data: dict[str, Any] | None = None) -> None:
        self._atlas_path = atlas_path or DEFAULT_MAP_ATLAS_PATH
        self._titles: dict[str, dict[str, Any]] | None = data.get("titles") if data else None
        self._by_name_low: dict[str, list[str]] | None = None
        self._coords_by_tier: dict[str, tuple[tuple[str, float, float], ...]] | None = None

    def _ensure_loaded(self) -> dict[str, dict[str, Any]]:
        if self._titles is None:
            if self._atlas_path.exists():
                payload = json.loads(self._atlas_path.read_text(encoding="utf-8"))
                self._titles = payload.get("titles", {})
            else:
                self._titles = {}
        if self._by_name_low is None:
            idx: dict[str, list[str]] = {}
            tier_rank = {"c": 0, "d": 1, "k": 2, "e": 3, "h": 4}
            for tid, info in self._titles.items():
                name_low = str(info.get("n", "")).strip().lower()
                if name_low:
                    idx.setdefault(name_low, []).append(tid)
            for ids in idx.values():
                ids.sort(key=lambda t: (tier_rank.get(self._titles[t].get("t", "z"), 9), t))
            self._by_name_low = idx
        if self._coords_by_tier is None:
            buckets: dict[str, list[tuple[str, float, float]]] = {}
            for tid, info in self._titles.items():
                t_key = str(info.get("t", ""))
                if t_key:
                    buckets.setdefault(t_key, []).append((tid, float(info["x"]), float(info["y"])))
            self._coords_by_tier = {t_key: tuple(entries) for t_key, entries in buckets.items()}
        return self._titles

    def is_available(self) -> bool:
        return bool(self._ensure_loaded())

    def get_title(self, title_id: str) -> dict[str, Any] | None:
        return self._ensure_loaded().get(title_id)

    def default_title(self) -> str | None:
        titles = self._ensure_loaded()
        if "c_roma" in titles:
            return "c_roma"
        for tid, info in titles.items():
            if info.get("t") == "c":
                return tid
        return next(iter(titles), None)

    def search_by_name(self, query: str, limit: int = 12) -> list[str]:
        titles = self._ensure_loaded()
        assert self._by_name_low is not None
        norm = _normalize_query(query)
        if not norm:
            return []
        exact = self._by_name_low.get(norm, [])
        if exact:
            return exact[:limit]
        tier_rank = {"c": 0, "d": 1, "k": 2, "e": 3, "h": 4}
        hits = [
            tid
            for tid, info in titles.items()
            if norm in str(info.get("n", "")).lower() or norm == tid.lower()
        ]
        hits.sort(key=lambda t: (tier_rank.get(titles[t].get("t", "z"), 9), len(titles[t].get("n", "")), t))
        return hits[:limit]

    def sync_from_text(self, text: str) -> str | None:
        """Infer a landed title ID from UI text (e.g. 'Contea di Innsbruck')."""
        self._ensure_loaded()
        assert self._by_name_low is not None
        raw = (text or "").strip()
        if not raw:
            return None
        for sep_chunk in raw.replace("\n", "|").replace(",", "|").split("|"):
            norm = _normalize_query(sep_chunk)
            if norm and norm in self._by_name_low:
                return self._by_name_low[norm][0]
            # Handle CK3 patterns like 'Contea di Innsbruck' or 'Conte Gundakar di Innsbruck'
            if " di " in norm:
                tail = norm.split(" di ")[-1].strip()
                if tail in self._by_name_low:
                    return self._by_name_low[tail][0]
            if " d'" in norm:
                tail = norm.split(" d'")[-1].strip()
                if tail in self._by_name_low:
                    return self._by_name_low[tail][0]
        return None

    def parent_of(self, title_id: str) -> str | None:
        titles = self._ensure_loaded()
        info = titles.get(title_id)
        if not info:
            return None
        pid = info.get("p")
        return pid if isinstance(pid, str) and pid in titles else None

    def children_of(self, title_id: str) -> list[str]:
        titles = self._ensure_loaded()
        info = titles.get(title_id)
        if not info:
            return []
        return [ch for ch in info.get("c", ()) if ch in titles]

    def neighbors_of(self, title_id: str, limit: int = 8) -> list[tuple[str, str, float]]:
        titles = self._ensure_loaded()
        src = titles.get(title_id)
        if not src:
            return []
        sx, sy = float(src["x"]), float(src["y"])
        tier = str(src.get("t", ""))
        assert self._coords_by_tier is not None
        cands: list[tuple[float, str, str]] = []
        for tid, tx, ty in self._coords_by_tier.get(tier, ()):
            if tid == title_id:
                continue
            dx = tx - sx
            dy = ty - sy
            dist = math.hypot(dx, dy)
            if dist < 1.0:
                continue
            cands.append((dist, tid, compass_direction_it(dx, dy)))
        cands.sort(key=lambda row: row[0])
        return [(tid, dstr, dist) for dist, tid, dstr in cands[:limit]]

    def step_cardinal(self, title_id: str, direction: str) -> tuple[str, str, float] | None:
        """Move one step to the closest same-tier title inside cardinal N/S/E/W cone."""
        titles = self._ensure_loaded()
        src = titles.get(title_id)
        vec = _DIR_VECTORS.get(direction.upper())
        if not src or vec is None:
            return None
        vx, vy = vec
        sx, sy = float(src["x"]), float(src["y"])
        tier = str(src.get("t", ""))
        assert self._coords_by_tier is not None

        best_score = float("inf")
        best_match: tuple[str, str, float] | None = None
        for tid, tx, ty in self._coords_by_tier.get(tier, ()):
            if tid == title_id:
                continue
            dx = tx - sx
            dy = ty - sy
            dist = math.hypot(dx, dy)
            if dist < 1.0:
                continue
            dot = (dx * vx + dy * vy) / dist
            if dot < 0.38:
                continue
            score = dist * (1.5 - 0.5 * dot)
            if score < best_score:
                best_score = score
                best_match = (tid, compass_direction_it(dx, dy), dist)
        return best_match

    def nearest_county(self, x: float, y: float) -> tuple[str, dict[str, Any], float] | None:
        """Return nearest county (title_id, info, distance) to map pixel coordinates (x, y)."""
        titles = self._ensure_loaded()
        assert self._coords_by_tier is not None
        best_dist = float("inf")
        best_tid = ""
        for tid, tx, ty in self._coords_by_tier.get("c", ()):
            dist = math.hypot(tx - x, ty - y)
            if dist < best_dist:
                best_dist = dist
                best_tid = tid
        if not best_tid:
            return None
        return best_tid, titles[best_tid], best_dist

    def format_title(self, title_id: str, rel_dir: str = "", dist: float = 0.0) -> str:
        titles = self._ensure_loaded()
        info = titles.get(title_id)
        if not info:
            return title_id
        name = str(info.get("n") or title_id)
        tier_lbl = _TIER_ITALIAN.get(str(info.get("t")), "Titolo")
        parts = [name, tier_lbl]

        p_id = self.parent_of(title_id)
        if p_id:
            p_info = titles[p_id]
            parts.append(f"in {p_info.get('n', p_id)}")
            gp_id = self.parent_of(p_id)
            if gp_id:
                parts.append(str(titles[gp_id].get("n", gp_id)))
        if rel_dir and dist > 0.0:
            parts.append(f"{rel_dir}, distanza {int(round(dist))}")
        return ", ".join(parts)
