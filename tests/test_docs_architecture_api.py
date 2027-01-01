# -*- coding: UTF-8 -*-
"""Anti-drift verification tests for bilingual EN/IT repository documentation."""

from __future__ import annotations

import importlib
import pathlib
import re
import sys
import unittest

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
_ADDON_ROOT = _REPO_ROOT / "addon"
if str(_ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(_ADDON_ROOT))

_DOC_PAIRS: tuple[tuple[str, str], ...] = (
    ("README.md", "README_ita.md"),
    ("CHANGELOG.md", "CHANGELOG_ita.md"),
    ("docs/ARCHITECTURE.md", "docs/ARCHITECTURE_ita.md"),
    ("docs/API.md", "docs/API_ita.md"),
)

_FORBIDDEN_LOCAL_PATTERNS: tuple[str, ...] = (
    r"C:\\Users\\nemex",
    r"C:/Users/nemex",
    r"D:\\RE\b",
    r"D:/RE\b",
    r"C:\\RE\b",
    r"C:/RE\b",
    r"ghp_[A-Za-z0-9]{10,}",
    r"github_pat_[A-Za-z0-9_]{10,}",
)

_BACKTICK_PATH_RE = re.compile(r"`((?:addon|scripts|tools|docs|tests|companion_mod)/[A-Za-z0-9_./\-]+)`")

_DOCUMENTED_SYMBOLS: tuple[tuple[str, str], ...] = (
    ("ck3_core.version", "ADDON_VERSION"),
    ("ck3_core.models", "ProviderStatus"),
    ("ck3_core.models", "WidgetKind"),
    ("ck3_core.models", "ScreenPoint"),
    ("ck3_core.models", "WidgetNode"),
    ("ck3_core.models", "ScreenZone"),
    ("ck3_core.models", "ScreenDialog"),
    ("ck3_core.models", "RawNode"),
    ("ck3_core.models", "RawContainer"),
    ("ck3_core.models", "UISnapshot"),
    ("ck3_core.controller", "AccessibilityController"),
    ("ck3_core.controller", "IGameUIProvider"),
    ("ck3_core.controller", "IActionExecutor"),
    ("ck3_core.speech_priority", "SpeechPriority"),
    ("ck3_core.speech_priority", "SpeechPolicy"),
    ("ck3_core.speech_priority", "LiveFeedProfile"),
    ("ck3_core.speech_priority", "SpeechPriorityEngine"),
    ("ck3_core.speech_priority", "NotificationHistoryBuffer"),
    ("ck3_core.speech_pipeline", "SpeechPipeline"),
    ("ck3_core.speech_pipeline", "MAX_EARCON_VOLUME"),
    ("ck3_core.speech_pipeline", "format_widget_announcement"),
    ("ck3_core.speech_pipeline", "format_disabled_activation_feedback"),
    ("ck3_core.speech_pipeline", "format_slider_value_text"),
    ("ck3_core.speech_pipeline", "is_radio_toggle"),
    ("ck3_core.i18n", "get_language"),
    ("ck3_core.i18n", "set_language"),
    ("ck3_core.i18n", "use_language"),
    ("ck3_core.i18n", "is_english"),
    ("ck3_core.i18n", "t"),
    ("ck3_core.i18n", "tr"),
    ("ck3_core.i18n", "CATALOG_IT"),
    ("ck3_core.i18n", "CATALOG_EN"),
    ("ck3_core.i18n", "localize_screen_dialog"),
    ("ck3_core.i18n", "localize_addon_utterance"),
    ("ck3_core.i18n", "localize_hud_or_banner_text"),
    ("ck3_core.i18n", "localize_key_combo"),
    ("ck3_core.quicksave_flow", "QuickSaveState"),
    ("ck3_core.quicksave_flow", "QuickSaveFlow"),
    ("ck3_core.quicksave_flow", "VK_ESCAPE"),
    ("ck3_core.quicksave_flow", "trigger_quicksave"),
    ("ck3_core.quicksave_flow", "tick_quicksave_controller"),
    ("ck3_core.update_model", "DEFAULT_UPDATE_REPO"),
    ("ck3_core.update_model", "ReleaseInfo"),
    ("ck3_core.update_model", "format_startup_banner"),
    ("ck3_core.update_model", "parse_semver"),
    ("ck3_core.update_model", "is_newer_version"),
    ("ck3_core.update_model", "is_allowed_api_url"),
    ("ck3_core.update_model", "is_allowed_https_url"),
    ("ck3_core.update_model", "parse_github_release_payload"),
    ("ck3_core.update_model", "parse_sha256_for_asset"),
    ("ck3_core.update_model", "validate_addon_manifest_text"),
    ("ck3_core.settings_model", "AddonSettings"),
    ("ck3_core.settings_model", "DEFAULT_SETTINGS"),
    ("ck3_core.settings_model", "SUPPORTED_LANGUAGES"),
    ("ck3_core.settings_model", "SUPPORTED_FEED_PROFILES"),
    ("ck3_core.settings_model", "SUPPORTED_WAR_LEVELS"),
    ("ck3_core.settings_model", "SUPPORTED_LOG_LEVELS"),
    ("ck3_core.settings_model", "POLL_INTERVAL_CHOICES"),
    ("ck3_core.settings_model", "EARCON_VOLUME_MIN"),
    ("ck3_core.settings_model", "EARCON_VOLUME_MAX"),
    ("ck3_core.settings_model", "TOOLTIP_WAIT_MIN_MS"),
    ("ck3_core.settings_model", "TOOLTIP_WAIT_MAX_MS"),
    ("ck3_core.settings_model", "coerce_settings"),
    ("ck3_core.settings_model", "settings_to_dict"),
    ("ck3_core.settings_model", "resolve_effective_language"),
    ("ck3_core.settings_model", "apply_settings_to_controller"),
    ("ck3_core.opening_summary", "MAIN_GAMEPLAY_SCREEN_KEYS"),
    ("ck3_core.opening_summary", "TransitionBurstGuard"),
    ("ck3_core.opening_summary", "build_opening_summary"),
    ("ck3_core.opening_summary", "is_heavy_transition_action"),
    ("ck3_core.opening_summary", "is_redundant_summary_or_zone"),
    ("ck3_core.text_cleaner", "deduplicate_widget_labels"),
    ("ck3_core.coa_catalog", "format_coa_heraldic_description"),
    ("ck3_core.multiplayer_classifier", "MULTIPLAYER_SCREEN_ROOTS"),
    ("ck3_core.multiplayer_classifier", "classify_multiplayer_window"),
    ("ck3_core.multiplayer_classifier", "extract_lobbyview_multiplayer_zone"),
    ("ck3_core.multiplayer_classifier", "is_password_edit_node"),
    ("ck3_core.help_catalog", "HelpEntry"),
    ("ck3_core.help_catalog", "HelpCategory"),
    ("ck3_core.help_catalog", "HelpOverlaySession"),
    ("ck3_core.help_catalog", "build_global_help_categories"),
    ("ck3_core.help_catalog", "format_global_help_summary"),
    ("ck3_core.help_catalog", "format_global_help_structured"),
    ("ck3_core.help_catalog", "build_context_help_entries"),
    ("ck3_platform.pdxgui_reader", "PdxGuiMemoryProvider"),
    ("ck3_platform.pdxgui_reader", "Win32MemoryBackend"),
    ("ck3_platform.pdxgui_reader", "find_ck3_pid"),
    ("ck3_platform.pdxgui_reader", "find_ck3_hwnd"),
    ("ck3_platform.pdxgui_coa_reader", "PdxGuiCoaReaderMixin"),
    ("ck3_platform.pdxgui_datacontext_reader", "PdxGuiDataContextMixin"),
    ("ck3_platform.world_state_reader", "WorldStateReader"),
    ("ck3_platform.action_executor", "Win32ActionExecutor"),
    ("ck3_platform.nvda_speech", "NvdaSpeechSink"),
    ("ck3_platform.runtime_logger", "RuntimeFileLogger"),
    ("ck3_platform.runtime_logger", "RuntimeLogLevel"),
    ("ck3_platform.runtime_logger", "resolve_runtime_log_dir"),
    ("ck3_platform.update_manager", "UpdateManager"),
    ("ck3_platform.update_manager", "show_update_dialog"),
    ("ck3_platform.update_manager", "close_update_dialog"),
    ("ck3_platform.update_manager", "verify_downloaded_addon_zip"),
    ("ck3_platform.update_manager", "load_ignored_update_version"),
    ("ck3_platform.update_manager", "save_ignored_update_version"),
    ("ck3_platform.nvda_settings", "CONFIG_SECTION"),
    ("ck3_platform.nvda_settings", "CONF_SPEC"),
    ("ck3_platform.nvda_settings", "SettingsManager"),
    ("ck3_platform.nvda_settings", "ensure_config_spec"),
    ("ck3_platform.nvda_settings", "resolve_settings_file_path"),
    ("ck3_platform.nvda_settings", "open_log_folder_for_app"),
    ("ck3_platform.nvda_settings", "open_settings_dialog_for_app"),
    ("ck3_platform.nvda_settings", "shutdown_settings_for_app"),
    ("ck3_platform.settings_dialog", "show_settings_dialog"),
    ("ck3_platform.settings_dialog", "close_settings_dialog"),
    ("ck3_platform.settings_dialog", "focus_settings_dialog_if_open"),
    ("ck3_platform.settings_dialog", "is_settings_dialog_open"),
    ("ck3_platform.settings_dialog", "collect_settings_from_values"),
)


class TestDocsArchitectureApi(unittest.TestCase):
    def test_bilingual_doc_pairs_encoding_and_reciprocal_links(self) -> None:
        for en_rel, it_rel in _DOC_PAIRS:
            en_path = _REPO_ROOT / en_rel
            it_path = _REPO_ROOT / it_rel
            self.assertTrue(en_path.is_file(), f"Missing {en_rel}")
            self.assertTrue(it_path.is_file(), f"Missing {it_rel}")

            en_raw = en_path.read_bytes()
            it_raw = it_path.read_bytes()
            self.assertFalse(en_raw.startswith(b"\xef\xbb\xbf"), f"BOM in {en_rel}")
            self.assertFalse(it_raw.startswith(b"\xef\xbb\xbf"), f"BOM in {it_rel}")
            en_stripped = en_raw.replace(b"\r\n", b"")
            it_stripped = it_raw.replace(b"\r\n", b"")
            self.assertNotIn(b"\n", en_stripped, f"Non-CRLF LF in {en_rel}")
            self.assertNotIn(b"\r", en_stripped, f"Non-CRLF CR in {en_rel}")
            self.assertNotIn(b"\n", it_stripped, f"Non-CRLF LF in {it_rel}")
            self.assertNotIn(b"\r", it_stripped, f"Non-CRLF CR in {it_rel}")

            en_txt = en_raw.decode("utf-8")
            it_txt = it_raw.decode("utf-8")
            self.assertIn(it_path.name, en_txt, f"{en_rel} missing link to {it_path.name}")
            self.assertIn(en_path.name, it_txt, f"{it_rel} missing link to {en_path.name}")

            for pat in _FORBIDDEN_LOCAL_PATTERNS:
                self.assertIsNone(re.search(pat, en_txt, re.I), f"Private leak '{pat}' in {en_rel}")
                self.assertIsNone(re.search(pat, it_txt, re.I), f"Private leak '{pat}' in {it_rel}")

            for arrow in ("->", "<-", "=>", "\u2192", "\u2190", "\u2194", "\u21d2", "\u21d0"):
                self.assertNotIn(arrow, it_txt, f"Visual arrow {arrow!r} found in {it_rel}")
                if en_rel == "CHANGELOG.md":
                    self.assertNotIn(arrow, en_txt, f"Visual arrow {arrow!r} found in {en_rel}")

    def test_no_ascii_box_tables_in_architecture_and_api_docs(self) -> None:
        for rel in ("docs/ARCHITECTURE.md", "docs/ARCHITECTURE_ita.md", "docs/API.md", "docs/API_ita.md"):
            txt = (_REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("+---+", txt, f"ASCII 2D table found in {rel}")

    def test_documented_repo_paths_exist(self) -> None:
        for rel in ("docs/ARCHITECTURE.md", "docs/ARCHITECTURE_ita.md", "docs/API.md", "docs/API_ita.md"):
            txt = (_REPO_ROOT / rel).read_text(encoding="utf-8")
            for m in _BACKTICK_PATH_RE.finditer(txt):
                candidate = m.group(1).rstrip(".,;:")
                if "<" in candidate or ">" in candidate:
                    continue
                target = _REPO_ROOT / candidate
                self.assertTrue(target.exists(), f"Missing path `{candidate}` referenced in {rel}")

    def test_documented_api_symbols_importable(self) -> None:
        for mod_name, sym_name in _DOCUMENTED_SYMBOLS:
            mod = importlib.import_module(f"appModules.{mod_name}")
            self.assertTrue(hasattr(mod, sym_name), f"Missing symbol {mod_name}.{sym_name}")


if __name__ == "__main__":
    unittest.main()
