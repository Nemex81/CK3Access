# -*- coding: UTF-8 -*-
"""Pure deterministic vocal feed priority engine and circular notification history (AST-pure)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, IntEnum
import re


class SpeechPriority(IntEnum):
    """5-tier vocal priority hierarchy adapted from SkyrimAccess to CK3 Next Gen."""

    AMBIENT = 1
    FEED = 2
    ALERT = 3
    USER_NAV = 4
    CRITICAL = 5


class SpeechPolicy(Enum):
    """Arbitration policy when an utterance enters an active speech channel."""

    INTERRUPT_LOWER_OR_EQUAL = "interrupt_lower_or_equal"
    INTERRUPT_LOWER_ONLY = "interrupt_lower_only"
    QUEUE_IF_BUSY = "queue_if_busy"
    DROP_IF_BUSY = "drop_if_busy"


class LiveFeedProfile(str, Enum):
    """User-selectable automatic gameplay vocalization profile."""

    STANDARD = "standard"
    ESSENTIAL = "essential"
    SILENT = "silent"


_PROFILE_ORDER: tuple[LiveFeedProfile, ...] = (
    LiveFeedProfile.STANDARD,
    LiveFeedProfile.ESSENTIAL,
    LiveFeedProfile.SILENT,
)

_PROFILE_LABELS_IT: dict[LiveFeedProfile, str] = {
    LiveFeedProfile.STANDARD: "Standard, eventi, avvisi e feed rilevanti attivi",
    LiveFeedProfile.ESSENTIAL: "Essenziale, solo eventi, emergenze, avvisi e offerte diplomatiche",
    LiveFeedProfile.SILENT: "Silenzioso, annunci automatici disattivati, cronologia comunque salvata",
}

CRITICAL_ALERT_TYPES: frozenset[str] = frozenset(
    {
        "action_no_heir",
        "action_no_player_heir_but_replacement_exists_gameover_risk",
        "action_primary_heir_wrong_dynasty_no_replacement_exists",
        "action_dying",
        "action_being_raided",
        "action_dangerous_faction_targeting_me",
        "action_targeted_by_grand_campaign",
        "action_losing_realm_to_clerical_region",
        "action_ghw_participation_alert",
    }
)

_CRITICAL_ALERT_LABEL_PHRASES: tuple[str, ...] = (
    "rischio fine partita",
    "nessun erede del giocatore",
    "erede primario di dinastia diversa",
    "in fin di vita",
    "sotto razzia",
    "fazione pericolosa",
    "bersaglio di grande campagna",
    "perdita di terre alla successione",
    "grande guerra santa",
    "dichiarazione di guerra",
)

_CRITICAL_FEED_TEXT_PHRASES: tuple[str, ...] = (
    "ha dichiarato guerra a",
    "ha dichiarato guerra contro",
    "declared war on you",
    "declared war against",
    "dichiarazione di guerra",
    "fazione pericolosa",
    "sotto razzia",
    "rischio fine partita",
)

_RELEVANT_FEED_CATEGORIES: frozenset[str] = frozenset(
    {"war", "diplomacy", "schemes", "family", "realm", "events", "court"}
)

_DEDUPE_COOLDOWN_MS = 15_000

HISTORY_FILTER_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("all", "Tutte"),
    ("alerts", "Emergenze e Avvisi"),
    ("war", "Guerra e Battaglie"),
    ("diplomacy", "Diplomazia e Reame"),
    ("family", "Famiglia e Dinastia"),
    ("schemes", "Intrighi e Segreti"),
    ("court", "Corte, Fede e Cultura"),
    ("events", "Attività, Epidemie ed Eventi"),
)

_HISTORY_FILTER_KEYS: tuple[str, ...] = tuple(k for k, _ in HISTORY_FILTER_CATEGORIES)
_HISTORY_FILTER_LABELS: dict[str, str] = dict(HISTORY_FILTER_CATEGORIES)

_HISTORY_CATEGORY_ALIASES: dict[str, str] = {
    "war": "war",
    "battle": "war",
    "diplomacy": "diplomacy",
    "realm": "diplomacy",
    "title": "diplomacy",
    "domain": "diplomacy",
    "administrative": "diplomacy",
    "republic": "diplomacy",
    "merchant": "diplomacy",
    "nomadic": "diplomacy",
    "family": "family",
    "character": "family",
    "dynasty": "family",
    "death": "family",
    "house_bloc": "family",
    "schemes": "schemes",
    "scheme": "schemes",
    "secret": "schemes",
    "court": "court",
    "council": "court",
    "artifact": "court",
    "culture": "court",
    "religion": "court",
    "holy_order": "court",
    "accolade": "court",
    "events": "events",
    "other": "events",
    "situation": "events",
    "activity": "events",
    "struggle": "events",
    "legend": "events",
    "epidemic": "events",
    "adventurer": "events",
    "natural_disaster": "events",
    "mandala": "events",
    "default": "events",
}


def _coerce_history_filter_key(filter_key: str | None) -> str:
    low = str(filter_key or "").strip().lower()
    return low if low in _HISTORY_FILTER_LABELS else "all"


def entry_matches_history_filter(entry: HistoryEntry, filter_key: str) -> bool:
    """Return True if a HistoryEntry matches the requested notification history filter."""
    eff = _coerce_history_filter_key(filter_key)
    if eff == "all":
        return True
    src = (entry.source or "").strip().lower()
    if eff == "alerts":
        return src in ("alert", "diplomacy") or entry.priority >= SpeechPriority.ALERT
    raw_cat = (entry.category_key or "other").strip().lower() or "other"
    macro = _HISTORY_CATEGORY_ALIASES.get(raw_cat, "events")
    if eff == "diplomacy":
        return macro == "diplomacy" or src == "diplomacy"
    if eff == "events":
        return src not in ("alert", "diplomacy") and macro == "events"
    return macro == eff


def coerce_live_feed_profile(profile: LiveFeedProfile | str) -> LiveFeedProfile:
    """Normalize enum or string value into a valid LiveFeedProfile."""
    if isinstance(profile, LiveFeedProfile):
        return profile
    low = str(profile or "").strip().lower()
    for p in _PROFILE_ORDER:
        if p.value == low:
            return p
    return LiveFeedProfile.STANDARD


def next_profile(profile: LiveFeedProfile | str) -> LiveFeedProfile:
    """Cycle Standard, Essential, and Silent profiles deterministically."""
    cur = coerce_live_feed_profile(profile)
    idx = _PROFILE_ORDER.index(cur)
    return _PROFILE_ORDER[(idx + 1) % len(_PROFILE_ORDER)]


def profile_label_it(profile: LiveFeedProfile | str) -> str:
    """Return Italian NVDA description of the given live feed profile."""
    cur = coerce_live_feed_profile(profile)
    return _PROFILE_LABELS_IT[cur]


def classify_alert_priority(alert_type_or_label: str) -> SpeechPriority:
    """Classify HUD alert key or Italian label into CRITICAL or ALERT priority."""
    raw = " ".join((alert_type_or_label or "").lower().split())
    if not raw:
        return SpeechPriority.ALERT
    if raw in CRITICAL_ALERT_TYPES or any(tok in raw for tok in CRITICAL_ALERT_TYPES):
        return SpeechPriority.CRITICAL
    if any(phrase in raw for phrase in _CRITICAL_ALERT_LABEL_PHRASES):
        return SpeechPriority.CRITICAL
    return SpeechPriority.ALERT


def classify_feed_entry_priority(category_key: str, text: str = "") -> SpeechPriority:
    """Classify a structured feed entry into CRITICAL, FEED, or AMBIENT priority."""
    low_txt = " ".join((text or "").lower().split())
    if low_txt and any(phrase in low_txt for phrase in _CRITICAL_FEED_TEXT_PHRASES):
        return SpeechPriority.CRITICAL
    cat = (category_key or "").strip().lower()
    if cat in _RELEVANT_FEED_CATEGORIES:
        return SpeechPriority.FEED
    return SpeechPriority.AMBIENT


def estimate_speech_duration_ms(text: str) -> int:
    """Estimate NVDA Italian speech duration in milliseconds (clamped 900..7500 ms)."""
    cleaned = " ".join((text or "").split())
    return max(900, min(7500, len(cleaned) * 55 + 350))


def _normalize_dedupe_key(raw: str) -> str:
    tokens = re.findall(r"[0-9a-zà-öø-ÿ]+", (raw or "").lower())
    return " ".join(tokens)


@dataclass(frozen=True)
class SpeechDecision:
    """Deterministic routing outcome emitted by SpeechPriorityEngine.evaluate."""

    emit: bool
    interrupt: bool
    deferred: bool
    reason: str


class SpeechPriorityEngine:
    """Stateful arbitration engine guarding urgent vocal feeds and user navigation."""

    def __init__(self, *, dedupe_cooldown_ms: int = _DEDUPE_COOLDOWN_MS) -> None:
        self._dedupe_cooldown_ms = max(0, int(dedupe_cooldown_ms))
        self.current_priority: SpeechPriority = SpeechPriority.AMBIENT
        self.speaking_until_ms: int = 0
        self.feed_hold_until_ms: int = 0
        self._deferred_critical: list[str] = []
        self._recent_keys: dict[str, int] = {}

    def reset(self) -> None:
        """Reset all active holds, recency filters, and deferred critical messages."""
        self.current_priority = SpeechPriority.AMBIENT
        self.speaking_until_ms = 0
        self.feed_hold_until_ms = 0
        self._deferred_critical.clear()
        self._recent_keys.clear()

    def reset_feed_hold(self, now_ms: int) -> None:
        """Cancel active live-feed hold immediately when the user presses any command key."""
        now = int(now_ms)
        self.feed_hold_until_ms = 0
        if self.current_priority == SpeechPriority.USER_NAV:
            self.speaking_until_ms = max(self.speaking_until_ms, now + 200)
        else:
            self.speaking_until_ms = now + 200
        self.current_priority = SpeechPriority.USER_NAV

    def is_critical_speaking(self, now_ms: int) -> bool:
        """Return True while a CRITICAL alert or modal announcement still holds the channel."""
        return self.current_priority == SpeechPriority.CRITICAL and int(now_ms) < self.speaking_until_ms

    def _is_profile_allowed(self, priority: SpeechPriority, profile: LiveFeedProfile) -> bool:
        if priority >= SpeechPriority.USER_NAV:
            return True
        if profile == LiveFeedProfile.SILENT:
            return False
        if profile == LiveFeedProfile.ESSENTIAL:
            return priority >= SpeechPriority.ALERT
        return priority >= SpeechPriority.FEED

    def _stash_deferred_critical(self, text: str) -> None:
        cleaned = " ".join((text or "").split())
        if not cleaned or cleaned in self._deferred_critical:
            return
        self._deferred_critical.append(cleaned)
        if len(self._deferred_critical) > 3:
            del self._deferred_critical[0]

    def pop_deferred_critical(self) -> list[str]:
        """Return and clear deferred critical announcements captured while busy."""
        items = list(self._deferred_critical)
        self._deferred_critical.clear()
        return items

    def _record_dedupe(self, norm_key: str, now_ms: int) -> None:
        if not norm_key:
            return
        self._recent_keys[norm_key] = now_ms

    def _extend_speaking_cap(self, now: int, est_ms: int, step_cap: int) -> None:
        base = max(self.speaking_until_ms, now)
        self.speaking_until_ms = min(now + 9500, base + min(est_ms, step_cap))

    def _check_and_prune_dedupe(self, dedupe_key: str, now_ms: int) -> tuple[bool, str]:
        norm = _normalize_dedupe_key(dedupe_key)
        if not norm or self._dedupe_cooldown_ms <= 0:
            return False, ""
        expired = [k for k, ts in self._recent_keys.items() if now_ms - ts >= self._dedupe_cooldown_ms]
        for k in expired:
            del self._recent_keys[k]
        prev = self._recent_keys.get(norm)
        if prev is not None and (now_ms - prev) < self._dedupe_cooldown_ms:
            return True, norm
        return False, norm

    def evaluate(
        self,
        text: str,
        priority: SpeechPriority,
        policy: SpeechPolicy,
        now_ms: int,
        *,
        editing_mode: bool = False,
        modal_open: bool = False,
        help_open: bool = False,
        profile: LiveFeedProfile = LiveFeedProfile.STANDARD,
        dedupe_key: str = "",
    ) -> SpeechDecision:
        """Arbitrate whether an utterance speaks immediately, queues, defers, or drops."""
        cleaned = " ".join((text or "").split())
        if not cleaned:
            return SpeechDecision(False, False, False, "empty")

        now = int(now_ms)
        eff_profile = coerce_live_feed_profile(profile)
        if priority < SpeechPriority.USER_NAV and not self._is_profile_allowed(priority, eff_profile):
            return SpeechDecision(False, False, False, "profile_filtered")

        if editing_mode or help_open:
            if priority == SpeechPriority.CRITICAL:
                self._stash_deferred_critical(cleaned)
                return SpeechDecision(False, False, True, "deferred_editing_or_help")
            return SpeechDecision(False, False, False, "editing_or_help")

        is_dup = False
        norm_key = ""
        if priority < SpeechPriority.USER_NAV and dedupe_key:
            norm_candidate = _normalize_dedupe_key(dedupe_key)
            if len(norm_candidate) < 3:
                return SpeechDecision(False, False, False, "noise_filtered")
            is_dup, norm_key = self._check_and_prune_dedupe(dedupe_key, now)
            if is_dup:
                return SpeechDecision(False, False, False, "deduplicated")

        if now >= self.speaking_until_ms:
            self.current_priority = SpeechPriority.AMBIENT

        est_ms = estimate_speech_duration_ms(cleaned)

        if priority == SpeechPriority.CRITICAL:
            self._record_dedupe(norm_key, now)
            channel_busy = now < self.speaking_until_ms
            if policy == SpeechPolicy.QUEUE_IF_BUSY or self.is_critical_speaking(now):
                if channel_busy:
                    self._extend_speaking_cap(now, est_ms, 3000)
                    self.current_priority = SpeechPriority.CRITICAL
                    self.feed_hold_until_ms = max(self.feed_hold_until_ms, self.speaking_until_ms)
                    return SpeechDecision(True, False, False, "critical_queued")
                self.current_priority = SpeechPriority.CRITICAL
                self.speaking_until_ms = now + est_ms
                self.feed_hold_until_ms = now + est_ms
                return SpeechDecision(
                    True,
                    policy != SpeechPolicy.QUEUE_IF_BUSY,
                    False,
                    "critical_idle_queue" if policy == SpeechPolicy.QUEUE_IF_BUSY else "critical_interrupt",
                )
            self.current_priority = SpeechPriority.CRITICAL
            self.speaking_until_ms = now + est_ms
            self.feed_hold_until_ms = now + est_ms
            return SpeechDecision(True, True, False, "critical_interrupt")

        if modal_open and priority < SpeechPriority.USER_NAV:
            if priority == SpeechPriority.AMBIENT:
                return SpeechDecision(False, False, False, "modal_drop_ambient")
            if self.is_critical_speaking(now):
                return SpeechDecision(False, False, False, "modal_blocked_by_critical")
            self._record_dedupe(norm_key, now)
            self._extend_speaking_cap(now, est_ms, 2500)
            if self.current_priority < priority:
                self.current_priority = priority
            return SpeechDecision(True, False, False, "modal_queue")

        if now < self.feed_hold_until_ms and priority < SpeechPriority.USER_NAV:
            if policy == SpeechPolicy.DROP_IF_BUSY:
                return SpeechDecision(False, False, False, "drop_during_hold")
            self._record_dedupe(norm_key, now)
            self._extend_speaking_cap(now, est_ms, 2500)
            if priority >= SpeechPriority.ALERT and self.current_priority < priority:
                self.current_priority = priority
            return SpeechDecision(True, False, False, "queue_during_hold")

        channel_busy = now < self.speaking_until_ms
        if policy == SpeechPolicy.DROP_IF_BUSY and channel_busy and self.current_priority >= priority:
            return SpeechDecision(False, False, False, "drop_if_busy")

        if policy == SpeechPolicy.QUEUE_IF_BUSY:
            self._record_dedupe(norm_key, now)
            if channel_busy:
                self._extend_speaking_cap(now, est_ms, 3000)
                if self.current_priority < priority:
                    self.current_priority = priority
                return SpeechDecision(True, False, False, "queued_busy")
            self.current_priority = priority
            self.speaking_until_ms = now + est_ms
            if priority == SpeechPriority.ALERT:
                self.feed_hold_until_ms = now + est_ms
            return SpeechDecision(True, False, False, "queued_idle")

        # Interrupt policies
        can_interrupt = (
            not channel_busy
            or (policy == SpeechPolicy.INTERRUPT_LOWER_OR_EQUAL and priority >= self.current_priority)
            or (policy == SpeechPolicy.INTERRUPT_LOWER_ONLY and priority > self.current_priority)
        )
        if not can_interrupt:
            if priority >= SpeechPriority.ALERT and self.current_priority < SpeechPriority.CRITICAL:
                self._record_dedupe(norm_key, now)
                self._extend_speaking_cap(now, est_ms, 3000)
                return SpeechDecision(True, False, False, "downgraded_to_queue")
            return SpeechDecision(False, False, False, "lower_priority_rejected")

        self._record_dedupe(norm_key, now)
        self.current_priority = priority
        self.speaking_until_ms = now + est_ms
        if priority == SpeechPriority.ALERT:
            self.feed_hold_until_ms = now + est_ms
        elif priority == SpeechPriority.USER_NAV:
            self.feed_hold_until_ms = 0
        return SpeechDecision(True, True, False, "interrupt")


@dataclass(frozen=True)
class HistoryEntry:
    """Single deduplicated entry stored in NotificationHistoryBuffer."""

    entry_id: int
    source: str
    priority: SpeechPriority
    text: str
    match_key: str
    category_key: str = "other"


class NotificationHistoryBuffer:
    """Circular notification history (default 100 entries) navigable on the fly."""

    def __init__(self, capacity: int = 100) -> None:
        self._capacity = max(1, int(capacity))
        self._entries: list[HistoryEntry] = []
        self._cursor_id: int = 0
        self._next_id: int = 0
        self._active_filter: str = "all"

    def clear(self) -> None:
        """Clear all stored history entries and reset navigation cursor and filter."""
        self._entries.clear()
        self._cursor_id = 0
        self._active_filter = "all"

    def active_filter_key(self) -> str:
        return self._active_filter

    def active_filter_label(self) -> str:
        return _HISTORY_FILTER_LABELS.get(self._active_filter, "Tutte")

    def filtered_entries(self, filter_key: str | None = None) -> tuple[HistoryEntry, ...]:
        eff = self._active_filter if filter_key is None else _coerce_history_filter_key(filter_key)
        if eff == "all":
            return tuple(self._entries)
        return tuple(e for e in self._entries if entry_matches_history_filter(e, eff))

    def set_filter(self, filter_key: str) -> tuple[str, str, int]:
        """Set active history filter, reset cursor, and return (key, label, count)."""
        eff = _coerce_history_filter_key(filter_key)
        self._active_filter = eff
        self._cursor_id = 0
        cnt = len(self.filtered_entries(eff))
        return eff, _HISTORY_FILTER_LABELS[eff], cnt

    def cycle_filter(self, step: int = 1) -> tuple[str, str, int]:
        """Cycle active history filter forward/backward and return (key, label, count)."""
        idx = _HISTORY_FILTER_KEYS.index(self._active_filter) if self._active_filter in _HISTORY_FILTER_KEYS else 0
        delta = 1 if int(step) >= 0 else -1
        nxt_key = _HISTORY_FILTER_KEYS[(idx + delta) % len(_HISTORY_FILTER_KEYS)]
        return self.set_filter(nxt_key)

    def size(self) -> int:
        return len(self._entries)

    def entries(self) -> tuple[HistoryEntry, ...]:
        return tuple(self._entries)

    def record(
        self,
        text: str,
        source: str,
        priority: SpeechPriority,
        category_key: str = "other",
    ) -> bool:
        """Normalize and store a notification, suppressing duplicates among the latest 3 entries."""
        clean = " ".join((text or "").split())
        if len(clean) < 2:
            return False
        mkey = clean.lower()
        for recent in self._entries[-3:]:
            if recent.match_key == mkey:
                return False
        self._next_id += 1
        entry = HistoryEntry(
            entry_id=self._next_id,
            source=(source or "feed").strip() or "feed",
            priority=priority,
            text=clean,
            match_key=mkey,
            category_key=(category_key or "other").strip().lower() or "other",
        )
        self._entries.append(entry)
        while len(self._entries) > self._capacity:
            removed = self._entries.pop(0)
            if removed.entry_id == self._cursor_id:
                rem = self.filtered_entries()
                self._cursor_id = rem[0].entry_id if rem else 0
        return True

    def _cursor_index(self, entries: tuple[HistoryEntry, ...]) -> int | None:
        if self._cursor_id == 0:
            return None
        for idx, item in enumerate(entries):
            if item.entry_id == self._cursor_id:
                return idx
        return None

    def navigate(self, cmd: str) -> tuple[str, str]:
        """Navigate filtered history ('prev', 'next', 'first', 'last') and return (outcome, text)."""
        entries = self.filtered_entries()
        eff_filter = self._active_filter
        lbl = self.active_filter_label()
        if not entries:
            if eff_filter == "all":
                return "empty", "Nessuna notifica recente."
            return "empty", f"Nessuna notifica recente nel filtro {lbl}."

        total = len(entries)
        op = (cmd or "").strip().lower()
        suffix = "" if eff_filter == "all" else f", {lbl}"
        if op == "first":
            target = entries[0]
            self._cursor_id = target.entry_id
            return "spoken", f"{target.text}, 1 di {total}{suffix}"
        if op == "last":
            target = entries[-1]
            self._cursor_id = target.entry_id
            return "spoken", f"{target.text}, {total} di {total}{suffix}"

        idx = self._cursor_index(entries)
        if idx is None:
            # First step starts at the newest entry (SkyrimAccess pattern)
            target = entries[-1]
            self._cursor_id = target.entry_id
            return "spoken", f"{target.text}, {total} di {total}{suffix}"

        if op == "prev":
            if idx == 0:
                if eff_filter == "all":
                    return "boundary_start", "Inizio cronologia notifiche."
                return "boundary_start", f"Inizio cronologia {lbl}."
            nxt_idx = idx - 1
            target = entries[nxt_idx]
            self._cursor_id = target.entry_id
            return "spoken", f"{target.text}, {nxt_idx + 1} di {total}{suffix}"

        if op == "next":
            if idx + 1 >= total:
                if eff_filter == "all":
                    return "boundary_end", "Fine cronologia notifiche."
                return "boundary_end", f"Fine cronologia {lbl}."
            nxt_idx = idx + 1
            target = entries[nxt_idx]
            self._cursor_id = target.entry_id
            return "spoken", f"{target.text}, {nxt_idx + 1} di {total}{suffix}"

        return "noop", ""


__all__ = [
    "CRITICAL_ALERT_TYPES",
    "HISTORY_FILTER_CATEGORIES",
    "HistoryEntry",
    "LiveFeedProfile",
    "NotificationHistoryBuffer",
    "SpeechDecision",
    "SpeechPolicy",
    "SpeechPriority",
    "SpeechPriorityEngine",
    "classify_alert_priority",
    "classify_feed_entry_priority",
    "coerce_live_feed_profile",
    "entry_matches_history_filter",
    "estimate_speech_duration_ms",
    "next_profile",
    "profile_label_it",
]
