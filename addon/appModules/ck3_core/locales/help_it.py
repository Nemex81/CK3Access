# -*- coding: UTF-8 -*-
"""Italian domain catalog: help overlay labels and messages."""

from __future__ import annotations

HELP_IT: dict[str, str] = {
    "help.context_prefix": "Aiuto Contestuale: {title}",
    "help.catalog_header": "CK3 Next Gen {version} — Guida Rapida Comandi",
    "help.catalog_closed": "Catalogo comandi chiuso.",
    "help.catalog_empty": "Catalogo comandi vuoto.",
    "help.context_closed": "Aiuto contestuale chiuso.",
    "help.context_empty": "{title}: nessun comando specifico registrato.",
    "help.cmd_singular": "comando",
    "help.cmd_plural": "comandi",
    "help.catalog_opened": (
        "Catalogo Comandi CK3 Next Gen, {cat_count} categorie ({cmd_count} comandi). "
        "{first_line} Premi Invio o Freccia Destra per aprire la categoria, Freccia Giù per scorrere, Escape per chiudere."
    ),
    "help.context_opened": (
        "{title}, {cmd_count}. {first_line} Premi Frecce Su o Giù per scorrere, Escape per chiudere."
    ),
}

__all__ = ["HELP_IT"]
