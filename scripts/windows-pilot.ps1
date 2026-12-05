function Invoke-PilotCommand([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable exited with code $LASTEXITCODE."
    }
}

function Assert-PilotPortFree([int]$Port) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    try { $listener.Start() }
    catch { throw "Could not bind 127.0.0.1:${Port}. Stop the process using that port before starting the pilot." }
    finally { $listener.Stop() }
}

function Wait-PilotResponse([string]$Url, [Diagnostics.Process]$Process, [string]$Fingerprint) {
    $deadline = (Get-Date).AddSeconds(90)
    do {
        if ($Process.HasExited) { throw "Pilot process exited while waiting for $Url." }
        $response = $null
        try { $response = Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec 3 }
        catch { }
        if ($response -and $response.StatusCode -eq 200) {
            if ($Fingerprint -and ([string]$response.Headers['X-Trade-Database']) -ne $Fingerprint) {
                throw 'Pilot backend database fingerprint did not match.'
            }
            return
        }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $deadline)
    throw "Timed out waiting for $Url."
}

function Start-WindowsPilot {
    if ($RecoveryMode) { throw 'Use -RecoveryMode with the legacy launcher only.' }
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
        throw 'Use ./run-pilot on Linux. This launcher requires native Windows.'
    }

    $backend = Join-Path $root 'backend'
    $database = Join-Path ([IO.Path]::GetFullPath($DataDir)) 'trade.db'
    $consoleEnv = Join-Path $frontend '.env.local'
    if (!(Test-Path -LiteralPath $database -PathType Leaf)) {
        throw "No trade.db at $database. Extract the pilot bundle with its database or pass -DataDir for an existing database."
    }
    Assert-PilotPortFree 8580
    Assert-PilotPortFree 3580

    $env:TRADE_DATA_DIR = Split-Path -Parent $database
    $env:CARDBOARD_PROFILE = 'store'
    $env:CARDBOARD_SERVICES = 'all'
    $env:CARDBOARD_WORKERS = 'catalog,buyer_matching'
    $env:CARDBOARD_RUN_MIGRATIONS = '0'
    $env:CARDBOARD_RUN_RECOVERY = '0'
    $env:CARDBOARD_RECOVERY_MODE = '0'
    $env:CARDBOARD_DISABLE_PROVIDERS = '1'
    $env:CARDBOARD_QUOTE_PILOT = '1'
    $env:CARDBOARD_PILOT_MINIMUM_MARGIN = $PilotMinimumMargin.ToString([Globalization.CultureInfo]::InvariantCulture)
    $env:STOCK_EMAIL_MODE = 'mock'
    $env:STOCK_INBOUND_AUTHORIZED = 'false'
    $env:STOCK_LIVE_SEND_AUTHORIZATION = ''
    $env:SUPPLIER_EMAIL_MODE = 'test'
    $env:SUPPLIER_PUBLIC_URL = 'http://127.0.0.1:3580'
    $env:DISCOVERY_ADMIN_ORIGINS = $env:SUPPLIER_PUBLIC_URL
    $env:CARDBOARD_CORS_ORIGINS = $env:SUPPLIER_PUBLIC_URL
    $env:NEXT_TELEMETRY_DISABLED = '1'
    $env:TRADE_DEPLOYMENT_ID = [Guid]::NewGuid().ToString()
    Remove-Item Env:STOCK_QA_DIST_DIR,Env:CATALOG_QA_DIST_DIR -ErrorAction SilentlyContinue

    $apiUrl = 'http://127.0.0.1:8580'
    foreach ($variable in @('BACKEND_URL', 'AGENTS_API_URL', 'BUYER_DISCOVERY_BACKEND_URL',
        'BUYER_INTENT_BACKEND_URL', 'BUYER_MATCH_BACKEND_URL', 'OPERATIONS_BACKEND_URL')) {
        [Environment]::SetEnvironmentVariable($variable, $apiUrl, 'Process')
    }
    foreach ($service in @('STOCK','CATALOG','DISCOVERY','QUALIFICATION','BUYER_DISCOVERY',
        'EXPORT_QUOTES','BUYER_INTENT','BUYER_MATCHING','OPERATIONS','BUYER_RFQ','SUPPLIER_PORTAL','SUPPLIER_ONBOARDING')) {
        [Environment]::SetEnvironmentVariable("BACKEND_URL_$service", $apiUrl, 'Process')
    }

    if ($Setup) {
        if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
            $py = (Get-Command py.exe -ErrorAction Stop).Source
            Invoke-PilotCommand $py @('-3.12', '-m', 'venv', (Join-Path $backend '.venv'))
        }
        Invoke-PilotCommand $python @('-m', 'pip', 'install', '-r', (Join-Path $backend 'requirements-dev.txt'))
        if (!(Test-Path -LiteralPath $consoleEnv)) {
            $bootstrap = @'
from pathlib import Path
from secrets import token_hex
with Path("frontend/.env.local").open("x", encoding="utf-8") as env:
    env.write(f"CONSOLE_ADMIN_EMAIL=admin@cardboardpackage.com\nCONSOLE_ADMIN_PASSWORD={token_hex(24)}\n")
'@
            Push-Location $root
            try {
                $bootstrap | & $python -
                if ($LASTEXITCODE -ne 0) { throw 'Could not write the private console configuration.' }
            } finally { Pop-Location }
        }
        Push-Location $backend
        try {
            Invoke-PilotCommand $python @('-m', 'core.migrate')
            foreach ($module in @('core.role_migration','agents.supplier_discovery.portal_migration','agents.export_quotes.migration')) {
                Invoke-PilotCommand $python @('-m', $module, '--database', $database)
            }
        } finally { Pop-Location }
        Push-Location $frontend
        try { Invoke-PilotCommand ((Get-Command npm.cmd).Source) @('ci') }
        finally { Pop-Location }
    }

    foreach ($required in @($python, $next, $consoleEnv)) {
        if (!(Test-Path -LiteralPath $required -PathType Leaf)) { throw 'Run start-local.ps1 -Pilot -Setup first.' }
    }
    Push-Location $frontend
    try {
        $build = Join-Path $frontend 'scripts\console-build.mjs'
        & $node $build --check
        if ($Setup -or $Rebuild -or $LASTEXITCODE -ne 0) {
            Invoke-PilotCommand $node @($build)
            Invoke-PilotCommand $node @($build, '--check')
        }
    } finally { Pop-Location }
    if ($Setup) {
        Write-Output 'Setup complete. Run start-local.ps1 -Pilot to start. First-login credentials are in frontend/.env.local.'
        return
    }

    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $fingerprint = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($env:TRADE_DEPLOYMENT_ID))).Replace('-', '').ToLowerInvariant()
    } finally { $sha.Dispose() }
    $logs = Join-Path $root '.tmp\windows-pilot'
    New-Item -ItemType Directory -Force -Path $logs | Out-Null
    $api = $null
    $web = $null
    try {
        $api = Start-Process -FilePath $python -ArgumentList '-m uvicorn main:app --host 127.0.0.1 --port 8580' -WorkingDirectory $backend -NoNewWindow -PassThru -RedirectStandardOutput (Join-Path $logs 'backend.out.log') -RedirectStandardError (Join-Path $logs 'backend.err.log')
        Wait-PilotResponse "$apiUrl/readyz" $api $fingerprint
        $web = Start-Process -FilePath $node -ArgumentList 'node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3580' -WorkingDirectory $frontend -NoNewWindow -PassThru -RedirectStandardOutput (Join-Path $logs 'frontend.out.log') -RedirectStandardError (Join-Path $logs 'frontend.err.log')
        Wait-PilotResponse "$env:SUPPLIER_PUBLIC_URL/console/login" $web ''
        Write-Output "Private pilot ready at $env:SUPPLIER_PUBLIC_URL/console/login. Press Ctrl+C to stop both services."
        while (!$api.HasExited -and !$web.HasExited) { Start-Sleep -Seconds 1 }
        throw 'A pilot service stopped unexpectedly.'
    } catch {
        throw "$($_.Exception.Message) Logs: $logs"
    } finally {
        foreach ($process in @($web, $api)) {
            if ($process -and !$process.HasExited) { Stop-Process -InputObject $process -ErrorAction SilentlyContinue }
        }
    }
}
