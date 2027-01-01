# -*- coding: UTF-8 -*-
"""Dedicated classifiers for DLC overlay, open dropdowns, Save/Load/Settings/Rules, Notifications, and Message Feed."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_MAIN,
    CANONICAL_ZONE_TITLE_TABS,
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
from .notifications_catalog import (
    FeedEntry,
    FEED_MACRO_CATEGORIES,
    get_feed_category_label,
)
from .speech_priority import SpeechPriority, classify_alert_priority
from .text_cleaner import clean_jomini_text
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

SYSTEM_SCREEN_ROOTS: frozenset[str] = frozenset(
    {
        "save_game_window",
        "mainmenu_load",
        "ingame_load_ingame",
        "load_game_window",
        "ingame_pausemenu",
        "ingame_resign_confirmation",
        "confirm_trade_route_confirmation_popup",
        "dynasty_perk_confirmation_popup",
        "achievements_window",
        "dlc_info",
        "JominiMusicPlayerView",
    }
)

NOTIFICATION_SCREEN_ROOTS: frozenset[str] = frozenset(
    {
        "window_message_popup",
        "jomini_message",
    }
)

_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button"}
)


def classify_dlc_list_overlay(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog | None:
    """Isolate dlc_list_overlay inside frontend_bookmarks as a clean modal dialog."""
    dlc_nodes = tuple(n for n in nodes if "dlc_list_overlay" in n.path.lower())
    if not dlc_nodes:
        return None
    has_header = any(
        n.name == "header_text" or "/dlc_list_overlay/cpdxguiwindow/" in n.path.lower()
        for n in dlc_nodes
    )
    if not has_header:
        return None

    narratives = extract_narrative_texts(dlc_nodes)
    summary = ". ".join(narratives[:4]) if narratives else "Lista DLC"
    dlc_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    for n in dlc_nodes:
        if not n.interactive and not include_labels:
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        if not n.name and n.width >= 1500.0 and n.height >= 800.0:
            continue
        if n.name in _CLOSE_NAMES:
            action_items.append(node_to_widget(n, "window_actions"))
        else:
            dlc_items.append(node_to_widget(n, "dlc_entries"))

    if include_labels or not dlc_items:
        for idx_t, txt in enumerate(narratives):
            dlc_items.insert(
                min(idx_t, len(dlc_items)),
                WidgetNode(
                    widget_id=container.container_id ^ (0xDC00 + idx_t),
                    name=f"dlc_desc_{idx_t}",
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=txt,
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="dlc_entries",
                ),
            )

    sort_by_reading_order(dlc_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    action_items.sort(key=lambda w: w.sort_x)

    zones: list[ScreenZone] = []
    if dlc_items:
        zones.append(make_zone("dlc_entries", "DLC e Contenuti", dlc_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
    if not zones:
        return None

    return ScreenDialog(
        dialog_id=container.container_id ^ 0xD1C0,
        screen_key="dlc_list_overlay",
        title=SCREEN_TITLES.get("dlc_list_overlay", "Elenco DLC"),
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_open_dropdown(
    container: RawContainer,
    enriched_nodes: tuple[RawNode, ...],
) -> ScreenDialog | None:
    """Promote open CPdxGuiDropdown popup items as a top-priority modal choice list."""
    dd_opts = [
        node_to_widget(n, "dropdown_options")
        for n in enriched_nodes
        if n.is_dropdown_option and n.interactive and n.label.strip()
    ]
    if not dd_opts:
        return None
    dd_opts.sort(key=lambda w: (w.sort_y, w.sort_x))
    return ScreenDialog(
        dialog_id=container.container_id ^ 0xDD01,
        screen_key=f"dropdown_popup_{container.root_name or container.container_id}",
        title=f"Menu a discesa ({len(dd_opts)} opzioni)",
        is_modal=True,
        zones=(make_zone("dropdown_options", "Scelte disponibili", dd_opts),),
        narrative_texts=tuple(w.label for w in dd_opts[:6]),
        raw_root_name=container.root_name,
        summary_text=f"Menu a discesa aperto con {len(dd_opts)} opzioni",
        active_shortcuts=(),
    )


_LOAD_ALERT_KEYWORDS: tuple[str, ...] = (
    "cloud",
    "ironman",
    "obiettiv",
    "achievement",
    "checksum",
    "multiplayer",
    "multigiocator",
    "non valid",
    "invalid",
    "mod",
    "dlc",
    "versione diversa",
    "different version",
    "mancant",
    "missing",
)


def _is_fullscreen_backdrop(n: RawNode, *, min_width: float = 1400.0, min_height: float = 700.0) -> bool:
    """Return True for CK3 transparent full-screen click-to-dismiss buttons."""
    return (
        not n.name
        and not clean_jomini_text(n.label)
        and n.width >= min_width
        and n.height >= min_height
    )


def _extract_load_preview_sections(raw_nodes: tuple[RawNode, ...]) -> tuple[list[str], list[str]]:
    """Extract (main_info, alerts) from /load_info/ or /vbox_save_preview/ regardless of include_labels."""
    cands = [
        n for n in raw_nodes
        if not n.interactive
        and n.kind == WidgetKind.LABEL
        and ("/load_info/" in (n.path or "").lower() or "/vbox_save_preview/" in (n.path or "").lower())
    ]
    cands.sort(key=lambda n: (n.sort_y, n.sort_x))
    main_info: list[str] = []
    alerts: list[str] = []
    seen: set[str] = set()
    for n in cands:
        txt = clean_jomini_text(n.label).strip()
        if not txt:
            continue
        low = txt.lower()
        if low in IGNORE_SHORT_BADGE_LABELS or low in seen:
            continue
        seen.add(low)
        if any(k in low for k in _LOAD_ALERT_KEYWORDS):
            alerts.append(txt)
        else:
            main_info.append(txt)
    return main_info, alerts


def _classify_load_game_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
) -> ScreenDialog:
    """Dedicated accessible classifier for mainmenu_load, ingame_load_ingame, and load_game_window."""
    root = container.root_name
    preview_main, preview_alerts = _extract_load_preview_sections(raw_nodes)

    save_list: list[WidgetNode] = []
    selected_actions: list[WidgetNode] = []
    save_options: list[WidgetNode] = []
    window_actions: list[WidgetNode] = []
    delete_all_btn: WidgetNode | None = None

    for n in enriched_nodes:
        if _is_fullscreen_backdrop(n) or not is_primary_meaningful(n, include_labels):
            continue
        if not n.interactive:
            continue
        w = node_to_widget(n, "save_list")
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        ll = (w.label or "").lower()

        if ln == "delete_all" or "elimina tutto" in ll or "delete all" in ll:
            delete_all_btn = replace(
                w,
                label="Elimina tutti i salvataggi (attenzione: azione irreversibile)",
                zone_key="window_actions",
            )
        elif ln in ("load_button", "load_ingame_button"):
            lbl = w.label if (w.label and ll not in ("carica", "load")) else "Carica Partita"
            selected_actions.append(replace(w, label=lbl, zone_key="selected_save"))
        elif ln == "delete_button":
            selected_actions.append(replace(w, label="Elimina questo salvataggio", zone_key="selected_save"))
        elif ln in _CLOSE_NAMES or (
            w.kind == WidgetKind.BUTTON
            and not n.scrollable
            and (
                ll.strip() in ("indietro", "chiudi", "back", "close", "annulla", "cancel")
                or (n.shortcut_hint or "").strip().lower() in ("esc", "escape", "close_window")
            )
        ):
            window_actions.append(replace(w, zone_key="window_actions"))
        elif w.kind == WidgetKind.TOGGLE or any(
            k in ll or k in ln or k in lp
            for k in ("non valid", "invalid", "checkbox", "filter", "mostra salvataggi")
        ):
            save_options.append(replace(w, zone_key="save_options"))
        else:
            save_list.append(replace(w, zone_key="save_list", scrollable=True))

    sort_by_reading_order(save_list, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(save_options, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    window_actions.sort(key=lambda w: w.sort_x)
    if delete_all_btn is not None:
        window_actions.append(delete_all_btn)

    selected_actions.sort(key=lambda w: 0 if w.name.lower() in ("load_button", "load_ingame_button") else 1)
    selected_zone_items: list[WidgetNode] = []
    if preview_main:
        selected_zone_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x5A01,
                name="selected_save_preview_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Selezionato: {'. '.join(preview_main)}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="selected_save",
            )
        )
    if preview_alerts:
        selected_zone_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x5A02,
                name="selected_save_alerts_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Stato e avvisi: {'. '.join(preview_alerts)}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="selected_save",
            )
        )
    selected_zone_items.extend(selected_actions)

    zones: list[ScreenZone] = []
    if save_list:
        zones.append(make_zone("save_list", "Elenco Salvataggi", save_list))
    else:
        zones.append(
            make_zone(
                "save_list",
                "Elenco Salvataggi",
                [
                    WidgetNode(
                        widget_id=container.container_id ^ 0x5A03,
                        name="no_saves_info",
                        class_name="SummaryLabel",
                        kind=WidgetKind.LABEL,
                        label="Nessun salvataggio disponibile",
                        enabled=True,
                        visible=True,
                        interactive=False,
                        zone_key="save_list",
                    )
                ],
            )
        )
    if selected_zone_items:
        zones.append(make_zone("selected_save", "Dettagli e Azioni Salvataggio Selezionato", selected_zone_items))
    if save_options:
        zones.append(make_zone("save_options", "Opzioni e Filtri", save_options))
    if window_actions:
        zones.append(make_zone("window_actions", "Azioni Finestra e Manutenzione", window_actions))

    combined_narrative = tuple(preview_main + preview_alerts) if (preview_main or preview_alerts) else narratives
    if not save_list:
        summary_text = "Carica Partita: nessun salvataggio disponibile."
    else:
        cnt_txt = "1 salvataggio" if len(save_list) == 1 else f"{len(save_list)} salvataggi"
        if preview_main:
            sel_brief = ", ".join(preview_main[:4])
            summary_text = f"Carica Partita: {cnt_txt}. Selezionato: {sel_brief}. Premi Alt più Freccia Destra per dettagli e Carica."
        else:
            summary_text = f"Carica Partita: {cnt_txt}. Seleziona una partita con Invio."

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=(root == "ingame_load_ingame"),
        zones=tuple(zones),
        narrative_texts=combined_narrative,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_save_game_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
) -> ScreenDialog:
    """Dedicated accessible classifier for save_game_window."""
    invalid_name_msg = ""
    saving_msg = ""
    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL:
            continue
        txt = clean_jomini_text(n.label).strip()
        if not txt:
            continue
        low = txt.lower()
        if ("non valid" in low or "invalid" in low) and "mostra salvataggi" not in low and "show invalid" not in low:
            if not invalid_name_msg:
                invalid_name_msg = txt
        elif "salvataggio in corso" in low or "saving" in low:
            if not saving_msg:
                saving_msg = txt

    save_primary: list[WidgetNode] = []
    save_list: list[WidgetNode] = []
    save_options: list[WidgetNode] = []
    window_actions: list[WidgetNode] = []
    proposed_name = ""

    for n in enriched_nodes:
        if _is_fullscreen_backdrop(n) or not is_primary_meaningful(n, include_labels):
            continue
        if not n.interactive:
            continue
        w = node_to_widget(n, "save_primary")
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        ll = (w.label or "").lower()

        if w.kind == WidgetKind.EDIT or ln == "save_name":
            proposed_name = (w.edit_text or w.edit_raw_text or "").strip()
            save_primary.append(replace(w, label="Nome salvataggio", zone_key="save_primary"))
        elif ln == "save_button":
            save_primary.append(replace(w, label="Salva Partita", zone_key="save_primary"))
        elif ln in ("cloud_save", "cloud_save_area") or "cloud" in ll or "cloud" in lp:
            save_primary.append(replace(w, label="Salva su Cloud", zone_key="save_primary"))
        elif ln == "cancel_button":
            save_primary.append(replace(w, label="Annulla", zone_key="save_primary"))
        elif ln in _CLOSE_NAMES or (
            w.kind == WidgetKind.BUTTON
            and not n.scrollable
            and (
                ll.strip() in ("indietro", "chiudi", "back", "close", "annulla", "cancel")
                or (n.shortcut_hint or "").strip().lower() in ("esc", "escape", "close_window")
            )
        ):
            window_actions.append(replace(w, zone_key="window_actions"))
        elif w.kind == WidgetKind.TOGGLE or any(
            k in ll or k in ln or k in lp
            for k in ("non valid", "invalid", "mostra salvataggi", "checkbox")
        ):
            save_options.append(replace(w, zone_key="save_options"))
        else:
            save_list.append(replace(w, zone_key="save_list", scrollable=True))

    def _primary_rank(w: WidgetNode) -> int:
        if w.kind == WidgetKind.EDIT or w.name.lower() == "save_name":
            return 0
        if w.name.lower() == "save_button":
            return 1
        if "cloud" in w.name.lower() or "cloud" in w.label.lower():
            return 2
        if w.name.lower() == "cancel_button":
            return 3
        return 4

    save_primary.sort(key=lambda w: (_primary_rank(w), *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    warn_parts = [p for p in (saving_msg, invalid_name_msg) if p]
    if warn_parts:
        save_primary.insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0x5B01,
                name="save_warning_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Avviso: {'. '.join(warn_parts)}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="save_primary",
            ),
        )

    sort_by_reading_order(save_list, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(save_options, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    window_actions.sort(key=lambda w: w.sort_x)

    zones: list[ScreenZone] = []
    if save_primary:
        zones.append(make_zone("save_primary", "Nome e Salvataggio", save_primary))
    if save_list:
        zones.append(make_zone("save_list", "Salvataggi Precedenti (Invio per sovrascrivere)", save_list))
    if save_options:
        zones.append(make_zone("save_options", "Opzioni", save_options))
    if window_actions:
        zones.append(make_zone("window_actions", "Azioni Finestra", window_actions))

    cnt_txt = (
        "nessun salvataggio precedente"
        if not save_list
        else ("1 salvataggio precedente" if len(save_list) == 1 else f"{len(save_list)} salvataggi precedenti")
    )
    name_part = f"nome proposto {proposed_name}, " if proposed_name else ""
    warn_suffix = ""
    if invalid_name_msg:
        warn_suffix += " Nome file non valido."
    if saving_msg:
        warn_suffix += " Salvataggio in corso."
    summary_text = f"Salva Partita: {name_part}{cnt_txt}.{warn_suffix}"

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="save_game_window",
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_system_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify Save, Load, Pause Menu, Resign Confirmation, Settings, and Game Rules."""
    root = container.root_name
    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or root.replace("_", " ").title()
    narratives = extract_narrative_texts(raw_nodes)
    summary_parts = [p for p in narratives if p.lower() not in IGNORE_SHORT_BADGE_LABELS][:6]
    summary_text = ", ".join(summary_parts) if summary_parts else title

    if root == "ingame_pausemenu":
        tool_names = {"account", "settings", "achievements", "game_rules", "copy_build_version"}
        has_mp_pause = any(
            (n.name or "").lower() in ("lobby_button", "open_lobby_button", "open_lobby_button_login")
            or any(tok in clean_jomini_text(n.label).lower() for tok in ("id del server", "server id", "vai alla lobby", "go to lobby"))
            for n in raw_nodes
        )
        pause_items: list[WidgetNode] = []
        tool_items: list[WidgetNode] = []
        for n in enriched_nodes:
            if not is_primary_meaningful(n, include_labels):
                continue
            ln = (n.name or "").lower()
            lbl_override = ""
            if ln == "open_lobby_button":
                lbl_override = clean_jomini_text(n.label) or "Apri Lobby Multigiocatore"
            elif ln == "open_lobby_button_login":
                lbl_override = clean_jomini_text(n.label) or "Accedi per aprire la Lobby"
            elif ln == "lobby_button":
                lbl_override = clean_jomini_text(n.label) or "Vai alla Lobby"
            elif (
                has_mp_pause
                and n.kind == WidgetKind.BUTTON
                and not ln
                and 0.0 < n.width <= 40.0
                and 0.0 < n.height <= 40.0
                and (not clean_jomini_text(n.label) or clean_jomini_text(n.label).lower().startswith("opzione "))
            ):
                lbl_override = "Copia ID Server"
            w = node_to_widget(n, "pause_actions", lbl_override)
            if w.name in tool_names:
                tool_items.append(replace(w, zone_key="tools_and_version"))
            else:
                pause_items.append(w)
        sort_by_reading_order(pause_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        sort_by_reading_order(tool_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        zones: list[ScreenZone] = []
        if pause_items:
            zones.append(make_zone("pause_actions", "Menu di Pausa", pause_items))
        if tool_items:
            zones.append(make_zone("tools_and_version", "Strumenti e Versione", tool_items))
        return ScreenDialog(
            dialog_id=container.container_id,
            screen_key=root,
            title=title,
            is_modal=True,
            zones=tuple(zones),
            narrative_texts=narratives,
            raw_root_name=container.root_name,
            summary_text=summary_text,
            active_shortcuts=map_shortcuts(container.active_shortcuts),
        )

    if root == "ingame_resign_confirmation":
        resign_items: list[WidgetNode] = []
        if narratives:
            resign_items.append(
                WidgetNode(
                    widget_id=container.container_id ^ 0x5750,
                    name="system_summary_card",
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=summary_text,
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="confirm_resign",
                )
            )
        for n in enriched_nodes:
            if not is_primary_meaningful(n, include_labels):
                continue
            resign_items.append(node_to_widget(n, "confirm_resign"))
        resign_items.sort(key=lambda w: (0 if w.name == "system_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
        return ScreenDialog(
            dialog_id=container.container_id,
            screen_key=root,
            title=title,
            is_modal=True,
            zones=(make_zone("confirm_resign", "Conferma Uscita", resign_items),) if resign_items else (),
            narrative_texts=narratives,
            raw_root_name=container.root_name,
            summary_text=summary_text,
            active_shortcuts=map_shortcuts(container.active_shortcuts),
        )

    if root == "save_game_window":
        return _classify_save_game_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives)
    if root in ("mainmenu_load", "ingame_load_ingame", "load_game_window"):
        return _classify_load_game_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives)

    primary_items: list[WidgetNode] = []
    list_or_options: list[WidgetNode] = []
    tab_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    confirm_names = {
        "save_button",
        "load_button",
        "load_ingame_button",
        "confirm_button",
        "accept_button",
        "apply_button",
        "apply_settings_button",
        "start_button",
        "delete_button",
    }

    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        lp = n.path.lower()
        ln = n.name.lower()
        w = node_to_widget(n, "main")
        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
        elif w.name in _CLOSE_NAMES or w.name == "reset_settings_button":
            action_items.append(replace(w, zone_key="window_actions"))
        elif w.kind == WidgetKind.EDIT or w.name in confirm_names or w.name in ("cloud_save", "cloud_save_area", "save_checkbox", "ironman_yes", "ironman_no"):
            primary_items.append(replace(w, zone_key="primary"))
        elif any(k in ln or k in lp for k in ("filter", "search", "preset")):
            filter_items.append(replace(w, zone_key="search_and_filters"))
        elif w.kind == WidgetKind.SLIDER or w.kind == WidgetKind.DROPDOWN or w.kind == WidgetKind.TOGGLE:
            list_or_options.append(replace(w, zone_key="options"))
        else:
            list_or_options.append(replace(w, zone_key="options"))

    if narratives and root == "save_game_window":
        primary_items.insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0x5750,
                name="system_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=summary_text,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="primary",
            ),
        )

    zones = []
    is_settings = root in ("jomini_settings_window", "settings")
    is_save_load = root in ("save_game_window", "mainmenu_load", "ingame_load_ingame", "load_game_window")
    if is_settings:
        if tab_items:
            tab_items.sort(key=lambda w: w.sort_x)
            zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
        if list_or_options:
            sort_by_reading_order(list_or_options, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
            zones.append(make_zone("options", "Opzioni, Slider e Menu", list_or_options))
        if primary_items:
            sort_by_reading_order(primary_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
            zones.append(make_zone("primary", "Applica e Salva Modifiche", primary_items))
    else:
        if primary_items:
            primary_items.sort(key=lambda w: (0 if w.name == "system_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
            p_title = "Nome Salvataggio e Conferma" if any(w.kind == WidgetKind.EDIT for w in primary_items) else "Azioni Principali"
            zones.append(make_zone("primary", p_title, primary_items))
        if tab_items:
            tab_items.sort(key=lambda w: w.sort_x)
            zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
        if filter_items:
            sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
            zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
        if list_or_options:
            sort_by_reading_order(list_or_options, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
            if is_save_load:
                o_title = "Elenco Salvataggi"
            elif root == "JominiMusicPlayerView":
                o_title = "Controlli e Tracce Musicali"
            elif root == "achievements_window":
                o_title = "Elenco Achievement"
            elif root == "dlc_info":
                o_title = "Dettagli DLC"
            elif root == "multiplayer_oos_message":
                o_title = "Dati Desincronizzazione"
            else:
                o_title = CANONICAL_ZONE_TITLE_MAIN
            zones.append(make_zone("options", o_title, list_or_options))

    if action_items:
        action_items.sort(key=lambda w: w.sort_x)
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    is_modal = root in (
        "save_game_window",
        "jomini_settings_window",
        "settings",
        "ingame_load_ingame",
        "confirm_trade_route_confirmation_popup",
        "dynasty_perk_confirmation_popup",
        "achievements_window",
        "dlc_info",
        "JominiJoinServerDialog",
        "multiplayer_join_request_dialog",
        "multiplayer_oos_message",
        "JominiMultiplayerEndPreparationConfirmation",
    )
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=is_modal,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_notification_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify window_message_popup, jomini_message, and window_message_settings."""
    root = container.root_name
    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or "Messaggio"
    narratives = extract_narrative_texts(raw_nodes)
    full_body = ". ".join(narratives) if narratives else title

    main_items: list[WidgetNode] = []
    if full_body:
        main_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x4E50,
                name="message_body_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=full_body,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            )
        )

    tab_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    for n in enriched_nodes:
        if _is_fullscreen_backdrop(n, min_width=1000.0, min_height=600.0):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        if not n.interactive:
            continue
        w = node_to_widget(n, "main")
        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
        elif w.name in _CLOSE_NAMES:
            action_items.append(replace(w, zone_key="window_actions"))
        else:
            main_items.append(w)

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Testo e Azioni Messaggio", main_items))
    if tab_items:
        zones.append(make_zone("tabs", "Schede Messaggi", tab_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=(root in ("window_message_popup", "jomini_message") or container.layer_name == "confirmation"),
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=full_body,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def build_message_feed_dialog(
    feed_history: tuple[str, ...] | tuple[FeedEntry, ...],
    hud_summary: str,
    alert_count: int,
    action_nodes: tuple[WidgetNode, ...] = (),
    *,
    alert_nodes: tuple[WidgetNode, ...] = (),
    diplomatic_nodes: tuple[WidgetNode, ...] = (),
    suggestions_button: WidgetNode | None = None,
    unread_suggestions_count: int = 0,
    has_dangerous_suggestion: bool = False,
    banner_nodes: tuple[WidgetNode, ...] = (),
    progress_items: tuple[WidgetNode, ...] = (),
    tactical_world: Any = None,
    toast_history: tuple[str, ...] = (),
    feed_filter_key: str = "all",
) -> ScreenDialog:
    """Build simplified 2-zone Notifications & Chronology Center toggled with NVDA+Shift+F / Alt+F."""
    all_entries: list[FeedEntry] = [
        item if isinstance(item, FeedEntry) else FeedEntry(text=str(item))
        for item in feed_history
        if (item.text if isinstance(item, FeedEntry) else str(item)).strip()
    ]

    # Zona 1: Azioni e Avvisi Attivi (ordinati per urgenza senza duplicazioni)
    critical_alerts: list[WidgetNode] = []
    regular_alerts: list[WidgetNode] = []
    for w in alert_nodes:
        if classify_alert_priority(w.label) == SpeechPriority.CRITICAL:
            critical_alerts.append(w)
        else:
            regular_alerts.append(w)

    active_items: list[WidgetNode] = []
    for w in critical_alerts:
        active_items.append(replace(w, zone_key="active_actions"))
    for w in diplomatic_nodes:
        active_items.append(replace(w, zone_key="active_actions"))
    for w in regular_alerts:
        active_items.append(replace(w, zone_key="active_actions"))
    if action_nodes:
        for w in action_nodes:
            active_items.append(replace(w, zone_key="active_actions"))
    elif suggestions_button is not None:
        dang_note = ", presenti avvisi pericolosi" if has_dangerous_suggestion else ""
        active_items.append(
            replace(
                suggestions_button,
                label=f"Situazione Corrente e Suggerimenti: {unread_suggestions_count} non letti{dang_note}",
                zone_key="active_actions",
            )
        )
    for w in banner_nodes:
        active_items.append(replace(w, zone_key="active_actions"))

    active_count = len(active_items)
    if not active_items and alert_count > 0:
        active_items.append(
            WidgetNode(
                widget_id=0xFEE00FE,
                name="alerts_fallback_note",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Rilevati {alert_count} avvisi nella barra superiore. Apri HUD (Alt più O) per ispezionarli.",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="active_actions",
            )
        )
    if not active_items:
        active_items.append(
            WidgetNode(
                widget_id=0xFEE00FF,
                name="active_actions_empty",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label="Nessun avviso o azione urgente attiva. Premi Tab in partita per Situazione Corrente.",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="active_actions",
            )
        )

    # Zona 2: Cronologia Feed, Toast ed Eventi (non interattiva tranne progressi cliccabili)
    valid_cat_keys = {k for k, _ in FEED_MACRO_CATEGORIES}
    eff_filter = feed_filter_key if feed_filter_key in valid_cat_keys else "all"
    shown_entries = (
        all_entries
        if eff_filter == "all"
        else [e for e in all_entries if e.category_key == eff_filter]
    )
    cat_label = get_feed_category_label(eff_filter)

    history_items: list[WidgetNode] = []
    if shown_entries:
        for idx, entry in enumerate(shown_entries):
            history_items.append(
                WidgetNode(
                    widget_id=0xFEE1000 + idx,
                    name=f"feed_msg_{idx}",
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=entry.format_display_label(),
                    tooltip=entry.tooltip,
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="history_and_feed",
                )
            )
    elif eff_filter != "all":
        history_items.append(
            WidgetNode(
                widget_id=0xFEE1FFF,
                name="feed_empty",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Nessun messaggio registrato nella categoria {cat_label}.",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="history_and_feed",
            )
        )

    for idx, tmsg in enumerate(toast_history):
        history_items.append(
            WidgetNode(
                widget_id=0xFEE4000 + idx,
                name=f"toast_msg_{idx}",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Notifica toast: {tmsg}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="history_and_feed",
            )
        )

    for w in progress_items:
        history_items.append(replace(w, zone_key="history_and_feed"))

    if tactical_world is not None:
        def _fmt_prov_key(raw_key: str) -> str:
            pk = (raw_key or "").strip()
            for pfx in ("b_", "c_", "d_", "k_", "e_"):
                if pk.startswith(pfx):
                    pk = pk[len(pfx):]
                    break
            return pk.replace("_", " ").strip().title() or "provincia"

        for s_idx, siege in enumerate(getattr(tactical_world, "sieges", ()) or ()):
            prov = _fmt_prov_key(getattr(siege, "province_key", ""))
            pct = int(round(float(getattr(siege, "progress_pct", 0) or 0)))
            assault = ", assalto" if getattr(siege, "is_assaulting", False) else ""
            history_items.append(
                WidgetNode(
                    widget_id=0xFEE2000 + s_idx,
                    name=f"tactical_siege_{s_idx}",
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=f"Assedio in corso a {prov}: {pct}%{assault} (informativo)",
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="history_and_feed",
                )
            )
        for c_idx, combat in enumerate(getattr(tactical_world, "combats", ()) or ()):
            prov = _fmt_prov_key(getattr(combat, "province_key", ""))
            atk = int(getattr(combat, "attacker_men", 0) or 0)
            dfn = int(getattr(combat, "defender_men", 0) or 0)
            pursuit = ", inseguimento" if getattr(combat, "is_pursuit", False) else ""
            history_items.append(
                WidgetNode(
                    widget_id=0xFEE2400 + c_idx,
                    name=f"tactical_combat_{c_idx}",
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=f"Battaglia in corso a {prov}: {atk} contro {dfn} soldati{pursuit} (informativo)",
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="history_and_feed",
                )
            )

    history_count = sum(1 for w in history_items if w.name != "feed_empty")
    if not history_items:
        history_items.append(
            WidgetNode(
                widget_id=0xFEE1FFF,
                name="feed_empty",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label="Nessun messaggio, toast o evento recente nella cronologia.",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="history_and_feed",
            )
        )

    history_zone_title = (
        f"Cronologia Feed, Toast ed Eventi ({history_count})"
        if eff_filter == "all"
        else f"Cronologia Feed, Toast ed Eventi, {cat_label} ({len(shown_entries)} di {len(all_entries)})"
    )
    zones = (
        make_zone("active_actions", f"Azioni e Avvisi Attivi ({active_count})", active_items),
    )
    narrative_tup = tuple(e.text for e in all_entries)
    summary_parts = [f"{active_count} azioni e avvisi attivi"]
    if hud_summary:
        summary_parts.append(hud_summary.strip(". "))
    return ScreenDialog(
        dialog_id=0xFEE0000,
        screen_key="message_feed_panel",
        title="Avvisi e Azioni Attive",
        is_modal=True,
        zones=zones,
        narrative_texts=narrative_tup,
        raw_root_name="message_feed_panel",
        summary_text=", ".join(summary_parts),
        active_shortcuts=(
            "Invio apre un elemento attivo, Shift più Invio scarta un avviso o offerta",
            "Alt più Shift più F cambia profilo lettura automatica dei feed",
            "Control più Alt più Pagina Su, Pagina Giù, Inizio o Fine per scorrere la cronologia al volo; Shift più Pagina Su o Pagina Giù per filtrarla",
            "NVDA più Shift più F, Alt più F o Escape per chiudere",
        ),
    )
