# -*- coding: UTF-8 -*-
"""Dedicated pure-Python multi-dialog classifiers for CK3 1.21 Trade, Trade Market, Route Planner, Trade Good, and Barter windows."""

from __future__ import annotations

import re

from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    ROW_SORT_TOL_COMPACT_PX,
    ROW_SORT_TOL_STANDARD_PX,
    dedupe_texts,
    extract_narrative_texts,
    make_zone,
    map_shortcuts,
    node_to_widget,
    reading_order_key,
    sort_by_reading_order,
)
from .models import RawContainer, RawNode, ScreenDialog, ScreenZone, WidgetKind, WidgetNode
from .text_cleaner import DECORATIVE_WIDGET_NAMES, clean_jomini_text, resolve_fallback_label
from .window_catalog import IGNORE_SHORT_BADGE_LABELS, SCREEN_TITLES

_WINDOW_ACTION_NAMES: frozenset[str] = frozenset(
    {
        "button_close",
        "close_button",
        "button_back",
        "back_button",
        "cancel_button",
        "button_go_to",
    }
)

_RE_BARE_INT = re.compile(r"^[+-]?\d+$")
_RE_BARE_NUM = re.compile(r"^[+-]?\d+(?:[.,]\d+)?%?$")
_RE_SIGNED_BALANCE = re.compile(r"(?:saldo\s+)?([+-]?\d+(?:[.,]\d+)?%?)", re.IGNORECASE)
_RE_LEADING_COUNTER = re.compile(r"^\s*(\d+(?:/\d+)?)\b")
_RE_ORDINAL_EN = re.compile(r"\b(\d+)(?:st|nd|rd|th)\b", re.IGNORECASE)
_RE_DAZIO_TYPO = re.compile(r"(?:entrate\s+dai\s+daz(?:io|i)|reddito\s+da\s+canon)\s*:", re.IGNORECASE)
_RE_MERCE_COMMERCIAL_TYPO = re.compile(r"\bdei\s+merce\s+commerciale\b", re.IGNORECASE)
_RE_MERCE_GENDER_TYPO = re.compile(r"\bdei\s+merce\b", re.IGNORECASE)
_RE_SIGNED_NUMBER = re.compile(r"^[+-]\d+(?:[.,]\d+)?%?$")
_RE_NOISE_MARKER = re.compile(r"^[-+]?\s*no\.?\s*\d+$", re.IGNORECASE)
_RE_DISCORSO_SOLO = re.compile(r"^\s*discorso\s*$", re.IGNORECASE)

TRADE_GOOD_NAMES_IT: dict[str, str] = {
    "grain": "Grano",
    "millet": "Miglio",
    "rice": "Riso",
    "meat": "Carne",
    "fish": "Pesce",
    "cheese": "Formaggio",
    "fruit": "Frutta",
    "oil": "Olio",
    "honey": "Miele",
    "tea": "Tè",
    "horses": "Cavalli",
    "cattle": "Bestiame",
    "silver": "Argento",
    "gold": "Oro",
    "iron": "Ferro",
    "copper": "Rame",
    "beer": "Birra",
    "wine": "Vino",
    "gems": "Gemme",
    "amber": "Ambra",
    "ivory": "Avorio",
    "jade": "Giada",
    "wood": "Legno",
    "hemp": "Canapa",
    "wool": "Lana",
    "cotton": "Cotone",
    "flax": "Lino",
    "textiles": "Tessuti",
    "furs": "Pellicce",
    "leather": "Cuoio",
    "sugar": "Zucchero",
    "spices": "Spezie",
    "ceramics": "Ceramiche",
    "glass": "Vetro",
    "jewelry": "Gioielli",
    "lacquerware": "Lacche",
    "silk": "Seta",
    "incense": "Incenso",
    "medicaments": "Medicinali",
    "stone": "Pietra",
    "salt": "Sale",
    "alum": "Allume",
    "dyes": "Tinture",
    "books_paper": "Libri e Carta",
}

TRADE_GOOD_EXTRA_NAMES_IT: dict[str, str] = {
    "books_and_paper": "Libri e Carta",
    "books_paper_good": "Libri e Carta",
    "livestock": "Bestiame",
    "timber": "Legname",
    "cloth": "Stoffa",
    "medicine": "Medicinali",
    "herbs": "Erbe",
    "gems_jewelry": "Gemme e Gioielli",
}

TRADE_GOOD_CATEGORIES_IT: dict[str, str] = {
    "alcohol": "Alcolici",
    "alum": "Allume",
    "base_metals": "Metalli Comuni",
    "beasts_of_burden": "Bestie da Soma",
    "books": "Libri e Carta",
    "carpentry_supplies": "Forniture di Carpenteria",
    "cereals": "Cereali",
    "clothes": "Vestiario",
    "comforts": "Beni di Conforto",
    "dyes": "Tinture",
    "fabrics": "Tessuti",
    "incense": "Incenso",
    "jewelry_materials": "Materiali per Gioielli",
    "luxury_consumption": "Consumi di Lusso",
    "luxury_items": "Oggetti di Lusso",
    "meat": "Carne",
    "medicaments": "Medicinali",
    "precious_metals": "Metalli Preziosi",
    "salt": "Sale",
    "stone": "Pietra",
    "food": "Cibo",
    "clothing": "Abbigliamento",
    "luxury": "Lusso",
    "luxury_goods": "Beni di Lusso",
    "military": "Militare",
    "misc": "Varie",
    "misc.": "Varie",
    "basic": "Beni di Base",
    "commercial": "Beni Commerciali",
    "building": "Costruzione",
    "drinks": "Bevande",
    "materials": "Materiali",
    "raw_materials": "Materie Prime",
}

_ACTIVE_STATUS_KEYWORDS: tuple[str, ...] = (
    "soddisfatt",
    "monopoli",
    "empori",
    "commerciat",
    "traded",
    "monopoly",
    "fulfilled",
    "sostituit",
)

_TRADE_MARKET_PLACEHOLDER_MARKERS: tuple[str, ...] = (
    "seleziona un merce per visualizzarne lo stato nel mercato",
    "seleziona una merce per visualizzarne lo stato nel mercato",
    "seleziona una articolo per vedere il suo stato nel mercato",
    "select a good to see its status in the market",
    "select a trade good to view its market status",
)


def _normalize_trade_text(text: str) -> str:
    cleaned = clean_jomini_text(text)
    if not cleaned:
        return ""
    cleaned = _RE_DAZIO_TYPO.sub("Entrate dai dazi:", cleaned)
    cleaned = _RE_MERCE_COMMERCIAL_TYPO.sub("delle merci commerciali", cleaned)
    cleaned = _RE_MERCE_GENDER_TYPO.sub("delle merci", cleaned)
    if _RE_DISCORSO_SOLO.match(cleaned):
        return "Scarta rotta"
    cleaned = re.sub(r"(?<!\d):{1,2}\d+\s*,?\s*•\s*", "; ", cleaned)
    cleaned = re.sub(r"(?<!\d):{1,2}\d+(?=\s*(?:[,;]|$))", "", cleaned)
    cleaned = re.sub(r"\s+,([A-Za-zÀ-ÿ])", r" \1", cleaned)
    cleaned = re.sub(r"(?:;\s*){2,}", "; ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ;")
    cleaned = cleaned.replace("Beni chiari", "Svuota merci").replace("beni chiari", "Svuota merci")
    cleaned = cleaned.replace("Carrificato", "Merci caricate").replace("carrificato", "Merci caricate")
    cleaned = cleaned.replace("Seleziona un Merci per", "Seleziona una merce per")
    if cleaned.lower().startswith("avviso "):
        cleaned = f"Avviso: {cleaned[7:]}"
    return cleaned


def _natural_sort_key(text: str) -> str:
    return re.sub(r"\d+", lambda m: m.group(0).zfill(5), text.lower())


def _is_trade_noise_text(text: str) -> bool:
    low = text.strip().lower()
    if not low:
        return True
    if _RE_NOISE_MARKER.match(low):
        return True
    return low in ("valore", "valore:", "misc", "misc.")


def _translate_good_name(name_text: str) -> str:
    base = re.sub(r"^trade\s+(?:good|category)\s+", "", name_text.strip(), flags=re.IGNORECASE)
    base = re.sub(r"^trade_(?:good|category)_", "", base, flags=re.IGNORECASE)
    norm_key = re.sub(r"\s+", "_", base.strip().lower().replace("-", "_"))
    return (
        TRADE_GOOD_NAMES_IT.get(norm_key)
        or TRADE_GOOD_EXTRA_NAMES_IT.get(norm_key)
        or TRADE_GOOD_CATEGORIES_IT.get(norm_key)
        or base.strip()
    )


def _split_good_label_and_balance(raw_lbl: str) -> tuple[str, float | None, str, str]:
    """Return (good_name_it, numeric_balance, balance_text, extra_suffix)."""
    raw_match = re.match(r"^\s*,?\s*(trade_good_[A-Za-z0-9_]+)\s*(?:([,(].*)|\s*)$", raw_lbl, re.IGNORECASE)
    if raw_match:
        head = raw_match.group(1)
        raw_tail = (raw_match.group(2) or "").strip()
        if raw_tail.startswith(","):
            tail = _normalize_trade_text(raw_tail[1:].strip())
        elif raw_tail.startswith("(") and raw_tail.endswith(")"):
            tail = _normalize_trade_text(raw_tail[1:-1].strip())
        else:
            tail = _normalize_trade_text(raw_tail)
    else:
        norm = _normalize_trade_text(raw_lbl)
        if not norm:
            return ("", None, "", "")
        if _RE_BARE_NUM.match(norm):
            try:
                return ("", float(norm.replace(",", ".").rstrip("%")), norm, "")
            except ValueError:
                return ("", None, norm, "")
        head = norm
        tail = ""
        if "," in norm:
            head, tail = [part.strip() for part in norm.split(",", 1)]
        elif " (" in norm and norm.endswith(")"):
            idx = norm.rfind(" (")
            head = norm[:idx].strip()
            tail = norm[idx + 1 : -1].strip()
    good_it = _translate_good_name(head)
    bal_num: float | None = None
    bal_str = ""
    extra = ""
    if tail:
        m = _RE_SIGNED_BALANCE.search(tail)
        if m:
            raw_bal = m.group(1)
            try:
                bal_num = float(raw_bal.rstrip("%").replace(",", "."))
                bal_str = raw_bal
            except ValueError:
                bal_num = None
        low_t = tail.lower()
        if low_t.startswith("profitto ") or any(kw in low_t for kw in _ACTIVE_STATUS_KEYWORDS) or not m:
            extra = tail
    return (good_it, bal_num, bal_str, extra)


def _localize_trade_good_label(raw_lbl: str) -> str:
    """Translate raw CK3 Trade Good label while keeping any balance or suffix."""
    good_it, _bal_num, bal_str, extra = _split_good_label_and_balance(raw_lbl)
    if not good_it:
        return _normalize_trade_text(raw_lbl)
    if extra and extra.lower().startswith("profitto "):
        return f"{good_it}, {extra}"
    if bal_str and extra and bal_str not in extra:
        return f"{good_it}: {bal_str} ({extra})"
    if bal_str:
        return f"{good_it}, saldo {bal_str}"
    if extra:
        return f"{good_it} ({extra})"
    return good_it


def _row_parent_prefix(path: str, depth_from_leaf: int = 1) -> str:
    parts = [p for p in path.split("/") if p]
    if len(parts) <= depth_from_leaf:
        return "/".join(parts).lower()
    return "/".join(parts[:-depth_from_leaf]).lower()


def _collect_row_context_label(
    node: RawNode,
    all_nodes: tuple[RawNode, ...],
    *,
    exclude_texts: frozenset[str] = frozenset(),
) -> str:
    """Gather descriptive non-interactive labels strictly on the same visual row."""
    node_branch = _row_parent_prefix(node.path, 1)
    has_y = node.sort_y > 0.0
    candidates: list[tuple[float, str]] = []
    seen: set[str] = set()
    for other in all_nodes:
        if other.widget_id == node.widget_id or other.interactive:
            continue
        if not other.label.strip():
            continue
        txt = _normalize_trade_text(other.label)
        if not txt or _RE_BARE_INT.match(txt) or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        if txt.lower() in exclude_texts:
            continue
        if has_y and other.sort_y > 0.0:
            if abs(other.sort_y - node.sort_y) > 22.0:
                continue
        else:
            if not (node_branch and _row_parent_prefix(other.path, 1) == node_branch):
                continue
        low = txt.lower()
        if low not in seen:
            seen.add(low)
            candidates.append((other.sort_x, txt))
    if not candidates:
        return ""
    candidates.sort(key=lambda pair: pair[0])
    return ", ".join(txt for _, txt in candidates[:3])


def _window_action_label(node: RawNode) -> str:
    if node.label.strip():
        lbl = _normalize_trade_text(node.label)
        if lbl and lbl.lower() not in IGNORE_SHORT_BADGE_LABELS:
            return lbl
    if node.name == "button_go_to":
        return "Centra visuale sulla mappa"
    if node.name in ("button_back", "back_button"):
        return "Indietro"
    if node.name == "cancel_button":
        return "Annulla"
    return resolve_fallback_label(node.name) or "Chiudi"


def _make_summary_card(
    dialog_seed: int,
    name: str,
    zone_key: str,
    text: str,
) -> WidgetNode:
    return WidgetNode(
        widget_id=dialog_seed,
        name=name,
        class_name="SummaryLabel",
        kind=WidgetKind.LABEL,
        label=text,
        enabled=True,
        visible=True,
        interactive=False,
        zone_key=zone_key,
    )


def _is_trade_market_subwindow_node(node: RawNode) -> bool:
    lp = node.path.lower()
    if "/trade_market_window/" not in lp or "/trade_market_window/main_content/" in lp:
        return False
    return "/tolls_subwindow/" in lp or "/cpdxguiwindow/" in lp


def _subwindow_group_key(path: str) -> str:
    lp = path.lower()
    after = lp.split("/trade_market_window/", 1)[1]
    seg = after.split("/", 1)[0]
    return seg or "subwindow"


def _identify_trade_market_subwindow(
    marker: str,
    nodes: tuple[RawNode, ...],
) -> tuple[str, str, str]:
    """Return (screen_key, title_it, main_zone_title) for one of the 5 market subwindows."""
    combined_paths = " ".join(n.path.lower() for n in nodes)
    combined_names = " ".join(n.name.lower() for n in nodes if n.name)
    combined_texts = " ".join(_normalize_trade_text(n.label).lower() for n in nodes if n.label)

    if "tolls_subwindow" in marker or "/tolls_subwindow/" in combined_paths:
        return (
            "trade_market_tolls_subwindow",
            "Dazi del Mercato",
            "Livelli e Tariffe Dazi",
        )
    if (
        "sort_trade_market_merchants" in combined_names
        or "sort_trade_market_merchants" in combined_paths
        or "/merchants_sorting/" in combined_paths
        or "mercanti" in combined_texts
        or "traders" in combined_texts
        or "merchants" in combined_texts
    ):
        return (
            "trade_market_traders_subwindow",
            "Mercanti del Mercato",
            "Elenco Mercanti e Capacità",
        )
    if (
        "trade_post_district" in combined_paths
        or "no_trade_post_district" in combined_paths
        or "can_build_trade_post" in combined_paths
        or "trade_post_district" in combined_names
        or "no_trade_post_district" in combined_names
        or "can_build_trade_post" in combined_names
        or "avampost" in combined_texts
        or "trade post" in combined_texts
        or "post commerciali" in combined_texts
        or "posto commerciale" in combined_texts
    ):
        return (
            "trade_market_trade_posts_subwindow",
            "Avamposti Commerciali del Mercato",
            "Avamposti Commerciali e Costruzione",
        )
    if (
        "rotte di distribuzione" in combined_texts
        or "rotta di distribuzione" in combined_texts
        or "percorsi di distribuzione" in combined_texts
        or "distribution route" in combined_texts
    ):
        return (
            "trade_market_distribution_routes_subwindow",
            "Rotte di Distribuzione del Mercato",
            "Rotte di Distribuzione Attive",
        )
    return (
        "trade_market_profit_routes_subwindow",
        "Rotte di Profitto del Mercato",
        "Rotte di Profitto e Creazione",
    )


def _detect_arrow_pair_labels(
    nodes: tuple[RawNode, ...],
    left_label: str,
    right_label: str,
    *,
    path_filter: str = "",
) -> dict[int, str]:
    """Identify an unlabeled/arrow left-right button pair on the same Y band."""
    candidates: list[RawNode] = []
    for n in nodes:
        if not n.interactive or n.kind != WidgetKind.BUTTON:
            continue
        if path_filter and path_filter not in n.path.lower():
            continue
        if n.name in _WINDOW_ACTION_NAMES or n.name in (
            "confirm_button",
            "apply_button",
            "cancel_button",
            "send_offer_button",
        ):
            continue
        lbl_low = _normalize_trade_text(n.label).strip().lower()
        is_arrow_candidate = (
            not lbl_low
            or lbl_low in ("<", ">", "valore", "valore:")
            or "valore precedente" in lbl_low
            or "valore successivo" in lbl_low
            or _is_trade_noise_text(lbl_low)
        )
        if not is_arrow_candidate:
            continue
        if n.width > 72.0:
            continue
        candidates.append(n)
    if len(candidates) < 2:
        return {}
    candidates.sort(key=lambda item: (item.sort_y, item.sort_x))
    for i in range(len(candidates) - 1):
        a = candidates[i]
        b = candidates[i + 1]
        if abs(a.sort_y - b.sort_y) <= 24.0:
            left, right = (a, b) if a.sort_x <= b.sort_x else (b, a)
            return {left.widget_id: left_label, right.widget_id: right_label}
    return {}


def _build_trade_market_subwindows(
    container: RawContainer,
    sub_raw: tuple[RawNode, ...],
    sub_enriched: tuple[RawNode, ...],
) -> list[tuple[int, ScreenDialog]]:
    if not sub_raw:
        return []
    raw_groups: dict[str, list[RawNode]] = {}
    enr_groups: dict[str, list[RawNode]] = {}
    for n in sub_raw:
        raw_groups.setdefault(_subwindow_group_key(n.path), []).append(n)
    for n in sub_enriched:
        enr_groups.setdefault(_subwindow_group_key(n.path), []).append(n)

    out: list[tuple[int, ScreenDialog]] = []
    for idx, marker in enumerate(raw_groups.keys()):
        g_raw = tuple(raw_groups[marker])
        g_enr = tuple(enr_groups.get(marker, g_raw))
        screen_key, title, main_zone_title = _identify_trade_market_subwindow(marker, g_raw)

        static_texts: list[str] = []
        for n in g_raw:
            if n.interactive or not n.label.strip():
                continue
            txt = _normalize_trade_text(n.label)
            if txt and not _is_trade_noise_text(txt) and not _RE_BARE_INT.match(txt) and txt.lower() not in IGNORE_SHORT_BADGE_LABELS:
                static_texts.append(txt)
        narr = dedupe_texts(static_texts)

        arrow_map = (
            _detect_arrow_pair_labels(
                g_enr,
                "Livello pedaggio precedente",
                "Livello pedaggio successivo",
            )
            if screen_key == "trade_market_tolls_subwindow"
            else {}
        )
        fallback_prefix_map = {
            "trade_market_tolls_subwindow": "Elemento dazi",
            "trade_market_traders_subwindow": "Elemento mercanti",
            "trade_market_trade_posts_subwindow": "Elemento avamposti",
            "trade_market_profit_routes_subwindow": "Elemento rotte",
            "trade_market_distribution_routes_subwindow": "Elemento rotte",
        }

        filters_items: list[WidgetNode] = []
        main_items: list[WidgetNode] = []
        action_items: list[WidgetNode] = []
        subwin_guides = {
            "trade_market_profit_routes_subwindow": "Rotte profittevoli del mercato. Premi Invio su una rotta per ispezionarla.",
            "trade_market_tolls_subwindow": "Dazi del mercato. Usa Livello pedaggio precedente o successivo per regolarli.",
            "trade_market_traders_subwindow": "Mercanti attivi nel mercato. Premi Invio su un mercante per aprire la sua scheda.",
            "trade_market_trade_posts_subwindow": "Avamposti commerciali attivi nel mercato.",
            "trade_market_distribution_routes_subwindow": "Rotte di distribuzione collegate al mercato.",
        }

        row_counter = 0
        for n in sorted(g_enr, key=lambda item: (item.sort_y, item.sort_x)):
            if not n.interactive:
                continue
            if n.name in _WINDOW_ACTION_NAMES:
                action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
                continue
            if n.name in DECORATIVE_WIDGET_NAMES:
                continue

            if n.widget_id in arrow_map:
                lbl = arrow_map[n.widget_id]
            else:
                lbl = _normalize_trade_text(n.label)
                if _is_trade_noise_text(lbl):
                    lbl = ""
                if not lbl or lbl.lower() in IGNORE_SHORT_BADGE_LABELS or _RE_BARE_INT.match(lbl):
                    fallback = resolve_fallback_label(n.name)
                    ctx = _collect_row_context_label(n, g_raw)
                    if _is_trade_noise_text(ctx):
                        ctx = ""
                    if fallback and ctx:
                        lbl = f"{fallback}: {ctx}"
                    elif fallback:
                        lbl = fallback
                    elif ctx:
                        lbl = ctx
                    else:
                        row_counter += 1
                        pref = fallback_prefix_map.get(screen_key, f"Elemento {title}")
                        lbl = f"{pref}: riga {row_counter}"
            if n.selected and "selezionat" not in lbl.lower():
                lbl = f"{lbl} (selezionato)"

            lp = n.path.lower()
            ln = n.name.lower()
            if (
                n.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN)
                or "sort_" in ln
                or "/merchants_sorting/" in lp
                or "/filters/" in lp
            ):
                filters_items.append(node_to_widget(n, "search_and_filters", lbl))
            else:
                main_items.append(node_to_widget(n, "main", lbl))

        guide_head = subwin_guides.get(screen_key, "")
        if guide_head and narr:
            card_txt = f"{guide_head} Riepilogo: {'; '.join(narr[:5])}"
        elif guide_head and main_items:
            card_txt = guide_head
        elif narr:
            card_txt = f"Riepilogo {title}: {'; '.join(narr[:6])}"
        else:
            card_txt = ""
        if card_txt:
            main_items.insert(
                0,
                _make_summary_card(
                    container.container_id ^ (0x5A00 + idx),
                    f"{screen_key}_summary_card",
                    "main",
                    card_txt,
                ),
            )

        if not main_items and not narr and not action_items:
            continue
        zones: list[ScreenZone] = []
        if main_items:
            zones.append(make_zone("main", main_zone_title, main_items))
        if filters_items:
            zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filters_items))
        if action_items:
            zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
        if not zones:
            continue

        dlg = ScreenDialog(
            dialog_id=container.container_id ^ (0x50B0 + idx),
            screen_key=screen_key,
            title=title,
            is_modal=True,
            zones=tuple(zones),
            narrative_texts=narr or (title,),
            raw_root_name=container.root_name,
            summary_text="; ".join(narr[:4]) if narr else title,
            active_shortcuts=(),
        )
        out.append((3, dlg))
    return out


def _is_market_balance_toggle(node: RawNode) -> bool:
    lp = node.path.lower()
    return (
        "/market_balances_tutorial_uses_this/" in lp
        and node.kind == WidgetKind.BUTTON
        and "/cpdxguiflowcontainer/" not in lp
    )


def _is_market_good_button(node: RawNode) -> bool:
    if not node.interactive:
        return False
    lp = node.path.lower()
    if "/market_balances_tutorial_uses_this/" not in lp:
        return False
    if _is_market_balance_toggle(node):
        return False
    return node.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP)


def _format_market_good_entry(
    node: RawNode,
    cat_prefix: str,
    cat_lower: str,
    fallback_idx: int,
) -> tuple[str, str, float | None, str]:
    """Return (formatted_label, bucket ['deficit'|'surplus'|'balanced'], bal_num, sort_name)."""
    good_it, bal_num, bal_str, extra = _split_good_label_and_balance(node.label)
    if not good_it:
        good_it = f"Merce {cat_lower}" if bal_str else f"Merce {cat_lower} {fallback_idx}"

    if bal_num is not None and bal_num < 0:
        bucket = "deficit"
    elif (bal_num is not None and bal_num > 0) or node.selected or bool(extra):
        bucket = "surplus"
    else:
        bucket = "balanced"

    if bal_str and (bal_num is None or abs(bal_num) > 1e-6 or extra):
        lbl = f"{good_it}: {bal_str} ({cat_prefix})"
    else:
        lbl = f"{good_it} ({cat_prefix})"
    if extra:
        lbl = f"{lbl} - {extra}"
    if node.selected and "selezionat" not in lbl.lower():
        lbl = f"{lbl} [Selezionata]"
    return (lbl, bucket, bal_num, _natural_sort_key(good_it))


def _classify_market_good_category(
    node: RawNode,
    *,
    mid_x: float,
    commercial_header_y: float | None,
    right_varie_y: float | None,
    bottom_varie_y: float | None,
) -> tuple[str, str]:
    """Return intuitive CK3 category ('Base', 'Commerciale', or 'Varie') for a market good."""
    del mid_x, right_varie_y
    if bottom_varie_y is not None and node.sort_y >= (bottom_varie_y - 14.0):
        return ("Varie", "varie")
    if commercial_header_y is not None and node.sort_y >= (commercial_header_y - 4.0):
        return ("Commerciale", "commerciale")
    return ("Base", "di base")


def _extract_market_metadata(main_raw: tuple[RawNode, ...]) -> dict[str, object]:
    """Extract market title, owner details, capital, prosperity, toll revenue, and section Y anchors."""
    market_title = ""
    owner_name = ""
    owner_opinion = ""
    market_capital = ""
    prosperity = ""
    tolls_text = ""
    selected_placeholder = ""
    commercial_header_y: float | None = None
    balances_header_y: float | None = None
    right_varie_y: float | None = None
    bottom_varie_y: float | None = None
    extra_selected_texts: list[str] = []

    raw_mid_x = 600.0
    xs = [n.sort_x for n in main_raw if n.sort_x > 0.0]
    if xs:
        raw_mid_x = (min(xs) + max(xs)) * 0.5

    varie_nodes: list[RawNode] = []
    saw_owner_header = False
    for n in main_raw:
        if n.interactive:
            continue
        lp = n.path.lower()
        txt = _normalize_trade_text(n.label)
        if not txt:
            continue
        low = txt.lower()
        if "/market_header/" in lp and not market_title:
            market_title = txt
            continue
        if "/market_balances_tutorial_uses_this/" in lp:
            if low in ("varie", "misc", "misc.", "miscellaneous"):
                varie_nodes.append(n)
            elif not _RE_BARE_INT.match(txt) and ("di base" in low or "basic" in low):
                balances_header_y = n.sort_y if balances_header_y is None else min(balances_header_y, n.sort_y)
            elif not _RE_BARE_INT.match(txt) and any(
                tok in low for tok in ("bilanc", "balance", "quantità commerciabili", "tradable", "merc", "good")
            ):
                commercial_header_y = n.sort_y if commercial_header_y is None else min(commercial_header_y, n.sort_y)
            continue

        if any(m in low for m in _TRADE_MARKET_PLACEHOLDER_MARKERS):
            selected_placeholder = "Nessuna merce selezionata nel mercato"
            continue
        if low.startswith(("entrate dai dazi", "reddito da canon", "toll income", "toll revenue")):
            tolls_text = txt
            continue
        if low.startswith(("prosperità del mercato", "competitività del mercato", "market prosperity")):
            prosperity = txt
            continue
        if low.startswith(("capitale del mercato", "market capital")):
            market_capital = txt
            continue
        if low in ("proprietario del mercato", "market owner"):
            saw_owner_header = True
            continue
        if "/tutorial_highlight_character_view_opinion_heir/" in lp and _RE_BARE_INT.match(txt):
            owner_opinion = txt
            continue
        if saw_owner_header and not owner_name:
            saw_owner_header = False
            if not _RE_BARE_INT.match(txt) and not any(
                low.startswith(pref)
                for pref in (
                    "capitale del mercato",
                    "market capital",
                    "prosperità del mercato",
                    "competitività del mercato",
                    "market prosperity",
                    "entrate dai dazi",
                    "toll income",
                    "toll revenue",
                )
            ):
                owner_name = txt
                continue
        if (
            "/main_content/cpdxguivboxlayout/cpdxguihboxlayout/" in lp
            and not owner_name
            and (balances_header_y is None or n.sort_y > balances_header_y)
            and not _RE_BARE_INT.match(txt)
        ):
            owner_name = txt
            continue
        if (
            "/market_header/" not in lp
            and "/market_balances_tutorial_uses_this/" not in lp
            and not _RE_BARE_INT.match(txt)
            and n.sort_y > 0.0
            and (balances_header_y is None or n.sort_y < balances_header_y)
        ):
            extra_selected_texts.append(txt)

    for vn in varie_nodes:
        if vn.sort_x >= raw_mid_x and (commercial_header_y is None or vn.sort_y < commercial_header_y):
            right_varie_y = vn.sort_y
        else:
            bottom_varie_y = vn.sort_y

    return {
        "market_title": market_title or "Mercato Commerciale",
        "owner_name": owner_name,
        "owner_opinion": owner_opinion,
        "market_capital": market_capital,
        "prosperity": prosperity,
        "tolls_text": tolls_text,
        "selected_placeholder": selected_placeholder,
        "balances_header_y": balances_header_y,
        "commercial_header_y": commercial_header_y,
        "right_varie_y": right_varie_y,
        "bottom_varie_y": bottom_varie_y,
        "extra_selected_texts": dedupe_texts(extra_selected_texts),
    }


def _build_trade_market_main_dialog(
    container: RawContainer,
    main_raw: tuple[RawNode, ...],
    main_enriched: tuple[RawNode, ...],
) -> ScreenDialog:
    meta = _extract_market_metadata(main_raw)
    market_title = str(meta["market_title"])
    owner_name = str(meta["owner_name"])
    owner_opinion = str(meta["owner_opinion"])
    market_capital = str(meta["market_capital"])
    prosperity = str(meta["prosperity"])
    tolls_text = str(meta["tolls_text"])
    selected_placeholder = str(meta["selected_placeholder"])
    balances_header_y: float | None = meta["balances_header_y"]  # type: ignore[assignment]
    commercial_header_y: float | None = meta["commercial_header_y"]  # type: ignore[assignment]
    right_varie_y: float | None = meta["right_varie_y"]  # type: ignore[assignment]
    bottom_varie_y: float | None = meta["bottom_varie_y"]  # type: ignore[assignment]
    extra_selected_texts: tuple[str, ...] = meta["extra_selected_texts"]  # type: ignore[assignment]

    balance_xs = [
        n.sort_x
        for n in main_raw
        if "/market_balances_tutorial_uses_this/" in n.path.lower() and n.sort_x > 0.0
    ]
    mid_x = ((min(balance_xs) + max(balance_xs)) * 0.5) if balance_xs else 600.0

    # Collect mode toggles in order left -> right (never trust stepper fallback strings)
    toggles = sorted(
        (n for n in main_enriched if n.interactive and _is_market_balance_toggle(n)),
        key=lambda n: n.sort_x,
    )
    toggle_widgets: list[WidgetNode] = []
    for tidx, tn in enumerate(toggles):
        raw_tl = _normalize_trade_text(tn.label)
        low_tl = raw_tl.lower()
        if "valore precedente" in low_tl or "valore successivo" in low_tl:
            raw_tl = ""
        if raw_tl:
            tlbl = raw_tl
        elif len(toggles) >= 2:
            tlbl = (
                "Modalità vista: Saldo netto"
                if tidx == 0
                else "Modalità vista: Quantità scambiabili"
            )
        else:
            tlbl = (
                "Modalità vista: Quantità scambiabili"
                if tn.sort_x >= mid_x
                else "Modalità vista: Saldo netto"
            )
        if tn.selected and "attiva" not in tlbl.lower() and "selezionat" not in tlbl.lower():
            tlbl = f"{tlbl} (attiva)"
        toggle_widgets.append(node_to_widget(tn, "market_management", tlbl))

    selected_good_items: list[WidgetNode] = []
    if extra_selected_texts:
        selected_good_items.append(
            _make_summary_card(
                container.container_id ^ 0x5110,
                "trade_market_selected_good_card",
                "selected_good",
                f"Merce selezionata: {'; '.join(extra_selected_texts[:6])}",
            )
        )

    management_controls: list[WidgetNode] = list(toggle_widgets)
    stacked_route_nodes: list[tuple[RawNode, str]] = []
    good_buttons: list[RawNode] = []
    action_items: list[WidgetNode] = []
    ctrl_idx = 0

    for n in main_enriched:
        if not n.interactive:
            continue
        if _is_market_balance_toggle(n):
            continue
        if n.name in _WINDOW_ACTION_NAMES:
            action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
            continue
        if _is_market_good_button(n):
            good_buttons.append(n)
            continue
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue

        lp = n.path.lower()
        in_selected_band = (
            "/market_header/" not in lp
            and "/market_balances_tutorial_uses_this/" not in lp
            and balances_header_y is not None
            and 0.0 < n.sort_y < balances_header_y
        )
        raw_lbl = _normalize_trade_text(n.label)
        if n.name == "toll_level_button":
            lvl = raw_lbl.strip()
            if lvl.lower() in ("livello dazi", "toll level"):
                raw_lbl = "Livello dazi"
            else:
                if lvl.lower() == "mezzo medio":
                    lvl = "Medio"
                raw_lbl = f"Livello dazi: {lvl}" if lvl else "Livello dazi"
        elif (
            not in_selected_band
            and n.kind == WidgetKind.BUTTON
            and not n.name
            and raw_lbl
            and _RE_LEADING_COUNTER.match(raw_lbl)
            and any(kw in raw_lbl.lower() for kw in ("vendit", "avampost", "trade post", "rott", "route"))
        ):
            stacked_route_nodes.append((n, raw_lbl))
            continue
        elif not raw_lbl or (
            n.kind == WidgetKind.PORTRAIT and raw_lbl.lower().startswith("ritratto personaggio")
        ) or (
            n.kind == WidgetKind.BUTTON_GROUP and raw_lbl.lower().startswith("opzione ")
        ):
            if not in_selected_band and n.kind == WidgetKind.PORTRAIT and owner_name:
                raw_lbl = f"Ritratto: Proprietario del mercato, {owner_name}"
                if owner_opinion:
                    raw_lbl = f"{raw_lbl} (opinione {owner_opinion})"
            elif not in_selected_band and n.kind == WidgetKind.BUTTON_GROUP:
                if owner_name:
                    raw_lbl = f"Stemma reame proprietario: {owner_name}"
                else:
                    raw_lbl = "Stemma reame proprietario"
            else:
                ctx_fallback = _collect_row_context_label(n, main_raw)
                fb_lbl = resolve_fallback_label(n.name)
                if fb_lbl:
                    raw_lbl = fb_lbl
                elif ctx_fallback:
                    raw_lbl = ctx_fallback
                elif n.kind == WidgetKind.PORTRAIT:
                    raw_lbl = "Ritratto commerciante"
                else:
                    ctrl_idx += 1
                    raw_lbl = f"Controllo mercato {ctrl_idx}"

        if in_selected_band:
            selected_good_items.append(node_to_widget(n, "selected_good", raw_lbl))
        else:
            management_controls.append(node_to_widget(n, "market_management", raw_lbl))

    # Disambiguate stacked right-panel buttons (Trade Posts, Profit Routes, Distribution Routes)
    stacked_route_nodes.sort(key=lambda item: (item[0].sort_y, item[0].sort_x))
    for sidx, (sn, s_raw_lbl) in enumerate(stacked_route_nodes):
        m_cnt = _RE_LEADING_COUNTER.match(s_raw_lbl)
        cnt_val = m_cnt.group(1) if m_cnt else s_raw_lbl
        low_s = s_raw_lbl.lower()
        if len(stacked_route_nodes) >= 3:
            if sidx == 0:
                s_lbl = f"Avamposti commerciali: {cnt_val}"
            elif sidx == 1:
                s_lbl = f"Rotte di profitto: {cnt_val}"
            else:
                s_lbl = f"Rotte di distribuzione: {cnt_val}"
        elif "/" in cnt_val or any(k in low_s for k in ("vendit", "avampost", "trade post")):
            s_lbl = f"Avamposti commerciali: {cnt_val}"
        elif "distribuz" in low_s or "distribution" in low_s or "rotta commerciale" in low_s:
            s_lbl = f"Rotte di distribuzione: {cnt_val}"
        else:
            s_lbl = f"Rotte di profitto: {cnt_val}"
        management_controls.append(node_to_widget(sn, "market_management", s_lbl))

    # Decision-oriented goods organization: Deficits, Surpluses, and Balanced catalog
    cat_rank_map = {"Base": 0, "Commerciale": 1, "Varie": 2}
    deficit_entries: list[tuple[float, str, RawNode, str]] = []
    surplus_entries: list[tuple[float, str, RawNode, str]] = []
    balanced_entries: list[tuple[int, str, RawNode, str]] = []
    cat_counters: dict[str, int] = {}

    for n in sorted(good_buttons, key=lambda item: (item.sort_y, item.sort_x)):
        cat_prefix, cat_lower = _classify_market_good_category(
            n,
            mid_x=mid_x,
            commercial_header_y=commercial_header_y,
            right_varie_y=right_varie_y,
            bottom_varie_y=bottom_varie_y,
        )
        cat_counters[cat_lower] = cat_counters.get(cat_lower, 0) + 1
        lbl, bucket, bal_num, sort_name = _format_market_good_entry(
            n, cat_prefix, cat_lower, cat_counters[cat_lower]
        )
        if bucket == "deficit":
            deficit_entries.append((bal_num if bal_num is not None else 0.0, sort_name, n, lbl))
        elif bucket == "surplus":
            surplus_entries.append((-(bal_num if bal_num is not None else 0.0), sort_name, n, lbl))
        else:
            balanced_entries.append((cat_rank_map.get(cat_prefix, 9), sort_name, n, lbl))

    deficit_items = [
        node_to_widget(n, "market_deficits", lbl)
        for _, _, n, lbl in sorted(deficit_entries, key=lambda it: (it[0], it[1]))
    ]
    surplus_items = [
        node_to_widget(n, "market_surpluses", lbl)
        for _, _, n, lbl in sorted(surplus_entries, key=lambda it: (it[0], it[1]))
    ]
    balanced_items = [
        node_to_widget(n, "market_balanced", lbl)
        for _, _, n, lbl in sorted(balanced_entries, key=lambda it: (it[0], it[1]))
    ]

    summary_parts = [market_title]
    if owner_name:
        owner_part = f"Proprietario: {owner_name}"
        if owner_opinion:
            owner_part = f"{owner_part} (opinione {owner_opinion})"
        summary_parts.append(owner_part)
    if market_capital:
        summary_parts.append(market_capital)
    if prosperity:
        summary_parts.append(prosperity)
    if tolls_text:
        summary_parts.append(tolls_text)
    if good_buttons:
        summary_parts.append(f"{len(deficit_items)} carenze, {len(surplus_items)} eccedenze")
    if selected_placeholder and not extra_selected_texts:
        summary_parts.append(selected_placeholder)

    card_lbl = ", ".join(summary_parts)
    if deficit_items or surplus_items:
        card_lbl = f"{card_lbl}. Usa Alt più Destra per Carenze da importare ed Eccedenze da esportare."

    management_items: list[WidgetNode] = [
        _make_summary_card(
            container.container_id ^ 0x5120,
            "trade_market_summary_card",
            "market_management",
            card_lbl,
        )
    ]
    management_items.extend(management_controls)

    zones: list[ScreenZone] = []
    if selected_good_items:
        zones.append(make_zone("selected_good", "Merce Selezionata", selected_good_items))
    if management_items:
        zones.append(make_zone("market_management", "Sintesi Mercato, Dazi e Sottofinestre", management_items))
    if deficit_items:
        zones.append(make_zone("market_deficits", "Carenze del Mercato (da importare)", deficit_items))
    if surplus_items:
        zones.append(make_zone("market_surpluses", "Eccedenze del Mercato (da esportare)", surplus_items))
    if balanced_items:
        zones.append(make_zone("market_balanced", "Merci in Pareggio (domanda soddisfatta)", balanced_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    summary_text = "; ".join(p for p in summary_parts if p)
    dyn_title = (
        f"Mercato Commerciale: {market_title}"
        if market_title and market_title != "Mercato Commerciale"
        else SCREEN_TITLES.get("trade_market_window", "Mercato Commerciale")
    )
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="trade_market_window",
        title=dyn_title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=tuple(p for p in summary_parts if p),
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_trade_market_and_subwindows(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> list[tuple[int, ScreenDialog]]:
    """Classify trade_market_window and promote any open market subwindows as foreground modals."""
    del include_labels
    sub_raw = tuple(n for n in raw_nodes if _is_trade_market_subwindow_node(n))
    main_raw = tuple(n for n in raw_nodes if not _is_trade_market_subwindow_node(n))
    sub_enriched = tuple(n for n in enriched_nodes if _is_trade_market_subwindow_node(n))
    main_enriched = tuple(n for n in enriched_nodes if not _is_trade_market_subwindow_node(n))

    result: list[tuple[int, ScreenDialog]] = []
    result.extend(_build_trade_market_subwindows(container, sub_raw, sub_enriched))
    main_dlg = _build_trade_market_main_dialog(container, main_raw, main_enriched)
    if main_dlg.all_items or main_dlg.narrative_texts:
        result.append((4, main_dlg))
    return result


def _build_embedded_subwindow(
    container: RawContainer,
    sub_raw: tuple[RawNode, ...],
    sub_enriched: tuple[RawNode, ...],
    *,
    screen_key: str,
    title: str,
    zone_title: str,
    dialog_xor: int,
) -> tuple[int, ScreenDialog] | None:
    if not sub_raw:
        return None
    narr = tuple(
        txt
        for txt in (
            _normalize_trade_text(n.label)
            for n in sub_raw
            if not n.interactive and n.label.strip()
        )
        if txt and not _RE_BARE_INT.match(txt) and txt.lower() not in IGNORE_SHORT_BADGE_LABELS
    )
    narr = dedupe_texts(list(narr))

    filter_items: list[WidgetNode] = []
    main_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    arrow_map = (
        _detect_arrow_pair_labels(
            sub_enriched,
            "Mercato precedente sulla rotta",
            "Mercato successivo sulla rotta",
        )
        if screen_key == "window_trade_route_planner_needs"
        else {}
    )

    row_idx = 0
    for n in sorted(sub_enriched, key=lambda x: (x.sort_y, x.sort_x)):
        if not n.interactive:
            continue
        if n.name in _WINDOW_ACTION_NAMES:
            action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
            continue
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue
        if n.widget_id in arrow_map:
            lbl = arrow_map[n.widget_id]
        else:
            lbl = _normalize_trade_text(n.label)
            if not lbl or _RE_BARE_INT.match(lbl) or lbl.lower() in IGNORE_SHORT_BADGE_LABELS:
                ctx = _collect_row_context_label(n, sub_raw)
                fb = resolve_fallback_label(n.name)
                if fb and ctx:
                    lbl = f"{fb}: {ctx}"
                elif ctx:
                    lbl = ctx
                elif fb:
                    lbl = fb
                else:
                    row_idx += 1
                    lbl = f"{title}: voce {row_idx}"
        if n.selected and "selezionat" not in lbl.lower():
            lbl = f"{lbl} (selezionato)"
        if n.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or "sort" in n.name.lower() or "filter" in n.path.lower():
            filter_items.append(node_to_widget(n, "search_and_filters", lbl))
        else:
            main_items.append(node_to_widget(n, "main", lbl))

    if screen_key == "window_trade_route_planner_needs":
        needs_guide = "Fabbisogni mercati lungo la rotta. Usa pagina precedente o successiva per sfogliare i beni richiesti."
        emb_txt = f"{needs_guide} Riepilogo: {'; '.join(narr[:5])}" if narr else (needs_guide if main_items else "")
    else:
        emb_txt = f"Riepilogo {title}: {'; '.join(narr[:5])}" if narr else ""
    if emb_txt:
        main_items.insert(
            0,
            _make_summary_card(
                container.container_id ^ (dialog_xor + 1),
                f"{screen_key}_summary_card",
                "main",
                emb_txt,
            ),
        )

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", zone_title, main_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS, filter_items))
    if action_items:
        zones.append(make_zone("window_actions", CANONICAL_ZONE_TITLE_ACTIONS, action_items))
    if not zones:
        return None
    return (
        3,
        ScreenDialog(
            dialog_id=container.container_id ^ dialog_xor,
            screen_key=screen_key,
            title=title,
            is_modal=True,
            zones=tuple(zones),
            narrative_texts=narr or (title,),
            raw_root_name=container.root_name,
            summary_text="; ".join(narr[:3]) if narr else title,
            active_shortcuts=(),
        ),
    )


def classify_trade_window_and_subwindows(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> list[tuple[int, ScreenDialog]]:
    """Classify trade_window and promote trader_character_list_window / competitors_leaderboard_window."""
    del include_labels
    sub_markers: tuple[tuple[str, str, str, str, int], ...] = (
        (
            "/trader_character_list_window/",
            "trader_character_list_window",
            "Elenco Mercanti Commercianti",
            "Mercanti Disponibili",
            0x6100,
        ),
        (
            "/competitors_leaderboard_window/",
            "competitors_leaderboard_window",
            "Classifica Concorrenti Commerciali",
            "Classifica e Quote Commerciali",
            0x6200,
        ),
    )

    result: list[tuple[int, ScreenDialog]] = []
    claimed: set[int] = set()
    for marker, skey, stitle, ztitle, xor_val in sub_markers:
        s_raw = tuple(n for n in raw_nodes if marker in n.path.lower())
        if not s_raw:
            continue
        s_enr = tuple(n for n in enriched_nodes if marker in n.path.lower())
        for n in s_raw:
            claimed.add(n.widget_id)
        built = _build_embedded_subwindow(
            container,
            s_raw,
            s_enr,
            screen_key=skey,
            title=stitle,
            zone_title=ztitle,
            dialog_xor=xor_val,
        )
        if built is not None:
            result.append(built)

    main_raw = tuple(n for n in raw_nodes if n.widget_id not in claimed)
    main_enr = tuple(n for n in enriched_nodes if n.widget_id not in claimed)
    narr = tuple(
        t
        for t in (_normalize_trade_text(x) for x in extract_narrative_texts(main_raw))
        if t and not _is_trade_noise_text(t) and not _RE_BARE_INT.match(t) and t.lower() not in IGNORE_SHORT_BADGE_LABELS
    )
    narr = dedupe_texts(list(narr))

    merchant_cards: list[tuple[float, str]] = []
    for n in main_enr:
        lp_m = n.path.lower()
        if "/characters_grid/" not in lp_m and "/character_list/" not in lp_m:
            continue
        if n.kind == WidgetKind.PORTRAIT and n.label.strip():
            cname = _normalize_trade_text(n.label).split(",", 1)[0].strip()
            if cname:
                merchant_cards.append((n.sort_y, cname))
        elif not n.interactive and n.label.strip():
            txt = _normalize_trade_text(n.label)
            if "società" in txt.lower() or "company" in txt.lower():
                merchant_cards.append((n.sort_y, txt))
    # Deduplicate same-card portrait/text anchors keeping earliest top Y
    dedup_cards: list[tuple[float, str]] = []
    for cy, cname in sorted(merchant_cards, key=lambda pair: (pair[0], pair[1])):
        if dedup_cards and abs(dedup_cards[-1][0] - cy) <= 40.0 and dedup_cards[-1][1].lower() == cname.lower():
            continue
        dedup_cards.append((cy, cname))

    def _nearest_merchant_label(node: RawNode) -> str:
        chosen = ""
        for cy, mname in dedup_cards:
            if cy <= node.sort_y + 18.0:
                chosen = mname
            else:
                break
        if chosen:
            return chosen
        best_d = 140.0
        for cy, mname in dedup_cards:
            d = abs(cy - node.sort_y)
            if d < best_d:
                best_d = d
                chosen = mname
        return chosen

    main_items: list[WidgetNode] = []
    auto_route_items: list[WidgetNode] = []
    routes_items: list[WidgetNode] = []
    competitors_items: list[WidgetNode] = []
    tab_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    dist_auto_on = False

    unlabeled_idx = 0
    for n in main_enr:
        if not n.interactive:
            continue
        if n.name in _WINDOW_ACTION_NAMES:
            action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
            continue
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue

        lp = n.path.lower()
        ln = n.name.lower()
        is_auto_dist = ln == "automate_distribution_routes" or "/automate_distribution_routes" in lp
        if is_auto_dist:
            if n.selected:
                dist_auto_on = True
                auto_lbl = "Automatizza rotte di distribuzione: Attiva (gestione manuale bloccata)"
            else:
                auto_lbl = "Automatizza rotte di distribuzione: Disattiva (attiva per gestione mensile automatica)"
            auto_route_items.append(node_to_widget(n, "routes_and_markets", auto_lbl))
            continue

        lbl = _normalize_trade_text(n.label)
        fb = resolve_fallback_label(n.name)
        if n.kind == WidgetKind.TAB and (not lbl or lbl.lower().startswith(("controllo commercio", "opzione", "scheda"))):
            sc_low = (n.shortcut_hint or "").strip().lower()
            if sc_low == "tab_1" or sc_low.endswith((" più 1", "+1")):
                lbl = "Rotte commerciali"
            elif sc_low == "tab_2" or sc_low.endswith((" più 2", "+2")):
                lbl = "Esperienza commerciale"
            elif sc_low == "tab_3" or sc_low.endswith((" più 3", "+3")):
                lbl = "Mercanti clienti"
        if not lbl or lbl.startswith("Opzione commercio") or _RE_BARE_INT.match(lbl):
            ctx = _collect_row_context_label(n, main_raw)
            if ctx:
                ctx = _RE_ORDINAL_EN.sub(r"\1°", ctx)
            if fb and ctx:
                lbl = f"{fb}: {ctx}"
            elif fb:
                lbl = fb
            elif ctx:
                if n.kind == WidgetKind.BUTTON_GROUP and re.match(r"^\d+°,\s*", ctx):
                    ord_p, place_p = [x.strip() for x in ctx.split(",", 1)]
                    lbl = f"Priorità mercato {ord_p}: {place_p}"
                elif any(k in lp for k in ("/routes", "/routes_area/", "/profit_routes", "/distribution_routes")):
                    lbl = f"Rotta commerciale: {ctx}"
                elif any(k in lp for k in ("/markets", "/trade_markets")):
                    lbl = f"Mercato: {ctx}"
                elif any(k in lp for k in ("/competitors", "/clients", "/merchants", "/characters_grid/")):
                    lbl = f"Concorrente o cliente: {ctx}"
                else:
                    lbl = ctx
            else:
                unlabeled_idx += 1
                lbl = f"Controllo commercio {unlabeled_idx}"
        elif fb and lbl.isdigit():
            lbl = f"{fb} ({lbl})"
        elif "trade good" in lbl.lower():
            lbl = _localize_trade_good_label(lbl)

        in_client_card = "/character_list/" in lp or "/characters_grid/" in lp
        if in_client_card and ln in (
            "suzerain_modify_tributary_contract_interaction",
            "grant_merchant_charter_interaction",
            "revoke_merchant_charter_interaction",
            "commission_trade_route_interaction",
        ):
            m_name = _nearest_merchant_label(n)
            if m_name and m_name.lower() not in lbl.lower():
                lbl = f"{lbl}: {m_name}"

        if n.selected and "selezionat" not in lbl.lower():
            lbl = f"{lbl} (selezionato)"

        if n.kind == WidgetKind.TAB:
            tab_items.append(node_to_widget(n, "tabs", lbl))
        elif n.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or "sort" in ln or "/filters/" in lp:
            filter_items.append(node_to_widget(n, "search_and_filters", lbl))
        elif "/competitors_grid/" in lp or (
            not in_client_card
            and any(k in ln for k in ("charter", "competitor", "invite_merchants", "sponsor_merchant_company", "trade_monopoly"))
        ):
            competitors_items.append(node_to_widget(n, "competitors", lbl))
        elif in_client_card or any(
            k in lp
            for k in (
                "/routes",
                "/routes_area/",
                "/used_stops/",
                "/unused_stops/",
                "/profit_history_graph/",
                "/profit_routes",
                "/distribution_routes",
                "/markets",
                "/trade_markets",
                "/clients",
                "/company_size/",
            )
        ):
            routes_items.append(node_to_widget(n, "routes_and_markets", lbl))
        else:
            main_items.append(node_to_widget(n, "main", lbl))

    if auto_route_items:
        routes_items = auto_route_items + routes_items

    active_tab_lbl = next((t.label for t in tab_items if t.selected), "")
    active_tab_clean = active_tab_lbl.replace(" (selezionato)", "").strip()
    active_tab_low = active_tab_lbl.lower()
    active_tab_guide = ""
    routes_zone_title = "Rotte, Mercati e Clienti"
    if "mercanti clienti" in active_tab_low or "client merchants" in active_tab_low:
        active_tab_guide = "Scheda attiva: Mercanti clienti. Qui puoi commissionare rotte o gestire contratti mercantili."
        routes_zone_title = "Mercanti Clienti e Azioni Contrattuali"
    elif "rotte commerciali" in active_tab_low or "trade routes" in active_tab_low:
        active_tab_guide = "Scheda attiva: Rotte commerciali. Consulta rotte attive e priorità dei mercati."
        routes_zone_title = "Rotte Commerciali Attive"
    elif any(k in active_tab_low for k in ("partecipazioni", "esperienza", "expertise", "shares")):
        active_tab_guide = f"Scheda attiva: {active_tab_clean}. Consulta mercati e partecipazioni."
        routes_zone_title = "Mercati e Partecipazioni"

    if dist_auto_on and ("rotte commerciali" in active_tab_low or "trade routes" in active_tab_low or not active_tab_low):
        auto_notice = "Automazione rotte di distribuzione attiva: creazione e modifica manuale bloccate."
        active_tab_guide = f"{active_tab_guide} {auto_notice}".strip()

    clean_tw_narr = [
        t
        for t in narr
        if t.strip().lower() not in ("commercio", active_tab_clean.lower())
        and not _RE_BARE_NUM.match(t.strip())
    ]

    if (clean_tw_narr or active_tab_guide) and (main_items or routes_items or competitors_items or tab_items or narr):
        parts_tw: list[str] = []
        if active_tab_guide:
            parts_tw.append(active_tab_guide)
        if clean_tw_narr:
            parts_tw.append(f"Riepilogo Commercio: {'; '.join(clean_tw_narr[:4])}")
        card_zone_key = "routes_and_markets" if (not main_items and routes_items) else "main"
        card_node = _make_summary_card(
            container.container_id ^ 0x6001,
            "trade_summary_card",
            card_zone_key,
            " ".join(parts_tw),
        )
        if card_zone_key == "routes_and_markets":
            routes_items.insert(0, card_node)
        else:
            main_items.insert(0, card_node)

    zones: list[ScreenZone] = []
    if tab_items:
        zones.append(make_zone("tabs", "Schede Commercio", tab_items))
    if main_items:
        zones.append(make_zone("main", "Panoramica e Azioni Commerciali", main_items))
    if routes_items:
        zones.append(make_zone("routes_and_markets", routes_zone_title, routes_items))
    if competitors_items:
        zones.append(make_zone("competitors", "Concorrenti e Monopoli", competitors_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", "Ricerca e Filtri", filter_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    main_dlg = ScreenDialog(
        dialog_id=container.container_id,
        screen_key="trade_window",
        title=SCREEN_TITLES.get("trade_window", "Commercio"),
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narr or ("Commercio",),
        raw_root_name=container.root_name,
        summary_text="; ".join(narr[:4]) if narr else "Commercio",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )
    if main_dlg.all_items or main_dlg.narrative_texts:
        result.append((5, main_dlg))
    return result


def classify_trade_route_planner_and_subwindows(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> list[tuple[int, ScreenDialog]]:
    """Classify trade_route_planner_window and promote trader selector and needs subwindows."""
    del include_labels
    sub_markers: tuple[tuple[tuple[str, ...], str, str, str, int], ...] = (
        (
            ("/trader_planner_character_list_window/",),
            "trader_planner_character_list_window",
            "Seleziona Mercante per la Rotta",
            "Mercanti Assegnabili alla Rotta",
            0x7100,
        ),
        (
            ("/window_trade_route_planner_needs/", "/trade_route_planner_window/cpdxguiwindow/"),
            "window_trade_route_planner_needs",
            "Fabbisogni e Domanda della Rotta",
            "Merci Richieste lungo il Percorso",
            0x7200,
        ),
    )

    result: list[tuple[int, ScreenDialog]] = []
    claimed: set[int] = set()
    for markers, skey, stitle, ztitle, xor_val in sub_markers:
        s_raw = tuple(n for n in raw_nodes if n.widget_id not in claimed and any(m in n.path.lower() for m in markers))
        if not s_raw:
            continue
        s_enr = tuple(n for n in enriched_nodes if n.widget_id not in claimed and any(m in n.path.lower() for m in markers))
        for n in s_raw:
            claimed.add(n.widget_id)
        built = _build_embedded_subwindow(
            container,
            s_raw,
            s_enr,
            screen_key=skey,
            title=stitle,
            zone_title=ztitle,
            dialog_xor=xor_val,
        )
        if built is not None:
            result.append(built)

    main_raw = tuple(n for n in raw_nodes if n.widget_id not in claimed)
    main_enr = tuple(n for n in enriched_nodes if n.widget_id not in claimed)
    narr = tuple(
        t
        for t in (_normalize_trade_text(x) for x in extract_narrative_texts(main_raw))
        if t and not _RE_BARE_INT.match(t) and t.lower() not in IGNORE_SHORT_BADGE_LABELS
    )
    narr = dedupe_texts(list(narr))

    main_items: list[WidgetNode] = []
    goods_items: list[WidgetNode] = []
    tab_items: list[WidgetNode] = []
    filter_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    known_it_goods = {v.lower() for v in TRADE_GOOD_NAMES_IT.values()} | {
        v.lower() for v in TRADE_GOOD_EXTRA_NAMES_IT.values()
    } | {v.lower() for v in TRADE_GOOD_CATEGORIES_IT.values()}

    good_idx = 0
    ctrl_idx = 0
    for n in main_enr:
        if not n.interactive:
            continue
        if n.name in _WINDOW_ACTION_NAMES:
            action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
            continue
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue

        lp = n.path.lower()
        ln = n.name.lower()
        raw_clean = _normalize_trade_text(n.label)
        good_it_probe, _, _, _ = _split_good_label_and_balance(n.label)
        is_route_action = ln in ("clear_goods", "clear_markets", "start_button", "confirm_button")
        is_good = (not is_route_action) and (
            any(
                k in lp
                for k in (
                    "/trade_route_planner_carried_goods",
                    "/trade_route_planner_basic_goods",
                    "/trade_route_planner_recommended_goods",
                    "/trade_good_types_grid/",
                    "/hbox_planner_all_goods_category",
                    "/hbox_potential_trade_goods",
                    "/vbox_recommended_trades",
                    "/trade_good",
                )
            )
            or raw_clean.lower().startswith(("trade good ", "trade_good_"))
            or n.label.strip().lstrip(",").strip().lower().startswith(("trade good ", "trade_good_"))
            or (bool(good_it_probe) and good_it_probe.lower() in known_it_goods)
        )

        lbl = _localize_trade_good_label(n.label) if is_good else raw_clean
        fb = resolve_fallback_label(n.name)
        if not lbl or lbl.startswith("Opzione commercio"):
            ctx = _collect_row_context_label(n, main_raw)
            if fb and ctx:
                lbl = f"{fb}: {ctx}"
            elif fb:
                lbl = fb
            elif ctx:
                lbl = ctx
            elif is_good:
                good_idx += 1
                lbl = f"Merce rotta {good_idx}"
            else:
                ctrl_idx += 1
                lbl = f"Controllo rotta {ctrl_idx}"
        elif _RE_BARE_INT.match(lbl) and is_good:
            good_idx += 1
            lbl = f"Merce rotta {good_idx}, saldo {lbl}"

        if n.selected and "selezionat" not in lbl.lower():
            lbl = f"{lbl} (selezionato)"

        if n.kind == WidgetKind.TAB:
            tab_items.append(node_to_widget(n, "tabs", lbl))
        elif n.kind in (WidgetKind.EDIT, WidgetKind.DROPDOWN) or "sort" in ln or "/filters/" in lp:
            filter_items.append(node_to_widget(n, "search_and_filters", lbl))
        elif is_good:
            goods_items.append(node_to_widget(n, "goods", lbl))
        else:
            main_items.append(node_to_widget(n, "main", lbl))

    confirm_rp = next(
        (
            it
            for it in main_items
            if it.kind == WidgetKind.BUTTON
            and it.enabled
            and any(k in it.label.lower() for k in ("conferm", "avvia", "crea", "salva"))
        ),
        None,
    )
    step_rp_hint = (
        f"Pronto per confermare ({confirm_rp.label})."
        if confirm_rp is not None
        else "Usa Alt più Destra fino a Passo 2 per scegliere o modificare le merci."
    )
    guide_txt = (
        f"{len(goods_items)} merci in lista. {step_rp_hint} "
        "NVDA più Shift più R apre Radar Mappa; Shift più Invio rimuove una merce"
    )
    summary_body = f"{'; '.join(narr[:6])}. {guide_txt}" if narr else guide_txt
    main_items.insert(
        0,
        _make_summary_card(
            container.container_id ^ 0x7001,
            "route_planner_summary_card",
            "main",
            f"Riepilogo Rotta: {summary_body}",
        ),
    )

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Passo 1: Stato Rotta, Mercati e Conferma", main_items))
    if goods_items:
        zones.append(make_zone("goods", "Passo 2: Merci da Caricare", goods_items))
    if tab_items:
        zones.append(make_zone("tabs", "Schede Pianificatore", tab_items))
    if filter_items:
        zones.append(make_zone("search_and_filters", "Ricerca e Filtri", filter_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    main_dlg = ScreenDialog(
        dialog_id=container.container_id,
        screen_key="trade_route_planner_window",
        title=SCREEN_TITLES.get("trade_route_planner_window", "Pianificatore Rotte Commerciali"),
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narr or ("Pianificatore Rotte Commerciali",),
        raw_root_name=container.root_name,
        summary_text="; ".join(narr[:4]) if narr else "Pianificatore Rotte Commerciali",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )
    if main_dlg.all_items or main_dlg.narrative_texts:
        result.append((5, main_dlg))
    return result


def classify_window_trade_good(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify window_trade_good with focused good summary, map submodes, and sibling goods."""
    del include_labels
    narr = tuple(
        t
        for t in (_normalize_trade_text(x) for x in extract_narrative_texts(raw_nodes))
        if t and not _RE_BARE_INT.match(t) and t.lower() not in IGNORE_SHORT_BADGE_LABELS
    )
    narr = dedupe_texts(list(narr))

    main_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    if narr:
        main_items.append(
            _make_summary_card(
                container.container_id ^ 0x8001,
                "trade_good_summary_card",
                "main",
                f"Bene Commerciale: {'; '.join(narr[:5])}. Scegli una modalità di vista o consulta produzione e beni correlati.",
            )
        )

    good_idx = 0
    for n in enriched_nodes:
        if not n.interactive:
            continue
        if n.name in _WINDOW_ACTION_NAMES:
            action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
            continue
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue

        lbl = _localize_trade_good_label(n.label)
        fb = resolve_fallback_label(n.name)
        if not lbl or lbl.startswith("Opzione"):
            ctx = _collect_row_context_label(n, raw_nodes)
            if fb and ctx:
                lbl = f"{fb}: {ctx}"
            elif fb:
                lbl = fb
            elif ctx:
                lbl = ctx
            else:
                good_idx += 1
                lbl = f"Bene correlato {good_idx}"
        if n.selected and "selezionat" not in lbl.lower():
            lbl = f"{lbl} (selezionato)"
        main_items.append(node_to_widget(n, "main", lbl))

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Dettagli e Sottomodalità Bene Commerciale", main_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    active_good_name = ""
    for n in enriched_nodes:
        if n.selected and n.label.strip():
            cand, _, _, _ = _split_good_label_and_balance(n.label)
            if cand and "modalità" not in cand.lower():
                active_good_name = cand
                break
    dyn_title = (
        f"Bene Commerciale: {active_good_name}"
        if active_good_name
        else SCREEN_TITLES.get("window_trade_good", "Bene Commerciale")
    )

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="window_trade_good",
        title=dyn_title,
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narr or ("Bene Commerciale",),
        raw_root_name=container.root_name,
        summary_text="; ".join(narr[:4]) if narr else "Bene Commerciale",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def classify_barter_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify barter_window mapping unnamed header button_groups to Apri finestra Armata / Insediamento."""
    del include_labels
    raw_narr = [
        t
        for t in (_normalize_trade_text(x) for x in extract_narrative_texts(raw_nodes))
        if t and not _RE_BARE_INT.match(t) and t.lower() not in IGNORE_SHORT_BADGE_LABELS
    ]
    seen_pct: set[str] = set()
    cleaned_narr: list[str] = []
    for txt in raw_narr:
        m_pct = re.search(r"(\d+%)\s*$", txt)
        if m_pct and "progresso" in txt.lower():
            pct_tok = m_pct.group(1)
            if pct_tok in seen_pct:
                continue
            seen_pct.add(pct_tok)
        cleaned_narr.append(txt)
    narr = dedupe_texts(cleaned_narr)

    main_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    if narr:
        main_items.append(
            _make_summary_card(
                container.container_id ^ 0x8101,
                "barter_summary_card",
                "main",
                f"Stato Baratto: {'; '.join(narr[:6])}. Controlla progresso e beni, poi attiva l'azione di baratto.",
            )
        )

    # Identify unnamed header action button_groups from window_barter.gui (OpenArmyWindow / OpenHoldingView)
    unnamed_header_groups = sorted(
        (
            n
            for n in enriched_nodes
            if n.interactive
            and n.kind == WidgetKind.BUTTON_GROUP
            and n.name not in _WINDOW_ACTION_NAMES
            and n.name not in DECORATIVE_WIDGET_NAMES
            and not _normalize_trade_text(n.label)
            and "/barterer_realm/" not in n.path.lower()
            and "/defending_realm/" not in n.path.lower()
        ),
        key=lambda item: reading_order_key(item, row_tol_px=ROW_SORT_TOL_COMPACT_PX),
    )
    group_label_map: dict[int, str] = {}
    if len(unnamed_header_groups) >= 2:
        group_label_map[unnamed_header_groups[0].widget_id] = "Apri finestra Armata"
        group_label_map[unnamed_header_groups[1].widget_id] = "Apri finestra Insediamento"
    elif len(unnamed_header_groups) == 1:
        g = unnamed_header_groups[0]
        gp = g.path.lower()
        group_label_map[g.widget_id] = (
            "Apri finestra Armata"
            if ("army" in gp or "armat" in gp)
            else "Apri finestra Insediamento"
        )

    ctrl_idx = 0
    for n in enriched_nodes:
        if not n.interactive:
            continue
        if n.name in _WINDOW_ACTION_NAMES:
            action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
            continue
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue

        lp = n.path.lower()
        lbl = _normalize_trade_text(n.label)
        if not lbl or lbl.startswith("Opzione"):
            if n.widget_id in group_label_map:
                lbl = group_label_map[n.widget_id]
            elif "/barterer_realm/" in lp or "barterer_realm" in n.name.lower():
                lbl = "Stemma: Reame in Baratto"
            elif "/defending_realm/" in lp or "defending_realm" in n.name.lower():
                lbl = "Stemma: Reame Difensore"
            else:
                fb = resolve_fallback_label(n.name)
                ctx = _collect_row_context_label(n, raw_nodes)
                if fb and ctx:
                    lbl = f"{fb}: {ctx}"
                elif fb:
                    lbl = fb
                elif ctx:
                    lbl = ctx
                else:
                    ctrl_idx += 1
                    lbl = f"Controllo baratto {ctrl_idx}"
        main_items.append(node_to_widget(n, "main", lbl))

    zones: list[ScreenZone] = []
    if main_items:
        zones.append(make_zone("main", "Stato e Azioni Baratto", main_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="barter_window",
        title=SCREEN_TITLES.get("barter_window", "Baratto"),
        is_modal=False,
        zones=tuple(zones),
        narrative_texts=narr or ("Baratto",),
        raw_root_name=container.root_name,
        summary_text="; ".join(narr[:4]) if narr else "Baratto",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _format_trade_interaction_good(raw_lbl: str, fallback_idx: int) -> str:
    """Format a trade good or category button inside trade_market_interaction_window into clear Italian."""
    good_it, bal_num, bal_str, extra = _split_good_label_and_balance(raw_lbl)
    norm = _normalize_trade_text(raw_lbl)
    if not good_it and _RE_SIGNED_NUMBER.match(norm):
        return f"Merce {fallback_idx}: saldo {norm}"
    if not good_it:
        return norm or f"Merce o categoria {fallback_idx}"
    if bal_str and bal_num is not None:
        if bal_num < 0:
            base = f"{good_it}: carenza {bal_str}"
        elif bal_num > 0:
            base = f"{good_it}: eccedenza {bal_str}"
        else:
            base = f"{good_it}: saldo {bal_str}"
    elif bal_str:
        base = f"{good_it}: saldo {bal_str}"
    else:
        base = good_it
    if extra:
        return f"{base} ({extra})"
    return base


def _merge_interaction_summary_texts(raw_nodes: tuple[RawNode, ...], header_title: str) -> tuple[str, tuple[str, ...]]:
    """Build clean Italian summary string and narrative tuple filtering - No.XX and placeholder noise."""
    static_nodes = sorted(
        (
            n
            for n in raw_nodes
            if not n.interactive and n.label.strip() and "/trade_market_list/" not in n.path.lower()
        ),
        key=lambda item: reading_order_key(item, row_tol_px=ROW_SORT_TOL_COMPACT_PX),
    )
    parts: list[str] = []
    selected_market = ""
    toll_cur = ""
    for n in raw_nodes:
        lp = n.path.lower()
        if n.interactive and "/trade_market_list/" in lp and n.selected and n.label.strip():
            selected_market = _normalize_trade_text(n.label)
            break

    skip_idx: set[int] = set()
    for i, n in enumerate(static_nodes):
        if i in skip_idx:
            continue
        txt = _normalize_trade_text(n.label)
        if _is_trade_noise_text(txt) or _RE_BARE_INT.match(txt) or txt.lower() in IGNORE_SHORT_BADGE_LABELS:
            continue
        lp = n.path.lower()
        if txt.lower() in ("costo:", "cost:"):
            sib_candidates = [
                (abs(m.sort_x - n.sort_x), j, m)
                for j, m in enumerate(static_nodes)
                if j != i
                and j not in skip_idx
                and abs(m.sort_y - n.sort_y) <= 20.0
                and m.sort_x >= n.sort_x
            ]
            if sib_candidates:
                sib_candidates.sort(key=lambda tup: (tup[0], tup[1]))
                _, sib_j, sib_m = sib_candidates[0]
                nxt_txt = _normalize_trade_text(sib_m.label)
                if nxt_txt and not _is_trade_noise_text(nxt_txt):
                    if sib_j < i:
                        parts = [p for p in parts if p != nxt_txt]
                    else:
                        skip_idx.add(sib_j)
                    parts.append(f"Costo: {nxt_txt}")
                    continue
        if "/toll_level_selection/" in lp and not toll_cur:
            toll_cur = txt
        if txt == header_title and parts:
            continue
        parts.append(txt)

    if selected_market:
        parts.insert(1 if parts and parts[0] == header_title else 0, f"Mercato: {selected_market}")
    # Filter checkbox sibling labels (already spoken on the checkbox controls in zone 1)
    checkbox_y = {
        n.sort_y
        for n in raw_nodes
        if n.interactive and n.kind == WidgetKind.TOGGLE
    }
    toggle_texts = {
        _normalize_trade_text(n.label).lower()
        for n in raw_nodes
        if not n.interactive
        and n.label.strip()
        and any(abs(n.sort_y - ty) <= 24.0 for ty in checkbox_y)
    }
    filtered = [p for p in parts if p.lower() not in toggle_texts]
    narr = dedupe_texts(filtered or parts)
    if not narr:
        return (header_title, (header_title,))
    return (". ".join(narr[:7]), narr)


def classify_trade_market_interaction_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Dedicated NVDA-First classifier for trade_market_interaction_window (route commissions, tolls, monopolies)."""
    del include_labels
    header_title = ""
    for n in raw_nodes:
        if n.name in ("header_text", "title") and n.label.strip():
            header_title = _normalize_trade_text(n.label)
            break
    if not header_title:
        header_title = SCREEN_TITLES.get("trade_market_interaction_window", "Interazione Mercato")

    summary_text, narr = _merge_interaction_summary_texts(raw_nodes, header_title)

    # Identify market buttons in trade_market_list so adjacent view-market icon buttons carry their market name
    market_rows: list[tuple[float, str]] = []
    for n in enriched_nodes:
        lp = n.path.lower()
        if "/trade_market_list/" in lp and n.interactive and n.kind == WidgetKind.BUTTON:
            lbl_m = _normalize_trade_text(n.label)
            if lbl_m and not lbl_m.lower().startswith("opzione ") and n.width >= 120.0:
                market_rows.append((n.sort_y, lbl_m))
            elif lbl_m and n.width == 0.0 and not _is_trade_noise_text(lbl_m):
                market_rows.append((n.sort_y, lbl_m))

    toll_arrow_map = _detect_arrow_pair_labels(
        enriched_nodes,
        "Livello pedaggio precedente",
        "Livello pedaggio successivo",
        path_filter="/toll_level_selection/",
    )

    static_labels = [
        (n, _normalize_trade_text(n.label))
        for n in raw_nodes
        if not n.interactive and n.label.strip() and not _is_trade_noise_text(n.label)
    ]

    summary_items: list[WidgetNode] = []
    market_items: list[WidgetNode] = []
    enabled_goods_items: list[WidgetNode] = []
    unavailable_goods_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []

    good_idx = 0
    opt_idx = 0
    for n in enriched_nodes:
        if not n.interactive:
            continue
        if n.name in _WINDOW_ACTION_NAMES:
            action_items.append(node_to_widget(n, "window_actions", _window_action_label(n)))
            continue
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue

        lp = n.path.lower()
        ln = n.name.lower()
        lbl = _normalize_trade_text(n.label)

        if "/trade_market_list/" in lp or "/trade_market_grid/" in lp:
            is_view_mkt_btn = not lbl or lbl.lower().startswith("opzione ") or (0.0 < n.width <= 72.0)
            if is_view_mkt_btn:
                paired_mkt = ""
                for my, mlbl in market_rows:
                    if abs(my - n.sort_y) <= 28.0:
                        paired_mkt = mlbl
                        break
                lbl = f"Apri scheda mercato: {paired_mkt}" if paired_mkt else "Apri scheda mercato"
                action_items.append(node_to_widget(n, "window_actions", lbl))
            else:
                if n.selected and "selezionat" not in lbl.lower():
                    lbl = f"{lbl} (selezionato)"
                market_items.append(node_to_widget(n, "markets", lbl))
            continue

        if any(
            frag in lp
            for frag in (
                "/interaction_window_trade_good_list_picker/",
                "/trade_good_grid_small/",
                "/vbox_trade_good_list_picker/",
                "/trade_category_area/",
                "/vbox_trade_category_list_picker/",
            )
        ):
            good_idx += 1
            lbl = _format_trade_interaction_good(n.label, good_idx)
            if n.selected and "selezionat" not in lbl.lower():
                lbl = f"{lbl} (selezionato)"
            if n.enabled:
                enabled_goods_items.append(node_to_widget(n, "goods_or_categories", lbl))
            else:
                unavailable_goods_items.append(node_to_widget(n, "unavailable_goods", lbl))
            continue

        if n.widget_id in toll_arrow_map:
            lbl = toll_arrow_map[n.widget_id]
        elif ln == "send_offer_button" or ln == "send_button":
            if not lbl or lbl.lower() == "send offer button":
                lbl = resolve_fallback_label(n.name) or header_title
        elif n.kind == WidgetKind.TOGGLE and (not lbl or lbl.lower() == "casella di spunta"):
            best_sib = ""
            best_dy = 28.0
            for ln_node, ln_txt in static_labels:
                dy = abs(ln_node.sort_y - n.sort_y)
                if dy < best_dy and ln_txt:
                    best_dy = dy
                    best_sib = ln_txt
            lbl = best_sib or "Opzione interazione"
        elif not lbl or lbl.lower().startswith("opzione "):
            fb = resolve_fallback_label(n.name)
            ctx = _collect_row_context_label(n, raw_nodes)
            if _is_trade_noise_text(ctx):
                ctx = ""
            if fb and ctx:
                lbl = f"{fb}: {ctx}"
            elif fb:
                lbl = fb
            elif ctx:
                lbl = ctx
            else:
                opt_idx += 1
                lbl = f"Opzione interazione {opt_idx}"

        if n.selected and "selezionat" not in lbl.lower():
            lbl = f"{lbl} (selezionato)"
        summary_items.append(node_to_widget(n, "summary_and_confirm", lbl))

    def _is_send_btn(w: WidgetNode) -> bool:
        return w.name in ("send_offer_button", "send_button")

    summary_items.sort(
        key=lambda w: (
            1 if _is_send_btn(w) else 0,
            *reading_order_key(w, row_tol_px=ROW_SORT_TOL_STANDARD_PX),
        )
    )
    sort_by_reading_order(enabled_goods_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(unavailable_goods_items, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    action_items.sort(
        key=lambda w: (
            0 if w.label.startswith("Apri scheda mercato") else 1,
            w.sort_y,
            w.sort_x,
        )
    )

    step_num = 1
    markets_title = ""
    if market_items:
        markets_title = f"Passo {step_num}: Scelta Mercato Commerciale"
        step_num += 1
    goods_title = ""
    if enabled_goods_items:
        goods_title = f"Passo {step_num}: Merci o Categorie Disponibili"
        step_num += 1
    confirm_title = ""
    if summary_items:
        confirm_title = f"Passo {step_num}: Opzioni e Conferma"
        step_num += 1

    sel_mkt = next((m.label.replace(" (selezionato)", "").strip() for m in market_items if m.selected), "")
    sel_good = next((g.label.replace(" (selezionato)", "").strip() for g in enabled_goods_items if g.selected), "")
    cost_str = next((p.strip() for p in narr if p.strip().lower().startswith("costo:")), "")
    if not cost_str:
        m_cost = re.search(r"Costo:\s*.*?(?=\.\s|[;\n]|$)", summary_text, re.IGNORECASE)
        cost_str = m_cost.group(0).strip() if m_cost else ""
    send_btn = next((w for w in summary_items if _is_send_btn(w)), None)

    status_parts: list[str] = []
    if market_items:
        if sel_mkt and len(market_items) == 1:
            status_parts.append(f"Mercato unico già selezionato: {sel_mkt}")
        elif sel_mkt:
            status_parts.append(f"Mercato selezionato: {sel_mkt}")
        else:
            status_parts.append("Mercato: nessuno selezionato")
    if enabled_goods_items:
        if sel_good:
            status_parts.append(f"Scelta attuale: {sel_good}")
        else:
            status_parts.append("Merce o categoria: nessuna selezionata")
    elif unavailable_goods_items and not enabled_goods_items:
        status_parts.append("Nessuna merce disponibile selezionabile in questo mercato")
    if cost_str:
        status_parts.append(cost_str)

    if send_btn is not None and send_btn.enabled:
        next_step_msg = f"Pronto per inviare ({send_btn.label}). Premi Alt più Destra fino a {confirm_title}."
    elif market_items and not sel_mkt:
        next_step_msg = f"Prossimo passo: premi Alt più Destra per {markets_title}."
    elif enabled_goods_items and not sel_good:
        next_step_msg = f"Prossimo passo: premi Alt più Destra per {goods_title} ({len(enabled_goods_items)} disponibili)."
    elif unavailable_goods_items and not enabled_goods_items:
        next_step_msg = "Nessuna merce disponibile qui. Cambia mercato o consulta Merci o Categorie Non Disponibili con Alt più Destra."
    elif send_btn is not None and not send_btn.enabled:
        next_step_msg = f"Attenzione: {send_btn.label} non ancora disponibile in {confirm_title}. Controlla il costo o premi NVDA più D sul pulsante."
    elif summary_items:
        next_step_msg = f"Prossimo passo: premi Alt più Destra per {confirm_title}."
    else:
        next_step_msg = "Usa Alt più Destra per esplorare le opzioni disponibili."
    status_parts.append(next_step_msg)

    status_items = [
        _make_summary_card(
            container.container_id ^ 0x8200,
            "trade_interaction_status_card",
            "status_and_next_step",
            ". ".join(status_parts),
        )
    ]

    has_market_links = any(w.label.startswith("Apri scheda mercato") for w in action_items)
    actions_title = "Azioni Finestra e Schede Mercato" if has_market_links else "Azioni Finestra"

    zones: list[ScreenZone] = []
    if status_items:
        zones.append(make_zone("status_and_next_step", "Stato e Prossimo Passo", status_items))
    if market_items:
        zones.append(make_zone("markets", markets_title, market_items))
    if enabled_goods_items:
        zones.append(make_zone("goods_or_categories", goods_title, enabled_goods_items))
    if summary_items:
        zones.append(make_zone("summary_and_confirm", confirm_title, summary_items))
    if unavailable_goods_items:
        zones.append(make_zone("unavailable_goods", "Merci o Categorie Non Disponibili", unavailable_goods_items))
    if action_items:
        zones.append(make_zone("window_actions", actions_title, action_items))

    base_title = SCREEN_TITLES.get("trade_market_interaction_window", "Interazione Mercato")
    dyn_title = (
        f"{base_title}: {header_title}"
        if header_title and header_title.lower() != base_title.lower()
        else base_title
    )

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="trade_market_interaction_window",
        title=dyn_title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=narr,
        raw_root_name=container.root_name,
        summary_text=summary_text,
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


__all__ = [
    "classify_barter_window",
    "classify_trade_market_and_subwindows",
    "classify_trade_market_interaction_window",
    "classify_trade_route_planner_and_subwindows",
    "classify_trade_window_and_subwindows",
    "classify_window_trade_good",
]
