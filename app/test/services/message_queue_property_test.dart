import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/services/message_queue.dart';
import 'package:Hermione_app/services/websocket_service.dart';
import '../helpers/property_test_helper.dart';

/// A fake WebSocket service that simulates a connected state (sends succeed).
class _ConnectedFakeWebSocket extends WebSocketService {
  _ConnectedFakeWebSocket() : super(host: 'fake-host');

  final List<String> sentMessages = [];

  @override
  bool get isConnected => true;

  @override
  void sendMessage(String content) {
    sentMessages.add(content);
  }
}

/// A fake WebSocket service that simulates a disconnected state (sends throw).
class _DisconnectedFakeWebSocket extends WebSocketService {
  _DisconnectedFakeWebSocket() : super(host: 'fake-host');

  @override
  bool get isConnected => false;

  @override
  void sendMessage(String content) {
    throw WebSocketNotConnectedException();
  }
}

void main() {
  /// **Validates: Requirements 11.6**
  group('Property 23: Fila de retry em rede lenta', () {
    propertyTest(
      'Para N mensagens enfileiradas, pendingCount == N e hasPending == true (N > 0)',
      body: (random, i) {
        final queue = MessageQueue();
        final n = random.nextInt(20) + 1; // 1-20 messages

        for (var j = 0; j < n; j++) {
          final content = generateShortMessage(random);
          queue.enqueue(PendingMessage(content: content));
        }

        expect(queue.pendingCount, equals(n));
        expect(queue.hasPending, isTrue);
      },
    );

    propertyTest(
      'Após clear(), fila fica vazia independente de quantas mensagens foram enfileiradas',
      body: (random, i) {
        final queue = MessageQueue();
        final n = random.nextInt(50) + 1; // 1-50 messages

        for (var j = 0; j < n; j++) {
          final content = generateShortMessage(random);
          queue.enqueue(PendingMessage(content: content));
        }

        // Verify messages were added
        expect(queue.pendingCount, equals(n));

        // Clear and verify empty
        queue.clear();

        expect(queue.hasPending, isFalse);
        expect(queue.pendingCount, 0);
      },
    );

    propertyTest(
      'retryAll com WebSocket conectado envia todas as mensagens e esvazia a fila',
      body: (random, i) async {
        final queue = MessageQueue();
        final ws = _ConnectedFakeWebSocket();
        final n = random.nextInt(15) + 1; // 1-15 messages
        final messages = <String>[];

        for (var j = 0; j < n; j++) {
          final content = generateShortMessage(random);
          messages.add(content);
          queue.enqueue(PendingMessage(content: content));
        }

        expect(queue.pendingCount, equals(n));

        await queue.retryAll(ws);

        // All messages should have been sent
        expect(ws.sentMessages.length, equals(n));
        for (var j = 0; j < n; j++) {
          expect(ws.sentMessages[j], equals(messages[j]));
        }

        // Queue should be empty after successful retry
        expect(queue.hasPending, isFalse);
        expect(queue.pendingCount, 0);
      },
    );

    propertyTest(
      'retryAll com WebSocket desconectado mantém mensagens na fila e incrementa retryCount',
      body: (random, i) async {
        final queue = MessageQueue();
        final ws = _DisconnectedFakeWebSocket();
        final n = random.nextInt(10) + 1; // 1-10 messages
        final pendingMessages = <PendingMessage>[];

        for (var j = 0; j < n; j++) {
          final content = generateShortMessage(random);
          final msg = PendingMessage(content: content);
          pendingMessages.add(msg);
          queue.enqueue(msg);
        }

        expect(queue.pendingCount, equals(n));

        await queue.retryAll(ws);

        // Messages should remain in queue
        expect(queue.hasPending, isTrue);
        expect(queue.pendingCount, equals(n));

        // Each message's retryCount should be incremented by 1
        for (final msg in pendingMessages) {
          expect(msg.retryCount, equals(1));
        }

        // Retry again — retryCount should increment to 2
        await queue.retryAll(ws);

        for (final msg in pendingMessages) {
          expect(msg.retryCount, equals(2));
        }
      },
    );
  });
}
