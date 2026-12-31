from __future__ import annotations

import math
import re

from .models import ScreenDialog, ScreenZone, WidgetKind, WidgetNode
from .text_cleaner import strip_synthetic_index
from .window_catalog import EVENT_SCREEN_KEYS

__all__ = (
    "MAIN_GAMEPLAY_SCREEN_KEYS",
    "TransitionBurstGuard",
    "build_opening_summary",
    "is_heavy_transition_action",
    "is_redundant_summary_or_zone",
)

_HEAVY_ACTION_NAMES: frozenset[str] = frozenset(
    {
        "exit_to_menu",
        "button_resign",
        "resign",
        "start_button",
        "play_button",
        "continue_button",
        "load_game_button",
    }
)
_HEAVY_CONTEXT_SCREENS: frozenset[str] = frozenset(
    {
        "ingame_resign_confirmation",
        "mainmenu_load",
        "ingame_load_ingame",
        "load_game_window",
    }
)
_CANCEL_ACTION_NAMES: frozenset[str] = frozenset(
    {
        "cancel_button",
        "button_close",
        "back_button",
        "decline_button",
    }
)
_CANCEL_LABEL_WORDS: tuple[str, ...] = ("annulla", "indietro", "chiudi", "cancel", "back", "close")
_GLOBAL_HEAVY_LABEL_PHRASES: tuple[str, ...] = (
    "torna al men",
    "menu principale",
    "menù principale",
    "esci al men",
    "esci al desktop",
)
_CONTEXT_HEAVY_LABEL_PHRASES: tuple[str, ...] = (
    "inizia",
    "continua",
    "carica partita",
    "gioca come",
)


def is_heavy_transition_action(
    screen_key: str,
    item: WidgetNode,
    frontend_screens: frozenset[str],
) -> bool:
    """Return True for resign/exit/start/load actions whose UI transition takes several seconds."""
    low_name = (item.name or "").strip().lower()
    low_lbl = (item.label or "").strip().lower()
    if low_name in _HEAVY_ACTION_NAMES:
        return True
    if any(phrase in low_lbl for phrase in _GLOBAL_HEAVY_LABEL_PHRASES):
        return True
    in_transition_context = screen_key in _HEAVY_CONTEXT_SCREENS or screen_key in frontend_screens
    if not in_transition_context:
        return False
    is_cancel = (
        low_name in _CANCEL_ACTION_NAMES
        or low_lbl == "no"
        or any(w in low_lbl for w in _CANCEL_LABEL_WORDS)
    )
    if is_cancel:
        return False
    if screen_key in _HEAVY_CONTEXT_SCREENS:
        return True
    return any(phrase in low_lbl for phrase in _CONTEXT_HEAVY_LABEL_PHRASES)


class TransitionBurstGuard:
    """Suppresses transient Jomini preload bursts immediately after load_screen exits."""

    def __init__(self, *, settle_ms: int = 750, max_hold_ms: int = 25000) -> None:
        self._settle_ms = max(0, int(settle_ms))
        self._max_hold_ms = max(self._settle_ms, int(max_hold_ms))
        self._armed: bool = False
        self._armed_at_ms: int = 0
        self._pending_announce: bool = False
        self._origin_screen_key: str = ""
        self._candidate_key: str = ""
        self._candidate_identity: tuple[str, int, str] = ("", 0, "")
        self._candidate_since_ms: int = 0

    @property
    def is_armed(self) -> bool:
        return self._armed

    @property
    def is_holding(self) -> bool:
        return self._armed and self._pending_announce

    @property
    def origin_screen_key(self) -> str:
        return self._origin_screen_key

    def arm(self, now_ms: int, *, origin_screen_key: str = "load_screen") -> None:
        if not self._armed:
            self._armed_at_ms = now_ms
        self._armed = True
        self._pending_announce = False
        self._origin_screen_key = origin_screen_key or "load_screen"
        self._candidate_key = ""
        self._candidate_identity = ("", 0, "")
        self._candidate_since_ms = now_ms

    def begin_exit_hold(
        self,
        now_ms: int,
        screen_key: str,
        identity: tuple[str, int, str],
        *,
        origin_screen_key: str = "",
    ) -> bool:
        """Start/refresh post-load_screen debounce hold; return True only when ready to announce."""
        if not self._armed:
            return True
        if origin_screen_key and not self._origin_screen_key:
            self._origin_screen_key = origin_screen_key
        if not self._pending_announce:
            self._armed_at_ms = now_ms
        self._pending_announce = True
        return self.observe(now_ms, screen_key, identity)

    def observe(
        self,
        now_ms: int,
        screen_key: str,
        identity: tuple[str, int, str],
    ) -> bool:
        """Advance debounce state; return True once the post-load screen stabilized or timed out."""
        if not self._armed or not self._pending_announce:
            return False
        if screen_key == "load_screen":
            self._pending_announce = False
            self._armed_at_ms = now_ms
            self._candidate_key = ""
            self._candidate_identity = ("", 0, "")
            self._candidate_since_ms = now_ms
            return False
        if screen_key != self._candidate_key or identity != self._candidate_identity:
            self._candidate_key = screen_key
            self._candidate_identity = identity
            self._candidate_since_ms = now_ms
        if now_ms < self._candidate_since_ms:
            self._candidate_since_ms = now_ms
        if now_ms < self._armed_at_ms:
            self._armed_at_ms = now_ms
        settled = (now_ms - self._candidate_since_ms) >= self._settle_ms
        timed_out = (now_ms - self._armed_at_ms) >= self._max_hold_ms
        if settled or timed_out:
            self._armed = False
            self._pending_announce = False
            self._candidate_key = ""
            self._candidate_identity = ("", 0, "")
            return bool(screen_key)
        return False

    def disarm(self) -> None:
        self._armed = False
        self._pending_announce = False
        self._origin_screen_key = ""
        self._candidate_key = ""
        self._candidate_identity = ("", 0, "")
        self._candidate_since_ms = 0

    def reset(self) -> None:
        self.disarm()
        self._armed_at_ms = 0

_EXPLICIT_MAIN_GAMEPLAY_SCREEN_KEYS: frozenset[str] = frozenset(
    {
        "character_window",
        "character_lifestyle_window",
        "character_focus_window",
        "lineage_window",
        "my_realm_window",
        "title_view_window",
        "title_election",
        "succession_event_window",
        "government_administration_window",
        "government_republic_window",
        "diarchy_window",
        "window_manage_tax_slots",
        "hud_ruler_objective",
        "military_window",
        "military_view",
        "war_overview_window",
        "war_declared_overview",
        "war_results",
        "army_window",
        "siege_window",
        "combat_window",
        "battle_summary",
        "raid_window",
        "menatarms_view",
        "knight_view",
        "levy_view",
        "council_window",
        "potential_councillor_window",
        "court_window",
        "royal_court_window",
        "inventory_view",
        "trade_window",
        "trade_market_window",
        "window_trade_good",
        "trade_route_planner_window",
        "barter_window",
        "intrigue_window",
        "factions_window",
        "decisions_view",
        "decisiondetail_view",
        "action_items",
        "encyclopedia",
        "jomini_encyclopedia",
        "ledger_window",
        "find_title_view",
        "character_finder_window",
        "faith_window",
        "culture_window",
        "dynasty_house_view",
        "dynasty_house_members_view",
        "dynasty_legacy_window",
        "dynasty_tree_view",
        "domicile_window",
        "activity_list",
        "activity_window",
        "activity_planner",
        "travel_planner_window",
        "struggle_window",
        "window_situation_list",
        "window_situation",
        "epidemics_window",
        "legends_window",
        "holding_view",
        "holding_district_view",
        "build_queue_window",
        "marriage_interaction_window",
        "declare_war_window",
        "character_interaction_confirmation_window",
        "grant_titles_interaction_window",
        "call_ally_interaction_window",
        "modify_vassal_contract_interaction_window",
    }
)

MAIN_GAMEPLAY_SCREEN_KEYS: frozenset[str] = _EXPLICIT_MAIN_GAMEPLAY_SCREEN_KEYS | frozenset(
    EVENT_SCREEN_KEYS
)

_SERVICE_ZONE_KEYS: frozenset[str] = frozenset(
    {"tabs", "tabs_and_map", "window_actions", "search_and_filters"}
)
_PREFIX_SEPARATORS: tuple[str, ...] = (":", ";", ",", "-", "|")
_RE_PERCENT_OR_SCORE = re.compile(
    r"(?:\d+(?:[.,]\d+)?\s*%|[+-]?\d+\s*/\s*\d+|(?:punteggio|guerra|assedio|progresso)\s*[:=]?\s*[+-]?\d+)",
    re.IGNORECASE,
)
_RE_NUMERIC_OR_RATIO = re.compile(r"(?:[+-]?\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?%?)")
_RE_ACCEPTANCE = re.compile(
    r"\b(?:accetta|accetter[aà]|rifiuta|rifiuter[aà]|favorevole|contrario|s[iì]|no)\b",
    re.IGNORECASE,
)
_RE_NORM = re.compile(r"[^\w\s]+", re.UNICODE)


def _collapse_ws(text: str) -> str:
    return " ".join((text or "").split()).strip()


def _norm_key(text: str) -> str:
    cleaned = _RE_NORM.sub(" ", _collapse_ws(text).casefold())
    return " ".join(cleaned.split())


def _strip_title_prefix(summary: str, title: str) -> str:
    clean_sum = _collapse_ws(summary)
    clean_title = _collapse_ws(title)
    if not clean_sum or not clean_title:
        return clean_sum
    if not clean_sum.casefold().startswith(clean_title.casefold()):
        return clean_sum
    rest = clean_sum[len(clean_title) :].lstrip()
    if not rest:
        return ""
    if rest[0] in _PREFIX_SEPARATORS:
        return rest[1:].lstrip()
    return clean_sum


def _is_redundant_with_title(text: str, title: str) -> bool:
    norm_text = _norm_key(text)
    if not norm_text:
        return True
    norm_title = _norm_key(title)
    if not norm_title:
        return False
    return norm_text == norm_title or norm_text in norm_title


def _compact_word_boundary(text: str, max_chars: int) -> str:
    clean = _collapse_ws(text)
    if max_chars <= 0 or not clean:
        return ""
    if len(clean) <= max_chars:
        return clean
    slice_end = max_chars
    cut = clean[:slice_end].rstrip(" ,;:-")
    if len(clean) > slice_end and not clean[slice_end].isspace():
        last_space = cut.rfind(" ")
        if last_space > 0:
            cut = cut[:last_space].rstrip(" ,;:-")
    return cut


def _compact_facts(facts: list[str], max_chars: int) -> str:
    if not facts or max_chars <= 0:
        return ""
    joined = ""
    for fact in facts:
        candidate = f"{joined}, {fact}" if joined else fact
        if len(candidate) <= max_chars:
            joined = candidate
        elif not joined:
            return _compact_word_boundary(fact, max_chars)
        else:
            break
    return joined


def _iter_non_service_zones(scr: ScreenDialog) -> list[ScreenZone]:
    return [z for z in scr.zones if z.key not in _SERVICE_ZONE_KEYS]


def _is_skippable_widget(w: WidgetNode) -> bool:
    return bool(
        w.edit_is_password
        or w.kind == WidgetKind.EDIT
        or w.kind == WidgetKind.SLIDER
    )


def _clean_widget_text(raw: str) -> str:
    return _collapse_ws(strip_synthetic_index(_collapse_ws(raw)))


def _format_progress_fact(w: WidgetNode, title: str) -> str:
    if (
        w.progress_val is None
        or not math.isfinite(w.progress_val)
        or not math.isfinite(w.progress_min)
        or not math.isfinite(w.progress_max)
    ):
        return ""
    if w.progress_max <= w.progress_min:
        return ""
    pct = ((w.progress_val - w.progress_min) / (w.progress_max - w.progress_min)) * 100.0
    if not math.isfinite(pct):
        return ""
    pct = max(0.0, min(100.0, pct))
    pct_str = f"{int(round(pct))}%"
    lbl = _clean_widget_text(w.label)
    if lbl and not _is_redundant_with_title(lbl, title):
        if "%" in lbl:
            return lbl
        return f"{lbl} {pct_str}"
    return pct_str


def _collect_narrative_sources(scr: ScreenDialog) -> list[str]:
    texts: list[str] = []
    for t in scr.narrative_texts:
        clean = _collapse_ws(t)
        if clean:
            texts.append(clean)
    for z in _iter_non_service_zones(scr):
        for t in z.narrative_texts:
            clean = _collapse_ws(t)
            if clean:
                texts.append(clean)
    return texts


def _add_fact(
    facts: list[str],
    seen: set[str],
    candidate: str,
    title: str,
    max_facts: int,
) -> bool:
    if len(facts) >= max_facts:
        return False
    clean = _collapse_ws(candidate)
    if not clean or _is_redundant_with_title(clean, title):
        return False
    key = _norm_key(clean)
    if not key or key in seen:
        return False
    seen.add(key)
    facts.append(clean)
    return len(facts) >= max_facts


def is_redundant_summary_or_zone(candidate: str, *existing_parts: str) -> bool:
    """Return True when candidate repeats or is already covered by existing spoken parts."""
    cand = " ".join((candidate or "").split()).lower()
    if not cand:
        return True
    for raw_ex in existing_parts:
        ex = " ".join((raw_ex or "").split()).lower()
        if not ex:
            continue
        if cand == ex or cand in ex:
            return True
        if len(ex) >= 12 and ex in cand:
            return True
    return False


def build_opening_summary(
    scr: ScreenDialog,
    *,
    max_facts: int = 3,
    max_chars: int = 160,
) -> str:
    """Costruisce un riassunto sintetico a una frase (<= max_facts, <= max_chars) per l'apertura finestra."""
    if max_facts <= 0 or max_chars <= 0 or scr.screen_key == "load_screen":
        return ""

    raw_summary = _strip_title_prefix(scr.summary_text, scr.title)
    if raw_summary and not _is_redundant_with_title(raw_summary, scr.title):
        return _compact_word_boundary(raw_summary, max_chars)

    if scr.screen_key not in MAIN_GAMEPLAY_SCREEN_KEYS:
        return ""

    facts: list[str] = []
    seen: set[str] = set()
    narratives = _collect_narrative_sources(scr)
    non_service_zones = _iter_non_service_zones(scr)

    # Priorita 1: barre di progresso / percentuali e frasi narrative con % o punteggi.
    for z in non_service_zones:
        for w in z.items:
            if _is_skippable_widget(w):
                continue
            fact = _format_progress_fact(w, scr.title)
            if fact and _add_fact(facts, seen, fact, scr.title, max_facts):
                return _compact_facts(facts, max_chars)
    for text in narratives:
        if _RE_PERCENT_OR_SCORE.search(text):
            if _add_fact(facts, seen, text, scr.title, max_facts):
                return _compact_facts(facts, max_chars)

    # Priorita 2: scheda attiva (WidgetKind.TAB con selected=True).
    for z in scr.zones:
        for w in z.items:
            if _is_skippable_widget(w) or w.kind != WidgetKind.TAB or not w.selected:
                continue
            lbl = _clean_widget_text(w.label)
            if lbl and _add_fact(facts, seen, lbl, scr.title, max_facts):
                return _compact_facts(facts, max_chars)

    # Priorita 3: indicatori numerici / rapporti X/Y / stati di accettazione (dopo strip_synthetic_index).
    for z in non_service_zones:
        for w in z.items:
            if _is_skippable_widget(w) or w.kind == WidgetKind.TAB:
                continue
            lbl = _clean_widget_text(w.label)
            sec = _clean_widget_text(w.secondary_text)
            for part in (lbl, sec):
                if not part:
                    continue
                if _RE_NUMERIC_OR_RATIO.search(part) or _RE_ACCEPTANCE.search(part):
                    combined = f"{lbl} ({sec})" if (lbl and sec and part == sec and lbl != sec and not _is_redundant_with_title(lbl, scr.title)) else part
                    if _add_fact(facts, seen, combined, scr.title, max_facts):
                        return _compact_facts(facts, max_chars)
                    break

    for text in narratives:
        clean_n = _clean_widget_text(text)
        if clean_n and (_RE_NUMERIC_OR_RATIO.search(clean_n) or _RE_ACCEPTANCE.search(clean_n)):
            if _add_fact(facts, seen, clean_n, scr.title, max_facts):
                return _compact_facts(facts, max_chars)

    # Priorita 4: conteggio elementi nelle zone primarie (>= 2 elementi, escludendo zone di servizio).
    for z in non_service_zones:
        count = sum(1 for w in z.items if not _is_skippable_widget(w))
        if count < 2:
            continue
        z_title = _collapse_ws(z.title)
        if not z_title or _is_redundant_with_title(z_title, scr.title):
            continue
        if _add_fact(facts, seen, f"{z_title} {count}", scr.title, max_facts):
            return _compact_facts(facts, max_chars)

    return _compact_facts(facts, max_chars)
