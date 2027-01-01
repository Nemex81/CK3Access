# -*- coding: UTF-8 -*-
"""Pure-Python classifiers for CK3 gameplay panels (HUD, Character, F2-F10, Holding)."""

from __future__ import annotations

from dataclasses import replace
import math
import re
from typing import Any

from .models import RawContainer, RawNode, ScreenDialog, ScreenZone, WidgetKind, WidgetNode
from .text_cleaner import DECORATIVE_WIDGET_NAMES, clean_jomini_text, resolve_fallback_label
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES, SHORTCUT_WIDGET_LABELS, resolve_path_fallback

HUD_CONTAINER_ROOTS: frozenset[str] = frozenset(
    {
        "ingame_topbar",
        "hud_bottom",
        "hud_sidebars",
        "bottom_bar",
        "message_feed_widget",
        "meta_info",
        "timeline_widget",
        "outliner_window",
        "hud_outliner",
        "hud_ruler_objective",
    }
)

IGNORED_NOISE_ROOTS: frozenset[str] = frozenset(
    {
        "layer_hbox",
        "achievement_popup_window",
        "software_cursor",
    }
)

GAMEPLAY_PANEL_ROOTS: frozenset[str] = frozenset(
    {
        "my_realm_window",
        "military_view",
        "military_window",
        "knight_view",
        "menatarmstype_view",
        "menatarms_view",
        "levy_view",
        "council_window",
        "potential_councillor_window",
        "court_window",
        "appoint_court_position_view",
        "decisions_view",
        "decisiondetail_view",
        "holding_tracks_view",
        "holding_type_selection_view",
        "encyclopedia",
        "jomini_encyclopedia",
        "find_vassal_list_window",
        "action_items",
        "hud_ruler_objective",
    }
)

_CHARACTER_SKILLS_ORDER: tuple[str, ...] = (
    "Diplomazia",
    "Marziale",
    "Amministrazione",
    "Intrigo",
    "Erudizione",
)

_RE_INT_OR_PLUSMINUS = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")

CANONICAL_ZONE_TITLE_TABS = "Schede"
CANONICAL_ZONE_TITLE_MAIN = "Contenuto e Azioni"
CANONICAL_ZONE_TITLE_FILTERS = "Ricerca e Filtri"
CANONICAL_ZONE_TITLE_ACTIONS = "Azioni Finestra"

ROW_SORT_TOL_COMPACT_PX: float = 12.0
ROW_SORT_TOL_STANDARD_PX: float = 16.0
ROW_SORT_TOL_CARD_PX: float = 48.0


def reading_order_key(
    node: Any,
    *,
    row_tol_px: float = ROW_SORT_TOL_STANDARD_PX,
) -> tuple[int, float]:
    """Return row-first, left-to-right sorting key guarded against NaN/Inf coordinates."""
    tol = row_tol_px if math.isfinite(row_tol_px) and row_tol_px > 0.0 else ROW_SORT_TOL_STANDARD_PX
    raw_y = getattr(node, "sort_y", 0.0)
    raw_x = getattr(node, "sort_x", 0.0)
    sy = float(raw_y) if isinstance(raw_y, (int, float)) and not isinstance(raw_y, bool) and math.isfinite(raw_y) else 0.0
    sx = float(raw_x) if isinstance(raw_x, (int, float)) and not isinstance(raw_x, bool) and math.isfinite(raw_x) else 0.0
    return (round(sy / tol), sx)


def sort_by_reading_order(
    items: list[Any],
    *,
    row_tol_px: float = ROW_SORT_TOL_STANDARD_PX,
) -> None:
    """Sort a mutable sequence of nodes/widgets in place using canonical reading order."""
    items.sort(key=lambda w: reading_order_key(w, row_tol_px=row_tol_px))


_RE_AGE_TOKEN = re.compile(r"\b\d{1,3}\s*ann[io]\b(?!\s+(?:in\s+prigione|di\s+prigionia|fa|dopo))", re.IGNORECASE)


def inject_age_into_label(label: str, age: int | None) -> str:
    """Insert '<age> anni' (or '1 anno') after the character name when not already present."""
    if age is None or age < 0 or age > 150 or not label:
        return label
    if _RE_AGE_TOKEN.search(label) or re.search(rf",\s*{age}(?:\s*,|$|\b)", label):
        return label
    age_txt = "1 anno" if age == 1 else f"{age} anni"
    parts = [p.strip() for p in label.split(",")]
    if not parts:
        return f"{label}, {age_txt}"
    insert_at = 2 if (label.startswith(("Consigliere:", "Posizione di Corte:")) and len(parts) >= 2) else 1
    parts.insert(insert_at, age_txt)
    return ", ".join(parts)


_MASKED_PW_RE = re.compile(r"^protetto, (?:vuoto|\d+ caratter[ei])$")


def is_masked_password_placeholder(text: str) -> bool:
    """Return True strictly for synthetic masked password placeholders."""
    return bool(_MASKED_PW_RE.match((text or "").strip()))


def is_password_edit_node(raw: RawNode) -> bool:
    """Return True for native password fields and Jomini MP/SDK password editboxes missing password=yes."""
    if raw.edit_is_password:
        return True
    if raw.kind != WidgetKind.EDIT:
        return False
    ln = (raw.name or "").strip().lower()
    lp = (raw.path or "").lower()
    if "/forgot_password/" in lp:
        return False
    return ln in ("game_password", "password") or "/sdk_login_entry_password/" in lp or ("password" in ln and "filter" not in ln)


def node_to_widget(raw: RawNode, zone_key: str, label_override: str = "", *, force_password: bool = False) -> WidgetNode:
    """Convert a RawNode into a navigable WidgetNode with cleaned fallback label and password masking."""
    label = clean_jomini_text(label_override or raw.label or "")
    if not label:
        label = resolve_fallback_label(raw.name)
    eff_pw = bool(force_password or is_password_edit_node(raw))
    if eff_pw and not raw.edit_is_password:
        raw_secret = raw.edit_raw_text if (raw.edit_raw_text or not raw.edit_text) else raw.edit_text
        if not raw.edit_raw_text and is_masked_password_placeholder(raw_secret):
            edit_text_val = raw_secret
            edit_raw_val = ""
        else:
            pw_len = len(raw_secret)
            if pw_len == 0:
                edit_text_val = "protetto, vuoto"
            elif pw_len == 1:
                edit_text_val = "protetto, 1 carattere"
            else:
                edit_text_val = f"protetto, {pw_len} caratteri"
            edit_raw_val = "*" * pw_len
    else:
        edit_text_val = raw.edit_text
        edit_raw_val = raw.edit_raw_text
    return WidgetNode(
        widget_id=raw.widget_id,
        name=raw.name,
        class_name=raw.class_name,
        kind=raw.kind,
        label=label,
        tooltip=clean_jomini_text(raw.static_tooltip),
        enabled=raw.enabled,
        visible=True,
        interactive=raw.interactive,
        selected=raw.selected,
        client_point=raw.client_point,
        width=raw.width,
        height=raw.height,
        zone_key=zone_key,
        edit_text=edit_text_val,
        path=raw.path,
        scrollable=raw.scrollable,
        sort_y=raw.sort_y,
        sort_x=raw.sort_x,
        progress_val=raw.progress_val,
        progress_min=raw.progress_min,
        progress_max=raw.progress_max,
        is_dropdown_option=raw.is_dropdown_option,
        shortcut_hint=raw.shortcut_hint,
        has_tooltip=raw.has_tooltip,
        dropdown_open=raw.dropdown_open,
        dropdown_selected_index=raw.dropdown_selected_index,
        has_native_focus=raw.has_native_focus,
        scroll_area=raw.scroll_area,
        edit_raw_text=edit_raw_val,
        edit_caret_pos=raw.edit_caret_pos,
        edit_sel_start=raw.edit_sel_start,
        edit_sel_len=raw.edit_sel_len,
        edit_has_escape_cb=raw.edit_has_escape_cb,
        edit_is_password=eff_pw,
        prev_point=raw.prev_point,
        next_point=raw.next_point,
        progress_step=raw.progress_step,
        progress_page_step=raw.progress_page_step,
        character_id=raw.character_id,
        character_age=raw.character_age,
        is_radio=raw.is_radio,
    )


def make_zone(key: str, title: str, items: list[WidgetNode]) -> ScreenZone:
    """Build a ScreenZone propagating scrollable metadata from its widgets."""
    return ScreenZone(
        key=key,
        title=title,
        items=tuple(items),
        scrollable=any(it.scrollable for it in items),
    )


def is_primary_meaningful(raw: RawNode, include_labels: bool) -> bool:
    """Return True when a RawNode represents a meaningful navigable item."""
    if raw.name in DECORATIVE_WIDGET_NAMES:
        return False
    if raw.kind == WidgetKind.LABEL:
        return include_labels and bool(raw.label.strip())
    if raw.interactive:
        if raw.label.strip():
            return True
        if resolve_fallback_label(raw.name):
            return True
        if raw.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN, WidgetKind.TOGGLE, WidgetKind.PORTRAIT, WidgetKind.SLIDER):
            return True
        return include_labels and bool(raw.name)
    return False


def dedupe_texts(texts: list[str]) -> tuple[str, ...]:
    """Normalize and deduplicate Jomini display strings while preserving order."""
    out: list[str] = []
    seen: set[str] = set()
    for t in texts:
        cleaned = clean_jomini_text(t)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return tuple(out)


def extract_narrative_texts(nodes: tuple[RawNode, ...]) -> tuple[str, ...]:
    """Extract deduplicated static textbox labels from raw widget nodes."""
    texts = [n.label for n in nodes if n.kind == WidgetKind.LABEL and n.label.strip()]
    return dedupe_texts(texts)


def map_shortcuts(raw_shortcuts: tuple[str, ...]) -> tuple[str, ...]:
    """Map Jomini *_shortcut internal widget names to readable Italian hints."""
    out: list[str] = []
    seen: set[str] = set()
    for sc in raw_shortcuts:
        if not sc:
            continue
        mapped = SHORTCUT_WIDGET_LABELS.get(sc)
        if mapped:
            readable = mapped
        elif ": " in sc or "tasto " in sc.lower():
            readable = sc.strip()
        else:
            readable = sc.replace("_shortcut", "").replace("_", " ").title()
        if readable and readable not in seen:
            seen.add(readable)
            out.append(readable)
    return tuple(out)


def label_by_name(nodes: tuple[RawNode, ...], *names: str) -> str:
    """Return cleaned label of the first node matching any of the given widget names."""
    for want in names:
        for n in nodes:
            if n.name == want and n.label.strip():
                return clean_jomini_text(n.label)
    return ""


_HUD_RES_ORDER: tuple[tuple[str, str], ...] = (
    ("gold", "Oro"),
    ("treasury", "Tesoreria"),
    ("provisions", "Provviste"),
    ("barter_goods", "Merci da Baratto"),
    ("prestige", "Prestigio"),
    ("piety", "Pietà"),
    ("influence", "Influenza"),
    ("renown", "Fama"),
    ("herd", "Mandria"),
)


def _extract_resource_pair(nodes: list[RawNode], frag: str, label_it: str) -> str:
    vals: list[str] = []
    bals: list[str] = []
    max_vals: list[str] = []
    for n in nodes:
        if frag not in n.path.lower() or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        ln = n.name.lower()
        txt = clean_jomini_text(n.label)
        if not txt:
            continue
        if "balance" in ln or ln == "army_from_herd" or (vals and txt.startswith(("+", "-")) and "/" not in txt):
            bals.append(txt)
        elif ln == "provisions_max":
            max_vals.append(txt)
        else:
            vals.append(txt)
    if not vals and max_vals:
        vals = [max_vals[0]]
        max_vals = []
    if not vals and bals:
        vals = [bals[0]]
        bals = bals[1:]
    if not vals:
        return ""
    val_txt = vals[0]
    if max_vals and "/" not in val_txt:
        max_clean = max_vals[0].lstrip("/").strip()
        if max_clean:
            val_txt = f"{val_txt}/{max_clean}"
    if bals:
        return f"{label_it} {val_txt} ({bals[0]})"
    return f"{label_it} {val_txt}"


def _extract_military_or_merchant_summary(nodes: list[RawNode]) -> tuple[bool, str, str]:
    """Distinguish 1.21 Merchant commerce HUD block inside /military/ from Soldiers block."""
    mil_lbls = [
        n
        for n in nodes
        if n.kind == WidgetKind.LABEL
        and n.label.strip()
        and "/military/" in n.path.lower()
        and "/domain_limit/" not in n.path.lower()
    ]
    has_soldiers_marker = any(n.name in ("strength", "soldiers_max") for n in mil_lbls)
    has_merchant_marker = any("/trade_route_limit/" in n.path.lower() for n in mil_lbls)
    if has_merchant_marker or (not has_soldiers_marker and any("/" in clean_jomini_text(n.label) for n in mil_lbls)):
        routes_val = ""
        comp_val = ""
        for n in mil_lbls:
            txt = clean_jomini_text(n.label)
            if not txt:
                continue
            if "/trade_route_limit/" in n.path.lower() or ("/" in txt and not routes_val):
                routes_val = txt
            elif not comp_val:
                comp_val = txt
        return True, comp_val, routes_val
    if not mil_lbls:
        # In hud.gui (Character.IsMerchant), competitiveness and trade_route_limit/value are inside the button
        mil_btns = [
            n
            for n in nodes
            if n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP)
            and n.label.strip()
            and "/military/" in n.path.lower()
            and "/domain_limit/" not in n.path.lower()
        ]
        for btn in mil_btns:
            txt = clean_jomini_text(btn.label)
            if not txt or "soldat" in txt.lower():
                continue
            tokens = [tok.strip() for tok in txt.replace("\n", ",").split(",") if tok.strip()]
            if len(tokens) == 1 and " " in tokens[0]:
                tokens = [tok.strip() for tok in tokens[0].split() if tok.strip()]
            ratio_tok = next((t for t in tokens if "/" in t), "")
            comp_tok = next((t for t in tokens if "/" not in t), "")
            if ratio_tok and comp_tok:
                return True, comp_tok, ratio_tok
    if not mil_lbls:
        return False, "", ""
    soldiers_max_txt = ""
    strength_txt = ""
    for n in mil_lbls:
        txt = clean_jomini_text(n.label)
        if not txt:
            continue
        if n.name == "soldiers_max":
            soldiers_max_txt = txt
        elif n.name == "strength" or not strength_txt:
            strength_txt = txt
    best = soldiers_max_txt or strength_txt
    if best and not best.lower().startswith("soldat"):
        best = f"Soldati {best}"
    return False, best, ""


def build_structured_hud_summary(hud_containers: list[RawContainer]) -> str:
    """Build a labeled Italian status bar summary from CK3 live HUD containers."""
    if not hud_containers:
        return ""
    all_nodes: list[RawNode] = []
    for c in hud_containers:
        all_nodes.extend(c.nodes)

    parts: list[str] = []

    date_txt = ""
    pause_txt = ""
    speed_txt = ""
    sug_txt = ""
    for n in all_nodes:
        if n.name == "play_pause_button_tutorial_uses_this" and n.label.strip():
            date_txt = clean_jomini_text(n.label)
        elif n.name == "paused_by_player_text_used_by_tutorial" and n.label.strip():
            pause_txt = clean_jomini_text(n.label)
        elif n.name in ("speed_1", "speed_2", "speed_3", "speed_4", "speed_5") and n.selected:
            speed_txt = f"Velocità {n.name.rsplit('_', 1)[-1]}"
        elif n.name == "suggestions_button" and n.label.strip():
            val = clean_jomini_text(n.label)
            if val and val != "0":
                sug_txt = f"Suggerimenti {val}"

    if date_txt:
        parts.append(date_txt)
    if pause_txt:
        parts.append(pause_txt)
    if speed_txt:
        parts.append(speed_txt)

    resource_specs = (
        ("/gold/", "Oro"),
        ("/prestige/", "Prestigio"),
        ("/piety/", "Pietà"),
        ("/renown/", "Fama"),
        ("/treasury/", "Tesoreria"),
        ("/provisions/", "Provviste"),
        ("/influence/", "Influenza"),
        ("/herd/", "Mandria"),
        ("/barter_goods/", "Merci"),
    )
    for frag, lbl_it in resource_specs:
        entry = _extract_resource_pair(all_nodes, frag, lbl_it)
        if entry:
            parts.append(entry)

    # Soldiers / Merchant commerce and Domain limit live under /military/
    is_merchant, mil_a, mil_b = _extract_military_or_merchant_summary(all_nodes)
    if is_merchant:
        m_parts: list[str] = []
        if mil_a:
            m_parts.append(f"Competitività commerciale {mil_a}")
        if mil_b:
            m_parts.append(f"Rotte commerciali {mil_b}")
        if m_parts:
            parts.append(", ".join(m_parts))
    elif mil_a:
        parts.append(mil_a)

    domain_val = ""
    for n in all_nodes:
        if n.kind == WidgetKind.LABEL and n.label.strip() and "/domain_limit/" in n.path.lower():
            domain_val = clean_jomini_text(n.label)
            break
    if domain_val:
        parts.append(f"Dominio {domain_val}")

    if sug_txt:
        parts.append(sug_txt)

    if parts:
        return ", ".join(parts)

    # Fallback when only minimal generic labels exist in synthetic HUD tests
    fallback_labels = dedupe_texts([n.label for n in all_nodes if n.kind == WidgetKind.LABEL and n.label.strip()])
    return ", ".join(fallback_labels[:8])


def classify_hud_panel(
    hud_buckets: list[tuple[RawContainer, tuple[RawNode, ...]]],
    structured_summary: str,
    include_labels: bool,
) -> ScreenDialog | None:
    """Build navigable linear HUD & Outliner ScreenDialog when HUD mode is toggled (Alt+O)."""
    if not hud_buckets:
        return None
    resource_items: list[WidgetNode] = []
    time_ctrl_items: list[WidgetNode] = []
    ruler_map_items: list[WidgetNode] = []
    tab_items: list[WidgetNode] = []
    alert_items: list[WidgetNode] = []
    outliner_items: list[WidgetNode] = []
    all_narratives: list[str] = []
    shortcuts: list[str] = []
    anchor_id = hud_buckets[0][0].container_id

    if structured_summary:
        resource_items.append(
            WidgetNode(
                widget_id=anchor_id ^ 0x48D0,
                name="hud_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Riepilogo HUD: {structured_summary}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="resources",
            )
        )

    topbar_nodes: list[RawNode] = []
    for c, nodes in hud_buckets:
        if c.root_name == "ingame_topbar":
            topbar_nodes.extend(nodes)

    pause_state_txt = ""
    for _c, b_nodes in hud_buckets:
        for n in b_nodes:
            if n.name == "paused_by_player_text_used_by_tutorial" and n.label.strip():
                pause_state_txt = clean_jomini_text(n.label)
                break
        if pause_state_txt:
            break

    res_anchors: dict[str, RawNode] = {}
    treasury_sub_btns: list[RawNode] = []
    mil_anchor: RawNode | None = None
    domain_anchor: RawNode | None = None
    for n in topbar_nodes:
        if not n.interactive:
            continue
        lp = n.path.lower()
        if "/tutorial_highlight_resources_bar/" in lp:
            if "/treasury/" in lp and "/cpdxguiflowcontainer/" in lp:
                treasury_sub_btns.append(n)
                continue
            for rk, _rlbl in _HUD_RES_ORDER:
                if (f"/{rk}/" in lp or lp.endswith(f"/{rk}")) and rk not in res_anchors:
                    res_anchors[rk] = n
                    break
        elif "/resources/spendables/military/" in lp:
            if "/domain_limit/" in lp and domain_anchor is None:
                domain_anchor = n
            elif "/domain_limit/" not in lp and mil_anchor is None:
                mil_anchor = n

    emitted_res_btn_ids: set[int] = set()
    for idx_rk, (rk, rlbl) in enumerate(_HUD_RES_ORDER):
        anchor_n = res_anchors.get(rk)
        text_summary = _extract_resource_pair(topbar_nodes, f"/{rk}/", f"{rlbl}:")
        if anchor_n is not None:
            emitted_res_btn_ids.add(anchor_n.widget_id)
            final_lbl = text_summary or rlbl
            resource_items.append(node_to_widget(anchor_n, "resources", final_lbl))
            if rk == "treasury":
                for sbtn in treasury_sub_btns:
                    emitted_res_btn_ids.add(sbtn.widget_id)
                    if sbtn.name == "transfer_gold_to_treasury_button_tutorial_uses_this":
                        slbl = "Trasferisci oro in Tesoreria"
                    else:
                        slbl = "Estrai oro dalla Tesoreria"
                    resource_items.append(node_to_widget(sbtn, "resources", slbl))
        elif text_summary:
            resource_items.append(
                WidgetNode(
                    widget_id=(anchor_id ^ (0x5100 + idx_rk)),
                    name=f"hud_res_{rk}",
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=text_summary,
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="resources",
                )
            )

    if topbar_nodes:
        is_merc, mil_a, mil_b = _extract_military_or_merchant_summary(topbar_nodes)
        if mil_anchor is not None or mil_a or mil_b:
            if is_merc:
                mp = []
                if mil_a:
                    mp.append(f"Competitività {mil_a}")
                if mil_b:
                    mp.append(f"Rotte {mil_b}")
                mil_lbl = f"Commercio: {', '.join(mp)}" if mp else "Commercio e Rotte"
            else:
                mil_lbl = f"Forza Militare: {mil_a}" if mil_a else "Forza Militare"
            if mil_anchor is not None:
                emitted_res_btn_ids.add(mil_anchor.widget_id)
                resource_items.append(node_to_widget(mil_anchor, "resources", mil_lbl))
            else:
                resource_items.append(
                    WidgetNode(
                        widget_id=anchor_id ^ 0x5180,
                        name="hud_military_summary",
                        class_name="SummaryLabel",
                        kind=WidgetKind.LABEL,
                        label=mil_lbl,
                        enabled=True,
                        visible=True,
                        interactive=False,
                        zone_key="resources",
                    )
                )
        dom_txt = ""
        for n in topbar_nodes:
            if n.kind == WidgetKind.LABEL and n.label.strip() and "/domain_limit/" in n.path.lower():
                dom_txt = clean_jomini_text(n.label)
                break
        if domain_anchor is not None or dom_txt:
            dom_lbl = f"Limite Dominio: {dom_txt}" if dom_txt else "Limite Dominio"
            if domain_anchor is not None:
                emitted_res_btn_ids.add(domain_anchor.widget_id)
                resource_items.append(node_to_widget(domain_anchor, "resources", dom_lbl))
            else:
                resource_items.append(
                    WidgetNode(
                        widget_id=anchor_id ^ 0x5181,
                        name="hud_domain_summary",
                        class_name="SummaryLabel",
                        kind=WidgetKind.LABEL,
                        label=dom_lbl,
                        enabled=True,
                        visible=True,
                        interactive=False,
                        zone_key="resources",
                    )
                )

    for c, nodes in hud_buckets:
        shortcuts.extend(c.active_shortcuts)
        is_outliner_root = c.root_name in ("outliner_window", "hud_outliner", "hud_ruler_objective")
        for n in nodes:
            if n.kind == WidgetKind.LABEL and n.label.strip():
                all_narratives.append(n.label)
            if n.widget_id in emitted_res_btn_ids:
                continue
            low_p = n.path.lower()
            low_n = n.name.lower()
            # Suppress raw orphan resource/military numbers even when include_labels=True
            if n.kind == WidgetKind.LABEL and (
                "/tutorial_highlight_resources_bar/" in low_p
                or "/resources/spendables/military/" in low_p
                or n.name == "paused_by_player_text_used_by_tutorial"
            ):
                continue
            if not is_primary_meaningful(n, include_labels or is_outliner_root):
                continue

            if is_outliner_root or any(
                k in low_p for k in ("/outliner_window/", "/hud_outliner/")
            ):
                if low_n == "players_header":
                    pl_lbl = clean_jomini_text(n.label)
                    if not pl_lbl or pl_lbl.lower().startswith(("opzione ", "pulsante ", "option ", "button ")):
                        pl_lbl = "Giocatori connessi"
                    outliner_items.append(node_to_widget(n, "outliner", pl_lbl))
                else:
                    outliner_items.append(node_to_widget(n, "outliner"))
            elif "observer_status" in low_p and low_n == "cancel_button":
                ruler_map_items.append(node_to_widget(n, "ruler_and_map", "Esci da modalità osservatore"))
            elif "multiplayer_paused_by_player" in low_p and n.kind == WidgetKind.LABEL and n.label.strip():
                time_ctrl_items.append(node_to_widget(n, "time_and_controls"))
            elif "main_tabs" in low_p or low_n.startswith("tab_") or n.kind == WidgetKind.TAB:
                raw_tab_lbl = clean_jomini_text(n.label)
                tab_fb = resolve_path_fallback(n.path)
                if n.interactive and raw_tab_lbl.isascii() and raw_tab_lbl.isdigit() and int(raw_tab_lbl) > 0 and tab_fb:
                    base_fb, sep_fb, rest_fb = tab_fb.partition(" (")
                    fmt_tab = f"{base_fb}, {raw_tab_lbl} novità ({rest_fb}" if sep_fb else f"{tab_fb} ({raw_tab_lbl} novità)"
                    tab_items.append(node_to_widget(n, "main_tabs", fmt_tab))
                else:
                    tab_items.append(node_to_widget(n, "main_tabs"))
            elif (
                c.root_name == "action_items"
                or low_n
                in (
                    "suggestions_button",
                    "action_icon",
                    "open_diarchy_tutorial_uses_this",
                    "voting_session_item",
                    "situation_banner_item",
                    "struggle_banner_tutorial_uses_this",
                    "dynastic_cycle_highlight",
                    "situation_group_banner_item",
                )
                or any(
                    k in low_p
                    for k in (
                        "alert_items",
                        "/wars/",
                        "player_schemes",
                        "involved_activity",
                        "player_inspirations",
                        "task_contracts",
                        "hud_situations_tutorial_uses_this",
                        "action_item",
                    )
                )
            ):
                if n.name == "action_icon" and "/diplomatic_items/" in low_p and not n.label.strip():
                    alert_items.append(node_to_widget(n, "alerts_and_wars", "Offerta diplomatica"))
                else:
                    alert_items.append(node_to_widget(n, "alerts_and_wars"))
            elif c.root_name == "bottom_bar" or "map_mode_" in low_p:
                if n.kind == WidgetKind.PORTRAIT and not n.label.strip():
                    ruler_map_items.append(node_to_widget(n, "ruler_and_map", "Ritratto Sovrano Giocatore"))
                elif n.kind == WidgetKind.BUTTON_GROUP and "/bottom_left_bar/" in low_p and not n.label.strip():
                    ruler_map_items.append(node_to_widget(n, "ruler_and_map", "Titolo Primario del Sovrano"))
                else:
                    ruler_map_items.append(node_to_widget(n, "ruler_and_map"))
            elif n.name == "play_pause_button_tutorial_uses_this":
                date_lbl = clean_jomini_text(n.label) or "Data e Pausa"
                if pause_state_txt and pause_state_txt.lower() not in date_lbl.lower():
                    date_lbl = f"{date_lbl}, {pause_state_txt}"
                time_ctrl_items.append(node_to_widget(n, "time_and_controls", date_lbl))
            else:
                time_ctrl_items.append(node_to_widget(n, "time_and_controls"))

    time_ctrl_items.sort(
        key=lambda w: (
            0 if w.name == "play_pause_button_tutorial_uses_this" else (1 if w.name.startswith("speed_") else 2),
            *reading_order_key(w, row_tol_px=ROW_SORT_TOL_CARD_PX),
        )
    )
    sort_by_reading_order(ruler_map_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    tab_items.sort(key=lambda w: (w.sort_y, w.sort_x))
    sort_by_reading_order(alert_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    outliner_items.sort(
        key=lambda w: (
            0 if ("army" in w.path.lower() or "armies" in w.path.lower() or "army" in w.name.lower() or "armat" in w.label.lower()) else 1,
            *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX),
        )
    )

    zones: list[ScreenZone] = []
    if resource_items:
        zones.append(make_zone("resources", "Risorse del Sovrano", resource_items))
    if time_ctrl_items:
        zones.append(make_zone("time_and_controls", "Tempo, Velocità e Strumenti", time_ctrl_items))
    if ruler_map_items:
        zones.append(make_zone("ruler_and_map", "Sovrano, Stile di Vita e Mappa", ruler_map_items))
    if tab_items:
        zones.append(make_zone("main_tabs", "Schede Principali", tab_items))
    if alert_items:
        zones.append(make_zone("alerts_and_wars", "Avvisi, Suggerimenti e Guerre", alert_items))
    if outliner_items:
        zones.append(make_zone("outliner", "Outliner e Coda Costruzioni", outliner_items))
    if not zones:
        return None

    narratives = dedupe_texts(all_narratives)
    return ScreenDialog(
        dialog_id=anchor_id,
        screen_key="hud_panel",
        title="Pannello HUD e Outliner",
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name="hud_panel",
        summary_text=structured_summary or ", ".join(narratives[:6]),
        active_shortcuts=map_shortcuts(tuple(shortcuts)),
    )


_DIPLOMACY_PLUS_RE = re.compile(r"\+\d+")
_DIPLOMACY_ITEM_INDEXED_RE = re.compile(r"\[(\d+)\]")
_LEADING_WARSCORE_PCT_RE = re.compile(r"^([+-]?\d{1,3}%)(?=\s*(?:[,;:]|$))")
_SIGNED_WARSCORE_PCT_RE = re.compile(r"(?:^|[\s,:])([+-]\d{1,3}%)(?=$|[,;:])")
_TRAILING_WARSCORE_PCT_RE = re.compile(r"(?:^|[,;:])\s*([+-]?\d{1,3}%)\s*$")
_GENERIC_DIPLOMACY_LABEL_RE = re.compile(r"\brelazione diplomatica(?:\s+\d+)?\b", re.IGNORECASE)
_WAR_TEXT_RE = re.compile(
    r"\b(?:in guerra|at war|punteggio di guerra|war score|sta attaccando|si sta difendendo|"
    r"la guerra è iniziata|attacking|defending|war started|guerra di|guerra per|"
    r"guerra santa|crociata|crusade|jihad)\b",
    re.IGNORECASE,
)
_EXCLUSIVE_NON_WAR_MARKERS: tuple[str, ...] = ("tregua", "truce", "ostaggio", "hostage")
_ALLY_NON_WAR_RE = re.compile(r"\b(?:alleanza|alliance|alleat[aeio]|ally|allied)\b", re.IGNORECASE)
_WAR_WORD_RE = re.compile(r"\b(?:guerra|crociata|jihad|war)\b", re.IGNORECASE)
_COAT_OF_ARMS_SUFFIX_RE = re.compile(r"\.\s*stemma\s*:.*$", re.IGNORECASE | re.DOTALL)


def _diplomacy_item_prefix(lp: str) -> str:
    """Return indexed diplomacy item container prefix (compact grid only), else empty string."""
    marker = "/diplomacy_items/"
    idx = lp.rfind(marker)
    if idx < 0:
        return ""
    after = idx + len(marker)
    slash = lp.find("/", after)
    segment = lp[after:] if slash < 0 else lp[after:slash]
    if not _DIPLOMACY_ITEM_INDEXED_RE.search(segment):
        return ""
    return lp[: after + len(segment)]


def _is_character_war_node(
    raw: RawNode,
    lp: str,
    warscore_by_prefix: dict[str, str],
    window_action_names: set[str] | frozenset[str] = frozenset(),
) -> bool:
    """Return True when a diplomacy node represents an active war."""
    if not _is_character_diplomacy_node(raw, lp, window_action_names):
        return False
    if _format_diplomacy_widget_label(raw, lp):
        return False
    if raw.name == "warscore":
        return True
    prefix = _diplomacy_item_prefix(lp)
    if prefix and prefix in warscore_by_prefix:
        return True
    cleaned_lbl = clean_jomini_text(raw.label)
    combined = f"{cleaned_lbl} {clean_jomini_text(raw.static_tooltip)}".casefold()
    if any(m in combined for m in _EXCLUSIVE_NON_WAR_MARKERS):
        return False
    if _WAR_TEXT_RE.search(combined):
        return True
    if _ALLY_NON_WAR_RE.search(combined):
        return False
    return "/diplomacy_items/" in lp and bool(_SIGNED_WARSCORE_PCT_RE.search(cleaned_lbl))


def _truncate_word_boundary(text: str, max_len: int = 90) -> str:
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rstrip()
    space_idx = cut.rfind(" ")
    if space_idx >= max_len // 2:
        cut = cut[:space_idx].rstrip(" ,;:-")
    return cut


def _format_character_war_label(
    raw: RawNode,
    lp: str,
    warscore_by_prefix: dict[str, str],
) -> str:
    """Format clear Italian label for an active war node (including absorbed warscore)."""
    cleaned_lbl = clean_jomini_text(raw.label)
    if raw.name == "warscore":
        if not cleaned_lbl:
            return ""
        if cleaned_lbl.casefold().startswith("punteggio guerra"):
            return cleaned_lbl
        return f"Punteggio guerra: {cleaned_lbl}"

    prefix = _diplomacy_item_prefix(lp)
    score = warscore_by_prefix.get(prefix, "") if prefix else ""
    score_span: tuple[int, int] | None = None
    if not score:
        m_lead = _LEADING_WARSCORE_PCT_RE.match(cleaned_lbl)
        if m_lead:
            score = m_lead.group(1)
            score_span = m_lead.span(1)
        else:
            m_trail = _TRAILING_WARSCORE_PCT_RE.search(cleaned_lbl)
            if m_trail:
                score = m_trail.group(1)
                score_span = m_trail.span(1)
            else:
                m_signed = _SIGNED_WARSCORE_PCT_RE.search(cleaned_lbl)
                if m_signed:
                    score = m_signed.group(1)
                    score_span = m_signed.span(1)

    if score_span is not None:
        desc_from_label = cleaned_lbl[: score_span[0]] + cleaned_lbl[score_span[1] :]
        desc_from_label = _GENERIC_DIPLOMACY_LABEL_RE.sub("", desc_from_label)
    else:
        desc_from_label = _GENERIC_DIPLOMACY_LABEL_RE.sub("", cleaned_lbl)
        if score:
            desc_from_label = re.sub(
                rf"(?<![\d+-]){re.escape(score)}(?!\d)",
                "",
                desc_from_label,
                count=1,
            )
    desc_from_label = " ".join(desc_from_label.replace(",", " ").replace(";", " ").replace(":", " ").replace(" - ", " ").split()).strip(" ,;:-")

    if desc_from_label:
        desc = desc_from_label
    else:
        raw_tip = _COAT_OF_ARMS_SUFFIX_RE.sub("", str(raw.static_tooltip or "")).strip()
        first_line = ""
        for line in raw_tip.replace("\r\n", "\n").split("\n"):
            cleaned_line = clean_jomini_text(line)
            if cleaned_line:
                first_line = cleaned_line
                break
        if not first_line or first_line.casefold().startswith("stemma:"):
            desc = "Guerra in corso"
        else:
            desc = _truncate_word_boundary(first_line, 90)

    if not _WAR_WORD_RE.search(desc):
        desc = f"Guerra: {desc}"
    if score and f"punteggio {score}".casefold() not in desc.casefold():
        desc = f"{desc}, punteggio {score}"
    return desc


def _is_character_diplomacy_node(
    raw: RawNode,
    lp: str,
    window_action_names: set[str] | frozenset[str],
) -> bool:
    """Return True when a node belongs to the character_window diplomacy section."""
    if raw.kind == WidgetKind.TAB or raw.name in window_action_names:
        return False
    if raw.name == "warscore":
        return True
    return (
        "/diplomacy_items/" in lp
        or "/diplomacy_expanded/" in lp
        or "/diplomacy/" in lp
        or lp.endswith("/diplomacy")
    )


def _format_diplomacy_widget_label(raw: RawNode, lp: str) -> str:
    """Format clear Italian label for the diplomacy expand header (preserving absorbed +N)."""
    cleaned = clean_jomini_text(raw.label)
    if raw.kind == WidgetKind.BUTTON and "/diplomacy_expanded/" not in lp:
        low = cleaned.casefold()
        if low in ("diplomazia", "cv_diplomacy") or low.startswith(("diplomazia,", "diplomazia ")):
            plus_m = _DIPLOMACY_PLUS_RE.search(cleaned)
            if plus_m:
                return f"Diplomazia ({plus_m.group(0)} rapporti): espandi o comprimi elenco completo"
            return "Diplomazia: espandi o comprimi elenco completo"
    return ""


def classify_character_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify F1 Character Window with structured identity/skills/resources cards, diplomacy, and vassals."""
    cname = label_by_name(raw_nodes, "character_name").rstrip(", ")
    cage = label_by_name(raw_nodes, "character_age")
    chealth = label_by_name(raw_nodes, "character_health_icon")
    csexuality = label_by_name(raw_nodes, "character_sexuality_icon")
    crel = label_by_name(raw_nodes, "character_relation_to_you")
    raw_op = next(
        (
            clean_jomini_text(n.label)
            for n in raw_nodes
            if "tutorial_highlight_main_character_button" in n.path.lower()
            and n.name == "tutorial_highlight_character_view_opinion"
            and n.label.strip()
        ),
        "",
    )
    op_val = re.sub(r"^\s*opinione\s*:\s*", "", raw_op, flags=re.IGNORECASE).strip() if raw_op else ""
    opinion_summary = f"Sua opinione verso di te: {op_val}" if op_val else ""
    cai = label_by_name(raw_nodes, "ai_personality").lstrip(" •·-").strip()
    ctitle = label_by_name(raw_nodes, "character_title")
    cgov = label_by_name(raw_nodes, "government_type")
    cdread = label_by_name(raw_nodes, "total_dread")
    cprowess = label_by_name(raw_nodes, "prowess_value")
    cgold = label_by_name(raw_nodes, "total_gold")
    cpres = label_by_name(raw_nodes, "prestige")
    cpiety = label_by_name(raw_nodes, "piety")
    cstr = label_by_name(raw_nodes, "military_total_strength")
    cdom = label_by_name(raw_nodes, "domain_limit")

    house = next(
        (
            clean_jomini_text(n.label)
            for n in raw_nodes
            if not n.interactive and "char_view_house_area" in n.path.lower() and n.label.strip()
        ),
        "",
    )
    faith_culture = [
        clean_jomini_text(n.label)
        for n in raw_nodes
        if n.interactive and "faith_and_culture" in n.path.lower() and n.label.strip()
    ]
    skills = [
        clean_jomini_text(n.label)
        for n in raw_nodes
        if n.name == "skill_value" and n.label.strip()
    ]

    id_parts = [
        p
        for p in (
            cname,
            f"Età {cage}" if cage else "",
            chealth,
            csexuality,
            crel,
            opinion_summary,
            f"Personalità {cai}" if cai else "",
            ctitle,
            cgov,
        )
        if p
    ]
    if house:
        id_parts.append(f"Casata {house}")
    if faith_culture:
        id_parts.append(" / ".join(dict.fromkeys(faith_culture)))

    skill_parts = [f"{k} {v}" for k, v in zip(_CHARACTER_SKILLS_ORDER, skills)]
    if cprowess:
        skill_parts.append(f"Prodezza {cprowess}")
    if cdread:
        skill_parts.append(f"Terrore {cdread}")

    res_parts = [
        p
        for p in (
            f"Oro {cgold}" if cgold else "",
            f"Prestigio {cpres}" if cpres else "",
            f"Pietà {cpiety}" if cpiety else "",
            f"Soldati {cstr}" if cstr else "",
            f"Dominio {cdom}" if cdom else "",
        )
        if p
    ]

    summary_sections = []
    if id_parts:
        summary_sections.append(", ".join(id_parts))
    if skill_parts:
        summary_sections.append("Abilità: " + ", ".join(skill_parts))
    if res_parts:
        summary_sections.append("Risorse: " + ", ".join(res_parts))
    summary_text = ". ".join(summary_sections) or SCREEN_TITLES["character_window"]

    trait_summary_names: list[str] = []
    seen_trait_low: set[str] = set()
    for en in enriched_nodes:
        if en.name != "trait_icon" or "/characters_grid/" in en.path.lower():
            continue
        tl = clean_jomini_text(en.label)
        if not tl or re.match(r"^tratto(?:\s+personalità)?\s+\d+", tl, flags=re.IGNORECASE):
            continue
        tlow = tl.lower()
        if tlow not in seen_trait_low:
            seen_trait_low.add(tlow)
            trait_summary_names.append(tl)

    stats_items: list[WidgetNode] = []
    for idx_card, (cname_id, prefix, vals) in enumerate(
        (
            ("char_identity_card", "Identità", id_parts),
            ("char_skills_card", "Abilità", skill_parts),
            ("char_resources_card", "Risorse", res_parts),
            ("char_traits_card", "Tratti", trait_summary_names),
        )
    ):
        if vals:
            stats_items.append(
                WidgetNode(
                    widget_id=container.container_id ^ (0xC100 + idx_card),
                    name=cname_id,
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=f"{prefix}: {', '.join(vals)}",
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="stats_and_traits",
                )
            )

    tab_items: list[WidgetNode] = []
    active_war_items: list[WidgetNode] = []
    diplomacy_items: list[WidgetNode] = []
    key_ties_items: list[WidgetNode] = []
    vassal_items: list[WidgetNode] = []
    relation_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    window_action_names = {
        "button_pin",
        "button_me",
        "button_back",
        "button_close",
        "open_barbershop",
        "open_memories",
        "open_focus_button",
        "open_inventory",
        "open_kill_list",
        "open_royal_court",
        "realm_shield",
    }

    warscore_by_prefix: dict[str, str] = {}
    for rn in raw_nodes:
        if rn.name == "warscore":
            ws_txt = clean_jomini_text(rn.label)
            prefix = _diplomacy_item_prefix(rn.path.lower())
            if ws_txt and prefix:
                warscore_by_prefix[prefix] = ws_txt

    interactive_war_prefixes: set[str] = set()
    if warscore_by_prefix:
        for en in enriched_nodes:
            en_lp = en.path.lower()
            en_prefix = _diplomacy_item_prefix(en_lp)
            if (
                en_prefix in warscore_by_prefix
                and en.interactive
                and is_primary_meaningful(en, include_labels)
                and _is_character_diplomacy_node(en, en_lp, window_action_names)
                and not _format_diplomacy_widget_label(en, en_lp)
            ):
                interactive_war_prefixes.add(en_prefix)

    vassals_tab_node = next(
        (
            n
            for n in raw_nodes
            if n.kind == WidgetKind.TAB and n.name in ("vassals_button", "subordinates_button")
        ),
        None,
    )
    vassals_tab_active = bool(
        (vassals_tab_node is not None and vassals_tab_node.selected)
        or any(
            (
                "/subjects/" in n.path.lower()
                or "/subordinates/" in n.path.lower()
                or n.name in ("vassal_sort_options", "subordinate_sort_options")
            )
            for n in raw_nodes
        )
    )

    for n in enriched_nodes:
        lp = n.path.lower()
        if (
            "tutorial_highlight_main_character_button" in lp
            and n.name == "tutorial_highlight_character_view_opinion"
            and n.label.strip()
        ):
            if opinion_summary:
                stats_items.append(node_to_widget(n, "stats_and_traits", "Dettaglio opinione, premi Invio o Diviso"))
            continue
        if n.name == "character_relation_to_you" and n.label.strip():
            if n.static_tooltip.strip() or include_labels:
                stats_items.append(node_to_widget(n, "stats_and_traits"))
            continue
        if (
            _is_character_diplomacy_node(n, lp, window_action_names)
            and n.name == "warscore"
            and not n.interactive
            and n.label.strip()
        ):
            if _diplomacy_item_prefix(lp) in interactive_war_prefixes:
                continue
            ws_txt = clean_jomini_text(n.label)
            if ws_txt:
                active_war_items.append(
                    node_to_widget(n, "active_wars", _format_character_war_label(n, lp, warscore_by_prefix))
                )
            continue
        if (
            vassals_tab_active
            and n.kind == WidgetKind.LABEL
            and not n.interactive
            and n.label.strip()
            and any(seg in lp for seg in ("/subjects/", "/subordinates/", "/character_list/", "/characters_grid/"))
        ):
            v_lbl = clean_jomini_text(n.label)
            if len(v_lbl) >= 3 and any(ch.isalpha() for ch in v_lbl):
                vassal_items.append(node_to_widget(n, "vassals"))
            continue

        if not is_primary_meaningful(n, include_labels):
            continue
        if n.kind == WidgetKind.TAB:
            tab_items.append(node_to_widget(n, "tabs"))
        elif n.name in window_action_names:
            action_items.append(node_to_widget(n, "window_actions"))
        elif "tutorial_highlight_main_character_button" in lp and n.interactive and n.kind == WidgetKind.PORTRAIT:
            base_lbl = clean_jomini_text(n.label) or (f"Ritratto: {cname}" if cname else "Ritratto personaggio selezionato")
            if "interazioni" not in base_lbl.lower():
                base_lbl = f"{base_lbl}, Shift più Invio per interazioni"
            stats_items.append(node_to_widget(n, "stats_and_traits", base_lbl))
        elif "/characters_grid/" in lp and (n.name in ("trait_icon", "rite_button") or n.kind == WidgetKind.BUTTON_GROUP):
            grid_detail_items.append(node_to_widget(n, "character_grid_details"))
        elif _is_character_diplomacy_node(n, lp, window_action_names):
            if _is_character_war_node(n, lp, warscore_by_prefix, window_action_names):
                active_war_items.append(
                    node_to_widget(n, "active_wars", _format_character_war_label(n, lp, warscore_by_prefix))
                )
            else:
                diplomacy_items.append(node_to_widget(n, "diplomacy", _format_diplomacy_widget_label(n, lp)))
        elif n.name == "trait_icon" or any(
            seg in lp for seg in ("/skills_culture_religion/", "/name_and_traits/", "/char_view_titles/", "/char_view_house_area/")
        ):
            stats_items.append(node_to_widget(n, "stats_and_traits"))
        elif any(
            seg in lp
            for seg in (
                "/liege_etc_area/",
                "/suzerain/",
                "/religious_superior/",
                "/host/",
                "/imprisoned_by/",
                "/hostage_home_court/",
                "/heir_player/",
                "/heir_primary/",
            )
        ):
            kw = node_to_widget(n, "key_ties")
            if n.kind == WidgetKind.PORTRAIT and n.character_age is not None:
                kw = replace(kw, label=inject_age_into_label(kw.label, n.character_age))
            key_ties_items.append(kw)
        elif vassals_tab_active and (
            n.name in ("vassal_sort_options", "subordinate_sort_options")
            or any(seg in lp for seg in ("/subjects/", "/subordinates/", "/character_list/", "/characters_grid/"))
        ):
            vw = node_to_widget(n, "vassals")
            if n.kind == WidgetKind.PORTRAIT and n.character_age is not None:
                vw = replace(vw, label=inject_age_into_label(vw.label, n.character_age))
            vassal_items.append(vw)
        elif any(
            seg in lp
            for seg in (
                "/family/",
                "/relations/",
                "/court/",
                "/subjects/",
                "/subordinates/",
                "/children/",
                "/siblings/",
                "/consorts/",
                "/secondary_widget/",
                "/character_list/",
                "/characters_grid/",
                "/main_characters/",
            )
        ):
            rw = node_to_widget(n, "relations_and_court")
            if n.kind == WidgetKind.PORTRAIT and n.character_age is not None:
                rw = replace(rw, label=inject_age_into_label(rw.label, n.character_age))
            relation_items.append(rw)
        else:
            stats_items.append(node_to_widget(n, "stats_and_traits"))

    tab_items.sort(key=lambda w: w.sort_x)

    sort_by_reading_order(active_war_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(diplomacy_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(key_ties_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(vassal_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(relation_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    unified_list_items: list[WidgetNode] = [replace(w, zone_key="relations_and_court") for w in tab_items]
    if vassals_tab_active:
        unified_list_items.extend(replace(w, zone_key="relations_and_court") for w in vassal_items)
    unified_list_items.extend(replace(w, zone_key="relations_and_court") for w in relation_items)
    active_tab_w = next((w for w in tab_items if w.selected and w.label.strip()), None)
    unified_list_title = (
        f"Scheda Elenco ({active_tab_w.label.strip()})"
        if active_tab_w is not None
        else "Famiglia, Corte, Relazioni e Sudditi"
    )

    if active_war_items:
        war_cnt = len(active_war_items)
        war_note = "In guerra (1 conflitto)" if war_cnt == 1 else f"In guerra ({war_cnt} conflitti)"
        if "in guerra" not in summary_text.lower():
            summary_text = f"{war_note}. {summary_text}"
        for idx_s, sw in enumerate(stats_items):
            if sw.name == "char_identity_card" and "in guerra" not in sw.label.lower():
                stats_items[idx_s] = replace(sw, label=f"{sw.label}, {war_note}")
                break

    zones: list[ScreenZone] = []
    if stats_items:
        zones.append(make_zone("stats_and_traits", "Sintesi, Tratti e Statistiche", stats_items))
    if active_war_items:
        zones.append(make_zone("active_wars", "Guerre e Conflitti in Corso", active_war_items))
    if diplomacy_items:
        zones.append(make_zone("diplomacy", "Diplomazia e Alleanze", diplomacy_items))
    if key_ties_items:
        zones.append(make_zone("key_ties", "Legami Chiave, Sovrano ed Eredi", key_ties_items))
    if unified_list_items:
        zones.append(make_zone("relations_and_court", unified_list_title, unified_list_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Tratti, Casata e Fede Elenco", grid_detail_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="character_window",
        subject_char_id=container.subject_char_id,
        title=cname or SCREEN_TITLES["character_window"],
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _extract_my_realm_income_table(raw_nodes: tuple[RawNode, ...]) -> tuple[str, set[int]]:
    """Pair income and levy column headers (Vassalli, Tributari, Dominio) with their 6 values."""
    lbl_nodes = [
        (idx, clean_jomini_text(n.label))
        for idx, n in enumerate(raw_nodes)
        if n.kind == WidgetKind.LABEL and n.label.strip()
    ]
    start_pos = next(
        (pos for pos, (_, txt) in enumerate(lbl_nodes) if "le tue entrate" in txt.lower()),
        -1,
    )
    if start_pos < 0:
        return "", set()
    tail = lbl_nodes[start_pos:]
    if len(tail) < 10:
        return "", set()
    headers = [txt for _, txt in tail[1:4]]
    vals = [txt for _, txt in tail[4:10]]
    if len(headers) != 3 or len(vals) != 6:
        return "", set()
    used_idxs = {idx for idx, _ in tail[:10]}
    inc = ", ".join(f"{h} {v}" for h, v in zip(headers, vals[:3]))
    lev = ", ".join(f"{h} {v}" for h, v in zip(headers, vals[3:6]))
    return f"Entrate: {inc}; Leve: {lev}", used_idxs


def _enhance_my_realm_items(
    raw_nodes: tuple[RawNode, ...],
    content_items: list[WidgetNode],
) -> list[WidgetNode]:
    """Label standalone CoA button groups and drop redundant trade-market badges in my_realm_window."""
    realm_name = label_by_name(raw_nodes, "realm_name")
    out: list[WidgetNode] = []
    for w in content_items:
        low_lbl = w.label.strip().lower()
        if w.name == "tutorial_highlight_control":
            county_prefix = ""
            if w.client_point is not None:
                c_lbls = sorted(
                    (
                        rn
                        for rn in raw_nodes
                        if not rn.interactive
                        and rn.kind == WidgetKind.LABEL
                        and rn.name != "tutorial_highlight_control"
                        and rn.client_point is not None
                        and abs(rn.client_point.y - w.client_point.y) <= 85.0
                        and rn.client_point.x <= w.client_point.x
                        and ("/county_group/" in rn.path.lower() or "/county_group[" in rn.path.lower() or rn.client_point.y < w.client_point.y - 8.0)
                    ),
                    key=lambda rn: (abs(rn.client_point.y - w.client_point.y), rn.client_point.x),
                )
                for rn in c_lbls:
                    cand = clean_jomini_text(rn.label)
                    if cand and any(ch.isalpha() for ch in cand) and not cand.lower().startswith("controllo"):
                        county_prefix = cand.split(",", 1)[0].strip()
                        break
            val_txt = clean_jomini_text(w.label)
            if val_txt and "controllo" in val_txt.lower():
                ctrl_lbl = val_txt
            elif county_prefix and val_txt:
                ctrl_lbl = f"Controllo {county_prefix}: {val_txt}"
            elif val_txt:
                ctrl_lbl = f"Controllo contea: {val_txt}"
            else:
                ctrl_lbl = f"Controllo {county_prefix}" if county_prefix else "Controllo contea"
            out.append(replace(w, label=ctrl_lbl, has_tooltip=True))
            continue
        if w.kind == WidgetKind.BUTTON_GROUP and (not low_lbl or low_lbl.startswith("opzione ")):
            lp = w.path.lower()
            if "/trade_market_heading_tutorial_uses_this/" in lp:
                continue
            if "/header/" in lp:
                out.append(replace(w, label=f"Stemma Reame: {realm_name}" if realm_name else "Stemma Reame"))
                continue
            if ("/county_group/" in lp or "/county_group[" in lp) and w.client_point is not None:
                row_lbls = sorted(
                    (
                        rn
                        for rn in raw_nodes
                        if not rn.interactive
                        and rn.kind == WidgetKind.LABEL
                        and ("/county_group/" in rn.path.lower() or "/county_group[" in rn.path.lower())
                        and rn.client_point is not None
                        and abs(rn.client_point.y - w.client_point.y) <= 65.0
                        and rn.client_point.x > w.client_point.x
                    ),
                    key=lambda rn: (round(rn.client_point.y / ROW_SORT_TOL_STANDARD_PX), rn.client_point.x),
                )
                uniq = list(dict.fromkeys(clean_jomini_text(rn.label) for rn in row_lbls if clean_jomini_text(rn.label)))
                out.append(replace(w, label=f"Stemma Contea: {', '.join(uniq)}" if uniq else "Stemma Contea"))
                continue
            row_lbls = []
            if w.client_point is not None:
                row_lbls = sorted(
                    (
                        rn
                        for rn in raw_nodes
                        if not rn.interactive
                        and rn.kind == WidgetKind.LABEL
                        and rn.client_point is not None
                        and abs(rn.client_point.y - w.client_point.y) <= 45.0
                        and rn.client_point.x > w.client_point.x
                    ),
                    key=lambda rn: (round(rn.client_point.y / ROW_SORT_TOL_STANDARD_PX), rn.client_point.x),
                )
            uniq = list(dict.fromkeys(clean_jomini_text(rn.label) for rn in row_lbls if clean_jomini_text(rn.label)))
            out.append(replace(w, label=f"Stemma Titolo: {', '.join(uniq)}" if uniq else "Stemma Titolo"))
            continue
        out.append(w)
    return out


def _extract_panel_info_summary(root_name: str, raw_nodes: tuple[RawNode, ...], title: str) -> str:
    """Collect informative status/header lines for gameplay panels, skipping bare header echo."""
    title_low = title.strip().lower()
    raw_title = clean_jomini_text(label_by_name(raw_nodes, "header_text")).lower()
    income_line = ""
    skip_idxs: set[int] = set()
    if root_name == "my_realm_window":
        income_line, skip_idxs = _extract_my_realm_income_table(raw_nodes)

    info_lines: list[str] = []
    seen: set[str] = set()
    for idx, n in enumerate(raw_nodes):
        if idx in skip_idxs:
            continue
        is_ctrl_summary = root_name == "my_realm_window" and n.name == "tutorial_highlight_control" and bool(n.label.strip())
        if not is_ctrl_summary and (n.kind != WidgetKind.LABEL or not n.label.strip()):
            continue
        cleaned = clean_jomini_text(n.label)
        if is_ctrl_summary and "controllo" not in cleaned.lower():
            cleaned = f"Controllo {cleaned}"
        if not cleaned or cleaned.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        low = cleaned.lower()
        if low in (title_low, raw_title) and n.name == "header_text":
            continue
        if cleaned in ("+", "-", ":", "0") and len(cleaned) == 1:
            continue
        low_path = n.path.lower()
        if ("scrollbar" in low_path or "/slider/" in low_path) and _RE_INT_OR_PLUSMINUS.match(cleaned):
            continue
        if low not in seen:
            seen.add(low)
            info_lines.append(cleaned)
        if len(info_lines) >= 10:
            break
    if income_line:
        info_lines.append(income_line)
    if root_name == "decisions_view" and len(info_lines) <= 1:
        return ""
    return ", ".join(info_lines)


def _enhance_menatarms_items(
    container_id: int,
    raw_nodes: tuple[RawNode, ...],
    content_items: list[WidgetNode],
) -> tuple[list[WidgetNode], str]:
    """Label Selected Men-at-Arms recruitment button clearly and surface its unit stats."""
    selected_unit = ""
    for w in content_items:
        if w.name == "select" and w.selected and w.label.strip():
            selected_unit = w.label.split(",", 1)[0].strip()
            break

    stat_texts: list[str] = []
    seen_stat: set[str] = set()
    for n in raw_nodes:
        if "/selected_maa/" not in n.path.lower() or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        txt = clean_jomini_text(n.label)
        if txt and txt.lower() not in seen_stat:
            seen_stat.add(txt.lower())
            stat_texts.append(txt)

    updated: list[WidgetNode] = []
    inserted_card = False
    stats_card_label = f"Dettagli reggimento: {', '.join(stat_texts)}" if stat_texts else ""
    for w in content_items:
        lp = w.path.lower()
        if "/selected_maa/" in lp and w.kind == WidgetKind.BUTTON:
            if stats_card_label and not inserted_card:
                updated.append(
                    WidgetNode(
                        widget_id=container_id ^ 0x4AA0,
                        name="selected_maa_card",
                        class_name="SummaryLabel",
                        kind=WidgetKind.LABEL,
                        label=stats_card_label,
                        enabled=True,
                        visible=True,
                        interactive=False,
                        zone_key="main",
                    )
                )
                inserted_card = True
            lbl = w.label.strip()
            if lbl and not lbl.lower().startswith(("recluta", "crea")):
                prefix = f"Recluta {selected_unit}" if selected_unit else "Recluta reggimento"
                w = replace(w, label=f"{prefix}: {lbl}")
        updated.append(w)
    if stats_card_label and not inserted_card:
        updated.append(
            WidgetNode(
                widget_id=container_id ^ 0x4AA0,
                name="selected_maa_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=stats_card_label,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            )
        )
    return updated, stats_card_label


def _classify_encyclopedia(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
) -> ScreenDialog:
    """Classify jomini_encyclopedia exposing article titles+bodies even when include_labels=False."""
    title = SCREEN_TITLES.get(container.root_name) or label_by_name(raw_nodes, "header_text", "title") or "Enciclopedia"

    # Extract article entries inside scrollable /current/ or /entries/
    entry_items: list[WidgetNode] = []
    cur_title_node: RawNode | None = None
    cur_body_parts: list[str] = []

    def _flush_entry() -> None:
        nonlocal cur_title_node, cur_body_parts
        if cur_title_node is None and not cur_body_parts:
            return
        ref = cur_title_node or raw_nodes[0]
        etitle = clean_jomini_text(cur_title_node.label) if cur_title_node else ""
        ebody = ". ".join(cur_body_parts)
        full_lbl = f"{etitle}: {ebody}" if (etitle and ebody) else (etitle or ebody)
        if full_lbl:
            entry_items.append(
                WidgetNode(
                    widget_id=ref.widget_id,
                    name="encyclopedia_entry",
                    class_name="SummaryLabel",
                    kind=WidgetKind.LABEL,
                    label=full_lbl,
                    enabled=True,
                    visible=True,
                    interactive=False,
                    zone_key="entries",
                    scrollable=True,
                    sort_y=ref.sort_y,
                    sort_x=ref.sort_x,
                )
            )
        cur_title_node = None
        cur_body_parts = []

    for n in raw_nodes:
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        lp = n.path.lower()
        if "/search_controls/" in lp or n.name == "header_text":
            continue
        if not (n.name in ("title", "body") or "/current/" in lp or n.scrollable):
            continue
        cleaned = clean_jomini_text(n.label)
        if not cleaned or cleaned.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if n.name == "title":
            _flush_entry()
            cur_title_node = n
        elif cur_title_node is not None:
            if cleaned not in cur_body_parts:
                cur_body_parts.append(cleaned)
        else:
            cur_title_node = n
    _flush_entry()

    cat_items: list[WidgetNode] = []
    search_items: list[WidgetNode] = []
    history_btns: list[RawNode] = []
    action_items: list[WidgetNode] = []
    extra_items: list[WidgetNode] = []

    for n in enriched_nodes:
        lp = n.path.lower()
        ln = n.name.lower()
        if ln == "select_page":
            cat_items.append(replace(node_to_widget(n, "categories"), kind=WidgetKind.TAB))
        elif n.interactive and "/search_controls/" in lp and not n.name and not n.label.strip():
            history_btns.append(n)
        elif not is_primary_meaningful(n, False):
            continue
        elif n.kind == WidgetKind.EDIT or ln in ("search_input", "search", "search_for_input", "reset_input") or "/search_controls/" in lp:
            search_items.append(node_to_widget(n, "search_and_filters"))
        elif n.name in ("button_close", "close_button", "button_back", "back_button"):
            action_items.append(node_to_widget(n, "window_actions"))
        else:
            extra_items.append(node_to_widget(n, "entries"))

    if history_btns:
        history_btns.sort(key=lambda b: b.sort_x)
        hist_labels = ("Pagina precedente cronologia", "Pagina successiva cronologia")
        for idx_h, hb in enumerate(history_btns):
            hlbl = hist_labels[idx_h] if idx_h < len(hist_labels) else f"Cronologia ricerca {idx_h + 1}"
            search_items.append(node_to_widget(hb, "search_and_filters", hlbl))

    entry_items.extend(extra_items)
    cat_items.sort(key=lambda w: w.sort_y)
    sort_by_reading_order(search_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if entry_items:
        zones.append(make_zone("entries", "Voci Enciclopedia", entry_items))
    if cat_items:
        zones.append(make_zone("categories", "Categorie Enciclopedia", cat_items))
    if search_items:
        zones.append(make_zone("search_and_filters", "Ricerca e Cronologia", search_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    narratives = extract_narrative_texts(raw_nodes)
    summary = entry_items[0].label[:280] if entry_items else title
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name or "jomini_encyclopedia",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=summary,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


_RE_GENERIC_OPTION_GP = re.compile(r"^opzione\s+\d+$", re.IGNORECASE)
_GP_WIN_ACTION_NAMES: frozenset[str] = frozenset(
    {
        "button_close",
        "close_button",
        "button_back",
        "back_button",
        "button_pin",
        "button_me",
        "button_go_to",
        "button_next",
        "confirm_button",
        "accept_button",
        "cancel_button",
    }
)


def _strip_arrows_gp(text: str) -> str:
    txt = (text or "").strip()
    for arr in ("-" + ">", "<" + "-", chr(0x2192), chr(0x2190)):
        if arr in txt:
            txt = txt.replace(arr, ", ")
    return re.sub(r"\s*,\s*,+", ", ", re.sub(r"\s+", " ", txt)).strip(" ,;")


def _resolve_gp_widget_label(w: WidgetNode, default_prefix: str, counters: dict[str, int]) -> WidgetNode:
    lbl = _strip_arrows_gp(clean_jomini_text(w.label))
    is_missing_or_generic = w.interactive and ((not lbl) or bool(_RE_GENERIC_OPTION_GP.match(lbl)))
    if not is_missing_or_generic:
        return w if lbl == w.label else replace(w, label=lbl)
    tip = _strip_arrows_gp(clean_jomini_text(w.tooltip))
    if tip and not _RE_GENERIC_OPTION_GP.match(tip):
        if len(tip) > 120:
            tip = tip[:120].rsplit(" ", 1)[0].strip(" ,;:") + "..."
        return replace(w, label=tip)
    idx = counters.get(default_prefix, 0) + 1
    counters[default_prefix] = idx
    return replace(w, label=f"{default_prefix} {idx}")


def _make_gp_summary_card(container_id: int, info_summary: str, zone_key: str) -> WidgetNode:
    return WidgetNode(
        widget_id=container_id ^ 0x5110,
        name="panel_summary_card",
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=f"Riepilogo: {info_summary}",
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
    )


def _classify_menatarms_view(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    info_summary: str,
) -> ScreenDialog:
    main_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if info_summary:
        main_items.append(_make_gp_summary_card(container.container_id, info_summary, "main"))

    counters: dict[str, int] = {}
    soldiers_idx = 0
    seen_soldiers = False
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        lp = w.path.lower()
        ln = w.name.lower()
        ll = w.label.lower()
        if "/soldiers/" in lp:
            seen_soldiers = True
        if not w.scrollable and (w.name in _GP_WIN_ACTION_NAMES or ll in ("chiudi", "indietro", "annulla")):
            action_items.append(replace(w, zone_key="window_actions"))
            continue
        if w.kind == WidgetKind.BUTTON and ((not ll) or bool(_RE_GENERIC_OPTION_GP.match(ll))):
            tip = _strip_arrows_gp(clean_jomini_text(w.tooltip))
            tip_low = tip.lower()
            if tip and not _RE_GENERIC_OPTION_GP.match(tip):
                if any(tok in tip_low for tok in ("aumenta", "increase")):
                    lbl = "Aumenta dimensione reggimento"
                elif any(tok in tip_low for tok in ("riduc", "diminu", "decrease")):
                    lbl = "Riduci dimensione reggimento"
                elif any(tok in tip_low for tok in ("distrugg", "sciogl", "destroy", "disband")):
                    lbl = "Sciogli o distruggi reggimento"
                else:
                    lbl = tip[:120]
                main_items.append(replace(w, label=lbl))
            elif "/soldiers/" in lp:
                if "button_primary" in lp:
                    lbl = "Aumenta dimensione reggimento"
                elif "button_standard" in lp:
                    lbl = "Riduci dimensione reggimento"
                else:
                    soldiers_idx += 1
                    lbl = f"Modifica dimensione reggimento {soldiers_idx}"
                main_items.append(replace(w, label=lbl))
            elif "button_cancel" in lp or "button_cancel" in ln or "/hbox/button_round" in lp or "destroy" in lp or "disband" in ln or (
                seen_soldiers and "/maa_location/" not in lp and "origin" not in lp and not ln
            ):
                main_items.append(replace(w, label="Sciogli o distruggi reggimento"))
            elif "/maa_location/" in lp or "origin" in lp or "location" in ln:
                main_items.append(replace(w, label="Cambia provincia di stazionamento"))
            else:
                main_items.append(_resolve_gp_widget_label(w, "Azione reggimento", counters))
        else:
            main_items.append(_resolve_gp_widget_label(w, "Dettaglio reggimento", counters))

    if main_items and main_items[0].name == "panel_summary_card":
        head, tail = main_items[:1], main_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        main_items = head + tail
    else:
        sort_by_reading_order(main_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Dettaglio e Gestione Reggimento", main_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_knight_view(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    info_summary: str,
) -> ScreenDialog:
    main_items: list[WidgetNode] = []
    knights_items: list[WidgetNode] = []
    perm_items: list[WidgetNode] = []
    accolade_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if info_summary:
        main_items.append(_make_gp_summary_card(container.container_id, info_summary, "main"))

    counters: dict[str, int] = {}
    skill_btn_idx = 0
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        lp = w.path.lower()
        ln = w.name.lower()
        ll = w.label.lower()

        if "/knight_permissions/" in lp or ln == "knight_permissions":
            tip = _strip_arrows_gp(clean_jomini_text(w.tooltip))
            tip_low = tip.lower()
            if w.name in _GP_WIN_ACTION_NAMES or ll in ("chiudi", "close"):
                perm_items.append(replace(w, label="Chiudi permessi cavalieri", zone_key="knight_permissions"))
            elif "decrease_skill" in lp or "increase_skill" in lp or (
                w.kind == WidgetKind.BUTTON and ((not ll) or bool(_RE_GENERIC_OPTION_GP.match(ll)))
            ):
                if tip and not _RE_GENERIC_OPTION_GP.match(tip):
                    if any(tok in tip_low for tok in ("riduc", "decrease", "meno")):
                        lbl = "Riduci soglia abilità marziale"
                    elif any(tok in tip_low for tok in ("aument", "increase", "più")):
                        lbl = "Aumenta soglia abilità marziale"
                    else:
                        lbl = tip[:120]
                elif "decrease_skill" in lp or ("prowess" in lp and skill_btn_idx == 0) or (skill_btn_idx == 0 and "/button_round" in lp):
                    skill_btn_idx += 1
                    lbl = "Riduci soglia abilità marziale"
                elif "increase_skill" in lp or ("prowess" in lp and skill_btn_idx == 1) or (skill_btn_idx == 1 and "/button_round" in lp):
                    skill_btn_idx += 1
                    lbl = "Aumenta soglia abilità marziale"
                else:
                    lbl = _resolve_gp_widget_label(w, "Permesso cavaliere", counters).label
                perm_items.append(replace(w, label=lbl, zone_key="knight_permissions"))
            else:
                resolved = _resolve_gp_widget_label(w, "Permesso cavaliere", counters)
                perm_items.append(replace(resolved, zone_key="knight_permissions"))
            continue

        if not w.scrollable and (w.name in _GP_WIN_ACTION_NAMES or ll in ("chiudi", "indietro", "annulla")):
            action_items.append(replace(w, zone_key="window_actions"))
        elif w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in ln or k in lp for k in ("filter", "search", "sort")):
            filter_items.append(replace(_resolve_gp_widget_label(w, "Filtro cavalieri", counters), zone_key="search_and_filters"))
        elif any(k in lp or k in ln for k in ("/accolades_box", "/active_accolades", "/other_accolade_slots", "available_accolade")):
            accolade_items.append(replace(_resolve_gp_widget_label(w, "Slot onorificenza", counters), zone_key="accolades"))
        elif any(k in lp for k in ("/knights/", "/characters_grid/")):
            knights_items.append(replace(_resolve_gp_widget_label(w, "Cavaliere", counters), zone_key="knights_list"))
        else:
            if w.shortcut_hint == "knight_permissions" and ((not ll) or bool(_RE_GENERIC_OPTION_GP.match(ll))):
                main_items.append(replace(w, label="Apri permessi cavalieri", zone_key="main"))
            else:
                main_items.append(replace(_resolve_gp_widget_label(w, "Azione cavalieri", counters), zone_key="main"))

    if main_items and main_items[0].name == "panel_summary_card":
        head, tail = main_items[:1], main_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        main_items = head + tail
    else:
        sort_by_reading_order(main_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(knights_items, row_tol_px=ROW_SORT_TOL_CARD_PX)
    sort_by_reading_order(perm_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(accolade_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Riepilogo Cavalieri e Azioni", main_items))
    if knights_items:
        zones.append(make_zone("knights_list", "Elenco Cavalieri", knights_items))
    if perm_items:
        zones.append(make_zone("knight_permissions", "Permessi e Requisiti Cavalieri", perm_items))
    if accolade_items:
        zones.append(make_zone("accolades", "Onorificenze e Campioni", accolade_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_levy_view(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    info_summary: str,
) -> ScreenDialog:
    main_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if info_summary:
        main_items.append(_make_gp_summary_card(container.container_id, info_summary, "main"))
    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        if not w.scrollable and (w.name in _GP_WIN_ACTION_NAMES or w.label.lower() in ("chiudi", "indietro", "annulla")):
            action_items.append(replace(w, zone_key="window_actions"))
        else:
            main_items.append(_resolve_gp_widget_label(w, "Dettaglio coscritti", counters))

    if main_items and main_items[0].name == "panel_summary_card":
        head, tail = main_items[:1], main_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        main_items = head + tail
    else:
        sort_by_reading_order(main_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Riepilogo e Dettagli Coscritti", main_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


_RE_COUNCIL_INDEXED_WIDGET = re.compile(r"^cpdxguiwidget\[\d+\]$")
_RE_COUNCIL_SEAT_SLUG = re.compile(r"[^a-z0-9]+")

_COUNCIL_ROLE_TOKENS_GC: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "vescovo_suffraganeo",
        "Vescovo Suffraganeo",
        (
            "vescovo suffraganeo",
            "arcivescovo",
            "cappellano di corte",
            "cappellano",
            "sacerdote del reame",
            "realm priest",
            "court chaplain",
            "vescovo",
            "patriarca",
            "sacerdotessa",
            "sacerdote",
            "sciamano",
            "rabbino",
            "volva",
            "mobed",
            "dastur",
            "godi",
            "purohita",
            "mufti",
            "imam",
        ),
    ),
    ("capo_delle_spie", "Capo delle Spie", ("capo delle spie", "maestro delle spie", "censore imperiale", "spymaster")),
    ("amministratore", "Amministratore", ("amministratore", "steward", "tesoriere", "ministro delle entrate")),
    ("cancelliere", "Cancelliere", ("cancelliere", "chancellor", "primo ministro")),
    ("maresciallo", "Maresciallo", ("gran maresciallo", "maresciallo", "marshal", "ministro della guerra")),
    (
        "coniuge",
        "Coniuge",
        (
            "moglie principale",
            "prima moglie",
            "primary spouse",
            "coniuge",
            "consorte",
            "spouse",
            "moglie",
            "marito",
            "wife",
            "husband",
        ),
    ),
    ("reggente", "Reggente", ("reggente", "regent", "visir", "vizier", "diarch", "diarca")),
    ("kurultai", "Kurultai", ("kurultai",)),
    ("ministro", "Ministro", ("ministro", "minister")),
)

_COUNCIL_MISSING_TOKENS: tuple[str, ...] = (
    "councillor_missing_spouse",
    "councillor_missing_vizier",
    "councillor_liege_missing_spouse",
    "councillor_liege_missing_vizier",
    "nessun coniuge",
    "coniuge assente",
    "nessun visir",
    "visir assente",
    "no spouse",
    "no vizier",
)


def extract_council_card_key(path: str) -> str:
    """Return the structural card prefix inside council_window, or '' when absent."""
    lp = (path or "").lower()
    if "/council_window/" not in lp:
        return ""
    parts = [p for p in lp.split("/") if p]
    start_idx = -1
    for i, seg in enumerate(parts):
        if seg in ("my_council", "council_refresh", "kurultai_council_first"):
            start_idx = i + 1
            break
    if start_idx < 0:
        return ""
    for i in range(start_idx, len(parts)):
        seg = parts[i]
        if seg == "tutorial_court_chaplain" or _RE_COUNCIL_INDEXED_WIDGET.match(seg):
            return "/" + "/".join(parts[: i + 1])
    return ""


def _match_council_role_gc(text: str) -> tuple[str, str] | None:
    low = (text or "").lower()
    if not low:
        return None
    for role_key, role_title, tokens in _COUNCIL_ROLE_TOKENS_GC:
        if any(tok in low for tok in tokens):
            return role_key, role_title
    return None


def _is_celestial_ministry_btn(w: WidgetNode, tip_low: str) -> bool:
    if any(
        tok in tip_low
        for tok in (
            "ministero celeste",
            "celestial ministry",
            "celestial_ministry",
            "validinteractions",
            "interactions with minister",
            "interazioni con il ministro",
        )
    ):
        return True
    if w.kind == WidgetKind.BUTTON and w.label.strip().isdigit() and (
        "minister" in tip_low or "ministro" in tip_low or "celestial" in tip_low
    ):
        return True
    return "/celestial_ministry" in (w.path or "").lower()


def _is_council_task_node(w: WidgetNode, lp: str, ln: str, ll: str) -> bool:
    return (
        "/council_position_tasks/" in lp
        or "/potential_council_position_tasks/" in lp
        or ln in ("locked_council_task", "potential_task")
        or ll.startswith("incarico ")
    )


def _format_council_task_widget(w: WidgetNode, raw_node: RawNode, counters: dict[str, int]) -> WidgetNode:
    resolved_task = _resolve_gp_widget_label(w, "Incarico Consiglio", counters)
    raw_src = (raw_node.static_tooltip or w.tooltip or "").strip()
    first_raw_line = raw_src.splitlines()[0].strip() if raw_src else ""
    raw_tip = _strip_arrows_gp(clean_jomini_text(first_raw_line))
    if raw_tip and not _RE_GENERIC_OPTION_GP.match(raw_tip):
        brief_tip = raw_tip
        if ". " in brief_tip and len(brief_tip) > 90:
            brief_tip = brief_tip.split(". ", 1)[0].strip()
        if len(brief_tip) > 90:
            brief_tip = brief_tip[:87].rstrip(" ,;:") + "..."
        if brief_tip and brief_tip.lower() not in resolved_task.label.lower():
            resolved_task = replace(resolved_task, label=f"{resolved_task.label}: {brief_tip}")
    lbl = resolved_task.label
    if w.selected and "attivo" not in lbl.lower():
        lbl = f"{lbl} (attivo)"
    elif not w.enabled and "non disponibile" not in lbl.lower() and "bloccato" not in lbl.lower():
        lbl = f"{lbl} (non disponibile)"
    return replace(resolved_task, label=lbl, zone_key="entity_focus")


def _clean_council_head(text: str) -> str:
    head = (text or "").strip()
    if head.lower().startswith("consigliere:"):
        head = head[len("consigliere:") :].strip()
    head = head.split(",", 1)[0].strip()
    if head.endswith("(seggio vacante)"):
        head = head[: -len("(seggio vacante)")].strip()
    return head


def _extract_active_council_task_name(tasks: list[WidgetNode]) -> str:
    """Return the cleaned name of the currently active task for any councillor."""
    for t in tasks:
        if not t.selected:
            continue
        lbl = _strip_arrows_gp(clean_jomini_text(t.label))
        lbl = re.sub(r"\s*\(attivo\)\s*$", "", lbl, flags=re.IGNORECASE).strip()
        lbl = re.sub(r"^incarico(?:\s+consiglio)?(?:\s+\d+)?\s*:\s*", "", lbl, flags=re.IGNORECASE).strip()
        if ":" in lbl:
            head, tail = lbl.split(":", 1)
            if head.strip() and not re.fullmatch(r"incarico(?:\s+consiglio)?(?:\s+\d+)?", head.strip(), flags=re.IGNORECASE):
                lbl = head.strip()
            else:
                lbl = tail.strip()
        if not lbl or re.fullmatch(r"incarico(?:\s+consiglio)?(?:\s+\d+)?", lbl, flags=re.IGNORECASE):
            tip_lines = (t.tooltip or "").splitlines()
            first_tip = _strip_arrows_gp(clean_jomini_text(tip_lines[0])) if tip_lines else ""
            lbl = re.sub(r"\s*\(attivo\)\s*$", "", first_tip, flags=re.IGNORECASE).strip()
        if lbl:
            return lbl
    return ""


def _classify_council_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    info_summary: str,
) -> ScreenDialog:
    # Pre-register missing spouse/vizier cards in tree order so they keep their exact seat slot.
    raw_texts_by_card: dict[str, list[RawNode]] = {}
    cards_order: list[str] = []
    cards: dict[str, dict[str, Any]] = {}

    def _ensure_card(key: str) -> dict[str, Any]:
        if key not in cards:
            cards_order.append(key)
            cards[key] = {
                "key": key,
                "portrait": None,
                "is_blank_seat": False,
                "is_liege_blank": False,
                "tasks": [],
                "assist_toggles": [],
                "seat_actions": [],
                "realm_actions": [],
                "other_items": [],
                "role_hint": "",
                "has_signal": False,
            }
        return cards[key]

    for rn in raw_nodes:
        ck = extract_council_card_key(rn.path)
        if not ck:
            continue
        rlp = rn.path.lower()
        if (
            not rn.interactive
            and rn.label.strip()
            and "/council_position_tasks/" not in rlp
            and "/potential_council_position_tasks/" not in rlp
        ):
            raw_texts_by_card.setdefault(ck, []).append(rn)
            tlow = clean_jomini_text(rn.label).lower()
            if any(tok in tlow for tok in _COUNCIL_MISSING_TOKENS):
                _ensure_card(ck)["has_signal"] = True

    tab_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    counters: dict[str, int] = {}

    # Collect card buckets preserving tree order. For synthetic fixtures without [k] indices,
    # fall back to matching role names or attaching trailing controls to the preceding card.
    last_synthetic_key = ""
    synth_idx = 0
    role_to_card_key: dict[str, str] = {}

    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "councillors")
        lp = w.path.lower()
        ln = w.name.lower()
        ll = w.label.lower()
        tip_low = (n.static_tooltip or w.tooltip or "").lower()

        if not w.scrollable and (
            w.name in _GP_WIN_ACTION_NAMES
            or ll in ("chiudi", "indietro", "annulla")
            or tip_low in ("chiudi", "close", "close_tooltip")
            or "close_tooltip" in tip_low
        ):
            action_items.append(replace(_resolve_gp_widget_label(w, "Chiudi", counters), zone_key="window_actions"))
            continue
        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(_resolve_gp_widget_label(w, "Scheda Consiglio", counters), zone_key="tabs"))
            continue

        is_task = _is_council_task_node(w, lp, ln, ll)
        is_ministry = _is_celestial_ministry_btn(w, tip_low)
        is_blank_seat = "councillor_portrait_blank" in lp or "councillor_portrait_blank" in ln
        is_liege_blank = "councillor_portrait_blank_liege" in lp or "councillor_portrait_blank_liege" in ln
        is_portrait = (
            w.kind == WidgetKind.PORTRAIT
            or "/councillor_portrait" in lp
            or is_blank_seat
        )
        is_seat_action = is_ministry or ln in ("replace", "leave")
        is_realm = ln == "councillor_realm"
        is_show_tasks_toggle = "/show_tasks" in lp or ln == "show_tasks"

        card_key = extract_council_card_key(w.path)
        if not card_key:
            # Fallback for synthetic fixtures without indexed layout containers.
            if is_portrait or ll.startswith("consigliere"):
                synth_idx += 1
                card_key = f"__synth_{synth_idx}"
                last_synthetic_key = card_key
                rm = _match_council_role_gc(w.label) or _match_council_role_gc(w.tooltip)
                if rm:
                    role_to_card_key.setdefault(rm[0], card_key)
            else:
                rm = _match_council_role_gc(w.label) or _match_council_role_gc(n.static_tooltip or w.tooltip)
                if rm and rm[0] in role_to_card_key:
                    card_key = role_to_card_key[rm[0]]
                elif last_synthetic_key:
                    card_key = last_synthetic_key
                else:
                    synth_idx += 1
                    card_key = f"__synth_{synth_idx}"
                    last_synthetic_key = card_key

        card = _ensure_card(card_key)

        if is_task:
            card["has_signal"] = True
            card["tasks"].append(_format_council_task_widget(w, n, counters))
            continue

        if is_ministry:
            card["has_signal"] = True
            cnt_txt = w.label.strip()
            lbl = f"Apri Ministero Celeste ({cnt_txt})" if cnt_txt.isdigit() else "Apri Ministero Celeste"
            card["seat_actions"].append(replace(w, label=lbl, zone_key="entity_focus"))
            continue

        if is_portrait:
            card["has_signal"] = True
            card["is_blank_seat"] = card["is_blank_seat"] or is_blank_seat
            card["is_liege_blank"] = card["is_liege_blank"] or is_liege_blank
            lbl = _strip_arrows_gp(clean_jomini_text(w.label))
            if not lbl or _RE_GENERIC_OPTION_GP.match(lbl):
                tip = _strip_arrows_gp(clean_jomini_text(w.tooltip))
                if tip and not _RE_GENERIC_OPTION_GP.match(tip):
                    lbl = tip[:120]
                elif is_blank_seat:
                    lbl = "Seggio vacante"
                else:
                    lbl = _resolve_gp_widget_label(w, "Consigliere", counters).label
            if card["portrait"] is None:
                card["portrait"] = replace(w, label=lbl, zone_key="councillors")
            else:
                card["other_items"].append(replace(w, label=lbl, zone_key="entity_focus"))
            continue

        if is_seat_action:
            card["has_signal"] = True
            lbl = _strip_arrows_gp(clean_jomini_text(w.label))
            if not lbl or _RE_GENERIC_OPTION_GP.match(lbl):
                if ln == "leave":
                    lbl = "Lascia Consiglio"
                elif ln == "replace":
                    lbl = "Sostituisci consigliere"
                else:
                    lbl = _resolve_gp_widget_label(w, "Azione seggio", counters).label
            card["seat_actions"].append(replace(w, label=lbl, zone_key="entity_focus"))
            continue

        if is_realm:
            card["has_signal"] = True
            card["realm_actions"].append(w)
            continue

        if is_show_tasks_toggle:
            card["has_signal"] = True
            lbl = _strip_arrows_gp(clean_jomini_text(w.label))
            if not lbl or _RE_GENERIC_OPTION_GP.match(lbl):
                lbl = "Mostra o seleziona incarichi"
            card["assist_toggles"].append(replace(w, label=lbl, zone_key="entity_focus"))
            continue

        # Inside a known council card, an unnamed or task-labeled push button is the Spouse/Vizier/Kurultai
        # ShowHideTasks control (hbox_council_task_assist) or a secondary seat control.
        if w.kind == WidgetKind.BUTTON or w.kind == WidgetKind.TOGGLE:
            clean_lbl = _strip_arrows_gp(clean_jomini_text(w.label))
            if clean_lbl and _RE_GENERIC_OPTION_GP.match(clean_lbl):
                clean_lbl = ""
            if card_key.startswith("/") or "task" in lp or "incaric" in tip_low or w.selected:
                card["has_signal"] = True
                card["assist_toggles"].append(replace(w, label=clean_lbl, zone_key="entity_focus"))
                continue

        # Non-interactive labels inside a card (e.g. COUNCILLOR_MISSING_SPOUSE) or residual controls.
        lbl = _strip_arrows_gp(clean_jomini_text(w.label))
        if not lbl or _RE_GENERIC_OPTION_GP.match(lbl):
            tip = _strip_arrows_gp(clean_jomini_text(n.static_tooltip or w.tooltip))
            if tip and not _RE_GENERIC_OPTION_GP.match(tip):
                lbl = tip[:120]
            else:
                lbl = _resolve_gp_widget_label(w, "Azione consiglio", counters).label
        if any(tok in ll for tok in _COUNCIL_MISSING_TOKENS) or any(tok in tip_low for tok in _COUNCIL_MISSING_TOKENS):
            card["has_signal"] = True
        card["other_items"].append(replace(w, label=lbl, zone_key="entity_focus"))

    # Missing spouse/vizier cards were already registered in tree order above.

    councillor_items: list[WidgetNode] = []
    entity_details_list: list[tuple[str, tuple[WidgetNode, ...]]] = []
    used_group_keys: set[str] = set()
    synthetic_missing_id = -9000

    for card_idx, ck in enumerate(cards_order):
        card = cards[ck]
        if not card["has_signal"]:
            continue

        raw_card_texts = raw_texts_by_card.get(ck, [])
        portrait: WidgetNode | None = card["portrait"]
        is_blank_seat: bool = card["is_blank_seat"]
        is_liege_blank: bool = card["is_liege_blank"]
        tasks: list[WidgetNode] = card["tasks"]
        assist_toggles: list[WidgetNode] = card["assist_toggles"]
        seat_actions: list[WidgetNode] = card["seat_actions"]
        realm_actions: list[WidgetNode] = card["realm_actions"]
        other_items: list[WidgetNode] = card["other_items"]

        # Extract role, name, skill, opinion, status badges, and active task info from raw card labels.
        role_title = ""
        char_name = ""
        info_parts: list[str] = []
        status_badges: list[str] = []
        seen_parts_low: set[str] = set()
        missing_label = ""
        for rn in raw_card_texts:
            txt = clean_jomini_text(rn.label)
            if not txt:
                continue
            tlow = txt.lower()
            if any(tok in tlow for tok in _COUNCIL_MISSING_TOKENS):
                missing_label = txt
                continue
            if rn.name in ("church_approval_icon", "powerful_vassal") or tlow in (
                "approva i templi",
                "non approva i templi",
                "vassallo potente",
            ):
                if tlow not in seen_parts_low:
                    seen_parts_low.add(tlow)
                    status_badges.append(txt)
                continue
            if tlow in seen_parts_low:
                continue
            if rn.name == "title" and not role_title:
                role_title = txt
                item_txt = txt
            elif rn.name == "skill_value":
                item_txt = f"abilità {txt}"
            elif "opinion" in rn.name.lower() or (txt[0:1] in "+-" and txt[1:].isdigit()):
                item_txt = f"opinione {txt}"
            elif rn.name == "location":
                item_txt = f"incarico su {txt}"
            elif rn.name == "eta":
                item_txt = f"tempo residuo {txt}"
            else:
                if role_title and not char_name and not txt.isdigit() and txt[0:1] not in "+-":
                    char_name = txt
                item_txt = txt
            seen_parts_low.add(tlow)
            info_parts.append(item_txt)

        # Fallback role/name extraction from portrait label (e.g. enriched rows or synthetic fixtures).
        p_head = _clean_council_head(portrait.label) if portrait is not None else ""
        if not role_title and p_head and p_head.lower() not in ("consigliere", "seggio vacante"):
            role_title = p_head
        if not char_name and portrait is not None and "," in portrait.label:
            second = portrait.label.split(",", 1)[1].split(",", 1)[0].strip()
            if second and not second.lower().startswith(("abilità", "opinione", "incarico", "tempo", "seggio")):
                char_name = second

        # Check active assist task label (for Spouse/Vizier/Kurultai collapsed toggle).
        assist_current_task = ""
        for tg in assist_toggles:
            tl = (tg.label or "").strip()
            if tl and tl.lower() != "mostra o seleziona incarichi" and not tl.lower().startswith(("cambia incarico", "chiudi selezione")):
                assist_current_task = tl
                break

        # Detect missing spouse / vizier static card with no portrait and no controls.
        if portrait is None and not tasks and not assist_toggles and not seat_actions and not realm_actions and missing_label:
            role_matched = _match_council_role_gc(role_title) or _match_council_role_gc(missing_label)
            g_lbl = role_title or (role_matched[1] if role_matched else "Coniuge")
            base_gk = f"council_{role_matched[0]}" if role_matched else f"council_seat_{card_idx}"
            gk = base_gk if base_gk not in used_group_keys else f"{base_gk}_{card_idx}"
            used_group_keys.add(gk)
            synthetic_missing_id -= 1
            summary_lbl = f"{g_lbl}, assente" if "assent" not in missing_label.lower() else missing_label
            councillor_items.append(
                WidgetNode(
                    widget_id=synthetic_missing_id,
                    name="council_missing_seat",
                    class_name="CPdxGuiTextbox",
                    kind=WidgetKind.LABEL,
                    label=summary_lbl,
                    zone_key="councillors",
                    interactive=False,
                    enabled=False,
                    path=f"{ck}/missing_seat" if ck.startswith("/") else f"/{container.root_name}/missing_seat_{card_idx}",
                    group_key=gk,
                    group_label=g_lbl,
                )
            )
            continue

        # Determine stable group_key and human-readable group_label.
        role_probe = " ".join(x for x in (role_title, p_head, *(rn.label for rn in raw_card_texts[:3])) if x)
        role_matched = _match_council_role_gc(role_probe)
        if not role_matched and ck.startswith("/"):
            for sa in seat_actions:
                role_matched = _match_council_role_gc(sa.label)
                if role_matched:
                    break
        g_label = role_title or p_head or (role_matched[1] if role_matched else f"Consigliere {card_idx + 1}")
        if role_matched:
            base_gk = f"council_{role_matched[0]}"
        elif ck.startswith("/"):
            slug = _RE_COUNCIL_SEAT_SLUG.sub("_", ck.rsplit("/", 1)[-1]).strip("_")
            base_gk = f"council_seat_{card_idx}_{slug}" if slug else f"council_seat_{card_idx}"
        else:
            base_gk = f"council_seat_{card_idx}"
        gk = base_gk if base_gk not in used_group_keys else f"{base_gk}_{card_idx}"
        used_group_keys.add(gk)

        # Build the single uniform summary row in zone 'councillors'.
        anchor = portrait or (assist_toggles[0] if assist_toggles else None) or (tasks[0] if tasks else None) or (seat_actions[0] if seat_actions else None) or (realm_actions[0] if realm_actions else None) or (other_items[0] if other_items else None)
        if anchor is None:
            continue

        active_task_lbl = assist_current_task or _extract_active_council_task_name(tasks)
        if portrait is not None and portrait.label.startswith("Consigliere:") and not is_blank_seat:
            row_label = portrait.label
        elif is_blank_seat:
            base_role = role_title or p_head or g_label
            if base_role.lower() == "seggio vacante":
                base_role = g_label
            if is_liege_blank:
                row_label = f"Consigliere: {base_role}, seggio vacante"
            else:
                row_label = f"Consigliere: {base_role}, seggio vacante, premi Invio per nominare"
        elif info_parts:
            row_label = "Consigliere: " + ", ".join(info_parts[:8])
        else:
            row_parts = [g_label]
            if char_name and char_name.lower() != g_label.lower():
                row_parts.append(char_name)
            row_label = "Consigliere: " + ", ".join(row_parts)

        if not is_blank_seat:
            for badge in status_badges:
                if badge.lower() not in row_label.lower():
                    row_label = f"{row_label}, {badge}"
            if active_task_lbl and active_task_lbl.lower() not in row_label.lower():
                row_label = f"{row_label}, incarico {active_task_lbl}"

        if portrait is not None and not is_blank_seat and portrait.character_age is not None:
            row_label = inject_age_into_label(row_label, portrait.character_age)

        councillor_items.append(
            replace(
                anchor,
                label=row_label,
                zone_key="councillors",
                group_key=gk,
                group_label=g_label,
            )
        )

        # Build the ordered Master-Detail list for entity_focus (Control+RightArrow).
        # Order: 1) Tasks (or ShowHideTasks toggle for Spouse/Vizier/Kurultai), 2) Seat actions, 3) Character/Realm.
        detail_items: list[WidgetNode] = []
        tasks_expanded = bool(tasks and assist_toggles) or any(tg.selected for tg in assist_toggles)
        role_for_lbl = role_title or g_label
        short_person = char_name or (p_head if p_head and p_head != role_for_lbl else role_for_lbl)

        if assist_toggles and not tasks:
            # Collapsed Spouse/Vizier/Kurultai: explicit toggle as FIRST item.
            for tg in assist_toggles:
                raw_tg_lbl = (tg.label or "").strip()
                if raw_tg_lbl and raw_tg_lbl.lower() != "mostra o seleziona incarichi":
                    tg_lbl = f"Cambia incarico {role_for_lbl} (attuale: {raw_tg_lbl})"
                else:
                    tg_lbl = f"Cambia incarico {role_for_lbl}"
                detail_items.append(replace(tg, label=tg_lbl, zone_key="entity_focus", group_key=gk, group_label=g_label))
        else:
            # Regular councillor tasks or expanded Spouse/Vizier/Kurultai potential tasks.
            for t_item in tasks:
                detail_items.append(replace(t_item, zone_key="entity_focus", group_key=gk, group_label=g_label))
            if assist_toggles:
                for tg in assist_toggles:
                    tg_lbl = f"Chiudi selezione incarichi {role_for_lbl}" if tasks_expanded else f"Cambia incarico {role_for_lbl}"
                    detail_items.append(replace(tg, label=tg_lbl, zone_key="entity_focus", group_key=gk, group_label=g_label))

        # 2) Seat actions: replace, leave, celestial ministry.
        for sa in seat_actions:
            sa_lbl = sa.label
            if sa.name.lower() == "replace" and role_for_lbl.lower() not in sa_lbl.lower():
                sa_lbl = f"Sostituisci {role_for_lbl}"
            detail_items.append(replace(sa, label=sa_lbl, zone_key="entity_focus", group_key=gk, group_label=g_label))

        # 3) Character sheet portrait and realm CoA action.
        if portrait is not None and not is_blank_seat:
            detail_items.append(
                replace(
                    portrait,
                    label=f"Apri scheda personaggio: {short_person}",
                    zone_key="entity_focus",
                    group_key=gk,
                    group_label=g_label,
                )
            )
        for ra in realm_actions:
            ra_lbl = f"Azioni reame consigliere: {short_person}" if short_person else "Azioni reame consigliere"
            detail_items.append(replace(ra, label=ra_lbl, zone_key="entity_focus", group_key=gk, group_label=g_label))

        for oi in other_items:
            detail_items.append(replace(oi, zone_key="entity_focus", group_key=gk, group_label=g_label))

        if detail_items:
            entity_details_list.append((gk, tuple(detail_items)))

    # Preserve tree order for councillors (never sort by reading coordinates!).
    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if councillor_items:
        zones.append(make_zone("councillors", "Consiglieri", councillor_items))
    if tab_items:
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
        entity_details=tuple(entity_details_list),
    )


def _classify_potential_councillor_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    info_summary: str,
) -> ScreenDialog:
    main_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    if info_summary:
        main_items.append(_make_gp_summary_card(container.container_id, info_summary, "main"))

    counters: dict[str, int] = {}
    for n in enriched_nodes:
        if not is_primary_meaningful(n, include_labels):
            continue
        w = node_to_widget(n, "main")
        lp = w.path.lower()
        ln = w.name.lower()
        if not w.scrollable and (w.name in _GP_WIN_ACTION_NAMES or w.label.lower() in ("chiudi", "indietro", "annulla")):
            action_items.append(replace(w, zone_key="window_actions"))
        elif w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in ln or k in lp for k in ("filter", "search", "sort")):
            filter_items.append(replace(_resolve_gp_widget_label(w, "Filtro candidati", counters), zone_key="search_and_filters"))
        elif "/characters_grid/" in lp and (w.name in ("trait_icon", "rite_button") or w.kind == WidgetKind.BUTTON_GROUP):
            grid_detail_items.append(replace(_resolve_gp_widget_label(w, "Dettaglio candidato", counters), zone_key="character_grid_details"))
        else:
            main_items.append(replace(_resolve_gp_widget_label(w, "Candidato consiglio", counters), zone_key="main"))

    # Use card row tolerance (48px) so 110px tall candidate cards stay aligned with their Assign/Reassign button
    if main_items and main_items[0].name == "panel_summary_card":
        head, tail = main_items[:1], main_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_CARD_PX)
        main_items = head + tail
    else:
        sort_by_reading_order(main_items, row_tol_px=ROW_SORT_TOL_CARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Candidati al Consiglio", main_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Tratti, Casata e Fede Candidati", grid_detail_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_my_realm_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    info_summary: str,
) -> ScreenDialog:
    """Partition my_realm_window into canonical tabs and domain-specific zones."""
    base_items = [node_to_widget(n, "realm_overview") for n in enriched_nodes if is_primary_meaningful(n, include_labels)]
    enhanced_items = _enhance_my_realm_items(raw_nodes, base_items)

    tab_items: list[WidgetNode] = []
    overview_items: list[WidgetNode] = []
    domain_items: list[WidgetNode] = []
    vassal_items: list[WidgetNode] = []
    succession_items: list[WidgetNode] = []
    merchant_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    if info_summary:
        overview_items.append(_make_gp_summary_card(container.container_id, info_summary, "realm_overview"))

    subjects_filter_ys = [
        w.sort_y
        for w in enhanced_items
        if "/vassal_filters_container/" in w.path.lower() or w.name in ("government_filters_dropdown", "vassal_stance_filters_dropdown")
    ]
    subjects_filter_y = max(subjects_filter_ys) if subjects_filter_ys else None
    tab_subjects_active = any(
        w.kind == WidgetKind.TAB and w.selected and w.name == "tab_subjects"
        for w in enhanced_items
    )

    counters: dict[str, int] = {}
    for w in enhanced_items:
        lp = w.path.lower()
        ln = w.name.lower()
        ll = w.label.lower()

        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(_resolve_gp_widget_label(w, "Scheda reame", counters), zone_key="tabs"))
        elif not w.scrollable and (w.name in _GP_WIN_ACTION_NAMES or ll in ("chiudi", "indietro", "annulla")):
            action_items.append(replace(w, zone_key="window_actions"))
        elif (
            w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN)
            or "/vassal_filters_container/" in lp
            or any(
                k in ln or k in lp
                for k in (
                    "filter",
                    "search",
                    "sort",
                    "patron_beneficiary_sort_options",
                    "sort_order",
                    "government_filters_dropdown",
                    "vassal_stance_filters_dropdown",
                )
            )
        ):
            filter_items.append(replace(_resolve_gp_widget_label(w, "Filtro reame", counters), zone_key="search_and_filters"))
        elif "/tab_succession/" in lp or any(
            k in ln or k in lp
            for k in (
                "current_heir",
                "not_primary_heir",
                "heir_portrait",
                "heir_name",
                "heir_share",
                "heir_not_your_dynasty",
                "line_of_succession",
                "partition_share_box",
                "their_partition_share",
                "title_succession",
                "primary_title_election",
                "no_heir_warning",
                "vassal_stances_that_prefer",
            )
        ):
            succession_items.append(
                replace(_resolve_gp_widget_label(w, "Voce successione", counters), zone_key="succession_and_heirs")
            )
        elif any(
            k in ln or k in lp
            for k in (
                "merchant_company_",
                "company_size_levels",
                "merchant_domicile_",
                "merchant_patron_",
                "put_on_notice_interaction",
                "patron_request_interaction",
                "request_merchant_charter_interaction",
                "request_trade_monopoly_for_character_interaction",
            )
        ):
            merchant_items.append(
                replace(_resolve_gp_widget_label(w, "Voce mercantile", counters), zone_key="merchant_company")
            )
        elif "/county_group/" in lp or "/county_group[" in lp or w.name == "tutorial_highlight_control" or "/holding" in lp or "/barony" in lp:
            domain_items.append(replace(_resolve_gp_widget_label(w, "Contea dominio", counters), zone_key="domain_holdings"))
        elif (
            "/overlord/" not in lp
            and (
                any(
                    k in ln or k in lp
                    for k in (
                        "tutorial_highlight_vassal_limit",
                        "tutorial_highlight_vassal",
                        "tutorial_highlight_tributary",
                        "allegiance_flag",
                        "subject_modify_tributary_contract_interaction",
                        "/vassals",
                        "/subjects",
                        "/tributar",
                        "vassal_item",
                        "compact_vassal",
                    )
                )
                or (
                    (tab_subjects_active or subjects_filter_y is not None)
                    and (
                        w.kind == WidgetKind.PORTRAIT
                        or (subjects_filter_y is not None and w.sort_y > subjects_filter_y)
                    )
                )
            )
        ):
            vassal_items.append(
                replace(_resolve_gp_widget_label(w, "Vassallo o tributario", counters), zone_key="vassals_and_subjects")
            )
        else:
            overview_items.append(replace(_resolve_gp_widget_label(w, "Voce reame", counters), zone_key="realm_overview"))

    if overview_items and overview_items[0].name == "panel_summary_card":
        head, tail = overview_items[:1], overview_items[1:]
        sort_by_reading_order(tail, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
        overview_items = head + tail
    else:
        sort_by_reading_order(overview_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(domain_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(vassal_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(succession_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(merchant_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    zones: list[ScreenZone] = []
    if tab_items:
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if overview_items:
        zones.append(make_zone("realm_overview", "Sintesi Reame e Leggi", overview_items))
    if domain_items:
        zones.append(make_zone("domain_holdings", "Dominio e Contee", domain_items))
    if vassal_items:
        zones.append(make_zone("vassals_and_subjects", "Vassalli e Tributari", vassal_items))
    if succession_items:
        zones.append(make_zone("succession_and_heirs", "Successione ed Eredi", succession_items))
    if merchant_items:
        zones.append(make_zone("merchant_company", "Compagnia Mercantile e Patrocinio", merchant_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name,
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_court_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
    title: str,
    narratives: tuple[str, ...],
    info_summary: str,
) -> ScreenDialog:
    """Dedicated Master-Detail classifier for court_window (positions, courtiers/guests, prisoners)."""
    items = [node_to_widget(n, "main") for n in enriched_nodes if is_primary_meaningful(n, include_labels)]
    win_action_names = {
        "button_close",
        "close_button",
        "button_back",
        "back_button",
        "button_pin",
        "button_me",
        "button_go_to",
        "button_next",
        "confirm_button",
        "accept_button",
        "cancel_button",
    }
    mass_labels = {"ransom": "Riscatta tutti", "release": "Libera tutti", "execute": "Giustizia tutti"}

    salary_parts: list[str] = []
    seen_sal: set[str] = set()
    for rn in raw_nodes:
        if "/salaries_tutorial_uses_this/" in rn.path.lower() and not rn.interactive and rn.label.strip():
            st = clean_jomini_text(rn.label)
            if st and st.lower() not in seen_sal:
                seen_sal.add(st.lower())
                salary_parts.append(st)

    tab_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    content_items: list[WidgetNode] = []
    cp_nodes: list[WidgetNode] = []
    cp_insert_pos: int | None = None

    for w in items:
        lp = w.path.lower()
        ln = w.name.lower()
        ll = w.label.lower()
        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
        elif w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in ln or k in lp for k in ("filter", "search", "sort")):
            filter_items.append(replace(w, zone_key="search_and_filters"))
        elif not w.scrollable and (w.name in win_action_names or ll in ("chiudi", "indietro", "annulla")):
            action_items.append(replace(w, zone_key="window_actions"))
        elif "/characters_grid/" in lp and (w.name in ("trait_icon", "rite_button") or w.kind == WidgetKind.BUTTON_GROUP):
            grid_detail_items.append(replace(w, zone_key="character_grid_details"))
        elif "/court_position_items/" in lp:
            if cp_insert_pos is None:
                cp_insert_pos = len(content_items)
            cp_nodes.append(w)
        else:
            if ln in mass_labels and "/characters_grid/" not in lp:
                if not ll or ll in (
                    "ransom",
                    "release",
                    "execute",
                    "opzione",
                    "pulsante",
                    "riscatta prigioniero",
                    "libera prigioniero",
                    "giustizia prigioniero",
                ):
                    w = replace(w, label=mass_labels[ln])
            content_items.append(replace(w, zone_key="main"))

    entity_details_list: list[tuple[str, tuple[WidgetNode, ...]]] = []
    cp_main_items: list[WidgetNode] = []
    occupied_count = 0
    vacant_count = 0
    if cp_nodes:
        cp_cards: list[list[WidgetNode]] = []
        cur_card: list[WidgetNode] = []
        for cw in cp_nodes:
            is_anchor = cw.label.startswith("Posizione di Corte:") or cw.label.startswith("Posizione di Corte vacante:")
            if is_anchor and cur_card:
                cp_cards.append(cur_card)
                cur_card = []
            cur_card.append(cw)
        if cur_card:
            cp_cards.append(cur_card)

        for idx, seg in enumerate(cp_cards):
            anchor = next(
                (cw for cw in seg if cw.label.startswith("Posizione di Corte:") or cw.label.startswith("Posizione di Corte vacante:")),
                seg[0],
            )
            is_vacant = anchor.label.startswith("Posizione di Corte vacante:")
            gk = f"court_pos_{idx}"
            raw_head = anchor.label.split(":", 1)[1].strip() if ":" in anchor.label else anchor.label
            pos_name = raw_head.split(",", 1)[0].strip() or f"Posizione {idx + 1}"
            cp_main_items.append(replace(anchor, zone_key="main", group_key=gk, group_label=pos_name))

            detail_items: list[WidgetNode] = []
            if is_vacant:
                vacant_count += 1
                for cw in seg:
                    if cw is not anchor and cw.name.lower() == "automate_position":
                        detail_items.append(replace(cw, zone_key="entity_focus", group_key=gk, group_label=pos_name))
            else:
                occupied_count += 1
                tasks = [cw for cw in seg if cw is not anchor and "/task_items/" in cw.path.lower()]
                replaces = [
                    cw for cw in seg
                    if cw is not anchor
                    and cw not in tasks
                    and (cw.name.lower() in ("replace_courtier", "replace") or cw.label.lower().startswith("sostituisci"))
                ]
                fires = [
                    cw for cw in seg
                    if cw is not anchor
                    and cw not in tasks
                    and cw not in replaces
                    and (cw.name.lower() in ("fire_courtier", "revoke") or cw.label.lower().startswith("licenzia"))
                ]
                autos = [
                    cw for cw in seg
                    if cw is not anchor
                    and cw not in tasks
                    and cw not in replaces
                    and cw not in fires
                    and (cw.name.lower() in ("automate_position", "auto_btn") or cw.label.lower().startswith("automazione"))
                ]
                known_det = set(id(x) for x in (*tasks, *replaces, *fires, *autos))
                others = [cw for cw in seg if cw is not anchor and id(cw) not in known_det]
                for dw in (*tasks, *replaces, *fires, *autos, *others):
                    detail_items.append(replace(dw, zone_key="entity_focus", group_key=gk, group_label=pos_name))
                holder_parts = [p.strip() for p in raw_head.split(",") if p.strip()]
                holder_name = holder_parts[1] if len(holder_parts) >= 2 else pos_name
                if anchor.kind == WidgetKind.PORTRAIT:
                    detail_items.append(
                        replace(
                            anchor,
                            label=f"Apri scheda personaggio: {holder_name}",
                            zone_key="entity_focus",
                            group_key=gk,
                            group_label=pos_name,
                        )
                    )
            if detail_items:
                entity_details_list.append((gk, tuple(detail_items)))

        insert_at = cp_insert_pos if cp_insert_pos is not None else 0
        content_items[insert_at:insert_at] = cp_main_items

    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    summary_bits: list[str] = []
    if cp_main_items:
        summary_bits.append(f"{occupied_count} posizioni occupate, {vacant_count} vacanti")
        if salary_parts:
            summary_bits.append(" ".join(salary_parts))
    if summary_bits:
        summary_txt = f"Riepilogo Corte: {'; '.join(summary_bits)}"
        info_summary = summary_txt
        content_items.insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0xC071,
                name="court_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=summary_txt,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            ),
        )

    if grid_detail_items:
        deduped_grid: list[WidgetNode] = []
        seen_house_labels: set[str] = set()
        for gw in grid_detail_items:
            glow = gw.label.strip().lower()
            if gw.kind == WidgetKind.BUTTON_GROUP and glow:
                if glow in seen_house_labels:
                    continue
                seen_house_labels.add(glow)
            deduped_grid.append(gw)
        grid_detail_items = deduped_grid

    zones: list[ScreenZone] = []
    if content_items:
        zones.append(make_zone("main", CANONICAL_ZONE_TITLE_MAIN, content_items))
    if tab_items:
        zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if grid_detail_items:
        zones.append(make_zone("character_grid_details", "Tratti, Casata e Fede Elenco", grid_detail_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name or f"win_{container.container_id}",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
        entity_details=tuple(entity_details_list),
    )


def classify_gameplay_panel(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify F2..F10 and Holding gameplay panels into Content, Details, Tabs, Filters, and Actions."""
    if container.root_name in ("jomini_encyclopedia", "encyclopedia"):
        return _classify_encyclopedia(container, raw_nodes, enriched_nodes)

    narratives = extract_narrative_texts(raw_nodes)
    title = SCREEN_TITLES.get(container.root_name) or label_by_name(raw_nodes, "header_text", "title") or container.root_name.replace("_", " ").title()
    info_summary = _extract_panel_info_summary(container.root_name, raw_nodes, title)

    if container.root_name == "my_realm_window":
        return _classify_my_realm_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, info_summary)
    if container.root_name == "menatarms_view":
        return _classify_menatarms_view(container, raw_nodes, enriched_nodes, include_labels, title, narratives, info_summary)
    if container.root_name == "knight_view":
        return _classify_knight_view(container, raw_nodes, enriched_nodes, include_labels, title, narratives, info_summary)
    if container.root_name == "levy_view":
        return _classify_levy_view(container, raw_nodes, enriched_nodes, include_labels, title, narratives, info_summary)
    if container.root_name == "council_window":
        return _classify_council_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, info_summary)
    if container.root_name == "court_window":
        return _classify_court_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, info_summary)
    if container.root_name == "potential_councillor_window":
        return _classify_potential_councillor_window(container, raw_nodes, enriched_nodes, include_labels, title, narratives, info_summary)

    items = [node_to_widget(n, "main") for n in enriched_nodes if is_primary_meaningful(n, include_labels)]
    tab_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    grid_detail_items: list[WidgetNode] = []
    content_items: list[WidgetNode] = []

    win_action_names = {
        "button_close",
        "close_button",
        "button_back",
        "back_button",
        "button_pin",
        "button_me",
        "button_go_to",
        "button_next",
        "confirm_button",
        "accept_button",
        "cancel_button",
    }

    for w in items:
        lp = w.path.lower()
        ln = w.name.lower()
        ll = w.label.lower()
        if w.kind == WidgetKind.TAB:
            tab_items.append(replace(w, zone_key="tabs"))
        elif w.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or any(k in ln or k in lp for k in ("filter", "search", "sort")):
            filter_items.append(replace(w, zone_key="search_and_filters"))
        elif not w.scrollable and (w.name in win_action_names or ll in ("chiudi", "indietro", "annulla")):
            action_items.append(replace(w, zone_key="window_actions"))
        elif "/characters_grid/" in lp and (w.name in ("trait_icon", "rite_button") or w.kind == WidgetKind.BUTTON_GROUP):
            grid_detail_items.append(replace(w, zone_key="character_grid_details"))
        else:
            content_items.append(replace(w, zone_key="main"))

    if container.root_name in ("military_view", "military_window"):
        enriched_mil: list[WidgetNode] = []
        for w in content_items:
            if w.kind == WidgetKind.BUTTON and w.label.strip().lower() == "raduna":
                row_lbls = [
                    clean_jomini_text(rn.label)
                    for rn in raw_nodes
                    if not rn.interactive
                    and rn.label.strip()
                    and abs(rn.sort_y - w.sort_y) <= max(45.0, w.height * 0.65)
                ]
                uniq_row = list(dict.fromkeys(x for x in row_lbls if x))
                if uniq_row:
                    w = replace(w, label=f"Raduna truppe speciali: {', '.join(uniq_row)}")
            enriched_mil.append(w)
        content_items = enriched_mil

    if container.root_name not in ("council_window", "court_window"):
        sort_by_reading_order(content_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(tab_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(filter_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(action_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    if container.root_name == "menatarmstype_view":
        content_items, maa_stats_summary = _enhance_menatarms_items(container.container_id, raw_nodes, content_items)
        if maa_stats_summary and not info_summary:
            info_summary = maa_stats_summary

    if container.root_name == "decisiondetail_view" and narratives:
        full_decision_text = ". ".join(narratives)
        info_summary = full_decision_text
        content_items.insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0xDEC1,
                name="decision_details_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Dettagli decisione: {full_decision_text}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            ),
        )

    # Surface readable summary card inside Zona 1 when panel is status-focused or empty of actions
    need_summary_card = bool(info_summary) and (
        not content_items
        or container.root_name == "military_view"
    )
    if need_summary_card and not any(w.name == "panel_summary_card" for w in content_items):
        content_items.insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0x5110,
                name="panel_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Riepilogo: {info_summary}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            ),
        )

    if container.root_name == "court_window" and grid_detail_items:
        deduped_grid: list[WidgetNode] = []
        seen_house_labels: set[str] = set()
        for gw in grid_detail_items:
            glow = gw.label.strip().lower()
            if gw.kind == WidgetKind.BUTTON_GROUP and glow:
                if glow in seen_house_labels:
                    continue
                seen_house_labels.add(glow)
            deduped_grid.append(gw)
        grid_detail_items = deduped_grid

    zones: list[ScreenZone] = []
    if content_items:
        zones.append(make_zone("main", CANONICAL_ZONE_TITLE_MAIN, content_items))
    if container.root_name == "court_window":
        if tab_items:
            zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
        if grid_detail_items:
            zones.append(make_zone("character_grid_details", "Tratti, Casata e Fede Elenco", grid_detail_items))
    else:
        if grid_detail_items:
            zones.append(make_zone("character_grid_details", "Tratti, Casata e Fede Elenco", grid_detail_items))
        if tab_items:
            zones.append(make_zone("tabs", CANONICAL_ZONE_TITLE_TABS, tab_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=container.root_name or f"win_{container.container_id}",
        title=title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narratives,
        raw_root_name=container.root_name,
        summary_text=info_summary or (", ".join(narratives[:4]) if narratives else title),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _format_interaction_nodes(
    pairs: list[tuple[RawNode, str]],
    *,
    is_more: bool,
    zone_key: str,
    row_markers: list[tuple[bool, float, str]],
) -> list[WidgetNode]:
    out: list[WidgetNode] = []
    for rn, cat in pairs:
        base = clean_jomini_text(rn.label) or "Interazione"
        matched: list[str] = []
        for m_more, m_y, m_lbl in row_markers:
            if m_more == is_more and abs(m_y - rn.sort_y) <= 18.0 and m_lbl not in matched:
                matched.append(m_lbl)
        matched.sort(key=lambda m: 0 if m == "probabile rifiuto" else 1)
        parts = [base]
        if cat and cat.lower() not in base.lower():
            parts.append(cat)
        for m in matched:
            if m.lower() not in base.lower():
                parts.append(m)
        w = replace(node_to_widget(rn, zone_key, ", ".join(parts)), scrollable=True)
        out.append(w)
    sort_by_reading_order(out, row_tol_px=ROW_SORT_TOL_COMPACT_PX)
    return out


def _format_puppet_filter_label(raw_lbl: str, raw_tooltip: str, idx: int) -> str:
    """Format available_puppet_button label from tooltip when available, keeping fallback compatibility."""
    lines = [clean_jomini_text(ln) for ln in (raw_tooltip or "").replace("\r\n", "\n").splitlines()]
    lines = [ln for ln in lines if ln]
    if lines:
        header_line = lines[0]
        puppet_name = ""
        for ln in lines:
            low_ln = ln.lower()
            for marker in ("burattino:", "puppet:"):
                pos = low_ln.find(marker)
                if pos != -1:
                    cand = ln[pos + len(marker) :].strip(" ,.-")
                    if cand:
                        puppet_name = cand
                        break
            if puppet_name:
                break
        if puppet_name:
            base = f"Agisci come Burattino: {puppet_name}"
            if (
                header_line
                and header_line.lower() != puppet_name.lower()
                and puppet_name.lower() not in header_line.lower()
                and "burattino:" not in header_line.lower()
                and "puppet:" not in header_line.lower()
            ):
                base = f"{base}, {header_line}"
        else:
            base = f"Agisci come Burattino: {header_line}"
        if raw_lbl.isdigit():
            unit = "azione" if raw_lbl == "1" else "azioni"
            return f"{base} ({raw_lbl} {unit})"
        if raw_lbl:
            return f"{base}, {raw_lbl}"
        return base
    if not raw_lbl:
        return f"Opzione burattino {idx}"
    if raw_lbl.isdigit():
        return f"Opzione burattino {idx} ({raw_lbl} azioni)"
    return raw_lbl


def classify_interaction_menu_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify character_interaction_menu_window with row deduplication, markers, categories, and More submenu."""
    del include_labels  # Always surface full actionable menu choices cleanly
    target_name = ""
    puppet_title = ""
    notices: list[str] = []

    for n in raw_nodes:
        lp = n.path.lower()
        if n.interactive or n.kind != WidgetKind.LABEL or not n.label.strip():
            continue
        cleaned = clean_jomini_text(n.label).rstrip(", ")
        if not cleaned or cleaned.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if "/character_info/" in lp and n.name in ("character_name", "character_name_me"):
            if not target_name or n.name == "character_name":
                target_name = cleaned
        elif "/puppet_info/" in lp and n.name == "character_name":
            if not puppet_title:
                puppet_title = cleaned
        elif (
            "/interaction_widget/" not in lp
            and "/interaction_widget[" not in lp
            and "/character_info/" not in lp
            and "/puppet_info/" not in lp
            and "/more_interactions_container/" not in lp
            and n.name != "category_name"
            and not cleaned.isdigit()
            and cleaned not in notices
        ):
            notices.append(cleaned)

    if not target_name:
        target_name = label_by_name(raw_nodes, "character_name", "character_name_me").rstrip(", ")

    current_category = ""
    row_markers: list[tuple[bool, float, str]] = []
    main_pairs: list[tuple[RawNode, str]] = []
    more_pairs: list[tuple[RawNode, str]] = []
    quick_actions: list[WidgetNode] = []
    puppet_tabs: list[WidgetNode] = []
    puppet_exit_btn: WidgetNode | None = None
    puppet_cnt = 0

    for n in enriched_nodes:
        lp = n.path.lower()
        is_more = "/more_interactions_container/" in lp
        if not n.interactive:
            if n.name == "category_name" and not is_more and n.label.strip():
                current_category = clean_jomini_text(n.label)
            elif n.name in ("dont_accept", "warning_icon") and ("/interaction_widget/" in lp or "/interaction_widget[" in lp) and n.label.strip():
                row_markers.append((is_more, n.sort_y, clean_jomini_text(n.label)))
            continue

        if n.name == "button_favorite":
            continue

        if "/character_info/" in lp or "/puppet_info/" in lp:
            if n.name == "button_close" and "/puppet_info/" in lp:
                puppet_exit_btn = node_to_widget(n, "puppet_filters", "Esci da modalità burattino")
            elif n.name != "button_close":
                lbl = clean_jomini_text(n.label) or resolve_fallback_label(n.name)
                if lbl:
                    quick_actions.append(node_to_widget(n, "character_actions", lbl))
            continue

        if is_more or "/category_interaction_list/" in lp or "/interaction_list/" in lp or "/interaction_widget/" in lp or "/interaction_widget[" in lp:
            cleaned_lbl = clean_jomini_text(n.label)
            if n.name == "interaction_button" or bool(cleaned_lbl):
                if is_more:
                    more_pairs.append((n, ""))
                else:
                    main_pairs.append((n, current_category))
            continue

        if n.name == "button_close":
            continue

        if n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP, WidgetKind.TOGGLE, WidgetKind.TAB):
            puppet_cnt += 1
            raw_lbl = clean_jomini_text(n.label)
            p_lbl = _format_puppet_filter_label(raw_lbl, n.static_tooltip, puppet_cnt)
            puppet_tabs.append(replace(node_to_widget(n, "puppet_filters", p_lbl), kind=WidgetKind.TAB))

    main_widgets = _format_interaction_nodes(
        main_pairs,
        is_more=False,
        zone_key="main_interactions",
        row_markers=row_markers,
    )
    more_widgets = _format_interaction_nodes(
        more_pairs,
        is_more=True,
        zone_key="more_interactions",
        row_markers=row_markers,
    )
    sort_by_reading_order(quick_actions, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    puppet_tabs.sort(key=lambda w: (w.sort_y, w.sort_x))
    puppet_filter_count = len(puppet_tabs)
    if puppet_exit_btn is not None:
        puppet_tabs.insert(0, puppet_exit_btn)

    notice_parts = [p for p in [puppet_title, *notices] if p]
    if notice_parts and not more_widgets:
        main_widgets.insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0x1A70,
                name="interaction_status_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=f"Avviso: {'. '.join(notice_parts)}",
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main_interactions",
            ),
        )

    zones: list[ScreenZone] = []
    if more_widgets:
        title = f"Altre Interazioni: {target_name}" if target_name else "Altre Interazioni"
        zones.append(make_zone("more_interactions", "Altre Interazioni", more_widgets))
        if main_widgets:
            zones.append(make_zone("main_interactions", "Interazioni Principali", main_widgets))
    else:
        title = f"Interazioni: {target_name}" if target_name else SCREEN_TITLES["character_interaction_menu_window"]
        if main_widgets:
            zones.append(make_zone("main_interactions", "Interazioni Personaggio", main_widgets))

    if puppet_tabs:
        zones.append(make_zone("puppet_filters", "Filtri Burattino", puppet_tabs))
    if quick_actions:
        zones.append(make_zone("character_actions", "Azioni Rapide Personaggio", quick_actions))

    total_actions = sum(1 for w in (more_widgets + main_widgets) if w.interactive)
    puppet_summary_bit = ""
    if puppet_title:
        puppet_summary_bit = f"Modalità burattino attiva: {puppet_title}"
    elif puppet_filter_count == 1:
        puppet_summary_bit = "1 burattino disponibile, premi Alt più Freccia Destra per Filtri Burattino"
    elif puppet_filter_count > 1:
        puppet_summary_bit = f"{puppet_filter_count} burattini disponibili, premi Alt più Freccia Destra per Filtri Burattino"
    summary_bits = [b for b in [title, puppet_summary_bit, *notices, f"{total_actions} opzioni"] if b]
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="character_interaction_menu_window",
        title=title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=". ".join(summary_bits),
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )
