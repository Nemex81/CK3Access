# -*- coding: UTF-8 -*-
"""Dedicated pure-Python multi-zone classifiers for R7 secondary Dynasty, Lists, Activities, Travel and Tournament windows."""

from __future__ import annotations

from dataclasses import replace
import re

from .faith_culture_secondary_classifier import is_synthetic_placeholder, nearby_static_labels
from .gameplay_classifier import CANONICAL_ZONE_TITLE_ACTIONS, CANONICAL_ZONE_TITLE_FILTERS, CANONICAL_ZONE_TITLE_TABS
from .models import RawContainer, RawNode, ScreenDialog, WidgetKind, WidgetNode
from .realm_strategy_classifier import build_partitioned_dialog
from .text_cleaner import clean_jomini_text

DYNASTY_ACTIVITIES_SECONDARY_ROOTS: frozenset[str] = frozenset(
    {
        "dynasty_legacy_window",
        "dynasty_house_members_view",
        "dynasty_tree_view",
        "window_house_aspiration",
        "window_house_relation_history",
        "lineage_window",
        "memories_window",
        "kill_list",
        "artifact_kill_list",
        "languages_window",
        "activity_list",
        "activity_list_detail_host",
        "activity_list_detail_invite",
        "activity_intent_selection",
        "activity_guest_list",
        "activity_log",
        "travel_option_selection_window",
        "tournament_contest_information",
        "tournament_my_attending_knights_view",
    }
)

_HOUSE_ASPIRATION_SYNTH_RE = re.compile(r"^Opzione\s+aspirazione\s+casata\s+\d+$", re.IGNORECASE)
_TEXT_RECORD_ROOTS: frozenset[str] = frozenset(
    {
        "window_house_relation_history",
        "memories_window",
        "activity_log",
        "lineage_window",
        "dynasty_legacy_window",
    }
)


def _is_r7_synthetic(text: str) -> bool:
    stripped = text.strip()
    return is_synthetic_placeholder(stripped) or bool(_HOUSE_ASPIRATION_SYNTH_RE.match(stripped))


def _row_bucket_y(nodes: list[RawNode], tol_px: float = 28.0) -> list[list[RawNode]]:
    ordered = sorted(nodes, key=lambda n: (n.sort_y, n.sort_x))
    groups: list[list[RawNode]] = []
    for node in ordered:
        if not groups or abs(node.sort_y - groups[-1][0].sort_y) > tol_px:
            groups.append([node])
        else:
            groups[-1].append(node)
    return groups


def _make_story_raw_node(rep: RawNode, suffix_mask: int, name: str, label: str) -> RawNode:
    return RawNode(
        widget_id=rep.widget_id ^ suffix_mask,
        name=name,
        class_name="StoryRecordLabel",
        kind=WidgetKind.LABEL,
        path=rep.path,
        label=label,
        enabled=True,
        interactive=False,
        sort_x=rep.sort_x,
        sort_y=rep.sort_y,
        width=rep.width,
        height=rep.height,
    )


def resolve_tournament_knight_button_label(
    node: RawNode,
    all_nodes: tuple[RawNode, ...],
    raw_nodes: tuple[RawNode, ...],
) -> str | None:
    """Resolve anonymous or unlabelled spectate/participate buttons inside tournament_my_attending_knights_view."""
    ln = node.name.lower()
    lp = node.path.lower()
    if (
        ln not in ("button_contest_spectate", "button_contest_participate")
        and "/attedning_characters_list/" not in lp
        and "/tournament_my_attending_knights/" not in lp
    ):
        return None
    if not node.interactive:
        return None

    cur = clean_jomini_text(node.label)
    cur_low = cur.lower()
    is_stepper_false_label = cur_low.endswith("valore precedente") or cur_low.endswith("valore successivo")
    if cur and not _is_r7_synthetic(cur) and not is_stepper_false_label and ln not in ("button_contest_spectate", "button_contest_participate"):
        return None

    tip = node.static_tooltip.lower()
    action_role = ""
    if ln == "button_contest_spectate" or "spectat" in tip or "osserv" in tip or "spettator" in tip:
        action_role = "Osserva sfida"
    elif ln == "button_contest_participate" or "participat" in tip or "partecip" in tip:
        action_role = "Partecipa alla sfida"
    else:
        # Both buttons share the row in an hbox (left=spectate, right=participate)
        siblings = [
            other
            for other in all_nodes
            if other.interactive
            and ("/attedning_characters_list/" in other.path.lower() or "/tournament_my_attending_knights/" in other.path.lower())
            and abs(other.sort_y - node.sort_y) <= 12.0
            and other.width <= 120.0
        ]
        if len(siblings) >= 2:
            ordered = sorted(siblings, key=lambda o: o.sort_x)
            action_role = "Osserva sfida" if node.widget_id == ordered[0].widget_id else "Partecipa alla sfida"

    if not action_role:
        return None

    knight_labels = [
        clean_jomini_text(r.label)
        for r in raw_nodes
        if not r.interactive
        and r.label.strip()
        and ("/attedning_characters_list/" in r.path.lower() or "/tournament_my_attending_knights/" in r.path.lower())
        and -85.0 <= (node.sort_y - r.sort_y) <= 20.0
    ]
    unique_parts: list[str] = []
    seen: set[str] = set()
    for part in knight_labels:
        if part and not _is_r7_synthetic(part) and part.lower() not in seen:
            seen.add(part.lower())
            unique_parts.append(part)
            if len(unique_parts) >= 2:
                break
    return f"{action_role} ({', '.join(unique_parts)})" if unique_parts else action_role


def _extract_house_relation_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    row_nodes = [
        n
        for n in raw_nodes
        if (
            "/house_relation_changes/" in n.path.lower()
            or n.name
            in (
                "house_relation_change_description",
                "house_relation_change_amount",
                "house_relation_no_change_amount",
                "house_relation_change_date",
            )
        )
        and not n.interactive
        and n.label.strip()
    ]
    # Each history card starts with house_relation_change_description and may span multiline + lower level label
    groups: list[list[RawNode]] = []
    for n in sorted(row_nodes, key=lambda item: (item.sort_y, item.sort_x)):
        if n.name == "house_relation_change_description" or not groups or (n.sort_y - groups[-1][0].sort_y) > 95.0:
            groups.append([n])
        else:
            groups[-1].append(n)

    out: list[RawNode] = []
    for idx, grp in enumerate(groups):
        parts: list[str] = []
        seen: set[str] = set()
        for item in sorted(grp, key=lambda n: (0 if n.name == "house_relation_change_description" else 1, n.sort_y, n.sort_x)):
            txt = clean_jomini_text(item.label)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        if not parts:
            continue
        out.append(_make_story_raw_node(grp[0], 0x7100 + idx, f"house_relation_record_{idx + 1}", " — ".join(parts)))
    return out


def _extract_activity_log_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    log_nodes = [
        n
        for n in raw_nodes
        if (
            "/log_entries_list/" in n.path.lower()
            or "/log_entry/" in n.path.lower()
            or n.name in ("log_title", "log_date", "log_desc_only_text", "log_character", "log_target", "log_target_small")
        )
        and n.label.strip()
    ]
    by_entry: dict[str, list[RawNode]] = {}
    fallback_nodes: list[RawNode] = []
    for n in sorted(log_nodes, key=lambda item: (item.sort_y, item.sort_x)):
        lp = n.path.lower()
        if "/log_entry" in lp:
            prefix = lp.split("/log_entry")[0] + "/log_entry"
            idx_key = f"{prefix}:{int(round(n.sort_y / 140.0))}"
            by_entry.setdefault(idx_key, []).append(n)
        else:
            fallback_nodes.append(n)

    buckets = list(by_entry.values()) if by_entry else _row_bucket_y(fallback_nodes, tol_px=120.0)
    out: list[RawNode] = []
    for idx, grp in enumerate(buckets):
        parts: list[str] = []
        seen: set[str] = set()
        for item in sorted(grp, key=lambda n: (n.sort_y, n.sort_x)):
            txt = clean_jomini_text(item.label)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        if not parts:
            continue
        out.append(_make_story_raw_node(grp[0], 0x7200 + idx, f"activity_log_record_{idx + 1}", " | ".join(parts)))
    return out


def _extract_memory_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    # Only extract memory rows inside paper_contract; memory_info_text is the top character summary
    mem_nodes = [
        n
        for n in raw_nodes
        if "/paper_contract/" in n.path.lower()
        and not n.interactive
        and n.name != "is_dead"
        and n.label.strip()
    ]
    out: list[RawNode] = []
    for idx, grp in enumerate(_row_bucket_y(mem_nodes, tol_px=40.0)):
        parts: list[str] = []
        seen: set[str] = set()
        for item in sorted(grp, key=lambda n: (n.sort_y, n.sort_x)):
            txt = clean_jomini_text(item.label)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        if not parts:
            continue
        out.append(_make_story_raw_node(grp[0], 0x7300 + idx, f"memory_record_{idx + 1}", " — ".join(parts)))
    return out


def _extract_lineage_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    lin_nodes = [
        n
        for n in raw_nodes
        if (
            "/vbox_legacy_item" in n.path.lower()
            or "/info/" in n.path.lower()
            or "/dynasty_right/" in n.path.lower()
        )
        and not n.interactive
        and n.label.strip()
    ]
    if not lin_nodes:
        return []
    ordered = sorted(lin_nodes, key=lambda n: (round(n.sort_x / 140.0), n.sort_y))
    groups: list[list[RawNode]] = []
    for node in ordered:
        if not groups or abs(node.sort_x - groups[-1][0].sort_x) > 130.0:
            groups.append([node])
        else:
            groups[-1].append(node)
    out: list[RawNode] = []
    for idx, grp in enumerate(groups):
        parts: list[str] = []
        seen: set[str] = set()
        for item in sorted(grp, key=lambda n: (n.sort_y, n.sort_x)):
            txt = clean_jomini_text(item.label)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        if not parts:
            continue
        out.append(_make_story_raw_node(grp[0], 0x7400 + idx, f"lineage_record_{idx + 1}", " | ".join(parts)))
    return out


def _extract_dynasty_legacy_labels(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    # In window_dynasty_legacy.gui, hbox_legacy_item has no runtime name; tracks reside below header (sort_y >= 135)
    track_nodes = [
        n
        for n in raw_nodes
        if not n.interactive
        and n.label.strip()
        and "/dynasty_perk_confirmation_popup/" not in n.path.lower()
        and ("/hbox_legacy_item" in n.path.lower() or "/scrollbox" in n.path.lower() or n.sort_y >= 135.0)
    ]
    out: list[RawNode] = []
    for idx, grp in enumerate(_row_bucket_y(track_nodes, tol_px=95.0)):
        parts: list[str] = []
        seen: set[str] = set()
        for item in sorted(grp, key=lambda n: n.sort_x):
            txt = clean_jomini_text(item.label)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        if not parts:
            continue
        out.append(_make_story_raw_node(grp[0], 0x7500 + idx, f"legacy_track_summary_{idx + 1}", " — ".join(parts)))
    return out


def _refine_dynasty_activity_nodes(
    root: str,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
) -> tuple[RawNode, ...]:
    action_counter = 0
    out: list[RawNode] = []

    for node in enriched_nodes:
        lp = node.path.lower()
        ln = node.name.lower()
        cur_label = clean_jomini_text(node.label)
        tip_low = node.static_tooltip.lower()
        new_name = node.name
        new_label = cur_label

        # Isolate nested character_filter_window controls (including its own button_close) inside search_and_filters
        if "/character_filter_window/" in lp or "/window_character_filter/" in lp:
            if ln == "button_close":
                new_name = "character_filter_close"
                if not new_label or new_label.lower() in ("chiudi", "close", "x"):
                    new_label = "Chiudi pannello filtri"

        if root == "activity_list_detail_invite" and ln == "change_left_character":
            new_label = "Rifiuta invito"
        elif root == "activity_list_detail_host" and ln == "confirm":
            if not new_label or new_label.lower() == "confirm":
                new_label = "Pianifica attività"
        elif root == "activity_list_detail_invite" and ln == "confirm":
            if not new_label or new_label.lower() == "confirm":
                new_label = "Accetta invito"
        elif root == "activity_intent_selection" and "/cancel_or_confirm/" in lp and node.interactive:
            low = new_label.lower()
            if "cancel" in low or "annulla" in low or "close" in tip_low or low.endswith("valore precedente"):
                new_label = "Annulla selezione intento"
            elif "confirm" in low or "conferma" in low or low.endswith("valore successivo"):
                new_label = "Conferma intento"
            else:
                siblings = [
                    other
                    for other in enriched_nodes
                    if other.interactive and "/cancel_or_confirm/" in other.path.lower()
                ]
                if len(siblings) >= 2:
                    ordered = sorted(siblings, key=lambda o: o.sort_x)
                    new_label = "Annulla selezione intento" if node.widget_id == ordered[0].widget_id else "Conferma intento"
        elif root == "languages_window" and "/adopt_as_court_language/" in lp and node.interactive:
            # Keep genuine localized label ("Adotta come Lingua di Corte" / "Adopt as new Court Language") if present
            if not new_label or _is_r7_synthetic(new_label):
                near = [
                    lbl
                    for lbl in nearby_static_labels(node, raw_nodes, max_dy=120.0, max_dx=420.0, limit=3)
                    if len(lbl) < 60 and "cost" not in lbl.lower() and "costo" not in lbl.lower()
                ]
                new_label = f"Adotta lingua di corte: {near[0]}" if near else "Adotta come lingua di corte"
        elif root == "tournament_my_attending_knights_view":
            resolved = resolve_tournament_knight_button_label(node, enriched_nodes, raw_nodes)
            if resolved:
                new_label = resolved

        if node.interactive and (not new_label or _is_r7_synthetic(new_label)):
            near = nearby_static_labels(node, raw_nodes, max_dy=110.0, max_dx=420.0, limit=3)
            if near:
                new_label = ", ".join(near)
            elif ln and ln not in ("button_primary", "button_primary_big", "button_standard", "button_icon", "button_tab"):
                new_label = ln.replace("_", " ").capitalize()
            else:
                action_counter += 1
                if root == "window_house_aspiration":
                    new_label = f"Livello o scelta aspirazione {action_counter}"
                elif root == "travel_option_selection_window":
                    new_label = f"Opzione viaggio {action_counter}"
                elif root == "dynasty_tree_view":
                    new_label = f"Centra vista albero {action_counter}"
                elif root == "memories_window":
                    new_label = f"Azione ricordo {action_counter}"
                elif root == "languages_window":
                    new_label = f"Azione lingua di corte {action_counter}"
                else:
                    new_label = f"Controllo {root.replace('_', ' ')} {action_counter}"

        out.append(replace(node, name=new_name, label=new_label) if (new_name != node.name or new_label != node.label) else node)

    if root in _TEXT_RECORD_ROOTS:
        records: list[RawNode] = []
        raw_fragment_names: frozenset[str] = frozenset()
        raw_fragment_paths: tuple[str, ...] = ()
        if root == "window_house_relation_history":
            records = _extract_house_relation_records(raw_nodes)
            raw_fragment_names = frozenset(
                {"house_relation_change_description", "house_relation_change_amount", "house_relation_no_change_amount", "house_relation_change_date"}
            )
            raw_fragment_paths = ("/house_relation_changes/",)
        elif root == "activity_log":
            records = _extract_activity_log_records(raw_nodes)
            raw_fragment_names = frozenset({"log_title", "log_date", "log_desc_only_text"})
            raw_fragment_paths = ("/log_entries_list/", "/log_entry/")
        elif root == "memories_window":
            records = _extract_memory_records(raw_nodes)
            raw_fragment_paths = ("/paper_contract/",)
        elif root == "lineage_window":
            records = _extract_lineage_records(raw_nodes)
            raw_fragment_paths = ("/vbox_legacy_item", "/info/", "/dynasty_right/")
        elif root == "dynasty_legacy_window":
            records = _extract_dynasty_legacy_labels(raw_nodes)
            raw_fragment_paths = ("/hbox_legacy_item", "/scrollbox")

        if records:
            out = [
                n
                for n in out
                if n.interactive
                or (
                    n.name not in raw_fragment_names
                    and not any(frag in n.path.lower() for frag in raw_fragment_paths)
                    and not (root == "dynasty_legacy_window" and n.sort_y >= 135.0)
                )
            ]
        existing_interactive = {clean_jomini_text(n.label).lower() for n in out if n.interactive and n.label.strip()}
        for rec in records:
            if clean_jomini_text(rec.label).lower() not in existing_interactive:
                out.append(rec)

    return tuple(out)


def _skip_dynasty_activity_node(w: WidgetNode, lp: str, ln: str) -> bool:
    if ln == "is_dead" and not w.interactive:
        return True
    if "/dynasty_perk_confirmation_popup/" in lp:
        return True
    return False


def _route_dynasty_legacy(w: WidgetNode, lp: str, ln: str) -> str:
    if "/hbox_legacy_item" in lp or "/scrollbox" in lp or ln.startswith("legacy_track_summary_") or w.sort_y >= 135.0:
        return "legacy_tracks"
    return "main"


def _route_dynasty_members(w: WidgetNode, lp: str, ln: str) -> str:
    if "/character_filter_window/" in lp or "/window_character_filter/" in lp or ln == "character_filter_close":
        return "search_and_filters"
    if "/characters_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "members"
    return "main"


def _route_dynasty_tree(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        ln in ("show_hide_parent", "show_hide_parent_player", "show_hide")
        or "/dynasty_zoom_area/" in lp
        or w.label.lower().startswith("centra vista albero")
    ):
        return "tree_controls"
    if (
        "/dynasty_tree_item/" in lp
        or "/character_container/" in lp
        or ln in ("background_dynasty_head", "background_house_head")
        or w.kind == WidgetKind.PORTRAIT
    ):
        return "tree_nodes"
    return "main"


def _route_house_aspiration(w: WidgetNode, lp: str, ln: str) -> str:
    if "/house_aspiration_levels/" in lp or "/level_track/" in lp:
        return "aspiration_levels"
    return "main"


def _route_house_relation_history(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        "/house_relation_changes/" in lp
        or ln.startswith("house_relation_record_")
        or ln in ("house_relation_change_description", "house_relation_change_amount", "house_relation_change_date")
    ):
        return "history_entries"
    return "main"


def _route_lineage(w: WidgetNode, lp: str, ln: str) -> str:
    if "/vbox_legacy_item" in lp or ln.startswith("lineage_record_") or "/dynasty_right/" in lp:
        return "ancestors"
    return "main"


def _route_memories(w: WidgetNode, lp: str, ln: str) -> str:
    if ln == "sort_order":
        return "search_and_filters"
    # Keep header actions (button_copy, button_pin, button_unpin) and memory_info_text in main
    if ln in ("memory_info_text", "button_pin", "button_unpin", "button_copy"):
        return "main"
    if "/paper_contract/" in lp or ln.startswith("memory_record_"):
        return "memories"
    return "main"


def _route_kill_list(w: WidgetNode, lp: str, ln: str) -> str:
    if "/character_filter_window/" in lp or "/window_character_filter/" in lp or ln == "character_filter_close":
        return "search_and_filters"
    if "/characters_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "victims"
    return "main"


def _route_languages(w: WidgetNode, lp: str, ln: str) -> str:
    if "/court_ranked_items/" in lp or "/adopt_as_court_language/" in lp or ln in ("adopt_as_court_language", "current_court_language"):
        return "court_languages"
    return "main"


def _route_activity_list(w: WidgetNode, lp: str, ln: str) -> str:
    if "/host_scrollbox/" in lp or "/activities_container/" in lp or "/activity_groups_container/" in lp or ln == "notify_can_join":
        return "available_activities"
    return "main"


def _route_activity_detail(w: WidgetNode, lp: str, ln: str) -> str:
    if ln in ("confirm", "change_left_character"):
        return "main"
    if "/description_scrollarea/" in lp or ln in ("description", "description_scrollarea", "contents"):
        return "details"
    return "main"


def _route_activity_intent(w: WidgetNode, lp: str, ln: str) -> str:
    if "/character_filter_window/" in lp or "/window_character_filter/" in lp or ln == "character_filter_close":
        return "search_and_filters"
    if (
        "/intent_selection_step_2_target_character/" in lp
        or "/intent_targets/" in lp
        or "/characters_grid/" in lp
        or ln == "select_target"
    ):
        return "intent_targets"
    if "/intent_selection_step_1/" in lp or "/host_intents/" in lp or ln in ("selected_intent_details", "intent_effects", "intent_target"):
        return "intent_choices"
    return "main"


def _route_activity_guest_list(w: WidgetNode, lp: str, ln: str) -> str:
    if "/character_filter_window/" in lp or "/window_character_filter/" in lp or ln == "character_filter_close":
        return "search_and_filters"
    if (
        "/left_side_planning_activity/" in lp
        or "/guest_category_picking/" in lp
        or "/invite_groups/" in lp
        or ln in ("add_invite_rule", "too_many_guests_warning", "left_side_ongoing_activity")
    ):
        return "invite_rules"
    if "/right_side/" in lp or "/invited_characters/" in lp or "/characters_grid/" in lp or ln in ("select_special_guest", "guest_info"):
        return "invited_guests"
    return "main"


def _route_activity_log(w: WidgetNode, lp: str, ln: str) -> str:
    if "/log_entries_list/" in lp or "/log_entry/" in lp or ln.startswith("activity_log_record_"):
        return "log_entries"
    return "main"


def _route_travel_options(w: WidgetNode, lp: str, ln: str) -> str:
    if "/characters_scroll_area/" in lp or "/travel_option_widget/" in lp:
        return "travel_options"
    return "main"


def _route_tournament_contest_info(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "/contest_info_contents_tabs" in lp or "contest_info_contents_tabs" in ln:
        return "tabs"
    if any(
        frag in lp
        for frag in (
            "/contest_info_overview_before/",
            "/contest_info_overview_after/",
            "/contest_info_participants/",
            "/contest_info_log/",
            "/contest_info_debug/",
        )
    ):
        return "contest_details"
    return "main"


def _route_tournament_knights(w: WidgetNode, lp: str, ln: str) -> str:
    if "/attedning_characters_list/" in lp or "/tournament_my_attending_knights/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "knights_list"
    return "main"


def _inject_story_records_flag(nodes: tuple[RawNode, ...], include_labels: bool) -> bool:
    return include_labels or any(
        n.name.startswith(("house_relation_record_", "activity_log_record_", "memory_record_", "lineage_record_", "legacy_track_summary_"))
        for n in nodes
    )


def classify_dynasty_or_activity_secondary_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify R7 secondary Dynasty, Character List, Activity, Travel and Tournament windows."""
    root = container.root_name
    refined = _refine_dynasty_activity_nodes(root, raw_nodes, enriched_nodes)
    effective_include_labels = _inject_story_records_flag(refined, include_labels)

    if root == "dynasty_legacy_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            effective_include_labels,
            zone_specs=(
                ("main", "Lasciti Dinastici e Fama"),
                ("legacy_tracks", "Tracce e Benefici Dinastici"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_dynasty_legacy,
            summary_card_name="dynasty_legacy_summary_card",
            skip_node_fn=_skip_dynasty_activity_node,
        )

    if root == "dynasty_house_members_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Riepilogo Membri del Casato"),
                ("members", "Elenco Membri del Casato"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_dynasty_members,
            summary_card_name="dynasty_house_members_summary_card",
        )

    if root == "dynasty_tree_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Dinastia, Casato e Prestigio"),
                ("tree_controls", "Controlli Albero e Centratura"),
                ("tree_nodes", "Membri nell'Albero Dinastico"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_dynasty_tree,
            summary_card_name="dynasty_tree_summary_card",
        )

    if root == "window_house_aspiration":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Aspirazione del Casato e Stato"),
                ("aspiration_levels", "Livelli e Sblocchi Aspirazione"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_house_aspiration,
            summary_card_name="house_aspiration_summary_card",
        )

    if root == "window_house_relation_history":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            effective_include_labels,
            zone_specs=(
                ("main", "Relazione tra Casati"),
                ("history_entries", "Cronologia Variazioni Relazione"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_house_relation_history,
            summary_card_name="house_relation_history_summary_card",
        )

    if root == "lineage_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            effective_include_labels,
            zone_specs=(
                ("main", "Sintesi Discendenza"),
                ("ancestors", "Linea Dinastica e Antenati"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_lineage,
            summary_card_name="lineage_summary_card",
        )

    if root == "memories_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            effective_include_labels,
            zone_specs=(
                ("main", "Sintesi Ricordi del Personaggio"),
                ("memories", "Elenco Ricordi"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_memories,
            summary_card_name="memories_summary_card",
            skip_node_fn=_skip_dynasty_activity_node,
        )

    if root in ("kill_list", "artifact_kill_list"):
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Conteggio e Riepilogo Uccisioni"),
                ("victims", "Elenco Vittime"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_kill_list,
            summary_card_name=f"{root}_summary_card",
        )

    if root == "languages_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Lingua di Corte Attuale e Grandiosità"),
                ("court_languages", "Lingue di Corte Disponibili e Adozione"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_languages,
            summary_card_name="languages_summary_card",
        )

    if root == "activity_list":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Stato Attività Corrente"),
                ("available_activities", "Attività e Inviti Disponibili"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_activity_list,
            summary_card_name="activity_list_summary_card",
        )

    if root in ("activity_list_detail_host", "activity_list_detail_invite"):
        main_title = "Avvio e Conferma Attività" if root == "activity_list_detail_host" else "Risposta Invito Attività"
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", main_title),
                ("details", "Descrizione e Condizioni"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_activity_detail,
            summary_card_name=f"{root}_summary_card",
        )

    if root == "activity_intent_selection":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Conferma e Stato Intento"),
                ("intent_choices", "Scelta Intento ed Effetti"),
                ("intent_targets", "Selezione Bersaglio Intento"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_activity_intent,
            summary_card_name="activity_intent_summary_card",
        )

    if root == "activity_guest_list":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Pianificazione Invitati e Conferma"),
                ("invite_rules", "Categorie e Regole di Invito"),
                ("invited_guests", "Ospiti Invitati e Ospite d'Onore"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_activity_guest_list,
            summary_card_name="activity_guest_list_summary_card",
        )

    if root == "activity_log":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            effective_include_labels,
            zone_specs=(
                ("main", "Intestazione Registro Attività"),
                ("log_entries", "Voci del Diario Attività"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_activity_log,
            summary_card_name="activity_log_summary_card",
        )

    if root == "travel_option_selection_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Sintesi Opzioni di Viaggio"),
                ("travel_options", "Opzioni di Viaggio e Accompagnatori"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_travel_options,
            summary_card_name="travel_options_summary_card",
        )

    if root == "tournament_contest_information":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Informazioni Gara e Stato"),
                ("contest_details", "Dettagli, Partecipanti e Registro Gara"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_tournament_contest_info,
            summary_card_name="tournament_contest_info_summary_card",
        )

    # tournament_my_attending_knights_view
    return build_partitioned_dialog(
        container,
        raw_nodes,
        refined,
        include_labels,
        zone_specs=(
            ("main", "Cavalieri Partecipanti al Torneo"),
            ("knights_list", "Elenco Cavalieri e Sfide"),
            ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
        ),
        classifier_fn=_route_tournament_knights,
        summary_card_name="tournament_attending_knights_summary_card",
    )


__all__ = (
    "DYNASTY_ACTIVITIES_SECONDARY_ROOTS",
    "classify_dynasty_or_activity_secondary_window",
    "resolve_tournament_knight_button_label",
)
