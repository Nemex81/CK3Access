# Specifiche Architetturali di CK3Access (v2.0.1)

[English version](ARCHITECTURE.md)

## 1. Scopo e design fondamentale

CK3 Next Gen realizza un livello di accessibilità Zero-Mod, fuori processo e in sola lettura per Crusader Kings III (`1.21.2 Florin`) dentro NVDA.

- **Separazione rigorosa su due layer**:
  - `addon/appModules/ck3_core/`: logica di dominio pura e testabile, priva di import Win32, `ctypes`, `wx` e runtime NVDA. Contiene modelli immutabili, classificatori di schermate, macchine a stati di navigazione, localizzazione bilingue, arbitraggio vocale, flusso Quick Save, modello updater e coercizione impostazioni.
  - `addon/appModules/ck3_platform/`: adattatori di piattaforma dedicati a `ReadProcessMemory`, caricamento schema dinamico, invio input Win32, sintesi vocale/Braille/suoni NVDA, persistenza `config.conf`, download aggiornamenti HTTPS, logging runtime rotante e finestre `wx.Dialog`.
- **Punto di ingresso**: `addon/appModules/ck3.py` registra l'`AppModule` per `ck3.exe`, collega `ck3_core` e `ck3_platform`, gestisce il timer di polling adattivo (base `150`, `200` o `300 ms`), associa le scorciatoie da tastiera e chiude in sicurezza dialoghi, timer, callback e handle memoria in `terminate()`.

## 2. Garanzie di sicurezza e accessibilità

- **Confini Fail-Closed su memoria e sicurezza**:
  - Tutte le letture puntatore RAM, le ricerche nella tabella hash Robin Hood (`CGameCoatOfArmsManager`), gli offset schema (`pdxgui_schema.json`) e i controlli su download e archivi verificano limiti, allineamento, firme, allowlist host HTTPS, digest SHA-256, percorsi membri ZIP, symlink, limiti di dimensione e metadati di `manifest.ini` prima di considerare attendibili i dati.
  - `Win32ActionExecutor.send_key_vk` rifiuta di inviare tasti se `hwnd` è invalido, non è in primo piano o un modificatore (`Shift`, `Control`, `Alt`, `Win`) risulta premuto, evitando aperture accidentali del menu Start (`Ctrl+Esc`).
  - `SettingsManager` valida tutte le 15 preferenze in modo rigoroso, limita `earcon_volume` nell'intervallo `5..40` e non altera lo stato salvato in caso di input invalidi o errori di scrittura.
- **Continuità assistiva Fail-Operational**:
  - Annunci vocali, errori e fallback attivi restano sempre espliciti per il giocatore non vedente; nessun fallimento di transizione viene soppresso senza riscontro sonoro o diagnostico.
  - Il motore bilingue IT/EN in `addon/appModules/ck3_core/i18n.py` traduce solo le stringhe esclusive dell'add-on lasciando inalterati i testi nativi di CK3.

## 3. Sottosistemi per dominio

- **Layer Memoria e Schema (`ck3_platform/`)**:
  - `addon/appModules/ck3_platform/pdxgui_reader.py`: lettore principale dell'albero `CPdxGuiWidget` e costruttore di snapshot (`< 3600` righe).
  - `addon/appModules/ck3_platform/pdxgui_coa_reader.py`: lettore `CCoatOfArms` e `CGameCoatOfArmsManager` con inizializzazione dinamica `coa_schema`, scansione lineare overflow Robin Hood (`max_probe_dist` `uint8`, `psl` 1-based) e decodifica batch dei sotto-stemmi inquartati.
  - `addon/appModules/ck3_platform/pdxgui_datacontext_reader.py`: risolutore dei binding `DataContext` ereditati.
  - `addon/appModules/ck3_platform/world_state_reader.py` e `addon/appModules/ck3_platform/realm_reader.py`: stato tattico del mondo (guerre, armate, assedi, battaglie, camera) e confini territoriali.
  - `addon/appModules/ck3_platform/win32_memory_backend.py`: wrapper protetto su `ReadProcessMemory`.
  - `addon/appModules/ck3_platform/pdxgui_schema.json`: `schema_version: 4` con campi additivi `world_coa_mgr_off` e `coa_schema`, generato da `tools/extract_pdxgui_schema.py`.
- **Classificazione e Aggregazione (`ck3_core/`)**:
  - `addon/appModules/ck3_core/screen_classifier.py` smista i contenitori grezzi ai classificatori di dominio: `gameplay_classifier.py`, `interaction_classifier.py`, `intrigue_classifier.py`, `military_war_classifier.py`, `multiplayer_classifier.py`, `activities_and_dlc_classifier.py`, `dlc_court_accolades_tax_classifier.py`, `dlc_situations_legends_diarchy_classifier.py`, `dynasty_activities_secondary_classifier.py`, `faith_culture_secondary_classifier.py`, `holding_classifier.py`, `trade_windows_classifier.py`, `titles_and_laws_classifier.py`, `settings_and_rules_classifier.py`, `system_and_notifications_classifier.py`, `extended_windows_classifier.py`.
  - Helper condivisi: `row_aggregator.py`, `entity_grouping.py`, `opening_summary.py`, `text_cleaner.py`, `coa_catalog.py`, `window_catalog.py`, `notifications_catalog.py`.
- **Orchestrazione e Flussi (`ck3_core/`)**:
  - `addon/appModules/ck3_core/controller.py`: `AccessibilityController` che coordina memoria cursore, conferme C-06, pannelli virtuali, vista dettaglio entità e invio azioni (`< 4500` righe).
  - Moduli di flusso: `quicksave_flow.py`, `war_command_flow.py`, `character_realm_flow.py`, `hud_and_feed_flow.py`, `map_camera_flow.py`, `scroll_and_controls.py`, `window_actions_flow.py`, `list_navigation.py`, `row_actions.py`.
- **Sintesi Vocale, Priorità e Localizzazione Bilingue (`ck3_core/` e `ck3_platform/`)**:
  - `addon/appModules/ck3_core/speech_pipeline.py`: formattazione annunci, deduplica post-localizzazione e scala volumi earcon (`<= 40`).
  - `addon/appModules/ck3_core/speech_priority.py`: motore di priorità a 5 livelli e `NotificationHistoryBuffer` da 100 voci.
  - `addon/appModules/ck3_core/i18n.py` e `addon/appModules/ck3_core/locales/`: cataloghi bilingui IT/EN (`CATALOG_IT`, `CATALOG_EN`).
  - `addon/appModules/ck3_platform/nvda_speech.py`: adattatore voce NVDA, toggle Braille ed earcon con tetto di sicurezza.
- **Persistenza, Aggiornamenti, Logging e Dialoghi**:
  - `addon/appModules/ck3_core/version.py`: unica sorgente di verità (`ADDON_VERSION`).
  - `addon/appModules/ck3_core/settings_model.py`, `addon/appModules/ck3_platform/nvda_settings.py`, `addon/appModules/ck3_platform/settings_dialog.py`: 15 impostazioni persistenti salvate in modo atomico nel sidecar autorevole `%LOCALAPPDATA%\CK3NextGen\settings.json` con migrazione al primo avvio da `config.conf["ck3Access"]`, `logger_config.json` e `updater_state.json` (senza mai chiamare `config.conf.save()`), sincronizzazione ristretta al solo trigger esatto `app:ck3`, guardia focus/dialogo su cambio profilo e dialogo modale accessibile.
  - `addon/appModules/ck3_core/update_model.py` e `addon/appModules/ck3_platform/update_manager.py`: annuncio versione all'avvio e auto-updater GitHub Releases Fail-Closed con differimento del prompt quando la finestra Impostazioni è aperta.
  - `addon/appModules/ck3_platform/runtime_logger.py`: logger asincrono rotante `LIGHT`/`DEBUG` in `%LOCALAPPDATA%\CK3NextGen\logs`.
  - Dialoghi ausiliari: `quick_navigator_dialog.py`, `atlas_explorer_dialog.py`, `diagnostic_note_dialog.py`.

## 4. Flusso runtime end-to-end

1. **Avvio**: `AppModule.__init__` rileva la lingua NVDA, inizializza lettore memoria, stato mondo, voce, esecutore e controller, carica e applica le preferenze da `SettingsManager` (`config.conf["ck3Access"]`), sottoscrive `post_configProfileSwitch`, avvia `UpdateManager` (banner e controllo opzionale) e attiva il timer adattivo.
2. **Ciclo di polling**: `_safe_poll` chiama `AccessibilityController.poll_once()`, legge uno `UISnapshot` in sola lettura, fa avanzare `QuickSaveFlow` se attivo, assorbe i burst di preload Jomini post-`load_screen` tramite `TransitionBurstGuard`, aggiorna code guerra/feed/notifiche (silenziate durante le transizioni di Quick Save), rileva cambi schermata o scheda ed emette voce/Braille/earcon secondo priorità.
3. **Azioni utente**: gli script da tastiera passano da `AppModule` ad `AccessibilityController`, con passthrough nativo in `editing_mode` quando dovuto, oppure aprono i dialoghi `wx` (`Impostazioni`, `Navigatore Rapido`, `Atlante`, `Nota Diagnostica`). Le modifiche tramite scorciatoia rapida si sincronizzano bidirezionalmente su `config.conf["ck3Access"]`.
4. **Chiusura**: `AppModule.terminate()` imposta `_terminated = True`, annulla `UpdateManager`, chiude dialoghi di aggiornamento, impostazioni e ausiliari, deregistra il cambio profilo, spegne controller, esecutore, world reader e provider, chiude il logger runtime e ripulisce i sottomoduli fuori da `unittest`.

## 5. Pipeline di verifica, deploy e pacchettizzazione

- **Test automatizzati**: `python -B -m unittest discover -s tests -p "test_*.py"` verifica logica, purezza AST di `ck3_core`, soglie di righe (`controller.py < 4500`, `pdxgui_reader.py < 3600`), igiene UTF-8 senza BOM e CRLF, parità file di deploy (`83` file), unicità scorciatoie e test anti-drift documentale (`tests/test_docs_architecture_api.py`).
- **Rigenerazione schema**: `tools/extract_pdxgui_schema.py` e `scripts/update_ck3_schema_and_deploy.ps1` estraggono e validano `pdxgui_schema.json` (incluso `coa_schema.available == True`) dopo aggiornamenti di CK3.
- **Deploy e pacchetto**: `scripts/deploy_nvda_addon.ps1` compila tutti i `.py`, esegue backup preventivo, copia `83` file e verifica gli hash SHA-256 `1:1`. `scripts/build_nvda_addon_package.ps1` genera `dist/ck3-<version>.nvda-addon`.
