import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/chat_message.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/providers/integrations_provider.dart';
import 'package:Hermione_app/screens/chat_screen.dart';
import 'package:Hermione_app/screens/integrations_screen.dart';

class _FakeChatNotifier extends ChatNotifier {
  _FakeChatNotifier(super.ref, ChatState initial) {
    state = initial;
  }
}

class _FakeIntegrationsNotifier extends IntegrationsNotifier {
  _FakeIntegrationsNotifier(IntegrationsState initial) : super(Dio()) {
    state = initial;
  }

  bool savedBriefing = false;
  bool requestedGoogleConnect = false;
  bool generatedTelegramCode = false;

  @override
  Future<void> refresh() async {}

  @override
  Future<String?> requestGoogleConnectUrl() async {
    requestedGoogleConnect = true;
    state = state.copyWith(
      googleAuthorizeUrl: 'https://accounts.google.com/o/oauth2/v2/auth?mock=1',
      statusMessage: 'Link de autorização Google gerado!',
    );
    return state.googleAuthorizeUrl;
  }

  @override
  Future<String?> generateTelegramCode() async {
    generatedTelegramCode = true;
    state = state.copyWith(
      telegramLinkCode: 'HRM-9021',
      statusMessage: 'Código gerado!',
    );
    return 'HRM-9021';
  }

  @override
  Future<void> saveMorningBriefing({
    required String time,
    required String city,
    required bool isActive,
  }) async {
    savedBriefing = true;
    state = state.copyWith(
      briefing: MorningBriefingInfo(
        configured: true,
        isActive: isActive,
        time: time,
        city: city,
      ),
      statusMessage: 'Briefing Matinal salvo!',
    );
  }
}

void main() {
  testWidgets(
      'ChatScreen renders persisted tool chips inside assistant bubble and live tool steps while loading',
      (tester) async {
    final initial = ChatState(
      isLoading: true,
      liveToolSteps: const [
        {
          'tool_name': 'listar_eventos',
          'display_name': 'Consultar agenda',
          'category': 'calendar',
          'status': 'running',
        },
      ],
      messages: [
        ChatMessage(
          role: 'assistant',
          content: 'Criei seu lembrete para 15:00!',
          timestamp: DateTime(2026, 12, 18, 10, 0),
          toolCalls: const [
            {
              'tool_name': 'create_reminder',
              'display_name': 'Lembrete criado',
              'category': 'productivity',
              'risk_level': 'write_local',
              'status': 'success',
              'duration_ms': 42,
            },
          ],
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          chatProvider.overrideWith((ref) => _FakeChatNotifier(ref, initial)),
        ],
        child: MaterialApp(
          theme: ThemeData.dark(),
          home: const ChatScreen(),
        ),
      ),
    );
    await tester.pump();

    expect(find.text('Consultar agenda...'), findsOneWidget);
    expect(find.text('Lembrete criado (42ms)'), findsOneWidget);
    expect(find.text('Criei seu lembrete para 15:00!'), findsOneWidget);
  });

  testWidgets(
      'IntegrationsScreen displays Google, Telegram, Briefing, Memory and Audit log and handles actions',
      (tester) async {
    final fake = _FakeIntegrationsNotifier(
      const IntegrationsState(
        google: GoogleIntegrationInfo(connected: false, configured: true),
        telegram: TelegramIntegrationInfo(connected: false, botConfigured: true),
        briefing: MorningBriefingInfo(
          configured: true,
          isActive: true,
          time: '07:30',
          city: 'Rio de Janeiro',
        ),
        memoriesCount: 4,
        auditLogs: [
          ActionAuditItem(
            id: 'log-1',
            toolName: 'listar_eventos',
            displayName: 'Listar eventos do Google Calendar',
            riskLevel: 'read',
            status: 'success',
            durationMs: 115,
          ),
        ],
      ),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          integrationsProvider.overrideWith((ref) => fake),
        ],
        child: MaterialApp(
          theme: ThemeData.dark(),
          home: const IntegrationsScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Configurações & Integrações'), findsOneWidget);
    expect(find.text('Google Calendar & Gmail'), findsOneWidget);
    expect(find.text('Telegram Bot'), findsOneWidget);
    expect(find.text('Briefing Matinal Proativo'), findsOneWidget);

    await tester.tap(find.byKey(const Key('google_connect_btn')));
    await tester.pumpAndSettle();
    expect(fake.requestedGoogleConnect, isTrue);

    await tester.tap(find.byKey(const Key('telegram_link_btn')));
    await tester.pumpAndSettle();
    expect(fake.generatedTelegramCode, isTrue);
    expect(find.text('/vincular HRM-9021'), findsOneWidget);

    await tester.drag(find.byType(ListView), const Offset(0, -600));
    await tester.pumpAndSettle();
    expect(find.text('Base de Conhecimento (0)'), findsOneWidget);
    await tester.drag(find.byType(ListView), const Offset(0, -260));
    await tester.pumpAndSettle();
    expect(find.text('Memória da Hermione'), findsOneWidget);
    await tester.drag(find.byType(ListView), const Offset(0, -700));
    await tester.pumpAndSettle();
    expect(find.text('Auditoria de Ações do Agente'), findsOneWidget);
    expect(find.text('Listar eventos do Google Calendar'), findsOneWidget);
  });
}
