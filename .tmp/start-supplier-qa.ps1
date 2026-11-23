param([string]$DataName='.qa-supplier-final-20261118-v4')
$ErrorActionPreference='Stop'
$qaRoot=Split-Path $PSScriptRoot -Parent
Set-Location $qaRoot
if (!$DataName.StartsWith('.qa-supplier-final')) { throw 'Only isolated QA data allowed' }
python -c "import psutil; targets=[psutil.Process(c.pid) for c in psutil.net_connections(kind='tcp') if c.status=='LISTEN' and c.laddr.port in (3026,8026)]; assert all(('serve_supplier_final_qa.py' in ' '.join(p.cmdline()) or ('next' in ' '.join(p.cmdline()) and '3026' in p.cmdline())) for p in targets); [p.terminate() for p in targets]; print('Stopped isolated QA processes', [p.pid for p in targets])"
if ($LASTEXITCODE -ne 0) { throw 'QA process verification failed' }
$qaLog=Join-Path $qaRoot 'deliverables\supplier-side-final-qa'
$env:TRADE_DATA_DIR=Join-Path $qaRoot "frontend\$DataName"
$env:AGENTS_API_URL='http://127.0.0.1:8026'
$env:STOCK_QA_DIST_DIR='.next-supplier-final'
$env:STOCK_EMAIL_MODE='mock'
$env:STOCK_INBOUND_AUTHORIZED='false'
Start-Process -FilePath (Join-Path $qaRoot 'backend\.venv\Scripts\python.exe') -ArgumentList @('backend/tests/serve_supplier_final_qa.py','--data-dir',$env:TRADE_DATA_DIR,'--port','8026') -WorkingDirectory $qaRoot -WindowStyle Hidden -RedirectStandardOutput "$qaLog\qa-backend.out.log" -RedirectStandardError "$qaLog\qa-backend.err.log"
Start-Process -FilePath (Get-Command node).Source -ArgumentList @((Join-Path $qaRoot 'frontend\node_modules\next\dist\bin\next'),'start','--hostname','127.0.0.1','--port','3026') -WorkingDirectory (Join-Path $qaRoot 'frontend') -WindowStyle Hidden -RedirectStandardOutput "$qaLog\qa-frontend.out.log" -RedirectStandardError "$qaLog\qa-frontend.err.log"
