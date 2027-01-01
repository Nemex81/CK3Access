# CK3Access Internal API and Contracts (v2.1.0)

[Versione italiana](API_ita.md)

## 1. Scope

This document defines the stable **internal Python module contracts**, configuration schemas, and runtime file interfaces inside `CK3Access`.

- **What it exposes**: pure core contracts in `addon/appModules/ck3_core/`, platform adapters in `addon/appModules/ck3_platform/`, the `config.conf["ck3Access"]` settings schema, the `pdxgui_schema.json` v4 schema, and runtime log/state paths.
- **What it does NOT expose**: there is no public HTTP server, REST API, RPC socket, CLI automation service, or third-party mod plugin loader. Memory access is strictly read-only.

## 2. Core Data, Controller, and Speech Contracts (`ck3_core`)

- `ck3_core.version`:
  - `ADDON_VERSION`: canonical add-on version string (`"2.1.0"`).
- `ck3_core.models`:
  - `ProviderStatus`, `WidgetKind`, `ScreenPoint`, `WidgetNode`, `ScreenZone`, `ScreenDialog`, `RawNode`, `RawContainer`, `UISnapshot`.
- `ck3_core.controller`:
  - `AccessibilityController`, `IGameUIProvider`, `IActionExecutor`.
- `ck3_core.speech_priority`:
  - `SpeechPriority`, `SpeechPolicy`, `LiveFeedProfile`, `SpeechPriorityEngine`, `NotificationHistoryBuffer`.
- `ck3_core.speech_pipeline`:
  - `SpeechPipeline` (supports dynamic `earcon_volume` scaled with `+1/+3/+5/+7/+9` clamped to `5..MAX_EARCON_VOLUME=40`), `MAX_EARCON_VOLUME`, `format_widget_announcement`, `format_disabled_activation_feedback`, `format_slider_value_text`, `is_radio_toggle`.
- `ck3_core.i18n`:
  - `get_language`, `set_language`, `use_language`, `is_english`, `t`, `tr`, `CATALOG_IT`, `CATALOG_EN`, `localize_screen_dialog`, `localize_addon_utterance`, `localize_hud_or_banner_text`, `localize_key_combo`.

## 3. Feature Flow Contracts (`ck3_core`)

- `ck3_core.quicksave_flow`:
  - `QuickSaveState`, `QuickSaveFlow`, `VK_ESCAPE`, `trigger_quicksave`, `tick_quicksave_controller`.
- `ck3_core.update_model`:
  - `DEFAULT_UPDATE_REPO`, `ReleaseInfo`, `format_startup_banner`, `parse_semver`, `is_newer_version`, `is_allowed_api_url`, `is_allowed_https_url`, `parse_github_release_payload`, `parse_sha256_for_asset`, `validate_addon_manifest_text`.
- `ck3_core.settings_model`:
  - `AddonSettings`, `DEFAULT_SETTINGS`, `SUPPORTED_LANGUAGES`, `SUPPORTED_FEED_PROFILES`, `SUPPORTED_WAR_LEVELS`, `SUPPORTED_LOG_LEVELS`, `POLL_INTERVAL_CHOICES`, `EARCON_VOLUME_MIN`, `EARCON_VOLUME_MAX`, `TOOLTIP_WAIT_MIN_MS`, `TOOLTIP_WAIT_MAX_MS`, `coerce_settings`, `settings_to_dict`, `resolve_effective_language`, `apply_settings_to_controller`.
- `ck3_core.opening_summary`:
  - `MAIN_GAMEPLAY_SCREEN_KEYS`, `TransitionBurstGuard`, `build_opening_summary`, `is_heavy_transition_action`, `is_redundant_summary_or_zone`.
- `ck3_core.text_cleaner`:
  - `deduplicate_widget_labels` (preserves ratio denominators immediately after `"/"`).
- `ck3_core.coa_catalog`:
  - `format_coa_heraldic_description` (supports optional `sub_descriptions: tuple[str, ...] = ()` for quartered coats of arms).
- `ck3_core.multiplayer_classifier`:
  - `MULTIPLAYER_SCREEN_ROOTS`, `classify_multiplayer_window`, `extract_lobbyview_multiplayer_zone`, `is_password_edit_node`.
- `ck3_core.help_catalog`:
  - `HelpEntry`, `HelpCategory`, `HelpOverlaySession`, `build_global_help_categories`, `format_global_help_summary`, `format_global_help_structured`, `build_context_help_entries`.

## 4. Platform Adapter Contracts (`ck3_platform`)

- `ck3_platform.pdxgui_reader`: `PdxGuiMemoryProvider`, `Win32MemoryBackend`, `find_ck3_pid`, `find_ck3_hwnd`.
- `ck3_platform.pdxgui_coa_reader`: `PdxGuiCoaReaderMixin` (exposes `_init_coa_schema(schema)`).
- `ck3_platform.pdxgui_datacontext_reader`: `PdxGuiDataContextMixin`.
- `ck3_platform.world_state_reader`: `WorldStateReader`.
- `ck3_platform.action_executor`: `Win32ActionExecutor` (exposes `are_modifiers_down()`, `send_key_vk(vk_code, *, wait_modifiers_sec=0.0)`, `park_if_on_edge()`, `hover_for_tooltip(..., tooltip_wait_ms=None)`).
- `ck3_platform.nvda_speech`: `NvdaSpeechSink` (exposes `braille_enabled` and `MAX_EARCON_VOLUME = 40`).
- `ck3_platform.runtime_logger`: `RuntimeFileLogger`, `RuntimeLogLevel`, `resolve_runtime_log_dir`.
- `ck3_platform.update_manager`: `UpdateManager` (supports `start_startup_flow`, `check_now_interactive`, `flush_deferred_prompt`, `cancel`), `show_update_dialog`, `close_update_dialog`, `verify_downloaded_addon_zip`, `load_ignored_update_version`, `save_ignored_update_version`.
- `ck3_platform.nvda_settings`: `CONFIG_SECTION`, `CONF_SPEC`, `SettingsManager` (supports `load`, `save`, `persist_ignored_version`, `update_field`, `reset_defaults`, `subscribe_profile_switch`, `apply_to_app`, `shutdown`), `ensure_config_spec`, `resolve_settings_file_path`, `open_log_folder_for_app`, `open_settings_dialog_for_app`, `shutdown_settings_for_app`.
- `ck3_platform.settings_dialog`: `show_settings_dialog`, `close_settings_dialog`, `focus_settings_dialog_if_open`, `is_settings_dialog_open`, `collect_settings_from_values`.

## 5. Configuration and File Schemas

- **NVDA `config.conf["ck3Access"]` (15 validated keys)**:
  - `language`: `"auto"`, `"it"`, or `"en"` (default `"auto"`).
  - `include_labels`: boolean (default `False`; synced with `Alt+L` / `NVDA+Shift+L`).
  - `live_feed_profile`: `"standard"`, `"essential"`, or `"silent"` (default `"standard"`; synced with `Alt+Shift+F`).
  - `war_feed_level`: `"essential"`, `"extended"`, `"detailed"`, or `"off"` (default `"essential"`; synced with `Control+Shift+W`).
  - `opening_summary_enabled`: boolean (default `True`).
  - `braille_enabled`: boolean (default `True`).
  - `earcons_enabled`: boolean (default `True`).
  - `earcon_volume`: integer `5..40`, step `5` (default `25`).
  - `auto_park_edge_enabled`: boolean (default `True`).
  - `auto_load_territories`: boolean (default `True`).
  - `tooltip_wait_ms`: integer `350..1000`, step `50` (default `550`).
  - `poll_interval_ms`: integer `150`, `200`, or `300` (default `150`).
  - `check_updates_on_startup`: boolean (default `True`).
  - `ignored_update_version`: sanitized string up to 32 chars (default `""`).
  - `log_level`: `"light"` or `"debug"` (default `"light"`; synced with `Alt+Shift+L`).
- **`addon/appModules/ck3_platform/pdxgui_schema.json`**:
  - Keeps `schema_version: 4` with additive `world_map_schema.offsets.world_coa_mgr_off` and top-level `coa_schema` (`available`, `vtables_rva`, `offsets`, `warnings`).
- **Runtime user files**:
  - Logs: `%LOCALAPPDATA%\CK3NextGen\logs\ck3_access_runtime.log`.
  - Atomic sidecar settings persistence (survives `saveConfigurationOnExit = False` without calling `config.conf.save()`): `%LOCALAPPDATA%\CK3NextGen\settings.json`.
  - Updater fallback state (migrated once into settings): `%LOCALAPPDATA%\CK3NextGen\updater_state.json`.
