# Hermione — Documentação de Status Atual do Projeto

> **Data do levantamento:** Dezembro de 2026  
> **Workspace:** `Agente/` (Hermione — anteriormente Athena)  
> **Objetivo deste documento:** Consolidar o escopo completo do projeto, o estado real de cada módulo (com base no código-fonte, não apenas nos checklists), os achados técnicos/gaps encontrados e o roadmap sugerido de melhorias e próximos passos.

---

## 1. Visão Geral e Escopo do Projeto

**Hermione** é um ecossistema de **assistente pessoal inteligente com voz feminina (PT-BR)**, personalidade própria em modo duplo (**🎮 A Nerd** / **🔬 A Cientista** / **Misto**), memória de longo prazo por pessoa, controle de casa inteligente via MQTT/ESP32, integração bidirecional com a Alexa, aplicativo mobile Flutter, interface web local e integração com a IDE Kiro via MCP e geração automática de specs.

### 1.1 Arquitetura Atual

```mermaid
flowchart TB
    subgraph Interfaces
        APP["App Mobile (Flutter)\napp/"]
        WEB["Interface Web Local\nbackend/static/"]
        ALEXA["Alexa Custom & Smart Home\nalexa-skill/ (AWS Lambda)"]
        MCP["Kiro IDE via MCP\nbackend/mcp_server.py"]
    end

    subgraph Backend["Backend Central (FastAPI + LangGraph)"]
        API["REST & WebSocket API\n/api/v1/*"]
        AGENT["Agent Core (LangGraph)\nidentify → classify → route → handle → store"]
        VOICE["Voice Engine\nWhisper STT + OpenAI TTS"]
        MEM["Memória & Personalidade\nIdentity + Personality + Learning"]
        DEV["Dev Task Handler\nGeração de Specs Kiro"]
        IOTM["MQTT Manager\nRegistry in-memory + Pub/Sub"]
    end

    subgraph Dados_Infra["Serviços & Hardware"]
        PG["PostgreSQL 16\nUsers, Persons, Facts, Tokens"]
        REDIS["Redis 7\nSessões, Cache Pessoa, Rate Limit"]
        LLM["LLM Providers\nOllama (LLaMA 3.1 8B) / OpenAI / Mock"]
        MQTT["Mosquitto MQTT\n:1883 / :9001"]
        ESP["ESP32 Firmware\nPlatformIO + DHT22 + LED PWM"]
    end

    APP --> API
    WEB --> API
    ALEXA --> API
    MCP --> API

    API --> AGENT
    API --> VOICE
    API --> IOTM

    AGENT --> MEM
    AGENT --> DEV
    AGENT --> LLM
    MEM --> PG
    MEM --> REDIS
    API --> PG
    API --> REDIS
    IOTM --> MQTT
    MQTT <--> ESP
```

### 1.2 Dimensão Atual do Codebase

| Camada / Módulo | Diretório | Arquivos | Linhas (aprox.) | Tecnologia Principal |
|---|---|---:|---:|---|
| Backend Core & API | `backend/app/` | 44 | 7.469 | Python 3.12, FastAPI, LangGraph, SQLAlchemy Async |
| MCP Server (IDE) | `backend/mcp_server.py` | 1 | 334 | Python, JSON-RPC over stdio, httpx |
| Testes do Backend | `backend/tests/` | 21 | 6.997 | pytest, pytest-asyncio, Hypothesis |
| Interface Web Local | `backend/static/` | 9 | 1.114 | HTML5, Tailwind CDN, Vanilla JS ES6 |
| Dashboard Web (Next.js) | `web/` | 1 | 55 | Apenas `README.md` (não iniciado) |
| App Mobile | `app/lib/` | 39 | 7.958 | Flutter 3.x, Dart, Riverpod, Dio, WebSocket |
| Testes do App Mobile | `app/test/` | 34 | 9.323 | flutter_test, mockito, property tests |
| Alexa Skills (Lambdas) | `alexa-skill/` | 3 JS + manifestos + zips | 825 | Node.js, ASK SDK v2, axios |
| Firmware IoT | `iot/esp32_mqtt/` | 4 | 682 | C++ / Arduino (PlatformIO), PubSubClient, DHT |
| Infra & Deploy AWS | `infra/` | 15 | 2.743 | Docker Compose, Caddy, Mosquitto, Bash/AWS CLI |
| Testes de Infra | `infra/tests/` | 10 | 3.637 | pytest (validação de scripts e compose) |
| Documentação & PRDs | `docs/` + `.kiro/specs/` | 13 docs + 8 specs | 4.727+ | Markdown, EARS specs |

> **Total:** ~190+ arquivos relevantes e mais de **45.000 linhas** entre código, testes, infraestrutura e especificações.

---

## 2. Onde Estamos — Matriz de Status Real por Módulo

### 2.1 Resumo das 8 Specs em `.kiro/specs/`

| Spec | Checklist (`tasks.md`) | Status Real no Código |
|---|---|---|
| `athena-mvp` | 46/46 obrigatórias (14* opc.) | **Quase completo** — falta conectar `handle_iot_command_node` ao `MQTTManager` e corrigir criação da entidade `Conversation` no Postgres |
| `athena-memory` | 24/29 (6* opc.) | **Implementado** — modelos `Person`/`LearnedFact`, CRUD `/persons`, `identity.py`, `personality.py` (dual-mode Nerd/Cientista/Mixed), `learning.py` e comandos "Esqueça" integrados ao LangGraph |
| `security-access-control` | 33/36 (9* opc.) | **Implementado parcialmente nas rotas** — JWT access/refresh com rotação e detecção de roubo, rate limiter Redis, security headers, CORS por ambiente, `UserRole` e `SecurityLogger` existem, mas `require_role`/`require_owner` não estão aplicados às rotas |
| `alexa-integration` | 0/26 marcados no MD | **Código já existe** — rotas `/alexa/*`, mappers e ambas as Lambdas (`custom-skill` e `smart-home` + `lambda.zip`) foram implementadas, mas há divergências de autenticação entre Lambdas e backend |
| `alexa-context-personality-fix` | 11/11 | **Concluído** — carregamento paralelo de histórico Redis, detecção de modo (heurística + fallback LLM), lookup de pessoa, `max_tokens=250` e persistência fire-and-forget |
| `hermione-kiro-integration` | 33/33 | **Concluído** — intent `dev_task` no LangGraph + `dev_task.py` (1.143 linhas) gerando specs completas (`requirements.md`, `design.md`, `tasks.md`, `.config.kiro`) com escrita atômica + `mcp_server.py` |
| `hermione-app` | 72/72 | **UI/Services/Testes completos no Flutter**, mas diversos endpoints esperados pelo app (histórico, busca, rotinas, notificações) ainda não existem no backend |
| `aws-deployment` | 36/36 | **Concluído** — `deploy.sh` idempotente (11 etapas), `docker-compose.prod.yml`, `Caddyfile`, `fetch-secrets.sh`, `smoke-test.sh`, `DEPLOY.md` e suíte `infra/tests/` |

---

### 2.2 Status Detalhado por Componente

#### A. Backend (`backend/`)
- **Pronto e funcional:**
  - `POST /api/v1/auth/login`, `/register` (bloqueável por `REGISTRATION_ENABLED`), `/refresh` (rotação de refresh tokens com limite de 5 ativos e revogação total em caso de reuso).
  - `POST /api/v1/conversation/message` e `WS /api/v1/conversation/ws`.
  - Pipeline LangGraph (`identify_person` → `classify` → `route_by_intent` → `conversation` | `iot_command` | `dev_task` → `store`).
  - Provedor unificado de LLM (`llm_provider.py`) suportando **Ollama local (`llama3.1:8b`)**, **OpenAI (`gpt-4o-mini`)** e **Mock Mode**; endpoints `GET /api/v1/llm/status` e `POST /api/v1/llm/pull-model`.
  - Sistema de personalidade dual-mode (`PERSONALITY_BASE` + `NERD` / `SCIENTIST` / `MIXED`), memória por pessoa (`GET/POST/PUT/DELETE /api/v1/persons/*` e `/facts`), decay de confiança e extração assíncrona de fatos.
  - Voz: `POST /api/v1/voice/transcribe` (OpenAI Whisper) e `POST /api/v1/voice/synthesize` (OpenAI TTS `tts-1`, vozes `shimmer`/`alloy` adaptadas ao modo — substituiu ElevenLabs no código).
  - IoT REST: `GET /api/v1/devices/`, `GET /api/v1/devices/{id}`, `POST /api/v1/devices/command` via `MQTTManager` (`aiomqtt`).
  - Integração Kiro: nó `dev_task` funcional + `backend/mcp_server.py` (ferramentas `hermione_chat`, `hermione_devices`, `hermione_device_command`, `hermione_health`).
  - `GET /health` checando PostgreSQL, Redis, MQTT e status do LLM.
- **Incompleto / Não implementado no backend:**
  - Endpoints de histórico de conversas (`/conversation/history`, `/conversation/search`).
  - CRUD e motor de execução de **Rotinas/Automações** (`/routines/*`).
  - Registro e envio de **Notificações Push** (`/notifications/register`, `/notifications/preferences`).
  - Intents `search` (busca na web) e `automation` no LangGraph caem em fallback para `conversation`.
  - Roteamento Multi-IA para **Claude (Anthropic)** e **Gemini** (citados nos PRDs, mas não implementados).
  - Integração com **Home Assistant**.
  - **Wake word** (`VoiceEngine.detect_wake_word` é apenas stub retornando `False`).

#### B. Aplicativo Mobile Flutter (`app/`)
- **Pronto no client:** Telas (`login`, `home`, `chat`, `devices`, `routines`, `history`), providers Riverpod, interceptors (`auth`, `retry`), validadores, cache de áudio, fila de mensagens, gravação (`record`) e reprodução (`audioplayers`), indicador de modo de personalidade e 34 arquivos de teste.
- **Limitações atuais:**
  - `ApiConfig.baseUrl` está fixo em `http://10.0.2.2:8000` (emulador Android local, sem configuração por ambiente nem HTTPS/TLS).
  - `AuthService` salva apenas `access_token` e não implementa renovação via `POST /api/v1/auth/refresh` (com access token de 15 min, a sessão expira rápido).
  - `DefaultPermissionHandler` em `notification_service.dart` é placeholder (`return true`), sem `firebase_messaging` / `permission_handler`.
  - Telas de Rotinas, Histórico e Notificações dependem de endpoints que ainda não existem no backend.

#### C. Interface Web (`backend/static/` e `web/`)
- **`backend/static/`:** Interface web leve (HTML + Tailwind CDN + Vanilla JS) servida pelo próprio FastAPI em `/`, com login, chat via WebSocket, gravação/síntese de voz, painel IoT e monitor de status.
- **`web/` (Next.js):** Não iniciado (contém apenas `README.md`).

#### D. Alexa Skills (`alexa-skill/`)
- **Custom Skill (`alexa-skill/custom-skill/`):** Implementada com ASK SDK (`LaunchRequest`, `CatchAllIntent` via `AMAZON.SearchQuery`, `Help`, `Cancel/Stop`, `Fallback`, `SessionEnded`), manifest `skill.json` e modelo `pt-BR.json`, além de `lambda.zip` gerado.
- **Smart Home Skill (`alexa-skill/smart-home/`):** Implementada como Lambda pura (`Alexa.Discovery`, `Alexa.PowerController`, `Alexa.BrightnessController`, `ReportState`, `AcceptGrant`) com `lambda.zip` gerado.
- **Atenção:** Há lacunas de integração de autenticação e Account Linking entre as Lambdas e o backend (detalhadas na Seção 3).

#### E. Firmware IoT (`iot/esp32_mqtt/`)
- **Pronto para uso em bancada:** Projeto PlatformIO para ESP32 com conexão WiFi + auto-reconnect, MQTT com backoff exponencial (1s–60s), feedback de status por LED, anúncio de discovery em `hermione/devices/discovery`, comandos `turn_on`, `turn_off`, `set_brightness` (PWM) e `status`, leitura de DHT22 com fallback simulado a cada 30s.
- **Pendente:** TLS/SSL no MQTT (`WiFiClientSecure`), OTA updates, suporte a múltiplos sensores/atuadores e credenciais fora do `config.h` versionado.

#### F. Infraestrutura & Deploy (`infra/`)
- **Desenvolvimento local:** `docker-compose.yml` com Ollama, FastAPI (`--reload`), PostgreSQL 16, Redis 7 e Mosquitto 2 + scripts `start.bat/.sh/.ps1`, `stop.bat`, `logs.bat`, `status.bat`, `reset.bat`.
- **Produção AWS:** `docker-compose.prod.yml` (Caddy HTTPS + FastAPI + Postgres + Redis com senha + Mosquitto), `deploy.sh` idempotente (EC2 `t3.medium`, SG, IAM Role SSM, Elastic IP, Parameter Store, SCP, Lambda update) e 10 suítes de testes em `infra/tests/`.
- **Pendente:** CI/CD (GitHub Actions), monitoramento/métricas (Prometheus/Grafana ou CloudWatch dashboards), backups automatizados do PostgreSQL e controle de versão Git.

---

## 3. Achados Críticos, Bugs e Gaps Técnicos Encontrados na Leitura

A análise direta do código revelou **12 pontos críticos/importantes** que não aparecem apenas lendo os PRDs ou checklists:

### Críticos (Quebram funcionalidades ou expõem segurança)
1. **Persistência de mensagens no PostgreSQL falha silenciosamente (`backend/app/core/context.py`):**  
   `Message.conversation_id` possui Foreign Key obrigatória para `conversations.id`, mas `_persist_messages_to_db()` insere `Message` diretamente para um UUID novo sem criar o registro pai em `conversations`. O erro é capturado e apenas logado, deixando a tabela `messages` sem persistência em novas conversas.
2. **Comandos IoT por chat/voz não disparam MQTT (`backend/app/core/agent.py`):**  
   `handle_iot_command_node()` extrai o dispositivo e a ação via LLM e responde *"Pronto! Estou ligando o dispositivo..."*, salvando em `state["context"]["last_iot_command"]`, mas **nunca chama `mqtt_manager.send_device_command()`**. (Apenas o endpoint REST `/api/v1/devices/command` e o Smart Home Alexa realmente publicam no MQTT.)
3. **Autenticação da Alexa desabilitada ou incompatível (`backend/app/api/alexa.py` e `alexa-skill/`):**
   - `/api/v1/alexa/conversation` está com `validate_alexa_request()` comentado (usando `user_id = "alexa-lambda"` fixo — aberto a chamadas sem auth).
   - `/api/v1/alexa/smarthome/discovery` não tem validação de autenticação.
   - `/api/v1/alexa/smarthome/control` e `/state` exigem `validate_alexa_request`, porém `alexa-skill/smart-home/index.js` **não envia `access_token` nem `skill_id`** nas requisições — causando 401/403 em produção.
   - `alexa-skill/custom-skill/index.js` envia `person.personId` da Amazon no campo `person_name` e também não envia `skill_id`.
4. **Endpoints sem proteção de acesso / RBAC não aplicado:**
   - `GET /api/v1/llm/status` e `POST /api/v1/llm/pull-model` estão **completamente públicos** (qualquer pessoa pode disparar downloads pesados de modelos no Ollama).
   - `require_role` e `require_owner` em `backend/app/core/authorization.py` existem, mas **não estão aplicados em nenhuma rota da API**.
5. **Segurança operacional do workspace:**
   - O diretório atual **não está inicializado como repositório Git** e está dentro do **OneDrive**, onde há arquivos sensíveis como `infra/hermione-prod-key.pem`, `infra/.env` e `backend/.env` sendo sincronizados na nuvem.

### Importantes (Inconsistências de integração e contratos)
6. **Gap de contrato entre App Flutter e Backend:**  
   O app Flutter chama `/api/v1/conversation/history`, `/api/v1/conversation/search`, `/api/v1/routines/*` e `/api/v1/notifications/*`, nenhum dos quais existe ainda no backend. Além disso, o app espera `personality_mode` nas respostas do chat (`ChatProvider`), mas `AgentResponse` e `/api/v1/conversation/message` / WebSocket retornam apenas `{content, conversation_id, intent}`.
7. **App Flutter não faz refresh automático de JWT:**  
   O backend emite access tokens de 15 minutos + refresh token de 7 dias, mas `AuthService` no Flutter ignora `refresh_token` e desloga o usuário ao expirar.
8. **Alexa e `dev_task.py` ignoram `llm_provider.py`:**  
   Ambos instanciam `ChatOpenAI(model="gpt-4o-mini")` diretamente, ignorando a configuração de Ollama local (`LLM_PROVIDER=ollama`).
9. **Dispositivos IoT e sensores apenas em memória (`backend/app/core/mqtt_client.py`):**  
   O modelo SQLAlchemy `Device` existe no banco, mas `MQTTManager` guarda `self.devices` apenas em RAM (perde tudo no restart) e `self.sensor_readings` cresce indefinidamente sem limite (risco de vazamento de memória).
10. **MCP Server (`backend/mcp_server.py`) quebra com `REGISTRATION_ENABLED=false`:**  
    Na primeira execução, tenta chamar `/api/v1/auth/register` com credenciais hardcoded (`kiro@hermione.local`), o que retorna `403 Registro desabilitado` por padrão.
11. **Documentação desatualizada em relação ao código:**  
    `README.md`, `DOCUMENTATION.md` e docstrings mencionam **ElevenLabs** para TTS, mas `backend/app/core/voice.py` foi migrado para **OpenAI TTS (`tts-1`)**; também há vestígios mistos de nomes (`Athena` vs `Hermione`) em specs, pacotes Android (`com.athena.app`) e docs.
12. **Dependências de voz/Alexa e testes de segurança:**  
    `alexa_validator.py` ainda pula a validação de assinatura criptográfica da Amazon ("For MVP: skip signature verification"), e os property tests marcados como opcionais (`*`) nas specs de segurança e memória ainda não foram criados.

---

## 4. Melhorias Aplicadas (P0 + P1) e Próximos Passos (P2)

### Fase 0 — Estabilização e Correções Críticas (✅ Concluído)
- [x] **Segurança de repositório e `.gitignore`:** Reforçado `.gitignore` para bloquear `.env*`, `*.pem`, `*.key`, `.hypothesis/`, `.pytest_cache/`, `lambda.zip` e `local.properties`; inicializado repositório Git conectado a `https://github.com/higovale-hub/Hermione`. *(Ação manual recomendada: mover `infra/hermione-prod-key.pem` para fora do OneDrive e rotacionar a chave na AWS se já esteve sincronizada.)*
- [x] **Persistência de conversas no PostgreSQL (`backend/app/core/context.py`):** `_persist_messages_to_db` agora realiza get-or-create da entidade pai `Conversation` antes de gravar `Message`, atualizando `updated_at`, `last_personality_mode`, `intent` e `personality_mode`.
- [x] **Despacho IoT real via MQTT no Agent Core (`backend/app/core/agent.py`):** `handle_iot_command_node` resolve o dispositivo (exato/fuzzy) contra os registrados no `MQTTManager`, envia o comando via `send_device_command()` e retorna confirmação ou erro real em PT-BR.
- [x] **RBAC e autenticação fechados:**
  - `GET /api/v1/llm/status` protegido por JWT (`get_current_user`) e `POST /api/v1/llm/pull-model` restrito a `require_owner`.
  - `validate_alexa_request` reativado em `/api/v1/alexa/conversation` e adicionado em `/api/v1/alexa/smarthome/discovery`.
  - Lambdas `alexa-skill/custom-skill/index.js` e `alexa-skill/smart-home/index.js` atualizadas para enviar `access_token`, `skill_id` e `person_id` corretamente.
- [x] **Provedor LLM unificado (`backend/app/core/llm_provider.py`):** Adicionados roles `ALEXA` e `DEV_TASK`; removidas chamadas hardcoded a `ChatOpenAI` em `alexa.py` e `dev_task.py`; `mock_llm.is_mock_mode_active()` delegando para `llm_provider.is_mock_mode()`.
- [x] **MCP Server (`backend/mcp_server.py`):** Credenciais movidas para variáveis de ambiente (`HERMIONE_URL`, `HERMIONE_MCP_TOKEN`, `HERMIONE_MCP_EMAIL`, `HERMIONE_MCP_PASSWORD`), suporte a rotação via `/api/v1/auth/refresh` e mensagem clara quando `REGISTRATION_ENABLED=false`.

### Fase 1 — Integração Ponta a Ponta App Flutter + Persistência IoT (✅ Concluído)
- [x] **`personality_mode` exposto ponta a ponta:** Incluído em `AgentState`, `AgentResponse`, `POST /api/v1/conversation/message`, `WS /api/v1/conversation/ws` e consumido em `ChatService` do Flutter.
- [x] **Histórico e busca de conversas (`backend/app/api/conversation.py`):** Implementados `GET /api/v1/conversation/history`, `GET /api/v1/conversation/search` e `GET /api/v1/conversation/{conversation_id}/messages` com paginação por cursor e isolamento por usuário.
- [x] **Rotinas e Scheduler (`backend/app/models/routine.py`, `backend/app/api/routines.py`, `backend/app/core/routine_scheduler.py`):** CRUD completo (`/api/v1/routines/*`, toggle e validação) + agendador assíncrono no lifespan executando triggers de horário (`HH:MM`) e condição de dispositivo via MQTT.
- [x] **Notificações Push & FCM HTTP v1 (`backend/app/models/notification.py`, `backend/app/core/fcm_service.py`, `backend/app/api/notifications.py`):** Endpoints `POST /api/v1/notifications/register`, `GET/PUT /api/v1/notifications/preferences` e `POST /api/v1/notifications/test`, serviço `FCMService` (JWT RS256 + OAuth2 + FCM HTTP v1 com limpeza automática de tokens `UNREGISTERED` e integração ao `RoutineScheduler`).
- [x] **Migration Alembic `003` (`backend/migrations/versions/20261211_000000_003_add_routines_notifications_and_msg_fields.py`):** Criação de `routines`, `push_tokens`, `notification_preferences` e colunas `last_personality_mode`, `intent`, `personality_mode` (aplicada em `003 (head)`).
- [x] **Persistência IoT e buffer limitado (`backend/app/core/mqtt_client.py`):** `sensor_readings` limitado com `deque(maxlen=1000)`, persistência automática na tabela `devices` e restauração na inicialização.
- [x] **Flutter pronto para produção (`app/lib/`):** `ApiConfig` configurável via `--dart-define=API_BASE_URL/WS_BASE_URL`, armazenamento e rotação automática de `refresh_token` em `AuthService` e `AuthInterceptor` conectados globalmente em `dioProvider`/`ApiServiceFactory`, e integração real com `firebase_core`, `firebase_messaging` e `permission_handler` (incluindo `POST_NOTIFICATIONS` no Android).

### Fase 2 — Evolução, Multi-IA e Operação (✅ Concluído)
- [x] **Intents `search` e `automation` ativos no LangGraph (`backend/app/core/search.py`, `backend/app/core/automation.py`, `backend/app/core/agent.py`):** Busca web real (Tavily com fallback DuckDuckGo + Wikipedia PT-BR) sintetizada no modo Cientista e criação de rotinas por linguagem natural persistidas no PostgreSQL.
- [x] **Roteamento Multi-IA real (`backend/app/core/llm_provider.py`, `backend/app/api/llm_status.py`):** Integração com **Anthropic (Claude 3.5 Sonnet/Haiku)**, **Google Gemini (2.0 Flash)**, **OpenAI (GPT-4o-mini)** e **Ollama local**, com roteamento por tarefa (`LLMRole`), overrides por variável de ambiente, fallback automático em runtime (`invoke_with_fallback` / `stream_with_fallback`) e métricas de chamadas/failovers.
- [x] **Streaming de tokens via WebSocket (`backend/app/core/agent.py`, `backend/app/api/conversation.py`, `app/lib/providers/chat_provider.dart`, `backend/static/js/chat.js`):** Protocolo retrocompatível (`?stream=true` ou frame JSON `{"stream": true}`) emitindo eventos `start`, `chunk` e `done` ponta a ponta.
- [x] **Segurança IoT (MQTT TLS 8883):** Suporte a `SSLContext` TLSv1.2+ no `MQTTManager`, configuração de produção `infra/mosquitto/config/mosquitto.prod.conf`, script `infra/scripts/generate-mqtt-certs.sh` e porta `8883:8883` no `docker-compose.prod.yml`.
- [x] **CI/CD & Backups Automáticos:** Pipeline GitHub Actions (`.github/workflows/ci.yml`) executando `backend/tests`, `infra/tests` e `flutter test`; scripts `infra/scripts/backup-postgres.sh` / `restore-postgres.sh` + sidecar `postgres-backup` em `docker-compose.prod.yml`.
- [x] **Decisão de Dashboard Web (`docs/ADR-001-web-dashboard.md`):** `backend/static/` consolidado como painel web oficial (agora com streaming WS, aba de Rotinas e status Multi-IA) e `web/` arquivado.

### Próximos Passos Operacionais (Produção)
1. **Provisionar credenciais em produção:** Configurar `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `TAVILY_API_KEY` (opcionais para Multi-IA/busca), `FCM_PROJECT_ID` / `FCM_CREDENTIALS_PATH`, `google-services.json` / `GoogleService-Info.plist` e rodar `infra/scripts/generate-mqtt-certs.sh` no servidor.
2. **Firmware ESP32:** Migrar cliente MQTT do ESP32 para `WiFiClientSecure` na porta `8883` com o `ca.crt` gerado e adicionar suporte a OTA updates.
