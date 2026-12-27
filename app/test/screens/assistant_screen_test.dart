import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/productivity_models.dart';
import 'package:Hermione_app/providers/productivity_provider.dart';
import 'package:Hermione_app/screens/assistant_screen.dart';

class _FakeProductivityNotifier extends ProductivityNotifier {
  _FakeProductivityNotifier(ProductivityState initial) : super(Dio()) {
    state = initial;
  }

  @override
  Future<void> refreshAll({bool force = false}) async {}
}

void main() {
  testWidgets('AssistantScreen displays tasks, reminders, and shopping lists tabs',
      (tester) async {
    final initialState = ProductivityState(
      tasks: const [
        PersonalTaskItem(
          id: 't1',
          title: 'Pagar conta de luz',
          priority: 'high',
          status: 'pending',
        ),
      ],
      reminders: [
        ReminderItem(
          id: 'r1',
          title: 'Reunião às 15h',
          remindAt: DateTime(2026, 12, 18, 15, 0),
        ),
      ],
      notes: const [
        NoteListItem(
          id: 'n1',
          title: 'Lista de Compras',
          category: 'shopping_list',
          items: [
            NoteChecklistItem(text: 'Café', checked: false),
            NoteChecklistItem(text: 'Leite', checked: true),
          ],
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          productivityProvider.overrideWith(
            (ref) => _FakeProductivityNotifier(initialState),
          ),
        ],
        child: const MaterialApp(home: AssistantScreen()),
      ),
    );
    await tester.pumpAndSettle();

    // Tab 1: Tasks
    expect(find.text('Tarefas (1)'), findsOneWidget);
    expect(find.text('Pagar conta de luz'), findsOneWidget);
    expect(find.byKey(const Key('assistant_add_fab')), findsOneWidget);

    // Tab 2: Reminders
    await tester.tap(find.text('Lembretes (1)'));
    await tester.pumpAndSettle();
    expect(find.text('Reunião às 15h'), findsOneWidget);

    // Tab 3: Lists / Notes
    await tester.tap(find.text('Listas (1)'));
    await tester.pumpAndSettle();
    expect(find.text('Lista de Compras'), findsOneWidget);
    expect(find.text('Café'), findsOneWidget);
  });
}
