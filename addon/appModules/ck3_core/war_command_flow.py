# -*- coding: UTF-8 -*-
"""Pure-Python War Command Center, War/Siege/Combat classifiers, bulletin, and proactive alerts (S9)."""

from __future__ import annotations

from dataclasses import replace
from enum import IntEnum
import re
from typing import Any

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_TABS,
    ROW_SORT_TOL_STANDARD_PX,
    extract_narrative_texts,
    is_primary_meaningful,
    label_by_name,
    make_zone,
    map_shortcuts,
    node_to_widget,
    reading_order_key,
)
from .map_atlas import MapAtlas
from .models import (
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    WidgetKind,
    WidgetNode,
)
from .speech_priority import SpeechPriority
from .tactical_map import (
    CombatSnapshot,
    SiegeSnapshot,
    TacticalWorldSnapshot,
    WarSnapshot,
    cardinal_direction_and_distance_it,
    format_army_entry,
    format_combat_entry,
    format_siege_entry,
    format_tactical_war_overview,
    project_world_to_screen,
    resolve_province_label,
)
from .text_cleaner import clean_jomini_text
from .window_catalog import SCREEN_TITLES

class WarFeedLevel(IntEnum):
    """Four-level real-time war commentary verbosity (Control+Shift+W)."""

    OFF = 0
    ESSENTIAL = 1
    EXTENDED = 2
    DETAILED = 3


WAR_FEED_LEVEL_LABELS: dict[WarFeedLevel, str] = {
    WarFeedLevel.OFF: "Spento",
    WarFeedLevel.ESSENTIAL: "Principali",
    WarFeedLevel.EXTENDED: "Estesi",
    WarFeedLevel.DETAILED: "Dettagliati",
}

_WAR_FEED_ANNOUNCE: dict[WarFeedLevel, str] = {
    WarFeedLevel.OFF: "Telecronaca e allarmi di guerra: Spento.",
    WarFeedLevel.ESSENTIAL: "Telecronaca e allarmi di guerra: Principali (solo emergenze, assedi e battaglie).",
    WarFeedLevel.EXTENDED: "Telecronaca e allarmi di guerra: Estesi (aggiunge spostamenti, soglie assedio e fasi battaglia sulla mappa).",
    WarFeedLevel.DETAILED: "Telecronaca e allarmi di guerra: Dettagliati (aggiunge ritirate, imbarchi, rifornimenti, alleati e obiettivi).",
}


def next_war_feed_level(level: WarFeedLevel) -> WarFeedLevel:
    order = (
        WarFeedLevel.ESSENTIAL,
        WarFeedLevel.EXTENDED,
        WarFeedLevel.DETAILED,
        WarFeedLevel.OFF,
    )
    try:
        return order[(order.index(level) + 1) % len(order)]
    except ValueError:
        return WarFeedLevel.ESSENTIAL


__all__ = (
    "WAR_FEED_LEVEL_LABELS",
    "WarAlertMonitor",
    "WarFeedLevel",
    "announce_war_bulletin",
    "build_war_command_dialog",
    "build_world_war_options_dialog",
    "classify_combat_window",
    "classify_siege_window",
    "classify_war_overview_window",
    "extract_hud_war_banners_and_actions",
    "format_quick_war_bulletin",
    "handle_world_war_item_action",
    "handle_world_war_option_activate",
    "next_war_feed_level",
    "poll_war_alerts",
    "toggle_war_alerts",
)

_WINDOW_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button"}
)
_HUD_WAR_ROOTS: frozenset[str] = frozenset(
    {"hud_bottom", "ingame_topbar", "bottom_bar", "hud", "hud_bottom_right"}
)
_RE_SCORE_PCT = re.compile(r"([+-]?\d{1,3})\s*%")
_RE_GENERIC_OPTION = re.compile(r"^(?:opzione(?:\s+guerra)?|pulsante)\s+\d+$", re.IGNORECASE)


def _clean(raw: str) -> str:
    return clean_jomini_text(raw or "").strip()


def _first_nonempty_line(text: str) -> str:
    for line in (text or "").splitlines():
        cleaned = _clean(line)
        if cleaned:
            return cleaned
    return ""


def _parse_score_int(text: str) -> int | None:
    m = _RE_SCORE_PCT.search(text or "")
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def _banner_group_prefix(path: str) -> str:
    low = (path or "").lower()
    for seg in ("/regular_wars/", "/great_holy_wars/", "/raids_on_me/", "/raids_by_me/"):
        idx = low.find(seg)
        if idx >= 0:
            rest = low[idx + len(seg) :]
            first = rest.split("/", 1)[0]
            return low[: idx + len(seg)] + first
    return low


def extract_hud_war_banners_and_actions(
    raw_containers: tuple[RawContainer, ...] | list[RawContainer],
) -> tuple[tuple[WidgetNode, ...], tuple[WidgetNode, ...]]:
    """Extract live HUD war/raid banners and quick Raise/Disband actions without touching RAM."""
    banners: list[WidgetNode] = []
    actions: list[WidgetNode] = []
    seen_ids: set[int] = set()

    for c in raw_containers or ():
        if c.root_name not in _HUD_WAR_ROOTS:
            continue
        enforce_prefixes: set[str] = set()
        score_by_prefix: dict[str, str] = {}
        for n in c.nodes:
            lp = (n.path or "").lower()
            ln = (n.name or "").lower()
            if not any(s in lp for s in ("/wars/", "/regular_wars/", "/great_holy_wars/", "/raids_on_me/", "/raids_by_me/")):
                continue
            pref = _banner_group_prefix(lp)
            if ln in ("enforce_victory_icon", "enforce_victory_glow"):
                enforce_prefixes.add(pref)
            if ln == "warscore" and n.label.strip():
                score_by_prefix[pref] = _clean(n.label)

        for n in c.nodes:
            if not n.interactive or n.widget_id in seen_ids:
                continue
            lp = (n.path or "").lower()
            ln = (n.name or "").lower()
            raw_lbl = _clean(n.label)
            raw_tt = _clean(n.static_tooltip)

            if ln == "tutorial_highlight_raise_troops" or "raise_all" in ln:
                seen_ids.add(n.widget_id)
                lbl = raw_lbl if raw_lbl and "raduna" in raw_lbl.lower() else "Raduna tutte le armate"
                actions.append(replace(node_to_widget(n, "war_quick_actions"), label=lbl, zone_key="war_quick_actions"))
                continue
            if "disband_all" in ln or ("congeda" in raw_lbl.lower() and "armat" in raw_lbl.lower()):
                seen_ids.add(n.widget_id)
                lbl = raw_lbl if raw_lbl else "Congeda tutte le armate"
                actions.append(replace(node_to_widget(n, "war_quick_actions"), label=lbl, zone_key="war_quick_actions"))
                continue

            in_war_bar = any(s in lp for s in ("/regular_wars/", "/great_holy_wars/", "/raids_on_me/", "/raids_by_me/"))
            if (
                not in_war_bar
                or ln in ("enforce_victory_icon", "coa_shadow", "coa_overlay", "coa_topframe")
                or "/enemy_realm/" in lp
            ):
                continue
            pref = _banner_group_prefix(lp)
            if "/raids_on_me/" in lp:
                prefix_lbl = "Razzia subita"
            elif "/raids_by_me/" in lp:
                prefix_lbl = "Razzia in corso"
            elif "/great_holy_wars/" in lp:
                prefix_lbl = "Grande Guerra Santa"
            else:
                prefix_lbl = "Guerra"

            score_txt = score_by_prefix.get(pref, "")
            if not score_txt:
                m_sc = _RE_SCORE_PCT.search(raw_lbl)
                if m_sc:
                    score_txt = m_sc.group(0)
            score_val = _parse_score_int(score_txt or raw_tt)
            can_enforce = pref in enforce_prefixes or (score_val is not None and score_val >= 100)

            tip_head = _first_nonempty_line(n.static_tooltip)
            desc = ""
            if tip_head and not _RE_GENERIC_OPTION.match(tip_head):
                desc = tip_head[:100].rstrip(" ,;:-")
            elif raw_lbl and raw_lbl != score_txt and not _RE_GENERIC_OPTION.match(raw_lbl):
                desc = raw_lbl

            parts: list[str] = [prefix_lbl]
            if desc:
                parts.append(desc)
            if score_txt:
                parts.append(f"punteggio {score_txt}")
            if can_enforce:
                parts.append("Pronto a imporre richieste")
            full_lbl = ", ".join(parts)
            seen_ids.add(n.widget_id)
            banners.append(
                replace(
                    node_to_widget(n, "active_wars"),
                    name=n.name or f"war_banner_{prefix_lbl.lower().replace(' ', '_')}",
                    label=full_lbl,
                    zone_key="active_wars",
                    selected=can_enforce,
                )
            )
    return tuple(banners), tuple(actions)


def _select_ref_pos(tactical: TacticalWorldSnapshot) -> tuple[float, float] | None:
    sel = next((a for a in tactical.armies if a.is_selected and (a.world_x != 0.0 or a.world_z != 0.0)), None)
    if sel is not None:
        return (sel.world_x, sel.world_z)
    first_own = next((a for a in tactical.armies if a.is_player and (a.world_x != 0.0 or a.world_z != 0.0)), None)
    if first_own is not None:
        return (first_own.world_x, first_own.world_z)
    if tactical.player_capital_x != 0.0 or tactical.player_capital_z != 0.0:
        return (tactical.player_capital_x, tactical.player_capital_z)
    return None


def _info_node(widget_id: int, name: str, zone_key: str, label: str) -> WidgetNode:
    return WidgetNode(
        widget_id=widget_id,
        name=name,
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=label,
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
    )


def _resolve_war_target_label_and_coords(
    war: WarSnapshot,
    atlas: MapAtlas | None,
) -> tuple[str, float, float]:
    """Return (italian_target_label, world_x, world_z) for a WarSnapshot."""
    if not war.target_title_keys:
        return "", war.target_world_x, war.target_world_z
    tkey = war.target_title_keys[0]
    wx = war.target_world_x
    wz = war.target_world_z
    lbl = resolve_province_label(tkey, 0, atlas)
    if atlas is not None:
        entry = atlas.get_title(tkey)
        if isinstance(entry, dict):
            name_val = str(entry.get("n") or "").strip()
            if name_val:
                lbl = name_val
            if wx == 0.0 and wz == 0.0:
                try:
                    wx = float(entry.get("x") or 0.0)
                    wz = float(entry.get("y") or 0.0)
                except (TypeError, ValueError):
                    wx, wz = 0.0, 0.0
    return lbl, wx, wz


def _format_ticking_score_it(ticking_pct: int) -> str:
    if ticking_pct > 0:
        return f"obiettivi +{ticking_pct}% attaccante"
    if ticking_pct < 0:
        return f"obiettivi +{abs(ticking_pct)}% difensore"
    return ""


def _format_world_war_label(
    war: WarSnapshot,
    target_lbl: str,
    wx: float,
    wz: float,
    ref_pos: tuple[float, float] | None,
) -> str:
    atk_name = war.primary_attacker_name or (f"ID {war.primary_attacker_id}" if war.primary_attacker_id else "Attaccante")
    def_name = war.primary_defender_name or (f"ID {war.primary_defender_id}" if war.primary_defender_id else "Difensore")
    atk_extra = max(0, (war.attacker_count or len(war.attacker_ids)) - 1)
    def_extra = max(0, (war.defender_count or len(war.defender_ids)) - 1)
    atk_txt = f"{atk_name} (+{atk_extra} {'alleato' if atk_extra == 1 else 'alleati'})" if atk_extra else atk_name
    def_txt = f"{def_name} (+{def_extra} {'alleato' if def_extra == 1 else 'alleati'})" if def_extra else def_name
    parts: list[str] = [f"{atk_txt} contro {def_txt}"]
    if target_lbl:
        parts.append(f"per {target_lbl}")
    tick_txt = _format_ticking_score_it(war.ticking_score_pct)
    if tick_txt:
        parts.append(tick_txt)
    if ref_pos is not None and (wx != 0.0 or wz != 0.0):
        rel = cardinal_direction_and_distance_it(ref_pos[0], ref_pos[1], wx, wz)
        if rel:
            parts.append(rel)
    parts.append("Invio centra, Shift più Invio opzioni")
    return ", ".join(parts)


def build_war_command_dialog(
    tactical: TacticalWorldSnapshot,
    vp_w: int,
    vp_h: int,
    atlas: MapAtlas | None = None,
    *,
    hud_war_banners: tuple[WidgetNode, ...] = (),
    hud_quick_actions: tuple[WidgetNode, ...] = (),
) -> ScreenDialog:
    """Build prioritized War Command Center screen (Alt+Shift+T)."""
    overview = format_tactical_war_overview(tactical, atlas)
    ref_pos = _select_ref_pos(tactical)
    zones: list[ScreenZone] = []

    def _proj_pt(wx: float, wz: float) -> ScreenPoint | None:
        if not tactical.vp_matrix or vp_w <= 0 or vp_h <= 0:
            return None
        pt = project_world_to_screen(tactical.vp_matrix, wx, 0.0, wz, vp_w, vp_h)
        return ScreenPoint(pt[0], pt[1]) if pt is not None else None

    has_war_relations = bool(tactical.wars) or any(
        a.relation != "unknown" for a in tactical.armies
    ) or any(s.relation != "unknown" for s in tactical.sieges) or any(
        c.relation != "unknown" for c in tactical.combats
    )
    siege_by_prov: dict[int, SiegeSnapshot] = {}
    for s in tactical.sieges:
        if s.province_id > 0 and s.province_id not in siege_by_prov:
            siege_by_prov[s.province_id] = s
    combat_by_prov: dict[int, CombatSnapshot] = {}
    for c in tactical.combats:
        if c.province_id > 0 and c.province_id not in combat_by_prov:
            combat_by_prov[c.province_id] = c

    def _army_activity_tag(army_obj: Any, prov_lbl: str) -> str:
        c_hit = combat_by_prov.get(army_obj.province_id)
        if c_hit is not None:
            return f"in battaglia a {prov_lbl}"
        s_hit = siege_by_prov.get(army_obj.province_id)
        if s_hit is not None:
            return f"in assedio a {prov_lbl} ({s_hit.progress_pct} percento)"
        return ""

    # Zona 1: Guerre e Razzie Attive (from HUD banners when clickable, else RAM WarSnapshot)
    war_items: list[WidgetNode] = []
    if hud_war_banners:
        for b in hud_war_banners:
            war_items.append(replace(b, zone_key="active_wars"))
    elif tactical.wars:
        for idx, w in enumerate(tactical.wars):
            role_txt = "Attacco" if w.is_attacker else "Difesa"
            if not w.is_leader:
                role_txt += " (alleato)"
            targets = [resolve_province_label(tk, 0, atlas) for tk in w.target_title_keys[:2] if tk]
            tgt_txt = f" per {', '.join(targets)}" if targets else ""
            ally_cnt = (len(w.attacker_ids) if w.is_attacker else len(w.defender_ids))
            enemy_cnt = (len(w.defender_ids) if w.is_attacker else len(w.attacker_ids))
            score_part = f", punteggio {w.war_score_hint:+d}%" if w.war_score_hint is not None else ""
            tick_part = f", {_format_ticking_score_it(w.ticking_score_pct)}" if w.war_score_hint is None and w.ticking_score_pct else ""
            lbl = f"Guerra in {role_txt}{tgt_txt}{score_part}{tick_part}, {ally_cnt} contro {enemy_cnt} partecipanti"
            prov_name = targets[0] if targets else ""
            war_items.append(
                WidgetNode(
                    widget_id=0x75000000 + (w.war_id & 0xFFFFFF),
                    name=f"tactical_prov:{prov_name}" if prov_name else f"war_ram_{idx}",
                    class_name="TacticalWarEntry",
                    kind=WidgetKind.BUTTON if prov_name else WidgetKind.LABEL,
                    label=lbl,
                    enabled=True,
                    visible=True,
                    interactive=bool(prov_name),
                    zone_key="active_wars",
                )
            )
    if war_items or has_war_relations:
        if not war_items:
            war_items.append(_info_node(0x75000001, "no_active_wars", "active_wars", "Nessuna guerra o razzia attiva"))
        zones.append(make_zone("active_wars", "Guerre e Razzie Attive", war_items))

    # Zona 2: Emergenze e Minacce Immediate
    emergencies: list[WidgetNode] = []
    for s in tactical.sieges:
        if s.relation == "enemy_on_us":
            prov_lbl = resolve_province_label(s.province_key, s.province_id, atlas)
            pt = _proj_pt(s.world_x, s.world_z)
            lbl = format_siege_entry(s, atlas, ref_pos=ref_pos)
            if pt is not None:
                lbl = f"{lbl}, visibile sullo schermo"
            emergencies.append(
                WidgetNode(
                    widget_id=0x72800000 + (s.siege_id & 0xFFFFFF),
                    name=f"tactical_prov:{prov_lbl}",
                    class_name="TacticalEmergencyEntry",
                    kind=WidgetKind.BUTTON,
                    label=lbl,
                    enabled=True,
                    visible=True,
                    interactive=True,
                    client_point=pt,
                    zone_key="war_emergencies",
                )
            )
    for c in tactical.combats:
        if c.relation == "player":
            prov_lbl = resolve_province_label(c.province_key, c.province_id, atlas)
            pt = _proj_pt(c.world_x, c.world_z)
            lbl = format_combat_entry(c, atlas, ref_pos=ref_pos)
            if pt is not None:
                lbl = f"{lbl}, visibile sullo schermo"
            emergencies.append(
                WidgetNode(
                    widget_id=0x73800000 + (c.combat_id & 0xFFFFFF),
                    name=f"tactical_prov:{prov_lbl}",
                    class_name="TacticalEmergencyEntry",
                    kind=WidgetKind.BUTTON,
                    label=lbl,
                    enabled=True,
                    visible=True,
                    interactive=True,
                    client_point=pt,
                    zone_key="war_emergencies",
                )
            )
    group_counters: dict[str, int] = {}

    def _next_group_idx(key: str) -> int:
        val = group_counters.get(key, 0) + 1
        group_counters[key] = val
        return val

    for a in tactical.armies:
        if a.relation in ("enemy", "raider") and a.in_player_realm:
            prov_lbl = resolve_province_label(a.province_key, a.province_id, atlas)
            pt = _proj_pt(a.world_x, a.world_z)
            gkey = "emerg_enemy" if a.relation == "enemy" else "emerg_raider"
            lbl = format_army_entry(
                a,
                atlas,
                ref_pos=ref_pos,
                display_index=_next_group_idx(gkey),
                activity_tag=_army_activity_tag(a, prov_lbl),
            )
            if pt is not None:
                lbl = f"{lbl}, visibile sullo schermo"
            emergencies.append(
                WidgetNode(
                    widget_id=0x71800000 + (a.unit_id & 0xFFFFFF),
                    name=f"tactical_prov:{prov_lbl}",
                    class_name="TacticalEmergencyEntry",
                    kind=WidgetKind.BUTTON,
                    label=lbl,
                    enabled=True,
                    visible=True,
                    interactive=True,
                    client_point=pt,
                    zone_key="war_emergencies",
                )
            )
    if emergencies:
        zones.append(make_zone("war_emergencies", f"Emergenze e Minacce Immediate ({len(emergencies)})", emergencies))

    # Zona 3: Le Tue Armate (or all armies in legacy unknown-relation snapshots)
    own_army_nodes: list[WidgetNode] = []
    war_force_nodes: list[WidgetNode] = []
    for a in tactical.armies:
        if not has_war_relations or a.is_player or a.relation == "player":
            target_zone = "tactical_armies"
            gkey = "own"
        elif a.relation == "enemy" and not a.in_player_realm:
            target_zone = "war_forces"
            gkey = "enemy"
        elif a.relation == "ally":
            target_zone = "war_forces"
            gkey = "ally"
        else:
            continue
        prov_lbl = resolve_province_label(a.province_key, a.province_id, atlas)
        pt = _proj_pt(a.world_x, a.world_z)
        lbl = format_army_entry(
            a,
            atlas,
            ref_pos=ref_pos,
            display_index=_next_group_idx(gkey),
            activity_tag=_army_activity_tag(a, prov_lbl),
        )
        if pt is not None:
            lbl = f"{lbl}, visibile sullo schermo"
        node = WidgetNode(
            widget_id=0x71000000 + (a.unit_id & 0xFFFFFF),
            name=f"tactical_prov:{prov_lbl}",
            class_name="TacticalArmyEntry",
            kind=WidgetKind.BUTTON,
            label=lbl,
            enabled=True,
            selected=a.is_selected,
            visible=True,
            interactive=True,
            client_point=pt,
            zone_key=target_zone,
        )
        if target_zone == "tactical_armies":
            own_army_nodes.append(node)
        else:
            war_force_nodes.append(node)
    if own_army_nodes:
        title_arm = f"Le Tue Armate ({len(own_army_nodes)})" if has_war_relations else f"Armate ({len(own_army_nodes)})"
        zones.append(make_zone("tactical_armies", title_arm, own_army_nodes))

    # Zona 4: Nemici e Alleati nelle Tue Guerre
    if war_force_nodes:
        zones.append(make_zone("war_forces", f"Nemici e Alleati nelle Tue Guerre ({len(war_force_nodes)})", war_force_nodes))

    # Zona 5: Assedi Attivi (filtered to your wars when relation info exists)
    siege_nodes: list[WidgetNode] = []
    for s in tactical.sieges:
        if has_war_relations and s.relation in ("other", "vassal_war"):
            continue
        prov_lbl = resolve_province_label(s.province_key, s.province_id, atlas)
        pt = _proj_pt(s.world_x, s.world_z)
        lbl = format_siege_entry(s, atlas, ref_pos=ref_pos)
        if pt is not None:
            lbl = f"{lbl}, visibile sullo schermo"
        siege_nodes.append(
            WidgetNode(
                widget_id=0x72000000 + (s.siege_id & 0xFFFFFF),
                name=f"tactical_prov:{prov_lbl}",
                class_name="TacticalSiegeEntry",
                kind=WidgetKind.BUTTON,
                label=lbl,
                enabled=True,
                visible=True,
                interactive=True,
                client_point=pt,
                zone_key="tactical_sieges",
            )
        )
    if siege_nodes:
        zones.append(make_zone("tactical_sieges", f"Assedi Attivi ({len(siege_nodes)})", siege_nodes))

    # Zona 6: Battaglie Attive (filtered to your wars when relation info exists)
    combat_nodes: list[WidgetNode] = []
    for c in tactical.combats:
        if has_war_relations and c.relation == "other":
            continue
        prov_lbl = resolve_province_label(c.province_key, c.province_id, atlas)
        pt = _proj_pt(c.world_x, c.world_z)
        lbl = format_combat_entry(c, atlas, ref_pos=ref_pos)
        if pt is not None:
            lbl = f"{lbl}, visibile sullo schermo"
        combat_nodes.append(
            WidgetNode(
                widget_id=0x73000000 + (c.combat_id & 0xFFFFFF),
                name=f"tactical_prov:{prov_lbl}",
                class_name="TacticalCombatEntry",
                kind=WidgetKind.BUTTON,
                label=lbl,
                enabled=True,
                visible=True,
                interactive=True,
                client_point=pt,
                zone_key="tactical_combats",
            )
        )
    if combat_nodes:
        zones.append(make_zone("tactical_combats", f"Battaglie Attive ({len(combat_nodes)})", combat_nodes))

    if hud_quick_actions:
        zones.append(make_zone("war_quick_actions", "Azioni Rapide Guerra", list(hud_quick_actions)))

    # Zona Altre Guerre nel Mondo (ordinata per vicinanza al giocatore)
    if tactical.world_wars:
        ranked_ww: list[tuple[int, float, int, int, WarSnapshot, str, float, float]] = []
        for w in tactical.world_wars:
            t_lbl, twx, twz = _resolve_war_target_label_and_coords(w, atlas)
            if ref_pos is not None and (twx != 0.0 or twz != 0.0):
                dist = ((twx - ref_pos[0]) ** 2 + (twz - ref_pos[1]) ** 2) ** 0.5
                has_coords = 0
            else:
                dist = 1e12
                has_coords = 1
            p_cnt = (w.attacker_count or len(w.attacker_ids)) + (w.defender_count or len(w.defender_ids))
            ranked_ww.append((has_coords, dist, -p_cnt, w.war_id, w, t_lbl, twx, twz))
        ranked_ww.sort(key=lambda r: (r[0], r[1], r[2], r[3]))
        world_war_nodes: list[WidgetNode] = []
        for _, _, _, _, w, t_lbl, twx, twz in ranked_ww:
            lbl = _format_world_war_label(w, t_lbl, twx, twz, ref_pos)
            world_war_nodes.append(
                WidgetNode(
                    widget_id=0x76000000 + (w.war_id & 0xFFFFFF),
                    name=f"world_war_item:{w.war_id}",
                    class_name="WorldWarEntry",
                    kind=WidgetKind.BUTTON,
                    label=lbl,
                    enabled=True,
                    visible=True,
                    interactive=True,
                    zone_key="world_wars",
                )
            )
        zones.append(make_zone("world_wars", f"Altre Guerre nel Mondo ({len(world_war_nodes)})", world_war_nodes))

    zones.append(make_zone("tactical_overview", "Riepilogo Partita", [_info_node(0x74000001, "tactical_overview_card", "tactical_overview", overview)]))

    return ScreenDialog(
        dialog_id=0x7000000,
        screen_key="tactical_war_panel",
        title="Centro Comando Guerre",
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=(overview,),
        raw_root_name="tactical_war_panel",
        summary_text=overview,
        active_shortcuts=(
            "Invio apre guerra o centra territorio",
            "Shift più Invio invia ordine o apre opzioni guerra estera",
            "Alt più Shift più B per bollettino rapido",
            "Alt più Shift più T per chiudere",
        ),
    )


def build_world_war_options_dialog(
    war: WarSnapshot,
    tactical: TacticalWorldSnapshot,
    atlas: MapAtlas | None = None,
) -> ScreenDialog:
    """Build quick options submenu for a foreign war (Shift+Enter on world_wars)."""
    t_lbl, _, _ = _resolve_war_target_label_and_coords(war, atlas)
    atk_name = (war.primary_attacker_name or "").strip()
    def_name = (war.primary_defender_name or "").strip()
    opts: list[WidgetNode] = []
    wid_base = 0x77000000 + ((war.war_id & 0xFFFF) << 4)
    if t_lbl:
        opts.append(
            WidgetNode(
                widget_id=wid_base + 1,
                name=f"world_war_opt:title:{t_lbl}",
                class_name="WorldWarOption",
                kind=WidgetKind.BUTTON,
                label=f"Centra territorio conteso: {t_lbl}",
                enabled=True,
                visible=True,
                interactive=True,
                zone_key="world_war_options",
            )
        )
    if atk_name:
        opts.append(
            WidgetNode(
                widget_id=wid_base + 2,
                name=f"world_war_opt:char:{atk_name}",
                class_name="WorldWarOption",
                kind=WidgetKind.BUTTON,
                label=f"Cerca attaccante: {atk_name} (apri scheda per Panoramica Guerra)",
                enabled=True,
                visible=True,
                interactive=True,
                zone_key="world_war_options",
            )
        )
    if def_name:
        opts.append(
            WidgetNode(
                widget_id=wid_base + 3,
                name=f"world_war_opt:char:{def_name}",
                class_name="WorldWarOption",
                kind=WidgetKind.BUTTON,
                label=f"Cerca difensore: {def_name} (apri scheda per Panoramica Guerra)",
                enabled=True,
                visible=True,
                interactive=True,
                zone_key="world_war_options",
            )
        )
    # Match active sieges/combats touching target title counties
    target_keys: set[str] = set(war.target_title_keys)
    if atlas is not None:
        for tk in war.target_title_keys:
            ent = atlas.get_title(tk)
            if isinstance(ent, dict):
                for ck in ent.get("c") or ():
                    if isinstance(ck, str):
                        target_keys.add(ck)
    extra_idx = 4
    seen_events: set[tuple[str, str]] = set()
    if target_keys:
        for s in tactical.sieges:
            if extra_idx >= 12:
                break
            if s.province_key in target_keys:
                plbl = resolve_province_label(s.province_key, s.province_id, atlas)
                if ("siege", plbl) in seen_events:
                    continue
                seen_events.add(("siege", plbl))
                opts.append(
                    WidgetNode(
                        widget_id=wid_base + extra_idx,
                        name=f"world_war_opt:title:{plbl}",
                        class_name="WorldWarOption",
                        kind=WidgetKind.BUTTON,
                        label=f"Centra assedio: {format_siege_entry(s, atlas)}",
                        enabled=True,
                        visible=True,
                        interactive=True,
                        zone_key="world_war_options",
                    )
                )
                extra_idx += 1
        for c in tactical.combats:
            if extra_idx >= 12:
                break
            if c.province_key in target_keys:
                plbl = resolve_province_label(c.province_key, c.province_id, atlas)
                if ("combat", plbl) in seen_events:
                    continue
                seen_events.add(("combat", plbl))
                opts.append(
                    WidgetNode(
                        widget_id=wid_base + extra_idx,
                        name=f"world_war_opt:title:{plbl}",
                        class_name="WorldWarOption",
                        kind=WidgetKind.BUTTON,
                        label=f"Centra battaglia: {format_combat_entry(c, atlas)}",
                        enabled=True,
                        visible=True,
                        interactive=True,
                        zone_key="world_war_options",
                    )
                )
                extra_idx += 1
    if not opts:
        opts.append(_info_node(wid_base, "world_war_opt_none", "world_war_options", "Nessuna azione disponibile per questa guerra."))
    title_txt = f"Opzioni guerra: {atk_name or 'Attaccante'} contro {def_name or 'Difensore'}"
    return ScreenDialog(
        dialog_id=wid_base,
        screen_key="world_war_options_menu",
        title=title_txt,
        is_modal=True,
        zones=(make_zone("world_war_options", "Opzioni Guerra Estera", opts),),
        narrative_texts=(title_txt,),
        raw_root_name="world_war_options_menu",
        summary_text=title_txt,
        active_shortcuts=("Invio esegue opzione", "Escape torna al Centro Comando Guerre"),
    )


def classify_war_overview_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dedicated semantic classifier for war_overview_window (Lotto W2)."""
    cid = container.container_id
    title = SCREEN_TITLES.get("war_overview_window") or "Panoramica Guerra"
    war_name = ""
    total_score = ""
    breakdown: dict[str, str] = {}
    atk_strength = ""
    def_strength = ""
    send_node: WidgetNode | None = None
    tab_items: list[WidgetNode] = []
    main_items: list[WidgetNode] = []
    participant_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    war_score_cat_vals: list[str] = []

    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        txt = _clean(n.label)
        if not txt:
            continue
        if ln == "ticking_warscore":
            breakdown["Obiettivi"] = txt
        elif ln in ("battles_warscore", "battles_warscore_capped"):
            if "Battaglie" not in breakdown:
                breakdown["Battaglie"] = txt
        elif ln == "occupation_warscore":
            breakdown["Occupazioni"] = txt
        elif "war_score_categories" in lp and _RE_SCORE_PCT.search(txt):
            war_score_cat_vals.append(txt)
        elif ln in ("war_score", "warscore") or (
            "/war_score_details/" in lp and _RE_SCORE_PCT.search(txt) and not total_score
        ):
            total_score = txt
        elif "/attackers_info_left/" in lp and any(ch.isdigit() for ch in txt) and not atk_strength:
            atk_strength = txt
        elif "/defenders_info_right/" in lp and any(ch.isdigit() for ch in txt) and not def_strength:
            def_strength = txt
        elif not war_name and ln in ("header_text", "title", "war_name") and txt.lower() != title.lower():
            war_name = txt
        elif not total_score and "/main_center_panel/" in lp and _RE_SCORE_PCT.match(txt):
            total_score = txt

    if "Prigionieri" not in breakdown and len(war_score_cat_vals) >= 4:
        breakdown["Prigionieri"] = war_score_cat_vals[3]

    if not war_name:
        war_name = label_by_name(raw_nodes, "header_text", "title") or title

    for n in enriched_nodes:
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        if ln == "send_button" and n.interactive:
            w = node_to_widget(n, "main")
            base_lbl = _clean(w.label) or "Invia offerta di pace"
            state_lbl = f"Disponibile: {base_lbl}" if w.enabled else f"Non ancora disponibile: {base_lbl}"
            send_node = replace(w, label=state_lbl, zone_key="main")
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        if _RE_GENERIC_OPTION.match(_clean(w.label)):
            continue
        if ln in _WINDOW_CLOSE_NAMES:
            action_items.append(replace(w, zone_key="window_actions"))
        elif w.kind == WidgetKind.EDIT or "filter" in ln or "search" in ln or "filter" in lp or "search" in lp:
            filter_items.append(replace(w, zone_key="search_and_filters"))
        elif w.kind == WidgetKind.TAB or ln in ("defeat_button", "white_peace_button", "victory_button") or "/tab_buttons/" in lp:
            tab_items.append(replace(w, zone_key="tabs"))
        elif (
            w.kind == WidgetKind.PORTRAIT
            or "coa_realm" in ln
            or ln in ("change_beneficiary", "clear_hostage_character", "position_portrait_tutorial_uses_this")
            or any(k in lp for k in ("/allies_list_left", "/allies_list_right", "/attackers_info_left", "/defenders_info_right", "/hostage_exchange"))
        ):
            participant_items.append(replace(w, zone_key="participants"))
        elif not w.interactive and ln in ("ticking_warscore", "battles_warscore", "battles_warscore_capped", "occupation_warscore"):
            continue
        else:
            main_items.append(replace(w, zone_key="main"))

    sum_parts: list[str] = [war_name]
    if total_score:
        sum_parts.append(f"punteggio {total_score}")
    for k in ("Obiettivi", "Battaglie", "Occupazioni", "Prigionieri"):
        if k in breakdown:
            sum_parts.append(f"{k}: {breakdown[k]}")
    if atk_strength and def_strength:
        sum_parts.append(f"Forze: {atk_strength} contro {def_strength}")
    summary_text = ". ".join(sum_parts)

    ordered_main: list[WidgetNode] = [_info_node(cid ^ 0x4B01, "military_war_summary_card", "main", summary_text)]
    if send_node is not None:
        ordered_main.append(send_node)
    main_items.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
    ordered_main.extend(main_items)

    zones: list[ScreenZone] = [make_zone("main", "Punteggio di Guerra e Offerte di Pace", ordered_main)]
    if tab_items:
        tab_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if participant_items:
        participant_items.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
        zones.append(make_zone("participants", "Partecipanti, Alleati e Ostaggi", participant_items))
    if filter_items:
        filter_items.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        action_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=cid,
        screen_key="war_overview_window",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_siege_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dedicated semantic classifier for siege_window (Lotto W2)."""
    cid = container.container_id
    title = SCREEN_TITLES.get("siege_window") or "Assedio"
    siege_name = label_by_name(raw_nodes, "title", "header_text") or title
    time_left = ""
    garrison = ""
    progress_txt = ""
    blocked_txt = ""

    for n in raw_nodes:
        if n.interactive:
            continue
        ln = (n.name or "").lower()
        txt = _clean(n.label)
        if ln == "time_left" and txt:
            time_left = txt
        elif ln == "defender_side" and txt:
            garrison = txt
        elif n.progress_val is not None and n.progress_max > n.progress_min and not progress_txt:
            pct = int(round(max(0.0, min(100.0, ((n.progress_val - n.progress_min) / (n.progress_max - n.progress_min)) * 100.0))))
            progress_txt = f"{pct}%"
        elif "blocked" in ln and txt:
            blocked_txt = txt

    header = siege_name if siege_name.lower().startswith("assedio") else f"Assedio: {siege_name}"
    sum_parts: list[str] = [header]
    if progress_txt:
        sum_parts.append(f"Progresso: {progress_txt}")
    if time_left:
        sum_parts.append(f"tempo residuo {time_left}")
    if garrison:
        sum_parts.append(f"guarnigione {garrison}")
    if blocked_txt:
        sum_parts.append(f"bloccato: {blocked_txt}")
    summary_text = ", ".join(sum_parts)

    main_items: list[WidgetNode] = [_info_node(cid ^ 0x4C01, "military_war_summary_card", "main", summary_text)]
    unit_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        ln = (w.name or "").lower()
        lp = (w.path or "").lower()
        if ln in _WINDOW_CLOSE_NAMES:
            action_items.append(replace(w, zone_key="window_actions"))
        elif (
            w.kind == WidgetKind.PORTRAIT
            or "coa_realm" in ln
            or ln in ("occupant_realm", "defending_realm")
            or any(k in lp for k in ("/siege_machine_box", "/holding_info", "/defender_side", "/attacker_side"))
        ):
            unit_items.append(replace(w, zone_key="commanders_and_units"))
        else:
            main_items.append(replace(w, zone_key="main"))

    zones: list[ScreenZone] = [make_zone("main", "Stato Assedio e Assalto", main_items)]
    if unit_items:
        zones.append(make_zone("commanders_and_units", "Guarnigione, Difensori e Assedio", unit_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=cid,
        screen_key="siege_window",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_combat_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dedicated semantic classifier for combat_window (Lotto W2)."""
    cid = container.container_id
    title = SCREEN_TITLES.get("combat_window") or "Battaglia"
    phase_txt = ""
    left_adv = ""
    right_adv = ""
    sides_txts: list[str] = []

    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        txt = _clean(n.label)
        if not txt:
            continue
        low = txt.lower()
        if any(k in low for k in ("inseguimento", "pursuit", "vittoria", "victory", "sconfitta", "defeat")) and not phase_txt:
            phase_txt = txt
        elif "/left_commander/" in lp and "/martial_value/" in lp and not left_adv:
            left_adv = txt
        elif "/right_commander/" in lp and "/martial_value/" in lp and not right_adv:
            right_adv = txt
        elif ln == "label" and any(k in low for k in ("attaccante", "difensore", "attacker", "defender")):
            sides_txts.append(txt)

    sum_parts: list[str] = [title]
    if phase_txt:
        sum_parts.append(phase_txt)
    if left_adv and right_adv:
        sum_parts.append(f"vantaggio comandanti {left_adv} contro {right_adv}")
    elif sides_txts:
        sum_parts.append(", ".join(sides_txts[:2]))
    summary_text = ", ".join(sum_parts)

    main_items: list[WidgetNode] = [_info_node(cid ^ 0x4D01, "military_war_summary_card", "main", summary_text)]
    unit_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        ln = (w.name or "").lower()
        lp = (w.path or "").lower()
        if ln in _WINDOW_CLOSE_NAMES:
            action_items.append(replace(w, zone_key="window_actions"))
        elif (
            w.kind == WidgetKind.PORTRAIT
            or "coa_realm" in ln
            or any(k in lp for k in ("/left_commander", "/right_commander", "/maa", "/knights", "/troop_counters"))
        ):
            unit_items.append(replace(w, zone_key="commanders_and_units"))
        else:
            main_items.append(replace(w, zone_key="main"))

    zones: list[ScreenZone] = [make_zone("main", "Stato e Fasi Battaglia", main_items)]
    if unit_items:
        zones.append(make_zone("commanders_and_units", "Comandanti, Cavalieri e Reggimenti", unit_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=cid,
        screen_key="combat_window",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def format_quick_war_bulletin(
    tactical: TacticalWorldSnapshot,
    hud_war_banners: tuple[WidgetNode, ...] = (),
    atlas: MapAtlas | None = None,
) -> str:
    """Format a compact one-sentence live war bulletin for multiplayer play (Alt+Shift+B)."""
    if not tactical.in_game:
        return tactical.error_reason or "Bollettino guerre disponibile solo in partita attiva."
    own_armies = sum(1 for a in tactical.armies if a.is_player)
    own_soldiers = sum(a.soldiers for a in tactical.armies if a.is_player)
    enemy_sieges = sum(1 for s in tactical.sieges if s.relation == "enemy_on_us")
    player_combats = sum(1 for c in tactical.combats if c.relation == "player")
    invaders = sum(1 for a in tactical.armies if a.relation in ("enemy", "raider") and a.in_player_realm)

    parts: list[str] = []
    if hud_war_banners:
        war_list = "; ".join(b.label for b in hud_war_banners[:4])
        parts.append(f"Guerre attive ({len(hud_war_banners)}): {war_list}")
    elif tactical.wars:
        roles = []
        for w in tactical.wars[:4]:
            r_txt = "attacco" if w.is_attacker else "difesa"
            tgts = ", ".join(resolve_province_label(tk, 0, atlas) for tk in w.target_title_keys[:1] if tk)
            roles.append(f"{r_txt} su {tgts}" if tgts else r_txt)
        parts.append(f"Guerre attive ({len(tactical.wars)}): {', '.join(roles)}")
    else:
        parts.append("Nessuna guerra attiva")

    emerg: list[str] = []
    if enemy_sieges > 0:
        emerg.append(f"{enemy_sieges} assedio subito" if enemy_sieges == 1 else f"{enemy_sieges} assedi subiti")
    if player_combats > 0:
        emerg.append(f"{player_combats} tua battaglia" if player_combats == 1 else f"{player_combats} tue battaglie")
    if invaders > 0:
        emerg.append(f"{invaders} nemico nei confini" if invaders == 1 else f"{invaders} nemici nei confini")
    if emerg:
        parts.append("Emergenze: " + ", ".join(emerg))

    if own_armies > 0:
        parts.append(f"Tue armate: {own_armies} ({own_soldiers} soldati)")
    return ". ".join(parts) + "."


def _short_army_feed_label(army: Any) -> str:
    if army.is_player or army.relation == "player":
        base = "Tua armata"
    elif army.relation == "enemy":
        base = f"Armata nemica di {army.owner_name}" if army.owner_name else "Armata nemica"
    elif army.relation == "ally":
        base = f"Armata alleata di {army.owner_name}" if army.owner_name else "Armata alleata"
    else:
        base = "Incursore ostile"
    if army.commander_name:
        return f"{base} (comandante {army.commander_name})"
    return base


class WarAlertMonitor:
    """Throttled, anti-spam 4-level real-time war alert and commentary monitor (S9/S9.2)."""

    def __init__(self, *, min_interval_ms: int = 2000, cooldown_ms: int = 15000, move_cooldown_ms: int = 8000) -> None:
        self._min_interval_ms = min_interval_ms
        self._cooldown_ms = cooldown_ms
        self._move_cooldown_ms = move_cooldown_ms
        self._initialized = False
        self._last_poll_ms = 0
        self._prev_enemy_siege_ids: set[int] = set()
        self._prev_player_sieges: dict[int, tuple[str, int]] = {}
        self._prev_player_combat_ids: set[int] = set()
        self._prev_invader_ids: set[int] = set()
        self._announced_banner_flags: set[str] = set()
        self._prev_armies: dict[int, tuple[int, int, bool, bool, bool, bool, int]] = {}
        self._prev_siege_state: dict[int, tuple[str, int, bool, str]] = {}
        self._prev_combat_state: dict[int, tuple[str, bool, int, int, str]] = {}
        self._prev_war_ticking: dict[int, int] = {}
        self._cooldown_by_key: dict[str, int] = {}

    def reset(self) -> None:
        self._initialized = False
        self._last_poll_ms = 0
        self._prev_enemy_siege_ids.clear()
        self._prev_player_sieges.clear()
        self._prev_player_combat_ids.clear()
        self._prev_invader_ids.clear()
        self._announced_banner_flags.clear()
        self._prev_armies.clear()
        self._prev_siege_state.clear()
        self._prev_combat_state.clear()
        self._prev_war_ticking.clear()
        self._cooldown_by_key.clear()

    def is_due(self, now_ms: int) -> bool:
        if not self._initialized:
            return True
        return (now_ms - self._last_poll_ms) >= self._min_interval_ms

    def _can_emit(self, key: str, now_ms: int, cooldown_ms: int | None = None) -> bool:
        cd = self._cooldown_ms if cooldown_ms is None else cooldown_ms
        prev = self._cooldown_by_key.get(key)
        if prev is not None and (now_ms - prev) < cd:
            return False
        self._cooldown_by_key[key] = now_ms
        return True

    def evaluate(
        self,
        tactical: TacticalWorldSnapshot,
        hud_war_banners: tuple[WidgetNode, ...],
        atlas: MapAtlas | None,
        now_ms: int,
        *,
        level: WarFeedLevel = WarFeedLevel.ESSENTIAL,
    ) -> list[str]:
        if not tactical.in_game or level == WarFeedLevel.OFF:
            self.reset()
            return []
        self._last_poll_ms = now_ms

        cur_enemy_sieges = {s.siege_id: s for s in tactical.sieges if s.relation == "enemy_on_us"}
        cur_player_sieges = {
            s.siege_id: (resolve_province_label(s.province_key, s.province_id, atlas), s.progress_pct)
            for s in tactical.sieges
            if s.relation == "player"
        }
        cur_player_combats = {c.combat_id: c for c in tactical.combats if c.relation == "player"}
        cur_invaders = {
            a.unit_id: a for a in tactical.armies if a.relation in ("enemy", "raider") and a.in_player_realm
        }
        cur_armies = {
            a.unit_id: (
                a.province_id,
                a.dest_province_id,
                a.is_retreating,
                a.is_gathering,
                a.is_embarked,
                a.is_raiding,
                a.supply_pct,
            )
            for a in tactical.armies
            if a.is_player or a.relation in ("player", "enemy", "ally", "raider")
        }
        cur_siege_state = {
            s.siege_id: (
                resolve_province_label(s.province_key, s.province_id, atlas),
                s.progress_pct,
                s.is_assaulting,
                s.relation,
            )
            for s in tactical.sieges
            if s.relation in ("player", "enemy_on_us", "ally")
        }
        cur_combat_state = {
            c.combat_id: (
                resolve_province_label(c.province_key, c.province_id, atlas),
                c.is_pursuit,
                c.attacker_men,
                c.defender_men,
                c.relation,
            )
            for c in tactical.combats
            if c.relation in ("player", "ally_or_war")
        }
        cur_war_ticking = {w.war_id: w.ticking_score_pct for w in tactical.wars}

        if not self._initialized:
            self._initialized = True
            self._prev_enemy_siege_ids = set(cur_enemy_sieges.keys())
            self._prev_player_sieges = dict(cur_player_sieges)
            self._prev_player_combat_ids = set(cur_player_combats.keys())
            self._prev_invader_ids = set(cur_invaders.keys())
            self._prev_armies = dict(cur_armies)
            self._prev_siege_state = dict(cur_siege_state)
            self._prev_combat_state = dict(cur_combat_state)
            self._prev_war_ticking = dict(cur_war_ticking)
            for b in hud_war_banners:
                sc = _parse_score_int(b.label)
                if b.selected or (sc is not None and sc >= 100):
                    self._announced_banner_flags.add(f"win:{b.widget_id}")
                if sc is not None:
                    for th in (-50, -80, -100):
                        if sc <= th:
                            self._announced_banner_flags.add(f"loss:{b.widget_id}:{th}")
            return []

        alerts: list[str] = []
        new_invader_uids: set[int] = set()

        # --- Level 1 (ESSENTIAL): critical alerts ---
        for b in hud_war_banners:
            sc = _parse_score_int(b.label)
            short_name = b.label.split(",", 2)[1].strip() if "," in b.label else b.label
            win_key = f"win:{b.widget_id}"
            if (b.selected or (sc is not None and sc >= 100)) and win_key not in self._announced_banner_flags:
                self._announced_banner_flags.add(win_key)
                if self._can_emit(win_key, now_ms):
                    alerts.append(f"Puoi imporre le richieste nella guerra {short_name}.")
            if sc is not None:
                for th in (-100, -80, -50):
                    loss_key = f"loss:{b.widget_id}:{th}"
                    if sc <= th and loss_key not in self._announced_banner_flags:
                        self._announced_banner_flags.add(loss_key)
                        if self._can_emit(loss_key, now_ms):
                            alerts.append(f"Attenzione guerra {short_name}: punteggio sceso a {sc}%.")
                        break

        for sid, s in cur_enemy_sieges.items():
            if sid not in self._prev_enemy_siege_ids and self._can_emit(f"esiege:{sid}", now_ms):
                pname = resolve_province_label(s.province_key, s.province_id, atlas)
                alerts.append(f"Allarme: assedio nemico su {pname}.")

        for uid, a in cur_invaders.items():
            if uid not in self._prev_invader_ids and self._can_emit(f"inv:{uid}", now_ms):
                new_invader_uids.add(uid)
                pname = resolve_province_label(a.province_key, a.province_id, atlas)
                alerts.append(f"Allarme: armata nemica di {a.soldiers} soldati entrata a {pname}.")

        for cid, c in cur_player_combats.items():
            if cid not in self._prev_player_combat_ids and self._can_emit(f"cmb:{cid}", now_ms):
                pname = resolve_province_label(c.province_key, c.province_id, atlas)
                alerts.append(f"Battaglia iniziata a {pname}: {c.attacker_men} contro {c.defender_men} soldati.")

        for sid, (pname, prev_pct) in self._prev_player_sieges.items():
            if sid not in cur_player_sieges and prev_pct >= 60 and self._can_emit(f"psiege_done:{sid}", now_ms):
                alerts.append(f"Assedio concluso a {pname}.")

        # --- Level 2 (EXTENDED): movements, siege thresholds, battle phases ---
        if level >= WarFeedLevel.EXTENDED:
            for sid, (pname, cur_pct, cur_ass, _srel) in cur_siege_state.items():
                prev_st = self._prev_siege_state.get(sid)
                if prev_st is None:
                    continue
                _, prev_pct, prev_ass, _ = prev_st
                if not prev_ass and cur_ass and self._can_emit(f"sass:{sid}", now_ms, self._move_cooldown_ms):
                    alerts.append(f"Assalto iniziato a {pname}.")
                for th in (80, 50):
                    if prev_pct < th <= cur_pct and self._can_emit(f"spct:{sid}:{th}", now_ms, self._move_cooldown_ms):
                        alerts.append(f"Assedio a {pname} al {th} percento.")
                        break

            for cid, (pname, cur_pur, _atk, _def, _crel) in cur_combat_state.items():
                prev_ct = self._prev_combat_state.get(cid)
                if prev_ct is not None and not prev_ct[1] and cur_pur:
                    if self._can_emit(f"cpur:{cid}", now_ms, self._move_cooldown_ms):
                        alerts.append(f"Battaglia a {pname} entrata in fase inseguimento.")

            for cid, (pname, _pp, _atk, _def, _crel) in self._prev_combat_state.items():
                if cid not in cur_combat_state and self._can_emit(f"cend:{cid}", now_ms, self._move_cooldown_ms):
                    alerts.append(f"Battaglia conclusa a {pname}.")

            allowed_rels = ("player", "enemy", "ally") if level >= WarFeedLevel.DETAILED else ("player", "enemy")
            for a in tactical.armies:
                rel = "player" if a.is_player else a.relation
                if rel not in allowed_rels:
                    continue
                prev_a = self._prev_armies.get(a.unit_id)
                if prev_a is None:
                    continue
                p_prov, p_dst, p_ret, _p_gath, p_emb, _p_raid, p_sup = prev_a
                who = _short_army_feed_label(a)
                if a.dest_province_id > 0 and a.dest_province_id != p_dst:
                    if self._can_emit(f"dst:{a.unit_id}:{a.dest_province_id}", now_ms, self._move_cooldown_ms):
                        dst_name = resolve_province_label(a.dest_province_key, a.dest_province_id, atlas)
                        alerts.append(f"{who} diretta a {dst_name}.")
                elif a.province_id > 0 and a.province_id != p_prov and a.unit_id not in new_invader_uids:
                    if self._can_emit(f"arr:{a.unit_id}:{a.province_id}", now_ms, self._move_cooldown_ms):
                        loc_name = resolve_province_label(a.province_key, a.province_id, atlas)
                        alerts.append(f"{who} arrivata a {loc_name}.")

                # --- Level 3 (DETAILED): retreats, embark/disembark, low supply ---
                if level >= WarFeedLevel.DETAILED:
                    loc_name = resolve_province_label(a.province_key, a.province_id, atlas)
                    if not p_ret and a.is_retreating and self._can_emit(f"ret:{a.unit_id}", now_ms, self._move_cooldown_ms):
                        alerts.append(f"{who} in ritirata da {loc_name}.")
                    if p_emb != a.is_embarked and self._can_emit(f"emb:{a.unit_id}", now_ms, self._move_cooldown_ms):
                        verb = "imbarcata" if a.is_embarked else "sbarcata"
                        alerts.append(f"{who} {verb} a {loc_name}.")
                    if p_sup >= 50 and a.supply_pct < 50 and self._can_emit(f"sup:{a.unit_id}", now_ms):
                        alerts.append(f"{who}, rifornimenti bassi ({a.supply_pct}).")

        if level >= WarFeedLevel.DETAILED:
            for w in tactical.wars:
                prev_tick = self._prev_war_ticking.get(w.war_id)
                if prev_tick is not None and abs(w.ticking_score_pct - prev_tick) >= 10:
                    tick_txt = _format_ticking_score_it(w.ticking_score_pct)
                    if tick_txt and self._can_emit(f"wtick:{w.war_id}", now_ms):
                        t_lbl, _, _ = _resolve_war_target_label_and_coords(w, atlas)
                        head = f"Guerra su {t_lbl}" if t_lbl else "Guerra"
                        alerts.append(f"{head}: {tick_txt}.")

        self._prev_enemy_siege_ids = set(cur_enemy_sieges.keys())
        self._prev_player_sieges = dict(cur_player_sieges)
        self._prev_player_combat_ids = set(cur_player_combats.keys())
        self._prev_invader_ids = set(cur_invaders.keys())
        self._prev_armies = dict(cur_armies)
        self._prev_siege_state = dict(cur_siege_state)
        self._prev_combat_state = dict(cur_combat_state)
        self._prev_war_ticking = dict(cur_war_ticking)
        return alerts[:2]


def _get_hud_war_context(ctrl: Any) -> tuple[tuple[WidgetNode, ...], tuple[WidgetNode, ...]]:
    raw_getter = getattr(ctrl._provider, "last_raw_containers", None)
    if not callable(raw_getter):
        return (), ()
    try:
        raw_cs = tuple(raw_getter())
    except Exception:
        return (), ()
    return extract_hud_war_banners_and_actions(raw_cs)


def announce_war_bulletin(ctrl: Any) -> bool:
    if ctrl._world_reader is None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Lettore mondo tattico non disponibile.", allow_duplicate=True)
        return True
    tac_fn = getattr(ctrl._world_reader, "read_tactical_world", None)
    if not callable(tac_fn):
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Bollettino guerre non supportato da questo lettore.", allow_duplicate=True)
        return True
    tactical = tac_fn()
    banners, _ = _get_hud_war_context(ctrl)
    msg = format_quick_war_bulletin(tactical, banners, getattr(ctrl, "_map_atlas", None))
    ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
    return True


_WAR_CRITICAL_MARKERS: tuple[str, ...] = (
    "emergenza",
    "nuova guerra",
    "sotto assedio",
    "assedio nemico",
    "battaglia iniziata",
    "sotto razzia",
)


def _record_diag(ctrl: Any, kind: str, detail: str) -> None:
    diag = getattr(ctrl, "_diagnostics", None)
    rec = getattr(diag, "record_event", None)
    if callable(rec):
        rec(kind, detail)


def _classify_war_feed_priority(msg: str) -> SpeechPriority:
    low = (msg or "").lower()
    if any(k in low for k in _WAR_CRITICAL_MARKERS):
        return SpeechPriority.CRITICAL
    return SpeechPriority.FEED


def toggle_war_alerts(ctrl: Any) -> bool:
    cur = getattr(ctrl, "_war_feed_level", None)
    if not isinstance(cur, WarFeedLevel):
        cur = WarFeedLevel.ESSENTIAL if getattr(ctrl, "_war_alerts_enabled", True) else WarFeedLevel.OFF
    nxt = next_war_feed_level(cur)
    ctrl._war_feed_level = nxt
    ctrl._war_alert_monitor.reset()
    _record_diag(ctrl, "war_feed_level", f"Livello telecronaca guerra: {WAR_FEED_LEVEL_LABELS[nxt]}")
    ctrl._speech.speak_interrupt(_WAR_FEED_ANNOUNCE[nxt], allow_duplicate=True)
    cb = getattr(ctrl, "_on_setting_changed", None)
    if callable(cb):
        try:
            key = {
                WarFeedLevel.ESSENTIAL: "essential",
                WarFeedLevel.EXTENDED: "extended",
                WarFeedLevel.DETAILED: "detailed",
                WarFeedLevel.OFF: "off",
            }.get(nxt, "essential")
            cb("war_feed_level", key)
        except Exception:
            pass
    return True


def handle_world_war_item_action(ctrl: Any, item: WidgetNode, right_click: bool) -> bool:
    """Handle Enter (center target) or Shift+Enter (options menu) on a world_wars item."""
    tac = getattr(ctrl, "_tactical_cache", None)
    if tac is None:
        ctrl._speech.play_error()
        return True
    try:
        war_id = int(item.name.split(":", 1)[1])
    except (IndexError, ValueError):
        ctrl._speech.play_error()
        return True
    war = next((w for w in tac.world_wars if w.war_id == war_id), None)
    if war is None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Guerra non più attiva. Riapri il Centro Comando Guerre.", allow_duplicate=True)
        return True
    atlas = getattr(ctrl, "_map_atlas", None)
    if right_click:
        menu = build_world_war_options_dialog(war, tac, atlas)
        ctrl._world_war_menu = menu
        ctrl._set_cursor(menu.screen_key, 0, 0)
        ctrl._active_screen_key = menu.screen_key
        _record_diag(ctrl, "world_war_action", f"menu war_id={war.war_id}")
        ctrl._speech.play_activate()
        first_lbl = menu.zones[0].items[0].label if menu.zones and menu.zones[0].items else ""
        ctrl._speech.speak_interrupt(f"{menu.title}. {first_lbl}", allow_duplicate=True)
        return True
    t_lbl, _, _ = _resolve_war_target_label_and_coords(war, atlas)
    if t_lbl:
        ctrl._world_war_menu = None
        ctrl._tactical_war_mode = False
        ctrl._tactical_cache = None
        ctrl._active_screen_key = ""
        _record_diag(ctrl, "world_war_action", f"find_title war_id={war.war_id}: {t_lbl}")
        ctrl._speech.play_activate()
        ctrl._speech.speak_interrupt(f"Apro Trova Titolo per centrare su {t_lbl}", allow_duplicate=True)
        if ctrl._executor.open_find_title(t_lbl):
            from . import character_realm_flow as _crf
            _crf.arm_find_title_prefill(ctrl, t_lbl)
        return True
    atk_name = (war.primary_attacker_name or "").strip()
    if atk_name and hasattr(ctrl._executor, "open_find_character"):
        ctrl._world_war_menu = None
        ctrl._tactical_war_mode = False
        ctrl._tactical_cache = None
        ctrl._active_screen_key = ""
        _record_diag(ctrl, "world_war_action", f"find_char war_id={war.war_id}: {atk_name}")
        ctrl._speech.play_activate()
        ctrl._speech.speak_interrupt(
            f"Apro Trova Personaggio per {atk_name}. Seleziona il risultato per aprire la scheda e la zona Guerre.",
            allow_duplicate=True,
        )
        ctrl._executor.open_find_character(atk_name)
        return True
    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt("Nessun territorio o personaggio disponibile da centrare.", allow_duplicate=True)
    return True


def handle_world_war_option_activate(ctrl: Any, item: WidgetNode) -> bool:
    """Execute one option selected from world_war_options_menu."""
    if not item.name.startswith("world_war_opt:"):
        ctrl._speech.play_error()
        return True
    parts = item.name.split(":", 2)
    if len(parts) < 3 or not parts[2].strip():
        ctrl._speech.play_error()
        return True
    kind, query = parts[1], parts[2].strip()
    ctrl._world_war_menu = None
    ctrl._tactical_war_mode = False
    ctrl._tactical_cache = None
    ctrl._active_screen_key = ""
    _record_diag(ctrl, "world_war_action", f"option {kind}: {query}")
    ctrl._speech.play_activate()
    if kind == "title":
        ctrl._speech.speak_interrupt(f"Apro Trova Titolo per centrare su {query}", allow_duplicate=True)
        if ctrl._executor.open_find_title(query):
            from . import character_realm_flow as _crf
            _crf.arm_find_title_prefill(ctrl, query)
        return True
    if kind == "char":
        ctrl._speech.speak_interrupt(
            f"Apro Trova Personaggio per {query}. Seleziona il risultato per aprire la scheda e raggiungere Panoramica Guerra.",
            allow_duplicate=True,
        )
        find_char = getattr(ctrl._executor, "open_find_character", None)
        if callable(find_char):
            find_char(query)
        else:
            ctrl._speech.play_error()
            ctrl._speech.speak_interrupt("Ricerca personaggio non disponibile.", allow_duplicate=True)
        return True
    ctrl._speech.play_error()
    return True


def _is_on_main_map_for_war_feed(ctrl: Any, snap: Any) -> bool:
    if (
        getattr(ctrl, "_tactical_war_mode", False)
        or getattr(ctrl, "_feed_mode", False)
        or getattr(ctrl, "_map_radar_mode", False)
        or getattr(ctrl, "_hud_mode", False)
        or getattr(ctrl, "_world_war_menu", None) is not None
        or getattr(ctrl, "_editing_mode", False)
    ):
        return False
    help_sess = getattr(ctrl, "_help_session", None)
    if help_sess is not None and getattr(help_sess, "is_open", False):
        return False
    screens = getattr(snap, "screens", ()) or ()
    for s in screens:
        if getattr(s, "screen_key", "") not in ("", "hud_panel"):
            return False
    return True


def poll_war_alerts(ctrl: Any, snap: Any, now_ms: int) -> None:
    level = getattr(ctrl, "_war_feed_level", None)
    if not isinstance(level, WarFeedLevel):
        level = WarFeedLevel.ESSENTIAL if getattr(ctrl, "_war_alerts_enabled", True) else WarFeedLevel.OFF
    if level == WarFeedLevel.OFF or ctrl._world_reader is None:
        return
    mon = getattr(ctrl, "_war_alert_monitor", None)
    if mon is None or not mon.is_due(now_ms):
        return
    banners, _ = _get_hud_war_context(ctrl)
    if not banners:
        mon.reset()
        return
    tac_fn = getattr(ctrl._world_reader, "read_tactical_world", None)
    if not callable(tac_fn):
        return
    try:
        tactical = tac_fn(only_player_relevant=True)
    except TypeError:
        try:
            tactical = tac_fn()
        except Exception:
            return
    except Exception:
        return
    if tactical is None or not tactical.in_game:
        mon.reset()
        return
    effective_level = level if _is_on_main_map_for_war_feed(ctrl, snap) else WarFeedLevel.ESSENTIAL
    msgs = mon.evaluate(tactical, banners, getattr(ctrl, "_map_atlas", None), now_ms, level=effective_level)
    hist = getattr(ctrl, "_notification_history", None)
    rec_hist = getattr(hist, "record", None)
    for m in msgs:
        prio = _classify_war_feed_priority(m)
        if callable(rec_hist):
            rec_hist(m, source="war_feed", priority=prio, category_key="war")
        _record_diag(ctrl, "war_feed", f"war[{prio.name}]: {m}")
        ctrl._speech.speak_queue(m, allow_duplicate=True)
