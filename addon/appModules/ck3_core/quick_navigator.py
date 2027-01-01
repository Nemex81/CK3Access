# -*- coding: UTF-8 -*-
"""Pure core models and filtering helpers for the NVDA Quick Navigator dialog (zero UI/Win32 imports)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import unicodedata

from .gameplay_classifier import is_masked_password_placeholder
from .models import ScreenDialog, WidgetKind, WidgetNode


def _fold_search_text(text: str) -> str:
    """Lowercase and strip accents/diacritics so ASCII typing matches Italian accented text."""
    norm = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()


@dataclass(frozen=True)
class QuickNavEntry:
    """Flattened navigable entry displayed inside the NVDA Quick Navigator list."""

    screen_key: str
    screen_title: str
    zone_index: int
    zone_key: str
    zone_title: str
    item_index: int
    widget: WidgetNode
    display_label: str
    search_haystack: str


@dataclass(frozen=True)
class QuickNavModel:
    """Immutable view model for the modeless CK3 Quick Navigator dialog."""

    screen_key: str
    screen_title: str
    summary_text: str
    details_text: str
    zone_choices: tuple[tuple[str, str], ...]
    entries: tuple[QuickNavEntry, ...]
    initial_index: int = 0


def _format_entry_display(widget: WidgetNode, resolved_label: str, zone_title: str) -> str:
    lbl = (resolved_label or widget.label or "").strip() or "Elemento"
    tags: list[str] = []
    if not widget.interactive or widget.kind == WidgetKind.LABEL:
        tags.append("etichetta")
    else:
        if not widget.enabled:
            tags.append("disattivato")
        if widget.kind == WidgetKind.EDIT:
            ed = (widget.edit_text or "").strip()
            if widget.edit_is_password and ed and not is_masked_password_placeholder(ed):
                ed = f"protetto, {len(ed)} caratteri"
            if ed and ed.lower() != lbl.lower():
                tags.append(ed)
            tags.append("campo testo attivo" if widget.has_native_focus else "campo testo")
        elif widget.kind == WidgetKind.DROPDOWN:
            tags.append("menu a tendina aperto" if widget.dropdown_open is True else "menu a tendina")
        elif widget.kind == WidgetKind.SLIDER:
            if widget.progress_val is not None and widget.progress_max > widget.progress_min:
                pct = max(
                    0,
                    min(
                        100,
                        int(round((widget.progress_val - widget.progress_min) * 100.0 / (widget.progress_max - widget.progress_min))),
                    ),
                )
                tags.append(f"cursore {pct} percento")
            elif widget.progress_val is not None:
                tags.append(f"cursore {round(widget.progress_val, 1):g}")
            else:
                tags.append("cursore")
        elif widget.kind == WidgetKind.TOGGLE:
            tags.append("spuntato" if widget.selected else "non spuntato")
        elif widget.kind == WidgetKind.TAB and widget.selected:
            tags.append("selezionato")
    grp_lbl = (widget.group_label or "").strip()
    if grp_lbl and grp_lbl.lower() not in lbl.lower() and grp_lbl.lower() != zone_title.lower():
        tags.append(grp_lbl)
    sc_hint = (widget.shortcut_hint or "").strip()
    if sc_hint and sc_hint.lower() not in lbl.lower():
        tags.append(f"tasto {sc_hint}")
    state_part = f", {', '.join(tags)}" if tags else ""
    return f"{lbl}{state_part}, {zone_title}"


def build_quick_nav_model(
    screen: ScreenDialog,
    active_zone_index: int = 0,
    active_item_index: int = 0,
    resolved_label_fn: Callable[[WidgetNode], str] | None = None,
) -> QuickNavModel:
    """Build a searchable linear QuickNavModel from the active CK3 ScreenDialog."""
    entries: list[QuickNavEntry] = []
    zone_choices_raw: list[tuple[str, str]] = []
    initial_index = 0

    for z_idx, zone in enumerate(screen.zones):
        zone_choices_raw.append((zone.key, f"{zone.title} ({len(zone.items)})"))
        for i_idx, w in enumerate(zone.items):
            resolved = resolved_label_fn(w) if resolved_label_fn is not None else w.label
            clean_lbl = (resolved or w.label or "").strip()
            disp = _format_entry_display(w, clean_lbl, zone.title)
            safe_edit_hay = "" if w.edit_is_password else w.edit_text
            hay = _fold_search_text(f"{clean_lbl} {w.group_label} {safe_edit_hay} {w.shortcut_hint} {zone.title} {w.name}")
            if z_idx == active_zone_index and i_idx == active_item_index:
                initial_index = len(entries)
            entries.append(
                QuickNavEntry(
                    screen_key=screen.screen_key,
                    screen_title=screen.title,
                    zone_index=z_idx,
                    zone_key=zone.key,
                    zone_title=zone.title,
                    item_index=i_idx,
                    widget=w,
                    display_label=disp,
                    search_haystack=hay,
                )
            )

    zone_choices = (("", f"Tutte le zone ({len(entries)})"),) + tuple(zone_choices_raw)

    blocks: list[str] = [screen.title]
    seen_low: set[str] = {screen.title.strip().lower()}
    summary = (screen.summary_text or "").strip()
    if summary and summary.lower() not in seen_low:
        seen_low.add(summary.lower())
        blocks.append(f"Riepilogo: {summary}")
    for line in screen.narrative_texts:
        txt = (line or "").strip()
        if txt and txt.lower() not in seen_low:
            seen_low.add(txt.lower())
            blocks.append(txt)
    details_text = "\r\n\r\n".join(blocks)

    return QuickNavModel(
        screen_key=screen.screen_key,
        screen_title=screen.title,
        summary_text=summary,
        details_text=details_text,
        zone_choices=zone_choices,
        entries=tuple(entries),
        initial_index=initial_index if entries else 0,
    )


def filter_quick_nav_entries(
    entries: tuple[QuickNavEntry, ...],
    query: str = "",
    zone_key: str = "",
) -> tuple[QuickNavEntry, ...]:
    """Filter QuickNavEntry sequence by optional zone_key and accent-folded multi-token query."""
    tokens = [tok for tok in _fold_search_text(query).split() if tok]
    out: list[QuickNavEntry] = []
    for e in entries:
        if zone_key and e.zone_key != zone_key:
            continue
        if tokens and not all(tok in e.search_haystack for tok in tokens):
            continue
        out.append(e)
    return tuple(out)
