param([string]$DataName='.qa-stock-resend-20261119-v3')
$ErrorActionPreference='Stop'
$qaRoot=Split-Path $PSScriptRoot -Parent
Set-Location $qaRoot
if (!$DataName.StartsWith('.qa-stock-resend-')) { throw 'Only disposable Resend QA data allowed' }
python -c "import psutil; targets=[psutil.Process(c.pid) for c in psutil.net_connections(kind='tcp') if c.status=='LISTEN' and c.laddr.port in (3028,8028)]; assert all(('serve_resend_qa.py' in ' '.join(p.cmdline()) or ('next' in ' '.join(p.cmdline()) and '3028' in p.cmdline())) for p in targets); [p.terminate() for p in targets]; print('Stopped verified QA processes',[p.pid for p in targets])"
if ($LASTEXITCODE -ne 0) { throw 'QA process verification failed' }
$qaLogs=Join-Path $qaRoot 'deliverables\resend-integration'
$env:TRADE_DATA_DIR=Join-Path $qaRoot "frontend\$DataName"
$env:AGENTS_API_URL='http://127.0.0.1:8028'
$env:STOCK_QA_DIST_DIR='.next-resend-qa'
Start-Process -FilePath (Join-Path $qaRoot 'backend\.venv\Scripts\python.exe') -ArgumentList @('backend/tests/serve_resend_qa.py','--data-dir',$env:TRADE_DATA_DIR,'--port','8028') -WorkingDirectory $qaRoot -WindowStyle Hidden -RedirectStandardOutput "$qaLogs\qa-backend.out.log" -RedirectStandardError "$qaLogs\qa-backend.err.log"
Start-Process -FilePath (Get-Command node).Source -ArgumentList @((Join-Path $qaRoot 'frontend\node_modules\next\dist\bin\next'),'start','--hostname','127.0.0.1','--port','3028') -WorkingDirectory (Join-Path $qaRoot 'frontend') -WindowStyle Hidden -RedirectStandardOutput "$qaLogs\qa-frontend.out.log" -RedirectStandardError "$qaLogs\qa-frontend.err.log"
