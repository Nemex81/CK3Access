# API interne e contratti di CK3Access (v2.1.0)

[English version](API.md)

## 1. Ambito

Questo documento descrive i **contratti interni Python stabili**, gli schemi di configurazione e i percorsi file runtime di `CK3Access`.

- **Cosa espone**: contratti core puri in `addon/appModules/ck3_core/`, adattatori di piattaforma in `addon/appModules/ck3_platform/`, lo schema `config.conf["ck3Access"]`, lo schema `pdxgui_schema.json` v4 e i percorsi di log e stato runtime.
- **Cosa NON espone**: nessun server HTTP pubblico, nessuna API REST, nessun socket RPC, nessun servizio CLI di automazione e nessun loader per plugin esterni. L'accesso alla memoria è esclusivamente in sola lettura.

## 2. Contratti dati, controller e sintesi vocale (`ck3_core`)

- `ck3_core.version`:
  - `ADDON_VERSION`: stringa canonica di versione dell'add-on (`"2.1.0"`).
- `ck3_core.models`:
  - `ProviderStatus`, `WidgetKind`, `ScreenPoint`, `WidgetNode`, `ScreenZone`, `ScreenDialog`, `RawNode`, `RawContainer`, `UISnapshot`.
- `ck3_core.controller`:
  - `AccessibilityController`, `IGameUIProvider`, `IActionExecutor`.
- `ck3_core.speech_priority`:
  - `SpeechPriority`, `SpeechPolicy`, `LiveFeedProfile`, `SpeechPriorityEngine`, `NotificationHistoryBuffer`.
- `ck3_core.speech_pipeline`:
  - `SpeechPipeline` (gestisce `earcon_volume` dinamico scalato con `+1/+3/+5/+7/+9` vincolato in `5..MAX_EARCON_VOLUME=40`), `MAX_EARCON_VOLUME`, `format_widget_announcement`, `format_disabled_activation_feedback`, `format_slider_value_text`, `is_radio_toggle`.
- `ck3_core.i18n`:
  - `get_language`, `set_language`, `use_language`, `is_english`, `t`, `tr`, `CATALOG_IT`, `CATALOG_EN`, `localize_screen_dialog`, `localize_addon_utterance`, `localize_hud_or_banner_text`, `localize_key_combo`.

## 3. Contratti dei flussi funzionali (`ck3_core`)

- `ck3_core.quicksave_flow`:
  - `QuickSaveState`, `QuickSaveFlow`, `VK_ESCAPE`, `trigger_quicksave`, `tick_quicksave_controller`.
- `ck3_core.update_model`:
  - `DEFAULT_UPDATE_REPO`, `ReleaseInfo`, `format_startup_banner`, `parse_semver`, `is_newer_version`, `is_allowed_api_url`, `is_allowed_https_url`, `parse_github_release_payload`, `parse_sha256_for_asset`, `validate_addon_manifest_text`.
- `ck3_core.settings_model`:
  - `AddonSettings`, `DEFAULT_SETTINGS`, `SUPPORTED_LANGUAGES`, `SUPPORTED_FEED_PROFILES`, `SUPPORTED_WAR_LEVELS`, `SUPPORTED_LOG_LEVELS`, `POLL_INTERVAL_CHOICES`, `EARCON_VOLUME_MIN`, `EARCON_VOLUME_MAX`, `TOOLTIP_WAIT_MIN_MS`, `TOOLTIP_WAIT_MAX_MS`, `coerce_settings`, `settings_to_dict`, `resolve_effective_language`, `apply_settings_to_controller`.
- `ck3_core.opening_summary`:
  - `MAIN_GAMEPLAY_SCREEN_KEYS`, `TransitionBurstGuard`, `build_opening_summary`, `is_heavy_transition_action`, `is_redundant_summary_or_zone`.
- `ck3_core.text_cleaner`:
  - `deduplicate_widget_labels` (preserva il denominatore nei rapporti numerici subito dopo `"/"`).
- `ck3_core.coa_catalog`:
  - `format_coa_heraldic_description` (supporta il parametro opzionale `sub_descriptions: tuple[str, ...] = ()` per gli stemmi inquartati).
- `ck3_core.multiplayer_classifier`:
  - `MULTIPLAYER_SCREEN_ROOTS`, `classify_multiplayer_window`, `extract_lobbyview_multiplayer_zone`, `is_password_edit_node`.
- `ck3_core.help_catalog`:
  - `HelpEntry`, `HelpCategory`, `HelpOverlaySession`, `build_global_help_categories`, `format_global_help_summary`, `format_global_help_structured`, `build_context_help_entries`.

## 4. Contratti degli adattatori di piattaforma (`ck3_platform`)

- `ck3_platform.pdxgui_reader`: `PdxGuiMemoryProvider`, `Win32MemoryBackend`, `find_ck3_pid`, `find_ck3_hwnd`.
- `ck3_platform.pdxgui_coa_reader`: `PdxGuiCoaReaderMixin` (espone `_init_coa_schema(schema)`).
- `ck3_platform.pdxgui_datacontext_reader`: `PdxGuiDataContextMixin`.
- `ck3_platform.world_state_reader`: `WorldStateReader`.
- `ck3_platform.action_executor`: `Win32ActionExecutor` (espone `are_modifiers_down()`, `send_key_vk(vk_code, *, wait_modifiers_sec=0.0)`, `park_if_on_edge()`, `hover_for_tooltip(..., tooltip_wait_ms=None)`).
- `ck3_platform.nvda_speech`: `NvdaSpeechSink` (espone `braille_enabled` e `MAX_EARCON_VOLUME = 40`).
- `ck3_platform.runtime_logger`: `RuntimeFileLogger`, `RuntimeLogLevel`, `resolve_runtime_log_dir`.
- `ck3_platform.update_manager`: `UpdateManager` (supporta `start_startup_flow`, `check_now_interactive`, `flush_deferred_prompt`, `cancel`), `show_update_dialog`, `close_update_dialog`, `verify_downloaded_addon_zip`, `load_ignored_update_version`, `save_ignored_update_version`.
- `ck3_platform.nvda_settings`: `CONFIG_SECTION`, `CONF_SPEC`, `SettingsManager` (supporta `load`, `save`, `persist_ignored_version`, `update_field`, `reset_defaults`, `subscribe_profile_switch`, `apply_to_app`, `shutdown`), `ensure_config_spec`, `resolve_settings_file_path`, `open_log_folder_for_app`, `open_settings_dialog_for_app`, `shutdown_settings_for_app`.
- `ck3_platform.settings_dialog`: `show_settings_dialog`, `close_settings_dialog`, `focus_settings_dialog_if_open`, `is_settings_dialog_open`, `collect_settings_from_values`.

## 5. Schemi di configurazione e file

- **NVDA `config.conf["ck3Access"]` (15 chiavi validate)**:
  - `language`: `"auto"`, `"it"` o `"en"` (default `"auto"`).
  - `include_labels`: booleano (default `False`; sincronizzato con `Alt+L` / `NVDA+Shift+L`).
  - `live_feed_profile`: `"standard"`, `"essential"` o `"silent"` (default `"standard"`; sincronizzato con `Alt+Shift+F`).
  - `war_feed_level`: `"essential"`, `"extended"`, `"detailed"` o `"off"` (default `"essential"`; sincronizzato con `Control+Shift+W`).
  - `opening_summary_enabled`: booleano (default `True`).
  - `braille_enabled`: booleano (default `True`).
  - `earcons_enabled`: booleano (default `True`).
  - `earcon_volume`: intero `5..40`, passo `5` (default `25`).
  - `auto_park_edge_enabled`: booleano (default `True`).
  - `auto_load_territories`: booleano (default `True`).
  - `tooltip_wait_ms`: intero `350..1000`, passo `50` (default `550`).
  - `poll_interval_ms`: intero `150`, `200` o `300` (default `150`).
  - `check_updates_on_startup`: booleano (default `True`).
  - `ignored_update_version`: stringa sanitizzata fino a 32 caratteri (default `""`).
  - `log_level`: `"light"` o `"debug"` (default `"light"`; sincronizzato con `Alt+Shift+L`).
- **`addon/appModules/ck3_platform/pdxgui_schema.json`**:
  - Mantiene `schema_version: 4` con `world_map_schema.offsets.world_coa_mgr_off` e sezione top-level `coa_schema` (`available`, `vtables_rva`, `offsets`, `warnings`).
- **File utente runtime**:
  - Log: `%LOCALAPPDATA%\CK3NextGen\logs\ck3_access_runtime.log`.
  - Persistenza sidecar atomica delle impostazioni (sopravvive a `saveConfigurationOnExit = False` senza chiamare `config.conf.save()`): `%LOCALAPPDATA%\CK3NextGen\settings.json`.
  - Stato fallback updater (migrato una tantum nelle impostazioni): `%LOCALAPPDATA%\CK3NextGen\updater_state.json`.
