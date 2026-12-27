import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/providers/agent_state_provider.dart';
import 'package:Hermione_app/screens/chat_screen.dart';

void main() {
  testWidgets('ChatScreen exposes camera and file attachment controls',
      (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          agentStateProvider
              .overrideWith((ref) => AgentStateNotifier(enableSleepTimer: false)),
        ],
        child: const MaterialApp(
          home: ChatScreen(),
        ),
      ),
    );
    await tester.pump();

    expect(find.byIcon(Icons.camera_alt_outlined), findsOneWidget);
    expect(find.byIcon(Icons.attach_file_rounded), findsOneWidget);

    // Tapping attach opens the bottom sheet with Camera, Gallery, and PDF/Spreadsheet options
    await tester.tap(find.byIcon(Icons.attach_file_rounded));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));

    expect(find.text('Tirar foto com a câmera'), findsOneWidget);
    expect(find.text('Escolher foto da galeria'), findsOneWidget);
    expect(find.text('Anexar PDF, planilha ou texto'), findsOneWidget);
  });
}
