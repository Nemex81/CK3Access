# -*- coding: UTF-8 -*-
"""Dedicated pure-Python classifiers for CK3 1.21.2 Multiplayer, Login, and Chat windows."""

from __future__ import annotations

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

_MP_CLOSE_ONLY_NAMES: frozenset[str] = frozenset({"button_close", "close_button", "close_window"})
_MP_CLOSE_NAMES: frozenset[str] = _MP_CLOSE_ONLY_NAMES | frozenset({"button_back", "back_button", "cancel_button"})
_MP_SYNTHETIC_OPT_RE = re.compile(r"^(?:opzione|pulsante|option|button)\s+\d+$", re.IGNORECASE)
_MP_SERVER_EMPTY_TOKENS: tuple[str, ...] = (
    "nessuna partita trovata",
    "no games found",
    "nessun server trovato",
    "no servers found",
)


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
    if node.sort_x <= 0.0 and node.sort_y <= 0.0:
        return ""
    best_dx = float("inf")
    best_lbl = ""
    for other in raw_nodes:
        if other.interactive or other.kind != WidgetKind.LABEL:
            continue
        if other.sort_x <= 0.0 and other.sort_y <= 0.0:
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
        if (
            "/cpdxguiscrollarea/" in lp
            and n.interactive
            and n.kind not in (WidgetKind.EDIT, WidgetKind.DROPDOWN, WidgetKind.TOGGLE)
            and 0.0 < n.height <= 60.0
            and n.width >= 400.0
        ):
            server_items.append(node_to_widget(n, "server_list"))
            continue

        # Filter editbox and refresh button BEFORE vertical band proximity checks
        if ln == "game_name_filter_editbox":
            filter_items.append(node_to_widget(n, "server_filters", "Filtra per nome partita"))
            continue

        if ln == "scan_button" or ll in ("aggiorna", "refresh") or (
            n.kind == WidgetKind.BUTTON_GROUP and filter_y is not None and filter_y > 0.0 and abs(n.sort_y - filter_y) <= 24.0 and (not ll or _is_generic_option_label(ll))
        ):
            filter_items.append(node_to_widget(n, "server_filters", "Aggiorna elenco server"))
            continue

        # Direct connect section (server ID editbox, paste button, Join by ID)
        if ln == "server_id_editbox":
            direct_items.append(node_to_widget(n, "direct_connect", "ID Server"))
            continue
        if (
            (direct_y is not None and direct_y > 0.0 and abs(n.sort_y - direct_y) <= 24.0)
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
        if sort_header_y is not None and sort_header_y > 0.0 and n.interactive and abs(n.sort_y - sort_header_y) <= 18.0:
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
        if n.interactive and n.kind == WidgetKind.BUTTON and not _is_mp_fullscreen_backdrop(n) and (n.name or "").lower() not in _MP_CLOSE_NAMES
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
        if n.kind == WidgetKind.EDIT:
            pw_items.append(node_to_widget(n, "password_confirm", "Password server", force_password=True))
            continue
        lbl_override = ""
        if n.kind == WidgetKind.BUTTON and (not ll or _is_generic_option_label(ll)):
            if len(btn_candidates) == 2:
                left, right = sorted(btn_candidates, key=lambda x: x.sort_x)
                lbl_override = "Annulla" if n.widget_id == left.widget_id else "Conferma"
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

        if ln in _MP_CLOSE_ONLY_NAMES:
            # Real login_window has 5 button_close nodes across stacked subviews; keep one clean close button.
            if close_emitted:
                continue
            close_emitted = True
            action_items.append(node_to_widget(n, "window_actions", "Chiudi"))
            continue
        if ln in _MP_CLOSE_NAMES:
            action_items.append(node_to_widget(n, "window_actions"))
            continue

        if n.kind == WidgetKind.EDIT:
            if "/sdk_login_entry_password/" in lp or ("password" in ln and "/forgot_password/" not in lp):
                cred_items.append(node_to_widget(n, "credentials", "Password account Paradox", force_password=True))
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

        if n.kind == WidgetKind.BUTTON and (not ll or _is_generic_option_label(ll)):
            subview_lbl = ""
            if "/log_in/" in lp:
                subview_lbl = f"Azione accesso ({clean_jomini_text(n.label)})"
            elif "/forgot_password_sent/" in lp:
                subview_lbl = f"Azione email inviata ({clean_jomini_text(n.label)})"
            elif "/forgot_password/" in lp:
                subview_lbl = f"Azione recupero password ({clean_jomini_text(n.label)})"
            elif "/change_username/" in lp:
                subview_lbl = f"Azione cambio username ({clean_jomini_text(n.label)})"
            elif "/account_info/" in lp:
                subview_lbl = f"Azione account ({clean_jomini_text(n.label)})"
            cred_items.append(node_to_widget(n, "credentials", subview_lbl))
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
        if (n.name or "").lower() in _MP_CLOSE_NAMES:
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


_MP_LOBBY_MARKERS: tuple[str, ...] = (
    "/mp_info/",
    "show_players",
    "show_settings",
    "hotjoin_autoaccept",
    "game_name",
    "game_password",
    "button_kick_player",
    "copyserverid",
    "jominilobbyviewplayerlist",
    "jominilobbyviewhosterror",
)


def _find_adjacent_edit_for_apply(btn: RawNode, nodes: tuple[RawNode, ...]) -> RawNode | None:
    """Match a small anonymous 25x25 apply button next to game_name or game_password."""
    if not (btn.interactive and btn.kind == WidgetKind.BUTTON and 0.0 < btn.width <= 35.0 and 0.0 < btn.height <= 35.0):
        return None
    for other in nodes:
        if other.kind == WidgetKind.EDIT and other.name in ("game_name", "game_password"):
            if abs(other.sort_y - btn.sort_y) <= 18.0 and btn.sort_x >= other.sort_x:
                return other
    return None


def _is_mp_lobby_active(nodes: tuple[RawNode, ...]) -> bool:
    for n in nodes:
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        if ln in ("show_players", "show_settings", "hotjoin_autoaccept", "game_name", "game_password", "button_kick_player"):
            return True
        if any(m in lp for m in _MP_LOBBY_MARKERS):
            return True
    return False


def _classify_mp_game_setup(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("mainmenu_mp_game_setup", "Configurazione Partita Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    clean_narratives = tuple(t for t in narratives if t.strip().lower() not in IGNORE_SHORT_BADGE_LABELS and t.strip().lower() != "stemma")

    has_tab_info = any(
        n.kind == WidgetKind.LABEL and clean_jomini_text(n.label).lower().startswith(("versione:", "version:", "checksum:"))
        for n in raw_nodes
    )

    scenario_items: list[WidgetNode] = []
    tab_items: list[WidgetNode] = []
    settings_items: list[WidgetNode] = []
    info_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    info_lines: list[str] = []
    setup_desc_lines: list[str] = []
    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL:
            continue
        lp = (n.path or "").lower()
        txt = clean_jomini_text(n.label)
        if not txt or txt.lower() in IGNORE_SHORT_BADGE_LABELS or txt.lower() == "stemma":
            continue
        if n.sort_x >= 1400.0 or "/tab_game_info/" in lp:
            if has_tab_info and txt.lower() not in ("configurazione della partita", "informazioni sul gioco", "game settings", "game info"):
                info_lines.append(txt)
            elif not has_tab_info and len(txt) >= 35:
                setup_desc_lines.append(txt)

    if setup_desc_lines and not has_tab_info:
        settings_items.append(
            _make_summary_card(container.container_id, 0x5B21, "mp_setup_desc_card", ". ".join(dict.fromkeys(setup_desc_lines[:3])), "host_settings")
        )
    if info_lines and has_tab_info:
        info_items.append(
            _make_summary_card(container.container_id, 0x5B22, "mp_setup_info_card", ", ".join(dict.fromkeys(info_lines)), "host_info")
        )

    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        # Skip spurious interactive CoA layers inside saved_games cards
        if ln in ("coa_overlay", "coa_topframe", "coa_shadow"):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ll = clean_jomini_text(n.label).lower()

        if n.kind == WidgetKind.TAB or "/tabs/" in lp:
            tab_items.append(node_to_widget(n, "tabs"))
            continue
        if ln == "start_button" or ln in _MP_CLOSE_NAMES or ll in ("indietro", "back", "chiudi", "close", "ospita partita", "host game"):
            action_items.append(node_to_widget(n, "host_actions"))
            continue
        if "/bookmarks" in lp or "/saved_games" in lp or ln == "select":
            scenario_items.append(node_to_widget(n, "host_scenarios"))
            continue
        if ln == "game_name":
            settings_items.append(node_to_widget(n, "host_settings", "Nome partita"))
            continue
        if ln == "game_password":
            settings_items.append(node_to_widget(n, "host_settings", "Password partita", force_password=True))
            continue
        if n.kind == WidgetKind.TOGGLE or ln == "button_checkbox" or "/tab_game_setup/" in lp:
            cur_lbl = clean_jomini_text(n.label)
            lbl_override = ""
            if not cur_lbl or cur_lbl.lower() in ("casella di spunta", "checkbox") or _is_generic_option_label(cur_lbl):
                sibling = _pair_nearby_sibling_label(n, raw_nodes)
                if sibling:
                    lbl_override = f"Visibilità: {sibling}" if n.is_radio else sibling
                elif n.kind == WidgetKind.TOGGLE and not n.is_radio:
                    lbl_override = "Accetta automaticamente Hotjoin"
            elif n.is_radio and not cur_lbl.lower().startswith(("visibilità:", "visibility:")):
                lbl_override = f"Visibilità: {cur_lbl}"
            settings_items.append(node_to_widget(n, "host_settings", lbl_override))
            continue
        if "/tab_game_info/" in lp:
            info_items.append(node_to_widget(n, "host_info"))
            continue
        scenario_items.append(node_to_widget(n, "host_scenarios"))

    action_items.sort(key=lambda w: (0 if w.name == "start_button" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    tab_items.sort(key=lambda w: w.sort_x)
    settings_items.sort(key=lambda w: (0 if w.name == "mp_setup_desc_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    sort_by_reading_order(scenario_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(info_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if action_items:
        zones.append(make_zone("host_actions", "Avvio Host e Azioni", action_items))
    if settings_items:
        zones.append(make_zone("host_settings", "Impostazioni Server Host", settings_items))
    if info_items:
        zones.append(make_zone("host_info", "Versione, Checksum, DLC e Mod", info_items))
    if tab_items:
        zones.append(make_zone("tabs", "Schede", tab_items))
    if scenario_items:
        zones.append(make_zone("host_scenarios", "Scenari e Salvataggi Host", scenario_items))

    summary_text = title if not clean_narratives else f"{title}: {', '.join(clean_narratives[:4])}"
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="mainmenu_mp_game_setup",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=clean_narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_mp_setup_popup(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("JominiMultiplayerSetupWindow", "Impostazioni Host Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    settings_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    label_map = {
        "mpconfig_offline": "Modalità offline",
        "mpconfig_private": "Visibilità: Privata (solo invito)",
        "mpconfig_public": "Visibilità: Pubblica",
        "hotjoin_autoaccept": "Accetta automaticamente Hotjoin",
        "crossplay_status": "Crossplay",
        "game_name": "Nome partita",
        "game_password": "Password partita",
        "host_button": "Ospita Partita",
        "cancel_button": "Annulla",
    }
    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ln = (n.name or "").lower()
        lbl_override = label_map.get(ln, "") if (not clean_jomini_text(n.label) or ln in ("game_name", "game_password", "host_button", "cancel_button")) else ""
        if ln in ("host_button", "cancel_button") or ln in _MP_CLOSE_NAMES:
            action_items.append(node_to_widget(n, "window_actions", lbl_override))
        elif ln == "game_password":
            settings_items.append(node_to_widget(n, "host_settings", "Password partita", force_password=True))
        else:
            settings_items.append(node_to_widget(n, "host_settings", lbl_override))
    sort_by_reading_order(settings_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    action_items.sort(key=lambda w: (0 if w.name == "host_button" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    zones: list[ScreenZone] = []
    if settings_items:
        zones.append(make_zone("host_settings", "Configurazione Server Host", settings_items))
    if action_items:
        zones.append(make_zone("window_actions", "Conferma e Azioni", action_items))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="JominiMultiplayerSetupWindow",
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_end_prep_confirmation(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("JominiMultiplayerEndPreparationConfirmation", "Conferma Avvio Partita Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    summary_text = ". ".join(narratives[:6]) if narratives else title
    items: list[WidgetNode] = []
    if narratives:
        items.append(_make_summary_card(container.container_id, 0x5B25, "mp_end_prep_summary_card", summary_text, "confirm_start"))
    btn_cands = [n for n in enriched_nodes if n.interactive and n.kind == WidgetKind.BUTTON and not _is_mp_fullscreen_backdrop(n)]
    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ll = clean_jomini_text(n.label).lower()
        lbl_override = ""
        if n.kind == WidgetKind.BUTTON and (not ll or _is_generic_option_label(ll)):
            if len(btn_cands) == 2:
                left, right = sorted(btn_cands, key=lambda x: x.sort_x)
                lbl_override = "Annulla" if n.widget_id == left.widget_id else "Conferma Avvio"
            else:
                lbl_override = "Conferma Avvio"
        items.append(node_to_widget(n, "confirm_start", lbl_override))
    items.sort(key=lambda w: (0 if w.name == "mp_end_prep_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="JominiMultiplayerEndPreparationConfirmation",
        title=title,
        is_modal=True,
        zones=(make_zone("confirm_start", "Conferma Avvio Partita", items),) if items else (),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def extract_lobbyview_multiplayer_zone(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> tuple[ScreenZone | None, set[int]]:
    """Extract dedicated MP Lobby zone when lobbyview hosts a multiplayer session; no-op in SP."""
    if not _is_mp_lobby_active(nodes):
        return (None, set())

    consumed: set[int] = set()
    mp_items: list[WidgetNode] = []
    tab_items: list[WidgetNode] = []
    info_cards: list[str] = []
    player_lines: list[str] = []
    speed_label_node: RawNode | None = None

    # Locate transfer speed label sibling and invite server ID text
    for n in nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        txt = clean_jomini_text(n.label)
        if "debug_info_horse" in lp or ln == "error_button":
            consumed.add(n.widget_id)
            continue
        if n.interactive or n.kind != WidgetKind.LABEL or not txt:
            continue
        if txt.lower().startswith(("velocità di trasferimento", "file transfer speed")):
            speed_label_node = n
            consumed.add(n.widget_id)
        elif "/mp_info/" in lp and n.sort_y >= 455.0:
            info_cards.append(txt)
            consumed.add(n.widget_id)
        elif n.sort_x <= 410.0 and "/mp_info/" not in lp and "/dlc_collection/" not in lp and n.sort_y >= 50.0 and n.sort_y <= 1020.0:
            player_lines.append(txt)
            consumed.add(n.widget_id)

    has_settings_tab = any(n.name == "show_settings" and n.selected for n in nodes) or any("/mp_info/" in (n.path or "").lower() for n in nodes)

    if not has_settings_tab and player_lines:
        mp_items.append(
            _make_summary_card(container.container_id, 0x5B31, "mp_players_summary_card", ". ".join(dict.fromkeys(player_lines)), "mp_lobby")
        )
    if has_settings_tab and info_cards:
        joined_info = ", ".join(dict.fromkeys(info_cards))
        if not joined_info.lower().startswith("dlc"):
            joined_info = f"DLC e Mod abilitati: {joined_info}"
        mp_items.append(
            _make_summary_card(container.container_id, 0x5B32, "mp_info_summary_card", joined_info, "mp_lobby")
        )

    for n in nodes:
        if n.widget_id in consumed:
            continue
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        ll = clean_jomini_text(n.label).lower()

        if ln == "show_players":
            tab_items.append(node_to_widget(n, "mp_lobby", clean_jomini_text(n.label) or "Giocatori"))
            consumed.add(n.widget_id)
            continue
        if ln == "show_settings":
            tab_items.append(node_to_widget(n, "mp_lobby", clean_jomini_text(n.label) or "Impostazioni della Partita"))
            consumed.add(n.widget_id)
            continue
        if ln == "game_name":
            mp_items.append(node_to_widget(n, "mp_lobby", "Nome partita"))
            consumed.add(n.widget_id)
            continue
        if ln == "game_password":
            mp_items.append(node_to_widget(n, "mp_lobby", "Password partita", force_password=True))
            consumed.add(n.widget_id)
            continue

        # Small anonymous 25x25 apply buttons next to game_name / game_password
        adj_edit = _find_adjacent_edit_for_apply(n, nodes)
        if adj_edit is not None and (not ll or _is_generic_option_label(ll) or "valore precedente" in ll or "valore successivo" in ll or "ironman" in ll):
            lbl = "Applica nome partita" if adj_edit.name == "game_name" else "Applica password partita"
            mp_items.append(node_to_widget(n, "mp_lobby", lbl))
            consumed.add(n.widget_id)
            continue

        # Anonymous 30x30 CopyServerID button next to invite ID text in show_players
        if (
            n.interactive
            and n.kind == WidgetKind.BUTTON
            and 0.0 < n.width <= 38.0
            and 0.0 < n.height <= 38.0
            and n.sort_x <= 410.0
            and n.sort_y >= 900.0
            and "/mp_info/" not in lp
            and (not ll or _is_generic_option_label(ll) or "copia" in ll or "copy" in ll)
        ):
            mp_items.append(node_to_widget(n, "mp_lobby", "Copia ID Server"))
            consumed.add(n.widget_id)
            continue

        # Explicit kick/clear templates or runtime names
        if ln == "button_kick_player" or "kick" in lp or "espelli" in ll:
            mp_items.append(node_to_widget(n, "mp_lobby", clean_jomini_text(n.label) or "Espelli giocatore"))
            consumed.add(n.widget_id)
            continue
        if ln == "button_clear" or "clearselection" in ll:
            mp_items.append(node_to_widget(n, "mp_lobby", clean_jomini_text(n.label) or "Deseleziona"))
            consumed.add(n.widget_id)
            continue

        if "/mp_info/" in lp:
            if not n.interactive:
                consumed.add(n.widget_id)
                continue
            if "/cpdxguidropdown/" in lp:
                val = clean_jomini_text(n.label)
                prefix = clean_jomini_text(speed_label_node.label) if speed_label_node is not None else "Velocità di trasferimento dei file"
                lbl = f"{prefix}: {val}" if val else prefix
                mp_items.append(node_to_widget(n, "mp_lobby", lbl))
                consumed.add(n.widget_id)
                continue
            if ln == "hotjoin_autoaccept" or (n.kind == WidgetKind.TOGGLE and not n.is_radio):
                cur_lbl = clean_jomini_text(n.label)
                lbl_override = ""
                if not cur_lbl or cur_lbl.lower() in ("casella di spunta", "checkbox"):
                    lbl_override = _pair_nearby_sibling_label(n, nodes) or "Accetta automaticamente Hotjoin"
                mp_items.append(node_to_widget(n, "mp_lobby", lbl_override))
                consumed.add(n.widget_id)
                continue
            if n.kind == WidgetKind.TOGGLE or ln == "button_checkbox":
                cur_lbl = clean_jomini_text(n.label)
                lbl_override = ""
                if not cur_lbl or cur_lbl.lower() in ("casella di spunta", "checkbox"):
                    sib = _pair_nearby_sibling_label(n, nodes)
                    lbl_override = f"Visibilità: {sib}" if (sib and n.is_radio) else sib
                elif n.is_radio and not cur_lbl.lower().startswith(("visibilità:", "visibility:")):
                    lbl_override = f"Visibilità: {cur_lbl}"
                mp_items.append(node_to_widget(n, "mp_lobby", lbl_override))
                consumed.add(n.widget_id)
                continue
            if is_primary_meaningful(n, include_labels):
                mp_items.append(node_to_widget(n, "mp_lobby"))
                consumed.add(n.widget_id)
            continue

        # Left-panel buttons not yet consumed (e.g. player list actions in show_players)
        if n.interactive and n.sort_x <= 405.0 and n.sort_y <= 1020.0 and "/dlc_collection/" not in lp:
            if ll in ("indietro", "back"):
                continue
            if is_primary_meaningful(n, include_labels):
                mp_items.append(node_to_widget(n, "mp_lobby"))
                consumed.add(n.widget_id)

    tab_items.sort(key=lambda w: w.sort_x)
    mp_items.sort(key=lambda w: (1 if w.name in ("mp_players_summary_card", "mp_info_summary_card") else 0, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    all_mp = tab_items + mp_items
    if not all_mp:
        return (None, consumed)
    return (make_zone("mp_lobby", "Lobby Multigiocatore: Giocatori e Impostazioni", all_mp), consumed)


def _classify_join_request_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("multiplayer_join_request_dialog", "Richiesta Ingresso Partita")
    narratives = extract_narrative_texts(raw_nodes)
    summary_text = ". ".join(narratives[:6]) if narratives else title

    items: list[WidgetNode] = []
    if narratives:
        items.append(_make_summary_card(container.container_id, 0x5B41, "mp_join_req_summary_card", summary_text, "join_requests"))

    def _requester_for_row(btn: RawNode) -> str:
        best_dx = float("inf")
        best_name = ""
        for other in raw_nodes:
            if other.interactive or other.kind != WidgetKind.LABEL:
                continue
            txt = clean_jomini_text(other.label)
            if not txt or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
                continue
            if abs(other.sort_y - btn.sort_y) > 24.0:
                continue
            dx = btn.sort_x - other.sort_x
            if dx >= 0.0 and dx < best_dx:
                best_dx = dx
                best_name = txt
        return best_name

    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ln = (n.name or "").lower()
        ll = clean_jomini_text(n.label).lower()
        lbl_override = ""
        if ln == "accept_button" or "accetta" in ll or "accept" in ll:
            req_name = _requester_for_row(n)
            base_acc = "" if _is_generic_option_label(ll) else clean_jomini_text(n.label)
            lbl_override = f"Accetta ingresso: {req_name}" if req_name else (base_acc or "Accetta")
        elif ln == "reject_button" or "rifiuta" in ll or "reject" in ll:
            req_name = _requester_for_row(n)
            base_rej = "" if _is_generic_option_label(ll) else clean_jomini_text(n.label)
            lbl_override = f"Rifiuta ingresso: {req_name}" if req_name else (base_rej or "Rifiuta")
        items.append(node_to_widget(n, "join_requests", lbl_override))

    items.sort(key=lambda w: (0 if w.name == "mp_join_req_summary_card" else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="multiplayer_join_request_dialog",
        title=title,
        is_modal=True,
        zones=(make_zone("join_requests", "Richieste di Ingresso", items),) if items else (),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_oos_message(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("multiplayer_oos_message", "Errore Desincronizzazione Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    summary_text = ". ".join(narratives[:10]) if narratives else title

    data_items: list[WidgetNode] = [
        _make_summary_card(container.container_id, 0x5B42, "oos_details_card", summary_text, "oos_data")
    ]
    action_items: list[WidgetNode] = []
    close_emitted = False

    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ln = (n.name or "").lower()
        lp = (n.path or "").lower()
        ll = clean_jomini_text(n.label).lower()
        if ln in _MP_CLOSE_NAMES or "/header/" in lp:
            if close_emitted:
                continue
            close_emitted = True
            base_cls = "" if _is_generic_option_label(ll) else clean_jomini_text(n.label)
            action_items.append(node_to_widget(n, "oos_actions", base_cls or "Continua"))
            continue
        if n.interactive:
            action_items.append(node_to_widget(n, "oos_actions"))
        else:
            data_items.append(node_to_widget(n, "oos_data"))

    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    zones: list[ScreenZone] = [make_zone("oos_data", "Dati Desincronizzazione", data_items)]
    if action_items:
        zones.append(make_zone("oos_actions", "Azioni Desincronizzazione", action_items))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="multiplayer_oos_message",
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_chat_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("chat_window", "Chat Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    msg_lines = [
        clean_jomini_text(n.label)
        for n in raw_nodes
        if not n.interactive and n.kind == WidgetKind.LABEL and "jomini_messages_scroll_area" in (n.path or "").lower() and clean_jomini_text(n.label)
    ] or list(narratives)
    tab_items: list[WidgetNode] = []
    msg_items: list[WidgetNode] = []
    input_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if msg_lines:
        msg_items.append(
            _make_summary_card(container.container_id, 0x5B43, "chat_messages_card", ". ".join(dict.fromkeys(msg_lines[-12:])), "chat_messages")
        )
    for n in enriched_nodes:
        if _is_mp_fullscreen_backdrop(n):
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        ln = (n.name or "").lower()
        ll = clean_jomini_text(n.label).lower()
        if n.kind == WidgetKind.TAB:
            tab_items.append(node_to_widget(n, "tabs"))
        elif ln == "chat_editbox" or n.kind == WidgetKind.EDIT:
            input_items.append(node_to_widget(n, "chat_input", "Scrivi messaggio chat"))
        elif ll in ("invia", "send"):
            input_items.append(node_to_widget(n, "chat_input"))
        elif ln in _MP_CLOSE_NAMES:
            action_items.append(node_to_widget(n, "window_actions"))
        elif n.interactive:
            input_items.append(node_to_widget(n, "chat_input"))
    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(input_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    zones: list[ScreenZone] = []
    if tab_items:
        zones.append(make_zone("tabs", "Schede Chat", tab_items))
    if msg_items:
        zones.append(make_zone("chat_messages", "Messaggi Chat", msg_items))
    if input_items:
        zones.append(make_zone("chat_input", "Scrivi Messaggio", input_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="chat_window",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=". ".join(msg_lines[-3:]) if msg_lines else title,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_chat_notification(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    title = SCREEN_TITLES.get("social_chat_notification_window", "Notifica Chat Multigiocatore")
    narratives = extract_narrative_texts(raw_nodes)
    summary_text = ". ".join(narratives[:4]) if narratives else title
    items: list[WidgetNode] = []
    if narratives:
        items.append(_make_summary_card(container.container_id, 0x5B44, "chat_notif_card", summary_text, "chat_notifications"))
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        if n.interactive:
            items.append(node_to_widget(n, "chat_notifications"))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="social_chat_notification_window",
        title=title,
        is_modal=False,
        zones=(make_zone("chat_notifications", "Notifiche Chat", items),) if items else (),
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
    if root == "mainmenu_mp_game_setup":
        return _classify_mp_game_setup(container, raw_nodes, enriched_nodes, include_labels)
    if root == "JominiMultiplayerSetupWindow":
        return _classify_mp_setup_popup(container, raw_nodes, enriched_nodes, include_labels)
    if root == "JominiMultiplayerEndPreparationConfirmation":
        return _classify_end_prep_confirmation(container, raw_nodes, enriched_nodes, include_labels)
    if root == "multiplayer_join_request_dialog":
        return _classify_join_request_dialog(container, raw_nodes, enriched_nodes, include_labels)
    if root == "multiplayer_oos_message":
        return _classify_oos_message(container, raw_nodes, enriched_nodes, include_labels)
    if root == "chat_window":
        return _classify_chat_window(container, raw_nodes, enriched_nodes, include_labels)
    if root == "social_chat_notification_window":
        return _classify_chat_notification(container, raw_nodes, enriched_nodes, include_labels)
    return _classify_mp_placeholder(container, raw_nodes, enriched_nodes, include_labels)


__all__ = [
    "MULTIPLAYER_SCREEN_ROOTS",
    "classify_multiplayer_window",
    "extract_lobbyview_multiplayer_zone",
    "is_password_edit_node",
]
