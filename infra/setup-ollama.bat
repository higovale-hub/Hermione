@echo off
REM Setup Ollama - Downloads the configured LLaMA model
REM Run after 'docker compose up' to ensure the model is available

SET OLLAMA_URL=http://localhost:11434
SET MODEL=llama3.1:8b

echo.
echo  Ollama Setup - Downloading model: %MODEL%
echo  Server: %OLLAMA_URL%
echo.

REM Wait for Ollama to be ready
echo  Waiting for Ollama to be ready...
SET /A ATTEMPTS=0
:WAIT_LOOP
SET /A ATTEMPTS+=1
curl -s "%OLLAMA_URL%/api/tags" > NUL 2>&1
IF %ERRORLEVEL% EQU 0 (
    echo  Ollama is ready!
    GOTO :CHECK_MODEL
)
IF %ATTEMPTS% GEQ 30 (
    echo  Timeout waiting for Ollama. Is it running?
    exit /b 1
)
timeout /t 2 /nobreak > NUL
GOTO :WAIT_LOOP

:CHECK_MODEL
REM Pull the model (idempotent - will skip if already exists)
echo.
echo  Pulling model '%MODEL%'... (this may take several minutes on first run)
curl -s "%OLLAMA_URL%/api/pull" -d "{\"name\": \"%MODEL%\", \"stream\": false}"

echo.
echo  Setup complete! Model '%MODEL%' should be available.
echo  Check status at: %OLLAMA_URL%/api/tags
echo.
