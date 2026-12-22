# -*- coding: UTF-8 -*-
"""Pure-Python tactical world/province formatting for live camera announcements."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

from .map_atlas import MapAtlas

_INVALID_HANDLE = 0xFFFFFFFF
_WATER_OR_UNOWNED_PREFIXES: tuple[str, ...] = ("sea_", "ocean_", "lake_", "river_")
_TIER_NAMES_IT: dict[int, str] = {
    0: "Baronia",
    1: "Contea",
    2: "Ducato",
    3: "Regno",
    4: "Impero",
}
_MONTH_NAMES_IT: tuple[str, ...] = (
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
)
_MONTH_DAYS: tuple[int, ...] = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_JOMINI_HOURS_PER_YEAR = 8760
_JOMINI_EPOCH_OFFSET_HOURS = 5000 * _JOMINI_HOURS_PER_YEAR


@dataclass(frozen=True)
class WorldCameraSnapshot:
    """Immutable live camera and center-map province state from ck3.exe RAM."""

    in_game: bool = False
    cam_x: float = 0.0
    cam_y: float = 0.0
    cam_z: float = 0.0
    zoom_dist: float = 0.0
    zoom_step: int = -1
    province_id: int = 0
    province_key: str = ""
    title_id: int = 0
    title_tier: int = -1
    holder_id: int = 0
    is_player_owned: bool = False
    is_vassal_realm: bool = False
    fort_level: int = 0
    under_siege: bool = False
    error_reason: str = ""
    cur_cam_x: float = 0.0
    cur_cam_y: float = 0.0
    cur_cam_z: float = 0.0
    cur_zoom_dist: float = 0.0
    is_camera_moving: bool = False
    date_text: str = ""
    is_paused: bool = False
    game_speed: int = 0
    selected_army_name: str = ""
    selected_army_soldiers: int = 0
    local_armies_summary: str = ""
    siege_progress_pct: int = -1
    siege_assaulting: bool = False
    local_battle_summary: str = ""


@dataclass(frozen=True)
class ArmySnapshot:
    """Immutable tactical snapshot of a land army from ck3.exe RAM."""

    unit_id: int
    army_id: int
    name: str
    soldiers: int
    owner_id: int
    is_player: bool
    is_selected: bool
    province_id: int
    province_key: str
    world_x: float = 0.0
    world_z: float = 0.0
    dest_province_id: int = 0
    dest_province_key: str = ""
    move_progress_pct: int = 0
    supply_pct: int = 100
    is_retreating: bool = False
    is_gathering: bool = False
    is_raiding: bool = False
    is_embarked: bool = False
    relation: str = "unknown"
    in_player_realm: bool = False
    owner_name: str = ""
    commander_name: str = ""


@dataclass(frozen=True)
class WarSnapshot:
    """Immutable snapshot of an active war from ck3.exe RAM."""

    war_id: int
    is_attacker: bool
    is_leader: bool
    primary_attacker_id: int = 0
    primary_defender_id: int = 0
    attacker_ids: tuple[int, ...] = ()
    defender_ids: tuple[int, ...] = ()
    target_title_keys: tuple[str, ...] = ()
    war_score_hint: int | None = None
    primary_attacker_name: str = ""
    primary_defender_name: str = ""
    attacker_count: int = 0
    defender_count: int = 0
    is_player_war: bool = False
    ticking_score_pct: int = 0
    target_world_x: float = 0.0
    target_world_z: float = 0.0


@dataclass(frozen=True)
class SiegeSnapshot:
    """Immutable tactical snapshot of an active siege."""

    siege_id: int
    province_id: int
    province_key: str
    world_x: float = 0.0
    world_z: float = 0.0
    progress_pct: int = 0
    is_assaulting: bool = False
    relation: str = "unknown"
    in_player_realm: bool = False


@dataclass(frozen=True)
class CombatSnapshot:
    """Immutable tactical snapshot of an active land battle."""

    combat_id: int
    province_id: int
    province_key: str
    world_x: float = 0.0
    world_z: float = 0.0
    attacker_men: int = 0
    defender_men: int = 0
    is_pursuit: bool = False
    relation: str = "unknown"
    in_player_realm: bool = False


@dataclass(frozen=True)
class TacticalWorldSnapshot:
    """Aggregated read-only tactical world snapshot (armies, sieges, battles, wars, clock, VP matrix)."""

    in_game: bool = False
    date_text: str = ""
    is_paused: bool = False
    game_speed: int = 0
    player_char_id: int = 0
    selected_unit_id: int = 0
    vp_matrix: tuple[float, ...] = ()
    armies: tuple[ArmySnapshot, ...] = ()
    sieges: tuple[SiegeSnapshot, ...] = ()
    combats: tuple[CombatSnapshot, ...] = ()
    wars: tuple[WarSnapshot, ...] = ()
    world_wars: tuple[WarSnapshot, ...] = ()
    player_capital_x: float = 0.0
    player_capital_z: float = 0.0
    error_reason: str = ""


def decode_jomini_date(raw_hours: int, cached_year: int = -1) -> tuple[int, int, int]:
    """Decode Clausewitz CJominiDate raw hours into (year, month 1..12, day 1..31)."""
    if raw_hours < 0 or raw_hours > 200_000_000:
        return (0, 0, 0)
    year = int(cached_year) if cached_year > 0 else ((raw_hours - _JOMINI_EPOCH_OFFSET_HOURS) // _JOMINI_HOURS_PER_YEAR)
    if year <= 0 or year > 9999:
        return (0, 0, 0)
    day_of_year = (raw_hours % _JOMINI_HOURS_PER_YEAR) // 24
    rem = day_of_year
    for m_idx, m_len in enumerate(_MONTH_DAYS, 1):
        if rem < m_len:
            return (year, m_idx, rem + 1)
        rem -= m_len
    return (year, 12, 31)


def format_jomini_date_it(year: int, month: int, day: int) -> str:
    """Format decoded (year, month, day) in natural Italian for NVDA speech."""
    if year <= 0 or not (1 <= month <= 12) or not (1 <= day <= 31):
        return ""
    return f"{day} {_MONTH_NAMES_IT[month - 1]} {year}"


def format_game_clock_status(date_text: str, is_paused: bool, game_speed: int) -> str:
    """Format compact Italian game clock and speed status."""
    parts: list[str] = []
    if date_text:
        parts.append(date_text)
    if is_paused:
        parts.append("in pausa")
    elif 1 <= game_speed <= 5:
        parts.append(f"velocità {game_speed}")
    return ", ".join(parts)


def project_world_to_screen(
    vp_matrix: tuple[float, ...],
    wx: float,
    wy: float,
    wz: float,
    vp_w: int,
    vp_h: int,
) -> tuple[float, float] | None:
    """Project 3D map coordinates via row-vector 4x4 ViewProjection matrix to client pixels."""
    if len(vp_matrix) != 16 or vp_w <= 0 or vp_h <= 0:
        return None
    if not (math.isfinite(wx) and math.isfinite(wy) and math.isfinite(wz)):
        return None
    for val in vp_matrix:
        if not math.isfinite(val):
            return None
    cx = wx * vp_matrix[0] + wy * vp_matrix[4] + wz * vp_matrix[8] + vp_matrix[12]
    cy = wx * vp_matrix[1] + wy * vp_matrix[5] + wz * vp_matrix[9] + vp_matrix[13]
    cw = wx * vp_matrix[3] + wy * vp_matrix[7] + wz * vp_matrix[11] + vp_matrix[15]
    if not (math.isfinite(cx) and math.isfinite(cy) and math.isfinite(cw)) or cw <= 0.001:
        return None
    nx = cx / cw
    ny = cy / cw
    sx = (nx + 1.0) * 0.5 * float(vp_w)
    sy = (1.0 - ny) * 0.5 * float(vp_h)
    if not (0.0 <= sx < float(vp_w) and 0.0 <= sy < float(vp_h)):
        return None
    return (sx, sy)


def _humanize_province_key(key: str) -> str:
    low = (key or "").strip()
    if not low:
        return ""
    for pref in ("b_", "c_", "d_", "k_", "e_", "sea_", "ocean_", "lake_", "river_"):
        if low.lower().startswith(pref):
            low = low[len(pref) :]
            break
    low = re.sub(r"[_\-]+", " ", low).strip()
    return low.title() if low else ""


def is_unowned_or_water_province(state: WorldCameraSnapshot) -> bool:
    """Return True for sea zones, lakes, or impassable terrain without a LandedTitle."""
    low_key = (state.province_key or "").strip().lower()
    if low_key.startswith(_WATER_OR_UNOWNED_PREFIXES):
        return True
    if state.province_id <= 0:
        return True
    if state.title_id == 0 or state.title_id == _INVALID_HANDLE:
        return True
    return False


def _resolve_atlas_context(state: WorldCameraSnapshot, atlas: MapAtlas | None) -> tuple[str, str]:
    """Return (primary_name, parent_context) using province_key and county coordinate fallback."""
    fallback_name = _humanize_province_key(state.province_key)
    if atlas is None:
        return fallback_name, ""

    best_name = fallback_name
    ctx_parts: list[str] = []
    if fallback_name:
        hits = atlas.search_by_name(fallback_name, limit=5)
        allowed_types = {"b", "c"} if state.title_tier == 0 else {"b", "c", "d", "k", "e"}
        exact = [
            tid
            for tid in hits
            if (atlas.get_title(tid) or {}).get("n", "").strip().lower() == fallback_name.lower()
            and str((atlas.get_title(tid) or {}).get("t") or "") in allowed_types
        ]
        chosen_tid = exact[0] if exact else ""
        if chosen_tid:
            tinfo = atlas.get_title(chosen_tid) or {}
            best_name = str(tinfo.get("n") or fallback_name)
            p_tid = atlas.parent_of(chosen_tid)
            if p_tid:
                pinfo = atlas.get_title(p_tid) or {}
                if pinfo.get("n"):
                    ctx_parts.append(str(pinfo["n"]))
                gp_tid = atlas.parent_of(p_tid)
                if gp_tid:
                    gpinfo = atlas.get_title(gp_tid) or {}
                    if gpinfo.get("n"):
                        ctx_parts.append(str(gpinfo["n"]))
            return best_name, ", ".join(ctx_parts)

    nearest = atlas.nearest_county(state.cam_x, state.cam_z)
    if nearest is not None:
        c_tid, cinfo, dist = nearest
        c_name = str(cinfo.get("n") or _humanize_province_key(c_tid))
        if dist <= 180.0:
            if not best_name:
                best_name = c_name
            elif best_name.lower() != c_name.lower():
                ctx_parts.append(f"contea di {c_name}")
            p_tid = atlas.parent_of(c_tid)
            if p_tid:
                pinfo = atlas.get_title(p_tid) or {}
                if pinfo.get("n"):
                    ctx_parts.append(str(pinfo["n"]))
    return best_name, ", ".join(ctx_parts)


def short_province_target_name(state: WorldCameraSnapshot, atlas: MapAtlas | None = None) -> str:
    """Return short readable province name for map-center order announcements."""
    if not state.in_game or state.province_id <= 0:
        return ""
    if is_unowned_or_water_province(state):
        return _humanize_province_key(state.province_key) or "zona marittima"
    name, _ctx = _resolve_atlas_context(state, atlas)
    return name or _humanize_province_key(state.province_key)


def format_camera_province_announcement(
    state: WorldCameraSnapshot,
    atlas: MapAtlas | None = None,
) -> str:
    """Format full Italian NVDA readout for live camera province under viewport center."""
    if not state.in_game:
        return state.error_reason or "Mappa tattica disponibile solo in partita attiva."

    if is_unowned_or_water_province(state):
        w_name = _humanize_province_key(state.province_key) or f"provincia {state.province_id}"
        zoom_txt = f", zoom {state.zoom_step}" if state.zoom_step >= 0 else ""
        return f"Zona marittima o territorio non posseduto: {w_name}{zoom_txt}."

    name, ctx = _resolve_atlas_context(state, atlas)
    title_label = name or f"provincia {state.province_id}"
    tier_lbl = _TIER_NAMES_IT.get(state.title_tier, "")
    head = f"{title_label} ({tier_lbl})" if tier_lbl else title_label
    parts: list[str] = [head]
    if ctx:
        parts.append(ctx)

    if state.is_player_owned:
        parts.append("tuo territorio")
    elif state.is_vassal_realm:
        parts.append("tuo vassallo")
    else:
        parts.append("territorio altrui")

    if state.fort_level > 0:
        parts.append(f"fortezza livello {state.fort_level}")
    if state.under_siege:
        if state.siege_progress_pct >= 0:
            assault_txt = ", assalto in corso" if state.siege_assaulting else ""
            parts.append(f"sotto assedio al {state.siege_progress_pct} percento{assault_txt}")
        else:
            parts.append("sotto assedio")
    if state.local_battle_summary:
        parts.append(state.local_battle_summary)
    if state.local_armies_summary:
        parts.append(state.local_armies_summary)
    if state.selected_army_name:
        sel_txt = (
            f"armata selezionata: {state.selected_army_name} ({state.selected_army_soldiers} soldati)"
            if state.selected_army_soldiers > 0
            else f"armata selezionata: {state.selected_army_name}"
        )
        parts.append(sel_txt)
    clock_txt = format_game_clock_status(state.date_text, state.is_paused, state.game_speed)
    if clock_txt:
        parts.append(clock_txt)
    if state.zoom_step >= 0:
        parts.append(f"zoom {state.zoom_step}")
    return ", ".join(parts) + "."


def resolve_province_label(province_key: str, province_id: int = 0, atlas: MapAtlas | None = None) -> str:
    """Resolve readable Italian/title label from a CK3 province key and optional MapAtlas."""
    base_name = _humanize_province_key(province_key)
    if atlas is not None and base_name:
        hits = atlas.search_by_name(base_name, limit=5)
        for tid in hits:
            info = atlas.get_title(tid) or {}
            if str(info.get("n") or "").strip().lower() == base_name.lower():
                return str(info.get("n"))
    if base_name:
        return base_name
    if province_id > 0:
        return f"provincia {province_id}"
    return "posizione sconosciuta"


def cardinal_direction_and_distance_it(
    from_x: float,
    from_z: float,
    to_x: float,
    to_z: float,
) -> str:
    """Format Italian 8-wind direction and coarse distance tier on CK3 world map (+Z=Nord, +X=Est)."""
    if not all(math.isfinite(v) for v in (from_x, from_z, to_x, to_z)):
        return ""
    dx = to_x - from_x
    dz = to_z - from_z
    dist = math.hypot(dx, dz)
    if dist < 25.0:
        return "stessa zona"
    # Angle where 0 = Est (+X), 90 = Nord (+Z)
    angle = math.degrees(math.atan2(dz, dx))
    if angle < 0.0:
        angle += 360.0
    dirs = ("Est", "Nord-Est", "Nord", "Nord-Ovest", "Ovest", "Sud-Ovest", "Sud", "Sud-Est")
    idx = int(((angle + 22.5) % 360.0) // 45.0)
    direction = dirs[idx]
    if dist < 140.0:
        band = "molto vicino"
    elif dist < 350.0:
        band = "vicino"
    elif dist < 800.0:
        band = "media distanza"
    else:
        band = "lontano"
    return f"a {direction}, {band}"


def format_army_entry(
    army: ArmySnapshot,
    atlas: MapAtlas | None = None,
    ref_pos: tuple[float, float] | None = None,
    *,
    display_index: int | None = None,
    activity_tag: str = "",
) -> str:
    """Format linear Italian summary of one ArmySnapshot for tactical list and NVDA speech."""
    parts: list[str] = []
    idx_suffix = f" {display_index}" if display_index is not None else ""
    if army.is_player or army.relation == "player":
        owner_tag = f"Tua armata{idx_suffix}"
    elif army.relation == "enemy":
        owner_tag = f"Armata nemica{idx_suffix}"
    elif army.relation == "ally":
        owner_tag = f"Armata alleata{idx_suffix}"
    elif army.relation == "raider":
        owner_tag = f"Incursore ostile{idx_suffix}"
    else:
        owner_tag = f"Armata{idx_suffix}"
    sel_tag = ", selezionata" if army.is_selected else ""
    owner_suffix = f" di {army.owner_name}" if army.owner_name and not army.is_player else ""
    raw_name = (army.name or "").strip()
    is_generic_name = not raw_name or raw_name.lower() == "armata" or bool(re.match(r"^armata\s+\d+$", raw_name.lower()))
    if display_index is not None and is_generic_name:
        parts.append(f"{owner_tag}{owner_suffix}{sel_tag}")
    else:
        alt_owner = f" ({army.owner_name})" if army.owner_name and not army.is_player else ""
        parts.append(f"{owner_tag}: {raw_name}{alt_owner}{sel_tag}")
    if army.commander_name:
        parts.append(f"comandante {army.commander_name}")
    parts.append(f"{army.soldiers} soldati")
    loc_name = resolve_province_label(army.province_key, army.province_id, atlas)
    if activity_tag:
        parts.append(activity_tag)
    else:
        parts.append(f"a {loc_name}")
    if army.in_player_realm and not army.is_player:
        parts.append("nel tuo territorio")
    if army.dest_province_id > 0 and army.dest_province_id != army.province_id:
        dst_name = resolve_province_label(army.dest_province_key, army.dest_province_id, atlas)
        if army.move_progress_pct > 0:
            parts.append(f"in marcia verso {dst_name} ({army.move_progress_pct} percento)")
        else:
            parts.append(f"diretta a {dst_name}")
    if army.is_retreating:
        parts.append("in ritirata")
    elif army.is_gathering:
        parts.append("in raduno")
    if army.is_raiding:
        parts.append("in razzia")
    if army.is_embarked:
        parts.append("imbarcata")
    if army.supply_pct < 100:
        parts.append(f"rifornimenti {army.supply_pct}")
    if ref_pos is not None and not army.is_player and (army.world_x != 0.0 or army.world_z != 0.0):
        rel_dir = cardinal_direction_and_distance_it(ref_pos[0], ref_pos[1], army.world_x, army.world_z)
        if rel_dir:
            parts.append(rel_dir)
    return ", ".join(parts)


def format_siege_entry(
    siege: SiegeSnapshot,
    atlas: MapAtlas | None = None,
    ref_pos: tuple[float, float] | None = None,
) -> str:
    """Format linear Italian summary of an active SiegeSnapshot."""
    pname = resolve_province_label(siege.province_key, siege.province_id, atlas)
    assault_txt = ", assalto in corso" if siege.is_assaulting else ""
    if siege.relation == "enemy_on_us":
        rel_tag = " (nemico su tuo territorio)"
    elif siege.relation == "vassal_war":
        rel_tag = " (tra vassalli)"
    elif siege.relation == "player":
        rel_tag = " (tuo assedio)"
    elif siege.relation == "ally":
        rel_tag = " (alleato)"
    else:
        rel_tag = ""
    txt = f"Assedio a {pname}{rel_tag}: {siege.progress_pct} percento{assault_txt}"
    if ref_pos is not None and (siege.world_x != 0.0 or siege.world_z != 0.0):
        rel_dir = cardinal_direction_and_distance_it(ref_pos[0], ref_pos[1], siege.world_x, siege.world_z)
        if rel_dir:
            txt += f", {rel_dir}"
    return txt


def format_combat_entry(
    combat: CombatSnapshot,
    atlas: MapAtlas | None = None,
    ref_pos: tuple[float, float] | None = None,
) -> str:
    """Format linear Italian summary of an active CombatSnapshot."""
    pname = resolve_province_label(combat.province_key, combat.province_id, atlas)
    phase_txt = ", fase inseguimento" if combat.is_pursuit else ""
    if combat.relation == "player":
        head = f"Tua battaglia a {pname}"
    elif combat.relation == "ally_or_war":
        head = f"Battaglia nella tua guerra a {pname}"
    else:
        head = f"Battaglia a {pname}"
    txt = f"{head}: {combat.attacker_men} contro {combat.defender_men} soldati{phase_txt}"
    if ref_pos is not None and (combat.world_x != 0.0 or combat.world_z != 0.0):
        rel_dir = cardinal_direction_and_distance_it(ref_pos[0], ref_pos[1], combat.world_x, combat.world_z)
        if rel_dir:
            txt += f", {rel_dir}"
    return txt


def format_tactical_war_overview(
    tactical: TacticalWorldSnapshot,
    atlas: MapAtlas | None = None,
) -> str:
    """Format compact top-level tactical war status separating player wars from world wars."""
    if not tactical.in_game:
        return tactical.error_reason or "Vista tattica disponibile solo in partita attiva."
    own_armies = sum(1 for a in tactical.armies if a.is_player)
    own_soldiers = sum(a.soldiers for a in tactical.armies if a.is_player)
    enemy_in_realm = sum(1 for a in tactical.armies if a.relation in ("enemy", "raider") and a.in_player_realm)
    enemy_sieges_on_us = sum(1 for s in tactical.sieges if s.relation == "enemy_on_us")
    vassal_sieges = sum(1 for s in tactical.sieges if s.relation == "vassal_war")
    player_own_sieges = sum(1 for s in tactical.sieges if s.relation == "player")
    player_combats = sum(1 for c in tactical.combats if c.relation == "player")
    other_sieges = sum(1 for s in tactical.sieges if s.relation not in ("enemy_on_us", "vassal_war", "player", "ally"))
    other_combats = sum(1 for c in tactical.combats if c.relation not in ("player", "ally_or_war"))
    has_player_relations = bool(tactical.wars) or any(
        s.relation in ("enemy_on_us", "vassal_war", "player", "ally", "other") for s in tactical.sieges
    ) or any(c.relation in ("player", "ally_or_war", "other") for c in tactical.combats)
    other_armies = len(tactical.armies) - own_armies
    parts: list[str] = []
    clock_txt = format_game_clock_status(tactical.date_text, tactical.is_paused, tactical.game_speed)
    if clock_txt:
        parts.append(clock_txt)
    if tactical.wars:
        w_cnt = len(tactical.wars)
        parts.append(f"{w_cnt} guerra attiva" if w_cnt == 1 else f"{w_cnt} guerre attive")
    if enemy_sieges_on_us > 0:
        parts.append(f"{enemy_sieges_on_us} assedio nemico su tuo territorio" if enemy_sieges_on_us == 1 else f"{enemy_sieges_on_us} assedi nemici su tuo territorio")
    if player_own_sieges > 0:
        parts.append(f"{player_own_sieges} tuo assedio" if player_own_sieges == 1 else f"{player_own_sieges} tuoi assedi")
    if player_combats > 0:
        parts.append(f"{player_combats} tua battaglia" if player_combats == 1 else f"{player_combats} tue battaglie")
    if enemy_in_realm > 0:
        parts.append(f"{enemy_in_realm} nemico nel tuo territorio" if enemy_in_realm == 1 else f"{enemy_in_realm} nemici nel tuo territorio")
    parts.append(f"{own_armies} tue armate ({own_soldiers} soldati)")
    if not has_player_relations:
        if other_armies > 0:
            parts.append(f"{other_armies} altre armate attive")
        if tactical.sieges:
            parts.append(f"{len(tactical.sieges)} assedi")
        if tactical.combats:
            parts.append(f"{len(tactical.combats)} battaglie")
    else:
        world_parts: list[str] = []
        ww_cnt = len(tactical.world_wars)
        if ww_cnt > 0:
            world_parts.append(f"{ww_cnt} altra guerra" if ww_cnt == 1 else f"{ww_cnt} altre guerre")
        if vassal_sieges > 0:
            world_parts.append(f"{vassal_sieges} assedio tra vassalli" if vassal_sieges == 1 else f"{vassal_sieges} assedi tra vassalli")
        if other_sieges > 0:
            world_parts.append(f"{other_sieges} altro assedio" if other_sieges == 1 else f"{other_sieges} altri assedi")
        if other_combats > 0:
            world_parts.append(f"{other_combats} altra battaglia" if other_combats == 1 else f"{other_combats} altre battaglie")
        if world_parts:
            parts.append("nel mondo: " + ", ".join(world_parts))
    if tactical.selected_unit_id > 0:
        sel = next((a for a in tactical.armies if a.is_selected), None)
        if sel is not None:
            parts.append(f"selezionata {sel.name} a {resolve_province_label(sel.province_key, sel.province_id, atlas)}")
    return "Guerra tattica: " + ", ".join(parts) + "."
