@echo off
:: ============================================================
:: Hermione - Ver logs em tempo real
:: ============================================================

echo.
echo [INFO] Mostrando logs em tempo real (Ctrl+C para sair)...
echo.

cd /d "%~dp0infra"
docker compose logs -f --tail=50
