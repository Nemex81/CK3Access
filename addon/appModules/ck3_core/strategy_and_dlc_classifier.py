# -*- coding: UTF-8 -*-
"""Dedicated family classifiers for Phases 5, 6, 7 (Florin 1.21), and 8 (DLC, Ruler Designer, MP)."""

from __future__ import annotations

from dataclasses import replace

from .activities_and_dlc_classifier import (
    ACTIVITIES_AND_DLC_SPECIALIZED_ROOTS,
    classify_activities_or_dlc_window,
)
from .dlc_court_accolades_tax_classifier import (
    DLC_COURT_ACCOLADES_TAX_ROOTS,
    classify_dlc_court_accolades_tax_window,
)
from .dlc_situations_legends_diarchy_classifier import (
    DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS,
    classify_dlc_situations_legends_diarchy_window,
)
from .dynasty_activities_secondary_classifier import (
    DYNASTY_ACTIVITIES_SECONDARY_ROOTS,
    classify_dynasty_or_activity_secondary_window,
)
from .faith_culture_secondary_classifier import (
    FAITH_CULTURE_SECONDARY_ROOTS,
    classify_faith_or_culture_secondary_window,
)
from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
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
from .realm_strategy_classifier import (
    REALM_STRATEGY_SPECIALIZED_ROOTS,
    classify_realm_strategy_window,
    extract_progress_highlights,
)
from .text_cleaner import clean_jomini_text
from .titles_and_laws_classifier import (
    TITLES_AND_LAWS_SPECIALIZED_ROOTS,
    classify_titles_and_laws_window,
)
from .trade_windows_classifier import (
    classify_barter_window,
    classify_trade_market_and_subwindows,
    classify_window_trade_good,
)
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

PHASE5_STRATEGY_ROOTS: frozenset[str] = frozenset(
    {
        "character_lifestyle_window",
        "character_focus_window",
        "intrigue_window",
        "potential_agent_window",
        "factions_window",
        "potential_faction_member_window",
        "title_view_window",
        "title_election",
        "title_add_law_window",
        "title_customization_window",
        "claimants_window",
        "title_history_window",
        "law_change_window",
        "designate_heir",
        "faith_window",
        "faith_conversion_window",
        "holy_site_window",
        "holy_site_creation_window",
        "change_ghw_target_window",
        "rite_creation_window",
        "window_personal_beliefs",
        "culture_window",
        "hybridize_culture_window",
        "diverge_culture_window",
        "add_tradition_window",
        "replace_pillar_window",
        "dynasty_house_members_view",
        "dynasty_house_customization_window",
        "dynasty_customization_window",
        "dynasty_legacy_window",
        "dynasty_tree_view",
        "window_house_aspiration",
        "window_house_relation_history",
        "lineage_window",
        "memories_window",
        "kill_list",
        "artifact_kill_list",
        "languages_window",
        "geographical_regions_window",
        "window_title_selector",
    }
)

PHASE6_ACTIVITIES_COURT_ROOTS: frozenset[str] = frozenset(
    {
        "activity_list",
        "activity_list_detail_host",
        "activity_list_detail_invite",
        "activity_planner",
        "activity_guest_list",
        "activity_intent_selection",
        "activity_log",
        "tournament_contest_information",
        "tournament_my_attending_knights_view",
        "travel_planner_window",
        "travel_option_selection_window",
        "travel_route_edit_window",
        "royal_court_window",
        "window_court_visuals",
        "change_court_type_window",
        "inventory_view",
        "artifact_details_view",
        "reforge_artifact_window",
    }
)

PHASE7_FLORIN_121_ROOTS: frozenset[str] = frozenset(
    {
        "trade_window",
        "trade_market_window",
        "window_trade_good",
        "trade_route_planner_window",
        "barter_window",
        "government_republic_window",
        "assembly_window",
        "decision_approval_window",
        "voting_session_result",
        "window_gdp_guelph_ghibelline",
        "window_pam_christian_church",
        "cardinals_window",
    }
)

PHASE8_DLC_SYSTEM_ROOTS: frozenset[str] = frozenset(
    {
        "domicile_window",
        "window_move_domicile",
        "task_contract",
        "window_landless_ruler_filter",
        "government_administration_window",
        "merit_pool_characters_window",
        "admin_vassal_detail_view",
        "title_appointment",
        "window_manage_tax_slots",
        "window_appoint_tax_collector",
        "window_tax_slot_obligations",
        "window_tax_slot_assign_vassal",
        "window_tax_slot_vassals",
        "window_treasury_budget_change",
        "struggle_involvement_window",
        "window_situation_list",
        "window_situation",
        "window_situation_participation",
        "situation_sub_region_window",
        "window_silk_road",
        "window_the_great_steppe",
        "window_tgp_natural_disaster",
        "epidemics_window",
        "legend_chronicle",
        "legend_creation",
        "great_project",
        "plan_great_project",
        "potential_plan_location_window",
        "potential_great_project_contributors_window",
        "select_title_troop_assignment_window",
        "accolade_view",
        "create_accolade_view",
        "accolade_attribute_selection_view",
        "diarchy_window",
        "organization_window",
        "lease_out_baronies_window",
        "ruler_designer",
        "save_ruler_window",
        "load_ruler_window",
        "window_barbershop",
    }
)

STRATEGY_AND_DLC_ROOTS: frozenset[str] = (
    PHASE5_STRATEGY_ROOTS | PHASE6_ACTIVITIES_COURT_ROOTS | PHASE7_FLORIN_121_ROOTS | PHASE8_DLC_SYSTEM_ROOTS
)

_WINDOW_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button"}
)


def _extract_family_summary(root: str, raw_nodes: tuple[RawNode, ...], title: str) -> str:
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
        if len(txt) == 1 and txt in "+-:0":
            continue
        if root == "royal_court_window" and "fps" in txt.lower():
            continue
        if txt.lower() not in seen:
            seen.add(txt.lower())
            parts.append(txt)
        if len(parts) >= 10:
            break
    return ", ".join(parts)


def _domain_zone_titles(root: str) -> tuple[str, str]:
    if root in ("character_lifestyle_window", "character_focus_window"):
        return ("Focus e Perk Stile di Vita", "Percorsi e Alberi")
    if root in ("intrigue_window", "potential_agent_window", "factions_window", "potential_faction_member_window"):
        return ("Complotti, Agenti o Fazioni", "Schede")
    if root in ("faith_window", "faith_conversion_window", "holy_site_window", "holy_site_creation_window", "great_holy_war_window", "change_ghw_target_window", "rite_creation_window", "window_personal_beliefs"):
        return ("Dogmi, Dottrine e Azioni Fede", "Schede Fede")
    if root in ("culture_window", "hybridize_culture_window", "diverge_culture_window", "add_tradition_window", "replace_pillar_window"):
        return ("Pilastri, Tradizioni e Innovazioni", "Schede Cultura")
    if root in ("dynasty_house_view", "dynasty_house_members_view", "dynasty_legacy_window", "window_house_aspiration", "window_house_relation_history", "dynasty_tree_view"):
        return ("Casata, Retaggi e Membri", "Schede Dinastia")
    if root in ("royal_court_window", "window_court_visuals", "change_court_type_window", "inventory_view", "artifact_details_view", "reforge_artifact_window"):
        return ("Controlli 2D Corte Reale e Manufatti", "Camere e Slot")
    if root in PHASE7_FLORIN_121_ROOTS:
        return ("Mercati, Rotte e Istituzioni 1.21", "Schede")
    if root in ("activity_planner", "activity_window", "activity_locale_window", "travel_planner_window", "travel_route_edit_window", "activity_list"):
        return ("Pianificazione, Tappe e Itinerario", "Schede")
    if root == "ruler_designer":
        return ("Sovrano Personalizzato, Abilità e Tratti", "Categorie")
    return ("Contenuto e Azioni Principali", "Schede")


def classify_strategy_or_dlc_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify Strategic (Phase 5), Activity/Court (Phase 6), Florin 1.21 (Phase 7), and DLC/MP (Phase 8)."""
    root = container.root_name
    if root in TITLES_AND_LAWS_SPECIALIZED_ROOTS:
        return classify_titles_and_laws_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in FAITH_CULTURE_SECONDARY_ROOTS:
        return classify_faith_or_culture_secondary_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in DYNASTY_ACTIVITIES_SECONDARY_ROOTS:
        return classify_dynasty_or_activity_secondary_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in DLC_COURT_ACCOLADES_TAX_ROOTS:
        return classify_dlc_court_accolades_tax_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in DLC_SITUATIONS_LEGENDS_DIARCHY_ROOTS:
        return classify_dlc_situations_legends_diarchy_window(container, raw_nodes, enriched_nodes, include_labels)
    if root == "trade_market_window":
        res = classify_trade_market_and_subwindows(container, raw_nodes, enriched_nodes, include_labels)
        if res:
            return res[0][1]
    if root == "window_trade_good":
        return classify_window_trade_good(container, raw_nodes, enriched_nodes, include_labels)
    if root == "barter_window":
        return classify_barter_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in REALM_STRATEGY_SPECIALIZED_ROOTS:
        return classify_realm_strategy_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in ACTIVITIES_AND_DLC_SPECIALIZED_ROOTS:
        return classify_activities_or_dlc_window(container, raw_nodes, enriched_nodes, include_labels)
    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or root.replace("_", " ").title()
    narratives = extract_narrative_texts(raw_nodes)
    info_summary = _extract_family_summary(root, raw_nodes, title)
    main_z_title, tab_z_title = _domain_zone_titles(root)

    main_items: list[WidgetNode] = []
    if info_summary:
        main_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x5D10,
                name="strategy_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Riepilogo: {info_summary}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            )
        )
    tab_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    grid_details: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        lp = w.path.lower()
        ln = w.name.lower()

        if root == "royal_court_window" and "court_scene_image" in lp:
            continue
        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
        elif w.name in _WINDOW_CLOSE_NAMES:
            action_items.append(replace(w, zone_key="window_actions"))
        elif w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in ln or k in lp for k in ("filter", "search", "sort")):
            filter_items.append(replace(w, zone_key="search_and_filters"))
        elif "/characters_grid/" in lp and (w.name in ("trait_icon", "rite_button") or w.kind == WidgetKind.BUTTON_GROUP):
            grid_details.append(replace(w, zone_key="character_grid_details"))
        else:
            main_items.append(w)

    main_items.sort(key=lambda w: (0 if w.name == "strategy_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    action_items.sort(key=lambda w: w.sort_x)

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", main_z_title, main_items))
    if tab_items:
        zones.append(make_zone("tabs", tab_z_title, tab_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if grid_details:
        zones.append(make_zone("character_grid_details", "Dettagli Personaggi in Lista", grid_details))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=root in ("voting_session_result", "legend_creation", "save_ruler_window", "load_ruler_window", "change_court_type_window"),
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )
