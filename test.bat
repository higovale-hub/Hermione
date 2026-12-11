@echo off
:: ============================================================
:: Hermione - Rodar testes de QA
:: ============================================================

echo.
echo  === Hermione QA Tests ===
echo.

powershell -ExecutionPolicy Bypass -File "%~dp0run_tests.ps1"

pause
