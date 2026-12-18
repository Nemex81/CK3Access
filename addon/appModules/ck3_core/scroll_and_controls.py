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
    "manual_scroll_list",
    "scroll_for_item_navigation",
    "scroll_with_executor",
)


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

    def _refresh_quiet() -> None:
        if not ctrl._enabled or my_seq != ctrl._scroll_seq:
            return
        fresh = ctrl._provider.read_snapshot(include_labels=ctrl._include_labels, hud_mode=ctrl._hud_mode)
        if fresh.status == ProviderStatus.READY:
            ctrl._last_snapshot = fresh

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
    target_id = item.widget_id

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
        upd = ctrl._find_widget_in_screen(cur_scr, target_id)
        if upd is None:
            _, upd, _, _ = ctrl._current_zone_and_item(cur_scr)
        sa = upd.scroll_area if upd is not None else None
        if sa is not None and sa.has_v_scroll and sa.v_max > sa.v_min:
            pct = max(0, min(100, int(round((sa.v_value - sa.v_min) * 100.0 / (sa.v_max - sa.v_min)))))
            if delta_steps > 0 and (pct == 0 or sa.v_value <= sa.v_min + 0.5):
                ctrl._speech.speak_interrupt("Inizio elenco, 0 percento", allow_duplicate=True)
            elif delta_steps < 0 and (pct == 100 or sa.v_value >= sa.v_max - 0.5):
                ctrl._speech.speak_interrupt("Fine elenco, 100 percento", allow_duplicate=True)
            else:
                ctrl._speech.speak_interrupt(f"Scorrimento {pct} percento", allow_duplicate=True)

    ok = bool(ctrl._scroll_with_executor(item, delta_steps, horizontal=False, on_done=_after_manual))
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
    wid = item.widget_id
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
        upd = ctrl._find_widget_in_screen(cur_scr, wid)
        if upd is not None and is_widget_clickable_in_clip(upd, fresh.viewport_w, fresh.viewport_h):
            on_ready(fresh, cur_scr, upd)
            return
        if upd is not None and upd.scroll_area is not None and remaining_hops > 0 and prev_val is not None:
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
