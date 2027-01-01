# -*- coding: UTF-8 -*-
"""Multi-session diagnostic capture manager for CK3 Next Gen (resilient staged capture)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import threading
from typing import Any, Callable

from . import ADDON_VERSION
from .gameplay_classifier import is_password_edit_node
from .models import ProviderStatus, RawContainer, ScreenDialog, ScrollAreaState, UISnapshot, WidgetKind

MAX_NOTE_LENGTH = 1200

_HUD_ROOTS: frozenset[str] = frozenset(
    {
        "ingame_topbar",
        "hud_bottom",
        "hud_sidebars",
        "bottom_bar",
        "message_feed_widget",
        "meta_info",
        "timeline_widget",
        "outliner_window",
        "hud_outliner",
        "hud_ruler_objective",
    }
)
_SKIP_LAYERS: frozenset[str] = frozenset({"debug", "cursor_layer", "tools_layer", "console_layer"})


def _safe_float(val: Any, ndigits: int = 1) -> float | None:
    """Return rounded finite float or None for NaN/Inf/invalid values."""
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, ndigits)


def _safe_rect(rect: tuple[float, float, float, float] | None) -> list[float | None] | None:
    if rect is None:
        return None
    return [_safe_float(v, 1) for v in rect]


def _collect_node_coords(node: Any) -> tuple[list[float | None] | None, list[float | None], list[str]]:
    """Serialize point/size with NaN sanitization and flag any non-finite coordinate."""
    bad: list[str] = []
    pt_out: list[float | None] | None = None
    pt = getattr(node, "client_point", None)
    if pt is not None:
        px = _safe_float(pt.x, 1)
        py = _safe_float(pt.y, 1)
        if px is None:
            bad.append("point.x")
        if py is None:
            bad.append("point.y")
        pt_out = [px, py]
    w_raw = getattr(node, "width", 0.0)
    h_raw = getattr(node, "height", 0.0)
    w_safe = _safe_float(w_raw, 1)
    h_safe = _safe_float(h_raw, 1)
    if w_safe is None:
        bad.append("width")
    if h_safe is None:
        bad.append("height")
    sx = _safe_float(getattr(node, "sort_x", 0.0), 1)
    sy = _safe_float(getattr(node, "sort_y", 0.0), 1)
    if sx is None:
        bad.append("sort_x")
    if sy is None:
        bad.append("sort_y")
    return pt_out, [w_safe, h_safe], bad


_MASKED_PW_RE = re.compile(r"^protetto, (?:vuoto|\d+ caratter[ei])$")


def redact_edit_text(text: str, is_password: bool = False) -> str:
    """Mask typed editbox content before writing diagnostic logs or snapshots."""
    if not text:
        return ""
    if is_password and _MASKED_PW_RE.match(text):
        return text
    return f"[redatto, {len(text)} caratteri]"


def _sanitize_json_value(val: Any) -> Any:
    """Recursively replace non-finite floats with None so json.dumps(allow_nan=False) cannot fail."""
    if isinstance(val, float):
        return _safe_float(val, 4)
    if isinstance(val, dict):
        return {str(k): _sanitize_json_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_sanitize_json_value(v) for v in val]
    return val


def redact_summary_text(scr: ScreenDialog) -> str:
    """Mask any embedded editbox text inside ScreenDialog.summary_text."""
    out = scr.summary_text or ""
    if not out:
        return ""
    tokens: list[str] = []
    for it in scr.all_items:
        if it.kind == WidgetKind.EDIT:
            for cand in (it.edit_text, it.edit_raw_text):
                s = (cand or "").strip()
                if len(s) >= 3 and not (it.edit_is_password and _MASKED_PW_RE.match(s)):
                    tokens.append(s)
    if not tokens:
        return out
    pattern = re.compile("|".join(re.escape(t) for t in sorted(set(tokens), key=len, reverse=True)))
    return pattern.sub(lambda m: f"[redatto, {len(m.group(0))} caratteri]", out)


def _serialize_scroll_area(sa: ScrollAreaState | None) -> dict[str, Any] | None:
    if sa is None:
        return None
    return {
        "clip": [
            _safe_float(sa.clip_left, 1),
            _safe_float(sa.clip_top, 1),
            _safe_float(sa.clip_right, 1),
            _safe_float(sa.clip_bottom, 1),
        ],
        "v_value": _safe_float(sa.v_value, 2),
        "v_min": _safe_float(sa.v_min, 2),
        "v_max": _safe_float(sa.v_max, 2),
        "has_v_scroll": bool(sa.has_v_scroll),
        "h_value": _safe_float(sa.h_value, 2),
        "h_min": _safe_float(sa.h_min, 2),
        "h_max": _safe_float(sa.h_max, 2),
        "has_h_scroll": bool(sa.has_h_scroll),
    }


@dataclass(frozen=True)
class CaptureResult:
    """Result returned by DiagnosticSessionManager.save_capture."""

    seq: int
    file_path: str
    session_dir: str
    announcement: str
    capture_status: str = "completa"
    index_error: str = ""
    used_fallback_dir: bool = False


@dataclass(frozen=True)
class NoteAttachResult:
    """Result returned by DiagnosticSessionManager.attach_note."""

    ok: bool
    seq: int
    file_path: str
    announcement: str
    error: str = ""


def _sanitize_linear_text(text: str) -> str:
    """Strip directional arrows and pipes so markdown indices stay NVDA-linear."""
    out = (text or "").strip()
    out = out.replace("<->", " tra ").replace("->", " verso ").replace("<-", " da ").replace("=>", " quindi ")
    out = out.replace("\u2192", " verso ").replace("\u2190", " da ").replace("\u2194", " tra ").replace("\u21d2", " quindi ")
    out = out.replace("|", ",")
    return " ".join(out.split())


def _truncate(text: str, max_len: int = 70) -> str:
    cleaned = _sanitize_linear_text(text)
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len - 3].rsplit(" ", 1)[0].strip(" ,.;:")
    return (cut or cleaned[: max_len - 3]) + "..."


def _short_stage_error_reason(stage_errors: list[dict[str, Any]] | None) -> str:
    if not stage_errors:
        return "errore parziale"
    first = stage_errors[0]
    stage = str(first.get("stage") or "")
    msg = str(first.get("message") or "").lower()
    if "classify" in stage or "sort" in msg or "nan" in msg:
        return "errore di classificazione"
    if stage == "read_snapshot":
        return "errore lettura snapshot"
    return _truncate(str(first.get("error_type") or stage or "errore parziale"), 48)


class DiagnosticSessionManager:
    """Manages per-PID diagnostic folders, dual-track history, staged snapshots, notes, and linear indices."""

    def __init__(
        self,
        *,
        addon_version: str = ADDON_VERSION,
        max_events: int = 60,
        max_commands: int = 30,
        now_fn: Callable[[], datetime] | None = None,
        on_event: Callable[[str, str], None] | None = None,
    ) -> None:
        self._addon_version = addon_version
        self._now_fn = now_fn or (lambda: datetime.now().astimezone())
        self._on_event = on_event
        self._lock = threading.RLock()
        self._events: deque[dict[str, Any]] = deque(maxlen=max(1, max_events))
        self._commands: deque[dict[str, Any]] = deque(maxlen=max(1, max_commands))
        self._event_seq: int = 0
        self._cmd_seq: int = 0
        self._active_cmd_id: int = 0
        self._last_capture_event_seq: int = 0
        self._session_pid: int | None = None
        self._session_dir: Path | None = None
        self._session_started_str: str = ""
        self._counter: int = 0
        self._entries: list[dict[str, Any]] = []
        self._last_capture_meta: dict[str, Any] | None = None
        self._session_env_meta: dict[str, Any] = {}

    def _emit_event(self, kind: str, detail: str) -> None:
        cb = self._on_event
        if cb is None:
            return
        try:
            cb(kind, detail)
        except Exception:
            pass

    def begin_command(
        self,
        action: str,
        *,
        gesture: str = "",
        screen_key: str = "",
        zone_title: str = "",
        item_label: str = "",
        item_name: str = "",
        item_index: int | None = None,
    ) -> int:
        """Record a user command BEFORE execution and bind subsequent events to its cmd_id."""
        now = self._now_fn()
        ts = now.strftime("%H:%M:%S.") + f"{now.microsecond // 1000:03d}"
        clean_action = _sanitize_linear_text(action) or "unknown"
        clean_gesture = _sanitize_linear_text(gesture)
        clean_screen = _sanitize_linear_text(screen_key) or "mappa"
        with self._lock:
            self._cmd_seq += 1
            cmd_id = self._cmd_seq
            cmd_entry: dict[str, Any] = {
                "cmd_id": cmd_id,
                "ts": ts,
                "action": clean_action,
                "gesture": clean_gesture,
                "screen_key": clean_screen,
                "zone_title": _truncate(zone_title, 70),
                "item_label": _truncate(item_label, 90),
                "item_name": _sanitize_linear_text(item_name),
                "item_index": item_index,
                "outcome": "in_corso",
                "outcome_detail": "",
                "speeches": [],
            }
            self._commands.append(cmd_entry)
            self._active_cmd_id = cmd_id
            self._event_seq += 1
            ev_detail = f"{clean_action} ({clean_screen})"
            if clean_gesture:
                ev_detail = f"{ev_detail} [{clean_gesture}]"
            self._events.append(
                {
                    "seq": self._event_seq,
                    "ts": ts,
                    "kind": "action",
                    "detail": ev_detail[:220],
                    "cmd_id": cmd_id,
                }
            )
        self._emit_event("action", ev_detail[:220])
        return cmd_id

    def finish_command(self, cmd_id: int, *, outcome: str, detail: str = "") -> None:
        """Finalize synchronous dispatch outcome for cmd_id and clear active command binding."""
        clean_outcome = _sanitize_linear_text(outcome) or "annunciato"
        clean_detail = _sanitize_linear_text(detail)[:160]
        with self._lock:
            for cmd in reversed(self._commands):
                if cmd.get("cmd_id") == cmd_id:
                    cmd["outcome"] = clean_outcome
                    if clean_detail:
                        cmd["outcome_detail"] = clean_detail
                    break
            if self._active_cmd_id == cmd_id:
                self._active_cmd_id = 0
        self._emit_event("action_outcome", f"cmd={cmd_id} {clean_outcome} {clean_detail}".strip())

    def update_command_outcome(self, cmd_id: int, *, outcome: str, detail: str = "") -> None:
        """Update outcome asynchronously when C-06 pending verification resolves."""
        if cmd_id <= 0:
            return
        now = self._now_fn()
        ts = now.strftime("%H:%M:%S.") + f"{now.microsecond // 1000:03d}"
        clean_outcome = _sanitize_linear_text(outcome) or "indeterminato"
        clean_detail = _sanitize_linear_text(detail)[:160]
        with self._lock:
            for cmd in reversed(self._commands):
                if cmd.get("cmd_id") == cmd_id:
                    cmd["outcome"] = clean_outcome
                    cmd["outcome_ts"] = ts
                    if clean_detail:
                        cmd["outcome_detail"] = clean_detail
                    break
        self._emit_event("c06_outcome", f"cmd={cmd_id} {clean_outcome} {clean_detail}".strip())

    def record_event(self, kind: str, detail: str, *, cmd_id: int | None = None) -> None:
        """Append a diagnostic black-box event (speech, action, transition, C-06, poll_error)."""
        clean_detail = _sanitize_linear_text(detail)
        if not clean_detail:
            return
        now = self._now_fn()
        ts = now.strftime("%H:%M:%S.") + f"{now.microsecond // 1000:03d}"
        with self._lock:
            eff_cmd_id = self._active_cmd_id if cmd_id is None else int(cmd_id)
            self._event_seq += 1
            ev: dict[str, Any] = {
                "seq": self._event_seq,
                "ts": ts,
                "kind": kind,
                "detail": clean_detail[:220],
            }
            if eff_cmd_id > 0:
                ev["cmd_id"] = eff_cmd_id
            self._events.append(ev)
            if kind == "speech" and eff_cmd_id > 0:
                for cmd in reversed(self._commands):
                    if cmd.get("cmd_id") == eff_cmd_id:
                        speeches = cmd.get("speeches")
                        if isinstance(speeches, list) and len(speeches) < 5:
                            speeches.append(clean_detail[:180])
                        break
        self._emit_event(kind, clean_detail[:220])

    def recent_events(self) -> list[dict[str, Any]]:
        """Return shallow copy of recorded black-box events without internal seq."""
        with self._lock:
            out: list[dict[str, Any]] = []
            for ev in self._events:
                item: dict[str, Any] = {"ts": ev["ts"], "kind": ev["kind"], "detail": ev["detail"]}
                if ev.get("cmd_id"):
                    item["cmd_id"] = int(ev["cmd_id"])
                out.append(item)
            return out

    def recent_commands(self) -> list[dict[str, Any]]:
        """Return copy of recent structured command records with linked speeches and outcomes."""
        with self._lock:
            out: list[dict[str, Any]] = []
            for cmd in self._commands:
                copy_cmd = dict(cmd)
                copy_cmd["speeches"] = list(cmd.get("speeches") or ())
                out.append(copy_cmd)
            return out

    def has_capture(self) -> bool:
        with self._lock:
            return self._last_capture_meta is not None

    def last_capture_seq(self) -> int:
        with self._lock:
            if self._last_capture_meta is None:
                return 0
            return int(self._last_capture_meta.get("seq", 0) or 0)

    def _prepare_session_dir(self, base_dir: str, pid: int, now: datetime) -> Path:
        if self._session_pid is not None and pid != self._session_pid:
            self._session_dir = None
            self._counter = 0
            self._entries = []
            self._last_capture_meta = None
            self._session_env_meta = {}
            self._last_capture_event_seq = self._event_seq
        self._session_pid = pid
        if self._session_dir is None:
            stamp = now.strftime("%Y%m%d_%H%M%S")
            folder_name = f"sessione_{stamp}_v{self._addon_version}_pid{pid}"
            target = Path(base_dir) / "sessioni" / folder_name
            suffix = 1
            while target.exists() and any(target.iterdir()):
                suffix += 1
                target = Path(base_dir) / "sessioni" / f"{folder_name}_{suffix}"
            target.mkdir(parents=True, exist_ok=True)
            self._session_dir = target
            self._session_started_str = now.strftime("%Y-%m-%d %H:%M:%S")
        return self._session_dir

    @staticmethod
    def _serialize_screens(snap: UISnapshot) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for s in snap.screens:
            zones_out: list[dict[str, Any]] = []
            for z in s.zones:
                items_out: list[dict[str, Any]] = []
                for it in z.items:
                    pt_out, size_out, bad_coords = _collect_node_coords(it)
                    it_dict: dict[str, Any] = {
                        "widget_id": hex(it.widget_id),
                        "name": it.name,
                        "class_name": it.class_name,
                        "kind": it.kind.value,
                        "label": it.label,
                        "enabled": it.enabled,
                        "selected": it.selected,
                        "interactive": it.interactive,
                        "edit_text": redact_edit_text(it.edit_text, it.edit_is_password)
                        if (it.kind == WidgetKind.EDIT or it.edit_text)
                        else "",
                        "edit_caret_pos": it.edit_caret_pos if it.kind == WidgetKind.EDIT else 0,
                        "edit_sel_start": it.edit_sel_start if it.kind == WidgetKind.EDIT else 0,
                        "edit_sel_len": it.edit_sel_len if it.kind == WidgetKind.EDIT else 0,
                        "edit_has_escape_cb": it.edit_has_escape_cb if it.kind == WidgetKind.EDIT else False,
                        "edit_is_password": it.edit_is_password if it.kind == WidgetKind.EDIT else False,
                        "progress_val": _safe_float(it.progress_val, 3),
                        "is_dropdown_option": it.is_dropdown_option,
                        "shortcut_hint": it.shortcut_hint,
                        "dropdown_open": it.dropdown_open,
                        "has_native_focus": it.has_native_focus,
                        "scroll_area": _serialize_scroll_area(it.scroll_area),
                        "point": pt_out,
                        "size": size_out,
                        "path": it.path,
                    }
                    if bad_coords:
                        it_dict["non_finite_coords"] = bad_coords
                    items_out.append(it_dict)
                zones_out.append(
                    {
                        "key": z.key,
                        "title": z.title,
                        "scrollable": z.scrollable,
                        "items": items_out,
                    }
                )
            out.append(
                {
                    "dialog_id": hex(s.dialog_id),
                    "screen_key": s.screen_key,
                    "title": s.title,
                    "is_modal": s.is_modal,
                    "summary_text": redact_summary_text(s),
                    "window_rect": _safe_rect(s.window_rect),
                    "active_shortcuts": list(s.active_shortcuts),
                    "narrative_texts": list(s.narrative_texts),
                    "zones": zones_out,
                }
            )
        return out

    @staticmethod
    def _serialize_raw_containers(
        raw_containers: tuple[RawContainer, ...],
        include_hud: bool,
    ) -> list[dict[str, Any]]:
        visible_non_hud = [
            c
            for c in raw_containers
            if c.layer_name not in _SKIP_LAYERS
            and c.root_name != "layer_hbox"
            and c.root_name not in _HUD_ROOTS
            and c.layer_name not in ("hud_layer", "bottom", "bottom_bottom")
        ]
        should_include_hud = include_hud or not visible_non_hud
        selected_containers: list[RawContainer] = []
        for c in raw_containers:
            if c.layer_name in _SKIP_LAYERS or c.root_name == "layer_hbox":
                continue
            is_hud = c.root_name in _HUD_ROOTS or c.layer_name in ("hud_layer", "bottom", "bottom_bottom")
            if is_hud and not should_include_hud:
                continue
            selected_containers.append(c)

        result: list[dict[str, Any]] = []
        for c in selected_containers:
            nodes_out: list[dict[str, Any]] = []
            for n in c.nodes:
                eff_pw = is_password_edit_node(n)
                pt_out, size_out, bad_coords = _collect_node_coords(n)
                n_dict: dict[str, Any] = {
                    "widget_id": hex(n.widget_id),
                    "name": n.name,
                    "class_name": n.class_name,
                    "kind": n.kind.value,
                    "label": n.label,
                    "enabled": n.enabled,
                    "selected": n.selected,
                    "interactive": n.interactive,
                    "edit_text": redact_edit_text(n.edit_text, eff_pw)
                    if (n.kind == WidgetKind.EDIT or n.edit_text)
                    else "",
                    "edit_caret_pos": n.edit_caret_pos if n.kind == WidgetKind.EDIT else 0,
                    "edit_sel_start": n.edit_sel_start if n.kind == WidgetKind.EDIT else 0,
                    "edit_sel_len": n.edit_sel_len if n.kind == WidgetKind.EDIT else 0,
                    "edit_has_escape_cb": n.edit_has_escape_cb if n.kind == WidgetKind.EDIT else False,
                    "edit_is_password": eff_pw if n.kind == WidgetKind.EDIT else False,
                    "progress_val": _safe_float(n.progress_val, 3),
                    "is_dropdown_option": n.is_dropdown_option,
                    "shortcut_hint": n.shortcut_hint,
                    "dropdown_open": n.dropdown_open,
                    "has_native_focus": n.has_native_focus,
                    "scroll_area": _serialize_scroll_area(n.scroll_area),
                    "point": pt_out,
                    "size": size_out,
                    "path": n.path,
                }
                if bad_coords:
                    n_dict["non_finite_coords"] = bad_coords
                nodes_out.append(n_dict)
            result.append(
                {
                    "container_id": hex(c.container_id),
                    "layer_name": c.layer_name,
                    "root_name": c.root_name,
                    "window_rect": _safe_rect(c.window_rect),
                    "active_shortcuts": list(c.active_shortcuts),
                    "nodes": nodes_out,
                }
            )
        return result

    @staticmethod
    def _write_utf8_crlf_atomic(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        payload = normalized.encode("utf-8")
        tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
        try:
            tmp_path.write_bytes(payload)
            os.replace(tmp_path, path)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
            raise

    @staticmethod
    def _dump_json(data: Any) -> str:
        return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"

    def _merge_session_env_meta(self, env_meta: dict[str, Any] | None) -> None:
        if not isinstance(env_meta, dict) or not env_meta:
            return
        for key in (
            "machine_name",
            "os_version",
            "cpu_arch",
            "nvda_version",
            "ck3_install_drive",
            "game_version",
            "schema_version",
        ):
            val = env_meta.get(key)
            if val not in (None, ""):
                self._session_env_meta[key] = _sanitize_json_value(val)

    def _write_indices(self, session_dir: Path, pid: int) -> None:
        machine_name = _sanitize_linear_text(str(self._session_env_meta.get("machine_name") or ""))
        os_version = _sanitize_linear_text(str(self._session_env_meta.get("os_version") or ""))
        cpu_arch = _sanitize_linear_text(str(self._session_env_meta.get("cpu_arch") or ""))
        nvda_version = _sanitize_linear_text(str(self._session_env_meta.get("nvda_version") or ""))
        ck3_drive = _sanitize_linear_text(str(self._session_env_meta.get("ck3_install_drive") or ""))
        game_version = _sanitize_linear_text(str(self._session_env_meta.get("game_version") or ""))
        json_idx_payload = {
            "session_dir": str(session_dir),
            "started_local": self._session_started_str,
            "addon_version": self._addon_version,
            "pid": pid,
            "machine_name": machine_name,
            "os_version": os_version,
            "cpu_arch": cpu_arch,
            "nvda_version": nvda_version,
            "ck3_install_drive": ck3_drive,
            "game_version": game_version,
            "captures_count": len(self._entries),
            "captures": list(self._entries),
        }
        self._write_utf8_crlf_atomic(
            session_dir / "indice_sessione.json",
            self._dump_json(json_idx_payload),
        )

        lines: list[str] = [
            f"# Indice Diagnostico Sessione: {session_dir.name}",
            "",
            f"- **Avvio Sessione**: {self._session_started_str}",
            f"- **Versione Add-on**: {self._addon_version}",
            f"- **PID CK3**: {pid}",
        ]
        if machine_name:
            lines.append(f"- **Macchina**: {machine_name}")
        if os_version:
            sys_line = f"{os_version} ({cpu_arch})" if cpu_arch else os_version
            lines.append(f"- **Sistema**: {sys_line}")
        if nvda_version:
            lines.append(f"- **Versione NVDA**: {nvda_version}")
        if game_version:
            lines.append(f"- **Versione CK3**: {game_version}")
        if ck3_drive:
            lines.append(f"- **Unità Installazione CK3**: {ck3_drive}")
        lines.extend(
            [
                f"- **Segnalazioni Raccolte**: {len(self._entries)}",
                "",
                "## Elenco Cronologico Segnalazioni",
                "",
            ]
        )
        for ent in self._entries:
            scr_t = _sanitize_linear_text(str(ent.get("screen_title") or "Mappa e HUD"))
            z_t = _sanitize_linear_text(str(ent.get("zone_title") or ""))
            it_l = _truncate(str(ent.get("item_label") or ""), 70)
            to_txt = _sanitize_linear_text(str(ent.get("last_c06_timeout") or ""))
            fname = str(ent.get("file_name") or "")
            c_status = str(ent.get("capture_status") or "completa")
            status_tag = " [parziale]" if c_status == "parziale" else ""
            lines.append(f"### Segnalazione {ent['seq']:03d} ({ent['time_local']}){status_tag} - {scr_t}")
            lines.append(f"- **File**: `{fname}`")
            lines.append(f"- **Esito Cattura**: {c_status}")
            scr_key_clean = _sanitize_linear_text(str(ent.get("screen_key") or "mappa_hud"))
            lines.append(f"- **Chiave Schermata**: `{scr_key_clean}`")
            if z_t:
                lines.append(f"- **Zona Attiva**: {z_t}")
            if it_l:
                lines.append(f"- **Voce Focalizzata**: {it_l}")
            last_act = _sanitize_linear_text(str(ent.get("last_action") or ""))
            last_out = _sanitize_linear_text(str(ent.get("last_action_outcome") or ""))
            if last_act:
                act_line = f"{last_act} (esito: {last_out})" if last_out else last_act
                lines.append(f"- **Ultima Azione**: {act_line}")
            note_ex = _sanitize_linear_text(str(ent.get("note_excerpt") or ""))
            if note_ex:
                lines.append(f"- **Nota**: {note_ex}")
            if ent.get("hud_summary"):
                lines.append(f"- **Riepilogo HUD**: {_sanitize_linear_text(str(ent['hud_summary']))}")
            err_sum = _sanitize_linear_text(str(ent.get("stage_errors_summary") or ""))
            if err_sum:
                lines.append(f"- **Errore Cattura**: {err_sum}")
            if to_txt:
                lines.append(f"- **Ultimo Timeout C-06 Rilevato**: {to_txt}")
            lines.append("")

        self._write_utf8_crlf_atomic(session_dir / "indice_sessione.md", "\n".join(lines))

    def _update_indices(self, session_dir: Path, pid: int, summary_entry: dict[str, Any]) -> None:
        self._entries.append(summary_entry)
        self._write_indices(session_dir, pid)

    def save_capture(
        self,
        *,
        base_dir: str,
        full_snapshot: UISnapshot,
        focus_state: dict[str, Any],
        live_tooltip: str,
        raw_containers: tuple[RawContainer, ...] = (),
        perf_stats: dict[str, Any] | None = None,
        world_state: dict[str, Any] | None = None,
        capture_status: str = "completa",
        stage_errors: list[dict[str, Any]] | None = None,
        focus_is_stale: bool = False,
        focus_age_ms: int | None = None,
        raw_containers_stale: bool = False,
        last_poll_error: dict[str, Any] | None = None,
        env_meta: dict[str, Any] | None = None,
        pending_action: dict[str, Any] | None = None,
        fallback_dir: str = "",
    ) -> CaptureResult:
        """Save a timestamped, atomically written, indexed capture in the active PID session folder."""
        now = self._now_fn()
        pid = int(full_snapshot.pid or 0)
        norm_status = capture_status if capture_status in ("completa", "parziale") else "completa"
        stage_err_list = list(stage_errors) if stage_errors else []
        with self._lock:
            prev_session_dir = self._session_dir
            prev_session_pid = self._session_pid
            prev_started = self._session_started_str
            used_fallback = False

            try:
                session_dir = self._prepare_session_dir(base_dir, pid, now)
                seq = self._counter + 1
                file_name, raw_key, payload = self._build_capture_payload(
                    seq=seq,
                    now=now,
                    pid=pid,
                    full_snapshot=full_snapshot,
                    focus_state=focus_state,
                    live_tooltip=live_tooltip,
                    raw_containers=raw_containers,
                    perf_stats=perf_stats,
                    world_state=world_state,
                    norm_status=norm_status,
                    stage_err_list=stage_err_list,
                    focus_is_stale=focus_is_stale,
                    focus_age_ms=focus_age_ms,
                    raw_containers_stale=raw_containers_stale,
                    last_poll_error=last_poll_error,
                    env_meta=env_meta,
                    pending_action=pending_action,
                )
                out_path = session_dir / file_name
                self._write_utf8_crlf_atomic(out_path, self._dump_json(payload))
            except OSError:
                fb = (fallback_dir or "").strip()
                if not fb or os.path.normcase(os.path.abspath(fb)) == os.path.normcase(os.path.abspath(base_dir)):
                    self._session_dir = prev_session_dir
                    self._session_pid = prev_session_pid
                    self._session_started_str = prev_started
                    raise
                self._session_dir = None
                try:
                    session_dir = self._prepare_session_dir(fb, pid, now)
                    seq = self._counter + 1
                    file_name, raw_key, payload = self._build_capture_payload(
                        seq=seq,
                        now=now,
                        pid=pid,
                        full_snapshot=full_snapshot,
                        focus_state=focus_state,
                        live_tooltip=live_tooltip,
                        raw_containers=raw_containers,
                        perf_stats=perf_stats,
                        world_state=world_state,
                        norm_status=norm_status,
                        stage_err_list=stage_err_list,
                        focus_is_stale=focus_is_stale,
                        focus_age_ms=focus_age_ms,
                        raw_containers_stale=raw_containers_stale,
                        last_poll_error=last_poll_error,
                        env_meta=env_meta,
                        pending_action=pending_action,
                    )
                    out_path = session_dir / file_name
                    self._write_utf8_crlf_atomic(out_path, self._dump_json(payload))
                    used_fallback = True
                except Exception:
                    self._session_dir = prev_session_dir
                    self._session_pid = prev_session_pid
                    self._session_started_str = prev_started
                    raise

            self._counter = seq
            self._merge_session_env_meta(env_meta)
            events_raw = list(self._events)
            last_timeout = next(
                (
                    f"({ev['ts']}) {ev['detail']}"
                    for ev in reversed(events_raw)
                    if ev.get("kind") == "c06_timeout" and int(ev.get("seq", 0)) > self._last_capture_event_seq
                ),
                "",
            )
            self._last_capture_event_seq = self._event_seq
            self._last_capture_meta = {
                "seq": seq,
                "file_path": str(out_path),
                "session_dir": str(session_dir),
                "pid": pid,
            }

            screen_title = str(focus_state.get("screen_title") or "")
            if not screen_title and full_snapshot.active_screen is not None:
                screen_title = full_snapshot.active_screen.title
            if not screen_title:
                screen_title = "Mappa e HUD" if full_snapshot.status == ProviderStatus.READY else full_snapshot.status.value
            zone_title = str(focus_state.get("zone_title") or "")
            item_label = str(focus_state.get("resolved_label") or focus_state.get("item_label") or "")

            last_cmd = self._commands[-1] if self._commands else None
            last_action_str = ""
            last_action_outcome = ""
            if last_cmd is not None:
                last_action_str = str(last_cmd.get("action") or "")
                if last_cmd.get("gesture"):
                    last_action_str = f"{last_action_str} [{last_cmd['gesture']}]"
                last_action_outcome = str(last_cmd.get("outcome") or "")

            err_summary = "; ".join(
                f"{e.get('stage')}: {e.get('error_type')} ({_truncate(str(e.get('message') or ''), 60)})"
                for e in stage_err_list
            )

            summary_entry = {
                "seq": seq,
                "file_name": file_name,
                "time_local": now.strftime("%H:%M:%S"),
                "capture_status": norm_status,
                "screen_key": raw_key,
                "screen_title": screen_title,
                "zone_title": zone_title,
                "item_label": item_label,
                "hud_summary": full_snapshot.version_banner,
                "last_action": last_action_str,
                "last_action_outcome": last_action_outcome,
                "note_excerpt": "",
                "has_note": False,
                "stage_errors_summary": err_summary,
                "last_c06_timeout": last_timeout,
            }
            index_error = ""
            try:
                self._update_indices(session_dir, pid, summary_entry)
            except Exception as idx_exc:
                index_error = f"{type(idx_exc).__name__}: {idx_exc}"

            if norm_status == "parziale":
                reason = _short_stage_error_reason(stage_err_list)
                announcement = f"Segnalazione {seq} parziale: {reason}"
            else:
                short_item = _truncate(item_label, 70)
                if short_item:
                    announcement = f"Segnalazione {seq} salvata: {screen_title}, voce {short_item}"
                else:
                    announcement = f"Segnalazione {seq} salvata: {screen_title}"
            if used_fallback:
                announcement += ", salvata in cartella locale"
            if index_error:
                announcement += ", indice non aggiornato"

            return CaptureResult(
                seq=seq,
                file_path=str(out_path),
                session_dir=str(session_dir),
                announcement=announcement,
                capture_status=norm_status,
                index_error=index_error,
                used_fallback_dir=used_fallback,
            )

    def _build_capture_payload(
        self,
        *,
        seq: int,
        now: datetime,
        pid: int,
        full_snapshot: UISnapshot,
        focus_state: dict[str, Any],
        live_tooltip: str,
        raw_containers: tuple[RawContainer, ...],
        perf_stats: dict[str, Any] | None,
        world_state: dict[str, Any] | None,
        norm_status: str,
        stage_err_list: list[dict[str, Any]],
        focus_is_stale: bool,
        focus_age_ms: int | None,
        raw_containers_stale: bool,
        last_poll_error: dict[str, Any] | None,
        env_meta: dict[str, Any] | None,
        pending_action: dict[str, Any] | None,
    ) -> tuple[str, str, dict[str, Any]]:
        raw_key = str(focus_state.get("active_screen_key") or "")
        if not raw_key and full_snapshot.active_screen is not None:
            raw_key = full_snapshot.active_screen.screen_key
        if not raw_key:
            raw_key = "mappa_hud" if full_snapshot.status == ProviderStatus.READY else full_snapshot.status.value
        safe_key = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_key).strip("_")[:48] or "mappa_hud"
        file_name = f"{seq:03d}_{now.strftime('%H%M%S')}_{safe_key}.json"

        events_copy = self.recent_events()
        commands_copy = self.recent_commands()
        include_hud = bool(focus_state.get("hud_mode")) or raw_key in (
            "hud_panel",
            "message_feed_panel",
            "action_items",
        )
        payload = {
            "meta": {
                "seq": seq,
                "timestamp_local": now.strftime("%Y-%m-%d %H:%M:%S"),
                "addon_version": self._addon_version,
                "pid": pid,
                "status": full_snapshot.status.value,
                "capture_status": norm_status,
                "stage_errors": stage_err_list,
                "focus_is_stale": bool(focus_is_stale),
                "focus_age_ms": focus_age_ms,
                "raw_containers_stale": bool(raw_containers_stale),
                "env_meta": _sanitize_json_value(dict(env_meta)) if env_meta else {},
                "note": "",
                "note_timestamp_local": "",
                "error_detail": full_snapshot.error_detail,
                "viewport": [full_snapshot.viewport_w, full_snapshot.viewport_h],
                "scale": _safe_float(full_snapshot.scale, 3) or 1.0,
                "hud_summary": full_snapshot.version_banner,
                "toast_text": full_snapshot.toast_text,
                "alert_count": full_snapshot.alert_count,
                "map_pins_count": len(full_snapshot.map_pins),
                "feed_messages_count": len(full_snapshot.feed_messages),
                "perf_stats": _sanitize_json_value(dict(perf_stats)) if perf_stats else {},
            },
            "focus_state": _sanitize_json_value(focus_state),
            "live_context": {
                "live_tooltip": _sanitize_linear_text(live_tooltip),
                "recent_commands": commands_copy,
                "recent_events": events_copy,
                "last_poll_error": _sanitize_json_value(dict(last_poll_error)) if last_poll_error else None,
                "pending_action": _sanitize_json_value(dict(pending_action)) if pending_action else None,
                "feed_messages": list(full_snapshot.feed_messages[:15]),
                "world_state": _sanitize_json_value(dict(world_state)) if world_state else {},
                "map_pins_sample": [
                    {
                        "label": mp.label,
                        "name": mp.name,
                        "point": [_safe_float(mp.client_point.x, 1), _safe_float(mp.client_point.y, 1)]
                        if mp.client_point
                        else None,
                    }
                    for mp in full_snapshot.map_pins[:20]
                ],
            },
            "screens": self._serialize_screens(full_snapshot),
            "raw_containers": self._serialize_raw_containers(raw_containers, include_hud=include_hud),
        }
        return file_name, raw_key, payload

    def attach_note(
        self,
        note_text: str,
        *,
        seq: int | None = None,
        env_meta: dict[str, Any] | None = None,
    ) -> NoteAttachResult:
        """Attach an optional player note (max 1200 chars) to the latest or specified capture."""
        norm = str(note_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if len(norm) > MAX_NOTE_LENGTH:
            norm = norm[:MAX_NOTE_LENGTH].rstrip()
        if not norm:
            cur_seq = self.last_capture_seq() if seq is None else int(seq)
            return NoteAttachResult(
                ok=False,
                seq=cur_seq,
                file_path="",
                announcement="Nota vuota, nessuna modifica salvata.",
                error="empty_note",
            )

        now = self._now_fn()
        with self._lock:
            target_meta = self._last_capture_meta
            if seq is not None and self._session_dir is not None:
                found = next((e for e in self._entries if int(e.get("seq", 0)) == int(seq)), None)
                if found is not None:
                    target_meta = {
                        "seq": int(found["seq"]),
                        "file_path": str(self._session_dir / str(found["file_name"])),
                        "session_dir": str(self._session_dir),
                        "pid": int(self._session_pid or 0),
                    }
            if target_meta is None:
                return NoteAttachResult(
                    ok=False,
                    seq=0,
                    file_path="",
                    announcement="Nessuna segnalazione disponibile in questa sessione.",
                    error="no_capture",
                )

            target_seq = int(target_meta["seq"])
            target_path = Path(str(target_meta["file_path"]))
            session_dir = Path(str(target_meta["session_dir"]))
            pid = int(target_meta.get("pid") or self._session_pid or 0)

            try:
                raw_data = json.loads(target_path.read_text(encoding="utf-8"))
                meta = raw_data.setdefault("meta", {})
                if isinstance(env_meta, dict) and env_meta:
                    existing_env = meta.get("env_meta")
                    if not isinstance(existing_env, dict):
                        existing_env = {}
                        meta["env_meta"] = existing_env
                    for k, v in env_meta.items():
                        if k not in existing_env or existing_env.get(k) in (None, ""):
                            existing_env[str(k)] = _sanitize_json_value(v)
                    self._merge_session_env_meta(existing_env)
                meta["note"] = norm
                meta["note_timestamp_local"] = now.strftime("%Y-%m-%d %H:%M:%S")
                self._write_utf8_crlf_atomic(target_path, self._dump_json(raw_data))
            except Exception as exc:
                return NoteAttachResult(
                    ok=False,
                    seq=target_seq,
                    file_path=str(target_path),
                    announcement=f"Errore salvataggio nota nella segnalazione {target_seq}.",
                    error=f"{type(exc).__name__}: {exc}",
                )

            excerpt = _truncate(norm, 120)
            for ent in self._entries:
                if int(ent.get("seq", 0)) == target_seq:
                    ent["note_excerpt"] = excerpt
                    ent["has_note"] = True
                    break

            try:
                self._write_indices(session_dir, pid)
            except Exception as idx_exc:
                return NoteAttachResult(
                    ok=True,
                    seq=target_seq,
                    file_path=str(target_path),
                    announcement=f"Nota salvata nella segnalazione {target_seq}, indice non aggiornato",
                    error=f"{type(idx_exc).__name__}: {idx_exc}",
                )

            return NoteAttachResult(
                ok=True,
                seq=target_seq,
                file_path=str(target_path),
                announcement=f"Nota salvata nella segnalazione {target_seq}",
            )
