# PRD - Integração com Alexa

## 1. Resumo Executivo

**Produto:** Integração Athena ↔ Alexa  
**Tipo:** Alexa Skill customizada + Smart Home Skill  
**Versão:** 1.0  
**Data:** Julho 2026  

Integração bidirecional entre a Athena e a Alexa, permitindo que o usuário acesse toda a inteligência da Athena através dos dispositivos Echo, e que a Athena use a Alexa como canal de saída (anúncios, notificações, rotinas).

---

## 2. Problema

- Alexa tem alcance (em todos os cômodos), mas inteligência limitada para conversas complexas
- Athena tem inteligência superior, mas precisa de mais pontos de entrada de voz na casa
- Dispositivos IoT controlados pela Athena não aparecem nativamente na Alexa
- Não há como pedir para a Alexa acionar a inteligência de outra IA customizada
- Notificações proativas da Athena não chegam nos dispositivos Echo

---

## 3. Solução

Uma integração em duas camadas:

1. **Custom Skill** — "Alexa, fala com a Athena" → roteia qualquer conversa para o backend Athena
2. **Smart Home Skill** — Os dispositivos IoT da Athena aparecem nativamente na Alexa ("Alexa, apaga a luz da sala")
3. **Proactive Events** — Athena pode enviar notificações e anúncios para os Echos

---

## 4. Modos de Integração

### 4.1 Custom Skill (Conversação)

```
Usuário: "Alexa, fala com a Athena"
Alexa:   "Ok, conectando com Athena..."
Athena:  "Fala! Em que posso ajudar?"
Usuário: "Qual a temperatura do quarto?"
Athena:  "Está em 24 graus, umidade 62%."
```

- Ativada por invocação: "Alexa, pedir/falar/perguntar à Athena..."
- Uma vez ativa, mantém sessão aberta para múltiplas interações
- Toda a lógica de NLU/resposta é da Athena, Alexa é apenas o canal de voz
- Reconhecimento de pessoa funciona (Alexa envia áudio → Athena identifica)

### 4.2 Smart Home Skill (Dispositivos)

```
Usuário: "Alexa, liga a luz do escritório"
Alexa:   → Smart Home API → Athena backend → MQTT → ESP32
Alexa:   "Pronto, luz do escritório ligada."
```

- Dispositivos IoT da Athena registrados como endpoints na Alexa
- Controle direto sem precisar invocar "fala com a Athena"
- Suporta: ligar/desligar, ajustar brilho, temperatura, trancas
- Discovery automático: novos dispositivos aparecem na Alexa

### 4.3 Proactive Events (Athena → Alexa)

```
Athena detecta: "Porta da frente aberta por 5 minutos"
Athena → Alexa Proactive API → Echo da sala:
"Atenção: a porta da frente está aberta há 5 minutos."
```

- Athena envia alertas/notificações para os Echos
- Anúncios em dispositivos específicos ou em todos
- Timers e lembretes criados pela Athena aparecem na Alexa
- Respostas assíncronas ("Athena, avise-me quando o Pedro chegar")

---

## 5. Arquitetura

```
┌─────────────────────────────────────────────────────────────────┐
│                         AMAZON CLOUD                              │
│                                                                   │
│  ┌─────────────┐    ┌─────────────────┐    ┌────────────────┐  │
│  │ Alexa Voice │    │ Custom Skill    │    │ Smart Home     │  │
│  │ Service     │───→│ (Lambda)        │    │ Skill (Lambda) │  │
│  │             │    │                 │    │                │  │
│  └─────────────┘    └────────┬────────┘    └───────┬────────┘  │
│                              │                      │            │
└──────────────────────────────┼──────────────────────┼────────────┘
                               │                      │
                               ▼                      ▼
┌──────────────────────────────────────────────────────────────────┐
│                      ATHENA BACKEND                                │
│                                                                    │
│  ┌──────────────────┐  ┌───────────────┐  ┌──────────────────┐  │
│  │ Alexa Gateway    │  │ Agent Core    │  │ IoT Manager      │  │
│  │ /api/v1/alexa/   │  │ (LangGraph)   │  │ (MQTT)           │  │
│  │                  │  │               │  │                  │  │
│  │ - /conversation  │→→│ - process msg │  │ - device control │  │
│  │ - /smarthome     │  │ - identify    │  │ - state report   │  │
│  │ - /proactive     │  │ - respond     │  │ - discovery      │  │
│  └──────────────────┘  └───────────────┘  └──────────────────┘  │
│                                                                    │
│  ┌──────────────────────────────────────────────────────────────┐│
│  │ Proactive Notifier                                            ││
│  │ - Monitors events/triggers                                    ││
│  │ - Sends to Alexa Proactive Events API                        ││
│  └──────────────────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────────────────┘
                               │
                               ▼
                     ┌───────────────────┐
                     │  ESP32 / Arduino  │
                     │  Dispositivos IoT │
                     └───────────────────┘
```

---

## 6. Funcionalidades Detalhadas

### 6.1 Custom Skill — Conversação

| Feature | Descrição |
|---------|-----------|
| Invocação | "Alexa, fala com a Athena" / "Alexa, pedir à Athena" |
| Sessão contínua | Múltiplos turnos sem re-invocar |
| Free-form input | Qualquer frase é enviada ao backend |
| Identificação de pessoa | Se possível, identifica quem fala via perfil Alexa |
| Context carry | Contexto mantido durante a sessão |
| Timeout gracioso | Após 8s sem fala, pergunta "Mais alguma coisa?" |
| Encerramento | "Athena, pode ir" / "Obrigado" encerra sessão |
| Fallback | Erros do backend → resposta genérica da Alexa |
| Multi-idioma | PT-BR como primário, EN como secundário |

### 6.2 Smart Home Skill — Dispositivos

| Feature | Descrição |
|---------|-----------|
| Discovery | Registra dispositivos Athena como endpoints Alexa |
| PowerController | Liga/desliga (luzes, tomadas, relés) |
| BrightnessController | Ajusta brilho (dimmer) |
| ThermostatController | Ajusta temperatura (AC, aquecedor) |
| LockController | Tranca/destranca fechaduras |
| TemperatureSensor | Reporta temperatura (sensores) |
| ContactSensor | Reporta aberto/fechado (portas, janelas) |
| MotionSensor | Reporta movimento detectado |
| Cenas | "Alexa, ativa modo cinema" → múltiplos dispositivos |
| Sync automático | Novos dispositivos aparecem na Alexa sem re-discovery |

### 6.3 Proactive Events — Notificações

| Feature | Descrição |
|---------|-----------|
| Alertas de segurança | Porta aberta, movimento detectado, sensor ativado |
| Lembretes | Athena cria lembretes que a Alexa anuncia |
| Respostas assíncronas | "Me avise quando X" → notifica depois |
| Anúncios broadcast | Mensagem em todos os Echos |
| Anúncios direcionados | Mensagem em Echo específico (quarto, cozinha) |
| Timers | Athena programa timers na Alexa |
| Briefing matinal | Athena entrega resumo do dia via Flash Briefing |

---

## 7. Endpoints da API (Athena Backend)

### 7.1 Alexa Gateway

```
POST /api/v1/alexa/conversation
  - Recebe intents da Custom Skill
  - Processa com Agent Core
  - Retorna resposta textual para Alexa falar

POST /api/v1/alexa/smarthome/discovery
  - Retorna lista de dispositivos no formato Alexa
  - Chamado quando usuário pede "Alexa, descubra dispositivos"

POST /api/v1/alexa/smarthome/control
  - Recebe comandos de controle (on/off/set)
  - Executa via MQTT
  - Retorna confirmação

POST /api/v1/alexa/smarthome/state
  - Retorna estado atual de um dispositivo
  - Alexa consulta para manter sync

POST /api/v1/alexa/proactive/send
  - Athena chama para enviar notificação
  - Roteia para Alexa Proactive Events API
```

### 7.2 Payloads

**Custom Skill Request (Lambda → Athena):**
```json
{
  "type": "conversation",
  "user_id": "alexa-user-id",
  "person_name": null,
  "message": "Qual a temperatura do quarto?",
  "session_id": "alexa-session-123",
  "locale": "pt-BR"
}
```

**Custom Skill Response (Athena → Lambda):**
```json
{
  "response_text": "Está em 24 graus, umidade 62%.",
  "should_end_session": false,
  "reprompt": "Posso ajudar com mais alguma coisa?",
  "card": {
    "title": "Temperatura",
    "content": "Quarto: 24°C, 62% umidade"
  }
}
```

**Smart Home Discovery (Athena → Alexa):**
```json
{
  "endpoints": [
    {
      "endpointId": "esp32_001",
      "friendlyName": "Luz do Escritório",
      "description": "Controlado por Athena via MQTT",
      "displayCategories": ["LIGHT"],
      "capabilities": [
        {
          "type": "AlexaInterface",
          "interface": "Alexa.PowerController",
          "version": "3",
          "properties": {
            "supported": [{"name": "powerState"}],
            "retrievable": true
          }
        }
      ]
    }
  ]
}
```

**Proactive Notification (Athena → Alexa API):**
```json
{
  "event": {
    "header": {
      "namespace": "Alexa.DoorbellEventSource",
      "name": "DoorbellPress"
    },
    "endpoint": {
      "endpointId": "doorbell_001"
    },
    "payload": {
      "message": "Alguém tocou a campainha"
    }
  }
}
```

---

## 8. Lambda Functions

### 8.1 Custom Skill Lambda

```javascript
// Recebe qualquer frase do usuário via Alexa
// Envia para o backend Athena
// Retorna resposta para Alexa falar

exports.handler = async (event) => {
  // 1. Extrai mensagem do intent
  // 2. POST para /api/v1/alexa/conversation
  // 3. Formata resposta no padrão Alexa
  // 4. Retorna com reprompt (manter sessão aberta)
};
```

### 8.2 Smart Home Lambda

```javascript
// Recebe directives da Alexa (TurnOn, TurnOff, etc.)
// Traduz para comandos Athena
// Retorna confirmação

exports.handler = async (event) => {
  // 1. Identifica directive (Discovery, PowerControl, etc.)
  // 2. Mapeia para endpoint Athena correspondente
  // 3. Executa e retorna resposta formatada
};
```

---

## 9. Configuração AWS

### 9.1 Recursos Necessários

| Recurso | Uso |
|---------|-----|
| AWS Lambda (x2) | Custom Skill + Smart Home Skill |
| API Gateway | Expor backend Athena para Lambda (se não público) |
| DynamoDB | Cache de tokens e estado de sessão Alexa |
| CloudWatch | Logs e monitoramento |
| IAM Roles | Permissões para Lambda acessar APIs |
| Secrets Manager | API keys e tokens |

### 9.2 Alexa Developer Console

| Configuração | Valor |
|-------------|-------|
| Skill Name | Athena |
| Invocation Name | "athena" |
| Locale | pt-BR |
| Endpoint | Lambda ARN |
| Account Linking | OAuth2 (para vincular conta Athena) |
| Interfaces | Custom + Smart Home |

### 9.3 Account Linking

```
1. Usuário habilita skill no app Alexa
2. Alexa redireciona para página de login Athena (OAuth2)
3. Usuário faz login na conta Athena
4. Token de acesso retornado à Alexa
5. Toda request da Alexa inclui o access token
6. Backend Athena valida e identifica a conta
```

---

## 10. Fluxos Completos

### 10.1 Conversa via Alexa

```
1. "Alexa, fala com a Athena"
2. Alexa: LaunchRequest → Lambda Custom Skill
3. Lambda: POST /alexa/conversation {type: "launch"}
4. Athena: "Fala! Em que posso ajudar?"
5. Lambda retorna: {speak: "Fala! Em que posso ajudar?", shouldEndSession: false}
6. Alexa fala a resposta
7. Usuário: "Liga a luz da sala"
8. Alexa: IntentRequest → Lambda
9. Lambda: POST /alexa/conversation {message: "Liga a luz da sala"}
10. Athena: process_message → iot_command → MQTT publish
11. Athena: "Pronto, luz da sala ligada!"
12. Lambda retorna resposta
13. Alexa fala confirmação
```

### 10.2 Controle Direto (Smart Home)

```
1. "Alexa, apaga a luz do escritório"
2. Alexa: TurnOff directive → Lambda Smart Home
3. Lambda: POST /alexa/smarthome/control
   {device_id: "esp32_001", action: "turn_off"}
4. Athena: MQTT publish → ESP32 executa
5. Lambda retorna: {powerState: "OFF"}
6. Alexa: "Ok" (confirmação padrão)
```

### 10.3 Notificação Proativa

```
1. Sensor de porta publica no MQTT: "porta_frente: open"
2. IoT Manager detecta: porta aberta > 5 min
3. Proactive Notifier: POST Alexa Events API
4. Echo da sala anuncia: "Atenção: porta da frente aberta há 5 minutos"
```

---

## 11. Requisitos Não-Funcionais

| Requisito | Meta |
|-----------|------|
| Latência Custom Skill (Athena response) | < 3s (limite Alexa: 8s) |
| Latência Smart Home | < 2s |
| Disponibilidade | 99.9% (requisito Amazon) |
| Cold start Lambda | < 500ms |
| Timeout handling | Resposta padrão se > 7s |
| Concorrência | 100+ requests simultâneas |
| Certificação | Passar review da Amazon para publicação |

---

## 12. Fases de Desenvolvimento

### Fase 1 — Custom Skill Básica (4 dias)
- [ ] Setup Alexa Developer Console (skill PT-BR)
- [ ] Lambda Custom Skill (Node.js)
- [ ] Endpoint /api/v1/alexa/conversation no backend
- [ ] Invocação: "Alexa, fala com a Athena"
- [ ] Sessão multi-turno funcionando
- [ ] Account linking (OAuth2)

### Fase 2 — Smart Home Skill (5 dias)
- [ ] Lambda Smart Home (Node.js)
- [ ] Discovery de dispositivos (formatar para Alexa)
- [ ] PowerController (on/off)
- [ ] BrightnessController (dimmer)
- [ ] TemperatureSensor (reportar)
- [ ] Estado reportável (stateReport)
- [ ] Teste com dispositivo real

### Fase 3 — Proactive Events (3 dias)
- [ ] Configurar Proactive Events API
- [ ] Módulo ProactiveNotifier no backend
- [ ] Alertas de segurança (sensores)
- [ ] Anúncios direcionados por cômodo
- [ ] Teste end-to-end com Echo

### Fase 4 — Avançado (4 dias)
- [ ] Cenas ("Alexa, ativa modo cinema")
- [ ] Flash Briefing (resumo matinal via Athena)
- [ ] Identificação de pessoa (perfil Alexa → perfil Athena)
- [ ] Rotinas coordenadas (Alexa + Athena)
- [ ] Testes de certificação Amazon
- [ ] Submit para review

---

## 13. Métricas de Sucesso

| Métrica | Alvo |
|---------|------|
| Tempo de resposta Custom Skill | < 3s |
| Taxa de sucesso Smart Home | > 98% |
| Discovery encontra todos os devices | 100% |
| Notificações entregues | > 99% |
| Certificação Amazon aprovada | 1ª tentativa |
| Sessão média Custom Skill | > 3 turnos |

---

## 14. Riscos e Mitigações

| Risco | Impacto | Mitigação |
|-------|---------|-----------|
| Timeout de 8s da Alexa | Alto | Resposta streaming, otimizar backend |
| Rejeição na certificação | Médio | Seguir checklist Amazon, testar edge cases |
| Account linking complexo | Médio | OAuth2 padrão, documentação clara |
| Cold start do Lambda | Baixo | Provisioned concurrency, keep-warm |
| Alexa não entende PT-BR bem | Médio | Usar slot types amplos, fallback intent |
| Custo AWS em escala | Baixo | Free tier cobre uso doméstico |
| Mudanças na API da Alexa | Médio | Abstração de interface, versionamento |

---

## 15. Dependências

- Backend Athena rodando e acessível externamente (ngrok para dev, domínio para prod)
- Conta AWS com acesso a Lambda, DynamoDB, CloudWatch
- Conta Alexa Developer
- Dispositivo Echo para testes (ou simulador)
- Dispositivo IoT (ESP32) registrado na Athena
- OAuth2 implementado no backend Athena
- HTTPS obrigatório (requisito Amazon)
