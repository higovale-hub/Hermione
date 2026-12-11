# Hermione - Agente Inteligente de Conversação

## Visão Geral

Hermione é um agente inteligente de conversação com voz feminina, capaz de controlar dispositivos de casa inteligente, comunicar-se com outras IAs, integrar-se com a Alexa e operar através de um aplicativo próprio.

## Arquitetura

```
[App Mobile (Flutter)] ←→ [FastAPI Backend + LangGraph]
                                ↕              ↕
                          [Alexa Skill]   [MQTT Broker]
                                ↕              ↕
                          [AWS Lambda]    [ESP32/Arduino]
                                ↕
                          [Outras IAs via API/MCP]
```

## Stack Tecnológica

| Camada | Tecnologia |
|--------|-----------|
| Backend | Python 3.12 + FastAPI |
| Orquestração IA | LangGraph |
| LLM | Ollama (LLaMA 3.1 8B local) / OpenAI (`gpt-4o-mini`) / Mock |
| TTS (Voz) | OpenAI TTS (`tts-1`, vozes adaptadas ao modo) |
| STT (Reconhecimento) | OpenAI Whisper (`whisper-1`, PT-BR) |
| App Mobile | Flutter 3.x + Riverpod + Dio |
| Interface Web Local | HTML5 + TailwindCSS + Vanilla JS (servida pelo FastAPI) |
| IoT | MQTT (Mosquitto) + ESP32 (PlatformIO) |
| Alexa | ASK SDK v2 + Smart Home API v3 (AWS Lambda) |
| Banco de Dados | PostgreSQL 16 + Redis 7 |
| Integração IDE | MCP Server (`backend/mcp_server.py`) + Kiro Spec Generator |
| Deploy | Docker Compose + Caddy HTTPS + AWS EC2 / SSM Parameter Store |

## Estrutura do Projeto

```
Hermione/
├── backend/          # API principal (FastAPI + LangGraph)
├── app/              # Aplicativo mobile (Flutter)
├── web/              # Dashboard web (Next.js)
├── alexa-skill/      # Skill da Alexa (Node.js + ASK)
├── iot/              # Firmware e configs IoT (Arduino/ESP32)
├── docs/             # Documentação do projeto
├── infra/            # Infraestrutura (Docker, CI/CD)
└── shared/           # Schemas, contratos e tipos compartilhados
```

## Como Começar

Consulte a documentação em `docs/` para guias de setup de cada componente.

## Licença

Proprietary - Todos os direitos reservados.
