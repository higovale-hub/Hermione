@echo off
:: ============================================================
:: Hermione - Para todos os serviços
:: ============================================================

echo.
echo [INFO] Parando todos os servicos Hermione...
echo.

cd /d "%~dp0infra"
docker compose down

echo.
echo [OK] Todos os servicos foram parados.
echo.
pause
