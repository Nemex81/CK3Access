# -*- coding: UTF-8 -*-
"""Dedicated classifiers for Title View, Elections, Laws, Claimants, History, Designate Heir, and Appointments."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_TABS,
    ROW_SORT_TOL_CARD_PX,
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
from .models import RawContainer, RawNode, ScreenDialog, ScreenZone, WidgetKind, WidgetNode
from .text_cleaner import clean_jomini_text
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

TITLES_AND_LAWS_SPECIALIZED_ROOTS: frozenset[str] = frozenset(
    {
        "title_view_window",
        "title_election",
        "title_add_law_window",
        "law_change_window",
        "claimants_window",
        "title_history_window",
        "designate_heir",
        "title_appointment",
    }
)

_TL_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "close_window_button", "button_back", "back_button", "cancel_button"}
)
_RE_GENERIC_OPTION_TL = re.compile(r"^opzione\s+\d+$", re.IGNORECASE)


def _strip_arrows_tl(text: str) -> str:
    txt = (text or "").strip()
    for arr in ("-" + ">", "<" + "-", chr(0x2192), chr(0x2190)):
        if arr in txt:
            txt = txt.replace(arr, ", ")
    return re.sub(r"\s*,\s*,+", ", ", re.sub(r"\s+", " ", txt)).strip(" ,;")


def _resolve_tl_label(w: WidgetNode, fallback_prefix: str, counters: dict[str, int]) -> WidgetNode:
    lbl = _strip_arrows_tl(clean_jomini_text(w.label))
    is_missing = w.interactive and ((not lbl) or bool(_RE_GENERIC_OPTION_TL.match(lbl)))
    if not is_missing:
        return w if lbl == w.label else replace(w, label=lbl)
    tip = _strip_arrows_tl(clean_jomini_text(w.tooltip))
    if tip and not _RE_GENERIC_OPTION_TL.match(tip):
        if len(tip) > 120:
            tip = tip[:120].rsplit(" ", 1)[0].strip(" ,;:") + "..."
        return replace(w, label=tip)
    idx = counters.get(fallback_prefix, 0) + 1
    counters[fallback_prefix] = idx
    return replace(w, label=f"{fallback_prefix} {idx}")


def _make_summary_card(container_id: int, summary: str, zone_key: str, salt: int = 0x7100) -> WidgetNode:
    return WidgetNode(
        widget_id=container_id ^ salt,
        name="title_summary_card",
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=f"Riepilogo: {summary}",
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
    )


def _extract_tl_summary(raw_nodes: tuple[RawNode, ...], title: str) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    title_low = title.strip().lower()
    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        txt = _strip_arrows_tl(clean_jomini_text(n.label))
        if not txt or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if n.name in ("header_text", "title") and txt.lower() == title_low:
            continue
        if len(txt) == 1 and txt in "+-:0":
            continue
        low = txt.lower()
        if low not in seen:
            seen.add(low)
            parts.append(txt)
        if len(parts) >= 8:
            break
    return ", ".join(parts)


def _is_close_or_nav_action(w: WidgetNode, *, allow_me: bool = False) -> bool:
    if w.scrollable:
        return False
    if w.name in _TL_CLOSE_NAMES:
        return True
    if allow_me and w.name == "button_me":
        return True
    return w.label.strip().lower() in ("chiudi", "indietro", "annulla")


def _is_filter_widget(w: WidgetNode) -> bool:
    lp = w.path.lower()
    ln = w.name.lower()
    return (
        w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN)
        or "window_character_filter" in lp
        or "hbox_list_sort_buttons" in lp
        or "sort_dropdown" in ln
        or any(tok in ln or tok in lp for tok in ("filter", "search", "sort"))
    )


def _classify_title_view_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dedicated semantic classifier for title_view_window (Tabs, Synth/Actions, De Jure, Holder/Succession)."""
    narratives = extract_narrative_texts(raw_nodes)
    title_name = ""
    tier_name = ""
    extra_header: list[str] = []
    dejure_cap_name = ""
    saw_dejure_cap_lbl = False
    succession_rule = ""
    holder_prefix = ""

    for n in raw_nodes:
        lp = n.path.lower()
        if (
            n.kind == WidgetKind.PORTRAIT
            and "/title_view_succession" not in lp
            and "/dejure_tab_contents/" not in lp
            and not holder_prefix
        ):
            holder_prefix = lp.rsplit("/", 1)[0]
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        txt = clean_jomini_text(n.label)
        if not txt or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if "/header_area/" in lp:
            if txt.endswith(":"):
                continue
            if not title_name:
                title_name = txt
            elif not tier_name and txt.lower() != title_name.lower():
                tier_name = txt
            elif len(extra_header) < 2 and txt not in extra_header:
                extra_header.append(txt)
        elif "/title_view_succession" in lp:
            if (
                not succession_rule
                and txt.lower() != "linea di successione"
                and ("successione del reame" in txt.lower() or "ereditat" in txt.lower() or len(txt) > 24)
            ):
                succession_rule = txt
        elif "/dejure_tab_contents/" not in lp:
            if "capitale de jure" in txt.lower():
                saw_dejure_cap_lbl = True
            elif saw_dejure_cap_lbl and not dejure_cap_name and not txt.endswith(":"):
                dejure_cap_name = txt
                saw_dejure_cap_lbl = False

    sum_parts: list[str] = [p for p in (title_name, tier_name) if p]
    sum_parts.extend(extra_header)
    if dejure_cap_name:
        sum_parts.append(f"Capitale De Jure: {dejure_cap_name}")
    if succession_rule:
        sum_parts.append(succession_rule)
    summary_text = ", ".join(sum_parts) or "Vista Titolo"

    tab_items: list[WidgetNode] = []
    title_actions: list[WidgetNode] = [
        WidgetNode(
            widget_id=container.container_id ^ 0x7171,
            name="title_summary_card",
            class_name="SummaryLabel",
            kind=WidgetKind.LABEL,
            label=f"Riepilogo: {summary_text}",
            enabled=True,
            visible=True,
            interactive=False,
            zone_key="title_actions",
        )
    ]
    dejure_items: list[WidgetNode] = []
    holder_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    counters: dict[str, int] = {}
    dejure_idx = 0
    heir_idx = 0
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "title_actions")
        lp = w.path.lower()
        lbl = clean_jomini_text(w.label)
        is_generic = (not lbl) or bool(_RE_GENERIC_OPTION_TL.match(lbl))

        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(_resolve_tl_label(w, "Scheda titolo", counters), zone_key="tabs"))
        elif _is_close_or_nav_action(w, allow_me=True):
            action_items.append(replace(w, zone_key="window_actions"))
        elif "/header_area/" in lp:
            if "/dejure_liege_grid/" in lp and w.kind == WidgetKind.BUTTON_GROUP:
                dejure_idx += 1
                dj_lbl = f"Titolo De Iure {dejure_idx}" if is_generic else lbl
                dejure_items.append(replace(w, label=dj_lbl, zone_key="dejure_and_vassals"))
            elif w.kind == WidgetKind.BUTTON_GROUP and is_generic:
                coa_lbl = f"Stemma: {title_name}" if title_name else "Stemma del Titolo"
                title_actions.append(replace(w, label=coa_lbl, zone_key="title_actions"))
            elif w.kind == WidgetKind.BUTTON and not w.name and "/cpdxguiflowcontainer/" in lp and is_generic:
                title_actions.append(replace(w, label="Fissa o rimuovi titolo", zone_key="title_actions"))
            elif w.kind == WidgetKind.BUTTON and not w.name and w.label.strip():
                title_actions.append(replace(w, label=f"Capitale della Contea: {lbl}", zone_key="title_actions"))
            elif w.interactive:
                title_actions.append(replace(_resolve_tl_label(w, "Azione titolo", counters), zone_key="title_actions"))
        elif "/dejure_tab_contents/" in lp or "/vassals_tab_contents/" in lp:
            if w.kind == WidgetKind.BUTTON_GROUP and "/cpdxguipushbutton/" in lp and is_generic:
                continue
            dejure_items.append(replace(_resolve_tl_label(w, "Titolo de iure o vassallo", counters), zone_key="dejure_and_vassals"))
        elif "/title_view_succession" in lp:
            if w.kind == WidgetKind.PORTRAIT:
                heir_idx += 1
                h_lbl = f"Erede in successione {heir_idx}" if (is_generic or lbl.lower().startswith("ritratto")) else lbl
                holder_items.append(replace(w, label=h_lbl, zone_key="holder_and_succession"))
            elif w.interactive or include_labels:
                holder_items.append(replace(_resolve_tl_label(w, "Successione titolo", counters), zone_key="holder_and_succession"))
        elif w.kind == WidgetKind.PORTRAIT:
            h_lbl = "Ritratto: Attuale Detentore" if (is_generic or lbl.lower().startswith("ritratto")) else lbl
            holder_items.append(replace(w, label=h_lbl, zone_key="holder_and_succession"))
        elif w.kind == WidgetKind.BUTTON_GROUP and is_generic:
            if (holder_prefix and holder_prefix in lp) or w.sort_y >= 1700.0:
                holder_items.append(replace(w, label="Stemma reame del detentore", zone_key="holder_and_succession"))
            else:
                cap_lbl = f"Stemma Capitale De Jure: {dejure_cap_name}" if dejure_cap_name else "Stemma Capitale De Jure"
                dejure_items.append(replace(w, label=cap_lbl, zone_key="dejure_and_vassals"))
        elif w.interactive:
            title_actions.append(replace(_resolve_tl_label(w, "Azione titolo", counters), zone_key="title_actions"))
        elif include_labels:
            holder_items.append(replace(w, label=lbl, zone_key="holder_and_succession"))

    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    title_actions.sort(key=lambda w: (0 if w.name == "title_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    dejure_items.sort(key=lambda w: (0 if w.kind == WidgetKind.BUTTON_GROUP and "Titolo De Iure" in w.label else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    sort_by_reading_order(holder_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    action_items.sort(key=lambda w: w.sort_x)

    zones: list[ScreenZone] = []
    if tab_items:
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if title_actions:
        zones.append(make_zone("title_actions", "Sintesi e Azioni Titolo", title_actions))
    if dejure_items:
        zones.append(make_zone("dejure_and_vassals", "Gerarchia De Iure e Baronie", dejure_items))
    if holder_items:
        zones.append(make_zone("holder_and_succession", "Detentore e Linea di Successione", holder_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    dyn_title = f"Vista Titolo: {title_name}" if title_name else (SCREEN_TITLES.get("title_view_window") or "Vista Titolo")
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="title_view_window",
        title=dyn_title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_title_election(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    summary: str,
) -> ScreenDialog:
    tab_items: list[WidgetNode] = []
    summary_items: list[WidgetNode] = []
    list_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if summary:
        summary_items.append(_make_summary_card(container.container_id, summary, "election_summary", salt=0x71E1))

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "election_summary")
        lp = w.path.lower()
        ln = w.name.lower()
        if w.kind == WidgetKind.TAB or ln in ("show_candidate_button", "show_electors_button"):
            tab_items.append(replace(_resolve_tl_label(w, "Vista elezione", counters), zone_key="tabs"))
        elif _is_close_or_nav_action(w):
            action_items.append(replace(w, zone_key="window_actions"))
        elif _is_filter_widget(w):
            filter_items.append(replace(_resolve_tl_label(w, "Filtro elezione", counters), zone_key="search_and_filters"))
        elif (
            "traits_grid_5" in lp
            or w.name in ("trait_icon", "rite_button")
            or (w.kind == WidgetKind.BUTTON_GROUP and any(seg in lp for seg in ("/candidates/", "/candiates_list/", "/electors/", "/electors_list/", "/characters_grid/")))
        ):
            grid_detail_items.append(replace(_resolve_tl_label(w, "Dettaglio candidato", counters), zone_key="character_grid_details"))
        elif any(seg in lp for seg in ("/candiates_list/", "/candidates/", "/electors_list/", "/electors/", "/characters_grid/")):
            list_items.append(replace(_resolve_tl_label(w, "Candidato o elettore", counters), zone_key="candidates_and_electors"))
        else:
            summary_items.append(replace(_resolve_tl_label(w, "Azione elezione", counters), zone_key="election_summary"))

    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    if summary_items and summary_items[0].name == "title_summary_card":
        head, tail = summary_items[:1], summary_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        summary_items = head + tail
    else:
        sort_by_reading_order(summary_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(list_items, row_tol_px=ROW_SORT_TOL_CARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if tab_items:
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if summary_items:
        zones.append(make_zone("election_summary", "Voto e Candidato Attuale", summary_items))
    if list_items:
        zones.append(make_zone("candidates_and_electors", "Candidati ed Elettori", list_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Tratti e Casate Candidati", grid_detail_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_title_add_law_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    summary: str,
) -> ScreenDialog:
    summary_items: list[WidgetNode] = []
    laws_items: list[WidgetNode] = []
    confirm_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if summary:
        summary_items.append(_make_summary_card(container.container_id, summary, "law_summary", salt=0x71A1))

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "available_laws")
        lp = w.path.lower()
        ln = w.name.lower()
        if _is_close_or_nav_action(w):
            action_items.append(replace(w, zone_key="window_actions"))
        elif ln == "add_law_button":
            confirm_items.append(replace(_resolve_tl_label(w, "Aggiungi legge", counters), zone_key="confirm_action"))
        elif "/laws_grid/" in lp or "/law_item/" in lp or "/laws/" in lp:
            laws_items.append(replace(_resolve_tl_label(w, "Legge titolo", counters), zone_key="available_laws"))
        elif "/title_info/" in lp or "/law_info/" in lp or not w.interactive:
            summary_items.append(replace(_resolve_tl_label(w, "Dettaglio legge", counters), zone_key="law_summary"))
        else:
            laws_items.append(replace(_resolve_tl_label(w, "Legge titolo", counters), zone_key="available_laws"))

    sort_by_reading_order(laws_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(confirm_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if summary_items:
        zones.append(make_zone("law_summary", "Titolo e Legge Selezionata", summary_items))
    if laws_items:
        zones.append(make_zone("available_laws", "Leggi Disponibili", laws_items))
    if confirm_items:
        zones.append(make_zone("confirm_action", "Conferma Legge", confirm_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_law_change_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    summary: str,
) -> ScreenDialog:
    tab_items: list[WidgetNode] = []
    laws_items: list[WidgetNode] = []
    voters_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if summary:
        laws_items.append(_make_summary_card(container.container_id, summary, "laws_list", salt=0x71C1))

    voter_portraits: list[tuple[float, float, str]] = [
        (n.sort_y, max(90.0, float(n.height or 0.0)), clean_jomini_text(n.label).split(",", 1)[0].strip())
        for n in enriched_nodes
        if n.kind == WidgetKind.PORTRAIT
    ]

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "laws_list")
        lp = w.path.lower()
        ln = w.name.lower()
        w_lbl_clean = w.label.strip()
        is_generic_btn = (not w_lbl_clean) or bool(_RE_GENERIC_OPTION_TL.match(w_lbl_clean))
        is_square_icon_btn = (
            w.kind == WidgetKind.BUTTON
            and not ln
            and is_generic_btn
            and (("/button_round" in lp) or (w.width <= 110.0 and w.height <= 110.0 and abs(w.width - w.height) <= 16.0))
            and any(abs(w.sort_y - py) <= max(140.0, ph * 1.8) for py, ph, _ in voter_portraits)
        )
        is_voter_card_ctrl = (
            w.kind == WidgetKind.BUTTON_GROUP
            or is_square_icon_btn
            or any(seg in lp for seg in ("/approving", "/dissenting", "powerful_vassal", "assembly_voting_member", "coa_house_tiny"))
        )
        if w.kind == WidgetKind.TAB or ln in ("proposed_law_tab", "other_laws_tab"):
            tab_items.append(replace(_resolve_tl_label(w, "Scheda leggi", counters), zone_key="tabs"))
        elif _is_close_or_nav_action(w):
            action_items.append(replace(w, zone_key="window_actions"))
        elif _is_filter_widget(w):
            filter_items.append(replace(_resolve_tl_label(w, "Filtro leggi", counters), zone_key="search_and_filters"))
        elif w.kind == WidgetKind.PORTRAIT or is_voter_card_ctrl:
            if w.kind == WidgetKind.BUTTON and is_generic_btn:
                who = ""
                best_dy = 1e9
                for py, ph, pname in voter_portraits:
                    dy = abs(w.sort_y - py)
                    if pname and dy <= max(140.0, ph * 1.8) and dy < best_dy:
                        best_dy = dy
                        who = pname
                base_v = f"Interazioni votante: {who}" if who else "Interazioni votante"
                voters_items.append(replace(w, label=base_v, zone_key="voters_and_stance"))
            else:
                v_prefix = "Casata votante" if w.kind == WidgetKind.BUTTON_GROUP else "Vassallo votante"
                voters_items.append(replace(_resolve_tl_label(w, v_prefix, counters), zone_key="voters_and_stance"))
        else:
            laws_items.append(replace(_resolve_tl_label(w, "Legge reame", counters), zone_key="laws_list"))

    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    if laws_items and laws_items[0].name == "title_summary_card":
        head, tail = laws_items[:1], laws_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        laws_items = head + tail
    else:
        sort_by_reading_order(laws_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(voters_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if tab_items:
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if laws_items:
        zones.append(make_zone("laws_list", "Leggi di Successione e Reame", laws_items))
    if voters_items:
        zones.append(make_zone("voters_and_stance", "Vassalli Favorevoli e Contrari", voters_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_claimants_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    summary: str,
) -> ScreenDialog:
    claimant_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if summary:
        claimant_items.append(_make_summary_card(container.container_id, summary, "claimants_list", salt=0x71D1))

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "claimants_list")
        lp = w.path.lower()
        if _is_close_or_nav_action(w):
            action_items.append(replace(w, zone_key="window_actions"))
        elif _is_filter_widget(w):
            filter_items.append(replace(_resolve_tl_label(w, "Ordinamento pretendenti", counters), zone_key="search_and_filters"))
        elif w.kind == WidgetKind.BUTTON_GROUP or w.name in ("trait_icon", "rite_button"):
            grid_detail_items.append(replace(_resolve_tl_label(w, "Casata o dettagli pretendente", counters), zone_key="character_grid_details"))
        else:
            w = _resolve_tl_label(w, "Pretendente", counters)
            if w.kind == WidgetKind.PORTRAIT and w.client_point is not None:
                row_lbls = [
                    _strip_arrows_tl(clean_jomini_text(rn.label))
                    for rn in raw_nodes
                    if not rn.interactive
                    and rn.kind == WidgetKind.LABEL
                    and rn.label.strip()
                    and abs(rn.sort_y - w.sort_y) <= 65.0
                ]
                row_txt = ", ".join(dict.fromkeys(t for t in row_lbls if t and t.lower() not in w.label.lower()))
                if row_txt:
                    w = replace(w, label=f"{w.label}, {row_txt}")
            claimant_items.append(replace(w, zone_key="claimants_list"))

    if claimant_items and claimant_items[0].name == "title_summary_card":
        head, tail = claimant_items[:1], claimant_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_CARD_PX)
        claimant_items = head + tail
    else:
        sort_by_reading_order(claimant_items, row_tol_px=ROW_SORT_TOL_CARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if claimant_items:
        zones.append(make_zone("claimants_list", "Pretendenti al Titolo", claimant_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Casate e Tratti Pretendenti", grid_detail_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_title_history_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    summary: str,
) -> ScreenDialog:
    history_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if summary:
        history_items.append(_make_summary_card(container.container_id, summary, "history_list", salt=0x7141))

    portrait_nodes = [
        n
        for n in enriched_nodes
        if n.kind == WidgetKind.PORTRAIT and "/characters_grid/" in n.path.lower()
    ]
    labels_by_portrait: dict[int, list[str]] = {p.widget_id: [] for p in portrait_nodes}
    if portrait_nodes:
        for rn in raw_nodes:
            if rn.interactive or rn.kind != WidgetKind.LABEL or not rn.label.strip():
                continue
            rlp = rn.path.lower()
            if "/characters_grid/" not in rlp:
                continue
            txt = _strip_arrows_tl(clean_jomini_text(rn.label))
            if not txt:
                continue
            nearest = min(portrait_nodes, key=lambda p: abs(rn.sort_y - p.sort_y))
            # Each widget_title_history_item is 160px tall with date at top (above portrait) and name/state beside portrait
            if abs(rn.sort_y - nearest.sort_y) <= 95.0:
                bucket = labels_by_portrait[nearest.widget_id]
                if txt.lower() not in {x.lower() for x in bucket}:
                    bucket.append(txt)

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "history_list")
        lp = w.path.lower()
        if _is_close_or_nav_action(w):
            action_items.append(replace(w, zone_key="window_actions"))
        elif "/characters_grid/" in lp and (w.name in ("trait_icon", "rite_button") or w.kind == WidgetKind.BUTTON_GROUP):
            grid_detail_items.append(replace(_resolve_tl_label(w, "Dettaglio detentore storico", counters), zone_key="character_grid_details"))
        else:
            w = _resolve_tl_label(w, "Detentore storico", counters)
            if w.kind == WidgetKind.PORTRAIT and w.widget_id in labels_by_portrait:
                row_lbls = [t for t in labels_by_portrait[w.widget_id] if t.lower() not in w.label.lower()]
                if row_lbls:
                    base_w = "" if w.label.lower().startswith("detentore storico") or w.label.lower() == "ritratto" else w.label
                    merged = ", ".join(([base_w] if base_w else []) + row_lbls)
                    w = replace(w, label=merged)
            history_items.append(replace(w, zone_key="history_list"))

    if history_items and history_items[0].name == "title_summary_card":
        head, tail = history_items[:1], history_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_CARD_PX)
        history_items = head + tail
    else:
        sort_by_reading_order(history_items, row_tol_px=ROW_SORT_TOL_CARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if history_items:
        zones.append(make_zone("history_list", "Cronologia Detentori", history_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Casate Detentori Storici", grid_detail_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_designate_heir(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    summary: str,
) -> ScreenDialog:
    heir_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    confirm_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if summary:
        heir_items.append(_make_summary_card(container.container_id, summary, "heir_selection", salt=0x71E9))

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "heir_selection")
        lp = w.path.lower()
        ln = w.name.lower()
        # enact_designate resides inside /close_designate/ in window_succession_designate_heir.gui, so match it BEFORE close actions
        if ln == "enact_designate":
            confirm_items.append(replace(_resolve_tl_label(w, "Designa erede", counters), zone_key="confirm_and_actions"))
        elif _is_close_or_nav_action(w):
            action_items.append(replace(w, zone_key="window_actions"))
        elif _is_filter_widget(w):
            filter_items.append(replace(_resolve_tl_label(w, "Filtro candidati erede", counters), zone_key="search_and_filters"))
        elif "/characters_grid/" in lp and (w.name in ("trait_icon", "rite_button") or w.kind == WidgetKind.BUTTON_GROUP):
            grid_detail_items.append(replace(_resolve_tl_label(w, "Dettaglio candidato erede", counters), zone_key="character_grid_details"))
        else:
            heir_items.append(replace(_resolve_tl_label(w, "Candidato erede", counters), zone_key="heir_selection"))

    if heir_items and heir_items[0].name == "title_summary_card":
        head, tail = heir_items[:1], heir_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_CARD_PX)
        heir_items = head + tail
    else:
        sort_by_reading_order(heir_items, row_tol_px=ROW_SORT_TOL_CARD_PX)
    sort_by_reading_order(confirm_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if heir_items:
        zones.append(make_zone("heir_selection", "Scelta Erede Designato", heir_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Tratti e Casate Candidati", grid_detail_items))
    if confirm_items:
        zones.append(make_zone("confirm_and_actions", "Conferma Designazione", confirm_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


_APPT_ACTION_DEFAULT_LABELS: dict[str, str] = {
    "support_candidacy": "Sostieni candidatura",
    "support_clerical": "Sostieni candidatura clericale",
    "increase_theocratic_heir_candidacy": "Aumenta candidatura erede teocratico",
    "influence_meritorious_career_interaction": "Influenza carriera meritoria",
    "influence_head_of_faith_candidacy_interaction": "Influenza candidatura capo della fede",
}


def _classify_title_appointment(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    summary: str,
) -> ScreenDialog:
    cand_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if summary:
        cand_items.append(_make_summary_card(container.container_id, summary, "appointment_candidates", salt=0x71F1))

    portrait_names: list[tuple[float, str]] = [
        (n.sort_y, clean_jomini_text(n.label).split(",", 1)[0].strip())
        for n in enriched_nodes
        if n.kind == WidgetKind.PORTRAIT and n.label.strip() and "/characters_grid/" in n.path.lower()
    ]

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "appointment_candidates")
        lp = w.path.lower()
        ln = w.name.lower()
        if _is_close_or_nav_action(w, allow_me=True):
            action_items.append(replace(w, zone_key="window_actions"))
        elif _is_filter_widget(w):
            filter_items.append(replace(_resolve_tl_label(w, "Filtro candidati nomina", counters), zone_key="search_and_filters"))
        elif "/characters_grid/" in lp and (w.name == "rite_button" or w.kind == WidgetKind.BUTTON_GROUP):
            grid_detail_items.append(replace(_resolve_tl_label(w, "Casata o fede candidato", counters), zone_key="character_grid_details"))
        else:
            if ln in _APPT_ACTION_DEFAULT_LABELS:
                base_lbl = w.label.strip()
                if (not base_lbl) or _RE_GENERIC_OPTION_TL.match(base_lbl):
                    base_lbl = _APPT_ACTION_DEFAULT_LABELS[ln]
                who = ""
                best_dy = 90.0
                for py, pname in portrait_names:
                    dy = abs(py - w.sort_y)
                    if pname and dy <= best_dy:
                        best_dy = dy
                        who = pname
                if who and who.lower() not in base_lbl.lower():
                    w = replace(w, label=f"{base_lbl}: {who}")
                else:
                    w = replace(w, label=base_lbl)
            cand_items.append(replace(_resolve_tl_label(w, "Candidato nomina", counters), zone_key="appointment_candidates"))

    if cand_items and cand_items[0].name == "title_summary_card":
        head, tail = cand_items[:1], cand_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_CARD_PX)
        cand_items = head + tail
    else:
        sort_by_reading_order(cand_items, row_tol_px=ROW_SORT_TOL_CARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if cand_items:
        zones.append(make_zone("appointment_candidates", "Candidati alla Nomina", cand_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Casate e Fede Candidati", grid_detail_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_titles_and_laws_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dispatch the 8 Title and Law screens to dedicated R6 semantic classifiers."""
    root = container.root_name
    if root == "title_view_window":
        return _classify_title_view_window(container, raw_nodes, enriched_nodes, include_labels)

    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or root.replace("_", " ").title()
    narratives = extract_narrative_texts(raw_nodes)
    summary = _extract_tl_summary(raw_nodes, title)

    if root == "title_election":
        return _classify_title_election(container, raw_nodes, enriched_nodes, include_labels, title, narratives, summary)
    if root == "title_add_law_window":
        return _classify_title_add_law_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, summary)
    if root == "law_change_window":
        return _classify_law_change_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, summary)
    if root == "claimants_window":
        return _classify_claimants_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, summary)
    if root == "title_history_window":
        return _classify_title_history_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, summary)
    if root == "designate_heir":
        return _classify_designate_heir(container, raw_nodes, enriched_nodes, include_labels, title, narratives, summary)
    return _classify_title_appointment(container, raw_nodes, enriched_nodes, include_labels, title, narratives, summary)
