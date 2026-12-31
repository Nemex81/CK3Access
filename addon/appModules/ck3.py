# -*- coding: UTF-8 -*-
"""NVDA 2026.1 x64 AppModule for Crusader Kings III (Strada 1: Out-of-Process CPdxGui)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time

import api
import appModuleHandler
import gui
from logHandler import log
from NVDAObjects import NVDAObject
from scriptHandler import script
import wx

try:
    import keyboardHandler as _kb_handler
except Exception:
    _kb_handler = None

from .ck3_core import ADDON_VERSION
from .ck3_core.controller import AccessibilityController
from .ck3_core.i18n import set_language, tr
from .ck3_core.map_atlas import MapAtlas
from .ck3_core.speech_pipeline import SpeechPipeline
from .ck3_platform.action_executor import Win32ActionExecutor
from .ck3_platform.nvda_settings import (
    SettingsManager,
    open_settings_dialog_for_app,
    shutdown_settings_for_app,
)
from .ck3_platform.nvda_speech import NvdaSpeechSink
from .ck3_platform.pdxgui_reader import PdxGuiMemoryProvider
from .ck3_platform.runtime_logger import RuntimeFileLogger, RuntimeLogLevel
from .ck3_platform.update_manager import (
    UpdateManager,
    close_update_dialog,
)
from .ck3_platform.world_state_reader import WorldStateReader

POLL_INTERVAL_MS = 150


def _resolve_diag_snapshot_dir() -> Path:
    """Resolve workspace live_snapshots folder dynamically or fall back inside add-on."""
    onedrive = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer") or ""
    if onedrive:
        project_root = Path(onedrive) / "progetti dei frati" / "accessible games" / "ck3 access manager"
        if project_root.is_dir():
            return project_root / "docs" / "report" / "allegati" / "live_snapshots"
    return Path(__file__).resolve().parents[1] / "snapshots"


DIAG_SNAPSHOT_DIR = _resolve_diag_snapshot_dir()


def _purge_submodules(*, force: bool = False) -> int:
    """Drop cached ck3_core/ck3_platform submodules so NVDA+Control+F3 reloads them cleanly."""
    if not force and "unittest" in sys.modules:
        return 0
    targets = [k for k in list(sys.modules) if any(part in ("ck3_core", "ck3_platform") for part in k.split("."))]
    for k in targets:
        sys.modules.pop(k, None)
    return len(targets)


class _SilentMouseMoveOverlay(NVDAObject):
    """Suppress noisy displayModel mouseMove hooks on SDL/DirectX11 canvas."""

    def event_mouseMove(self, x: int = 0, y: int = 0) -> None:
        return


def _detect_nvda_language_if_present() -> str | None:
    """Detect NVDA UI language only when languageHandler is available (safe with unittest stubs)."""
    lh = sys.modules.get("languageHandler")
    if lh is None:
        try:
            import languageHandler as lh  # type: ignore[no-redef]
        except Exception:
            return None
    get_lang = getattr(lh, "getLanguage", None)
    if callable(get_lang):
        try:
            raw = get_lang()
            if isinstance(raw, str):
                val = raw.strip()
                if val and len(val) <= 16:
                    return val
        except Exception:
            return None
    return None


class AppModule(appModuleHandler.AppModule):
    """Native Zero-OCR accessibility layer reading CPdxGuiWidget state from ck3.exe."""

    scriptCategory = "CK3 Next Gen"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        detected_lang = _detect_nvda_language_if_present()
        if detected_lang is not None:
            set_language(detected_lang)
        pid = int(getattr(self, "processID", 0) or 0)
        self._fg_hwnd: int = 0
        self._has_app_focus: bool = False
        try:
            fg_obj = api.getForegroundObject()
            if fg_obj is not None and int(getattr(fg_obj, "processID", 0) or 0) == pid:
                self._fg_hwnd = int(getattr(fg_obj, "windowHandle", 0) or 0)
                self._has_app_focus = True
        except Exception:
            self._fg_hwnd = 0

        def _send_nvda_key(key_name: str) -> None:
            if _kb_handler is not None:
                _kb_handler.KeyboardInputGesture.fromName(key_name).send()

        self._runtime_logger = RuntimeFileLogger(enabled=("unittest" not in sys.modules))
        self._debug_poll_counter: int = 0
        self._map_atlas = MapAtlas()
        self._provider = PdxGuiMemoryProvider(
            pid=pid,
            hwnd_getter=lambda: self._fg_hwnd,
        )
        diag_meta = self._provider.get_diagnostic_metadata() if hasattr(self._provider, "get_diagnostic_metadata") else {}
        titus_rev = str((diag_meta or {}).get("titus_rev", "") or "")
        comp_name = os.environ.get("COMPUTERNAME", "")
        self._runtime_logger.log_info(
            "session",
            f"Avvio CK3 Next Gen {ADDON_VERSION} PID={pid} titus_rev={titus_rev or 'n/a'} host={comp_name or 'n/a'} level={self._runtime_logger.level.value.upper()}",
        )
        self._world_reader = WorldStateReader(self._provider)
        self._sink = NvdaSpeechSink()
        self._speech = SpeechPipeline(sink=self._sink)
        self._executor = Win32ActionExecutor(
            hwnd_getter=lambda: self._provider.last_hwnd() or self._fg_hwnd,
            viewport_getter=lambda: self._provider.last_viewport(),
            notify_fn=lambda fn, call_args: wx.CallAfter(fn, *call_args),
            send_key_fn=_send_nvda_key,
            async_mode=True,
            camera_moving_fn=self._world_reader.is_camera_moving,
        )
        self._controller = AccessibilityController(
            provider=self._provider,
            executor=self._executor,
            speech=self._speech,
            map_atlas=self._map_atlas,
            world_reader=self._world_reader,
            on_log=self._on_controller_log,
            on_debug_event=self._on_controller_event,
            addon_version=ADDON_VERSION,
            on_setting_changed=self._on_controller_setting_changed,
        )
        self._quick_nav_dlg = None
        self._atlas_dlg = None
        self._diag_note_dlg = None
        self._timer: wx.Timer | None = None
        self._timer_window: wx.Window | None = None
        self._base_poll_interval_ms: int = POLL_INTERVAL_MS
        self._current_poll_interval_ms: int = POLL_INTERVAL_MS
        self._active_timer_interval_ms: int = 0
        self._terminated: bool = False
        self._settings_manager = SettingsManager(
            app_focus_getter=lambda: bool(getattr(self, "_has_app_focus", False)),
        )
        loaded_settings = self._settings_manager.load()
        self._settings_manager.apply_to_app(self, loaded_settings)
        self._settings_manager.subscribe_profile_switch(
            lambda new_s: self._settings_manager.apply_to_app(self, new_s)
        )
        self._update_manager = UpdateManager(
            self,
            on_ignore_version=self._settings_manager.persist_ignored_version,
        )
        self._update_manager.start_startup_flow(
            check_updates=bool(loaded_settings.check_updates_on_startup),
            ignored_version=loaded_settings.ignored_update_version,
        )
        self._fast_poll_streak: int = 0
        self._init_timer()
        if self._has_app_focus:
            try:
                wx.CallAfter(self._safe_poll)
            except Exception:
                pass
        log.info(f"CK3 Next Gen {ADDON_VERSION} loaded for PID {pid}")

    def _on_controller_log(self, msg: str) -> None:
        log.info(f"CK3NextGen: {msg}")
        rlogger = getattr(self, "_runtime_logger", None)
        if rlogger is not None:
            rlogger.log_info("core", msg)

    def _on_controller_event(self, kind: str, detail: str) -> None:
        rlogger = getattr(self, "_runtime_logger", None)
        if rlogger is None:
            return
        if kind in ("transition", "c06_ok", "c06_timeout", "capture"):
            rlogger.log_info(kind, detail)
        elif kind == "poll_error":
            rlogger.log_error(kind, detail)
        else:
            rlogger.log_debug(kind, detail)

    def _on_controller_setting_changed(self, key: str, value: object) -> None:
        smgr = getattr(self, "_settings_manager", None)
        if smgr is not None:
            try:
                smgr.update_field(key, value)
            except Exception:
                pass

    def _update_adaptive_poll_interval(self, t_poll_ms: float) -> int:
        """Back off polling timer when RAM scans exceed 120ms and restore after 5 fast polls."""
        base_ms = max(150, min(300, int(getattr(self, "_base_poll_interval_ms", POLL_INTERVAL_MS))))
        if t_poll_ms > 120.0:
            self._fast_poll_streak = 0
            target = min(500, max(base_ms * 2, int(round(t_poll_ms * 2.5))))
            self._current_poll_interval_ms = target
        elif t_poll_ms < 60.0:
            self._fast_poll_streak += 1
            if self._fast_poll_streak >= 5:
                self._current_poll_interval_ms = base_ms
        else:
            self._fast_poll_streak = 0
        return self._current_poll_interval_ms

    def _apply_timer_interval(self) -> None:
        if self._timer is None or not self._has_app_focus:
            return
        target = int(self._current_poll_interval_ms)
        if not self._timer.IsRunning() or self._active_timer_interval_ms != target:
            self._timer.Start(target)
            self._active_timer_interval_ms = target

    def _safe_poll(self) -> None:
        if not self._has_app_focus or self._controller is None or not self._controller.enabled:
            return
        t0 = time.perf_counter()
        try:
            self._controller.poll_once()
        except Exception as exc:
            log.error("CK3NextGen: errore durante polling CPdxGui", exc_info=True)
            rlogger = getattr(self, "_runtime_logger", None)
            if rlogger is not None:
                rlogger.log_error("poll", f"Errore durante polling CPdxGui: {type(exc).__name__}: {exc}", exc_info=True)
            try:
                self._controller.record_poll_error(exc)
            except Exception:
                pass
            return
        t_poll_ms = (time.perf_counter() - t0) * 1000.0
        self._update_adaptive_poll_interval(t_poll_ms)
        self._apply_timer_interval()
        rlogger = getattr(self, "_runtime_logger", None)
        if t_poll_ms > 100.0 and self._provider is not None:
            stats_fn = getattr(self._provider, "get_last_perf_stats", None)
            stats = stats_fn() if callable(stats_fn) else {}
            log.warning(f"CK3NextGen: poll lento {t_poll_ms:.1f}ms (stats={stats})")
            if rlogger is not None:
                rlogger.log_warning("poll", f"Poll lento {t_poll_ms:.1f}ms (stats={stats})")
        elif rlogger is not None and rlogger.is_debug() and self._provider is not None:
            self._debug_poll_counter += 1
            if t_poll_ms > 40.0 or (self._debug_poll_counter % 20 == 0):
                stats_fn = getattr(self._provider, "get_last_perf_stats", None)
                stats = stats_fn() if callable(stats_fn) else {}
                rlogger.log_debug(
                    "poll",
                    f"poll={t_poll_ms:.1f}ms tree={stats.get('t_tree_walk_ms', 0)}ms rpm={stats.get('rpm_calls', 0)}",
                )

    def _init_timer(self) -> None:
        try:
            parent = getattr(gui, "mainFrame", None)
            if parent is not None:
                self._timer_window = parent
                self._timer = wx.Timer(parent)
                parent.Bind(wx.EVT_TIMER, self._on_timer, self._timer)
                if self._has_app_focus:
                    self._start_timer()
        except Exception:
            log.warning("CK3NextGen: impossibile avviare timer polling", exc_info=True)

    def _start_timer(self, *, reset: bool = False) -> None:
        if reset:
            self._current_poll_interval_ms = max(150, min(300, int(getattr(self, "_base_poll_interval_ms", POLL_INTERVAL_MS))))
            self._fast_poll_streak = 0
        if self._timer is not None and (
            not self._timer.IsRunning() or self._active_timer_interval_ms != self._current_poll_interval_ms
        ):
            self._timer.Start(self._current_poll_interval_ms)
            self._active_timer_interval_ms = self._current_poll_interval_ms

    def _stop_timer(self) -> None:
        if self._timer is not None and self._timer.IsRunning():
            self._timer.Stop()
        self._active_timer_interval_ms = 0

    def _on_timer(self, event) -> None:
        self._safe_poll()

    def chooseNVDAObjectOverlayClasses(self, obj, clsList) -> None:
        clsList.insert(0, _SilentMouseMoveOverlay)

    def _guard_cursor_edge_if_enabled(self) -> None:
        if self._controller is not None and self._controller.enabled and self._executor is not None:
            park_edge = getattr(self._executor, "park_if_on_edge", None)
            if callable(park_edge):
                try:
                    park_edge()
                except Exception:
                    pass

    def event_appGainFocus(self) -> None:
        self._has_app_focus = True
        if self._controller is not None and self._controller.enabled:
            self._guard_cursor_edge_if_enabled()
            self._start_timer(reset=True)
            self._safe_poll()

    def event_appLoseFocus(self) -> None:
        self._has_app_focus = False
        self._stop_timer()

    def event_foreground(self, obj, nextHandler) -> None:
        self._has_app_focus = True
        fg_hwnd = int(getattr(obj, "windowHandle", 0) or 0)
        if fg_hwnd > 0:
            self._fg_hwnd = fg_hwnd
        if self._controller is not None and self._controller.enabled:
            self._guard_cursor_edge_if_enabled()
            self._start_timer()
            self._safe_poll()
        nextHandler()

    def event_mouseMove(self, obj, nextHandler, x: int = 0, y: int = 0) -> None:
        return

    def _close_auxiliary_dialogs(self, *, except_attr: str = "") -> None:
        for dlg_attr in ("_quick_nav_dlg", "_atlas_dlg", "_diag_note_dlg"):
            if dlg_attr == except_attr:
                continue
            dlg = getattr(self, dlg_attr, None)
            if dlg is not None:
                try:
                    dlg._close_and_cleanup(notify_closed=False)
                except Exception:
                    pass
                setattr(self, dlg_attr, None)

    def terminate(self) -> None:
        t0 = time.perf_counter()
        self._terminated = True
        upd_mgr = getattr(self, "_update_manager", None)
        if upd_mgr is not None:
            upd_mgr.cancel()
        close_update_dialog()
        shutdown_settings_for_app(self)
        self._stop_timer()
        if self._timer_window is not None and self._timer is not None:
            try:
                self._timer_window.Unbind(wx.EVT_TIMER, source=self._timer)
            except Exception:
                pass
        self._timer = None
        self._timer_window = None
        self._close_auxiliary_dialogs()
        if self._controller is not None:
            self._controller.shutdown()
        if self._executor is not None:
            self._executor.close()
        if self._world_reader is not None:
            self._world_reader.close()
        if self._provider is not None:
            self._provider.close()
        self._controller = None
        self._executor = None
        self._world_reader = None
        t_term_ms = (time.perf_counter() - t0) * 1000.0
        log.info(f"CK3 Next Gen {ADDON_VERSION} terminated in {t_term_ms:.1f}ms")
        rlogger = getattr(self, "_runtime_logger", None)
        if rlogger is not None:
            rlogger.log_info("session", f"Chiusura CK3 Next Gen {ADDON_VERSION} in {t_term_ms:.1f}ms")
            rlogger.close()
            self._runtime_logger = None
        super().terminate()
        try:
            _purge_submodules()
        except Exception:
            pass

    def _dispatch_or_passthrough(self, action: str, gesture, char: str = "") -> None:
        g_name = str(getattr(gesture, "displayName", "") or "")
        if self._controller is None or not self._controller.dispatch_action(action, char=char, gesture_name=g_name):
            gesture.send()

    def _dispatch_hud_quick(self, target_key: str, gesture) -> None:
        if self._controller is not None:
            self._close_auxiliary_dialogs()
        self._dispatch_or_passthrough(f"open_hud_window:{target_key}", gesture)

    def _guard_auxiliary_dialog_script(self, gesture) -> bool:
        """Pass gesture through when suspended and block cleanly on help overlay or edit mode."""
        if self._controller is None or not self._controller.enabled:
            gesture.send()
            return False
        if self._executor is None:
            return False
        if self._controller.help_overlay_open:
            self._controller.announce_help_overlay_active()
            return False
        if self._controller.editing_mode:
            self._speech.play_error()
            self._speech.speak_interrupt("Esci prima dal campo testo con Escape o Invio.", allow_duplicate=True)
            return False
        return True

    @script(
        gestures=["kb:NVDA+shift+e", "kb:alt+shift+e"],
        description="Attiva o sospende l'accessibilità CK3 Next Gen",
    )
    def script_toggleEnabled(self, gesture) -> None:
        if self._controller is None:
            return
        enabled = self._controller.toggle_enabled()
        if enabled and self._has_app_focus:
            self._guard_cursor_edge_if_enabled()
            self._start_timer()
            self._safe_poll()
        else:
            self._stop_timer()
            if not enabled:
                self._close_auxiliary_dialogs()

    @script(
        gesture="kb:NVDA+shift+s",
        description="Annuncia lo stato del lettore CPdxGui e della finestra attiva",
    )
    def script_reportStatus(self, gesture) -> None:
        if self._controller is None:
            return
        self._speech.speak_interrupt(self._controller.get_status_text(), allow_duplicate=True)

    @script(
        gestures=["kb:alt+h", "kb:NVDA+shift+h", "kb:alt+shift+f1"],
        description="Apre o chiude il Catalogo Comandi a categorie con navigazione vocale interna",
    )
    def script_quickHelp(self, gesture) -> None:
        if self._controller is None:
            gesture.send()
            return
        self._close_auxiliary_dialogs()
        self._dispatch_or_passthrough("toggle_help_catalog", gesture)

    @script(
        gestures=["kb:alt+shift+h", "kb:alt+shift+f2"],
        description="Apre o chiude l'Aiuto Contestuale filtrato sulla finestra o modalità attiva",
    )
    def script_contextHelp(self, gesture) -> None:
        if self._controller is None:
            gesture.send()
            return
        self._close_auxiliary_dialogs()
        self._dispatch_or_passthrough("toggle_context_help", gesture)

    @script(
        gesture="kb:backspace",
        description="Torna alle categorie nella guida comandi aperta oppure passa Backspace al gioco",
    )
    def script_helpBack(self, gesture) -> None:
        if (
            self._controller is None
            or not self._controller.enabled
            or not self._controller.help_overlay_open
        ):
            gesture.send()
            return
        self._dispatch_or_passthrough("help_back", gesture)

    @script(
        gestures=["kb:NVDA+shift+l", "kb:alt+l"],
        description="Include o esclude le etichette informative nella navigazione",
    )
    def script_toggleLabels(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_labels", gesture)

    @script(
        gestures=["kb:NVDA+shift+i", "kb:alt+i"],
        description="Apre il Menu Interazioni nella scheda personaggio (Alt+I) oppure legge il riepilogo sovrano, versione, checksum o stato HUD",
    )
    def script_readSummary(self, gesture) -> None:
        ids = tuple(str(i).lower() for i in (getattr(gesture, "identifiers", ()) or ()))
        src = "alt_i" if any("alt+i" in i and "nvda" not in i for i in ids) else ""
        self._dispatch_or_passthrough("read_summary", gesture, char=src)

    @script(
        gestures=["kb:NVDA+shift+o", "kb:alt+o"],
        description="Apre o chiude il pannello HUD e Outliner",
    )
    def script_toggleHudMode(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_hud_mode", gesture)

    @script(
        gestures=["kb:NVDA+shift+m", "kb:alt+m"],
        description="Apre o chiude l'esploratore geografico della mappa",
    )
    def script_toggleMapExplorer(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_map_explorer", gesture)

    @script(
        gesture="kb:NVDA+shift+r",
        description="Apre o chiude il Radar Mappa Tattico Zero-Mod",
    )
    def script_toggleMapRadar(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_map_radar", gesture)

    @script(
        gestures=["kb:NVDA+shift+f", "kb:alt+f"],
        description="Apre o chiude il pannello Avvisi e Azioni Attive",
    )
    def script_toggleFeedMode(self, gesture) -> None:
        mods = {str(m).lower() for m in (getattr(gesture, "modifierNames", ()) or ())}
        src = "alt" if ("alt" in mods and "nvda" not in mods) else "nvda"
        self._dispatch_or_passthrough("toggle_feed_mode", gesture, char=src)

    @script(
        gestures=["kb:NVDA+shift+u", "kb:alt+u"],
        description="Salta rapidamente a Outliner e Armate",
    )
    def script_toggleOutlinerFocus(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_outliner_focus", gesture)

    @script(
        gestures=["kb:NVDA+shift+n", "kb:alt+n"],
        description="Legge le scorciatoie native attive nella finestra",
    )
    def script_readShortcuts(self, gesture) -> None:
        self._dispatch_or_passthrough("read_shortcuts", gesture)

    @script(
        gestures=["kb:control+enter", "kb:control+numpadEnter"],
        description="Clic sinistro al centro attuale della mappa",
    )
    def script_clickMapCenter(self, gesture) -> None:
        self._dispatch_or_passthrough("click_map_center", gesture)

    @script(
        gestures=["kb:control+shift+enter", "kb:control+shift+numpadEnter"],
        description="Clic destro al centro attuale della mappa",
    )
    def script_rightClickMapCenter(self, gesture) -> None:
        self._dispatch_or_passthrough("right_click_map_center", gesture)

    @script(
        gesture="kb:NVDA+shift+d",
        description="Salva una segnalazione diagnostica nella cartella di sessione attiva",
    )
    def script_dumpDiagnostic(self, gesture) -> None:
        fallback_dir = str(Path(__file__).resolve().parents[1] / "snapshots")
        try:
            if self._controller is not None:
                res = self._controller.capture_diagnostic_snapshot(
                    str(DIAG_SNAPSHOT_DIR),
                    fallback_dir=fallback_dir,
                )
                log.info(
                    f"CK3NextGen: segnalazione {res.seq} ({res.capture_status}) salvata in {res.file_path}"
                )
                if res.index_error:
                    log.warning(f"CK3NextGen: indice diagnostico non aggiornato: {res.index_error}")
                if res.capture_status == "parziale":
                    self._speech.play_error()
                else:
                    self._speech.play_activate()
                self._speech.speak_interrupt(res.announcement, allow_duplicate=True)
            else:
                out_file = self._provider.dump_diagnostic_snapshot(str(DIAG_SNAPSHOT_DIR))
                log.info(f"CK3NextGen: snapshot salvato in {out_file}")
                self._speech.speak_interrupt("Istantanea diagnostica salvata.", allow_duplicate=True)
        except Exception:
            log.error("CK3NextGen: errore salvataggio snapshot", exc_info=True)
            self._speech.play_error()
            self._speech.speak_interrupt(
                "Segnalazione non salvata, errore di scrittura, dettagli nel log NVDA.",
                allow_duplicate=True,
            )

    @script(
        gesture="kb:NVDA+shift+k",
        description="Apre la finestra per aggiungere una nota facoltativa all'ultima segnalazione diagnostica",
    )
    def script_addDiagnosticNote(self, gesture) -> None:
        if not self._guard_auxiliary_dialog_script(gesture):
            return
        self._close_auxiliary_dialogs(except_attr="_diag_note_dlg")
        dlg = self._diag_note_dlg
        if dlg is not None:
            try:
                if dlg.IsShown():
                    wx.CallAfter(dlg.Raise)
                    wx.CallAfter(dlg._note_ctrl.SetFocus)
                    return
            except Exception:
                self._diag_note_dlg = None

        if not self._controller.has_diagnostic_capture():
            fallback_dir = str(Path(__file__).resolve().parents[1] / "snapshots")
            try:
                cap_res = self._controller.capture_diagnostic_snapshot(
                    str(DIAG_SNAPSHOT_DIR),
                    fallback_dir=fallback_dir,
                )
                log.info(
                    f"CK3NextGen: cattura preliminare {cap_res.seq} ({cap_res.capture_status}) per nota"
                )
            except Exception:
                log.error("CK3NextGen: impossibile creare segnalazione prima della nota", exc_info=True)
                self._speech.play_error()
                self._speech.speak_interrupt(
                    "Segnalazione non salvata, errore di scrittura, dettagli nel log NVDA.",
                    allow_duplicate=True,
                )
                return

        seq = self._controller.last_diagnostic_seq()
        target_hwnd = int(self._provider.last_hwnd() or self._fg_hwnd or 0)

        def _open_note_dlg() -> None:
            if self._controller is None or self._executor is None:
                return
            from .ck3_platform.diagnostic_note_dialog import CK3DiagnosticNoteDialog

            self._close_auxiliary_dialogs()
            parent = getattr(gui, "mainFrame", None)

            def _on_save(note_text: str) -> None:
                self._diag_note_dlg = None

                def _save_and_announce() -> None:
                    ex_inner = self._executor
                    if ex_inner is not None and hasattr(ex_inner, "park_cursor"):
                        ex_inner.park_cursor(force=True)
                    if self._controller is None:
                        return
                    note_res = self._controller.attach_diagnostic_note(note_text, seq=seq)
                    if note_res.ok:
                        self._speech.play_activate()
                    else:
                        self._speech.play_error()
                    self._speech.speak_interrupt(note_res.announcement, allow_duplicate=True)

                ex = self._executor
                if ex is not None:
                    ex.schedule_after_focus_restore(target_hwnd, _save_and_announce)
                else:
                    _save_and_announce()

            def _on_closed() -> None:
                self._diag_note_dlg = None

                def _announce_skip() -> None:
                    ex_inner = self._executor
                    if ex_inner is not None and hasattr(ex_inner, "park_cursor"):
                        ex_inner.park_cursor(force=True)
                    if self._controller is not None:
                        self._speech.speak_interrupt("Nota saltata.", allow_duplicate=True)

                ex = self._executor
                if ex is not None:
                    ex.schedule_after_focus_restore(target_hwnd, _announce_skip)
                else:
                    _announce_skip()

            created = CK3DiagnosticNoteDialog(
                parent,
                seq=seq,
                on_save=_on_save,
                on_closed=_on_closed,
            )
            self._diag_note_dlg = created
            created.show_modeless()

        wx.CallAfter(_open_note_dlg)

    @script(
        gestures=["kb:NVDA+shift+p", "kb:alt+shift+p"],
        description="Sposta il puntatore del mouse fuori dall'area attiva per chiudere tooltip invadenti",
    )
    def script_parkCursor(self, gesture) -> None:
        self._dispatch_or_passthrough("park_cursor", gesture)

    @script(
        gestures=["kb:NVDA+tab", "kb:numpad5", "kb:clear"],
        description="Rilegge finestra, zona e controllo selezionato",
    )
    def script_readCurrent(self, gesture) -> None:
        self._dispatch_or_passthrough("read_current", gesture)

    @script(
        gestures=["kb:NVDA+d", "kb:alt+shift+d", "kb:numpadDivide"],
        description="Legge il tooltip completo o il motivo di blocco tramite Smart Hover",
    )
    def script_readTooltip(self, gesture) -> None:
        self._dispatch_or_passthrough("read_tooltip", gesture)

    @script(
        gestures=["kb:NVDA+w", "kb:alt+shift+w", "kb:numpadMultiply"],
        description="Legge tutti i testi informativi o narrativi della finestra attiva",
    )
    def script_readDetails(self, gesture) -> None:
        self._dispatch_or_passthrough("read_details", gesture)

    @script(gesture="kb:downArrow", description="Voce successiva")
    def script_nextItem(self, gesture) -> None:
        self._dispatch_or_passthrough("next_item", gesture)

    @script(gesture="kb:upArrow", description="Voce precedente")
    def script_prevItem(self, gesture) -> None:
        self._dispatch_or_passthrough("prev_item", gesture)

    @script(gesture="kb:leftArrow", description="Sposta a Ovest nell'esploratore mappa")
    def script_leftItem(self, gesture) -> None:
        self._dispatch_or_passthrough("left_item", gesture)

    @script(gesture="kb:rightArrow", description="Sposta a Est nell'esploratore mappa")
    def script_rightItem(self, gesture) -> None:
        self._dispatch_or_passthrough("right_item", gesture)

    @script(gesture="kb:home", description="Prima voce della zona")
    def script_firstItem(self, gesture) -> None:
        self._dispatch_or_passthrough("first_item", gesture)

    @script(gesture="kb:end", description="Ultima voce della zona")
    def script_lastItem(self, gesture) -> None:
        self._dispatch_or_passthrough("last_item", gesture)

    @script(gesture="kb:pageDown", description="Avanza di 5 voci")
    def script_pageDown(self, gesture) -> None:
        self._dispatch_or_passthrough("page_down", gesture)

    @script(gesture="kb:pageUp", description="Indietreggia di 5 voci")
    def script_pageUp(self, gesture) -> None:
        self._dispatch_or_passthrough("page_up", gesture)

    @script(gesture="kb:alt+rightArrow", description="Zona logica successiva")
    def script_nextZone(self, gesture) -> None:
        self._dispatch_or_passthrough("next_zone", gesture)

    @script(gesture="kb:alt+leftArrow", description="Zona logica precedente")
    def script_prevZone(self, gesture) -> None:
        self._dispatch_or_passthrough("prev_zone", gesture)

    @script(gesture="kb:control+downArrow", description="Entità o personaggio successivo nella zona")
    def script_nextEntity(self, gesture) -> None:
        self._dispatch_or_passthrough("next_entity", gesture)

    @script(gesture="kb:control+upArrow", description="Entità o personaggio precedente nella zona")
    def script_prevEntity(self, gesture) -> None:
        self._dispatch_or_passthrough("prev_entity", gesture)

    @script(gesture="kb:control+rightArrow", description="Apre la vista dettaglio per il personaggio o entità corrente")
    def script_enterEntityFocus(self, gesture) -> None:
        self._dispatch_or_passthrough("enter_entity_focus", gesture)

    @script(gesture="kb:control+leftArrow", description="Chiude la vista dettaglio entità e torna alla lista completa")
    def script_exitEntityFocus(self, gesture) -> None:
        self._dispatch_or_passthrough("exit_entity_focus", gesture)

    @script(gesture="kb:control+tab", description="Finestra o pannello aperto successivo")
    def script_cycleScreen(self, gesture) -> None:
        self._dispatch_or_passthrough("cycle_screen", gesture)

    @script(gesture="kb:control+shift+tab", description="Finestra o pannello aperto precedente")
    def script_cycleScreenPrev(self, gesture) -> None:
        self._dispatch_or_passthrough("cycle_screen_prev", gesture)

    @script(
        gestures=["kb:enter", "kb:numpadEnter"],
        description="Attiva il controllo selezionato o legge il motivo se bloccato",
    )
    def script_activate(self, gesture) -> None:
        self._dispatch_or_passthrough("activate", gesture)

    @script(
        gestures=["kb:shift+enter", "kb:shift+numpadEnter", "kb:applications"],
        description="Clic destro sul controllo selezionato",
    )
    def script_contextClick(self, gesture) -> None:
        self._dispatch_or_passthrough("context_click", gesture)

    @script(gesture="kb:escape", description="Chiudi o torna indietro")
    def script_back(self, gesture) -> None:
        self._dispatch_or_passthrough("back", gesture)

    @script(gesture="kb:alt+upArrow", description="Scorri elenco verso l'alto")
    def script_scrollUp(self, gesture) -> None:
        self._dispatch_or_passthrough("scroll_up", gesture)

    @script(gesture="kb:alt+downArrow", description="Scorri elenco verso il basso")
    def script_scrollDown(self, gesture) -> None:
        self._dispatch_or_passthrough("scroll_down", gesture)

    @script(
        gestures=["kb:NVDA+shift+g", "kb:alt+shift+g"],
        description="Apre il Navigatore Rapido NVDA ricercabile per la schermata attiva",
    )
    def script_openQuickNavigator(self, gesture) -> None:
        if not self._guard_auxiliary_dialog_script(gesture):
            return
        self._close_auxiliary_dialogs(except_attr="_quick_nav_dlg")
        dlg = self._quick_nav_dlg
        if dlg is not None:
            try:
                if dlg.IsShown():
                    wx.CallAfter(dlg.Raise)
                    wx.CallAfter(dlg._filter_ctrl.SetFocus)
                    return
            except Exception:
                self._quick_nav_dlg = None

        model = self._controller.get_quick_nav_model()
        if model is None:
            return
        target_hwnd = int(self._provider.last_hwnd() or self._fg_hwnd or 0)

        def _open_dlg() -> None:
            from .ck3_platform.quick_navigator_dialog import CK3QuickNavigatorDialog

            self._close_auxiliary_dialogs(except_attr="_quick_nav_dlg")
            parent = getattr(gui, "mainFrame", None)

            def _on_action(entry, mode: str) -> None:
                self._quick_nav_dlg = None
                ex = self._executor
                if ex is None:
                    return

                def _run_choice() -> None:
                    if self._controller is not None:
                        self._controller.execute_quick_nav_choice(entry, mode=mode)

                ex.schedule_after_focus_restore(target_hwnd, _run_choice)

            def _on_closed() -> None:
                self._quick_nav_dlg = None
                ex = self._executor
                if ex is not None:
                    ex.schedule_after_focus_restore(target_hwnd, lambda: None)

            created = CK3QuickNavigatorDialog(parent, model, on_action=_on_action, on_closed=_on_closed)
            self._quick_nav_dlg = created
            created.show_modeless()

        wx.CallAfter(_open_dlg)

    @script(
        gestures=["kb:NVDA+shift+a", "kb:alt+shift+m"],
        description="Apre l'Esploratore Atlante Geografico ad Albero (Continenti, Imperi, Regni, Ducati, Contee)",
    )
    def script_openAtlasExplorer(self, gesture) -> None:
        if not self._guard_auxiliary_dialog_script(gesture):
            return
        self._close_auxiliary_dialogs(except_attr="_atlas_dlg")
        dlg = self._atlas_dlg
        if dlg is not None:
            try:
                if dlg.IsShown():
                    wx.CallAfter(dlg.Raise)
                    wx.CallAfter(dlg._tree.SetFocus)
                    return
            except Exception:
                self._atlas_dlg = None

        ctx = self._controller.get_atlas_explorer_context()
        if ctx is None:
            return
        atlas_model, initial_tid = ctx
        target_hwnd = int(self._provider.last_hwnd() or self._fg_hwnd or 0)

        def _open_atlas() -> None:
            from .ck3_platform.atlas_explorer_dialog import CK3AtlasExplorerDialog

            self._close_auxiliary_dialogs(except_attr="_atlas_dlg")
            parent = getattr(gui, "mainFrame", None)

            def _on_action(title_id: str, mode: str) -> None:
                self._atlas_dlg = None
                ex = self._executor
                if ex is None:
                    return

                def _run_atlas_choice() -> None:
                    if self._controller is not None:
                        self._controller.execute_atlas_choice(title_id, mode=mode)

                ex.schedule_after_focus_restore(target_hwnd, _run_atlas_choice)

            def _on_sync() -> str:
                if self._controller is not None:
                    return self._controller.sync_atlas_from_game()
                return ""

            def _on_closed() -> None:
                self._atlas_dlg = None
                ex = self._executor
                if ex is not None:
                    ex.schedule_after_focus_restore(target_hwnd, lambda: None)

            created = CK3AtlasExplorerDialog(
                parent,
                atlas_model,
                initial_title_id=initial_tid,
                current_atlas_id=initial_tid,
                on_action=_on_action,
                on_sync_current=_on_sync,
                on_closed=_on_closed,
            )
            self._atlas_dlg = created
            created.show_modeless(focus_tree=True)

        wx.CallAfter(_open_atlas)

    @script(
        gesture="kb:alt+shift+f",
        description="Cambia il profilo lettura automatica dei feed vocali (Standard, Essenziale, Silenzioso)",
    )
    def script_toggleLiveFeedSpeech(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_live_feed_speech", gesture)

    @script(
        gestures=["kb:alt+shift+c", "kb:NVDA+shift+c"],
        description="Legge la provincia, la contea, l'appartenenza territoriale e lo stato tattico al centro attuale della mappa",
    )
    def script_announceCameraProvince(self, gesture) -> None:
        self._dispatch_or_passthrough("announce_camera_province", gesture)

    @script(
        gestures=["kb:NVDA+shift+t", "kb:alt+shift+t"],
        description="Apre o chiude il Centro Comando Guerre (guerre attive, emergenze, tue armate, nemici e alleati)",
    )
    def script_toggleTacticalWar(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_tactical_war", gesture)

    @script(
        gestures=["kb:alt+shift+b", "kb:NVDA+shift+b"],
        description="Annuncia al volo il bollettino rapido di guerre, emergenze e armate",
    )
    def script_announceWarBulletin(self, gesture) -> None:
        self._dispatch_or_passthrough("announce_war_bulletin", gesture)

    @script(
        gesture="kb:control+shift+w",
        description="Cicla il livello della telecronaca e allarmi di guerra: Principali, Estesi, Dettagliati, Spento",
    )
    def script_toggleWarAlerts(self, gesture) -> None:
        self._dispatch_or_passthrough("toggle_war_alerts", gesture)

    @script(
        gesture="kb:control+shift+1",
        description="Apre al volo Stile di Vita (o Focus ed Educazione per sovrani minori) dall'HUD",
    )
    def script_quickHudLifestyle(self, gesture) -> None:
        self._dispatch_hud_quick("lifestyle", gesture)

    @script(
        gesture="kb:control+shift+2",
        description="Apre al volo Casata e Dinastia dall'HUD",
    )
    def script_quickHudHouse(self, gesture) -> None:
        self._dispatch_hud_quick("house", gesture)

    @script(
        gesture="kb:control+shift+3",
        description="Apre al volo Fede dall'HUD",
    )
    def script_quickHudFaith(self, gesture) -> None:
        self._dispatch_hud_quick("faith", gesture)

    @script(
        gesture="kb:control+shift+4",
        description="Apre al volo Cultura dall'HUD",
    )
    def script_quickHudCulture(self, gesture) -> None:
        self._dispatch_hud_quick("culture", gesture)

    @script(
        gesture="kb:control+shift+5",
        description="Apre al volo Inventario Manufatti dall'HUD",
    )
    def script_quickHudInventory(self, gesture) -> None:
        self._dispatch_hud_quick("inventory", gesture)

    @script(
        gesture="kb:control+shift+6",
        description="Apre al volo Elenco Attività dall'HUD",
    )
    def script_quickHudActivities(self, gesture) -> None:
        self._dispatch_hud_quick("activities", gesture)

    @script(
        gesture="kb:control+shift+7",
        description="Apre al volo Titolo Primario del Sovrano dall'HUD",
    )
    def script_quickHudPrimaryTitle(self, gesture) -> None:
        self._dispatch_hud_quick("primary_title", gesture)

    @script(
        gesture="kb:control+shift+8",
        description="Apre al volo Corte Reale dall'HUD",
    )
    def script_quickHudRoyalCourt(self, gesture) -> None:
        self._dispatch_hud_quick("royal_court", gesture)

    @script(
        gesture="kb:control+shift+9",
        description="Apre al volo Discendenza dal menu aggiuntivo HUD",
    )
    def script_quickHudLineage(self, gesture) -> None:
        self._dispatch_hud_quick("lineage", gesture)

    @script(
        gesture="kb:control+shift+0",
        description="Apre al volo Lettore Musicale dal menu aggiuntivo HUD",
    )
    def script_quickHudMusicPlayer(self, gesture) -> None:
        self._dispatch_hud_quick("music_player", gesture)

    @script(
        gesture="kb:control+shift+v",
        description="Apre al volo Pianifica Viaggio quando un viaggio è in corso",
    )
    def script_quickHudTravel(self, gesture) -> None:
        self._dispatch_hud_quick("travel", gesture)

    @script(
        gesture="kb:control+shift+y",
        description="Apre al volo Diarchia quando attiva nell'HUD",
    )
    def script_quickHudDiarchy(self, gesture) -> None:
        self._dispatch_hud_quick("diarchy", gesture)

    @script(
        gesture="kb:control+shift+e",
        description="Apre al volo Gestione Esattorie quando disponibile nell'HUD",
    )
    def script_quickHudTaxJurisdiction(self, gesture) -> None:
        self._dispatch_hud_quick("tax_jurisdiction", gesture)

    @script(
        gesture="kb:control+shift+o",
        description="Apre al volo Obiettivo del Sovrano quando disponibile nell'HUD",
    )
    def script_quickHudRulerObjective(self, gesture) -> None:
        self._dispatch_hud_quick("ruler_objective", gesture)

    @script(
        gesture="kb:control+alt+pageUp",
        description="Legge la notifica precedente nella cronologia al volo",
    )
    def script_historyPrev(self, gesture) -> None:
        self._dispatch_or_passthrough("history_prev", gesture)

    @script(
        gesture="kb:control+alt+pageDown",
        description="Legge la notifica successiva nella cronologia al volo",
    )
    def script_historyNext(self, gesture) -> None:
        self._dispatch_or_passthrough("history_next", gesture)

    @script(
        gesture="kb:control+alt+home",
        description="Legge la notifica più vecchia nella cronologia al volo",
    )
    def script_historyFirst(self, gesture) -> None:
        self._dispatch_or_passthrough("history_first", gesture)

    @script(
        gesture="kb:control+alt+end",
        description="Legge la notifica più recente nella cronologia al volo",
    )
    def script_historyLast(self, gesture) -> None:
        self._dispatch_or_passthrough("history_last", gesture)

    @script(
        gesture="kb:shift+pageUp",
        description="Passa al filtro categoria precedente nella cronologia notifiche",
    )
    def script_historyFilterPrev(self, gesture) -> None:
        self._dispatch_or_passthrough("history_filter_prev", gesture)

    @script(
        gesture="kb:shift+pageDown",
        description="Passa al filtro categoria successivo nella cronologia notifiche",
    )
    def script_historyFilterNext(self, gesture) -> None:
        self._dispatch_or_passthrough("history_filter_next", gesture)

    @script(
        gesture="kb:alt+shift+l",
        description="Alterna il livello di log runtime tra Leggero e Debug completo",
    )
    def script_toggleRuntimeLogLevel(self, gesture) -> None:
        rlogger = getattr(self, "_runtime_logger", None)
        speech = getattr(self, "_speech", None)
        if rlogger is None:
            return
        if rlogger.log_file_path is None:
            if speech is not None:
                try:
                    speech.play_error()
                    speech.speak_interrupt("Log runtime non disponibile su disco.", allow_duplicate=True)
                except Exception:
                    pass
            return
        new_lvl = rlogger.toggle_level()
        self._on_controller_setting_changed(
            "log_level",
            "debug" if new_lvl == RuntimeLogLevel.DEBUG else "light",
        )
        msg = (
            tr("Log runtime: Debug completo attivo.", "Runtime log: Detailed Debug active.")
            if new_lvl == RuntimeLogLevel.DEBUG
            else tr("Log runtime: Leggero standard attivo.", "Runtime log: Standard Light active.")
        )
        if speech is not None:
            try:
                speech.play_activate()
                speech.speak_interrupt(msg, allow_duplicate=True)
            except Exception:
                pass

    @script(
        gestures=[
            "kb:shift+a",
            "kb:shift+b",
            "kb:shift+c",
            "kb:shift+d",
            "kb:shift+e",
            "kb:shift+f",
            "kb:shift+g",
            "kb:shift+h",
            "kb:shift+i",
            "kb:shift+j",
            "kb:shift+k",
            "kb:shift+l",
            "kb:shift+m",
            "kb:shift+n",
            "kb:shift+o",
            "kb:shift+p",
            "kb:shift+q",
            "kb:shift+r",
            "kb:shift+s",
            "kb:shift+t",
            "kb:shift+u",
            "kb:shift+v",
            "kb:shift+w",
            "kb:shift+x",
            "kb:shift+y",
            "kb:shift+z",
        ],
        description="Salta alla voce successiva che inizia con la lettera premuta nella lista attiva",
    )
    def script_jumpByInitial(self, gesture) -> None:
        ch = str(getattr(gesture, "mainKeyName", "") or "").strip().lower()
        if len(ch) != 1 or not ("a" <= ch <= "z"):
            gesture.send()
            return
        self._dispatch_or_passthrough("jump_initial", gesture, char=ch)

    @script(
        gesture="kb:alt+shift+1",
        description="Esegue l'azione primaria diretta sulla riga o entità selezionata",
    )
    def script_rowPrimaryAction(self, gesture) -> None:
        self._dispatch_or_passthrough("row_primary_action", gesture)

    @script(
        gesture="kb:alt+shift+2",
        description="Esegue l'azione secondaria diretta sulla riga o entità selezionata",
    )
    def script_rowSecondaryAction(self, gesture) -> None:
        self._dispatch_or_passthrough("row_secondary_action", gesture)

    @script(
        gesture="kb:alt+shift+3",
        description="Legge le azioni dirette disponibili sulla riga o entità selezionata",
    )
    def script_rowListActions(self, gesture) -> None:
        self._dispatch_or_passthrough("row_list_actions", gesture)

    @script(
        gesture="kb:alt+q",
        description="Chiude la finestra di gioco o modalità virtuale attiva",
    )
    def script_windowClose(self, gesture) -> None:
        self._dispatch_or_passthrough("window_close", gesture)

    @script(
        gesture="kb:alt+backspace",
        description="Torna indietro nella finestra corrente o esce dal dettaglio entità",
    )
    def script_windowBack(self, gesture) -> None:
        self._dispatch_or_passthrough("window_back", gesture)

    @script(
        gesture="kb:alt+g",
        description="Centra la mappa sull'oggetto della finestra aperta (passthrough al Collegio Cardinalizio su mappa libera)",
    )
    def script_windowCenterMap(self, gesture) -> None:
        self._dispatch_or_passthrough("window_center_map", gesture)

    @script(
        gesture="kb:alt+end",
        description="Salta direttamente alla zona Azioni Finestra della schermata aperta",
    )
    def script_jumpWindowActions(self, gesture) -> None:
        self._dispatch_or_passthrough("jump_window_actions", gesture)

    @script(
        gestures=[
            "kb:control+alt+1",
            "kb:control+alt+2",
            "kb:control+alt+3",
            "kb:control+alt+4",
            "kb:control+alt+5",
            "kb:control+alt+6",
            "kb:control+alt+7",
            "kb:control+alt+8",
            "kb:control+alt+9",
            "kb:control+alt+0",
        ],
        description="Salta direttamente alla zona semantica 1..10 della finestra o pannello attivo (0 per la zona 10)",
    )
    def script_jumpToZone(self, gesture) -> None:
        key = str(getattr(gesture, "mainKeyName", "") or "").strip()
        if key == "0":
            idx = 9
        elif len(key) == 1 and "1" <= key <= "9":
            idx = int(key) - 1
        else:
            gesture.send()
            return
        self._dispatch_or_passthrough(f"jump_zone:{idx}", gesture)

    @script(
        gesture="kb:control+s",
        description="Esegue un salvataggio rapido manuale della partita attiva",
    )
    def script_quickSave(self, gesture) -> None:
        if self._controller is None or not self._controller.enabled or self._controller.editing_mode:
            gesture.send()
            return
        if not self._controller.trigger_quicksave():
            gesture.send()

    @script(
        gestures=["kb:alt+shift+s", "kb:NVDA+alt+shift+s"],
        description="Apre la finestra Impostazioni persistenti di CK3 Next Gen",
    )
    def script_openSettings(self, gesture) -> None:
        ids = [str(x).lower() for x in (getattr(gesture, "identifiers", ()) or ())]
        mods = [str(x).lower() for x in (getattr(gesture, "modifierNames", ()) or ())]
        has_nvda = any("nvda" in x for x in ids) or any("nvda" in x for x in mods)
        if (
            self._controller is not None
            and self._controller.editing_mode
            and not has_nvda
        ):
            gesture.send()
            return
        open_settings_dialog_for_app(self)
