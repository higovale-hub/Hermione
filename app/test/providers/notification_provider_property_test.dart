import 'dart:math';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/notification_preferences.dart';
import 'package:Hermione_app/providers/notification_provider.dart';
import 'package:Hermione_app/services/api_config.dart';
import '../helpers/property_test_helper.dart';

void main() {
  late Dio dio;
  late NotificationNotifier notifier;

  setUp(() {
    dio = Dio(BaseOptions(baseUrl: ApiConfig.baseUrl));
    notifier = NotificationNotifier(token: 'fake-token', dio: dio);
  });

  /// **Validates: Requirements 7.6**
  group('Property 16: Filtragem de notificações por preferência', () {
    propertyTest(
      'shouldShowNotification returns same value as preferences.isCategoryEnabled for any random preferences and category',
      iterations: 100,
      body: (random, i) {
        // Generate random preferences and a random category
        final prefsMap = generateNotificationPreferences(random);
        final categoryStr = generateNotificationCategory(random);

        // Convert string category to enum
        final category = NotificationCategory.values.firstWhere(
          (c) => c.name == categoryStr,
        );

        // Build NotificationPreferences from generated map
        final enabledMap = <NotificationCategory, bool>{};
        for (final entry in prefsMap.entries) {
          final cat = NotificationCategory.values.firstWhere(
            (c) => c.name == entry.key,
          );
          enabledMap[cat] = entry.value;
        }
        final preferences = NotificationPreferences(enabled: enabledMap);

        // Set preferences locally on notifier
        notifier.setPreferencesLocally(preferences);

        // Verify shouldShowNotification matches isCategoryEnabled
        final expected = preferences.isCategoryEnabled(category);
        final actual = notifier.shouldShowNotification(category);

        expect(
          actual,
          expected,
          reason:
              'Iteration $i: shouldShowNotification($category) returned $actual '
              'but preferences.isCategoryEnabled($category) returned $expected '
              'with preferences: $prefsMap',
        );
      },
    );

    propertyTest(
      'when all categories are disabled, shouldShowNotification returns false for all',
      iterations: 100,
      body: (random, i) {
        // All categories disabled
        final allDisabled = NotificationPreferences(enabled: {
          NotificationCategory.sensorAlert: false,
          NotificationCategory.routineComplete: false,
          NotificationCategory.hermioneMessage: false,
        });

        notifier.setPreferencesLocally(allDisabled);

        // Check every category returns false
        for (final category in NotificationCategory.values) {
          expect(
            notifier.shouldShowNotification(category),
            false,
            reason:
                'Iteration $i: shouldShowNotification($category) should be false '
                'when all categories are disabled',
          );
        }
      },
    );

    propertyTest(
      'when all categories are enabled (default), shouldShowNotification returns true for all',
      iterations: 100,
      body: (random, i) {
        // All categories enabled (default preferences)
        final allEnabled = const NotificationPreferences();

        notifier.setPreferencesLocally(allEnabled);

        // Check every category returns true
        for (final category in NotificationCategory.values) {
          expect(
            notifier.shouldShowNotification(category),
            true,
            reason:
                'Iteration $i: shouldShowNotification($category) should be true '
                'when all categories are enabled (default)',
          );
        }
      },
    );
  });
}
