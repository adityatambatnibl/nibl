# =============================================================================
#  DEPLOY ON THE SERVER - one double-click: scripts\DEPLOY-SERVER.bat
#
#  Put the new project folder anywhere on the server (e.g. D:\nibl-main-new) and double-click
#  scripts\DEPLOY-SERVER.bat INSIDE it. The running (old) version goes down and this one goes live:
#
#   0. Finds the LIVE folder (where the NIBL services run). If this folder is another one:
#      backup of the databases + files, copy of the old CODE (for going back), then the new code
#      is copied INTO the live folder. Never copied: .env files, data folders, venv, node_modules,
#      logs, OIPM Gmail files, server-only switch files. So users keep everything.
#   1. Checks           2. Backup (again, when run in the live folder directly)
#   3. DER database nibl_der + DER .env (production: mail ON)
#   4. Python packages  5. Old DER data from EMP AND MAC (only once; copy only)
#   6. Build every screen
#   7. Services: NIBL-DER-API created, ALL NIBL services restarted (the old version stops here)
#   8. IIS application /der      9. Weekly backup mail task (Saturday 11:00)
#  10. Smoke test - if it fails: offer to put the previous version back
#
#  DER makes its own tables (in nibl_der) and data folders on its first start.
#  Safe to run again. The postgres password is never changed.
# =============================================================================
param([string]$CodeBackup = "", [switch]$SkipBackup)

$ErrorActionPreference = "Continue"
$Here = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)          # folder this script is in

function Get-LiveRoot {
    $k = "HKLM:\SYSTEM\CurrentControlSet\Services\NIBL-Portal-API\Parameters"
    $dir = (Get-ItemProperty -Path $k -Name AppDirectory -ErrorAction SilentlyContinue).AppDirectory
    if (-not $dir) { return $null }
    return (Split-Path -Parent (Split-Path -Parent $dir))                 # ...\portal\backend -> root
}

# ---------------------------------------------------------------- 0. new folder -> live folder
$live = Get-LiveRoot
if ($live -and ((Resolve-Path $live).Path.TrimEnd("\") -ne (Resolve-Path $Here).Path.TrimEnd("\"))) {
    $stamp = Get-Date -Format "yyyyMMdd_HHmm"
    New-Item -ItemType Directory -Force -Path (Join-Path $Here "scripts\switch\logs") | Out-Null
    Start-Transcript -LiteralPath (Join-Path $Here "scripts\switch\logs\deploy-copy-$stamp.log") | Out-Null
    try {
        $p = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
        if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw "Run this as Administrator." }
        $cfgFile = Join-Path $live "scripts\switch\deploy-config.ps1"
        if (-not (Test-Path $cfgFile)) { throw "$cfgFile not found - is $live really the live folder?" }
        . $cfgFile
        Write-Host ""
        Write-Host ">> 0/10  New version: $Here" -ForegroundColor Cyan
        Write-Host "         Live folder: $live  (the services and IIS run from here)" -ForegroundColor Cyan

        Write-Host "   backup of databases + uploaded files (before anything changes)"
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $live "scripts\backup.ps1") -BackupDir $Cfg.BackupDir
        if ($LASTEXITCODE -ne 0) { throw "Backup failed - nothing was changed. See backup.log in $($Cfg.BackupDir)." }

        # what is never copied (full paths, so no code folder with the same name is skipped by mistake)
        $xd = @((Join-Path $Here ".git"), (Join-Path $Here ".local-pgsql"), (Join-Path $Here "tools"), (Join-Path $Here "scripts\switch\logs"))
        foreach ($b in @(Get-Item (Join-Path $Here "portal")) + @(Get-ChildItem (Join-Path $Here "applications") -Directory)) {
            $xd += (Join-Path $b.FullName "data"), (Join-Path $b.FullName "backend\venv"), (Join-Path $b.FullName "backend\logs"),
                   (Join-Path $b.FullName "backend\target"), (Join-Path $b.FullName "frontend\node_modules"), (Join-Path $b.FullName "frontend\dist")
        }
        $xd += "__pycache__", "node_modules", "venv"
        $xf = @(".env", "credentials.json", "token.json", "token_backup.json", "deploy-config.ps1", "deploy-state.json",
                "projects.test.json", "*.log", "RUN-ON-THIS-PC.bat", "run-on-this-pc.ps1", ".this-pc-der-only")

        $codeBak = Join-Path $Cfg.BackupDir "code-before-$stamp"
        Write-Host "   copy of the CURRENT code (to go back if needed) -> $codeBak"
        $lxd = @((Join-Path $live ".git"), (Join-Path $live "scripts\switch\logs"), "__pycache__", "node_modules", "venv", "logs", "target")
        foreach ($b in @(Get-Item (Join-Path $live "portal")) + @(Get-ChildItem (Join-Path $live "applications") -Directory)) { $lxd += (Join-Path $b.FullName "data") }
        robocopy $live $codeBak /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD @lxd /XF .env *.log | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "Could not copy the current code to $codeBak - nothing was changed." }

        Write-Host "   new code -> $live  (data, .env, venv are not touched)"
        robocopy $Here $live /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD @xd /XF @xf | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "Copying the new code failed (robocopy $LASTEXITCODE). Put the old code back from $codeBak (robocopy /E) and restart the NIBL services." }
        Write-Host "   copied" -ForegroundColor Green
        Stop-Transcript | Out-Null
    } catch {
        Write-Host ""; Write-Host "STOPPED: $_" -ForegroundColor Red
        Stop-Transcript | Out-Null; exit 1
    }
    # continue with the (new) script inside the live folder
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $live "scripts\switch\deploy-server.ps1") -CodeBackup $codeBak -SkipBackup
    exit $LASTEXITCODE
}

# ---------------------------------------------------------------- 1-10 inside the live folder
. "$PSScriptRoot\common.ps1"
$stamp = Get-Date -Format "yyyyMMdd_HHmm"
Start-Transcript -LiteralPath (Join-Path $LogDir "deploy-server-$stamp.log") | Out-Null
$derBe = Join-Path $Root "applications\DER\backend"
$derEnv = Join-Path $derBe ".env"
$portalEnv = Join-Path $Root "portal\backend\.env"

# Like Set-EnvValue, but without the UTF-8 BOM (Windows PowerShell 5.1 adds one; DER would not read its first line).
function Set-EnvNoBom([string]$file, [string]$key, [string]$value) {
    $lines = @(Get-Content -LiteralPath $file -Encoding UTF8)
    $found = $false
    $lines = @($lines | ForEach-Object { if ($_ -match "^\s*$key\s*=") { $found = $true; "$key=$value" } else { $_ } })
    if (-not $found) { $lines += "$key=$value" }
    [IO.File]::WriteAllLines($file, [string[]]$lines, (New-Object Text.UTF8Encoding $false))
}

function Install-DerService([hashtable]$cfg) {
    $n = $DerApp.Service
    $bat = Join-Path $derBe "run-prod.bat"
    $logs = Join-Path $derBe "logs"; New-Item -ItemType Directory -Force -Path $logs | Out-Null
    if (-not (Get-Service -Name $n -ErrorAction SilentlyContinue)) {
        & $cfg.Nssm install $n $bat 2>&1 | Out-Null
        Say "   created service $n" Green
    } else { Say "   service $n exists - settings refreshed" }
    $pgService = (Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1).Name
    $sets = @(
        @("Application", $bat), @("AppDirectory", $derBe),
        @("AppStdout", (Join-Path $logs "stdout.log")), @("AppStderr", (Join-Path $logs "stderr.log")),
        @("AppRotateFiles", "1"), @("AppRotateBytes", "10485760"), @("Start", "SERVICE_AUTO_START"),
        @("AppRestartDelay", "5000"), @("DisplayName", "NIBL DER API")
    )
    foreach ($s in $sets) { & $cfg.Nssm set $n $s[0] $s[1] 2>&1 | Out-Null }
    & $cfg.Nssm set $n AppExit Default Restart 2>&1 | Out-Null
    if ($pgService) { & $cfg.Nssm set $n DependOnService $pgService 2>&1 | Out-Null }
    if (-not (Get-Service -Name $n -ErrorAction SilentlyContinue)) { Stop-With "Service $n was not created (nssm: $($cfg.Nssm))." }
}

function Install-WeeklyBackupTask([hashtable]$cfg) {
    $py = Join-Path $Root "portal\backend\venv\Scripts\python.exe"
    $script = Join-Path $Root "scripts\maintenance\weekly_backup.py"
    $arg = "`"$script`" --backup-dir `"$($cfg.BackupDir)`" --pg-bin `"$($script:Pg.Bin)`""
    $action = New-ScheduledTaskAction -Execute $py -Argument $arg -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Saturday -At "11:00"
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3)
    Register-ScheduledTask -TaskName "NIBL-Weekly-Backup-Mail" -Action $action -Trigger $trigger -Principal $principal `
        -Settings $settings -Force -ErrorAction Stop | Out-Null
}

function Restore-OldCode {
    if (-not $CodeBackup -or -not (Test-Path $CodeBackup)) { return }
    $a = Read-Host "   Put the PREVIOUS version back now? [Y/n]"
    if ($a -match '^[nN]') { Say "   Not changed. The previous code is in $CodeBackup" Yellow; return }
    robocopy $CodeBackup $Root /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    Restart-NewServices $cfg
    Say "   previous version copied back and services restarted (data was not touched)." Green
}

$cfg = $null
try {
    Assert-Admin
    $cfg = Load-Config
    $state = Load-State
    if ($state.Phase -ne "live") {
        Stop-With "This server is not on the new portal yet (state: '$($state.Phase)'). The first move to the new portal is done once with 1-CHECK-SERVER / 2-TEST / 3-GO-LIVE."
    }
    $empMac = $(if ($cfg.EmpMacDir) { $cfg.EmpMacDir } else { "D:\EMP AND MAC" })

    Step "1/10  Checks"
    if (-not (Test-Path (Join-Path $derBe "main.py"))) { Stop-With "applications\DER is missing in $Root." }
    if (-not (Test-Path $portalEnv)) { Stop-With "portal\backend\.env not found." }
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { Stop-With "npm not found (Node.js LTS is needed to build the screens)." }
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { Stop-With "python not found (Python 3.12+ with 'Add to PATH')." }
    foreach ($f in Get-ChildItem -Path $Root -Filter ".env" -Recurse -Depth 3 -File -ErrorAction SilentlyContinue) {
        if ((Get-Content -LiteralPath $f.FullName -TotalCount 1) -match "RUN-ON-THIS-PC") {
            Stop-With "$($f.FullName) comes from a developer PC. Put the server's own .env back (it is in the backup folder) and run again."
        }
    }
    Say "   OK (live folder $Root, IIS site $($cfg.IisSite), $($cfg.PublicUrl))" Green

    Step "2/10  Backup (databases + uploaded files)"
    if ($SkipBackup) { Say "   done in step 0, a minute ago - $($cfg.BackupDir)" }
    else {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\backup.ps1") -BackupDir $cfg.BackupDir
        if ($LASTEXITCODE -ne 0) { Stop-With "Backup failed - nothing was changed. See backup.log in $($cfg.BackupDir)." }
    }

    Step "3/10  DER database nibl_der + settings"
    Use-Pg $cfg | Out-Null
    $script:PgPw = Read-EnvValue $portalEnv "DB_PASSWORD"
    $pgOk = $false; try { $pgOk = (Sql "postgres" "select 'OK'") -match "OK" } catch { }
    if (-not $pgOk) { Read-PgPassword | Out-Null }       # asks; never resets the password
    if (Db-Exists "nibl_der") { Say "   database nibl_der exists - kept" }
    else { Sql "postgres" "create database nibl_der" | Out-Null; Say "   created database nibl_der (DER creates its tables on first start)" Green }

    if (Test-Path -LiteralPath $derEnv) {
        Say "   applications\DER\backend\.env exists - kept"
        if ((Read-EnvValue $derEnv "DRY_RUN") -match '^(?i)true$') { Set-EnvNoBom $derEnv "DRY_RUN" "false"; Say "   DRY_RUN -> false (production: DER sends its mails)" Green }
        if ((Read-EnvValue $derEnv "ENVIRONMENT") -ne "production") { Set-EnvNoBom $derEnv "ENVIRONMENT" "production"; Say "   ENVIRONMENT -> production" Green }
    } else {
        $p = { param($k) Read-EnvValue $portalEnv $k }
        $jwt = & $p "JWT_SECRET_KEY"; $svcKey = & $p "PORTAL_SERVICE_KEY"
        if (-not $jwt -or -not $svcKey) { Stop-With "portal\backend\.env has no JWT_SECRET_KEY / PORTAL_SERVICE_KEY." }
        $oldEnv = Join-Path $empMac ".env"
        $mailUser = Read-EnvValue $oldEnv "MAIL_USER"; $mailPw = Read-EnvValue $oldEnv "MAIL_PASSWORD"
        if (-not $mailUser) { Say "   no MAIL_USER in $oldEnv - fill MAIL_USER / MAIL_PASSWORD in applications\DER\backend\.env, then restart NIBL-DER-API" Yellow }
        $pub = $cfg.PublicUrl.TrimEnd("/")
        $pw = [uri]::EscapeDataString([string](& $p "DB_PASSWORD"))
        $lines = @(
            "# Written by scripts\DEPLOY-SERVER.bat from portal\backend\.env (+ mail from $oldEnv). Never commit this file.",
            "DATABASE_URL=postgresql+psycopg2://$(& $p 'DB_USER'):$pw@$(& $p 'DB_HOST'):$(& $p 'DB_PORT')/nibl_der",
            "PORTAL_JWT_SECRET=$jwt", "PORTAL_SERVICE_KEY=$svcKey",
            "PORTAL_INTERNAL_URL=http://127.0.0.1:8010/portal-api", "APP_BASE_URL=$pub/der", "STORAGE_DIR=../data",
            "MAIL_USER=$mailUser", "MAIL_PASSWORD=$mailPw", "EMAIL_ENABLED=true",
            "DRY_RUN=false",
            "HR_MAIL_TIME=09:30",
            "CORS_ORIGINS=$pub",
            "ENVIRONMENT=production"
        )
        [IO.File]::WriteAllLines($derEnv, $lines, (New-Object Text.UTF8Encoding $false))   # no BOM
        Say "   wrote applications\DER\backend\.env (production, mail ON)" Green
    }

    Step "4/10  Python packages"
    $derPy = Join-Path $derBe "venv\Scripts\python.exe"
    if (-not (Test-Path $derPy)) { & python -m venv (Join-Path $derBe "venv"); Say "   created applications\DER\backend\venv" }
    $pyApps = @($Apps | Where-Object { -not $_.Java })
    if (-not ($pyApps | Where-Object { $_.Service -eq $DerApp.Service })) { $pyApps += $DerApp }
    foreach ($a in $pyApps) {
        $be = Join-Path $Root "$($a.Dir)\backend"
        & (Join-Path $be "venv\Scripts\python.exe") -m pip install -q -r (Join-Path $be "requirements.txt") 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { Stop-With "pip install failed in $($a.Dir)\backend" }
        Say "   $($a.Dir)\backend OK" Green
    }

    Step "5/10  Old DER data from EMP AND MAC"
    if (Test-Path -LiteralPath $empMac) {
        Push-Location $derBe
        try { & $derPy "migrate_from_emp_and_mac.py" --source $empMac 2>&1 | ForEach-Object { Say "   $_" } }
        finally { Pop-Location }
        if ($LASTEXITCODE -ne 0) { Stop-With "Copying the old DER data failed (the old folder was not changed)." }
    } else { Say "   $empMac not on this server - skipped (copy it later with scripts\MIGRATE-EMP-AND-MAC.bat)" Yellow }
    if (-not (Test-Path (Join-Path $Root "applications\DER\data\norms\NIBL_Final_Norms.xlsx"))) {
        Say "   NOTE: no Final Norms file yet - open DER -> Settings -> upload the Final Norms Excel before the first DPR upload." Yellow
    }

    Step "6/10  Build the screens"
    if (-not ($Apps | Where-Object { $_.Service -eq $DerApp.Service })) { Build-Frontend $DerApp }
    Build-Frontends
    Say "   built" Green

    Step "7/10  Services (the old version stops here, the new one starts)"
    Install-DerService $cfg
    if (-not ($Apps | Where-Object { $_.Service -eq $DerApp.Service })) { $Apps += $DerApp }
    Say "   restarting $($Apps.Count) services (about 1 minute)"
    Restart-NewServices $cfg
    foreach ($a in $Apps) {
        if (-not (Wait-Service $cfg $a $a.LivePort 120)) { Show-LogTail $a; Stop-With "$($a.Service) did not start on port $($a.LivePort)." }
        Say "   $($a.Service) running on $($a.LivePort)" Green
    }
    $t = (Sql "nibl_der" "select count(*) from information_schema.tables where table_schema='public'")
    Say "   DER tables in nibl_der: $t" Green
    foreach ($d in "norms", "uploads", "reports", "assets") {
        if (-not (Test-Path (Join-Path $Root "applications\DER\data\$d"))) { Stop-With "DER did not create applications\DER\data\$d" }
    }
    Say "   DER data folders: applications\DER\data\norms, uploads, reports, assets" Green

    Step "8/10  IIS application /der"
    Iis-Point $cfg.IisSite $DerApp.IisPath (Dist $DerApp)
    Say "   $($cfg.IisSite)/der -> $(Dist $DerApp)" Green

    Step "9/10  Weekly backup mail (every Saturday 11:00)"
    Install-WeeklyBackupTask $cfg
    Say "   task NIBL-Weekly-Backup-Mail: zip of all projects to yash.davkhar, aditya.tambat, it@nibl.in; errors to yash.davkhar" Green
    Say "   test it any time: Start-ScheduledTask -TaskName NIBL-Weekly-Backup-Mail  (log: $($cfg.BackupDir)\weekly\weekly_backup.log)"

    Step "10/10  Check"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\smoke-test.ps1") -PublicUrl $cfg.CheckUrl
    if ($LASTEXITCODE -ne 0) { Stop-With "Smoke test failed (see the FAIL lines above)." }

    $state.DerAddedAt = $(if ($state.DerAddedAt) { $state.DerAddedAt } else { Get-Date -Format "yyyy-MM-dd HH:mm" })
    $state.UpdatedAt = (Get-Date -Format "yyyy-MM-dd HH:mm")
    Save-State $state
    Say ""
    Say "=====================================================================" Green
    Say "  LIVE. $($cfg.PublicUrl) - all checks OK." Green
    Say "  DER: card 'DER' on the portal, $($cfg.PublicUrl)/der/  (mail ON)" Green
    Say "  Admin button (next to Profile): yash.davkhar@nibl.in gives DER roles." Green
    Say "  Switch the OLD EMP AND MAC system off now (STOP_ON_THIS_PC.bat in D:\EMP AND MAC)," Green
    Say "  otherwise the 09:30 HR mail comes twice." Green
    Say "  Backup of today: $($cfg.BackupDir)$(if ($CodeBackup) { "   previous code: $CodeBackup" })" Green
    Say "=====================================================================" Green
} catch {
    Say ""; Say "STOPPED: $_" Red
    Say "No data was deleted. Today's backup is in $(if ($cfg) { $cfg.BackupDir } else { 'the backup folder' })." Yellow
    if ($cfg -and $CodeBackup) { Restore-OldCode }
    Say "Send scripts\switch\logs\deploy-server-$stamp.log to the developer." Yellow
    Stop-Transcript | Out-Null; exit 1
}
Stop-Transcript | Out-Null
