# -*- coding: UTF-8 -*-
"""Dedicated pure-Python classifier and Master-Detail builder for intrigue_window (F7)."""

from __future__ import annotations

from dataclasses import replace
import math
import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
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
from .window_catalog import SCREEN_TITLES

__all__ = ("classify_intrigue_window",)

_WINDOW_CLOSE_NAMES: frozenset[str] = frozenset(
    {"button_close", "close_button", "button_back", "back_button"}
)

_TAB_NAMES: frozenset[str] = frozenset(
    {"open_scheme_tab", "open_hooks_and_secrets_tab", "open_puppets_tab"}
)

_SCHEME_CATEGORY_MAP: tuple[tuple[str, str], ...] = (
    ("/my_hostile_schemes/", "Ostile"),
    ("/my_own_hostile_schemes/", "Ostile"),
    ("/my_personal_schemes/", "Personale"),
    ("/my_own_personal_schemes/", "Personale"),
    ("/my_political_schemes/", "Politico"),
    ("/my_own_political_schemes/", "Politico"),
    ("/my_contract_schemes/", "Contratto"),
    ("/my_own_contract_schemes/", "Contratto"),
    ("/my_trade_schemes/", "Commerciale"),
    ("/my_own_trade_schemes/", "Commerciale"),
)

_OWN_SCHEME_MARKERS: tuple[str, ...] = (
    "/my_own_scheme",
    "/my_own_schemes/",
    "/my_hostile_schemes/",
    "/my_personal_schemes/",
    "/my_political_schemes/",
    "/my_contract_schemes/",
    "/my_trade_schemes/",
    "/schemes_list/",
)

_RE_SCHEME_INSTANCE = re.compile(r"/(my_own_scheme(?:\[\d+\])?|scheme_item_\d+|vbox_discovered_scheme_item(?:\[\d+\])?|known_scheme(?:\[\d+\])?)(?=/|$)", re.IGNORECASE)
_RE_PUPPET_INSTANCE = re.compile(r"/(widget_puppet_entry(?:\[\d+\])?|puppets/[^/]*\[\d+\]|scroll_puppet_decisions/[^/]*\[\d+\])(?=/|$)", re.IGNORECASE)
_RE_PCT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_RE_PCT_ONLY = re.compile(r"^\s*(\d+(?:[.,]\d+)?\s*%)\s*$")
_RE_LEVEL_MARKER_ONLY = re.compile(r"^\s*\d+(?:[.,]\d+)?\s*%?\s*$")
_RE_GENERIC_CM = re.compile(r"^(?:contromisura intrigo|opzione|pulsante)\s+\d+$", re.IGNORECASE)
_RE_EMPTY_SLOT_AGG = re.compile(r"^Slot vuoto,\s*(.+?),\s*([+-]?\d+)\s*$", re.IGNORECASE)
_RE_PREP_ADVANTAGES = re.compile(r"^(.+?),\s*(\d+)\s*$")
_RE_AGENTS_RATIO = re.compile(r"(\d+\s+su\s+\d+)", re.IGNORECASE)
_RE_AUTO_ASSIGN_HINTS: tuple[str, ...] = (
    "invita automaticamente",
    "assegna automaticamente",
    "auto_assign",
    "auto-assign",
    "auto assign",
)


def _is_inside_scheme_scope(lp: str) -> bool:
    if any(m in lp for m in _OWN_SCHEME_MARKERS):
        return True
    if "/known_schemes_grid/" in lp or "/discovered_schemes/" in lp or "/vbox_discovered_scheme_item" in lp:
        return True
    return False


def _is_countermeasure_node(lp: str, ln: str) -> bool:
    if "/scheme_countermeasure_icons/" in lp:
        return True
    if "/intrigue_window/" in lp and "_icons/" in lp and "scheme_modifier" not in ln:
        return True
    return False


def _is_auto_assign_node(w: WidgetNode, lp: str, ln: str) -> bool:
    if _is_inside_scheme_scope(lp) or _is_countermeasure_node(lp, ln):
        return False
    low_lbl = (w.label or "").lower()
    low_tt = (w.tooltip or "").lower()
    if any(h in ln or h in lp or h in low_lbl for h in _RE_AUTO_ASSIGN_HINTS):
        return True
    if w.kind == WidgetKind.TOGGLE and "secret" not in ln and "secret" not in lp and "show_all" not in ln:
        if any(h in low_tt for h in _RE_AUTO_ASSIGN_HINTS):
            return True
    return False


def _detect_active_tab(nodes: tuple[RawNode, ...]) -> str:
    for n in nodes:
        ln = (n.name or "").lower()
        if ln == "open_scheme_tab" and n.selected:
            return "schemes"
        if ln == "open_hooks_and_secrets_tab" and n.selected:
            return "hooks_and_secrets"
        if ln == "open_puppets_tab" and n.selected:
            return "puppets"
    has_schemes = False
    has_hooks = False
    has_puppets = False
    for n in nodes:
        lp = (n.path or "").lower()
        if _is_inside_scheme_scope(lp) or "/scheme_countermeasure_icons/" in lp:
            has_schemes = True
        if any(k in lp for k in ("/hooks_and_secrets/", "/my_hooks/", "/secrets_known_to_me/", "/hooks_on_me/", "/my_secrets/")):
            has_hooks = True
        if any(k in lp for k in ("/vbox_puppet_section/", "/scroll_puppet_decisions/")):
            has_puppets = True
    if has_schemes:
        return "schemes"
    if has_hooks:
        return "hooks_and_secrets"
    if has_puppets:
        return "puppets"
    return "schemes"


def _scheme_category_from_path(lp: str) -> str:
    for marker, label in _SCHEME_CATEGORY_MAP:
        if marker in lp:
            return label
    return ""


def _instance_key_from_path(lp: str, fallback_prefix: str, sort_y: float) -> str:
    cat = _scheme_category_from_path(lp) or fallback_prefix
    m = _RE_SCHEME_INSTANCE.search(lp)
    if m:
        return f"{cat}::{m.group(1).lower()}"
    return f"{cat}::{fallback_prefix}"


def _is_generic_cm_label(raw_label: str) -> bool:
    cleaned = _clean_text(raw_label)
    return not cleaned or bool(_RE_GENERIC_CM.match(cleaned))


def _is_real_target_name(lbl: str) -> bool:
    low = (lbl or "").strip().lower()
    if not low or low in ("ritratto personaggio", "ritratto", "pulsante"):
        return False
    return not low.startswith(("opzione ", "pulsante "))


def _clean_text(raw: str) -> str:
    return clean_jomini_text(raw or "").strip()


def _first_tooltip_line(tooltip: str) -> str:
    for ln in (tooltip or "").splitlines():
        txt = _clean_text(ln)
        if txt:
            return txt
    return ""


def _make_info_label(
    container_id: int,
    seed: int,
    zone_key: str,
    name: str,
    label: str,
    tooltip: str = "",
    *,
    group_key: str = "",
    group_label: str = "",
) -> WidgetNode:
    return WidgetNode(
        widget_id=container_id ^ seed,
        name=name,
        class_name="InfoLabel",
        kind=WidgetKind.LABEL,
        label=label,
        tooltip=tooltip,
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
        group_key=group_key,
        group_label=group_label,
    )


def _format_countermeasure_item(w: WidgetNode, idx: int, *, force_no_cm: bool = False) -> tuple[WidgetNode, bool, str]:
    lp = w.path.lower()
    ln = w.name.lower()
    raw_lbl = _clean_text(w.label)
    tt_line = _first_tooltip_line(w.tooltip)
    if force_no_cm or "no_countermeasure" in ln or "no_countermeasure" in lp:
        base_name = "Nessuna contromisura"
    elif raw_lbl and not raw_lbl.lower().startswith(("opzione ", "pulsante ")):
        base_name = raw_lbl
    elif tt_line:
        base_name = tt_line
    else:
        base_name = f"Contromisura intrigo {idx + 1}"
    low_tt = (w.tooltip or "").lower()
    is_active = bool(w.selected) or ("attiva" in low_tt and "non attiva" not in low_tt) or ("currently active" in low_tt)
    if is_active:
        state_txt = "Attiva"
    elif not w.enabled:
        state_txt = "Non disponibile"
    else:
        state_txt = "Disponibile"
    formatted = f"{base_name} ({state_txt})" if state_txt.lower() not in base_name.lower() else base_name
    return replace(w, label=formatted, zone_key="countermeasures"), is_active, base_name


def _extract_success_text(items: list[WidgetNode]) -> str:
    # Priority 1: explicit basic scheme success_chance label
    for w in items:
        ln = w.name.lower()
        lbl = _clean_text(w.label)
        if ln == "success_chance" and lbl:
            if "successo" not in lbl.lower() and "success" not in lbl.lower():
                return f"successo {lbl}"
            return lbl
    # Priority 2: progressbar value for advanced schemes (ignore discrete level marker texts like "0%", "25%")
    for w in items:
        lp = w.path.lower()
        ln = w.name.lower()
        if "scheme_success_progressbar" in ln or ("scheme_success_progressbar" in lp and w.progress_val is not None):
            if w.progress_val is not None and math.isfinite(w.progress_val) and w.progress_max > w.progress_min:
                pct = ((w.progress_val - w.progress_min) / (w.progress_max - w.progress_min)) * 100.0
                if math.isfinite(pct):
                    pct_clamped = max(0.0, min(100.0, pct))
                    return f"successo {int(round(pct_clamped))}%"
    # Priority 3: tooltip containing success percentage
    for w in items:
        tt = (w.tooltip or "")
        low_tt = tt.lower()
        if "success" in low_tt or "successo" in low_tt:
            m = _RE_PCT.search(tt)
            if m:
                return f"successo {m.group(1)}%"
    # Priority 3b: visible percentage labels inside composite scheme_success_progressbar (CK3 1.21.2+)
    bar_pcts: list[str] = []
    for w in items:
        if "/scheme_success_progressbar/" in w.path.lower():
            m = _RE_PCT_ONLY.match(_clean_text(w.label))
            if m:
                bar_pcts.append(m.group(1))
    if len(bar_pcts) == 1:
        return f"successo {bar_pcts[0]}"
    if len(bar_pcts) == 2:
        return f"successo {bar_pcts[0]} (max {bar_pcts[1]})"
    # Priority 4: non-marker label mentioning success
    for w in items:
        lbl = _clean_text(w.label)
        low_l = lbl.lower()
        if lbl and not _RE_LEVEL_MARKER_ONLY.match(lbl) and ("successo" in low_l or "success" in low_l):
            return lbl
    return ""


def _build_own_scheme_group(
    container_id: int,
    idx: int,
    cat: str,
    raw_items: list[WidgetNode],
    seen_ids: set[int],
) -> tuple[WidgetNode, tuple[WidgetNode, ...]]:
    gk = f"own_scheme_{idx}"
    # Determine title, target, success, secrecy, speed/frozen, breaches, flags
    title_lbl = ""
    target_name = ""
    target_opinion = ""
    secrecy_txt = ""
    progress_txt = ""
    frozen_txt = ""
    breaches_txt = ""
    agents_summary = ""
    agents_raw_lbl = ""
    exposed = False
    protected_cm = ""
    cancel_widget: WidgetNode | None = None
    prep_widgets: list[WidgetNode] = []
    agent_widgets: list[WidgetNode] = []
    modifier_widgets: list[WidgetNode] = []
    target_widget: WidgetNode | None = None
    other_widgets: list[WidgetNode] = []
    title_tooltip = ""

    sorted_items = sorted(raw_items, key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
    success_txt = _extract_success_text(sorted_items)

    for w in sorted_items:
        lp = w.path.lower()
        ln = w.name.lower()
        lbl = _clean_text(w.label)
        low_l = lbl.lower()
        low_tt = (w.tooltip or "").lower()

        if "icon_discovered_scheme" in lp or "exposed" in ln or "esposto" in low_tt:
            if "scheme_agent" not in lp and "owner_member_grid" not in lp:
                exposed = True

        if ln == "tutorial_highlight_character_view_opinion" or "/tutorial_highlight_portrait_opinion/" in lp:
            if lbl and not target_opinion:
                target_opinion = lbl
            continue

        if "scheme_target_portrait_and_countermeasure" in lp:
            lp_after_target = lp.split("scheme_target_portrait_and_countermeasure", 1)[-1]
            if (
                "tutorial_highlight_portrait_opinion" not in lp_after_target
                and w.kind not in (WidgetKind.PORTRAIT, WidgetKind.BUTTON_GROUP)
                and lbl
                and any(k in ln or k in lp_after_target or k in low_tt for k in ("protecting_target", "countermeasure_type", "scheme_countermeasure"))
            ):
                if not protected_cm:
                    protected_cm = lbl
                continue
            if w.kind == WidgetKind.PORTRAIT or w.class_name == "CGuiPortraitButton":
                if target_widget is None:
                    target_widget = w
                    if _is_real_target_name(lbl) and not target_name:
                        target_name = lbl
                continue
            if w.kind == WidgetKind.BUTTON_GROUP and not _is_real_target_name(lbl):
                continue

        if ln in ("cancel_button", "scheme_stop", "stop") or ("abbandona" in low_l and w.interactive and ln not in ("my_own_scheme_buttons", "open_scheme_prep")):
            if cancel_widget is None and w.interactive:
                cancel_widget = w
            continue

        if ln in ("open_scheme_prep", "open_push_for_advantages"):
            prep_widgets.append(w)
            continue

        if ln in ("my_own_scheme_buttons", "scheme_agents", "agents") or "/owner_member_grid/" in lp or "/my_own_scheme_members/" in lp:
            if ln == "my_own_scheme_buttons" and lbl and not agents_raw_lbl:
                agents_raw_lbl = lbl
                m_ag = _RE_AGENTS_RATIO.search(lbl)
                if m_ag:
                    agents_summary = f"{m_ag.group(1)} agenti"
            agent_widgets.append(w)
            continue

        if ln == "scheme_modifier_icon" or "/scheme_modifier_icon" in lp:
            modifier_widgets.append(w)
            continue

        if ln == "secrecy" or (not w.interactive and ("segretezza" in low_l or "secrecy" in low_l)):
            if not secrecy_txt and lbl:
                secrecy_txt = lbl
            continue

        if ln == "breaches" or (not w.interactive and ("brecc" in low_l or "breach" in low_l)):
            if not breaches_txt and lbl:
                breaches_txt = lbl
            continue

        if ln == "scheme_frozen" or (not w.interactive and ("in pausa" in low_l or "congelat" in low_l or "frozen" in low_l)):
            if not frozen_txt and lbl:
                frozen_txt = lbl
            continue

        if ln == "speed" or (not w.interactive and ("prossima fase" in low_l or "al completamento" in low_l or "phase" in low_l)):
            if not progress_txt and lbl:
                progress_txt = lbl
            continue

        # Skip pure numeric level markers inside scheme_success_progressbar
        if "scheme_success_progressbar" in lp and _RE_LEVEL_MARKER_ONLY.match(lbl):
            continue
        if ln == "success_chance":
            continue

        if "/my_own_scheme_header/" in lp and lbl and not title_lbl:
            title_lbl = lbl
            title_tooltip = w.tooltip or title_tooltip
            continue
        if w.interactive and lbl and not title_lbl and ln in ("scheme_item", "scheme_btn", "open", "my_own_scheme"):
            title_lbl = lbl
            title_tooltip = w.tooltip or title_tooltip
            other_widgets.append(w)
            continue
        if not w.interactive and lbl and not title_lbl and ln not in ("header_text", "title"):
            if not any(lbl.lower().startswith(p) for p in ("modificatori", "modifiers")):
                title_lbl = lbl
                title_tooltip = w.tooltip or title_tooltip
                continue
        if w.interactive:
            other_widgets.append(w)

    if not title_lbl:
        title_lbl = f"Complotto {idx + 1}"

    display_title = f"{cat}: {title_lbl}" if (cat and cat.lower() not in title_lbl.lower()) else title_lbl
    if target_name and target_name.lower() not in display_title.lower():
        display_title = f"{display_title} su {target_name}"

    summary_parts: list[str] = [display_title]
    if success_txt:
        summary_parts.append(success_txt)
    if secrecy_txt:
        summary_parts.append(secrecy_txt.split("(", 1)[0].strip() if "(" in secrecy_txt else secrecy_txt)
    if frozen_txt:
        summary_parts.append("Congelato")
    elif progress_txt:
        summary_parts.append(progress_txt)
    if agents_summary:
        summary_parts.append(agents_summary)
    if exposed:
        summary_parts.append("Esposto")
    if protected_cm:
        summary_parts.append("Protetto da contromisura")

    master_label = ", ".join(summary_parts)
    master_hint = "Control più Freccia Destra per dettagli, agenti e azioni."
    master_tip = f"{title_tooltip}\n{master_hint}".strip() if title_tooltip else master_hint

    # Master row is non-interactive summary when there is no primary button, or preserves primary open button if available.
    primary_w = next((w for w in other_widgets if w.interactive and w.name.lower() in ("scheme_item", "scheme_btn", "open")), None)
    if primary_w is not None:
        master = replace(
            primary_w,
            label=master_label,
            tooltip=master_tip,
            zone_key="schemes",
            group_key=gk,
            group_label=display_title,
        )
    else:
        master = _make_info_label(
            container_id,
            0x6100 + idx,
            "schemes",
            f"own_scheme_row_{idx}",
            master_label,
            master_tip,
            group_key=gk,
            group_label=display_title,
        )
    seen_ids.add(master.widget_id)

    # Build ordered detail items
    details: list[WidgetNode] = []
    ext_parts = [display_title]
    if success_txt:
        ext_parts.append(success_txt)
    if secrecy_txt:
        ext_parts.append(secrecy_txt)
    if breaches_txt:
        ext_parts.append(breaches_txt)
    if frozen_txt:
        ext_parts.append(frozen_txt)
    elif progress_txt:
        ext_parts.append(progress_txt)
    if agents_raw_lbl:
        ext_parts.append(f"Agenti: {agents_raw_lbl}" if "agenti" not in agents_raw_lbl.lower() else agents_raw_lbl)
    if target_opinion:
        ext_parts.append(f"Opinione bersaglio: {target_opinion}")
    if exposed:
        ext_parts.append("Stato: Esposto")
    if protected_cm:
        ext_parts.append(f"Contromisura bersaglio: {protected_cm}")
    details.append(
        _make_info_label(
            container_id,
            0x6200 + idx,
            "entity_focus",
            f"own_scheme_summary_{idx}",
            ". ".join(ext_parts),
            title_tooltip,
            group_key=gk,
            group_label=display_title,
        )
    )

    for w in prep_widgets:
        base_lbl = _clean_text(w.label)
        if w.name.lower() == "open_scheme_prep":
            m_prep = _RE_PREP_ADVANTAGES.match(base_lbl) if base_lbl else None
            if m_prep:
                new_lbl = f"{m_prep.group(1)} ({m_prep.group(2)} vantaggi)"
            else:
                new_lbl = f"Preparazione e opportunità: {base_lbl}" if base_lbl and "preparazione" not in base_lbl.lower() and "opportunità" not in base_lbl.lower() else (base_lbl or "Preparazione e opportunità")
        else:
            new_lbl = f"Spingi per vantaggi: {base_lbl}" if base_lbl and "vantaggi" not in base_lbl.lower() else (base_lbl or "Spingi per vantaggi")
        details.append(replace(w, label=new_lbl, zone_key="entity_focus", group_key=gk, group_label=display_title))

    for w in agent_widgets:
        base_lbl = _clean_text(w.label)
        ln_ag = w.name.lower()
        if ln_ag == "my_own_scheme_buttons":
            new_lbl = f"Agenti: {base_lbl}" if base_lbl and "agenti" not in base_lbl.lower() else (base_lbl or "Mostra o nascondi agenti")
        elif ln_ag == "empty_slot":
            m_slot = _RE_EMPTY_SLOT_AGG.match(base_lbl) if base_lbl else None
            if m_slot:
                new_lbl = f"Slot vuoto: {m_slot.group(1)}, contributo {m_slot.group(2)} (Invio per assegnare agente)"
            else:
                new_lbl = base_lbl or "Slot agente vuoto (Invio per assegnare agente)"
        else:
            new_lbl = base_lbl or "Slot agente"
        details.append(replace(w, label=new_lbl, zone_key="entity_focus", group_key=gk, group_label=display_title))

    for m_idx, w in enumerate(modifier_widgets):
        base_lbl = _clean_text(w.label)
        if not base_lbl or base_lbl.lower().startswith("modificatore complotto "):
            tt_line = _first_tooltip_line(w.tooltip)
            base_lbl = tt_line or f"Modificatore {m_idx + 1}"
        details.append(
            replace(
                w,
                label=f"Modificatore: {base_lbl}" if not base_lbl.lower().startswith("modificatore:") else base_lbl,
                zone_key="entity_focus",
                group_key=gk,
                group_label=display_title,
            )
        )

    if target_widget is not None:
        t_lbl = f"Apri bersaglio: {target_name}" if target_name else "Apri scheda bersaglio"
        details.append(replace(target_widget, label=t_lbl, zone_key="entity_focus", group_key=gk, group_label=display_title))

    for w in other_widgets:
        if primary_w is not None and w.widget_id == primary_w.widget_id:
            continue
        details.append(replace(w, zone_key="entity_focus", group_key=gk, group_label=display_title))

    if cancel_widget is not None:
        c_lbl = f"Abbandona complotto: {title_lbl}"
        details.append(replace(cancel_widget, label=c_lbl, zone_key="entity_focus", group_key=gk, group_label=display_title))

    return master, tuple(details)


def _build_discovered_scheme_group(
    container_id: int,
    idx: int,
    raw_items: list[WidgetNode],
) -> tuple[WidgetNode, tuple[WidgetNode, ...]]:
    gk = f"known_scheme_{idx}"
    sorted_items = sorted(raw_items, key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
    title_cand = next((_clean_text(w.label) for w in sorted_items if not w.interactive and _clean_text(w.label)), "")
    other_labels = [_clean_text(w.label) for w in sorted_items if _clean_text(w.label) and _clean_text(w.label) != title_cand]
    title_txt = title_cand or (other_labels[0] if other_labels else f"Complotto scoperto {idx + 1}")
    extra_pool = other_labels if title_cand else other_labels[1:]
    extra = ", ".join(extra_pool[:2])
    master_lbl = f"Scoperto: {title_txt}" + (f", {extra}" if extra else "")
    master_tip = "Control più Freccia Destra per dettagli e personaggi coinvolti."
    master = _make_info_label(
        container_id,
        0x6500 + idx,
        "discovered_schemes",
        f"known_scheme_row_{idx}",
        master_lbl,
        master_tip,
        group_key=gk,
        group_label=title_txt,
    )
    details = tuple(
        replace(w, zone_key="entity_focus", group_key=gk, group_label=title_txt)
        for w in sorted_items
    )
    return master, details


def _puppet_instance_key(lp: str, sort_y: float) -> str:
    m = _RE_PUPPET_INSTANCE.search(lp)
    if m:
        return f"puppet::{m.group(1).lower()}"
    return f"puppet_y_{int(max(0.0, sort_y) // 260)}"


def _build_puppet_entry_group(
    container_id: int,
    idx: int,
    raw_items: list[WidgetNode],
) -> tuple[WidgetNode, tuple[WidgetNode, ...]]:
    gk = f"puppet_entry_{idx}"
    sorted_items = sorted(raw_items, key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
    primary_w = next(
        (w for w in sorted_items if w.interactive and w.kind == WidgetKind.PORTRAIT),
        None,
    )
    if primary_w is None:
        primary_w = next(
            (w for w in sorted_items if w.interactive and w.name.lower() not in _WINDOW_CLOSE_NAMES and w.name.lower() != "cancel_button"),
            None,
        )

    title_parts: list[str] = []
    seen_low: set[str] = set()
    cancel_count = 0
    for w in sorted_items:
        ln = w.name.lower()
        if ln in _WINDOW_CLOSE_NAMES or ln == "cancel_button":
            cancel_count += 1
            continue
        lbl = _clean_text(w.label)
        if not lbl:
            continue
        low = lbl.lower()
        if low in seen_low or low in ("ritratto personaggio", "ritratto", "pulsante"):
            continue
        seen_low.add(low)
        title_parts.append(lbl)

    group_lbl = title_parts[0] if title_parts else f"Burattino {idx + 1}"
    master_bits: list[str] = list(title_parts[:3])
    if not master_bits:
        master_bits.append(group_lbl)
    if cancel_count > 0:
        master_bits.append("1 complotto attivo" if cancel_count == 1 else f"{cancel_count} complotti attivi")
    master_lbl = ", ".join(master_bits)
    hint_tip = "Control più Freccia Destra per dettagli e azioni del burattino."
    if primary_w is not None:
        base_tip = _clean_text(primary_w.tooltip)
        master_tip = f"{base_tip}. {hint_tip}" if (base_tip and hint_tip.lower() not in base_tip.lower()) else (base_tip or hint_tip)
        master = replace(
            primary_w,
            label=master_lbl,
            tooltip=master_tip,
            zone_key="puppets",
            group_key=gk,
            group_label=group_lbl,
        )
    else:
        master = _make_info_label(
            container_id,
            0x6800 + idx,
            "puppets",
            f"puppet_entry_row_{idx}",
            master_lbl,
            hint_tip,
            group_key=gk,
            group_label=group_lbl,
        )

    details: list[WidgetNode] = []
    title_low = group_lbl.lower()
    kept_title = False
    for w in sorted_items:
        ln = w.name.lower()
        lbl = _clean_text(w.label)
        if ln in _WINDOW_CLOSE_NAMES or ln == "cancel_button":
            c_lbl = lbl if (lbl and lbl.lower() not in ("chiudi", "annulla", "pulsante")) else "Annulla complotto del burattino"
            details.append(replace(w, label=c_lbl, zone_key="entity_focus", group_key=gk, group_label=group_lbl))
            continue
        if not w.interactive and lbl.lower() == title_low:
            if kept_title:
                continue
            kept_title = True
        if primary_w is not None and w.widget_id == primary_w.widget_id:
            det_lbl = lbl or f"Apri o seleziona {group_lbl}"
            details.append(replace(w, label=det_lbl, zone_key="entity_focus", group_key=gk, group_label=group_lbl))
            continue
        details.append(replace(w, zone_key="entity_focus", group_key=gk, group_label=group_lbl))

    return master, tuple(details)


def _format_hooks_secrets_zone(zkey: str, title: str, items: list[WidgetNode], empty_text: str, cid: int, seed: int) -> ScreenZone:
    if not items:
        return make_zone(zkey, title, [_make_info_label(cid, seed, zkey, f"{zkey}_empty", empty_text)])
    items.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
    return make_zone(zkey, title, items)


def classify_intrigue_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify CK3 intrigue_window (F7) with Master-Detail schemes, countermeasures, and contextual opening summary."""
    cid = container.container_id
    title = SCREEN_TITLES.get("intrigue_window") or label_by_name(raw_nodes, "header_text", "title") or "Intrigo"
    narratives = extract_narrative_texts(raw_nodes)
    active_tab = _detect_active_tab(enriched_nodes)

    tabs: list[WidgetNode] = []
    window_actions: list[WidgetNode] = []
    countermeasures_raw: list[WidgetNode] = []
    auto_assign_items: list[WidgetNode] = []
    own_scheme_buckets: dict[str, tuple[str, list[WidgetNode]]] = {}
    discovered_buckets: dict[str, list[WidgetNode]] = {}
    my_hooks: list[WidgetNode] = []
    secrets_known: list[WidgetNode] = []
    hooks_on_me: list[WidgetNode] = []
    my_secrets: list[WidgetNode] = []
    puppet_buckets: dict[str, list[WidgetNode]] = {}
    puppets_loose: list[WidgetNode] = []

    for n in enriched_nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        if ln in _TAB_NAMES or n.kind == WidgetKind.TAB:
            if is_primary_meaningful(n, True):
                tabs.append(replace(node_to_widget(n, "tabs"), zone_key="tabs"))
            continue

        # Window close button ONLY outside scheme/puppet scope (keep per-scheme and puppet-scheme cancel buttons!)
        in_puppet_scope = any(k in lp for k in ("/vbox_puppet_section/", "/scroll_puppet_decisions/"))
        if ln in _WINDOW_CLOSE_NAMES and not _is_inside_scheme_scope(lp) and not in_puppet_scope:
            if is_primary_meaningful(n, include_labels):
                window_actions.append(replace(node_to_widget(n, "window_actions"), zone_key="window_actions"))
            continue

        if ln == "cancel_button" and _is_inside_scheme_scope(lp):
            # Force inclusion of per-scheme cancel button even if include_labels is False.
            w = node_to_widget(n, "schemes")
            cat = _scheme_category_from_path(lp)
            ikey = _instance_key_from_path(lp, "own", w.sort_y)
            if "/known_schemes_grid/" in lp or "/discovered_schemes/" in lp:
                discovered_buckets.setdefault(ikey, []).append(w)
            else:
                own_scheme_buckets.setdefault(ikey, (cat, []))[1].append(w)
            continue

        # Always keep scheme telemetry labels (success, secrecy, speed, frozen, breaches, header, opinion) for Master-Detail extraction.
        keep_for_scheme_data = (
            _is_inside_scheme_scope(lp)
            and (
                ln in ("success_chance", "secrecy", "speed", "scheme_frozen", "breaches", "scheme_success_progressbar", "scheme_modifier_icon", "open_scheme_prep", "open_push_for_advantages", "my_own_scheme_buttons", "tutorial_highlight_character_view_opinion")
                or "/my_own_scheme_header/" in lp
                or "/scheme_success_progressbar/" in lp
                or "/scheme_target_portrait_and_countermeasure/" in lp
            )
            and (n.interactive or bool(_clean_text(n.label)) or n.progress_val is not None)
        )

        if not keep_for_scheme_data and not is_primary_meaningful(n, include_labels):
            continue

        w = node_to_widget(n, "schemes")
        if _is_countermeasure_node(lp, ln):
            if w.interactive:
                countermeasures_raw.append(w)
            continue

        if _is_auto_assign_node(w, lp, ln):
            auto_assign_items.append(replace(w, zone_key="countermeasures"))
            continue

        if "/known_schemes_grid/" in lp or "/discovered_schemes/" in lp or "/vbox_discovered_scheme_item" in lp:
            if not w.interactive and _clean_text(w.label).lower() in ("non hai scoperto ancora nessun complotto", "complotti scoperti", "complotti segreti scoperti"):
                continue
            ikey = _instance_key_from_path(lp, "known", w.sort_y)
            discovered_buckets.setdefault(ikey, []).append(w)
            continue

        if any(k in lp for k in ("/my_hooks/",)):
            if not w.interactive and "non hai ganci" in _clean_text(w.label).lower():
                continue
            my_hooks.append(replace(w, zone_key="my_hooks"))
            continue
        if any(k in lp for k in ("/secrets_known_to_me/",)):
            secrets_known.append(replace(w, zone_key="secrets_known_to_me"))
            continue
        if any(k in lp for k in ("/hooks_on_me/",)):
            hooks_on_me.append(replace(w, zone_key="hooks_on_me"))
            continue
        if any(k in lp for k in ("/my_secrets/",)):
            if not w.interactive and "non hai dei segreti" in _clean_text(w.label).lower():
                continue
            my_secrets.append(replace(w, zone_key="my_secrets"))
            continue
        if any(k in lp for k in ("/vbox_puppet_section/", "/scroll_puppet_decisions/")):
            pkey = _puppet_instance_key(lp, w.sort_y)
            puppet_buckets.setdefault(pkey, []).append(replace(w, zone_key="puppets"))
            continue

        if _is_inside_scheme_scope(lp):
            if not w.interactive and not _RE_SCHEME_INSTANCE.search(lp):
                continue
            low_l = _clean_text(w.label).lower()
            if not w.interactive and (
                "nessun complotto" in low_l
                or low_l in ("complotti ostili", "complotti personali", "complotti politici", "complotti commerciali", "contratti")
            ):
                continue
            cat = _scheme_category_from_path(lp)
            ikey = _instance_key_from_path(lp, "own", w.sort_y)
            if ikey not in own_scheme_buckets:
                own_scheme_buckets[ikey] = (cat, [w])
            else:
                prev_cat, bucket = own_scheme_buckets[ikey]
                own_scheme_buckets[ikey] = (prev_cat or cat, bucket)
                bucket.append(w)
            continue

        # Secondary fallback routing for synthetic/unpathed hooks or puppets nodes
        if any(k in ln for k in ("blackmail", "expose", "secret")):
            secrets_known.append(replace(w, zone_key="secrets_known_to_me"))
        elif "hook" in ln:
            my_hooks.append(replace(w, zone_key="my_hooks"))
        elif "puppet" in ln:
            puppets_loose.append(replace(w, zone_key="puppets"))

    # Build zones strictly starting with Zona 1: tabs
    zones: list[ScreenZone] = []
    entity_details: list[tuple[str, tuple[WidgetNode, ...]]] = []

    if tabs:
        tabs.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
        zones.append(make_zone("tabs", "Schede Intrigo", tabs))

    active_cm_name = ""
    if active_tab == "schemes" or countermeasures_raw or auto_assign_items or own_scheme_buckets or discovered_buckets:
        cm_items: list[WidgetNode] = []
        sorted_cms = sorted(countermeasures_raw, key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
        has_real_cm = any(not _is_generic_cm_label(cw.label) for cw in sorted_cms)
        for idx, cw in enumerate(sorted_cms):
            force_no_cm = has_real_cm and _is_generic_cm_label(cw.label)
            formatted, is_active, base_name = _format_countermeasure_item(cw, idx, force_no_cm=force_no_cm)
            cm_items.append(formatted)
            if is_active and not active_cm_name:
                active_cm_name = base_name
        for aw in auto_assign_items:
            cm_items.append(aw)

        own_masters: list[WidgetNode] = []
        seen_ids: set[int] = set()
        cat_counts: dict[str, int] = {}
        ordered_own = sorted(
            own_scheme_buckets.values(),
            key=lambda pair: min((w.sort_y for w in pair[1]), default=0.0),
        )
        for idx, (cat, bucket) in enumerate(ordered_own):
            if not any(w.interactive or _clean_text(w.label) for w in bucket):
                continue
            master, det = _build_own_scheme_group(cid, idx, cat, bucket, seen_ids)
            own_masters.append(master)
            entity_details.append((master.group_key, det))
            ckey = cat.lower() if cat else "attivi"
            cat_counts[ckey] = cat_counts.get(ckey, 0) + 1

        if not own_masters:
            own_masters.append(
                _make_info_label(cid, 0x6001, "schemes", "no_own_schemes_info", "Nessun complotto attivo")
            )
        zones.append(make_zone("schemes", "I Tuoi Complotti", own_masters))

        disc_masters: list[WidgetNode] = []
        ordered_disc = sorted(
            discovered_buckets.values(),
            key=lambda bucket: min((w.sort_y for w in bucket), default=0.0),
        )
        for idx, bucket in enumerate(ordered_disc):
            if not any(w.interactive or _clean_text(w.label) for w in bucket):
                continue
            master, det = _build_discovered_scheme_group(cid, idx, bucket)
            disc_masters.append(master)
            entity_details.append((master.group_key, det))

        if not disc_masters:
            disc_masters.append(
                _make_info_label(cid, 0x6002, "discovered_schemes", "no_discovered_schemes_info", "Nessun complotto scoperto")
            )
        zones.append(make_zone("discovered_schemes", "Complotti Scoperti", disc_masters))

        if cm_items:
            zones.append(make_zone("countermeasures", "Contromisure e Automazione", cm_items))

    if active_tab == "hooks_and_secrets" or my_hooks or secrets_known or hooks_on_me or my_secrets:
        if active_tab == "hooks_and_secrets" or my_hooks:
            zones.append(_format_hooks_secrets_zone("my_hooks", "I Tuoi Ganci", my_hooks, "Nessun gancio posseduto", cid, 0x6701))
        if active_tab == "hooks_and_secrets" or secrets_known:
            zones.append(_format_hooks_secrets_zone("secrets_known_to_me", "Segreti Conosciuti", secrets_known, "Nessun segreto conosciuto", cid, 0x6702))
        if active_tab == "hooks_and_secrets" or hooks_on_me:
            zones.append(_format_hooks_secrets_zone("hooks_on_me", "Ganci su di Te", hooks_on_me, "Nessun gancio su di te", cid, 0x6703))
        if active_tab == "hooks_and_secrets" or my_secrets:
            zones.append(_format_hooks_secrets_zone("my_secrets", "I Tuoi Segreti", my_secrets, "Nessun segreto tuo", cid, 0x6704))

    puppet_count = 0
    if active_tab == "puppets" or puppet_buckets or puppets_loose:
        puppet_items: list[WidgetNode] = []
        ordered_puppets = sorted(
            puppet_buckets.values(),
            key=lambda bucket: min((w.sort_y for w in bucket), default=0.0),
        )
        for idx, bucket in enumerate(ordered_puppets):
            if not any(w.interactive or _clean_text(w.label) for w in bucket):
                continue
            p_master, p_det = _build_puppet_entry_group(cid, idx, bucket)
            puppet_items.append(p_master)
            entity_details.append((p_master.group_key, p_det))
        if puppets_loose:
            puppets_loose.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
            puppet_items.extend(puppets_loose)
        puppet_count = len(puppet_items)
        if puppet_items:
            zones.append(make_zone("puppets", "Burattini", puppet_items))
        else:
            zones.append(make_zone("puppets", "Burattini", [_make_info_label(cid, 0x6705, "puppets", "no_puppets_info", "Nessun burattino attivo")]))

    if window_actions:
        window_actions.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, window_actions))

    # Contextual opening / tab-switch summary
    if active_tab == "schemes":
        own_cnt = sum(1 for z in zones if z.key == "schemes" for w in z.items if w.name != "no_own_schemes_info")
        disc_cnt = sum(1 for z in zones if z.key == "discovered_schemes" for w in z.items if w.name != "no_discovered_schemes_info")
        if own_cnt == 0:
            own_part = "nessun complotto attivo"
        else:
            ordered_cats = ("ostile", "personale", "politico", "contratto", "commerciale", "attivi")
            cat_parts: list[str] = []
            for ck in ordered_cats:
                cnt = cat_counts.get(ck, 0)
                if cnt <= 0:
                    continue
                if ck == "ostile":
                    cat_parts.append(f"{cnt} ostile" if cnt == 1 else f"{cnt} ostili")
                elif ck == "personale":
                    cat_parts.append(f"{cnt} personale" if cnt == 1 else f"{cnt} personali")
                elif ck == "politico":
                    cat_parts.append(f"{cnt} politico" if cnt == 1 else f"{cnt} politici")
                elif ck == "contratto":
                    cat_parts.append(f"{cnt} a contratto")
                elif ck == "commerciale":
                    cat_parts.append(f"{cnt} commerciale" if cnt == 1 else f"{cnt} commerciali")
                else:
                    cat_parts.append(f"{cnt} attivo" if cnt == 1 else f"{cnt} attivi")
            own_part = ", ".join(cat_parts)
        disc_part = "1 scoperto" if disc_cnt == 1 else f"{disc_cnt} scoperti"
        cm_part = active_cm_name if active_cm_name else "Nessuna"
        summary_text = f"Complotti: {own_part}, {disc_part}. Contromisura: {cm_part}."
    elif active_tab == "hooks_and_secrets":
        summary_text = (
            f"Ganci e Segreti: {len(my_hooks)} ganci tuoi, {len(secrets_known)} segreti conosciuti, "
            f"{len(hooks_on_me)} ganci su di te, {len(my_secrets)} segreti tuoi."
        )
    else:
        if puppet_count == 0:
            summary_text = "Burattini: nessun burattino attivo."
        elif puppet_count == 1:
            summary_text = "Burattini: 1 burattino."
        else:
            summary_text = f"Burattini: {puppet_count} burattini."

    return ScreenDialog(
        dialog_id=cid,
        screen_key="intrigue_window",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
        entity_details=tuple(entity_details),
    )
