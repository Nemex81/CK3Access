# Aggiornamento amministratore dello schema PDXGUI per nuova build CK3, test e deploy SHA-256
[CmdletBinding()]
param(
    [string]$Ck3Dir = "",
    [string]$TargetAddonDir = (Join-Path $env:APPDATA "nvda\addons\ck3"),
    [switch]$SkipTests,
    [switch]$SkipDeploy,
    [switch]$BuildPackage,
    [switch]$RebuildAdjacencies
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$ExtractorPath = Join-Path $ProjectRoot "tools\extract_pdxgui_schema.py"
$SchemaPath = Join-Path $ProjectRoot "addon\appModules\ck3_platform\pdxgui_schema.json"
$DeployScript = Join-Path $ScriptDir "deploy_nvda_addon.ps1"
$PackageScript = Join-Path $ScriptDir "build_nvda_addon_package.ps1"
$AtlasBuilderPath = Join-Path $ProjectRoot "tools\build_map_atlas.py"

if (-not (Test-Path -LiteralPath $ExtractorPath)) {
    throw "Estrattore non trovato: $ExtractorPath"
}

$SchemaDir = Split-Path -Parent $SchemaPath
$TempSchemaPath = Join-Path $SchemaDir ("pdxgui_schema.tmp." + $PID + ".json")

if (Test-Path -LiteralPath $SchemaPath) {
    Write-Host "0. Schema precedente rilevato:"
    & python -B -c "import json,sys; s=json.load(open(sys.argv[1],encoding='utf-8')); pe=s.get('pe_metadata',{}); print('   Build precedente:', s.get('game_version'), '| rev:', s.get('titus_rev'), '| TS:', pe.get('time_date_stamp'))" $SchemaPath
    if ($LASTEXITCODE -ne 0) {
        throw "Impossibile leggere lo schema precedente: $SchemaPath"
    }
}

try {
    Write-Host "1. Estrazione schema fail-closed dalla build CK3 installata..."
    $ExtractArgs = @("-B", $ExtractorPath, "--out", $TempSchemaPath)
    if (-not [string]::IsNullOrWhiteSpace($Ck3Dir)) {
        $ExtractArgs += @("--ck3-dir", $Ck3Dir)
    }
    & python @ExtractArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Estrazione schema fallita (exit code $LASTEXITCODE). Nessuna modifica applicata a pdxgui_schema.json."
    }

    Write-Host "2. Validazione integrita' strutturale del nuovo schema..."
    $ValidatePy = @'
import json, sys
s = json.load(open(sys.argv[1], encoding="utf-8"))
errs = []
if int(s.get("schema_version", 0)) < 4:
    errs.append("schema_version=" + str(s.get("schema_version")))
if s.get("missing_classes"):
    errs.append("missing_classes=" + str(s.get("missing_classes")))
vts = s.get("vtable_rvas") or {}
if len(vts) < 41:
    errs.append("vtable_rvas=" + str(len(vts)))
wm = s.get("world_map_schema") or {}
for flag in ("available", "tactical_available", "feed_available"):
    if not wm.get(flag):
        errs.append("world_map_schema." + flag + "=" + str(wm.get(flag)))
if not (s.get("datacontext_schema") or {}).get("available"):
    errs.append("datacontext_schema.available=False")
if not (s.get("message_feed_schema") or {}).get("available"):
    errs.append("message_feed_schema.available=False")
if not (s.get("coa_schema") or {}).get("available"):
    errs.append("coa_schema.available=False")
if errs:
    print("ERRORE VALIDAZIONE SCHEMA:", "; ".join(errs))
    sys.exit(2)
pe = s.get("pe_metadata") or {}
print(
    "   OK: version=" + str(s.get("game_version"))
    + " | rev=" + str(s.get("titus_rev"))
    + " | TS=" + str(pe.get("time_date_stamp"))
    + " | gui_mgr_rva=" + str(s.get("gui_mgr_rva"))
    + " | vtables=" + str(len(vts))
)
'@
    $ValidatePy | & python -B - $TempSchemaPath
    if ($LASTEXITCODE -ne 0) {
        throw "Validazione del nuovo schema non superata. Schema precedente preservato."
    }

    Write-Host "3. Sostituzione atomica di pdxgui_schema.json..."
    Move-Item -LiteralPath $TempSchemaPath -Destination $SchemaPath -Force

    if ($RebuildAdjacencies) {
        Write-Host "3b. Rigenerazione grafo adiacenze province (senza toccare map_atlas.json)..."
        $AdjArgs = @("-B", $AtlasBuilderPath, "--adjacencies-only")
        if (-not [string]::IsNullOrWhiteSpace($Ck3Dir)) {
            $AdjArgs += @("--ck3-dir", $Ck3Dir)
        }
        & python @AdjArgs
        if ($LASTEXITCODE -ne 0) {
            throw "Rigenerazione province_adjacencies.json fallita (exit code $LASTEXITCODE)."
        }
    }
}
finally {
    if (Test-Path -LiteralPath $TempSchemaPath) {
        Remove-Item -LiteralPath $TempSchemaPath -Force -ErrorAction SilentlyContinue
    }
}

if (-not $SkipTests) {
    Write-Host "4. Esecuzione suite unitaria completa (unittest)..."
    Push-Location $ProjectRoot
    try {
        & python -B -m unittest discover -s tests -p "test_*.py"
        if ($LASTEXITCODE -ne 0) {
            throw "Suite unitaria fallita dopo l'aggiornamento dello schema."
        }
    }
    finally {
        Pop-Location
    }
} else {
    Write-Host "4. Suite unitaria saltata su richiesta (-SkipTests)."
}

if (-not $SkipDeploy) {
    if (-not (Test-Path -LiteralPath $DeployScript)) {
        throw "Script di deploy non trovato: $DeployScript"
    }
    Write-Host "5. Deploy verificato SHA-256 nell'add-on NVDA..."
    & $DeployScript -TargetAddonDir $TargetAddonDir
    if ($LASTEXITCODE -ne 0) {
        throw "Deploy fallito (exit code $LASTEXITCODE)."
    }
} else {
    Write-Host "5. Deploy saltato su richiesta (-SkipDeploy)."
}

if ($BuildPackage) {
    if (-not (Test-Path -LiteralPath $PackageScript)) {
        throw "Script pacchetto non trovato: $PackageScript"
    }
    Write-Host "6. Costruzione pacchetto .nvda-addon..."
    & $PackageScript
    if ($LASTEXITCODE -ne 0) {
        throw "Costruzione pacchetto fallita (exit code $LASTEXITCODE)."
    }
}

Write-Host "COMPLETATO: ricarica il plugin in NVDA con Control più Insert più F3 e verifica con Insert più Shift più S."
