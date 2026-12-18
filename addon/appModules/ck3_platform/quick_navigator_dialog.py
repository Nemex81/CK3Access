# -*- coding: UTF-8 -*-
"""Modeless accessible wxPython Quick Navigator dialog for NVDA in Crusader Kings III."""

from __future__ import annotations

from typing import Callable

import gui
import wx

from ..ck3_core.quick_navigator import (
    QuickNavEntry,
    QuickNavModel,
    filter_quick_nav_entries,
)


class CK3QuickNavigatorDialog(getattr(wx, "Dialog", object)):
    """Searchable NVDA native dialog showing zones, filterable controls, and readable texts."""

    def __init__(
        self,
        parent: wx.Window | None,
        model: QuickNavModel,
        on_action: Callable[[QuickNavEntry, str], None],
        on_closed: Callable[[], None] | None = None,
    ) -> None:
        style = (
            getattr(wx, "DEFAULT_DIALOG_STYLE", 0)
            | getattr(wx, "RESIZE_BORDER", 0)
            | getattr(wx, "STAY_ON_TOP", 0)
        )
        super().__init__(
            parent,
            title=f"Navigatore Rapido CK3: {model.screen_title}",
            style=style,
        )
        self._model = model
        self._on_action = on_action
        self._on_closed = on_closed
        self._popup_active = False
        self._closing = False
        self._dispatched_choice = False
        self._filtered: tuple[QuickNavEntry, ...] = ()

        root_sizer = wx.BoxSizer(wx.VERTICAL)

        # 1) Search box
        lbl_filter = wx.StaticText(self, label="Filtra voci")
        self._filter_ctrl = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        self._filter_ctrl.SetName("Filtra voci")
        root_sizer.Add(lbl_filter, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        root_sizer.Add(self._filter_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # 2) Zone selector
        lbl_zone = wx.StaticText(self, label="Zona")
        zone_labels = [title for _, title in model.zone_choices]
        self._zone_choice = wx.Choice(self, choices=zone_labels)
        self._zone_choice.SetName("Zona")
        self._zone_choice.SetSelection(0)
        root_sizer.Add(lbl_zone, 0, wx.LEFT | wx.RIGHT, 8)
        root_sizer.Add(self._zone_choice, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # 3) Control list
        lbl_list = wx.StaticText(self, label="Elenco controlli")
        self._list_box = wx.ListBox(self, size=(680, 280))
        self._list_box.SetName("Elenco controlli")
        root_sizer.Add(lbl_list, 0, wx.LEFT | wx.RIGHT, 8)
        root_sizer.Add(self._list_box, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # 4) Read-only details box for summary and narrative texts
        lbl_details = wx.StaticText(self, label="Dettagli e testi della schermata")
        self._details_ctrl = wx.TextCtrl(
            self,
            value=model.details_text,
            size=(680, 140),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP,
        )
        self._details_ctrl.SetName("Dettagli e testi della schermata")
        root_sizer.Add(lbl_details, 0, wx.LEFT | wx.RIGHT, 8)
        root_sizer.Add(self._details_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # 5) Action buttons
        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self._btn_activate = wx.Button(self, label="Attiva (Invio)")
        self._btn_context = wx.Button(self, label="Clic destro (Shift più Invio)")
        self._btn_focus = wx.Button(self, label="Vai alla voce (Control più Invio)")
        self._btn_close = wx.Button(self, id=wx.ID_CANCEL, label="Chiudi (Escape)")
        for btn in (self._btn_activate, self._btn_context, self._btn_focus, self._btn_close):
            btn_sizer.Add(btn, 0, wx.RIGHT, 6)
        root_sizer.Add(btn_sizer, 0, wx.ALIGN_RIGHT | wx.ALL, 8)

        self.SetSizerAndFit(root_sizer)
        self.CentreOnScreen()

        # Bind events
        self._filter_ctrl.Bind(wx.EVT_TEXT, self._on_filter_changed)
        self._filter_ctrl.Bind(wx.EVT_TEXT_ENTER, self._on_enter_activate)
        self._filter_ctrl.Bind(wx.EVT_KEY_DOWN, self._on_key_down)
        self._zone_choice.Bind(wx.EVT_CHOICE, self._on_filter_changed)
        self._list_box.Bind(wx.EVT_LISTBOX_DCLICK, lambda _e: self._trigger_selected("activate"))
        self._list_box.Bind(wx.EVT_KEY_DOWN, self._on_key_down)
        self._btn_activate.Bind(wx.EVT_BUTTON, lambda _e: self._trigger_selected("activate"))
        self._btn_context.Bind(wx.EVT_BUTTON, lambda _e: self._trigger_selected("context_click"))
        self._btn_focus.Bind(wx.EVT_BUTTON, lambda _e: self._trigger_selected("focus_only"))
        self._btn_close.Bind(wx.EVT_BUTTON, lambda _e: self.Close())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.Bind(wx.EVT_CLOSE, self._on_close)

        self._apply_filter(select_initial=True)

    def show_modeless(self) -> None:
        """Open dialog cleanly via NVDA mainFrame popup lifecycle and focus search field."""
        if not self._popup_active:
            gui.mainFrame.prePopup()
            self._popup_active = True
        self.Show()
        self.Raise()
        self._filter_ctrl.SetFocus()

    def _current_zone_key(self) -> str:
        sel = self._zone_choice.GetSelection()
        if 0 <= sel < len(self._model.zone_choices):
            return self._model.zone_choices[sel][0]
        return ""

    def _apply_filter(self, *, select_initial: bool = False) -> None:
        query = self._filter_ctrl.GetValue()
        zkey = self._current_zone_key()
        self._filtered = filter_quick_nav_entries(self._model.entries, query=query, zone_key=zkey)
        self._list_box.Set([e.display_label for e in self._filtered])
        if self._filtered:
            idx = self._model.initial_index if (select_initial and not query and not zkey) else 0
            idx = max(0, min(idx, len(self._filtered) - 1))
            self._list_box.SetSelection(idx)

    def _on_filter_changed(self, _event: wx.Event) -> None:
        if self._closing:
            return
        self._apply_filter(select_initial=False)

    def _on_enter_activate(self, _event: wx.Event) -> None:
        if self._closing:
            return
        mode = "activate"
        if wx.GetKeyState(wx.WXK_SHIFT):
            mode = "context_click"
        elif wx.GetKeyState(wx.WXK_CONTROL):
            mode = "focus_only"
        self._trigger_selected(mode)

    def _on_key_down(self, event: wx.KeyEvent) -> None:
        code = event.GetKeyCode()
        if code == wx.WXK_ESCAPE:
            self.Close()
            return
        if event.GetEventObject() is self._filter_ctrl and code == wx.WXK_DOWN:
            if self._filtered:
                if self._list_box.GetSelection() == wx.NOT_FOUND:
                    self._list_box.SetSelection(0)
                self._list_box.SetFocus()
            return
        if code in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            if event.ShiftDown():
                self._trigger_selected("context_click")
            elif event.ControlDown():
                self._trigger_selected("focus_only")
            else:
                self._trigger_selected("activate")
            return
        event.Skip()

    def _on_char_hook(self, event: wx.KeyEvent) -> None:
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.Close()
            return
        event.Skip()

    def _trigger_selected(self, mode: str) -> None:
        if self._dispatched_choice:
            return
        sel = self._list_box.GetSelection()
        if sel == wx.NOT_FOUND or not (0 <= sel < len(self._filtered)):
            return
        entry = self._filtered[sel]
        self._dispatched_choice = True
        cb = self._on_action
        self._close_and_cleanup(notify_closed=False)
        cb(entry, mode)

    def _close_and_cleanup(self, *, notify_closed: bool) -> None:
        if self._closing:
            return
        self._closing = True
        for ctrl, evt_names in (
            (self._filter_ctrl, ("EVT_TEXT", "EVT_TEXT_ENTER")),
            (self._zone_choice, ("EVT_CHOICE",)),
            (self._list_box, ("EVT_LISTBOX_DCLICK",)),
        ):
            unbind_fn = getattr(ctrl, "Unbind", None)
            if callable(unbind_fn):
                for evt_name in evt_names:
                    evt = getattr(wx, evt_name, None)
                    if evt is not None:
                        try:
                            unbind_fn(evt)
                        except Exception:
                            pass
        if self._popup_active:
            self._popup_active = False
            try:
                gui.mainFrame.postPopup()
            except Exception:
                pass
        closed_cb = self._on_closed
        self._on_closed = None
        try:
            if self.IsShown():
                self.Hide()
        except Exception:
            pass
        try:
            self.Destroy()
        except Exception:
            pass
        if notify_closed and closed_cb is not None and not self._dispatched_choice:
            closed_cb()

    def _on_close(self, _event: wx.CloseEvent) -> None:
        self._close_and_cleanup(notify_closed=True)
