# -*- coding: UTF-8 -*-
"""Dedicated semantic classifiers for Settings, Game Rules, Presets, Message Settings, and Confirmations."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_TABS,
    ROW_SORT_TOL_CARD_PX,
    ROW_SORT_TOL_COMPACT_PX,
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
from .window_catalog import SCREEN_TITLES

SETTINGS_AND_RULES_ROOTS: frozenset[str] = frozenset(
    {
        "jomini_settings_window",
        "settings",
        "game_rules",
        "game_rules_window",
        "game_rules_preset",
        "window_message_settings",
        "custom_message_window",
        "basic_confirmation_popup",
    }
)

_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button"}
)

_GENERIC_SETTING_LABELS: frozenset[str] = frozenset(
    {
        "attiva o disattiva opzione",
        "cursore impostazione",
        "selettore opzione",
        "valore impostazione",
        "casella di spunta",
        "cursore",
        "menu a tendina",
    }
)

_RE_SYNTH_OPTION = re.compile(r"Opzione\s+\d+$")
_RE_GRID_ITEM_IDX = re.compile(r"/(?:CPdxGuiFixedGridBox|CPdxGuiDynamicGridBox)/[^/\[]+\[(\d+)\]", re.IGNORECASE)
_RE_SEG_GROUP_IDX = re.compile(r"(/settings_grouping\[\d+\])", re.IGNORECASE)
_RE_SETTING_VALUE_GROUP = re.compile(r"(/setting_value(?:\[\d+\])?)/", re.IGNORECASE)
_RE_RULE_PRESET_IDX = re.compile(r"/(?:fixedgridbox|CPdxGuiFixedGridBox)/[^/\[]+\[(\d+)\]", re.IGNORECASE)
_RESTART_TOKENS: tuple[str, ...] = ("riavvi", "non avranno effetto", "restart", "require_restart")


def _is_backdrop_button(node: RawNode, window_rect: tuple[float, float, float, float] | None) -> bool:
    """Return True for anonymous full-screen or full-window modal backdrop buttons."""
    if not node.interactive or node.kind != WidgetKind.BUTTON or node.name:
        return False
    lbl = (node.label or "").strip()
    if lbl and not _RE_SYNTH_OPTION.match(lbl):
        return False
    if node.width >= 1500.0 and node.height >= 800.0:
        return True
    if window_rect is not None:
        win_w = max(0.0, window_rect[2] - window_rect[0])
        win_h = max(0.0, window_rect[3] - window_rect[1])
        if win_w >= 600.0 and win_h >= 400.0 and node.width >= win_w * 0.85 and node.height >= win_h * 0.85:
            return True
    return node.sort_x <= 12.0 and node.sort_y <= 12.0 and node.width >= 1100.0 and node.height >= 650.0


def _merge_secondary(existing: str, extra: str) -> str:
    """Append distinct informative text without duplication."""
    ex = clean_jomini_text(existing)
    add = clean_jomini_text(extra)
    if not add:
        return ex
    if not ex:
        return add
    if add.lower() in ex.lower():
        return ex
    if ex.lower() in add.lower():
        return add
    return f"{ex}, {add}"


def _make_summary_card(widget_id: int, name: str, zone_key: str, label: str, tooltip: str = "") -> WidgetNode:
    return WidgetNode(
        widget_id=widget_id,
        name=name,
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=label,
        tooltip=tooltip or label,
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
    )


def _find_settings_row_metadata(
    ctrl: RawNode,
    title_labels: list[RawNode],
    all_labels: list[RawNode],
    cat_by_group: dict[str, str],
    cat_by_y: list[tuple[float, str]],
) -> tuple[str, str, str, bool]:
    """Resolve (setting_title, category_name, formatted_slider_val, restart_required) for a setting control."""
    ctrl_lp = ctrl.path.lower()
    grp_m = _RE_SEG_GROUP_IDX.search(ctrl_lp)
    grp_key = grp_m.group(1) if grp_m else ""
    cat_name = cat_by_group.get(grp_key, "")
    if not cat_name and cat_by_y:
        for cat_y, c_lbl in cat_by_y:
            if cat_y <= ctrl.sort_y + 12.0:
                cat_name = c_lbl
            else:
                break

    best_title = ""
    best_dist = 1e9
    for lbl in title_labels:
        if grp_key and grp_key not in lbl.path.lower():
            continue
        dy = abs(lbl.sort_y - ctrl.sort_y)
        if dy > 34.0:
            continue
        if lbl.sort_x > ctrl.sort_x + 80.0:
            continue
        dist = dy * 4.0 + max(0.0, ctrl.sort_x - lbl.sort_x) * 0.05
        if dist < best_dist:
            best_dist = dist
            best_title = clean_jomini_text(lbl.label)

    formatted_val = ""
    if ctrl.kind == WidgetKind.SLIDER:
        sv_m = _RE_SETTING_VALUE_GROUP.search(ctrl_lp)
        sv_prefix = sv_m.group(1) if sv_m else ""
        best_val_dist = 1e9
        for lbl in all_labels:
            if lbl.name in ("setting_title", "setting_desc", "header_text"):
                continue
            txt = clean_jomini_text(lbl.label)
            if not txt or txt == "*" or len(txt) > 36:
                continue
            if sv_prefix:
                if sv_prefix not in lbl.path.lower():
                    continue
                dy = abs(lbl.sort_y - ctrl.sort_y)
                if dy <= 28.0 and lbl.sort_x > ctrl.sort_x + max(20.0, ctrl.width * 0.45) and dy < best_val_dist:
                    best_val_dist = dy
                    formatted_val = txt
                continue
            dy = abs(lbl.sort_y - ctrl.sort_y)
            if dy <= 28.0 and lbl.sort_x > ctrl.sort_x + max(20.0, ctrl.width * 0.45):
                if dy < best_val_dist:
                    best_val_dist = dy
                    formatted_val = txt

    restart_req = False
    for lbl in all_labels:
        txt = (lbl.label or "").strip()
        if txt != "*":
            continue
        if grp_key and grp_key not in lbl.path.lower():
            continue
        if abs(lbl.sort_y - ctrl.sort_y) <= 28.0:
            restart_req = True
            break

    return best_title, cat_name, formatted_val, restart_req


def classify_settings_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify jomini_settings_window pairing setting titles, formatted values, categories, and footer actions."""
    root = container.root_name
    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text") or "Impostazioni"
    all_labels = [n for n in raw_nodes if n.kind == WidgetKind.LABEL and (n.label or "").strip()]
    title_labels = [n for n in all_labels if n.name == "setting_title"]

    cat_by_group: dict[str, str] = {}
    cat_by_y: list[tuple[float, str]] = []
    for lbl in all_labels:
        lp = lbl.path.lower()
        if "/grouping_gridbox/" in lp or lbl.name in ("setting_title", "setting_desc", "header_text"):
            continue
        cleaned_cat = clean_jomini_text(lbl.label)
        if not cleaned_cat or cleaned_cat == "*":
            continue
        if any(k in cleaned_cat.lower() for k in _RESTART_TOKENS):
            continue
        cat_by_y.append((lbl.sort_y, cleaned_cat))
        grp_m = _RE_SEG_GROUP_IDX.search(lp)
        if grp_m and grp_m.group(1) not in cat_by_group:
            cat_by_group[grp_m.group(1)] = cleaned_cat
    cat_by_y.sort(key=lambda pair: pair[0])

    restart_banner = ""
    for lbl in all_labels:
        lp = lbl.path.lower()
        txt = clean_jomini_text(lbl.label)
        if not txt or txt == "*" or "/grouping_gridbox/" in lp or lbl.name == "header_text":
            continue
        if any(k in txt.lower() for k in _RESTART_TOKENS):
            restart_banner = txt
            break

    tab_items: list[WidgetNode] = []
    option_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    primary_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    confirm_names = {"apply_button", "apply_settings_button", "save_button", "confirm_button"}
    footer_confirm_exact = {"ok", "ok."}
    footer_confirm_words = (
        "salva e chiudi",
        "save and close",
        "annulla modifiche",
        "scarta modifiche",
        "discard changes",
        "applica",
        "ripristina",
    )

    for n in enriched_nodes:
        if _is_backdrop_button(n, container.window_rect):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "options")
        ln = w.name.lower()
        lp = w.path.lower()
        lbl_low = (w.label or "").strip().lower()

        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
            continue
        if w.name in _CLOSE_NAMES or w.name == "reset_settings_button":
            action_items.append(replace(w, zone_key="window_actions"))
            continue
        if (
            w.name in confirm_names
            or (
                w.kind == WidgetKind.BUTTON
                and "/grouping_gridbox/" not in lp
                and "/segmented_control/" not in lp
                and "/segmented_control[" not in lp
                and (lbl_low in footer_confirm_exact or any(word in lbl_low for word in footer_confirm_words))
            )
        ):
            primary_items.append(replace(w, zone_key="primary"))
            continue
        if w.kind == WidgetKind.EDIT and not title_labels and "/grouping_gridbox/" not in lp:
            primary_items.append(replace(w, zone_key="primary"))
            continue
        if any(k in ln or k in lp for k in ("filter", "search", "preset")):
            filter_items.append(replace(w, zone_key="search_and_filters"))
            continue

        s_title, cat_name, fmt_val, req_restart = _find_settings_row_metadata(
            n, title_labels, all_labels, cat_by_group, cat_by_y
        )
        new_lbl = w.label
        new_sec = w.secondary_text
        if s_title:
            if w.kind == WidgetKind.DROPDOWN:
                if lbl_low and lbl_low not in _GENERIC_SETTING_LABELS and lbl_low != s_title.lower():
                    new_lbl = f"{s_title}: {w.label}"
                else:
                    new_lbl = s_title
            elif "/segmented_control/" in lp or "/segmented_control[" in lp:
                if s_title.lower() not in lbl_low:
                    new_lbl = f"{s_title}: {w.label}"
            elif not lbl_low or lbl_low in _GENERIC_SETTING_LABELS:
                new_lbl = s_title
        if fmt_val and fmt_val.lower() not in (new_lbl or "").lower():
            new_sec = _merge_secondary(new_sec, fmt_val)
        if req_restart:
            new_sec = _merge_secondary(new_sec, "richiede riavvio")
        if cat_name and w.kind != WidgetKind.TAB and s_title:
            new_sec = _merge_secondary(new_sec, f"categoria {cat_name}")

        option_items.append(replace(w, zone_key="options", label=new_lbl, secondary_text=new_sec))

    if restart_banner:
        primary_items.insert(
            0,
            _make_summary_card(container.container_id ^ 0x5345, "settings_restart_card", "primary", restart_banner),
        )

    zones: list[ScreenZone] = []
    if tab_items:
        tab_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if filter_items:
        sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if option_items:
        sort_by_reading_order(option_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        zones.append(make_zone("options", "Opzioni, Slider e Menu", option_items))
    if primary_items:
        primary_items.sort(key=lambda w: (0 if w.name == "settings_restart_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
        zones.append(make_zone("primary", "Applica e Salva Modifiche", primary_items))
    if action_items:
        action_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    narratives = extract_narrative_texts(raw_nodes)
    summary = restart_banner or ". ".join(narratives[:4])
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


def _classify_game_rules_preset(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
) -> ScreenDialog:
    """Isolate nested or standalone game_rules_preset sub-window as a modal dialog."""
    nested = container.root_name != "game_rules_preset"
    raw_sub = tuple(n for n in raw_nodes if "/game_rules_preset/" in n.path.lower()) if nested else raw_nodes
    enr_sub = tuple(n for n in enriched_nodes if "/game_rules_preset/" in n.path.lower()) if nested else enriched_nodes

    edit_items: list[WidgetNode] = []
    preset_buckets: dict[tuple[int, int], list[RawNode]] = {}
    action_items: list[WidgetNode] = []
    close_items: list[WidgetNode] = []

    for n in raw_sub:
        lp = n.path.lower()
        if "/cpdxguiscrollarea/" in lp or "/scrollarea/" in lp:
            m = _RE_RULE_PRESET_IDX.search(n.path)
            if m:
                preset_buckets.setdefault((0, int(m.group(1))), []).append(n)
            elif "/cpdxguifixedgridbox/" in lp or "/fixedgridbox/" in lp:
                preset_buckets.setdefault((1, round(n.sort_y / 64.0)), []).append(n)

    for idx in sorted(preset_buckets):
        bucket = preset_buckets[idx]
        btns = [x for x in bucket if x.interactive and x.kind == WidgetKind.BUTTON and not _is_backdrop_button(x, container.window_rect)]
        if not btns:
            continue
        btn = btns[0]
        lbls = [
            clean_jomini_text(x.label)
            for x in sorted(bucket, key=lambda x: reading_order_key(x, row_tol_px=ROW_SORT_TOL_COMPACT_PX))
            if x.kind == WidgetKind.LABEL and (x.label or "").strip()
        ]
        unique_lbls = list(dict.fromkeys(l for l in lbls if l))
        base_lbl = clean_jomini_text(btn.label)
        parts: list[str] = [base_lbl] if base_lbl else []
        for ul in unique_lbls:
            if not any(ul.lower() in existing.lower() for existing in parts):
                parts.append(ul)
        final_lbl = ", ".join(parts) if parts else btn.label
        w = node_to_widget(btn, "presets_list", label_override=final_lbl)
        action_items.append(w)

    used_bucket_ids = {x.widget_id for b in preset_buckets.values() for x in b}
    for n in enr_sub:
        if n.widget_id in used_bucket_ids or _is_backdrop_button(n, container.window_rect):
            continue
        if not is_primary_meaningful(n, include_labels=False):
            continue
        w = node_to_widget(n, "primary")
        if w.name in _CLOSE_NAMES:
            close_items.append(replace(w, zone_key="window_actions"))
        else:
            edit_items.append(w)

    edit_items.sort(key=lambda w: (0 if w.kind == WidgetKind.EDIT else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    close_items.sort(key=lambda w: w.sort_x)

    zones: list[ScreenZone] = []
    if edit_items:
        zones.append(make_zone("primary", "Nome Preset e Salvataggio", edit_items))
    if action_items:
        zones.append(make_zone("presets_list", "Preset Salvati", action_items))
    if close_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", close_items))

    narratives = extract_narrative_texts(raw_sub)
    return ScreenDialog(
        dialog_id=container.container_id ^ 0x4752,
        screen_key="game_rules_preset",
        title=SCREEN_TITLES.get("game_rules_preset", "Salva Preset Regole di Gioco"),
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=". ".join(narratives[:3]),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _extract_rule_cards(
    rule_nodes: list[RawNode],
    window_rect: tuple[float, float, float, float] | None,
) -> list[WidgetNode]:
    """Aggregate 2-column fixedgridbox game rule cards into navigable editable or read-only items."""
    if not rule_nodes:
        return []

    buckets: dict[tuple[int, int, int], list[RawNode]] = {}
    has_indexed = any(_RE_GRID_ITEM_IDX.search(n.path) for n in rule_nodes)

    if has_indexed:
        for n in rule_nodes:
            m = _RE_GRID_ITEM_IDX.search(n.path)
            if m:
                buckets.setdefault((0, 0, int(m.group(1))), []).append(n)
    else:
        xs = [n.sort_x for n in rule_nodes]
        ys = [n.sort_y for n in rule_nodes]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        split_x = min_x + (max_x - min_x) * 0.5
        two_cols = (max_x - min_x) >= 340.0 and (max_y - min_y >= 170.0 or sum(1 for n in rule_nodes if n.interactive) >= 4)
        for n in rule_nodes:
            row_b = 0 if (not two_cols and (max_y - min_y) <= 170.0) else round(n.sort_y / 170.0)
            col_b = 1 if (two_cols and n.sort_x >= split_x) else 0
            buckets.setdefault((1, row_b, col_b), []).append(n)

    cards: list[WidgetNode] = []
    for _, nodes in buckets.items():
        btns = [
            x
            for x in nodes
            if x.interactive and x.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP) and not _is_backdrop_button(x, window_rect)
        ]
        btns.sort(key=lambda x: x.sort_x)

        blocks_ach = any(x.name == "achievements_disabled_icon" for x in nodes)
        text_nodes = [
            x
            for x in nodes
            if x.kind == WidgetKind.LABEL and x.name != "achievements_disabled_icon" and (x.label or "").strip()
        ]
        sort_by_reading_order(text_nodes, row_tol_px=ROW_SORT_TOL_COMPACT_PX)

        clean_texts: list[str] = []
        seen_t: set[str] = set()
        text_ys: list[float] = []
        for tn in text_nodes:
            ct = clean_jomini_text(tn.label)
            if ct and ct not in seen_t:
                seen_t.add(ct)
                clean_texts.append(ct)
                text_ys.append(tn.sort_y)

        if not clean_texts and not btns:
            continue

        rule_title = clean_texts[0] if clean_texts else "Regola di Gioco"
        rule_val = ""
        rule_desc = ""
        if len(clean_texts) >= 3:
            rule_val = clean_texts[1]
            rule_desc = ". ".join(clean_texts[2:])
        elif len(clean_texts) == 2:
            if btns and abs(text_ys[1] - btns[0].sort_y) <= 32.0:
                rule_val = clean_texts[1]
            else:
                rule_desc = clean_texts[1]

        card_label = f"{rule_title}: {rule_val}" if rule_val else rule_title
        if blocks_ach:
            card_label = f"{card_label}, blocca obiettivi"

        card_top_y = min(x.sort_y for x in nodes)
        card_left_x = min(x.sort_x for x in nodes)
        card_sa = next((x.scroll_area for x in nodes if x.scroll_area is not None), None)
        card_scrollable = any(x.scrollable for x in nodes)

        if len(btns) >= 2:
            prev_btn = btns[0]
            next_btn = btns[-1]
            cards.append(
                WidgetNode(
                    widget_id=next_btn.widget_id,
                    name="game_rule_option",
                    class_name=next_btn.class_name,
                    kind=WidgetKind.LIST_ITEM,
                    label=card_label,
                    secondary_text=rule_desc,
                    tooltip=rule_desc or card_label,
                    enabled=bool(next_btn.enabled or prev_btn.enabled),
                    visible=True,
                    interactive=True,
                    client_point=next_btn.client_point or prev_btn.client_point,
                    prev_point=prev_btn.client_point,
                    next_point=next_btn.client_point,
                    width=next_btn.width,
                    height=next_btn.height,
                    zone_key="rules",
                    path=next_btn.path,
                    scrollable=card_scrollable,
                    sort_y=card_top_y,
                    sort_x=card_left_x,
                    has_tooltip=bool(rule_desc),
                    scroll_area=card_sa,
                )
            )
        elif len(btns) == 1:
            only_btn = btns[0]
            cards.append(
                replace(
                    node_to_widget(only_btn, "rules", label_override=card_label),
                    secondary_text=rule_desc,
                    tooltip=rule_desc or card_label,
                    sort_y=card_top_y,
                    sort_x=card_left_x,
                    scroll_area=card_sa or only_btn.scroll_area,
                )
            )
        else:
            ref_node = text_nodes[0] if text_nodes else nodes[0]
            cards.append(
                WidgetNode(
                    widget_id=ref_node.widget_id,
                    name="game_rule_readonly",
                    class_name=ref_node.class_name,
                    kind=WidgetKind.LABEL,
                    label=card_label,
                    secondary_text=rule_desc,
                    tooltip=rule_desc or card_label,
                    enabled=True,
                    visible=True,
                    interactive=False,
                    client_point=ref_node.client_point,
                    width=ref_node.width,
                    height=ref_node.height,
                    zone_key="rules",
                    path=ref_node.path,
                    scrollable=card_scrollable,
                    sort_y=card_top_y,
                    sort_x=card_left_x,
                    has_tooltip=bool(rule_desc),
                    scroll_area=card_sa,
                )
            )

    sort_by_reading_order(cards, row_tol_px=ROW_SORT_TOL_CARD_PX)
    return cards


def classify_game_rules_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify game_rules / game_rules_window / game_rules_preset into accessible semantic zones."""
    root = container.root_name
    if root == "game_rules_preset" or any("/game_rules_preset/" in n.path.lower() for n in raw_nodes):
        return _classify_game_rules_preset(container, raw_nodes, enriched_nodes)

    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text") or "Regole di Gioco"
    rule_nodes: list[RawNode] = []
    header_controls: list[RawNode] = []
    for n in raw_nodes:
        lp = n.path.lower()
        if n.is_dropdown_option or "/game_rules_preset/" in lp:
            continue
        if "/cpdxguifixedgridbox/" in lp or "/fixedgridbox/" in lp:
            rule_nodes.append(n)
        else:
            header_controls.append(n)

    rule_ids = {n.widget_id for n in rule_nodes}
    rules_items = _extract_rule_cards(rule_nodes, container.window_rect)

    ironman_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    close_items: list[WidgetNode] = []

    ironman_labels: list[str] = []
    ach_labels: list[str] = []
    cat_header_xs: list[float] = []

    for n in header_controls:
        if n.kind != WidgetKind.LABEL or not (n.label or "").strip():
            continue
        lp = n.path.lower()
        txt = clean_jomini_text(n.label)
        if not txt:
            continue
        if "/ironman" in lp or n.name in ("ironman_save_icon", "ironman_disabled_icon"):
            if txt not in ironman_labels:
                ironman_labels.append(txt)
        elif "/achievements" in lp or n.name in ("achievements_enabled_icon", "achievements_disabled_icon"):
            if txt not in ach_labels:
                ach_labels.append(txt)
        elif any(
            k in txt.lower() for k in ("categori", "filtri delle regole", "game rule filters", "filtri regole", "filters")
        ) and n.name != "header_text":
            cat_header_xs.append(n.sort_x)

    if ironman_labels:
        iron_txt = ironman_labels[0] if len(ironman_labels) == 1 else f"{ironman_labels[0]}: {', '.join(ironman_labels[1:])}"
        if "ironman" not in iron_txt.lower():
            iron_txt = f"Modalità Ironman: {iron_txt}"
        ironman_items.append(
            _make_summary_card(container.container_id ^ 0x4952, "ironman_status_card", "ironman_achievements", iron_txt)
        )
    if ach_labels:
        ach_txt = ach_labels[0] if len(ach_labels) == 1 else f"{ach_labels[0]}: {', '.join(ach_labels[1:])}"
        if not any(k in ach_txt.lower() for k in ("obiettiv", "achiev", "risultat")):
            ach_txt = f"Obiettivi: {ach_txt}"
        ironman_items.append(
            _make_summary_card(container.container_id ^ 0x4143, "achievements_status_card", "ironman_achievements", ach_txt)
        )

    for n in enriched_nodes:
        if n.widget_id in rule_ids or n.is_dropdown_option or "/game_rules_preset/" in n.path.lower():
            continue
        if _is_backdrop_button(n, container.window_rect):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        if not n.interactive:
            continue
        w = node_to_widget(n, "actions")
        lp = w.path.lower()
        ln = w.name.lower()
        lbl_low = (w.label or "").strip().lower()

        if "/ironman" in lp or ln in ("ironman_yes", "ironman_no") or ("/buttons/" in lp and ln in ("enable", "disable")):
            if "ironman" not in lbl_low:
                w = replace(w, label=f"Modalità Ironman: {w.label or w.name}")
            ironman_items.append(replace(w, zone_key="ironman_achievements"))
        elif w.name in _CLOSE_NAMES:
            close_items.append(replace(w, zone_key="window_actions"))
        elif w.kind == WidgetKind.DROPDOWN:
            filter_items.append(replace(w, zone_key="presets_and_filters"))
        elif any(k in ln or k in lp for k in ("preset", "filter", "categor")) or lbl_low in ("salva", "elimina", "save", "delete"):
            filter_items.append(replace(w, zone_key="presets_and_filters"))
        elif any(k in lbl_low for k in ("predefinit", "reset", "default", "applica", "apply", "chiudi", "close")):
            action_items.append(replace(w, zone_key="actions"))
        else:
            action_items.append(replace(w, zone_key="actions"))

    zones: list[ScreenZone] = []
    if rules_items:
        zones.append(make_zone("rules", "Regole di Gioco", rules_items))
    if ironman_items:
        ironman_items.sort(key=lambda w: (0 if w.class_name == "SummaryLabel" else 1, w.sort_x))
        zones.append(make_zone("ironman_achievements", "Ironman e Obiettivi", ironman_items))
    if filter_items:
        dd_items = [it for it in filter_items if it.kind == WidgetKind.DROPDOWN]
        cat_dd_id: int | None = None
        if dd_items and cat_header_xs:
            preset_btn_xs = [
                it.sort_x
                for it in filter_items
                if it.kind != WidgetKind.DROPDOWN
                and (it.label or "").strip().lower() in ("salva", "elimina", "save", "delete")
            ]
            if len(dd_items) >= 2:
                # Category dropdown sits closest to cat_header_xs (and rightmost compared to Preset)
                best_dd = min(dd_items, key=lambda d: (min(abs(d.sort_x - cx) for cx in cat_header_xs), -d.sort_x))
                cat_dd_id = best_dd.widget_id
            else:
                only_dd = dd_items[0]
                min_cat_d = min(abs(only_dd.sort_x - cx) for cx in cat_header_xs)
                near_preset_btn = any(abs(only_dd.sort_x - px) <= max(60.0, only_dd.width * 0.5) for px in preset_btn_xs)
                if min_cat_d <= max(90.0, only_dd.width * 0.55) and not near_preset_btn:
                    cat_dd_id = only_dd.widget_id
        for idx_f, f_it in enumerate(filter_items):
            if f_it.kind == WidgetKind.DROPDOWN:
                prefix = "Categoria regole" if f_it.widget_id == cat_dd_id else "Preset regole"
                f_low = (f_it.label or "").strip().lower()
                dd_lbl = f"{prefix}: {f_it.label}" if f_it.label and prefix.lower() not in f_low else (f_it.label or prefix)
                filter_items[idx_f] = replace(f_it, label=dd_lbl)
        sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        zones.append(make_zone("presets_and_filters", "Preset e Categorie", filter_items))
    if action_items:
        action_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("actions", "Conferma e Ripristino", action_items))
    if close_items:
        close_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("window_actions", "Azioni Finestra", close_items))

    summary_parts: list[str] = []
    for card in ironman_items:
        if card.class_name == "SummaryLabel":
            summary_parts.append(card.label)
    if rules_items:
        summary_parts.append(f"{len(rules_items)} regole")
    summary_text = ". ".join(summary_parts) if summary_parts else title

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_custom_message_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Isolate nested or standalone custom_message_window as a modal dialog."""
    nested = container.root_name != "custom_message_window"
    raw_sub = tuple(n for n in raw_nodes if "/custom_message_window/" in n.path.lower()) if nested else raw_nodes
    enr_sub = tuple(n for n in enriched_nodes if "/custom_message_window/" in n.path.lower()) if nested else enriched_nodes

    main_items: list[WidgetNode] = []
    close_items: list[WidgetNode] = []
    edit_idx = 0
    for n in enr_sub:
        if _is_backdrop_button(n, container.window_rect):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "primary")
        if w.name in _CLOSE_NAMES:
            close_items.append(replace(w, zone_key="window_actions"))
            continue
        if w.kind == WidgetKind.EDIT:
            edit_idx += 1
            if not w.label or w.label.lower() == "custom message":
                w = replace(w, label="Titolo messaggio" if edit_idx == 1 else "Testo messaggio")
        main_items.append(w)

    sort_by_reading_order(main_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    close_items.sort(key=lambda w: w.sort_x)
    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("primary", "Messaggio Personalizzato", main_items))
    if close_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, close_items))

    return ScreenDialog(
        dialog_id=container.container_id ^ 0x434D,
        screen_key="custom_message_window",
        title=SCREEN_TITLES.get("custom_message_window", "Messaggio Personalizzato"),
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_sub),
        raw_root_name=container.root_name,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_message_settings_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify window_message_settings with per-row Appearance dropdown + Auto-pause pairing."""
    root = container.root_name
    if root == "custom_message_window" or any("/custom_message_window/" in n.path.lower() for n in raw_nodes):
        return _classify_custom_message_window(container, raw_nodes, enriched_nodes, include_labels)

    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text") or "Impostazioni Messaggi"
    row_labels = [
        n
        for n in raw_nodes
        if n.kind == WidgetKind.LABEL
        and (n.label or "").strip()
        and ("/filters_in_group/" in n.path.lower() or "/serach_text_filter_container/" in n.path.lower())
    ]

    tab_items: list[WidgetNode] = []
    search_items: list[WidgetNode] = []
    option_items: list[WidgetNode] = []
    primary_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    for n in enriched_nodes:
        if n.is_dropdown_option or "/custom_message_window/" in n.path.lower():
            continue
        if _is_backdrop_button(n, container.window_rect):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "options")
        lp = w.path.lower()
        ln = w.name.lower()

        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
        elif w.name in _CLOSE_NAMES:
            action_items.append(replace(w, zone_key="window_actions"))
        elif ln in ("apply_settings_button", "reset_settings_button"):
            primary_items.append(replace(w, zone_key="primary"))
        elif w.kind == WidgetKind.EDIT or ln in ("button_outliner", "button_menu") or ("/header/" in lp and w.kind == WidgetKind.BUTTON):
            lbl = w.label
            lbl_low = (lbl or "").strip().lower()
            sc_low = (w.shortcut_hint or "").lower()
            tt_low = (w.tooltip or "").lower()
            if w.kind == WidgetKind.EDIT:
                if not lbl_low or lbl_low in ("casella di testo", "valore impostazione"):
                    lbl = "Cerca messaggio"
            elif (
                ln == "button_menu"
                or "compact" in sc_low
                or "compact" in tt_low
                or "compat" in tt_low
                or "compat" in sc_low
                or "alt più f" in sc_low
                or "alt+f" in sc_low
            ):
                if not lbl or _RE_SYNTH_OPTION.match(lbl) or lbl_low not in ("vista compatta registro",):
                    lbl = "Vista compatta registro"
            elif (
                ln == "button_outliner"
                or "custom" in sc_low
                or "messagg" in sc_low
                or "messagg" in tt_low
                or not lbl
                or _RE_SYNTH_OPTION.match(lbl)
            ):
                lbl = "Nuovo messaggio personalizzato"
            search_items.append(replace(w, zone_key="search_and_filters", label=lbl))
        else:
            if w.kind in (WidgetKind.DROPDOWN, WidgetKind.TOGGLE) and (
                "/filters_in_group/" in lp or "/serach_text_filter_container/" in lp
            ):
                best_msg = ""
                best_dy = 26.0
                for lbl in row_labels:
                    dy = abs(lbl.sort_y - w.sort_y)
                    if dy <= best_dy and lbl.sort_x <= w.sort_x + 40.0:
                        best_dy = dy
                        best_msg = clean_jomini_text(lbl.label)
                if best_msg:
                    if w.kind == WidgetKind.DROPDOWN:
                        cur_v = w.label if (w.label and w.label.lower() not in _GENERIC_SETTING_LABELS) else ""
                        new_lbl = f"{best_msg}, Aspetto: {cur_v}" if cur_v else f"{best_msg}, Aspetto"
                    else:
                        new_lbl = f"{best_msg}, Pausa automatica"
                    w = replace(w, label=new_lbl)
            option_items.append(w)

    zones: list[ScreenZone] = []
    if tab_items:
        tab_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("tabs", "Schede Messaggi", tab_items))
    if search_items:
        search_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, search_items))
    if option_items:
        sort_by_reading_order(option_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        zones.append(make_zone("options", "Impostazioni e Registro Messaggi", option_items))
    if primary_items:
        primary_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("primary", "Applica e Ripristina", primary_items))
    if action_items:
        action_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=(container.layer_name == "confirmation"),
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_confirmation_popup(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify basic_confirmation_popup with mandatory description body card above Confirm/Cancel."""
    root = container.root_name
    title = label_by_name(raw_nodes, "header_text", "title") or SCREEN_TITLES.get(root, "Conferma")
    desc = label_by_name(raw_nodes, "description")
    narratives = extract_narrative_texts(raw_nodes)
    if not desc:
        filtered = [t for t in narratives if t and t.lower() != title.lower()]
        desc = ". ".join(filtered) if filtered else title

    main_items: list[WidgetNode] = [
        _make_summary_card(container.container_id ^ 0x4346, "confirmation_body_card", "main", desc)
    ]
    for n in enriched_nodes:
        if _is_backdrop_button(n, container.window_rect):
            continue
        if not is_primary_meaningful(n, include_labels) or not n.interactive:
            continue
        main_items.append(node_to_widget(n, "main"))

    main_items[1:] = sorted(main_items[1:], key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
    zones = (make_zone("main", title, main_items),)
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=True,
        zones=zones,
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=desc,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_settings_and_rules_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dispatch Settings, Game Rules, Rule Preset, Message Settings, and Confirmation Popups."""
    root = container.root_name
    if root in ("jomini_settings_window", "settings"):
        return classify_settings_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in ("game_rules", "game_rules_window", "game_rules_preset"):
        return classify_game_rules_window(container, raw_nodes, enriched_nodes, include_labels)
    if root in ("window_message_settings", "custom_message_window"):
        return classify_message_settings_window(container, raw_nodes, enriched_nodes, include_labels)
    return classify_confirmation_popup(container, raw_nodes, enriched_nodes, include_labels)
