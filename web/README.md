# Hermione Web Dashboard — Arquivado (ver ADR-001)

> **Decisão Arquitetural ([ADR-001](../docs/ADR-001-web-dashboard.md)):**  
> O painel web oficial da Hermione é mantido e evoluído em **`backend/static/`**, servido diretamente pelo FastAPI em `/`.

## Recursos disponíveis no painel oficial (`backend/static/`)
- Autenticação JWT (login e logout)
- Chat em tempo real com **streaming de tokens via WebSocket** (`?stream=true`), badges de intent (`conversation`, `search`, `automation`, `iot_command`, `dev_task`) e modo de personalidade (`🎮 Nerd`, `🔬 Cientista`, `⚡ Misto`)
- Gravação e reprodução de voz (Whisper STT + OpenAI TTS)
- Controle de dispositivos IoT em tempo real
- Gerenciamento de **Rotinas & Automações** (`/api/v1/routines`)
- Monitor de **Status & Multi-IA** (`/health` e `/api/v1/llm/status` com roteamento e fallback por tarefa)

Este diretório (`web/`) foi mantido apenas como registro histórico da proposta inicial de Next.js; não é necessário subir nenhum serviço Node.js para operar a Hermione.
