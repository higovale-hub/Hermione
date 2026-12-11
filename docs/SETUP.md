# Guia de Setup - Athena

## Pré-requisitos

### Ferramentas Globais
- Python 3.12+
- Node.js 20+
- Flutter 3.x
- Docker & Docker Compose
- PlatformIO (para IoT)
- Git

### Contas e API Keys
- OpenAI API Key
- ElevenLabs API Key
- AWS Account (para Alexa Skill)
- Anthropic API Key (opcional, para Claude)

---

## Setup Rápido (Docker)

```bash
# Clone o repositório
git clone <repo-url>
cd athena

# Copie as variáveis de ambiente
cp .env.example .env
# Edite .env com suas API keys

# Suba todos os serviços
docker-compose up -d
```

---

## Setup Manual por Componente

### Backend (Python/FastAPI)

```bash
cd backend

# Crie ambiente virtual
python -m venv venv
source venv/bin/activate  # Linux/Mac
# ou: venv\Scripts\activate  # Windows

# Instale dependências
pip install -r requirements.txt

# Configure variáveis
cp .env.example .env

# Rode migrações
alembic upgrade head

# Inicie o servidor
uvicorn app.main:app --reload --port 8000
```

### App Mobile (Flutter)

```bash
cd app

# Instale dependências
flutter pub get

# Rode em modo desenvolvimento
flutter run
```

### Web Dashboard (Next.js)

```bash
cd web

# Instale dependências
npm install

# Rode em modo desenvolvimento
npm run dev
```

### IoT (PlatformIO)

```bash
cd iot

# Instale PlatformIO CLI (se não tiver)
pip install platformio

# Compile e upload para ESP32
pio run -t upload
```

### Alexa Skill

```bash
cd alexa-skill

# Instale dependências
npm install

# Deploy para AWS Lambda
npm run deploy
```

---

## Variáveis de Ambiente

```env
# LLM
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...

# Voice
ELEVENLABS_API_KEY=...
ELEVENLABS_VOICE_ID=...

# Database
DATABASE_URL=postgresql://user:pass@localhost:5432/athena
REDIS_URL=redis://localhost:6379

# MQTT
MQTT_BROKER_HOST=localhost
MQTT_BROKER_PORT=1883
MQTT_USERNAME=athena
MQTT_PASSWORD=...

# Security
JWT_SECRET=...
JWT_ALGORITHM=HS256

# Alexa
ALEXA_SKILL_ID=...
AWS_LAMBDA_ARN=...
```

---

## Portas Padrão

| Serviço | Porta |
|---------|-------|
| Backend API | 8000 |
| Web Dashboard | 3000 |
| MQTT Broker | 1883 |
| MQTT WebSocket | 9001 |
| PostgreSQL | 5432 |
| Redis | 6379 |
