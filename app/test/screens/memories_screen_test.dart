import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/providers/memory_provider.dart';
import 'package:Hermione_app/screens/memories_screen.dart';

class _FakeMemoryNotifier extends MemoryNotifier {
  _FakeMemoryNotifier(MemoryState initial) : super(Dio()) {
    state = initial;
  }

  @override
  Future<void> refresh() async {}
}

void main() {
  testWidgets('MemoriesScreen lists saved memories with edit and delete actions',
      (tester) async {
    const initial = MemoryState(
      memories: [
        UserMemoryItem(
          id: 'm1',
          category: 'routine',
          content: 'Toda terça tenho academia às 19h',
          importance: 5,
        ),
        UserMemoryItem(
          id: 'm2',
          category: 'preference',
          content: 'Prefere café sem açúcar',
          importance: 3,
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          memoryProvider.overrideWith((ref) => _FakeMemoryNotifier(initial)),
        ],
        child: const MaterialApp(home: MemoriesScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Memória da Hermione'), findsOneWidget);
    expect(find.text('Toda terça tenho academia às 19h'), findsOneWidget);
    expect(find.text('Prefere café sem açúcar'), findsOneWidget);
    expect(find.text('Rotina'), findsOneWidget);
    expect(find.text('Preferência'), findsOneWidget);
    expect(find.byIcon(Icons.edit_outlined), findsNWidgets(2));
    expect(find.byIcon(Icons.delete_outline), findsNWidgets(2));
    expect(find.byKey(const Key('memories_add_fab')), findsOneWidget);
  });
}
