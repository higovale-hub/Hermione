import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/models/chat_message.dart';
import 'package:Hermione_app/models/device.dart';
import 'package:Hermione_app/models/notification_preferences.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/providers/device_provider.dart';
import 'package:Hermione_app/providers/notification_provider.dart';
import 'package:Hermione_app/services/auth_service.dart';
import 'package:Hermione_app/services/device_service.dart';
import 'package:Hermione_app/services/websocket_service.dart';

// =============================================================================
// Fake Services
// =============================================================================

/// Fake WebSocket service for integration tests.
class FakeWebSocketService extends WebSocketService {
  FakeWebSocketService() : super(host: 'fake-host');

  final StreamController<Map<String, dynamic>> _fakeMessageController =
      StreamController<Map<String, dynamic>>.broadcast();
  final StreamController<WebSocketConnectionState> _fakeConnectionController =
      StreamController<WebSocketConnectionState>.broadcast();

  final List<String> sentMessages = [];
  bool _fakeIsConnected = false;

  @override
  Stream<Map<String, dynamic>> get messages => _fakeMessageController.stream;

  @override
  Stream<WebSocketConnectionState> get connectionState =>
      _fakeConnectionController.stream;

  @override
  bool get isConnected => _fakeIsConnected;

  @override
  Future<void> connect(String token) async {
    _fakeIsConnected = true;
    _fakeConnectionController.add(WebSocketConnectionState.connected);
  }

  @override
  void sendMessage(String content) {
    if (!_fakeIsConnected) {
      throw WebSocketNotConnectedException();
    }
    sentMessages.add(content);
  }

  @override
  Future<void> disconnect() async {
    _fakeIsConnected = false;
    _fakeConnectionController.add(WebSocketConnectionState.disconnected);
  }

  /// Simulates receiving a message from the backend.
  void simulateIncomingMessage(Map<String, dynamic> data) {
    _fakeMessageController.add(data);
  }

  @override
  Future<void> dispose() async {
    await _fakeMessageController.close();
    await _fakeConnectionController.close();
  }
}

/// Fake AuthService that succeeds login/register with a mock JWT.
class FakeAuthService extends AuthService {
  FakeAuthService() : super(dio: null, storage: null);

  /// A valid-looking JWT with exp in the future.
  static const fakeToken =
      'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.'
      'eyJzdWIiOiJ1c2VyLTEiLCJlbWFpbCI6InRlc3RAZXhhbXBsZS5jb20iLCJleHAiOjk5OTk5OTk5OTksImlhdCI6MTcwMDAwMDAwMH0.'
      'signature';

  bool loginCalled = false;
  bool shouldFail = false;

  @override
  Future<String> login({
    required String email,
    required String password,
    bool rememberMe = true,
  }) async {
    loginCalled = true;
    if (shouldFail) {
      throw AuthException('Credenciais inválidas.', statusCode: 401);
    }
    return fakeToken;
  }

  @override
  Future<String> register({
    required String email,
    required String password,
    bool rememberMe = true,
  }) async {
    if (shouldFail) {
      throw AuthException('Email já registrado.', statusCode: 409);
    }
    return fakeToken;
  }

  @override
  Future<void> logout() async {}
}

/// Fake DeviceService that can be configured to succeed or fail.
class FakeDeviceService extends DeviceService {
  FakeDeviceService() : super(token: 'fake-token');

  final List<Device> fakeDevices = [];
  Map<String, dynamic> successResponse = {
    'state': {'power': true},
    'status': 'online',
  };
  bool shouldFail = false;
  String failureMessage = 'Erro ao enviar comando.';

  @override
  Future<List<Device>> fetchDevices() async {
    return List<Device>.from(fakeDevices);
  }

  @override
  Future<Map<String, dynamic>> sendCommand(
    String deviceId,
    String action, {
    Map<String, dynamic>? params,
  }) async {
    if (shouldFail) {
      throw DeviceException(failureMessage);
    }
    return successResponse;
  }
}

// =============================================================================
// Integration Tests
// =============================================================================

void main() {
  // ===========================================================================
  // Test 1: Login → Chat → WebSocket Response
  // **Validates: Requirements 1.1, 2.1**
  // ===========================================================================
  group('Integration: Login → Chat → WebSocket Response', () {
    test('full flow: login succeeds, sends message, receives WS response', () async {
      // Arrange
      final fakeAuthService = FakeAuthService();
      final fakeWsService = FakeWebSocketService();

      final container = ProviderContainer(
        overrides: [
          authServiceProvider.overrideWithValue(fakeAuthService),
          webSocketServiceProvider.overrideWithValue(fakeWsService),
          useWebSocketProvider.overrideWith((ref) => true),
        ],
      );

      try {
        // Step 1: Login
        final authNotifier = container.read(authProvider.notifier);
        await authNotifier.login(
          email: 'test@example.com',
          password: 'password1',
        );

        final authState = container.read(authProvider);
        expect(authState.isAuthenticated, isTrue);
        expect(authState.token, equals(FakeAuthService.fakeToken));
        expect(fakeAuthService.loginCalled, isTrue);

        // Step 2: Connect WebSocket (simulating what the app does after login)
        await fakeWsService.connect(authState.token!);
        expect(fakeWsService.isConnected, isTrue);

        // Step 3: Send a chat message
        final chatNotifier = container.read(chatProvider.notifier);
        await chatNotifier.sendMessage('Hello');

        // Verify user message was added locally
        var chatState = container.read(chatProvider);
        expect(chatState.messages.length, equals(1));
        expect(chatState.messages.first.role, equals('user'));
        expect(chatState.messages.first.content, equals('Hello'));
        expect(chatState.isLoading, isTrue);

        // Verify message was sent via WebSocket
        expect(fakeWsService.sentMessages, contains('Hello'));

        // Step 4: Simulate WebSocket response from backend
        // Allow listeners to process
        await Future.delayed(Duration.zero);

        fakeWsService.simulateIncomingMessage({
          'content': 'Hi',
          'personality_mode': 'nerd',
          'conversation_id': 'conv-123',
        });

        // Allow stream processing
        await Future.delayed(Duration.zero);

        // Step 5: Verify final state
        chatState = container.read(chatProvider);
        expect(chatState.messages.length, equals(2));
        expect(chatState.messages[0].role, equals('user'));
        expect(chatState.messages[0].content, equals('Hello'));
        expect(chatState.messages[1].role, equals('assistant'));
        expect(chatState.messages[1].content, equals('Hi'));
        expect(chatState.personalityMode, equals('nerd'));
        expect(chatState.conversationId, equals('conv-123'));
        expect(chatState.isLoading, isFalse);
      } finally {
        container.dispose();
      }
    });

    test('login fails → no chat possible, error displayed', () async {
      final fakeAuthService = FakeAuthService()..shouldFail = true;
      final fakeWsService = FakeWebSocketService();

      final container = ProviderContainer(
        overrides: [
          authServiceProvider.overrideWithValue(fakeAuthService),
          webSocketServiceProvider.overrideWithValue(fakeWsService),
          useWebSocketProvider.overrideWith((ref) => true),
        ],
      );

      try {
        final authNotifier = container.read(authProvider.notifier);
        await authNotifier.login(
          email: 'test@example.com',
          password: 'password1',
        );

        final authState = container.read(authProvider);
        expect(authState.isAuthenticated, isFalse);
        expect(authState.error, isNotNull);
        expect(authState.token, isNull);
      } finally {
        container.dispose();
      }
    });
  });

  // ===========================================================================
  // Test 2: Voice Recording → Transcription → User Message → Response
  // **Validates: Requirements 3.7**
  // ===========================================================================
  group('Integration: Voice Transcription → Chat → Response', () {
    test(
      'transcribed text flows through ChatProvider as user message and receives response',
      () async {
        // This tests the full flow at provider level:
        // VoiceProvider transcribes → ChatProvider.sendMessage(text)
        // → WebSocket sends → Backend responds → message list updated

        final fakeWsService = FakeWebSocketService();

        final container = ProviderContainer(
          overrides: [
            webSocketServiceProvider.overrideWithValue(fakeWsService),
            useWebSocketProvider.overrideWith((ref) => true),
          ],
        );

        try {
          // Connect WebSocket
          await fakeWsService.connect('test-token');

          final chatNotifier = container.read(chatProvider.notifier);

          // Simulate what VoiceProvider does after successful transcription:
          // It calls chatProvider.notifier.sendMessage(transcribedText)
          const transcribedText = 'Qual a previsão do tempo?';
          await chatNotifier.sendMessage(transcribedText);

          // Verify user message from transcription is in the list
          var chatState = container.read(chatProvider);
          expect(chatState.messages.length, equals(1));
          expect(chatState.messages.first.role, equals('user'));
          expect(chatState.messages.first.content, equals(transcribedText));
          expect(chatState.isLoading, isTrue);

          // Verify message was actually sent via WebSocket
          expect(fakeWsService.sentMessages, contains(transcribedText));

          // Simulate backend response via WebSocket
          await Future.delayed(Duration.zero);
          fakeWsService.simulateIncomingMessage({
            'content': 'Hoje terá sol com nuvens.',
            'personality_mode': 'scientist',
            'conversation_id': 'conv-voice-1',
          });
          await Future.delayed(Duration.zero);

          // Verify complete message flow
          chatState = container.read(chatProvider);
          expect(chatState.messages.length, equals(2));
          expect(chatState.messages[0].role, equals('user'));
          expect(chatState.messages[0].content, equals(transcribedText));
          expect(chatState.messages[1].role, equals('assistant'));
          expect(chatState.messages[1].content, equals('Hoje terá sol com nuvens.'));
          expect(chatState.personalityMode, equals('scientist'));
          expect(chatState.isLoading, isFalse);
        } finally {
          container.dispose();
        }
      },
    );
  });

  // ===========================================================================
  // Test 3: Device Command → Confirmation/Rollback
  // **Validates: Requirements 5.2**
  // ===========================================================================
  group('Integration: Device Command → Confirmation/Rollback', () {
    late Device testDevice;

    setUp(() {
      testDevice = const Device(
        id: 'id-001',
        deviceId: 'esp32-001',
        name: 'Luz da Sala',
        type: 'light',
        capabilities: ['on_off', 'brightness'],
        status: 'online',
        state: {'power': false, 'brightness': 50},
      );
    });

    test('command success: pending → confirmed state', () async {
      final fakeService = FakeDeviceService();
      fakeService.fakeDevices.add(testDevice);
      fakeService.successResponse = {
        'state': {'power': true, 'brightness': 100},
        'status': 'online',
      };

      final notifier = DeviceNotifier.withService(service: fakeService);
      await notifier.fetchDevices();

      // Verify initial state
      expect(notifier.state.devices.first.state['power'], equals(false));
      expect(notifier.state.pendingCommands.isEmpty, isTrue);

      // Send command (don't await yet to check intermediate pending state)
      final future = notifier.sendCommand('esp32-001', 'ligar');

      // Pending state should be set synchronously
      expect(
        notifier.state.pendingCommands.containsKey('esp32-001'),
        isTrue,
      );
      expect(notifier.state.pendingCommands['esp32-001'], equals('pending'));

      // Await command completion
      await future;

      // Verified: pending removed, device has confirmed state
      expect(notifier.state.pendingCommands.containsKey('esp32-001'), isFalse);
      expect(notifier.state.devices.first.state['power'], equals(true));
      expect(notifier.state.devices.first.state['brightness'], equals(100));
      expect(notifier.state.devices.first.status, equals('online'));
      expect(notifier.state.error, isNull);

      notifier.dispose();
    });

    test('command failure: pending → rollback to original state', () async {
      final fakeService = FakeDeviceService();
      fakeService.fakeDevices.add(testDevice);
      fakeService.shouldFail = true;
      fakeService.failureMessage = 'Timeout ao enviar comando.';

      final notifier = DeviceNotifier.withService(service: fakeService);
      await notifier.fetchDevices();

      // Verify initial state
      final originalState = notifier.state.devices.first.state;
      expect(originalState['power'], equals(false));

      // Send command
      final future = notifier.sendCommand('esp32-001', 'ligar');

      // Pending state should be set
      expect(
        notifier.state.pendingCommands.containsKey('esp32-001'),
        isTrue,
      );

      // Await command (will fail)
      await future;

      // Verified: pending removed, device reverted to original state
      expect(notifier.state.pendingCommands.containsKey('esp32-001'), isFalse);
      expect(notifier.state.devices.first.state['power'], equals(false));
      expect(notifier.state.devices.first.state['brightness'], equals(50));
      expect(notifier.state.error, isNotNull);
      expect(notifier.state.error, contains('Timeout'));

      notifier.dispose();
    });

    test('multiple commands on same device: handles sequentially', () async {
      final fakeService = FakeDeviceService();
      fakeService.fakeDevices.add(testDevice);
      fakeService.successResponse = {
        'state': {'power': true, 'brightness': 80},
        'status': 'online',
      };

      final notifier = DeviceNotifier.withService(service: fakeService);
      await notifier.fetchDevices();

      // First command
      await notifier.sendCommand('esp32-001', 'ligar');
      expect(notifier.state.devices.first.state['power'], equals(true));

      // Update response for second command
      fakeService.successResponse = {
        'state': {'power': true, 'brightness': 30},
        'status': 'online',
      };

      // Second command
      await notifier.sendCommand('esp32-001', 'ajustar', params: {'brightness': 30});
      expect(notifier.state.devices.first.state['brightness'], equals(30));
      expect(notifier.state.pendingCommands.isEmpty, isTrue);

      notifier.dispose();
    });
  });

  // ===========================================================================
  // Test 4: Notification → Tap → Navigation
  // **Validates: Requirements 7.2**
  // ===========================================================================
  group('Integration: Notification → Tap → Navigation', () {
    test('hermioneMessage notification tap → navigates to /chat', () {
      final notifier = NotificationNotifier(token: 'test-token');

      notifier.handleNotificationTap(
        NotificationCategory.hermioneMessage,
        'message-payload',
      );

      expect(notifier.state.pendingNavigation, equals('/chat'));

      notifier.dispose();
    });

    test('sensorAlert notification tap → navigates to /devices', () {
      final notifier = NotificationNotifier(token: 'test-token');

      notifier.handleNotificationTap(
        NotificationCategory.sensorAlert,
        'sensor-payload',
      );

      expect(notifier.state.pendingNavigation, equals('/devices'));

      notifier.dispose();
    });

    test('routineComplete notification tap → navigates to /routines', () {
      final notifier = NotificationNotifier(token: 'test-token');

      notifier.handleNotificationTap(
        NotificationCategory.routineComplete,
        'routine-payload',
      );

      expect(notifier.state.pendingNavigation, equals('/routines'));

      notifier.dispose();
    });

    test('clearPendingNavigation resets after UI consumes it', () {
      final notifier = NotificationNotifier(token: 'test-token');

      // Tap notification
      notifier.handleNotificationTap(
        NotificationCategory.hermioneMessage,
        'payload',
      );
      expect(notifier.state.pendingNavigation, equals('/chat'));

      // UI navigates and clears
      notifier.clearPendingNavigation();
      expect(notifier.state.pendingNavigation, isNull);

      notifier.dispose();
    });

    test('sequential notification taps update pendingNavigation correctly', () {
      final notifier = NotificationNotifier(token: 'test-token');

      // First tap
      notifier.handleNotificationTap(
        NotificationCategory.sensorAlert,
        'payload-1',
      );
      expect(notifier.state.pendingNavigation, equals('/devices'));

      // Second tap overwrites
      notifier.handleNotificationTap(
        NotificationCategory.routineComplete,
        'payload-2',
      );
      expect(notifier.state.pendingNavigation, equals('/routines'));

      notifier.dispose();
    });
  });
}
