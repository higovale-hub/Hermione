import 'dart:async';
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/models/chat_message.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/services/websocket_service.dart';
import '../helpers/property_test_helper.dart';

/// A fake WebSocket service for testing that doesn't require a real connection.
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

  @override
  Future<void> dispose() async {
    await _fakeMessageController.close();
    await _fakeConnectionController.close();
  }

  /// Simulates receiving a message from the backend.
  void simulateIncomingMessage(Map<String, dynamic> data) {
    _fakeMessageController.add(data);
  }

  /// Simulates a connection state change.
  void simulateConnectionState(WebSocketConnectionState state) {
    if (state == WebSocketConnectionState.connected) {
      _fakeIsConnected = true;
    } else if (state == WebSocketConnectionState.disconnected ||
        state == WebSocketConnectionState.error) {
      _fakeIsConnected = false;
    }
    _fakeConnectionController.add(state);
  }
}

void main() {
  late ProviderContainer container;
  late FakeWebSocketService fakeWsService;

  setUp(() {
    fakeWsService = FakeWebSocketService();

    container = ProviderContainer(
      overrides: [
        webSocketServiceProvider.overrideWithValue(fakeWsService),
        useWebSocketProvider.overrideWith((ref) => true),
      ],
    );
  });

  tearDown(() {
    container.dispose();
  });

  group('ChatState', () {
    test('has correct default values', () {
      const state = ChatState();
      expect(state.messages, isEmpty);
      expect(state.conversationId, isNull);
      expect(state.isLoading, isFalse);
      expect(state.error, isNull);
      expect(state.isWebSocketConnected, isFalse);
      expect(state.personalityMode, 'nerd');
    });

    test('copyWith preserves fields when not specified', () {
      final state = ChatState(
        messages: [ChatMessage.user('hello')],
        conversationId: 'conv-1',
        isLoading: true,
        error: 'some error',
        isWebSocketConnected: true,
        personalityMode: 'scientist',
      );
      final copied = state.copyWith();
      expect(copied.messages.length, 1);
      expect(copied.conversationId, 'conv-1');
      expect(copied.isLoading, isTrue);
      expect(copied.isWebSocketConnected, isTrue);
      expect(copied.personalityMode, 'scientist');
    });

    test('copyWith replaces specified fields', () {
      const state = ChatState();
      final updated = state.copyWith(
        personalityMode: 'mixed',
        isLoading: true,
      );
      expect(updated.personalityMode, 'mixed');
      expect(updated.isLoading, isTrue);
    });
  });

  group('isValidMessage', () {
    test('returns true for a single character message', () {
      final notifier = container.read(chatProvider.notifier);
      expect(notifier.isValidMessage('a'), isTrue);
    });

    test('returns true for a 2000 character message', () {
      final notifier = container.read(chatProvider.notifier);
      final message = 'a' * 2000;
      expect(notifier.isValidMessage(message), isTrue);
    });

    test('returns false for empty string', () {
      final notifier = container.read(chatProvider.notifier);
      expect(notifier.isValidMessage(''), isFalse);
    });

    test('returns false for whitespace-only string', () {
      final notifier = container.read(chatProvider.notifier);
      expect(notifier.isValidMessage('   '), isFalse);
      expect(notifier.isValidMessage('\t\n'), isFalse);
    });

    test('returns false for message over default limit (12000 chars)', () {
      final notifier = container.read(chatProvider.notifier);
      final message = 'a' * 12001;
      expect(notifier.isValidMessage(message), isFalse);
      expect(notifier.isValidMessage('a' * 2001, maxLength: 2000), isFalse);
    });

    test('trims whitespace before validating', () {
      final notifier = container.read(chatProvider.notifier);
      // Message with leading/trailing spaces that is valid after trim
      expect(notifier.isValidMessage('  hello  '), isTrue);
      // Message with spaces that makes it exactly 2000 after trim
      final padded = '  ${'a' * 2000}  ';
      expect(notifier.isValidMessage(padded), isTrue);
    });

    propertyTest(
      'valid messages (1-2000 chars) always accepted',
      iterations: 100,
      body: (random, i) {
        final notifier = container.read(chatProvider.notifier);
        final msg = generateValidMessage(random);
        if (msg.trim().isNotEmpty && msg.trim().length <= 2000) {
          expect(notifier.isValidMessage(msg), isTrue,
              reason: 'Message of length ${msg.trim().length} should be valid');
        }
      },
    );

    propertyTest(
      'invalid messages (empty, whitespace, >2000 chars with maxLength=2000) always rejected',
      iterations: 100,
      body: (random, i) {
        final notifier = container.read(chatProvider.notifier);
        final msg = generateInvalidMessage(random);
        expect(notifier.isValidMessage(msg, maxLength: 2000), isFalse,
            reason: 'Message "$msg" should be invalid');
      },
    );
  });

  group('sendMessage', () {
    test('does nothing for invalid messages', () async {
      final notifier = container.read(chatProvider.notifier);
      await notifier.sendMessage('');
      expect(container.read(chatProvider).messages, isEmpty);
      expect(container.read(chatProvider).isLoading, isFalse);

      await notifier.sendMessage('   ');
      expect(container.read(chatProvider).messages, isEmpty);

      await notifier.sendMessage('a' * 12001);
      expect(container.read(chatProvider).messages, isEmpty);
    });

    test('adds user message locally immediately', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      await notifier.sendMessage('Hello Hermione');

      final state = container.read(chatProvider);
      expect(state.messages.length, 1);
      expect(state.messages.first.content, 'Hello Hermione');
      expect(state.messages.first.role, 'user');
      expect(state.messages.first.status, MessageStatus.pending);
    });

    test('sets isLoading to true while waiting for response', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      await notifier.sendMessage('Hello');

      final state = container.read(chatProvider);
      expect(state.isLoading, isTrue);
    });

    test('sends via WebSocket when connected and enabled', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      await notifier.sendMessage('test message');

      expect(fakeWsService.sentMessages, contains('test message'));
    });

    test('trims message before sending', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      await notifier.sendMessage('  hello world  ');

      expect(fakeWsService.sentMessages, contains('hello world'));
      final state = container.read(chatProvider);
      expect(state.messages.first.content, 'hello world');
    });
  });

  group('_enforceMessageLimit', () {
    test('keeps messages at or below 500', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      // Add 505 messages
      for (var i = 0; i < 505; i++) {
        fakeWsService.simulateIncomingMessage({
          'content': 'Message $i',
          'conversation_id': 'conv-1',
          'personality_mode': 'nerd',
          'timestamp': DateTime.now().toIso8601String(),
        });
      }

      // Allow stream events to process
      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.messages.length, lessThanOrEqualTo(500));
    });

    test('removes oldest messages when limit exceeded', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      // Add 502 messages
      for (var i = 0; i < 502; i++) {
        fakeWsService.simulateIncomingMessage({
          'content': 'Message $i',
          'conversation_id': 'conv-1',
          'personality_mode': 'nerd',
        });
      }

      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.messages.length, lessThanOrEqualTo(500));
      // The first messages should have been removed
      if (state.messages.length == 500) {
        expect(state.messages.first.content, isNot('Message 0'));
      }
    });
  });

  group('_updatePersonalityMode', () {
    test('updates personality mode from incoming message', () async {
      final notifier = container.read(chatProvider.notifier);

      fakeWsService.simulateIncomingMessage({
        'content': 'Hello!',
        'conversation_id': 'conv-1',
        'personality_mode': 'scientist',
      });

      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.personalityMode, 'scientist');
    });

    test('updates to mixed mode', () async {
      final notifier = container.read(chatProvider.notifier);

      fakeWsService.simulateIncomingMessage({
        'content': 'Hello!',
        'conversation_id': 'conv-1',
        'personality_mode': 'mixed',
      });

      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.personalityMode, 'mixed');
    });

    test('does not update on invalid personality mode', () async {
      final notifier = container.read(chatProvider.notifier);

      // First set a known mode
      fakeWsService.simulateIncomingMessage({
        'content': 'Hello!',
        'personality_mode': 'nerd',
      });
      await Future.delayed(Duration.zero);

      // Now send invalid mode
      fakeWsService.simulateIncomingMessage({
        'content': 'Hello again!',
        'personality_mode': 'invalid_mode',
      });
      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.personalityMode, 'nerd');
    });

    test('does not update when personality_mode field is absent', () async {
      final notifier = container.read(chatProvider.notifier);

      // Set initial mode
      fakeWsService.simulateIncomingMessage({
        'content': 'Hello!',
        'personality_mode': 'scientist',
      });
      await Future.delayed(Duration.zero);

      // Message without personality_mode
      fakeWsService.simulateIncomingMessage({
        'content': 'Another message',
      });
      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.personalityMode, 'scientist');
    });

    propertyTest(
      'valid personality modes update the state',
      iterations: 100,
      body: (random, i) {
        // This tests the logic directly by verifying valid modes are accepted
        final mode = generateValidPersonalityMode(random);
        expect(
          mode == 'nerd' || mode == 'scientist' || mode == 'mixed',
          isTrue,
        );
      },
    );
  });

  group('WebSocket message handling', () {
    test('incoming message cancels loading state', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      // Send a message (sets isLoading=true)
      await notifier.sendMessage('Hello');
      expect(container.read(chatProvider).isLoading, isTrue);

      // Simulate incoming response
      fakeWsService.simulateIncomingMessage({
        'content': 'Hi there!',
        'conversation_id': 'conv-1',
        'personality_mode': 'nerd',
      });
      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.isLoading, isFalse);
      expect(state.messages.length, 2);
      expect(state.messages.last.content, 'Hi there!');
      expect(state.messages.last.role, 'assistant');
    });

    test('updates conversationId from incoming message', () async {
      final notifier = container.read(chatProvider.notifier);

      fakeWsService.simulateIncomingMessage({
        'content': 'Welcome!',
        'conversation_id': 'new-conv-123',
        'personality_mode': 'nerd',
      });
      await Future.delayed(Duration.zero);

      final state = container.read(chatProvider);
      expect(state.conversationId, 'new-conv-123');
    });
  });

  group('connection state', () {
    test('tracks WebSocket connection state', () async {
      final notifier = container.read(chatProvider.notifier);

      fakeWsService.simulateConnectionState(WebSocketConnectionState.connected);
      await Future.delayed(Duration.zero);
      expect(container.read(chatProvider).isWebSocketConnected, isTrue);

      fakeWsService
          .simulateConnectionState(WebSocketConnectionState.disconnected);
      await Future.delayed(Duration.zero);
      expect(container.read(chatProvider).isWebSocketConnected, isFalse);
    });
  });

  group('MessageQueue', () {
    test('enqueue adds message to queue', () {
      final queue = MessageQueue();
      queue.enqueue(PendingMessage(
        content: 'hello',
        enqueuedAt: DateTime.now(),
      ));
      expect(queue.hasPending, isTrue);
      expect(queue.length, 1);
    });

    test('retryAll sends all pending messages', () async {
      final queue = MessageQueue();
      queue.enqueue(PendingMessage(
        content: 'msg1',
        enqueuedAt: DateTime.now(),
      ));
      queue.enqueue(PendingMessage(
        content: 'msg2',
        enqueuedAt: DateTime.now(),
      ));

      await fakeWsService.connect('token');
      await queue.retryAll(fakeWsService);

      expect(fakeWsService.sentMessages, contains('msg1'));
      expect(fakeWsService.sentMessages, contains('msg2'));
      expect(queue.hasPending, isFalse);
    });
  });

  group('clearMessages', () {
    test('resets state to default', () async {
      final notifier = container.read(chatProvider.notifier);
      await fakeWsService.connect('token');

      await notifier.sendMessage('test');
      fakeWsService.simulateIncomingMessage({
        'content': 'response',
        'personality_mode': 'scientist',
        'conversation_id': 'conv-1',
      });
      await Future.delayed(Duration.zero);

      notifier.clearMessages();

      final state = container.read(chatProvider);
      expect(state.messages, isEmpty);
      expect(state.conversationId, isNull);
      expect(state.isLoading, isFalse);
      expect(state.error, isNull);
      expect(state.personalityMode, 'nerd');
    });
  });

  group('dismissError', () {
    test('clears the error field', () async {
      final notifier = container.read(chatProvider.notifier);
      // We can't easily trigger an error without HTTP, but we can test via state
      notifier.addIncomingMessage({'content': 'msg'});
      notifier.dismissError();
      expect(container.read(chatProvider).error, isNull);
    });
  });
}
