# ADR-001: Decisão do Painel Web Oficial (`backend/static/` vs `web/` Next.js)

- **Status:** Aceito (Dezembro 2026)
- **Contexto:** O repositório possuía dois caminhos potenciais para interface web:
  1. `backend/static/` — interface funcional servida diretamente pelo FastAPI (login JWT, chat em tempo real via WebSocket, gravação/síntese de voz, controle IoT e status do sistema), sem processo de build nem container adicional.
  2. `web/` — apenas um `README.md` planejando um dashboard Next.js separado (ainda não iniciado).
- **Decisão:** Adotar e evoluir **`backend/static/`** como o **painel web oficial** da Hermione, e arquivar o planejamento do dashboard Next.js em `web/`.
- **Justificativa:**
  - **Custo operacional zero em produção:** evita um container Node.js extra na EC2 (`t3.medium`), simplifica o Caddyfile e reduz superfície de manutenção.
  - **Paridade imediata de recursos:** com a evolução P2, `backend/static/` já oferece streaming de respostas via WebSocket, badges de modo de personalidade (`Nerd`/`Cientista`/`Misto`) e intent, CRUD de Rotinas (`/api/v1/routines`) e monitoramento Multi-IA (`/api/v1/llm/status`).
  - **Foco no produto principal:** o aplicativo mobile em Flutter (`app/`) + Alexa + Kiro MCP continuam sendo as interfaces primárias.
- **Consequências:**
  - Novas funcionalidades web administrativas devem ser adicionadas em `backend/static/`.
  - `web/` permanece documentado apenas como referência histórica caso um portal multi-tenant complexo seja necessário no futuro.
