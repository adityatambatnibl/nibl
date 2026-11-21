# =============================================================================
#  ADD IT SUPPORT (Ticketing) to the LIVE server - run ONCE, after 5-UPDATE-LIVE
#  has pulled the version that contains applications\Ticketing.
#   1. Checks: code present, JDK 21, npm, IIS WebSocket feature
#   2. Backup (scripts\backup.ps1)
#   3. Database nibl_ticketing + applications\Ticketing\backend\.env (from the portal .env)
#   4. Build the screen and the Java backend
#   5. Windows service NIBL-Ticketing-API (NSSM), start, wait for :8003
#   6. IIS application /ticketing
#   7. Copy the existing portal users into IT Support (they start PENDING)
#   8. Smoke test
#  Safe to run again: existing database / .env / service / IIS app are reused.
#  After this, 5-UPDATE-LIVE builds and restarts IT Support together with the others.
# =============================================================================
. "$PSScriptRoot\common.ps1"
$stamp = Get-Date -Format "yyyyMMdd_HHmm"
Start-Transcript -LiteralPath (Join-Path $LogDir "add-it-support-$stamp.log") | Out-Null
$a = $TicketingApp
$be = Join-Path $Root "applications\Ticketing\backend"
$tEnv = Join-Path $be ".env"
$portalEnv = Join-Path $Root "portal\backend\.env"

try {
    Assert-Admin
    $cfg = Load-Config
    $state = Load-State
    if ($state.Phase -ne "live") { Stop-With "The new portal is not live yet (state: '$($state.Phase)')." }

    Step "1/8  Checks"
    if (-not (Test-Path (Join-Path $be "pom.xml"))) { Stop-With "applications\Ticketing is missing - run scripts\5-UPDATE-LIVE.bat first (it gets the new version from GitHub)." }
    if (-not (Test-Path $portalEnv)) { Stop-With "portal\backend\.env not found." }
    $jv = (& cmd.exe /c "cd /d `"$be`" && call use-java21.bat >nul && java -version" 2>&1 | Out-String)
    if ($jv -notmatch 'version "21') {
        Stop-With "JDK 21 not found. Install 'Eclipse Temurin JDK 21 (LTS)' .msi from https://adoptium.net (default folder), then run this again. Found: $($jv.Trim())"
    }
    Say "   Java 21 OK" Green
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { Stop-With "npm not found (Node.js is needed to build the screen)." }
    Say "   npm OK" Green
    try {
        Import-Module ServerManager -ErrorAction Stop
        $ws = Get-WindowsFeature Web-WebSockets
        if ($ws.Installed) { Say "   IIS WebSocket Protocol OK" Green }
        else {
            Say "   IIS 'WebSocket Protocol' is not installed - without it tickets do not refresh live (F5 still works)." Yellow
            if ((Read-Host "   Install it now? (no restart needed) [Y/n]") -notmatch '^[nN]') {
                Install-WindowsFeature Web-WebSockets | Out-Null; Say "   installed" Green
            }
        }
    } catch { Say "   Could not check IIS WebSocket Protocol ($_) - check it in Server Manager by hand." Yellow }

    Step "2/8  Backup"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\backup.ps1") -BackupDir $cfg.BackupDir
    if ($LASTEXITCODE -ne 0) { Stop-With "Backup failed - nothing was changed." }

    Step "3/8  Database nibl_ticketing + settings"
    Use-Pg $cfg | Out-Null
    $script:PgPw = Read-EnvValue $portalEnv "DB_PASSWORD"
    $pgOk = $false; try { $pgOk = (Sql "postgres" "select 'OK'") -match "OK" } catch { }
    if (-not $pgOk) { Read-PgPassword | Out-Null }
    if (Db-Exists "nibl_ticketing") { Say "   database nibl_ticketing exists - kept" }
    else { Sql "postgres" "create database nibl_ticketing" | Out-Null; Say "   created database nibl_ticketing" Green }

    if (Test-Path -LiteralPath $tEnv) { Say "   applications\Ticketing\backend\.env exists - not changed" }
    else {
        $admins = Read-Host "   IT Support admin e-mail(s), comma-separated [it@nibl.in]"
        if (-not $admins) { $admins = "it@nibl.in" }
        $pub = $cfg.PublicUrl.TrimEnd("/")
        $p = { param($k) Read-EnvValue $portalEnv $k }
        $jwt = & $p "JWT_SECRET_KEY"; $svcKey = & $p "PORTAL_SERVICE_KEY"
        if (-not $jwt -or -not $svcKey) { Stop-With "portal\backend\.env has no JWT_SECRET_KEY / PORTAL_SERVICE_KEY." }
        $lines = @(
            "# Written by scripts\ADD-IT-SUPPORT.bat from portal\backend\.env. Never commit this file.",
            "DB_HOST=$(& $p 'DB_HOST')", "DB_PORT=$(& $p 'DB_PORT')", "DB_NAME=nibl_ticketing",
            "DB_USER=$(& $p 'DB_USER')", "DB_PASSWORD=$(& $p 'DB_PASSWORD')",
            "PORTAL_JWT_SECRET=$jwt", "PORTAL_SERVICE_KEY=$svcKey",
            "TICKETING_ADMIN_EMAILS=$admins",
            "STORAGE_DIR=../data", "APP_BASE_URL=$pub/ticketing",
            "CORS_ORIGINS=$pub",
            "SMTP_HOST=$(& $p 'SMTP_HOST')", "SMTP_PORT=$(& $p 'SMTP_PORT')",
            "SMTP_USER=$(& $p 'SMTP_USERNAME')", "SMTP_PASSWORD=$(& $p 'SMTP_PASSWORD')", "EMAIL_ENABLED=true"
        )
        # No BOM: Spring Boot would read it as part of the first key.
        [IO.File]::WriteAllLines($tEnv, $lines, (New-Object Text.UTF8Encoding $false))
        Say "   wrote applications\Ticketing\backend\.env (admins: $admins)" Green
    }

    Step "4/8  Build the screen and the Java backend"
    Build-Frontend $a
    Build-Jar $a
    Say "   built" Green

    Step "5/8  Windows service NIBL-Ticketing-API"
    # Re-applies the same settings to the other four services too (no restart of them).
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\install-services.ps1") -Nssm $cfg.Nssm | Out-Null
    if (-not (Get-Service $a.Service -ErrorAction SilentlyContinue)) { Stop-With "Service $($a.Service) was not created." }
    & $cfg.Nssm start $a.Service 2>&1 | Out-Null
    if (-not (Wait-Service $cfg $a $a.LivePort 150)) { Show-LogTail $a; Stop-With "$($a.Service) did not start on port $($a.LivePort)." }
    $ok = $false
    for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
        try { $ok = (Invoke-WebRequest "http://127.0.0.1:$($a.LivePort)$($a.Health)" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch { Start-Sleep 2 }
    }
    if (-not $ok) { Show-LogTail $a; Stop-With "IT Support answers on :8003 but /api/health is not OK." }
    Say "   running on $($a.LivePort)" Green

    Step "6/8  IIS application /ticketing"
    Iis-Point $cfg.IisSite $a.IisPath (Dist $a)
    Say "   $($cfg.IisSite)/ticketing -> $(Dist $a)" Green

    Step "7/8  Existing portal users -> IT Support (they start PENDING)"
    if ((Read-Host "   Copy all active portal users into IT Support now? [Y/n]") -notmatch '^[nN]') {
        Push-Location (Join-Path $Root "portal\backend")
        try { & (Join-Path $Root "portal\backend\venv\Scripts\python.exe") (Join-Path $Root "scripts\maintenance\sync_users_to_app.py") ticketing }
        finally { Pop-Location }
        if ($LASTEXITCODE -ne 0) { Say "   Not all users were copied - run scripts\SYNC-USERS-TO-APP.bat later (safe to repeat)." Yellow }
    }

    Step "8/8  Check"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\smoke-test.ps1") -PublicUrl $cfg.CheckUrl
    if ($LASTEXITCODE -ne 0) { Stop-With "Smoke test failed (see FAIL lines above). IT Support is installed; the other apps were not changed." }

    $state.TicketingAddedAt = (Get-Date -Format "yyyy-MM-dd HH:mm"); Save-State $state
    Say ""
    Say "=====================================================================" Green
    Say "  IT SUPPORT IS LIVE: $($cfg.PublicUrl)/ticketing/  (card 4 on the portal)" Green
    Say "  The admin(s) in applications\Ticketing\backend\.env open the card first" Green
    Say "  and approve people in Users & Approvals." Green
    Say "=====================================================================" Green
} catch {
    Say ""; Say "STOPPED: $_" Red
    Say "The four existing applications were not changed. Send scripts\switch\logs\add-it-support-$stamp.log to the developer." Yellow
    Stop-Transcript | Out-Null; exit 1
}
Stop-Transcript | Out-Null
