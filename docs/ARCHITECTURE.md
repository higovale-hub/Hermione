# Arquitetura do Sistema - Athena

## 1. Visão Geral

O sistema Athena segue uma arquitetura de microserviços orientada a eventos, com um backend central orquestrando todos os componentes.

## 2. Componentes Principais

### 2.1 Voice Engine
Responsável pelo processamento de voz (entrada e saída).

**Fluxo:**
```
Áudio do usuário → Whisper (STT) → Texto → Agent Core → Texto → ElevenLabs (TTS) → Áudio
```

**Responsabilidades:**
- Captura e streaming de áudio
- Conversão speech-to-text (Whisper)
- Conversão text-to-speech (ElevenLabs)
- Detecção de wake word (Porcupine)
- VAD (Voice Activity Detection)

### 2.2 Agent Core (LangGraph)
O cérebro do sistema. Gerencia conversação, intenções e ações.

**Responsabilidades:**
- Processamento de linguagem natural
- Gerenciamento de contexto e memória
- Roteamento de intenções (IoT, conversa, busca, etc.)
- Execução de tools (ações no mundo real)
- Gerenciamento de personalidade

**Graph de decisão:**
```
Input → Classify Intent → Route
                            ├── IoT Command → MQTT Publish
                            ├── Conversation → LLM Response
                            ├── Search → External API
                            ├── Multi-IA → Route to specialized IA
                            └── Automation → Trigger Routine
```

### 2.3 IoT Manager
Gerencia comunicação com dispositivos físicos.

**Responsabilidades:**
- Publish/Subscribe MQTT
- Registry de dispositivos
- Estado dos dispositivos (shadow)
- Execução de comandos
- Health check de dispositivos

### 2.4 Multi-IA Router
Roteia tarefas para IAs especializadas.

**Responsabilidades:**
- Seleção de IA baseada na tarefa
- Fallback entre provedores
- Rate limiting e cost tracking
- Protocolo MCP para interoperabilidade

## 3. Fluxo de Dados

### 3.1 Comando de Voz (App)
```
1. Usuário fala no app
2. Áudio enviado via WebSocket ao backend
3. Voice Engine converte para texto (Whisper)
4. Agent Core processa intenção
5. Se IoT: publica comando MQTT
6. Agent Core gera resposta textual
7. Voice Engine converte para áudio (ElevenLabs)
8. Áudio retornado via WebSocket ao app
```

### 3.2 Comando via Alexa
```
1. Usuário fala com Alexa
2. Alexa Skill envia intent para AWS Lambda
3. Lambda chama API do backend
4. Agent Core processa e executa
5. Resposta retornada à Alexa como texto
6. Alexa fala a resposta
```

### 3.3 Automação IoT
```
1. Sensor ESP32 publica dados no MQTT
2. IoT Manager recebe e avalia regras
3. Se regra ativa: executa ação (publica comando)
4. Notifica usuário se configurado
```

## 4. Modelo de Dados

### Principais Entidades
- **User** - Usuários do sistema
- **Conversation** - Sessões de conversa
- **Message** - Mensagens individuais
- **Device** - Dispositivos IoT registrados
- **Routine** - Automações configuradas
- **AIProvider** - Provedores de IA configurados

## 5. Segurança

- **Autenticação:** JWT com refresh tokens
- **Comunicação:** TLS 1.3 em todas as conexões
- **MQTT:** Autenticação com certificados
- **IoT:** Firmware signing, OTA seguro
- **Dados:** Criptografia at-rest (AES-256)
- **API:** Rate limiting, CORS configurado

## 6. Escalabilidade

- Backend stateless (horizontal scaling)
- Redis para cache e sessão distribuída
- MQTT broker em cluster (para produção)
- CDN para assets do app/web
- Database read replicas para consultas pesadas
