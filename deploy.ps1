param(
    [string]$Dist = $env:EXULT_DIST,
    [switch]$ArchiveOnly
)

$ErrorActionPreference = "Stop"
$workspace = $PSScriptRoot
if (-not $Dist) { $Dist = "D:\Game\Ultima7_VO_1.1" }
$Dist = (Resolve-Path -LiteralPath $Dist).ProviderPath
if (-not (Test-Path -LiteralPath (Join-Path $Dist "Exult") -PathType Container)) {
    throw "Expected an Exult directory under $Dist"
}
$null = Get-Command 7z -CommandType Application -ErrorAction Stop
if (-not $ArchiveOnly) {
    Write-Host "=== Step 1: Copy .exe and .dll to Exult/ ==="
    Get-ChildItem -Path $workspace -Filter *.exe | Copy-Item -Destination "$dist\Exult\" -Force
    Get-ChildItem -Path $workspace -Filter *.dll | Copy-Item -Destination "$dist\Exult\" -Force

    Write-Host "=== Step 2: Copy voice core files & usecode.zh ==="
    $voiceDest = "$dist\Ultima_7\patch\voice_acting"
    if (-not (Test-Path $voiceDest)) { New-Item -ItemType Directory -Path $voiceDest -Force | Out-Null }
    Copy-Item -Path "$workspace\voice\*.idx" -Destination $voiceDest -Force
    Copy-Item -Path "$workspace\voice\*.pak" -Destination $voiceDest -Force
    Copy-Item -Path "$workspace\voice\bilingual_map.dat" -Destination $voiceDest -Force

    $patchDest = "$dist\Ultima_7\patch"
    if (-not (Test-Path $patchDest)) { New-Item -ItemType Directory -Path $patchDest -Force | Out-Null }
    if (Test-Path "$workspace\tools\voice_acting\_live\usecode.zh") {
        Copy-Item -Path "$workspace\tools\voice_acting\_live\usecode.zh" -Destination "$patchDest\" -Force
    }
    if (Test-Path "$workspace\tools\voice_acting\_live\usecode.dual") {
        Copy-Item -Path "$workspace\tools\voice_acting\_live\usecode.dual" -Destination "$patchDest\" -Force
        Copy-Item -Path "$workspace\tools\voice_acting\_live\dual_map.dat" -Destination "$voiceDest\" -Force
    }

    Write-Host "=== Step 2b: Copy autonote files ==="
    foreach ($file in @("autonotes.txt", "autonotes_zh.txt")) {
        $src = "$workspace\data\bg\$file"
        if (Test-Path $src) {
            Copy-Item -Path $src -Destination "$patchDest\" -Force
            Write-Host "  Copied $file -> $patchDest"
        } else {
            Write-Host "  WARNING: $src not found, skipping"
        }
    }
}

# Build outside the installation. Never replace a previous release on failure.
$dateTag = Get-Date -Format "yyyyMMdd_HHmmss"
$out = Join-Path (Split-Path $Dist -Parent) "U7_dual_$dateTag.7z"
if (Test-Path -LiteralPath $out) { throw "Archive already exists: $out" }
$stage = "$out.$([guid]::NewGuid()).tmp.7z"
$exclude = @("-xr!STATIC", "-xr!gamedat", "-xr!*.sav", "-xr!voice_acting_log.csv",
             "-xr!.env", "-xr!.env.*", "-xr!*.log", "-xr!*.bak")
Push-Location -LiteralPath $Dist
try {
    & 7z a -t7z -mx=9 -mfb=273 -ms=on $stage "*" @exclude
    if ($LASTEXITCODE -ne 0) { throw "7z archive failed: $LASTEXITCODE" }
    & 7z t $stage
    if ($LASTEXITCODE -ne 0) { throw "7z verification failed: $LASTEXITCODE" }
    Move-Item -LiteralPath $stage -Destination $out
} finally {
    Pop-Location
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Force }
}
Write-Host "Archive: $out"
