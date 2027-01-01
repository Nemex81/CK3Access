# -*- coding: UTF-8 -*-
"""Window action normalization, synthetic center-map fallback, and quick-action handlers."""

from __future__ import annotations

from dataclasses import replace
import re
from typing import Any

from .gameplay_classifier import CANONICAL_ZONE_TITLE_ACTIONS
from .models import ProviderStatus, ScreenDialog, ScreenZone, UISnapshot, WidgetKind, WidgetNode
from .settings_and_rules_classifier import SETTINGS_AND_RULES_ROOTS
from .multiplayer_classifier import MULTIPLAYER_SCREEN_ROOTS
from .system_and_notifications_classifier import SYSTEM_SCREEN_ROOTS
from .window_catalog import CAMERA_ONLY_ACTION_NAMES, SCREEN_TITLES

_CONFIRM_ACTION_NAMES: frozenset[str] = frozenset(
    {
        "button_confirm",
        "confirm",
        "accept",
        "button_accept",
        "ok",
        "button_ok",
        "save",
        "button_save",
        "start_button",
    }
)

_BACK_BUTTON_NAMES: frozenset[str] = frozenset(
    {
        "button_back",
        "back_button",
        "back",
        "button_cancel",
        "cancel_button",
        "cancel",
        "previous_button",
    }
)

_CLOSE_BUTTON_NAMES: frozenset[str] = frozenset(
    {
        "button_close",
        "close_window_button",
        "close_court_view",
        "close_assignment_window",
        "button_close_coa_realm",
        "close_button",
    }
)

_SAFE_FALLBACK_CLOSE_NAMES: frozenset[str] = frozenset(
    {
        "close_window_button",
        "close_court_view",
        "close_assignment_window",
        "button_close_coa_realm",
        "close_button",
    }
)

_EXCLUDED_FALLBACK_ZONES: frozenset[str] = frozenset(
    {
        "search_and_filters",
        "filters",
        "active_constructions",
        "queued_constructions",
    }
)

_DESTRUCTIVE_CLOSE_PREFIXES: tuple[str, ...] = (
    "annulla ",
    "rimuovi ",
    "licenzia ",
    "cancella ",
    "elimina ",
)

_EXPLICIT_CLOSE_LABELS: frozenset[str] = frozenset(
    {
        "chiudi",
        "chiudi finestra",
        "chiudi pannello",
    }
)

_VIRTUAL_PANEL_KEYS: frozenset[str] = frozenset(
    {
        "hud_panel",
        "map_radar_panel",
        "tactical_war_panel",
        "message_feed_panel",
    }
)

_CANDIDATE_ZONE_KEYS: frozenset[str] = frozenset(
    {
        "summary",
        "header",
        "stats",
        "stats_and_traits",
        "overview",
        "main",
    }
)

_NO_CENTER_MAP_SCREENS: frozenset[str] = (
    SYSTEM_SCREEN_ROOTS
    | MULTIPLAYER_SCREEN_ROOTS
    | SETTINGS_AND_RULES_ROOTS
    | frozenset(
        {
            # Frontend / Lobby / Creazione / Aspetto
            "mainmenu_panel_bottom",
            "frontend_bookmarks",
            "lobbyview",
            "window_lobby_helper",
            "load_screen",
            "ruler_designer",
            "save_ruler_window",
            "load_ruler_window",
            "window_landless_ruler_filter",
            "window_barbershop",
            "window_court_visuals",
            "JominiCreditsWindow",
            "JominiFrontEndCreditsView",
            "JominiMultiplayerView",
            "JominiServerBrowser",
            "JominiMultiplayerSetupWindow",
            "mainmenu_mp_game_setup",
            "dlc_list_overlay",
            "achievement_popup_window",
            "confirmation",
            "law_change_window",
            # HUD / Overlay / Aiuto / Enciclopedia / Strumenti mappa dedicati
            "settings_window",
            "hud_panel",
            "message_feed_panel",
            "notifications_feed",
            "window_message_popup",
            "jomini_message",
            "tutorial_prompt_overlay",
            "tutorial_window",
            "encyclopedia",
            "jomini_encyclopedia",
            "action_items",
            "hud_ruler_objective",
            "find_title_view",
            "map_radar_panel",
            "tactical_war_panel",
            "character_interaction_menu_window",
            "dynasty_tree_view",
            "window_situation_debug",
            "window_situation_participation_debug",
            # Finestre personali / astratte prive di luogo mappa proprio
            "artifact_details_view",
            "inventory_view",
            "reforge_artifact_window",
            "memories_window",
            "kill_list",
            "artifact_kill_list",
            "languages_window",
            "lineage_window",
            "character_focus_window",
            "character_lifestyle_window",
            "accolade_view",
            "create_accolade_view",
            "accolade_attribute_selection_view",
            "dynasty_legacy_window",
            "dynasty_customization_window",
            "dynasty_house_customization_window",
            "voting_session_result",
            "window_personal_beliefs",
            "rite_creation_window",
            "add_tradition_window",
            "replace_pillar_window",
            "diverge_culture_window",
            "hybridize_culture_window",
            "faith_conversion_window",
        }
    )
)

_SPLIT_FRAG_RE = re.compile(r"[,|\n]+")
_CENTER_CACHE_CAP = 512


def is_center_map_eligible(screen_key: str) -> bool:
    """Return True if a screen may host a window-level center-on-map action."""
    key = (screen_key or "").strip()
    if not key:
        return False
    if key.startswith("dropdown_popup_"):
        return False
    return key not in _NO_CENTER_MAP_SCREENS


def _is_camera_widget(widget: WidgetNode) -> bool:
    return widget.name in CAMERA_ONLY_ACTION_NAMES or widget.name.startswith("synthetic_center_map:")


def _action_sort_rank(widget: WidgetNode) -> int:
    name = (widget.name or "").strip().lower()
    if name in _CONFIRM_ACTION_NAMES:
        return 0
    if _is_camera_widget(widget):
        return 1
    if name in _BACK_BUTTON_NAMES:
        return 3
    if name == "button_minimize":
        return 4
    if name in _CLOSE_BUTTON_NAMES:
        return 5
    return 2


def _sort_window_action_items(items: tuple[WidgetNode, ...] | list[WidgetNode]) -> tuple[WidgetNode, ...]:
    indexed = list(enumerate(items))
    indexed.sort(key=lambda pair: (_action_sort_rank(pair[1]), pair[0]))
    return tuple(pair[1] for pair in indexed)


def _upsert_window_actions_zone(
    zones: tuple[ScreenZone, ...],
    new_items: tuple[WidgetNode, ...],
) -> tuple[ScreenZone, ...]:
    kept: list[ScreenZone] = []
    existing_zone: ScreenZone | None = None
    for z in zones:
        if z.key == "window_actions":
            existing_zone = z
        else:
            kept.append(z)
    if existing_zone is not None:
        actions_zone = replace(existing_zone, items=new_items)
    else:
        actions_zone = ScreenZone(
            key="window_actions",
            title=CANONICAL_ZONE_TITLE_ACTIONS,
            items=new_items,
        )
    kept.append(actions_zone)
    return tuple(kept)


def normalize_window_actions(dialog: ScreenDialog) -> ScreenDialog:
    """Promote native global camera actions to window_actions and keep it last."""
    if not is_center_map_eligible(dialog.screen_key):
        return dialog

    actions_zone = next((z for z in dialog.zones if z.key == "window_actions"), None)
    if actions_zone is not None and any(w.name in CAMERA_ONLY_ACTION_NAMES for w in actions_zone.items):
        if dialog.zones and dialog.zones[-1].key == "window_actions":
            return dialog
        reordered = tuple(z for z in dialog.zones if z.key != "window_actions") + (actions_zone,)
        return replace(dialog, zones=reordered)

    promoted: list[WidgetNode] = []
    new_zones: list[ScreenZone] = []
    for z in dialog.zones:
        if z.key in ("window_actions", "entity_focus"):
            new_zones.append(z)
            continue
        remaining: list[WidgetNode] = []
        for w in z.items:
            if (
                w.name in CAMERA_ONLY_ACTION_NAMES
                and not w.scrollable
                and w.enabled
                and w.interactive
                and w.client_point is not None
            ):
                label = (w.label or "").strip() or "Centra nella mappa"
                promoted.append(replace(w, zone_key="window_actions", label=label))
            else:
                remaining.append(w)
        if remaining:
            new_zones.append(replace(z, items=tuple(remaining)))

    if not promoted:
        return dialog

    existing_items = actions_zone.items if actions_zone is not None else ()
    merged_items = _sort_window_action_items((*existing_items, *promoted))
    final_zones = _upsert_window_actions_zone(tuple(new_zones), merged_items)
    return replace(dialog, zones=final_zones)


def _expand_candidate_fragments(raw_text: str, generic_fold: str) -> list[str]:
    text = (raw_text or "").strip()
    if not text:
        return []
    out: list[str] = []
    seeds = [text]
    if ":" in text:
        after_colon = text.split(":", 1)[1].strip()
        if after_colon:
            seeds.append(after_colon)
    for seed in seeds:
        if seed.casefold() != generic_fold:
            out.append(seed)
        for part in _SPLIT_FRAG_RE.split(seed):
            frag = part.strip()
            if frag and frag.casefold() != generic_fold:
                out.append(frag)
    return out


def _collect_center_map_candidates(dialog: ScreenDialog) -> tuple[str, ...]:
    """Collect ordered geographic title candidates excluding the generic screen title."""
    generic_fold = (SCREEN_TITLES.get(dialog.screen_key) or "").strip().casefold()
    raw_sources: list[str] = []
    if (dialog.title or "").strip():
        raw_sources.append(dialog.title.strip())
    if (dialog.summary_text or "").strip():
        raw_sources.append(dialog.summary_text.strip())

    zone_labels = 0
    for z in dialog.zones:
        if z.key not in _CANDIDATE_ZONE_KEYS:
            continue
        for w in z.items:
            lbl = (w.label or "").strip()
            if lbl:
                raw_sources.append(lbl)
                zone_labels += 1
                if zone_labels >= 6:
                    break
        if zone_labels >= 6:
            break

    for nt in dialog.narrative_texts[:3]:
        if (nt or "").strip():
            raw_sources.append(nt.strip())

    seen: set[str] = set()
    candidates: list[str] = []
    for src in raw_sources:
        for frag in _expand_candidate_fragments(src, generic_fold):
            key = frag.casefold()
            if key not in seen:
                seen.add(key)
                candidates.append(frag)
    return tuple(candidates)


def resolve_center_map_query(
    dialog: ScreenDialog,
    map_atlas: Any,
    cache: dict[tuple[str, tuple[str, ...]], str] | None = None,
) -> str:
    """Resolve a geographic Find Title query for a dialog using MapAtlas."""
    if map_atlas is None or not is_center_map_eligible(dialog.screen_key):
        return ""
    candidates = _collect_center_map_candidates(dialog)
    if not candidates:
        return ""
    cache_key = (dialog.screen_key, candidates)
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    generic_fold = (SCREEN_TITLES.get(dialog.screen_key) or "").strip().casefold()
    resolved = ""
    for cand in candidates:
        try:
            title_id = map_atlas.sync_from_text(cand)
        except Exception:
            title_id = ""
        if not title_id:
            continue
        info = map_atlas.get_title(title_id)
        query = str((info or {}).get("n") or "").strip()
        if query and query.casefold() != generic_fold:
            resolved = query
            break

    if cache is not None:
        if len(cache) >= _CENTER_CACHE_CAP:
            cache.pop(next(iter(cache)))
        cache[cache_key] = resolved
    return resolved


def ensure_synthetic_center_map(
    dialog: ScreenDialog,
    map_atlas: Any,
    cache: dict[tuple[str, tuple[str, ...]], str] | None = None,
) -> ScreenDialog:
    """Inject a fail-closed synthetic center-map button when no native camera action exists."""
    if map_atlas is None or not is_center_map_eligible(dialog.screen_key):
        return dialog

    for z in dialog.zones:
        for w in z.items:
            if not w.scrollable and _is_camera_widget(w):
                return dialog

    query = resolve_center_map_query(dialog, map_atlas, cache=cache)
    if not query:
        return dialog

    widget_id = ((int(dialog.dialog_id) ^ 0xC3A756) & 0x7FFFFFFFFFFFFFFF) or 0xC3A756
    synthetic_btn = WidgetNode(
        widget_id=widget_id,
        name=f"synthetic_center_map:{query}",
        class_name="CPdxGuiPushButton",
        kind=WidgetKind.BUTTON,
        label=f"Centra nella mappa: {query}",
        tooltip=f"Apre Trova Titolo per centrare la visuale su {query}.",
        has_tooltip=True,
        enabled=True,
        interactive=True,
        client_point=None,
        zone_key="window_actions",
        path=f"/{dialog.screen_key}/window_actions/synthetic_center_map",
    )

    actions_zone = next((z for z in dialog.zones if z.key == "window_actions"), None)
    existing_items = actions_zone.items if actions_zone is not None else ()
    sorted_items = _sort_window_action_items((*existing_items, synthetic_btn))
    final_zones = _upsert_window_actions_zone(dialog.zones, sorted_items)
    return replace(dialog, zones=final_zones)


def _has_active_virtual_panel(ctrl: Any) -> bool:
    return any(
        (
            bool(getattr(ctrl, "_map_explorer_active", False)),
            bool(getattr(ctrl, "_map_radar_mode", False)),
            bool(getattr(ctrl, "_tactical_war_mode", False)),
            bool(getattr(ctrl, "_feed_mode", False)),
            bool(getattr(ctrl, "_hud_mode", False)),
        )
    )


def _close_virtual_modes_cleanly(ctrl: Any, *, announcement: str) -> bool:
    ctrl._clear_virtual_modes(clear_hud=True, clear_map_explorer=True)
    ctrl._active_screen_key = ""
    ctrl._active_screen_identity = ("", 0, "")
    ctrl._sync_map_pins_mode()
    ctrl._safe_park_cursor(force=False)
    last_snap = getattr(ctrl, "_last_snapshot", None)
    if last_snap is not None and getattr(last_snap, "screens", None):
        filtered = tuple(s for s in last_snap.screens if s.screen_key not in _VIRTUAL_PANEL_KEYS)
        if len(filtered) != len(last_snap.screens):
            ctrl._last_snapshot = replace(last_snap, screens=filtered)
    ctrl._speech.play_activate()
    ctrl._speech.speak_interrupt(announcement, allow_duplicate=True)
    return True


def _is_activatable_real_button(w: WidgetNode) -> bool:
    return bool(w.enabled and w.interactive and w.client_point is not None)


def _find_safe_close_button(scr: ScreenDialog) -> WidgetNode | None:
    actions_zone = next((z for z in scr.zones if z.key == "window_actions"), None)
    if actions_zone is not None:
        for w in actions_zone.items:
            if not _is_activatable_real_button(w):
                continue
            lbl_low = (w.label or "").strip().casefold()
            if w.name in _CLOSE_BUTTON_NAMES or lbl_low in _EXPLICIT_CLOSE_LABELS:
                return w

    for z in scr.zones:
        if z.key in ("window_actions", "entity_focus") or z.key in _EXCLUDED_FALLBACK_ZONES:
            continue
        for w in z.items:
            if w.scrollable or not _is_activatable_real_button(w):
                continue
            lbl_low = (w.label or "").strip().casefold()
            if any(lbl_low.startswith(prefix) for prefix in _DESTRUCTIVE_CLOSE_PREFIXES):
                continue
            if w.name in _SAFE_FALLBACK_CLOSE_NAMES:
                return w
            if w.name == "button_close" and (lbl_low in _EXPLICIT_CLOSE_LABELS or lbl_low.startswith("chiudi ")):
                return w
    return None


def _find_safe_back_button(scr: ScreenDialog) -> WidgetNode | None:
    actions_zone = next((z for z in scr.zones if z.key == "window_actions"), None)
    if actions_zone is not None:
        for w in actions_zone.items:
            if not _is_activatable_real_button(w):
                continue
            lbl_low = (w.label or "").strip().casefold()
            if w.name in _BACK_BUTTON_NAMES or lbl_low in ("indietro", "annulla"):
                return w

    for z in scr.zones:
        if z.key in ("window_actions", "entity_focus") or z.key in _EXCLUDED_FALLBACK_ZONES:
            continue
        for w in z.items:
            if w.scrollable or not _is_activatable_real_button(w):
                continue
            lbl_low = (w.label or "").strip().casefold()
            if w.name in _BACK_BUTTON_NAMES or lbl_low in ("indietro", "annulla"):
                return w
    return None


def _replace_screen_in_last_snapshot(ctrl: Any, old_scr: ScreenDialog, new_scr: ScreenDialog) -> None:
    last_snap = getattr(ctrl, "_last_snapshot", None)
    if last_snap is None or not getattr(last_snap, "screens", None):
        return
    replaced = tuple(new_scr if s.dialog_id == old_scr.dialog_id and s.screen_key == old_scr.screen_key else s for s in last_snap.screens)
    ctrl._last_snapshot = replace(last_snap, screens=replaced)


def handle_window_close(ctrl: Any, snap: UISnapshot | None) -> bool:
    """Close active virtual mode or real window close button (Alt+Q)."""
    if _has_active_virtual_panel(ctrl):
        return _close_virtual_modes_cleanly(ctrl, announcement="Modalità chiusa.")

    if snap is None or snap.status != ProviderStatus.READY:
        return False

    base_scr = ctrl._select_active_base_screen(snap)
    if base_scr is None:
        return False

    btn = _find_safe_close_button(base_scr)
    if btn is not None:
        if getattr(ctrl, "_entity_focus_group_key", ""):
            ctrl._clear_entity_focus()
        return ctrl._activate_item(snap, base_scr, btn, right_click=False)

    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt("Nessun pulsante chiudi disponibile in questa finestra.", allow_duplicate=True)
    return True


def handle_window_back(ctrl: Any, snap: UISnapshot | None) -> bool:
    """Exit entity focus, virtual mode, or activate window back button (Alt+Backspace)."""
    if getattr(ctrl, "_entity_focus_group_key", ""):
        return ctrl._exit_entity_focus(snap, announce_if_inactive=False)

    if any(
        (
            bool(getattr(ctrl, "_tactical_war_mode", False)),
            bool(getattr(ctrl, "_map_radar_mode", False)),
            bool(getattr(ctrl, "_feed_mode", False)),
            bool(getattr(ctrl, "_hud_mode", False)),
        )
    ):
        return _close_virtual_modes_cleanly(ctrl, announcement="Modalità chiusa.")

    if snap is None or snap.status != ProviderStatus.READY:
        return False

    base_scr = ctrl._select_active_base_screen(snap)
    if base_scr is None:
        return False

    btn = _find_safe_back_button(base_scr)
    if btn is not None:
        return ctrl._activate_item(snap, base_scr, btn, right_click=False)

    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt("Nessun pulsante indietro disponibile in questa finestra.", allow_duplicate=True)
    return True


def handle_window_center_map(ctrl: Any, snap: UISnapshot | None) -> bool:
    """Center camera on current window subject or passthrough to Cardinal College on map (Alt+G)."""
    if snap is None or snap.status != ProviderStatus.READY:
        return False

    if any(
        (
            bool(getattr(ctrl, "_hud_mode", False)),
            bool(getattr(ctrl, "_feed_mode", False)),
            bool(getattr(ctrl, "_map_radar_mode", False)),
            bool(getattr(ctrl, "_tactical_war_mode", False)),
        )
    ):
        base_scr = next((s for s in snap.screens if s.screen_key not in _VIRTUAL_PANEL_KEYS), None)
    else:
        base_scr = ctrl._select_active_base_screen(snap)

    if base_scr is None:
        return False

    cache = getattr(ctrl, "_center_map_query_cache", None)
    enriched = ensure_synthetic_center_map(base_scr, getattr(ctrl, "_map_atlas", None), cache=cache)
    if enriched is not base_scr:
        _replace_screen_in_last_snapshot(ctrl, base_scr, enriched)
        base_scr = enriched

    target_btn: WidgetNode | None = None
    actions_zone = next((z for z in base_scr.zones if z.key == "window_actions"), None)
    if actions_zone is not None:
        target_btn = next(
            (w for w in actions_zone.items if w.name in CAMERA_ONLY_ACTION_NAMES and not w.scrollable and _is_activatable_real_button(w)),
            None,
        )
    if target_btn is None:
        for z in base_scr.zones:
            if z.key in ("window_actions", "entity_focus"):
                continue
            target_btn = next(
                (w for w in z.items if w.name in CAMERA_ONLY_ACTION_NAMES and not w.scrollable and _is_activatable_real_button(w)),
                None,
            )
            if target_btn is not None:
                break
    if target_btn is None and actions_zone is not None:
        target_btn = next(
            (w for w in actions_zone.items if w.name.startswith("synthetic_center_map:") and w.enabled),
            None,
        )

    if target_btn is not None:
        return ctrl._activate_item(snap, base_scr, target_btn, right_click=False)

    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt("Centratura sulla mappa non disponibile per questa finestra.", allow_duplicate=True)
    return True


def handle_jump_window_actions(ctrl: Any, snap: UISnapshot | None) -> bool:
    """Jump cursor directly to window_actions zone (Alt+End)."""
    if snap is None or snap.status != ProviderStatus.READY:
        return False

    base_scr = ctrl._select_active_base_screen(snap)
    if base_scr is None:
        return False

    cache = getattr(ctrl, "_center_map_query_cache", None)
    enriched = ensure_synthetic_center_map(base_scr, getattr(ctrl, "_map_atlas", None), cache=cache)
    if enriched is not base_scr:
        _replace_screen_in_last_snapshot(ctrl, base_scr, enriched)
        base_scr = enriched

    target_idx = -1
    target_zone: ScreenZone | None = None
    for idx, z in enumerate(base_scr.zones):
        if z.key == "window_actions" and z.items:
            target_idx = idx
            target_zone = z
            break

    if target_zone is None or target_idx < 0:
        ctrl._speech.play_boundary()
        ctrl._speech.speak_interrupt("Nessuna zona azioni finestra disponibile.", allow_duplicate=True)
        return True

    if getattr(ctrl, "_entity_focus_group_key", ""):
        ctrl._clear_entity_focus()
    ctrl._clear_slider_pending()
    ctrl._scroll_seq += 1
    ctrl._scroll_edge_armed = None
    ctrl._set_cursor(base_scr.screen_key, target_idx, 0)
    ctrl._scroll_for_item_navigation(target_zone.items[0])
    ctrl._speech.play_move()
    prefix = (
        f"Zona unica {target_zone.title}"
        if len(base_scr.zones) == 1
        else f"Zona {target_idx + 1} di {len(base_scr.zones)}: {target_zone.title}"
    )
    ctrl._speech.speak_interrupt(prefix, allow_duplicate=True)
    ctrl._speak_item_or_defer(
        getattr(ctrl, "_last_snapshot", None) or snap,
        base_scr,
        target_zone,
        target_zone.items[0],
        index=0,
        use_queue=True,
    )
    return True


def handle_jump_to_zone(ctrl: Any, snap: UISnapshot | None, zone_idx: int) -> bool:
    """Jump cursor directly to zone 1..10 (0-based zone_idx) of active screen or virtual panel."""
    if snap is None or snap.status != ProviderStatus.READY:
        return False

    if getattr(ctrl, "_entity_focus_group_key", ""):
        base_scr = ctrl._select_active_base_screen(snap)
        if base_scr is None:
            return False
        if not base_scr.zones:
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt("Nessuna zona disponibile in questa finestra.", allow_duplicate=True)
            return True
        if zone_idx < 0 or zone_idx >= len(base_scr.zones):
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt(
                f"Zona {zone_idx + 1} non disponibile. Questa finestra ha {len(base_scr.zones)} zone.",
                allow_duplicate=True,
            )
            return True
        ctrl._clear_entity_focus()
        scr = base_scr
    else:
        scr = ctrl._select_active_screen(snap)
        if scr is None:
            return False
        if not scr.zones:
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt("Nessuna zona disponibile in questa finestra.", allow_duplicate=True)
            return True
        if zone_idx < 0 or zone_idx >= len(scr.zones):
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt(
                f"Zona {zone_idx + 1} non disponibile. Questa finestra ha {len(scr.zones)} zone.",
                allow_duplicate=True,
            )
            return True

    ctrl._clear_slider_pending()
    ctrl._scroll_seq += 1
    ctrl._scroll_edge_armed = None
    ctrl._set_cursor(scr.screen_key, zone_idx, 0)
    zone = scr.zones[zone_idx]
    ctrl._speech.play_move()
    if zone.items:
        ctrl._scroll_for_item_navigation(zone.items[0])
        prefix = (
            f"Zona unica {zone.title}"
            if len(scr.zones) == 1
            else f"Zona {zone_idx + 1} di {len(scr.zones)}: {zone.title}"
        )
        ctrl._speech.speak_interrupt(prefix, allow_duplicate=True)
        ctrl._speak_item_or_defer(
            getattr(ctrl, "_last_snapshot", None) or snap,
            scr,
            zone,
            zone.items[0],
            index=0,
            use_queue=True,
        )
    else:
        ctrl._auto_hover_seq += 1
        ctrl._speech.speak_interrupt(
            f"Zona {zone_idx + 1} di {len(scr.zones)}: {zone.title}, vuota",
            allow_duplicate=True,
        )
    return True
