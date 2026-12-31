<#
.SYNOPSIS
  One-command start for Torq: resets the data, starts mock Maximo (8701), mock SAP (8702) and the
  approval console (8765) as hidden background processes, and prints the URLs.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File run_lab.ps1            # reset + start
  powershell -ExecutionPolicy Bypass -File run_lab.ps1 -Stop      # stop everything
  powershell -ExecutionPolicy Bypass -File run_lab.ps1 -NoReset   # start, keep current mock state
  powershell -ExecutionPolicy Bypass -File run_lab.ps1 -BareSap   # SAP mock with zero stock, then: python -I sap_loader.py seed --execute
Real systems: set SAP_BASE_URL/SAP_USER/SAP_PASSWORD/SAP_CLIENT and/or MAXIMO_BASE_URL/MAXIMO_APIKEY before running;
add -AllowRealExecute to let the console post to a real system (default: dry run only).
#>
param(
    [switch]$Stop,
    [switch]$NoReset,
    [switch]$BareSap,
    [switch]$AllowRealExecute,
    [switch]$NoMockSap,
    [switch]$NoMockMaximo
)
$ErrorActionPreference = 'Stop'
$Lab = $PSScriptRoot
$Py = (Get-Command python -ErrorAction Stop).Source
$Runtime = Join-Path $Lab 'runtime'
New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
$Ports = @(8701, 8702, 8765)

function Stop-Lab {
    foreach ($p in $Ports) {
        Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
            Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
        }
    }
}

function Start-Hidden([string]$Name, [string[]]$ArgList) {
    $quoted = (@('-I') + $ArgList) | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }
    $nul = Join-Path $Runtime 'empty.in'
    if (-not (Test-Path $nul)) { New-Item -ItemType File -Path $nul | Out-Null }
    Start-Process -FilePath $Py -ArgumentList $quoted -WindowStyle Hidden -RedirectStandardInput $nul `
        -RedirectStandardOutput (Join-Path $Runtime "$Name.out.log") -RedirectStandardError (Join-Path $Runtime "$Name.err.log") | Out-Null
}

function Wait-Url([string]$Url, [string]$Name) {
    for ($i = 0; $i -lt 40; $i++) {
        try { Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2 | Out-Null; return $true } catch { Start-Sleep -Milliseconds 400 }
    }
    Write-Warning "$Name did not answer at $Url (see runtime\$Name.err.log)"
    return $false
}

Stop-Lab
if ($Stop) { Write-Host 'Lab stopped (ports 8701, 8702, 8765 released).'; return }

if (-not $NoReset) {
    foreach ($f in 'proposals.json', 'ledger.jsonl', 'audit.jsonl') { Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Runtime $f) }
}
# Generate the data files once, before either server starts, so the two servers never read a
# file the other is still writing (same fix as run_lab.py).
if (-not $NoReset) { & $Py -I (Join-Path $Lab 'data\generate.py') | Out-Null }
$reset = if ($NoReset) { @() } else { @('--reset', '--keep-data') }

if (-not $NoMockMaximo) { Start-Hidden 'maximo_connector' (@((Join-Path $Lab 'maximo_connector\server.py'), '--port', '8701') + $reset) }
if (-not $NoMockSap) {
    $sapArgs = @((Join-Path $Lab 'sap_connector\server.py'), '--port', '8702') + $reset
    if ($BareSap) { $sapArgs += '--bare'; if ($NoReset) { $sapArgs += '--reset' } }
    Start-Hidden 'sap_connector' $sapArgs
}
$consoleArgs = @((Join-Path $Lab 'console\server.py'), '--port', '8765')
if ($AllowRealExecute) { $consoleArgs += '--allow-real-execute' }

$okM = $NoMockMaximo -or (Wait-Url 'http://127.0.0.1:8701/_admin/health' 'maximo_connector')
$okS = $NoMockSap -or (Wait-Url 'http://127.0.0.1:8702/_admin/health' 'sap_connector')
Start-Hidden 'console' $consoleArgs
$okC = Wait-Url 'http://127.0.0.1:8765/' 'console'


Write-Host ''
Write-Host ('local Maximo: http://127.0.0.1:8701/_admin/health   ' + $(if ($okM) { 'up' } else { 'DOWN' }))
if ($NoMockSap) { Write-Host 'local SAP   : not started (-NoMockSap)' } else { Write-Host ('local SAP   : http://127.0.0.1:8702/_admin/health   ' + $(if ($okS) { 'up' } else { 'DOWN' })) }
Write-Host ('console     : http://127.0.0.1:8765/  ' + $(if ($okC) { 'up' } else { 'DOWN' }))
# A console that could touch a real system needs this run's token: show the sign-in links it printed.
Select-String -Path (Join-Path $Runtime 'console.out.log') -Pattern 'token=' -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_.Line }
Write-Host ''
Write-Host 'CLI  : python -I agent\cli.py scan | review | auto      Stop: run_lab.ps1 -Stop'
