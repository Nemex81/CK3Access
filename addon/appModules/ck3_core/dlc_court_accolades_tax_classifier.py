# -*- coding: UTF-8 -*-
"""Dedicated pure-Python classifiers for R8 secondary Court, Accolades, Artifacts, Barbershop, Tax Collectors and Title/Intrigue selectors."""

from __future__ import annotations

from dataclasses import replace
import re

from .faith_culture_secondary_classifier import is_synthetic_placeholder, nearby_static_labels
from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_TABS,
)
from .models import RawContainer, RawNode, ScreenDialog, WidgetKind, WidgetNode
from .realm_strategy_classifier import build_partitioned_dialog
from .text_cleaner import clean_jomini_text

DLC_COURT_ACCOLADES_TAX_ROOTS: frozenset[str] = frozenset(
    {
        "accolade_view",
        "create_accolade_view",
        "accolade_attribute_selection_view",
        "artifact_details_view",
        "reforge_artifact_window",
        "window_court_visuals",
        "change_court_type_window",
        "window_barbershop",
        "window_appoint_tax_collector",
        "window_tax_slot_assign_vassal",
        "window_tax_slot_obligations",
        "window_tax_slot_vassals",
        "admin_vassal_detail_view",
        "lease_out_baronies_window",
        "potential_agent_window",
        "potential_faction_member_window",
        "window_title_selector",
    }
)

_STEPPER_SUFFIX_RE = re.compile(r"(?:,\s*)?(?:valore precedente|valore successivo)$", re.IGNORECASE)
_TEXT_RECORD_ROOTS_M1: frozenset[str] = frozenset(
    {
        "accolade_view",
        "artifact_details_view",
        "reforge_artifact_window",
        "change_court_type_window",
    }
)


def is_r8_synthetic_label(text: str) -> bool:
    """Return True when label is empty, synthetic Option/Tab N, or a false stepper artifact."""
    stripped = text.strip()
    if not stripped:
        return True
    if is_synthetic_placeholder(stripped):
        return True
    low = stripped.lower()
    if low in ("valore precedente", "valore successivo"):
        return True
    return bool(_STEPPER_SUFFIX_RE.search(stripped))


def is_nested_filter_path(lp: str) -> bool:
    """Return True for default or renamed character filter / preset manager subpanels."""
    return (
        "/character_filter_window/" in lp
        or "/window_character_filter/" in lp
        or "_filter_window/" in lp
        or "/character_filter_manage_presets_window/" in lp
        or "/landless_ruler_filter_bar/" in lp
    )


def isolate_nested_filter_node(node: RawNode) -> RawNode:
    """Rename nested filter close buttons so realm_strategy_classifier routes them to search_and_filters."""
    lp = (node.path or "").lower()
    ln = (node.name or "").lower()
    if ln == "button_close" and is_nested_filter_path(lp):
        cur = clean_jomini_text(node.label)
        lbl = cur if (cur and cur.lower() not in ("chiudi", "close", "x")) else "Chiudi pannello filtri"
        return replace(node, name="character_filter_close", label=lbl)
    return node


def make_r8_record_node(
    rep: RawNode,
    suffix_mask: int,
    name: str,
    label: str,
    *,
    path_override: str = "",
) -> RawNode:
    return RawNode(
        widget_id=rep.widget_id ^ suffix_mask,
        name=name,
        class_name="StoryRecordLabel",
        kind=WidgetKind.LABEL,
        path=path_override or rep.path,
        label=label,
        enabled=True,
        interactive=False,
        sort_x=rep.sort_x,
        sort_y=rep.sort_y,
        width=rep.width,
        height=rep.height,
    )


def disambiguate_subpanel_close(root: str, node: RawNode, cur_label: str) -> str:
    """Disambiguate nested panel button_close while ignoring anonymous CPdxGui* layout wrappers."""
    lp = (node.path or "").lower()
    root_low = root.lower()
    parts = [seg for seg in lp.strip("/").split("/") if seg]
    if root_low in parts:
        r_idx = parts.index(root_low)
    elif len(parts) >= 2 and parts[0] in ("windows", "middle", "royal_court", "confirmation", "frontend", "hud"):
        r_idx = 1
    else:
        r_idx = 0
    between = parts[r_idx + 1 : -1]
    named_subpanels = [
        seg
        for seg in between
        if not seg.startswith(("cpdxgui", "cgui"))
        and seg not in ("header_pattern", "header", "buttons_window_control", "button_close")
    ]
    if named_subpanels and cur_label.lower() in ("chiudi", "close", "x", ""):
        sub_ctx = named_subpanels[0].replace("_window", "").replace("_", " ").strip()
        if sub_ctx:
            return f"Chiudi pannello {sub_ctx}"
    return cur_label


def bucket_rows_y(nodes: list[RawNode], tol_px: float = 32.0) -> list[list[RawNode]]:
    ordered = sorted(nodes, key=lambda n: (n.sort_y, n.sort_x))
    groups: list[list[RawNode]] = []
    for node in ordered:
        if not groups or abs(node.sort_y - groups[-1][0].sort_y) > tol_px:
            groups.append([node])
        else:
            groups[-1].append(node)
    return groups


def resolve_vertical_card_text(
    node: RawNode,
    raw_nodes: tuple[RawNode, ...],
    *,
    container_frags: tuple[str, ...],
    target_names: tuple[str, ...] = ("text", "accolade_type_name"),
    max_above_px: float = 90.0,
    max_below_px: float = 25.0,
) -> str:
    """Associate a button inside a vbox card with the nearest label in that card."""
    candidates = [
        r
        for r in raw_nodes
        if not r.interactive
        and r.label.strip()
        and any(frag in (r.path or "").lower() for frag in container_frags)
        and (not target_names or r.name in target_names)
        and -max_below_px <= (node.sort_y - r.sort_y) <= max_above_px
    ]
    if not candidates:
        candidates = [
            r
            for r in raw_nodes
            if not r.interactive
            and r.label.strip()
            and any(frag in (r.path or "").lower() for frag in container_frags)
            and abs(node.sort_y - r.sort_y) <= max(max_above_px, 60.0)
        ]
    if not candidates:
        return ""
    best = min(candidates, key=lambda r: (abs(node.sort_y - r.sort_y), abs(node.sort_x - r.sort_x)))
    return clean_jomini_text(best.label)


def _extract_accolade_history_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    hist = [
        n
        for n in raw_nodes
        if "/accolade_history_entries/" in (n.path or "").lower() and not n.interactive and n.label.strip()
    ]
    out: list[RawNode] = []
    for idx, grp in enumerate(bucket_rows_y(hist, tol_px=36.0)):
        parts = []
        seen: set[str] = set()
        for item in sorted(grp, key=lambda n: n.sort_x):
            txt = clean_jomini_text(item.label)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        if parts:
            out.append(make_r8_record_node(grp[0], 0x8100 + idx, f"accolade_history_record_{idx + 1}", " — ".join(parts)))
    return out


def _extract_artifact_details_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    out: list[RawNode] = []
    desc_nodes = [
        n
        for n in raw_nodes
        if not n.interactive
        and n.label.strip()
        and (
            n.name in ("artifact_description", "charter_abuse_stance")
            or "/artifact_description_scrollarea/" in (n.path or "").lower()
        )
    ]
    for idx, grp in enumerate(bucket_rows_y(desc_nodes, tol_px=45.0)):
        parts = [clean_jomini_text(x.label) for x in sorted(grp, key=lambda n: n.sort_x) if clean_jomini_text(x.label)]
        if parts:
            out.append(make_r8_record_node(grp[0], 0x8200 + idx, f"artifact_detail_record_{idx + 1}", " — ".join(dict.fromkeys(parts))))

    hist_claim_nodes = [
        n
        for n in raw_nodes
        if not n.interactive
        and n.label.strip()
        and ("/history_list/" in (n.path or "").lower() or "/claims_list/" in (n.path or "").lower())
    ]
    for idx, grp in enumerate(bucket_rows_y(hist_claim_nodes, tol_px=38.0)):
        parts = [clean_jomini_text(x.label) for x in sorted(grp, key=lambda n: n.sort_x) if clean_jomini_text(x.label)]
        if parts:
            out.append(make_r8_record_node(grp[0], 0x8280 + idx, f"artifact_history_record_{idx + 1}", " — ".join(dict.fromkeys(parts))))
    return out


def _extract_reforge_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    nodes = [
        n
        for n in raw_nodes
        if not n.interactive
        and n.label.strip()
        and (n.name in ("effects_info", "me", "recipient") or any(f in (n.path or "").lower() for f in ("/effects_info/", "/me/", "/recipient/")))
    ]
    out: list[RawNode] = []
    for idx, grp in enumerate(bucket_rows_y(nodes, tol_px=36.0)):
        parts = [clean_jomini_text(x.label) for x in sorted(grp, key=lambda n: n.sort_x) if clean_jomini_text(x.label)]
        if parts:
            out.append(make_r8_record_node(grp[0], 0x8300 + idx, f"reforge_info_record_{idx + 1}", " — ".join(dict.fromkeys(parts))))
    return out


def _extract_court_type_records(raw_nodes: tuple[RawNode, ...]) -> list[RawNode]:
    nodes = [
        n
        for n in raw_nodes
        if not n.interactive
        and n.label.strip()
        and any(f in (n.path or "").lower() for f in ("/current_court_type/", "/court_types/", "/potential_court_type/"))
    ]
    out: list[RawNode] = []
    for idx, grp in enumerate(bucket_rows_y(nodes, tol_px=42.0)):
        parts = [clean_jomini_text(x.label) for x in sorted(grp, key=lambda n: n.sort_x) if clean_jomini_text(x.label)]
        if parts:
            out.append(make_r8_record_node(grp[0], 0x8380 + idx, f"court_type_info_record_{idx + 1}", " — ".join(dict.fromkeys(parts))))
    return out


def _admin_vassal_ny(n: RawNode) -> float:
    return float(n.client_point.y) if n.client_point is not None else float(n.sort_y)


def _is_redundant_header_stemma(node: RawNode) -> bool:
    return (
        not node.interactive
        and node.class_name == "CPdxGuiIcon"
        and clean_jomini_text(node.label).lower() == "stemma"
    )


def _extract_admin_vassal_context(
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
) -> tuple[str, str, str, str, str, str]:
    """Return (theme_name, gov_name, gov_relation, gov_house, gov_opinion, gov_portrait_parent) scale-invariantly."""
    theme_name = ""
    tier_parent = ""
    for r in raw_nodes:
        if (r.name or "").lower() == "tier_info" and "/" in (r.path or ""):
            tier_parent = (r.path or "").lower().rsplit("/", 1)[0]
            break
    if tier_parent:
        for r in sorted(raw_nodes, key=_admin_vassal_ny):
            rlp = (r.path or "").lower()
            if (
                not r.interactive
                and r.class_name == "CPdxGuiTextbox"
                and (r.name or "").lower() != "tier_info"
                and "/" in rlp
                and rlp.rsplit("/", 1)[0] == tier_parent
            ):
                txt = clean_jomini_text(r.label)
                if txt and txt.lower() != "stemma":
                    theme_name = txt
                    break
    if not theme_name:
        for r in sorted(raw_nodes, key=_admin_vassal_ny):
            rlp = (r.path or "").lower()
            if (
                not r.interactive
                and r.class_name == "CPdxGuiTextbox"
                and "/overview/" not in rlp
                and "/appointment/" not in rlp
                and (r.name or "").lower() not in ("character_name", "character_relation_to_you", "tier_info")
            ):
                txt = clean_jomini_text(r.label)
                if txt and txt.lower() != "stemma" and not txt.isdigit():
                    theme_name = txt
                    break

    gov_portrait_parent = ""
    for n in enriched_nodes:
        lp = (n.path or "").lower()
        if (
            "/appointment/" not in lp
            and "/overview/" not in lp
            and (n.kind == WidgetKind.PORTRAIT or n.class_name == "CGuiPortraitButton")
            and "/" in lp
        ):
            gov_portrait_parent = lp.rsplit("/", 1)[0]
            break

    gov_name = ""
    gov_name_y: float | None = None
    gov_relation = ""
    gov_opinion = ""
    anon_txts: list[RawNode] = []
    for r in raw_nodes:
        rlp = (r.path or "").lower()
        if "/appointment/" in rlp or "/overview/" in rlp or r.interactive:
            continue
        rname = (r.name or "").lower()
        txt = clean_jomini_text(r.label)
        if not txt or txt.lower() == "stemma":
            continue
        if rname == "character_name" and not gov_name:
            gov_name = txt
            gov_name_y = _admin_vassal_ny(r)
        elif rname == "character_relation_to_you" and not gov_relation:
            gov_relation = txt
        elif gov_portrait_parent and rlp.startswith(gov_portrait_parent + "/"):
            if ("opinion" in rname or txt.startswith(("+", "-"))) and txt.lstrip("+-").isdigit() and not gov_opinion:
                gov_opinion = txt
        elif (
            not rname
            and r.class_name == "CPdxGuiTextbox"
            and not txt.isdigit()
            and not txt.lstrip("+-").isdigit()
        ):
            anon_txts.append(r)

    gov_house = ""
    if gov_name_y is not None:
        below = [r for r in anon_txts if _admin_vassal_ny(r) > gov_name_y]
        below.sort(key=_admin_vassal_ny)
        if below:
            gov_house = clean_jomini_text(below[0].label)

    return theme_name, gov_name, gov_relation, gov_house, gov_opinion, gov_portrait_parent


def _refine_m1_nodes(
    root: str,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> tuple[RawNode, ...]:
    out: list[RawNode] = []
    anon_seq = 0
    has_accolade_history = root == "accolade_view" and any(
        "/accolade_history_entries/" in (r.path or "").lower() for r in raw_nodes
    )
    av_ctx = (
        _extract_admin_vassal_context(raw_nodes, enriched_nodes)
        if root == "admin_vassal_detail_view"
        else ("", "", "", "", "", "")
    )
    for raw_n in enriched_nodes:
        node = isolate_nested_filter_node(raw_n)
        lp = (node.path or "").lower()
        ln = (node.name or "").lower()
        cur = clean_jomini_text(node.label)
        tip = clean_jomini_text(node.static_tooltip)
        new_name = node.name
        new_label = cur

        if root == "admin_vassal_detail_view":
            theme_name, gov_name, gov_relation, gov_house, gov_opinion, gov_portrait_parent = av_ctx
            if _is_redundant_header_stemma(node):
                continue
            if node.interactive and ln in ("open_detail_button", "refresh_detail_button") and "/appointment/" not in lp and "/overview/" not in lp:
                if theme_name:
                    new_label = f"Stemma e vista titolo: {theme_name}"
            elif "/appointment/" not in lp and "/overview/" not in lp:
                parent_lp = lp.rsplit("/", 1)[0] if "/" in lp else ""
                if (node.kind == WidgetKind.PORTRAIT or node.class_name == "CGuiPortraitButton") and (
                    not new_label or new_label.lower() == "ritratto personaggio"
                ):
                    parts = [p for p in (gov_name, gov_relation) if p]
                    if parts:
                        lbl = f"Ritratto: {', '.join(parts)}"
                        if gov_opinion:
                            lbl = f"{lbl}, opinione {gov_opinion}"
                        new_label = lbl
                elif node.kind == WidgetKind.BUTTON_GROUP and node.interactive:
                    if gov_portrait_parent and parent_lp == gov_portrait_parent:
                        new_label = f"Stemma reame: {gov_name}" if gov_name else "Stemma reame governatore"
                    else:
                        gh = gov_house
                        for pfx in ("Casata ", "House "):
                            if gh.startswith(pfx):
                                gh = gh[len(pfx):].strip()
                                break
                        new_label = f"Stemma Casata: {gh}" if gh else "Stemma Casata governatore"
                elif node.kind == WidgetKind.BUTTON and node.interactive and not ln and cur.isascii() and cur.isdigit():
                    new_label = (
                        f"Interazioni con {gov_name} ({cur})"
                        if gov_name
                        else f"Interazioni con il governatore ({cur})"
                    )
        elif root == "accolade_view":
            if ln == "button_me":
                new_label = "Rinomina onorificenza"
            elif ln == "button_close" and (
                "back" in tip.lower()
                or "indietro" in tip.lower()
                or "torna" in tip.lower()
                or (has_accolade_history and "/accolade_history" in lp)
            ):
                new_name = "accolade_history_back"
                new_label = "Torna all'onorificenza"
            elif ln == "button_close":
                new_label = disambiguate_subpanel_close(root, node, new_label)
        elif root in ("accolade_attribute_selection_view", "create_accolade_view") and node.interactive:
            if ln == "select" or (is_r8_synthetic_label(new_label) and "/types_grid/" in lp):
                matched = resolve_vertical_card_text(
                    node,
                    raw_nodes,
                    container_frags=("/types_grid/", "/attributes_scrollbox/"),
                    target_names=("accolade_type_name", "text"),
                )
                if matched:
                    new_label = f"Seleziona attributo: {matched}" if ln == "select" else matched
        elif root == "window_barbershop":
            if ln == "button_close_coa_realm":
                new_label = "Chiudi stemma regno"
            elif ln == "button_checkbox" and (is_r8_synthetic_label(new_label) or new_label.lower() == "casella di spunta"):
                new_label = tip or "Mostra o nascondi interfaccia / elemento"
            elif ln == "fuzzy_item_button" and (not new_label or is_r8_synthetic_label(new_label)):
                near = nearby_static_labels(node, raw_nodes, max_dy=45.0, limit=2)
                new_label = ", ".join(near) if near else (tip or "Opzione aspetto")
            elif not ln and node.interactive and 48.0 <= node.width <= 96.0 and abs(node.width - node.height) <= 6.0 and "/left_panel/" not in lp and "/coa_window/" not in lp and is_r8_synthetic_label(new_label):
                # Outer 60x60 CloseWithoutSave wrapper button in window_barbershop.gui:1035 (direct child of root)
                parts = [seg for seg in lp.strip("/").split("/") if seg]
                if "window_barbershop" in parts and len(parts) <= parts.index("window_barbershop") + 2:
                    new_name = "button_close"
                    new_label = "Chiudi Barbiere senza salvare"
            elif ln == "button_close":
                new_label = disambiguate_subpanel_close(root, node, new_label)
        elif root in ("lease_out_baronies_window", "window_title_selector") and node.interactive:
            if ("/title_button" in lp or ln == "title_button") and (is_r8_synthetic_label(new_label) or new_label.lower() in ("select", "seleziona")):
                title_txt = resolve_vertical_card_text(node, raw_nodes, container_frags=("/titles_grid/", "/title_button"), target_names=("text",))
                if title_txt:
                    new_label = f"Seleziona titolo: {title_txt}"
        elif root == "window_court_visuals" and node.interactive:
            if "reset_filters" in new_label.lower() or "ripristina" in new_label.lower() or "reset" in tip.lower():
                new_label = "Ripristina impostazioni corte predefinite"

        if node.interactive and is_r8_synthetic_label(new_label):
            if tip and not is_r8_synthetic_label(tip):
                new_label = tip
            else:
                near = nearby_static_labels(node, raw_nodes, max_dy=55.0, max_dx=380.0, limit=2)
                if near:
                    new_label = ", ".join(near)
                elif ln and ln not in ("button_primary", "button_standard", "button_round", "button_tab", "button_standard_hover"):
                    new_label = ln.replace("_", " ").capitalize()
                else:
                    anon_seq += 1
                    new_label = f"Controllo {root.replace('_', ' ')} {anon_seq}"

        out.append(replace(node, name=new_name, label=new_label) if (new_name != node.name or new_label != node.label) else node)

    if root in _TEXT_RECORD_ROOTS_M1:
        records: list[RawNode] = []
        frag_names: frozenset[str] = frozenset()
        frag_paths: tuple[str, ...] = ()
        if root == "accolade_view":
            records = _extract_accolade_history_records(raw_nodes)
            frag_paths = ("/accolade_history_entries/",)
        elif root == "artifact_details_view":
            records = _extract_artifact_details_records(raw_nodes)
            frag_names = frozenset({"artifact_description", "charter_abuse_stance"})
            frag_paths = ("/artifact_description_scrollarea/", "/history_list/", "/claims_list/")
        elif root == "reforge_artifact_window":
            records = _extract_reforge_records(raw_nodes)
            frag_names = frozenset({"effects_info", "me", "recipient"})
            frag_paths = ("/effects_info/", "/me/", "/recipient/")
        elif root == "change_court_type_window":
            records = _extract_court_type_records(raw_nodes)
            frag_paths = ("/current_court_type/", "/court_types/", "/potential_court_type/")

        if records:
            if not include_labels:
                # Keep only interactive controls + extracted structured records so raw unrequested labels do not leak
                out = [n for n in out if n.interactive]
            else:
                out = [
                    n
                    for n in out
                    if n.interactive
                    or (
                        n.name not in frag_names
                        and not any(f in (n.path or "").lower() for f in frag_paths)
                    )
                ]
            existing_interactive = {clean_jomini_text(n.label).lower() for n in out if n.interactive and n.label.strip()}
            for rec in records:
                if clean_jomini_text(rec.label).lower() not in existing_interactive:
                    out.append(rec)

    return tuple(out)


def _route_accolade_view(w: WidgetNode, lp: str, ln: str) -> str:
    if ln in ("accolade_name", "button_me") or w.kind == WidgetKind.EDIT:
        return "identity"
    if "/accolade_history_entries/" in lp or ln.startswith("accolade_history_record_") or ln == "accolade_history_back":
        return "history_entries"
    return "main"


def _route_create_accolade(w: WidgetNode, lp: str, ln: str) -> str:
    if ln == "accolade_name" or w.kind == WidgetKind.EDIT:
        return "identity"
    if "/candidate_attributes_tutorial_uses_this/" in lp or "/types_grid/" in lp or ln == "accolade_type_name":
        return "attributes"
    if "/acclaimed_knights/" in lp:
        return "acclaimed"
    return "main"


def _route_accolade_attr_select(w: WidgetNode, lp: str, ln: str) -> str:
    if ln in ("confirm_button",):
        return "main"
    if "/attributes_scrollbox/" in lp or "/types_grid/" in lp or ln == "select":
        return "attributes"
    return "main"


def _route_artifact_details(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "/right_side_tabs/" in lp:
        return "tabs"
    if (
        ln.startswith(("artifact_detail_record_", "artifact_history_record_"))
        or ln in ("artifact_description", "charter_abuse_stance", "history", "history_list")
        or any(f in lp for f in ("/artifact_description_scrollarea/", "/history_list/", "/claims_list/"))
    ):
        return "details_and_history"
    return "main"


def _route_reforge_artifact(w: WidgetNode, lp: str, ln: str) -> str:
    if ln.startswith("reforge_info_record_") or ln in ("effects_info", "durability", "recipient", "me"):
        return "details"
    return "main"


def _route_court_visuals(w: WidgetNode, lp: str, ln: str) -> str:
    if "/visuals/" in lp or ln == "visuals" or "reset" in ln or "filter" in ln or "ripristina" in w.label.lower():
        return "visual_options"
    return "main"


def _route_change_court_type(w: WidgetNode, lp: str, ln: str) -> str:
    if ln.startswith("court_type_info_record_") or "/court_types/" in lp or "/potential_court_type/" in lp:
        return "court_types"
    return "main"


def _route_barbershop(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.EDIT or ln == "input":
        return "search_and_filters"
    if w.kind == WidgetKind.TAB or "/tabs/" in lp or ln == "appearance_tab":
        return "tabs"
    if w.kind == WidgetKind.DROPDOWN or "/filtered_list/" in lp or ln in ("filtered_list", "fuzzy_item_button", "color_button"):
        return "appearance_items"
    return "main"


def _route_appoint_tax_collector(w: WidgetNode, lp: str, ln: str) -> str:
    if is_nested_filter_path(lp) or ln in ("character_filter_close", "eligible_tax_collectors_sort_options", "eligible_tax_collectors_text_filter"):
        return "search_and_filters"
    if "/characters_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "candidates"
    return "main"


def _route_tax_slot_assign(w: WidgetNode, lp: str, ln: str) -> str:
    if "/assigned vassal/" in lp or "/unasigned_vassal/" in lp or ln in ("assigned vassal", "unasigned_vassal") or w.kind == WidgetKind.PORTRAIT:
        return "vassals"
    return "main"


def _route_tax_slot_obligations(w: WidgetNode, lp: str, ln: str) -> str:
    if "/obligations/" in lp or "/collection_option_box/" in lp or ln in ("obligations", "collection_option_box"):
        return "obligations"
    return "main"


def _route_tax_slot_vassals(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "/vassals_tabs/" in lp or ln in ("manage_vassals_tab", "assign_vassals_tab"):
        return "tabs"
    if is_nested_filter_path(lp) or ln in (
        "character_filter_close",
        "assigned_vassals_sort_options",
        "unassigned_vassals_sort_options",
        "assigned_vassals_text_filter",
        "unassigned_vassals_text_filter",
    ):
        return "search_and_filters"
    if "/assigned_vassals_grid/" in lp or "/unassgiend_vassals_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "vassals"
    return "main"


def _route_admin_vassal_detail(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or "/province_window_tabs/" in lp or ln in ("overview_tab", "appointment_tab"):
        return "tabs"
    if "/appointment/" in lp or "/province_window_succession_info/" in lp or ln in (
        "appointment",
        "rite_button",
        "investment_has_candidate",
        "no_investment_has_candidate",
        "player_candidate_in_first_invested",
    ):
        return "succession_and_candidates"
    return "main"


def _route_titles_selector(w: WidgetNode, lp: str, ln: str) -> str:
    if "/titles_scroll_area/" in lp or "/titles_grid/" in lp or "/title_button" in lp or ln == "title_button":
        return "targets"
    return "main"


def _route_potential_list(w: WidgetNode, lp: str, ln: str) -> str:
    if is_nested_filter_path(lp) or ln == "character_filter_close":
        return "search_and_filters"
    if "/characters_grid/" in lp or w.kind == WidgetKind.PORTRAIT:
        return "candidates"
    return "main"


def classify_dlc_court_accolades_tax_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify R8 secondary Court, Accolades, Artifacts, Barbershop, Tax Collectors and Title/Intrigue selectors."""
    root = container.root_name
    refined = _refine_m1_nodes(root, raw_nodes, enriched_nodes, include_labels)
    has_records = any(
        n.name.startswith(("accolade_history_record_", "artifact_detail_record_", "artifact_history_record_", "reforge_info_record_", "court_type_info_record_"))
        for n in refined
    )
    eff_labels = include_labels or has_records

    if root == "accolade_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Onorificenza, Grado e Azioni"),
                ("identity", "Nome e Identità Onorificenza"),
                ("history_entries", "Storia e Riconoscimenti"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_accolade_view,
            summary_card_name="accolade_view_summary_card",
        )

    if root == "create_accolade_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Creazione Onorificenza e Candidato"),
                ("identity", "Nome Onorificenza"),
                ("attributes", "Attributi e Tipi Onorificenza"),
                ("acclaimed", "Cavalieri Insigniti"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_create_accolade,
            summary_card_name="create_accolade_summary_card",
        )

    if root == "accolade_attribute_selection_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Conferma Attributo Onorificenza"),
                ("attributes", "Attributi Selezionabili"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_accolade_attr_select,
            summary_card_name="accolade_attr_select_summary_card",
        )

    if root == "artifact_details_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Azioni sul Manufatto"),
                ("details_and_history", "Descrizione, Storia e Rivendicazioni"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_artifact_details,
            summary_card_name="artifact_details_summary_card",
        )

    if root == "reforge_artifact_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Riforgiatura Manufatto e Conferma"),
                ("details", "Effetti, Durabilità e Destinatario"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_reforge_artifact,
            summary_card_name="reforge_artifact_summary_card",
        )

    if root == "window_court_visuals":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Aspetto Sala del Trono"),
                ("visual_options", "Stili e Personalizzazione Visiva"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_court_visuals,
            summary_card_name="court_visuals_summary_card",
        )

    if root == "change_court_type_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            eff_labels,
            zone_specs=(
                ("main", "Tipo di Corte Attuale e Conferma"),
                ("court_types", "Tipi di Corte Disponibili ed Effetti"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_change_court_type,
            summary_card_name="change_court_type_summary_card",
        )

    if root == "window_barbershop":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Controlli Scena, Camera e Ripristino"),
                ("appearance_items", "Stili, Colori ed Elementi Aspetto"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_barbershop,
            summary_card_name="barbershop_summary_card",
            extra_close_names=frozenset({"button_close_coa_realm"}),
        )

    if root == "window_appoint_tax_collector":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Esattore Selezionato e Nomina"),
                ("candidates", "Candidati Esattori Idonei"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_appoint_tax_collector,
            summary_card_name="appoint_tax_collector_summary_card",
        )

    if root == "window_tax_slot_assign_vassal":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Giurisdizioni Fiscali e Contributi"),
                ("vassals", "Vassalli Assegnati e Disponibili"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_tax_slot_assign,
            summary_card_name="tax_slot_assign_summary_card",
        )

    if root == "window_tax_slot_obligations":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Confronto Contributi e Conferma"),
                ("obligations", "Decreti e Obblighi Fiscali"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_tax_slot_obligations,
            summary_card_name="tax_slot_obligations_summary_card",
        )

    if root == "window_tax_slot_vassals":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Effetti Fiscali e Pulizia Selezione"),
                ("vassals", "Vassalli Assegnati e Non Assegnati"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_tax_slot_vassals,
            summary_card_name="tax_slot_vassals_summary_card",
        )

    if root == "admin_vassal_detail_view":
        clean_raw = tuple(r for r in raw_nodes if not _is_redundant_header_stemma(r))
        return build_partitioned_dialog(
            container,
            clean_raw,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Dettagli Provincia e Governatore"),
                ("succession_and_candidates", "Successione e Candidati Nomina"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_admin_vassal_detail,
            summary_card_name="admin_vassal_detail_summary_card",
        )

    if root in ("lease_out_baronies_window", "window_title_selector"):
        main_title = "Affidamento Baronie e Conferma" if root == "lease_out_baronies_window" else "Selezione Titolo e Conferma"
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", main_title),
                ("targets", "Titoli Selezionabili"),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_titles_selector,
            summary_card_name=f"{root}_summary_card",
        )

    # potential_agent_window, potential_faction_member_window
    main_title = "Reclutamento Agenti per Complotto" if root == "potential_agent_window" else "Membri Potenziali della Fazione"
    cand_title = "Agenti Idonei" if root == "potential_agent_window" else "Personaggi Idonei"
    return build_partitioned_dialog(
        container,
        raw_nodes,
        refined,
        include_labels,
        zone_specs=(
            ("main", main_title),
            ("candidates", cand_title),
            ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
            ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
        ),
        classifier_fn=_route_potential_list,
        summary_card_name=f"{root}_summary_card",
    )


__all__ = (
    "DLC_COURT_ACCOLADES_TAX_ROOTS",
    "bucket_rows_y",
    "classify_dlc_court_accolades_tax_window",
    "disambiguate_subpanel_close",
    "is_nested_filter_path",
    "is_r8_synthetic_label",
    "isolate_nested_filter_node",
    "make_r8_record_node",
)
