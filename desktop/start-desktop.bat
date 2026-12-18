@echo off
cd /d "%~dp0"
if not exist "node_modules\electron" (
  echo Instalando dependencias do Hermione Desktop (Electron)...
  call npm install
)
echo Iniciando Hermione Desktop (Windows + Mascote Flutuante)...
call npm start
