# Bugfix Requirements Document

## Introduction

O endpoint Alexa (`/api/v1/alexa/conversation`) utiliza um "fast path" que ignora o pipeline completo do LangGraph. Isso causa dois problemas graves: (1) nenhum histórico de conversa é mantido entre turnos — cada mensagem é tratada como isolada — e (2) a personalidade dual-mode (Nerd/Cientista) é degradada porque o modo é sempre fixo em "nerd", sem detecção de modo, sem identificação de pessoa, sem carregamento de fatos aprendidos, e com limites de tokens tão restritivos que a personalidade não se manifesta adequadamente. Usuários reportam conversas "estranhas" e desconectadas, sem senso de que Hermione tem personalidade.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN a user sends multiple messages in the same Alexa session THEN the system processes each message independently with no conversation history, resulting in disconnected and contextless responses

1.2 WHEN a user asks a follow-up question referencing a previous turn (e.g., "e sobre isso?", "me conta mais") THEN the system has no context of what "isso" refers to, producing irrelevant or confused responses

1.3 WHEN a user discusses a topic that should trigger Cientista mode (e.g., "me explica como funciona a inflação") THEN the system always uses Nerd mode because mode detection is skipped entirely

1.4 WHEN a recognized person (with a known Alexa voice profile) interacts via Alexa THEN the system does not identify the person, does not load their learned facts, and does not apply per-person personality configuration

1.5 WHEN the system generates a response via Alexa THEN max_tokens=150 combined with the rule "Respostas CURTAS (máximo 3 frases)" truncates personality expression, making Hermione sound generic rather than having her distinctive voice

1.6 WHEN the Alexa session ends THEN no messages from the session are stored in Redis or PostgreSQL, losing the entire interaction for future reference

### Expected Behavior (Correct)

2.1 WHEN a user sends multiple messages in the same Alexa session THEN the system SHALL load recent conversation history from Redis (keyed by session_id) and include it as context in the LLM call, maintaining conversational continuity within the session

2.2 WHEN a user asks a follow-up question referencing a previous turn THEN the system SHALL have access to the preceding messages in context and produce a coherent, contextually-aware response

2.3 WHEN a user discusses a topic that should trigger Cientista or Mixed mode THEN the system SHALL detect the appropriate personality mode (using keyword heuristics or a lightweight LLM classification) and apply the correct mode prompt (PERSONALITY_SCIENTIST or PERSONALITY_MIXED)

2.4 WHEN a recognized person interacts via Alexa (person_name/personId is available) THEN the system SHALL attempt to identify the person, load their learned facts, and build a dynamic prompt via `build_dynamic_prompt()` with person-specific configuration

2.5 WHEN the system generates a response via Alexa THEN max_tokens SHALL be increased to at least 250 to allow adequate personality expression while remaining concise enough for voice output, and the "máximo 3 frases" constraint SHALL be relaxed to "máximo 4-5 frases" to give the personality room to breathe

2.6 WHEN the Alexa interaction produces a user message and assistant response THEN the system SHALL store both in Redis (keyed by user_id + session_id) with the same TTL and message limit used by the full pipeline, and persist them to PostgreSQL for long-term history

### Unchanged Behavior (Regression Prevention)

3.1 WHEN the Alexa endpoint receives a LaunchRequest THEN the system SHALL CONTINUE TO return a greeting response with should_end_session=false without processing through the LLM

3.2 WHEN the Alexa endpoint receives a SessionEndedRequest THEN the system SHALL CONTINUE TO return a farewell response with should_end_session=true

3.3 WHEN the Alexa endpoint experiences an LLM timeout (>6.5s) THEN the system SHALL CONTINUE TO return a graceful timeout message instead of crashing

3.4 WHEN the Alexa endpoint encounters any exception during processing THEN the system SHALL CONTINUE TO return a generic error response without exposing internal details

3.5 WHEN the total response time approaches the 8-second Alexa limit THEN the system SHALL CONTINUE TO prioritize returning a response within the timeout, even if it means falling back to a simpler processing path

3.6 WHEN the system is in mock mode THEN the Alexa endpoint SHALL CONTINUE TO use mock_process_message for testing without making real LLM calls

3.7 WHEN the Smart Home endpoints (/smarthome/discovery, /smarthome/control, /smarthome/state) are called THEN they SHALL CONTINUE TO function identically as they are unrelated to the conversation fast path

3.8 WHEN the full pipeline (non-Alexa conversation API) processes messages THEN it SHALL CONTINUE TO function identically with no changes to the LangGraph graph, Redis storage, or personality system
