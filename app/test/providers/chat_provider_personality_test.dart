import 'dart:async';
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/helpers/personality_mode_helper.dart';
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

/// **Validates: Requirements 4.1, 4.2**
void main() {
  group('Property 8: Mapeamento de modo de personalidade', () {
    group('PersonalityModeDisplay helper - emoji and text mapping', () {
      propertyTest(
        'valid personality mode always maps to correct emoji and text',
        iterations: 100,
        body: (random, i) {
          final mode = generateValidPersonalityMode(random);
          final display = getPersonalityModeDisplay(mode);

          expect(display, isNotNull,
              reason: 'Valid mode "$mode" should have a display mapping');

          switch (mode) {
            case 'nerd':
              expect(display!.emoji, '🎮',
                  reason: 'nerd mode should map to 🎮 emoji');
              expect(display.text, 'Nerd',
                  reason: 'nerd mode should map to "Nerd" text');
              break;
            case 'scientist':
              expect(display!.emoji, '🔬',
                  reason: 'scientist mode should map to 🔬 emoji');
              expect(display.text, 'Cientista',
                  reason: 'scientist mode should map to "Cientista" text');
              break;
            case 'mixed':
              expect(display!.emoji, '🎮🔬',
                  reason: 'mixed mode should map to 🎮🔬 emoji');
              expect(display.text, 'Misto',
                  reason: 'mixed mode should map to "Misto" text');
              break;
          }
        },
      );

      propertyTest(
        'invalid personality mode always returns null mapping',
        iterations: 100,
        body: (random, i) {
          final mode = generateInvalidPersonalityMode(random);
          final display = getPersonalityModeDisplay(mode);

          expect(display, isNull,
              reason:
                  'Invalid mode "$mode" should return null (no display mapping)');
        },
      );

      propertyTest(
        'display toString produces emoji + space + text format',
        iterations: 100,
        body: (random, i) {
          final mode = generateValidPersonalityMode(random);
          final display = getPersonalityModeDisplay(mode)!;

          expect(display.toString(), '${display.emoji} ${display.text}',
              reason: 'toString should be "emoji text"');
        },
      );
    });

    group('ChatProvider personality mode acceptance/rejection', () {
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

      propertyTest(
        'valid personality mode via WebSocket updates ChatProvider state',
        iterations: 100,
        body: (random, i) {
          final notifier = container.read(chatProvider.notifier);
          final mode = generateValidPersonalityMode(random);

          // Simulate receiving a message with a valid personality_mode
          notifier.addIncomingMessage({
            'content': 'Response $i',
            'personality_mode': mode,
          });

          final state = container.read(chatProvider);
          expect(state.personalityMode, mode,
              reason:
                  'ChatProvider should accept valid mode "$mode" and update state');
        },
      );

      propertyTest(
        'invalid personality mode via WebSocket does NOT change ChatProvider state',
        iterations: 100,
        body: (random, i) {
          final notifier = container.read(chatProvider.notifier);

          // First, set a known valid mode
          final validMode = generateValidPersonalityMode(random);
          notifier.addIncomingMessage({
            'content': 'Setup message',
            'personality_mode': validMode,
          });

          // Record the current mode
          final modeBefore = container.read(chatProvider).personalityMode;

          // Now send an invalid mode
          final invalidMode = generateInvalidPersonalityMode(random);
          notifier.addIncomingMessage({
            'content': 'Message with invalid mode',
            'personality_mode': invalidMode,
          });

          final modeAfter = container.read(chatProvider).personalityMode;
          expect(modeAfter, modeBefore,
              reason:
                  'Invalid mode "$invalidMode" should NOT change current mode "$modeBefore"');
        },
      );
    });
  });
}
