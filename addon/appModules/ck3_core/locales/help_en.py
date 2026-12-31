# -*- coding: UTF-8 -*-
"""English domain catalog: help overlay labels, summaries and key formatting."""

from __future__ import annotations

HELP_EN: dict[str, str] = {
    "help.context_prefix": "Contextual Help: {title}",
    "help.catalog_header": "CK3 Next Gen {version} — Quick Command Guide",
    "help.catalog_closed": "Command catalog closed.",
    "help.catalog_empty": "Command catalog is empty.",
    "help.context_closed": "Contextual help closed.",
    "help.context_empty": "{title}: no specific commands registered.",
    "help.cmd_singular": "command",
    "help.cmd_plural": "commands",
    "help.catalog_opened": (
        "CK3 Next Gen Command Catalog, {cat_count} categories ({cmd_count} commands). "
        "{first_line} Press Enter or Right Arrow to open the category, Down Arrow to browse, Escape to close."
    ),
    "help.context_opened": (
        "{title}, {cmd_count}. {first_line} Press Up or Down Arrows to browse, Escape to close."
    ),
}

HELP_SUMMARY_EN: str = (
    "CK3 Next Gen Commands ({total} items in {cat_count} categories): "
    "Up and Down Arrows to browse items, Left and Right Arrows to adjust sliders, "
    "Home and End to jump to start or end, Alt plus Right Arrow and Alt plus Left Arrow to switch zone, "
    "Control plus Alt plus 1 through 9 and 0 to jump directly to zones 1 to 10, "
    "Control plus Down or Up Arrow to jump between entities, Control plus Right Arrow to isolate details of a character or entity and Control plus Left Arrow to return to the list, "
    "Native Tab for game hints, Control plus Tab to switch panel, "
    "Enter to activate, Shift plus Enter for right click, Escape to close or go back, "
    "Alt plus Q to close window or mode, Alt plus Backspace to go back, Alt plus End to jump to Window Actions, Alt plus G to center window on map, "
    "Alt plus Shift plus 1, 2 and 3 to run or read direct actions on the selected row, "
    "NVDA plus Tab or Numpad 5 (even without NumLock) to re-read window and current control, "
    "NVDA plus Shift plus G or Alt plus Shift plus G to open searchable Quick Navigator, "
    "NVDA plus Shift plus A or Alt plus Shift plus M to open the Tree Atlas Explorer, "
    "NVDA plus D or Numpad Divide to read the tooltip, "
    "NVDA plus W or Numpad Multiply to read window texts, "
    "Alt plus O for full HUD, Alt plus U for Outliner and Armies, NVDA plus Shift plus F or Alt plus F for Alerts and Active Actions panel, "
    "Alt plus Shift plus F for automatic feed reading profile (Standard, Essential, Silent), "
    "Control plus Alt plus Page Up, Page Down, Home or End to browse notification history and Shift plus Page Up or Page Down to filter it, Control plus Shift plus F to dismiss all messages, "
    "NVDA plus Shift plus R for Zero-Mod Tactical Map Radar, Alt plus Shift plus T for War Command Center (including Other Wars in the World), Alt plus Shift plus B for quick war bulletin, Control plus Shift plus W for war commentary level (Essential, Extended, Detailed, Off), Alt plus M for quick Geographic Explorer, "
    "Control plus Shift plus 1..0 and Control plus Shift plus V, Y, E, O to open HUD windows quickly (leaving Alt plus R free for Faith), "
    "Control plus S for manual Quick Save, Alt plus Shift plus S or NVDA plus Alt plus Shift plus S for persistent Add-on Settings, "
    "Alt plus Shift plus C or NVDA plus Shift plus C to read the province under map center, "
    "Alt plus Up and Alt plus Down to scroll lists, Alt plus I for Character Interactions Menu in character window or ruler/HUD summary (NVDA plus Shift plus I always reads summary), "
    "Alt plus N for window shortcuts, Alt plus H or NVDA plus Shift plus H or Alt plus Shift plus F1 for the Command Catalog, "
    "Backspace to return to categories in the command guide, "
    "Alt plus Shift plus H or Alt plus Shift plus F2 for Contextual Help of the active window, "
    "Shift plus F2 in game to open Royal Court, "
    "NVDA plus Shift plus P or Alt plus Shift plus P to park the cursor outside the active area, "
    "Alt plus Shift plus L to toggle runtime log level between Light and Detailed Debug, "
    "Control plus Enter or Control plus Shift plus Enter (also numpad) to click map center."
)

KEY_REPLACEMENTS_EN: tuple[tuple[str, str], ...] = (
    (" più ", " plus "),
    (" oppure ", " or "),
    ("Frecce Su e Giù", "Up and Down Arrows"),
    ("Frecce Sinistra e Destra", "Left and Right Arrows"),
    ("Frecce Su / Giù", "Up / Down Arrows"),
    ("Frecce Su o Giù", "Up or Down Arrows"),
    ("Frecce Sinistra / Destra", "Left / Right Arrows"),
    ("Freccia Destra", "Right Arrow"),
    ("Freccia Sinistra", "Left Arrow"),
    ("Freccia Giù", "Down Arrow"),
    ("Freccia Su", "Up Arrow"),
    ("Pagina Su", "Page Up"),
    ("Pagina Giù", "Page Down"),
    ("Tab nativo", "Native Tab"),
    ("Tasto Applicazioni", "Applications Key"),
    ("anche senza Bloc Num", "even without NumLock"),
    ("Diviso sul tastierino", "Numpad Divide"),
    ("Asterisco sul tastierino", "Numpad Multiply"),
    ("sul tastierino", "on numpad"),
    ("Più e Meno", "Plus and Minus"),
    ("Virgola", "Comma"),
    ("HUD rapido", "quick HUD"),
    ("HUD condizionale", "conditional HUD"),
    ("in gioco CK3", "in CK3 gameplay"),
    ("Invio", "Enter"),
    ("Spazio", "Space"),
    ("fino a", "to"),
)

CATEGORY_TITLES_EN: dict[str, str] = {
    "navigation": "Screen, Zone and Text Navigation",
    "details_quicknav": "Tooltips, Details and Quick Navigator",
    "map_atlas": "Map, Geographic Atlas and Camera",
    "tactical_radar": "Tactical War, Armies and Map Radar",
    "hud_feed_windows": "HUD, Message History and Game Windows",
    "help_diagnostics": "Help, Diagnostics and Service",
}

__all__ = [
    "CATEGORY_TITLES_EN",
    "HELP_EN",
    "HELP_SUMMARY_EN",
    "KEY_REPLACEMENTS_EN",
]
