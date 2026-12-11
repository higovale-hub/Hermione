# PRD - Memória e Personalidade Adaptável da Athena

## 1. Resumo Executivo

**Produto:** Sistema de Memória e Personalidade Adaptável  
**Tipo:** Módulo de aprendizagem e reconhecimento de pessoas  
**Versão:** 1.0  
**Data:** Julho 2026  

Um sistema que permite à Athena reconhecer pessoas individualmente (pela voz e pelo nome), armazenar aprendizagens sobre cada uma, e adaptar sua personalidade e comportamento conforme a pessoa com quem está interagindo — independentemente da conta logada.

---

## 2. Problema

Assistentes convencionais tratam todos os usuários da mesma forma:
- Não reconhecem quem está falando (só quem está logado)
- Não adaptam o tom/comportamento por pessoa
- Não lembram preferências individuais de cada membro da casa
- Perdem contexto de conversas anteriores com aquela pessoa
- Uma família usando a mesma conta recebe tratamento genérico

---

## 3. Solução

Um módulo de memória e identidade que:
- Reconhece pessoas pela **voz** (voice fingerprint) e pelo **nome** (quando se apresentam)
- Mantém um **perfil individual** para cada pessoa reconhecida
- **Adapta personalidade** (tom, vocabulário, nível de detalhe) por pessoa
- **Armazena aprendizagens** (preferências, rotinas, histórico de interações)
- Funciona **independente do login** — múltiplas pessoas na mesma conta

---

## 4. Conceitos-Chave

### 4.1 Identidade vs. Conta

```
┌─────────────────────────────────────────────┐
│  CONTA (auth/login)                         │
│  - Acesso ao sistema                        │
│  - Gerenciamento de dispositivos            │
│  - Configurações globais                    │
│                                             │
│  ┌─────────┐ ┌─────────┐ ┌─────────┐      │
│  │ Pessoa  │ │ Pessoa  │ │ Pessoa  │      │
│  │ "João"  │ │ "Maria" │ │ "Pedro" │      │
│  │ voice:A │ │ voice:B │ │ voice:C │      │
│  │ perfil  │ │ perfil  │ │ perfil  │      │
│  └─────────┘ └─────────┘ └─────────┘      │
└─────────────────────────────────────────────┘
```

- **Conta** = quem tem acesso ao sistema (autenticação)
- **Pessoa** = quem está conversando agora (identificação por voz/nome)
- Uma conta pode ter N pessoas associadas

### 4.2 Reconhecimento de Pessoa

| Método | Como funciona | Confiança |
|--------|--------------|-----------|
| Voice fingerprint | Compara embedding da voz atual com embeddings cadastrados | Alta (>85%) |
| Nome falado | "Athena, aqui é o João" — match por nome | Média |
| Contexto | Inferência por horário, padrão de uso, assuntos | Baixa (complementar) |

### 4.3 Hierarquia de Memória

```
Memória
├── Curto prazo (sessão)      → Redis TTL 1h
│   └── Contexto da conversa atual
├── Médio prazo (recente)     → Redis TTL 7 dias
│   └── Últimas interações, preferências temporárias
└── Longo prazo (permanente)  → PostgreSQL
    ├── Perfil da pessoa
    ├── Preferências persistentes
    ├── Aprendizagens acumuladas
    └── Voice embedding
```

---

## 5. Funcionalidades

### 5.1 Reconhecimento por Voz

| Feature | Descrição |
|---------|-----------|
| Voice enrollment | Pessoa grava amostras de voz para criar seu perfil |
| Speaker identification | Ao ouvir voz, identifica quem está falando |
| Confidence score | Retorna nível de certeza na identificação |
| Fallback | Se não reconhece, pergunta "Com quem estou falando?" |
| Atualização contínua | Melhora o modelo a cada interação confirmada |

### 5.2 Reconhecimento por Nome

| Feature | Descrição |
|---------|-----------|
| Apresentação | "Athena, é o João" → associa sessão ao perfil João |
| Menção indireta | "Fala pro Pedro que..." → referência a outro perfil |
| Confirmação | "Você é o João?" → valida identificação |
| Correção | "Não, sou a Maria" → corrige e aprende |

### 5.3 Perfil Individual

Cada pessoa reconhecida tem:

```json
{
  "person_id": "uuid",
  "name": "João",
  "nicknames": ["Jão", "pai"],
  "voice_embedding": [0.12, -0.34, ...],
  "personality_config": {
    "formality": 0.3,
    "humor": 0.7,
    "detail_level": "concise",
    "language_style": "informal",
    "topics_of_interest": ["tecnologia", "futebol", "games"]
  },
  "preferences": {
    "wake_response": "Fala, João!",
    "preferred_voice_speed": 1.1,
    "favorite_devices": ["luz_escritorio", "som_sala"],
    "morning_routine": "Ligar luz, reportar clima, tocar playlist"
  },
  "learned_facts": [
    {"fact": "Acorda às 6:30 nos dias de semana", "confidence": 0.9},
    {"fact": "Prefere café sem açúcar", "confidence": 0.8},
    {"fact": "Trabalha com programação", "confidence": 0.95}
  ],
  "interaction_history": {
    "total_interactions": 342,
    "last_seen": "2026-07-27T08:30:00Z",
    "common_commands": ["ligar luz", "tocar música", "qual a temperatura"]
  }
}
```

### 5.4 Personalidade Adaptável

| Aspecto | Adaptação |
|---------|-----------|
| Tom | Formal vs informal (por pessoa) |
| Humor | Mais ou menos brincadeira |
| Detalhe | Respostas curtas vs explicações longas |
| Vocabulário | Técnico vs simples |
| Saudação | Personalizada ("Fala, João!" vs "Bom dia, Maria") |
| Proatividade | Sugerir ações vs esperar ser chamada |
| Velocidade da fala | Mais rápida/lenta por preferência |

### 5.5 Aprendizagem

| Tipo | Exemplo | Como aprende |
|------|---------|-------------|
| Preferências | "Gosto de acordar com música calma" | Extrai e salva no perfil |
| Rotinas | Detecta padrões de horário/ações | Análise de histórico |
| Correções | "Não assim, prefiro que diga X" | Feedback explícito |
| Fatos | "Meu aniversário é dia 15/03" | Extração de entidades |
| Relações | "Pedro é meu filho" | Grafo de relações |
| Preferências IoT | "Sempre ligue a luz quando chego" | Associação ação/contexto |

### 5.6 Esquecimento Intencional

| Feature | Descrição |
|---------|-----------|
| "Athena, esqueça isso" | Remove último fato aprendido |
| "Apague meu perfil" | Remove todos os dados de uma pessoa |
| "Não lembre disso" | Marca como dado sensível, não usa em contexto |
| Decay natural | Fatos sem reforço perdem confiança ao longo do tempo |

---

## 6. Arquitetura do Módulo

```
┌─────────────────────────────────────────────────────────────┐
│                    MEMORY & IDENTITY MODULE                    │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐  │
│  │  Speaker ID  │  │  Person      │  │  Personality     │  │
│  │  Engine      │  │  Manager     │  │  Adapter         │  │
│  │              │  │              │  │                  │  │
│  │  - enroll    │  │  - profiles  │  │  - tone config   │  │
│  │  - identify  │  │  - lookup    │  │  - system prompt │  │
│  │  - update    │  │  - merge     │  │  - response mod  │  │
│  └──────┬───────┘  └──────┬───────┘  └────────┬─────────┘  │
│         │                  │                   │             │
│         ▼                  ▼                   ▼             │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              MEMORY STORE                            │    │
│  │                                                     │    │
│  │  ┌───────────┐  ┌────────────┐  ┌───────────────┐  │    │
│  │  │ Short-term│  │ Mid-term   │  │  Long-term    │  │    │
│  │  │ (Redis)   │  │ (Redis)    │  │  (PostgreSQL) │  │    │
│  │  │ TTL: 1h   │  │ TTL: 7d    │  │  Persistent   │  │    │
│  │  └───────────┘  └────────────┘  └───────────────┘  │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                               │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              LEARNING ENGINE                         │    │
│  │                                                     │    │
│  │  - Fact extraction (from conversation)              │    │
│  │  - Pattern detection (routines)                     │    │
│  │  - Preference mining (likes/dislikes)               │    │
│  │  - Relationship mapping (person graph)              │    │
│  │  - Confidence scoring & decay                       │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

---

## 7. Fluxo de Identificação

```
Áudio recebido
    │
    ▼
┌─────────────────────┐
│ Extract voice embed │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────────────────┐
│ Compare with known embeddings   │
│ (cosine similarity)             │
└──────────┬──────────────────────┘
           │
           ├── Confiança > 85% → Pessoa identificada ✓
           │                      Carrega perfil e adapta personalidade
           │
           ├── Confiança 50-85% → Pergunta para confirmar
           │                      "Estou falando com o João?"
           │
           └── Confiança < 50% → Não reconhece
                                  "Com quem estou falando?"
                                  Se nova pessoa → oferece enrollment
```

---

## 8. Modelo de Dados

### 8.1 Tabela: persons

```sql
CREATE TABLE persons (
    id UUID PRIMARY KEY,
    account_id UUID REFERENCES accounts(id),  -- conta associada
    name VARCHAR(100) NOT NULL,
    nicknames TEXT[],  -- apelidos
    voice_embedding VECTOR(256),  -- pgvector para busca por similaridade
    personality_config JSONB DEFAULT '{}',
    preferences JSONB DEFAULT '{}',
    relationship_to_owner VARCHAR(50),  -- "dono", "esposa", "filho", "amigo"
    created_at TIMESTAMP DEFAULT NOW(),
    last_interaction TIMESTAMP,
    total_interactions INTEGER DEFAULT 0
);
```

### 8.2 Tabela: learned_facts

```sql
CREATE TABLE learned_facts (
    id UUID PRIMARY KEY,
    person_id UUID REFERENCES persons(id),
    category VARCHAR(50),  -- preference, routine, fact, relation
    content TEXT NOT NULL,
    confidence FLOAT DEFAULT 0.5,
    source VARCHAR(20),  -- explicit, inferred, corrected
    learned_at TIMESTAMP DEFAULT NOW(),
    last_reinforced TIMESTAMP,
    reinforcement_count INTEGER DEFAULT 1,
    is_sensitive BOOLEAN DEFAULT FALSE
);
```

### 8.3 Tabela: interaction_sessions

```sql
CREATE TABLE interaction_sessions (
    id UUID PRIMARY KEY,
    person_id UUID REFERENCES persons(id),
    account_id UUID REFERENCES accounts(id),
    started_at TIMESTAMP DEFAULT NOW(),
    ended_at TIMESTAMP,
    message_count INTEGER DEFAULT 0,
    identification_method VARCHAR(20),  -- voice, name, context
    identification_confidence FLOAT,
    summary TEXT  -- resumo da sessão gerado por IA
);
```

### 8.4 Tabela: voice_samples

```sql
CREATE TABLE voice_samples (
    id UUID PRIMARY KEY,
    person_id UUID REFERENCES persons(id),
    audio_hash VARCHAR(64),  -- hash do áudio original
    embedding VECTOR(256),
    duration_ms INTEGER,
    quality_score FLOAT,
    recorded_at TIMESTAMP DEFAULT NOW()
);
```

---

## 9. Integração com Agent Core

### 9.1 System Prompt Dinâmico

A personalidade é injetada no system prompt do LLM baseada na pessoa identificada:

```python
def build_system_prompt(person: Person) -> str:
    base = "Você é Athena, assistente inteligente."
    
    personality = f"""
    Ao falar com {person.name}:
    - Tom: {'informal' if person.personality_config.formality < 0.5 else 'formal'}
    - Humor: {'use humor e brincadeiras' if person.personality_config.humor > 0.5 else 'seja direto'}
    - Detalhe: {person.personality_config.detail_level}
    - Saudação padrão: {person.preferences.wake_response}
    """
    
    facts = "\n".join([
        f"- {f.content}" for f in person.learned_facts[:20]
    ])
    context = f"\nO que você sabe sobre {person.name}:\n{facts}"
    
    return base + personality + context
```

### 9.2 Pipeline de Processamento

```
1. Áudio/texto recebido
2. Se áudio: Speaker ID → identifica pessoa
3. Se texto com nome: Name matching → identifica pessoa
4. Carrega perfil da pessoa do banco
5. Monta system prompt personalizado
6. Processa mensagem com LLM
7. Learning Engine analisa a conversa
8. Extrai novos fatos/preferências
9. Atualiza perfil no banco
10. Gera resposta com tom adaptado
```

---

## 10. Tecnologias para Speaker ID

| Tecnologia | Uso | Motivo |
|-----------|-----|--------|
| **Resemblyzer** | Voice embedding | Lib Python para speaker verification |
| **pgvector** | Busca por similaridade | Extensão PostgreSQL para vetores |
| **SpeechBrain** | Alternativa mais robusta | Framework completo de speech |
| **Whisper embeddings** | Reuso do STT | Aproveitar modelo já carregado |

### Processo de Enrollment

```
1. Pessoa fala 3-5 frases diversas (~30s total)
2. Gera embedding para cada amostra
3. Calcula embedding médio → voice fingerprint
4. Salva no perfil com pgvector
5. Para identificar: compara novo embedding com todos (cosine similarity)
```

---

## 11. Privacidade e Segurança

| Aspecto | Medida |
|---------|--------|
| Consentimento | Enrollment só com permissão explícita |
| Dados de voz | Embeddings armazenados, não áudio bruto |
| Direito ao esquecimento | Comando "apague meu perfil" remove tudo |
| Dados sensíveis | Marcados e excluídos do contexto do LLM |
| Criptografia | Perfis criptografados at-rest |
| Acesso | Só o dono da conta pode ver/editar perfis |
| Crianças | Flag especial, dados mínimos, sem tracking |

---

## 12. Fases de Desenvolvimento

### Fase 1 — Perfil Básico e Nome (3 dias)
- [ ] Modelo de dados (persons, learned_facts)
- [ ] CRUD de perfis de pessoa
- [ ] Identificação por nome ("é o João")
- [ ] System prompt dinâmico por pessoa
- [ ] Personalidade básica (formal/informal)

### Fase 2 — Aprendizagem (4 dias)
- [ ] Learning Engine: extração de fatos da conversa
- [ ] Armazenamento de preferências com confidence
- [ ] Decay de confiança (fatos antigos perdem peso)
- [ ] Comando "esqueça isso"
- [ ] Reforço de fatos mencionados repetidamente

### Fase 3 — Voice ID (5 dias)
- [ ] Integração com Resemblyzer ou SpeechBrain
- [ ] Fluxo de enrollment (gravação de amostras)
- [ ] Speaker identification no pipeline de voz
- [ ] Fallback quando confiança é baixa
- [ ] Atualização contínua do embedding

### Fase 4 — Personalidade Avançada (3 dias)
- [ ] Configuração granular (humor, tom, detalhe)
- [ ] Adaptação automática baseada em feedback
- [ ] Saudações personalizadas
- [ ] Rotinas por pessoa (ex: "João chega às 18h, toca playlist")
- [ ] Relacionamentos entre pessoas (grafo)

### Fase 5 — Polish e Segurança (2 dias)
- [ ] Criptografia de perfis
- [ ] Interface de gerenciamento de perfis (na web)
- [ ] Testes de precisão do Speaker ID
- [ ] Documentação de privacidade
- [ ] Comandos de esquecimento completo

---

## 13. Métricas de Sucesso

| Métrica | Alvo |
|---------|------|
| Precisão de reconhecimento por voz | > 85% |
| Tempo de identificação | < 2s |
| Fatos aprendidos corretamente | > 90% precisão |
| Satisfação com personalidade adaptada | NPS > 8 |
| Falso positivo (confundir pessoas) | < 5% |
| Enrollment rápido | < 60s (3-5 frases) |

---

## 14. Riscos e Mitigações

| Risco | Impacto | Mitigação |
|-------|---------|-----------|
| Vozes similares (irmãos, gêmeos) | Alto | Combinar voz + nome + contexto |
| Ruído ambiente afeta recognition | Médio | VAD + noise filtering antes do embedding |
| Privacidade (armazenar voz) | Alto | Só embeddings, nunca áudio bruto |
| Pessoa não quer ser identificada | Baixo | Modo anônimo, respeitar recusa |
| Drift do embedding ao longo do tempo | Médio | Atualização periódica com amostras recentes |
| Excesso de fatos acumulados | Baixo | Limit + decay + priorização por relevância |
