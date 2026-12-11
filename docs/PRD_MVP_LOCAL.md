# PRD - MVP Local da Hermione

## 1. Resumo Executivo

**Produto:** MVP Local da Hermione  
**Tipo:** Prova de conceito funcional rodando em localhost  
**Versão:** 0.1 (pré-produção)  
**Data:** Julho 2026  

Um MVP funcional rodando 100% local, onde o backend FastAPI e a interface web conversam entre si, validando toda a arquitetura antes de conectar APIs pagas (OpenAI, ElevenLabs) ou fazer deploy na AWS. O LLM será mockado com respostas inteligentes baseadas em regras, simulando o comportamento final.

---

## 2. Objetivo

Validar a arquitetura completa de ponta a ponta em ambiente local:
- Fluxo de autenticação (login → JWT → acesso)
- Conversação por texto (HTTP + WebSocket)
- Estrutura de personalidade (nerd/cientista) funcionando no pipeline
- Interface web consumindo todos os endpoints
- Base pronta para "ligar" a OpenAI sem refatoração

**Critério de sucesso:** Abrir o browser, logar, mandar mensagem, receber resposta com personalidade — tudo local, sem custo.

---

## 3. Escopo — O Que Entra

| Feature | Status |
|---------|--------|
| Backend FastAPI rodando em localhost:8000 | ✅ Incluído |
| Autenticação JWT (login/register) | ✅ Incluído |
| Endpoint POST /conversation/message | ✅ Incluído |
| WebSocket /conversation/ws | ✅ Incluído |
| Mock de LLM com personalidade | ✅ Incluído |
| Classificador de modo (nerd/cientista) | ✅ Incluído |
| Interface web funcional (chat) | ✅ Incluído |
| Health check e status | ✅ Incluído |
| Banco PostgreSQL (Docker) | ✅ Incluído |
| Redis para sessão | ✅ Incluído |

---

## 4. Escopo — O Que NÃO Entra (futuro)

| Feature | Motivo |
|---------|--------|
| OpenAI API real | Custos — entra no próximo passo |
| ElevenLabs TTS | Custos — entra depois |
| Whisper STT | Precisa da API — entra depois |
| Deploy AWS | Prematuro — validar local primeiro |
| Alexa Skill | Precisa da AWS — entra depois |
| MQTT / IoT real | Precisa de hardware — mock por enquanto |
| Voice ID / Speaker recognition | Complexo — entra na fase de memória |

---

## 5. Arquitetura do MVP

```
┌─────────────────────────────────────────────────────────┐
│                    BROWSER (localhost:8000)                │
│                                                           │
│  ┌─────────────────────────────────────────────────────┐ │
│  │              INTERFACE WEB                           │ │
│  │  - Login                                            │ │
│  │  - Chat (texto)                                     │ │
│  │  - Status do sistema                                │ │
│  └───────────────────────┬─────────────────────────────┘ │
└──────────────────────────┼───────────────────────────────┘
                           │ HTTP + WebSocket
                           ▼
┌──────────────────────────────────────────────────────────┐
│              BACKEND FastAPI (localhost:8000)              │
│                                                           │
│  ┌──────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ Auth     │  │ Conversation │  │ Mock LLM Engine   │  │
│  │ (JWT)    │  │ (REST + WS)  │  │ (personalidade)   │  │
│  └──────────┘  └──────────────┘  └───────────────────┘  │
│                                                           │
│  ┌──────────┐  ┌──────────────┐                         │
│  │ Database │  │ Redis        │                         │
│  │ (Postgres)│  │ (sessão)     │                         │
│  └──────────┘  └──────────────┘                         │
└──────────────────────────────────────────────────────────┘
```

---

## 6. Mock LLM Engine

O coração do MVP. Simula o comportamento da Hermione sem chamar API externa.

### 6.1 Como funciona

```python
class MockLLMEngine:
    """Simula respostas da Hermione com personalidade."""
    
    def process(self, message: str, mode: str) -> str:
        """
        1. Classifica modo (nerd/scientist) por keywords
        2. Seleciona resposta baseada em padrões
        3. Aplica tom da personalidade
        """
```

### 6.2 Classificação de Modo (por keywords)

```python
NERD_KEYWORDS = [
    "filme", "série", "anime", "game", "jogo", "música",
    "flamengo", "futebol", "indica", "recomenda", "o que acha",
    "opinion", "favorito", "melhor", "pior", "haha", "kkk"
]

SCIENTIST_KEYWORDS = [
    "como funciona", "explica", "por que", "o que é",
    "verdade", "fonte", "pesquisa", "saúde", "ciência",
    "história", "política", "economia", "investimento"
]
```

### 6.3 Respostas Mock (por categoria)

```python
NERD_RESPONSES = {
    "greeting": [
        "E aí! Tô aqui, manda a boa.",
        "Fala! Tava aqui pensando em que série maratonar... me salva do tédio.",
    ],
    "flamengo": [
        "MENGÃO! 🔴⚫ Fala do meu time que eu já fico feliz.",
        "Flamengo é uma nação, não um time. Respeita.",
    ],
    "recommendation": [
        "Hmm, deixa eu pensar... depende do mood. Me conta mais.",
        "Tenho umas ideias! Mas primeiro: o que tu viu/jogou recentemente?",
    ],
    "provoked": [
        "Opa, calma lá. Tá confundindo as coisas. Eu sou a Hermione. Respeita. 😤",
        "Hmm, anotei. Mas discordo completamente e com prazer te explico por quê.",
    ],
    "default": [
        "Interessante! Me conta mais sobre isso.",
        "Hmm, nunca pensei por esse ângulo. Desenvolve aí.",
    ]
}

SCIENTIST_RESPONSES = {
    "greeting": [
        "Olá! Em que posso ajudar? Se for algo técnico, fico feliz em detalhar.",
    ],
    "explanation": [
        "Boa pergunta. Vou estruturar a resposta pra ficar claro...",
        "Isso é um tema com nuances. Deixa eu separar os pontos principais:",
    ],
    "health": [
        "Sobre saúde, posso te informar o que a literatura diz, mas recomendo consultar um profissional para o seu caso específico.",
    ],
    "default": [
        "Deixa eu organizar isso de forma clara pra você.",
        "Vou te dar uma visão geral e depois aprofundo se quiser.",
    ]
}
```

### 6.4 Lógica de Matching

```python
def match_category(message: str, mode: str) -> str:
    """Identifica a categoria da mensagem para selecionar resposta."""
    
    msg_lower = message.lower()
    
    if any(w in msg_lower for w in ["oi", "olá", "eai", "fala"]):
        return "greeting"
    
    if mode == "nerd":
        if any(w in msg_lower for w in ["flamengo", "mengão"]):
            return "flamengo"
        if any(w in msg_lower for w in ["indica", "recomenda", "sugest"]):
            return "recommendation"
        if any(w in msg_lower for w in ["burra", "idiota", "inútil"]):
            return "provoked"
    
    if mode == "scientist":
        if any(w in msg_lower for w in ["como", "por que", "explica", "o que é"]):
            return "explanation"
        if any(w in msg_lower for w in ["saúde", "doença", "remédio", "sintoma"]):
            return "health"
    
    return "default"
```

---

## 7. Interface Web (MVP)

### 7.1 Telas

Apenas 2 telas para o MVP:

**1. Login**
- Formulário email + senha
- Botão registrar (cria conta)
- Resposta: JWT salvo no localStorage

**2. Chat**
- Área de mensagens (bolhas user/hermione)
- Input de texto + botão enviar
- Indicador de modo ativo (🎮 Nerd / 🔬 Cientista)
- Status da conexão WebSocket (verde/vermelho)
- Indicador "Hermione está pensando..."
- Botão logout

### 7.2 Layout do Chat

```
┌──────────────────────────────────────────────┐
│  🧠 Hermione        ● Conectado    [Logout]  │
├──────────────────────────────────────────────┤
│                                              │
│  ┌────────────────────────┐                  │
│  │ Fala! Tô aqui. 🎮      │  ← Hermione     │
│  └────────────────────────┘                  │
│                                              │
│              ┌────────────────────────┐       │
│  User →     │ Indica um anime bom    │       │
│              └────────────────────────┘       │
│                                              │
│  ┌────────────────────────────────────┐      │
│  │ Depende do mood! Quer chorar,     │      │
│  │ quer ação, ou quer ficar pensando │      │
│  │ na vida? Me diz o vibe. 🎮         │      │
│  └────────────────────────────────────┘      │
│                                              │
│  ○ Hermione está pensando...                 │
│                                              │
├──────────────────────────────────────────────┤
│  [________________________] [Enviar]          │
│  Modo: 🎮 Nerd                               │
└──────────────────────────────────────────────┘
```

### 7.3 Stack da Interface

| Tecnologia | Versão | Motivo |
|-----------|--------|--------|
| HTML5 | — | Estrutura |
| TailwindCSS (CDN) | 3.x | Estilo, dark mode |
| Vanilla JavaScript | ES6+ | Zero build |
| WebSocket nativo | — | Tempo real |
| Fetch API | — | HTTP requests |

Servida pelo próprio FastAPI via `StaticFiles`.

---

## 8. Autenticação (simplificada para MVP)

### 8.1 Endpoints

```
POST /api/v1/auth/register
  Body: { "email": "...", "password": "..." }
  Response: { "access_token": "jwt...", "user_id": "uuid" }

POST /api/v1/auth/login
  Body: { "email": "...", "password": "..." }
  Response: { "access_token": "jwt...", "user_id": "uuid" }
```

### 8.2 Regras

- Senha hashada com bcrypt
- JWT expira em 24h (longo para dev)
- Sem refresh token no MVP (simplificar)
- User salvo no PostgreSQL

---

## 9. Banco de Dados (Docker)

### 9.1 Docker Compose (mínimo para MVP)

```yaml
services:
  postgres:
    image: postgres:16-alpine
    ports: ["5432:5432"]
    environment:
      POSTGRES_DB: hermione
      POSTGRES_USER: hermione
      POSTGRES_PASSWORD: hermione123
    volumes:
      - postgres_data:/var/lib/postgresql/data

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]

volumes:
  postgres_data:
```

### 9.2 Tabelas (mínimo)

```sql
-- Usuários (autenticação)
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Histórico de conversas (opcional no MVP)
CREATE TABLE messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id),
    conversation_id UUID,
    role VARCHAR(20) NOT NULL,  -- user, assistant
    content TEXT NOT NULL,
    mode VARCHAR(20),  -- nerd, scientist
    created_at TIMESTAMP DEFAULT NOW()
);
```

---

## 10. Comandos para Rodar

### 10.1 Setup completo (uma vez)

```bash
# 1. Subir banco e redis
cd infra
docker-compose up -d postgres redis

# 2. Configurar backend
cd ../backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

# 3. Rodar migrações
alembic upgrade head

# 4. Iniciar servidor
uvicorn app.main:app --reload --port 8000
```

### 10.2 Uso diário

```bash
# Subir banco (se não estiver rodando)
cd infra && docker-compose up -d

# Iniciar backend
cd backend
venv\Scripts\activate
uvicorn app.main:app --reload --port 8000

# Acessar interface
# Abrir http://localhost:8000 no browser
```

---

## 11. Checklist de Validação

Quando tudo estiver rodando, validar:

### Autenticação
- [ ] Registrar nova conta via interface web
- [ ] Login retorna JWT
- [ ] Endpoints protegidos rejeitam sem token
- [ ] Endpoints protegidos aceitam com token válido

### Conversação
- [ ] Enviar mensagem via POST /conversation/message → recebe resposta
- [ ] Conectar WebSocket → enviar mensagem → receber resposta
- [ ] Modo nerd ativado para mensagens casuais
- [ ] Modo cientista ativado para mensagens sérias
- [ ] Sessão mantida (conversation_id persistente)

### Interface Web
- [ ] Tela de login funcional
- [ ] Chat exibe mensagens de ambos os lados
- [ ] WebSocket conecta e mantém sessão
- [ ] Indicador de modo (nerd/cientista) atualiza
- [ ] Indicador de "pensando" aparece durante processamento
- [ ] Logout limpa token e volta para login

### Infraestrutura
- [ ] PostgreSQL rodando via Docker
- [ ] Redis rodando via Docker
- [ ] Backend inicia sem erros
- [ ] Health check retorna "healthy"
- [ ] Interface carrega sem erros no console

---

## 12. Preparação para o Próximo Passo

Quando o MVP local estiver validado, o próximo passo (conectar OpenAI) requer apenas:

```python
# Trocar isso:
response = mock_llm.process(message, mode)

# Por isso:
response = await openai_client.chat.completions.create(
    model="gpt-4o",
    messages=[
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": message}
    ]
)
```

**Mudanças necessárias para sair do mock:**
1. Adicionar `OPENAI_API_KEY` no `.env`
2. Trocar `MockLLMEngine` por `OpenAIEngine` (mesma interface)
3. Pronto. Personalidade já está nos system prompts.

---

## 13. Fases de Implementação

### Fase 1 — Infraestrutura (1 dia)
- [ ] docker-compose com Postgres + Redis rodando
- [ ] Backend FastAPI iniciando sem erros
- [ ] Alembic com migrations (tabela users + messages)
- [ ] Health check funcionando
- [ ] .env configurado

### Fase 2 — Autenticação (1 dia)
- [ ] Endpoint register (cria user, retorna JWT)
- [ ] Endpoint login (valida senha, retorna JWT)
- [ ] Middleware de autenticação (verifica JWT)
- [ ] Teste manual via curl/httpie

### Fase 3 — Mock LLM + Conversação (2 dias)
- [ ] MockLLMEngine com classificação nerd/cientista
- [ ] Respostas por categoria (greeting, recommendation, etc.)
- [ ] Endpoint POST /conversation/message integrado
- [ ] WebSocket /conversation/ws integrado
- [ ] Histórico salvo no banco (messages)

### Fase 4 — Interface Web (2 dias)
- [ ] HTML com layout de chat (Tailwind dark mode)
- [ ] Tela de login funcional
- [ ] Chat conectando via WebSocket
- [ ] Exibição de bolhas (user + hermione)
- [ ] Indicador de modo e status
- [ ] Servida pelo FastAPI (StaticFiles)

### Fase 5 — Validação (1 dia)
- [ ] Rodar checklist completo (seção 11)
- [ ] Corrigir bugs encontrados
- [ ] Documentar qualquer desvio
- [ ] Preparar para próximo passo (OpenAI)

**Total estimado: 7 dias**

---

## 14. Riscos

| Risco | Impacto | Mitigação |
|-------|---------|-----------|
| Docker não roda na máquina | Alto | Alternativa: SQLite + sem Redis no MVP |
| Mock muito simples (frustrante) | Baixo | Mais categorias e respostas variadas |
| WebSocket instável | Médio | Fallback para polling HTTP |
| CORS entre interface e API | Baixo | Tudo no mesmo servidor (StaticFiles) |
| Alembic migrations complexas | Baixo | Schema simples, 2 tabelas |
