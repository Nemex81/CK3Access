# -*- coding: UTF-8 -*-
"""Dedicated classifiers for CK3 negotiation and character interaction confirmation windows (Phase 3)."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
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
from .trade_windows_classifier import classify_trade_market_interaction_window
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

INTERACTION_SCREEN_ROOTS: frozenset[str] = frozenset(
    {
        "marriage_interaction_window",
        "declare_war_window",
        "character_interaction_confirmation_window",
        "grant_titles_interaction_window",
        "revoke_titles_interaction_window",
        "modify_vassal_contract_interaction_window",
        "call_ally_interaction_window",
        "blackmail_interaction_window",
        "concubine_interaction_window",
        "transfer_vassal_interaction_window",
        "interfere_in_war_interaction_window",
        "court_task_interaction_window",
        "trade_market_interaction_window",
        "create_claimant_faction_against_interaction_window",
        "create_ceremonial_claimant_faction_against_interaction_window",
        "window_puppet_selection",
    }
)

_SEND_WIDGET_NAMES: frozenset[str] = frozenset(
    {
        "send_offer_button",
        "send_button",
        "tutorial_highlight_declare_war_send_button",
        "tutorial_highlight_send_proposal_button",
        "accept_button",
        "confirm_button",
    }
)
_WINDOW_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button", "cancel_button"}
)

_INTERACTION_STEP_SPECS: dict[str, tuple[str, str]] = {
    "grant_titles_interaction_window": ("Passo 1: Titoli e Governo da Concedere", "Titolo o opzione concessione"),
    "revoke_titles_interaction_window": ("Passo 1: Titoli da Revocare", "Titolo da revocare"),
    "call_ally_interaction_window": ("Passo 1: Guerre in cui Chiamare l'Alleato", "Guerra selezionabile"),
    "blackmail_interaction_window": ("Passo 1: Segreti da Usare per il Ricatto", "Segreto ricattabile"),
    "concubine_interaction_window": ("Passo 1: Scelta Candidato Concubinato", "Candidato concubinato"),
    "transfer_vassal_interaction_window": ("Passo 1: Vassalli da Trasferire", "Vassallo trasferibile"),
    "interfere_in_war_interaction_window": ("Passo 1: Guerre in cui Intervenire", "Guerra selezionabile"),
    "court_task_interaction_window": ("Passo 1: Posizioni di Corte Disponibili", "Posizione di corte"),
    "create_claimant_faction_against_interaction_window": (
        "Passo 1: Pretendente e Titolo della Fazione",
        "Pretendente o titolo fazione",
    ),
    "create_ceremonial_claimant_faction_against_interaction_window": (
        "Passo 1: Pretendente e Titolo Cerimoniale",
        "Pretendente o titolo cerimoniale",
    ),
    "character_interaction_confirmation_window": ("Passo 1: Titoli, Manufatti e Scelte", "Scelta interazione"),
}
_STEP_INTERACTION_ROOTS: frozenset[str] = frozenset(_INTERACTION_STEP_SPECS.keys())
_PUPPET_SPEC_TITLE = "Scelta Candidato Burattino"
_CHOICE_CONTAINER_MARKERS: tuple[str, ...] = (
    "/wars_list/",
    "/wars_grid/",
    "/war_list_item/",
    "/secrets_list/",
    "/titles_list/",
    "/titles_grid/",
    "/title_list_item/",
    "/government_type_list/",
    "/government_type_picker/",
    "/court_positions/",
    "/potential_claimants_grid/",
    "/claimants_scroll_area/",
    "/interaction_window_title_picker/",
    "/interaction_window_artifact_picker/",
    "/characters_grid/",
    "/casus_belli",
    "/obligation_level",
)
_KNOWN_INTERACTION_LABELS: dict[str, str] = {
    "change_left_character": "Cambia personaggio selezionato",
    "tutorial_highlight_change_left_character": "Cambia personaggio selezionato",
    "reset_button": "Ripristina valori predefiniti",
    "reset_casus_belli_item": "Reimposta Casus Belli",
    "button_expand_other_war_effects": "Mostra altri effetti di guerra",
    "view_allies": "Mostra alleati in guerra",
    "rite_button": "Fede e rito",
    "faith_button": "Fede del personaggio",
    "government_type_picker": "Seleziona tipo di governo",
}
_RE_GENERIC_OPTION = re.compile(r"^opzione\s+\d+$", re.IGNORECASE)


def _strip_arrows(text: str) -> str:
    txt = (text or "").strip()
    for arr in ("-" + ">", "<" + "-", chr(0x2192), chr(0x2190)):
        if arr in txt:
            txt = txt.replace(arr, ", ")
    return re.sub(r"\s*,\s*,+", ", ", re.sub(r"\s+", " ", txt)).strip(" ,;")


def _extract_acceptance_summary(raw_nodes: tuple[RawNode, ...], title: str) -> str:
    """Extract AI acceptance score, reasons, costs, and warnings into a crisp summary string."""
    ans_lbl = ""
    ans_score = ""
    option_texts: set[str] = set()
    for n in raw_nodes:
        lp = n.path.lower()
        if not n.interactive and n.kind == WidgetKind.LABEL and n.label.strip():
            txt = clean_jomini_text(n.label)
            if n.name == "answer" and not ans_lbl:
                ans_lbl = txt
            elif n.name == "answer_score" and not ans_score:
                ans_score = txt
            elif "/multiple_selection_options/" in lp:
                option_texts.add(txt.lower())

    parts: list[str] = []
    seen: set[str] = set()
    if ans_lbl or ans_score:
        acc_str = f"{ans_lbl} {ans_score}".strip()
        parts.append(acc_str)
        seen.add(acc_str.lower())
        if ans_lbl:
            seen.add(ans_lbl.lower())
        if ans_score:
            seen.add(ans_score.lower())

    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        txt = clean_jomini_text(n.label)
        if not txt or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if n.name == "header_text" and txt.lower() == title.lower():
            continue
        low = txt.lower()
        if re.fullmatch(r"[+-]?\d+", txt) or low in option_texts or low in ("coniuge", "destinatario", "alleanze"):
            continue
        if low not in seen:
            seen.add(low)
            parts.append(txt)
        if len(parts) >= 10:
            break
    return ". ".join(parts)


def _format_interaction_actor_node(w: WidgetNode) -> WidgetNode:
    lp = w.path.lower()
    lbl = _strip_arrows(clean_jomini_text(w.label))
    is_generic = (not lbl) or bool(_RE_GENERIC_OPTION.match(lbl)) or lbl.lower().startswith("ritratto")
    if w.kind == WidgetKind.PORTRAIT or w.class_name == "CGuiPortraitButton":
        if "/affected_characters_accept/recipient/" in lp and is_generic:
            lbl = "Ritratto: Destinatario"
        elif "/affected_characters_accept/me/" in lp and is_generic:
            lbl = "Ritratto: Mittente"
        elif "/affected_characters_accept/other_effects/" in lp and is_generic:
            lbl = "Ritratto: Altro personaggio coinvolto"
        elif "/scheme_info/on_success/player/" in lp and is_generic:
            lbl = "Ritratto: Esecutore complotto"
        elif "/scheme_info/on_success/target/" in lp and is_generic:
            lbl = "Ritratto: Bersaglio complotto"
        elif "/left_main_portrait/" in lp and is_generic:
            lbl = "Ritratto: Primo Protagonista" if "/marriage_interaction_window/" not in lp else "Ritratto: Primo Coniuge"
        elif "/right_main_portrait/" in lp and is_generic:
            lbl = "Ritratto: Secondo Protagonista" if "/marriage_interaction_window/" not in lp else "Ritratto: Secondo Coniuge"
        elif "/left_background_portrait/" in lp and is_generic:
            lbl = "Ritratto: Mittente o Sovrano"
        elif "/right_background_portrait/" in lp and is_generic:
            lbl = "Ritratto: Destinatario Proposta"
        elif "/ally_portrait/" in lp and is_generic:
            lbl = "Ritratto: Potenziale Alleato"
        elif is_generic:
            lbl = "Ritratto: Personaggio coinvolto"
    elif w.kind == WidgetKind.BUTTON_GROUP and is_generic:
        if "/affected_characters_accept/recipient/" in lp:
            lbl = "Stemma reame destinatario"
        elif "/affected_characters_accept/me/" in lp:
            lbl = "Stemma reame mittente"
        elif "/affected_characters_accept/other_effects/" in lp:
            lbl = "Stemma reame altro personaggio coinvolto"
        elif "/scheme_info/on_success/player/" in lp:
            lbl = "Stemma reame esecutore"
        elif "/scheme_info/on_success/target/" in lp:
            lbl = "Stemma reame bersaglio"
        elif "/left_main_portrait/" in lp:
            lbl = "Stemma reame primo protagonista" if "/marriage_interaction_window/" not in lp else "Stemma reame primo coniuge"
        elif "/right_main_portrait/" in lp:
            lbl = "Stemma reame secondo protagonista" if "/marriage_interaction_window/" not in lp else "Stemma reame secondo coniuge"
        elif "/left_background_portrait/" in lp:
            lbl = "Stemma reame mittente"
        elif "/right_background_portrait/" in lp:
            lbl = "Stemma reame destinatario"
        elif "/ally_portrait/" in lp:
            lbl = "Stemma reame alleato"
        else:
            lbl = "Stemma personaggio coinvolto"
    elif is_generic:
        if "clear" in w.name.lower() or "clear" in lp:
            lbl = "Rimuovi selezione personaggio"
        elif "left" in lp:
            lbl = "Controllo personaggio a sinistra"
        elif "right" in lp:
            lbl = "Controllo personaggio a destra"
    return replace(w, label=lbl or w.label, zone_key="actors_and_portraits")


def _is_send_control(w: WidgetNode, root: str = "") -> bool:
    low_l = w.label.lower()
    lp = w.path.lower()
    if w.name in _SEND_WIDGET_NAMES:
        return True
    if w.kind != WidgetKind.BUTTON:
        return False
    if any(
        tok in low_l
        for tok in (
            "invia proposta",
            "dichiara guerra",
            "concedi titoli",
            "revoca titoli",
            "chiama alleato",
            "conferma",
            "concubin",
            "invia dono",
            "prendi come concubina",
            "rendi concubino",
        )
    ):
        return True
    if w.name == "":
        if root == "concubine_interaction_window" and ("/info_and_send_offer/" in lp or "/send_offer_window/" in lp or "/button_primary" in lp):
            return True
        if root == "character_interaction_confirmation_window":
            is_choice_subpath = any(
                seg in lp
                for seg in (
                    "/title_picker/",
                    "/artifact_picker/",
                    "/interaction_window_title_picker/",
                    "/interaction_window_artifact_picker/",
                    "/characters_grid/",
                )
            )
            if (not is_choice_subpath) and (low_l not in ("r", "d")) and (
                "/button/" in lp or "/send_offer_window/" in lp or "/button_primary" in lp
            ):
                return True
    return False


def _resolve_interaction_widget_label(w: WidgetNode, root: str, counters: dict[str, int]) -> WidgetNode:
    lbl = _strip_arrows(clean_jomini_text(w.label))
    is_missing_or_generic = (not lbl) or bool(_RE_GENERIC_OPTION.match(lbl))
    if not is_missing_or_generic:
        return w if lbl == w.label else replace(w, label=lbl)

    lp = w.path.lower()
    ln = w.name.lower()
    tip_clean = _strip_arrows(clean_jomini_text(w.tooltip))
    if tip_clean and not _RE_GENERIC_OPTION.match(tip_clean):
        if len(tip_clean) > 120:
            tip_clean = tip_clean[:120].rsplit(" ", 1)[0].strip(" ,;:") + "..."
        return replace(w, label=tip_clean)

    if ln == "change":
        if "title" in lp:
            return replace(w, label="Cambia titolo")
        if "artifact" in lp:
            return replace(w, label="Cambia manufatto")
        if "char" in lp or "left" in lp or "right" in lp:
            return replace(w, label="Cambia personaggio")
        return replace(w, label="Cambia selezione")
    if ln in _KNOWN_INTERACTION_LABELS:
        return replace(w, label=_KNOWN_INTERACTION_LABELS[ln])

    if root in _INTERACTION_STEP_SPECS:
        prefix = _INTERACTION_STEP_SPECS[root][1]
    elif root == "window_puppet_selection":
        prefix = "Candidato burattino"
    elif root == "marriage_interaction_window":
        prefix = "Elemento matrimonio"
    elif root == "declare_war_window":
        prefix = "Opzione guerra"
    elif root == "modify_vassal_contract_interaction_window":
        prefix = "Clausola contratto"
    else:
        prefix = "Elemento interazione"

    idx = counters.get(prefix, 0) + 1
    counters[prefix] = idx
    return replace(w, label=f"{prefix} {idx}")


def _is_actor_portrait_or_coa(
    root: str,
    w: WidgetNode,
    lp: str,
    ln: str,
    portrait_parent_paths: frozenset[str],
) -> bool:
    if w.kind == WidgetKind.PORTRAIT or w.class_name == "CGuiPortraitButton":
        return True
    if "change" in ln:
        return False
    if any(
        k in lp
        for k in (
            "/left_main_portrait/",
            "/right_main_portrait/",
            "/left_background_portrait/",
            "/right_background_portrait/",
            "/ally_portrait/",
        )
    ):
        return True
    if w.kind == WidgetKind.BUTTON_GROUP and not any(mk in lp for mk in _CHOICE_CONTAINER_MARKERS):
        lbl_clean = _strip_arrows(clean_jomini_text(w.label))
        is_anon = (not ln) and ((not lbl_clean) or bool(_RE_GENERIC_OPTION.match(lbl_clean)))
        if is_anon and any(
            k in lp
            for k in (
                "/affected_characters_accept/",
                "/scheme_info/on_success/player/",
                "/scheme_info/on_success/target/",
            )
        ):
            return True
        parent_lp = lp.rsplit("/", 1)[0] if "/" in lp else ""
        if root == "character_interaction_confirmation_window" and is_anon and parent_lp in portrait_parent_paths:
            return True
    return False


def _is_choice_item_for_root(w: WidgetNode, root: str) -> bool:
    lp = w.path.lower()
    if any(mk in lp for mk in _CHOICE_CONTAINER_MARKERS):
        return True
    if root == "window_puppet_selection":
        return True
    if root in _STEP_INTERACTION_ROOTS:
        return w.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP)
    if root in ("declare_war_window", "modify_vassal_contract_interaction_window"):
        return True
    return False


def _contract_clause_card_key(lp: str) -> str:
    m_idx = re.search(r"(/(?:non_feudal_)?minor_list_levels_checkboxes/.*?\w+\[\d+\])(?:/|$)", lp)
    if m_idx:
        return m_idx.group(1)
    m = re.search(r"(/(?:non_feudal_)?minor_list_levels_checkboxes/[^/]+/[^/]+)", lp)
    return m.group(1) if m else ""


def _extract_contract_clause_titles(nodes: tuple[RawNode, ...]) -> dict[str, str]:
    """Map minor vassal contract checkbox card prefixes to their sibling clause title text."""
    titles: dict[str, str] = {}
    for n in nodes:
        if n.interactive or n.kind != WidgetKind.LABEL:
            continue
        lp = (n.path or "").lower()
        if "/minor_list_levels_checkboxes/" not in lp and "/non_feudal_minor_list_levels_checkboxes/" not in lp:
            continue
        key = _contract_clause_card_key(lp)
        if not key:
            continue
        txt = clean_jomini_text(n.label).strip(" :")
        if not txt or txt.lower() in ("concessi", "non concessi", "granted", "not granted"):
            continue
        if key not in titles:
            titles[key] = txt
    return titles


def _prefix_contract_toggle_label(w: WidgetNode, clause_titles: dict[str, str]) -> WidgetNode:
    if not clause_titles or w.kind != WidgetKind.TOGGLE:
        return w
    key = _contract_clause_card_key(w.path.lower())
    if not key:
        return w
    title = clause_titles.get(key, "")
    if not title:
        return w
    lbl = clean_jomini_text(w.label)
    if not lbl:
        return replace(w, label=title)
    if title.lower() in lbl.lower():
        return w
    return replace(w, label=f"{title}: {lbl}")


def classify_interaction_confirmation_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify Declare War, Marriage, Grant/Revoke Titles, Vassal Contract, and Step Interaction windows."""
    root = container.root_name
    if root == "trade_market_interaction_window":
        return classify_trade_market_interaction_window(container, raw_nodes, enriched_nodes, include_labels)
    title = SCREEN_TITLES.get(root) or label_by_name(raw_nodes, "header_text", "title") or root.replace("_", " ").title()
    narratives = extract_narrative_texts(raw_nodes)
    summary_text = _extract_acceptance_summary(raw_nodes, title) or title

    proposal_items: list[WidgetNode] = []
    candidates_or_list: list[WidgetNode] = []
    actors_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    label_counters: dict[str, int] = {}

    if summary_text and root != "window_puppet_selection":
        proposal_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x3C01,
                name="interaction_acceptance_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Riepilogo proposta: {summary_text}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="proposal_and_send",
            )
        )
    elif root == "window_puppet_selection" and summary_text and summary_text.lower() != title.lower():
        proposal_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0x3C01,
                name="interaction_acceptance_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Riepilogo: {summary_text}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="proposal_and_send",
            )
        )

    portrait_parent_paths = frozenset(
        (n.path or "").lower().rsplit("/", 1)[0]
        for n in enriched_nodes
        if (n.kind == WidgetKind.PORTRAIT or n.class_name == "CGuiPortraitButton") and "/" in (n.path or "")
    )
    contract_clause_titles = (
        _extract_contract_clause_titles(raw_nodes + enriched_nodes)
        if root == "modify_vassal_contract_interaction_window"
        else {}
    )
    root_low = root.lower()
    _sigil_prefixes: set[str] = set()
    if root == "modify_vassal_contract_interaction_window":
        for n in raw_nodes + enriched_nodes:
            if (n.name or "").lower() not in ("liege_signature", "vassal_signature"):
                continue
            np_low = (n.path or "").lower()
            if "/" not in np_low:
                continue
            parent = np_low.rsplit("/", 1)[0]
            if (
                not parent
                or parent == "/"
                or parent.endswith(f"/{root_low}")
                or f"/{root_low}/" not in f"{parent}/"
            ):
                continue
            _sigil_prefixes.add(parent + "/")
    sigil_hbox_prefixes = frozenset(_sigil_prefixes)

    def _is_contract_sigil_path(lp: str) -> bool:
        return "/hbox_sigil_and_signatures/" in lp or any(lp.startswith(pref) for pref in sigil_hbox_prefixes)

    contract_sigil_nodes = (
        sorted(
            (
                n
                for n in enriched_nodes
                if _is_contract_sigil_path((n.path or "").lower())
                and n.kind == WidgetKind.BUTTON_GROUP
                and n.interactive
                and is_primary_meaningful(n, include_labels)
            ),
            key=lambda x: x.sort_x,
        )
        if root == "modify_vassal_contract_interaction_window"
        else []
    )
    contract_sigil_role_by_id: dict[int, str] = {}
    if len(contract_sigil_nodes) >= 2:
        contract_sigil_role_by_id[contract_sigil_nodes[0].widget_id] = "Stemma Signore"
        contract_sigil_role_by_id[contract_sigil_nodes[-1].widget_id] = "Stemma Vassallo"
    elif len(contract_sigil_nodes) == 1:
        liege_xs = [
            n.sort_x for n in (raw_nodes + enriched_nodes) if (n.name or "").lower() == "liege_signature"
        ]
        vassal_xs = [
            n.sort_x for n in (raw_nodes + enriched_nodes) if (n.name or "").lower() == "vassal_signature"
        ]
        if liege_xs and vassal_xs:
            sx = contract_sigil_nodes[0].sort_x
            liege_dist = min(abs(sx - x) for x in liege_xs)
            vassal_dist = min(abs(sx - x) for x in vassal_xs)
            role = "Stemma Signore" if liege_dist <= vassal_dist else "Stemma Vassallo"
        else:
            role = "Stemma Signore"
        contract_sigil_role_by_id[contract_sigil_nodes[0].widget_id] = role

    has_standalone_vassal_profile_coa = (
        root == "modify_vassal_contract_interaction_window"
        and any(
            n.kind == WidgetKind.BUTTON_GROUP
            and n.interactive
            and is_primary_meaningful(n, include_labels)
            and (
                "/vassal_profile/" in (n.path or "").lower()
                or "/vassal_profile_admin/" in (n.path or "").lower()
            )
            and (
                ((n.path or "").lower().rsplit("/", 1)[0] if "/" in (n.path or "") else "")
                not in portrait_parent_paths
            )
            for n in enriched_nodes
        )
    )
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "proposal_and_send")
        lp = w.path.lower()
        ln = w.name.lower()

        # In create_claimant_faction, skip non-interactive nested titles_grid inside potential_claimants_grid cards
        if "/potential_claimants_grid/" in lp and "/titles_grid" in lp and not w.interactive:
            continue

        if root == "modify_vassal_contract_interaction_window":
            w = _prefix_contract_toggle_label(w, contract_clause_titles)

        if w.name in _WINDOW_CLOSE_NAMES:
            action_items.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="window_actions"))
        elif (
            root == "modify_vassal_contract_interaction_window"
            and w.kind == WidgetKind.BUTTON_GROUP
            and (
                _is_contract_sigil_path(lp)
                or "/vassal_profile/" in lp
                or "/vassal_profile_admin/" in lp
            )
        ):
            parent_lp = lp.rsplit("/", 1)[0] if "/" in lp else ""
            if (
                not _is_contract_sigil_path(lp)
                and has_standalone_vassal_profile_coa
                and parent_lp in portrait_parent_paths
            ):
                continue
            lbl_clean = _strip_arrows(clean_jomini_text(w.label))
            is_anon = (not lbl_clean) or bool(_RE_GENERIC_OPTION.match(lbl_clean))
            default_role = "Stemma contratto" if _is_contract_sigil_path(lp) else "Stemma reame Vassallo"
            role_lbl = contract_sigil_role_by_id.get(w.widget_id, default_role)
            actors_items.append(
                replace(w, label=role_lbl if is_anon else lbl_clean, zone_key="actors_and_portraits")
            )
        elif _is_send_control(w, root) or w.kind in (WidgetKind.TOGGLE, WidgetKind.SLIDER) or "hook" in ln:
            proposal_items.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="proposal_and_send"))
        elif w.kind == WidgetKind.TAB:
            proposal_items.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="proposal_and_send"))
        elif w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in ln or k in lp for k in ("filter", "search", "sort", "preset")):
            filter_items.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="search_and_filters"))
        elif "/characters_grid/" in lp:
            if w.kind == WidgetKind.PORTRAIT:
                actors_items.append(_format_interaction_actor_node(w))
            else:
                candidates_or_list.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="choices_and_candidates"))
        elif _is_actor_portrait_or_coa(root, w, lp, ln, portrait_parent_paths):
            actors_items.append(_format_interaction_actor_node(w))
        elif root == "marriage_interaction_window":
            if (
                "clear" in ln
                or "clear" in lp
                or any(
                    k in lp
                    for k in (
                        "button_left",
                        "button_right",
                        "button_clear",
                        "actor",
                        "recipient",
                        "/left_main_portrait/",
                        "/right_main_portrait/",
                        "/right_background_portrait/",
                        "/ally_portrait/",
                    )
                )
            ):
                actors_items.append(_format_interaction_actor_node(w))
            else:
                candidates_or_list.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="choices_and_candidates"))
        elif _is_choice_item_for_root(w, root):
            candidates_or_list.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="choices_and_candidates"))
        else:
            proposal_items.append(replace(_resolve_interaction_widget_label(w, root, label_counters), zone_key="proposal_and_send"))

    # Keep summary card first, toggles/tabs/send button cleanly sorted
    proposal_items.sort(
        key=lambda w: (
            0 if w.name == "interaction_acceptance_card" else (2 if _is_send_control(w, root) else 1),
            *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX),
        )
    )
    candidates_or_list.sort(
        key=lambda w: (
            0 if w.label.lower().startswith("seleziona candidato") else 1,
            *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX),
        )
    )
    sort_by_reading_order(actors_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    label_totals: dict[str, int] = {}
    for w in actors_items:
        label_totals[w.label] = label_totals.get(w.label, 0) + 1
    if any(cnt > 1 for cnt in label_totals.values()):
        label_seen: dict[str, int] = {}
        numbered_actors: list[WidgetNode] = []
        for w in actors_items:
            if label_totals[w.label] > 1:
                idx = label_seen.get(w.label, 0) + 1
                label_seen[w.label] = idx
                numbered_actors.append(replace(w, label=f"{w.label} {idx}"))
            else:
                numbered_actors.append(w)
        actors_items = numbered_actors
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    action_items.sort(key=lambda w: w.sort_x)

    zones: list[ScreenZone] = []
    if root == "marriage_interaction_window":
        has_send = any(_is_send_control(w, root) for w in proposal_items)
        if has_send:
            zones.append(make_zone("proposal_and_send", "Riepilogo e Invio Matrimonio", proposal_items))
            if candidates_or_list:
                has_cands = any("seleziona candidato" in w.label.lower() for w in candidates_or_list)
                cand_title = "Candidati Disponibili" if has_cands else "Dettagli Proposta e Alleanze"
                zones.append(make_zone("choices_and_candidates", cand_title, candidates_or_list))
        else:
            if candidates_or_list:
                zones.append(make_zone("choices_and_candidates", "Scelta Coniuge Candidato", candidates_or_list))
            if proposal_items:
                zones.append(make_zone("proposal_and_send", "Opzioni Matrilineari e Conferma", proposal_items))
    elif root == "window_puppet_selection":
        if candidates_or_list:
            zones.append(make_zone("choices_and_candidates", _PUPPET_SPEC_TITLE, candidates_or_list))
        if proposal_items:
            zones.append(make_zone("proposal_and_send", "Opzioni e Riepilogo", proposal_items))
    elif root in _STEP_INTERACTION_ROOTS:
        step1_title = _INTERACTION_STEP_SPECS[root][0]
        send_ready = any(_is_send_control(w, root) and w.enabled for w in proposal_items)
        if candidates_or_list and not send_ready:
            zones.append(make_zone("choices_and_candidates", step1_title, candidates_or_list))
            if proposal_items:
                zones.append(make_zone("proposal_and_send", "Passo 2: Accettazione, Opzioni e Invio", proposal_items))
        else:
            if proposal_items:
                zones.append(make_zone("proposal_and_send", "Accettazione, Opzioni e Invio", proposal_items))
            if candidates_or_list:
                zones.append(make_zone("choices_and_candidates", step1_title, candidates_or_list))
    else:
        if proposal_items:
            zones.append(make_zone("proposal_and_send", "Accettazione, Opzioni e Invio", proposal_items))
        if candidates_or_list:
            sub_title = (
                "Casus Belli e Obiettivi"
                if root == "declare_war_window"
                else (
                    "Obblighi e Clausole Contratto"
                    if root == "modify_vassal_contract_interaction_window"
                    else "Titoli e Selezioni"
                )
            )
            zones.append(make_zone("choices_and_candidates", sub_title, candidates_or_list))

    if actors_items:
        zones.append(make_zone("actors_and_portraits", "Personaggi Coinvolti", actors_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root,
        title=title,
        is_modal=container.layer_name in ("middle", "confirmation"),
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )
