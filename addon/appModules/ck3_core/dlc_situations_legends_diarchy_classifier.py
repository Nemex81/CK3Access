# -*- coding: UTF-8 -*-
"""Dedicated pure-Python classifiers for R8 secondary Diarchy, Legends, Great Projects, Situations, Struggle and Region windows."""

from __future__ import annotations

from dataclasses import replace
import re

from .dlc_court_accolades_tax_classifier import (
    bucket_rows_y,
    disambiguate_subpanel_close,
    is_nested_filter_path,
    is_r8_synthetic_label,
    isolate_nested_filter_node,
    make_r8_record_node,
)
from .faith_culture_secondary_classifier import nearby_static_labels
from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_TABS,
)
from .models import RawContainer, RawNode, ScreenDialog, WidgetKind, WidgetNode
from .realm_strategy_classifier import build_partitioned_dialog
from .text_cleaner import clean_jomini_text

DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS: frozenset[str] = frozenset(
    {
        "diarchy_window",
        "organization_window",
        "voting_session_result",
        "legend_chronicle",
        "legend_creation",
        "potential_great_project_contributors_window",
        "potential_plan_location_window",
        "select_title_troop_assignment_window",
        "geographical_regions_window",
        "window_silk_road",
        "window_the_great_steppe",
        "window_tgp_natural_disaster",
        "window_situation_list",
        "window_situation_participation",
        "situation_sub_region_window",
        "struggle_involvement_window",
        "window_landless_ruler_filter",
    }
)

_TEXT_RECORD_ROOTS_M2: frozenset[str] = frozenset(
    {
        "voting_session_result",
        "legend_chronicle",
        "potential_plan_location_window",
        "select_title_troop_assignment_window",
        "struggle_involvement_window",
        "window_silk_road",
        "situation_sub_region_window",
    }
)


def _extract_flat_text_records(
    raw_nodes: tuple[RawNode, ...],
    *,
    mask_base: int,
    name_prefix: str,
    path_frags: tuple[str, ...] = (),
    include_all_labels: bool = False,
    tol_px: float = 36.0,
) -> list[RawNode]:
    nodes = [
        n
        for n in raw_nodes
        if not n.interactive
        and n.label.strip()
        and (include_all_labels or any(frag in (n.path or "").lower() for frag in path_frags))
    ]
    out: list[RawNode] = []
    for idx, grp in enumerate(bucket_rows_y(nodes, tol_px=tol_px)):
        parts: list[str] = []
        seen: set[str] = set()
        for item in sorted(grp, key=lambda n: n.sort_x):
            txt = clean_jomini_text(item.label)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        if parts:
            out.append(make_r8_record_node(grp[0], mask_base + idx, f"{name_prefix}_{idx + 1}", " — ".join(parts)))
    return out


_RE_SUCCESSION_SLOT = re.compile(r"^(.*?/regent_succession_tutorial_uses_this/cpdxguiwidget\[(\d+)\])(?:/|$)")
_RE_SIGNED_INT_DIARCHY = re.compile(r"^[+-]\d+$")


def _d_nx(n: RawNode) -> float:
    return float(n.client_point.x) if n.client_point is not None else float(n.sort_x)


def _d_ny(n: RawNode) -> float:
    return float(n.client_point.y) if n.client_point is not None else float(n.sort_y)


def _refine_m2_nodes(
    root: str,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> tuple[RawNode, ...]:
    out: list[RawNode] = []
    anon_seq = 0
    tab_seq = 0
    grp_seq = 0

    mandate_order: dict[int, int] = {}
    if root == "diarchy_window":
        mandates = sorted(
            (n for n in enriched_nodes if n.interactive and (n.name or "").lower() == "mandate_item"),
            key=_d_ny,
        )
        mandate_order = {n.widget_id: idx + 1 for idx, n in enumerate(mandates)}

    for raw_n in enriched_nodes:
        node = isolate_nested_filter_node(raw_n)
        lp = (node.path or "").lower()
        ln = (node.name or "").lower()
        cur = clean_jomini_text(node.label)
        tip = clean_jomini_text(node.static_tooltip)
        new_name = node.name
        new_label = cur

        if root == "diarchy_window" and node.interactive:
            tip_low = tip.lower()
            cur_low = cur.lower()
            if ln == "mandate_item":
                new_label = tip if (tip and not is_r8_synthetic_label(tip)) else f"Mandato diarchia {mandate_order.get(node.widget_id, 1)}"
            elif "/regency_portrait_tutorial_uses_this/" in lp and (
                node.kind == WidgetKind.PORTRAIT or node.class_name == "CGuiPortraitButton"
            ):
                if (not cur_low) or cur_low in ("ritratto personaggio", "ritratto: mandati", "mandati"):
                    op = ""
                    for r in raw_nodes:
                        rlp = (r.path or "").lower()
                        if (
                            "/regency_portrait_tutorial_uses_this/" in rlp
                            and (r.name or "").lower() == "tutorial_highlight_character_view_opinion"
                        ):
                            rtxt = clean_jomini_text(r.label)
                            if _RE_SIGNED_INT_DIARCHY.match(rtxt):
                                op = rtxt
                                break
                    info_txts: list[RawNode] = []
                    py = _d_ny(node)
                    for r in raw_nodes:
                        if r.interactive or r.class_name != "CPdxGuiTextbox":
                            continue
                        rlp = (r.path or "").lower()
                        rname = (r.name or "").lower()
                        if (
                            "/regency_portrait_tutorial_uses_this/" in rlp
                            or "/regent_succession_tutorial_uses_this/" in rlp
                            or "/scales_of_power_area_tutorial_uses_this/" in rlp
                            or "/header/" in rlp
                            or "/your_liege_buttons/" in rlp
                            or rname == "value"
                            or _d_ny(r) <= py
                        ):
                            continue
                        rtxt = clean_jomini_text(r.label)
                        rlow = rtxt.lower()
                        if (
                            not rtxt
                            or rtxt.isdigit()
                            or _RE_SIGNED_INT_DIARCHY.match(rtxt)
                            or rlow in ("mandati", "equilibri del potere", "successione: reggenza")
                            or rlow.startswith(("attitudine globale:", "lealtà:", "lealta:"))
                        ):
                            continue
                        info_txts.append(r)
                    row_tol = max(8.0, float(node.height) * 0.035) if float(node.height) > 0.0 else 10.0
                    rows = bucket_rows_y(info_txts, tol_px=row_tol)
                    role_txt = clean_jomini_text(min(rows[0], key=_d_nx).label) if len(rows) >= 1 and rows[0] else ""
                    name_txt = clean_jomini_text(min(rows[1], key=_d_nx).label) if len(rows) >= 2 and rows[1] else ""
                    parts = [p for p in (name_txt, role_txt) if p]
                    if parts:
                        new_label = f"Ritratto: {', '.join(parts)}"
                        if op:
                            new_label = f"{new_label} (opinione {op})"
            elif "/regent_succession_tutorial_uses_this/" in lp:
                m_slot = _RE_SUCCESSION_SLOT.match(lp)
                if m_slot:
                    slot_prefix = m_slot.group(1)
                    slot_num = int(m_slot.group(2)) + 1
                    slot_op = ""
                    slot_score = ""
                    for r in raw_nodes:
                        rlp = (r.path or "").lower()
                        if r.interactive or not rlp.startswith(slot_prefix + "/"):
                            continue
                        rtxt = clean_jomini_text(r.label)
                        if not rtxt:
                            continue
                        if "opinion" in (r.name or "").lower() or "opinion" in rlp:
                            if _RE_SIGNED_INT_DIARCHY.match(rtxt) and not slot_op:
                                slot_op = rtxt
                        elif rtxt.isdigit() and not slot_score:
                            slot_score = rtxt
                    if node.kind == WidgetKind.PORTRAIT or node.class_name == "CGuiPortraitButton":
                        detail_parts: list[str] = []
                        if slot_score:
                            detail_parts.append(f"punteggio {slot_score}")
                        if slot_op:
                            detail_parts.append(f"opinione {slot_op}")
                        if (not cur_low) or cur_low == "ritratto personaggio":
                            base = f"Successore reggenza {slot_num}"
                            new_label = f"{base} ({', '.join(detail_parts)})" if detail_parts else base
                        elif detail_parts and all(dp.split()[0] not in cur_low for dp in detail_parts):
                            new_label = f"{cur} ({', '.join(detail_parts)})"
                    elif node.kind == WidgetKind.BUTTON_GROUP:
                        new_label = f"Stemma reame successore reggenza {slot_num}"
            elif ln == "button_back" or (
                not ln
                and "/header" not in lp
                and (
                    cur_low in ("indietro", "back", "go back")
                    or "back" in tip_low
                    or "indietro" in tip_low
                    or "torna" in tip_low
                    or "backspace" in node.shortcut_hint.lower()
                )
            ):
                new_name = "diarchy_view_back"
                new_label = "Torna alla diarchia"
            elif ln == "button_close":
                new_label = disambiguate_subpanel_close(root, node, new_label)
        elif root == "geographical_regions_window" and node.interactive and ln != "button_close" and node.kind == WidgetKind.BUTTON:
            if tip and tip.lower() != cur.lower():
                new_label = f"{tip} ({cur})" if cur else tip
        elif root == "window_tgp_natural_disaster" and node.interactive and node.width <= 60.0 and node.height <= 60.0:
            if is_r8_synthetic_label(new_label):
                if tip and not is_r8_synthetic_label(tip):
                    new_label = tip
                else:
                    grp_seq += 1
                    new_label = f"Gruppo partecipanti {grp_seq}"
        elif root == "window_situation_list" and (node.kind == WidgetKind.TAB or "/situation_tabs/" in lp or "/hbox_tab_buttons/" in lp):
            if not cur or is_r8_synthetic_label(cur):
                tab_seq += 1
                new_label = tip or f"Scheda situazione {tab_seq}"
        elif root == "window_landless_ruler_filter" and node.interactive and ln != "button_close":
            if is_r8_synthetic_label(new_label):
                new_label = tip or ", ".join(nearby_static_labels(node, raw_nodes, max_dy=50.0, limit=2))
        elif ln == "button_close" and node.interactive:
            new_label = disambiguate_subpanel_close(root, node, cur)

        if node.interactive and is_r8_synthetic_label(new_label):
            if tip and not is_r8_synthetic_label(tip):
                new_label = tip
            else:
                near = nearby_static_labels(node, raw_nodes, max_dy=55.0, max_dx=380.0, limit=2)
                if near:
                    new_label = ", ".join(near)
                elif ln and ln not in ("button_primary", "button_standard", "button_round", "button_tab"):
                    new_label = ln.replace("_", " ").capitalize()
                else:
                    anon_seq += 1
                    new_label = f"Controllo {root.replace('_', ' ')} {anon_seq}"

        out.append(replace(node, name=new_name, label=new_label) if (new_name != node.name or new_label != node.label) else node)

    if root in _TEXT_RECORD_ROOTS_M2:
        records: list[RawNode] = []
        frag_paths: tuple[str, ...] = ()
        drop_all_raw_labels = False
        if root in ("voting_session_result", "potential_plan_location_window", "select_title_troop_assignment_window"):
            records = _extract_flat_text_records(
                raw_nodes,
                mask_base=0x9100,
                name_prefix=f"{root}_record",
                include_all_labels=True,
                tol_px=34.0,
            )
            drop_all_raw_labels = True
        elif root == "legend_chronicle":
            records = _extract_flat_text_records(
                raw_nodes,
                mask_base=0x9200,
                name_prefix="legend_chronicle_record",
                path_frags=("/legend_title", "/legend_flavor", "/chapters", "/chapter_text", "/main_content/"),
                include_all_labels=True,
                tol_px=42.0,
            )
            drop_all_raw_labels = True
        elif root == "struggle_involvement_window":
            records = _extract_flat_text_records(
                raw_nodes,
                mask_base=0x9300,
                name_prefix="struggle_section_record",
                path_frags=("/culture_section/", "/faith_section/"),
                tol_px=38.0,
            )
            frag_paths = ("/culture_section/", "/faith_section/")
        elif root == "window_silk_road":
            records = _extract_flat_text_records(
                raw_nodes,
                mask_base=0x9400,
                name_prefix="silk_road_catalyst_record",
                path_frags=("/catalyst_entries/", "/silk_road_catalysts_window/"),
                tol_px=42.0,
            )
            frag_paths = ("/catalyst_entries/",)
        elif root == "situation_sub_region_window":
            records = _extract_flat_text_records(
                raw_nodes,
                mask_base=0x9500,
                name_prefix="situation_subregion_record",
                path_frags=("/effects/", "/situation_sub_region_window/"),
                include_all_labels=True,
                tol_px=38.0,
            )
            drop_all_raw_labels = True

        if records:
            if drop_all_raw_labels or not include_labels:
                out = [n for n in out if n.interactive]
            else:
                out = [
                    n
                    for n in out
                    if n.interactive or not any(f in (n.path or "").lower() for f in frag_paths)
                ]
            existing_interactive = {clean_jomini_text(n.label).lower() for n in out if n.interactive and n.label.strip()}
            for rec in records:
                if clean_jomini_text(rec.label).lower() not in existing_interactive:
                    out.append(rec)

    return tuple(out)


def _skip_diarchy(w: WidgetNode, lp: str, ln: str) -> bool:
    return ln in ("tutorial_tab_visible_your_regent", "tutorial_tab_visible_your_liege") and not w.interactive


def _route_diarchy(w: WidgetNode, lp: str, ln: str) -> str:
    if is_nested_filter_path(lp) or ln == "character_filter_close":
        return "search_and_filters"
    if w.kind == WidgetKind.TAB or ln in ("your_regent_tab_tutorial_uses_this", "liege_tab_tutorial_uses_this"):
        return "tabs"
    if (
        "/view_available_diarchs_tutorial_uses_this/" in lp
        or "/regent_succession_tutorial_uses_this/" in lp
        or ln == "diarchy_view_back"
        or w.kind == WidgetKind.PORTRAIT
    ):
        return "diarchs"
    return "main"


def _route_org_or_contributors(w: WidgetNode, lp: str, ln: str) -> str:
    if is_nested_filter_path(lp) or ln == "character_filter_close":
        return "search_and_filters"
    if "/characters_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "members"
    return "main"


def _route_legend_creation(w: WidgetNode, lp: str, ln: str) -> str:
    if is_nested_filter_path(lp) or ln == "character_filter_close":
        return "search_and_filters"
    if w.kind == WidgetKind.TAB or "/quality_tabs/" in lp or ln in ("famed_tab", "illustrious_tab", "mythical_tab"):
        return "tabs"
    if "/invited_characters/" in lp or "/characters_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "invited"
    return "main"


def _route_geographical_regions(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.EDIT or ln == "editbox_search_field":
        return "search_and_filters"
    low = w.label.lower()
    if w.kind == WidgetKind.BUTTON and not any(tok in low for tok in ("clear selection", "pulisci", "azzera", "svuota")):
        return "regions"
    return "main"


def _route_silk_road(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        "/silk_road_catalysts_window/" in lp
        or "/catalyst_entries/" in lp
        or "/window_situation_participant_groups/" in lp
        or ln.startswith("silk_road_catalyst_record_")
    ):
        return "catalysts_and_groups"
    return "main"


def _route_great_steppe(w: WidgetNode, lp: str, ln: str) -> str:
    if is_nested_filter_path(lp) or ln in ("character_filter_close", "herd_owners_sort_options"):
        return "search_and_filters"
    if "/herd_leaderboard_window/" in lp or "/characters_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "leaderboard"
    return "main"


def _route_natural_disaster(w: WidgetNode, lp: str, ln: str) -> str:
    if "/sort_buttons/" in lp or ln == "sort_buttons" or "/hbox_list_sort_buttons/" in lp or ln == "hbox_list_sort_buttons":
        return "search_and_filters"
    if "/window_natural_disaster_participant_groups/" in lp or "/named_effect_sets/" in lp:
        return "participants"
    return "main"


def _route_situation_list(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        w.kind == WidgetKind.TAB
        or "/situation_tabs/" in lp
        or "/hbox_tab_buttons/" in lp
        or ln in ("open_situations_tab", "open_legens_tab")
    ):
        return "tabs"
    return "main"


def _route_situation_or_struggle_involvement(w: WidgetNode, lp: str, ln: str) -> str:
    if is_nested_filter_path(lp) or ln == "character_filter_close":
        return "search_and_filters"
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if (
        ln.startswith("struggle_section_record_")
        or ln in ("categories", "participant_section", "culture_section", "faith_section")
        or any(f in lp for f in ("/participant_section/", "/characters_grid/", "/culture_section/", "/faith_section/"))
        or w.kind == WidgetKind.PORTRAIT
    ):
        return "details"
    return "main"


def _route_landless_ruler_filter(w: WidgetNode, lp: str, ln: str) -> str:
    if "/government_filter_list/" in lp or w.kind == WidgetKind.BUTTON:
        return "governments"
    return "main"


def _route_main_only(w: WidgetNode, lp: str, ln: str) -> str:
    return "main"


def classify_dlc_situations_legends_diarchy_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify R8 secondary Diarchy, Legends, Great Projects, Situations, Struggle and Region windows."""
    root = container.root_name
    refined = _refine_m2_nodes(root, raw_nodes, enriched_nodes, include_labels)
    has_records = any(
        n.name.startswith(
            (
                "voting_session_result_record_",
                "potential_plan_location_window_record_",
                "select_title_troop_assignment_window_record_",
                "legend_chronicle_record_",
                "struggle_section_record_",
                "silk_road_catalyst_record_",
                "situation_subregion_record_",
            )
        )
        for n in refined
    )
    eff_labels = include_labels or has_records

    if root == "diarchy_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Diarchia, Bilancia del Potere e Mandati"),
                ("diarchs", "Diarchi Disponibili"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_diarchy,
            summary_card_name="diarchy_summary_card",
            skip_node_fn=_skip_diarchy,
        )

    if root in ("organization_window", "potential_great_project_contributors_window"):
        main_title = "Organizzazione e Riepilogo" if root == "organization_window" else "Contributori Grande Progetto"
        mem_title = "Membri dell'Organizzazione" if root == "organization_window" else "Personaggi Contributori"
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", main_title),
                ("members", mem_title),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_org_or_contributors,
            summary_card_name=f"{root}_summary_card",
        )

    if root == "voting_session_result":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Esito Sessione di Voto"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_main_only,
            summary_card_name="voting_session_result_summary_card",
            is_modal=True,
        )

    if root == "legend_chronicle":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Cronaca della Leggenda e Capitoli"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_main_only,
            summary_card_name="legend_chronicle_summary_card",
        )

    if root == "legend_creation":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Creazione Leggenda, Effetti e Ricompense"),
                ("invited", "Personaggi Invitati"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_legend_creation,
            summary_card_name="legend_creation_summary_card",
        )

    if root == "potential_plan_location_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Selezione Luogo Grande Progetto"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_main_only,
            summary_card_name="potential_plan_location_summary_card",
            extra_close_names=frozenset({"close_plan_window"}),
        )

    if root == "select_title_troop_assignment_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Assegnazione Truppe del Titolo"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_main_only,
            summary_card_name="troop_assignment_summary_card",
            extra_close_names=frozenset({"close_assignment_window"}),
        )

    if root == "geographical_regions_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Regioni Geografiche"),
                ("regions", "Elenco Regioni Selezionate e Disponibili"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_geographical_regions,
            summary_card_name="geographical_regions_summary_card",
        )

    if root == "window_silk_road":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Via della Seta, Fasi e Sotto-Regioni"),
                ("catalysts_and_groups", "Catalizzatori e Gruppi Partecipanti"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_silk_road,
            summary_card_name="silk_road_summary_card",
        )

    if root == "window_the_great_steppe":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "La Grande Steppa, Incarichi e Gurkhan"),
                ("leaderboard", "Classifica Mandrie e Proprietari"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_great_steppe,
            summary_card_name="great_steppe_summary_card",
        )

    if root == "window_tgp_natural_disaster":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Disastro Naturale, Gravità e Fasi"),
                ("participants", "Gruppi Partecipanti ed Effetti"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_natural_disaster,
            summary_card_name="natural_disaster_summary_card",
        )

    if root == "window_situation_list":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Situazioni, Leggende ed Epidemie Attive"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_situation_list,
            summary_card_name="situation_list_summary_card",
        )

    if root in ("window_situation_participation", "struggle_involvement_window"):
        main_title = "Partecipazione alla Situazione" if root == "window_situation_participation" else "Coinvolgimento nella Lotta"
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", main_title),
                ("details", "Partecipanti, Culture e Fedi Coinvolte"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_situation_or_struggle_involvement,
            summary_card_name=f"{root}_summary_card",
        )

    if root == "situation_sub_region_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Dettagli Sotto-Regione ed Effetti"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_main_only,
            summary_card_name="situation_sub_region_summary_card",
        )

    # window_landless_ruler_filter (dedicated "governments" zone avoids realm_strategy_classifier:171 redirect)
    return build_partitioned_dialog(
        container,
        raw_nodes,
        refined,
        include_labels,
        zone_specs=(
            ("main", "Filtro Governanti Senza Terra"),
            ("governments", "Tipi di Governo Selezionabili"),
            ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
        ),
        classifier_fn=_route_landless_ruler_filter,
        summary_card_name="landless_ruler_filter_summary_card",
    )


__all__ = (
    "DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS",
    "classify_dlc_situations_legends_diarchy_window",
)
