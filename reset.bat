@echo off
:: ============================================================
:: Hermione - Reset completo (remove volumes e reconstroi)
:: ============================================================

echo.
echo  [AVISO] Isso vai APAGAR todos os dados (banco, cache, logs MQTT)
echo          e reconstruir tudo do zero.
echo.
set /p confirm=Tem certeza? (S/N): 

if /i "%confirm%" NEQ "S" (
    echo Cancelado.
    pause
    exit /b 0
)

echo.
echo [1/3] Parando servicos e removendo volumes...
cd /d "%~dp0infra"
docker compose down -v

echo.
echo [2/3] Reconstruindo imagens...
docker compose build --no-cache

echo.
echo [3/3] Iniciando servicos limpos...
docker compose up -d

echo.
echo [OK] Reset completo! Servicos reiniciados com dados limpos.
echo.
pause
