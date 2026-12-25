# -*- coding: UTF-8 -*-
"""Dedicated pure-Python multi-zone classifiers for R7 secondary Faith and Culture windows."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_TABS,
    ROW_SORT_TOL_STANDARD_PX,
    make_zone,
    map_shortcuts,
    node_to_widget,
    reading_order_key,
    sort_by_reading_order,
)
from .models import RawContainer, RawNode, ScreenDialog, ScreenZone, WidgetKind, WidgetNode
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


_RE_TENET_SNAKE_TOKEN = re.compile(r"(?:,\s*|\s+)[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?=\s)")
_RE_ORPHAN_COMMA_WORD = re.compile(r"(?:^|\s),([A-Za-zÀ-ÖØ-öø-ÿ])")
_RE_SPACE_BEFORE_COLON = re.compile(r"\s+:")
_RE_SIGNED_INT_ONLY = re.compile(r"^[+-]?\d+$")
_RE_SLOTS_RATIO = re.compile(r"^\(?\s*(\d+)\s*/\s*(\d+)\s*\)?$")
_SINOMETER_TICKS: frozenset[str] = frozenset({"-95", "-65", "-30", "0", "30", "65", "95"})
_PB_CLOSE_NAMES: frozenset[str] = frozenset({"button_close", "close_button", "button_back", "back_button"})


def _clean_tenet_effect_text(raw: str) -> str:
    txt = clean_jomini_text(raw or "")
    txt = txt.lstrip("•-* \t")
    if not txt:
        return ""
    txt = _RE_TENET_SNAKE_TOKEN.sub(" ", txt)
    txt = _RE_ORPHAN_COMMA_WORD.sub(r" \1", txt)
    txt = _RE_SPACE_BEFORE_COLON.sub(":", txt)
    return " ".join(txt.split()).strip(" ,")


def _split_tenet_effects(raw: str) -> list[str]:
    if not raw:
        return []
    chunks = raw.split("•") if "•" in raw else raw.replace("\r\n", "\n").splitlines()
    out: list[str] = []
    seen: set[str] = set()
    for ch in chunks:
        cleaned = _clean_tenet_effect_text(ch)
        if not cleaned:
            continue
        low = cleaned.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(cleaned)
    return out


def _is_sinometer_tick(n: RawNode) -> bool:
    if n.interactive or n.kind != WidgetKind.LABEL:
        return False
    if "/spiritual_fulfillment_tutorial_uses_this/" not in (n.path or "").lower():
        return False
    return clean_jomini_text(n.label).strip() in _SINOMETER_TICKS


def _make_pb_info(
    container_id: int,
    seed: int,
    zone_key: str,
    name: str,
    label: str,
    *,
    tooltip: str = "",
    group_key: str = "",
    group_label: str = "",
    ref_node: RawNode | None = None,
) -> WidgetNode:
    if ref_node is not None:
        return WidgetNode(
            widget_id=container_id ^ seed,
            name=name,
            class_name="InfoLabel",
            kind=WidgetKind.LABEL,
            label=label,
            tooltip=tooltip or clean_jomini_text(ref_node.static_tooltip),
            enabled=True,
            visible=True,
            interactive=False,
            client_point=ref_node.client_point,
            width=ref_node.width,
            height=ref_node.height,
            zone_key=zone_key,
            path=ref_node.path,
            scrollable=ref_node.scrollable,
            sort_y=ref_node.sort_y,
            sort_x=ref_node.sort_x,
            has_tooltip=ref_node.has_tooltip,
            scroll_area=ref_node.scroll_area,
            group_key=group_key,
            group_label=group_label,
        )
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


def _extract_personal_beliefs_header_and_fulfillment(raw_nodes: tuple[RawNode, ...]) -> dict[str, str]:
    meta: dict[str, str] = {}
    ordered = sorted(raw_nodes, key=lambda n: (n.sort_y, n.sort_x))
    for n in ordered:
        if n.interactive or n.kind != WidgetKind.LABEL or _is_sinometer_tick(n):
            continue
        lp = (n.path or "").lower()
        if "/personal_beliefs_right_side_tutorial_uses_this/" in lp:
            continue
        if "/personal_tenets_tutorial_uses_this/" in lp:
            continue
        if (n.name or "").lower() == "header_text":
            continue
        txt = clean_jomini_text(n.label).strip()
        if not txt:
            continue
        low = txt.lower()
        if low in (
            "ordina per:",
            "sort by:",
            "credenze personali",
            "convinzioni personali",
            "i tuoi principi personali",
            "your personal tenets",
        ):
            continue
        if "/spiritual_fulfillment_tutorial_uses_this/" in lp:
            if "fulfillment_val" not in meta and (":" in txt or any(ch.isdigit() for ch in txt)):
                meta["fulfillment_val"] = txt
            elif "fulfillment_lvl" not in meta:
                meta["fulfillment_lvl"] = txt
            continue
        m_ratio = _RE_SLOTS_RATIO.match(txt)
        if m_ratio:
            meta["slots_used"] = m_ratio.group(1)
            meta["slots_max"] = m_ratio.group(2)
            meta["slots_text"] = f"Principi Personali: {m_ratio.group(1)} su {m_ratio.group(2)}"
            continue
        if "rite_line" not in meta:
            meta["rite_line"] = txt
        elif "faith_line" not in meta and txt.lower() != meta["rite_line"].lower():
            meta["faith_line"] = txt
    return meta


def _parse_adopted_tenet_slots(
    container_id: int,
    raw_nodes: tuple[RawNode, ...],
    refined_nodes: tuple[RawNode, ...],
) -> tuple[list[WidgetNode], list[tuple[str, tuple[WidgetNode, ...]]], int]:
    raw_lbl_by_id: dict[int, str] = {
        n.widget_id: clean_jomini_text(n.label).strip() for n in raw_nodes
    }
    slot_raw_labels = sorted(
        (
            n for n in raw_nodes
            if not n.interactive
            and n.kind == WidgetKind.LABEL
            and "/personal_tenets_tutorial_uses_this/" in (n.path or "").lower()
            and clean_jomini_text(n.label).strip()
        ),
        key=lambda n: (n.sort_y, n.sort_x),
    )
    slot_btns = sorted(
        (
            n for n in refined_nodes
            if n.interactive
            and "/personal_tenets_tutorial_uses_this/" in (n.path or "").lower()
        ),
        key=lambda n: (n.sort_y, n.sort_x),
    )

    items: list[WidgetNode] = []
    details: list[tuple[str, tuple[WidgetNode, ...]]] = []
    empty_slot_count = 0
    used_btn_ids: set[int] = set()

    # Empty slot adopt buttons
    for b in slot_btns:
        b_lbl = clean_jomini_text(b.label).strip()
        low = b_lbl.lower()
        if ("adotta" in low or "adopt" in low) and not is_synthetic_placeholder(b_lbl):
            items.append(replace(node_to_widget(b, "my_beliefs"), zone_key="my_beliefs"))
            used_btn_ids.add(b.widget_id)
            empty_slot_count += 1

    # Group occupied slot cards from labels (title + optional effects block)
    cards: list[dict[str, object]] = []
    for n in slot_raw_labels:
        txt = clean_jomini_text(n.label).strip()
        if not txt or _RE_SIGNED_INT_ONLY.match(txt):
            continue
        is_eff = "•" in n.label or (
            bool(cards)
            and not cards[-1]["effects_raw"]
            and abs(n.sort_y - (float(cards[-1]["top"]) + float(cards[-1]["title_h"]))) <= 45.0
        )
        if is_eff and cards:
            cards[-1]["effects_raw"] = n.label
            cards[-1]["bottom"] = max(float(cards[-1]["bottom"]), n.sort_y + max(n.height, 40.0))
        else:
            cards.append(
                {
                    "title": txt,
                    "title_node": n,
                    "top": n.sort_y,
                    "title_h": max(n.height, 36.0),
                    "bottom": n.sort_y + max(n.height, 60.0),
                    "effects_raw": "",
                }
            )

    for idx, card in enumerate(cards):
        t_name = str(card["title"])
        c_top = float(card["top"])
        c_bot = float(card["bottom"])
        effects = _split_tenet_effects(str(card["effects_raw"]))
        gk = f"adopted_tenet_{idx}"
        nearby_btns = [
            b for b in slot_btns
            if b.widget_id not in used_btn_ids
            and (c_top - 40.0) <= b.sort_y <= (c_bot + 40.0)
        ]
        nearby_btns.sort(key=lambda b: b.sort_y)
        remove_w: WidgetNode | None = None
        swap_w: WidgetNode | None = None
        for b_pos, b in enumerate(nearby_btns):
            bn = (b.name or "").lower()
            bt = (b.static_tooltip or "").lower()
            bl = clean_jomini_text(b.label).lower()
            raw_bl = raw_lbl_by_id.get(b.widget_id, "")
            is_anon = not raw_bl or not bl or is_synthetic_placeholder(clean_jomini_text(b.label))
            if (
                "cancel" in bn
                or "remove" in bn
                or "reject" in bn
                or "rimuovi" in bt
                or "rifiuta" in bt
                or "reject" in bt
                or "remove" in bt
                or (b_pos == 0 and is_anon)
            ) and remove_w is None:
                remove_w = replace(node_to_widget(b, "my_beliefs", f"Rimuovi principio: {t_name}"), zone_key="my_beliefs", group_key=gk, group_label=t_name)
                used_btn_ids.add(b.widget_id)
            elif (
                "change" in bn
                or "swap" in bn
                or "scambi" in bt
                or "sostitu" in bt
                or "swap" in bt
                or "stop selecting" in bt
                or "annulla" in bt
                or is_anon
            ) and swap_w is None:
                is_cancel_swap = "stop selecting" in bt or "annulla" in bt
                sw_lbl = f"Annulla scambio: {t_name}" if is_cancel_swap else f"Scambia principio: {t_name}"
                swap_w = replace(node_to_widget(b, "my_beliefs", sw_lbl), zone_key="my_beliefs", group_key=gk, group_label=t_name)
                used_btn_ids.add(b.widget_id)

        eff_cnt = len(effects)
        eff_part = ""
        if eff_cnt == 1:
            eff_part = ", 1 effetto"
        elif eff_cnt > 1:
            eff_part = f", {eff_cnt} effetti"
        master_lbl = f"Adottato: {t_name}{eff_part}"
        if eff_cnt > 0:
            master_lbl += ". Control più Freccia Destra per leggere gli effetti"
        master = _make_pb_info(
            container_id,
            0x7000 + idx,
            "my_beliefs",
            f"adopted_tenet_row_{idx}",
            master_lbl,
            group_key=gk,
            group_label=t_name,
            ref_node=card["title_node"],  # type: ignore[arg-type]
        )
        items.append(master)
        det_items: list[WidgetNode] = []
        if remove_w is not None:
            items.append(remove_w)
            det_items.append(replace(remove_w, zone_key="entity_focus"))
        if swap_w is not None:
            items.append(swap_w)
            det_items.append(replace(swap_w, zone_key="entity_focus"))
        for e_idx, eff in enumerate(effects):
            det_items.append(
                _make_pb_info(
                    container_id,
                    0x7080 + (idx * 32) + e_idx,
                    "entity_focus",
                    f"adopted_effect_{idx}_{e_idx}",
                    eff,
                    group_key=gk,
                    group_label=t_name,
                )
            )
        if det_items:
            details.append((gk, tuple(det_items)))

    # Fallback for minimal synthetic test buttons (e.g., R7 slot_1 "Ascetismo")
    for b in slot_btns:
        if b.widget_id not in used_btn_ids:
            b_lbl = clean_jomini_text(b.label).strip()
            if b_lbl and not is_synthetic_placeholder(b_lbl):
                items.append(replace(node_to_widget(b, "my_beliefs"), zone_key="my_beliefs"))

    return items, details, empty_slot_count


def _detect_picking_mode(
    raw_nodes: tuple[RawNode, ...],
    refined_nodes: tuple[RawNode, ...],
    tabs: list[WidgetNode],
) -> tuple[str, str, WidgetNode | None]:
    header_text = ""
    cancel_btn: WidgetNode | None = None
    has_sibling_pick_btns = False

    for n in raw_nodes:
        lp = (n.path or "").lower()
        if "/personal_beliefs_right_side_tutorial_uses_this/" not in lp:
            continue
        if "/cpdxguiscrollarea/" in lp or "/sort_options/" in lp or "/tabs/" in lp:
            continue
        if not n.interactive and n.kind == WidgetKind.LABEL:
            txt = clean_jomini_text(n.label).strip()
            low = txt.lower()
            if not txt or low in ("ordina per:", "sort by:"):
                continue
            if not header_text:
                header_text = txt

    for n in refined_nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        if "/personal_beliefs_right_side_tutorial_uses_this/" not in lp or not n.interactive:
            continue
        if "/tabs/" in lp or "/sort_options/" in lp or ln == "sort_order":
            continue
        if "/cpdxguiscrollarea/" in lp:
            lbl = clean_jomini_text(n.label).strip()
            if (not lbl or is_synthetic_placeholder(lbl)) and lp.endswith("/cpdxguiwidget/cpdxguipushbutton"):
                has_sibling_pick_btns = True
            elif not lbl or is_synthetic_placeholder(lbl):
                has_sibling_pick_btns = True
        else:
            if cancel_btn is None and (
                "cancel" in ln
                or "annulla" in (n.static_tooltip or "").lower()
                or "stop selecting" in (n.static_tooltip or "").lower()
            ):
                cancel_btn = replace(node_to_widget(n, "pick_tenets", "Annulla selezione"), zone_key="pick_tenets")

    low_h = header_text.lower()
    in_pick = (not tabs and (has_sibling_pick_btns or cancel_btn is not None)) or any(
        k in low_h for k in ("scegli un principio", "choose a personal tenet", "sostituire", "to replace")
    )
    if not in_pick:
        return "", "", None
    mode = "swap" if any(k in low_h for k in ("sostitu", "scambi", "replace", "swap")) else "add"
    return mode, header_text, cancel_btn


def _parse_browse_tenet_cards(
    container_id: int,
    raw_nodes: tuple[RawNode, ...],
    refined_nodes: tuple[RawNode, ...],
    picking_mode: str,
) -> tuple[list[WidgetNode], list[tuple[str, tuple[WidgetNode, ...]]], int]:
    foldout_btns: list[RawNode] = []
    pick_btns: list[RawNode] = []
    labels: list[RawNode] = []

    for n in raw_nodes:
        lp = (n.path or "").lower()
        if "/personal_beliefs_right_side_tutorial_uses_this/" not in lp:
            continue
        if "/cpdxguiscrollarea/" not in lp or "/sort_options/" in lp or "/tabs/" in lp:
            continue
        if not n.interactive and n.kind == WidgetKind.LABEL:
            if clean_jomini_text(n.label).strip():
                labels.append(n)

    for n in refined_nodes:
        lp = (n.path or "").lower()
        if "/personal_beliefs_right_side_tutorial_uses_this/" not in lp or not n.interactive:
            continue
        if "/cpdxguiscrollarea/" not in lp or "/sort_options/" in lp or "/tabs/" in lp:
            continue
        lbl = clean_jomini_text(n.label).strip()
        is_sibling_pick = lp.endswith("/cpdxguiwidget/cpdxguipushbutton") or not lbl or is_synthetic_placeholder(lbl)
        if is_sibling_pick:
            pick_btns.append(n)
        else:
            foldout_btns.append(n)

    labels.sort(key=lambda n: (n.sort_y, n.sort_x))
    foldout_btns.sort(key=lambda n: (n.sort_y, n.sort_x))
    pick_btns.sort(key=lambda n: (n.sort_y, n.sort_x))

    cards: list[dict[str, object]] = []
    for n in labels:
        txt = clean_jomini_text(n.label).strip()
        if not txt:
            continue
        lp = (n.path or "").lower()
        cur = cards[-1] if cards else None
        is_banner_val = (
            cur is not None
            and (
                lp.endswith("/cpdxguiwidget/cpdxguitextbox")
                or (_RE_SIGNED_INT_ONLY.match(txt) and (n.sort_x < float(cur["title_x"]) or n.width <= 120.0))
            )
            and float(cur["top"]) - 40.0 <= n.sort_y <= float(cur["bottom"]) + 80.0
        )
        if is_banner_val and cur is not None:
            if _RE_SIGNED_INT_ONLY.match(txt):
                cur["fulfillment_val"] = txt
            continue

        is_effects = (
            cur is not None
            and not cur["effects_raw"]
            and (
                "•" in n.label
                or (
                    abs(n.sort_x - float(cur["title_x"])) <= 25.0
                    and abs(n.sort_y - (float(cur["top"]) + float(cur["title_h"]))) <= 25.0
                )
            )
        )
        if is_effects and cur is not None:
            cur["effects_raw"] = n.label
            cur["bottom"] = max(float(cur["bottom"]), n.sort_y + max(n.height, 40.0))
            continue

        cards.append(
            {
                "title": txt,
                "title_node": n,
                "title_x": n.sort_x,
                "top": n.sort_y,
                "title_h": max(n.height, 40.0),
                "bottom": n.sort_y + max(n.height, 60.0),
                "effects_raw": "",
                "fulfillment_val": "",
            }
        )

    used_pick_ids: set[int] = set()
    zone_k = "pick_tenets" if picking_mode else "browse_tenets"
    combined_entries: list[tuple[float, WidgetNode]] = []
    details: list[tuple[str, tuple[WidgetNode, ...]]] = []

    for fb in foldout_btns:
        combined_entries.append((fb.sort_y, replace(node_to_widget(fb, zone_k), scrollable=True)))

    for idx, card in enumerate(cards):
        c_top = float(card["top"])
        c_bot = float(card["bottom"])
        c_mid = (c_top + c_bot) * 0.5
        t_name = str(card["title"])
        f_val = str(card["fulfillment_val"])
        effects = _split_tenet_effects(str(card["effects_raw"]))
        eff_cnt = len(effects)
        eff_str = "1 effetto" if eff_cnt == 1 else (f"{eff_cnt} effetti" if eff_cnt > 1 else "")

        matched_btn: RawNode | None = None
        if picking_mode and pick_btns:
            best_score = -1.0
            for pb in pick_btns:
                if pb.widget_id in used_pick_ids:
                    continue
                pb_top = pb.sort_y - 30.0
                pb_bot = pb.sort_y + max(pb.height, 60.0) + 30.0
                overlap = min(c_bot, pb_bot) - max(c_top, pb_top)
                if overlap > best_score:
                    best_score = overlap
                    matched_btn = pb
            if matched_btn is None:
                cands = [pb for pb in pick_btns if pb.widget_id not in used_pick_ids]
                if cands:
                    matched_btn = min(cands, key=lambda pb: abs((pb.sort_y + pb.height * 0.5) - c_mid))
            if matched_btn is not None:
                used_pick_ids.add(matched_btn.widget_id)

        parts = [t_name]
        if f_val != "":
            parts.append(f"Appagamento {f_val}")
        if eff_str:
            parts.append(eff_str)
        gk = f"personal_tenet_{idx}"

        if picking_mode and matched_btn is not None:
            master = replace(
                node_to_widget(matched_btn, zone_k, ", ".join(parts)),
                scrollable=True,
                group_key=gk,
                group_label=t_name,
            )
            act_lbl = f"Scambia con {t_name}" if picking_mode == "swap" else f"Adotta {t_name}"
            det_items: list[WidgetNode] = [replace(master, label=act_lbl, zone_key="entity_focus")]
        else:
            master_lbl = ", ".join(parts)
            if eff_cnt > 0:
                master_lbl += ". Control più Freccia Destra per leggere gli effetti"
            master = _make_pb_info(
                container_id,
                0x7100 + idx,
                zone_k,
                f"personal_tenet_row_{idx}",
                master_lbl,
                group_key=gk,
                group_label=t_name,
                ref_node=card["title_node"],  # type: ignore[arg-type]
            )
            master = replace(master, scrollable=True)
            det_items = []

        if f_val != "":
            det_items.append(
                _make_pb_info(
                    container_id,
                    0x7200 + idx,
                    "entity_focus",
                    f"personal_tenet_fulfill_{idx}",
                    f"{t_name}, Appagamento Spirituale {f_val}",
                    group_key=gk,
                    group_label=t_name,
                )
            )
        for e_idx, eff in enumerate(effects):
            det_items.append(
                _make_pb_info(
                    container_id,
                    0x7300 + (idx * 64) + e_idx,
                    "entity_focus",
                    f"personal_tenet_eff_{idx}_{e_idx}",
                    eff,
                    group_key=gk,
                    group_label=t_name,
                )
            )
        if det_items:
            details.append((gk, tuple(det_items)))
        combined_entries.append((c_top, master))

    combined_entries.sort(key=lambda pair: pair[0])
    return [w for _, w in combined_entries], details, len(cards)


def _parse_rite_doctrines(
    container_id: int,
    raw_nodes: tuple[RawNode, ...],
    refined_nodes: tuple[RawNode, ...],
) -> list[WidgetNode]:
    out: list[WidgetNode] = []
    seen_lbls: set[str] = set()
    ordered_raw = sorted(raw_nodes, key=lambda n: (n.sort_y, n.sort_x))
    for idx, n in enumerate(ordered_raw):
        lp = (n.path or "").lower()
        if "/personal_beliefs_right_side_tutorial_uses_this/" not in lp:
            continue
        if "/tabs/" in lp or "/sort_options/" in lp or n.interactive:
            continue
        txt = clean_jomini_text(n.label).strip()
        if not txt or txt.lower() in seen_lbls:
            continue
        seen_lbls.add(txt.lower())
        out.append(
            _make_pb_info(
                container_id,
                0x7800 + idx,
                "rite_doctrines",
                f"rite_doctrine_{idx}",
                txt,
                ref_node=n,
            )
        )
    for n in refined_nodes:
        lp = (n.path or "").lower()
        if "/personal_beliefs_right_side_tutorial_uses_this/" not in lp or not n.interactive:
            continue
        if "/tabs/" in lp or "/sort_options/" in lp:
            continue
        lbl = clean_jomini_text(n.label).strip()
        if lbl and not is_synthetic_placeholder(lbl):
            out.append(replace(node_to_widget(n, "rite_doctrines"), scrollable=True))
    sort_by_reading_order(out, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    return out


def _classify_personal_beliefs_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    refined: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dedicated Master-Detail classifier for window_personal_beliefs (all modes)."""
    del include_labels  # Always surface principles, doctrines and fulfillment cleanly
    cid = container.container_id
    tabs: list[WidgetNode] = []
    sort_items: list[WidgetNode] = []
    window_actions: list[WidgetNode] = []

    for n in refined:
        if not n.interactive:
            continue
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        if n.kind == WidgetKind.TAB or "/tabs/" in lp:
            tabs.append(replace(node_to_widget(n, "tabs"), zone_key="tabs"))
        elif "/sort_options/" in lp or ln == "sort_order":
            sort_items.append(replace(node_to_widget(n, "search_and_filters"), zone_key="search_and_filters"))
        elif ln in _PB_CLOSE_NAMES:
            window_actions.append(replace(node_to_widget(n, "window_actions"), zone_key="window_actions"))

    tabs.sort(key=lambda w: reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX))
    sort_by_reading_order(sort_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    window_actions.sort(key=lambda w: w.sort_x)

    meta = _extract_personal_beliefs_header_and_fulfillment(raw_nodes)
    picking_mode, picking_header, cancel_picking_btn = _detect_picking_mode(raw_nodes, refined, tabs)
    adopted_items, adopted_details, empty_slot_cnt = _parse_adopted_tenet_slots(cid, raw_nodes, refined)

    is_doctrines_tab = not picking_mode and any(
        w.selected and ("dottrin" in w.label.lower() or "doctrin" in w.label.lower()) and "dogmi" not in w.label.lower()
        for w in tabs
    )

    if is_doctrines_tab:
        right_items = _parse_rite_doctrines(cid, raw_nodes, refined)
        right_details: list[tuple[str, tuple[WidgetNode, ...]]] = []
        tenet_count = 0
    else:
        right_items, right_details, tenet_count = _parse_browse_tenet_cards(cid, raw_nodes, refined, picking_mode)

    meta_parts = [
        meta[k]
        for k in ("rite_line", "faith_line", "slots_text", "fulfillment_val", "fulfillment_lvl")
        if k in meta
    ]
    my_beliefs_items: list[WidgetNode] = []
    if meta_parts:
        my_beliefs_items.append(
            _make_pb_info(
                cid,
                0x7050,
                "my_beliefs",
                "personal_beliefs_summary_card",
                f"Riepilogo: {', '.join(meta_parts)}",
            )
        )
    my_beliefs_items.extend(adopted_items)

    zones: list[ScreenZone] = []
    if picking_mode:
        title = "Scambia Principio Personale" if picking_mode == "swap" else "Scegli Principio Personale"
        pick_items: list[WidgetNode] = []
        guide_txt = picking_header or f"{title}: scegli un principio dall'elenco con Invio."
        pick_items.append(_make_pb_info(cid, 0x7060, "pick_tenets", "picking_header_card", guide_txt))
        if cancel_picking_btn is not None:
            pick_items.append(cancel_picking_btn)
        pick_items.extend(right_items)
        zones.append(make_zone("pick_tenets", title, pick_items))
        if sort_items:
            zones.append(make_zone("search_and_filters", "Ordinamento", sort_items))
        if my_beliefs_items:
            zones.append(make_zone("my_beliefs", "I Tuoi Principi e Appagamento", my_beliefs_items))
        if window_actions:
            zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, window_actions))
        cnt_lbl = "1 principio elencato" if tenet_count == 1 else f"{tenet_count} principi elencati"
        summary_text = f"{title}: {cnt_lbl}. Premi Invio per scegliere, Control più Freccia Destra per gli effetti."
    else:
        title = "Convinzioni Personali"
        if my_beliefs_items:
            zones.append(make_zone("my_beliefs", "I Tuoi Principi e Appagamento", my_beliefs_items))
        if right_items:
            if is_doctrines_tab:
                zones.append(make_zone("rite_doctrines", "Dottrine del Rito", right_items))
            else:
                zones.append(make_zone("browse_tenets", "Principi Disponibili", right_items))
        if tabs:
            zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tabs))
        if sort_items:
            zones.append(make_zone("search_and_filters", "Ordinamento", sort_items))
        if window_actions:
            zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, window_actions))
        sum_bits = list(meta_parts)
        if empty_slot_cnt > 0:
            sum_bits.append("Premi Invio su Adotta il Principio Personale")
        summary_text = (
            f"Convinzioni Personali: {', '.join(sum_bits)}."
            if sum_bits
            else "Convinzioni Personali."
        )

    narratives = tuple(meta_parts) if meta_parts else (summary_text,)
    return ScreenDialog(
        dialog_id=cid,
        screen_key="window_personal_beliefs",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
        entity_details=tuple(adopted_details + right_details),
    )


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
        return _classify_personal_beliefs_window(container, raw_nodes, refined, include_labels)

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
