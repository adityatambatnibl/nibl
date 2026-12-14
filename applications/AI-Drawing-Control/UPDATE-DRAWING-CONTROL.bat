@echo off
REM =====================================================================================
REM  UPDATE DRAWING CONTROL ONLY
REM  Put this file in D:\nibl-main-new\applications\AI-Drawing-Control (fresh clone of GitHub main)
REM  and double-click it. It asks for Administrator.
REM  - shows which Drawing Control files are new / changed, asks y/N
REM  - backup (database + old files), copies ONLY new/changed files (nothing deleted)
REM  - builds the screens if they changed, restarts ONLY Drawing Control, checks it
REM  - .env, data, uploaded drawings: never touched. Portal, OIPM, NPD, DER, IT Support: not touched.
REM =====================================================================================
net session >nul 2>&1
if errorlevel 1 (
    echo Asking for Administrator permission...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
set "DC_UPDATE_BAT=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:DC_UPDATE_BAT); $m='#__'+'PS__#'; $p=$t.Split([string[]]@($m),[StringSplitOptions]::None); Invoke-Expression $p[1]"
echo.
pause
exit /b
#__PS__#
# ===== UPDATE DRAWING CONTROL ONLY =====
# Source: the folder this bat is in (D:\nibl-main-new\applications\AI-Drawing-Control - a fresh clone of GitHub main).
# Target: the LIVE Drawing Control folder (found from the NIBL-AIDrawing-API service, normally D:\NIBL-PORTAL\...).
# Copies only NEW or CHANGED files. Deletes nothing. Never touches .env, data, venv, node_modules, logs.
# Portal, OIPM, NPD, DER, IT Support: not touched, not restarted.
$ErrorActionPreference = "Continue"
$Src = Split-Path -Parent $env:DC_UPDATE_BAT
$Svc = "NIBL-AIDrawing-API"; $Port = 8002
$SkipDirs  = @("data", "venv", ".venv", "node_modules", "dist", "logs", "__pycache__", ".pytest_cache", ".git")
$SkipFiles = @(".env", "*.log", "*.pyc", ".library-scan-cache.json")
function Say([string]$m, [string]$c = "Gray") { Write-Host $m -ForegroundColor $c }
function Step([string]$m) { Write-Host ""; Write-Host ">> $m" -ForegroundColor Cyan }
function Stop-Now([string]$m) { Say ""; Say "STOPPED: $m" Red; Say "Nothing was changed." Yellow; exit 1 }

Say ""; Say "=== NIBL - update DRAWING CONTROL only ===" Cyan

# ---- where Drawing Control runs
if (-not (Get-Service -Name $Svc -ErrorAction SilentlyContinue)) { Stop-Now "Service $Svc not found - run this on the server." }
$beDir = (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Services\$Svc\Parameters" -Name AppDirectory -ErrorAction SilentlyContinue).AppDirectory
if (-not $beDir) { Stop-Now "Could not read where $Svc runs from." }
$Dst  = Split-Path -Parent $beDir                                  # ...\applications\AI-Drawing-Control
$Root = Split-Path -Parent (Split-Path -Parent $Dst)                # ...\NIBL-PORTAL
if (-not (Test-Path (Join-Path $Src "backend\main.py")) -or -not (Test-Path (Join-Path $Src "frontend\package.json"))) {
    Stop-Now "Put this file inside the Drawing Control folder of the NEW copy (D:\nibl-main-new\applications\AI-Drawing-Control)."
}
if ((Resolve-Path $Src).Path.TrimEnd("\") -eq (Resolve-Path $Dst).Path.TrimEnd("\")) {
    Stop-Now "This file is inside the LIVE folder. Put it in D:\nibl-main-new\applications\AI-Drawing-Control (fresh clone) and run it there."
}
Say "   new code : $Src"
Say "   live     : $Dst"
$repo = Split-Path -Parent (Split-Path -Parent $Src)
$commit = ""
if (Get-Command git -ErrorAction SilentlyContinue) { $commit = ((& git -C $repo log -1 --format="%h  %s  (%cr)" 2>$null) -join "") }
if ($commit) { Say "   version  : $commit" Green }

# ---- compare (by content; line endings ignored)
function Test-Skip([string]$rel) {
    $parts = $rel.Split("\")
    for ($i = 0; $i -lt $parts.Count - 1; $i++) { if ($SkipDirs -contains $parts[$i]) { return $true } }
    foreach ($p in $SkipFiles) { if ($parts[-1] -like $p) { return $true } }
    return $false
}
function Get-Files([string]$root) {
    $list = New-Object System.Collections.Generic.List[string]
    $base = (Resolve-Path -LiteralPath $root).Path.TrimEnd("\") + "\"
    $stack = New-Object System.Collections.Generic.Stack[string]; $stack.Push($base.TrimEnd("\"))
    while ($stack.Count -gt 0) {
        foreach ($e in Get-ChildItem -LiteralPath $stack.Pop() -Force -ErrorAction SilentlyContinue) {
            if ($e.PSIsContainer) { if ($SkipDirs -notcontains $e.Name) { $stack.Push($e.FullName) } }
            else { $rel = $e.FullName.Substring($base.Length); if (-not (Test-Skip $rel)) { $list.Add($rel) } }
        }
    }
    return @($list)
}
$sha = [Security.Cryptography.SHA256]::Create()
function Get-Hash([string]$f) {
    $enc = [Text.Encoding]::GetEncoding(28591)          # byte-for-byte; only CR removed (line endings ignored)
    $txt = $enc.GetString([IO.File]::ReadAllBytes($f)).Replace("`r", "")
    return [Convert]::ToBase64String($sha.ComputeHash($enc.GetBytes($txt)))
}

Step "1/6  What is different"
$new = @(); $changed = @()
foreach ($rel in (Get-Files $Src)) {
    if ($rel -like "*.bat" -and $rel -notlike "*\*" -and $rel -like "UPDATE-DRAWING-CONTROL*") { continue }   # this file itself
    $t = Join-Path $Dst $rel
    if (-not (Test-Path -LiteralPath $t)) { $new += $rel }
    elseif ((Get-Hash (Join-Path $Src $rel)) -ne (Get-Hash $t)) { $changed += $rel }
}
foreach ($x in $new) { Say "   + NEW      $x" Green }
foreach ($x in $changed) { Say "   ~ CHANGED  $x" Yellow }
$all = @($new) + @($changed)
if ($all.Count -eq 0) { Say ""; Say "   Nothing to update - live Drawing Control is already the same." Green; exit 0 }
Say ""
Say "   $($new.Count) new, $($changed.Count) changed. Nothing will be deleted." White
$a = Read-Host "   Update the LIVE Drawing Control with these files? [y/N]"
if ($a -notmatch '^[yY]') { Say "   Nothing done."; exit 0 }

# ---- settings / backup folder
$BackupDir = "D:\NIBL-BACKUPS"; $Nssm = $null
$cfgFile = Join-Path $Root "scripts\switch\deploy-config.ps1"
if (Test-Path $cfgFile) { . $cfgFile; if ($Cfg.BackupDir) { $BackupDir = $Cfg.BackupDir }; $Nssm = $Cfg.Nssm }
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Bk = Join-Path $BackupDir "drawing-update-$stamp"
New-Item -ItemType Directory -Force -Path $Bk | Out-Null
Start-Transcript -LiteralPath (Join-Path $Bk "update.log") | Out-Null
foreach ($x in $new) { Write-Output "NEW     $x" }; foreach ($x in $changed) { Write-Output "CHANGED $x" }

function Restart-Dc {
    if ($Nssm -and (Test-Path $Nssm)) { & $Nssm stop $Svc 2>&1 | Out-Null } else { Stop-Service $Svc -Force -ErrorAction SilentlyContinue }
    for ($k = 0; $k -lt 30; $k++) { if ((Get-Service $Svc).Status -eq "Stopped") { break }; Start-Sleep 1 }
    if ($Nssm -and (Test-Path $Nssm)) { & $Nssm start $Svc 2>&1 | Out-Null } else { Start-Service $Svc -ErrorAction SilentlyContinue }
}
function Wait-Up([int]$sec) {
    for ($k = 0; $k -lt $sec; $k += 3) {
        try { if ((Invoke-WebRequest "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200) { return $true } } catch { }
        Start-Sleep 3
    }
    return $false
}

$copied = $false
$py = Join-Path $Dst "backend\venv\Scripts\python.exe"
try {
    Step "2/6  Quick check of the new code"
    if (Test-Path $py) {
        & $py -m compileall -q (Join-Path $Src "backend") 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "The new Python code has an error - nothing was changed." }
        Say "   Python OK" Green
    }

    Step "3/6  Backup -> $Bk"
    $pgBin = $null
    foreach ($s in (Get-CimInstance Win32_Service | Where-Object { $_.Name -like "postgresql*" })) { if ($s.PathName -match '"?([^"]+\\bin)\\pg_ctl\.exe') { $pgBin = $Matches[1] } }
    $envFile = Join-Path $Dst "backend\.env"
    $url = ""; if (Test-Path $envFile) { foreach ($l in [IO.File]::ReadAllLines($envFile)) { if ($l -match '^\s*DATABASE_URL\s*=\s*(.+)$') { $url = $Matches[1].Trim().Trim('"') } } }
    if ($pgBin -and $url -match '^postgres[^:]*://([^:@/]+)(?::([^@/]*))?@([^:/]+)(?::(\d+))?/([^?]+)') {
        $env:PGPASSWORD = [uri]::UnescapeDataString("$($Matches[2])")
        $dbPort = $(if ($Matches[4]) { $Matches[4] } else { "5432" })   # not $port: PowerShell names ignore case, $port would overwrite $Port (8002)
        & (Join-Path $pgBin "pg_dump.exe") -U ([uri]::UnescapeDataString($Matches[1])) -h $Matches[3] -p $dbPort -Fc -f (Join-Path $Bk "$($Matches[5]).dump") $Matches[5] 2>&1 | Out-Null
        $env:PGPASSWORD = ""
        if ($LASTEXITCODE -ne 0) { throw "Database backup failed - nothing was changed." }
        Say "   database $($Matches[5]) backed up" Green
    } else { Say "   (database backup skipped - could not read DATABASE_URL; the nightly backup still exists)" Yellow }
    foreach ($rel in $changed) {
        $to = Join-Path $Bk "old\$rel"; New-Item -ItemType Directory -Force -Path (Split-Path -Parent $to) | Out-Null
        Copy-Item -LiteralPath (Join-Path $Dst $rel) -Destination $to -Force -ErrorAction Stop
    }
    $dist = Join-Path $Dst "frontend\dist"
    if (Test-Path $dist) { robocopy $dist (Join-Path $Bk "old\frontend\dist") /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null }
    Say "   old files kept in $Bk\old" Green

    Step "4/6  Copy new + changed files (nothing deleted)"
    $copied = $true
    foreach ($rel in $all) {
        $to = Join-Path $Dst $rel; New-Item -ItemType Directory -Force -Path (Split-Path -Parent $to) | Out-Null
        Copy-Item -LiteralPath (Join-Path $Src $rel) -Destination $to -Force -ErrorAction Stop
    }
    Say "   $($all.Count) file(s) copied" Green
    if ($all -contains "backend\requirements.txt") {
        Say "   requirements changed - installing Python packages"
        & $py -m pip install -q -r (Join-Path $Dst "backend\requirements.txt") 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "pip install failed." }
        Say "   packages OK" Green
    }

    Step "5/6  Screens"
    if ($all | Where-Object { $_ -like "frontend\*" }) {
        $fe = Join-Path $Dst "frontend"
        Push-Location $fe
        try {
            if (($all -contains "frontend\package.json") -or ($all -contains "frontend\package-lock.json") -or -not (Test-Path "node_modules")) {
                Say "   npm ci (1-3 minutes)"
                & npm.cmd ci --no-audit --no-fund 2>&1 | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
            }
            $o = & npm.cmd run build 2>&1 | ForEach-Object { "$_" }
            if ($LASTEXITCODE -ne 0) { $o | Select-Object -Last 20 | ForEach-Object { Say "   $_" Red }; throw "Screen build failed." }
        } finally { Pop-Location }
        if (-not (Test-Path (Join-Path $fe "dist\index.html"))) { throw "No dist\index.html after the build." }
        Say "   screens built" Green
    } else { Say "   no screen changes - no build needed" }

    Step "6/6  Restart Drawing Control only + check"
    if ($all | Where-Object { $_ -like "backend\*" }) { Restart-Dc; Say "   $Svc restarted" }
    if (-not (Wait-Up 90)) { throw "Drawing Control does not answer on port $Port." }
    Say "   Drawing Control is running" Green
    Say ""
    Say "=====================================================================" Green
    Say "  DRAWING CONTROL UPDATED. $commit" Green
    Say "  Other apps were not touched. Users: press Ctrl+F5 once." Green
    Say "  To undo: old files are in $Bk\old" Green
    Say "=====================================================================" Green
} catch {
    Say ""; Say "STOPPED: $_" Red
    if ($copied) {
        $a = Read-Host "   Put the previous Drawing Control files back? [Y/n]"
        if ($a -notmatch '^[nN]') {
            robocopy (Join-Path $Bk "old") $Dst /E /R:2 /W:2 /NFL /NDL /NJH /NJS /NP | Out-Null
            Restart-Dc
            Say "   previous version is back (data not touched). New files that were added are left - harmless." Yellow
        }
    } else { Say "   Nothing in Drawing Control was changed." Yellow }
    Say "   Log: $Bk\update.log" Yellow
    Stop-Transcript | Out-Null; exit 1
}
Stop-Transcript | Out-Null
exit 0
