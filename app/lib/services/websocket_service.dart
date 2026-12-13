import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:web_socket_channel/web_socket_channel.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Connection states for the WebSocket.
enum WebSocketConnectionState {
  /// Successfully connected and ready for communication.
  connected,

  /// Disconnected from the server.
  disconnected,

  /// Attempting to reconnect after a disconnect.
  reconnecting,

  /// An error occurred during connection or communication.
  error,
}

/// Exception thrown when attempting to send on an unconnected WebSocket.
class WebSocketNotConnectedException implements Exception {
  @override
  String toString() =>
      'WebSocket is not connected. Call connect() before sending messages.';
}

/// WebSocket service for real-time bidirectional communication with the Hermione backend.
///
/// Connects to /api/v1/conversation/ws with JWT authentication via query parameter.
/// Implements auto-reconnect with exponential backoff on disconnect (1s, 2s, 4s, max 30s).
class WebSocketService {
  WebSocketService({
    String? host,
    Duration connectTimeout = const Duration(seconds: 10),
  })  : _host = host ?? Uri.parse(ApiConfig.wsUrl).authority,
        _connectTimeout = connectTimeout;

  final String _host;
  final Duration _connectTimeout;

  WebSocketChannel? _channel;
  StreamSubscription? _subscription;
  String? _token;

  bool _isConnected = false;
  bool _shouldReconnect = true;
  int _reconnectAttempts = 0;
  Timer? _reconnectTimer;

  static const int _maxBackoffSeconds = 30;
  static const int _initialBackoffSeconds = 1;
  static const int _maxReconnectAttempts = 5;

  final StreamController<Map<String, dynamic>> _messageController =
      StreamController<Map<String, dynamic>>.broadcast();

  final StreamController<WebSocketConnectionState> _connectionStateController =
      StreamController<WebSocketConnectionState>.broadcast();

  /// Stream of incoming messages from the WebSocket.
  /// Messages are decoded JSON objects: {content, conversation_id, intent}.
  Stream<Map<String, dynamic>> get messages => _messageController.stream;

  /// Stream of connection state changes.
  Stream<WebSocketConnectionState> get connectionState =>
      _connectionStateController.stream;

  /// Whether the WebSocket is currently connected.
  bool get isConnected => _isConnected;

  /// Connects to the WebSocket endpoint with the given JWT token.
  ///
  /// The token is passed as a query parameter:
  /// ws://host:8000/api/v1/conversation/ws?token={jwt}
  ///
  /// Uses ws:// for development and wss:// for production (controlled by ApiConfig).
  Future<void> connect(String token) async {
    _token = token;
    _shouldReconnect = true;
    _reconnectAttempts = 0;
    await _establishConnection();
  }

  /// Sends a text message over the WebSocket connection.
  ///
  /// Throws [WebSocketNotConnectedException] if not connected.
  void sendMessage(String content) {
    if (_channel == null || !_isConnected) {
      throw WebSocketNotConnectedException();
    }
    _channel!.sink.add(jsonEncode({'content': content, 'stream': true}));
  }

  /// Disconnects from the WebSocket and stops reconnection attempts.
  Future<void> disconnect() async {
    _shouldReconnect = false;
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    await _closeConnection();
  }

  /// Disposes of all resources. Call this when the service is no longer needed.
  Future<void> dispose() async {
    await disconnect();
    await _messageController.close();
    await _connectionStateController.close();
  }

  // --- Private implementation ---

  Future<void> _establishConnection() async {
    WebSocketChannel? pendingChannel;
    try {
      final scheme = ApiConfig.wsUrl.startsWith('wss') ? 'wss' : 'ws';
      final uri = Uri.parse(
        '$scheme://$_host${ApiConfig.wsPath}?token=$_token&stream=true',
      );

      pendingChannel = WebSocketChannel.connect(uri);

      // Wait for connection to be ready (bounded by connectTimeout, default 10s)
      await pendingChannel.ready.timeout(_connectTimeout);

      if (!_shouldReconnect) {
        unawaited(pendingChannel.sink.close().catchError((_) {}));
        return;
      }

      _channel = pendingChannel;
      _isConnected = true;
      _reconnectAttempts = 0;
      _emitState(WebSocketConnectionState.connected);

      _subscription = _channel!.stream.listen(
        _onMessage,
        onError: _onError,
        onDone: _onDone,
      );
    } catch (e) {
      _channel = null;
      _isConnected = false;
      if (pendingChannel != null) {
        unawaited(pendingChannel.sink.close().catchError((_) {}));
      }
      _emitState(WebSocketConnectionState.error);
      _scheduleReconnect();
    }
  }

  void _onMessage(dynamic data) {
    try {
      final Map<String, dynamic> message;
      if (data is String) {
        message = jsonDecode(data) as Map<String, dynamic>;
      } else {
        // Binary data — attempt to decode as UTF-8 JSON
        message = jsonDecode(String.fromCharCodes(data as List<int>))
            as Map<String, dynamic>;
      }
      _messageController.add(message);
    } catch (e) {
      // If message can't be parsed, emit as raw content
      _messageController.add({'content': data.toString(), 'raw': true});
    }
  }

  void _onError(dynamic error) {
    _isConnected = false;
    _emitState(WebSocketConnectionState.error);
    _scheduleReconnect();
  }

  void _onDone() {
    _isConnected = false;
    _emitState(WebSocketConnectionState.disconnected);
    _scheduleReconnect();
  }

  Future<void> _closeConnection() async {
    _isConnected = false;
    await _subscription?.cancel();
    _subscription = null;

    try {
      await _channel?.sink.close().timeout(const Duration(seconds: 2));
    } catch (_) {
      // Ignore errors or timeouts on close
    }
    _channel = null;
    _emitState(WebSocketConnectionState.disconnected);
  }

  /// Schedules a reconnection attempt with exponential backoff.
  ///
  /// Backoff pattern: 1s, 2s, 4s, 8s, 16s (capped at [_maxBackoffSeconds]).
  /// After [_maxReconnectAttempts] consecutive failures, emits [WebSocketConnectionState.error]
  /// and stops reconnecting.
  void _scheduleReconnect() {
    if (!_shouldReconnect || _token == null) return;

    if (_reconnectAttempts >= _maxReconnectAttempts) {
      _shouldReconnect = false;
      _emitState(WebSocketConnectionState.error);
      return;
    }

    _reconnectTimer?.cancel();
    _emitState(WebSocketConnectionState.reconnecting);

    final backoffSeconds = min(
      _initialBackoffSeconds * pow(2, _reconnectAttempts).toInt(),
      _maxBackoffSeconds,
    );
    _reconnectAttempts++;

    _reconnectTimer = Timer(Duration(seconds: backoffSeconds), () async {
      if (_shouldReconnect && _token != null) {
        await _closeConnection();
        await _establishConnection();
      }
    });
  }

  void _emitState(WebSocketConnectionState state) {
    if (!_connectionStateController.isClosed) {
      _connectionStateController.add(state);
    }
  }
}
