import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:Hermione_app/screens/chat_screen.dart';
import 'package:Hermione_app/providers/agent_state_provider.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/providers/voice_provider.dart';
import 'package:Hermione_app/models/chat_message.dart';

void main() {
  group('ChatScreen widget tests', () {
    Widget buildTestWidget({
      List<ChatMessage> messages = const [],
      bool isLoading = false,
      String? error,
    }) {
      return ProviderScope(
        overrides: [
          agentStateProvider.overrideWith(
            (ref) => AgentStateNotifier(enableSleepTimer: false),
          ),
          chatProvider.overrideWith((ref) {
            final notifier = ChatNotifier(ref);
            // We can't easily set initial state, but we can test the UI elements
            return notifier;
          }),
          voiceProvider.overrideWith((ref) {
            return VoiceNotifier(ref: ref, token: null);
          }),
        ],
        child: const MaterialApp(
          home: Scaffold(body: ChatScreen()),
        ),
      );
    }

    testWidgets('shows empty state with welcome message when no messages',
        (tester) async {
      await tester.pumpWidget(buildTestWidget());
      await tester.pump();

      expect(
        find.textContaining('Eu sou a Hermione.'),
        findsOneWidget,
      );
      expect(
        find.text('Como posso acelerar o seu dia agora?'),
        findsOneWidget,
      );
    });

    testWidgets('displays text input field', (tester) async {
      await tester.pumpWidget(buildTestWidget());
      await tester.pump();

      expect(find.byType(TextField), findsOneWidget);
      expect(find.text('Mensagem para a Hermione...'), findsOneWidget);
    });

    testWidgets('displays send button', (tester) async {
      await tester.pumpWidget(buildTestWidget());
      await tester.pump();

      expect(find.byIcon(Icons.arrow_upward_rounded), findsOneWidget);
    });

    testWidgets('displays microphone button', (tester) async {
      await tester.pumpWidget(buildTestWidget());
      await tester.pump();

      expect(find.byIcon(Icons.mic_none_rounded), findsOneWidget);
    });

    testWidgets('can type text into the input field', (tester) async {
      await tester.pumpWidget(buildTestWidget());
      await tester.pump();

      await tester.enterText(find.byType(TextField), 'Olá Hermione!');
      await tester.pump();

      expect(find.text('Olá Hermione!'), findsOneWidget);
    });

    testWidgets('tapping microphone shows immediate feedback when unauthenticated',
        (tester) async {
      await tester.pumpWidget(buildTestWidget());
      await tester.pump();

      await tester.tap(find.byKey(const Key('composer_mic_button')));
      await tester.pump();

      expect(
        find.text('Faça login para usar o comando de voz.'),
        findsOneWidget,
      );
    });
  });

  group('ChatState', () {
    test('initial state has empty messages and no error', () {
      const state = ChatState();

      expect(state.messages, isEmpty);
      expect(state.conversationId, isNull);
      expect(state.isLoading, isFalse);
      expect(state.error, isNull);
      expect(state.isWebSocketConnected, isFalse);
    });

    test('copyWith creates new state with updated fields', () {
      const state = ChatState();
      final messages = [ChatMessage.user('test')];

      final updated = state.copyWith(
        messages: messages,
        conversationId: 'conv-123',
        isLoading: true,
        error: 'some error',
        isWebSocketConnected: true,
      );

      expect(updated.messages, messages);
      expect(updated.conversationId, 'conv-123');
      expect(updated.isLoading, isTrue);
      expect(updated.error, 'some error');
      expect(updated.isWebSocketConnected, isTrue);
    });

    test('copyWith preserves unchanged fields', () {
      final state = ChatState(
        messages: [ChatMessage.user('hello')],
        conversationId: 'abc',
        isLoading: true,
      );

      final updated = state.copyWith(error: 'fail');

      expect(updated.messages.length, 1);
      expect(updated.conversationId, 'abc');
      expect(updated.isLoading, isTrue);
      expect(updated.error, 'fail');
    });
  });

  group('ChatMessage model', () {
    test('ChatMessage.user creates a user message with timestamp', () {
      final msg = ChatMessage.user('Hello');

      expect(msg.content, 'Hello');
      expect(msg.role, 'user');
      expect(msg.timestamp, isNotNull);
    });

    test('ChatMessage.fromJson parses API response', () {
      final json = {
        'content': 'Olá! Como posso ajudar?',
        'role': 'assistant',
        'conversation_id': 'conv-uuid-123',
        'intent': 'conversation',
      };

      final msg = ChatMessage.fromJson(json);

      expect(msg.content, 'Olá! Como posso ajudar?');
      expect(msg.role, 'assistant');
      expect(msg.conversationId, 'conv-uuid-123');
      expect(msg.intent, 'conversation');
    });

    test('ChatMessage.fromWebSocket creates assistant message', () {
      final data = {
        'content': 'Response from WS',
        'conversation_id': 'ws-conv-1',
        'intent': 'iot_command',
      };

      final msg = ChatMessage.fromWebSocket(data);

      expect(msg.content, 'Response from WS');
      expect(msg.role, 'assistant');
      expect(msg.conversationId, 'ws-conv-1');
      expect(msg.intent, 'iot_command');
    });

    test('ChatMessage.toJson serializes correctly', () {
      final msg = ChatMessage(
        content: 'test',
        role: 'user',
        conversationId: 'c1',
        intent: null,
        timestamp: DateTime(2024, 1, 15, 10, 30),
      );

      final json = msg.toJson();

      expect(json['content'], 'test');
      expect(json['role'], 'user');
      expect(json['conversation_id'], 'c1');
      expect(json.containsKey('intent'), isFalse);
      expect(json['timestamp'], '2024-01-15T10:30:00.000');
    });
  });
}
