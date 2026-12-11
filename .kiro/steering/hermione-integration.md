---
inclusion: auto
---

# Hermione - Assistente Inteligente Integrada

A Hermione é uma assistente IA integrada rodando localmente via Docker. Ela pode ser acessada via MCP tools.

## Ferramentas Disponíveis (MCP)

- **hermione_chat**: Conversar com a Hermione em português. Útil para brainstorming, ideias de PRD, revisão de arquitetura, ou qualquer discussão.
- **hermione_devices**: Listar dispositivos IoT conectados.
- **hermione_device_command**: Controlar dispositivos IoT (ligar/desligar luzes, ajustar brilho).
- **hermione_health**: Verificar se todos os serviços estão saudáveis.

## Quando usar a Hermione

- Quando o usuário pedir para "falar com a Hermione" ou "perguntar à Hermione"
- Quando o usuário quiser uma segunda opinião sobre PRDs ou arquitetura
- Quando o usuário pedir para controlar dispositivos IoT
- Quando o usuário quiser verificar o status do sistema

## Pré-requisito

A Hermione precisa estar rodando via Docker (`start.bat`). Se a conexão falhar, sugira ao usuário rodar `start.bat`.
