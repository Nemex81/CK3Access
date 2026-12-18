# -*- coding: UTF-8 -*-
"""Dedicated pure-Python multi-zone classifiers for R7 secondary Faith and Culture windows."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_TABS,
)
from .models import RawContainer, RawNode, ScreenDialog, WidgetKind, WidgetNode
from .realm_strategy_classifier import build_partitioned_dialog
from .text_cleaner import clean_jomini_text

FAITH_CULTURE_SECONDARY_ROOTS: frozenset[str] = frozenset(
    {
        "holy_site_window",
        "holy_site_creation_window",
        "rite_creation_window",
        "faith_conversion_window",
        "window_personal_beliefs",
        "change_ghw_target_window",
        "hybridize_culture_window",
        "diverge_culture_window",
        "add_tradition_window",
        "replace_pillar_window",
    }
)

_SYNTH_OPTION_RE = re.compile(r"^(?:Opzione|Scheda)\s+\d+$", re.IGNORECASE)
_HYBRIDIZE_TAB_TITLES: tuple[str, ...] = ("Pilastri", "Tradizioni", "Estetica")
_PERSONAL_BELIEFS_TAB_TITLES: tuple[str, ...] = ("Dogmi personali", "Dottrine personali")
_DIVERGE_TAB_TITLES: tuple[str, ...] = ("Pilastri e Tradizioni", "Estetica e Nomi")

_RITE_DOCTRINE_PREFIXES: tuple[str, ...] = (
    "/tenets",
    "/tenets_grid/",
    "/tenets_in_group",
    "/doctrines/",
    "/doctrines_grid_main_group/",
    "/doctrines_grid_marriage/",
    "/doctrines_grid_crimes/",
    "/doctrines_grid_clergy/",
    "/doctrines_grid_precepts/",
)


def is_synthetic_placeholder(text: str) -> bool:
    return bool(_SYNTH_OPTION_RE.match(text.strip()))


def nearby_static_labels(
    node: RawNode,
    raw_nodes: tuple[RawNode, ...],
    *,
    max_dy: float = 95.0,
    max_dx: float = 360.0,
    limit: int = 3,
) -> list[str]:
    candidates: list[tuple[float, str]] = []
    seen: set[str] = set()
    for other in raw_nodes:
        if other.interactive or not other.label.strip():
            continue
        dy = abs(other.sort_y - node.sort_y)
        dx = abs(other.sort_x - node.sort_x)
        if dy > max_dy or dx > max_dx:
            continue
        cleaned = clean_jomini_text(other.label)
        if not cleaned or is_synthetic_placeholder(cleaned):
            continue
        low = cleaned.lower()
        if low in seen or low in ("select", "done", "cancel", "confirm"):
            continue
        seen.add(low)
        candidates.append((dy + (dx * 0.25), cleaned))
    candidates.sort(key=lambda pair: pair[0])
    return [text for _, text in candidates[:limit]]


def _resolve_ghw_target_button_label(node: RawNode, raw_nodes: tuple[RawNode, ...]) -> str:
    """Match a GHW title SELECT button strictly to the vertical card containing it (titles_grid is a vbox)."""
    card_labels = [
        r
        for r in raw_nodes
        if not r.interactive
        and r.label.strip()
        and ("/titles_scroll_area/" in r.path.lower() or "/titles_grid/" in r.path.lower() or "/title_button/" in r.path.lower())
        and r.name in ("text", "defenders_label")
        and -20.0 <= (node.sort_y - r.sort_y) <= 135.0
    ]
    # Keep only the closest card above this button (closest text + its defenders_label)
    title_text = ""
    defenders_text = ""
    text_candidates = [r for r in card_labels if r.name == "text"]
    if text_candidates:
        best_title = min(text_candidates, key=lambda r: abs(node.sort_y - r.sort_y))
        title_text = clean_jomini_text(best_title.label)
        def_candidates = [
            r
            for r in card_labels
            if r.name == "defenders_label" and -10.0 <= (r.sort_y - best_title.sort_y) <= 75.0
        ]
        if def_candidates:
            best_def = min(def_candidates, key=lambda r: abs(r.sort_y - best_title.sort_y))
            defenders_text = clean_jomini_text(best_def.label)
    parts = [p for p in (title_text, defenders_text) if p]
    if not parts:
        parts = nearby_static_labels(node, raw_nodes, max_dy=65.0, max_dx=480.0, limit=2)
    return f"Seleziona bersaglio: {', '.join(parts)}" if parts else "Seleziona titolo bersaglio"


def _resolve_faith_culture_nodes(
    root: str,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
) -> tuple[RawNode, ...]:
    """Refine opaque Paradox labels and synthetic placeholders using real GUI context."""
    tab_counter = 0
    action_counter = 0
    out: list[RawNode] = []

    for node in enriched_nodes:
        lp = node.path.lower()
        ln = node.name.lower()
        cur_label = clean_jomini_text(node.label)
        tip_low = node.static_tooltip.lower()
        new_label = cur_label

        if root == "holy_site_window" and "holy_site_remove_artifact" in cur_label.lower():
            new_label = "Rimuovi artefatto consacrato"
        elif root == "holy_site_creation_window":
            if (
                "holy_site_creation_action_button_create" in cur_label.lower()
                or "holy_site_creation_action_button_create" in tip_low
                or (node.interactive and cur_label.lower() == "create")
            ):
                new_label = "Consacra nuovo luogo sacro"
        elif root == "change_ghw_target_window":
            if "/title_button/" in lp and node.interactive and (
                not cur_label or cur_label.lower() in ("select", "seleziona") or is_synthetic_placeholder(cur_label)
            ):
                new_label = _resolve_ghw_target_button_label(node, raw_nodes)
        elif root in ("window_personal_beliefs", "hybridize_culture_window", "diverge_culture_window"):
            if node.kind == WidgetKind.TAB or "/tab_buttons/" in lp or "/tabs/" in lp:
                if not cur_label or is_synthetic_placeholder(cur_label):
                    titles = (
                        _PERSONAL_BELIEFS_TAB_TITLES
                        if root == "window_personal_beliefs"
                        else (_HYBRIDIZE_TAB_TITLES if root == "hybridize_culture_window" else _DIVERGE_TAB_TITLES)
                    )
                    if tab_counter < len(titles):
                        new_label = f"Scheda {titles[tab_counter]}"
                    else:
                        near = nearby_static_labels(node, raw_nodes, max_dy=45.0, limit=2)
                        new_label = f"Scheda {near[0]}" if near else "Scheda sezione"
                    tab_counter += 1

        if root == "diverge_culture_window" and ln == "done":
            if "/tradition_selection/" in lp or cur_label.lower() == "cancel":
                new_label = "Annulla scelta tradizione"
            elif not cur_label or cur_label.lower() == "done":
                new_label = "Conferma sezione"
        elif root in ("add_tradition_window", "replace_pillar_window"):
            if ln == "done" and (not cur_label or cur_label.lower() in ("done", "conferma")):
                new_label = "Conferma selezione"
            elif ln == "decline_button" and (not cur_label or cur_label.lower() in ("cancel", "decline")):
                new_label = "Annulla e chiudi"

        if node.interactive and (not new_label or is_synthetic_placeholder(new_label)):
            row_dy = 45.0 if root == "window_personal_beliefs" else 95.0
            row_dx = 460.0 if root == "window_personal_beliefs" else 360.0
            near = nearby_static_labels(node, raw_nodes, max_dy=row_dy, max_dx=row_dx)
            if near:
                new_label = ", ".join(near)
            elif ln and ln not in ("button_primary", "button_standard", "button_tab"):
                new_label = ln.replace("_", " ").capitalize()
            else:
                action_counter += 1
                if root in ("add_tradition_window", "replace_pillar_window"):
                    new_label = f"Elemento disponibile {action_counter}"
                elif root == "holy_site_window":
                    new_label = f"Slot o artefatto sacro {action_counter}"
                elif root == "holy_site_creation_window":
                    new_label = f"Opzione luogo sacro {action_counter}"
                elif root == "rite_creation_window":
                    new_label = f"Dottrina o dogma {action_counter}"
                elif root == "window_personal_beliefs":
                    new_label = f"Dogma o dottrina personale {action_counter}"
                else:
                    new_label = f"Controllo {root.replace('_', ' ')} {action_counter}"

        if new_label != node.label:
            out.append(replace(node, label=new_label))
        else:
            out.append(node)
    return tuple(out)


def _skip_holy_site_node(w: WidgetNode, lp: str, ln: str) -> bool:
    if ln == "remove_button" and "holy_site_remove_artifact" not in w.label.lower():
        # Overlay alpha=0 inside window_holy_site / window_holy_site_creation
        if not w.interactive or w.class_name in ("widget", "icon", ""):
            return True
    return False


def _skip_culture_reset_icon(w: WidgetNode, lp: str, ln: str) -> bool:
    return ln == "reset" and not w.interactive


def _route_holy_site(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        "/holy_site_slots/" in lp
        or ln in ("enshrined_artifact_button", "empty_slot_button", "remove_button")
        or "artefatto consacrato" in w.label.lower()
    ):
        return "holy_slots"
    if "/equippable_artifacts_list/" in lp or "/available_holy_site_types_list/" in lp or ln == "title_button":
        return "candidates_and_artifacts"
    low_lbl = w.label.lower()
    if any(tok in low_lbl for tok in ("remove relic", "rimuovi artefatto", "enshrine", "consacra artefatto", "scambia", "swap")):
        return "holy_slots"
    return "main"


def _route_rite_creation(w: WidgetNode, lp: str, ln: str) -> str:
    # Editboxes live in name_selection and must not land in search_and_filters (realm_strategy_classifier:171)
    if w.kind == WidgetKind.EDIT or "/name_selection/" in lp or ln == "name_selection":
        return "naming"
    if any(p in lp for p in _RITE_DOCTRINE_PREFIXES) or ln in (
        "tenets_grid",
        "tenets_in_group",
        "doctrines_grid_main_group",
        "doctrines_grid_marriage",
        "doctrines_grid_crimes",
        "doctrines_grid_clergy",
        "doctrines_grid_precepts",
    ):
        return "tenets_and_doctrines"
    return "main"


def _route_faith_conversion(w: WidgetNode, lp: str, ln: str) -> str:
    if "/old_faith_tolerance/" in lp or ln in ("cost", "missing", "old_faith_tolerance"):
        return "cost_and_consequences"
    return "main"


def _route_personal_beliefs(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "/tabs/" in lp:
        return "tabs"
    if (
        "/personal_tenets_tutorial_uses_this/" in lp
        or "/spiritual_fulfillment_tutorial_uses_this/" in lp
        or ln in ("personal_tenets_tutorial_uses_this", "spiritual_fulfillment_tutorial_uses_this")
    ):
        return "beliefs_and_fulfillment"
    return "main"


def _route_ghw_target(w: WidgetNode, lp: str, ln: str) -> str:
    if "/titles_scroll_area/" in lp or "/titles_grid/" in lp or "/title_button/" in lp or ln == "title_button":
        return "targets"
    return "main"


_DIVERGE_CATEGORY_LABELS: frozenset[str] = frozenset(
    {"reame", "realm", "combattimento", "combat", "militari", "sociali", "societal", "rituali", "ritual", "regionali", "regional"}
)


def _route_hybridize_or_diverge_culture(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        w.kind == WidgetKind.TAB
        or "/tab_buttons/" in lp
        or (
            "/tradition_selection/" in lp
            and "/scrollbox" not in lp
            and ln != "done"
            and w.kind == WidgetKind.BUTTON
            and (bool(w.shortcut_hint.strip()) or w.label.strip().lower() in _DIVERGE_CATEGORY_LABELS)
        )
    ):
        return "tabs"
    if (
        any(
            frag in lp
            for frag in (
                "/pillars_tab_content/",
                "/tradtions_tab_content/",
                "/tradtions_scrollbox/",
                "/aesthetic_tab_content/",
                "/pillars tab/",
                "/tradition_selection/",
                "/name_selection/",
            )
        )
        or ln in ("pillars_tab_content", "tradtions_tab_content", "tradtions_scrollbox", "aesthetic_tab_content", "pillars tab")
    ):
        return "pillars_and_traditions"
    return "main"


def _route_tradition_or_pillar(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if "/tradition_selection/" in lp or "/pillar_selection/" in lp or ln in ("tradition_selection", "pillar_selection"):
        return "choices"
    return "main"


def classify_faith_or_culture_secondary_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify R7 secondary Faith and Culture windows using real CK3 1.21.2 GUI hierarchies."""
    root = container.root_name
    refined = _resolve_faith_culture_nodes(root, raw_nodes, enriched_nodes)

    if root == "holy_site_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Luogo Sacro e Fede"),
                ("holy_slots", "Slot Artefatti Sacri"),
                ("candidates_and_artifacts", "Artefatti Selezionabili"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_holy_site,
            summary_card_name="holy_site_summary_card",
            skip_node_fn=_skip_holy_site_node,
        )

    if root == "holy_site_creation_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Creazione Luogo Sacro e Fede"),
                ("candidates_and_artifacts", "Tipi Luogo Sacro e Baronie"),
                ("holy_slots", "Slot Artefatti Sacri"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_holy_site,
            summary_card_name="holy_site_creation_summary_card",
            skip_node_fn=_skip_holy_site_node,
        )

    if root == "rite_creation_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Rito, Costi e Conferma"),
                ("naming", "Nome e Descrizione Fede"),
                ("tenets_and_doctrines", "Dogmi e Dottrine del Rito"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_rite_creation,
            summary_card_name="rite_creation_summary_card",
        )

    if root == "faith_conversion_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Conversione Fede e Conferma"),
                ("cost_and_consequences", "Costi, Requisiti e Tolleranza"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_faith_conversion,
            summary_card_name="faith_conversion_summary_card",
        )

    if root == "window_personal_beliefs":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Credenze Personali e Riepilogo"),
                ("beliefs_and_fulfillment", "Dogmi Personali e Appagamento"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_personal_beliefs,
            summary_card_name="personal_beliefs_summary_card",
        )

    if root == "change_ghw_target_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Costo e Conferma Cambio Bersaglio"),
                ("targets", "Titoli Bersaglio e Difensori"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_ghw_target,
            summary_card_name="change_ghw_target_summary_card",
        )

    if root in ("hybridize_culture_window", "diverge_culture_window"):
        main_title = (
            "Ibridazione Culturale e Conferma"
            if root == "hybridize_culture_window"
            else "Divergenza Culturale, Costi e Conferma"
        )
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", main_title),
                ("pillars_and_traditions", "Pilastri, Tradizioni ed Estetica"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_hybridize_or_diverge_culture,
            summary_card_name=f"{root}_summary_card",
            skip_node_fn=_skip_culture_reset_icon,
        )

    if root == "add_tradition_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Aggiungi Tradizione e Conferma"),
                ("choices", "Tradizioni Disponibili e Costi"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_tradition_or_pillar,
            summary_card_name="add_tradition_summary_card",
            extra_close_names=frozenset({"decline_button"}),
        )

    # replace_pillar_window
    return build_partitioned_dialog(
        container,
        raw_nodes,
        refined,
        include_labels,
        zone_specs=(
            ("main", "Sostituisci Pilastro e Conferma"),
            ("choices", "Pilastri Disponibili e Costi"),
            ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
        ),
        classifier_fn=_route_tradition_or_pillar,
        summary_card_name="replace_pillar_summary_card",
        extra_close_names=frozenset({"decline_button"}),
    )


__all__ = (
    "FAITH_CULTURE_SECONDARY_ROOTS",
    "classify_faith_or_culture_secondary_window",
    "is_synthetic_placeholder",
    "nearby_static_labels",
)
