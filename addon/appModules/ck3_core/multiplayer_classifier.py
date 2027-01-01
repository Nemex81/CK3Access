# -*- coding: UTF-8 -*-
"""Dedicated pure-Python classifiers for CK3 1.21.2 Multiplayer, Login, and Chat windows."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    ROW_SORT_TOL_STANDARD_PX,
    extract_narrative_texts,
    is_password_edit_node,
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
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

MULTIPLAYER_SCREEN_ROOTS: frozenset[str] = frozenset(
    {
        "JominiMultiplayerView",
        "JominiServerBrowser",
        "JominiMultiplayerSetupWindow",
        "mainmenu_mp_game_setup",
        "JominiJoinServerDialog",
        "multiplayer_join_request_dialog",
        "multiplayer_oos_message",
        "JominiMultiplayerEndPreparationConfirmation",
        "login_window",
        "chat_window",
        "social_chat_notification_window",
    }
)

_MP_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button", "close_window"}
)
_MP_SYNTHETIC_OPT_RE = re.compile(r"^(?:opzione|pulsante|option|button)\s+\d+$", re.IGNORECASE)
_MP_SERVER_EMPTY_TOKENS: tuple[str, ...] = (
    "nessuna partita trovata",
    "no games found",
    "nessun server trovato",
    "no servers found",
)
_MP_CANCEL_LABELS: tuple[str, ...] = ("annulla", "rifiuta", "chiudi", "indietro", "cancel", "decline", "close", "back")


def _is_generic_option_label(label: str) -> bool:
    return bool(_MP_SYNTHETIC_OPT_RE.match((label or "").strip()))


def _is_mp_fullscreen_backdrop(n: RawNode) -> bool:
    return (
        not n.name
        and not clean_jomini_text(n.label)
        and n.width >= 1000.0
        and n.height >= 600.0
    )


def _make_summary_card(container_id: int, salt: int, name: str, text: str, zone_key: str) -> WidgetNode:
    return WidgetNode(
        widget_id=container_id ^ salt,
        name=name,
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=text,
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
    )


def _pair_nearby_sibling_label(node: RawNode, raw_nodes: tuple[RawNode, ...], *, y_tol: float = 18.0, x_max: float = 280.0) -> str:
    """Find the closest non-interactive label on the same row to the right of a checkbox/control."""
    best_dx = float("inf")
    best_lbl = ""
    for other in raw_nodes:
        if other.interactive or other.kind != WidgetKind.LABEL:
            continue
        lbl = clean_jomini_text(other.label)
        if not lbl:
            continue
        if abs(other.sort_y - node.sort_y) > y_tol:
            continue
        dx = other.sort_x - node.sort_x
        if 0.0 <= dx <= x_max and dx < best_dx:
            best_dx = dx
            best_lbl = lbl
    return best_lbl


def _classify_server_browser(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("JominiServerBrowser", "Browser Server Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)

    # Locate structural row anchors from raw/enriched nodes
    server_id_edit = next((n for n in enriched_nodes if n.name == "server_id_editbox"), None)
    direct_y = server_id_edit.sort_y if server_id_edit is not None else None
    filter_edit = next((n for n in enriched_nodes if n.name == "game_name_filter_editbox"), None)
    filter_y = filter_edit.sort_y if filter_edit is not None else None
    sort_header_y: float | None = None
    for n in enriched_nodes:
        ll = clean_jomini_text(n.label).lower()
        if n.interactive and n.kind == WidgetKind.BUTTON and ll in (
            "nome della partita",
            "game name",
            "server name",
            "giocatori",
            "players",
            "stato",
            "status",
            "checksum",
            "versione",
            "version",
        ):
            sort_header_y = n.sort_y
            break

    empty_msg = next(
        (
            t for t in narratives
            if any(tok in t.lower() for tok in _MP_SERVER_EMPTY_TOKENS)
        ),
        "",
    )

    filter_items: list[WidgetNode] = []
    server_items: list[WidgetNode] = []
    direct_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        ll = clean_jomini_text(n.label).lower()

        if ln in _MP_CLOSE_NAMES or ln == "copy_build_version" or ll in ("indietro", "back", "chiudi", "close"):
            action_items.append(node_to_widget(n, "window_actions"))
            continue

        # Public server list rows inside scroll area FIRST (scrolled rows can overlap direct_y!)
        if "/cpdxguiscrollarea/" in lp and n.interactive and 0.0 < n.height <= 60.0 and n.width >= 400.0:
            server_items.append(node_to_widget(n, "server_list"))
            continue

        # Direct connect section (server ID editbox, paste button, Join by ID)
        if ln == "server_id_editbox":
            direct_items.append(node_to_widget(n, "direct_connect", "ID Server"))
            continue
        if (
            (direct_y is not None and abs(n.sort_y - direct_y) <= 24.0)
            or "partecipa tramite" in ll
            or "join by id" in ll
            or "join with id" in ll
        ):
            lbl_override = ""
            if n.kind == WidgetKind.BUTTON and (
                (0.0 < n.width <= 45.0 and 0.0 < n.height <= 45.0)
                and (not ll or _is_generic_option_label(ll))
            ):
                lbl_override = "Incolla ID Server"
            direct_items.append(node_to_widget(n, "direct_connect", lbl_override))
            continue

        # Filter editbox
        if ln == "game_name_filter_editbox":
            filter_items.append(node_to_widget(n, "server_filters", "Filtra per nome partita"))
            continue

        # Refresh / scan button
        if ln == "scan_button" or ll in ("aggiorna", "refresh") or (
            n.kind == WidgetKind.BUTTON_GROUP and filter_y is not None and abs(n.sort_y - filter_y) <= 24.0 and (not ll or _is_generic_option_label(ll))
        ):
            filter_items.append(node_to_widget(n, "server_filters", "Aggiorna elenco server"))
            continue

        # Anonymous filter checkboxes (avoid double pairing if row_aggregator already labeled them)
        if n.kind == WidgetKind.TOGGLE or ln == "button_checkbox":
            cur_lbl = clean_jomini_text(n.label)
            lbl_override = ""
            if not cur_lbl or cur_lbl.lower() in ("casella di spunta", "checkbox") or _is_generic_option_label(cur_lbl):
                sibling = _pair_nearby_sibling_label(n, raw_nodes)
                if sibling:
                    lbl_override = sibling
            filter_items.append(node_to_widget(n, "server_filters", lbl_override))
            continue

        # Column sort headers (including anonymous password lock sort button 80x33)
        if sort_header_y is not None and n.interactive and abs(n.sort_y - sort_header_y) <= 18.0:
            lbl_override = ""
            if not ll or _is_generic_option_label(ll):
                lbl_override = "Ordina per password"
            filter_items.append(node_to_widget(n, "server_filters", lbl_override))
            continue
        if n.interactive and ll in (
            "nome della partita",
            "game name",
            "server name",
            "giocatori",
            "players",
            "stato",
            "status",
            "checksum",
            "versione",
            "version",
        ):
            filter_items.append(node_to_widget(n, "server_filters"))
            continue

        # Fallback: remaining interactive server-like rows vs filters
        if n.kind == WidgetKind.EDIT or any(k in ln or k in lp for k in ("filter", "search", "sort")):
            filter_items.append(node_to_widget(n, "server_filters"))
        elif n.interactive and n.kind == WidgetKind.BUTTON and n.width >= 350.0:
            server_items.append(node_to_widget(n, "server_list"))
        else:
            filter_items.append(node_to_widget(n, "server_filters"))

    if not server_items and empty_msg:
        server_items.append(
            _make_summary_card(container.container_id, 0x5B01, "server_list_empty_card", empty_msg, "server_list")
        )

    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(server_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(direct_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if filter_items:
        zones.append(make_zone("server_filters", "Filtri e Ordinamento Server", filter_items))
    if server_items:
        zones.append(make_zone("server_list", "Elenco Server Pubblici", server_items))
    if direct_items:
        zones.append(make_zone("direct_connect", "Connessione Diretta tramite ID Server", direct_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    real_srv_cnt = sum(1 for w in server_items if w.interactive)
    summary_text = (
        f"{title}, {real_srv_cnt} server elencati"
        if real_srv_cnt > 0
        else (f"{title}, {empty_msg}" if empty_msg else title)
    )
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="JominiServerBrowser",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_join_server_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("JominiJoinServerDialog", "Password Server Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    summary_parts = [t for t in narratives if t.lower() not in IGNORE_SHORT_BADGE_LABELS][:6]
    summary_text = ", ".join(summary_parts) if summary_parts else title

    pw_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if narratives:
        pw_items.append(
            _make_summary_card(container.container_id, 0x5B02, "mp_password_summary_card", summary_text, "password_confirm")
        )

    btn_candidates = [
        n for n in enriched_nodes
        if n.interactive and n.kind == WidgetKind.BUTTON and not _is_mp_fullscreen_backdrop(n) and n.name not in _MP_CLOSE_NAMES
    ]
    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ln = (n.name or "").lower()
        ll = clean_jomini_text(n.label).lower()
        if ln in _MP_CLOSE_NAMES:
            action_items.append(node_to_widget(n, "window_actions"))
            continue
        if n.kind == WidgetKind.EDIT or ln == "password":
            w = node_to_widget(n, "password_confirm", "Password server")
            pw_items.append(replace(w, edit_is_password=True))
            continue
        lbl_override = ""
        if n.kind == WidgetKind.BUTTON and (not ll or _is_generic_option_label(ll)):
            if len(btn_candidates) == 2:
                left, right = sorted(btn_candidates, key=lambda x: x.sort_x)
                lbl_override = "Annulla" if n.widget_id == left.widget_id else "Conferma"
            elif any(tok in ll for tok in _MP_CANCEL_LABELS):
                lbl_override = "Annulla"
            else:
                lbl_override = "Conferma"
        pw_items.append(node_to_widget(n, "password_confirm", lbl_override))

    pw_items.sort(key=lambda w: (0 if w.name == "mp_password_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if pw_items:
        zones.append(make_zone("password_confirm", "Password Partita e Conferma", pw_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="JominiJoinServerDialog",
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_mp_frontend_view(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("JominiMultiplayerView", "Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    main_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ln = (n.name or "").lower()
        ll = clean_jomini_text(n.label).lower()
        if ln == "copy_build_version":
            lbl = clean_jomini_text(n.label) or "Copia versione gioco e checksum"
            main_items.append(node_to_widget(n, "main", lbl))
        elif ln in _MP_CLOSE_NAMES or ll in ("indietro", "back", "chiudi", "close"):
            action_items.append(node_to_widget(n, "window_actions"))
        else:
            main_items.append(node_to_widget(n, "main"))
    sort_by_reading_order(main_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Versione e Multigiocatore", main_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="JominiMultiplayerView",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_login_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("login_window", "Accesso Account Paradox")
    narratives = extract_narrative_texts(raw_nodes)
    summary_parts = [t for t in narratives if t.lower() not in IGNORE_SHORT_BADGE_LABELS][:6]
    summary_text = ", ".join(summary_parts) if summary_parts else title

    cred_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if narratives:
        cred_items.append(
            _make_summary_card(container.container_id, 0x5B03, "login_summary_card", summary_text, "credentials")
        )

    close_emitted = False
    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        ll = clean_jomini_text(n.label).lower()

        if ln in _MP_CLOSE_NAMES:
            # Real login_window has 5 button_close nodes across stacked subviews; keep one clean close button.
            if close_emitted:
                continue
            close_emitted = True
            action_items.append(node_to_widget(n, "window_actions", "Chiudi"))
            continue

        if n.kind == WidgetKind.EDIT:
            if "/sdk_login_entry_password/" in lp or "password" in ln:
                w = node_to_widget(n, "credentials", "Password account Paradox")
                cred_items.append(replace(w, edit_is_password=True))
            elif "/sdk_login_entry_email/" in lp:
                if "/forgot_password/" in lp:
                    cred_items.append(node_to_widget(n, "credentials", "Email recupero password Paradox"))
                else:
                    cred_items.append(node_to_widget(n, "credentials", "Email account Paradox"))
            elif ln == "edit_username":
                cred_items.append(node_to_widget(n, "credentials", "Nome utente Paradox"))
            else:
                cred_items.append(node_to_widget(n, "credentials"))
            continue

        if n.kind == WidgetKind.TOGGLE and (not ll or ll in ("casella di spunta", "checkbox")):
            lbl = "Collega account Steam" if "/account_info/" in lp else _pair_nearby_sibling_label(n, raw_nodes)
            cred_items.append(node_to_widget(n, "credentials", lbl))
            continue

        cred_items.append(node_to_widget(n, "credentials"))

    cred_items.sort(key=lambda w: (0 if w.name == "login_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if cred_items:
        zones.append(make_zone("credentials", "Credenziali e Accesso Paradox", cred_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="login_window",
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_mp_placeholder(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Interim classifier for S13.2/S13.3 roots replaced in subsequent atomic commits."""
    root = container.root_name
    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or root.replace("_", " ").title()
    narratives = extract_narrative_texts(raw_nodes)
    summary_parts = [t for t in narratives if t.lower() not in IGNORE_SHORT_BADGE_LABELS][:6]
    summary_text = ", ".join(summary_parts) if summary_parts else title
    items: list[WidgetNode] = []
    actions: list[WidgetNode] = []
    if narratives:
        items.append(_make_summary_card(container.container_id, 0x5B0F, "mp_summary_card", summary_text, "main"))
    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        if n.name in _MP_CLOSE_NAMES:
            actions.append(node_to_widget(n, "window_actions"))
        else:
            items.append(node_to_widget(n, "main"))
    sort_by_reading_order(items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(actions, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    zones: list[ScreenZone] = []
    if items:
        zones.append(make_zone("main", "Contenuto e Azioni", items))
    if actions:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, actions))
    is_modal = root in (
        "JominiMultiplayerSetupWindow",
        "JominiJoinServerDialog",
        "multiplayer_join_request_dialog",
        "multiplayer_oos_message",
        "JominiMultiplayerEndPreparationConfirmation",
        "login_window",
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


def classify_multiplayer_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dispatch multiplayer, Paradox login, and chat roots to dedicated pure classifiers."""
    root = container.root_name
    if root == "JominiServerBrowser":
        return _classify_server_browser(container, raw_nodes, enriched_nodes, include_labels)
    if root == "JominiJoinServerDialog":
        return _classify_join_server_dialog(container, raw_nodes, enriched_nodes, include_labels)
    if root == "JominiMultiplayerView":
        return _classify_mp_frontend_view(container, raw_nodes, enriched_nodes, include_labels)
    if root == "login_window":
        return _classify_login_window(container, raw_nodes, enriched_nodes, include_labels)
    return _classify_mp_placeholder(container, raw_nodes, enriched_nodes, include_labels)


__all__ = [
    "MULTIPLAYER_SCREEN_ROOTS",
    "classify_multiplayer_window",
    "is_password_edit_node",
]
