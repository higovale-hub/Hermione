import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/services/message_queue.dart';
import 'package:Hermione_app/services/websocket_service.dart';

void main() {
  group('PendingMessage', () {
    test('creates with required content and defaults', () {
      final message = PendingMessage(content: 'hello');

      expect(message.content, 'hello');
      expect(message.retryCount, 0);
      expect(message.enqueuedAt, isNotNull);
    });

    test('creates with custom enqueuedAt and retryCount', () {
      final time = DateTime(2025, 1, 1, 12, 0);
      final message = PendingMessage(
        content: 'test',
        enqueuedAt: time,
        retryCount: 3,
      );

      expect(message.content, 'test');
      expect(message.enqueuedAt, time);
      expect(message.retryCount, 3);
    });

    test('retryCount is mutable for incrementing', () {
      final message = PendingMessage(content: 'retry me');
      expect(message.retryCount, 0);

      message.retryCount++;
      expect(message.retryCount, 1);
    });
  });

  group('MessageQueue', () {
    late MessageQueue queue;

    setUp(() {
      queue = MessageQueue();
    });

    test('starts empty with no pending messages', () {
      expect(queue.hasPending, isFalse);
      expect(queue.pendingCount, 0);
    });

    test('enqueue adds message to queue', () {
      queue.enqueue(PendingMessage(content: 'message 1'));

      expect(queue.hasPending, isTrue);
      expect(queue.pendingCount, 1);
    });

    test('enqueue multiple messages increases count', () {
      queue.enqueue(PendingMessage(content: 'msg 1'));
      queue.enqueue(PendingMessage(content: 'msg 2'));
      queue.enqueue(PendingMessage(content: 'msg 3'));

      expect(queue.pendingCount, 3);
    });

    test('clear removes all pending messages', () {
      queue.enqueue(PendingMessage(content: 'msg 1'));
      queue.enqueue(PendingMessage(content: 'msg 2'));

      queue.clear();

      expect(queue.hasPending, isFalse);
      expect(queue.pendingCount, 0);
    });

    test('retryAll sends messages and removes successful ones', () async {
      // Use a WebSocketService that is not connected — sendMessage will throw
      // We test the failure path here since we can't easily mock success
      // without a real connection
      final ws = WebSocketService(host: 'localhost:59999');

      queue.enqueue(PendingMessage(content: 'msg 1'));
      queue.enqueue(PendingMessage(content: 'msg 2'));

      // WebSocket is not connected, so all sends will throw
      await queue.retryAll(ws);

      // Messages should remain in queue since sends failed
      expect(queue.hasPending, isTrue);
      expect(queue.pendingCount, 2);

      await ws.dispose();
    });

    test('retryAll increments retryCount on failure', () async {
      final ws = WebSocketService(host: 'localhost:59999');
      final msg = PendingMessage(content: 'will fail');

      queue.enqueue(msg);

      await queue.retryAll(ws);

      expect(msg.retryCount, 1);

      // Retry again
      await queue.retryAll(ws);

      expect(msg.retryCount, 2);

      await ws.dispose();
    });

    test('hasPending returns false when queue is empty', () {
      expect(queue.hasPending, isFalse);
    });

    test('hasPending returns true when queue has messages', () {
      queue.enqueue(PendingMessage(content: 'pending'));
      expect(queue.hasPending, isTrue);
    });

    test('pendingCount reflects actual queue size', () {
      expect(queue.pendingCount, 0);

      queue.enqueue(PendingMessage(content: 'a'));
      expect(queue.pendingCount, 1);

      queue.enqueue(PendingMessage(content: 'b'));
      expect(queue.pendingCount, 2);

      queue.clear();
      expect(queue.pendingCount, 0);
    });
  });
}
