# ============================================================
# Hermione - Agente Inteligente de Conversação
# Script de inicialização (PowerShell)
# ============================================================

$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "  ╔═══════════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "  ║       HERMIONE - Agente Inteligente           ║" -ForegroundColor Cyan
Write-Host "  ║       Iniciando todos os serviços...          ║" -ForegroundColor Cyan
Write-Host "  ╚═══════════════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""

# Check Docker
try {
    docker info 2>&1 | Out-Null
} catch {
    Write-Host "[ERRO] Docker não está rodando! Inicie o Docker Desktop primeiro." -ForegroundColor Red
    exit 1
}

# Check .env
$infraPath = Join-Path $PSScriptRoot "infra"
$envFile = Join-Path $infraPath ".env"
$envExample = Join-Path $infraPath ".env.example"

if (-not (Test-Path $envFile)) {
    Write-Host "[INFO] Criando .env a partir do template..." -ForegroundColor Yellow
    if (Test-Path $envExample) {
        Copy-Item $envExample $envFile
        Write-Host "[INFO] Edite infra\.env com suas API keys para usar voice/AI." -ForegroundColor Yellow
    }
    Write-Host ""
}

# Build and start
Set-Location $infraPath

Write-Host "[1/3] Construindo imagens Docker..." -ForegroundColor Green
docker compose build
if ($LASTEXITCODE -ne 0) { throw "Build failed" }

Write-Host ""
Write-Host "[2/3] Iniciando serviços..." -ForegroundColor Green
docker compose up -d
if ($LASTEXITCODE -ne 0) { throw "Start failed" }

Write-Host ""
Write-Host "[3/3] Aguardando serviços..." -ForegroundColor Green
Start-Sleep -Seconds 10

docker compose ps

Write-Host ""
Write-Host "  ╔═══════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "  ║       HERMIONE ESTÁ RODANDO!                  ║" -ForegroundColor Green
Write-Host "  ╠═══════════════════════════════════════════════╣" -ForegroundColor Green
Write-Host "  ║                                               ║" -ForegroundColor Green
Write-Host "  ║  API:       http://localhost:8000              ║" -ForegroundColor Green
Write-Host "  ║  Docs:      http://localhost:8000/docs         ║" -ForegroundColor Green
Write-Host "  ║  Health:    http://localhost:8000/health       ║" -ForegroundColor Green
Write-Host "  ║                                               ║" -ForegroundColor Green
Write-Host "  ║  PostgreSQL: localhost:5432                    ║" -ForegroundColor Green
Write-Host "  ║  Redis:      localhost:6379                    ║" -ForegroundColor Green
Write-Host "  ║  MQTT:       localhost:1883                    ║" -ForegroundColor Green
Write-Host "  ║  MQTT WS:    localhost:9001                    ║" -ForegroundColor Green
Write-Host "  ╚═══════════════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""

# Try to open browser
try {
    Start-Process "http://localhost:8000/docs"
} catch {}
