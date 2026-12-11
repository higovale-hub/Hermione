import 'dart:async';
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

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
}

void main() {
  group('Property 7: Transcrição aparece como mensagem do usuário', () {
    /// **Validates: Requirements 3.7**
    ///
    /// For any transcribed text string, when sent through ChatProvider's
    /// sendMessage method (as VoiceProvider does after transcription),
    /// it must appear in the message list with role = 'user' and the
    /// exact content of the transcribed text.
    test(
      'property: transcribed text is added as user message with correct role and content',
      () async {
        final random = Random(kPropertyTestSeed);

        for (var i = 0; i < 100; i++) {
          // Generate a random transcribed text
          final transcribedText = generateShortMessage(random);

          // Create a fresh container for each iteration to avoid state leakage
          final fakeWsService = FakeWebSocketService();
          final container = ProviderContainer(
            overrides: [
              webSocketServiceProvider.overrideWithValue(fakeWsService),
              useWebSocketProvider.overrideWith((ref) => true),
            ],
          );

          try {
            final notifier = container.read(chatProvider.notifier);

            // Connect WebSocket so sendMessage goes via WS path
            await fakeWsService.connect('test-token');

            // Simulate what VoiceProvider does after transcription:
            // _ref.read(chatProvider.notifier).sendMessage(text)
            await notifier.sendMessage(transcribedText);

            final state = container.read(chatProvider);
            final trimmedText = transcribedText.trim();

            // Only messages with valid content (1-2000 chars after trim)
            // should be added
            if (trimmedText.isNotEmpty && trimmedText.length <= 2000) {
              expect(
                state.messages.isNotEmpty,
                isTrue,
                reason:
                    'Message list should not be empty after sending valid '
                    'text at iteration $i',
              );

              // The user message should be present
              final userMessage = state.messages.last;

              expect(
                userMessage.role,
                equals('user'),
                reason:
                    'Transcribed text should appear with role="user" '
                    'at iteration $i',
              );

              expect(
                userMessage.content,
                equals(trimmedText),
                reason:
                    'Message content should exactly match the trimmed '
                    'transcribed text at iteration $i',
              );
            }
          } finally {
            container.dispose();
          }
        }
      },
    );
  });
}
