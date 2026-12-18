$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $root "addon"
$dist = Join-Path $root "dist"
$manifest = Get-Content (Join-Path $src "manifest.ini") -Raw
if ($manifest -notmatch '(?m)^\s*version\s*=\s*(\S+)') { throw "version non trovata nel manifest" }
$version = $Matches[1]
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$out = Join-Path $dist ("ck3-" + $version + ".nvda-addon")
if (Test-Path $out) { Remove-Item $out -Force }
$srcFull = (Resolve-Path $src).Path.TrimEnd('\')
$zip = [System.IO.Compression.ZipFile]::Open($out, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    Get-ChildItem $srcFull -Recurse -File -Force |
        Where-Object { $_.Extension -ne ".pyc" -and $_.FullName -notmatch '\\__pycache__\\' } |
        ForEach-Object {
            $rel = $_.FullName.Substring($srcFull.Length + 1).Replace('\', '/')
            [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $rel, [System.IO.Compression.CompressionLevel]::Optimal)
        }
} finally { $zip.Dispose() }
$z = [System.IO.Compression.ZipFile]::OpenRead($out)
$n = $z.Entries.Count
$hasManifest = ($z.Entries | Where-Object { $_.FullName -eq "manifest.ini" }).Count
$bad = ($z.Entries | Where-Object { $_.FullName -match '\\|__pycache__|\.pyc$' }).Count
$z.Dispose()
Write-Output "PACCHETTO=$out FILE=$n MANIFEST=$hasManifest ANOMALIE=$bad"
Write-Output ("SHA256=" + (Get-FileHash $out -Algorithm SHA256).Hash)
