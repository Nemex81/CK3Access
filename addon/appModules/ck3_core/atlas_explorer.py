# -*- coding: UTF-8 -*-
"""Pure-Python hierarchical continent/empire/kingdom/duchy/county explorer model for MapAtlas."""

from __future__ import annotations

from dataclasses import dataclass
import math

from .map_atlas import MapAtlas, _TIER_ITALIAN, compass_direction_it
from .quick_navigator import _fold_search_text

CONTINENT_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "europa",
        "Europa",
        (
            "e_britannia",
            "e_france",
            "e_spain",
            "e_italy",
            "e_germany",
            "e_scandinavia",
            "e_wendish_empire",
            "e_west_slavia",
            "e_carpathia",
            "e_russia",
            "e_byzantium",
        ),
    ),
    (
        "africa",
        "Africa",
        (
            "e_maghreb",
            "e_mali",
            "e_guinea",
            "e_kanem_bornu",
            "e_abyssinia",
            "e_azania",
        ),
    ),
    (
        "medio_oriente_persia",
        "Medio Oriente e Persia",
        (
            "e_arabia",
            "e_persia",
        ),
    ),
    (
        "steppe_asia_centrale_siberia",
        "Steppe, Asia Centrale e Siberia",
        (
            "e_caspian-pontic_steppe",
            "e_volga-ural",
            "e_siberia",
            "e_tartaria",
            "e_turan",
            "e_mongolia",
        ),
    ),
    (
        "india_tibet",
        "India e Tibet",
        (
            "e_rajastan",
            "e_deccan",
            "e_bengal",
            "e_tibet",
        ),
    ),
    (
        "cina_corea_giappone",
        "Cina, Corea, Giappone e Manciuria",
        (
            "h_china",
            "e_zhongyuan",
            "e_liangyi",
            "e_jingyang",
            "e_lingnan",
            "e_yongliang",
            "e_andong",
            "e_amur",
            "e_goryeo",
            "e_japan",
        ),
    ),
    (
        "sud_est_asiatico",
        "Sud-Est Asiatico e Arcipelaghi",
        (
            "e_suvarnabhumi",
            "e_kambuja",
            "e_brunei",
            "e_nusantara",
            "e_srivijaya",
        ),
    ),
)

_EMPIRE_TO_CONTINENT: dict[str, str] = {
    emp_id: cont_id
    for cont_id, _, empires in CONTINENT_SPECS
    for emp_id in empires
}

_CHILD_NOUN_BY_TIER: dict[str, str] = {
    "h": "imperi",
    "e": "regni",
    "k": "ducati",
    "d": "contee",
}


@dataclass(frozen=True)
class AtlasTreeNode:
    """Single node inside the hierarchical NVDA Atlas tree or filtered search list."""

    node_id: str
    label: str
    tier: str
    title_id: str
    has_children: bool
    parent_node_id: str = ""
    search_display: str = ""


class AtlasExplorerModel:
    """Lazy-loading continent/de-jure tree and search provider backed by MapAtlas."""

    def __init__(self, atlas: MapAtlas) -> None:
        self._atlas = atlas
        self._titles = atlas._ensure_loaded()
        self._search_cache: list[tuple[str, str, str, AtlasTreeNode]] | None = None

    def _continent_empires(self, cont_id: str) -> list[str]:
        if cont_id == "altri_imperi":
            return sorted(
                (
                    tid
                    for tid, info in self._titles.items()
                    if info.get("t") in ("h", "e") and not info.get("p") and info.get("c") and tid not in _EMPIRE_TO_CONTINENT
                ),
                key=lambda tid: str(self._titles[tid].get("n", tid)).lower(),
            )
        spec_ids = next((emps for cid, _, emps in CONTINENT_SPECS if cid == cont_id), ())
        present = [
            tid
            for tid in spec_ids
            if tid in self._titles and not self._titles[tid].get("p") and self._titles[tid].get("c")
        ]
        present.sort(key=lambda tid: str(self._titles[tid].get("n", tid)).lower())
        return present

    def _titular_roots(self) -> list[str]:
        roots = [
            tid
            for tid, info in self._titles.items()
            if not info.get("p")
            and (info.get("t") not in ("h", "e") or not info.get("c"))
        ]
        tier_rank = {"h": 0, "e": 1, "k": 2, "d": 3, "c": 4}
        roots.sort(key=lambda tid: (tier_rank.get(str(self._titles[tid].get("t")), 9), str(self._titles[tid].get("n", tid)).lower()))
        return roots

    def _make_title_node(self, tid: str, parent_node_id: str) -> AtlasTreeNode:
        info = self._titles[tid]
        name = str(info.get("n") or tid)
        tier = str(info.get("t") or "")
        tier_it = _TIER_ITALIAN.get(tier, "Titolo")
        ch = self._atlas.children_of(tid)
        has_ch = bool(ch)
        if has_ch:
            noun = _CHILD_NOUN_BY_TIER.get(tier, "voci")
            label = f"{name} ({tier_it}, {len(ch)} {noun})"
        else:
            label = f"{name} ({tier_it})"
        return AtlasTreeNode(
            node_id=f"title:{tid}",
            label=label,
            tier=tier,
            title_id=tid,
            has_children=has_ch,
            parent_node_id=parent_node_id,
        )

    def root_nodes(self) -> tuple[AtlasTreeNode, ...]:
        """Return macro-region continent nodes plus optional titular node."""
        out: list[AtlasTreeNode] = []
        for cont_id, cont_title, _ in CONTINENT_SPECS:
            emps = self._continent_empires(cont_id)
            if not emps:
                continue
            out.append(
                AtlasTreeNode(
                    node_id=f"continent:{cont_id}",
                    label=f"{cont_title} ({len(emps)} imperi)",
                    tier="continent",
                    title_id="",
                    has_children=True,
                )
            )
        extra_emps = self._continent_empires("altri_imperi")
        if extra_emps:
            out.append(
                AtlasTreeNode(
                    node_id="continent:altri_imperi",
                    label=f"Altri Imperi ({len(extra_emps)} imperi)",
                    tier="continent",
                    title_id="",
                    has_children=True,
                )
            )
        titular = self._titular_roots()
        if titular:
            out.append(
                AtlasTreeNode(
                    node_id="titolari_speciali",
                    label=f"Titoli Titolari e Speciali ({len(titular)})",
                    tier="titular_group",
                    title_id="",
                    has_children=True,
                )
            )
        return tuple(out)

    def children_of(self, node_id: str) -> tuple[AtlasTreeNode, ...]:
        """Lazily generate child nodes for a continent, titular group, or title."""
        if node_id.startswith("continent:"):
            cont_id = node_id.split(":", 1)[1]
            return tuple(
                self._make_title_node(tid, node_id) for tid in self._continent_empires(cont_id)
            )
        if node_id == "titolari_speciali":
            return tuple(
                self._make_title_node(tid, "titolari_speciali") for tid in self._titular_roots()
            )
        if node_id.startswith("title:"):
            tid = node_id.split(":", 1)[1]
            children = self._atlas.children_of(tid)
            sorted_ch = sorted(
                children,
                key=lambda c_id: str(self._titles[c_id].get("n", c_id)).lower(),
            )
            return tuple(self._make_title_node(c_id, node_id) for c_id in sorted_ch)
        return ()

    def ancestor_chain(self, title_id: str) -> tuple[str, ...]:
        """Return ordered node_id path from root group down to the given title_id."""
        if title_id not in self._titles:
            return ()
        chain_tids: list[str] = []
        seen: set[str] = set()
        cur: str | None = title_id
        while cur and cur in self._titles and cur not in seen:
            seen.add(cur)
            chain_tids.append(cur)
            cur = self._atlas.parent_of(cur)
        chain_tids.reverse()
        top_tid = chain_tids[0]
        top_info = self._titles[top_tid]
        if top_info.get("t") in ("h", "e") and top_info.get("c"):
            cont_id = _EMPIRE_TO_CONTINENT.get(top_tid, "altri_imperi")
            root_nid = f"continent:{cont_id}"
        else:
            root_nid = "titolari_speciali"
        return (root_nid,) + tuple(f"title:{tid}" for tid in chain_tids)

    def _ensure_search_cache(self) -> list[tuple[str, str, str, AtlasTreeNode]]:
        if self._search_cache is not None:
            return self._search_cache
        cache: list[tuple[str, str, str, AtlasTreeNode]] = []
        for tid, info in self._titles.items():
            name = str(info.get("n") or tid)
            tier = str(info.get("t") or "")
            tier_it = _TIER_ITALIAN.get(tier, "Titolo")
            parents: list[str] = []
            p_id = self._atlas.parent_of(tid)
            while p_id and p_id in self._titles and len(parents) < 3:
                parents.append(str(self._titles[p_id].get("n") or p_id))
                p_id = self._atlas.parent_of(p_id)
            hier = f", in {', '.join(parents)}" if parents else ""
            disp = f"{name} ({tier_it}{hier})"
            ch_count = sum(1 for ch in info.get("c", ()) if ch in self._titles)
            has_ch = ch_count > 0
            if has_ch:
                noun = _CHILD_NOUN_BY_TIER.get(tier, "voci")
                label = f"{name} ({tier_it}, {ch_count} {noun})"
            else:
                label = f"{name} ({tier_it})"
            folded_name = _fold_search_text(name)
            folded_full = f"{folded_name} {tid.lower()} {_fold_search_text(' '.join(parents))}"
            node = AtlasTreeNode(
                node_id=f"title:{tid}",
                label=label,
                tier=tier,
                title_id=tid,
                has_children=has_ch,
                parent_node_id="",
                search_display=disp,
            )
            cache.append((folded_name, folded_full, name, node))
        self._search_cache = cache
        return cache

    def search(self, query: str, limit: int = 35) -> tuple[AtlasTreeNode, ...]:
        """Accent-insensitive search across all Atlas titles ordered by relevance."""
        q_fold = _fold_search_text(query).strip()
        tokens = [t for t in q_fold.split() if t]
        if not tokens:
            return ()
        tier_rank = {"c": 0, "d": 1, "k": 2, "e": 3, "h": 4}
        hits: list[tuple[int, int, int, str, AtlasTreeNode]] = []
        for folded_name, folded_full, raw_name, node in self._ensure_search_cache():
            if not all(tok in folded_full for tok in tokens):
                continue
            if folded_name == q_fold:
                match_prio = 0
            elif folded_name.startswith(q_fold):
                match_prio = 1
            elif any(tok in folded_name for tok in tokens):
                match_prio = 2
            else:
                match_prio = 3
            hits.append((match_prio, tier_rank.get(node.tier, 9), len(raw_name), raw_name.lower(), node))
        hits.sort(key=lambda row: (row[0], row[1], row[2], row[3]))
        return tuple(row[4] for row in hits[:limit])

    def format_details(self, node_id: str, current_atlas_id: str = "") -> str:
        """Return multi-line CRLF details about the selected continent or landed title."""
        if node_id.startswith("continent:"):
            cont_id = node_id.split(":", 1)[1]
            cont_name = next((t for cid, t, _ in CONTINENT_SPECS if cid == cont_id), "Altri Imperi")
            emps = self._continent_empires(cont_id)
            emp_names = [str(self._titles[e].get("n", e)) for e in emps]
            lines = [
                f"Continente: {cont_name}",
                f"Imperi De Jure compresi: {len(emps)}",
                "",
                "Elenco imperi: " + ", ".join(emp_names) if emp_names else "Nessun impero presente.",
                "",
                "Premi Freccia Destra sull'albero per espandere imperi, regni, ducati e contee.",
            ]
            return "\r\n".join(lines)

        if node_id == "titolari_speciali":
            roots = self._titular_roots()
            sample = [str(self._titles[r].get("n", r)) for r in roots[:15]]
            lines = [
                f"Titoli Titolari e Speciali: {len(roots)}",
                "Titoli senza territorio de jure diretto nella gerarchia dei continenti.",
                "",
                "Esempi: " + ", ".join(sample),
            ]
            return "\r\n".join(lines)

        if not node_id.startswith("title:"):
            return ""
        tid = node_id.split(":", 1)[1]
        info = self._titles.get(tid)
        if not info:
            return ""
        name = str(info.get("n") or tid)
        tier = str(info.get("t") or "")
        tier_it = _TIER_ITALIAN.get(tier, "Titolo")

        chain_names: list[str] = []
        p_id = self._atlas.parent_of(tid)
        while p_id and p_id in self._titles and len(chain_names) < 4:
            p_info = self._titles[p_id]
            p_tier = _TIER_ITALIAN.get(str(p_info.get("t")), "Titolo")
            chain_names.append(f"{p_info.get('n', p_id)} ({p_tier})")
            p_id = self._atlas.parent_of(p_id)

        anc = self.ancestor_chain(tid)
        cont_nid = anc[0] if anc else ""
        cont_lbl = ""
        if cont_nid.startswith("continent:"):
            cid = cont_nid.split(":", 1)[1]
            cont_lbl = next((t for c_id, t, _ in CONTINENT_SPECS if c_id == cid), "Altri Imperi")

        lines: list[str] = [
            f"Titolo: {name} ({tier_it})",
            f"Identificativo interno: {tid}",
        ]
        if cont_lbl:
            lines.append(f"Continente: {cont_lbl}")
        if chain_names:
            lines.append("Gerarchia superiore: " + ", ".join(chain_names))

        children = self._atlas.children_of(tid)
        if children:
            ch_names = sorted(str(self._titles[c].get("n", c)) for c in children)
            noun = _CHILD_NOUN_BY_TIER.get(tier, "Sottotitoli")
            lines.append(f"Suddivisioni interne ({len(children)} {noun}): " + ", ".join(ch_names[:16]))

        if current_atlas_id and current_atlas_id in self._titles:
            cur_info = self._titles[current_atlas_id]
            cur_name = str(cur_info.get("n") or current_atlas_id)
            if current_atlas_id == tid:
                lines.append("Posizione Atlante attuale: coincide con questo titolo.")
            else:
                dx = float(info.get("x", 0.0)) - float(cur_info.get("x", 0.0))
                dy = float(info.get("y", 0.0)) - float(cur_info.get("y", 0.0))
                dist = math.hypot(dx, dy)
                d_it = compass_direction_it(dx, dy)
                lines.append(f"Rispetto alla posizione attuale ({cur_name}): {d_it}, distanza {int(round(dist))}.")

        nbrs = self._atlas.neighbors_of(tid, limit=8)
        if nbrs:
            lines.append("")
            lines.append("Vicini dello stesso livello:")
            for n_tid, n_dir, n_dist in nbrs:
                n_info = self._titles.get(n_tid, {})
                n_name = str(n_info.get("n") or n_tid)
                lines.append(f"- {n_name}: {n_dir}, distanza {int(round(n_dist))}")

        return "\r\n".join(lines)
