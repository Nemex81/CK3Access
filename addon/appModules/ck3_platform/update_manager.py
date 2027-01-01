# -*- coding: UTF-8 -*-
"""Async GitHub Releases updater and startup version announcer for CK3 Next Gen."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from typing import Callable
import urllib.error
from urllib.parse import urljoin
import urllib.request
import zipfile

from ..ck3_core.i18n import t
from ..ck3_core.update_model import (
    DEFAULT_UPDATE_REPO,
    MAX_ADDON_DOWNLOAD_BYTES,
    MAX_SINGLE_ZIP_ENTRY_BYTES,
    MAX_UNCOMPRESSED_ZIP_BYTES,
    ReleaseInfo,
    format_startup_banner,
    is_allowed_api_url,
    is_allowed_https_url,
    parse_github_release_payload,
    parse_sha256_for_asset,
    validate_addon_manifest_text,
)
from ..ck3_core.version import ADDON_VERSION

_USER_AGENT = f"CK3NextGen/{ADDON_VERSION} (NVDA Add-on Updater)"
_ACTIVE_UPDATE_DIALOG = None
_SHA256_STRICT_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")


def resolve_updater_state_path() -> Path:
    """Resolve fallback local JSON path storing ignored_update_version before S10.8 settings."""
    local_app = os.environ.get("LOCALAPPDATA") or ""
    if local_app:
        return Path(local_app) / "CK3NextGen" / "updater_state.json"
    return Path.home() / ".ck3_nextgen" / "updater_state.json"


def load_ignored_update_version(path: Path | None = None) -> str:
    """Load persisted ignored_update_version safely (returns empty string if absent/corrupt)."""
    target = path if path is not None else resolve_updater_state_path()
    try:
        if not target.is_file():
            return ""
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            val = data.get("ignored_update_version", "")
            return str(val).strip()[:64] if isinstance(val, str) else ""
    except Exception:
        return ""
    return ""


def save_ignored_update_version(version: str, path: Path | None = None) -> bool:
    """Persist ignored_update_version atomically as UTF-8 without BOM."""
    target = path if path is not None else resolve_updater_state_path()
    clean = str(version or "").strip()[:64]
    tmp_path: Path | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = (json.dumps({"ignored_update_version": clean}, indent=2) + "\n").replace("\n", "\r\n")
        fd, raw_tmp = tempfile.mkstemp(prefix=".updater_state_", suffix=".tmp", dir=str(target.parent))
        tmp_path = Path(raw_tmp)
        with os.fdopen(fd, "wb") as fp:
            fp.write(payload.encode("utf-8"))
        tmp_path.replace(target)
        return True
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
        return False


def _run_on_main(app, fn: Callable[[], None]) -> bool:
    try:
        import wx
    except Exception:
        fn()
        return True
    is_main = getattr(wx, "IsMainThread", None)
    call_after = getattr(wx, "CallAfter", None)
    if callable(is_main) and callable(call_after) and not is_main():
        try:
            call_after(fn)
        except Exception:
            # Fail-closed: never run wx/UI/speech/install callbacks directly on a worker thread.
            return False
        return True
    fn()
    return True


def _log_info(app, msg: str) -> None:
    def _emit() -> None:
        rlogger = getattr(app, "_runtime_logger", None)
        if rlogger is not None and hasattr(rlogger, "log_info"):
            try:
                rlogger.log_info("updater", msg)
            except Exception:
                pass

    _run_on_main(app, _emit)


def _log_warn(app, msg: str) -> None:
    def _emit() -> None:
        rlogger = getattr(app, "_runtime_logger", None)
        if rlogger is not None and hasattr(rlogger, "log_warning"):
            try:
                rlogger.log_warning("updater", msg)
            except Exception:
                pass

    _run_on_main(app, _emit)


def _say(app, msg: str, *, interrupt: bool = False) -> None:
    def _emit() -> None:
        if bool(getattr(app, "_terminated", False)):
            return
        sp = getattr(app, "_speech", None)
        if sp is not None and hasattr(sp, "say"):
            try:
                sp.say(msg, interrupt=interrupt)
            except Exception:
                pass

    _run_on_main(app, _emit)


def close_update_dialog() -> None:
    """Safely close any open update prompt dialog during AppModule termination."""
    global _ACTIVE_UPDATE_DIALOG
    dlg = _ACTIVE_UPDATE_DIALOG
    _ACTIVE_UPDATE_DIALOG = None
    if dlg is None:
        return
    try:
        import wx

        if hasattr(dlg, "IsModal") and dlg.IsModal():
            dlg.EndModal(wx.ID_NO)
        elif hasattr(dlg, "Close"):
            dlg.Close()
    except Exception:
        pass


def show_update_dialog(parent, current_version: str, release: ReleaseInfo, on_decision) -> None:
    """Show accessible Yes / No / Ignore wx.Dialog on the main wx thread."""
    global _ACTIVE_UPDATE_DIALOG
    if _ACTIVE_UPDATE_DIALOG is not None:
        try:
            _ACTIVE_UPDATE_DIALOG.Raise()
            _ACTIVE_UPDATE_DIALOG.SetFocus()
            return
        except Exception:
            _ACTIVE_UPDATE_DIALOG = None
    try:
        import wx
    except Exception:
        return
    dlg = wx.Dialog(parent, title=t("update.dialog.title"), style=wx.DEFAULT_DIALOG_STYLE | wx.STAY_ON_TOP)
    _ACTIVE_UPDATE_DIALOG = dlg
    choice = ["no"]
    try:
        sizer = wx.BoxSizer(wx.VERTICAL)
        summary = t("update.dialog.body", remote=release.version, current=current_version)
        txt = wx.StaticText(dlg, label=summary)
        txt.Wrap(460)
        sizer.Add(txt, 0, wx.ALL, 12)
        if release.release_notes:
            notes_lbl = wx.StaticText(dlg, label=t("update.dialog.notes"))
            sizer.Add(notes_lbl, 0, wx.LEFT | wx.RIGHT, 12)
            notes_ctrl = wx.TextCtrl(
                dlg,
                value=release.release_notes,
                style=wx.TE_MULTILINE | wx.TE_READONLY,
                size=(460, 120),
            )
            sizer.Add(notes_ctrl, 0, wx.ALL | wx.EXPAND, 12)

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        yes_btn = wx.Button(dlg, wx.ID_YES, label=t("update.btn.yes"))
        no_btn = wx.Button(dlg, wx.ID_NO, label=t("update.btn.no"))
        ign_btn = wx.Button(dlg, wx.ID_IGNORE, label=t("update.btn.ignore"))
        yes_btn.SetDefault()
        btn_row.Add(yes_btn, 0, wx.RIGHT, 8)
        btn_row.Add(no_btn, 0, wx.RIGHT, 8)
        btn_row.Add(ign_btn, 0)
        sizer.Add(btn_row, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
        dlg.SetSizerAndFit(sizer)

        def _finish(result: str, code: int) -> None:
            choice[0] = result
            dlg.EndModal(code)

        yes_btn.Bind(wx.EVT_BUTTON, lambda _e: _finish("yes", wx.ID_YES))
        no_btn.Bind(wx.EVT_BUTTON, lambda _e: _finish("no", wx.ID_NO))
        ign_btn.Bind(wx.EVT_BUTTON, lambda _e: _finish("ignore", wx.ID_IGNORE))
        dlg.Bind(
            wx.EVT_CHAR_HOOK,
            lambda evt: _finish("no", wx.ID_NO) if evt.GetKeyCode() == wx.WXK_ESCAPE else evt.Skip(),
        )
        yes_btn.SetFocus()
        dlg.CentreOnScreen()
        dlg.Raise()
        dlg.ShowModal()
    finally:
        if _ACTIVE_UPDATE_DIALOG is dlg:
            _ACTIVE_UPDATE_DIALOG = None
        dlg.Destroy()
    on_decision(choice[0])


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every redirect hop before urllib follows the Location header."""

    def __init__(self, validator: Callable[[str], bool]) -> None:
        super().__init__()
        self._validator = validator

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urljoin(req.full_url, str(newurl or ""))
        if not self._validator(resolved):
            raise urllib.error.HTTPError(
                resolved,
                code,
                "disallowed_redirect",
                headers,
                fp,
            )
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _http_get_bytes(
    url: str,
    *,
    timeout_sec: float,
    max_bytes: int,
    validator: Callable[[str], bool],
    accept: str = "*/*",
) -> bytes:
    if not validator(url):
        raise ValueError("disallowed_url")
    opener = urllib.request.build_opener(_SafeRedirectHandler(validator))
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": accept})
    with opener.open(req, timeout=timeout_sec) as resp:
        final_url = str(resp.geturl() or url)
        if not validator(final_url):
            raise ValueError("disallowed_redirect")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("payload_too_large")
            chunks.append(chunk)
    return b"".join(chunks)


def _is_unsafe_zip_member(name: str) -> bool:
    if not name or "\x00" in name:
        return True
    if "\\" in name or name.startswith("/") or name.startswith("//"):
        return True
    if _DRIVE_PREFIX_RE.match(name):
        return True
    parts = name.split("/")
    return any(part == ".." for part in parts)


def verify_downloaded_addon_zip(
    zip_path: Path,
    expected_version: str,
    expected_sha256: str,
) -> tuple[bool, str]:
    """Fail-closed verification of SHA-256, ZIP safety (traversal, symlinks, zip bomb) and manifest."""
    exp_hash = str(expected_sha256 or "").strip().lower()
    if not _SHA256_STRICT_RE.match(exp_hash):
        return (False, "missing_sha256")
    try:
        if not zip_path.exists():
            return (False, "missing_file")
        file_len = zip_path.stat().st_size
    except OSError:
        return (False, "missing_file")
    if file_len == 0:
        return (False, "empty_file")
    if file_len < 0 or file_len > MAX_ADDON_DOWNLOAD_BYTES:
        return (False, "download_too_large")
    digest = hashlib.sha256()
    try:
        with zip_path.open("rb") as zfp:
            read_total = 0
            while True:
                chunk = zfp.read(65536)
                if not chunk:
                    break
                read_total += len(chunk)
                if read_total > MAX_ADDON_DOWNLOAD_BYTES:
                    return (False, "download_too_large")
                digest.update(chunk)
    except OSError:
        return (False, "missing_file")
    actual = digest.hexdigest().lower()
    if actual != exp_hash:
        return (False, "sha256_mismatch")
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > 2048:
                return (False, "too_many_zip_entries")
            seen_names: set[str] = set()
            total_uncompressed = 0
            manifest_info = None
            manifest_raw = b""
            for info in infos:
                name = info.filename
                if _is_unsafe_zip_member(name):
                    return (False, "unsafe_zip_path")
                name_key = name.lower()
                if name_key in seen_names:
                    return (False, "duplicate_zip_entry")
                seen_names.add(name_key)
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    return (False, "zip_symlink_forbidden")
                if info.file_size < 0 or info.file_size > MAX_SINGLE_ZIP_ENTRY_BYTES:
                    return (False, "zip_entry_too_large")
                if name_key == "manifest.ini":
                    if info.file_size > 64 * 1024:
                        return (False, "manifest_too_large")
                    manifest_info = info
                # Stream-verify true decompressed size against forged ZIP headers.
                if not info.is_dir():
                    member_bytes = 0
                    chunks: list[bytes] | None = [] if name_key == "manifest.ini" else None
                    with zf.open(info, "r") as mf:
                        while True:
                            buf = mf.read(65536)
                            if not buf:
                                break
                            member_bytes += len(buf)
                            total_uncompressed += len(buf)
                            if member_bytes > MAX_SINGLE_ZIP_ENTRY_BYTES:
                                return (False, "zip_entry_too_large")
                            if total_uncompressed > MAX_UNCOMPRESSED_ZIP_BYTES:
                                return (False, "zip_bomb_detected")
                            if chunks is not None:
                                if member_bytes > 64 * 1024:
                                    return (False, "manifest_too_large")
                                chunks.append(buf)
                    if chunks is not None:
                        manifest_raw = b"".join(chunks)
            if manifest_info is None:
                return (False, "missing_manifest")
            manifest_txt = manifest_raw.decode("utf-8", errors="replace")
    except Exception as exc:
        return (False, f"bad_zip:{exc}")
    return validate_addon_manifest_text(manifest_txt, expected_version)


class UpdateManager:
    """Coordinates startup version banner, async GitHub release check and atomic NVDA install."""

    def __init__(
        self,
        app,
        *,
        repo: str = DEFAULT_UPDATE_REPO,
        current_version: str = ADDON_VERSION,
        timeout_sec: float = 4.5,
        on_ignore_version: Callable[[str], None] | None = None,
    ) -> None:
        self._app = app
        self._repo = repo
        self._current_version = current_version
        self._timeout_sec = float(timeout_sec)
        self._on_ignore_version = on_ignore_version
        self._cancelled = False
        self._started = False
        self._manual_check_running = False
        self._install_running = False
        self._deferred_release: ReleaseInfo | None = None
        self._lock = threading.Lock()

    def _is_active(self) -> bool:
        return not self._cancelled and not bool(getattr(self._app, "_terminated", False))

    def cancel(self) -> None:
        """Mark manager cancelled so background workers never emit UI or speech after terminate."""
        self._cancelled = True

    def start_startup_flow(self, *, check_updates: bool, ignored_version: str = "") -> None:
        """Announce add-on version once and optionally launch non-blocking GitHub release check."""
        with self._lock:
            if self._started or not self._is_active():
                return
            self._started = True
        if "unittest" in sys.modules:
            return
        banner = format_startup_banner(self._current_version)
        _say(self._app, banner, interrupt=False)
        _log_info(self._app, f"startup_banner={banner}")
        if not check_updates:
            return
        worker = threading.Thread(
            target=self._check_worker,
            args=(str(ignored_version or "").strip(), False),
            name="CK3NextGenUpdateCheck",
            daemon=True,
        )
        try:
            worker.start()
        except Exception as exc:
            _log_warn(self._app, f"update_check_spawn_failed={exc}")

    def check_now_interactive(self, *, ignored_version: str = "") -> None:
        """Trigger a user-requested update check announcing up-to-date or errors explicitly."""
        if not self._is_active():
            return
        with self._lock:
            if self._manual_check_running or self._install_running:
                return
            self._manual_check_running = True
            self._deferred_release = None
        _say(self._app, t("update.msg.checking"), interrupt=True)

        def _runner() -> None:
            try:
                self._check_worker(str(ignored_version or "").strip(), True)
            finally:
                with self._lock:
                    self._manual_check_running = False

        worker = threading.Thread(
            target=_runner,
            name="CK3NextGenManualUpdateCheck",
            daemon=True,
        )
        try:
            worker.start()
        except Exception as exc:
            with self._lock:
                self._manual_check_running = False
            _log_warn(self._app, f"update_manual_check_spawn_failed={exc}")

    def _check_worker(self, ignored_version: str, interactive: bool) -> None:
        api_url = f"https://api.github.com/repos/{self._repo}/releases/latest"
        try:
            raw = _http_get_bytes(
                api_url,
                timeout_sec=self._timeout_sec,
                max_bytes=512 * 1024,
                validator=is_allowed_api_url,
                accept="application/vnd.github+json",
            )
            payload = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            _log_warn(self._app, f"update_check_http={exc.code}")
            if interactive and self._is_active():
                key = "update.msg.repo_private" if exc.code in (403, 404) else "update.msg.unavailable"
                _say(self._app, t(key), interrupt=False)
            return
        except Exception as exc:
            _log_warn(self._app, f"update_check_error={exc}")
            if interactive and self._is_active():
                _say(self._app, t("update.msg.unavailable"), interrupt=False)
            return

        if not self._is_active():
            return

        release = parse_github_release_payload(payload, self._current_version)
        if release is None:
            if interactive:
                _say(self._app, t("update.msg.up_to_date", version=self._current_version), interrupt=False)
            return
        if not interactive and ignored_version and release.version == ignored_version:
            _log_info(self._app, f"update_ignored={release.version}")
            return

        if not release.sha256_url:
            _log_warn(self._app, "update_rejected=missing_sha256_url")
            if interactive:
                _say(self._app, t("update.msg.missing_sha"), interrupt=False)
            return

        _log_info(self._app, f"update_available={release.version}")
        _run_on_main(self._app, lambda: self._prompt_user(release))

    def flush_deferred_prompt(self, *, ignored_version: str = "", check_enabled: bool = True) -> None:
        """Show any update prompt deferred while Settings was open, honoring freshly saved preferences."""
        if not self._is_active():
            return
        with self._lock:
            rel = self._deferred_release
            self._deferred_release = None
        if rel is None:
            return
        if not check_enabled:
            _log_info(self._app, f"update_deferred_suppressed_disabled={rel.version}")
            return
        if ignored_version and rel.version == str(ignored_version).strip():
            _log_info(self._app, f"update_deferred_suppressed_ignored={rel.version}")
            return
        self._prompt_user(rel)

    def _prompt_user(self, release: ReleaseInfo) -> None:
        if not self._is_active():
            return
        try:
            from .settings_dialog import is_settings_dialog_open

            if is_settings_dialog_open():
                with self._lock:
                    self._deferred_release = release
                _log_info(self._app, f"update_prompt_deferred_settings_open={release.version}")
                return
        except Exception:
            pass
        parent = None
        try:
            import gui

            parent = getattr(gui, "mainFrame", None)
        except Exception:
            parent = None
        global _ACTIVE_UPDATE_DIALOG
        if _ACTIVE_UPDATE_DIALOG is not None:
            try:
                _ACTIVE_UPDATE_DIALOG.Raise()
                _ACTIVE_UPDATE_DIALOG.SetFocus()
                return
            except Exception:
                _ACTIVE_UPDATE_DIALOG = None
        pre_popup = getattr(parent, "prePopup", None) if parent is not None else None
        post_popup = getattr(parent, "postPopup", None) if parent is not None else None
        did_pre = False
        try:
            if callable(pre_popup):
                pre_popup()
                did_pre = True
            show_update_dialog(
                parent,
                self._current_version,
                release,
                lambda decision: self._handle_decision(release, decision),
            )
        finally:
            if did_pre and callable(post_popup):
                post_popup()

    def _handle_decision(self, release: ReleaseInfo, decision: str) -> None:
        if not self._is_active():
            return
        if decision == "ignore":
            saved = True
            try:
                if self._on_ignore_version is not None:
                    res = self._on_ignore_version(release.version)
                    if res is False:
                        saved = False
                else:
                    saved = bool(save_ignored_update_version(release.version))
            except Exception as exc:
                saved = False
                _log_warn(self._app, f"update_ignore_save_failed={exc}")
            if saved:
                _say(self._app, t("update.msg.ignored", version=release.version), interrupt=True)
            else:
                _log_warn(self._app, f"update_ignore_save_failed={release.version}")
                _say(self._app, t("update.msg.failed", reason="save_ignored_version"), interrupt=True)
            return
        if decision != "yes":
            return
        with self._lock:
            if self._install_running:
                return
            self._install_running = True
        _say(self._app, t("update.msg.downloading", version=release.version), interrupt=True)
        worker = threading.Thread(
            target=self._download_and_install_worker,
            args=(release,),
            name="CK3NextGenUpdateInstall",
            daemon=True,
        )
        try:
            worker.start()
        except Exception as exc:
            self._clear_install_running()
            _log_warn(self._app, f"update_install_spawn_failed={exc}")
            _say(self._app, t("update.msg.failed", reason=str(exc)), interrupt=True)

    def _clear_install_running(self) -> None:
        with self._lock:
            self._install_running = False

    def _download_and_install_worker(self, release: ReleaseInfo) -> None:
        if not release.sha256_url:
            self._clear_install_running()
            _log_warn(self._app, "update_rejected=missing_sha256_url")
            _say(self._app, t("update.msg.missing_sha"), interrupt=True)
            return
        tmp_path: Path | None = None
        try:
            sha_raw = _http_get_bytes(
                release.sha256_url,
                timeout_sec=10.0,
                max_bytes=64 * 1024,
                validator=is_allowed_https_url,
            )
            expected_sha = parse_sha256_for_asset(sha_raw.decode("utf-8", errors="replace"), release.asset_name)
            if not _SHA256_STRICT_RE.match(expected_sha):
                raise ValueError("invalid_sha256_file")

            addon_bytes = _http_get_bytes(
                release.download_url,
                timeout_sec=25.0,
                max_bytes=MAX_ADDON_DOWNLOAD_BYTES,
                validator=is_allowed_https_url,
            )
            fd, raw_tmp = tempfile.mkstemp(prefix="ck3_update_", suffix=".nvda-addon")
            tmp_path = Path(raw_tmp)
            with os.fdopen(fd, "wb") as fp:
                fp.write(addon_bytes)

            ok, reason = verify_downloaded_addon_zip(tmp_path, release.version, expected_sha)
            if not ok:
                raise ValueError(reason)
        except Exception as exc:
            self._clear_install_running()
            _log_warn(self._app, f"update_download_failed={exc}")
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass
            if self._is_active():
                _say(self._app, t("update.msg.failed", reason=str(exc)), interrupt=True)
            return

        if not self._is_active():
            self._clear_install_running()
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
            return

        installed_path = tmp_path
        if not _run_on_main(self._app, lambda: self._install_bundle_on_main(installed_path, release.version)):
            self._clear_install_running()
            _log_warn(self._app, "update_install_schedule_failed=main_thread_unavailable")
            try:
                installed_path.unlink(missing_ok=True)
            except Exception:
                pass

    def _install_bundle_on_main(self, bundle_path: Path, version: str) -> None:
        removed_existing: list[str] = []
        try:
            if not self._is_active():
                return
            import addonHandler  # type: ignore[import-not-found]
            import core  # type: ignore[import-not-found]

            _say(self._app, t("update.msg.installing"), interrupt=True)
            bundle = addonHandler.AddonBundle(str(bundle_path))
            target_name = str(bundle.manifest.get("name") or "ck3").strip().lower()
            get_addons = getattr(addonHandler, "getAvailableAddons", None) or getattr(addonHandler, "getRunningAddons", None)
            if callable(get_addons):
                for existing in list(get_addons()):
                    ex_name = str(getattr(existing, "name", "") or "").strip().lower()
                    if ex_name == target_name and not bool(getattr(existing, "isPendingInstall", False)):
                        existing.requestRemove()
                        removed_existing.append(ex_name)
            try:
                addonHandler.installAddonBundle(bundle)
            except Exception:
                if removed_existing:
                    state = getattr(addonHandler, "state", None)
                    rem_set = state.get("pendingRemovesSet") if isinstance(state, dict) else None
                    if isinstance(rem_set, set):
                        for ex_name in removed_existing:
                            rem_set.discard(ex_name)
                        save_fn = getattr(state, "save", None)
                        if callable(save_fn):
                            try:
                                save_fn()
                            except Exception:
                                pass
                raise
            _log_info(self._app, f"update_installed={version}")
            core.restart()
        except Exception as exc:
            _log_warn(self._app, f"update_install_failed={exc}")
            _say(self._app, t("update.msg.failed", reason=str(exc)), interrupt=True)
        finally:
            self._clear_install_running()
            try:
                bundle_path.unlink(missing_ok=True)
            except Exception:
                pass


__all__ = [
    "UpdateManager",
    "close_update_dialog",
    "load_ignored_update_version",
    "resolve_updater_state_path",
    "save_ignored_update_version",
    "show_update_dialog",
    "verify_downloaded_addon_zip",
]
