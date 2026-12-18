# -*- coding: UTF-8 -*-
"""Dedicated pure-Python multi-zone classifiers for Phase 5 Realm Strategy windows (Lifestyle, Intrigue, Factions, Faith, Culture)."""

from __future__ import annotations

from dataclasses import replace
from typing import Callable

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
from .models import RawContainer, RawNode, ScreenDialog, ScreenZone, WidgetKind, WidgetNode
from .text_cleaner import clean_jomini_text
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

_WINDOW_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button", "close_court_view"}
)

_DECORATIVE_PROGRESSBAR_NAMES: frozenset[str] = frozenset(
    {"background", "above_base_level", "below_base_level", "new_base_level"}
)

REALM_STRATEGY_SPECIALIZED_ROOTS: frozenset[str] = frozenset(
    {
        "character_lifestyle_window",
        "character_focus_window",
        "intrigue_window",
        "factions_window",
        "faith_window",
        "culture_window",
    }
)


def extract_progress_highlights(raw_nodes: tuple[RawNode, ...], *, limit: int = 4) -> list[str]:
    """Collect readable progress bar summaries while skipping decorative bar segments."""
    out: list[str] = []
    seen: set[str] = set()
    for n in raw_nodes:
        if n.class_name != "CPdxGuiProgressBar" or not n.label.strip():
            continue
        if n.name in _DECORATIVE_PROGRESSBAR_NAMES:
            continue
        txt = clean_jomini_text(n.label)
        if txt and txt.lower() not in seen:
            seen.add(txt.lower())
            out.append(txt)
        if len(out) >= limit:
            break
    return out


def build_summary_text(
    raw_nodes: tuple[RawNode, ...],
    title: str,
    *,
    max_parts: int = 8,
    skip_fps: bool = False,
) -> str:
    """Build a concise summary prioritizing progress bars and key non-interactive labels."""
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
        if skip_fps and "fps" in txt.lower():
            continue
        if txt.lower() not in seen:
            seen.add(txt.lower())
            parts.append(txt)
        if len(parts) >= max_parts:
            break
    return ", ".join(parts)


def make_summary_card(
    container_id: int,
    name: str,
    summary_text: str,
    zone_key: str,
    *,
    prefix: str = "Riepilogo",
) -> WidgetNode:
    """Create a standard non-interactive SummaryLabel placed at the top of a primary zone."""
    return WidgetNode(
        widget_id=container_id ^ 0x5A11,
        name=name,
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=f"{prefix}: {summary_text}",
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
    )


def sort_widget_group(items: list[WidgetNode], card_name: str = "") -> None:
    """Sort widgets visually top-to-bottom then left-to-right, keeping any summary card first."""
    items.sort(
        key=lambda w: (
            0 if (card_name and w.name == card_name) else 1,
            *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX),
        )
    )


def build_partitioned_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    *,
    zone_specs: tuple[tuple[str, str], ...],
    classifier_fn: Callable[[WidgetNode, str, str], str],
    summary_card_name: str = "strategy_summary_card",
    summary_zone_key: str = "main",
    extra_close_names: frozenset[str] = frozenset(),
    skip_node_fn: Callable[[WidgetNode, str, str], bool] | None = None,
    is_modal: bool = False,
    title_override: str = "",
) -> ScreenDialog:
    """Partition enriched nodes into ordered ScreenZones via a pure domain routing callback."""
    root = container.root_name
    title = title_override or SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or root.replace("_", " ").title()
    narratives = extract_narrative_texts(raw_nodes)
    summary_text = build_summary_text(raw_nodes, title, skip_fps=(root == "royal_court_window"))

    buckets: dict[str, list[WidgetNode]] = {key: [] for key, _ in zone_specs}
    buckets.setdefault("tabs", [])
    buckets.setdefault("search_and_filters", [])
    buckets.setdefault("window_actions", [])

    if summary_text and summary_zone_key in buckets:
        buckets[summary_zone_key].append(
            make_summary_card(container.container_id, summary_card_name, summary_text, summary_zone_key)
        )

    close_names = _WINDOW_CLOSE_NAMES | extra_close_names
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, summary_zone_key)
        lp = w.path.lower()
        ln = w.name.lower()
        if skip_node_fn is not None and skip_node_fn(w, lp, ln):
            continue
        if w.name in close_names:
            buckets["window_actions"].append(replace(w, zone_key="window_actions"))
            continue
        if w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in ln or k in lp for k in ("filter", "search", "sort")):
            target = classifier_fn(w, lp, ln)
            if target in buckets and target != summary_zone_key and target != "search_and_filters":
                buckets[target].append(replace(w, zone_key=target))
            else:
                buckets["search_and_filters"].append(replace(w, zone_key="search_and_filters"))
            continue
        zkey = classifier_fn(w, lp, ln)
        if zkey not in buckets:
            zkey = summary_zone_key if summary_zone_key in buckets else zone_specs[0][0]
        buckets[zkey].append(replace(w, zone_key=zkey))

    zones: list[ScreenZone] = []
    emitted_keys: set[str] = set()
    for zkey, ztitle in zone_specs:
        emitted_keys.add(zkey)
        items = buckets.get(zkey, [])
        if not items:
            continue
        sort_widget_group(items, summary_card_name if zkey == summary_zone_key else "")
        zones.append(make_zone(zkey, ztitle, items))

    default_tail = (
        ("tabs", CANONICAL_ZONE_TITLE_TABS),
        ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
        ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
    )
    for zkey, ztitle in default_tail:
        if zkey in emitted_keys:
            continue
        items = buckets.get(zkey, [])
        if not items:
            continue
        sort_widget_group(items)
        zones.append(make_zone(zkey, ztitle, items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=is_modal,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text or title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _route_lifestyle(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "lifestyles"
    if any(k in lp for k in ("/lifestyles/", "/lifestyle_selection/")):
        return "lifestyles"
    return "main"


def _route_intrigue(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln in ("open_scheme_tab", "open_hooks_and_secrets_tab", "open_puppets_tab"):
        return "tabs"
    if any(k in lp for k in ("/discovered_schemes/", "/known_schemes_grid/", "/known_scheme_members/", "/scheme_countermeasure_icons/")):
        return "discovered_and_defense"
    if any(k in lp or k in ln for k in ("/my_hooks/", "/hooks_on_me/", "/my_secrets/", "/scroll_puppet_decisions/", "hook", "secret", "puppet", "blackmail", "expose")):
        return "hooks_and_secrets"
    return "schemes"


def _route_factions(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln in ("open_factions_against_liege_tab", "open_factions_against_you_tab"):
        return "tabs"
    if any(k in lp or k in ln for k in ("/joinable_factions/", "/creatable_factions/", "/potential_factions/", "create_faction", "join")):
        return "available_factions"
    return "main"


def _route_faith(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if any(k in lp for k in ("/holy_sites/", "/tab_holy_sites/", "/holy_orders/", "/tab_holy_orders/")):
        return "holy_sites_and_orders"
    if any(k in lp or k in ln for k in ("/sins_and_virtues/", "/actions/", "/archbishop/", "create_head_of_faith", "create_rite", "convert_rite", "edit_rite")):
        return "virtues_and_actions"
    return "main"


def _route_culture(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln == "innovations_tab_tutorial_uses_this":
        return "tabs"
    if any(k in lp for k in ("/era_groups/", "/selected_culture_era/", "/innovations_area_tutorial_uses_this/")):
        return "eras_and_innovations"
    return "main"


def classify_realm_strategy_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify Lifestyle, Intrigue, Factions, Faith, and Culture with domain-specific zones."""
    root = container.root_name
    if root in ("character_lifestyle_window", "character_focus_window"):
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Focus e Perk Stile di Vita"),
                ("lifestyles", "Scelta Stile di Vita"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_lifestyle,
            summary_card_name="lifestyle_summary_card",
            summary_zone_key="main",
        )
    if root == "intrigue_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("schemes", "I Tuoi Complotti"),
                ("discovered_and_defense", "Complotti Scoperti e Contromisure"),
                ("hooks_and_secrets", "Ganci, Segreti e Burattini"),
                ("tabs", "Schede Intrigo"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_intrigue,
            summary_card_name="intrigue_summary_card",
            summary_zone_key="schemes",
        )
    if root == "factions_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Fazioni Attive e Minacce"),
                ("available_factions", "Fazioni Disponibili o Creabili"),
                ("tabs", "Schede Fazioni"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_factions,
            summary_card_name="factions_summary_card",
            summary_zone_key="main",
        )
    if root == "faith_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Dogmi, Dottrine e Credenze"),
                ("virtues_and_actions", "Virtù, Peccati e Azioni Fede"),
                ("holy_sites_and_orders", "Luoghi Sacri e Ordini"),
                ("tabs", "Schede Fede"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_faith,
            summary_card_name="faith_summary_card",
            summary_zone_key="main",
        )
    return build_partitioned_dialog(
        container,
        raw_nodes,
        enriched_nodes,
        include_labels,
        zone_specs=(
            ("main", "Pilastri e Tradizioni Culturali"),
            ("eras_and_innovations", "Epoche e Innovazioni"),
            ("tabs", "Schede Cultura"),
            ("window_actions", "Azioni Finestra"),
        ),
        classifier_fn=_route_culture,
        summary_card_name="culture_summary_card",
        summary_zone_key="main",
    )
