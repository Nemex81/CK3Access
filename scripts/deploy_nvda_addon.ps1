# Deploy sicuro dell'add-on NVDA ck3 con backup preventivo e verifica bytecode
[CmdletBinding()]
param(
    [string]$TargetAddonDir = (Join-Path $env:APPDATA "nvda\addons\ck3"),
    [string]$BackupRoot = (Join-Path $env:OneDrive "progetti dei frati\accessible games\ck3 access manager\archivi\ck3_nextgen\backups")
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$SourceAddonDir = Join-Path $ProjectRoot "addon"

if (-not (Test-Path -LiteralPath $SourceAddonDir)) {
    throw "Sorgente add-on non trovato: $SourceAddonDir"
}

Write-Host "1. Verifica compilazione Python preventiva..."
$PyFiles = Get-ChildItem -LiteralPath $SourceAddonDir -Recurse -Filter "*.py"
foreach ($f in $PyFiles) {
    & python -B -m py_compile $f.FullName
    if ($LASTEXITCODE -ne 0) {
        throw "Errore di sintassi Python in $($f.FullName)"
    }
}
Write-Host "   OK: $($PyFiles.Count) file .py compilabili senza errori."

if (Test-Path -LiteralPath $TargetAddonDir) {
    $Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $BackupDest = Join-Path $BackupRoot "ck3_backup_$Stamp"
    New-Item -ItemType Directory -Path $BackupDest -Force | Out-Null
    Write-Host "2. Backup preventivo dell'add-on esistente in $BackupDest..."
    Get-ChildItem -LiteralPath $TargetAddonDir -Force | Copy-Item -Destination $BackupDest -Recurse -Force
    $BackedUpCount = (Get-ChildItem -LiteralPath $BackupDest -Recurse -File).Count
    if ($BackedUpCount -eq 0) {
        throw "Backup preventivo vuoto in ${BackupDest}: impossibile procedere con il deploy."
    }
    Write-Host "   OK: backup completato ($BackedUpCount file salvati)."
} else {
    Write-Host "2. Nessun add-on precedente in $TargetAddonDir, creazione cartella."
    New-Item -ItemType Directory -Path $TargetAddonDir -Force | Out-Null
}

Write-Host "3. Pulizia mirata vecchi sorgenti appModules/ck3* e copia nuova build..."
$PendingInstallDir = "${TargetAddonDir}.pendingInstall"
if (Test-Path -LiteralPath $PendingInstallDir) {
    Remove-Item -LiteralPath $PendingInstallDir -Recurse -Force
    Write-Host "   OK: rimossa cartella residua $PendingInstallDir"
}
$NvdaUserDir = Split-Path -Parent (Split-Path -Parent $TargetAddonDir)
$AddonsStatePath = Join-Path $NvdaUserDir "addonsState.json"
if (Test-Path -LiteralPath $AddonsStatePath) {
    try {
        $StateObj = Get-Content -LiteralPath $AddonsStatePath -Raw -Encoding UTF8 | ConvertFrom-Json
        $StateChanged = $false
        $AddonKey = (Split-Path -Leaf $TargetAddonDir).ToLowerInvariant()
        $PendingProps = 'pendingInstallsSet', 'pendingRemovesSet'
        foreach ($propName in $PendingProps) {
            if ($null -ne $StateObj.PSObject.Properties[$propName]) {
                $curItems = @($StateObj.$propName)
                $filtered = @($curItems | Where-Object { ([string]$_).ToLowerInvariant() -ne $AddonKey })
                if ($filtered.Count -ne $curItems.Count) {
                    $StateObj.$propName = $filtered
                    $StateChanged = $true
                }
            }
        }
        if ($StateChanged) {
            $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
            [System.IO.File]::WriteAllText($AddonsStatePath, ($StateObj | ConvertTo-Json -Compress -Depth 10), $utf8NoBom)
            Write-Host "   OK: rimosso '$AddonKey' dai set pending in addonsState.json"
        }
    } catch {
        Write-Warning "Impossibile aggiornare addonsState.json: $($_.Exception.Message)"
    }
}
$TargetAppModules = Join-Path $TargetAddonDir "appModules"
if (Test-Path -LiteralPath $TargetAppModules) {
    foreach ($sub in @("shared", "ck3_core", "ck3_platform")) {
        $subPath = Join-Path $TargetAppModules $sub
        if (Test-Path -LiteralPath $subPath) {
            Remove-Item -LiteralPath $subPath -Recurse -Force
        }
    }
}

Copy-Item -LiteralPath (Join-Path $SourceAddonDir "manifest.ini") -Destination (Join-Path $TargetAddonDir "manifest.ini") -Force
New-Item -ItemType Directory -Path $TargetAppModules -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $SourceAddonDir "appModules\ck3.py") -Destination (Join-Path $TargetAppModules "ck3.py") -Force
Copy-Item -LiteralPath (Join-Path $SourceAddonDir "appModules\ck3_core") -Destination (Join-Path $TargetAppModules "ck3_core") -Recurse -Force
Copy-Item -LiteralPath (Join-Path $SourceAddonDir "appModules\ck3_platform") -Destination (Join-Path $TargetAppModules "ck3_platform") -Recurse -Force
$SourceDocDir = Join-Path $SourceAddonDir "doc"
$TargetDocDir = Join-Path $TargetAddonDir "doc"
if (Test-Path -LiteralPath $SourceDocDir) {
    if (Test-Path -LiteralPath $TargetDocDir) {
        Remove-Item -LiteralPath $TargetDocDir -Recurse -Force
    }
    Copy-Item -LiteralPath $SourceDocDir -Destination $TargetDocDir -Recurse -Force
}

# Rimuovi eventuali __pycache__ dentro sorgente e destinazione per evitare bytecode stantii
foreach ($baseAppModules in @((Join-Path $SourceAddonDir "appModules"), $TargetAppModules)) {
    foreach ($cacheDir in @(
        (Join-Path $baseAppModules "__pycache__"),
        (Join-Path $baseAppModules "ck3_core\__pycache__"),
        (Join-Path $baseAppModules "ck3_core\locales\__pycache__"),
        (Join-Path $baseAppModules "ck3_platform\__pycache__")
    )) {
        if (Test-Path -LiteralPath $cacheDir) {
            Remove-Item -LiteralPath $cacheDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host "4. Verifica integrita' SHA-256 post-deploy..."
$Checks = @(
    @("manifest.ini", "manifest.ini"),
    @("appModules\ck3.py", "appModules\ck3.py"),
    @("appModules\ck3_core\__init__.py", "appModules\ck3_core\__init__.py"),
    @("appModules\ck3_core\version.py", "appModules\ck3_core\version.py"),
    @("appModules\ck3_core\update_model.py", "appModules\ck3_core\update_model.py"),
    @("appModules\ck3_core\i18n.py", "appModules\ck3_core\i18n.py"),
    @("appModules\ck3_core\locales\__init__.py", "appModules\ck3_core\locales\__init__.py"),
    @("appModules\ck3_core\locales\common_it.py", "appModules\ck3_core\locales\common_it.py"),
    @("appModules\ck3_core\locales\common_en.py", "appModules\ck3_core\locales\common_en.py"),
    @("appModules\ck3_core\locales\help_it.py", "appModules\ck3_core\locales\help_it.py"),
    @("appModules\ck3_core\locales\help_en.py", "appModules\ck3_core\locales\help_en.py"),
    @("appModules\ck3_core\locales\views_it.py", "appModules\ck3_core\locales\views_it.py"),
    @("appModules\ck3_core\locales\views_en.py", "appModules\ck3_core\locales\views_en.py"),
    @("appModules\ck3_core\models.py", "appModules\ck3_core\models.py"),
    @("appModules\ck3_core\entity_grouping.py", "appModules\ck3_core\entity_grouping.py"),
    @("appModules\ck3_core\controller.py", "appModules\ck3_core\controller.py"),
    @("appModules\ck3_core\screen_classifier.py", "appModules\ck3_core\screen_classifier.py"),
    @("appModules\ck3_core\gameplay_classifier.py", "appModules\ck3_core\gameplay_classifier.py"),
    @("appModules\ck3_core\holding_classifier.py", "appModules\ck3_core\holding_classifier.py"),
    @("appModules\ck3_core\trade_windows_classifier.py", "appModules\ck3_core\trade_windows_classifier.py"),
    @("appModules\ck3_core\text_cleaner.py", "appModules\ck3_core\text_cleaner.py"),
    @("appModules\ck3_core\speech_pipeline.py", "appModules\ck3_core\speech_pipeline.py"),
    @("appModules\ck3_core\speech_priority.py", "appModules\ck3_core\speech_priority.py"),
    @("appModules\ck3_core\window_catalog.py", "appModules\ck3_core\window_catalog.py"),
    @("appModules\ck3_core\row_aggregator.py", "appModules\ck3_core\row_aggregator.py"),
    @("appModules\ck3_core\map_atlas.py", "appModules\ck3_core\map_atlas.py"),
    @("appModules\ck3_core\diagnostics_session.py", "appModules\ck3_core\diagnostics_session.py"),
    @("appModules\ck3_core\quick_navigator.py", "appModules\ck3_core\quick_navigator.py"),
    @("appModules\ck3_core\atlas_explorer.py", "appModules\ck3_core\atlas_explorer.py"),
    @("appModules\ck3_core\system_and_notifications_classifier.py", "appModules\ck3_core\system_and_notifications_classifier.py"),
    @("appModules\ck3_core\interaction_classifier.py", "appModules\ck3_core\interaction_classifier.py"),
    @("appModules\ck3_core\intrigue_classifier.py", "appModules\ck3_core\intrigue_classifier.py"),
    @("appModules\ck3_core\military_war_classifier.py", "appModules\ck3_core\military_war_classifier.py"),
    @("appModules\ck3_core\multiplayer_classifier.py", "appModules\ck3_core\multiplayer_classifier.py"),
    @("appModules\ck3_core\war_command_flow.py", "appModules\ck3_core\war_command_flow.py"),
    @("appModules\ck3_core\realm_strategy_classifier.py", "appModules\ck3_core\realm_strategy_classifier.py"),
    @("appModules\ck3_core\activities_and_dlc_classifier.py", "appModules\ck3_core\activities_and_dlc_classifier.py"),
    @("appModules\ck3_core\dlc_court_accolades_tax_classifier.py", "appModules\ck3_core\dlc_court_accolades_tax_classifier.py"),
    @("appModules\ck3_core\dlc_situations_legends_diarchy_classifier.py", "appModules\ck3_core\dlc_situations_legends_diarchy_classifier.py"),
    @("appModules\ck3_core\dynasty_activities_secondary_classifier.py", "appModules\ck3_core\dynasty_activities_secondary_classifier.py"),
    @("appModules\ck3_core\extended_windows_classifier.py", "appModules\ck3_core\extended_windows_classifier.py"),
    @("appModules\ck3_core\faith_culture_secondary_classifier.py", "appModules\ck3_core\faith_culture_secondary_classifier.py"),
    @("appModules\ck3_core\titles_and_laws_classifier.py", "appModules\ck3_core\titles_and_laws_classifier.py"),
    @("appModules\ck3_core\strategy_and_dlc_classifier.py", "appModules\ck3_core\strategy_and_dlc_classifier.py"),
    @("appModules\ck3_core\tactical_map.py", "appModules\ck3_core\tactical_map.py"),
    @("appModules\ck3_core\opening_summary.py", "appModules\ck3_core\opening_summary.py"),
    @("appModules\ck3_core\quicksave_flow.py", "appModules\ck3_core\quicksave_flow.py"),
    @("appModules\ck3_core\settings_model.py", "appModules\ck3_core\settings_model.py"),
    @("appModules\ck3_core\list_navigation.py", "appModules\ck3_core\list_navigation.py"),
    @("appModules\ck3_core\row_actions.py", "appModules\ck3_core\row_actions.py"),
    @("appModules\ck3_core\help_catalog.py", "appModules\ck3_core\help_catalog.py"),
    @("appModules\ck3_core\hud_quick_actions.py", "appModules\ck3_core\hud_quick_actions.py"),
    @("appModules\ck3_core\settings_and_rules_classifier.py", "appModules\ck3_core\settings_and_rules_classifier.py"),
    @("appModules\ck3_core\notifications_catalog.py", "appModules\ck3_core\notifications_catalog.py"),
    @("appModules\ck3_core\coa_catalog.py", "appModules\ck3_core\coa_catalog.py"),
    @("appModules\ck3_core\scroll_and_controls.py", "appModules\ck3_core\scroll_and_controls.py"),
    @("appModules\ck3_core\map_camera_flow.py", "appModules\ck3_core\map_camera_flow.py"),
    @("appModules\ck3_core\hud_and_feed_flow.py", "appModules\ck3_core\hud_and_feed_flow.py"),
    @("appModules\ck3_core\character_realm_flow.py", "appModules\ck3_core\character_realm_flow.py"),
    @("appModules\ck3_platform\realm_reader.py", "appModules\ck3_platform\realm_reader.py"),
    @("appModules\ck3_platform\province_adjacencies.json", "appModules\ck3_platform\province_adjacencies.json"),
    @("appModules\ck3_core\window_actions_flow.py", "appModules\ck3_core\window_actions_flow.py"),
    @("appModules\ck3_platform\__init__.py", "appModules\ck3_platform\__init__.py"),
    @("appModules\ck3_platform\nvda_speech.py", "appModules\ck3_platform\nvda_speech.py"),
    @("appModules\ck3_platform\nvda_settings.py", "appModules\ck3_platform\nvda_settings.py"),
    @("appModules\ck3_platform\settings_dialog.py", "appModules\ck3_platform\settings_dialog.py"),
    @("appModules\ck3_platform\action_executor.py", "appModules\ck3_platform\action_executor.py"),
    @("appModules\ck3_platform\pdxgui_reader.py", "appModules\ck3_platform\pdxgui_reader.py"),
    @("appModules\ck3_platform\win32_memory_backend.py", "appModules\ck3_platform\win32_memory_backend.py"),
    @("appModules\ck3_platform\pdxgui_coa_reader.py", "appModules\ck3_platform\pdxgui_coa_reader.py"),
    @("appModules\ck3_platform\pdxgui_datacontext_reader.py", "appModules\ck3_platform\pdxgui_datacontext_reader.py"),
    @("appModules\ck3_platform\runtime_logger.py", "appModules\ck3_platform\runtime_logger.py"),
    @("appModules\ck3_platform\update_manager.py", "appModules\ck3_platform\update_manager.py"),
    @("appModules\ck3_platform\pdxgui_structures.py", "appModules\ck3_platform\pdxgui_structures.py"),
    @("appModules\ck3_platform\world_state_reader.py", "appModules\ck3_platform\world_state_reader.py"),
    @("appModules\ck3_platform\quick_navigator_dialog.py", "appModules\ck3_platform\quick_navigator_dialog.py"),
    @("appModules\ck3_platform\atlas_explorer_dialog.py", "appModules\ck3_platform\atlas_explorer_dialog.py"),
    @("appModules\ck3_platform\diagnostic_note_dialog.py", "appModules\ck3_platform\diagnostic_note_dialog.py"),
    @("appModules\ck3_platform\pdxgui_schema.json", "appModules\ck3_platform\pdxgui_schema.json"),
    @("appModules\ck3_platform\gdo_localization_it.json", "appModules\ck3_platform\gdo_localization_it.json"),
    @("appModules\ck3_platform\map_atlas.json", "appModules\ck3_platform\map_atlas.json"),
    @("doc\en\readme.html", "doc\en\readme.html"),
    @("doc\it\readme.html", "doc\it\readme.html")
)
$SourceCount = (Get-ChildItem -LiteralPath $SourceAddonDir -Recurse -File | Where-Object { $_.FullName -notmatch '\\__pycache__\\' -and $_.Extension -ne '.pyc' }).Count
if ($SourceCount -ne $Checks.Count) {
    throw "Copertura deploy incompleta: $SourceCount file sorgente vs $($Checks.Count) in Checks"
}
foreach ($pair in $Checks) {
    $srcHash = (Get-FileHash -LiteralPath (Join-Path $SourceAddonDir $pair[0]) -Algorithm SHA256).Hash
    $dstHash = (Get-FileHash -LiteralPath (Join-Path $TargetAddonDir $pair[1]) -Algorithm SHA256).Hash
    if ($srcHash -ne $dstHash) {
        throw "Mismatch SHA-256 per $($pair[1]): $srcHash vs $dstHash"
    }
    Write-Host "   SHA256 OK: $($pair[1]) ($($dstHash.Substring(0, 12)))"
}
Write-Host "Deploy completato con successo."
