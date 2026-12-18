import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/chat_message.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/screens/chat_screen.dart';

class _FakeChatNotifier extends ChatNotifier {
  _FakeChatNotifier(super.ref, ChatState initial) {
    state = initial;
  }

  final List<(String, bool)> recordedDecisions = [];

  @override
  Future<void> decideApproval(
    String approvalId, {
    required bool approve,
  }) async {
    recordedDecisions.add((approvalId, approve));
    final updated = state.messages.map((msg) {
      if (msg.pendingApprovals.isEmpty) return msg;
      return msg.copyWith(
        pendingApprovals: msg.pendingApprovals.map((ap) {
          if (ap['id'] == approvalId) {
            return {...ap, 'status': approve ? 'executed' : 'rejected'};
          }
          return ap;
        }).toList(),
      );
    }).toList();
    state = state.copyWith(messages: updated);
  }
}

void main() {
  testWidgets(
      'ApprovalActionCard renders summary and Confirmar/Cancelar buttons for pending action',
      (tester) async {
    String? decidedId;
    bool? decidedApprove;

    await tester.pumpWidget(
      MaterialApp(
        theme: ThemeData.dark(),
        home: Scaffold(
          body: ApprovalActionCard(
            approval: const {
              'id': 'ap-1',
              'tool_name': 'enviar_email',
              'display_name': 'Enviar e-mail',
              'summary': 'Enviar e-mail para ana@empresa.com — Assunto: "Proposta"',
              'status': 'pending',
            },
            onDecision: (id, approve) {
              decidedId = id;
              decidedApprove = approve;
            },
          ),
        ),
      ),
    );

    expect(find.text('Enviar e-mail'), findsOneWidget);
    expect(find.text('Ação externa'), findsOneWidget);
    expect(
      find.text('Enviar e-mail para ana@empresa.com — Assunto: "Proposta"'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('approve_btn_ap-1')), findsOneWidget);
    expect(find.byKey(const Key('reject_btn_ap-1')), findsOneWidget);

    await tester.tap(find.byKey(const Key('approve_btn_ap-1')));
    await tester.pump();
    expect(decidedId, 'ap-1');
    expect(decidedApprove, isTrue);

    await tester.tap(find.byKey(const Key('reject_btn_ap-1')));
    await tester.pump();
    expect(decidedId, 'ap-1');
    expect(decidedApprove, isFalse);
  });

  testWidgets('ChatScreen displays approval card and updates status when confirmed',
      (tester) async {
    late _FakeChatNotifier fakeNotifier;
    final initial = ChatState(
      messages: [
        ChatMessage(
          role: 'assistant',
          content: 'Antes de executar essa ação externa, preciso da sua confirmação:',
          timestamp: DateTime(2026, 12, 18, 9, 30),
          pendingApprovals: const [
            {
              'id': 'ap-42',
              'tool_name': 'cancelar_evento',
              'display_name': 'Cancelar evento',
              'summary': 'Cancelar o evento `evt_99` no Google Calendar.',
              'status': 'pending',
            },
          ],
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          chatProvider.overrideWith((ref) {
            fakeNotifier = _FakeChatNotifier(ref, initial);
            return fakeNotifier;
          }),
        ],
        child: MaterialApp(
          theme: ThemeData.dark(),
          home: const ChatScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Cancelar evento'), findsOneWidget);
    expect(find.byKey(const Key('approve_btn_ap-42')), findsOneWidget);

    await tester.tap(find.byKey(const Key('approve_btn_ap-42')));
    await tester.pumpAndSettle();

    expect(fakeNotifier.recordedDecisions, [('ap-42', true)]);
    expect(find.text('✅ Confirmada e executada'), findsOneWidget);
    expect(find.byKey(const Key('approve_btn_ap-42')), findsNothing);
  });
}
