# -*- coding: UTF-8 -*-
"""AST-pure first-letter cyclical jump helpers for navigable CK3 UI lists."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import unicodedata

from .models import WidgetNode
from .text_cleaner import strip_synthetic_index

__all__ = (
    "InitialJumpResult",
    "extract_initial_letter",
    "find_next_index_by_initial",
)


@dataclass(frozen=True)
class InitialJumpResult:
    """Outcome of a cyclical first-letter search inside a zone item list."""

    status: str  # "found" | "only_current" | "not_found"
    target_index: int | None = None
    wrapped: bool = False
    matched_letter: str = ""


def _fold_letters(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(
        ch for ch in decomposed if unicodedata.category(ch) != "Mn"
    )
    return stripped.casefold()


def extract_initial_letter(label: str, *, group_label: str = "") -> str:
    """Return the first folded alphabetic character of label (or group_label fallback)."""
    for candidate in (label, group_label):
        cleaned = strip_synthetic_index((candidate or "").strip())
        if not cleaned:
            continue
        folded = _fold_letters(cleaned)
        for ch in folded:
            if ch.isalpha():
                return ch
    return ""


def find_next_index_by_initial(
    items: Sequence[WidgetNode],
    current_index: int,
    target_char: str,
) -> InitialJumpResult:
    """Search cyclically from current_index + 1 for an item starting with target_char."""
    target = extract_initial_letter(target_char)
    if not target or not items:
        return InitialJumpResult(status="not_found")

    target_upper = target.upper()
    total = len(items)
    cur = current_index if 0 <= current_index < total else -1

    for offset in range(1, total + 1):
        idx = (cur + offset) % total
        it = items[idx]
        initial = extract_initial_letter(it.label, group_label=it.group_label)
        if initial != target:
            continue
        if idx != cur:
            wrapped = cur >= 0 and idx < cur
            return InitialJumpResult(
                status="found",
                target_index=idx,
                wrapped=wrapped,
                matched_letter=target_upper,
            )
        return InitialJumpResult(
            status="only_current",
            target_index=cur,
            wrapped=False,
            matched_letter=target_upper,
        )

    return InitialJumpResult(
        status="not_found",
        target_index=None,
        wrapped=False,
        matched_letter=target_upper,
    )
