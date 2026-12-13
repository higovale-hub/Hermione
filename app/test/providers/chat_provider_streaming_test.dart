import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/services/websocket_service.dart';

class _StreamingFakeWebSocketService extends WebSocketService {
  final _msgCtrl = StreamController<Map<String, dynamic>>.broadcast();
  final _connCtrl = StreamController<WebSocketConnectionState>.broadcast();
  bool _connected = true;

  @override
  Stream<Map<String, dynamic>> get messages => _msgCtrl.stream;

  @override
  Stream<WebSocketConnectionState> get connectionState => _connCtrl.stream;

  @override
  bool get isConnected => _connected;

  @override
  void sendMessage(String content) {}

  void emit(Map<String, dynamic> event) => _msgCtrl.add(event);

  @override
  Future<void> dispose() async {
    _connected = false;
    await _msgCtrl.close();
    await _connCtrl.close();
  }
}

void main() {
  test('ChatNotifier assembles streaming start/chunk/done WebSocket frames', () async {
    final fakeWs = _StreamingFakeWebSocketService();
    final container = ProviderContainer(
      overrides: [
        webSocketServiceProvider.overrideWithValue(fakeWs),
        useWebSocketProvider.overrideWith((ref) => true),
      ],
    );
    addTearDown(container.dispose);

    final notifier = container.read(chatProvider.notifier);
    await notifier.sendMessage('Explica fotossíntese');

    expect(container.read(chatProvider).isLoading, isTrue);
    expect(container.read(chatProvider).messages.length, 1);

    fakeWs.emit({
      'type': 'start',
      'conversation_id': 'conv-stream-1',
      'intent': 'search',
      'personality_mode': 'scientist',
    });
    await Future<void>.delayed(Duration.zero);

    expect(container.read(chatProvider).personalityMode, 'scientist');
    expect(container.read(chatProvider).messages.length, 1);

    fakeWs.emit({
      'type': 'chunk',
      'delta': 'A fotossíntese ',
      'conversation_id': 'conv-stream-1',
      'intent': 'search',
      'personality_mode': 'scientist',
    });
    fakeWs.emit({
      'type': 'chunk',
      'delta': 'converte luz em energia.',
      'conversation_id': 'conv-stream-1',
      'intent': 'search',
      'personality_mode': 'scientist',
    });
    await Future<void>.delayed(Duration.zero);

    var state = container.read(chatProvider);
    expect(state.messages.length, 2);
    expect(state.messages.last.role, 'assistant');
    expect(state.messages.last.content, 'A fotossíntese converte luz em energia.');

    fakeWs.emit({
      'type': 'done',
      'content': 'A fotossíntese converte luz em energia.',
      'conversation_id': 'conv-stream-1',
      'intent': 'search',
      'personality_mode': 'scientist',
    });
    await Future<void>.delayed(Duration.zero);

    state = container.read(chatProvider);
    expect(state.isLoading, isFalse);
    expect(state.messages.length, 2);
    expect(state.messages.last.content, 'A fotossíntese converte luz em energia.');
    expect(state.conversationId, 'conv-stream-1');
    expect(state.personalityMode, 'scientist');
  });
}
