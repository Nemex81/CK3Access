# -*- coding: UTF-8 -*-
"""Pure deterministic entity grouping across zones for character, council, realm, and list windows."""

from __future__ import annotations

from dataclasses import replace
import re
import unicodedata

from .models import ScreenDialog, ScreenZone, WidgetKind, WidgetNode

_SKIP_SCREENS: frozenset[str] = frozenset(
    {
        "mainmenu_panel_bottom",
        "frontend_bookmarks",
        "lobbyview",
        "load_screen",
        "ingame_pausemenu",
        "basic_confirmation_popup",
        "game_rules_preset",
        "custom_message_window",
        "ingame_resign_confirmation",
        "hud_panel",
        "notifications_feed",
        "map_radar_panel",
        "tactical_war_panel",
    }
)

_SKIP_ZONES: frozenset[str] = frozenset(
    {
        "tabs",
        "tabs_and_map",
        "lifestyles",
        "search_and_filters",
        "window_actions",
    }
)

_NON_ENTITY_CARD_NAMES: frozenset[str] = frozenset(
    {
        "panel_summary_card",
        "decision_details_card",
        "lifestyle_summary_card",
        "intrigue_summary_card",
        "factions_summary_card",
        "faith_summary_card",
        "culture_summary_card",
        "strategy_summary_card",
    }
)

# Canonical council role keys and localized match tokens (longest/most specific first)
_COUNCIL_ROLE_DEFS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "vescovo_suffraganeo",
        "Vescovo Suffraganeo",
        (
            "vescovo suffraganeo",
            "arcivescovo",
            "cappellano di corte",
            "cappellano",
            "sacerdote del reame",
            "realm priest",
            "court chaplain",
            "vescovo",
            "patriarca",
            "sacerdotessa",
            "sacerdote",
            "sciamano",
            "rabbino",
            "volva",
            "mobed",
            "dastur",
            "godi",
            "purohita",
            "mufti",
            "imam",
        ),
    ),
    ("capo_delle_spie", "Capo delle Spie", ("capo delle spie", "maestro delle spie", "censore imperiale", "spymaster")),
    ("amministratore", "Amministratore", ("amministratore", "steward", "tesoriere", "ministro delle entrate")),
    ("cancelliere", "Cancelliere", ("cancelliere", "chancellor", "primo ministro")),
    ("maresciallo", "Maresciallo", ("gran maresciallo", "maresciallo", "marshal", "ministro della guerra")),
    (
        "coniuge",
        "Coniuge",
        (
            "moglie principale",
            "prima moglie",
            "primary spouse",
            "coniuge",
            "consorte",
            "spouse",
            "moglie",
            "marito",
            "wife",
            "husband",
        ),
    ),
    ("reggente", "Reggente", ("reggente", "regent", "visir", "vizier", "diarch", "diarca")),
    ("kurultai", "Kurultai", ("kurultai",)),
    ("ministro", "Ministro", ("ministro", "minister")),
)

_RE_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_RE_OF_SUFFIX_EXTRACT = re.compile(
    r"^(?:casata(?:,\s*rivendicazioni\s*\([^)]+\))?(?:\s+e\s+cultura(?:\s*\([^)]+\))?)?|dinastia|fede(?:\s+e\s+rito)?|cultura|religione|rito|rivendicazioni)\s+di\s+(.+?)(?::.*)?$",
    re.IGNORECASE,
)
_RE_ACTION_COLON_EXTRACT = re.compile(
    r"^(?:recluta(?:\s+a\s+corte|\s+ospite)?|assegna(?:\s+al\s+consiglio)?|riassegna(?:\s+al\s+consiglio)?|scambia\s+seggio|riscatta|rilascia|giustizia|seleziona\s+candidato|ignora\s+suggerimento|apri\s+titolo|stemma\s+titolo|sostituisci)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_RE_COURT_ACTION_NO_COLON = re.compile(
    r"^(?:licenzia|sostituisci|automazione)\s+(.+)$",
    re.IGNORECASE,
)
_RE_ENTITY_DETAIL_COLON = re.compile(
    r"^([^:]{2,80}?)\s*:\s*(?:tratto|trait|abilità|opinione|eta|età|titolo|rivendicazioni|fede|cultura|casata)\b",
    re.IGNORECASE,
)
_RE_COURT_POSITION_PREFIX = re.compile(
    r"^(?:posizione\s+di\s+corte(?:\s+vacante)?|consigliere)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_RE_INCARICO_PREFIX = re.compile(r"^incarico\s+(.+?)\s+\d+(?::.*)?$", re.IGNORECASE)
_RE_ACTION_GENERIC_PREFIX = frozenset(
    {
        "riepilogo",
        "dettagli",
        "dettagli decisione",
        "scheda",
        "abilità",
        "abilita",
        "opinione",
        "posizione",
        "mostra",
        "apri",
        "chiudi",
        "indietro",
        "annulla",
        "conferma",
        "filtri",
        "ricerca",
        "cerca",
        "ordina",
    }
)


def _norm_key(text: str) -> str:
    """Return ASCII lowercase underscore-normalized identifier for an entity name."""
    decomposed = unicodedata.normalize("NFKD", (text or "").strip())
    ascii_low = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()
    cleaned = _RE_NON_ALNUM.sub("_", ascii_low).strip("_")
    return cleaned[:64]


def _clean_entity_head(text: str, *, max_len: int = 48) -> str:
    """Extract readable entity name from a card or portrait label."""
    head = (text or "").strip()
    if not head:
        return ""
    for sep in (",", " (", " — ", " - "):
        if sep in head:
            head = head.split(sep, 1)[0].strip()
    if len(head) > max_len:
        head = head[:max_len].rstrip(" ,;:-")
    return head


def _match_council_role(text: str) -> tuple[str, str] | None:
    """Return (role_key, canonical_role_title) if text mentions a known council role."""
    low = (text or "").lower()
    if not low:
        return None
    for role_key, role_title, tokens in _COUNCIL_ROLE_DEFS:
        if any(tok in low for tok in tokens):
            return role_key, role_title
    return None


def _assign_council_groups(screen: ScreenDialog) -> ScreenDialog:
    """Tag council portraits, replace/action buttons, and tasks under their councillor group_key."""
    if screen.entity_details:
        return screen
    role_labels: dict[str, str] = {}

    for z in screen.zones:
        if z.key in _SKIP_ZONES:
            continue
        for w in z.items:
            if w.name in _NON_ENTITY_CARD_NAMES:
                continue
            matched = _match_council_role(w.label) or _match_council_role(w.tooltip)
            if not matched:
                continue
            role_key, role_title = matched
            if role_key not in role_labels:
                role_labels[role_key] = role_title
            if w.kind == WidgetKind.PORTRAIT or "/councillor_portrait" in w.path.lower():
                head = _clean_entity_head(w.label)
                if head.lower().startswith("consigliere:"):
                    head = head[len("consigliere:") :].strip()
                role_labels[role_key] = head or role_title

    new_zones: list[ScreenZone] = []
    for z in screen.zones:
        if z.key in _SKIP_ZONES:
            new_zones.append(z)
            continue
        new_items: list[WidgetNode] = []
        last_role: tuple[str, str] | None = None
        for w in z.items:
            if w.name in _NON_ENTITY_CARD_NAMES:
                new_items.append(w)
                continue
            matched = _match_council_role(w.label) or _match_council_role(w.tooltip)
            if matched is None:
                ln = w.name.lower()
                is_portrait_or_seat = (
                    w.kind == WidgetKind.PORTRAIT
                    or "/councillor_portrait" in w.path.lower()
                    or w.label.lower().startswith("consigliere")
                )
                if is_portrait_or_seat:
                    last_role = None
                elif z.key in ("councillors", "main") and (
                    ln in ("councillor_realm", "replace", "leave") or "/show_tasks" in w.path.lower()
                ):
                    matched = last_role
            if matched is not None:
                role_key, role_title = matched
                last_role = matched
                g_label = role_labels.get(role_key, role_title)
                new_items.append(replace(w, group_key=f"council_{role_key}", group_label=g_label))
            else:
                new_items.append(w)
        new_zones.append(replace(z, items=tuple(new_items)))
    return replace(screen, zones=tuple(new_zones))


def _extract_entity_from_widget(w: WidgetNode) -> tuple[str, str, bool]:
    """Return (entity_label, norm_key, is_primary_portrait) when a clear entity is detected."""
    lbl = (w.label or "").strip()
    if not lbl:
        return "", "", False

    m_pos = _RE_COURT_POSITION_PREFIX.match(lbl)
    if m_pos:
        rest = m_pos.group(1).strip()
        pos_name = _clean_entity_head(rest)
        if pos_name:
            return pos_name, _norm_key(pos_name), True

    m_task = _RE_INCARICO_PREFIX.match(lbl)
    if m_task:
        pos_name = _clean_entity_head(m_task.group(1))
        if pos_name:
            return pos_name, _norm_key(pos_name), False

    m_of = _RE_OF_SUFFIX_EXTRACT.match(lbl)
    if m_of:
        who = _clean_entity_head(m_of.group(1))
        if who:
            return who, _norm_key(who), False

    m_act = _RE_ACTION_COLON_EXTRACT.match(lbl)
    if m_act:
        who = _clean_entity_head(m_act.group(1))
        if who:
            return who, _norm_key(who), False

    m_court_act = _RE_COURT_ACTION_NO_COLON.match(lbl)
    if m_court_act:
        pos_or_who = _clean_entity_head(m_court_act.group(1))
        if pos_or_who and pos_or_who.lower() not in ("consigliere", "posizione"):
            return pos_or_who, _norm_key(pos_or_who), False

    m_det = _RE_ENTITY_DETAIL_COLON.match(lbl)
    if m_det:
        who = _clean_entity_head(m_det.group(1))
        if who and who.lower() not in _RE_ACTION_GENERIC_PREFIX:
            return who, _norm_key(who), False

    lp = w.path.lower()
    ln = w.name.lower()
    if (
        w.kind == WidgetKind.PORTRAIT
        or "portrait" in ln
        or ln == "title_button"
    ):
        head = _clean_entity_head(lbl)
        if head and head.lower() not in _RE_ACTION_GENERIC_PREFIX and not head.isdigit():
            return head, _norm_key(head), (w.kind == WidgetKind.PORTRAIT)

    return "", "", False


def _container_row_key(path: str) -> str:
    """Extract a recurring card/row container path fragment for list-structured windows."""
    lp = (path or "").lower()
    if not lp:
        return ""
    markers = (
        "county_group",
        "scheme_item",
        "active_scheme",
        "potential_scheme",
        "faction_item",
        "vassal_item",
        "subject_item",
        "hook_item",
        "secret_item",
        "regiment_item",
        "maa_item",
        "court_position_items",
    )
    parts = [p for p in lp.split("/") if p]
    for idx, seg in enumerate(parts):
        for mk in markers:
            if mk in seg:
                if "[" in seg:
                    return "/".join(parts[: idx + 1])
                if idx + 2 < len(parts):
                    return "/".join(parts[: idx + 2])
                return "/".join(parts[: idx + 1])
    return ""


def _reconcile_entity_keys(
    extracted: list[tuple[int, int, str, str, bool]],
) -> dict[str, tuple[str, str]]:
    """Unify shorter alias keys (e.g. 'fidula') into canonical portrait keys ('judesa_fidula_di_arborea')."""
    primaries: list[tuple[str, str]] = []
    seen_p: set[str] = set()
    for _, _, elbl, ekey, is_prim in extracted:
        if is_prim and ekey and ekey not in seen_p:
            seen_p.add(ekey)
            primaries.append((ekey, elbl))

    alias_map: dict[str, tuple[str, str]] = {}
    for _, _, elbl, ekey, is_prim in extracted:
        if not ekey:
            continue
        if ekey not in alias_map:
            alias_map[ekey] = (ekey, elbl)
        if is_prim or not primaries:
            continue
        if ekey in seen_p:
            continue
        if len(ekey) < 4:
            continue
        padded_key = f"_{ekey}_"
        matches = [(pk, plbl) for pk, plbl in primaries if padded_key in f"_{pk}_"]
        if len(matches) == 1:
            alias_map[ekey] = matches[0]
    return alias_map


def assign_entity_groups(screen: ScreenDialog) -> ScreenDialog:
    """Populate group_key and group_label on WidgetNodes across navigable zones."""
    if not screen.zones or screen.screen_key in _SKIP_SCREENS:
        return screen
    if screen.screen_key == "council_window":
        return _assign_council_groups(screen)

    extracted: list[tuple[int, int, str, str, bool]] = []
    per_item_raw: dict[tuple[int, int], tuple[str, str, bool]] = {}
    row_buckets: dict[tuple[int, str], list[tuple[int, WidgetNode]]] = {}

    for z_idx, z in enumerate(screen.zones):
        if z.key in _SKIP_ZONES:
            continue
        for i_idx, w in enumerate(z.items):
            if w.name in _NON_ENTITY_CARD_NAMES or (screen.screen_key == "court_window" and w.group_key.startswith("court_pos_")):
                continue
            elbl, ekey, is_prim = _extract_entity_from_widget(w)
            if ekey:
                extracted.append((z_idx, i_idx, elbl, ekey, is_prim))
                per_item_raw[(z_idx, i_idx)] = (elbl, ekey, is_prim)
            else:
                rkey = _container_row_key(w.path)
                if rkey:
                    row_buckets.setdefault((z_idx, rkey), []).append((i_idx, w))

    alias_map = _reconcile_entity_keys(extracted)

    row_item_groups: dict[tuple[int, int], tuple[str, str]] = {}
    for (z_idx, rkey), group_items in row_buckets.items():
        if len(group_items) < 2:
            continue
        first_lbl = ""
        for _, gw in group_items:
            cand = _clean_entity_head(gw.label)
            if cand and cand.lower() not in _RE_ACTION_GENERIC_PREFIX:
                first_lbl = cand
                break
        if not first_lbl:
            continue
        norm_rk = f"row_{_norm_key(first_lbl)}_{_norm_key(rkey)[-12:]}"
        for i_idx, _ in group_items:
            row_item_groups[(z_idx, i_idx)] = (norm_rk, first_lbl)

    if not per_item_raw and not row_item_groups:
        return screen

    new_zones: list[ScreenZone] = []
    for z_idx, z in enumerate(screen.zones):
        if z.key in _SKIP_ZONES:
            new_zones.append(z)
            continue
        new_items: list[WidgetNode] = []
        for i_idx, w in enumerate(z.items):
            if w.name in _NON_ENTITY_CARD_NAMES or (screen.screen_key == "court_window" and w.group_key.startswith("court_pos_")):
                new_items.append(w)
                continue
            if (z_idx, i_idx) in per_item_raw:
                elbl, ekey, _ = per_item_raw[(z_idx, i_idx)]
                canon_key, canon_lbl = alias_map.get(ekey, (ekey, elbl))
                new_items.append(replace(w, group_key=f"ent_{canon_key}", group_label=canon_lbl))
            elif (z_idx, i_idx) in row_item_groups:
                rk, rl = row_item_groups[(z_idx, i_idx)]
                new_items.append(replace(w, group_key=rk, group_label=rl))
            else:
                new_items.append(w)
        new_zones.append(replace(z, items=tuple(new_items)))

    return replace(screen, zones=tuple(new_zones))
