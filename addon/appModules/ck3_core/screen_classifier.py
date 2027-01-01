# -*- coding: UTF-8 -*-
"""Semantic screen classification, multi-zone partitioning, and HUD/event routing for CK3."""

from __future__ import annotations

from dataclasses import replace
import re

from .activities_and_dlc_classifier import classify_government_administration_and_subwindows
from .entity_grouping import assign_entity_groups
from .extended_windows_classifier import EXTENDED_SPECIALIZED_ROOTS, classify_extended_window
from .window_actions_flow import normalize_window_actions
from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_MAIN,
    CANONICAL_ZONE_TITLE_TABS,
    GAMEPLAY_PANEL_ROOTS,
    HUD_CONTAINER_ROOTS,
    IGNORED_NOISE_ROOTS,
    ROW_SORT_TOL_CARD_PX,
    ROW_SORT_TOL_COMPACT_PX,
    ROW_SORT_TOL_STANDARD_PX,
    build_structured_hud_summary,
    classify_character_window,
    classify_gameplay_panel,
    classify_hud_panel,
    classify_interaction_menu_window,
    dedupe_texts,
    extract_narrative_texts,
    is_primary_meaningful,
    label_by_name,
    make_zone,
    map_shortcuts,
    node_to_widget,
    reading_order_key,
    sort_by_reading_order,
)
from .holding_classifier import classify_build_queue_window, classify_holding_and_district_views
from .i18n import is_english, localize_hud_or_banner_text, localize_screen_dialog
from .interaction_classifier import INTERACTION_SCREEN_ROOTS, classify_interaction_confirmation_window
from .military_war_classifier import MILITARY_WAR_SCREEN_ROOTS, classify_military_war_window
from .multiplayer_classifier import (
    MULTIPLAYER_SCREEN_ROOTS,
    classify_multiplayer_window,
    extract_lobbyview_multiplayer_zone,
)
from .models import (
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenZone,
    WidgetKind,
    WidgetNode,
)
from .row_aggregator import enrich_and_aggregate_nodes
from .settings_and_rules_classifier import (
    SETTINGS_AND_RULES_ROOTS,
    classify_settings_and_rules_window,
)
from .strategy_and_dlc_classifier import STRATEGY_AND_DLC_ROOTS, classify_strategy_or_dlc_window
from .system_and_notifications_classifier import (
    NOTIFICATION_SCREEN_ROOTS,
    SYSTEM_SCREEN_ROOTS,
    classify_dlc_list_overlay,
    classify_notification_window,
    classify_open_dropdown,
    classify_system_window,
)
from .text_cleaner import DECORATIVE_WIDGET_NAMES, clean_jomini_text
from .trade_windows_classifier import (
    classify_trade_market_and_subwindows,
    classify_trade_route_planner_and_subwindows,
    classify_trade_window_and_subwindows,
)
from .window_catalog import (
    EVENT_SCREEN_KEYS,
    IGNORE_SHORT_BADGE_LABELS,
    SCREEN_TITLES,
)

IGNORED_LAYERS: frozenset[str] = frozenset(
    {
        "cursor_layer",
        "tools_layer",
        "debug",
        "console_layer",
        "toasts",
    }
)

_LAYER_PRIORITY: dict[str, int] = {
    "confirmation": 0,
    "events": 1,
    "tutorial": 2,
    "top": 3,
    "middle": 4,
    "windows_layer": 5,
    "royal_court": 6,
    "frontend": 7,
    "_layer_": 8,
}

BEACON_PREFIX = "@@CK3_A11Y_BEACON@@|"

_BEACON_KEY_LABELS: dict[str, str] = {
    "CHAR": "Sovrano",
    "TITLE": "Titolo",
    "DATE": "Data",
    "GOLD": "Oro",
    "PRESTIGE": "Prestigio",
    "PIETY": "Pietà",
    "SPEED": "Velocità",
}


def _classify_mainmenu(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> tuple[ScreenDialog, str]:
    primary_names = {
        "continue_button",
        "continue_button_disabled",
        "new_game_button",
        "load_game_button",
        "load_game_button_disabled",
        "host_button",
        "join_button",
        "exit_game_button",
    }
    tool_names = {"achievements", "settings", "account", "copy_build_version", "game_rules_button"}
    tool_labels = {"achievement", "enciclopedia", "crediti", "account", "impostazioni", "encyclopedia", "credits"}

    main_items: list[WidgetNode] = []
    tool_items: list[WidgetNode] = []
    extra_items: list[WidgetNode] = []
    version_banner = ""

    for n in nodes:
        if n.name in ("build_version", "copy_build_version") and n.label:
            version_banner = clean_jomini_text(n.label)
        if not is_primary_meaningful(n, include_labels):
            continue
        lbl_low = (n.label or "").strip().lower()
        if n.name in primary_names:
            main_items.append(node_to_widget(n, "main_actions"))
        elif (
            n.name in tool_names
            or any(tl in lbl_low for tl in tool_labels)
            or "versione gioco" in lbl_low
            or "checksum" in lbl_low
        ):
            tool_items.append(node_to_widget(n, "tools_and_version"))
        elif include_labels:
            extra_items.append(node_to_widget(n, "extra"))

    main_items.sort(key=lambda w: (w.sort_y, w.sort_x))
    sort_by_reading_order(tool_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main_actions", "Menu Principale", main_items))
    if tool_items:
        zones.append(make_zone("tools_and_version", "Strumenti e Versione", tool_items))
    if extra_items:
        zones.append(make_zone("extra", "Altri elementi", extra_items))

    narratives = extract_narrative_texts(nodes)
    dialog = ScreenDialog(
        dialog_id=container.container_id,
        screen_key="mainmenu_panel_bottom",
        title="Menu Principale",
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=version_banner,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )
    return dialog, version_banner


def _classify_bookmarks(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    tut_nodes = tuple(n for n in nodes if "tutorial_prompt_overlay" in n.path)
    if any(n.interactive and n.label.strip() for n in tut_nodes):
        items = [node_to_widget(n, "tutorial_prompt") for n in tut_nodes if is_primary_meaningful(n, include_labels)]
        items.sort(key=lambda w: (w.sort_y, w.sort_x))
        return ScreenDialog(
            dialog_id=container.container_id,
            screen_key="tutorial_prompt_overlay",
            title=SCREEN_TITLES["tutorial_prompt_overlay"],
            is_modal=True,
            zones=(make_zone("tutorial_prompt", "Opzioni Tutorial", items),),
            narrative_texts=extract_narrative_texts(tut_nodes),
            raw_root_name=container.root_name,
            active_shortcuts=map_shortcuts(container.active_shortcuts),
        )

    dlc_dlg = classify_dlc_list_overlay(container, nodes, include_labels)
    if dlc_dlg is not None:
        return dlc_dlg

    epoch_texts: list[str] = []
    char_bio_texts: list[str] = []
    seen_epoch: set[str] = set()
    seen_bio: set[str] = set()
    for n in nodes:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        p = n.path.lower()
        txt = clean_jomini_text(n.label)
        if not txt or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if "/bookmark_info/" in p:
            if txt.lower() not in seen_epoch:
                seen_epoch.add(txt.lower())
                epoch_texts.append(txt)
        elif "/selected_character_info/" in p:
            if txt.lower() not in seen_bio:
                seen_bio.add(txt.lower())
                char_bio_texts.append(txt)

    epoch_items: list[WidgetNode] = []
    char_items: list[WidgetNode] = []
    char_portraits: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    dlc_items: list[WidgetNode] = []
    action_names = {"game_rules_button", "pick_any_character_button", "start_button", "back_button", "play_tutorial"}

    for n in nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        p = n.path.lower()
        low_l = n.label.strip().lower()
        if (
            low_l == "elenco completo dlc"
            or (low_l.startswith("dlc ") and n.interactive)
            or ("/dlc_collection/" in p and n.interactive)
        ):
            dlc_items.append(node_to_widget(n, "dlc_bar"))
        elif (
            n.name in action_names
            or "ironman" in p
            or "game_rules" in p
            or "valore precedente" in low_l
            or "valore successivo" in low_l
            or "/bottom_panel/" in p
        ):
            action_items.append(node_to_widget(n, "actions"))
        elif n.name == "bookmark_character_selection_button" or "map_characters" in p:
            char_items.append(node_to_widget(n, "characters"))
        elif "/selected_character_info/" in p and n.kind == WidgetKind.PORTRAIT:
            if n.class_name != "CGuiGfxTypeCoatOfArmsButton" and n.label.strip().lower() != "stemma titolo o casata":
                char_portraits.append(node_to_widget(n, "characters"))
        elif "bookmark" in p or n.name == "bookmarks_button":
            epoch_items.append(node_to_widget(n, "epochs_and_bookmarks"))
        else:
            if n.kind == WidgetKind.PORTRAIT and n.label.strip().lower() in ("ritratto personaggio", "stemma titolo o casata"):
                continue
            action_items.append(node_to_widget(n, "actions"))

    # Deduplicate bookmark character cards and suppress empty generic placeholders if named characters exist
    has_named_chars = any(w.label.strip() and w.label.strip().lower() != "seleziona personaggio" for w in char_items)
    dedup_chars: list[WidgetNode] = []
    seen_char_keys: set[tuple[str, int, int]] = set()
    for w in sorted(char_items, key=lambda x: (*reading_order_key(x, row_tol_px=ROW_SORT_TOL_STANDARD_PX), 0 if x.selected else 1)):
        low_l = w.label.strip().lower()
        if has_named_chars and low_l == "seleziona personaggio":
            continue
        key = (low_l, int(round(w.sort_x / ROW_SORT_TOL_CARD_PX)), int(round(w.sort_y / ROW_SORT_TOL_CARD_PX)))
        if key in seen_char_keys:
            continue
        seen_char_keys.add(key)
        dedup_chars.append(w)

    char_bio_summary = ", ".join(char_bio_texts)
    epoch_summary = ", ".join(epoch_texts)

    sort_by_reading_order(epoch_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    if epoch_summary:
        epoch_items.insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0xB001,
                name="selected_epoch_summary",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Epoca selezionata: {epoch_summary}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="epochs_and_bookmarks",
            ),
        )

    final_char_items: list[WidgetNode] = []
    if char_bio_summary:
        final_char_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0xB002,
                name="selected_character_bio_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Personaggio selezionato: {char_bio_summary}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="characters",
            )
        )
    final_char_items.extend(dedup_chars)
    final_char_items.extend(sorted(char_portraits, key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))

    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(dlc_items, row_tol_px=ROW_SORT_TOL_CARD_PX)

    zones: list[ScreenZone] = []
    if epoch_items:
        zones.append(make_zone("epochs_and_bookmarks", "Epoche e Segnalibri", epoch_items))
    if final_char_items:
        zones.append(make_zone("characters", "Personaggi Consigliati", final_char_items))
    if action_items:
        zones.append(make_zone("actions", "Azioni Avvio e Regole", action_items))
    if dlc_items:
        zones.append(make_zone("dlc_bar", "DLC Attivi e Negozio", dlc_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="frontend_bookmarks",
        title=SCREEN_TITLES["frontend_bookmarks"],
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(nodes),
        raw_root_name=container.root_name,
        summary_text=char_bio_summary or epoch_summary,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_lobbyview(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    ruler_fields = [
        label_by_name(nodes, "character_name"),
        label_by_name(nodes, "character_title"),
        label_by_name(nodes, "government_type"),
        label_by_name(nodes, "header_text"),
        label_by_name(nodes, "difficulty"),
    ]
    for n in nodes:
        if "faith_and_culture" in n.path and n.kind == WidgetKind.LABEL and n.label.strip():
            cl = clean_jomini_text(n.label)
            if cl and cl not in ruler_fields:
                ruler_fields.append(cl)
        elif "/house/" in n.path.lower() and n.label.strip().startswith("Stemma Casata: "):
            house_name = n.label.strip()[len("Stemma Casata: ") :].strip()
            if house_name and not any(
                f.strip().lower() in (house_name.lower(), f"casata {house_name.lower()}")
                for f in ruler_fields
                if f
            ):
                ruler_fields.append(f"Casata {house_name}")
    summary_parts = [f for f in ruler_fields if f]
    summary_text = ", ".join(summary_parts)
    has_ruler = bool(label_by_name(nodes, "character_name"))

    ruler_items: list[WidgetNode] = []
    if has_ruler and summary_text:
        ruler_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0xA117,
                name="ruler_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Sovrano selezionato: {summary_text}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="selected_ruler",
            )
        )
    elif not has_ruler:
        date_part = f" ({summary_text})" if summary_text else ""
        ruler_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0xA118,
                name="ruler_none_selected_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=(
                    f"Nessun sovrano selezionato sulla mappa{date_part}. "
                    "Premi Personaggio Casuale oppure Crea il tuo Governante nella zona Azioni."
                ),
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="selected_ruler",
            )
        )

    action_items: list[WidgetNode] = []
    tabs_and_map_items: list[WidgetNode] = []
    dlc_items: list[WidgetNode] = []

    action_priority_labels = (
        "inizia",
        "personaggio casuale",
        "crea il tuo governante",
        "crea il tuo avventuriero",
        "crea la tua famiglia nobile",
        "crea sovrano speciale",
        "regole di gioco",
        "difficoltà",
        "valore precedente",
        "valore successivo",
        "ironman",
        "multiplayer",
        "osserva",
        "indietro",
    )

    mp_zone, mp_consumed_ids = extract_lobbyview_multiplayer_zone(container, nodes, include_labels)

    for n in nodes:
        if n.widget_id in mp_consumed_ids:
            continue
        if n.label.strip().lower() in IGNORE_SHORT_BADGE_LABELS and not n.interactive:
            continue
        if not is_primary_meaningful(n, include_labels):
            continue
        low_p = n.path.lower()
        low_l = n.label.strip().lower()

        if n.kind == WidgetKind.TAB or "map_mode_" in low_p or "altre modalità mappa" in low_l:
            tabs_and_map_items.append(node_to_widget(n, "tabs_and_map"))
        elif (
            low_l == "elenco completo dlc"
            or (low_l.startswith("dlc ") and n.interactive)
            or ("/dlc_collection/" in low_p and n.interactive)
        ):
            dlc_items.append(node_to_widget(n, "dlc_bar"))
        elif n.kind == WidgetKind.PORTRAIT or "landless_rulers" in low_p or "/tab_character/" in low_p:
            ruler_items.append(node_to_widget(n, "selected_ruler"))
        elif n.kind == WidgetKind.LABEL:
            ruler_items.append(node_to_widget(n, "selected_ruler"))
        elif (
            n.name in ("game_rules_button", "back_button")
            or "game_rules_mini" in low_p
            or any(k in low_l for k in action_priority_labels)
        ):
            action_items.append(node_to_widget(n, "lobby_actions"))
        else:
            tabs_and_map_items.append(node_to_widget(n, "tabs_and_map"))

    def _action_order(w: WidgetNode) -> tuple[int, float, float]:
        low = w.label.lower()
        for idx, tok in enumerate(action_priority_labels):
            if tok in low:
                return (idx, w.sort_y, w.sort_x)
        return (len(action_priority_labels), w.sort_y, w.sort_x)

    action_items.sort(key=_action_order)
    tabs_and_map_items.sort(key=lambda w: (0 if w.kind == WidgetKind.TAB else 1, *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX)))
    sort_by_reading_order(dlc_items, row_tol_px=ROW_SORT_TOL_CARD_PX)

    zones: list[ScreenZone] = []
    if mp_zone is not None:
        zones.append(mp_zone)
    if action_items:
        zones.append(make_zone("lobby_actions", "Azioni Partita e Regole", action_items))
    if ruler_items:
        zones.append(make_zone("selected_ruler", "Scheda Sovrano Selezionato", ruler_items))
    if tabs_and_map_items:
        zones.append(make_zone("tabs_and_map", "Schede e Modalità Mappa", tabs_and_map_items))
    if dlc_items:
        zones.append(make_zone("dlc_bar", "DLC Attivi e Negozio", dlc_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="lobbyview",
        title=SCREEN_TITLES["lobbyview"],
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(nodes),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


_EVENT_OPTION_BADGE_LABELS: dict[str, str] = {
    "special_option": "Opzione speciale",
    "dangerous_option": "Opzione rischiosa",
    "timeout_icon": "Scelta a tempo",
    "trait_icon": "Disponibile per tratto",
    "skill_icon": "Disponibile per abilità",
    "dread_icon": "Disponibile per terrore",
    "activity_intent_icon": "Disponibile per intento attività",
    "prestige_icon": "Disponibile per prestigio",
    "piety_icon": "Disponibile per pietà",
    "faith_icon": "Disponibile per fede",
    "gain": "Guadagno",
    "loss": "Perdita",
    "death": "Rischio morte",
    "scheme": "Effetto complotto",
    "scheme_success_icon": "Effetto successo complotto",
    "scheme_phase_duration_icon": "Effetto durata complotto",
}
_EVENT_ACTOR_PATH_MARKERS: tuple[str, ...] = (
    "/bottom_characters/",
    "/bottom_info/",
    "/portrait_",
    "/left_portrait_root_widget/",
    "/right_portrait_root_widget/",
    "/center_portrait_root_widget/",
    "/left_character_info_container/",
    "/right_character_info_container/",
    "/center_character_info_container/",
    "/coa_left",
    "/coa_right",
)


def _strip_directional_arrows(text: str) -> str:
    txt = (text or "").strip()
    for arr in ("-" + ">", "<" + "-", chr(0x2192), chr(0x2190)):
        if arr in txt:
            txt = txt.replace(arr, ", ")
    return re.sub(r"\s*,\s*,+", ", ", re.sub(r"\s+", " ", txt)).strip(" ,;")


def _join_story_fragments(parts: list[str]) -> str:
    out: list[str] = []
    for raw in parts:
        frag = _strip_directional_arrows(raw).strip()
        if not frag:
            continue
        if out and not out[-1].endswith((".", "!", "?", ":")):
            out[-1] = out[-1] + "."
        out.append(frag)
    return " ".join(out)


def _summarize_event_option_line(
    base_label: str,
    static_tooltip: str,
    enabled: bool,
    extra_badges: tuple[str, ...] = (),
) -> str:
    clean_base = _strip_directional_arrows(base_label)
    notes: list[str] = []
    seen_notes: set[str] = set()
    low_base = clean_base.lower()

    def _add_note(txt: str, *, cap: int = 0) -> None:
        t = _strip_directional_arrows(clean_jomini_text(txt))
        if not t:
            return
        low_t = t.lower()
        if low_t == low_base or (low_base and low_t in low_base) or low_t in IGNORE_SHORT_BADGE_LABELS:
            return
        if cap > 0 and len(t) > cap:
            cut = t[:cap].rsplit(" ", 1)[0].strip(" ,;:")
            t = f"{cut or t[:cap]}..."
            low_t = t.lower()
        if low_t not in seen_notes:
            seen_notes.add(low_t)
            notes.append(t)

    if not enabled:
        _add_note("Non disponibile")
    for badge in extra_badges:
        _add_note(badge)

    raw_tip = _strip_directional_arrows(clean_jomini_text(static_tooltip))
    if raw_tip:
        chunks = [c.strip() for c in re.split(r"[;\n\r]+", raw_tip) if c.strip()]
        for idx_c, chunk in enumerate(chunks):
            cap = 140 if idx_c == len(chunks) - 1 or len(chunk) > 64 else 0
            _add_note(chunk, cap=cap)
            if len(" ".join(notes)) >= 170:
                break

    if not notes:
        return clean_base
    trimmed_base = clean_base.rstrip(" .")
    return f"{trimmed_base}, {', '.join(notes)}" if trimmed_base else ", ".join(notes)


def _event_option_container_prefix(path: str) -> str:
    lp = (path or "").lower()
    for grid_seg in ("/option_grid/", "/scheme_event_options/"):
        idx = lp.find(grid_seg)
        if idx >= 0:
            rest = lp[idx + len(grid_seg) :]
            if "/" in rest:
                first_seg = rest.split("/", 1)[0]
                return lp[: idx + len(grid_seg)] + first_seg + "/"
            return lp + "/"
    return (lp + "/") if lp else ""


def _format_event_actor_widget(w: WidgetNode) -> WidgetNode:
    lp = w.path.lower()
    ln = w.name.lower()
    lbl = _strip_directional_arrows(clean_jomini_text(w.label))
    is_generic = (not lbl) or lbl.lower().startswith(("opzione ", "ritratto")) or lbl.lower() == "stemma"
    if "is_dead" in ln or "character_dead" in lbl.lower():
        lbl = "Stato: Personaggio deceduto"
    elif "coa_left" in ln or "/coa_left" in lp:
        if is_generic:
            lbl = "Stemma personaggio a sinistra"
    elif "coa_right" in ln or "/coa_right" in lp:
        if is_generic:
            lbl = "Stemma personaggio a destra"
    elif is_generic:
        if "portrait_left_small" in lp or "lower_left" in lp:
            lbl = "Ritratto: Personaggio secondario a sinistra"
        elif "portrait_right_small" in lp or "lower_right" in lp:
            lbl = "Ritratto: Personaggio secondario a destra"
        elif "lower_center" in lp:
            lbl = "Ritratto: Personaggio secondario centrale"
        elif "portrait_left" in lp or "/left_portrait" in lp or "/left_character_info_container/" in lp:
            lbl = "Ritratto: Personaggio a sinistra"
        elif "portrait_right" in lp or "/right_portrait" in lp or "/right_character_info_container/" in lp:
            lbl = "Ritratto: Personaggio a destra"
        elif "portrait_center" in lp or "/center_portrait" in lp or "/center_character_info_container/" in lp:
            lbl = "Ritratto: Protagonista"
        elif "/letter_event/" in lp or "/anonymous_letter_event/" in lp:
            lbl = "Ritratto: Mittente lettera"
        elif w.kind == WidgetKind.PORTRAIT:
            lbl = "Ritratto: Personaggio coinvolto"
    return replace(w, label=lbl or w.label, zone_key="actors_and_portraits")


def _classify_event_window(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
) -> ScreenDialog:
    title_lbl = label_by_name(nodes, "title", "header", "result_header")
    title = SCREEN_TITLES.get(container.root_name, title_lbl or "Evento")

    # Collect per-option badge metadata present in synthetic fixtures or flat nodes
    opt_extra_badges: dict[str, list[str]] = {}
    for n in nodes:
        lp = n.path.lower()
        ln = n.name.lower()
        is_in_opt = "/option_grid/" in lp or "/scheme_event_options/" in lp or "/options/" in lp
        if not is_in_opt:
            continue
        pref = _event_option_container_prefix(lp)
        if not pref:
            continue
        badge = ""
        if ln in _EVENT_OPTION_BADGE_LABELS:
            if ln == "trait_icon" and "/effects_grid/" in lp:
                badge = "Effetto tratto"
            else:
                badge = _EVENT_OPTION_BADGE_LABELS[ln]
        elif ln.startswith("purpose_") and ln.endswith("_icon"):
            badge = "Disponibile per scopo accampamento"
        elif not n.interactive and n.kind == WidgetKind.LABEL and n.label.strip() and (
            "/effects_grid/" in lp or "/reason_icons/" in lp
        ):
            badge = clean_jomini_text(n.label)
        if badge:
            bucket = opt_extra_badges.setdefault(pref, [])
            if badge not in bucket:
                bucket.append(badge)

    narrative_buckets: list[tuple[int, str]] = []
    actor_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    edit_items: list[WidgetNode] = []
    button_items: list[WidgetNode] = []

    for n in nodes:
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue
        lp = n.path.lower()
        ln = n.name.lower()
        is_opt_container = "/option_grid/" in lp or "/options_container/" in lp or "/scheme_event_options/" in lp
        is_actor_ctx = n.kind == WidgetKind.PORTRAIT or any(mk in lp for mk in _EVENT_ACTOR_PATH_MARKERS) or ln in ("coa_left", "coa_right", "is_dead")

        if ln in ("button_close", "close_button") and n.interactive:
            w_close = node_to_widget(n, "window_actions")
            c_lbl = _strip_directional_arrows(clean_jomini_text(w_close.label))
            if container.root_name == "scheme_preparations_event" and (not c_lbl or c_lbl.lower() in ("chiudi", "close")):
                c_lbl = "Chiudi e attiva ultima opzione"
            elif not c_lbl:
                c_lbl = "Chiudi evento"
            action_items.append(replace(w_close, label=_summarize_event_option_line(c_lbl, n.static_tooltip, n.enabled)))
            continue

        if is_actor_ctx:
            if n.interactive or (n.kind == WidgetKind.LABEL and n.label.strip()) or ln == "is_dead":
                actor_items.append(_format_event_actor_widget(node_to_widget(n, "actors_and_portraits")))
            continue

        if n.kind == WidgetKind.LABEL and not n.interactive and n.label.strip():
            if is_opt_container or "/debug_stuff/" in lp:
                continue
            clean_txt = _strip_directional_arrows(clean_jomini_text(n.label))
            if not clean_txt or clean_txt.lower() in IGNORE_SHORT_BADGE_LABELS:
                continue
            if ln in ("result_header", "title", "header", "header_text"):
                bkt = 0
            elif ln == "opening" or "/opening" in lp:
                bkt = 1
            elif ln in ("signature", "signed_text") or "/signature" in lp:
                bkt = 3
            else:
                bkt = 2
            narrative_buckets.append((bkt, clean_txt))
            continue

        if n.interactive and (n.label.strip() or n.static_tooltip.strip() or n.kind in (WidgetKind.PORTRAIT, WidgetKind.EDIT)):
            if n.kind == WidgetKind.EDIT:
                w_ed = node_to_widget(n, "options")
                if "/event_window_widget_name_child/" in lp:
                    w_ed = replace(w_ed, label="Nome del neonato")
                elif "/event_window_widget_name_pope/" in lp:
                    w_ed = replace(w_ed, label="Nome papale")
                elif "/event_window_widget_enter_text/" in lp or ln == "enter_text":
                    w_ed = replace(w_ed, label="Inserisci testo")
                elif not w_ed.label.strip() or ln == "no_name_needed":
                    w_ed = replace(w_ed, label="Nome personaggio")
                edit_items.append(w_ed)
            elif "option" in lp or n.kind == WidgetKind.BUTTON or ln == "event_option_button":
                w_opt = node_to_widget(n, "options")
                pref = _event_option_container_prefix(lp)
                matched_badges: list[str] = []
                if pref:
                    for key_p, blist in opt_extra_badges.items():
                        if key_p.startswith(pref) or pref.startswith(key_p):
                            for b in blist:
                                if b not in matched_badges:
                                    matched_badges.append(b)
                base_lbl = clean_jomini_text(w_opt.label) or "Opzione evento"
                enriched_lbl = _summarize_event_option_line(
                    base_lbl,
                    n.static_tooltip,
                    n.enabled,
                    tuple(matched_badges),
                )
                button_items.append(replace(w_opt, label=enriched_lbl))
            else:
                actor_items.append(_format_event_actor_widget(node_to_widget(n, "actors_and_portraits")))

    narrative_buckets.sort(key=lambda pair: pair[0])
    story_parts: list[str] = []
    seen_story: set[str] = set()
    kept_buckets: list[int] = []
    has_non_header = any(b >= 1 for b, _ in narrative_buckets)
    for bkt, txt in narrative_buckets:
        low_t = txt.lower()
        if bkt == 0 and has_non_header and low_t == title.lower():
            continue
        if low_t not in seen_story:
            seen_story.add(low_t)
            story_parts.append(txt)
            kept_buckets.append(bkt)

    story_text = _join_story_fragments(story_parts)
    has_story_body = any(b >= 1 for b in kept_buckets) or len(story_parts) >= 2

    story_card: WidgetNode | None = None
    if story_text:
        story_card = WidgetNode(
            widget_id=container.container_id ^ 0xE701,
            name="event_story_card",
            class_name="SummaryLabel",
            kind=WidgetKind.LABEL,
            label=f"Testo evento: {story_text}",
            enabled=True,
            visible=True,
            interactive=False,
            zone_key="options",
        )

    sort_by_reading_order(edit_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(button_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    option_items: list[WidgetNode] = []
    if edit_items and not has_story_body:
        option_items.extend(edit_items)
        if story_card is not None:
            option_items.append(story_card)
        option_items.extend(button_items)
    else:
        if story_card is not None:
            option_items.append(story_card)
        option_items.extend(edit_items)
        option_items.extend(button_items)

    sort_by_reading_order(actor_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if option_items:
        zones.append(make_zone("options", "Testo e Opzioni Evento", option_items))
    if actor_items:
        zones.append(make_zone("actors_and_portraits", "Personaggi Coinvolti", actor_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    narratives = extract_narrative_texts(nodes)
    summary_text = story_text[:280] if story_text else (". ".join(narratives[:3]) if narratives else title)
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_narrative_popup(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify Tutorial and reactive narrative popups so body text always reads before buttons."""
    narratives = extract_narrative_texts(nodes)
    title = SCREEN_TITLES.get(container.root_name) or _pick_generic_title(container.root_name, nodes, narratives)
    summary_text = ". ".join(narratives) if narratives else title

    main_items: list[WidgetNode] = []
    if narratives:
        main_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x7071,
                name="popup_narrative_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=summary_text,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            )
        )

    action_items: list[WidgetNode] = []
    for n in nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        if n.name in ("button_close", "close_button", "button_back"):
            action_items.append(node_to_widget(n, "window_actions"))
        elif n.interactive:
            main_items.append(node_to_widget(n, "main"))

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", title, main_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name or f"win_{container.container_id}",
        title=title,
        is_modal=(
            container.layer_name in ("confirmation", "events", "tutorial")
            or container.root_name
            in (
                "tutorial_window",
                "call_ally_interaction_notification_window",
                "marriage_interaction_notification_window",
                "interfere_in_war_interaction_notification_window",
            )
        ),
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _pick_generic_title(root_name: str, nodes: tuple[RawNode, ...], narratives: tuple[str, ...]) -> str:
    if root_name in SCREEN_TITLES:
        return SCREEN_TITLES[root_name]
    for n in nodes:
        if n.kind == WidgetKind.LABEL and n.label.strip():
            ln = n.name.lower()
            if any(tok in ln for tok in ("title", "header", "heading")):
                cand = clean_jomini_text(n.label)
                if cand and cand.lower() not in IGNORE_SHORT_BADGE_LABELS and len(cand) <= 64:
                    return cand
    for txt in narratives:
        if txt.lower() not in IGNORE_SHORT_BADGE_LABELS and 3 <= len(txt) <= 52:
            return txt
    clean_name = root_name.replace("_", " ").strip()
    return clean_name.title() if clean_name else "Finestra di Gioco"


def _classify_generic(
    container: RawContainer,
    nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    items = [node_to_widget(n, "main") for n in nodes if is_primary_meaningful(n, include_labels)]
    narratives = extract_narrative_texts(nodes)
    title = _pick_generic_title(container.root_name, nodes, narratives)
    is_modal = container.layer_name in ("confirmation", "events", "tutorial") or container.root_name in (
        "character_interaction_menu_window",
        "tutorial_prompt_overlay",
        "tutorial_window",
    )

    if len(items) < 4:
        sort_by_reading_order(items, row_tol_px=ROW_SORT_TOL_COMPACT_PX)
        zones = (make_zone("main", title, items),) if items else ()
    else:
        tab_items: list[WidgetNode] = []
        filter_items: list[WidgetNode] = []
        action_items: list[WidgetNode] = []
        main_items: list[WidgetNode] = []
        action_names = {"confirm_button", "accept_button", "cancel_button", "back_button", "button_back", "button_close", "close_button", "start_button"}
        action_words = ("conferma", "accetta", "annulla", "indietro", "chiudi", "inizia", "applica")

        for w in items:
            low_p = w.path.lower()
            low_n = w.name.lower()
            low_l = w.label.lower()
            if w.kind == WidgetKind.TAB:
                tab_items.append(replace(w, zone_key="tabs"))
            elif w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in low_n or k in low_p for k in ("filter", "search", "sort")):
                filter_items.append(replace(w, zone_key="search_and_filters"))
            elif not w.scrollable and (w.name in action_names or any(fw == low_l for fw in action_words)):
                action_items.append(replace(w, zone_key="window_actions"))
            else:
                main_items.append(w)

        sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        sort_by_reading_order(main_items, row_tol_px=ROW_SORT_TOL_COMPACT_PX)
        sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

        zone_list: list[ScreenZone] = []
        if tab_items:
            zone_list.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
        if main_items:
            zone_list.append(make_zone("main", CANONICAL_ZONE_TITLE_MAIN, main_items))
        if filter_items:
            zone_list.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
        if action_items:
            zone_list.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
        zones = tuple(zone_list)

    summary_parts = [t for t in narratives if t.lower() not in IGNORE_SHORT_BADGE_LABELS][:4]
    summary_text = ", ".join(summary_parts) if summary_parts else title
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name or f"win_{container.container_id}",
        title=title,
        is_modal=is_modal,
        zones=zones,
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _format_beacon_field(key: str, val: str) -> str:
    clean_val = clean_jomini_text(val)
    if not clean_val or (clean_val.startswith("[") and clean_val.endswith("]")):
        return ""
    k = key.strip().upper()
    if k == "PAUSED":
        low = clean_val.lower()
        if low in ("1", "true", "yes", "pausa"):
            return "In pausa"
        if low in ("0", "false", "no", "attivo"):
            return "Tempo attivo"
        return clean_val
    label = _BEACON_KEY_LABELS.get(k, k.title())
    return f"{label} {clean_val}"


def _extract_beacon_summary(container: RawContainer) -> str:
    for n in container.nodes:
        raw_lbl = n.label or ""
        idx = raw_lbl.find(BEACON_PREFIX)
        if idx < 0:
            continue
        payload = raw_lbl[idx + len(BEACON_PREFIX) :]
        tokens = [t.strip() for t in payload.split("|")]
        parts: list[str] = []
        if any(":" in t for t in tokens if t):
            for tok in tokens:
                if ":" not in tok:
                    continue
                k, v = tok.split(":", 1)
                formatted = _format_beacon_field(k, v)
                if formatted:
                    parts.append(formatted)
        else:
            positional_keys = ("TITLE", "PAUSED", "GOLD", "PRESTIGE", "PIETY")
            for k, tok in zip(positional_keys, tokens):
                formatted = _format_beacon_field(k, tok)
                if formatted:
                    parts.append(formatted)
        if parts:
            return ", ".join(parts)
    return ""


def extract_toast_text(containers: tuple[RawContainer, ...] | list[RawContainer]) -> str:
    """Extract readable toast notification text without creating a focus-stealing screen."""
    texts: list[str] = []
    for c in containers:
        if c.layer_name == "toasts" or c.root_name == "toast_container_widget":
            texts.extend(extract_narrative_texts(c.nodes))
    deduped = dedupe_texts(texts)
    return ", ".join(deduped[:3]) if deduped else ""


_EXPANDED_ACTION_ITEMS_MARKERS: tuple[str, ...] = (
    "expanded_action_items",
    "mark_all_actions_read",
    "action_item_button",
    "current_situation",
    "suggestions_window",
    "button_close",
)


def _is_hud_container(container: RawContainer) -> bool:
    if container.root_name == "action_items":
        interactive_cnt = 0
        for n in container.nodes:
            if n.interactive:
                interactive_cnt += 1
            low_n = (n.name or "").strip().lower()
            low_p = (n.path or "").strip().lower()
            if any(tok in low_n or tok in low_p for tok in _EXPANDED_ACTION_ITEMS_MARKERS):
                return False
        return interactive_cnt <= 2
    if container.root_name == "hud_ruler_objective":
        return not any(n.interactive or n.label.strip() for n in container.nodes)
    if (
        container.root_name in STRATEGY_AND_DLC_ROOTS
        or container.root_name in EXTENDED_SPECIALIZED_ROOTS
        or container.root_name in MULTIPLAYER_SCREEN_ROOTS
        or container.root_name in MILITARY_WAR_SCREEN_ROOTS
        or container.root_name in INTERACTION_SCREEN_ROOTS
        or container.root_name in NOTIFICATION_SCREEN_ROOTS
        or container.root_name in EVENT_SCREEN_KEYS
        or container.root_name in SYSTEM_SCREEN_ROOTS
        or container.root_name in GAMEPLAY_PANEL_ROOTS
        or container.root_name in SETTINGS_AND_RULES_ROOTS
    ):
        return False
    return container.layer_name in ("hud_layer", "bottom", "bottom_bottom") or container.root_name in HUD_CONTAINER_ROOTS


def classify_containers(
    containers: tuple[RawContainer, ...] | list[RawContainer],
    include_labels: bool = False,
    hud_mode: bool = False,
) -> tuple[tuple[ScreenDialog, ...], str, str]:
    """
    Classify raw visible containers into prioritized navigable ScreenDialogs.

    Returns (screens_tuple, version_or_hud_banner, hud_summary_text).
    """
    dialogs: list[tuple[int, ScreenDialog]] = []
    version_banner = ""
    beacon_summary = ""
    raw_hud_containers: list[RawContainer] = []
    hud_buckets: list[tuple[RawContainer, tuple[RawNode, ...]]] = []

    for c in containers:
        if c.layer_name == "debug":
            parsed_beacon = _extract_beacon_summary(c)
            if parsed_beacon:
                beacon_summary = parsed_beacon

        if c.root_name == "build_queue_window":
            bq_enriched = enrich_and_aggregate_nodes(c.nodes)
            bq_dlg = classify_build_queue_window(c, c.nodes, bq_enriched)
            if c.window_rect is not None and bq_dlg.window_rect is None:
                bq_dlg = replace(bq_dlg, window_rect=c.window_rect)
            if bq_dlg.all_items or bq_dlg.narrative_texts:
                dialogs.append((5, bq_dlg))
            continue

        if _is_hud_container(c):
            raw_hud_containers.append(c)
            if hud_mode:
                hud_buckets.append((c, enrich_and_aggregate_nodes(c.nodes)))
            continue

        if c.layer_name in IGNORED_LAYERS:
            continue
        if c.root_name in IGNORED_NOISE_ROOTS:
            if c.root_name == "layer_hbox" or not any(n.label.strip() for n in c.nodes):
                continue

        enriched = enrich_and_aggregate_nodes(c.nodes)

        dd_dlg = classify_open_dropdown(c, enriched)
        if dd_dlg is not None:
            if c.window_rect is not None and dd_dlg.window_rect is None:
                dd_dlg = replace(dd_dlg, window_rect=c.window_rect)
            dialogs.append((-3, dd_dlg))

        if c.root_name == "holding_view":
            for prio_h, hdlg in classify_holding_and_district_views(c, c.nodes, enriched, include_labels):
                if c.window_rect is not None and hdlg.window_rect is None:
                    hdlg = replace(hdlg, window_rect=c.window_rect)
                dialogs.append((prio_h, hdlg))
            continue
        trade_multi = {
            "trade_market_window": classify_trade_market_and_subwindows,
            "trade_window": classify_trade_window_and_subwindows,
            "trade_route_planner_window": classify_trade_route_planner_and_subwindows,
        }.get(c.root_name)
        if trade_multi is not None:
            for prio_t, tdlg in trade_multi(c, c.nodes, enriched, include_labels):
                if c.window_rect is not None and tdlg.window_rect is None:
                    tdlg = replace(tdlg, window_rect=c.window_rect)
                dialogs.append((prio_t, tdlg))
            continue
        if c.root_name == "government_administration_window":
            base_prio = _LAYER_PRIORITY.get(c.layer_name, 5)
            for prio_g, gdlg in classify_government_administration_and_subwindows(c, c.nodes, enriched, include_labels):
                if not gdlg.all_items and not gdlg.narrative_texts:
                    continue
                if c.window_rect is not None and gdlg.window_rect is None:
                    gdlg = replace(gdlg, window_rect=c.window_rect)
                dialogs.append((prio_g if prio_g < 0 else base_prio, gdlg))
            continue

        if c.root_name == "mainmenu_panel_bottom":
            dlg, vb = _classify_mainmenu(c, enriched, include_labels)
            if vb:
                version_banner = vb
        elif c.root_name == "frontend_bookmarks":
            dlg = _classify_bookmarks(c, enriched, include_labels)
        elif c.root_name == "lobbyview":
            dlg = _classify_lobbyview(c, enriched, include_labels)
        elif c.root_name in EXTENDED_SPECIALIZED_ROOTS:
            dlg = classify_extended_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in MULTIPLAYER_SCREEN_ROOTS:
            dlg = classify_multiplayer_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in EVENT_SCREEN_KEYS:
            dlg = _classify_event_window(c, enriched)
        elif c.root_name in NOTIFICATION_SCREEN_ROOTS:
            dlg = classify_notification_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in (
            "tutorial_window",
            "window_lobby_helper",
            "character_interaction_notification_window",
            "call_ally_interaction_notification_window",
            "marriage_interaction_notification_window",
            "interfere_in_war_interaction_notification_window",
        ):
            dlg = _classify_narrative_popup(c, enriched, include_labels)
        elif c.root_name == "character_window":
            dlg = classify_character_window(c, c.nodes, enriched, include_labels)
        elif c.root_name == "character_interaction_menu_window":
            dlg = classify_interaction_menu_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in SETTINGS_AND_RULES_ROOTS:
            dlg = classify_settings_and_rules_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in SYSTEM_SCREEN_ROOTS:
            dlg = classify_system_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in INTERACTION_SCREEN_ROOTS:
            dlg = classify_interaction_confirmation_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in MILITARY_WAR_SCREEN_ROOTS:
            dlg = classify_military_war_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in STRATEGY_AND_DLC_ROOTS:
            dlg = classify_strategy_or_dlc_window(c, c.nodes, enriched, include_labels)
        elif c.root_name in GAMEPLAY_PANEL_ROOTS:
            dlg = classify_gameplay_panel(c, c.nodes, enriched, include_labels)
        else:
            dlg = _classify_generic(c, enriched, include_labels)

        if not dlg.all_items and not dlg.narrative_texts:
            continue
        prio = _LAYER_PRIORITY.get(c.layer_name, 5)
        if c.root_name == "frontend_bookmarks" and dlg.is_modal:
            prio = 2
        if c.is_native_modal:
            dlg = replace(dlg, is_modal=True)
            prio = min(prio, 0)
        if dlg.screen_key == "basic_confirmation_popup":
            prio = min(prio, -2)
        elif dlg.screen_key in ("game_rules_preset", "custom_message_window", "ingame_resign_confirmation"):
            prio = min(prio, -1)
        if c.window_rect is not None and dlg.window_rect is None:
            dlg = replace(dlg, window_rect=c.window_rect)
        dialogs.append((prio, dlg))

    hud_summary = build_structured_hud_summary(raw_hud_containers)
    final_hud_summary = beacon_summary or hud_summary
    if is_english():
        version_banner = localize_hud_or_banner_text(version_banner)
        final_hud_summary = localize_hud_or_banner_text(final_hud_summary)

    if hud_mode:
        hud_dlg = classify_hud_panel(hud_buckets, final_hud_summary, include_labels)
        if hud_dlg is not None:
            dialogs.insert(0, (0, hud_dlg))

    dialogs.sort(key=lambda pair: pair[0])
    non_hud_keys = {d.screen_key for _, d in dialogs if d.screen_key != "hud_panel"}
    if (
        {"login_window", "save_game_window"}.issubset(non_hud_keys)
        and len(non_hud_keys) >= 3
        and (
            "load_screen" in non_hud_keys
            or not ({"basic_confirmation_popup", "ingame_resign_confirmation", "ingame_pausemenu"} & non_hud_keys)
        )
    ):
        dialogs = [
            (prio, dlg)
            for prio, dlg in dialogs
            if dlg.screen_key in ("hud_panel", "load_screen")
        ]
    has_lobby = any(d.screen_key == "lobbyview" for _, d in dialogs)
    if has_lobby and any(d.screen_key == "find_title_view" for _, d in dialogs):
        updated_dialogs: list[tuple[int, ScreenDialog]] = []
        for prio, dlg in dialogs:
            if dlg.screen_key == "find_title_view":
                new_zones = tuple(
                    replace(
                        z,
                        items=tuple(
                            replace(
                                w,
                                label=w.label.replace(
                                    ", Invio apre titolo, Shift più Invio centra mappa per marcia",
                                    ", Invio seleziona sovrano sulla mappa, Shift più Invio centra solo visuale",
                                ),
                            )
                            if w.name == "title_button"
                            else w
                            for w in z.items
                        ),
                    )
                    for z in dlg.zones
                )
                dlg = replace(dlg, zones=new_zones)
            updated_dialogs.append((prio, dlg))
        dialogs = updated_dialogs
    out_screens = tuple(assign_entity_groups(normalize_window_actions(d)) for _, d in dialogs)
    if is_english():
        out_screens = tuple(localize_screen_dialog(d) for d in out_screens)
    return out_screens, version_banner, final_hud_summary
