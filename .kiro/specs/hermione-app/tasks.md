# Implementation Plan: Hermione App

## Overview

Implementação completa do aplicativo mobile Flutter Hermione com chat em tempo real (texto e voz), controle de dispositivos IoT, gerenciamento de rotinas de automação, histórico de conversas e notificações push. O app utiliza Riverpod para state management, Dio para HTTP, WebSocket para comunicação em tempo real, e Material 3 com tema escuro.

## Tasks

- [x] 1. Modelos de dados e validadores
  - [x] 1.1 Criar/estender modelos de dados core
    - Estender `ChatMessage` em `app/lib/models/chat_message.dart` com campos `personalityMode` e `status` (enum MessageStatus: sent, pending, failed)
    - Estender `Device` em `app/lib/models/device.dart` com campo `sensorValue` e `lastSeen`
    - Estender `Conversation` em `app/lib/models/conversation.dart` com `lastMessagePreview` e `lastPersonalityMode`
    - Criar `app/lib/models/routine.dart` com classes Routine, RoutineTrigger, RoutineAction, DeviceCondition, TriggerType
    - Criar `app/lib/models/notification_preferences.dart` com enum NotificationCategory e classe NotificationPreferences
    - Implementar factories `fromJson` e métodos `toJson` em todos os modelos
    - _Requirements: 2.9, 5.3, 6.1, 7.6, 8.1_

  - [x] 1.2 Implementar CredentialValidator
    - Criar `app/lib/validators/credential_validator.dart` com classe ValidationResult
    - Implementar `validateEmail`: regex RFC 5322 simplificado, max 254 chars
    - Implementar `validatePassword`: min 8 chars, ao menos 1 letra e 1 número
    - Retornar mensagens de erro específicas por regra violada
    - _Requirements: 1.1, 1.8_

  - [x] 1.3 Write property test for credential validation
    - **Property 1: Validação de credenciais**
    - Gerar 100+ emails e senhas aleatórios e verificar que validação aceita se e somente se segue as regras definidas
    - Criar `app/test/validators/credential_validator_test.dart`
    - **Validates: Requirements 1.1, 1.8**

  - [x] 1.4 Implementar RoutineValidator
    - Criar `app/lib/validators/routine_validator.dart`
    - Validar: nome não vazio e max 64 chars, ao menos 1 ação, max 20 ações, trigger definido, formato HH:MM para trigger temporal
    - _Requirements: 6.2, 6.7_

  - [x] 1.5 Write property test for routine validation
    - **Property 12: Validação de rotina**
    - Gerar rotinas com dados aleatórios e verificar que validação rejeita corretamente para cada caso inválido
    - Criar `app/test/validators/routine_validator_test.dart`
    - **Validates: Requirements 6.2, 6.7**

- [x] 2. Autenticação e segurança
  - [x] 2.1 Implementar AuthService completo
    - Atualizar `app/lib/services/auth_service.dart` com métodos register, login, logout
    - Implementar AuthException com statusCode e mensagens descritivas
    - Armazenar JWT em flutter_secure_storage após login/registro bem-sucedido
    - Implementar timeout de 15 segundos para requisições de auth
    - _Requirements: 1.1, 1.2, 1.6, 1.7_

  - [x] 2.2 Implementar AuthInterceptor Dio
    - Criar `app/lib/interceptors/auth_interceptor.dart`
    - Adicionar header `Authorization: Bearer {token}` em todas as requisições autenticadas
    - Interceptar respostas 401: remover JWT, cancelar requisições pendentes, redirecionar para login
    - _Requirements: 10.2, 10.4_

  - [x] 2.3 Write property test for JWT Bearer header
    - **Property 20: JWT Bearer em requisições autenticadas**
    - Verificar que para qualquer requisição a endpoint protegido, header Authorization contém Bearer {token}
    - Criar `app/test/interceptors/auth_interceptor_test.dart`
    - **Validates: Requirements 10.2**

  - [x] 2.4 Write property test for 401 session invalidation
    - **Property 21: 401 invalida sessão**
    - Verificar que qualquer resposta 401 remove JWT, cancela pendentes e define isAuthenticated = false
    - **Validates: Requirements 10.4**

  - [x] 2.5 Implementar AuthProvider (StateNotifier)
    - Atualizar `app/lib/providers/auth_provider.dart` com AuthNotifier e AuthState
    - Implementar checkAuth: verificar JWT armazenado e exp > now
    - Implementar login/register com validação local prévia (CredentialValidator)
    - Implementar logout: remover JWT, resetar estado, navegar para login
    - Implementar handleUnauthorized: handler global para 401
    - _Requirements: 1.3, 1.4, 1.5, 1.6, 1.7_

  - [x] 2.6 Write property test for token expiration redirect
    - **Property 2: Token inválido redireciona para login**
    - Gerar JWTs com exp expirado/ausente/corrompido e verificar que isAuthenticated = false
    - Criar `app/test/providers/auth_provider_test.dart`
    - **Validates: Requirements 1.5, 10.6**

- [x] 3. Checkpoint - Verificar autenticação
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. WebSocket e comunicação em tempo real
  - [x] 4.1 Implementar WebSocketService com reconexão
    - Atualizar `app/lib/services/websocket_service.dart` com conexão autenticada
    - Implementar conexão via ws://host/api/v1/conversation/ws?token={jwt}
    - Implementar streams de mensagens e estados de conexão
    - Implementar reconexão automática com backoff exponencial: delay = min(1 × 2^N, 30)s, max 5 tentativas
    - Emitir estado `error` após 5 falhas consecutivas
    - _Requirements: 2.6, 2.7, 2.8_

  - [x] 4.2 Write property test for exponential backoff
    - **Property 5: Backoff exponencial de reconexão**
    - Para N de 0 a 4, verificar delay = min(1 × 2^N, 30) segundos. Após 5 falhas, estado = error
    - Criar `app/test/services/websocket_service_test.dart`
    - **Validates: Requirements 2.7, 2.8**

  - [x] 4.3 Implementar MessageQueue para retry
    - Criar `app/lib/services/message_queue.dart` com classes MessageQueue e PendingMessage
    - Enfileirar mensagens quando latência > 5s
    - Implementar retryAll quando conexão melhora
    - _Requirements: 11.6_

  - [x] 4.4 Write property test for retry queue
    - **Property 23: Fila de retry em rede lenta**
    - Verificar que mensagens com latência > 5s são enfileiradas e reenviadas quando conexão melhora
    - Criar `app/test/services/message_queue_test.dart`
    - **Validates: Requirements 11.6**

- [x] 5. Chat Provider e lógica de mensagens
  - [x] 5.1 Implementar ChatProvider completo
    - Atualizar `app/lib/providers/chat_provider.dart` com ChatState e ChatNotifier
    - Implementar sendMessage com validação (1-2000 chars)
    - Implementar loadRecentMessages (últimas 50 via REST)
    - Implementar loadOlderMessages (paginação em lotes de 50)
    - Implementar _enforceMessageLimit (max 500 mensagens, remove mais antigas)
    - Implementar _updatePersonalityMode a partir do campo personality_mode recebido
    - Implementar timeout de 30s para resposta + indicador de "pensando"
    - Adicionar mensagem do usuário localmente em < 100ms
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.9, 2.10, 4.1_

  - [x] 5.2 Write property test for message validation
    - **Property 3: Mensagem válida é transmitida e inválida é rejeitada**
    - Gerar strings de 1-2000 chars (válidas) e vazias/> 2000 (inválidas), verificar isValidMessage
    - Criar `app/test/providers/chat_provider_test.dart`
    - **Validates: Requirements 2.1, 2.2**

  - [x] 5.3 Write property test for chronological order and limit
    - **Property 4: Mensagens mantidas em ordem cronológica com limite**
    - Inserir 500+ mensagens com timestamps aleatórios, verificar ordem e limite de 500
    - **Validates: Requirements 2.3, 2.9**

  - [x] 5.4 Write property test for personality mode mapping
    - **Property 8: Mapeamento de modo de personalidade**
    - Para cada modo válido (nerd, scientist, mixed), verificar mapeamento correto de emoji e texto
    - **Validates: Requirements 4.1, 4.2**

- [x] 6. Checkpoint - Verificar chat core
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Voz (STT/TTS)
  - [x] 7.1 Implementar VoiceService completo
    - Atualizar `app/lib/services/voice_service.dart`
    - Implementar startRecording com verificação de permissão
    - Implementar stopRecording com verificação de duração mínima (>= 1s)
    - Implementar auto-stop em 120 segundos
    - Implementar transcribe: POST /voice/transcribe (multipart audio)
    - Implementar synthesize: POST /voice/synthesize (retorna audio bytes)
    - _Requirements: 3.1, 3.2, 3.3, 3.8_

  - [x] 7.2 Write property test for minimum recording duration
    - **Property 6: Duração mínima de gravação para envio**
    - Gerar durações aleatórias e verificar: < 1s descarta, >= 1s envia, >= 120s para automaticamente
    - Criar `app/test/services/voice_service_test.dart`
    - **Validates: Requirements 3.2, 3.8**

  - [x] 7.3 Implementar VoiceProvider (StateNotifier)
    - Atualizar `app/lib/providers/voice_provider.dart` com VoiceState e VoiceNotifier
    - Implementar startRecording com hold mínimo de 500ms
    - Implementar stopRecordingAndTranscribe com integração ao ChatProvider
    - Implementar synthesizeAndPlay com streaming progressivo
    - Implementar stopPlayback
    - Gerenciar estados: idle, recording, processing, playing
    - Implementar fallback texto quando TTS falha
    - _Requirements: 3.1, 3.4, 3.5, 3.6, 3.7, 3.9, 3.10_

  - [x] 7.4 Write property test for transcription as user message
    - **Property 7: Transcrição aparece como mensagem do usuário**
    - Gerar textos transcritos aleatórios e verificar que são adicionados como role = 'user'
    - **Validates: Requirements 3.7**

- [x] 8. Dispositivos IoT
  - [x] 8.1 Implementar DeviceService com comandos
    - Atualizar `app/lib/services/device_service.dart`
    - Implementar fetchDevices via GET /api/v1/devices/ com timeout 5s
    - Implementar sendCommand via POST /api/v1/devices/command com timeout 10s
    - _Requirements: 5.1, 5.2_

  - [x] 8.2 Implementar DeviceProvider com optimistic update
    - Atualizar `app/lib/providers/device_provider.dart` com DeviceState e DeviceNotifier
    - Implementar fetchDevices com loading state
    - Implementar sendCommand com optimistic update: salvar snapshot → estado pendente → confirmar ou reverter
    - Implementar atualizações em tempo real via WebSocket (evento device_update)
    - Implementar polling fallback a cada 30s quando WebSocket inativo
    - _Requirements: 5.2, 5.4, 5.5_

  - [x] 8.3 Write property test for optimistic update
    - **Property 9: Comando de dispositivo com optimistic update e confirmação**
    - Verificar que estado muda para pendente e após confirmação atualiza para estado final
    - Criar `app/test/providers/device_provider_test.dart`
    - **Validates: Requirements 5.2**

  - [x] 8.4 Write property test for command failure rollback
    - **Property 11: Falha de comando reverte estado**
    - Verificar que falha/timeout 10s reverte estado ao snapshot anterior
    - **Validates: Requirements 5.4**

  - [x] 8.5 Write property test for device display completeness
    - **Property 10: Exibição completa de dispositivo**
    - Gerar dispositivos aleatórios e verificar que nome (truncado 50), tipo, estado e sensor são presentes
    - Criar `app/test/widgets/device_card_test.dart`
    - **Validates: Requirements 5.3**

- [x] 9. Rotinas e Automações
  - [x] 9.1 Implementar RoutineService
    - Criar `app/lib/services/routine_service.dart`
    - Implementar fetchRoutines via GET /api/v1/routines/
    - Implementar createRoutine via POST /api/v1/routines/
    - Implementar updateRoutine via PUT /api/v1/routines/{id}
    - Implementar toggleActive via PATCH /api/v1/routines/{id}/toggle
    - Implementar deleteRoutine via DELETE /api/v1/routines/{id}
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.6_

  - [x] 9.2 Implementar RoutineProvider (StateNotifier)
    - Criar `app/lib/providers/routine_provider.dart` com RoutineState e RoutineNotifier
    - Implementar CRUD com validação local prévia (RoutineValidator)
    - Implementar toggleActive com inversão de estado
    - Implementar deleteRoutine com confirmação
    - Manter estado anterior em caso de falha (sem alterações parciais)
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_

  - [x] 9.3 Write property test for routine toggle idempotency
    - **Property 13: Toggle de estado de rotina é idempotente**
    - Verificar que toggle inverte estado e toggle duplo retorna ao original
    - Criar `app/test/providers/routine_provider_test.dart`
    - **Validates: Requirements 6.3**

  - [x] 9.4 Write property test for failure preserving routine state
    - **Property 14: Falha preserva estado de rotina**
    - Verificar que falha em criação/edição mantém lista idêntica ao estado anterior
    - **Validates: Requirements 6.5**

- [x] 10. Checkpoint - Verificar dispositivos e rotinas
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Notificações Push
  - [x] 11.1 Implementar NotificationService
    - Criar `app/lib/services/notification_service.dart`
    - Implementar requestPermission para solicitar permissão ao SO
    - Implementar registerPushToken via POST /api/v1/notifications/register
    - Implementar setupNotificationHandlers para routing por categoria
    - _Requirements: 7.1, 7.3, 7.5_

  - [x] 11.2 Implementar NotificationProvider (StateNotifier)
    - Criar `app/lib/providers/notification_provider.dart` com NotificationState e NotificationNotifier
    - Implementar handleNotificationTap com navegação por categoria: hermioneMessage → ChatScreen, sensorAlert → DevicesScreen, routineComplete → RoutinesScreen
    - Implementar shouldShowNotification com filtragem por preferências
    - Implementar atualização de preferências via PUT /api/v1/notifications/preferences
    - _Requirements: 7.2, 7.4, 7.6_

  - [x] 11.3 Write property test for notification routing
    - **Property 15: Notificação abre tela correspondente**
    - Para cada categoria válida, verificar navegação para tela correta
    - Criar `app/test/providers/notification_provider_test.dart`
    - **Validates: Requirements 7.2**

  - [x] 11.4 Write property test for notification filtering
    - **Property 16: Filtragem de notificações por preferência**
    - Gerar preferências e categorias aleatórias, verificar que só exibe habilitadas
    - **Validates: Requirements 7.6**

- [x] 12. Histórico de Conversas
  - [x] 12.1 Implementar ConversationHistoryProvider
    - Criar `app/lib/providers/history_provider.dart` com HistoryState e HistoryNotifier
    - Implementar loadConversations com paginação (50 por página, ordem desc por data)
    - Implementar searchConversations (min 2 chars, timeout 3s, case-insensitive)
    - Implementar createNewConversation com UUID v4
    - Implementar selectConversation com carregamento de mensagens via ChatProvider
    - Implementar scroll infinito com hasMore flag
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_

  - [x] 12.2 Write property test for pagination and ordering
    - **Property 17: Paginação e ordenação de conversas**
    - Verificar max 50 por página e ordem decrescente por data
    - Criar `app/test/providers/history_provider_test.dart`
    - **Validates: Requirements 8.1**

  - [x] 12.3 Write property test for search relevance
    - **Property 18: Busca retorna resultados relevantes**
    - Gerar termos e conversas, verificar que só retorna conversas contendo o termo
    - **Validates: Requirements 8.3**

  - [x] 12.4 Write property test for unique conversation IDs
    - **Property 19: IDs de conversa únicos**
    - Gerar N conversas e verificar que todos IDs são únicos (UUID v4)
    - **Validates: Requirements 8.4**

- [x] 13. Cache de Áudio e Performance
  - [x] 13.1 Implementar AudioCacheManager
    - Criar `app/lib/services/audio_cache_manager.dart`
    - Implementar cache LRU com limite de 50MB (52.428.800 bytes)
    - Implementar put com eviction dos mais antigos quando excede limite
    - Implementar get com atualização de accessedAt
    - Implementar releaseNonVisibleResources quando memória > 300MB
    - _Requirements: 11.4_

  - [x] 13.2 Write property test for audio cache limit
    - **Property 22: Cache de áudio limitado a 50MB**
    - Inserir sequências de áudio aleatórias e verificar que tamanho nunca excede 50MB
    - Criar `app/test/services/audio_cache_test.dart`
    - **Validates: Requirements 11.4**

  - [x] 13.3 Implementar RetryInterceptor Dio
    - Criar `app/lib/interceptors/retry_interceptor.dart`
    - Retry automático para erros transitórios (timeout, 5xx)
    - Max 3 retries com delay de 2 segundos
    - _Requirements: 11.6_

- [x] 14. Checkpoint - Verificar serviços auxiliares
  - Ensure all tests pass, ask the user if questions arise.

- [x] 15. Telas e UI
  - [x] 15.1 Implementar LoginScreen com validação inline
    - Atualizar `app/lib/screens/login_screen.dart`
    - Formulário de login e registro com validação inline (CredentialValidator)
    - Exibir mensagens de erro por código (401, 409, 422)
    - Manter dados preenchidos em caso de erro
    - Loading indicator durante requisição
    - _Requirements: 1.1, 1.2, 1.3, 1.7, 1.8_

  - [x] 15.2 Implementar ChatScreen com indicadores
    - Atualizar `app/lib/screens/chat_screen.dart`
    - Bolhas de chat com cores/alinhamento distintos (user direita, assistant esquerda)
    - Indicador de Modo_Personalidade fixo na barra superior (emoji + texto)
    - Indicador "Hermione está pensando..." durante loading
    - Campo de input com limite de 2000 chars e botão desabilitado para mensagem inválida
    - Botão de microfone com press-and-hold (>= 500ms para ativar)
    - Indicador de gravação com animação de onda e contador
    - Indicador de reprodução com barra de progresso e botão parar
    - Botão de reconexão manual quando WebSocket em estado error
    - Indicador de conexão lenta quando latência > 5s
    - _Requirements: 2.1, 2.2, 2.4, 2.5, 2.8, 3.1, 3.4, 3.5, 4.1, 4.2, 4.3, 4.4, 4.5, 9.2, 11.1, 11.6_

  - [x] 15.3 Implementar DevicesScreen
    - Atualizar `app/lib/screens/devices_screen.dart`
    - Lista de dispositivos com nome (truncado 50 chars), tipo, estado, valor sensor
    - Botões de comando (ligar/desligar/ajustar) com estado pendente visual
    - Mensagem de erro por 5 segundos em caso de falha
    - Loading shimmer durante carregamento
    - Botão retry em caso de falha de carregamento
    - Suportar 100+ dispositivos com scroll a 60fps
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.6, 5.7, 9.4_

  - [x] 15.4 Implementar RoutinesScreen
    - Criar `app/lib/screens/routines_screen.dart`
    - Lista de rotinas com nome, tipo de trigger, ações
    - Formulário de criação/edição com validação inline
    - Toggle ativo/inativo
    - Confirmação antes de exclusão
    - Mensagens de erro em caso de falha
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_

  - [x] 15.5 Implementar HistoryScreen
    - Criar `app/lib/screens/history_screen.dart`
    - Lista de conversas com preview (100 chars), data/hora, modo personalidade
    - Campo de busca com min 2 chars e destaque de resultados
    - Scroll infinito com paginação de 50
    - Botão "nova conversa"
    - Mensagem de erro com retry em caso de falha
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_

  - [x] 15.6 Implementar navegação e tema Material 3
    - Atualizar `app/lib/screens/home_screen.dart` com navegação bottom bar ou drawer
    - Configurar tema escuro com cor primária teal e acento tealAccent (Material 3)
    - Transições entre telas em max 300ms
    - Garantir layout sem sobreposição/truncamento em telas 5"-7" portrait
    - Indicadores de loading (shimmer/spinner) em até 200ms
    - Timeout de 10s para exibir mensagem de falha de conexão
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

- [x] 16. Integração e Wiring
  - [x] 16.1 Wiring de providers e serviços no main.dart
    - Atualizar `app/lib/main.dart` com ProviderScope e configuração global
    - Registrar todos os providers (Auth, Chat, Voice, Device, Routine, Notification, History)
    - Configurar Dio com AuthInterceptor e RetryInterceptor
    - Implementar AuthGate: verificar JWT na inicialização e direcionar para Login ou Home
    - Configurar WebSocket connection após login bem-sucedido
    - Registrar token de push notification após login (se permissão concedida)
    - _Requirements: 1.4, 2.6, 7.3, 7.5, 10.1, 10.3, 10.5, 11.5_

  - [x] 16.2 Integrar fluxo completo de voz com chat
    - Conectar VoiceProvider com ChatProvider: transcrição STT → mensagem user → resposta → TTS
    - Integrar AudioCacheManager com VoiceProvider para cache de respostas TTS
    - _Requirements: 3.7, 11.4_

  - [x] 16.3 Integrar DeviceProvider com WebSocket para updates em tempo real
    - Configurar WebSocketService para emitir eventos device_update ao DeviceProvider
    - Implementar fallback polling quando WebSocket desconectado
    - _Requirements: 5.5_

  - [x] 16.4 Write integration tests for main flows
    - Testar fluxo login → chat → resposta via WebSocket mock
    - Testar fluxo gravação → transcrição → mensagem → resposta
    - Testar fluxo comando dispositivo → confirmação/rollback
    - Testar notificação → tap → navegação para tela correta
    - _Requirements: 1.1, 2.1, 3.7, 5.2, 7.2_

- [x] 17. Setup de testes de propriedade (framework)
  - [x] 17.1 Configurar helper de property-based testing
    - Criar `app/test/helpers/property_test_helper.dart`
    - Implementar função `propertyTest` com seed fixa (42) e 100+ iterações
    - Implementar geradores de dados aleatórios para: emails, senhas, mensagens, durações, dispositivos, rotinas
    - Adicionar dependência de teste necessária no pubspec.yaml se aplicável
    - _Requirements: todos (infraestrutura de teste)_

- [x] 18. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- O projeto já possui estrutura base com models, services, providers e screens parcialmente implementados
- A linguagem é Dart/Flutter conforme o design document
- Providers utilizam Riverpod (StateNotifier pattern) já adotado no projeto

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "17.1"] },
    { "id": 1, "tasks": ["1.3", "1.4", "2.1"] },
    { "id": 2, "tasks": ["1.5", "2.2", "2.5"] },
    { "id": 3, "tasks": ["2.3", "2.4", "2.6", "4.1"] },
    { "id": 4, "tasks": ["4.2", "4.3", "5.1"] },
    { "id": 5, "tasks": ["4.4", "5.2", "5.3", "5.4", "7.1"] },
    { "id": 6, "tasks": ["7.2", "7.3", "8.1", "9.1"] },
    { "id": 7, "tasks": ["7.4", "8.2", "9.2", "11.1", "12.1"] },
    { "id": 8, "tasks": ["8.3", "8.4", "8.5", "9.3", "9.4", "11.2", "12.2", "12.3", "12.4"] },
    { "id": 9, "tasks": ["11.3", "11.4", "13.1", "13.3"] },
    { "id": 10, "tasks": ["13.2", "15.1", "15.2"] },
    { "id": 11, "tasks": ["15.3", "15.4", "15.5", "15.6"] },
    { "id": 12, "tasks": ["16.1"] },
    { "id": 13, "tasks": ["16.2", "16.3"] },
    { "id": 14, "tasks": ["16.4"] }
  ]
}
```
