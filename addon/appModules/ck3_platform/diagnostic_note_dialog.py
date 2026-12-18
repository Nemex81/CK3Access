# -*- coding: UTF-8 -*-
"""Modeless accessible wxPython dialog to attach an optional note to a diagnostic capture."""

from __future__ import annotations

from typing import Callable

import gui
import wx

from ..ck3_core.diagnostics_session import MAX_NOTE_LENGTH


class CK3DiagnosticNoteDialog(getattr(wx, "Dialog", object)):
    """Single-field accessible dialog for adding an optional diagnostic note up to 1200 chars."""

    def __init__(
        self,
        parent: wx.Window | None,
        seq: int,
        on_save: Callable[[str], None],
        on_closed: Callable[[], None] | None = None,
        *,
        max_length: int = MAX_NOTE_LENGTH,
    ) -> None:
        style = (
            getattr(wx, "DEFAULT_DIALOG_STYLE", 0)
            | getattr(wx, "RESIZE_BORDER", 0)
            | getattr(wx, "STAY_ON_TOP", 0)
        )
        super().__init__(
            parent,
            title=f"Nota per segnalazione {seq}",
            style=style,
        )
        self._seq = int(seq)
        self._max_length = max(1, int(max_length))
        self._on_save = on_save
        self._on_closed = on_closed
        self._popup_active = False
        self._closing = False
        self._saved = False

        root_sizer = wx.BoxSizer(wx.VERTICAL)

        prompt_text = (
            f"Segnalazione {self._seq} già salvata. "
            "Scrivi facoltativamente problema, obiettivo, comportamento atteso e risultato osservato "
            f"(massimo {self._max_length} caratteri). Premi Alt più S oppure Control più Invio per salvare, "
            "Escape per saltare."
        )
        self._lbl_prompt = wx.StaticText(self, label=prompt_text)
        self._lbl_prompt.Wrap(560)
        root_sizer.Add(self._lbl_prompt, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)

        self._note_ctrl = wx.TextCtrl(
            self,
            size=(580, 180),
            style=wx.TE_MULTILINE | wx.TE_WORDWRAP,
        )
        self._note_ctrl.SetName("Nota diagnostica")
        set_max_fn = getattr(self._note_ctrl, "SetMaxLength", None)
        if callable(set_max_fn):
            set_max_fn(self._max_length)
        root_sizer.Add(self._note_ctrl, 1, wx.EXPAND | wx.ALL, 10)

        self._lbl_counter = wx.StaticText(self, label=f"0 su {self._max_length} caratteri")
        root_sizer.Add(self._lbl_counter, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self._btn_save = wx.Button(self, label="&Salva nota")
        self._btn_skip = wx.Button(self, id=wx.ID_CANCEL, label="Salta (Escape)")
        btn_sizer.Add(self._btn_save, 0, wx.RIGHT, 8)
        btn_sizer.Add(self._btn_skip, 0)
        root_sizer.Add(btn_sizer, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        self.SetSizerAndFit(root_sizer)
        self.CentreOnScreen()

        self._note_ctrl.Bind(wx.EVT_TEXT, self._on_text_changed)
        self._btn_save.Bind(wx.EVT_BUTTON, lambda _e: self._trigger_save())
        self._btn_skip.Bind(wx.EVT_BUTTON, lambda _e: self.Close())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.Bind(wx.EVT_CLOSE, self._on_close)

    def show_modeless(self) -> None:
        """Open dialog via NVDA mainFrame popup lifecycle and focus the note field."""
        if not self._popup_active:
            gui.mainFrame.prePopup()
            self._popup_active = True
        self.Show()
        self.Raise()
        self._note_ctrl.SetFocus()

    def _on_text_changed(self, _event: wx.Event) -> None:
        if self._closing:
            return
        val = self._note_ctrl.GetValue() or ""
        if len(val) > self._max_length:
            val = val[: self._max_length]
            self._note_ctrl.ChangeValue(val)
            self._note_ctrl.SetInsertionPointEnd()
        self._lbl_counter.SetLabel(f"{len(val)} su {self._max_length} caratteri")

    def _on_char_hook(self, event: wx.KeyEvent) -> None:
        code = event.GetKeyCode()
        if code == wx.WXK_ESCAPE:
            self.Close()
            return
        if code in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and event.ControlDown():
            self._trigger_save()
            return
        event.Skip()

    def _trigger_save(self) -> None:
        if self._saved or self._closing:
            return
        text = (self._note_ctrl.GetValue() or "")[: self._max_length]
        self._saved = True
        cb = self._on_save
        self._close_and_cleanup(notify_closed=False)
        cb(text)

    def _close_and_cleanup(self, *, notify_closed: bool) -> None:
        if self._closing:
            return
        self._closing = True
        unbind_fn = getattr(self._note_ctrl, "Unbind", None)
        if callable(unbind_fn):
            try:
                unbind_fn(wx.EVT_TEXT)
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
        if notify_closed and closed_cb is not None and not self._saved:
            closed_cb()

    def _on_close(self, _event: wx.CloseEvent) -> None:
        self._close_and_cleanup(notify_closed=True)
