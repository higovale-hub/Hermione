# Design Document — Hermione App

## Overview

O Hermione App é um aplicativo mobile Flutter que serve como interface principal do agente conversacional inteligente Hermione. O app oferece interação por texto e voz em tempo real, controle de dispositivos IoT, gerenciamento de rotinas de automação, histórico de conversas e notificações push — tudo com uma interface Material 3 em tema escuro.

### Decisões de Arquitetura

| Decisão | Escolha | Justificativa |
|---------|---------|---------------|
| State Management | Riverpod (StateNotifier) | Já adotado no projeto; tipagem forte, testável, suporte a DI |
| HTTP Client | Dio | Interceptors para auth, retry, timeout configurável |
| WebSocket | web_socket_channel | Nativo Dart, leve, suporta ws:// e wss:// |
| Armazenamento Seguro | flutter_secure_storage | Keychain (iOS) / EncryptedSharedPreferences (Android) |
| Áudio | record + audioplayers | Pacotes maduros, suporte cross-platform |
| Navegação | Navigator 2.0 implícito | Simples para MVP, AuthGate já implementado |


## Architecture

### Diagrama de Componentes de Alto Nível

```mermaid
graph TB
    subgraph "Flutter App (Hermione_app)"
        subgraph "Camada de Apresentação"
            LS[LoginScreen]
            HS[HomeScreen]
            CS[ChatScreen]
            DS[DevicesScreen]
            RS[RoutinesScreen]
            HIS[HistoryScreen]
        end

        subgraph "Camada de Estado (Riverpod)"
            AP[AuthProvider]
            CP[ChatProvider]
            VP[VoiceProvider]
            DP[DeviceProvider]
            RP[RoutineProvider]
            NP[NotificationProvider]
        end

        subgraph "Camada de Serviços"
            AS[AuthService]
            CHS[ChatService]
            WS[WebSocketService]
            VS[VoiceService]
            DVS[DeviceService]
            RTS[RoutineService]
            NS[NotificationService]
        end

        subgraph "Camada de Dados"
            FSS[FlutterSecureStorage]
            LC[LocalCache]
        end
    end

    subgraph "Backend (FastAPI)"
        AUTH[/api/v1/auth/]
        CONV[/api/v1/conversation/]
        VOICE[/api/v1/voice/]
        DEV[/api/v1/devices/]
        ROUT[/api/v1/routines/]
        WSE[WebSocket Endpoint]
    end

    LS --> AP
    HS --> AP
    CS --> CP & VP
    DS --> DP
    RS --> RP
    HIS --> CP

    AP --> AS
    CP --> CHS & WS
    VP --> VS
    DP --> DVS
    RP --> RTS
    NP --> NS

    AS --> FSS
    AS --> AUTH
    CHS --> CONV
    WS --> WSE
    VS --> VOICE
    DVS --> DEV
    RTS --> ROUT
```


### Diagrama de Sequência — Fluxo de Chat

```mermaid
sequenceDiagram
    participant U as Usuário
    participant CS as ChatScreen
    participant CP as ChatProvider
    participant WS as WebSocketService
    participant BE as Backend

    U->>CS: Digita mensagem + Enter
    CS->>CP: sendMessage(text)
    CP->>CP: Adiciona mensagem user à lista
    CP->>CP: isLoading = true
    CP->>WS: sendMessage(text)
    WS->>BE: JSON via WebSocket
    BE-->>WS: JSON resposta (content, personality_mode, conversation_id)
    WS-->>CP: Stream message event
    CP->>CP: Adiciona mensagem assistant à lista
    CP->>CP: Atualiza personality_mode
    CP->>CP: isLoading = false
    CP-->>CS: Notifica rebuild
    CS-->>U: Exibe resposta + atualiza indicador de modo
```

### Diagrama de Sequência — Fluxo de Voz

```mermaid
sequenceDiagram
    participant U as Usuário
    participant CS as ChatScreen
    participant VP as VoiceProvider
    participant VS as VoiceService
    participant CP as ChatProvider
    participant BE as Backend

    U->>CS: Press & Hold botão mic (>= 500ms)
    CS->>VP: startRecording()
    VP->>VS: startRecording()
    VS->>VS: AudioRecorder.start()
    VP-->>CS: state = recording

    U->>CS: Solta botão
    CS->>VP: stopRecordingAndTranscribe()
    VP->>VS: stopRecording()
    VS-->>VP: filePath
    VP->>VS: transcribe(filePath)
    VS->>BE: POST /voice/transcribe (multipart)
    BE-->>VS: {text: "transcrição"}
    VS-->>VP: transcribedText
    VP-->>CP: Adiciona mensagem user (transcribedText)

    Note over CP,BE: Fluxo normal de chat (WebSocket)

    BE-->>CP: Resposta da Hermione
    CP->>VP: synthesizeAndPlay(responseText)
    VP->>VS: synthesize(text)
    VS->>BE: POST /voice/synthesize
    BE-->>VS: audio bytes (mp3)
    VS->>VS: AudioPlayer.play(bytes)
    VP-->>CS: state = playing
```


### Diagrama de Sequência — Reconexão WebSocket

```mermaid
sequenceDiagram
    participant WS as WebSocketService
    participant BE as Backend
    participant CP as ChatProvider

    WS->>BE: Conexão WebSocket perdida
    WS-->>CP: state = disconnected
    
    loop Até 5 tentativas (backoff: 1s, 2s, 4s, 8s, 16s)
        WS->>WS: Timer(backoff)
        WS-->>CP: state = reconnecting
        WS->>BE: Tenta reconectar
        alt Sucesso
            BE-->>WS: Conexão estabelecida
            WS-->>CP: state = connected
        else Falha
            WS->>WS: reconnectAttempts++
        end
    end

    alt Todas tentativas falharam
        WS-->>CP: state = error
        CP-->>CP: Exibe botão de reconexão manual
    end
```


## Components and Interfaces

### 1. AuthService

Gerencia autenticação com o backend via REST.

```dart
class AuthService {
  /// Registra novo usuário. Valida email (RFC 5322, max 254 chars)
  /// e senha (min 8 chars, 1 letra + 1 número) localmente antes de enviar.
  /// Retorna JWT em caso de sucesso.
  /// Throws AuthException com código (401, 409, 422) em caso de falha.
  Future<String> register({required String email, required String password});

  /// Efetua login. Retorna JWT.
  /// Throws AuthException com mensagem descritiva em caso de falha.
  Future<String> login({required String email, required String password});

  /// Efetua logout (limpeza local, opcionalmente notifica backend).
  Future<void> logout();
}

class AuthException implements Exception {
  final String message;
  final int? statusCode;
  AuthException(this.message, {this.statusCode});
}
```

**Validação de Credenciais (Low-Level):**

```dart
class CredentialValidator {
  /// Valida email conforme RFC 5322 simplificado + max 254 chars.
  static ValidationResult validateEmail(String email) {
    if (email.isEmpty) return ValidationResult.invalid('Email obrigatório');
    if (email.length > 254) return ValidationResult.invalid('Email muito longo');
    final regex = RegExp(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$');
    if (!regex.hasMatch(email)) return ValidationResult.invalid('Email inválido');
    return ValidationResult.valid();
  }

  /// Valida senha: min 8 chars, ao menos 1 letra e 1 número.
  static ValidationResult validatePassword(String password) {
    if (password.length < 8) return ValidationResult.invalid('Mínimo 8 caracteres');
    if (!RegExp(r'[a-zA-Z]').hasMatch(password)) {
      return ValidationResult.invalid('Deve conter ao menos uma letra');
    }
    if (!RegExp(r'[0-9]').hasMatch(password)) {
      return ValidationResult.invalid('Deve conter ao menos um número');
    }
    return ValidationResult.valid();
  }
}

class ValidationResult {
  final bool isValid;
  final String? errorMessage;
  const ValidationResult.valid() : isValid = true, errorMessage = null;
  const ValidationResult.invalid(this.errorMessage) : isValid = false;
}
```


### 2. AuthProvider (StateNotifier)

Gerencia estado de autenticação e decisões de navegação.

```dart
class AuthNotifier extends StateNotifier<AuthState> {
  /// Verifica JWT armazenado na inicialização.
  /// Se token existe e exp > now: navega para HomeScreen.
  /// Se token está expirado ou ausente: navega para LoginScreen.
  Future<void> checkAuth();

  /// Efetua login. Em caso de sucesso, armazena JWT e atualiza estado.
  /// Em caso de falha, seta error com mensagem descritiva.
  /// Timeout de 15 segundos para resposta do backend.
  Future<void> login({required String email, required String password});

  /// Efetua registro com validação local prévia.
  Future<void> register({required String email, required String password});

  /// Efetua logout: remove JWT, reseta estado, navega para login.
  Future<void> logout();

  /// Handler global para respostas 401.
  /// Remove JWT, cancela requisições pendentes, redireciona para login.
  Future<void> handleUnauthorized();
}

/// Interceptor Dio para tratamento automático de 401.
class AuthInterceptor extends Interceptor {
  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    if (err.response?.statusCode == 401) {
      // Trigger handleUnauthorized no AuthProvider
    }
    super.onError(err, handler);
  }

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    // Adiciona Authorization: Bearer {token} em todas as requisições
    options.headers['Authorization'] = 'Bearer $token';
    super.onRequest(options, handler);
  }
}
```

### 3. WebSocketService

Conexão bidirecional em tempo real com o backend (já implementado).

```dart
class WebSocketService {
  /// Conecta ao endpoint ws://host/api/v1/conversation/ws?token={jwt}
  Future<void> connect(String token);

  /// Envia mensagem JSON: {"content": text}
  void sendMessage(String content);

  /// Desconecta e para reconexão.
  Future<void> disconnect();

  /// Stream de mensagens recebidas (Map<String, dynamic>).
  Stream<Map<String, dynamic>> get messages;

  /// Stream de estados de conexão.
  Stream<WebSocketConnectionState> get connectionState;

  /// Reconexão automática com backoff exponencial:
  /// delay = min(1 * 2^attempts, 30) segundos
  /// Máximo 5 tentativas antes de emitir estado error.
  void _scheduleReconnect();
}
```


### 4. ChatProvider (StateNotifier)

Gerencia mensagens, comunicação e limite de memória.

```dart
class ChatState {
  final List<ChatMessage> messages; // Max 500, ordem cronológica
  final String? conversationId;
  final bool isLoading;
  final String? error;
  final bool isWebSocketConnected;
  final String personalityMode; // "nerd", "scientist", "mixed"
  final MessageQueue retryQueue; // Mensagens aguardando retry
}

class ChatNotifier extends StateNotifier<ChatState> {
  /// Envia mensagem. Valida comprimento (1-2000 chars).
  /// Adiciona mensagem do user localmente em < 100ms.
  /// Se WebSocket conectado: envia via WS.
  /// Senão: envia via HTTP POST.
  Future<void> sendMessage(String text);

  /// Valida comprimento de mensagem (1-2000 caracteres).
  bool isValidMessage(String text) {
    final trimmed = text.trim();
    return trimmed.isNotEmpty && trimmed.length <= 2000;
  }

  /// Carrega últimas 50 mensagens via REST ao abrir chat.
  Future<void> loadRecentMessages();

  /// Carrega mensagens anteriores (paginação, lotes de 50).
  Future<void> loadOlderMessages();

  /// Garante que a lista nunca excede 500 mensagens.
  /// Remove as mais antigas quando o limite é atingido.
  void _enforceMessageLimit() {
    if (state.messages.length > 500) {
      state = state.copyWith(
        messages: state.messages.sublist(state.messages.length - 500),
      );
    }
  }

  /// Atualiza personalityMode ao receber mensagem com campo personality_mode.
  void _updatePersonalityMode(Map<String, dynamic> data) {
    if (data.containsKey('personality_mode')) {
      state = state.copyWith(personalityMode: data['personality_mode']);
    }
  }

  /// Timeout de 30s para resposta. Remove indicador de "pensando" e exibe erro.
  Timer? _responseTimeout;
  void _startResponseTimeout() {
    _responseTimeout = Timer(Duration(seconds: 30), () {
      state = state.copyWith(isLoading: false, error: 'Timeout: sem resposta');
    });
  }
}
```

### 5. MessageQueue — Fila de Retry

```dart
/// Gerencia mensagens que não puderam ser enviadas por rede lenta (> 5s).
class MessageQueue {
  final List<PendingMessage> _queue = [];

  /// Adiciona mensagem à fila quando latência > 5s.
  void enqueue(PendingMessage message);

  /// Tenta reenviar mensagens da fila quando conexão melhora.
  Future<void> retryAll(WebSocketService ws);

  /// Retorna true se há mensagens pendentes.
  bool get hasPending => _queue.isNotEmpty;
}

class PendingMessage {
  final String content;
  final DateTime enqueuedAt;
  final int retryCount;
}
```


### 6. VoiceProvider e VoiceService

Gerencia gravação STT e reprodução TTS.

```dart
class VoiceState {
  final RecordingState recordingState; // idle, recording, processing, playing
  final String? transcribedText;
  final String? error;
  final Duration recordingDuration; // Contador de tempo decorrido
  final double playbackProgress; // 0.0 - 1.0 para barra de progresso
}

class VoiceNotifier extends StateNotifier<VoiceState> {
  /// Inicia gravação se permissão concedida e duração >= 500ms de hold.
  Future<void> startRecording();

  /// Para gravação e envia para transcrição.
  /// Só envia se duração >= 1 segundo.
  /// Para automaticamente se duração atingir 120 segundos.
  Future<String?> stopRecordingAndTranscribe();

  /// Sintetiza texto em áudio e reproduz com streaming progressivo.
  /// Em caso de falha, disponibiliza resposta em texto como fallback.
  Future<void> synthesizeAndPlay(String text);

  /// Para reprodução atual.
  Future<void> stopPlayback();
}

/// Algoritmo de duração mínima:
/// 1. Usuário pressiona botão → marca startTime
/// 2. Após 500ms de hold → inicia gravação
/// 3. Usuário solta botão → calcula duration = now - startTime
/// 4. Se duration < 1s → descarta áudio, não envia
/// 5. Se duration >= 1s → envia para transcrição
/// 6. Se duration >= 120s → para automaticamente
```

### 7. DeviceProvider e DeviceService

Gerencia lista de dispositivos IoT e envio de comandos.

```dart
class DeviceState {
  final List<Device> devices;
  final bool isLoading;
  final String? error;
  final Map<String, String> pendingCommands; // deviceId -> "pending"
}

class DeviceNotifier extends StateNotifier<DeviceState> {
  /// Carrega dispositivos via GET /api/v1/devices/ (timeout 5s).
  Future<void> fetchDevices();

  /// Envia comando com optimistic update:
  /// 1. Salva estado atual do dispositivo (snapshot)
  /// 2. Atualiza UI com estado "pendente"
  /// 3. Envia comando ao backend
  /// 4. Se sucesso: atualiza com estado confirmado
  /// 5. Se falha (erro ou timeout 10s): reverte ao snapshot
  Future<void> sendCommand(String deviceId, String action, {Map<String, dynamic>? params});

  /// Atualiza dispositivos via eventos WebSocket em tempo real.
  /// Fallback: polling a cada 30s se WebSocket inativo.
  void _startRealtimeUpdates();
  void _startPollingFallback();
}
```


### 8. RoutineProvider e RoutineService

Gerencia CRUD de rotinas de automação.

```dart
class Routine {
  final String id;
  final String name; // Max 64 caracteres
  final RoutineTrigger trigger;
  final List<RoutineAction> actions; // 1 a 20 ações
  final bool isActive;
  final DateTime createdAt;
  final DateTime updatedAt;
}

class RoutineTrigger {
  final TriggerType type; // time, condition
  final String? time; // HH:MM para type=time
  final DeviceCondition? condition; // Para type=condition
}

class RoutineAction {
  final String deviceId;
  final String action; // ligar, desligar, ajustar
  final Map<String, dynamic>? params;
}

class RoutineState {
  final List<Routine> routines;
  final bool isLoading;
  final String? error;
}

class RoutineNotifier extends StateNotifier<RoutineState> {
  /// Carrega rotinas via GET /api/v1/routines/.
  Future<void> fetchRoutines();

  /// Cria rotina. Valida: nome não vazio, >= 1 ação, trigger definido.
  /// Se trigger tipo "time": valida formato HH:MM.
  /// Se trigger tipo "condition": valida deviceId e estado de condição.
  Future<void> createRoutine(Routine routine);

  /// Edita rotina existente. Envia alterações ao backend.
  /// Em caso de falha: mantém estado anterior sem alterações parciais.
  Future<void> updateRoutine(Routine routine);

  /// Alterna estado ativo/inativo da rotina.
  Future<void> toggleActive(String routineId);

  /// Exclui rotina (após confirmação do usuário).
  Future<void> deleteRoutine(String routineId);

  /// Validação de rotina antes de envio.
  ValidationResult validateRoutine(Routine routine) {
    if (routine.name.isEmpty || routine.name.length > 64) {
      return ValidationResult.invalid('Nome inválido');
    }
    if (routine.actions.isEmpty) {
      return ValidationResult.invalid('Defina ao menos 1 ação');
    }
    if (routine.actions.length > 20) {
      return ValidationResult.invalid('Máximo 20 ações por rotina');
    }
    if (routine.trigger == null) {
      return ValidationResult.invalid('Defina um trigger');
    }
    if (routine.trigger.type == TriggerType.time) {
      final timeRegex = RegExp(r'^([01]\d|2[0-3]):([0-5]\d)$');
      if (!timeRegex.hasMatch(routine.trigger.time ?? '')) {
        return ValidationResult.invalid('Formato de horário inválido (HH:MM)');
      }
    }
    return ValidationResult.valid();
  }
}
```


### 9. NotificationProvider e NotificationService

Gerencia push notifications, permissões e preferências.

```dart
enum NotificationCategory { sensorAlert, routineComplete, hermioneMessage }

class NotificationPreferences {
  final Map<NotificationCategory, bool> enabled;

  bool isCategoryEnabled(NotificationCategory category) =>
      enabled[category] ?? true;
}

class NotificationService {
  /// Solicita permissão de notificação ao sistema operacional.
  Future<bool> requestPermission();

  /// Registra token de push no backend.
  Future<void> registerPushToken(String token);

  /// Configura handler para notificações recebidas.
  void setupNotificationHandlers({
    required Function(NotificationCategory, String) onNotificationTap,
  });
}

class NotificationNotifier extends StateNotifier<NotificationState> {
  /// Navega para tela correspondente ao tipo de notificação:
  /// - hermioneMessage → ChatScreen
  /// - sensorAlert → DevicesScreen
  /// - routineComplete → RoutinesScreen
  void handleNotificationTap(NotificationCategory category, String payload);

  /// Filtra notificações por preferências do usuário.
  /// Suprime exibição de categorias desabilitadas.
  bool shouldShowNotification(NotificationCategory category) {
    return state.preferences.isCategoryEnabled(category);
  }
}
```

### 10. ConversationHistoryProvider

Gerencia histórico e busca de conversas.

```dart
class HistoryState {
  final List<Conversation> conversations; // Paginação de 50
  final bool isLoading;
  final String? error;
  final bool hasMore; // Para scroll infinito
  final String? searchQuery;
  final List<Conversation>? searchResults;
}

class HistoryNotifier extends StateNotifier<HistoryState> {
  /// Carrega conversas paginadas (50 por página), ordenadas por data desc.
  Future<void> loadConversations({int page = 1});

  /// Busca conversas por texto (min 2 chars, timeout 3s).
  /// Retorna conversas contendo o termo com destaque do trecho.
  Future<void> searchConversations(String query);

  /// Cria nova conversa com conversation_id único (UUID v4).
  Future<Conversation> createNewConversation();

  /// Seleciona conversa e carrega mensagens (via ChatProvider).
  Future<void> selectConversation(String conversationId);
}
```


### 11. AudioCacheManager

Gerencia cache de áudio TTS com limite de 50MB.

```dart
class AudioCacheManager {
  static const int maxCacheSizeBytes = 50 * 1024 * 1024; // 50MB

  final Map<String, CacheEntry> _cache = {};
  int _currentSizeBytes = 0;

  /// Adiciona áudio ao cache. Se exceder 50MB, remove os mais antigos (LRU).
  void put(String key, Uint8List audioData) {
    final entrySize = audioData.length;
    while (_currentSizeBytes + entrySize > maxCacheSizeBytes && _cache.isNotEmpty) {
      _evictOldest();
    }
    _cache[key] = CacheEntry(data: audioData, accessedAt: DateTime.now());
    _currentSizeBytes += entrySize;
  }

  /// Recupera áudio do cache. Retorna null se não encontrado.
  Uint8List? get(String key);

  /// Libera recursos de conversas não-visíveis quando memória > 300MB.
  void releaseNonVisibleResources(String currentConversationId);

  /// Tamanho atual do cache em bytes.
  int get currentSizeBytes => _currentSizeBytes;
}
```


## Data Models

### ChatMessage (existente, a ser estendido)

```dart
class ChatMessage {
  final String content;
  final String role; // 'user' | 'assistant'
  final String? conversationId;
  final String? intent;
  final DateTime? timestamp;
  final String? personalityMode; // Novo: 'nerd', 'scientist', 'mixed'
  final MessageStatus status; // Novo: sent, pending, failed

  factory ChatMessage.fromJson(Map<String, dynamic> json);
  factory ChatMessage.user(String content);
  factory ChatMessage.fromWebSocket(Map<String, dynamic> data);
  Map<String, dynamic> toJson();
}

enum MessageStatus { sent, pending, failed }
```

### AuthState (existente)

```dart
class AuthState {
  final bool isAuthenticated;
  final bool isLoading;
  final String? token;
  final String? email;
  final String? error;
}
```

### Device (existente)

```dart
class Device {
  final String id;
  final String deviceId;
  final String name; // Max 50 chars com truncamento
  final String type;
  final List<String> capabilities;
  final String status; // 'online' | 'offline'
  final Map<String, dynamic> state; // Ex: {"power": true, "brightness": 80}
  final DateTime? lastSeen;
  final double? sensorValue; // Novo: para dispositivos tipo sensor
}
```

### Conversation (existente)

```dart
class Conversation {
  final String id; // UUID v4
  final String userId;
  final String? title;
  final DateTime createdAt;
  final DateTime updatedAt;
  final String? lastMessagePreview; // Novo: truncado em 100 chars
  final String? lastPersonalityMode; // Novo: último modo da conversa
}
```

### Routine (novo)

```dart
class Routine {
  final String id;
  final String name; // Max 64 chars
  final RoutineTrigger trigger;
  final List<RoutineAction> actions; // 1 a 20
  final bool isActive;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory Routine.fromJson(Map<String, dynamic> json);
  Map<String, dynamic> toJson();
}

enum TriggerType { time, condition }

class RoutineTrigger {
  final TriggerType type;
  final String? time; // HH:MM
  final DeviceCondition? condition;

  factory RoutineTrigger.fromJson(Map<String, dynamic> json);
  Map<String, dynamic> toJson();
}

class DeviceCondition {
  final String deviceId;
  final String property; // Ex: "temperature", "power"
  final String operator; // ">", "<", "==", "!="
  final dynamic value;
}

class RoutineAction {
  final String deviceId;
  final String action;
  final Map<String, dynamic>? params;

  factory RoutineAction.fromJson(Map<String, dynamic> json);
  Map<String, dynamic> toJson();
}
```


### Endpoints da API (Backend FastAPI)

| Método | Path | Descrição | Auth |
|--------|------|-----------|------|
| POST | /api/v1/auth/register | Registro de usuário | Não |
| POST | /api/v1/auth/login | Login | Não |
| POST | /api/v1/conversation/message | Enviar mensagem (HTTP fallback) | JWT |
| GET | /api/v1/conversation/history | Lista conversas paginada | JWT |
| GET | /api/v1/conversation/{id}/messages | Mensagens de uma conversa | JWT |
| GET | /api/v1/conversation/search?q= | Busca em conversas | JWT |
| WS | /api/v1/conversation/ws?token={jwt} | Chat em tempo real | JWT (query) |
| POST | /api/v1/voice/transcribe | STT (multipart audio) | JWT |
| POST | /api/v1/voice/synthesize | TTS (retorna audio bytes) | JWT |
| GET | /api/v1/devices/ | Lista dispositivos | JWT |
| POST | /api/v1/devices/command | Envia comando a dispositivo | JWT |
| GET | /api/v1/routines/ | Lista rotinas | JWT |
| POST | /api/v1/routines/ | Cria rotina | JWT |
| PUT | /api/v1/routines/{id} | Edita rotina | JWT |
| PATCH | /api/v1/routines/{id}/toggle | Alterna ativo/inativo | JWT |
| DELETE | /api/v1/routines/{id} | Exclui rotina | JWT |
| POST | /api/v1/notifications/register | Registra token push | JWT |
| PUT | /api/v1/notifications/preferences | Atualiza preferências | JWT |

### Formato de Mensagem WebSocket

**Envio (App → Backend):**
```json
{
  "content": "mensagem do usuário",
  "conversation_id": "uuid-opcional"
}
```

**Recebimento (Backend → App):**
```json
{
  "content": "resposta da Hermione",
  "conversation_id": "uuid",
  "intent": "greeting",
  "personality_mode": "nerd",
  "timestamp": "2026-07-15T10:30:00Z"
}
```

**Evento de Dispositivo (Backend → App via WebSocket):**
```json
{
  "type": "device_update",
  "device_id": "esp32-001",
  "state": {"power": true, "brightness": 80},
  "status": "online"
}
```


## Correctness Properties

*Uma propriedade é uma característica ou comportamento que deve ser verdadeiro em todas as execuções válidas de um sistema — essencialmente, uma declaração formal sobre o que o sistema deve fazer. Propriedades servem como ponte entre especificações legíveis por humanos e garantias de corretude verificáveis por máquina.*

### Property 1: Validação de credenciais

*Para qualquer* string de email e qualquer string de senha, a função de validação deve aceitar se e somente se o email segue o formato RFC 5322 simplificado (regex com @ e domínio válido, max 254 chars) E a senha tem no mínimo 8 caracteres contendo ao menos 1 letra e 1 número. Caso contrário, deve retornar uma mensagem de erro específica indicando o campo e a regra violada.

**Validates: Requirements 1.1, 1.8**

### Property 2: Token inválido redireciona para login

*Para qualquer* JWT cujo campo `exp` é anterior ao momento atual, ou qualquer string que não é um JWT válido (ausente, corrompido, truncado), o AuthProvider deve definir `isAuthenticated = false` e limpar o token do armazenamento seguro, sem enviar requisições ao backend.

**Validates: Requirements 1.5, 10.6**

### Property 3: Mensagem válida é transmitida e inválida é rejeitada

*Para qualquer* string com comprimento entre 1 e 2000 caracteres (após trim), a função `isValidMessage` deve retornar `true`. *Para qualquer* string vazia (após trim) ou com mais de 2000 caracteres, deve retornar `false` e a mensagem não deve ser enviada ao WebSocket.

**Validates: Requirements 2.1, 2.2**

### Property 4: Mensagens mantidas em ordem cronológica com limite

*Para qualquer* sequência de mensagens adicionadas ao ChatState, a lista resultante deve estar em ordem cronológica crescente (timestamp[i] <= timestamp[i+1]) e nunca exceder 500 elementos. Quando o limite é atingido, as mensagens mais antigas são removidas primeiro.

**Validates: Requirements 2.3, 2.9**


### Property 5: Backoff exponencial de reconexão

*Para qualquer* número de tentativa N (0 ≤ N < 5), o delay de reconexão WebSocket deve ser exatamente `min(1 × 2^N, 30)` segundos. Após 5 tentativas consecutivas falhando, o serviço deve emitir estado `error` e parar de tentar automaticamente.

**Validates: Requirements 2.7, 2.8**

### Property 6: Duração mínima de gravação para envio

*Para qualquer* gravação de áudio com duração medida, o áudio só deve ser enviado para transcrição se a duração for >= 1 segundo. Gravações com duração < 1 segundo devem ser descartadas sem envio ao backend. Gravações que atingem 120 segundos devem ser paradas automaticamente e enviadas.

**Validates: Requirements 3.2, 3.8**

### Property 7: Transcrição aparece como mensagem do usuário

*Para qualquer* texto retornado pela API de transcrição STT, esse texto deve ser adicionado à lista de mensagens como uma mensagem com `role = 'user'` e o conteúdo exato do texto transcrito.

**Validates: Requirements 3.7**

### Property 8: Mapeamento de modo de personalidade

*Para qualquer* mensagem recebida contendo o campo `personality_mode`, o indicador de modo deve ser atualizado para o emoji e texto correto: "nerd" → "🎮 Nerd", "scientist" → "🔬 Cientista", "mixed" → "🎮🔬 Misto". Qualquer outro valor não deve alterar o indicador atual.

**Validates: Requirements 4.1, 4.2**

### Property 9: Comando de dispositivo com optimistic update e confirmação

*Para qualquer* dispositivo e qualquer comando válido, o estado do dispositivo deve primeiro mudar para "pendente" na UI, e após confirmação do backend, atualizar para o estado final confirmado.

**Validates: Requirements 5.2**

### Property 10: Exibição completa de dispositivo

*Para qualquer* dispositivo IoT no estado do provider, a representação na UI deve conter: nome (truncado em 50 chars), tipo, estado atual (ligado/desligado), e valor de sensor (quando tipo é sensor). Nenhum campo obrigatório pode estar ausente.

**Validates: Requirements 5.3**


### Property 11: Falha de comando reverte estado

*Para qualquer* dispositivo cujo comando falha (erro de rede ou timeout de 10s), o estado do dispositivo na UI deve reverter ao estado anterior ao envio do comando (snapshot), e uma mensagem de erro deve ser exibida.

**Validates: Requirements 5.4**

### Property 12: Validação de rotina

*Para qualquer* rotina submetida para criação, a validação deve rejeitar se: (a) não possui ao menos 1 ação, (b) não possui trigger definido, (c) trigger tipo "time" com formato diferente de HH:MM, (d) nome vazio ou com mais de 64 caracteres, (e) mais de 20 ações. Rotinas que passam por todos os critérios devem ser aceitas.

**Validates: Requirements 6.2, 6.7**

### Property 13: Toggle de estado de rotina é idempotente

*Para qualquer* rotina, invocar toggle deve inverter o estado (`active → inactive`, `inactive → active`). Invocar toggle duas vezes consecutivas deve retornar ao estado original.

**Validates: Requirements 6.3**

### Property 14: Falha preserva estado de rotina

*Para qualquer* rotina em edição ou criação que falha (erro de rede ou resposta de erro), o estado da lista de rotinas deve permanecer idêntico ao estado anterior à operação. Nenhuma alteração parcial deve ser aplicada.

**Validates: Requirements 6.5**

### Property 15: Notificação abre tela correspondente

*Para qualquer* notificação recebida com categoria válida, o toque deve navegar para a tela correta: `hermioneMessage → ChatScreen`, `sensorAlert → DevicesScreen`, `routineComplete → RoutinesScreen`.

**Validates: Requirements 7.2**

### Property 16: Filtragem de notificações por preferência

*Para qualquer* notificação recebida e qualquer configuração de preferências do usuário, a notificação só deve ser exibida se a categoria correspondente está habilitada nas preferências. Categorias desabilitadas devem ser suprimidas.

**Validates: Requirements 7.6**


### Property 17: Paginação e ordenação de conversas

*Para qualquer* conjunto de conversas retornadas pelo histórico, a lista deve conter no máximo 50 itens por página e estar ordenada por data da última interação em ordem decrescente (mais recente primeiro).

**Validates: Requirements 8.1**

### Property 18: Busca retorna resultados relevantes

*Para qualquer* termo de busca com 2+ caracteres e qualquer conjunto de conversas, os resultados devem conter apenas conversas cujo conteúdo inclui o termo buscado (case-insensitive). Conversas que não contêm o termo não devem aparecer nos resultados.

**Validates: Requirements 8.3**

### Property 19: IDs de conversa únicos

*Para qualquer* número de conversas criadas, cada `conversation_id` gerado deve ser único. A interseção entre quaisquer dois IDs gerados deve ser vazia (UUID v4 collision resistance).

**Validates: Requirements 8.4**

### Property 20: JWT Bearer em requisições autenticadas

*Para qualquer* requisição HTTP enviada a endpoints protegidos (todos exceto /auth/login e /auth/register), o header `Authorization` deve conter o valor `Bearer {token}` onde `{token}` é o JWT armazenado atualmente.

**Validates: Requirements 10.2**

### Property 21: 401 invalida sessão

*Para qualquer* requisição que recebe resposta HTTP 401, o AuthProvider deve: (1) remover o JWT do armazenamento seguro, (2) cancelar requisições pendentes, (3) definir `isAuthenticated = false`. Estas três ações devem ocorrer para qualquer tipo de requisição.

**Validates: Requirements 10.4**

### Property 22: Cache de áudio limitado a 50MB

*Para qualquer* sequência de inserções no cache de áudio, o tamanho total nunca deve exceder 50MB (52.428.800 bytes). Quando uma inserção excederia o limite, os itens menos recentemente acessados devem ser removidos antes da inserção.

**Validates: Requirements 11.4**

### Property 23: Fila de retry em rede lenta

*Para qualquer* mensagem enviada quando a latência de rede excede 5 segundos, a mensagem deve ser mantida em uma fila de retry e um indicador de conexão lenta deve ser visível. Mensagens na fila devem ser reenviadas automaticamente quando a conexão melhora.

**Validates: Requirements 11.6**


## Error Handling

### Estratégia Geral

O app segue um padrão consistente de tratamento de erros em todas as camadas:

| Camada | Responsabilidade | Mecanismo |
|--------|-----------------|-----------|
| Service | Captura exceções de rede/API, lança exceções tipadas | try/catch + custom exceptions |
| Provider | Traduz exceções em estado de erro na UI | StateNotifier.state.error |
| Screen | Exibe erro ao usuário e oferece ação de retry | SnackBar / Banner / Retry button |

### Erros de Autenticação

| Código | Mensagem ao Usuário | Ação |
|--------|-------------------|------|
| 401 | "Credenciais inválidas" | Mantém formulário preenchido |
| 409 | "Email já registrado" | Sugere login |
| 422 | "Dados inválidos" | Destaca campos com erro |
| Timeout (15s) | "Falha de conexão. Tente novamente." | Mantém formulário |
| Network error | "Sem conexão com o servidor" | Botão retry |

### Erros de Chat

| Cenário | Comportamento |
|---------|--------------|
| WebSocket desconectado | Reconexão automática (backoff) → fallback HTTP |
| Timeout 30s sem resposta | Remove "pensando...", exibe erro |
| 5 reconexões falharam | Exibe erro + botão reconexão manual |
| Latência > 5s | Indicador "conexão lenta", mensagem em fila |

### Erros de Voz

| Cenário | Comportamento |
|---------|--------------|
| Permissão microfone negada | Mensagem + desabilita botão |
| Transcrição STT falha | Mensagem de erro + permite retry |
| Síntese TTS falha | Exibe erro + fallback texto |
| Duração < 1s | Descarta sem erro (feedback visual discreto) |

### Erros de Dispositivos

| Cenário | Comportamento |
|---------|--------------|
| Comando falha/timeout 10s | Reverte estado na UI + erro por 5s |
| Lista não carrega | Mensagem erro + botão retry |
| WebSocket device_update falha | Ativa polling fallback (30s) |

### Erros de Rotinas

| Cenário | Comportamento |
|---------|--------------|
| Validação falha (local) | Mensagem inline nos campos |
| Criação/edição falha (backend) | Mensagem erro + mantém estado anterior |
| Exclusão falha | Mensagem erro + mantém rotina na lista |

### Padrão de Retry

```dart
/// Interceptor Dio com retry automático para erros transitórios.
class RetryInterceptor extends Interceptor {
  static const maxRetries = 3;
  static const retryDelay = Duration(seconds: 2);

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) async {
    if (_isRetryable(err) && _retryCount(err) < maxRetries) {
      await Future.delayed(retryDelay);
      // Retry request
    }
    super.onError(err, handler);
  }

  bool _isRetryable(DioException err) {
    return err.type == DioExceptionType.connectionTimeout ||
        err.type == DioExceptionType.receiveTimeout ||
        (err.response?.statusCode ?? 0) >= 500;
  }
}
```


## Testing Strategy

### Abordagem Dupla

O projeto utiliza testes unitários baseados em exemplos E testes baseados em propriedades, complementares entre si:

- **Testes unitários**: Exemplos específicos, edge cases, integração entre componentes
- **Testes de propriedade**: Propriedades universais verificadas com inputs aleatórios (100+ iterações)

### Biblioteca de Testes de Propriedade

**Framework**: [dart_check](https://pub.dev/packages/dart_check) ou equivalente com `flutter_test` + geração customizada de dados aleatórios.

Como o ecossistema Dart/Flutter não possui um framework PBT maduro equivalente ao QuickCheck/Hypothesis, utilizaremos uma abordagem de geração customizada com `Random` e loops de 100+ iterações integrados ao `flutter_test`.

### Configuração de Testes de Propriedade

```dart
/// Helper para executar property-based tests com 100+ iterações.
void propertyTest(
  String description, {
  required int iterations,
  required void Function(Random random, int iteration) body,
}) {
  test(description, () {
    final random = Random(42); // Seed fixa para reprodutibilidade
    for (var i = 0; i < iterations; i++) {
      body(random, i);
    }
  });
}
```

### Mapeamento Propriedades → Testes

| Propriedade | Arquivo de Teste | Tag |
|-------------|-----------------|-----|
| 1. Validação de credenciais | test/validators/credential_validator_test.dart | Feature: hermione-app, Property 1 |
| 2. Token inválido redireciona | test/providers/auth_provider_test.dart | Feature: hermione-app, Property 2 |
| 3. Mensagem válida/inválida | test/providers/chat_provider_test.dart | Feature: hermione-app, Property 3 |
| 4. Ordem cronológica + limite 500 | test/providers/chat_provider_test.dart | Feature: hermione-app, Property 4 |
| 5. Backoff exponencial | test/services/websocket_service_test.dart | Feature: hermione-app, Property 5 |
| 6. Duração mínima gravação | test/services/voice_service_test.dart | Feature: hermione-app, Property 6 |
| 7. Transcrição como msg user | test/providers/chat_provider_test.dart | Feature: hermione-app, Property 7 |
| 8. Mapeamento personalidade | test/providers/chat_provider_test.dart | Feature: hermione-app, Property 8 |
| 9. Optimistic update dispositivo | test/providers/device_provider_test.dart | Feature: hermione-app, Property 9 |
| 10. Exibição completa dispositivo | test/widgets/device_card_test.dart | Feature: hermione-app, Property 10 |
| 11. Falha reverte estado | test/providers/device_provider_test.dart | Feature: hermione-app, Property 11 |
| 12. Validação de rotina | test/providers/routine_provider_test.dart | Feature: hermione-app, Property 12 |
| 13. Toggle rotina idempotente | test/providers/routine_provider_test.dart | Feature: hermione-app, Property 13 |
| 14. Falha preserva estado rotina | test/providers/routine_provider_test.dart | Feature: hermione-app, Property 14 |
| 15. Notificação → tela correta | test/providers/notification_provider_test.dart | Feature: hermione-app, Property 15 |
| 16. Filtragem por preferência | test/providers/notification_provider_test.dart | Feature: hermione-app, Property 16 |
| 17. Paginação e ordenação | test/providers/history_provider_test.dart | Feature: hermione-app, Property 17 |
| 18. Busca relevante | test/providers/history_provider_test.dart | Feature: hermione-app, Property 18 |
| 19. IDs únicos | test/providers/history_provider_test.dart | Feature: hermione-app, Property 19 |
| 20. JWT Bearer header | test/services/api_service_test.dart | Feature: hermione-app, Property 20 |
| 21. 401 invalida sessão | test/interceptors/auth_interceptor_test.dart | Feature: hermione-app, Property 21 |
| 22. Cache áudio 50MB | test/services/audio_cache_test.dart | Feature: hermione-app, Property 22 |
| 23. Fila retry rede lenta | test/services/message_queue_test.dart | Feature: hermione-app, Property 23 |

### Testes Unitários (Exemplos e Edge Cases)

- Mapeamento de erros HTTP → mensagens de UI (401, 409, 422, timeout)
- Navegação AuthGate (autenticado vs não-autenticado)
- WebSocket connect/disconnect lifecycle
- Gravação com duração exata no limiar (999ms vs 1000ms)
- Permissão de microfone negada
- Fallback TTS para texto
- Carregamento paginado (scroll infinito)
- UI dark theme com Material 3

### Testes de Integração

- Fluxo completo login → chat → resposta
- WebSocket connect → send → receive → display
- Gravação → transcrição → envio → resposta → reprodução
- Carregamento de dispositivos → envio de comando → atualização
- Push notification recebida → tap → navegação

### Cobertura Mínima Esperada

| Camada | Target |
|--------|--------|
| Models (fromJson/toJson) | 95% |
| Validators (email, senha, rotina) | 100% |
| Providers (lógica de estado) | 90% |
| Services (com mocks de Dio) | 85% |
| Widgets (key interactions) | 70% |

