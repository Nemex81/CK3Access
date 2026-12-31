# -*- coding: UTF-8 -*-
"""Accessible modal wx.Dialog for CK3 Next Gen persistent settings (15 options + 3 actions)."""

from __future__ import annotations

from typing import Callable

from ..ck3_core import i18n as _i18n
from ..ck3_core.settings_model import (
    AddonSettings,
    DEFAULT_SETTINGS,
    EARCON_VOLUME_MAX,
    EARCON_VOLUME_MIN,
    POLL_INTERVAL_CHOICES,
    SUPPORTED_FEED_PROFILES,
    SUPPORTED_LANGUAGES,
    SUPPORTED_LOG_LEVELS,
    SUPPORTED_WAR_LEVELS,
    TOOLTIP_WAIT_MAX_MS,
    TOOLTIP_WAIT_MIN_MS,
    coerce_settings,
)

_active_dialog = None


def _announce_dialog_message(msg: str) -> None:
    try:
        import ui as _nvda_ui

        _nvda_ui.message(msg)
        return
    except Exception:
        pass
    try:
        import speech as _nvda_speech

        _nvda_speech.speakMessage(msg)
    except Exception:
        pass


def is_settings_dialog_open() -> bool:
    """Return True while the modal Settings dialog is active."""
    return _active_dialog is not None


def focus_settings_dialog_if_open() -> bool:
    """Raise and focus an already-open Settings dialog without calling prePopup again."""
    global _active_dialog
    if _active_dialog is None:
        return False
    try:
        _active_dialog.Raise()
        _active_dialog.SetFocus()
        return True
    except Exception:
        _active_dialog = None
        return False


def close_settings_dialog() -> None:
    """Close an open modal settings dialog safely during AppModule terminate."""
    global _active_dialog
    dlg = _active_dialog
    _active_dialog = None
    if dlg is None:
        return
    try:
        import wx

        if hasattr(dlg, "IsModal") and dlg.IsModal():
            dlg.EndModal(wx.ID_CANCEL)
        elif hasattr(dlg, "Close"):
            dlg.Close()
    except Exception:
        pass


def collect_settings_from_values(raw: dict[str, object]) -> AddonSettings:
    """Validate raw dialog values into a fail-closed AddonSettings instance."""
    return coerce_settings(raw)


def _index_of(choices: tuple, value, fallback: int = 0) -> int:
    try:
        return choices.index(value)
    except ValueError:
        return fallback


def show_settings_dialog(
    parent,
    current_settings: AddonSettings,
    on_save: Callable[[AddonSettings], None],
    on_open_logs: Callable[[], None],
    on_check_updates: Callable[[], None] | None = None,
) -> bool:
    """Open (or raise) the modal CK3 Next Gen settings dialog with explicit NVDA labels."""
    global _active_dialog
    try:
        import wx
    except Exception:
        return False
    if parent is None or not hasattr(wx, "Dialog"):
        return False

    if _active_dialog is not None:
        try:
            _active_dialog.Raise()
            _active_dialog.SetFocus()
            return True
        except Exception:
            _active_dialog = None

    t = _i18n.t
    lang_labels = [t(f"settings.language.{k}") for k in SUPPORTED_LANGUAGES]
    feed_labels = [t(f"settings.live_feed_profile.{k}") for k in SUPPORTED_FEED_PROFILES]
    war_labels = [t(f"settings.war_feed_level.{k}") for k in SUPPORTED_WAR_LEVELS]
    poll_labels = [t(f"settings.poll_interval_ms.{k}") for k in POLL_INTERVAL_CHOICES]
    log_labels = [t(f"settings.log_level.{k}") for k in SUPPORTED_LOG_LEVELS]

    dlg = wx.Dialog(
        parent,
        title=t("settings.title"),
        style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        size=(560, 620),
    )
    _active_dialog = dlg
    try:
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        intro = wx.StaticText(dlg, label=t("settings.intro"))
        main_sizer.Add(intro, 0, wx.ALL | wx.EXPAND, 10)

        form = wx.FlexGridSizer(cols=2, vgap=6, hgap=10)
        form.AddGrowableCol(1, 1)

        form.Add(wx.StaticText(dlg, label=t("settings.language")), 0, wx.ALIGN_CENTER_VERTICAL)
        lang_choice = wx.Choice(dlg, choices=lang_labels)
        lang_choice.SetName(t("settings.language"))
        form.Add(lang_choice, 1, wx.EXPAND)

        form.Add(wx.StaticText(dlg, label=t("settings.live_feed_profile")), 0, wx.ALIGN_CENTER_VERTICAL)
        feed_choice = wx.Choice(dlg, choices=feed_labels)
        feed_choice.SetName(t("settings.live_feed_profile"))
        form.Add(feed_choice, 1, wx.EXPAND)

        form.Add(wx.StaticText(dlg, label=t("settings.war_feed_level")), 0, wx.ALIGN_CENTER_VERTICAL)
        war_choice = wx.Choice(dlg, choices=war_labels)
        war_choice.SetName(t("settings.war_feed_level"))
        form.Add(war_choice, 1, wx.EXPAND)

        main_sizer.Add(form, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)

        labels_chk = wx.CheckBox(dlg, label=t("settings.include_labels"))
        labels_chk.SetName(t("settings.include_labels"))
        summary_chk = wx.CheckBox(dlg, label=t("settings.opening_summary_enabled"))
        summary_chk.SetName(t("settings.opening_summary_enabled"))
        braille_chk = wx.CheckBox(dlg, label=t("settings.braille_enabled"))
        braille_chk.SetName(t("settings.braille_enabled"))
        earcon_chk = wx.CheckBox(dlg, label=t("settings.earcons_enabled"))
        earcon_chk.SetName(t("settings.earcons_enabled"))
        park_chk = wx.CheckBox(dlg, label=t("settings.auto_park_edge_enabled"))
        park_chk.SetName(t("settings.auto_park_edge_enabled"))
        terr_chk = wx.CheckBox(dlg, label=t("settings.auto_load_territories"))
        terr_chk.SetName(t("settings.auto_load_territories"))
        updates_chk = wx.CheckBox(dlg, label=t("settings.check_updates_on_startup"))
        updates_chk.SetName(t("settings.check_updates_on_startup"))

        for chk in (labels_chk, summary_chk, braille_chk, earcon_chk):
            main_sizer.Add(chk, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        vol_row = wx.BoxSizer(wx.HORIZONTAL)
        vol_row.Add(wx.StaticText(dlg, label=t("settings.earcon_volume")), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        vol_spin = wx.SpinCtrl(
            dlg,
            min=EARCON_VOLUME_MIN,
            max=EARCON_VOLUME_MAX,
            initial=current_settings.earcon_volume,
        )
        vol_spin.SetName(t("settings.earcon_volume"))
        vol_row.Add(vol_spin, 0)
        main_sizer.Add(vol_row, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        for chk in (park_chk, terr_chk, updates_chk):
            main_sizer.Add(chk, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        form2 = wx.FlexGridSizer(cols=2, vgap=6, hgap=10)
        form2.AddGrowableCol(1, 1)

        form2.Add(wx.StaticText(dlg, label=t("settings.tooltip_wait_ms")), 0, wx.ALIGN_CENTER_VERTICAL)
        tt_spin = wx.SpinCtrl(
            dlg,
            min=TOOLTIP_WAIT_MIN_MS,
            max=TOOLTIP_WAIT_MAX_MS,
            initial=current_settings.tooltip_wait_ms,
        )
        tt_spin.SetName(t("settings.tooltip_wait_ms"))
        form2.Add(tt_spin, 0)

        form2.Add(wx.StaticText(dlg, label=t("settings.poll_interval_ms")), 0, wx.ALIGN_CENTER_VERTICAL)
        poll_choice = wx.Choice(dlg, choices=poll_labels)
        poll_choice.SetName(t("settings.poll_interval_ms"))
        form2.Add(poll_choice, 1, wx.EXPAND)

        form2.Add(wx.StaticText(dlg, label=t("settings.ignored_update_version")), 0, wx.ALIGN_CENTER_VERTICAL)
        ignored_txt = wx.TextCtrl(dlg, value=current_settings.ignored_update_version)
        ignored_txt.SetName(t("settings.ignored_update_version"))
        form2.Add(ignored_txt, 1, wx.EXPAND)

        form2.Add(wx.StaticText(dlg, label=t("settings.log_level")), 0, wx.ALIGN_CENTER_VERTICAL)
        log_choice = wx.Choice(dlg, choices=log_labels)
        log_choice.SetName(t("settings.log_level"))
        form2.Add(log_choice, 1, wx.EXPAND)

        main_sizer.Add(form2, 0, wx.LEFT | wx.RIGHT | wx.TOP | wx.EXPAND, 10)

        def _populate_controls(cfg: AddonSettings) -> None:
            lang_choice.SetSelection(_index_of(SUPPORTED_LANGUAGES, cfg.language))
            feed_choice.SetSelection(_index_of(SUPPORTED_FEED_PROFILES, cfg.live_feed_profile))
            war_choice.SetSelection(_index_of(SUPPORTED_WAR_LEVELS, cfg.war_feed_level))
            labels_chk.SetValue(bool(cfg.include_labels))
            summary_chk.SetValue(bool(cfg.opening_summary_enabled))
            braille_chk.SetValue(bool(cfg.braille_enabled))
            earcon_chk.SetValue(bool(cfg.earcons_enabled))
            vol_spin.SetValue(int(cfg.earcon_volume))
            vol_spin.Enable(bool(cfg.earcons_enabled))
            park_chk.SetValue(bool(cfg.auto_park_edge_enabled))
            terr_chk.SetValue(bool(cfg.auto_load_territories))
            updates_chk.SetValue(bool(cfg.check_updates_on_startup))
            tt_spin.SetValue(int(cfg.tooltip_wait_ms))
            poll_choice.SetSelection(_index_of(POLL_INTERVAL_CHOICES, cfg.poll_interval_ms, 0))
            ignored_txt.SetValue(str(cfg.ignored_update_version or ""))
            log_choice.SetSelection(_index_of(SUPPORTED_LOG_LEVELS, cfg.log_level))

        def _read_controls() -> AddonSettings:
            l_idx = lang_choice.GetSelection()
            f_idx = feed_choice.GetSelection()
            w_idx = war_choice.GetSelection()
            p_idx = poll_choice.GetSelection()
            g_idx = log_choice.GetSelection()
            return collect_settings_from_values(
                {
                    "language": SUPPORTED_LANGUAGES[l_idx] if 0 <= l_idx < len(SUPPORTED_LANGUAGES) else DEFAULT_SETTINGS.language,
                    "include_labels": bool(labels_chk.GetValue()),
                    "live_feed_profile": SUPPORTED_FEED_PROFILES[f_idx] if 0 <= f_idx < len(SUPPORTED_FEED_PROFILES) else DEFAULT_SETTINGS.live_feed_profile,
                    "war_feed_level": SUPPORTED_WAR_LEVELS[w_idx] if 0 <= w_idx < len(SUPPORTED_WAR_LEVELS) else DEFAULT_SETTINGS.war_feed_level,
                    "opening_summary_enabled": bool(summary_chk.GetValue()),
                    "braille_enabled": bool(braille_chk.GetValue()),
                    "earcons_enabled": bool(earcon_chk.GetValue()),
                    "earcon_volume": int(vol_spin.GetValue()),
                    "auto_park_edge_enabled": bool(park_chk.GetValue()),
                    "auto_load_territories": bool(terr_chk.GetValue()),
                    "tooltip_wait_ms": int(tt_spin.GetValue()),
                    "poll_interval_ms": POLL_INTERVAL_CHOICES[p_idx] if 0 <= p_idx < len(POLL_INTERVAL_CHOICES) else DEFAULT_SETTINGS.poll_interval_ms,
                    "check_updates_on_startup": bool(updates_chk.GetValue()),
                    "ignored_update_version": str(ignored_txt.GetValue() or ""),
                    "log_level": SUPPORTED_LOG_LEVELS[g_idx] if 0 <= g_idx < len(SUPPORTED_LOG_LEVELS) else DEFAULT_SETTINGS.log_level,
                }
            )

        def _on_earcon_toggle(_evt) -> None:
            vol_spin.Enable(bool(earcon_chk.GetValue()))

        def _on_reset(_evt) -> None:
            _populate_controls(DEFAULT_SETTINGS)
            _announce_dialog_message(t("settings.msg.reset_done"))

        def _on_open_logs_btn(_evt) -> None:
            try:
                on_open_logs()
            except Exception:
                _announce_dialog_message(t("settings.msg.open_logs_failed"))

        def _on_check_updates_btn(_evt) -> None:
            if on_check_updates is None:
                _announce_dialog_message(t("settings.msg.updates_unavailable"))
                return
            dlg.EndModal(wx.ID_CANCEL)
            wx.CallAfter(on_check_updates)

        def _on_ok(_evt) -> None:
            selected = _read_controls()
            dlg.EndModal(wx.ID_OK)
            wx.CallAfter(on_save, selected)

        def _on_escape(evt) -> None:
            if evt.GetKeyCode() == wx.WXK_ESCAPE:
                focused = wx.Window.FindFocus() if hasattr(wx, "Window") and hasattr(wx.Window, "FindFocus") else None
                if focused is not None and isinstance(focused, wx.Choice):
                    evt.Skip()
                    return
                dlg.EndModal(wx.ID_CANCEL)
                return
            evt.Skip()

        def _on_close(evt) -> None:
            if hasattr(dlg, "IsModal") and dlg.IsModal():
                dlg.EndModal(wx.ID_CANCEL)
            else:
                evt.Skip()

        btn_row1 = wx.BoxSizer(wx.HORIZONTAL)
        logs_btn = wx.Button(dlg, label=t("settings.btn.open_logs"))
        upd_btn = wx.Button(dlg, label=t("settings.btn.check_updates"))
        reset_btn = wx.Button(dlg, label=t("settings.btn.reset"))
        btn_row1.Add(logs_btn, 0, wx.RIGHT, 8)
        btn_row1.Add(upd_btn, 0, wx.RIGHT, 8)
        btn_row1.Add(reset_btn, 0)
        main_sizer.Add(btn_row1, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)

        btn_row2 = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = wx.Button(dlg, wx.ID_OK, label=t("settings.btn.ok"))
        cancel_btn = wx.Button(dlg, wx.ID_CANCEL, label=t("settings.btn.cancel"))
        ok_btn.SetDefault()
        btn_row2.AddStretchSpacer(1)
        btn_row2.Add(ok_btn, 0, wx.RIGHT, 8)
        btn_row2.Add(cancel_btn, 0)
        main_sizer.Add(btn_row2, 0, wx.ALL | wx.EXPAND, 10)

        dlg.SetSizer(main_sizer)
        main_sizer.Fit(dlg)
        dlg.SetMinSize((520, 520))

        earcon_chk.Bind(wx.EVT_CHECKBOX, _on_earcon_toggle)
        reset_btn.Bind(wx.EVT_BUTTON, _on_reset)
        logs_btn.Bind(wx.EVT_BUTTON, _on_open_logs_btn)
        upd_btn.Bind(wx.EVT_BUTTON, _on_check_updates_btn)
        ok_btn.Bind(wx.EVT_BUTTON, _on_ok)
        cancel_btn.Bind(wx.EVT_BUTTON, lambda _e: dlg.EndModal(wx.ID_CANCEL))
        dlg.Bind(wx.EVT_CHAR_HOOK, _on_escape)
        dlg.Bind(wx.EVT_CLOSE, _on_close)

        _populate_controls(current_settings)
        lang_choice.SetFocus()
        dlg.CentreOnScreen()
        dlg.ShowModal()
    finally:
        if _active_dialog is dlg:
            _active_dialog = None
        dlg.Destroy()
    return True


__all__ = [
    "close_settings_dialog",
    "collect_settings_from_values",
    "focus_settings_dialog_if_open",
    "is_settings_dialog_open",
    "show_settings_dialog",
]
