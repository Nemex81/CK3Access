# -*- coding: UTF-8 -*-
"""Slider, stepper and list scroll/autoscroll helpers delegated by AccessibilityController."""

from __future__ import annotations

from dataclasses import replace
import math
from typing import Any, Callable

from .models import (
    PendingActivation,
    ProviderStatus,
    ScreenDialog,
    ScreenZone,
    ScrollAreaState,
    UISnapshot,
    WidgetNode,
    is_widget_clickable_in_clip,
)
from .speech_pipeline import format_slider_boundary_text

__all__ = (
    "adjust_slider_item",
    "adjust_stepper_item",
    "auto_scroll_then_activate",
    "auto_scroll_then_run",
    "clear_slider_pending",
    "compute_autoscroll_request",
    "compute_page_scroll_steps",
    "find_matching_widget",
    "find_next_visible_after_scroll",
    "handle_edge_scroll_move",
    "item_scroll_identity",
    "manual_scroll_list",
    "scroll_for_item_navigation",
    "scroll_with_executor",
)


def item_scroll_identity(item: WidgetNode) -> tuple[str, ...]:
    """Return a pointer-independent identity key resilient to Jomini widget recycling."""
    if item.character_id > 0:
        return ("char", str(item.character_id), item.zone_key, item.kind.value)
    if item.group_key:
        return ("group", item.group_key, item.zone_key, item.kind.value)
    norm_lbl = " ".join((item.label or "").strip().lower().split())
    return ("lbl", item.zone_key, (item.name or "").strip().lower(), norm_lbl)


def find_matching_widget(
    scr: ScreenDialog,
    ref: WidgetNode,
    *,
    preferred_zone_key: str = "",
) -> tuple[int, int, WidgetNode] | None:
    """Locate (zone_idx, item_idx, widget) matching ref by widget_id, character_id, group_key or label."""
    pref = preferred_zone_key or ref.zone_key

    def _ordered_zones() -> list[tuple[int, ScreenZone]]:
        if not pref:
            return list(enumerate(scr.zones))
        first = [(zi, z) for zi, z in enumerate(scr.zones) if z.key == pref]
        rest = [(zi, z) for zi, z in enumerate(scr.zones) if z.key != pref]
        return first + rest

    ordered = _ordered_zones()
    # Pass 1: exact widget_id
    for zi, z in ordered:
        for ii, w in enumerate(z.items):
            if w.widget_id == ref.widget_id:
                return zi, ii, w
    # Pass 2: character_id (preferred zone first, matching kind/name if possible)
    if ref.character_id > 0:
        fallback_char: tuple[int, int, WidgetNode] | None = None
        for zi, z in ordered:
            for ii, w in enumerate(z.items):
                if w.character_id == ref.character_id:
                    if w.kind == ref.kind and w.name == ref.name:
                        return zi, ii, w
                    if fallback_char is None:
                        fallback_char = (zi, ii, w)
        if fallback_char is not None:
            return fallback_char
    # Pass 3: stable group_key
    if ref.group_key:
        fallback_grp: tuple[int, int, WidgetNode] | None = None
        for zi, z in ordered:
            for ii, w in enumerate(z.items):
                if w.group_key == ref.group_key:
                    if w.kind == ref.kind and w.name == ref.name:
                        return zi, ii, w
                    if fallback_grp is None:
                        fallback_grp = (zi, ii, w)
        if fallback_grp is not None:
            return fallback_grp
    # Pass 4: normalized (zone_key, name, label) identity
    ref_name = (ref.name or "").strip().lower()
    ref_lbl = " ".join((ref.label or "").strip().lower().split())
    if ref_lbl or ref_name:
        for zi, z in ordered:
            for ii, w in enumerate(z.items):
                w_name = (w.name or "").strip().lower()
                w_lbl = " ".join((w.label or "").strip().lower().split())
                if w_name == ref_name and w_lbl == ref_lbl:
                    return zi, ii, w
    return None


def compute_page_scroll_steps(
    sa: ScrollAreaState | None,
    *,
    edge_dir: int,
    scale: float = 1.0,
    page_fraction: float = 0.72,
) -> int:
    """Compute wheel notches proportional to visible viewport height (negative scrolls down)."""
    sign = -1 if edge_dir > 0 else 1
    if sa is not None and sa.has_v_scroll and sa.v_wheelstep > 0.01 and sa.clip_bottom > sa.clip_top + 10.0:
        eff_scale = max(float(scale or 1.0), 0.25)
        vp_logical_h = (sa.clip_bottom - sa.clip_top) / eff_scale
        notches = max(3, min(16, int(round((vp_logical_h * page_fraction) / sa.v_wheelstep))))
        return sign * notches
    return sign * 3


def find_next_visible_after_scroll(
    before_ids: list[tuple[str, ...]],
    after_items: tuple[WidgetNode, ...],
    anchor_id: tuple[str, ...],
    *,
    edge_dir: int,
    vp_w: int = 0,
    vp_h: int = 0,
) -> int | None:
    """Find the first newly revealed item index after scrolling, resilient to recycling and homonyms."""
    if not after_items:
        return None
    after_ids = [item_scroll_identity(w) for w in after_items]
    before_counts: dict[tuple[str, ...], int] = {}
    for bid in before_ids:
        before_counts[bid] = before_counts.get(bid, 0) + 1

    # Occurrence index of each item in after_ids (1-based) to disambiguate homonyms
    seen_after: dict[tuple[str, ...], int] = {}
    is_new_flags: list[bool] = []
    for aid in after_ids:
        occ = seen_after.get(aid, 0) + 1
        seen_after[aid] = occ
        is_new_flags.append(occ > before_counts.get(aid, 0))

    has_vp = vp_w > 0 and vp_h > 0
    if edge_dir > 0:
        # Prefer the item immediately after the last occurrence of anchor_id
        anchor_positions = [idx for idx, aid in enumerate(after_ids) if aid == anchor_id]
        if anchor_positions:
            last_a = anchor_positions[-1]
            if last_a + 1 < len(after_items):
                cand = last_a + 1
                if is_new_flags[cand] or after_ids[cand] != anchor_id:
                    return cand
        # Otherwise pick first genuinely new item (preferring clickable inside clip)
        new_indices = [idx for idx, flag in enumerate(is_new_flags) if flag]
        if not new_indices:
            return None
        if has_vp:
            for idx in new_indices:
                if is_widget_clickable_in_clip(after_items[idx], vp_w, vp_h):
                    return idx
        return new_indices[0]

    # Scrolling up (edge_dir < 0)
    anchor_positions = [idx for idx, aid in enumerate(after_ids) if aid == anchor_id]
    if anchor_positions:
        first_a = anchor_positions[0]
        if first_a - 1 >= 0:
            cand = first_a - 1
            if is_new_flags[cand] or after_ids[cand] != anchor_id:
                return cand
    new_indices = [idx for idx, flag in enumerate(is_new_flags) if flag]
    if not new_indices:
        return None
    if has_vp:
        for idx in reversed(new_indices):
            if is_widget_clickable_in_clip(after_items[idx], vp_w, vp_h):
                return idx
    return new_indices[-1]


def handle_edge_scroll_move(
    ctrl: Any,
    scr: ScreenDialog,
    zone: ScreenZone,
    z_idx: int,
    i_idx: int,
    edge_dir: int,
    *,
    clamp: bool = False,
) -> bool:
    """Scroll a scrollable zone at its edge, re-read snapshot, and anchor cursor on the first new item."""
    del i_idx, clamp
    anchor = zone.items[-1] if edge_dir > 0 else zone.items[0]
    sa = anchor.scroll_area
    if sa is not None:
        can_scroll = (
            sa.has_v_scroll
            and sa.v_wheelstep > 0.01
            and (
                (edge_dir > 0 and sa.v_value < sa.v_max - 1.0)
                or (edge_dir < 0 and sa.v_value > sa.v_min + 1.0)
            )
        )
        edge_token: tuple[Any, ...] = (scr.screen_key, z_idx, edge_dir, round(sa.v_value, 1))
    else:
        can_scroll = True
        edge_token = (scr.screen_key, z_idx, edge_dir)

    if not can_scroll or ctrl._scroll_edge_armed == edge_token:
        return False

    snap = ctrl._last_snapshot
    scale = float(snap.scale) if snap is not None else 1.0
    steps = compute_page_scroll_steps(sa, edge_dir=edge_dir, scale=scale)
    before_ids = [item_scroll_identity(w) for w in zone.items]
    anchor_id = item_scroll_identity(anchor)
    before_v_val = sa.v_value if sa is not None else None
    scr_key = scr.screen_key
    z_key = zone.key

    ctrl._scroll_seq += 1
    my_seq = ctrl._scroll_seq
    ctrl._scroll_edge_armed = edge_token
    done_state = {"called": False, "spoke": False}

    def _after_edge_scroll() -> None:
        done_state["called"] = True
        if not ctrl._enabled or my_seq != ctrl._scroll_seq:
            return
        fresh = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
        if fresh.status != ProviderStatus.READY:
            return
        ctrl._last_snapshot = fresh
        cur_scr = fresh.find_screen(scr_key) or ctrl._select_active_screen(fresh)
        if cur_scr is None:
            return
        cur_z_idx = next((zi for zi, z in enumerate(cur_scr.zones) if z.key == z_key), None)
        if cur_z_idx is None:
            cur_z_idx = z_idx if 0 <= z_idx < len(cur_scr.zones) else None
        if cur_z_idx is None or not cur_scr.zones[cur_z_idx].items:
            return
        cur_zone = cur_scr.zones[cur_z_idx]
        new_idx = find_next_visible_after_scroll(
            before_ids,
            cur_zone.items,
            anchor_id,
            edge_dir=edge_dir,
            vp_w=fresh.viewport_w,
            vp_h=fresh.viewport_h,
        )
        if new_idx is not None:
            ctrl._scroll_edge_armed = None
            ctrl._set_cursor(cur_scr.screen_key, cur_z_idx, new_idx)
            ctrl._speech.play_move()
            new_it = cur_zone.items[new_idx]
            _record_diag(ctrl, "edge_scroll", f"{scr_key}/{z_key} steps={steps} agganciato={new_it.label}")
            ctrl._speak_item_or_defer(fresh, cur_scr, cur_zone, new_it, index=new_idx)
            done_state["spoke"] = True
            return
        after_anchor = cur_zone.items[-1] if edge_dir > 0 else cur_zone.items[0]
        after_sa = after_anchor.scroll_area
        if before_v_val is not None and after_sa is not None and abs(after_sa.v_value - before_v_val) > 0.5:
            at_end = (
                (edge_dir > 0 and after_sa.v_value >= after_sa.v_max - 1.0)
                or (edge_dir < 0 and after_sa.v_value <= after_sa.v_min + 1.0)
            )
            if at_end:
                end_msg = "Fine elenco" if edge_dir > 0 else "Inizio elenco"
                _record_diag(ctrl, "edge_scroll", f"{scr_key}/{z_key} steps={steps} {end_msg}")
                ctrl._speech.play_boundary()
                ctrl._speech.speak_interrupt(end_msg, allow_duplicate=True)
                ctrl._scroll_edge_armed = (cur_scr.screen_key, cur_z_idx, edge_dir, round(after_sa.v_value, 1))
                done_state["spoke"] = True
                return
        # Unchanged snapshot/scroll value: keep edge_token armed so a second press unlocks wrap-around or clamp
        _record_diag(ctrl, "edge_scroll", f"{scr_key}/{z_key} steps={steps} invariato")
        ctrl._scroll_edge_armed = edge_token

    ok_edge = bool(ctrl._scroll_with_executor(anchor, steps, horizontal=False, on_done=_after_edge_scroll))
    if not ok_edge:
        ctrl._scroll_edge_armed = None
        return False
    ctrl._auto_hover_seq += 1
    if not done_state["spoke"]:
        ctrl._speech.play_boundary()
        ctrl._speech.speak_interrupt("Scorrimento elenco", allow_duplicate=True)
    return True


def _record_diag(ctrl: Any, kind: str, detail: str) -> None:
    diag = getattr(ctrl, "_diagnostics", None)
    rec = getattr(diag, "record_event", None)
    if callable(rec):
        rec(kind, detail)


def adjust_slider_item(
    ctrl: Any,
    scr: ScreenDialog,
    item: WidgetNode,
    delta_ratio: float,
    *,
    allow_autoscroll: bool = True,
) -> bool:
    if not item.enabled:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(f"Non disponibile, {item.label}", allow_duplicate=True)
        return True
    if item.progress_val is not None and item.progress_max > item.progress_min:
        if delta_ratio < 0 and item.progress_val <= item.progress_min + 0.01:
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt(
                f"{item.label}, {format_slider_boundary_text(item, is_min=True)}",
                allow_duplicate=True,
            )
            return True
        if delta_ratio > 0 and item.progress_val >= item.progress_max - 0.01:
            ctrl._speech.play_boundary()
            ctrl._speech.speak_interrupt(
                f"{item.label}, {format_slider_boundary_text(item, is_min=False)}",
                allow_duplicate=True,
            )
            return True
    snap = ctrl._last_snapshot
    if (
        snap is not None
        and allow_autoscroll
        and item.scroll_area is not None
        and not is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h)
    ):
        return ctrl._auto_scroll_then_run(
            snap,
            scr,
            item,
            on_ready=lambda _fresh, cur_scr, upd: ctrl._adjust_slider_item(
                cur_scr, upd, delta_ratio, allow_autoscroll=False
            ),
        )
    before_sig = snap.scoped_signature(scr.screen_key) if snap is not None else ""
    adj_fn = getattr(ctrl._executor, "adjust_slider", None)
    if callable(adj_fn):
        ok = bool(adj_fn(item, delta_ratio))
    else:
        steps = 2 if delta_ratio > 0 else -2
        ok = bool(ctrl._executor.scroll_widget(item, delta_steps=steps))
    if not ok:
        ctrl._speech.play_error()
        return True
    now = int(ctrl._clock_ms())
    ctrl._pending = PendingActivation(
        action_type="slider",
        widget_id=item.widget_id,
        widget_label=item.label,
        screen_key=scr.screen_key,
        before_sig=before_sig,
        created_ms=now,
        min_confirm_ms=now + 60,
        timeout_ms=900,
        before_summary="",
    )
    ctrl._speech.play_activate()
    return True


def adjust_stepper_item(
    ctrl: Any,
    scr: ScreenDialog,
    item: WidgetNode,
    *,
    direction: int = 1,
    allow_autoscroll: bool = True,
) -> bool:
    target_pt = item.prev_point if direction < 0 else item.next_point
    if target_pt is None or not item.enabled:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(f"Non disponibile, {item.label}", allow_duplicate=True)
        return True
    snap = ctrl._last_snapshot
    target_node = replace(item, client_point=target_pt)
    if snap is not None and not is_widget_clickable_in_clip(target_node, snap.viewport_w, snap.viewport_h):
        if allow_autoscroll and item.scroll_area is not None:
            return ctrl._auto_scroll_then_run(
                snap,
                scr,
                item,
                on_ready=lambda _fresh, cur_scr, upd: ctrl._adjust_stepper_item(
                    cur_scr, upd, direction=direction, allow_autoscroll=False
                ),
                target_node=target_node,
            )
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            f"{item.label} è fuori dall'area visibile. Premi Alt più Freccia Giù per scorrere.",
            allow_duplicate=True,
        )
        return True
    before_sig = snap.scoped_signature(scr.screen_key) if snap is not None else ""
    click_pt_fn = getattr(ctrl._executor, "click_point", None)
    if callable(click_pt_fn):
        ok = bool(click_pt_fn(target_pt, right_click=False))
    else:
        ok = bool(ctrl._executor.click_widget(target_node, right_click=False))
    if not ok:
        ctrl._speech.play_error()
        return True
    now = int(ctrl._clock_ms())
    ctrl._pending = PendingActivation(
        action_type="stepper",
        widget_id=item.widget_id,
        widget_label=item.label,
        screen_key=scr.screen_key,
        before_sig=before_sig,
        created_ms=now,
        min_confirm_ms=now + 60,
        timeout_ms=1000,
        before_summary=scr.summary_text,
    )
    ctrl._speech.play_activate()
    return True


def clear_slider_pending(ctrl: Any) -> None:
    if ctrl._pending is not None and ctrl._pending.action_type == "slider":
        ctrl._pending = None


def scroll_with_executor(
    ctrl: Any,
    widget: WidgetNode,
    delta_steps: int,
    *,
    horizontal: bool = False,
    on_done: Callable[[], None] | None = None,
) -> bool:
    async_fn = getattr(ctrl._executor, "scroll_widget_async", None)
    if callable(async_fn):
        return bool(async_fn(widget, delta_steps, horizontal=horizontal, on_done=on_done))
    ok = bool(ctrl._executor.scroll_widget(widget, delta_steps))
    if ok and on_done is not None:
        on_done()
    return ok


def compute_autoscroll_request(item: WidgetNode, snap: UISnapshot | None) -> tuple[int, bool] | None:
    if snap is None or item.scroll_area is None or item.client_point is None:
        return None
    sa = item.scroll_area
    pt = item.client_point
    scale = max(float(snap.scale or 1.0), 0.25)
    if (pt.y < sa.clip_top + 2.0 or pt.y > sa.clip_bottom - 2.0) and sa.has_v_scroll and sa.v_wheelstep > 0.01:
        clip_cy = (sa.clip_top + sa.clip_bottom) * 0.5
        delta_logical = (pt.y - clip_cy) / scale
        notches = min(20, max(1, math.ceil(abs(delta_logical) / sa.v_wheelstep)))
        return (-notches if delta_logical > 0.0 else notches, False)
    if (pt.x < sa.clip_left + 2.0 or pt.x > sa.clip_right - 2.0) and sa.has_h_scroll and sa.h_wheelstep > 0.01:
        clip_cx = (sa.clip_left + sa.clip_right) * 0.5
        delta_logical_x = (pt.x - clip_cx) / scale
        notches = min(20, max(1, math.ceil(abs(delta_logical_x) / sa.h_wheelstep)))
        return (-notches if delta_logical_x > 0.0 else notches, True)
    return None


def scroll_for_item_navigation(ctrl: Any, item: WidgetNode) -> None:
    snap = ctrl._last_snapshot
    if snap is None or is_widget_clickable_in_clip(item, snap.viewport_w, snap.viewport_h):
        return
    req = ctrl._compute_autoscroll_request(item, snap)
    if req is None:
        return
    steps, horizontal = req
    ctrl._scroll_seq += 1
    my_seq = ctrl._scroll_seq
    ref_item = item
    scr_key = ctrl._active_screen_key

    def _refresh_quiet() -> None:
        if not ctrl._enabled or my_seq != ctrl._scroll_seq:
            return
        fresh = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
        if fresh.status == ProviderStatus.READY:
            ctrl._last_snapshot = fresh
            if scr_key:
                cur_scr = fresh.find_screen(scr_key)
                if cur_scr is not None:
                    matched = find_matching_widget(cur_scr, ref_item, preferred_zone_key=ref_item.zone_key)
                    if matched is not None:
                        m_z, m_i, _ = matched
                        if cur_scr.zones[m_z].key == ref_item.zone_key:
                            ctrl._set_cursor(cur_scr.screen_key, m_z, m_i)

    ctrl._scroll_with_executor(item, steps, horizontal=horizontal, on_done=_refresh_quiet)


def manual_scroll_list(ctrl: Any, scr: ScreenDialog, item: WidgetNode | None, delta_steps: int) -> bool:
    if item is None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Nessun elemento da scorrere", allow_duplicate=True)
        return True
    sa0 = item.scroll_area
    if sa0 is None or not sa0.has_v_scroll or sa0.v_max <= sa0.v_min:
        ctrl._speech.play_boundary()
        ctrl._speech.speak_interrupt("Nessun elenco scorrevole", allow_duplicate=True)
        return True
    ctrl._scroll_seq += 1
    my_seq = ctrl._scroll_seq
    scr_key = scr.screen_key
    z_key = item.zone_key
    target_id = item.widget_id
    edge_dir = 1 if delta_steps < 0 else -1
    snap0 = ctrl._last_snapshot
    if abs(delta_steps) <= 3 and sa0.clip_bottom > sa0.clip_top + 10.0 and sa0.v_wheelstep > 0.01:
        eff_steps = compute_page_scroll_steps(
            sa0,
            edge_dir=edge_dir,
            scale=float(snap0.scale) if snap0 is not None else 1.0,
            page_fraction=0.65,
        )
    else:
        eff_steps = delta_steps
    cur_zone0 = next((z for z in scr.zones if z.key == z_key), None)
    before_ids = [item_scroll_identity(w) for w in (cur_zone0.items if cur_zone0 is not None else ())]
    anchor_id = item_scroll_identity(item)

    def _after_manual() -> None:
        if not ctrl._enabled or my_seq != ctrl._scroll_seq:
            return
        fresh = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
        if fresh.status != ProviderStatus.READY:
            return
        ctrl._last_snapshot = fresh
        cur_scr = fresh.find_screen(scr_key) or ctrl._select_active_screen(fresh)
        if cur_scr is None:
            return
        cur_z_idx = next((zi for zi, z in enumerate(cur_scr.zones) if z.key == z_key), None)
        cur_zone = cur_scr.zones[cur_z_idx] if cur_z_idx is not None else None
        new_item: WidgetNode | None = None
        if cur_zone is not None and cur_zone.items and before_ids:
            new_idx = find_next_visible_after_scroll(
                before_ids,
                cur_zone.items,
                anchor_id,
                edge_dir=edge_dir,
                vp_w=fresh.viewport_w,
                vp_h=fresh.viewport_h,
            )
            if new_idx is not None:
                ctrl._set_cursor(cur_scr.screen_key, cur_z_idx, new_idx)
                new_item = cur_zone.items[new_idx]
        upd = new_item or ctrl._find_widget_in_screen(cur_scr, target_id)
        if upd is None:
            _, upd, _, _ = ctrl._current_zone_and_item(cur_scr)
        sa = upd.scroll_area if upd is not None else None
        if sa is not None and sa.has_v_scroll and sa.v_max > sa.v_min:
            pct = max(0, min(100, int(round((sa.v_value - sa.v_min) * 100.0 / (sa.v_max - sa.v_min)))))
            suffix = f", {new_item.label}" if (new_item is not None and new_item.label) else ""
            if delta_steps > 0 and (pct == 0 or sa.v_value <= sa.v_min + 0.5):
                ctrl._speech.speak_interrupt(f"Inizio elenco, 0 percento{suffix}", allow_duplicate=True)
            elif delta_steps < 0 and (pct == 100 or sa.v_value >= sa.v_max - 0.5):
                ctrl._speech.speak_interrupt(f"Fine elenco, 100 percento{suffix}", allow_duplicate=True)
            else:
                ctrl._speech.speak_interrupt(f"Scorrimento {pct} percento{suffix}", allow_duplicate=True)

    ok = bool(ctrl._scroll_with_executor(item, eff_steps, horizontal=False, on_done=_after_manual))
    if ok:
        ctrl._speech.play_move()
    else:
        ctrl._scroll_seq += 1
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt("Impossibile scorrere l'elenco", allow_duplicate=True)
    return True


def auto_scroll_then_run(
    ctrl: Any,
    snap: UISnapshot,
    scr: ScreenDialog,
    item: WidgetNode,
    *,
    on_ready: Callable[[UISnapshot, ScreenDialog, WidgetNode], Any],
    remaining_hops: int = 8,
    target_node: WidgetNode | None = None,
) -> bool:
    req = ctrl._compute_autoscroll_request(target_node or item, snap)
    if req is None:
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            "Elemento fuori area visibile, impossibile scorrere automaticamente",
            allow_duplicate=True,
        )
        return True
    steps, horizontal = req
    ctrl._scroll_seq += 1
    my_seq = ctrl._scroll_seq
    scr_key = scr.screen_key
    ref_item = item
    ref_zone_key = item.zone_key
    prev_val = (
        (item.scroll_area.h_value if horizontal else item.scroll_area.v_value)
        if item.scroll_area is not None
        else None
    )

    def _after_scroll_run() -> None:
        if not ctrl._enabled or my_seq != ctrl._scroll_seq:
            return
        fresh = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
        if fresh.status != ProviderStatus.READY:
            return
        ctrl._last_snapshot = fresh
        cur_scr = fresh.find_screen(scr_key) or ctrl._select_active_screen(fresh)
        if cur_scr is None:
            return
        matched = find_matching_widget(cur_scr, ref_item, preferred_zone_key=ref_zone_key)
        if matched is not None:
            m_z, m_i, upd = matched
            if is_widget_clickable_in_clip(upd, fresh.viewport_w, fresh.viewport_h):
                if upd.widget_id != ref_item.widget_id:
                    _record_diag(ctrl, "autoscroll_recover", f"{scr_key}/{ref_zone_key} da {ref_item.widget_id} a {upd.widget_id} ({upd.label})")
                ctrl._set_cursor(cur_scr.screen_key, m_z, m_i)
                on_ready(fresh, cur_scr, upd)
                return
            if upd.scroll_area is not None and remaining_hops > 0 and prev_val is not None:
                cur_val = upd.scroll_area.h_value if horizontal else upd.scroll_area.v_value
                if abs(cur_val - prev_val) > 0.1:
                    ctrl._auto_scroll_then_run(
                        fresh,
                        cur_scr,
                        upd,
                        on_ready=on_ready,
                        remaining_hops=remaining_hops - 1,
                    )
                    return
        _record_diag(ctrl, "autoscroll_fail", f"{scr_key}/{ref_zone_key} id={ref_item.widget_id} ({ref_item.label})")
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            "Elemento fuori area visibile, impossibile scorrere automaticamente",
            allow_duplicate=True,
        )

    ok = bool(ctrl._scroll_with_executor(item, steps, horizontal=horizontal, on_done=_after_scroll_run))
    if not ok:
        ctrl._scroll_seq += 1
        ctrl._speech.play_error()
        ctrl._speech.speak_interrupt(
            "Elemento fuori area visibile, impossibile scorrere automaticamente",
            allow_duplicate=True,
        )
    return True


def auto_scroll_then_activate(
    ctrl: Any,
    snap: UISnapshot,
    scr: ScreenDialog,
    item: WidgetNode,
    *,
    right_click: bool = False,
    remaining_hops: int = 8,
) -> bool:
    return ctrl._auto_scroll_then_run(
        snap,
        scr,
        item,
        on_ready=lambda fresh, cur_scr, upd: ctrl._activate_item(fresh, cur_scr, upd, right_click=right_click),
        remaining_hops=remaining_hops,
    )
