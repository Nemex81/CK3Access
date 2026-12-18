# -*- coding: UTF-8 -*-
"""Dedicated classifiers for Tactical War, Armies, Battles, Sieges, Find Title, and Zero-Mod Map Radar (Phase 4)."""

from __future__ import annotations

from dataclasses import replace
import math
import re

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
    sort_by_reading_order,
)
from .map_atlas import MapAtlas
from .models import RawContainer, RawNode, ScreenDialog, ScreenPoint, ScreenZone, WidgetKind, WidgetNode
from .realm_strategy_classifier import build_partitioned_dialog, extract_progress_highlights
from .tactical_map import (
    TacticalWorldSnapshot,
    format_army_entry,
    format_combat_entry,
    format_siege_entry,
    format_tactical_war_overview,
    project_world_to_screen,
    resolve_province_label,
)
from .text_cleaner import clean_jomini_text
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

MILITARY_WAR_SCREEN_ROOTS: frozenset[str] = frozenset(
    {
        "army_window",
        "army_reorganization_window",
        "attach_to_army_window",
        "army_automation_options_view",
        "select_commander_window",
        "combat_window",
        "siege_window",
        "raid_window",
        "raid_intent_selection_window",
        "war_overview_window",
        "war_declared_overview",
        "war_results",
        "rally_point_window",
        "place_rally_point_window",
        "select_men_at_arms_origin_window",
        "window_select_raise_troops_at_location",
        "council_task_interaction_window",
        "potential_task_location_window",
        "hired_troop_detail_view",
        "find_title_view",
    }
)

_WINDOW_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button", "close_assignment_window"}
)
_RE_GENERIC_OPTION = re.compile(r"^opzione\s+\d+$", re.IGNORECASE)
_AUTOMATION_VALUE_LABELS: frozenset[str] = frozenset(
    {
        "automated",
        "limited",
        "manual",
        "hire and extend",
        "only extend",
        "automatico",
        "limitato",
        "manuale",
        "assolda ed estendi",
        "solo estendi",
    }
)


def _strip_arrows(text: str) -> str:
    txt = (text or "").strip()
    for arr in ("-" + ">", "<" + "-", chr(0x2192), chr(0x2190)):
        if arr in txt:
            txt = txt.replace(arr, ", ")
    return re.sub(r"\s*,\s*,+", ", ", re.sub(r"\s+", " ", txt)).strip(" ,;")


def _find_automation_group_header(node: RawNode, raw_nodes: tuple[RawNode, ...]) -> str:
    best: tuple[float, str] | None = None
    for rn in raw_nodes:
        if rn.interactive or rn.kind != WidgetKind.LABEL or not rn.label.strip():
            continue
        if rn.name in ("header_text", "title"):
            continue
        txt = _strip_arrows(clean_jomini_text(rn.label))
        if not txt or txt.lower() in _AUTOMATION_VALUE_LABELS or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        dy = node.sort_y - rn.sort_y
        if 0.0 <= dy <= 110.0:
            if best is None or dy < best[0]:
                best = (dy, txt)
    return best[1] if best is not None else ""


def _army_commander_anchor_ys(raw_nodes: tuple[RawNode, ...], enriched_nodes: tuple[RawNode, ...]) -> list[float]:
    ys: list[float] = []
    for n in (*raw_nodes, *enriched_nodes):
        lp = n.path.lower()
        ln = n.name.lower()
        if ln in ("army_commander", "no_commander", "change_commander", "commander_traits") or "/army_commander" in lp:
            ys.append(n.sort_y)
    return ys


def _normalize_military_nodes(
    root: str,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
) -> tuple[RawNode, ...]:
    """Eliminate Opzione N and contextualize real anonymous/isolated military widgets."""
    counters: dict[str, int] = {}
    out: list[RawNode] = []
    header_pair_roots = {"army_window", "siege_window", "raid_window"}
    header_idx: dict[str, int] = {}
    cmd_ys = _army_commander_anchor_ys(raw_nodes, enriched_nodes) if root == "army_window" else []

    for n in enriched_nodes:
        lp = n.path.lower()
        ln = n.name.lower()
        lbl = _strip_arrows(clean_jomini_text(n.label))
        tip_low = _strip_arrows(clean_jomini_text(n.static_tooltip)).lower()
        sc_low = (n.shortcut_hint or "").strip().lower()

        if root == "army_reorganization_window" and n.interactive and lbl:
            side = ""
            if "/left_buttons/" in lp:
                side = "armata sinistra"
            elif "/right_buttons/" in lp:
                side = "armata destra"
            if side and side not in lbl.lower():
                lbl = f"{lbl} ({side})"

        if root == "army_automation_options_view" and n.interactive and lbl.lower() in _AUTOMATION_VALUE_LABELS:
            grp = _find_automation_group_header(n, raw_nodes)
            if grp and grp.lower() not in lbl.lower():
                lbl = f"{grp}: {lbl}"

        is_leader_coa_path = any(
            seg in lp
            for seg in (
                "/attackers_info_left/",
                "/defenders_info_right/",
                "/left_commander/",
                "/right_commander/",
            )
        )
        is_generic_coa = (
            lbl.lower() == "stemma titolo o casata"
            and (ln == "owner_flag" or "coa_realm" in ln or "coa_realm" in lp or ln in ("occupant_realm", "defending_realm", "raider_realm") or is_leader_coa_path)
        )
        is_missing_or_generic = n.interactive and ((not lbl) or bool(_RE_GENERIC_OPTION.match(lbl)) or is_generic_coa)
        if is_missing_or_generic:
            tip = _strip_arrows(clean_jomini_text(n.static_tooltip))
            is_cmd_nearby = bool(
                root == "army_window"
                and not ln
                and "/header/" not in lp
                and "/troops/" not in lp
                and any(abs(n.sort_y - cy) <= 95.0 for cy in cmd_ys)
            )
            if ln == "owner_flag":
                lbl = "Stemma proprietario armata"
            elif is_generic_coa or (n.kind == WidgetKind.BUTTON_GROUP and is_leader_coa_path and not ln):
                if root == "army_window" and is_cmd_nearby:
                    lbl = "Stemma reame comandante"
                else:
                    lbl = "Stemma reame coinvolto"
            elif root == "army_window" and is_cmd_nearby and n.kind == WidgetKind.BUTTON_GROUP:
                lbl = "Stemma reame comandante"
            elif "/raid_intent" in lp or "raid_open_intent" in tip_low:
                lbl = "Scegli intento razzia"
            elif tip and not _RE_GENERIC_OPTION.match(tip) and not (tip.replace("_", "").isupper() and "_" in tip):
                lbl = tip[:120].rsplit(" ", 1)[0].strip(" ,;:") + ("..." if len(tip) > 120 else "")
            elif ln == "position_portrait_tutorial_uses_this":
                lbl = "Seleziona ostaggio"
            elif ln == "rally_point_icon":
                idx_rp = counters.get("rally_point", 0) + 1
                counters["rally_point"] = idx_rp
                lbl = f"Seleziona punto di raduno {idx_rp}"
            elif ln == "request_white_peace_interaction" or "/request_white_peace_interaction" in lp:
                lbl = "Offri Pace Bianca"
            elif ln == "request_victory_interaction" or "/request_victory_interaction" in lp:
                lbl = "Imponi Richieste"
            elif ln == "battle_event" or "/battle_event" in lp or "/new_battle_event/" in lp:
                lbl = "Dettagli evento battaglia"
            elif "commander" in lp or "commander" in ln or (root == "army_window" and n.kind == WidgetKind.BUTTON and is_cmd_nearby):
                lbl = "Cambia comandante"
            elif "halt" in ln or "halt" in lp or sc_low == "army_halt":
                lbl = "Ferma armata"
            elif root == "army_window" and not ln and n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP) and (
                sc_low in ("go_back", "go_next") or "/header/" in lp
            ):
                if sc_low == "go_back":
                    lbl = "Armata precedente"
                elif sc_low == "go_next":
                    lbl = "Armata successiva"
                else:
                    hi = header_idx.get(root, 0)
                    header_idx[root] = hi + 1
                    lbl = "Armata precedente" if hi == 0 else ("Armata successiva" if hi == 1 else f"Comando armata {hi + 1}")
            elif root in ("siege_window", "raid_window") and n.kind == WidgetKind.BUTTON_GROUP and not ln:
                if sc_low == "county_go_to_siege" or "possediment" in tip_low or "holding" in tip_low:
                    lbl = "Apri Possedimento"
                elif "armat" in tip_low or "army" in tip_low:
                    lbl = "Apri Armata"
                else:
                    hi = header_idx.get(root, 0)
                    header_idx[root] = hi + 1
                    lbl = "Apri Armata" if hi == 0 else ("Apri Possedimento" if hi == 1 else f"Collegamento {hi + 1}")
            elif root == "siege_window" and n.kind == WidgetKind.BUTTON and not ln and "/header/" not in lp:
                lbl = "Avvia o ferma assalto"
            elif root == "war_overview_window" and n.kind == WidgetKind.BUTTON_GROUP and not ln:
                idx_al = counters.get("allies", 0) + 1
                counters["allies"] = idx_al
                lbl = "Mostra alleati attaccanti" if idx_al == 1 else ("Mostra alleati difensori" if idx_al == 2 else f"Dettaglio alleati {idx_al}")
            else:
                prefix = {
                    "army_window": "Comando armata",
                    "army_reorganization_window": "Comando riorganizzazione",
                    "rally_point_window": "Opzione punto di raduno",
                    "army_automation_options_view": "Opzione automazione",
                    "war_overview_window": "Opzione guerra",
                    "siege_window": "Azione assedio",
                    "combat_window": "Elemento battaglia",
                    "raid_window": "Azione razzia",
                }.get(root, "Controllo militare")
                idx_p = counters.get(prefix, 0) + 1
                counters[prefix] = idx_p
                lbl = f"{prefix} {idx_p}"

        if lbl != n.label:
            out.append(replace(n, label=lbl))
        else:
            out.append(n)
    return tuple(out)


def _military_summary(raw_nodes: tuple[RawNode, ...], title: str) -> str:
    parts: list[str] = extract_progress_highlights(raw_nodes, limit=3)
    seen: set[str] = {p.lower() for p in parts}
    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        txt = clean_jomini_text(n.label)
        if not txt or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if n.name == "header_text" and txt.lower() == title.lower():
            continue
        if txt.lower() not in seen:
            seen.add(txt.lower())
            parts.append(txt)
        if len(parts) >= 8:
            break
    return ", ".join(parts)


def _route_army(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        ln in ("regiment_item", "holy_order_item", "holy_order_coa", "hired_coa")
        or any(k in lp for k in ("/troops/", "/hired_and_event_troops/", "/hired_troops/", "/event_troops/", "/banner_items_grid/", "/acclaimed_knights_icon", "regiment"))
    ):
        return "regiments_and_troops"
    ll = w.label.lower()
    if (
        (w.kind == WidgetKind.PORTRAIT and ln != "owner_flag")
        or ln in ("change_commander", "army_commander", "commander_is_leader")
        or "comandante" in ll
        or any(k in lp for k in ("/commander_traits/", "/martial_skill_commander/", "/commander"))
    ):
        return "commander_and_traits"
    return "main"


def _route_army_reorg(w: WidgetNode, lp: str, ln: str) -> str:
    if ln == "regiment_item" or any(k in lp for k in ("/troops/", "/regiment", "/left_buttons/", "/right_buttons/")):
        return "regiments_and_troops"
    return "main"


def _route_rally_point(w: WidgetNode, lp: str, ln: str) -> str:
    if ln in ("rally_point_item", "rally_point_icon", "rally_point_button", "move_rally_point", "remove_rally_point") or any(
        k in lp for k in ("/rally_point_items_grid", "/rally_point_item")
    ):
        return "rally_points_list"
    return "main"


def _route_siege_or_combat(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        w.kind == WidgetKind.PORTRAIT
        or "coa_realm" in ln
        or ln in ("occupant_realm", "defending_realm", "raider_realm", "left_commander", "right_commander")
        or any(
            k in lp
            for k in (
                "/left_commander",
                "/right_commander",
                "/commander_info",
                "/left_portrait",
                "/right_portrait",
                "/maa",
                "/knights",
                "/left_knights",
                "/right_knights",
                "/siege_machine_box",
                "/troop_counters",
                "/defender_side",
                "/attacker_side",
                "/defending_realm",
                "/occupant_realm",
                "/raider_realm",
                "/holding_info",
            )
        )
    ):
        return "commanders_and_units"
    return "main"


def _route_war_overview(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "/tab_buttons" in lp:
        return "tabs"
    if (
        w.kind == WidgetKind.PORTRAIT
        or "coa_realm" in ln
        or ln in ("change_beneficiary", "clear_hostage_character", "position_portrait_tutorial_uses_this")
        or any(
            k in lp
            for k in (
                "/characters_scroll_area",
                "/traits_grid",
                "/skills_grid",
                "/allies_list_left",
                "/allies_list_right",
                "/attackers_info_left",
                "/defenders_info_right",
                "/hostage_exchange",
            )
        )
    ):
        return "participants"
    return "main"


def classify_military_war_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify Army, Battle, Siege, War Overview, Rally Points, Council Map Tasks, and Find Title."""
    root = container.root_name
    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or root.replace("_", " ").title()
    narratives = extract_narrative_texts(raw_nodes)

    if root == "find_title_view":
        search_items: list[WidgetNode] = []
        result_items: list[WidgetNode] = []
        action_items: list[WidgetNode] = []
        query_txt = ""
        for n in enriched_nodes:
            if not is_primary_meaningful(n, include_labels):
                continue
            w = node_to_widget(n, "results")
            lp = w.path.lower()
            if w.kind == WidgetKind.EDIT or w.name == "input":
                ed_lbl = "Cerca titolo" if (not w.label.strip() or w.label.strip().lower() == "input") else w.label
                if (w.edit_text or "").strip() and not query_txt:
                    query_txt = w.edit_text.strip()
                search_items.append(replace(w, label=ed_lbl, zone_key="search_box"))
            elif w.name in _WINDOW_CLOSE_NAMES:
                action_items.append(replace(w, zone_key="window_actions"))
            elif not w.interactive and w.name == "header_text":
                continue
            elif (
                w.kind == WidgetKind.BUTTON_GROUP
                and not w.name
                and ("/title_button/" in lp or "/title_button[" in lp)
                and (not w.label.strip() or w.label.strip().lower().startswith("opzione "))
            ):
                continue
            else:
                hint = w.label
                if w.interactive and w.name == "title_button" and "shift" not in hint.lower():
                    hint = f"{hint}, Invio apre titolo, Shift più Invio centra mappa per marcia"
                result_items.append(replace(w, label=hint, zone_key="results"))
        if result_items:
            result_items.sort(key=lambda w: w.sort_y)
        zones: list[ScreenZone] = []
        if query_txt and result_items:
            zones.append(make_zone("results", f"Risultati Titoli ({len(result_items)})", result_items))
            if search_items:
                zones.append(make_zone("search_box", "Ricerca Titolo", search_items))
        else:
            if search_items:
                zones.append(make_zone("search_box", "Ricerca Titolo", search_items))
            if result_items:
                zones.append(make_zone("results", f"Risultati Titoli ({len(result_items)})", result_items))
        if action_items:
            zones.append(make_zone("window_actions", "Azioni Finestra", action_items))
        summary = (
            f"{title}, ricerca {query_txt}, {len(result_items)} risultati"
            if query_txt
            else f"{title}, {len(result_items)} risultati"
        )
        return ScreenDialog(
            dialog_id=container.container_id,
            screen_key=root,
            title=title,
            is_modal=True,
            zones=tuple(zones),
            narrative_texts=narratives,
            raw_root_name=container.root_name,
            summary_text=summary,
            active_shortcuts=map_shortcuts(container.active_shortcuts),
        )

    if root == "army_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            _normalize_military_nodes(root, raw_nodes, enriched_nodes),
            include_labels,
            zone_specs=(
                ("main", "Sintesi e Comandi Armata"),
                ("regiments_and_troops", "Reggimenti e Truppe"),
                ("commander_and_traits", "Comandante e Tratti"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_army,
            summary_card_name="military_war_summary_card",
            summary_zone_key="main",
            title_override=title,
        )
    if root == "army_reorganization_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            _normalize_military_nodes(root, raw_nodes, enriched_nodes),
            include_labels,
            zone_specs=(
                ("main", "Sintesi e Conferma Riorganizzazione"),
                ("regiments_and_troops", "Reggimenti e Spostamento Truppe"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_army_reorg,
            summary_card_name="military_war_summary_card",
            summary_zone_key="main",
            title_override=title,
        )
    if root == "rally_point_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            _normalize_military_nodes(root, raw_nodes, enriched_nodes),
            include_labels,
            zone_specs=(
                ("main", "Stato e Raduno Truppe"),
                ("rally_points_list", "Punti di Raduno e Gestione"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_rally_point,
            summary_card_name="military_war_summary_card",
            summary_zone_key="main",
            title_override=title,
            extra_close_names=frozenset({"close_assignment_window"}),
        )
    if root == "army_automation_options_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            _normalize_military_nodes(root, raw_nodes, enriched_nodes),
            include_labels,
            zone_specs=(
                ("main", "Opzioni Automazione Eserciti"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=lambda _w, _lp, _ln: "main",
            summary_card_name="military_war_summary_card",
            summary_zone_key="main",
            title_override=title,
        )
    if root in ("siege_window", "combat_window", "raid_window"):
        if root == "siege_window":
            z1_title, z2_title = "Stato Assedio e Assalto", "Guarnigione, Difensori e Assedio"
        elif root == "combat_window":
            z1_title, z2_title = "Stato e Fasi Battaglia", "Comandanti, Cavalieri e Reggimenti"
        else:
            z1_title, z2_title = "Stato Razzia e Bottino", "Incursore e Insediamento"
        return build_partitioned_dialog(
            container,
            raw_nodes,
            _normalize_military_nodes(root, raw_nodes, enriched_nodes),
            include_labels,
            zone_specs=(
                ("main", z1_title),
                ("commanders_and_units", z2_title),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_siege_or_combat,
            summary_card_name="military_war_summary_card",
            summary_zone_key="main",
            title_override=title,
        )
    if root == "war_overview_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            _normalize_military_nodes(root, raw_nodes, enriched_nodes),
            include_labels,
            zone_specs=(
                ("main", "Punteggio di Guerra e Offerte di Pace"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("participants", "Partecipanti, Alleati e Ostaggi"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_war_overview,
            summary_card_name="military_war_summary_card",
            summary_zone_key="main",
            title_override=title,
        )

    info_summary = _military_summary(raw_nodes, title)
    primary_items: list[WidgetNode] = []
    if info_summary:
        primary_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x4A10,
                name="military_war_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Stato: {info_summary}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="primary",
            )
        )
    tab_items: list[WidgetNode] = []
    details_items: list[WidgetNode] = []
    action_items = []

    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "primary")
        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
        elif w.name in _WINDOW_CLOSE_NAMES:
            action_items.append(replace(w, zone_key="window_actions"))
        elif w.kind == WidgetKind.PORTRAIT:
            details_items.append(replace(w, zone_key="participants"))
        else:
            primary_items.append(w)

    primary_items.sort(key=lambda w: (0 if w.name == "military_war_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    tab_items.sort(key=lambda w: w.sort_x)
    sort_by_reading_order(details_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    action_items.sort(key=lambda w: w.sort_x)

    zones: list[ScreenZone] = []
    if primary_items:
        zones.append(make_zone("primary", "Comandi Tattici e Stato", primary_items))
    if tab_items:
        zones.append(make_zone("tabs", "Schede e Offerte di Pace", tab_items))
    if details_items:
        zones.append(make_zone("participants", "Comandanti e Partecipanti", details_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=root in ("war_declared_overview", "war_results", "place_rally_point_window", "council_task_interaction_window"),
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _viewport_sector_it(pt_x: float, pt_y: float, vp_w: int, vp_h: int) -> str:
    if vp_w <= 0 or vp_h <= 0:
        return ""
    rx = pt_x / float(vp_w)
    ry = pt_y / float(vp_h)
    v = "Nord" if ry < 0.36 else ("Sud" if ry > 0.64 else "")
    h = "Ovest" if rx < 0.36 else ("Est" if rx > 0.64 else "")
    if not v and not h:
        return "al centro schermo"
    if v and h:
        return f"a {v}-{h}"
    return f"a {v or h}"


def build_map_radar_dialog(
    map_pins: tuple[WidgetNode, ...],
    vp_w: int,
    vp_h: int,
    extra_pins: tuple[WidgetNode, ...] = (),
) -> ScreenDialog:
    """Build interactive Zero-Mod Map Radar from live _layer_/middle_layer pins plus RAM projections (NVDA+Shift+R)."""
    tactical: list[WidgetNode] = []
    provinces: list[WidgetNode] = []

    tactical_prefixes = (
        "Armata:",
        "Armata ",
        "Battaglia:",
        "Battaglia ",
        "Assedio:",
        "Assedio ",
        "Razzia:",
        "Razzia ",
        "Punto di Raduno:",
        "Punto di Raduno ",
        "Attività:",
        "Attività ",
        "Viaggio:",
        "Viaggio ",
        "Truppe Titolari:",
        "Truppe Titolari ",
        "Imbarco Flotta:",
        "Imbarco Flotta ",
    )
    points_of_interest: list[WidgetNode] = []

    for pin in map_pins:
        sector = _viewport_sector_it(pin.client_point.x, pin.client_point.y, vp_w, vp_h) if pin.client_point else ""
        lbl = f"{pin.label}, {sector}".strip(" ,") if sector else pin.label
        if pin.label.startswith("Provincia:"):
            provinces.append(replace(pin, label=lbl, zone_key="provinces"))
        elif pin.label.startswith(tactical_prefixes):
            tactical.append(replace(pin, label=lbl, zone_key="tactical"))
        else:
            points_of_interest.append(replace(pin, label=lbl, zone_key="points_of_interest"))

    for ep in extra_pins:
        if ep.client_point is None:
            continue
        near_existing = any(
            ex.client_point is not None
            and math.hypot(ex.client_point.x - ep.client_point.x, ex.client_point.y - ep.client_point.y) <= 28.0
            for ex in tactical
        )
        if not near_existing:
            sector = _viewport_sector_it(ep.client_point.x, ep.client_point.y, vp_w, vp_h)
            lbl = f"{ep.label}, {sector}".strip(" ,") if sector else ep.label
            tactical.append(replace(ep, label=lbl, zone_key="tactical"))

    zones: list[ScreenZone] = []
    first_zone_key = "tactical" if tactical else ("points_of_interest" if points_of_interest else "provinces")
    guide_card = WidgetNode(
        widget_id=0x4AD0001,
        name="radar_guide",
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label="Radar Mappa Zero-Mod: Invio seleziona pin o provincia, Shift più Invio invia clic destro di marcia sulla provincia",
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=first_zone_key,
    )
    if tactical:
        zones.append(make_zone("tactical", f"Armate, Battaglie, Assedi e Raduni ({len(tactical)})", [guide_card] + tactical))
    if points_of_interest:
        poi_list = points_of_interest if tactical else [guide_card] + points_of_interest
        zones.append(make_zone("points_of_interest", f"Punti di Interesse, Commercio e DLC ({len(points_of_interest)})", poi_list))
    if provinces:
        prov_list = provinces if (tactical or points_of_interest) else [guide_card] + provinces
        zones.append(make_zone("provinces", f"Province e Insediamenti Visibili ({len(provinces)})", prov_list))
    if not zones:
        empty_card = replace(guide_card, label="Nessun pin tattico o provincia visibile nell'area schermo attuale.")
        zones.append(make_zone("tactical", "Radar Mappa Tattico", [empty_card]))

    if points_of_interest:
        sum_txt = (
            f"{len(tactical)} segnali tattici, {len(points_of_interest)} punti di interesse "
            f"e {len(provinces)} province visibili nella visuale"
        )
    else:
        sum_txt = f"{len(tactical)} segnali tattici e {len(provinces)} province visibili nella visuale"

    return ScreenDialog(
        dialog_id=0x4AD0000,
        screen_key="map_radar_panel",
        title="Radar Mappa Tattico",
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=(),
        raw_root_name="map_radar_panel",
        summary_text=sum_txt,
        active_shortcuts=("Invio seleziona", "Shift più Invio marcia o azione destra", "NVDA più Shift più R per chiudere"),
    )


def tactical_snapshot_to_radar_pins(
    tactical: TacticalWorldSnapshot,
    vp_w: int,
    vp_h: int,
    atlas: MapAtlas | None = None,
) -> tuple[WidgetNode, ...]:
    """Project visible RAM armies, sieges, and battles onto screen coordinates for Map Radar."""
    if not tactical.in_game or not tactical.vp_matrix or vp_w <= 0 or vp_h <= 0:
        return ()
    out: list[WidgetNode] = []
    for c in tactical.combats:
        pt = project_world_to_screen(tactical.vp_matrix, c.world_x, 0.0, c.world_z, vp_w, vp_h)
        if pt is not None:
            out.append(
                WidgetNode(
                    widget_id=0x7C000000 + (c.combat_id & 0xFFFFFF),
                    name=f"ram_combat_{c.combat_id}",
                    class_name="TacticalRamPin",
                    kind=WidgetKind.BUTTON,
                    label=format_combat_entry(c, atlas),
                    enabled=True,
                    visible=True,
                    interactive=True,
                    client_point=ScreenPoint(pt[0], pt[1]),
                    zone_key="tactical",
                    sort_x=pt[0],
                    sort_y=pt[1],
                )
            )
    for s in tactical.sieges:
        pt = project_world_to_screen(tactical.vp_matrix, s.world_x, 0.0, s.world_z, vp_w, vp_h)
        if pt is not None:
            out.append(
                WidgetNode(
                    widget_id=0x7B000000 + (s.siege_id & 0xFFFFFF),
                    name=f"ram_siege_{s.siege_id}",
                    class_name="TacticalRamPin",
                    kind=WidgetKind.BUTTON,
                    label=format_siege_entry(s, atlas),
                    enabled=True,
                    visible=True,
                    interactive=True,
                    client_point=ScreenPoint(pt[0], pt[1]),
                    zone_key="tactical",
                    sort_x=pt[0],
                    sort_y=pt[1],
                )
            )
    for a in tactical.armies:
        if not a.is_player:
            continue
        pt = project_world_to_screen(tactical.vp_matrix, a.world_x, 0.0, a.world_z, vp_w, vp_h)
        if pt is not None:
            out.append(
                WidgetNode(
                    widget_id=0x7A000000 + (a.unit_id & 0xFFFFFF),
                    name=f"ram_army_{a.unit_id}",
                    class_name="TacticalRamPin",
                    kind=WidgetKind.BUTTON,
                    label=format_army_entry(a, atlas),
                    enabled=True,
                    visible=True,
                    interactive=True,
                    client_point=ScreenPoint(pt[0], pt[1]),
                    zone_key="tactical",
                    sort_x=pt[0],
                    sort_y=pt[1],
                )
            )
    return tuple(out)


def build_tactical_war_dialog(
    tactical: TacticalWorldSnapshot,
    vp_w: int,
    vp_h: int,
    atlas: MapAtlas | None = None,
) -> ScreenDialog:
    """Build accessible Tactical War & Armies screen from read-only RAM snapshot (Alt+Shift+T)."""
    overview = format_tactical_war_overview(tactical, atlas)
    zones: list[ScreenZone] = []

    def _proj_pt(wx: float, wz: float) -> ScreenPoint | None:
        if not tactical.vp_matrix or vp_w <= 0 or vp_h <= 0:
            return None
        pt = project_world_to_screen(tactical.vp_matrix, wx, 0.0, wz, vp_w, vp_h)
        return ScreenPoint(pt[0], pt[1]) if pt is not None else None

    army_nodes: list[WidgetNode] = []
    for a in tactical.armies:
        prov_lbl = resolve_province_label(a.province_key, a.province_id, atlas)
        pt = _proj_pt(a.world_x, a.world_z)
        lbl = format_army_entry(a, atlas)
        if pt is not None:
            lbl = f"{lbl}, visibile sullo schermo"
        army_nodes.append(
            WidgetNode(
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
                zone_key="tactical_armies",
            )
        )
    if army_nodes:
        zones.append(make_zone("tactical_armies", f"Armate ({len(army_nodes)})", army_nodes))

    siege_nodes: list[WidgetNode] = []
    for s in tactical.sieges:
        prov_lbl = resolve_province_label(s.province_key, s.province_id, atlas)
        pt = _proj_pt(s.world_x, s.world_z)
        lbl = format_siege_entry(s, atlas)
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

    combat_nodes: list[WidgetNode] = []
    for c in tactical.combats:
        prov_lbl = resolve_province_label(c.province_key, c.province_id, atlas)
        pt = _proj_pt(c.world_x, c.world_z)
        lbl = format_combat_entry(c, atlas)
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

    summary_node = WidgetNode(
        widget_id=0x74000001,
        name="tactical_overview_card",
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=overview,
        enabled=True,
        visible=True,
        interactive=False,
        zone_key="tactical_overview",
    )
    zones.append(make_zone("tactical_overview", "Riepilogo Partita", [summary_node]))

    return ScreenDialog(
        dialog_id=0x7000000,
        screen_key="tactical_war_panel",
        title="Guerra Tattica e Armate",
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=(overview,),
        raw_root_name="tactical_war_panel",
        summary_text=overview,
        active_shortcuts=(
            "Invio seleziona se in vista o centra provincia",
            "Shift più Invio invia ordine su mappa se in vista",
            "Alt più Shift più T per chiudere",
        ),
    )
