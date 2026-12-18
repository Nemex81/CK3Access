# -*- coding: UTF-8 -*-
"""Semantic classifier for CK3 1.21 Florin Holding View and embedded District Sub-Window."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    ROW_SORT_TOL_STANDARD_PX,
    dedupe_texts,
    extract_narrative_texts,
    is_primary_meaningful,
    label_by_name,
    make_zone,
    map_shortcuts,
    node_to_widget,
    sort_by_reading_order,
)
from .models import RawContainer, RawNode, ScreenDialog, ScreenZone, WidgetKind, WidgetNode
from .text_cleaner import clean_jomini_text, resolve_fallback_label

_SUBWINDOW_MARKER = "/holding_view/cpdxguiwindow/"
_COUNTY_STATS_LABELS: tuple[str, ...] = (
    "Opinione popolare",
    "Controllo",
    "Prosperità",
    "Produzione",
    "Fabbisogni mercato",
)
_COUNTY_CONTROL_FALLBACK_IDX = 1
_HOLDING_SIDEBAR_OTHER_LABELS: tuple[str, ...] = (
    "Leve",
    "Resistenza epidemie",
    "Limite rifornimenti",
)
_HOLDING_ACTION_NAMES: frozenset[str] = frozenset(
    {
        "set_realm_capital_button",
        "set_county_capital_button",
        "toggle_find_vassal",
        "button_revoke_lease",
        "abandon_lands_button",
        "button_go_to",
        "button_back",
        "button_next",
        "button_close",
    }
)
_GENERIC_DISTRICT_LABELS: frozenset[str] = frozenset(
    {"distretto", "distretto non operativo", ""}
)
_RE_STAT_VAL = re.compile(r"^[+-]?\d+(?:[.,]\d+)?[KkMm]?%?$")
_RE_SLOT_RATIO = re.compile(r"^\d+\s*/\s*\d+$")
_RE_DURATION_ONLY = re.compile(r"^\d+\s*(?:mesi|mese|giorni|giorno|anni|anno|months?|days?|years?)$", re.IGNORECASE)
_CONSTRUCTION_BTN_MOD_MAP: dict[str, str] = {
    "costruzioni": "Avvia costruzione",
    "que.": "Accoda costruzione",
    "aggiornamento di queue": "Accoda miglioramento",
}
_DISTRICT_TRACK_BY_NAME: dict[str, str] = {
    "distretto delle gilde": "Urbano",
    "guild district": "Urbano",
    "sezione 3": "Urbano",
    "distretto del mercato": "Urbano",
    "distretto di mercato": "Urbano",
    "market district": "Urbano",
    "distretto portuale": "Urbano",
    "port district": "Urbano",
    "enclave religiosa": "Urbano",
    "religious enclave": "Urbano",
    "chiesa enclave": "Urbano",
    "church enclave": "Urbano",
    "distretto delle moschee": "Urbano",
    "mosque district": "Urbano",
    "distretto patrizio": "Urbano",
    "distretto dei genitori": "Urbano",
    "patrician district": "Urbano",
    "distretto dello svago": "Urbano",
    "distretto di intrattenimento": "Urbano",
    "entertainment district": "Urbano",
    "quartiere residenziale": "Urbano",
    "housing district": "Urbano",
    "urban housing district": "Urbano",
    "distretto della comunità religiosa": "Rurale",
    "religious community district": "Rurale",
    "distretto delle case signorili": "Rurale",
    "distretto delle case del maestro": "Rurale",
    "manor houses district": "Rurale",
    "distretto dei villaggi": "Rurale",
    "distretto di villaggio": "Rurale",
    "villages district": "Rurale",
}


def _annotate_district_track(label: str) -> str:
    """Append (Urbano) or (Rurale) to known regular district names idempotently."""
    clean = (label or "").strip()
    if not clean:
        return ""
    low = clean.lower()
    if "urbano" in low or "rurale" in low:
        return clean
    prefix = ""
    core = clean
    if low.startswith("distretto principale: "):
        prefix = clean[: len("Distretto Principale: ")]
        core = clean[len("Distretto Principale: ") :].strip()
    base = core.split(",", 1)[0].split(" (", 1)[0].strip()
    track = _DISTRICT_TRACK_BY_NAME.get(base.lower())
    if not track:
        return clean
    tail = core[len(base) :]
    return f"{prefix}{base} ({track}){tail}"


def _normalize_construction_btn_label(text: str) -> str:
    cleaned = clean_jomini_text(text)
    if not cleaned:
        return ""
    mapped = _CONSTRUCTION_BTN_MOD_MAP.get(cleaned.lower())
    return mapped if mapped is not None else cleaned


def _is_plausible_building_title(txt: str) -> bool:
    if not txt or len(txt) < 2 or len(txt) > 64 or ":" in txt:
        return False
    if _RE_STAT_VAL.match(txt) or _RE_SLOT_RATIO.match(txt) or _RE_DURATION_ONLY.match(txt):
        return False
    first = txt.lstrip()[0] if txt.lstrip() else ""
    if not first.isalpha():
        return False
    return True


def _is_subwindow_node(node: RawNode) -> bool:
    return _SUBWINDOW_MARKER in node.path.lower()


def _extract_county_stats(main_raw: tuple[RawNode, ...]) -> list[str]:
    stat_nodes = sorted(
        (
            n
            for n in main_raw
            if not n.interactive and "/county_stats/" in n.path.lower() and n.label.strip()
        ),
        key=lambda n: n.sort_x,
    )
    vals = [clean_jomini_text(n.label) for n in stat_nodes if clean_jomini_text(n.label)]
    if not vals:
        return []
    out: list[str] = []
    for i in range(min(3, len(vals))):
        out.append(f"{_COUNTY_STATS_LABELS[i]} {vals[i]}")
    tail = vals[3:]
    if len(tail) >= 2:
        out.append(f"Produzione {tail[0]}")
        out.append(f"Fabbisogni mercato {tail[1]}")
    elif len(tail) == 1:
        v = tail[0]
        lbl = "Fabbisogni mercato" if v.startswith("-") else "Produzione"
        out.append(f"{lbl} {v}")
    return out


def _extract_holding_sidebar_stats(main_raw: tuple[RawNode, ...]) -> tuple[list[str], str, str]:
    sidebar_nodes = [
        n
        for n in main_raw
        if not n.interactive and "/holding_stats_sidebar/" in n.path.lower() and n.label.strip()
    ]
    dev_val = ""
    tax_val = ""
    loot_val = ""
    soldiers_val = ""
    other_num: list[RawNode] = []
    terrain_texts: list[str] = []

    for n in sidebar_nodes:
        lp = n.path.lower()
        val = clean_jomini_text(n.label)
        if not val:
            continue
        val_low = val.lower()
        if "/cpdxguiicon/" in lp and not dev_val and _RE_STAT_VAL.match(val):
            dev_val = val
        elif "/tutorial_highlight_holding_view_taxes_box/" in lp:
            if not tax_val:
                tax_val = val[4:].strip() if val_low.startswith("oro ") else val
        elif "/tutorial_highlight_holding_view_loot_box/" in lp:
            if not loot_val:
                loot_val = val
        elif val_low.startswith("soldati ") and not soldiers_val:
            soldiers_num = val[8:].strip()
            if _RE_STAT_VAL.match(soldiers_num):
                soldiers_val = soldiers_num
            else:
                terrain_texts.append(val)
        elif _RE_STAT_VAL.match(val):
            other_num.append(n)
        else:
            terrain_texts.append(val)

    sort_by_reading_order(other_num, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    parts: list[str] = []
    if dev_val:
        parts.append(f"Dimensione insediamento {dev_val}")
    if tax_val:
        parts.append(f"Tasse {tax_val}")
    if soldiers_val:
        parts.append(f"Leve {soldiers_val}")
    other_labels = _HOLDING_SIDEBAR_OTHER_LABELS[1:] if soldiers_val else _HOLDING_SIDEBAR_OTHER_LABELS
    for lbl, node in zip(other_labels, other_num):
        parts.append(f"{lbl} {clean_jomini_text(node.label)}")
    if loot_val:
        # Place Bottino right after Leve when present for natural reading order
        ins_at = 3 if len(parts) >= 3 else len(parts)
        parts.insert(ins_at, f"Bottino {loot_val}")
    if terrain_texts:
        parts.append(f"Terreno {terrain_texts[0]}")
        for extra in terrain_texts[1:]:
            parts.append(extra)

    market_raw = next(
        (
            clean_jomini_text(n.label)
            for n in main_raw
            if n.name == "county_view_market_button" and n.label.strip()
        ),
        "",
    )
    if market_raw:
        market_clean = clean_jomini_text(f"Mercato {market_raw}")
        parts.append(market_clean)
        market_raw = market_clean[8:].strip() if market_clean.lower().startswith("mercato ") else market_raw
    return parts, market_raw, (terrain_texts[0] if terrain_texts else "")


def _is_generic_district_label(text: str) -> bool:
    low = text.strip().lower()
    return low in _GENERIC_DISTRICT_LABELS or low.startswith("slot edificio")


def _match_district_progress(node: RawNode, inn: RawNode | None, progress_nodes: list[RawNode]) -> str:
    if not progress_nodes:
        return ""
    paths = [p.lower() for p in (node.path, inn.path if inn is not None else "") if p]
    for pn in progress_nodes:
        plp = pn.path.lower()
        if any(plp.startswith(base.rsplit("/", 1)[0] + "/") or plp.startswith(base + "/") for base in paths):
            return clean_jomini_text(pn.label)
        if (node.sort_x or node.sort_y) and abs(pn.sort_x - node.sort_x) < 48.0 and abs(pn.sort_y - node.sort_y) < 48.0:
            return clean_jomini_text(pn.label)
    return ""


def _dedupe_and_label_districts(
    area_nodes: list[RawNode],
    progress_nodes: list[RawNode] | None = None,
) -> list[WidgetNode]:
    outer_candidates: list[RawNode] = []
    inner_buttons: list[RawNode] = []
    extra_cancel_buttons: list[RawNode] = []
    for n in area_nodes:
        if n.name in ("district_button", "non_operational_district_button"):
            inner_buttons.append(n)
        elif n.name in ("cancel_district_item", "abort_button") or "/widget_cancel_district_construction_button/" in n.path.lower():
            extra_cancel_buttons.append(n)
        else:
            outer_candidates.append(n)

    matched_inner: dict[int, RawNode] = {}
    used_inner_ids: set[int] = set()
    for outer in outer_candidates:
        best_inner: RawNode | None = None
        best_rank = (-1, -1)
        for inn in inner_buttons:
            if inn.widget_id in used_inner_ids:
                continue
            path_match = inn.path.startswith(outer.path + "/")
            xy_match = abs(inn.sort_x - outer.sort_x) < 12.0 and abs(inn.sort_y - outer.sort_y) < 12.0
            no_coords = outer.sort_x == 0.0 and outer.sort_y == 0.0 and inn.sort_x == 0.0 and inn.sort_y == 0.0
            if not ((path_match and (xy_match or no_coords)) or xy_match):
                continue
            rank = (2 if (path_match and xy_match) else (1 if path_match else 0), len(outer.path) if path_match else 0)
            if rank > best_rank:
                best_inner = inn
                best_rank = rank
        if best_inner is not None:
            matched_inner[outer.widget_id] = best_inner
            used_inner_ids.add(best_inner.widget_id)

    merged_nodes: list[RawNode] = []
    for outer in outer_candidates:
        inn = matched_inner.get(outer.widget_id)
        if inn is not None:
            merged_nodes.append(
                replace(
                    outer,
                    enabled=inn.enabled,
                    selected=outer.selected or inn.selected,
                    client_point=inn.client_point or outer.client_point,
                )
            )
        else:
            merged_nodes.append(outer)
    for inn in inner_buttons:
        if inn.widget_id not in used_inner_ids:
            merged_nodes.append(inn)

    sort_by_reading_order(merged_nodes, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    prog_list = progress_nodes or []
    result: list[WidgetNode] = []
    reg_idx = 0
    misc_idx = 0
    for n in merged_nodes:
        inn = matched_inner.get(n.widget_id)
        lp = n.path.lower()
        orig = clean_jomini_text(n.label)
        inn_lbl = clean_jomini_text(inn.label) if inn else ""

        if not _is_generic_district_label(orig):
            lbl = orig
        elif not _is_generic_district_label(inn_lbl):
            lbl = inn_lbl
        elif n.name and resolve_fallback_label(n.name):
            lbl = resolve_fallback_label(n.name)
        elif "/regular_districts" in lp:
            reg_idx += 1
            lbl = f"Distretto Regolare {reg_idx}"
        else:
            misc_idx += 1
            lbl = f"Slot Distretto {misc_idx}"

        lbl = _annotate_district_track(lbl)
        is_non_op = n.name == "non_operational_district_button" or (
            inn is not None and inn.name == "non_operational_district_button"
        )
        if is_non_op and "non operativo" not in lbl.lower():
            lbl = f"{lbl} (non operativo)"
        prog_txt = _match_district_progress(n, inn, prog_list)
        if prog_txt and prog_txt.lower() not in lbl.lower():
            lbl = f"{lbl}, {prog_txt}"
        result.append(node_to_widget(n, "districts_and_buildings", lbl))
    for cb in extra_cancel_buttons:
        cb_lbl = clean_jomini_text(cb.label) or resolve_fallback_label(cb.name) or "Annulla costruzione distretto"
        result.append(node_to_widget(cb, "districts_and_buildings", cb_lbl))
    return result


def _format_main_holding_district(node: RawNode) -> WidgetNode:
    orig = clean_jomini_text(node.label)
    parts = [p.strip() for p in orig.split(",") if p.strip()]
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        lbl = f"Distretto Principale: Fortezza {parts[0]}, Guarnigione {parts[1]}"
    elif orig:
        lbl = _annotate_district_track(f"Distretto Principale: {orig}")
    else:
        lbl = "Distretto Principale"
    return node_to_widget(node, "districts_and_buildings", lbl)


def _build_holding_dialog(
    container: RawContainer,
    main_raw: tuple[RawNode, ...],
    main_enriched: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    county_name = next(
        (
            clean_jomini_text(n.label)
            for n in main_raw
            if not n.interactive and "/county_header/" in n.path.lower() and n.label.strip()
        ),
        "",
    )
    your_county = label_by_name(main_raw, "your_county")
    county_info_groups = [
        clean_jomini_text(n.label)
        for n in main_raw
        if n.kind == WidgetKind.BUTTON_GROUP
        and "/county_info/" in n.path.lower()
        and "/holder_info/" not in n.path.lower()
        and n.label.strip()
    ]
    acceptance = next(
        (
            clean_jomini_text(n.label)
            for n in main_raw
            if not n.interactive and "/county_info/" in n.path.lower() and "%" in n.label
        ),
        "",
    )
    culture_name = county_info_groups[0] if len(county_info_groups) >= 1 else ""
    faith_name = county_info_groups[1] if len(county_info_groups) >= 2 else ""
    county_stats = _extract_county_stats(main_raw)

    holding_headers = [
        clean_jomini_text(n.label)
        for n in main_raw
        if not n.interactive
        and "/holding_info/" in n.path.lower()
        and "/holding_stats_sidebar/" not in n.path.lower()
        and "/holding_view_buildings_area/" not in n.path.lower()
        and n.label.strip()
    ]
    sidebar_stats, _, _ = _extract_holding_sidebar_stats(main_raw)
    new_holding_prog = next(
        (
            clean_jomini_text(n.label)
            for n in main_raw
            if not n.interactive
            and n.label.strip()
            and ("progressbar" in n.class_name.lower() or n.name == "constructing_holding_progress")
            and "/holding_view_buildings_area/" not in n.path.lower()
        ),
        "",
    )
    area_progress_nodes = [
        n
        for n in main_raw
        if not n.interactive
        and n.label.strip()
        and "/holding_view_buildings_area/" in n.path.lower()
        and ("progressbar" in n.class_name.lower() or "progress" in n.name.lower() or "%" in n.label)
    ]

    county_parts = [p for p in (county_name, your_county) if p]
    if culture_name:
        cult_txt = f"Cultura {culture_name} {acceptance}".strip()
        county_parts.append(cult_txt)
    if faith_name:
        county_parts.append(f"Fede {faith_name}")
    county_parts.extend(county_stats)

    holding_parts: list[str] = list(dict.fromkeys(holding_headers[:2]))
    holding_parts.extend(sidebar_stats)
    if new_holding_prog and new_holding_prog.lower() not in " ".join(holding_parts).lower():
        holding_parts.append(new_holding_prog)

    info_items: list[WidgetNode] = []
    if county_parts:
        info_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0xA010,
                name="county_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Contea: {', '.join(county_parts)}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="county_and_holding_info",
            )
        )
    if holding_parts:
        info_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0xA011,
                name="holding_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Possedimento: {', '.join(holding_parts)}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="county_and_holding_info",
            )
        )

    # Dedicated inspectable anchor(s) for county_control_cooltip inserted AFTER the two summary cards
    stat_cards = sorted(
        (n for n in main_enriched if n.name in ("county_control_widget", "county_stat_card") and n.interactive),
        key=lambda n: n.sort_x,
    )
    stat_card_labels: dict[int, str] = {}
    if stat_cards:
        explicit_ctrl = [n for n in stat_cards if n.name == "county_control_widget"]
        if explicit_ctrl:
            for cnode in explicit_ctrl:
                val = clean_jomini_text(cnode.label)
                stat_card_labels[cnode.widget_id] = f"Controllo contea: {val}" if val else "Controllo contea"
        else:
            for idx, cnode in enumerate(stat_cards):
                val = clean_jomini_text(cnode.label)
                if idx == _COUNTY_CONTROL_FALLBACK_IDX or (len(stat_cards) == 1):
                    stat_card_labels[cnode.widget_id] = f"Controllo contea: {val}" if val else "Controllo contea"
                elif idx == 0:
                    stat_card_labels[cnode.widget_id] = f"Opinione popolare contea: {val}" if val else "Opinione popolare contea"
                elif idx == 2:
                    stat_card_labels[cnode.widget_id] = f"Prosperità contea: {val}" if val else "Prosperità contea"
        # Put Controllo contea first immediately after the two summary cards
        ctrl_cards = [n for n in stat_cards if stat_card_labels.get(n.widget_id, "").startswith("Controllo contea")]
        other_cards = [n for n in stat_cards if n not in ctrl_cards]
        for cnode in ctrl_cards + other_cards:
            lbl = stat_card_labels.get(cnode.widget_id, "")
            if lbl:
                info_items.append(node_to_widget(replace(cnode, has_tooltip=True), "county_and_holding_info", lbl))

    area_raw: list[RawNode] = []
    tab_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    district_items: list[WidgetNode] = []
    seen_county_group = 0
    dejure_idx = 0
    holding_tab_idx = 0
    primary_holding_name = holding_headers[0] if holding_headers else ""

    for n in main_enriched:
        if not is_primary_meaningful(n, include_labels):
            continue
        if n.name in ("county_control_widget", "county_stat_card"):
            continue
        lp = n.path.lower()
        base_clean = clean_jomini_text(n.label)
        is_generic = (not base_clean) or base_clean.lower().startswith("opzione ")
        if n.kind == WidgetKind.TAB:
            tab_items.append(node_to_widget(n, "tabs"))
        elif (
            n.kind == WidgetKind.BUTTON
            and not n.name
            and "/holding_info/cpdxguihboxlayout/cpdxguihboxlayout/cpdxguipushbutton" in lp
        ):
            holding_tab_idx += 1
            tab_lbl = f"Possedimento {holding_tab_idx}" if is_generic else base_clean
            tab_items.append(replace(node_to_widget(n, "tabs", tab_lbl), kind=WidgetKind.TAB))
        elif n.name in _HOLDING_ACTION_NAMES:
            lbl = "Chiudi vista contea" if n.name == "button_close" else ""
            action_items.append(node_to_widget(n, "window_actions", lbl))
        elif n.name == "holding_district_button_tutorial_uses_this":
            district_items.append(_format_main_holding_district(n))
        elif n.name in ("construct_holding", "cancel_construct_holding"):
            h_lbl = base_clean or resolve_fallback_label(n.name) or n.name
            district_items.append(node_to_widget(n, "districts_and_buildings", h_lbl))
        elif "/holding_view_buildings_area/" in lp and n.interactive:
            area_raw.append(n)
        elif n.name == "county_view_market_button":
            mkt_lbl = f"Mercato contea: posizione {base_clean}" if base_clean else "Mercato contea"
            info_items.append(node_to_widget(n, "county_and_holding_info", mkt_lbl))
        elif n.kind == WidgetKind.BUTTON_GROUP and "/holder_info/" in lp:
            holder_lbl = "Stemma reame del detentore" if is_generic else f"Reame detentore: {base_clean}"
            info_items.append(node_to_widget(n, "county_and_holding_info", holder_lbl))
        elif n.kind == WidgetKind.BUTTON_GROUP and "/county_info/" in lp and "/holder_info/" not in lp:
            seen_county_group += 1
            if seen_county_group == 1:
                lbl = f"Cultura contea: {base_clean} {acceptance}".strip() if base_clean else "Cultura contea"
            else:
                lbl = f"Fede contea: {base_clean}" if base_clean else "Fede contea"
            info_items.append(node_to_widget(n, "county_and_holding_info", lbl))
        elif "/county_header/" in lp and n.interactive and is_generic:
            if n.kind == WidgetKind.BUTTON_GROUP:
                hdr_lbl = f"Stemma: {county_name}" if county_name else "Stemma della Contea"
                info_items.append(node_to_widget(n, "county_and_holding_info", hdr_lbl))
            elif n.kind == WidgetKind.BUTTON and not n.name:
                info_items.append(node_to_widget(n, "county_and_holding_info", "Personalizza nome e stemma contea"))
            else:
                info_items.append(node_to_widget(n, "county_and_holding_info"))
        elif (
            "/county_header/" not in lp
            and "/county_info/" not in lp
            and "/holding_info/" not in lp
            and n.kind == WidgetKind.BUTTON_GROUP
            and is_generic
        ):
            dejure_idx += 1
            info_items.append(node_to_widget(n, "county_and_holding_info", f"Titolo De Iure {dejure_idx}"))
        elif "/holding_info/" in lp and "/holding_stats_sidebar/" not in lp and n.interactive and is_generic:
            if n.kind == WidgetKind.BUTTON_GROUP and not n.name:
                h_lbl = f"Stemma possedimento: {primary_holding_name}" if primary_holding_name else "Stemma del possedimento"
                info_items.append(node_to_widget(n, "county_and_holding_info", h_lbl))
            elif n.kind == WidgetKind.BUTTON and not n.name:
                if lp.endswith("/cpdxguihboxlayout/cpdxguiwidget/cpdxguipushbutton"):
                    info_items.append(node_to_widget(n, "county_and_holding_info", "Fissa o rimuovi provincia"))
                elif lp.endswith("/cpdxguihboxlayout/cpdxguipushbutton"):
                    info_items.append(node_to_widget(n, "county_and_holding_info", "Personalizza nome possedimento"))
                else:
                    info_items.append(node_to_widget(n, "county_and_holding_info"))
            else:
                info_items.append(node_to_widget(n, "county_and_holding_info"))
        elif "/holding_stats_sidebar/" in lp or "/county_info/" in lp or "/county_header/" in lp:
            if n.interactive:
                info_items.append(node_to_widget(n, "county_and_holding_info"))
            elif include_labels and "/county_stats/" not in lp and "/holding_stats_sidebar/" not in lp:
                if base_clean and not _RE_STAT_VAL.match(base_clean):
                    info_items.append(node_to_widget(n, "county_and_holding_info"))
        else:
            if n.interactive or (base_clean and not _RE_STAT_VAL.match(base_clean) and not _RE_SLOT_RATIO.match(base_clean)):
                info_items.append(node_to_widget(n, "county_and_holding_info"))

    district_items.extend(_dedupe_and_label_districts(area_raw, area_progress_nodes))
    tab_items.sort(key=lambda w: w.sort_x)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if info_items:
        zones.append(make_zone("county_and_holding_info", "Sintesi Contea e Possedimento", info_items))
    if district_items:
        zones.append(make_zone("districts_and_buildings", "Distretti e Costruzioni", district_items))
    if tab_items:
        zones.append(make_zone("tabs", "Possedimenti della Contea", tab_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Contea e Finestra", action_items))

    summary_parts = [county_name] if county_name else []
    summary_parts.extend(county_stats[:3])
    if holding_headers:
        summary_parts.append(holding_headers[0])
    summary_parts.extend(sidebar_stats[:4])

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="holding_view",
        title="Vista Contea e Dominio",
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(main_raw),
        raw_root_name=container.root_name,
        summary_text=", ".join(p for p in summary_parts if p) or "Vista Contea e Dominio",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_subwindow_button_label(node: RawNode, building_name: str, grid_idx: int, track_idx: int, cost_time: str) -> tuple[str, int, int]:
    lp = node.path.lower()
    orig = _normalize_construction_btn_label(node.label)
    orig_low = orig.lower()
    if node.name == "construct_building_tutorial_uses_this":
        return "Slot vuoto: costruisci nuovo edificio", grid_idx, track_idx
    if (
        "/main_construction_button/" in lp
        or "miglioramento" in orig_low
        or "costruisci" in orig_low
        or orig_low in ("avvia costruzione", "accoda costruzione", "accoda miglioramento", "migliora", "costruisci", "start construction", "construct", "upgrade")
    ):
        if orig and building_name and building_name.lower() not in orig_low:
            suffix = f" ({cost_time})" if cost_time else ""
            return f"{orig}: {building_name}{suffix}", grid_idx, track_idx
        return orig or "Costruisci o migliora edificio", grid_idx, track_idx
    if node.name == "abort_button":
        lbl = f"Annulla costruzione: {building_name}" if building_name else "Annulla costruzione"
        return lbl, grid_idx, track_idx
    if node.name == "demolish_button":
        lbl = f"Demolisci edificio: {building_name}" if building_name else "Demolisci edificio"
        return lbl, grid_idx, track_idx
    if node.name == "current_building":
        real_cur = orig if (orig and orig_low not in ("edificio", "livello edificio attuale", "current_building")) else building_name
        lbl = f"Livello edificio attuale: {real_cur}" if real_cur else "Livello edificio attuale"
        return lbl, grid_idx, track_idx
    if node.name == "next_building":
        real_next = orig if (orig and orig_low not in ("edificio", "livello edificio successivo", "next_building")) else ""
        lbl = f"Livello edificio successivo: {real_next}" if real_next else "Livello edificio successivo"
        return lbl, grid_idx, track_idx
    if node.name == "track_icon":
        track_idx += 1
        return f"Traccia potenziamento livello {track_idx}", grid_idx, track_idx
    if node.name == "building_button":
        is_real_orig = bool(orig and orig_low not in ("edificio", "building_button", "slot edificio"))
        if "/buildings_grid/" in lp:
            if is_real_orig:
                return orig, grid_idx, track_idx
            grid_idx += 1
            return f"Slot edificio nel distretto {grid_idx}", grid_idx, track_idx
        real_b = orig if is_real_orig else building_name
        lbl = f"Edificio del distretto selezionato: {real_b}" if real_b else "Edificio del distretto selezionato"
        return lbl, grid_idx, track_idx
    if orig:
        return orig, grid_idx, track_idx
    return resolve_fallback_label(node.name) or node.name or "Controllo distretto", grid_idx, track_idx


def _build_selection_mode_dialog(
    container: RawContainer,
    sub_raw: tuple[RawNode, ...],
    sub_enriched: tuple[RawNode, ...],
    mode_kind: str,
    dist_name: str,
    building_name: str,
    cost_parts: list[str],
    detail_texts: list[str],
) -> ScreenDialog:
    is_district_mode = mode_kind == "district"
    cand_frag = "/potential_district_icons/" if is_district_mode else "/potential_building_icons/"
    detail_zone_key = "district_selection_detail" if is_district_mode else "building_selection_detail"
    detail_zone_title = (
        "Dettaglio Distretto Selezionato e Conferma"
        if is_district_mode
        else "Dettaglio Edificio Selezionato e Conferma"
    )
    cand_zone_key = "potential_districts" if is_district_mode else "potential_buildings"
    cand_zone_title = "Distretti Disponibili" if is_district_mode else "Edifici Disponibili"

    cand_nodes: list[RawNode] = []
    other_nodes: list[RawNode] = []
    action_items: list[WidgetNode] = []
    for n in sub_enriched:
        if not n.interactive:
            continue
        clean_lbl = clean_jomini_text(n.label)
        if n.name == "level_icon" or (not n.name and _RE_SLOT_RATIO.match(clean_lbl)):
            continue
        if n.name == "button_close":
            action_items.append(node_to_widget(n, "window_actions", "Chiudi pannello distretto"))
        elif n.name == "button_back":
            action_items.append(node_to_widget(n, "window_actions", "Indietro pannello distretto"))
        elif (
            cand_frag in n.path.lower()
            and n.name != "collapse_future_buildings"
            and "/collapse_future_buildings/" not in n.path.lower()
        ):
            cand_nodes.append(n)
        else:
            other_nodes.append(n)

    sort_by_reading_order(cand_nodes, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    cand_items: list[WidgetNode] = []
    selected_name = ""
    for idx, n in enumerate(cand_nodes, start=1):
        lbl = clean_jomini_text(n.label)
        if not lbl or lbl.lower().startswith("opzione ") or lbl.lower().startswith("slot edificio"):
            lbl = f"{'Distretto disponibile' if is_district_mode else 'Edificio disponibile'} {idx}"
        elif is_district_mode:
            lbl = _annotate_district_track(lbl)
        if n.selected and not selected_name:
            selected_name = lbl
        cand_items.append(node_to_widget(n, cand_zone_key, lbl))

    active_target = selected_name or (_annotate_district_track(building_name) if is_district_mode else building_name)
    cost_time = ", ".join(cost_parts)
    summary_parts = [dist_name]
    if active_target:
        summary_parts.append(f"Selezionato: {active_target}")
    if cost_time:
        summary_parts.append(cost_time)
    for dt in detail_texts:
        cmp_dt = _annotate_district_track(dt) if is_district_mode else dt
        if dt != active_target and cmp_dt != active_target and dt not in summary_parts:
            summary_parts.append(dt)

    detail_items: list[WidgetNode] = [
        WidgetNode(
            widget_id=container.container_id ^ 0xB010,
            name="holding_district_summary_card",
            class_name="SummaryLabel",
            kind=WidgetKind.LABEL,
            label=f"Riepilogo Selezione: {', '.join(p for p in summary_parts if p)}",
            enabled=True,
            visible=True,
            interactive=False,
            zone_key=detail_zone_key,
        )
    ]

    confirm_btns: list[WidgetNode] = []
    extra_btns: list[WidgetNode] = []
    fold_btns: list[WidgetNode] = []
    for n in other_nodes:
        lp = n.path.lower()
        orig = _normalize_construction_btn_label(n.label)
        orig_low = orig.lower()
        if n.name == "collapse_future_buildings" or "/collapse_future_buildings/" in lp:
            fold_btns.append(node_to_widget(n, cand_zone_key, orig or "Mostra o nascondi edifici futuri"))
            continue
        is_confirm = (
            "/main_construction_button/" in lp
            or orig_low.startswith("avvia costruzione")
            or orig_low.startswith("accoda")
            or orig_low.startswith("costruisci")
            or "sponsorizza" in orig_low
            or orig_low in ("start construction", "construct", "queue construction")
        )
        if is_confirm:
            if active_target and active_target.lower() not in orig_low:
                suffix = f" ({cost_time})" if cost_time else ""
                lbl = f"{orig}: {active_target}{suffix}"
            else:
                lbl = orig or "Avvia costruzione"
            confirm_btns.append(node_to_widget(n, detail_zone_key, lbl))
        else:
            lbl = orig or resolve_fallback_label(n.name) or n.name or "Opzione costruzione"
            extra_btns.append(node_to_widget(n, detail_zone_key, lbl))

    sort_by_reading_order(confirm_btns, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    detail_items.extend(confirm_btns)
    detail_items.extend(extra_btns)
    cand_items.extend(fold_btns)

    zones: list[ScreenZone] = []
    if cand_items:
        zones.append(make_zone(cand_zone_key, cand_zone_title, cand_items))
    zones.append(make_zone(detail_zone_key, detail_zone_title, detail_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Pannello Distretto", action_items))

    short_summary = ", ".join(p for p in (dist_name, active_target, cost_time) if p)
    return ScreenDialog(
        dialog_id=container.container_id ^ 0xD157,
        screen_key="holding_district_view",
        title="Scelta Nuovo Distretto" if is_district_mode else "Scelta Nuovo Edificio",
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=dedupe_texts([dist_name] + detail_texts + cost_parts),
        raw_root_name=container.root_name,
        summary_text=short_summary or dist_name,
        active_shortcuts=(),
    )


def _build_district_subwindow_dialog(
    container: RawContainer,
    sub_raw: tuple[RawNode, ...],
    sub_enriched: tuple[RawNode, ...],
) -> ScreenDialog | None:
    if not any(n.interactive for n in sub_enriched):
        return None

    dist_name = _annotate_district_track(label_by_name(sub_raw, "header_text") or "Distretto")
    slot_ratio = ""
    cost_parts: list[str] = []
    building_name = ""
    detail_texts: list[str] = []
    progress_texts: list[str] = []

    for n in sub_raw:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        if n.name == "header_text":
            continue
        txt = clean_jomini_text(n.label)
        if not txt:
            continue
        if "progressbar" in n.class_name.lower() or n.name in ("construct_progressbar", "building_progressbar"):
            if txt not in progress_texts:
                progress_texts.append(txt)
            continue
        if _RE_SLOT_RATIO.match(txt) and not slot_ratio:
            slot_ratio = txt
        elif any(txt.lower().startswith(p) for p in ("oro ", "prestigio ", "pietà ", "tempo ")):
            cost_parts.append(txt)
        else:
            if n.name != "district_type_subheader" and not building_name and _is_plausible_building_title(txt):
                building_name = txt
            if txt not in detail_texts:
                detail_texts.append(txt)

    all_sub = sub_raw + sub_enriched
    if any("/potential_district_icons/" in n.path.lower() or "/vbox_construct_new_district/" in n.path.lower() for n in all_sub):
        return _build_selection_mode_dialog(
            container, sub_raw, sub_enriched, "district", dist_name, building_name, cost_parts, detail_texts
        )
    if any("/potential_building_icons/" in n.path.lower() or "/vbox_construct_new_building/" in n.path.lower() for n in all_sub):
        return _build_selection_mode_dialog(
            container, sub_raw, sub_enriched, "building", dist_name, building_name, cost_parts, detail_texts
        )

    cost_time = ", ".join(cost_parts)
    summary_parts = [dist_name]
    if building_name:
        summary_parts.append(building_name)
    if slot_ratio:
        summary_parts.append(f"Spazi edificio {slot_ratio}")
    summary_parts.extend(progress_texts)
    if cost_time:
        summary_parts.append(cost_time)
    for dt in detail_texts:
        if dt != building_name:
            summary_parts.append(dt)
    summary_card_text = ", ".join(summary_parts)

    primary_build: list[WidgetNode] = []
    other_controls: list[WidgetNode] = []
    grid_controls: list[WidgetNode] = []
    level_track_controls: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    grid_idx = 0
    track_idx = 0

    for n in sub_enriched:
        if not n.interactive:
            continue
        clean_lbl = clean_jomini_text(n.label)
        if n.name == "level_icon" or (not n.name and _RE_SLOT_RATIO.match(clean_lbl)):
            continue
        if n.name == "button_close":
            action_items.append(node_to_widget(n, "window_actions", "Chiudi pannello distretto"))
            continue
        if n.name == "button_back":
            action_items.append(node_to_widget(n, "window_actions", "Indietro pannello distretto"))
            continue
        lp = n.path.lower()
        lbl, grid_idx, track_idx = _classify_subwindow_button_label(n, building_name, grid_idx, track_idx, cost_time)
        lbl_low = lbl.lower()
        if "/buildings_grid/" in lp or n.name == "construct_building_tutorial_uses_this":
            grid_controls.append(node_to_widget(n, "building_construction", lbl))
        elif n.name in ("current_building", "next_building", "track_icon"):
            level_track_controls.append(node_to_widget(n, "level_track", lbl))
        elif (
            "/main_construction_button/" in lp
            or "miglioramento" in lbl_low
            or lbl_low.startswith(("avvia costruzione", "accoda costruzione", "accoda miglioramento", "annulla costruzione"))
        ):
            primary_build.append(node_to_widget(n, "building_construction", lbl))
        else:
            other_controls.append(node_to_widget(n, "building_construction", lbl))

    sort_by_reading_order(other_controls, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(grid_controls, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    construction_items: list[WidgetNode] = [
        WidgetNode(
            widget_id=container.container_id ^ 0xB010,
            name="holding_district_summary_card",
            class_name="SummaryLabel",
            kind=WidgetKind.LABEL,
            label=f"Riepilogo Distretto: {summary_card_text}",
            enabled=True,
            visible=True,
            interactive=False,
            zone_key="building_construction",
        )
    ]
    construction_items.extend(primary_build)
    construction_items.extend(grid_controls)
    construction_items.extend(other_controls)

    zones: list[ScreenZone] = [
        make_zone("building_construction", "Edificio Selezionato e Costruzione", construction_items)
    ]
    if level_track_controls:
        zones.append(make_zone("level_track", "Traccia Livelli e Dettagli", level_track_controls))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Pannello Distretto", action_items))

    short_summary = ", ".join(p for p in (dist_name, building_name, cost_time) if p)
    return ScreenDialog(
        dialog_id=container.container_id ^ 0xD157,
        screen_key="holding_district_view",
        title=f"Distretto: {dist_name}" if not dist_name.lower().startswith("distretto") else dist_name,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=dedupe_texts([dist_name] + progress_texts + detail_texts + cost_parts),
        raw_root_name=container.root_name,
        summary_text=short_summary or dist_name,
        active_shortcuts=(),
    )


def classify_holding_and_district_views(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> list[tuple[int, ScreenDialog]]:
    """Split holding_view into Vista Contea and foreground Costruzione Distretto when open."""
    sub_raw = tuple(n for n in raw_nodes if _is_subwindow_node(n))
    main_raw = tuple(n for n in raw_nodes if not _is_subwindow_node(n))
    sub_enriched = tuple(n for n in enriched_nodes if _is_subwindow_node(n))
    main_enriched = tuple(n for n in enriched_nodes if not _is_subwindow_node(n))

    result: list[tuple[int, ScreenDialog]] = []
    district_dlg = _build_district_subwindow_dialog(container, sub_raw, sub_enriched)
    if district_dlg is not None:
        result.append((4, district_dlg))

    holding_dlg = _build_holding_dialog(container, main_raw, main_enriched, include_labels)
    if holding_dlg.all_items or holding_dlg.narrative_texts:
        result.append((5, holding_dlg))
    return result


def classify_build_queue_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
) -> ScreenDialog:
    """Classify standalone build_queue_window (shortcut ,) with active, queued, reserve, and close zones."""
    active_items: list[WidgetNode] = []
    queued_items: list[WidgetNode] = []
    reserve_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    active_rows: list[RawNode] = []
    queued_rows: list[RawNode] = []
    active_progs: list[RawNode] = []
    reserve_labels: list[RawNode] = []
    empty_queue_txt = ""

    for n in raw_nodes:
        lp = n.path.lower()
        if not n.interactive and n.kind == WidgetKind.LABEL and n.label.strip():
            if "/build_queue_queue_tutorial_uses_this/" in lp and n.name == "empty_state_text":
                empty_queue_txt = clean_jomini_text(n.label)
            elif "/build_queue_reserve_tutorial_uses_this/" in lp:
                reserve_labels.append(n)
            elif "/active_constructions/" in lp and ("progressbar" in n.class_name.lower() or "progress" in n.name.lower() or "%" in n.label):
                active_progs.append(n)

    def _match_active_prog(row: RawNode) -> str:
        rlp = row.path.lower()
        for pn in active_progs:
            plp = pn.path.lower()
            if plp.startswith(rlp + "/") or (row.sort_y and abs(pn.sort_y - row.sort_y) <= 24.0):
                return clean_jomini_text(pn.label)
        return ""

    for n in enriched_nodes:
        lp = n.path.lower()
        if "/active_constructions/" in lp and n.interactive and n.name != "button_close":
            active_rows.append(n)
        elif "/build_queue_queue_tutorial_uses_this/" in lp and n.interactive and n.name != "button_close":
            queued_rows.append(n)

    def _row_parent_label(close_btn: RawNode, candidates: list[RawNode]) -> str:
        clp = close_btn.path.lower()
        best: RawNode | None = None
        for c in candidates:
            if clp.startswith(c.path.lower() + "/") or abs(c.sort_y - close_btn.sort_y) <= 22.0:
                best = c
                break
        if best is None:
            return ""
        return clean_jomini_text(best.label).split(",", 1)[0].strip()

    for n in enriched_nodes:
        if not n.interactive:
            continue
        lp = n.path.lower()
        lbl = _normalize_construction_btn_label(n.label)
        if "/active_constructions/" in lp:
            if n.name == "button_close":
                target_lbl = _row_parent_label(n, active_rows)
                cancel_lbl = f"Annulla costruzione attiva: {target_lbl}" if target_lbl else "Annulla costruzione attiva"
                active_items.append(node_to_widget(n, "active_constructions", cancel_lbl))
            else:
                prog_txt = _match_active_prog(n)
                base_lbl = lbl or "Costruzione attiva"
                row_lbl = f"{base_lbl}, {prog_txt}" if (prog_txt and prog_txt.lower() not in base_lbl.lower()) else base_lbl
                active_items.append(node_to_widget(n, "active_constructions", row_lbl))
        elif "/build_queue_queue_tutorial_uses_this/" in lp:
            if n.name == "button_close":
                target_lbl = _row_parent_label(n, queued_rows)
                cancel_lbl = f"Rimuovi dalla coda: {target_lbl}" if target_lbl else "Rimuovi dalla coda"
                queued_items.append(node_to_widget(n, "queued_constructions", cancel_lbl))
            else:
                queued_items.append(node_to_widget(n, "queued_constructions", lbl or "Costruzione in coda"))
        elif "/build_queue_reserve_tutorial_uses_this/" in lp:
            cat = ""
            best_dy = 999.0
            for rl in reserve_labels:
                dy = abs(rl.sort_y - n.sort_y)
                if dy <= 24.0 and dy < best_dy:
                    best_dy = dy
                    cat = clean_jomini_text(rl.label)
            val_lbl = lbl or resolve_fallback_label(n.name) or "Riserva"
            res_lbl = f"{cat}: {val_lbl}" if (cat and cat.lower() not in val_lbl.lower()) else val_lbl
            reserve_items.append(node_to_widget(n, "build_reserves", res_lbl))
        elif n.name in _HOLDING_ACTION_NAMES:
            act_lbl = "Chiudi coda costruzioni" if n.name == "button_close" else (lbl or resolve_fallback_label(n.name))
            action_items.append(node_to_widget(n, "window_actions", act_lbl))

    sort_by_reading_order(active_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(queued_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(reserve_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    if not queued_items and empty_queue_txt:
        queued_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0xC0DA,
                name="empty_state_text",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=empty_queue_txt,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="queued_constructions",
            )
        )

    zones: list[ScreenZone] = []
    if active_items:
        zones.append(make_zone("active_constructions", "Costruzioni Attive", active_items))
    if queued_items:
        zones.append(make_zone("queued_constructions", "Coda Costruzioni", queued_items))
    if reserve_items:
        zones.append(make_zone("build_reserves", "Riserve Oro per Costruzioni", reserve_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    n_active = sum(1 for w in active_items if w.name != "button_close")
    n_queued = sum(1 for w in queued_items if w.kind == WidgetKind.BUTTON and w.name != "button_close")
    summary_text = f"Coda Costruzioni: {n_active} attive, {n_queued} in coda"
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="build_queue_window",
        title="Coda Costruzioni",
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


__all__ = [
    "classify_build_queue_window",
    "classify_holding_and_district_views",
]
