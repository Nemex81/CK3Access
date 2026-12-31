# -*- coding: UTF-8 -*-
"""Domain-partitioned AST-pure bilingual catalogs for CK3 Next Gen."""

from __future__ import annotations

from .common_en import COMMON_EN
from .common_it import COMMON_IT
from .help_en import CATEGORY_TITLES_EN, HELP_EN, HELP_SUMMARY_EN, KEY_REPLACEMENTS_EN
from .help_it import HELP_IT
from .views_en import (
    ADDON_PHRASES_EN,
    BEACON_LABELS_EN,
    FALLBACK_LABELS_EN,
    SCREEN_TITLES_EN,
    VIEWS_EN,
    ZONE_TITLES_EN,
)
from .views_it import VIEWS_IT

CATALOG_IT: dict[str, str] = {}
CATALOG_IT.update(COMMON_IT)
CATALOG_IT.update(HELP_IT)
CATALOG_IT.update(VIEWS_IT)

CATALOG_EN: dict[str, str] = {}
CATALOG_EN.update(COMMON_EN)
CATALOG_EN.update(HELP_EN)
CATALOG_EN.update(VIEWS_EN)

__all__ = [
    "ADDON_PHRASES_EN",
    "BEACON_LABELS_EN",
    "CATALOG_EN",
    "CATALOG_IT",
    "CATEGORY_TITLES_EN",
    "FALLBACK_LABELS_EN",
    "HELP_SUMMARY_EN",
    "KEY_REPLACEMENTS_EN",
    "SCREEN_TITLES_EN",
    "ZONE_TITLES_EN",
]
