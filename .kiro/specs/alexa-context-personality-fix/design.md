# Alexa Context & Personality Fix — Bugfix Design

## Overview

O endpoint Alexa (`/api/v1/alexa/conversation`) usa um "fast path" que processa cada mensagem isoladamente: sem histórico de conversa, sem detecção de modo de personalidade, sem identificação de pessoa, sem armazenamento de contexto, e com limites de tokens que impedem a expressão adequada da personalidade. Este design formaliza a correção para adicionar contexto conversacional, detecção de modo, identificação de pessoa e armazenamento — mantendo-se dentro do limite de 8 segundos da Alexa.

A estratégia geral é enriquecer o fast path com chamadas paralelas e heurísticas leves, evitando o pipeline completo do LangGraph (que requer 3-4 chamadas LLM sequenciais e excede o timeout).

## Glossary

- **Bug_Condition (C)**: A condição que desencadeia o bug — quando uma IntentRequest é processada pelo endpoint Alexa, resultando em resposta sem contexto, modo fixo, sem identificação de pessoa, sem armazenamento
- **Property (P)**: O comportamento desejado — respostas com contexto conversacional, modo de personalidade adequado, personalização por pessoa, e armazenamento de mensagens
- **Preservation**: Comportamentos existentes que devem permanecer inalterados — LaunchRequest, SessionEndedRequest, timeout handling, error handling, mock mode, Smart Home endpoints, pipeline completo
- **`alexa_conversation()`**: A função no endpoint `/api/v1/alexa/conversation` que processa IntentRequests via fast path
- **`_detect_personality_mode()`**: Função em `agent.py` que classifica modo via LLM (gpt-4o-mini, temperature=0, max_tokens=10)
- **`build_dynamic_prompt()`**: Função em `personality.py` que constrói prompt personalizado com dados da pessoa e fatos
- **`_store_messages_in_redis()`**: Função em `context.py` que armazena mensagens em Redis hash com TTL de 1h
- **Session Key**: Formato `session:{user_id}:{session_id}` no Redis

## Bug Details

### Bug Condition

O bug se manifesta quando um IntentRequest é recebido pelo endpoint Alexa com uma mensagem de texto. O fast path atual faz uma única chamada LLM com modo fixo "nerd", sem histórico, sem identificação de pessoa, e com max_tokens=150 que restringe a expressão da personalidade.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type AlexaConversationRequest
  OUTPUT: boolean
  
  RETURN input.type == "IntentRequest"
         AND input.message IS NOT empty
         AND NOT is_mock_mode_active()
END FUNCTION
```

### Examples

- **Sem histórico**: Usuário diz "me conta mais sobre isso" → Hermione responde "Sobre o quê? Não sei do que você está falando" porque não tem contexto do turno anterior
- **Modo fixo**: Usuário pergunta "me explica como funciona a inflação" → Hermione responde em tom casual/nerd em vez de alternar para modo Cientista com tom preciso e factual
- **Sem personalização**: Usuário reconhecido (com voice profile) interage → Hermione não usa o nome da pessoa, não referencia fatos aprendidos, não aplica configuração de personalidade per-person
- **Personalidade truncada**: Com max_tokens=150 e "máximo 3 frases", Hermione soa genérica, sem espaço para sua voz distintiva (ironia, referências, posicionamento)
- **Sem persistência**: Após uma sessão Alexa com 5 turnos de conversa, nenhuma mensagem é salva — interação perdida completamente

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- LaunchRequest retorna saudação sem processamento LLM (com/sem person_name)
- SessionEndedRequest retorna despedida com should_end_session=true
- Timeout (>6.5s) retorna mensagem graceful sem crash
- Exceções retornam erro genérico sem expor detalhes internos
- Mock mode usa `mock_process_message` sem chamadas LLM reais
- Smart Home endpoints (/smarthome/*) funcionam identicamente
- Pipeline completo (LangGraph) para APIs não-Alexa permanece inalterado
- Emoji removal regex continua aplicado na resposta final

**Scope:**
Todas as requisições que NÃO são IntentRequests com mensagem não-vazia devem ser completamente não-afetadas pela correção. Isso inclui:
- LaunchRequest e SessionEndedRequest
- IntentRequest sem mensagem (retorna "não entendi")
- Requisições em mock mode
- Todos os endpoints Smart Home
- O endpoint `/api/v1/conversation` (pipeline completo)

## Hypothesized Root Cause

Based on the bug description, the most likely root cause is a **design simplification prematura**:

1. **Fast Path Over-Simplified**: O fast path foi criado intencionalmente como uma única chamada LLM para garantir resposta dentro de 8s, mas sacrificou funcionalidade essencial no processo. O pipeline completo (identify → classify → route → handle → store) requer 3-4 chamadas LLM sequenciais (~2-3s cada) totalizando 8-12s, excedendo o limite da Alexa.

2. **Ausência de Carregamento de Contexto Redis**: A função `_load_recent_context()` já existe em `agent.py` e funciona corretamente no pipeline completo, mas nunca é invocada no fast path do Alexa. A sessão Redis não é nem lida nem escrita.

3. **Detecção de Modo Omitida**: `_detect_personality_mode()` existe e funciona (1 chamada LLM, ~500ms), mas foi omitida do fast path por preocupação com timeout. Porém, ela pode ser executada em paralelo com o carregamento de contexto Redis.

4. **Identificação de Pessoa Não Implementada**: O request Alexa pode conter `person_name` e `personId` (via voice profiles), mas o endpoint não os utiliza para buscar a Person no banco e carregar fatos.

5. **Limites de Tokens Excessivamente Restritivos**: max_tokens=150 com "máximo 3 frases" foi conservador demais. Com gpt-4o-mini's tokenização, 250 tokens permitem 4-5 frases com personalidade adequada sem exceder tempo de geração.

## Correctness Properties

Property 1: Bug Condition - Alexa Fast Path Com Contexto e Personalidade

_For any_ IntentRequest com mensagem não-vazia processada pelo endpoint Alexa (onde isBugCondition retorna true), a função corrigida SHALL (a) carregar histórico de conversa da sessão Redis e incluí-lo como contexto na chamada LLM, (b) detectar o modo de personalidade apropriado (nerd/scientist/mixed), (c) tentar identificar a pessoa se person_name/personId estiver disponível e construir prompt dinâmico, (d) usar max_tokens=250 com limite de "4-5 frases", e (e) armazenar a mensagem do usuário e resposta no Redis e PostgreSQL após gerar a resposta.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**

Property 2: Preservation - Comportamentos Não-IntentRequest Inalterados

_For any_ requisição ao endpoint Alexa que NÃO seja um IntentRequest com mensagem não-vazia (LaunchRequest, SessionEndedRequest, IntentRequest sem mensagem, mock mode, timeout, erros), a função corrigida SHALL produzir exatamente o mesmo comportamento que a função original, preservando saudações, despedidas, tratamento de erros, mock mode, e todos os endpoints Smart Home.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `backend/app/api/alexa.py`

**Function**: `alexa_conversation()` — bloco IntentRequest

**Specific Changes**:

1. **Carregar Contexto Redis**: Antes da chamada LLM, carregar histórico da sessão usando `_load_recent_context()` (ou uma versão adaptada com session_id do Alexa). Redis key: `session:alexa-lambda:{session_id}` (ou `session:{person_id}:{session_id}` se pessoa identificada).

2. **Detecção de Modo via Heurística + Fallback LLM**: Implementar detecção de modo em duas camadas:
   - Camada 1 (0ms): Heurística por keywords (reutilizar `detect_mode_by_keywords` do mock_llm ou criar versão leve baseada em MODE_SELECTOR_PROMPT keywords)
   - Camada 2 (fallback, ~500ms): Se a heurística retornar baixa confiança, usar `_detect_personality_mode()` com timeout curto (~1s)
   - Executar em paralelo com carregamento Redis para não adicionar latência

3. **Identificação de Pessoa**: Se `request.person_name` ou `request.person_id` estiver presente:
   - Buscar Person no banco por nome (query leve, ~50ms)
   - Se encontrada: carregar fatos com `LearnedFact` query e chamar `build_dynamic_prompt(person, facts, mode)`
   - Se não encontrada: usar `build_default_prompt_with_mode(mode)`
   - Timeout de 1.5s para toda a operação de identificação (fallback para prompt padrão)

4. **Construção de Prompt com Modo e Contexto**: Substituir o system prompt hardcoded por:
   - Se pessoa identificada: `build_dynamic_prompt(person, facts, mode)` + regras Alexa
   - Se não identificada: `build_default_prompt_with_mode(mode)` + regras Alexa
   - Incluir mensagens do histórico Redis como mensagens anteriores na conversa

5. **Aumentar max_tokens e Relaxar Limite de Frases**: 
   - max_tokens: 150 → 250
   - Regra: "máximo 3 frases" → "máximo 4-5 frases"
   - Manter instrução de concisão para voz

6. **Armazenar Contexto Após Resposta**: Após gerar resposta com sucesso:
   - Armazenar user_message + assistant_message no Redis (fire-and-forget, sem bloquear resposta)
   - Persistir no PostgreSQL (fire-and-forget via asyncio.create_task)
   - Usar mesma lógica de `_store_messages_in_redis()` com MAX_SESSION_MESSAGES=10 e TTL=3600

7. **Ajustar Timeout**: Com operações paralelas, manter AGENT_TIMEOUT_SECONDS=6.5s para a chamada LLM principal. Operações de pré-carregamento (Redis + modo + pessoa) devem ter timeout individual de ~2s com fallback graceful.

**File**: `backend/app/api/alexa.py` (ou novo helper)

**Função auxiliar**: Criar `_alexa_prepare_context()` que executa em paralelo:
- Carregamento Redis
- Detecção de modo (heurística)
- Lookup de pessoa (se disponível)

Retorna: `(history_messages, mode, system_prompt)`

## Testing Strategy

### Validation Approach

A estratégia de testes segue duas fases: primeiro, surfar counterexamples que demonstram o bug no código não-corrigido, depois verificar que a correção funciona e preserva comportamento existente.

### Exploratory Bug Condition Checking

**Goal**: Surfar counterexamples que demonstram o bug ANTES de implementar a correção. Confirmar ou refutar a análise de root cause.

**Test Plan**: Escrever testes que enviam múltiplas IntentRequests simulando uma sessão Alexa e verificam que (a) não há continuidade contextual, (b) modo é sempre nerd, (c) pessoa não é identificada. Rodar no código não-corrigido para confirmar as falhas.

**Test Cases**:
1. **Continuidade Contextual**: Enviar "me fala sobre Python" seguido de "me conta mais sobre isso" → verificar que segunda resposta NÃO referencia Python (demonstra ausência de contexto)
2. **Modo Fixo Nerd**: Enviar "me explica como funciona a inflação" → verificar que resposta usa tom casual/nerd em vez de científico (demonstra ausência de detecção de modo)
3. **Sem Identificação de Pessoa**: Enviar request com person_name="Hugo" → verificar que resposta NÃO usa nome nem fatos personalizados (demonstra ausência de identificação)
4. **Sem Persistência**: Enviar mensagem e verificar que Redis session key NÃO é criada/atualizada (demonstra ausência de storage)

**Expected Counterexamples**:
- Segunda mensagem não referencia contexto da primeira
- Modo é sempre "nerd" independente do conteúdo
- Nome da pessoa nunca é usado na resposta
- Redis não contém session data após interação

### Fix Checking

**Goal**: Verificar que para todas as IntentRequests com mensagem onde o bug condition holds, a função corrigida produz comportamento esperado.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := alexa_conversation_fixed(input)
  ASSERT result.has_contextual_continuity OR input.is_first_message
  ASSERT result.mode_matches_content(input.message)
  ASSERT result.uses_person_data IF input.person_name IS SET AND person_exists
  ASSERT redis_session_updated_after(result)
  ASSERT result.response_text.token_count <= 250
END FOR
```

### Preservation Checking

**Goal**: Verificar que para todas as requisições onde o bug condition does NOT hold, a função corrigida produz o mesmo resultado que a original.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT alexa_conversation_original(input) == alexa_conversation_fixed(input)
END FOR
```

**Testing Approach**: Property-based testing é recomendado para preservation checking porque:
- Gera muitos test cases automaticamente cobrindo LaunchRequest, SessionEndedRequest, IntentRequest sem mensagem, mock mode
- Captura edge cases que testes unitários manuais podem perder
- Fornece garantias fortes de que comportamento existente não foi alterado

**Test Plan**: Observar comportamento no código não-corrigido primeiro para LaunchRequests, SessionEndedRequests, timeout scenarios, e mock mode. Depois escrever property-based tests capturando esse comportamento.

**Test Cases**:
1. **LaunchRequest Preservation**: Verificar que greeting com/sem person_name continua idêntico após fix
2. **SessionEndedRequest Preservation**: Verificar que farewell response continua idêntico
3. **Timeout Preservation**: Verificar que timeout >6.5s continua retornando mensagem graceful
4. **Mock Mode Preservation**: Verificar que mock mode usa mock_process_message sem LLM
5. **Error Handling Preservation**: Verificar que exceções retornam erro genérico
6. **Empty Message Preservation**: Verificar que IntentRequest sem mensagem retorna "não entendi"

### Unit Tests

- Test keyword-based mode detection accuracy contra exemplos conhecidos
- Test `_alexa_prepare_context()` com Redis vazio, Redis com dados, timeout Redis
- Test construção de prompt com/sem pessoa identificada e com/sem fatos
- Test armazenamento Redis fire-and-forget não bloqueia resposta
- Test max_tokens=250 e regra "4-5 frases" no system prompt
- Test emoji removal continua funcionando com respostas mais longas

### Property-Based Tests

- Gerar mensagens aleatórias e verificar que modo detectado por heurística corresponde ao esperado (nerd para casual, scientist para técnico)
- Gerar sessões com N mensagens e verificar que Redis sempre mantém ≤10 mensagens mais recentes
- Gerar combinações de request types (Launch, SessionEnded, Intent) e verificar que apenas IntentRequest com mensagem ativa o novo path
- Gerar person_names aleatórios e verificar que lookup falha gracefully para nomes não-cadastrados

### Integration Tests

- Test fluxo completo: 3 mensagens sequenciais na mesma sessão → verificar continuidade contextual
- Test alternância de modo: mensagem casual → mensagem técnica → verificar mudança de tom
- Test com pessoa identificada: enviar com person_name de pessoa cadastrada → verificar personalização
- Test timeout parcial: simular Redis lento → verificar fallback para prompt padrão sem crash
- Test concorrência: múltiplas sessões simultâneas → verificar isolamento de sessão
