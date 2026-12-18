import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/screens/chat_screen.dart';
import 'package:Hermione_app/theme/hermione_theme.dart';

void main() {
  test('HermioneColors matches PRD design system tokens', () {
    expect(HermioneColors.bgCanvas, const Color(0xFF0F111A));
    expect(HermioneColors.bgSurface, const Color(0xFF151825));
    expect(HermioneColors.bgCard, const Color(0xFF1E2233));
    expect(HermioneColors.borderSubtle, const Color(0xFF2C3248));
    expect(HermioneColors.accentPrimary, const Color(0xFF4FD1B8));
    expect(HermioneColors.accentSecondary, const Color(0xFFD8B45A));
    expect(HermioneColors.textPrimary, const Color(0xFFE6E8F0));
    expect(HermioneColors.textSecondary, const Color(0xFF8E95A9));

    final theme = buildHermioneTheme();
    expect(theme.scaffoldBackgroundColor, HermioneColors.bgCanvas);
    expect(theme.colorScheme.surface, HermioneColors.bgSurface);
    expect(theme.colorScheme.primary, HermioneColors.accentPrimary);
    expect(theme.colorScheme.secondary, HermioneColors.accentSecondary);
  });

  for (final viewport in [
    ('mobile', const Size(390, 844)),
    ('desktop', const Size(1440, 900)),
    ('ultrawide', const Size(2560, 1080)),
  ]) {
    testWidgets(
      'Composer controls render without clipping or overlap on ${viewport.$1}',
      (tester) async {
        tester.view.physicalSize = viewport.$2;
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        await tester.pumpWidget(
          ProviderScope(
            child: MaterialApp(
              theme: buildHermioneTheme(),
              home: const ChatScreen(),
            ),
          ),
        );
        await tester.pump(const Duration(milliseconds: 100));

        final attachRect =
            tester.getRect(find.byKey(const Key('composer_attach_button')));
        final cameraRect =
            tester.getRect(find.byKey(const Key('composer_camera_button')));
        final micRect =
            tester.getRect(find.byKey(const Key('composer_mic_button')));
        final sendRect =
            tester.getRect(find.byKey(const Key('composer_send_button')));

        // No icon clipped past left or right edges
        expect(attachRect.left, greaterThanOrEqualTo(0));
        expect(sendRect.right, lessThanOrEqualTo(viewport.$2.width));

        // Strict horizontal ordering with zero overlap
        expect(attachRect.right, lessThanOrEqualTo(cameraRect.left + 0.5));
        expect(cameraRect.right, lessThan(micRect.left));
        expect(micRect.right, lessThanOrEqualTo(sendRect.left));
      },
    );
  }
}
