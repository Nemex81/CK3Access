# -*- coding: UTF-8 -*-
"""AST-pure contextual row/entity direct action resolver for CK3 Next Gen."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .models import ScreenDialog, WidgetKind, WidgetNode

__all__ = (
    "RowActionRole",
    "RowActionChoice",
    "RowActionPlan",
    "classify_row_widget_role",
    "resolve_row_actions",
    "format_row_actions_announcement",
)


class RowActionRole(str, Enum):
    """Deterministic functional role of a widget inside a row or entity group."""

    PRIMARY_ACTION = "primary_action"
    SECONDARY_ACTION = "secondary_action"
    INSPECT_OR_PORTRAIT = "inspect_or_portrait"
    TASK_OR_TOGGLE = "task_or_toggle"
    DETAIL_BADGE = "detail_badge"


@dataclass(frozen=True)
class RowActionChoice:
    """Single resolved direct action target on a row or entity."""

    role: RowActionRole
    widget: WidgetNode
    right_click: bool
    display_label: str
    reason: str


@dataclass(frozen=True)
class RowActionPlan:
    """Resolved primary/secondary direct actions and full list for a row."""

    entity_label: str
    primary: RowActionChoice | None
    secondary: RowActionChoice | None
    all_actions: tuple[RowActionChoice, ...]


_SECONDARY_WIDGET_NAMES: frozenset[str] = frozenset(
    {
        "fire_courtier",
        "revoke",
        "execute",
        "release",
        "scheme_stop",
        "leave",
        "button_dismiss",
        "lock_from_mass_actions",
        "automate_position",
        "councillor_realm",
        "faction_members",
        "show_members_2",
        "show_members_against_liege_2",
        "show_members_tageting_factions_2",
    }
)

_SECONDARY_LABEL_PREFIXES: tuple[str, ...] = (
    "licenzia ",
    "abbandona ",
    "giustizia prigioniero:",
    "giustizia:",
    "libera prigioniero:",
    "rilascia:",
    "ignora suggerimento",
    "automazione ",
    "azioni reame consigliere",
    "mostra o nascondi membri fazione",
    "lascia ",
    "blocca da azioni di massa",
)

_PRIMARY_WIDGET_NAMES: frozenset[str] = frozenset(
    {
        "replace",
        "replace_courtier",
        "add_to_position",
        "reassign_to_position",
        "swap_position",
        "recruit_guest",
        "ransom",
        "scheme_agents",
        "button_go_to",
        "select",
        "show_tasks",
    }
)

_PRIMARY_LABEL_PREFIXES: tuple[str, ...] = (
    "seleziona candidato:",
    "recluta a corte:",
    "recluta ospite:",
    "assegna al consiglio:",
    "riassegna al consiglio:",
    "scambia seggio:",
    "sostituisci ",
    "riscatta prigioniero:",
)


def classify_row_widget_role(widget: WidgetNode) -> RowActionRole:
    """Classify a widget into a deterministic RowActionRole."""
    path_low = (widget.path or "").lower()
    if (
        not widget.interactive
        or widget.class_name == "CPdxGuiIcon"
        or widget.name in ("trait_icon", "rite_button")
        or (
            widget.kind == WidgetKind.BUTTON_GROUP
            and (widget.zone_key == "character_grid_details" or "/characters_grid/" in path_low)
        )
    ):
        return RowActionRole.DETAIL_BADGE

    lbl_low = " ".join((widget.label or "").split()).casefold()
    if widget.name in _SECONDARY_WIDGET_NAMES or any(
        lbl_low.startswith(pfx) for pfx in _SECONDARY_LABEL_PREFIXES
    ):
        return RowActionRole.SECONDARY_ACTION

    if (
        widget.name in _PRIMARY_WIDGET_NAMES
        or "/show_tasks" in path_low
        or any(lbl_low.startswith(pfx) for pfx in _PRIMARY_LABEL_PREFIXES)
    ):
        return RowActionRole.PRIMARY_ACTION

    if (
        widget.kind == WidgetKind.TOGGLE
        or "/council_position_tasks/" in path_low
        or "/task_items/" in path_low
    ):
        return RowActionRole.TASK_OR_TOGGLE

    if widget.kind == WidgetKind.PORTRAIT or widget.name == "title_button":
        return RowActionRole.INSPECT_OR_PORTRAIT

    return RowActionRole.PRIMARY_ACTION


def _choice_for(
    widget: WidgetNode,
    role: RowActionRole,
    *,
    right_click: bool = False,
    display_label: str = "",
    reason: str = "",
) -> RowActionChoice:
    lbl = (display_label or widget.label or widget.name or "Azione").strip()
    return RowActionChoice(
        role=role,
        widget=widget,
        right_click=right_click,
        display_label=lbl,
        reason=reason,
    )


def _pick_preferred(candidates: list[tuple[WidgetNode, RowActionRole]]) -> tuple[WidgetNode, RowActionRole] | None:
    if not candidates:
        return None
    for w, r in candidates:
        if w.enabled:
            return (w, r)
    return candidates[0]


def resolve_row_actions(base_scr: ScreenDialog, current_item: WidgetNode) -> RowActionPlan:
    """Resolve primary, secondary, and full direct actions for current_item on base_scr."""
    entity_label = (current_item.group_label or current_item.label or "").strip()

    if current_item.group_key:
        group_widgets: list[WidgetNode] = []
        seen_ids: set[int] = set()
        for w in base_scr.detail_items_for_group(current_item.group_key):
            if w.widget_id in seen_ids:
                continue
            seen_ids.add(w.widget_id)
            role = classify_row_widget_role(w)
            if role != RowActionRole.DETAIL_BADGE:
                group_widgets.append(w)
        for zone in base_scr.zones:
            for w in zone.items:
                if w.group_key != current_item.group_key or w.widget_id in seen_ids:
                    continue
                seen_ids.add(w.widget_id)
                role = classify_row_widget_role(w)
                if role != RowActionRole.DETAIL_BADGE:
                    group_widgets.append(w)

        classified: list[tuple[WidgetNode, RowActionRole]] = [
            (w, classify_row_widget_role(w)) for w in group_widgets
        ]
        prim_cands = [(w, r) for w, r in classified if r == RowActionRole.PRIMARY_ACTION]
        task_cands = [(w, r) for w, r in classified if r == RowActionRole.TASK_OR_TOGGLE]
        port_cands = [(w, r) for w, r in classified if r == RowActionRole.INSPECT_OR_PORTRAIT]
        sec_cands = [(w, r) for w, r in classified if r == RowActionRole.SECONDARY_ACTION]

        chosen_prim = _pick_preferred(prim_cands) or _pick_preferred(task_cands) or _pick_preferred(port_cands)
        primary: RowActionChoice | None = None
        if chosen_prim is not None:
            pw, pr = chosen_prim
            primary = _choice_for(pw, pr, right_click=False, reason=f"group_{pr.value}")

        prim_id = primary.widget.widget_id if primary is not None else None
        sec_filtered = [(w, r) for w, r in sec_cands if w.widget_id != prim_id]
        chosen_sec = _pick_preferred(sec_filtered)
        if chosen_sec is None:
            fallback_action_cands = [
                (w, r)
                for w, r in (prim_cands + task_cands)
                if w.widget_id != prim_id
            ]
            chosen_sec = _pick_preferred(fallback_action_cands)

        secondary: RowActionChoice | None = None
        if chosen_sec is not None:
            sw, sr = chosen_sec
            secondary = _choice_for(sw, sr, right_click=False, reason=f"group_{sr.value}")
        else:
            portrait_only = [
                (w, r)
                for w, r in classified
                if w.kind == WidgetKind.PORTRAIT and w.interactive
            ]
            chosen_port = _pick_preferred(portrait_only)
            if chosen_port is not None:
                pw, _ = chosen_port
                secondary = _choice_for(
                    pw,
                    RowActionRole.INSPECT_OR_PORTRAIT,
                    right_click=True,
                    display_label="Menu interazioni",
                    reason="portrait_context_fallback",
                )

        all_actions: list[RowActionChoice] = []
        seen_pairs: set[tuple[int, bool]] = set()
        for ch in (primary, secondary):
            if ch is not None and (ch.widget.widget_id, ch.right_click) not in seen_pairs:
                seen_pairs.add((ch.widget.widget_id, ch.right_click))
                all_actions.append(ch)
        for w, r in classified:
            if (w.widget_id, False) not in seen_pairs:
                seen_pairs.add((w.widget_id, False))
                all_actions.append(_choice_for(w, r, right_click=False, reason=f"group_{r.value}"))

        return RowActionPlan(
            entity_label=entity_label,
            primary=primary,
            secondary=secondary,
            all_actions=tuple(all_actions),
        )

    # Caso B: riga singola (group_key vuoto)
    role = classify_row_widget_role(current_item)
    if not current_item.interactive or role == RowActionRole.DETAIL_BADGE:
        return RowActionPlan(
            entity_label=entity_label,
            primary=None,
            secondary=None,
            all_actions=(),
        )

    primary = _choice_for(current_item, role, right_click=False, reason="single_primary")
    secondary = None
    lbl = (current_item.label or current_item.name or "Voce").strip()
    if current_item.kind == WidgetKind.PORTRAIT:
        secondary = _choice_for(
            current_item,
            role,
            right_click=True,
            display_label="Menu interazioni",
            reason="single_portrait_right_click",
        )
    elif (
        base_scr.screen_key == "message_feed_panel"
        and current_item.zone_key == "active_actions"
        and current_item.name == "action_icon"
    ):
        secondary = _choice_for(
            current_item,
            role,
            right_click=True,
            display_label="Scarta avviso",
            reason="feed_action_icon_dismiss",
        )
    elif base_scr.screen_key == "tactical_war_panel" and current_item.client_point is not None:
        secondary = _choice_for(
            current_item,
            role,
            right_click=True,
            display_label=f"Ordine o clic destro su {lbl}",
            reason="tactical_right_click",
        )
    elif base_scr.screen_key in ("map_radar_panel", "action_items"):
        secondary = _choice_for(
            current_item,
            role,
            right_click=True,
            display_label=f"Clic destro su {lbl}",
            reason=f"{base_scr.screen_key}_right_click",
        )

    all_single = tuple(ch for ch in (primary, secondary) if ch is not None)
    return RowActionPlan(
        entity_label=entity_label,
        primary=primary,
        secondary=secondary,
        all_actions=all_single,
    )


def format_row_actions_announcement(plan: RowActionPlan) -> str:
    """Format a linear Italian NVDA announcement of available direct actions."""
    if plan.primary is None and plan.secondary is None:
        return "Nessuna azione diretta disponibile per questa voce."

    def _fmt(ch: RowActionChoice) -> str:
        if not ch.widget.enabled:
            return f"{ch.display_label} (non disponibile)"
        return ch.display_label

    prefix = f"Azioni per {plan.entity_label}: " if plan.entity_label else "Azioni: "
    if plan.primary is not None and plan.secondary is not None:
        return f"{prefix}1, {_fmt(plan.primary)}; 2, {_fmt(plan.secondary)}."
    if plan.primary is not None:
        return f"{prefix}1, {_fmt(plan.primary)}."
    assert plan.secondary is not None
    return f"{prefix}2, {_fmt(plan.secondary)}."
