# Hermione — Documentação Completa

## 1. Visão Geral do Projeto

**Hermione** é um agente inteligente de conversação com voz, projetado para ser um assistente pessoal completo. O sistema combina controle de casa inteligente, integração com dispositivos IoT (ESP32), comunicação por voz natural em português (PT-BR) e capacidade de interagir com múltiplas IAs.

### Principais Capacidades

- Conversação por texto e voz em português
- Controle de dispositivos IoT via MQTT
- Reconhecimento de pessoas e personalidade adaptável
- Memória de longo prazo (aprendizagem sobre preferências)
- Interface Web, App Mobile (Flutter) e integração Alexa
- Multi-IA: roteamento entre OpenAI, Claude, Gemini

---

## 2. Arquitetura

```
┌─────────────────────────────────────────────────────────┐
│                    INTERFACES                             │
├──────────┬──────────┬──────────┬────────────────────────┤
│ App      │ Web      │ Alexa    │ API REST/WebSocket      │
│ (Flutter)│ (Local)  │ (Skill)  │                        │
└────┬─────┴────┬─────┴────┬─────┴───────┬────────────────┘
     │          │          │             │
     ▼          ▼          ▼             ▼
┌─────────────────────────────────────────────────────────┐
│              BACKEND (FastAPI + LangGraph)                │
├─────────────────────────────────────────────────────────┤
│  ┌─────────┐  ┌──────────┐  ┌─────────┐  ┌──────────┐ │
│  │ Voice   │  │ Agent    │  │ IoT     │  │ Memory & │ │
│  │ Engine  │  │ Core     │  │ Manager │  │ Identity │ │
│  └─────────┘  └──────────┘  └─────────┘  └──────────┘ │
└────────────────────────┬────────────────────────────────┘
                         │
     ┌───────────────────┼───────────────────┐
     ▼                   ▼                   ▼
┌──────────┐      ┌──────────┐       ┌──────────────┐
│PostgreSQL│      │  Redis   │       │ MQTT Broker  │
│(dados)   │      │(sessão)  │       │ (Mosquitto)  │
└──────────┘      └──────────┘       └──────┬───────┘
                                            │
                                     ┌──────┴───────┐
                                     │ ESP32        │
                                     │ Dispositivos │
                                     └──────────────┘
```

### Componentes Principais

| Componente | Tecnologia | Função |
|-----------|-----------|--------|
| Backend | FastAPI + LangGraph (Python 3.12+) | API REST, WebSocket, Agent Core |
| Banco de Dados | PostgreSQL 16 | Persistência de dados, histórico |
| Cache/Sessão | Redis 7 | Memória de curto prazo, sessões |
| Broker MQTT | Eclipse Mosquitto 2 | Comunicação com dispositivos IoT |
| App Mobile | Flutter 3.x (Dart) | Interface mobile nativa |
| Interface Web | HTML + TailwindCSS + Vanilla JS | Interface local servida pelo FastAPI |
| Firmware IoT | PlatformIO + Arduino (ESP32) | Controle de hardware |

---

## 3. Primeiros Passos

### 3.1 Pré-requisitos

- **Docker Desktop** instalado e em execução
- **Git** para clonar o repositório
- Chaves de API (opcional para funcionalidades completas):
  - OpenAI API Key (para LLM)
  - ElevenLabs API Key + Voice ID (para TTS)

### 3.2 Iniciar o Projeto

No Windows, basta executar:

```batch
start.bat
```

O script faz automaticamente:
1. Verifica se o Docker está instalado e rodando
2. Cria o arquivo `.env` a partir do `.env.example` (se não existir)
3. Constrói as imagens Docker
4. Inicia todos os serviços (PostgreSQL, Redis, Mosquitto, Backend)
5. Aguarda os serviços ficarem saudáveis

### 3.3 Serviços Disponíveis Após Iniciar

| Serviço | URL/Porta |
|---------|-----------|
| API Backend | http://localhost:8000 |
| Interface Web | http://localhost:8000 |
| Swagger Docs | http://localhost:8000/docs |
| Health Check | http://localhost:8000/health |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |
| MQTT | localhost:1883 |
| MQTT WebSocket | localhost:9001 |

### 3.4 Outros Comandos Úteis

| Comando | Descrição |
|---------|-----------|
| `stop.bat` | Para todos os serviços |
| `logs.bat` | Ver logs em tempo real |
| `status.bat` | Ver status dos serviços |
| `reset.bat` | Resetar o ambiente |

---

## 4. Configuração

### 4.1 Arquivo `.env`

O arquivo de configuração fica em `infra/.env`. Crie a partir do `.env.example` ou configure manualmente:

```env
# Chaves de IA (obrigatório para conversação)
OPENAI_API_KEY=sk-sua-chave-aqui
ANTHROPIC_API_KEY=sua-chave-aqui

# Voz (obrigatório para TTS)
ELEVENLABS_API_KEY=sua-chave-aqui
ELEVENLABS_VOICE_ID=id-da-voz

# MQTT (opcional)
MQTT_USERNAME=
MQTT_PASSWORD=

# Segurança
JWT_SECRET=hermione-dev-secret-key-change-in-production

# Debug
DEBUG=false
```

### 4.2 Variáveis de Ambiente

| Variável | Obrigatória | Descrição |
|----------|------------|-----------|
| `OPENAI_API_KEY` | Sim* | Chave da API OpenAI para o LLM |
| `ANTHROPIC_API_KEY` | Não | Chave da API Anthropic (Claude) |
| `ELEVENLABS_API_KEY` | Sim* | Chave da API ElevenLabs para TTS |
| `ELEVENLABS_VOICE_ID` | Sim* | ID da voz ElevenLabs a ser usada |
| `JWT_SECRET` | Sim | Segredo para assinar tokens JWT |
| `MQTT_USERNAME` | Não | Usuário MQTT (se broker exigir) |
| `MQTT_PASSWORD` | Não | Senha MQTT (se broker exigir) |
| `DEBUG` | Não | Habilita modo debug (default: false) |

*Necessária para a funcionalidade completa; o sistema inicia sem elas mas com funcionalidade limitada.

---

## 5. Referência da API

Base URL: `http://localhost:8000/api/v1`

### 5.1 Autenticação (`/auth`)

| Método | Endpoint | Descrição | Auth |
|--------|----------|-----------|------|
| POST | `/auth/register` | Registrar novo usuário | Não |
| POST | `/auth/login` | Login (retorna JWT) | Não |

**POST /auth/register**
```json
// Request
{ "email": "user@example.com", "password": "senha123", "name": "João" }
// Response 201
{ "id": "uuid", "email": "user@example.com", "name": "João" }
```

**POST /auth/login**
```json
// Request
{ "email": "user@example.com", "password": "senha123" }
// Response 200
{ "access_token": "eyJhbG...", "token_type": "bearer" }
```

---

### 5.2 Conversação (`/conversation`)

| Método | Endpoint | Descrição | Auth |
|--------|----------|-----------|------|
| POST | `/conversation/message` | Enviar mensagem de texto | JWT |
| WebSocket | `/conversation/ws` | Conexão WebSocket para chat em tempo real | JWT (query param) |

**POST /conversation/message**
```json
// Request
{ "message": "Qual a temperatura da sala?", "conversation_id": "uuid (opcional)" }
// Response 200
{ "content": "A temperatura da sala está em 24°C.", "intent": "iot_query", "conversation_id": "uuid" }
```

**WebSocket /conversation/ws**
- Conexão: `ws://localhost:8000/api/v1/conversation/ws?token=JWT_TOKEN`
- Enviar: `{ "message": "Olá Hermione" }`
- Receber: `{ "content": "Olá! Como posso ajudar?", "intent": "conversation" }`

---

### 5.3 Voz (`/voice`)

| Método | Endpoint | Descrição | Auth |
|--------|----------|-----------|------|
| POST | `/voice/transcribe` | Transcrever áudio para texto (STT) | JWT |
| POST | `/voice/synthesize` | Sintetizar texto para áudio (TTS) | JWT |

**POST /voice/transcribe**
```
// Request: multipart/form-data
file: arquivo de áudio (wav, webm, mp3)
// Response 200
{ "text": "Texto transcrito do áudio" }
```

**POST /voice/synthesize**
```json
// Request
{ "text": "Texto para sintetizar em voz" }
// Response 200: audio/mpeg (bytes do MP3)
```

---

### 5.4 Dispositivos IoT (`/devices`)

| Método | Endpoint | Descrição | Auth |
|--------|----------|-----------|------|
| GET | `/devices/` | Listar todos os dispositivos | JWT |
| GET | `/devices/{device_id}` | Detalhes de um dispositivo | JWT |
| POST | `/devices/command` | Enviar comando a um dispositivo | JWT |

**GET /devices/**
```json
// Response 200
[
  { "id": "esp32-sala", "name": "Luz Sala", "type": "light", "status": "online", "state": {"on": true} }
]
```

**POST /devices/command**
```json
// Request
{ "device_id": "esp32-sala", "action": "turn_on", "params": {} }
// Response 200
{ "success": true, "message": "Comando enviado" }
```

---

### 5.5 Pessoas (`/persons`)

| Método | Endpoint | Descrição | Auth |
|--------|----------|-----------|------|
| GET | `/persons/` | Listar pessoas do usuário | JWT |
| POST | `/persons/` | Criar nova pessoa | JWT |
| GET | `/persons/{person_id}` | Detalhes da pessoa (com fatos) | JWT |
| PUT | `/persons/{person_id}` | Atualizar pessoa | JWT |
| DELETE | `/persons/{person_id}` | Deletar pessoa (cascade nos fatos) | JWT |
| GET | `/persons/{person_id}/facts` | Listar fatos aprendidos | JWT |
| DELETE | `/persons/{person_id}/facts/{fact_id}` | Deletar um fato específico | JWT |

**POST /persons/**
```json
// Request
{
  "name": "João",
  "nicknames": ["Jão"],
  "personality_config": { "formality": 0.3, "humor": 0.7, "detail_level": "concise" },
  "preferences": { "wake_response": "Fala, João!" }
}
// Response 201
{ "id": "uuid", "name": "João", "nicknames": ["Jão"], ... }
```

---

### 5.6 Health (`/health`)

| Método | Endpoint | Descrição | Auth |
|--------|----------|-----------|------|
| GET | `/health` | Status de saúde do sistema | Não |

**GET /health**
```json
// Response 200
{
  "status": "healthy",
  "service": "hermione",
  "services": {
    "database": "up",
    "redis": "up",
    "mqtt": "up"
  }
}
```

---

## 6. Interface Web

A interface web é servida diretamente pelo FastAPI em `http://localhost:8000`.

### Funcionalidades

- **Chat**: Conversa por texto com a Hermione via WebSocket
- **Voz**: Gravação de áudio, transcrição e reprodução de resposta sintetizada
- **Dispositivos**: Visualização e controle de dispositivos IoT
- **Status**: Monitor de saúde dos serviços

### Layout

- Tema escuro (dark mode) como padrão
- Sidebar: Chat, Voz, IoT, Status
- Responsivo para desktop e tablet
- Cores accent: roxo/violeta (identidade visual)

### Stack

- HTML5 + TailwindCSS (via CDN)
- JavaScript ES6+ (sem framework/bundler)
- Web Audio API para gravação
- WebSocket nativo para chat real-time
- Servido via `FastAPI StaticFiles`

---

## 7. App Flutter

### Pré-requisitos

- Flutter SDK 3.x instalado
- Dart SDK
- Android Studio ou Xcode (para emuladores)

### Como Executar

```bash
cd app/
flutter pub get
flutter run
```

### Funcionalidades

- Chat por texto e voz
- Painel de dispositivos IoT
- Configuração de rotinas
- Notificações push
- Histórico de conversas
- Tema escuro

---

## 8. Firmware ESP32 (IoT)

### Pré-requisitos

- [PlatformIO](https://platformio.org/) instalado (extensão VSCode ou CLI)
- Placa ESP32 com WiFi

### Estrutura

```
iot/esp32_mqtt/
├── include/         # Headers (config.h)
├── src/             # Código-fonte principal
├── platformio.ini   # Configuração PlatformIO
└── README.md        # Documentação específica
```

### Configuração

Edite o arquivo `include/config.h` com suas credenciais:

```cpp
// WiFi
#define WIFI_SSID "sua-rede"
#define WIFI_PASSWORD "sua-senha"

// MQTT Broker
#define MQTT_HOST "192.168.x.x"  // IP do servidor Hermione
#define MQTT_PORT 1883
#define MQTT_USER ""
#define MQTT_PASS ""

// Device ID
#define DEVICE_ID "esp32-sala"
#define DEVICE_TYPE "light"
```

### Flash no ESP32

```bash
cd iot/esp32_mqtt/
pio run --target upload
pio device monitor  # Para ver logs serial
```

---

## 9. Sistema de Memória e Personalidade

### Como Funciona

O sistema de memória permite que a Hermione reconheça pessoas individualmente e adapte seu comportamento:

#### Identificação de Pessoa
1. **Por voz**: Compara embedding da voz com perfis cadastrados
2. **Por nome**: "Hermione, aqui é o João" → associa sessão ao perfil
3. **Por contexto**: Inferência por horário e padrões de uso

#### Aprendizagem
- Fatos são extraídos automaticamente das conversas ("Meu aniversário é dia 15")
- Preferências são salvas com nível de confiança (0.0 a 1.0)
- Menções repetidas aumentam a confiança do fato
- Fatos sem reforço sofrem decay de confiança ao longo do tempo

#### Esquecimento
- `"Esqueça isso"` → Remove o último fato aprendido
- `"Esqueça que gosto de café"` → Remove fato específico
- `"Apague meu perfil"` → Remove todos os dados de uma pessoa

#### Personalidade Adaptável

Cada pessoa pode ter configurações individuais:

| Aspecto | Exemplo |
|---------|---------|
| Formalidade | Informal (0.3) vs Formal (0.8) |
| Humor | Brincadeiras (0.7) vs Direto (0.2) |
| Nível de detalhe | Conciso vs Detalhado |
| Saudação | "Fala, João!" vs "Bom dia, Maria" |
| Velocidade de fala | Personalizada por pessoa |

### Hierarquia de Memória

| Camada | Storage | TTL | Uso |
|--------|---------|-----|-----|
| Curto prazo | Redis | 1 hora | Contexto da conversa atual |
| Médio prazo | Redis | 7 dias | Últimas interações, preferências temporárias |
| Longo prazo | PostgreSQL | Permanente | Perfil, preferências, fatos aprendidos |

---

## 10. Tópicos MQTT

O sistema utiliza MQTT para comunicação com dispositivos IoT. O broker Mosquitto roda na porta 1883 (TCP) e 9001 (WebSocket).

### Estrutura de Tópicos

| Tópico | Direção | Descrição |
|--------|---------|-----------|
| `hermione/devices/{id}/command` | Backend → Device | Comandos para o dispositivo |
| `hermione/devices/{id}/state` | Device → Backend | Estado atual do dispositivo |
| `hermione/devices/{id}/sensors` | Device → Backend | Dados de sensores |
| `hermione/devices/{id}/discovery` | Device → Backend | Anúncio de novo dispositivo |

### Formato das Mensagens

**Command (Backend → Device)**
```json
{ "action": "turn_on", "params": { "brightness": 80 } }
```

**State (Device → Backend)**
```json
{ "on": true, "brightness": 80, "color": "#FFFFFF" }
```

**Sensors (Device → Backend)**
```json
{ "temperature": 24.5, "humidity": 60, "timestamp": "2026-07-27T10:30:00Z" }
```

**Discovery (Device → Backend)**
```json
{ "device_id": "esp32-sala", "type": "light", "name": "Luz da Sala", "capabilities": ["on_off", "brightness"] }
```

---

## 11. Serviços Docker

O projeto utiliza Docker Compose para orquestrar todos os serviços. O arquivo de configuração está em `infra/docker-compose.yml`.

### Serviços

| Serviço | Imagem | Porta | Função |
|---------|--------|-------|--------|
| **backend** | Build local (`../backend`) | 8000 | API FastAPI + Interface Web |
| **postgres** | `postgres:16-alpine` | 5432 | Banco de dados principal |
| **redis** | `redis:7-alpine` | 6379 | Cache e sessões |
| **mosquitto** | `eclipse-mosquitto:2` | 1883, 9001 | Broker MQTT |

### Volumes Persistentes

| Volume | Serviço | Dados |
|--------|---------|-------|
| `postgres_data` | PostgreSQL | Dados do banco |
| `redis_data` | Redis | Dados em cache |
| `mosquitto_data` | Mosquitto | Mensagens retidas |
| `mosquitto_log` | Mosquitto | Logs do broker |

### Health Checks

Todos os serviços possuem health checks configurados:
- **PostgreSQL**: `pg_isready`
- **Redis**: `redis-cli ping`
- **Mosquitto**: Subscribe em tópico de uptime
- **Backend**: Request para `/health`

### Credenciais Padrão (Desenvolvimento)

| Serviço | Usuário | Senha | Database |
|---------|---------|-------|----------|
| PostgreSQL | `hermione` | `hermione123` | `hermione` |

---

## 12. Troubleshooting

### Docker não encontrado

```
[ERRO] Docker nao encontrado!
```
**Solução**: Instale o [Docker Desktop](https://www.docker.com/products/docker-desktop) e reinicie o terminal.

### Docker não está rodando

```
[ERRO] Docker nao esta rodando!
```
**Solução**: Abra o Docker Desktop e aguarde ele inicializar completamente antes de executar `start.bat`.

### Backend não inicia (porta em uso)

```
Error: address already in use
```
**Solução**: Pare o processo que usa a porta 8000 ou execute `stop.bat` para parar instâncias anteriores.

### Erro de conexão com PostgreSQL

```
Failed to create database tables
```
**Solução**: Verifique se o container do PostgreSQL está rodando (`status.bat`). Se necessário, execute `reset.bat` para recriar os volumes.

### API keys inválidas ou ausentes

```
Failed to initialize VoiceEngine
```
**Solução**: Edite `infra/.env` e configure `OPENAI_API_KEY` e `ELEVENLABS_API_KEY` com chaves válidas. O sistema funciona sem elas, mas sem funcionalidades de voz/IA.

### MQTT não conecta

```
Failed to connect MQTT on startup
```
**Solução**: O Mosquitto pode demorar a iniciar. Aguarde e reinicie o backend, ou verifique a configuração em `infra/mosquitto/config/`.

### WebSocket desconecta

**Possíveis causas**:
- Token JWT expirado (padrão: 30 minutos)
- Backend reiniciou
- Problemas de rede

**Solução**: Faça login novamente para obter novo token. Verifique logs com `logs.bat`.

### Dispositivo IoT não aparece

**Checklist**:
1. ESP32 está conectado ao mesmo WiFi que o servidor?
2. IP do broker MQTT está correto no `config.h`?
3. O Mosquitto está aceitando conexões na porta 1883?
4. O dispositivo está publicando no tópico `hermione/devices/{id}/discovery`?

### Erro de CORS no navegador

```
Access-Control-Allow-Origin
```
**Solução**: Verifique a variável `CORS_ORIGINS` no `.env`. Para desenvolvimento local, adicione a origem do seu frontend à lista.

### Reset completo do ambiente

Se nada funcionar, faça um reset completo:

```batch
stop.bat
docker compose -f infra/docker-compose.yml down -v
start.bat
```

> ⚠️ Isso apaga todos os dados (banco, cache, mensagens MQTT).

---

## 13. Estrutura do Projeto

```
Agente/
├── backend/           # API FastAPI (Python)
│   ├── app/
│   │   ├── api/       # Rotas (auth, conversation, devices, voice, persons)
│   │   ├── core/      # Lógica central (auth, mqtt, voice, agent)
│   │   ├── models/    # Modelos SQLAlchemy
│   │   ├── config.py  # Configurações (Pydantic Settings)
│   │   └── main.py    # Entrada da aplicação
│   ├── static/        # Interface Web (HTML/CSS/JS)
│   └── Dockerfile
├── app/               # App Mobile (Flutter)
├── web/               # Interface Web alternativa
├── iot/               # Firmware IoT
│   └── esp32_mqtt/    # Projeto PlatformIO para ESP32
├── infra/             # Docker Compose e configs
│   ├── docker-compose.yml
│   ├── mosquitto/     # Config do Mosquitto
│   └── .env           # Variáveis de ambiente
├── docs/              # Documentação
├── shared/            # Código compartilhado
├── alexa-skill/       # Skill Alexa
├── start.bat          # Iniciar tudo (Windows)
├── stop.bat           # Parar tudo
├── logs.bat           # Ver logs
├── status.bat         # Ver status
└── reset.bat          # Resetar ambiente
```
