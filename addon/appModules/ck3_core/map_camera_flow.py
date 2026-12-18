# -*- coding: UTF-8 -*-
"""Map Explorer, Atlas Explorer and camera province pan helpers delegated by AccessibilityController."""

from __future__ import annotations

from dataclasses import replace
import math
import re
from typing import Any

from .atlas_explorer import AtlasExplorerModel
from .models import PendingActivation, ProviderStatus, ScreenDialog, UISnapshot
from .tactical_map import (
    format_camera_province_announcement,
    short_province_target_name,
)

__all__ = (
    "announce_camera_province",
    "camera_matches_screen_target",
    "dispatch_map_explorer",
    "execute_atlas_choice",
    "find_center_occluding_dialog",
    "get_atlas_explorer_context",
    "resolve_camera_pan_pending",
    "sync_atlas_cursor_from_snap",
    "sync_atlas_from_game",
    "toggle_map_explorer",
)


def camera_matches_screen_target(prov_name: str, prov_key: str, haystack: str) -> bool:
    """Return True when the current camera province matches the opened screen's target text."""
    hay_low = " ".join((haystack or "").lower().split())
    if not hay_low:
        return False
    seen: set[str] = set()
    for raw_cand in (prov_name, prov_key):
        tok = " ".join((raw_cand or "").lower().strip().split())
        if len(tok) < 3 or tok in seen:
            continue
        seen.add(tok)
        if re.search(rf"(?<!\w){re.escape(tok)}(?!\w)", hay_low):
            return True
    return False


def resolve_camera_pan_pending(ctrl: Any, pend: PendingActivation, now: int) -> bool:
    """Verify live camera motion and final target province after a camera-centering click."""
    if ctrl._world_reader is None:
        ctrl._pending = None
        return True
    is_moving_fn = getattr(ctrl._world_reader, "is_camera_moving", None)
    read_cam_fn = getattr(ctrl._world_reader, "read_camera_province", None)
    cam_moving = False
    if callable(is_moving_fn):
        try:
            cam_moving = bool(is_moving_fn())
        except Exception:
            cam_moving = False
    if cam_moving and not pend.camera_saw_motion:
        pend = replace(pend, camera_saw_motion=True)
        ctrl._pending = pend
    elapsed = now - pend.created_ms
    if cam_moving and elapsed < pend.timeout_ms:
        return False
    if not cam_moving and now < pend.min_confirm_ms and elapsed < pend.timeout_ms:
        return False

    after_cam = None
    if callable(read_cam_fn):
        try:
            after_cam = read_cam_fn()
        except Exception:
            after_cam = None

    moved_by_motion = pend.camera_saw_motion or bool(getattr(after_cam, "is_camera_moving", False))
    moved_by_prov = bool(
        after_cam is not None
        and after_cam.in_game
        and after_cam.province_id > 0
        and pend.before_province_id > 0
        and after_cam.province_id != pend.before_province_id
    )
    moved_by_delta = False
    if after_cam is not None and after_cam.in_game and pend.before_cam_pos is not None:
        bx, bz, bzoom = pend.before_cam_pos
        moved_by_delta = (
            math.hypot(after_cam.cam_x - bx, after_cam.cam_z - bz) > 1.5
            or abs(after_cam.zoom_dist - bzoom) > 1.5
        )
    moved = moved_by_motion or moved_by_prov or moved_by_delta
    if not moved and elapsed < min(pend.timeout_ms, 850):
        return False

    ctrl._pending = None
    cmd_id = getattr(pend, "command_id", 0)
    if moved:
        prov_name = (
            short_province_target_name(after_cam, ctrl._map_atlas)
            if (after_cam is not None and after_cam.in_game)
            else ""
        )
        msg = f"Visuale centrata su {prov_name}" if prov_name else "Visuale centrata sulla mappa"
        ctrl._diagnostics.record_event("c06_ok", f"camera_pan: {msg}")
        ctrl._diagnostics.update_command_outcome(cmd_id, outcome="verificato_ok", detail=msg)
        ctrl._speech.play_activate()
        ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
        return True
    if after_cam is None or not after_cam.in_game:
        ctrl._diagnostics.record_event("c06_timeout", f"camera_pan: {pend.widget_label}")
        ctrl._diagnostics.update_command_outcome(
            cmd_id,
            outcome="indeterminato",
            detail="stato camera non leggibile",
        )
        ctrl._speech.speak_queue("Comando di centratura inviato.", allow_duplicate=True)
        return True
    prov_name = short_province_target_name(after_cam, ctrl._map_atlas)
    prov_key = str(getattr(after_cam, "province_key", "") or "").replace("_", " ").strip()
    src_scr = ctrl._last_snapshot.find_screen(pend.screen_key) if ctrl._last_snapshot is not None else None
    haystack = " ".join(
        part
        for part in (
            pend.before_label,
            pend.before_summary,
            src_scr.title if src_scr is not None else "",
            src_scr.summary_text if src_scr is not None else "",
            pend.widget_label,
        )
        if part
    )
    if camera_matches_screen_target(prov_name, prov_key, haystack):
        target_lbl = prov_name or prov_key
        msg_ok = f"Visuale già centrata su {target_lbl}"
        ctrl._diagnostics.record_event("c06_ok", f"camera_pan_already_centered: {target_lbl}")
        ctrl._diagnostics.update_command_outcome(
            cmd_id,
            outcome="verificato_ok",
            detail=f"visuale già centrata su {target_lbl}",
        )
        ctrl._speech.play_activate()
        ctrl._speech.speak_interrupt(msg_ok, allow_duplicate=True)
        return True
    ctrl._diagnostics.record_event("c06_timeout", f"camera_pan_no_move: {pend.widget_label}")
    ctrl._diagnostics.update_command_outcome(
        cmd_id,
        outcome="verificato_fallito",
        detail="coordinate camera invariate",
    )
    ctrl._speech.play_error()
    ctrl._speech.speak_interrupt("La visuale non si è spostata.", allow_duplicate=True)
    return True


def sync_atlas_cursor_from_snap(ctrl: Any, snap: UISnapshot | None) -> str:
    if ctrl._map_atlas is None or not ctrl._map_atlas.is_available():
        return ""
    synced: str | None = None
    if snap is not None:
        scr = ctrl._select_active_screen(snap)
        if scr is not None:
            synced = ctrl._map_atlas.sync_from_text(scr.summary_text) or ctrl._map_atlas.sync_from_text(scr.title)
    if not synced and ctrl._last_hud_summary:
        synced = ctrl._map_atlas.sync_from_text(ctrl._last_hud_summary)
    if not synced or not ctrl._map_atlas.get_title(ctrl._map_cursor_id):
        ctrl._map_cursor_id = synced or ctrl._map_atlas.default_title() or ""
    elif synced:
        ctrl._map_cursor_id = synced
    return ctrl._map_cursor_id


def toggle_map_explorer(ctrl: Any, snap: UISnapshot | None) -> bool:
    if not ctrl._map_explorer_active:
        if ctrl._reject_if_editing_mode() or ctrl._reject_if_blocking_modal(snap):
            return True
    if ctrl._map_atlas is None or not ctrl._map_atlas.is_available():
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Atlante geografico non disponibile.", allow_duplicate=True)
        return True

    ctrl._map_explorer_active = not ctrl._map_explorer_active
    ctrl._map_list_ids = []
    ctrl._map_list_idx = 0
    if not ctrl._map_explorer_active:
        ctrl._safe_park_cursor(force=False)
        ctrl._speech.speak_interrupt("Esploratore mappa chiuso.", allow_duplicate=True)
        return True
    ctrl._tactical_war_mode = False
    ctrl._tactical_cache = None
    ctrl._map_radar_mode = False
    ctrl._sync_map_pins_mode()
    ctrl._radar_extra_pins = ()
    ctrl._feed_mode = False
    ctrl._feed_tactical_world = None
    ctrl._hud_mode = False

    ctrl._sync_atlas_cursor_from_snap(snap)

    if not ctrl._map_cursor_id:
        ctrl._map_explorer_active = False
        ctrl._speech.speak_interrupt("Nessun territorio caricabile nell'atlante.", allow_duplicate=True)
        return True

    ctrl._speech.play_open()
    ctrl._speech.speak_interrupt(
        f"Esploratore mappa, {ctrl._map_atlas.format_title(ctrl._map_cursor_id)}",
        allow_duplicate=True,
    )
    return True


def dispatch_map_explorer(ctrl: Any, action: str) -> bool:
    atlas = ctrl._map_atlas
    if atlas is None or not ctrl._map_cursor_id:
        ctrl._map_explorer_active = False
        return False

    cardinal_map = {"prev_item": "N", "next_item": "S", "left_item": "W", "right_item": "E"}
    if action in cardinal_map:
        step = atlas.step_cardinal(ctrl._map_cursor_id, cardinal_map[action])
        if step is None:
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt("Nessun territorio in questa direzione.", allow_duplicate=True)
            return True
        nxt_id, rel_dir, dist = step
        ctrl._map_cursor_id = nxt_id
        ctrl._map_list_ids = []
        ctrl._speech.play_move()
        ctrl._speech.speak_interrupt(atlas.format_title(nxt_id, rel_dir, dist), allow_duplicate=True)
        return True

    if action == "page_up":
        parent = atlas.parent_of(ctrl._map_cursor_id)
        if not parent:
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt("Livello massimo raggiunto, nessun titolo superiore.", allow_duplicate=True)
            return True
        ctrl._map_cursor_id = parent
        ctrl._map_list_ids = []
        ctrl._speech.play_move()
        ctrl._speech.speak_interrupt(atlas.format_title(parent), allow_duplicate=True)
        return True

    if action == "page_down":
        children = atlas.children_of(ctrl._map_cursor_id)
        if not children:
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt("Nessuna suddivisione inferiore, livello contea.", allow_duplicate=True)
            return True
        parent_info = atlas.get_title(ctrl._map_cursor_id) or {}
        ctrl._map_list_ids = children
        ctrl._map_list_idx = 0
        ctrl._map_list_label = f"Suddivisione di {parent_info.get('n', ctrl._map_cursor_id)}"
        ctrl._map_cursor_id = children[0]
        ctrl._speech.play_move()
        ctrl._speech.speak_interrupt(
            f"{ctrl._map_list_label}, 1 di {len(children)}: {atlas.format_title(children[0])}",
            allow_duplicate=True,
        )
        return True

    if action in ("next_zone", "prev_zone"):
        if not ctrl._map_list_ids:
            nbrs = atlas.neighbors_of(ctrl._map_cursor_id, limit=8)
            ctrl._map_list_ids = [tid for tid, _, _ in nbrs]
            ctrl._map_list_idx = -1
            ctrl._map_list_label = "Confinante"
        if not ctrl._map_list_ids:
            ctrl._speech.play_error()
            return True
        step_dir = 1 if action == "next_zone" else -1
        if ctrl._map_list_idx < 0:
            ctrl._map_list_idx = 0 if step_dir > 0 else len(ctrl._map_list_ids) - 1
        else:
            ctrl._map_list_idx = (ctrl._map_list_idx + step_dir) % len(ctrl._map_list_ids)
        chosen = ctrl._map_list_ids[ctrl._map_list_idx]
        src_info = atlas.get_title(ctrl._map_cursor_id)
        dst_info = atlas.get_title(chosen)
        ctrl._map_cursor_id = chosen
        ctrl._speech.play_move()
        if src_info and dst_info and ctrl._map_list_label == "Confinante":
            from .map_atlas import compass_direction_it

            dx = float(dst_info["x"]) - float(src_info["x"])
            dy = float(dst_info["y"]) - float(src_info["y"])
            msg = atlas.format_title(chosen, compass_direction_it(dx, dy), math.hypot(dx, dy))
        else:
            msg = atlas.format_title(chosen)
        ctrl._speech.speak_interrupt(
            f"{ctrl._map_list_label} {ctrl._map_list_idx + 1} di {len(ctrl._map_list_ids)}: {msg}",
            allow_duplicate=True,
        )
        return True

    if action == "read_current":
        ctrl._speech.speak_interrupt(atlas.format_title(ctrl._map_cursor_id), allow_duplicate=True)
        return True

    if action == "read_details":
        nbrs = atlas.neighbors_of(ctrl._map_cursor_id, limit=4)
        if not nbrs:
            ctrl._speech.speak_interrupt("Nessun confinante registrato.", allow_duplicate=True)
            return True
        parts = []
        for tid, dstr, dist in nbrs:
            info = atlas.get_title(tid) or {}
            parts.append(f"{info.get('n', tid)} {dstr} ({int(round(dist))})")
        ctrl._speech.speak_interrupt("Confinanti: " + ", ".join(parts), allow_duplicate=True)
        return True

    if action == "activate":
        info = atlas.get_title(ctrl._map_cursor_id) or {}
        q = str(info.get("n") or ctrl._map_cursor_id)
        ctrl._map_explorer_active = False
        ctrl._speech.play_activate()
        ctrl._speech.speak_interrupt(f"Apro Trova Titolo per {q}", allow_duplicate=True)
        ctrl._executor.open_find_title(q)
        return True

    if action == "back":
        ctrl._map_explorer_active = False
        ctrl._speech.speak_interrupt("Esploratore mappa chiuso.", allow_duplicate=True)
        return True

    return False


def find_center_occluding_dialog(snap: UISnapshot) -> ScreenDialog | None:
    if snap.viewport_w <= 0 or snap.viewport_h <= 0:
        return None
    cx = float(snap.viewport_w) * 0.5
    cy = float(snap.viewport_h) * 0.5
    for scr in snap.screens:
        if scr.screen_key in ("lobbyview", "hud_panel", "load_screen"):
            continue
        rect = scr.window_rect
        if rect is None:
            continue
        l, t, r, b = rect
        if l <= cx <= r and t <= cy <= b:
            return scr
    return None


def announce_camera_province(ctrl: Any) -> bool:
    if ctrl._world_reader is None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Lettore mappa live non disponibile.", allow_duplicate=True)
        return True
    state = ctrl._world_reader.read_camera_province()
    if state.in_game and state.province_id > 0:
        tac_fn = getattr(ctrl._world_reader, "read_tactical_world", None)
        if callable(tac_fn):
            try:
                tw = tac_fn(max_armies=128)
                if tw is not None and getattr(tw, "in_game", False):
                    here_armies = [a for a in tw.armies if a.province_id == state.province_id]
                    here_combats = [c for c in tw.combats if c.province_id == state.province_id]
                    arm_txt = ""
                    if here_armies:
                        own_n = sum(1 for a in here_armies if a.is_player)
                        tot_men = sum(a.soldiers for a in here_armies)
                        if own_n == len(here_armies):
                            arm_txt = f"{own_n} tue armate presenti ({tot_men} soldati)"
                        elif own_n > 0:
                            arm_txt = f"{len(here_armies)} armate presenti ({own_n} tue, {tot_men} soldati totali)"
                        else:
                            arm_txt = f"{len(here_armies)} armate presenti ({tot_men} soldati)"
                    bat_txt = ""
                    if here_combats:
                        c0 = here_combats[0]
                        bat_txt = f"battaglia in corso: {c0.attacker_men} contro {c0.defender_men} soldati"
                    if arm_txt or bat_txt:
                        state = replace(state, local_armies_summary=arm_txt, local_battle_summary=bat_txt)
            except Exception:
                pass
    msg = format_camera_province_announcement(state, ctrl._map_atlas)
    if state.in_game:
        ctrl._speech.play_move()
    else:
        ctrl._speech.play_error()
    ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
    return True


def get_atlas_explorer_context(ctrl: Any) -> tuple[AtlasExplorerModel, str] | None:
    """Build AtlasExplorerModel and resolve synced starting title_id for the wx Tree dialog."""
    if not ctrl._enabled:
        ctrl._speech.speak_interrupt("Accessibilità CK3 sospesa. Premi NVDA più Shift più E per riattivarla.", allow_duplicate=True)
        return None
    if ctrl._help_session.is_open:
        ctrl.announce_help_overlay_active()
        return None
    if ctrl._reject_if_editing_mode():
        return None
    if ctrl._map_atlas is None or not ctrl._map_atlas.is_available():
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Atlante geografico non disponibile.", allow_duplicate=True)
        return None
    snap = ctrl._last_snapshot
    if snap is None or snap.status != ProviderStatus.READY:
        live_snap = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
        if live_snap.status == ProviderStatus.READY:
            snap = live_snap
            ctrl._last_snapshot = live_snap
    cur_id = ctrl._sync_atlas_cursor_from_snap(snap)
    ctrl._diagnostics.record_event("atlas_tree_open", f"Apertura Esploratore Atlante su {cur_id}")
    if ctrl._atlas_explorer_model is None:
        ctrl._atlas_explorer_model = AtlasExplorerModel(ctrl._map_atlas)
    return ctrl._atlas_explorer_model, cur_id


def sync_atlas_from_game(ctrl: Any) -> str:
    """Refresh snapshot and return synced title_id from active CK3 screen or HUD."""
    if ctrl._map_atlas is None or not ctrl._map_atlas.is_available():
        return ""
    snap = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
    if snap.status == ProviderStatus.READY:
        ctrl._last_snapshot = snap
    else:
        snap = ctrl._last_snapshot
    return ctrl._sync_atlas_cursor_from_snap(snap)


def execute_atlas_choice(ctrl: Any, title_id: str, mode: str = "center_in_game") -> bool:
    """Apply chosen Atlas title (center_in_game via Find Title or set_atlas_cursor)."""
    if not ctrl._enabled or ctrl._map_atlas is None:
        return False
    info = ctrl._map_atlas.get_title(title_id)
    if not info:
        ctrl._speech.play_error()
        return False
    ctrl._map_cursor_id = title_id
    name = str(info.get("n") or title_id)
    ctrl._diagnostics.record_event("atlas_tree_exec", f"{mode}: {title_id} ({name})")
    if mode == "set_atlas_cursor":
        ctrl._speech.play_activate()
        ctrl._speech.speak_interrupt(
            f"Posizione Atlante impostata su: {ctrl._map_atlas.format_title(title_id)}",
            allow_duplicate=True,
        )
        return True
    ctrl._speech.play_activate()
    ctrl._speech.speak_interrupt(f"Ricerca su mappa: {name}", allow_duplicate=True)
    return bool(ctrl._executor.open_find_title(name))
