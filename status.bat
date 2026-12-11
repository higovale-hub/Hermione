@echo off
:: ============================================================
:: Hermione - Status dos serviços
:: ============================================================

echo.
echo  === Status dos Servicos Hermione ===
echo.

cd /d "%~dp0infra"
docker compose ps

echo.
echo  === Health Check ===
echo.

curl -s http://localhost:8000/health 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [WARN] Backend nao esta respondendo.
) else (
    echo.
)

echo.
pause
