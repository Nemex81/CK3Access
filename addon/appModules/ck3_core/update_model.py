# -*- coding: UTF-8 -*-
"""AST-pure GitHub Releases update model and startup version formatter for CK3 Next Gen."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Mapping
from urllib.parse import urlparse

from .i18n import t

DEFAULT_UPDATE_REPO = "Nemex81/CK3Access"
ALLOWED_API_HOSTS: frozenset[str] = frozenset({"api.github.com"})
ALLOWED_DOWNLOAD_HOSTS: frozenset[str] = frozenset(
    {
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
MAX_ADDON_DOWNLOAD_BYTES = 25 * 1024 * 1024
MAX_UNCOMPRESSED_ZIP_BYTES = 60 * 1024 * 1024
MAX_SINGLE_ZIP_ENTRY_BYTES = 30 * 1024 * 1024

_SEMVER_RE = re.compile(r"\d+")
_STRICT_RELEASE_VER_RE = re.compile(r"^\d+(?:\.\d+){1,3}$")
_SHA256_HEX_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")


def format_startup_banner(version: str) -> str:
    """Return concise bilingual startup announcement containing add-on name and version."""
    ver = str(version or "").strip().lstrip("vV") or "0.0.0"
    return t("startup.banner", version=ver)


def parse_semver(raw: str) -> tuple[int, ...]:
    """Parse version text like v2.0.0 into a normalized integer tuple."""
    nums = [int(x) for x in _SEMVER_RE.findall(str(raw or ""))[:4]]
    return tuple(nums) if nums else (0,)


def _normalize_semver_pair(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    n = max(len(a), len(b))
    return (a + (0,) * (n - len(a)), b + (0,) * (n - len(b)))


def is_newer_version(remote: str, current: str) -> bool:
    """Return True strictly when remote semantic version is greater than current."""
    r, c = _normalize_semver_pair(parse_semver(remote), parse_semver(current))
    return r > c


def _check_https_host(url: str, allowed_hosts: frozenset[str]) -> bool:
    orig = str(url or "")
    if not orig or any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch == "\\" for ch in orig):
        return False
    raw = orig.strip()
    if not raw:
        return False
    try:
        parsed = urlparse(raw)
        port = parsed.port
    except Exception:
        return False
    if parsed.scheme.lower() != "https":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if port not in (None, 443):
        return False
    host = (parsed.hostname or "").lower()
    return host in allowed_hosts


def is_allowed_api_url(url: str) -> bool:
    """Allow only HTTPS URLs hosted on approved GitHub API hosts."""
    return _check_https_host(url, ALLOWED_API_HOSTS)


def is_allowed_https_url(url: str) -> bool:
    """Allow only HTTPS URLs hosted on approved GitHub release download domains."""
    return _check_https_host(url, ALLOWED_DOWNLOAD_HOSTS)


@dataclass(frozen=True)
class ReleaseInfo:
    """Validated GitHub Release metadata for an installable CK3 Next Gen package."""

    version: str
    tag_name: str
    download_url: str
    asset_name: str
    sha256_url: str = ""
    release_notes: str = ""
    html_url: str = ""


def parse_github_release_payload(
    payload: Mapping[str, object] | None,
    current_version: str,
) -> ReleaseInfo | None:
    """Parse GitHub releases/latest JSON and return ReleaseInfo only if strictly newer."""
    if not isinstance(payload, Mapping):
        return None
    if bool(payload.get("draft")) or bool(payload.get("prerelease")):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    version = tag.lstrip("vV").strip()
    if not version or not _STRICT_RELEASE_VER_RE.fullmatch(version):
        return None
    if not is_newer_version(version, current_version):
        return None
    assets = payload.get("assets")
    if not isinstance(assets, list):
        return None

    addon_url = ""
    addon_name = ""
    sha_url = ""
    for entry in assets:
        if not isinstance(entry, Mapping):
            continue
        name = str(entry.get("name") or "").strip()
        low = name.lower()
        dl = str(entry.get("browser_download_url") or "").strip()
        if not dl or not is_allowed_https_url(dl):
            continue
        if low.endswith(".nvda-addon") and "ck3" in low and not addon_url:
            addon_url = dl
            addon_name = name
        elif (low.endswith(".sha256") or "sha256sums" in low) and not sha_url:
            sha_url = dl

    if not addon_url or not addon_name:
        return None

    notes_raw = str(payload.get("body") or "").strip().replace("\r\n", "\n")
    notes_lines = [ln.strip() for ln in notes_raw.splitlines() if ln.strip()][:6]
    notes_clean = "\n".join(notes_lines)[:600]
    html_url = str(payload.get("html_url") or "").strip()
    if html_url and not is_allowed_https_url(html_url):
        html_url = ""
    return ReleaseInfo(
        version=version,
        tag_name=tag or f"v{version}",
        download_url=addon_url,
        asset_name=addon_name,
        sha256_url=sha_url,
        release_notes=notes_clean,
        html_url=html_url,
    )


def parse_sha256_for_asset(text: str, asset_name: str) -> str:
    """Extract lowercase 64-hex SHA-256 matching asset_name or a sole hash line."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    target = str(asset_name or "").strip().lower()
    bare_single_hex = ""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    for ln in lines:
        m = _SHA256_HEX_RE.search(ln)
        if not m:
            continue
        hx = m.group(1).lower()
        prefix = ln[: m.start()].strip()
        if prefix:
            continue
        rest = ln[m.end() :].strip().lstrip("*").strip().lower()
        if not rest and not bare_single_hex:
            bare_single_hex = hx
        if target and rest:
            fname = rest.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
            if fname == target or rest == target:
                return hx
    return bare_single_hex if len(lines) == 1 else ""


def validate_addon_manifest_text(manifest_text: str, expected_version: str) -> tuple[bool, str]:
    """Verify downloaded add-on manifest.ini targets ck3 and matches expected version."""
    raw = str(manifest_text or "")
    fields: dict[str, str] = {}
    for ln in raw.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("["):
            break
        if "=" not in s:
            continue
        k, v = s.split("=", 1)
        fields[k.strip().lower()] = v.strip().strip('"').strip("'")
    if fields.get("name", "").lower() != "ck3":
        return (False, "wrong_addon_name")
    m_ver = fields.get("version", "")
    if not m_ver:
        return (False, "missing_version")
    exp_t = parse_semver(expected_version)
    got_t = parse_semver(m_ver)
    a, b = _normalize_semver_pair(got_t, exp_t)
    if a != b:
        return (False, f"version_mismatch:{m_ver}!={expected_version}")
    return (True, "ok")


__all__ = [
    "ALLOWED_API_HOSTS",
    "ALLOWED_DOWNLOAD_HOSTS",
    "DEFAULT_UPDATE_REPO",
    "MAX_ADDON_DOWNLOAD_BYTES",
    "MAX_SINGLE_ZIP_ENTRY_BYTES",
    "MAX_UNCOMPRESSED_ZIP_BYTES",
    "ReleaseInfo",
    "format_startup_banner",
    "is_allowed_api_url",
    "is_allowed_https_url",
    "is_newer_version",
    "parse_github_release_payload",
    "parse_semver",
    "parse_sha256_for_asset",
    "validate_addon_manifest_text",
]
