import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:dio/dio.dart';

import '../models/chat_message.dart';
import '../providers/agent_state_provider.dart';
import '../providers/auth_provider.dart';
import '../services/api_config.dart';
import '../services/desktop_bridge.dart';
import '../services/websocket_service.dart';

/// Provider for the WebSocket service instance.
final webSocketServiceProvider = Provider<WebSocketService>((ref) {
  final service = WebSocketService();
  ref.onDispose(() => service.dispose());
  return service;
});

/// Provider for the WebSocket connection state.
final webSocketConnectionStateProvider =
    StreamProvider<WebSocketConnectionState>((ref) {
  final service = ref.watch(webSocketServiceProvider);
  return service.connectionState;
});

/// Provider that controls whether to use WebSocket streaming or HTTP for messaging.
final useWebSocketProvider = StateProvider<bool>((ref) => true);

/// The main chat state provider managing messages and communication mode.
final chatProvider =
    StateNotifierProvider<ChatNotifier, ChatState>((ref) {
  return ChatNotifier(ref);
});

/// Represents a pending message awaiting retry.
class PendingMessage {
  const PendingMessage({
    required this.content,
    required this.enqueuedAt,
    this.retryCount = 0,
  });

  final String content;
  final DateTime enqueuedAt;
  final int retryCount;

  PendingMessage copyWith({int? retryCount}) {
    return PendingMessage(
      content: content,
      enqueuedAt: enqueuedAt,
      retryCount: retryCount ?? this.retryCount,
    );
  }
}

/// Queue for messages that could not be sent due to connectivity issues.
class MessageQueue {
  final List<PendingMessage> _queue = [];

  /// Adds a message to the retry queue.
  void enqueue(PendingMessage message) {
    _queue.add(message);
  }

  /// Attempts to resend all pending messages via WebSocket.
  Future<void> retryAll(WebSocketService ws) async {
    final pending = List<PendingMessage>.from(_queue);
    _queue.clear();
    for (final msg in pending) {
      try {
        ws.sendMessage(msg.content);
      } catch (_) {
        // Re-enqueue if still failing
        _queue.add(msg.copyWith(retryCount: msg.retryCount + 1));
      }
    }
  }

  /// Returns true if there are pending messages in the queue.
  bool get hasPending => _queue.isNotEmpty;

  /// Returns the number of pending messages.
  int get length => _queue.length;

  /// Returns a copy of the pending messages list.
  List<PendingMessage> get messages => List.unmodifiable(_queue);
}

/// Holds the current state of the chat.
class ChatState {
  const ChatState({
    this.messages = const [],
    this.conversationId,
    this.isLoading = false,
    this.error,
    this.isWebSocketConnected = false,
    this.personalityMode = 'nerd',
    this.retryQueue,
    this.resolvingApprovalIds = const {},
    this.liveToolSteps = const [],
  });

  /// Messages in the conversation. Max 500, chronological order.
  final List<ChatMessage> messages;

  /// Current conversation ID.
  final String? conversationId;

  /// Whether we are waiting for a response from the backend.
  final bool isLoading;

  /// Current error message, if any.
  final String? error;

  /// Whether the WebSocket is currently connected.
  final bool isWebSocketConnected;

  /// Current personality mode: "nerd", "scientist", or "mixed".
  final String personalityMode;

  /// Queue of messages awaiting retry.
  final MessageQueue? retryQueue;

  /// Approval IDs currently being confirmed or rejected over HTTP.
  final Set<String> resolvingApprovalIds;

  /// Real-time tool execution steps streamed during the current agent turn.
  final List<Map<String, dynamic>> liveToolSteps;

  ChatState copyWith({
    List<ChatMessage>? messages,
    String? conversationId,
    bool? isLoading,
    String? error,
    bool? isWebSocketConnected,
    String? personalityMode,
    MessageQueue? retryQueue,
    Set<String>? resolvingApprovalIds,
    List<Map<String, dynamic>>? liveToolSteps,
  }) {
    return ChatState(
      messages: messages ?? this.messages,
      conversationId: conversationId ?? this.conversationId,
      isLoading: isLoading ?? this.isLoading,
      error: error,
      isWebSocketConnected: isWebSocketConnected ?? this.isWebSocketConnected,
      personalityMode: personalityMode ?? this.personalityMode,
      retryQueue: retryQueue ?? this.retryQueue,
      resolvingApprovalIds: resolvingApprovalIds ?? this.resolvingApprovalIds,
      liveToolSteps: liveToolSteps ?? this.liveToolSteps,
    );
  }
}

/// Maximum number of messages kept in memory.
const int _maxMessages = 500;

/// Number of messages loaded per page (REST).
const int _messagesPerPage = 50;

/// Response timeout duration in seconds.
const int _responseTimeoutSeconds = 30;

/// Default maximum message length in characters (configurable 8,000–16,000, RF-08).
const int _defaultMaxMessageLength = 12000;

/// Manages chat messages, switching between WebSocket and HTTP communication.
///
/// Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.9, 2.10, 4.1
class ChatNotifier extends StateNotifier<ChatState> {
  ChatNotifier(this._ref) : super(ChatState(retryQueue: MessageQueue())) {
    _listenToWebSocket();
  }

  final Ref _ref;
  StreamSubscription<Map<String, dynamic>>? _wsSubscription;
  StreamSubscription<WebSocketConnectionState>? _connectionSubscription;

  /// Timer for the 30-second response timeout.
  Timer? _responseTimeout;

  /// Cursor for pagination (timestamp or ID of oldest loaded message).
  String? _oldestMessageCursor;

  /// Whether there are more older messages to load.
  bool _hasMoreOlderMessages = true;

  /// Tracks whether an incremental WebSocket streaming response is active.
  bool _isStreamingMessage = false;

  /// Accumulates `approval_required` events received mid-stream before `done`.
  final List<Map<String, dynamic>> _pendingStreamApprovals = [];

  /// In-memory LRU cache of the last 10 opened conversations for instant context switching.
  static const int _maxCachedConversations = 10;
  final Map<String, List<ChatMessage>> _conversationCache = {};

  void _cacheCurrentConversation() {
    final cid = state.conversationId;
    if (cid == null || cid.isEmpty || state.messages.isEmpty) return;
    _conversationCache.remove(cid);
    _conversationCache[cid] = List<ChatMessage>.from(state.messages);
    while (_conversationCache.length > _maxCachedConversations) {
      _conversationCache.remove(_conversationCache.keys.first);
    }
  }

  /// Validates whether a message text is acceptable for sending.
  ///
  /// Returns true if text.trim() has between 1 and configurable max chars (default 12,000).
  bool isValidMessage(String text, {int? maxLength}) {
    final trimmed = text.trim();
    final limit = maxLength ?? _currentMaxChars();
    return trimmed.isNotEmpty && trimmed.length <= limit;
  }

  int _currentMaxChars() {
    try {
      return _ref.read(agentStateProvider).settings.composerMaxChars;
    } catch (_) {
      return _defaultMaxMessageLength;
    }
  }

  /// Manually switches Hermione's personality mode from the unified header dropdown
  /// or desktop tray/overlay context menu.
  void setPersonalityMode(String mode) {
    if (mode != 'nerd' && mode != 'scientist' && mode != 'mixed') return;
    state = state.copyWith(personalityMode: mode);
    DesktopBridge.setPersonalityMode(mode);
  }

  void _notifyAgentState(
    String nextState, {
    String? mood,
    String source = 'agent',
    String bubbleText = '',
    bool force = false,
  }) {
    try {
      _ref.read(agentStateProvider.notifier).transition(
            nextState,
            mood: mood,
            source: source,
            bubbleText: bubbleText,
            force: force,
          );
    } catch (_) {}
  }

  void _applyResponseMood(Map<String, dynamic> data, String content) {
    try {
      final preview = content.length > 110
          ? '${content.substring(0, 110)}...'
          : content;
      _ref.read(agentStateProvider.notifier).applyMoodFromResponse(
            data['mood'] as String?,
            bubbleText: preview,
          );
    } catch (_) {}
  }

  /// Connects to WebSocket with the given JWT token.
  Future<void> connectWebSocket(String token) async {
    final wsService = _ref.read(webSocketServiceProvider);
    await wsService.connect(token);
  }

  /// Disconnects from WebSocket.
  Future<void> disconnectWebSocket() async {
    final wsService = _ref.read(webSocketServiceProvider);
    await wsService.disconnect();
    state = state.copyWith(isWebSocketConnected: false);
  }

  /// Sends a message. Validates text (1-2000 chars after trim).
  /// Adds user message locally immediately (< 100ms).
  /// If WebSocket connected: sends via WS and starts 30s timeout.
  /// Otherwise: sends via HTTP POST.
  ///
  /// Validates: Requirements 2.1, 2.2, 2.4, 2.5, 11.1
  Future<void> sendMessage(String text) async {
    final trimmed = text.trim();

    // Validate message length (1-2000 chars)
    if (!isValidMessage(text)) {
      return;
    }

    // Add user message locally immediately (< 100ms requirement)
    final userMessage = ChatMessage.user(trimmed);
    final updatedMessages = [...state.messages, userMessage];
    state = state.copyWith(
      messages: updatedMessages,
      isLoading: true,
      error: null,
    );
    _notifyAgentState(
      'thinking',
      source: 'user',
      bubbleText: 'Pensando na melhor resposta...',
      force: true,
    );

    // Enforce message limit after adding user message
    _enforceMessageLimit();

    final useWs = _ref.read(useWebSocketProvider);
    final wsService = _ref.read(webSocketServiceProvider);

    if (useWs && wsService.isConnected) {
      _sendViaWebSocket(trimmed);
    } else {
      await _sendViaHttp(trimmed);
    }
  }

  /// Sends a camera photo or file attachment (PDF, Excel, CSV, text, image)
  /// with an optional text caption to `/api/v1/conversation/attachment`.
  Future<void> sendMessageWithAttachment({
    required Uint8List bytes,
    required String filename,
    required String attachmentType,
    String caption = '',
  }) async {
    final trimmedCaption = caption.trim();
    final displayText = trimmedCaption.isNotEmpty
        ? trimmedCaption
        : (attachmentType == 'image'
            ? 'Foto enviada para análise'
            : 'Arquivo anexado: $filename');

    final userMessage = ChatMessage.user(
      displayText,
      attachmentName: filename,
      attachmentType: attachmentType,
      attachmentBytes: attachmentType == 'image' ? bytes : null,
    );

    state = state.copyWith(
      messages: [...state.messages, userMessage],
      isLoading: true,
      error: null,
    );
    _enforceMessageLimit();

    try {
      final dio = _createDio();
      final formData = FormData.fromMap({
        'file': MultipartFile.fromBytes(bytes, filename: filename),
        'content': trimmedCaption,
        if (state.conversationId != null)
          'conversation_id': state.conversationId,
      });

      final response = await dio.post(
        ApiConfig.attachmentPath,
        data: formData,
        options: Options(
          receiveTimeout: const Duration(seconds: 90),
          sendTimeout: const Duration(seconds: 60),
          headers: {'Content-Type': 'multipart/form-data'},
        ),
      );

      final data = response.data as Map<String, dynamic>;
      final assistantMessage = ChatMessage(
        content:
            data['content'] as String? ?? data['response'] as String? ?? '',
        role: 'assistant',
        conversationId: data['conversation_id'] as String?,
        intent: data['intent'] as String?,
        timestamp: DateTime.now(),
        personalityMode: data['personality_mode'] as String?,
        pendingApprovals: _parseMapList(data['pending_approvals']),
        toolCalls: _parseMapList(data['tool_calls']),
      );

      state = state.copyWith(
        messages: [...state.messages, assistantMessage],
        conversationId:
            data['conversation_id'] as String? ?? state.conversationId,
        isLoading: false,
      );

      _updatePersonalityMode(data);
      _enforceMessageLimit();
    } on DioException catch (e) {
      final detail = e.response?.data is Map
          ? ((e.response!.data as Map)['detail'] as String? ??
              (e.response!.data as Map)['message'] as String?)
          : null;
      state = state.copyWith(
        isLoading: false,
        error: detail ?? _extractDioError(e),
      );
    } catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: 'Erro ao enviar anexo: $e',
      );
    }
  }

  /// Loads the most recent 50 messages via REST API.
  /// If cached messages are already displayed, revalidates silently in background.
  Future<void> loadRecentMessages() async {
    final targetConversationId = state.conversationId;
    if (targetConversationId == null) return;

    final hasCached = state.messages.isNotEmpty;
    if (!hasCached) {
      state = state.copyWith(isLoading: true, error: null);
    }

    try {
      final dio = _createDio();
      final response = await dio.get(
        '/api/v1/conversation/$targetConversationId/messages',
        queryParameters: {'limit': _messagesPerPage},
      );

      final data = response.data;
      final List<dynamic> messageList =
          data is List ? data : (data['messages'] as List<dynamic>? ?? []);

      final messages = messageList
          .map((json) => ChatMessage.fromJson(json as Map<String, dynamic>))
          .toList();

      // Sort chronologically (oldest first)
      messages.sort((a, b) =>
          (a.timestamp ?? DateTime.now()).compareTo(b.timestamp ?? DateTime.now()));

      // Ignore stale response if user already switched to another conversation
      if (state.conversationId != targetConversationId) {
        _conversationCache.remove(targetConversationId);
        _conversationCache[targetConversationId] = messages;
        return;
      }

      // Update cursor for pagination
      if (messages.isNotEmpty) {
        _oldestMessageCursor =
            messages.first.timestamp?.toIso8601String();
      }
      _hasMoreOlderMessages = messages.length >= _messagesPerPage;

      state = state.copyWith(
        messages: messages,
        isLoading: false,
      );

      _enforceMessageLimit();
      _cacheCurrentConversation();
    } on DioException catch (e) {
      if (state.conversationId == targetConversationId) {
        state = state.copyWith(
          isLoading: false,
          error: hasCached ? null : _extractDioError(e),
        );
      }
    } catch (e) {
      if (state.conversationId == targetConversationId) {
        state = state.copyWith(
          isLoading: false,
          error: hasCached ? null : 'Erro ao carregar mensagens: $e',
        );
      }
    }
  }

  /// Loads older messages in batches of 50 (pagination).
  /// Prepends them to the existing message list.
  ///
  /// Validates: Requirements 2.9
  Future<void> loadOlderMessages() async {
    if (state.conversationId == null) return;
    if (!_hasMoreOlderMessages) return;
    if (state.isLoading) return;

    state = state.copyWith(isLoading: true, error: null);

    try {
      final dio = _createDio();
      final queryParams = <String, dynamic>{
        'limit': _messagesPerPage,
      };

      if (_oldestMessageCursor != null) {
        queryParams['before'] = _oldestMessageCursor;
      }

      final response = await dio.get(
        '/api/v1/conversation/${state.conversationId}/messages',
        queryParameters: queryParams,
      );

      final data = response.data;
      final List<dynamic> messageList =
          data is List ? data : (data['messages'] as List<dynamic>? ?? []);

      final olderMessages = messageList
          .map((json) => ChatMessage.fromJson(json as Map<String, dynamic>))
          .toList();

      // Sort chronologically (oldest first)
      olderMessages.sort((a, b) =>
          (a.timestamp ?? DateTime.now()).compareTo(b.timestamp ?? DateTime.now()));

      // Update pagination state
      if (olderMessages.isNotEmpty) {
        _oldestMessageCursor =
            olderMessages.first.timestamp?.toIso8601String();
      }
      _hasMoreOlderMessages = olderMessages.length >= _messagesPerPage;

      // Prepend older messages to existing list
      final combined = [...olderMessages, ...state.messages];
      state = state.copyWith(
        messages: combined,
        isLoading: false,
      );

      _enforceMessageLimit();
    } on DioException catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: _extractDioError(e),
      );
    } catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: 'Erro ao carregar mensagens anteriores: $e',
      );
    }
  }

  /// Ensures the message list never exceeds 500 messages.
  /// Removes the oldest messages when the limit is reached.
  ///
  /// Validates: Requirements 2.9
  void _enforceMessageLimit() {
    if (state.messages.length > _maxMessages) {
      state = state.copyWith(
        messages: state.messages.sublist(state.messages.length - _maxMessages),
      );
    }
  }

  /// Updates the personalityMode from incoming message data.
  /// Only updates if the data contains a valid personality_mode field.
  ///
  /// Validates: Requirements 4.1
  void _updatePersonalityMode(Map<String, dynamic> data) {
    if (data.containsKey('personality_mode')) {
      final mode = data['personality_mode'] as String?;
      if (mode != null &&
          (mode == 'nerd' || mode == 'scientist' || mode == 'mixed')) {
        state = state.copyWith(personalityMode: mode);
      }
    }
  }

  /// Starts a 30-second response timeout timer.
  /// If the timer fires, sets isLoading=false and shows timeout error.
  ///
  /// Validates: Requirements 2.4, 2.5
  void _startResponseTimeout() {
    _cancelResponseTimeout();
    _responseTimeout = Timer(
      const Duration(seconds: _responseTimeoutSeconds),
      () {
        if (mounted) {
          state = state.copyWith(
            isLoading: false,
            error: 'Timeout: sem resposta',
          );
          _notifyAgentState(
            'sad',
            mood: 'sad',
            source: 'timeout',
            bubbleText: 'Ops, demorou demais para responder.',
            force: true,
          );
        }
      },
    );
  }

  /// Cancels the response timeout timer if active.
  void _cancelResponseTimeout() {
    _responseTimeout?.cancel();
    _responseTimeout = null;
  }

  /// Sends a message via WebSocket (with token streaming), falling back to HTTP on send error.
  void _sendViaWebSocket(String text) {
    try {
      final wsService = _ref.read(webSocketServiceProvider);
      wsService.sendMessage(text);
      // Start 30s timeout for response
      _startResponseTimeout();
    } catch (_) {
      _sendViaHttp(text);
    }
  }

  /// Sends a message via HTTP POST and waits for the response.
  Future<void> _sendViaHttp(String text) async {
    try {
      final dio = _createDio();

      final response = await dio.post(
        ApiConfig.messagePath,
        data: {
          'content': text,
          if (state.conversationId != null)
            'conversation_id': state.conversationId,
        },
      );

      final data = response.data as Map<String, dynamic>;
      final assistantMessage = ChatMessage(
        content:
            data['response'] as String? ?? data['content'] as String? ?? '',
        role: 'assistant',
        conversationId: data['conversation_id'] as String?,
        intent: data['intent'] as String?,
        timestamp: DateTime.now(),
        personalityMode: data['personality_mode'] as String?,
        pendingApprovals: _parseMapList(data['pending_approvals']),
        toolCalls: _parseMapList(data['tool_calls']),
      );

      state = state.copyWith(
        messages: [...state.messages, assistantMessage],
        conversationId:
            data['conversation_id'] as String? ?? state.conversationId,
        isLoading: false,
      );

      // Update personality mode from HTTP response
      _updatePersonalityMode(data);
      _applyResponseMood(data, assistantMessage.content);
      _enforceMessageLimit();
      _cacheCurrentConversation();
    } on DioException catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: _extractDioError(e),
      );
      _notifyAgentState(
        'sad',
        mood: 'sad',
        source: 'error',
        bubbleText: 'Erro de conexão com o servidor.',
        force: true,
      );
    } catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: 'Erro inesperado: $e',
      );
      _notifyAgentState(
        'sad',
        mood: 'sad',
        source: 'error',
        bubbleText: 'Algo inesperado aconteceu.',
        force: true,
      );
    }
  }

  /// Confirms or rejects a paused external action (Human-in-the-Loop).
  Future<void> decideApproval(
    String approvalId, {
    required bool approve,
  }) async {
    if (state.resolvingApprovalIds.contains(approvalId)) return;

    state = state.copyWith(
      resolvingApprovalIds: {...state.resolvingApprovalIds, approvalId},
      error: null,
    );

    try {
      final dio = _createDio();
      final endpoint = approve
          ? ApiConfig.approveActionPath(approvalId)
          : ApiConfig.rejectActionPath(approvalId);
      final response = await dio.post(endpoint);
      final data = response.data is Map
          ? Map<String, dynamic>.from(response.data as Map)
          : <String, dynamic>{};

      final updatedApproval = data['approval'] is Map
          ? Map<String, dynamic>.from(data['approval'] as Map)
          : <String, dynamic>{
              'id': approvalId,
              'status': approve ? 'executed' : 'rejected',
            };
      final feedbackText = (data['message'] as String?)?.trim() ??
          (approve
              ? 'Ação confirmada e executada!'
              : 'Ação cancelada! Nada foi executado.');

      final updatedMessages = state.messages.map((msg) {
        if (msg.pendingApprovals.isEmpty) return msg;
        final replaced = msg.pendingApprovals.map((item) {
          if (item['id']?.toString() == approvalId) {
            return {...item, ...updatedApproval};
          }
          return item;
        }).toList();
        return msg.copyWith(pendingApprovals: replaced);
      }).toList();

      if (feedbackText.isNotEmpty) {
        updatedMessages.add(
          ChatMessage(
            content: feedbackText,
            role: 'assistant',
            conversationId: state.conversationId,
            timestamp: DateTime.now(),
            personalityMode: state.personalityMode,
          ),
        );
      }

      final nextResolving = Set<String>.from(state.resolvingApprovalIds)
        ..remove(approvalId);
      state = state.copyWith(
        messages: updatedMessages,
        resolvingApprovalIds: nextResolving,
      );
      _enforceMessageLimit();
    } on DioException catch (e) {
      final nextResolving = Set<String>.from(state.resolvingApprovalIds)
        ..remove(approvalId);
      final detail = e.response?.data is Map
          ? ((e.response!.data as Map)['detail'] as String? ??
              (e.response!.data as Map)['message'] as String?)
          : null;
      state = state.copyWith(
        resolvingApprovalIds: nextResolving,
        error: detail ?? _extractDioError(e),
      );
    } catch (e) {
      final nextResolving = Set<String>.from(state.resolvingApprovalIds)
        ..remove(approvalId);
      state = state.copyWith(
        resolvingApprovalIds: nextResolving,
        error: 'Erro ao processar confirmação: $e',
      );
    }
  }

  /// Adds an incoming message from WebSocket (used by external callers).
  void addIncomingMessage(Map<String, dynamic> data) {
    _handleIncomingMessage(data);
  }

  /// Sets the conversation ID (restoring immediately from 10-slot LRU cache when available).
  void setConversationId(String conversationId) {
    if (state.conversationId == conversationId) return;
    _cacheCurrentConversation();
    _cancelResponseTimeout();
    _isStreamingMessage = false;

    final cached = _conversationCache.remove(conversationId);
    if (cached != null) {
      _conversationCache[conversationId] = cached;
      _oldestMessageCursor =
          cached.isNotEmpty ? cached.first.timestamp?.toIso8601String() : null;
      _hasMoreOlderMessages = cached.length >= _messagesPerPage;
      state = state.copyWith(
        conversationId: conversationId,
        messages: List<ChatMessage>.from(cached),
        isLoading: false,
        error: null,
        liveToolSteps: const [],
      );
    } else {
      _oldestMessageCursor = null;
      _hasMoreOlderMessages = true;
      state = state.copyWith(
        conversationId: conversationId,
        messages: const [],
        isLoading: false,
        error: null,
        liveToolSteps: const [],
      );
    }
  }

  /// Clears all messages and resets conversation state.
  void clearMessages() {
    _cacheCurrentConversation();
    _cancelResponseTimeout();
    _oldestMessageCursor = null;
    _hasMoreOlderMessages = true;
    state = ChatState(retryQueue: MessageQueue());
  }

  /// Dismisses the current error.
  void dismissError() {
    state = state.copyWith(error: null);
  }

  /// Whether there are more older messages available for loading.
  bool get hasMoreOlderMessages => _hasMoreOlderMessages;

  /// Listens to WebSocket messages and connection state.
  void _listenToWebSocket() {
    final wsService = _ref.read(webSocketServiceProvider);

    _wsSubscription = wsService.messages.listen(_handleIncomingMessage);

    _connectionSubscription = wsService.connectionState.listen((connState) {
      final isConnected = connState == WebSocketConnectionState.connected;
      state = state.copyWith(isWebSocketConnected: isConnected);

      // Retry pending messages when reconnected
      if (isConnected && state.retryQueue != null && state.retryQueue!.hasPending) {
        state.retryQueue!.retryAll(wsService);
      }
    });
  }

  /// Handles an incoming WebSocket message (supports both streaming and single-frame):
  /// - `type == "start"`: prepares streaming metadata (conversationId, personalityMode)
  /// - `type == "chunk"`: appends incremental token delta to the live assistant message
  /// - `type == "done"`: finalizes the streamed message and stops loading indicator
  /// - legacy frame (no `type`): appends full assistant message immediately
  void _handleIncomingMessage(Map<String, dynamic> data) {
    final eventType = data['type'] as String?;

    if (eventType == 'start') {
      _isStreamingMessage = false;
      _pendingStreamApprovals.clear();
      state = state.copyWith(
        conversationId:
            data['conversation_id'] as String? ?? state.conversationId,
        liveToolSteps: const [],
      );
      _updatePersonalityMode(data);
      return;
    }

    if (eventType == 'tool_call') {
      _startResponseTimeout();
      final tool = data['tool'];
      if (tool is Map) {
        final step = Map<String, dynamic>.from(tool);
        step['tool_name'] = step['tool_name'] ?? step['name'] ?? 'tool';
        step['status'] = 'running';
        final label = (step['display_name'] ?? step['tool_name']).toString();
        _notifyAgentState(
          'typing',
          source: 'tool',
          bubbleText: '$label...',
          force: true,
        );
        state = state.copyWith(
          liveToolSteps: [...state.liveToolSteps, step],
        );
      }
      return;
    }

    if (eventType == 'tool_result') {
      _startResponseTimeout();
      final tool = data['tool'];
      if (tool is Map) {
        final resultStep = Map<String, dynamic>.from(tool);
        final targetName =
            (resultStep['tool_name'] ?? resultStep['name'])?.toString();
        final updated = List<Map<String, dynamic>>.from(state.liveToolSteps);
        final runningIndex = updated.lastIndexWhere(
          (item) =>
              item['status'] == 'running' &&
              (item['tool_name'] ?? item['name'])?.toString() == targetName,
        );
        if (runningIndex >= 0) {
          updated[runningIndex] = {...updated[runningIndex], ...resultStep};
        } else {
          updated.add(resultStep);
        }
        state = state.copyWith(liveToolSteps: updated);
      }
      return;
    }

    if (eventType == 'approval_required') {
      _startResponseTimeout();
      final approval = data['approval'];
      if (approval is Map) {
        _pendingStreamApprovals.add(Map<String, dynamic>.from(approval));
      }
      return;
    }

    if (eventType == 'chunk') {
      // Reset response timeout while chunks are actively flowing
      _startResponseTimeout();
      _notifyAgentState('typing', source: 'stream');
      final delta = data['delta'] as String? ?? '';
      if (delta.isEmpty) return;

      final current = List<ChatMessage>.from(state.messages);
      if (_isStreamingMessage &&
          current.isNotEmpty &&
          current.last.role == 'assistant') {
        final prev = current.last;
        current[current.length - 1] = ChatMessage(
          content: prev.content + delta,
          role: 'assistant',
          conversationId:
              data['conversation_id'] as String? ?? prev.conversationId,
          intent: data['intent'] as String? ?? prev.intent,
          personalityMode:
              data['personality_mode'] as String? ?? prev.personalityMode,
          timestamp: prev.timestamp,
        );
      } else {
        _isStreamingMessage = true;
        current.add(
          ChatMessage(
            content: delta,
            role: 'assistant',
            conversationId:
                data['conversation_id'] as String? ?? state.conversationId,
            intent: data['intent'] as String?,
            personalityMode: data['personality_mode'] as String?,
            timestamp: DateTime.now(),
          ),
        );
      }

      state = state.copyWith(
        messages: current,
        conversationId:
            data['conversation_id'] as String? ?? state.conversationId,
      );
      _updatePersonalityMode(data);
      _enforceMessageLimit();
      return;
    }

    // Cancel the response timeout (final response received)
    _cancelResponseTimeout();

    var finalMessage = ChatMessage.fromWebSocket(data);
    if (finalMessage.toolCalls.isEmpty && state.liveToolSteps.isNotEmpty) {
      finalMessage = finalMessage.copyWith(
        toolCalls: List<Map<String, dynamic>>.from(state.liveToolSteps),
      );
    }
    if (_pendingStreamApprovals.isNotEmpty) {
      final merged = <Map<String, dynamic>>[...finalMessage.pendingApprovals];
      final existingIds = merged.map((a) => a['id']?.toString()).toSet();
      for (final item in _pendingStreamApprovals) {
        final itemId = item['id']?.toString();
        if (itemId == null || !existingIds.contains(itemId)) {
          merged.add(item);
        }
      }
      finalMessage = finalMessage.copyWith(pendingApprovals: merged);
      _pendingStreamApprovals.clear();
    }
    final List<ChatMessage> updatedMessages;
    if (eventType == 'done' &&
        _isStreamingMessage &&
        state.messages.isNotEmpty &&
        state.messages.last.role == 'assistant') {
      updatedMessages = List<ChatMessage>.from(state.messages);
      updatedMessages[updatedMessages.length - 1] = finalMessage;
    } else {
      updatedMessages = [...state.messages, finalMessage];
    }
    _isStreamingMessage = false;

    state = state.copyWith(
      messages: updatedMessages,
      conversationId:
          data['conversation_id'] as String? ?? state.conversationId,
      isLoading: false,
      liveToolSteps: const [],
    );

    // Update personality mode from received message
    _updatePersonalityMode(data);
    _applyResponseMood(data, finalMessage.content);

    // Enforce message limit & update LRU cache
    _enforceMessageLimit();
    _cacheCurrentConversation();
  }

  List<Map<String, dynamic>> _parseMapList(dynamic raw) {
    if (raw is! List) return const [];
    return raw
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item))
        .toList();
  }

  /// Creates a configured Dio instance with auth token.
  Dio _createDio() {
    final authState = _ref.read(authProvider);
    final token = authState.token;

    return Dio(BaseOptions(
      baseUrl: ApiConfig.baseUrl,
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 30),
      headers: {
        'Content-Type': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      },
    ));
  }

  /// Extracts a user-friendly error message from a DioException.
  String _extractDioError(DioException e) {
    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.receiveTimeout) {
      return 'Timeout: servidor não respondeu';
    }
    if (e.response?.data is Map) {
      return (e.response!.data as Map)['message'] as String? ??
          'Erro de conexão';
    }
    return 'Erro de conexão: ${e.message}';
  }

  @override
  void dispose() {
    _cancelResponseTimeout();
    _wsSubscription?.cancel();
    _connectionSubscription?.cancel();
    super.dispose();
  }
}
