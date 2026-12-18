# -*- coding: UTF-8 -*-
"""Dedicated pure-Python classifiers for extended large CK3 1.21 windows (Ledger, Dynasty, Activity, Battle Summary, GHW, Succession, Finder, MP, DLC Systems)."""

from __future__ import annotations

from dataclasses import replace

from .dynasty_activities_secondary_classifier import resolve_tournament_knight_button_label
from .gameplay_classifier import CANONICAL_ZONE_TITLE_ACTIONS, CANONICAL_ZONE_TITLE_FILTERS, CANONICAL_ZONE_TITLE_TABS
from .models import RawContainer, RawNode, ScreenDialog, WidgetKind, WidgetNode
from .realm_strategy_classifier import build_partitioned_dialog

EXTENDED_SPECIALIZED_ROOTS: frozenset[str] = frozenset(
    {
        "ledger_window",
        "dynasty_house_view",
        "activity_window",
        "activity_locale_window",
        "battle_summary",
        "great_holy_war_window",
        "succession_event_window",
        "succession_select_destiny_window",
        "character_finder_window",
        "JominiMultiplayerView",
        "JominiServerBrowser",
        "JominiMultiplayerSetupWindow",
        "mainmenu_mp_game_setup",
        "window_tgp_dynastic_cycle",
        "confederation_window",
        "struggle_window",
        "window_migration",
        "legends_window",
    }
)

_LEDGER_SORT_NAMES: frozenset[str] = frozenset(
    {
        "control",
        "controlled_holy_sites",
        "counties",
        "counties_change",
        "followers",
        "holdings",
        "holy_wars",
        "number_of_claimants",
        "number_of_faiths",
        "number_of_rites",
        "popular_opinion",
        "prosperity",
        "rulers",
        "sinners",
        "special_buildings",
        "total_casualties",
        "total_levies",
        "total_loot",
        "total_tax",
        "traditions",
        "virtuous",
        "drop",
    }
)


def _route_ledger(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "/tabs/" in lp:
        return "tabs"
    if w.kind == WidgetKind.DROPDOWN:
        return "search_and_filters"
    if "/sort_buttons/" in lp or ln in _LEDGER_SORT_NAMES:
        return "sort_buttons"
    return "main"


def _route_dynasty(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln == "company_direction_tab_tutorial_uses_this":
        return "tabs"
    if any(k in lp for k in ("/houses/", "/house_relation", "/characters_grid/")):
        return "members_and_relations"
    return "main"


def _route_activity_live(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "contest_info_contents_tabs" in ln or "/contest_info_contents_tabs" in lp:
        return "tabs"
    if (
        w.kind == WidgetKind.PORTRAIT
        or ln in ("button_contest_spectate", "button_contest_participate")
        or any(
            k in lp
            for k in (
                "/side_characters/",
                "/idle_characters",
                "/attedning_characters_list/",
                "/tournament_my_attending_knights/",
            )
        )
    ):
        return "participants"
    if (
        "contest" in ln
        or ln in ("activity_phase", "phase_non_ceremony")
        or any(
            k in lp
            for k in (
                "/planned_phases/",
                "/current_phase/",
                "/few_phases/",
                "/many_phases/",
                "/activity_log",
                "/locale_log_entries/",
                "/contest_info_contents",
                "/contest_info_overview_",
                "/contest_info_participants/",
                "/contest_info_log/",
            )
        )
    ):
        return "phases_and_log"
    return "main"


def _route_battle_summary(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.PORTRAIT or any(k in lp for k in ("/battle_events/", "/events_list/")):
        return "events_and_units"
    return "main"


def _route_ghw(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if (
        w.kind == WidgetKind.PORTRAIT
        or ln in ("change_beneficiary", "see_participants")
        or any(k in lp for k in ("/attackers/", "/tab_attackers/", "/pledged_attacker/"))
    ):
        return "participants"
    return "main"


def _route_succession(w: WidgetNode, lp: str, ln: str) -> str:
    if any(k in lp for k in ("/scrollbox_titles/", "/inherited/", "/lost_titles/", "/title_member_grid/")):
        return "titles_history"
    return "main"


def _route_finder_or_mp(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    return "main"


def _route_regional_dlc(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln in (
        "open_dynastic_cyle_tab",
        "open_movements_tab",
        "distant_tab",
        "library_tab",
        "realm_tab",
    ):
        return "tabs"
    if any(
        k in lp
        for k in (
            "/catalyst_entries/",
            "/history_entries/",
            "/characters_grid/",
            "/legend_entries/",
            "/legends_in_realm/",
            "/legend_seed_entries/",
            "/involved_characters/",
            "/ending_decisions/",
            "/situation_decisions_container/",
            "/bloc_confederation_holder/",
            "/nomadic_confederation_holder/",
            "/movements/",
            "/hegemony/",
            "/era_",
            "/chronicle/",
            "/protagonist/",
            "/promoter/",
        )
    ):
        return "details_and_members"
    return "main"


def classify_extended_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify extended high-density CK3 1.21 windows with domain-tailored zones."""
    root = container.root_name
    if root == "ledger_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("tabs", "Schede Libro Mastro"),
                ("main", "Elenco Voci"),
                ("sort_buttons", "Intestazioni Ordinamento"),
                ("search_and_filters", "Ricerca e Filtri"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_ledger,
            summary_card_name="ledger_summary_card",
            summary_zone_key="main",
        )
    if root == "dynasty_house_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Casata, Retaggi e Aspirazioni"),
                ("members_and_relations", "Membri e Relazioni"),
                ("tabs", "Schede Dinastia"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_dynasty,
            summary_card_name="dynasty_summary_card",
            summary_zone_key="main",
        )
    if root in ("activity_window", "activity_locale_window"):
        refined_nodes = enriched_nodes
        if root == "activity_locale_window":
            adjusted: list[RawNode] = []
            for n in enriched_nodes:
                resolved = resolve_tournament_knight_button_label(n, enriched_nodes, raw_nodes)
                adjusted.append(replace(n, label=resolved) if resolved else n)
            refined_nodes = tuple(adjusted)
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined_nodes,
            include_labels,
            zone_specs=(
                ("main", "Stato Attività e Scelte"),
                ("phases_and_log", "Località, Fasi e Gare"),
                ("participants", "Partecipanti"),
                ("tabs", "Schede Attività"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_activity_live,
            summary_card_name="activity_summary_card",
            summary_zone_key="main",
        )
    if root == "battle_summary":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Esito Battaglia e Bottino"),
                ("events_and_units", "Eventi e Unità"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_battle_summary,
            summary_card_name="battle_summary_card",
            summary_zone_key="main",
            is_modal=True,
        )
    if root == "great_holy_war_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Stato Grande Guerra Santa e Cassa"),
                ("participants", "Partecipanti e Beneficiario"),
                ("tabs", "Schede"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_ghw,
            summary_card_name="ghw_summary_card",
            summary_zone_key="main",
        )
    if root in ("succession_event_window", "succession_select_destiny_window"):
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Successione e Nuovo Destino"),
                ("titles_history", "Titoli Ereditati o Persi"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_succession,
            summary_card_name="succession_summary_card",
            summary_zone_key="main",
            is_modal=True,
        )
    if root == "character_finder_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Risultati Personaggi"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_finder_or_mp,
            summary_card_name="finder_summary_card",
            summary_zone_key="main",
        )
    if root in ("JominiMultiplayerView", "JominiServerBrowser", "JominiMultiplayerSetupWindow", "mainmenu_mp_game_setup"):
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Partite, Lobby e Giocatori"),
                ("search_and_filters", "Ricerca e Filtri"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_finder_or_mp,
            summary_card_name="multiplayer_summary_card",
            summary_zone_key="main",
            is_modal=(root == "JominiMultiplayerSetupWindow"),
        )
    return build_partitioned_dialog(
        container,
        raw_nodes,
        enriched_nodes,
        include_labels,
        zone_specs=(
            ("main", "Stato, Fasi e Azioni Principali"),
            ("details_and_members", "Catalizzatori, Membri o Cronaca"),
            ("tabs", CANONICAL_ZONE_TITLE_TABS),
            ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
            ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
        ),
        classifier_fn=_route_regional_dlc,
        summary_card_name="regional_dlc_summary_card",
        summary_zone_key="main",
    )
