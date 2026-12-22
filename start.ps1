<#
.SYNOPSIS
Avvia Junto con un solo comando su Windows PowerShell:
1. Avvia PostgreSQL + pgvector (Docker) e attende che sia pronto
2. Verifica (o avvia) Ollama locale
3. Esegue i controlli preliminari (tools/preflight.py)
4. Avvia la UI Streamlit su http://localhost:<Port> (default 8520)

Uso: .\start.ps1
#>
param(
    [int]$Port = 8520
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py = Join-Path $Root ".junto_venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    Write-Host "[ERRORE] Ambiente virtuale .junto_venv non trovato in $Py" -ForegroundColor Red
    exit 1
}

Write-Host "[1/4] Avvio PostgreSQL (Docker)..." -ForegroundColor Cyan
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERRORE] Impossibile avviare Docker / PostgreSQL." -ForegroundColor Red
    exit 1
}

Write-Host "[2/4] Controllo Ollama..." -ForegroundColor Cyan
$ollamaUp = $false
try {
    $resp = Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 3
    if ($resp.StatusCode -eq 200) { $ollamaUp = $true }
} catch {
    $ollamaUp = $false
}

if (-not $ollamaUp) {
    $ollamaCmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($ollamaCmd) {
        Write-Host "Ollama non attivo: avvio in background..." -ForegroundColor Yellow
        Start-Process -WindowStyle Hidden -FilePath $ollamaCmd.Source -ArgumentList "serve"
        for ($i = 0; $i -lt 10; $i++) {
            Start-Sleep -Seconds 1
            try {
                $resp = Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 2
                if ($resp.StatusCode -eq 200) { $ollamaUp = $true; break }
            } catch { }
        }
    }
}

Write-Host "[3/4] Controlli preliminari (preflight)..." -ForegroundColor Cyan
& $Py tools/preflight.py $Port
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host "[4/4] Avvio Junto su http://localhost:$Port ..." -ForegroundColor Green
& $Py -m streamlit run ui/app.py --server.port $Port
