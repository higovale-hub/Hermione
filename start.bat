@echo off
:: ============================================================
:: Hermione - Agente Inteligente de Conversação
:: Script de inicialização (Windows)
:: ============================================================

title Hermione - Starting...

echo.
echo  ╔═══════════════════════════════════════════════╗
echo  ║       HERMIONE - Agente Inteligente           ║
echo  ║       Iniciando todos os serviços...          ║
echo  ╚═══════════════════════════════════════════════╝
echo.

:: Check if Docker is installed
where docker >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [ERRO] Docker nao encontrado! Instale o Docker Desktop primeiro.
    echo        https://www.docker.com/products/docker-desktop
    pause
    exit /b 1
)

:: Check if Docker is running
docker info >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [ERRO] Docker nao esta rodando! Inicie o Docker Desktop primeiro.
    pause
    exit /b 1
)

:: Check if .env file exists in infra/
if not exist "%~dp0infra\.env" (
    echo [INFO] Arquivo .env nao encontrado em infra/
    echo [INFO] Criando .env a partir do .env.example...
    if exist "%~dp0infra\.env.example" (
        copy "%~dp0infra\.env.example" "%~dp0infra\.env" >nul
        echo [INFO] .env criado! Edite infra\.env com suas API keys antes de usar voice/AI.
    ) else (
        echo [WARN] .env.example nao encontrado. Continuando com defaults...
    )
    echo.
)

:: Navigate to infra directory and start services
echo [1/3] Construindo imagens Docker...
cd /d "%~dp0infra"
docker compose build

if %ERRORLEVEL% NEQ 0 (
    echo [ERRO] Falha ao construir imagens Docker.
    pause
    exit /b 1
)

echo.
echo [2/3] Iniciando servicos (PostgreSQL, Redis, Mosquitto, Backend)...
docker compose up -d

if %ERRORLEVEL% NEQ 0 (
    echo [ERRO] Falha ao iniciar servicos.
    pause
    exit /b 1
)

echo.
echo [3/3] Aguardando servicos ficarem saudaveis...
timeout /t 10 /nobreak >nul

:: Setup Ollama model (download if needed)
echo.
echo [LLM] Verificando modelo LLaMA no Ollama...
call "%~dp0infra\setup-ollama.bat"

:: Check health
echo.
echo Verificando saude dos servicos...
docker compose ps

echo.
echo  ╔═══════════════════════════════════════════════╗
echo  ║       HERMIONE ESTA RODANDO!                  ║
echo  ╠═══════════════════════════════════════════════╣
echo  ║                                               ║
echo  ║  API:       http://localhost:8000              ║
echo  ║  Health:    http://localhost:8000/health       ║
echo  ║  Docs:      http://localhost:8000/docs         ║
echo  ║  LLM:       http://localhost:8000/api/v1/llm/status ║
echo  ║                                               ║
echo  ║  Ollama:     http://localhost:11434            ║
echo  ║  PostgreSQL: localhost:5432                    ║
echo  ║  Redis:      localhost:6379                    ║
echo  ║  MQTT:       localhost:1883                    ║
echo  ║  MQTT WS:    localhost:9001                    ║
echo  ║                                               ║
echo  ╠═══════════════════════════════════════════════╣
echo  ║  Comandos uteis:                              ║
echo  ║    stop.bat     - Para todos os servicos      ║
echo  ║    logs.bat     - Ver logs em tempo real      ║
echo  ║    status.bat   - Ver status dos servicos     ║
echo  ╚═══════════════════════════════════════════════╝
echo.

pause
