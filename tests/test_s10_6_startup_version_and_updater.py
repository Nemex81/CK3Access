# -*- coding: UTF-8 -*-
"""Tests for Lotto S10.6: startup version announcement and Fail-Closed GitHub Releases auto-updater."""

from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

TESTS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_ROOT.parent
ADDON_ROOT = PROJECT_ROOT / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core import ADDON_VERSION as PKG_VERSION  # noqa: E402
from appModules.ck3_core.i18n import use_language  # noqa: E402
from appModules.ck3_core.update_model import (  # noqa: E402
    DEFAULT_UPDATE_REPO,
    MAX_SINGLE_ZIP_ENTRY_BYTES,
    ReleaseInfo,
    format_startup_banner,
    is_allowed_api_url,
    is_allowed_https_url,
    is_newer_version,
    parse_github_release_payload,
    parse_semver,
    parse_sha256_for_asset,
    validate_addon_manifest_text,
)
from appModules.ck3_core.version import ADDON_VERSION  # noqa: E402
from appModules.ck3_platform.update_manager import (  # noqa: E402
    UpdateManager,
    _SafeRedirectHandler,
    _is_unsafe_zip_member,
    load_ignored_update_version,
    save_ignored_update_version,
    verify_downloaded_addon_zip,
)


class _FakeSpeech:
    def __init__(self) -> None:
        self.msgs: list[tuple[str, bool]] = []

    def say(self, msg: str, interrupt: bool = False) -> None:
        self.msgs.append((msg, interrupt))


class _FakeLogger:
    def __init__(self) -> None:
        self.infos: list[tuple[str, str]] = []
        self.warns: list[tuple[str, str]] = []

    def log_info(self, cat: str, msg: str) -> None:
        self.infos.append((cat, msg))

    def log_warning(self, cat: str, msg: str) -> None:
        self.warns.append((cat, msg))


class _FakeApp:
    def __init__(self) -> None:
        self._terminated = False
        self._speech = _FakeSpeech()
        self._runtime_logger = _FakeLogger()


def _make_addon_zip(
    path: Path,
    manifest_text: str = "name = ck3\nversion = 2.0.0\n",
    *,
    extra_entries: tuple[tuple[str, bytes, int], ...] = (),
) -> str:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.ini", manifest_text)
        for ename, ebytes, ext_attr in extra_entries:
            zi = zipfile.ZipInfo(ename)
            if ext_attr:
                zi.external_attr = ext_attr
            zf.writestr(zi, ebytes)
    return hashlib.sha256(path.read_bytes()).hexdigest().lower()


class TestS106StartupVersionAndUpdater(unittest.TestCase):
    def test_version_banner_semver_and_url_allowlists(self) -> None:
        self.assertEqual(ADDON_VERSION, "2.0.1")
        self.assertEqual(PKG_VERSION, ADDON_VERSION)
        self.assertEqual(DEFAULT_UPDATE_REPO, "Nemex81/CK3Access")
        self.assertEqual(parse_semver("v2.0.0"), (2, 0, 0))
        self.assertTrue(is_newer_version("v2.0.0", "1.9.3"))
        self.assertFalse(is_newer_version("1.9.3", "1.9.3"))
        self.assertFalse(is_newer_version("1.9.2", "1.9.3"))

        self.assertTrue(is_allowed_api_url("https://api.github.com/repos/Nemex81/CK3Access/releases/latest"))
        self.assertFalse(is_allowed_api_url("https://github.com/Nemex81/CK3Access"))
        self.assertFalse(is_allowed_api_url("http://api.github.com/repos/Nemex81/CK3Access/releases/latest"))

        self.assertTrue(is_allowed_https_url("https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/ck3-2.0.0.nvda-addon"))
        self.assertTrue(is_allowed_https_url("https://objects.githubusercontent.com/some/path"))
        self.assertFalse(is_allowed_https_url("https://api.github.com/repos/Nemex81/CK3Access/releases/latest"))
        self.assertFalse(is_allowed_https_url("http://github.com/a/b"))
        self.assertFalse(is_allowed_https_url("https://evil.example/ck3-2.0.0.nvda-addon"))
        self.assertFalse(is_allowed_https_url("https://github.com:8443/a/b"))
        self.assertFalse(is_allowed_https_url("https://user:pass@github.com/a/b"))
        self.assertFalse(is_allowed_https_url("https://evil.com\\@github.com/a/b"))
        self.assertFalse(is_allowed_api_url("https://api.github.com/repos/Nemex81/CK3Access/releases/latest\r\nX-Inject: 1"))

        with use_language("it"):
            self.assertEqual(format_startup_banner("2.0.0"), "CK3 Next Gen versione 2.0.0.")
        with use_language("en"):
            self.assertEqual(format_startup_banner("v2.0.0"), "CK3 Next Gen version 2.0.0.")

    def test_safe_redirect_handler_blocks_disallowed_hop(self) -> None:
        handler = _SafeRedirectHandler(is_allowed_https_url)
        req = urllib.request.Request("https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/a")
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/drop")

    def test_release_payload_parsing_and_manifest_validation(self) -> None:
        base_payload = {
            "tag_name": "v2.0.0",
            "draft": False,
            "prerelease": False,
            "body": "Line 1\nLine 2",
            "html_url": "https://github.com/Nemex81/CK3Access/releases/tag/v2.0.0",
            "assets": [
                {
                    "name": "ck3-2.0.0.nvda-addon",
                    "browser_download_url": "https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/ck3-2.0.0.nvda-addon",
                },
                {
                    "name": "ck3-2.0.0.nvda-addon.sha256",
                    "browser_download_url": "https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/ck3-2.0.0.nvda-addon.sha256",
                },
            ],
        }
        rel = parse_github_release_payload(base_payload, "1.9.3")
        self.assertIsNotNone(rel)
        assert rel is not None
        self.assertEqual(rel.version, "2.0.0")
        self.assertEqual(rel.asset_name, "ck3-2.0.0.nvda-addon")
        self.assertTrue(rel.sha256_url.endswith(".sha256"))

        self.assertIsNone(parse_github_release_payload({**base_payload, "draft": True}, "1.9.3"))
        self.assertIsNone(parse_github_release_payload({**base_payload, "prerelease": True}, "1.9.3"))
        self.assertIsNone(parse_github_release_payload(base_payload, "2.0.0"))

        digest = "a" * 64
        digest2 = "b" * 64
        self.assertEqual(parse_sha256_for_asset(f"{digest}  ck3-2.0.0.nvda-addon", "ck3-2.0.0.nvda-addon"), digest)
        self.assertEqual(parse_sha256_for_asset(f"{digest}\n", "ck3-2.0.0.nvda-addon"), digest)
        self.assertEqual(parse_sha256_for_asset(f"{digest}  other-1.0.0.nvda-addon", "ck3-2.0.0.nvda-addon"), "")
        self.assertEqual(parse_sha256_for_asset(f"{digest}  ck3-2.0.0.nvda-addon.sha256", "ck3-2.0.0.nvda-addon"), "")
        self.assertEqual(parse_sha256_for_asset(f"SHA256 (other-1.0.0.nvda-addon) = {digest}", "ck3-2.0.0.nvda-addon"), "")
        self.assertEqual(parse_sha256_for_asset(f"other-1.0.0.nvda-addon: {digest}", "ck3-2.0.0.nvda-addon"), "")
        self.assertEqual(parse_sha256_for_asset(f"not-a-bare-hash {digest}", "ck3-2.0.0.nvda-addon"), "")
        self.assertEqual(parse_sha256_for_asset(f"# {digest}  ck3-2.0.0.nvda-addon", "ck3-2.0.0.nvda-addon"), "")
        self.assertEqual(parse_sha256_for_asset(f"OLD {digest}  ck3-2.0.0.nvda-addon", "ck3-2.0.0.nvda-addon"), "")
        self.assertEqual(
            parse_sha256_for_asset(
                f"# {digest2}  ck3-2.0.0.nvda-addon\n{digest}  ck3-2.0.0.nvda-addon",
                "ck3-2.0.0.nvda-addon",
            ),
            digest,
        )
        self.assertFalse(is_allowed_api_url("https://api.github.com\t/repos/Nemex81/CK3Access/releases/latest"))
        self.assertFalse(is_allowed_api_url("https://api.github.com/repos/Nemex81/CK3Access/releases/latest\r\n"))
        self.assertFalse(is_allowed_api_url("https://api.github.com/repos/Nemex81/CK3Access/releases/latest\t"))
        self.assertFalse(is_allowed_api_url("https://api.github.com/a\x0b"))
        self.assertEqual(
            parse_sha256_for_asset(
                f"{digest2}  ck3-2.0.0.nvda-addon.sha256\n{digest}  ck3-2.0.0.nvda-addon",
                "ck3-2.0.0.nvda-addon",
            ),
            digest,
        )
        self.assertEqual(validate_addon_manifest_text("name = ck3\nversion = 2.0.0\n", "2.0.0"), (True, "ok"))
        self.assertEqual(validate_addon_manifest_text("name = stellaris\nversion = 2.0.0\n", "2.0.0"), (False, "wrong_addon_name"))
        self.assertFalse(validate_addon_manifest_text("name = ck3\nversion = 1.9.3\n", "2.0.0")[0])

    def test_verify_downloaded_addon_zip_fail_closed_security(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ok_zip = root / "ok.nvda-addon"
            ok_sha = _make_addon_zip(ok_zip)
            self.assertEqual(verify_downloaded_addon_zip(ok_zip, "2.0.0", ok_sha), (True, "ok"))
            self.assertEqual(verify_downloaded_addon_zip(ok_zip, "2.0.0", ""), (False, "missing_sha256"))
            self.assertEqual(verify_downloaded_addon_zip(ok_zip, "2.0.0", "0" * 64), (False, "sha256_mismatch"))

            trav_zip = root / "trav.nvda-addon"
            trav_sha = _make_addon_zip(trav_zip, extra_entries=(("../evil.py", b"x", 0),))
            self.assertEqual(verify_downloaded_addon_zip(trav_zip, "2.0.0", trav_sha), (False, "unsafe_zip_path"))

            self.assertTrue(_is_unsafe_zip_member("app\\evil.py"))
            bs_info = zipfile.ZipInfo("placeholder")
            bs_info.filename = "app\\evil.py"
            with patch.object(zipfile.ZipFile, "infolist", return_value=[bs_info]):
                self.assertEqual(verify_downloaded_addon_zip(ok_zip, "2.0.0", ok_sha), (False, "unsafe_zip_path"))

            dup_ci_zip = root / "dup_ci.nvda-addon"
            dup_ci_sha = _make_addon_zip(dup_ci_zip, extra_entries=(("appModules/ck3.py", b"1", 0), ("appmodules/ck3.py", b"2", 0)))
            self.assertEqual(verify_downloaded_addon_zip(dup_ci_zip, "2.0.0", dup_ci_sha), (False, "duplicate_zip_entry"))

            drv_zip = root / "drv.nvda-addon"
            drv_sha = _make_addon_zip(drv_zip, extra_entries=(("C:/evil.py", b"x", 0),))
            self.assertEqual(verify_downloaded_addon_zip(drv_zip, "2.0.0", drv_sha), (False, "unsafe_zip_path"))

            sym_zip = root / "sym.nvda-addon"
            sym_sha = _make_addon_zip(sym_zip, extra_entries=(("link", b"/etc/passwd", 0o120777 << 16),))
            self.assertEqual(verify_downloaded_addon_zip(sym_zip, "2.0.0", sym_sha), (False, "zip_symlink_forbidden"))

            dup_zip = root / "dup.nvda-addon"
            dup_sha = _make_addon_zip(dup_zip, extra_entries=(("a.py", b"1", 0), ("a.py", b"2", 0)))
            self.assertEqual(verify_downloaded_addon_zip(dup_zip, "2.0.0", dup_sha), (False, "duplicate_zip_entry"))

            # Simulate zip bomb entry via mocked infolist size without allocating 31 MB
            bomb_zip = root / "bomb.nvda-addon"
            bomb_sha = _make_addon_zip(bomb_zip)
            fake_info = zipfile.ZipInfo("big.bin")
            fake_info.file_size = MAX_SINGLE_ZIP_ENTRY_BYTES + 1
            with patch.object(zipfile.ZipFile, "infolist", return_value=[fake_info]):
                self.assertEqual(verify_downloaded_addon_zip(bomb_zip, "2.0.0", bomb_sha), (False, "zip_entry_too_large"))

    def test_http_404_silent_startup_vs_interactive_and_state_persistence(self) -> None:
        app = _FakeApp()
        mgr = UpdateManager(app, current_version="1.9.3")
        err_404 = urllib.error.HTTPError("https://api.github.com/...", 404, "Not Found", {}, None)

        with patch("appModules.ck3_platform.update_manager._http_get_bytes", side_effect=err_404):
            mgr._check_worker("", False)
            self.assertEqual(app._speech.msgs, [])
            self.assertTrue(any("404" in m for _, m in app._runtime_logger.warns))

            with use_language("en"):
                mgr._check_worker("", True)
            self.assertEqual(app._speech.msgs[-1][0], "No public release found on GitHub.")

        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "updater_state.json"
            self.assertEqual(load_ignored_update_version(sp), "")
            self.assertTrue(save_ignored_update_version("2.0.0", sp))
            self.assertEqual(load_ignored_update_version(sp), "2.0.0")

        # Post-terminate guard in _install_bundle_on_main refuses installation and cleans up bundle
        app2 = _FakeApp()
        mgr2 = UpdateManager(app2, current_version="1.9.3")
        mgr2.cancel()
        with tempfile.TemporaryDirectory() as td:
            bp = Path(td) / "pending.nvda-addon"
            bp.write_bytes(b"zip")
            mgr2._install_bundle_on_main(bp, "2.0.0")
            self.assertFalse(bp.exists())
            self.assertEqual(app2._speech.msgs, [])

        # Worker scheduling failure cleans up downloaded temp file without calling install on worker
        app3 = _FakeApp()
        mgr3 = UpdateManager(app3, current_version="1.9.3")
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / "dl.nvda-addon"
            zd = _make_addon_zip(zpath)
            zbytes = zpath.read_bytes()
            sha_bytes = f"{zd}  ck3-2.0.0.nvda-addon\n".encode("utf-8")
            rel = ReleaseInfo(
                version="2.0.0",
                tag_name="v2.0.0",
                download_url="https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/ck3-2.0.0.nvda-addon",
                asset_name="ck3-2.0.0.nvda-addon",
                sha256_url="https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/ck3-2.0.0.nvda-addon.sha256",
            )
            created_tmp: list[Path] = []
            orig_mkstemp = tempfile.mkstemp

            def _track_mkstemp(*args, **kwargs):
                fd, raw_p = orig_mkstemp(*args, **kwargs)
                created_tmp.append(Path(raw_p))
                return fd, raw_p

            with patch(
                "appModules.ck3_platform.update_manager._http_get_bytes",
                side_effect=[sha_bytes, zbytes],
            ), patch(
                "appModules.ck3_platform.update_manager._run_on_main",
                return_value=False,
            ), patch(
                "appModules.ck3_platform.update_manager.tempfile.mkstemp",
                side_effect=_track_mkstemp,
            ):
                mgr3._download_and_install_worker(rel)
            self.assertEqual(len(created_tmp), 1)
            self.assertFalse(created_tmp[0].exists())

        # Ignore decision announces failure when persistence returns False
        app4 = _FakeApp()
        mgr4 = UpdateManager(app4, current_version="1.9.3", on_ignore_version=lambda _v: False)
        rel4 = ReleaseInfo(
            version="2.0.0",
            tag_name="v2.0.0",
            download_url="https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/ck3-2.0.0.nvda-addon",
            asset_name="ck3-2.0.0.nvda-addon",
            sha256_url="https://github.com/Nemex81/CK3Access/releases/download/v2.0.0/ck3-2.0.0.nvda-addon.sha256",
        )
        with use_language("en"):
            mgr4._handle_decision(rel4, "ignore")
        self.assertIn("save_ignored_version", app4._speech.msgs[-1][0])

    def test_install_bundle_requests_remove_before_install_and_rolls_back_on_error(self) -> None:
        import types

        order: list[str] = []

        class _FakeExisting:
            def __init__(self, name: str, is_pending: bool = False) -> None:
                self.name = name
                self.isPendingInstall = is_pending

            def requestRemove(self) -> None:
                order.append(f"remove:{self.name}")

        class _FakeBundle:
            def __init__(self, _path: str) -> None:
                self.manifest = {"name": "ck3", "version": "2.0.1"}

        class _FakeState(dict):
            def save(self) -> None:
                order.append("state_save")

        fake_state = _FakeState(pendingRemovesSet={"ck3"})
        fake_addon_handler = types.SimpleNamespace(
            AddonBundle=_FakeBundle,
            getAvailableAddons=lambda: [_FakeExisting("ck3", False), _FakeExisting("ck3", True), _FakeExisting("other", False)],
            installAddonBundle=lambda _b: order.append("install"),
            state=fake_state,
        )
        fake_core = types.SimpleNamespace(restart=lambda: order.append("restart"))

        app = _FakeApp()
        mgr = UpdateManager(app, current_version="2.0.0")
        with tempfile.TemporaryDirectory() as td:
            bp = Path(td) / "ck3-2.0.1.nvda-addon"
            bp.write_bytes(b"zip")
            with patch.dict(sys.modules, {"addonHandler": fake_addon_handler, "core": fake_core}):
                mgr._install_bundle_on_main(bp, "2.0.1")
            self.assertFalse(bp.exists())
        self.assertEqual(order, ["remove:ck3", "install", "restart"])

        # Rollback when installAddonBundle raises
        order.clear()
        fake_state["pendingRemovesSet"] = {"ck3"}

        def _boom(_b):
            order.append("install_fail")
            raise RuntimeError("staging_error")

        fake_addon_handler.installAddonBundle = _boom
        app_err = _FakeApp()
        mgr_err = UpdateManager(app_err, current_version="2.0.0")
        with tempfile.TemporaryDirectory() as td:
            bp = Path(td) / "ck3-2.0.1.nvda-addon"
            bp.write_bytes(b"zip")
            with patch.dict(sys.modules, {"addonHandler": fake_addon_handler, "core": fake_core}):
                mgr_err._install_bundle_on_main(bp, "2.0.1")
            self.assertFalse(bp.exists())
        self.assertNotIn("ck3", fake_state["pendingRemovesSet"])
        self.assertEqual(order, ["remove:ck3", "install_fail", "state_save"])


if __name__ == "__main__":
    unittest.main()
