# -*- coding: UTF-8 -*-
"""Declarative HUD quick-open targets and pure matching helpers for CK3 1.21.2."""

from __future__ import annotations

from dataclasses import dataclass

from .gameplay_classifier import HUD_CONTAINER_ROOTS, node_to_widget
from .models import RawContainer, RawNode, ScreenDialog, WidgetKind, WidgetNode


@dataclass(frozen=True)
class HudQuickTarget:
    """Descriptor for an in-game HUD button opened via dedicated shortcut."""

    key: str
    title_it: str
    gesture_label: str
    toggle_view: bool
    expected_screen_keys: tuple[str, ...]
    unavailable_reason_it: str
    two_step_extra_menu: bool = False


HUD_QUICK_TARGETS: tuple[HudQuickTarget, ...] = (
    HudQuickTarget(
        key="lifestyle",
        title_it="Stile di Vita",
        gesture_label="Control più Shift più 1",
        toggle_view=False,
        expected_screen_keys=("character_lifestyle_window", "character_focus_window"),
        unavailable_reason_it="Stile di Vita o Focus Educazione non disponibile nell'HUD attuale.",
    ),
    HudQuickTarget(
        key="house",
        title_it="Casata e Dinastia",
        gesture_label="Control più Shift più 2",
        toggle_view=False,
        expected_screen_keys=("dynasty_house_view",),
        unavailable_reason_it="Casata e Dinastia non disponibile per questo sovrano nell'HUD attuale.",
    ),
    HudQuickTarget(
        key="faith",
        title_it="Fede",
        gesture_label="Control più Shift più 3",
        toggle_view=False,
        expected_screen_keys=("faith_window",),
        unavailable_reason_it="Finestra Fede non disponibile nell'HUD attuale.",
    ),
    HudQuickTarget(
        key="culture",
        title_it="Cultura",
        gesture_label="Control più Shift più 4",
        toggle_view=False,
        expected_screen_keys=("culture_window",),
        unavailable_reason_it="Finestra Cultura non disponibile nell'HUD attuale.",
    ),
    HudQuickTarget(
        key="inventory",
        title_it="Inventario Manufatti",
        gesture_label="Control più Shift più 5",
        toggle_view=True,
        expected_screen_keys=("inventory_view",),
        unavailable_reason_it="Inventario Manufatti non disponibile nell'HUD attuale.",
    ),
    HudQuickTarget(
        key="activities",
        title_it="Elenco Attività",
        gesture_label="Control più Shift più 6",
        toggle_view=True,
        expected_screen_keys=("activity_list",),
        unavailable_reason_it="Scheda Elenco Attività non disponibile nell'HUD attuale.",
    ),
    HudQuickTarget(
        key="primary_title",
        title_it="Titolo Primario",
        gesture_label="Control più Shift più 7",
        toggle_view=False,
        expected_screen_keys=("title_view_window",),
        unavailable_reason_it="Titolo Primario non disponibile per questo personaggio nell'HUD attuale.",
    ),
    HudQuickTarget(
        key="royal_court",
        title_it="Corte Reale",
        gesture_label="Control più Shift più 8",
        toggle_view=False,
        expected_screen_keys=("royal_court_window",),
        unavailable_reason_it="Corte Reale non disponibile per questo sovrano o DLC non attivo.",
    ),
    HudQuickTarget(
        key="lineage",
        title_it="Discendenza",
        gesture_label="Control più Shift più 9",
        toggle_view=True,
        expected_screen_keys=("lineage_window",),
        unavailable_reason_it="Discendenza non raggiungibile dal menu aggiuntivo HUD.",
        two_step_extra_menu=True,
    ),
    HudQuickTarget(
        key="music_player",
        title_it="Lettore Musicale",
        gesture_label="Control più Shift più 0",
        toggle_view=True,
        expected_screen_keys=("JominiMusicPlayerView",),
        unavailable_reason_it="Lettore Musicale non raggiungibile dal menu aggiuntivo HUD.",
        two_step_extra_menu=True,
    ),
    HudQuickTarget(
        key="travel",
        title_it="Pianifica Viaggio",
        gesture_label="Control più Shift più V",
        toggle_view=True,
        expected_screen_keys=("travel_planner_window",),
        unavailable_reason_it="Nessun viaggio in corso al momento.",
    ),
    HudQuickTarget(
        key="diarchy",
        title_it="Diarchia",
        gesture_label="Control più Shift più Y",
        toggle_view=True,
        expected_screen_keys=("diarchy_window",),
        unavailable_reason_it="Nessuna diarchia o condivisione del potere attiva per questo sovrano.",
    ),
    HudQuickTarget(
        key="tax_jurisdiction",
        title_it="Gestione Esattorie",
        gesture_label="Control più Shift più E",
        toggle_view=True,
        expected_screen_keys=("window_manage_tax_slots",),
        unavailable_reason_it="Giurisdizioni fiscali non disponibili per questo governo o sovrano.",
    ),
    HudQuickTarget(
        key="ruler_objective",
        title_it="Obiettivo del Sovrano",
        gesture_label="Control più Shift più O",
        toggle_view=True,
        expected_screen_keys=("hud_ruler_objective",),
        unavailable_reason_it="Nessun Obiettivo del Sovrano disponibile in questo momento.",
    ),
)

HUD_QUICK_TARGETS_BY_KEY: dict[str, HudQuickTarget] = {t.key: t for t in HUD_QUICK_TARGETS}

_HUD_LAYERS: frozenset[str] = frozenset({"hud_layer", "bottom", "bottom_bottom"})


def get_hud_quick_target(key: str) -> HudQuickTarget | None:
    """Return the HudQuickTarget descriptor for key, if registered."""
    return HUD_QUICK_TARGETS_BY_KEY.get((key or "").strip())


def _is_hud_raw_container(c: RawContainer) -> bool:
    return (
        c.root_name in HUD_CONTAINER_ROOTS
        or c.root_name == "action_items"
        or (not c.root_name and c.layer_name in _HUD_LAYERS)
    )


def has_in_game_hud(
    raw_containers: tuple[RawContainer, ...] | list[RawContainer],
    hud_present_in_snap: bool = False,
) -> bool:
    """Return True when the active CK3 state exposes main in-game HUD containers."""
    if hud_present_in_snap:
        return True
    return any(_is_hud_raw_container(c) for c in raw_containers)


def _iter_hud_nodes(
    raw_containers: tuple[RawContainer, ...] | list[RawContainer],
) -> list[tuple[str, RawNode]]:
    out: list[tuple[str, RawNode]] = []
    for c in raw_containers:
        if not _is_hud_raw_container(c):
            continue
        for n in c.nodes:
            if n.interactive:
                out.append((c.root_name, n))
    return out


def _pick_raw_match(
    target_key: str,
    hud_nodes: list[tuple[str, RawNode]],
) -> tuple[RawNode | None, str]:
    target = HUD_QUICK_TARGETS_BY_KEY.get(target_key)
    if target is None:
        return None, ""

    if target_key == "lifestyle":
        for _, n in hud_nodes:
            if n.name == "lifestyle_button":
                return n, "Stile di Vita"
        for _, n in hud_nodes:
            if n.name == "education_button":
                return n, "Focus ed Educazione"
        return None, target.title_it

    if target_key == "house":
        for _, n in hud_nodes:
            if n.name == "house_button":
                return n, "Casata e Dinastia"
        for _, n in hud_nodes:
            if n.name == "tehocratic_lowborn_button":
                return n, "Decisione Dinastia Teocratica"
        for root_name, n in hud_nodes:
            lp = n.path.lower()
            if (root_name == "ingame_topbar" or "/ingame_topbar/" in lp) and "/renown/" in lp:
                return n, "Casata e Dinastia"
        return None, target.title_it

    if target_key == "faith":
        for _, n in hud_nodes:
            if n.name == "faith_button":
                return n, target.title_it
        for root_name, n in hud_nodes:
            lp = n.path.lower()
            if (root_name == "ingame_topbar" or "/ingame_topbar/" in lp) and "/piety/" in lp:
                return n, target.title_it
        return None, target.title_it

    if target_key == "culture":
        for _, n in hud_nodes:
            if n.name == "player_culture_button_tutorial_uses_this":
                return n, target.title_it
        return None, target.title_it

    if target_key == "inventory":
        for _, n in hud_nodes:
            if n.name in ("open_inventory_tutorial_uses_this", "open_inventory"):
                return n, target.title_it
        return None, target.title_it

    if target_key == "activities":
        for _, n in hud_nodes:
            if "/tab_activities/" in n.path.lower() or n.name == "tab_activities":
                return n, target.title_it
        return None, target.title_it

    if target_key == "primary_title":
        for _, n in hud_nodes:
            if n.kind == WidgetKind.BUTTON_GROUP and "/bottom_left_bar/cpdxguiwidget/cpdxguibuttongroup" in n.path.lower():
                return n, target.title_it
        for _, n in hud_nodes:
            if n.kind == WidgetKind.BUTTON_GROUP and "/bottom_left_bar/" in n.path.lower():
                return n, target.title_it
        return None, target.title_it

    if target_key == "royal_court":
        for _, n in hud_nodes:
            if n.name == "royal_court_button_tutorial_uses_this" or "/royal_court_button" in n.path.lower():
                return n, target.title_it
        return None, target.title_it

    if target_key == "lineage":
        for _, n in hud_nodes:
            if n.name == "legacy_button":
                return n, target.title_it
        return None, target.title_it

    if target_key == "music_player":
        for _, n in hud_nodes:
            if n.name == "toggle_music_player_button":
                return n, target.title_it
        return None, target.title_it

    if target_key == "travel":
        for _, n in hud_nodes:
            if n.name == "activity_travel_button":
                return n, target.title_it
        return None, target.title_it

    if target_key == "diarchy":
        for _, n in hud_nodes:
            if n.name == "open_diarchy_tutorial_uses_this":
                return n, target.title_it
        return None, target.title_it

    if target_key == "tax_jurisdiction":
        for _, n in hud_nodes:
            if "/tab_tax_jurisdiction/" in n.path.lower() or n.name == "tab_tax_jurisdiction":
                return n, target.title_it
        return None, target.title_it

    if target_key == "ruler_objective":
        for _, n in hud_nodes:
            if n.name == "ruler_objective_button":
                return n, target.title_it
        for root_name, n in hud_nodes:
            if (root_name == "hud_ruler_objective" or "/hud_ruler_objective/" in n.path.lower()) and n.name == "button_close":
                return n, target.title_it
        return None, target.title_it

    return None, target.title_it


def _pick_hud_screen_match(
    target_key: str,
    hud_screen: ScreenDialog,
) -> tuple[WidgetNode | None, str]:
    target = HUD_QUICK_TARGETS_BY_KEY.get(target_key)
    if target is None:
        return None, ""
    items = [w for w in hud_screen.all_items if w.interactive]

    if target_key == "lifestyle":
        for w in items:
            if w.name == "lifestyle_button":
                return w, "Stile di Vita"
        for w in items:
            if w.name == "education_button":
                return w, "Focus ed Educazione"
        return None, target.title_it

    if target_key == "house":
        for w in items:
            if w.name == "house_button":
                return w, "Casata e Dinastia"
        for w in items:
            if w.name == "tehocratic_lowborn_button":
                return w, "Decisione Dinastia Teocratica"
        for w in items:
            if "/renown/" in w.path.lower():
                return w, "Casata e Dinastia"
        return None, target.title_it

    if target_key == "faith":
        for w in items:
            if w.name == "faith_button" or "/piety/" in w.path.lower():
                return w, target.title_it
        return None, target.title_it

    if target_key == "culture":
        for w in items:
            if w.name == "player_culture_button_tutorial_uses_this":
                return w, target.title_it
        return None, target.title_it

    if target_key == "inventory":
        for w in items:
            if w.name in ("open_inventory_tutorial_uses_this", "open_inventory"):
                return w, target.title_it
        return None, target.title_it

    if target_key == "activities":
        for w in items:
            if "/tab_activities/" in w.path.lower() or w.name == "tab_activities":
                return w, target.title_it
        return None, target.title_it

    if target_key == "primary_title":
        for w in items:
            if w.kind == WidgetKind.BUTTON_GROUP and "/bottom_left_bar/" in w.path.lower():
                return w, target.title_it
        return None, target.title_it

    if target_key == "royal_court":
        for w in items:
            if w.name == "royal_court_button_tutorial_uses_this" or "/royal_court_button" in w.path.lower():
                return w, target.title_it
        return None, target.title_it

    if target_key == "lineage":
        for w in items:
            if w.name == "legacy_button":
                return w, target.title_it
        return None, target.title_it

    if target_key == "music_player":
        for w in items:
            if w.name == "toggle_music_player_button":
                return w, target.title_it
        return None, target.title_it

    if target_key == "travel":
        for w in items:
            if w.name == "activity_travel_button":
                return w, target.title_it
        return None, target.title_it

    if target_key == "diarchy":
        for w in items:
            if w.name == "open_diarchy_tutorial_uses_this":
                return w, target.title_it
        return None, target.title_it

    if target_key == "tax_jurisdiction":
        for w in items:
            if "/tab_tax_jurisdiction/" in w.path.lower() or w.name == "tab_tax_jurisdiction":
                return w, target.title_it
        return None, target.title_it

    if target_key == "ruler_objective":
        for w in items:
            if w.name == "ruler_objective_button":
                return w, target.title_it
        for w in items:
            if w.name == "button_close" and "/hud_ruler_objective/" in w.path.lower():
                return w, target.title_it
        return None, target.title_it

    return None, target.title_it


def find_hud_quick_node(
    target_key: str,
    raw_containers: tuple[RawContainer, ...] | list[RawContainer],
    hud_screen: ScreenDialog | None = None,
) -> tuple[WidgetNode | None, str]:
    """Locate the HUD button matching target_key without requiring Alt+O HUD mode."""
    target = HUD_QUICK_TARGETS_BY_KEY.get(target_key)
    if target is None:
        return None, ""
    hud_nodes = _iter_hud_nodes(raw_containers)
    raw_hit, resolved_title = _pick_raw_match(target_key, hud_nodes)
    if raw_hit is not None:
        zone_hint = "alerts_and_wars" if target_key in ("travel", "diarchy") else "hud_quick"
        widget = node_to_widget(raw_hit, zone_hint, label_override=resolved_title if not raw_hit.label.strip() else "")
        return widget, resolved_title or target.title_it
    if hud_screen is not None:
        w_hit, w_title = _pick_hud_screen_match(target_key, hud_screen)
        if w_hit is not None:
            return w_hit, w_title or target.title_it
    return None, target.title_it


def find_extra_buttons_expander(
    raw_containers: tuple[RawContainer, ...] | list[RawContainer],
    hud_screen: ScreenDialog | None = None,
) -> WidgetNode | None:
    """Locate the '...' extra HUD buttons toggle (button_hud_extra_buttons)."""
    for _, n in _iter_hud_nodes(raw_containers):
        if n.name == "button_hud_extra_buttons":
            return node_to_widget(n, "resources_and_time", label_override="Altri pulsanti HUD")
    if hud_screen is not None:
        for w in hud_screen.all_items:
            if w.interactive and w.name == "button_hud_extra_buttons":
                return w
    return None
