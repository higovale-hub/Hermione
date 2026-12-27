import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/providers/agent_state_provider.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/screens/chat_screen.dart';
import 'package:Hermione_app/screens/home_screen.dart';
import 'package:Hermione_app/theme/hermione_theme.dart';

void main() {
  testWidgets(
      'HomeScreen shows collapsible Desktop Sidebar, Unified Header (no logout), and Ultrawide Right Panel at 1440px',
      (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          agentStateProvider
              .overrideWith((ref) => AgentStateNotifier(enableSleepTimer: false)),
        ],
        child: MaterialApp(
          theme: buildHermioneTheme(),
          home: const HomeScreen(),
        ),
      ),
    );
    await tester.pump();

    // Desktop sidebar visible, mobile bottom bar hidden
    expect(find.byKey(const Key('desktop_sidebar')), findsOneWidget);
    expect(find.byKey(const Key('mobile_bottom_nav')), findsNothing);

    // Unified header with persona dropdown & minimize-to-mascot; logout NOT exposed
    expect(find.byKey(const Key('unified_header')), findsOneWidget);
    expect(find.byKey(const Key('persona_mode_dropdown')), findsOneWidget);
    expect(find.byKey(const Key('minimize_to_mascot_button')), findsOneWidget);
    expect(find.byIcon(Icons.logout), findsNothing);

    // Ultrawide right panel visible and toggleable
    expect(find.byKey(const Key('ultrawide_right_panel')), findsOneWidget);
    await tester.tap(find.byKey(const Key('toggle_right_panel_button')));
    await tester.pump();
    expect(find.byKey(const Key('ultrawide_right_panel')), findsNothing);

    // Empty state with Hermione avatar, 4 mini-cards, and quick prompt chips
    expect(find.byKey(const Key('empty_state_hermione_avatar')), findsOneWidget);
    expect(find.byKey(const Key('empty_card_agenda')), findsOneWidget);
    expect(find.byKey(const Key('empty_card_devices')), findsOneWidget);
    expect(find.byKey(const Key('empty_card_routines')), findsOneWidget);
    expect(find.byKey(const Key('empty_card_pending')), findsOneWidget);
    expect(find.byKey(const Key('quick_prompt_chips')), findsOneWidget);

    // Centered chat container respects max-width (<= 880px)
    final chatRect =
        tester.getRect(find.byKey(const Key('chat_centered_container')));
    expect(chatRect.width, lessThanOrEqualTo(880.5));
  });

  testWidgets('HomeScreen shows Mobile Bottom Bar and hides Desktop Sidebar at 390px',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          agentStateProvider
              .overrideWith((ref) => AgentStateNotifier(enableSleepTimer: false)),
        ],
        child: MaterialApp(
          theme: buildHermioneTheme(),
          home: const HomeScreen(),
        ),
      ),
    );
    await tester.pump();

    expect(find.byKey(const Key('mobile_bottom_nav')), findsOneWidget);
    expect(find.byKey(const Key('desktop_sidebar')), findsNothing);
    expect(find.byKey(const Key('ultrawide_right_panel')), findsNothing);
  });

  testWidgets('Floating composer hides counter below 75% and displays shortcut legend',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          agentStateProvider
              .overrideWith((ref) => AgentStateNotifier(enableSleepTimer: false)),
        ],
        child: MaterialApp(
          theme: buildHermioneTheme(),
          home: const ChatScreen(embeddedInShell: true),
        ),
      ),
    );
    await tester.pump();

    expect(find.byKey(const Key('floating_composer_card')), findsOneWidget);
    expect(find.byKey(const Key('composer_shortcut_hint')), findsOneWidget);
    expect(find.byKey(const Key('composer_char_counter')), findsNothing);

    // Enter 9,200 chars (>= 75% of 12,000) -> counter appears
    await tester.enterText(
      find.byKey(const Key('composer_text_field')),
      'a' * 9200,
    );
    await tester.pump();
    expect(find.byKey(const Key('composer_char_counter')), findsOneWidget);
    expect(find.text('9200/12000'), findsOneWidget);
  });

  test('AgentStateNotifier enforces priority, mood, and safe asset fallback', () {
    final notifier = AgentStateNotifier(enableSleepTimer: false);
    addTearDown(notifier.dispose);

    expect(notifier.state.state, 'idle');
    expect(notifier.state.assetPath, 'assets/hermione/idle.webp');

    // Speaking (priority 90) blocks lower-priority thinking (70) unless forced
    notifier.transition('speaking', bubbleText: 'Falando...');
    expect(notifier.state.state, 'speaking');
    notifier.transition('thinking');
    expect(notifier.state.state, 'speaking');

    // Mood 'sad' uses animated WebP by default and safe fallback PNG when animations paused
    notifier.applyMoodFromResponse('sad', bubbleText: 'Ops!');
    expect(notifier.state.state, 'sad');
    expect(notifier.state.assetPath, 'assets/hermione/sad.webp');

    notifier.updateSettings(
      notifier.state.settings.copyWith(pauseAnimations: true),
    );
    expect(notifier.state.assetPath, 'assets/hermione/thinking.png');

    // Dragging (priority 100) uses dragging.webp or idle.png when paused
    notifier.transition('dragging');
    expect(notifier.state.state, 'dragging');
    expect(notifier.state.assetPath, 'assets/hermione/idle.png');

    notifier.updateSettings(
      notifier.state.settings.copyWith(pauseAnimations: false),
    );
    expect(notifier.state.assetPath, 'assets/hermione/dragging.webp');
  });
}
