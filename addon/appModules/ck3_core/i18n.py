# -*- coding: UTF-8 -*-
"""AST-pure bilingual localization engine (Italian / English) for CK3 Next Gen."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
import re
from typing import Callable, Iterator

from .locales import (
    ADDON_PHRASES_EN,
    BEACON_LABELS_EN,
    CATALOG_EN,
    CATALOG_IT,
    FALLBACK_LABELS_EN,
    KEY_REPLACEMENTS_EN,
    SCREEN_TITLES_EN,
    ZONE_TITLES_EN,
)
from .models import ScreenDialog, ScreenZone, WidgetNode

# Default to Italian outside NVDA so historical unit tests remain deterministic and green.
_current_lang: str = "it"

def _localize_tab_title_en(it_title: str) -> str:
    return FALLBACK_LABELS_EN.get(it_title, SCREEN_TITLES_EN.get(it_title, it_title))


_SYNTHETIC_LABEL_PATTERNS_EN: tuple[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]], ...] = (
    (re.compile(r"^Riepilogo: (.+)$"), r"Summary: \1"),
    (re.compile(r"^Opzione (\d+)$"), r"Option \1"),
    (re.compile(r"^Pulsante (\d+)$"), r"Button \1"),
    (re.compile(r"^Scelta interazione (\d+)$"), r"Interaction choice \1"),
    (re.compile(r"^Slot edificio vuoto (\d+) \(disponibile\)$"), r"Empty building slot \1 (available)"),
    (re.compile(r"^Slot edificio bloccato (\d+)$"), r"Locked building slot \1"),
    (re.compile(r"^Slot edificio domicilio (\d+)$"), r"Domicile building slot \1"),
    (re.compile(r"^Nascondi o mostra interfaccia domicilio$"), "Hide or show domicile interface"),
    (re.compile(r"^Centra visuale sul domicilio$"), "Center camera on domicile"),
    (re.compile(r"^Azione domicilio$"), "Domicile action"),
    (re.compile(r"^Stemma reame destinatario(?:\s+(\d+))?$"), lambda m: f"Recipient realm coat of arms {m.group(1)}" if m.group(1) else "Recipient realm coat of arms"),
    (re.compile(r"^Stemma reame mittente(?:\s+(\d+))?$"), lambda m: f"Sender realm coat of arms {m.group(1)}" if m.group(1) else "Sender realm coat of arms"),
    (re.compile(r"^Stemma reame esecutore(?:\s+(\d+))?$"), lambda m: f"Actor realm coat of arms {m.group(1)}" if m.group(1) else "Actor realm coat of arms"),
    (re.compile(r"^Stemma reame bersaglio(?:\s+(\d+))?$"), lambda m: f"Target realm coat of arms {m.group(1)}" if m.group(1) else "Target realm coat of arms"),
    (re.compile(r"^Stemma reame altro personaggio coinvolto(?:\s+(\d+))?$"), lambda m: f"Other involved character realm coat of arms {m.group(1)}" if m.group(1) else "Other involved character realm coat of arms"),
    (re.compile(r"^Stemma reame primo protagonista(?:\s+(\d+))?$"), lambda m: f"First protagonist realm coat of arms {m.group(1)}" if m.group(1) else "First protagonist realm coat of arms"),
    (re.compile(r"^Stemma reame primo coniuge(?:\s+(\d+))?$"), lambda m: f"First spouse realm coat of arms {m.group(1)}" if m.group(1) else "First spouse realm coat of arms"),
    (re.compile(r"^Stemma reame secondo protagonista(?:\s+(\d+))?$"), lambda m: f"Second protagonist realm coat of arms {m.group(1)}" if m.group(1) else "Second protagonist realm coat of arms"),
    (re.compile(r"^Stemma reame secondo coniuge(?:\s+(\d+))?$"), lambda m: f"Second spouse realm coat of arms {m.group(1)}" if m.group(1) else "Second spouse realm coat of arms"),
    (re.compile(r"^Stemma reame alleato(?:\s+(\d+))?$"), lambda m: f"Ally realm coat of arms {m.group(1)}" if m.group(1) else "Ally realm coat of arms"),
    (re.compile(r"^Stemma reame comandante(?:\s+(\d+))?$"), lambda m: f"Commander realm coat of arms {m.group(1)}" if m.group(1) else "Commander realm coat of arms"),
    (re.compile(r"^Stemma reame coinvolto(?:\s+(\d+))?$"), lambda m: f"Involved character realm coat of arms {m.group(1)}" if m.group(1) else "Involved character realm coat of arms"),
    (re.compile(r"^Stemma reame del detentore(?:\s+(\d+))?$"), lambda m: f"Holder realm coat of arms {m.group(1)}" if m.group(1) else "Holder realm coat of arms"),
    (re.compile(r"^Stemma reame Signore(?:\s+(\d+))?$"), lambda m: f"Liege realm coat of arms {m.group(1)}" if m.group(1) else "Liege realm coat of arms"),
    (re.compile(r"^Stemma reame Erede(?:\s+(\d+))?$"), lambda m: f"Heir realm coat of arms {m.group(1)}" if m.group(1) else "Heir realm coat of arms"),
    (re.compile(r"^Stemma reame Sovrano tributario(?:\s+(\d+))?$"), lambda m: f"Suzerain realm coat of arms {m.group(1)}" if m.group(1) else "Suzerain realm coat of arms"),
    (re.compile(r"^Stemma Signore$"), "Liege coat of arms"),
    (re.compile(r"^Stemma Vassallo$"), "Vassal coat of arms"),
    (re.compile(r"^Stemma contratto(?:\s+(\d+))?$"), lambda m: f"Contract coat of arms {m.group(1)}" if m.group(1) else "Contract coat of arms"),
    (re.compile(r"^Modalità Schermata Corte$"), "Court Screenshot Mode"),
    (re.compile(r"^Magnificenza corte attuale: (.+)$"), r"Current Court Grandeur: \1"),
    (re.compile(r"^Magnificenza corte attuale$"), "Current Court Grandeur"),
    (re.compile(r"^Valore base magnificenza: (.+)$"), r"Grandeur Baseline: \1"),
    (re.compile(r"^Nuovo valore base magnificenza: (.+)$"), r"New Grandeur Baseline: \1"),
    (re.compile(r"^(.+), (\d+) novità \(tasto ([^)]+)\)$"), lambda m: f"{_localize_tab_title_en(m.group(1))}, {m.group(2)} new (key {localize_key_combo(m.group(3), lang='en')})"),
    (re.compile(r"^(.+) \((\d+) novità\)$"), lambda m: f"{_localize_tab_title_en(m.group(1))} ({m.group(2)} new)"),
    (re.compile(r"^Stemma reame proprietario: (.+)$"), r"Owner realm coat of arms: \1"),
    (re.compile(r"^Stemma reame proprietario$"), "Owner realm coat of arms"),
    (re.compile(r"^La tua Casata \((.+)\): rango ([^,]+), potenza (\d+)$"), r"Your House (\1): rank \2, power \3"),
    (re.compile(r"^La tua Casata: rango ([^,]+), potenza (\d+)$"), r"Your House: rank \1, power \2"),
    (re.compile(r"^Stemma Casata in classifica: rango ([^,]+), potenza (\d+)$"), r"Ranked House coat of arms: rank \1, power \2"),
    (re.compile(r"^Stemma Casata governatore: (.+)$"), r"Governor House coat of arms: \1"),
    (re.compile(r"^Stemma Casata governatore$"), "Governor House coat of arms"),
    (re.compile(r"^Stemma Casata: (.+)$"), r"House coat of arms: \1"),
    (re.compile(r"^Stemma Famiglia Imperiale: (.+)$"), r"Imperial Family coat of arms: \1"),
    (re.compile(r"^Stemma e vista titolo: (.+)$"), r"Coat of arms and title view: \1"),
    (re.compile(r"^Stemma e dettagli: (.+)$"), r"Coat of arms and details: \1"),
    (re.compile(r"^Stemma reame successore reggenza (\d+)$"), r"Regency successor \1 realm coat of arms"),
    (re.compile(r"^Stemma reame Capo (.+)$"), r"Head of \1 realm coat of arms"),
    (re.compile(r"^Stemma reame: (.+)$"), r"Realm coat of arms: \1"),
    (re.compile(r"^Stemma reame governatore$"), "Governor realm coat of arms"),
    (re.compile(r"^Stemma reame membro$"), "Member realm coat of arms"),
    (re.compile(r"^Stemma reame Vassallo(?:\s+(\d+))?$"), lambda m: f"Vassal realm coat of arms {m.group(1)}" if m.group(1) else "Vassal realm coat of arms"),
    (re.compile(r"^Stemma reame (.+)$"), r"Realm coat of arms \1"),
    (re.compile(r"^Apri dettagli: (.+)$"), r"Open details: \1"),
    (re.compile(r"^Domicilio: (.+)$"), r"Domicile: \1"),
    (re.compile(r"^Interazioni con il governatore \((\d+)\)$"), r"Interactions with governor (\1)"),
    (re.compile(r"^Interazioni con (.+) \((\d+)\)$"), r"Interactions with \1 (\2)"),
    (re.compile(r"^Interazioni Capo (.+) \((\d+)\)$"), r"Interactions with head of \1 (\2)"),
    (re.compile(r"^Interazioni Famiglia Imperiale (.+) \((\d+)\)$"), r"Interactions with Imperial Family \1 (\2)"),
    (re.compile(r"^Interazioni (.+) \((\d+)\)$"), r"Interactions with \1 (\2)"),
    (re.compile(r"^Mandato diarchia (\d+)$"), r"Diarchy mandate \1"),
    (re.compile(r"^Capo Casata: (.+), opinione ([+-]?\d+)$"), r"Head of House: \1, opinion \2"),
    (re.compile(r"^Capo Casata: (.+)$"), r"Head of House: \1"),
    (re.compile(r"^Capo Famiglia Imperiale: (.+), opinione ([+-]?\d+)$"), r"Head of Imperial Family: \1, opinion \2"),
    (re.compile(r"^Capo Famiglia Imperiale: (.+)$"), r"Head of Imperial Family: \1"),
    (re.compile(r"^Capo (Famiglia[^:]*): (.+), opinione ([+-]?\d+)$"), r"Head of \1: \2, opinion \3"),
    (re.compile(r"^Capo (Famiglia[^:]*): (.+)$"), r"Head of \1: \2"),
    (re.compile(r"^Successore reggenza (\d+) \(punteggio ([^,)]+), opinione ([+-]?\d+)\)$"), r"Regency successor \1 (score \2, opinion \3)"),
    (re.compile(r"^Successore reggenza (\d+) \(punteggio ([^,)]+)\)$"), r"Regency successor \1 (score \2)"),
    (re.compile(r"^Successore reggenza (\d+) \(opinione ([+-]?\d+)\)$"), r"Regency successor \1 (opinion \2)"),
    (re.compile(r"^Successore reggenza (\d+)$"), r"Regency successor \1"),
    (re.compile(r"^Ritratto: (.+), opinione ([+-]?\d+)$"), r"Portrait: \1, opinion \2"),
    (re.compile(r"^Ritratto: (.+) \(opinione ([+-]?\d+)\)$"), r"Portrait: \1 (opinion \2)"),
    (re.compile(r"^Ritratto: (.+)$"), r"Portrait: \1"),
    (re.compile(r"^Ritratto (.+)$"), r"Portrait \1"),
    (re.compile(r"^Browser Server Multigiocatore, (\d+) server elencati$"), r"Multiplayer Server Browser, \1 servers listed"),
    (re.compile(r"^Browser Server Multigiocatore, (.+)$"), r"Multiplayer Server Browser, \1"),
    (re.compile(r"^Ordina per password$"), "Sort by password"),
    (re.compile(r"^Incolla ID Server$"), "Paste Server ID"),
    (re.compile(r"^Copia ID Server$"), "Copy Server ID"),
    (re.compile(r"^Applica nome partita$"), "Apply game name"),
    (re.compile(r"^Applica password partita$"), "Apply game password"),
    (re.compile(r"^Aggiorna elenco server$"), "Refresh server list"),
    (re.compile(r"^Filtra per nome partita$"), "Filter by game name"),
    (re.compile(r"^ID Server$"), "Server ID"),
    (re.compile(r"^Nome partita$"), "Game name"),
    (re.compile(r"^Password partita$"), "Game password"),
    (re.compile(r"^Password server$"), "Server password"),
    (re.compile(r"^Email account Paradox$"), "Paradox account email"),
    (re.compile(r"^Email recupero password Paradox$"), "Paradox password recovery email"),
    (re.compile(r"^Password account Paradox$"), "Paradox account password"),
    (re.compile(r"^Nome utente Paradox$"), "Paradox username"),
    (re.compile(r"^Collega account Steam$"), "Link Steam account"),
    (re.compile(r"^Visibilità: Privata \(solo invito\)$"), "Visibility: Private (invite only)"),
    (re.compile(r"^Visibilità: Privata$"), "Visibility: Private"),
    (re.compile(r"^Visibilità: Pubblica$"), "Visibility: Public"),
    (re.compile(r"^Visibilità: (.+)$"), r"Visibility: \1"),
    (re.compile(r"^Modalità offline$"), "Offline mode"),
    (re.compile(r"^Accetta automaticamente Hotjoin$"), "Auto-accept Hotjoin"),
    (re.compile(r"^Accetta ingresso: (.+)$"), r"Accept join request: \1"),
    (re.compile(r"^Rifiuta ingresso: (.+)$"), r"Reject join request: \1"),
    (re.compile(r"^Espelli giocatore$"), "Kick player"),
    (re.compile(r"^Deseleziona$"), "Clear selection"),
    (re.compile(r"^Conferma Avvio$"), "Confirm Start"),
    (re.compile(r"^Velocità di trasferimento dei file: (.+)$"), r"File transfer speed: \1"),
    (re.compile(r"^Velocità di trasferimento dei file$"), "File transfer speed"),
    (re.compile(r"^DLC e Mod abilitati: (.+)$"), r"Enabled DLCs and Mods: \1"),
    (re.compile(r"^Giocatori connessi$"), "Connected players"),
    (re.compile(r"^Esci da modalità osservatore$"), "Exit observer mode"),
    (re.compile(r"^Scrivi messaggio chat$"), "Type chat message"),
    (re.compile(r"^Apri Lobby Multigiocatore$"), "Open Multiplayer Lobby"),
    (re.compile(r"^Accedi per aprire la Lobby$"), "Sign in to open Lobby"),
    (re.compile(r"^Vai alla Lobby$"), "Go to Lobby"),
    (re.compile(r"^Annulla$"), "Cancel"),
    (re.compile(r"^Conferma$"), "Confirm"),
    (re.compile(r"^Continua$"), "Continue"),
    (re.compile(r"^Accetta$"), "Accept"),
    (re.compile(r"^Rifiuta$"), "Reject"),
    (re.compile(r"^Ospita Partita$"), "Host Game"),
    (re.compile(r"^Azione accesso \(Opzione (\d+)\)$"), r"Login action (Option \1)"),
    (re.compile(r"^Azione email inviata \(Opzione (\d+)\)$"), r"Email sent action (Option \1)"),
    (re.compile(r"^Azione recupero password \(Opzione (\d+)\)$"), r"Password recovery action (Option \1)"),
    (re.compile(r"^Azione cambio username \(Opzione (\d+)\)$"), r"Username change action (Option \1)"),
    (re.compile(r"^Azione account \(Opzione (\d+)\)$"), r"Account action (Option \1)"),
    (re.compile(r"^protetto, vuoto$"), "protected, empty"),
    (re.compile(r"^protetto, 1 carattere$"), "protected, 1 character"),
    (re.compile(r"^protetto, (\d+) caratteri$"), r"protected, \1 characters"),
)

_ADDON_UTTERANCE_PATTERNS_EN: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^Già selezionato, (.+)$"), r"Already selected, \1"),
    (re.compile(r"^Bloccato \(già attivato\), (.+)$"), r"Locked (already checked), \1"),
    (re.compile(r"^Non disponibile, (.+)$"), r"Unavailable, \1"),
    (re.compile(r"\bprotetto, vuoto\b"), "protected, empty"),
    (re.compile(r"\bprotetto, 1 carattere\b"), "protected, 1 character"),
    (re.compile(r"\bprotetto, (\d+) caratteri\b"), r"protected, \1 characters"),
    (re.compile(r"^Aiuto Contestuale: (.+)$"), r"Contextual Help: \1"),
    (re.compile(r"^Catalogo comandi chiuso\.$"), "Command catalog closed."),
    (re.compile(r"^Aiuto contestuale chiuso\.$"), "Contextual help closed."),
    (re.compile(r"^(.+): nessun testo descrittivo aggiuntivo\.$"), r"\1: no additional descriptive text."),
    (re.compile(r"^(.+), nessun elemento$"), r"\1, no items"),
    (re.compile(r"^(\d+) di (\d+): (.+)$"), r"\1 of \2: \3"),
    (re.compile(r"^Visuale già centrata su (.+)$"), r"Camera already centered on \1"),
    (re.compile(r"^La visuale non si è spostata\.$"), "The camera did not move."),
)


def _normalize_active(lang: str | None) -> str:
    raw = str(lang or "").strip().lower().replace("-", "_")
    if raw == "it" or raw.startswith("it_"):
        return "it"
    if raw == "en" or raw.startswith("en_"):
        return "en"
    return "en"


def get_language() -> str:
    """Return the active add-on output language ('it' or 'en')."""
    return _current_lang


def set_language(lang: str | None) -> str:
    """Set the active add-on output language ('it' or 'en', fallback 'en')."""
    global _current_lang
    resolved = _normalize_active(lang)
    _current_lang = resolved
    return resolved


@contextmanager
def use_language(lang: str) -> Iterator[str]:
    """Temporarily switch active language and always restore the previous value."""
    prev = _current_lang
    try:
        yield set_language(lang)
    finally:
        set_language(prev)


def is_english(lang: str | None = None) -> bool:
    """Return True when the effective add-on language is English."""
    active = _normalize_active(lang) if lang is not None else _current_lang
    return active == "en"


def _safe_format(template: str, kwargs: dict[str, object]) -> str:
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return template


def t(key: str, *, lang: str | None = None, **kwargs: object) -> str:
    """Translate a catalog key with fail-operational fallback (active, en, it, key)."""
    active = _normalize_active(lang) if lang is not None else _current_lang
    primary = CATALOG_IT if active == "it" else CATALOG_EN
    secondary = CATALOG_EN if active == "it" else CATALOG_IT
    template = primary.get(key)
    if template is None:
        template = secondary.get(key)
    if template is None:
        template = key
    return _safe_format(template, kwargs)


def tr(it_text: str, en_text: str, *, lang: str | None = None, **kwargs: object) -> str:
    """Select an inline Italian or English string according to active add-on language."""
    active = _normalize_active(lang) if lang is not None else _current_lang
    template = it_text if active == "it" else en_text
    if not template:
        template = en_text or it_text
    return _safe_format(template, kwargs)


_WORD_KEY_REPLACEMENTS_EN: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bFine\b"), "End"),
    (re.compile(r"\bInizio\b"), "Home"),
    (re.compile(r"\be\b"), "and"),
)

_FALLBACK_WIDGET_NAMES: frozenset[str] = frozenset(
    {
        "continue_button",
        "continue_button_disabled",
        "new_game_button",
        "load_game_button",
        "load_game_button_disabled",
        "host_button",
        "join_button",
        "exit_game_button",
        "settings",
        "back_button",
        "button_back",
        "button_close",
        "close_button",
        "close_window",
        "start_button",
        "game_rules_button",
        "confirm_button",
        "accept_button",
        "cancel_button",
        "delete_button",
        "load_button",
        "delete_all",
        "toggle_pause_button",
        "button_checkbox",
        "play_pause_button_tutorial_uses_this",
        "pause_menu_button",
        "button_pin",
        "button_me",
        "button_go_to",
        "button_goto",
        "save_button",
        "resume_button",
        "gold",
        "prestige",
        "piety",
        "renown",
        "treasury",
        "provisions",
        "barter_goods",
        "influence",
        "herd",
        "royal_court_button",
        "hud_camp_button",
        "mandate_item",
        "open_detail_button",
        "refresh_detail_button",
        "republic_hud_button_tutorial_uses_this",
        "tab_artifact_tutorial_uses_this",
        "tab_grandeur_tutorial_uses_this",
        "tab_throne_tutorial_uses_this",
        "tab_visuals",
        "tab_government_administration",
        "republic_hud_button",
        "hud_college_of_cardinals_button",
        "current_value_bar_below_baseline",
        "current_value_bar_meeting_baseline",
        "below_base_level",
        "above_base_level",
        "new_base_level",
        "show_players",
        "show_settings",
        "hotjoin_autoaccept",
        "game_name",
        "game_password",
        "game_name_filter_editbox",
        "server_id_editbox",
        "chat_editbox",
        "button_kick_player",
        "button_clear",
        "open_lobby_button",
        "open_lobby_button_login",
        "lobby_button",
        "copy_build_version",
        "scan_button",
        "reject_button",
    }
)

_FALLBACK_PATH_FRAGMENTS: tuple[str, ...] = (
    "republic_hud_button",
    "tab_government_administration",
    "royal_court_button",
    "hud_college_of_cardinals_button",
)


def localize_key_combo(keys_text: str, *, lang: str | None = None) -> str:
    """Translate Italian keyboard shortcut descriptions to English without altering key names."""
    if not keys_text or not is_english(lang):
        return keys_text
    out = keys_text
    for src, dst in KEY_REPLACEMENTS_EN:
        if src in out:
            out = out.replace(src, dst)
    for pat, dst in _WORD_KEY_REPLACEMENTS_EN:
        out = pat.sub(dst, out)
    return out


def _localize_synthetic_label(label: str, *, name: str = "", path: str = "", interactive: bool) -> str:
    if not label:
        return label
    if label.startswith("Riepilogo HUD: "):
        return f"HUD summary: {localize_hud_or_banner_text(label[15:], lang='en')}"
    if interactive:
        low_name = (name or "").lower()
        low_path = (path or "").lower()
        if low_name in _FALLBACK_WIDGET_NAMES or (
            not low_name and any(frag in low_path for frag in _FALLBACK_PATH_FRAGMENTS)
        ):
            exact = FALLBACK_LABELS_EN.get(label)
            if exact is not None:
                return exact
    for pat, repl in _SYNTHETIC_LABEL_PATTERNS_EN:
        if pat.match(label):
            return pat.sub(repl, label)
    return label


def localize_screen_dialog(dlg: ScreenDialog, *, lang: str | None = None) -> ScreenDialog:
    """Translate exclusively add-on synthetic titles, zones and labels; preserve CK3 game text."""
    if not is_english(lang):
        return dlg
    new_title = SCREEN_TITLES_EN.get(dlg.title, dlg.title)
    new_zones: list[ScreenZone] = []
    zones_changed = False
    for z in dlg.zones:
        new_ztitle = ZONE_TITLES_EN.get(z.title, z.title)
        new_items: list[WidgetNode] = []
        items_changed = False
        for w in z.items:
            new_lbl = _localize_synthetic_label(w.label, name=w.name, path=w.path, interactive=w.interactive)
            if new_lbl != w.label:
                new_items.append(replace(w, label=new_lbl))
                items_changed = True
            else:
                new_items.append(w)
        if new_ztitle != z.title or items_changed:
            new_zones.append(replace(z, title=new_ztitle, items=tuple(new_items)))
            zones_changed = True
        else:
            new_zones.append(z)
    if new_title == dlg.title and not zones_changed:
        return dlg
    return replace(dlg, title=new_title, zones=tuple(new_zones))


def localize_hud_or_banner_text(text: str, *, lang: str | None = None) -> str:
    """Translate structured HUD beacon labels (gold, prestige, paused) preserving CK3 names."""
    if not text or not is_english(lang):
        return text
    parts = [p.strip() for p in text.split(",")]
    out: list[str] = []
    for p in parts:
        if p in BEACON_LABELS_EN:
            out.append(BEACON_LABELS_EN[p])
            continue
        replaced = False
        for it_lbl, en_lbl in BEACON_LABELS_EN.items():
            if p.startswith(f"{it_lbl} "):
                out.append(f"{en_lbl} {p[len(it_lbl) + 1:]}")
                replaced = True
                break
        if not replaced:
            out.append(p)
    return ", ".join(out)


def localize_addon_utterance(text: str, *, lang: str | None = None) -> str:
    """Translate exact add-on utterances and anchored templates in English mode only."""
    if not text or not is_english(lang):
        return text
    stripped = text.strip()
    exact = ADDON_PHRASES_EN.get(stripped)
    if exact is not None:
        return exact
    for pat, repl in _ADDON_UTTERANCE_PATTERNS_EN:
        if pat.match(stripped):
            return pat.sub(repl, stripped)
    return text


__all__ = [
    "CATALOG_EN",
    "CATALOG_IT",
    "get_language",
    "is_english",
    "localize_addon_utterance",
    "localize_hud_or_banner_text",
    "localize_key_combo",
    "localize_screen_dialog",
    "set_language",
    "t",
    "tr",
    "use_language",
]
