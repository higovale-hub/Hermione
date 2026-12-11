import 'dart:math';

import 'package:flutter_test/flutter_test.dart';

import 'property_test_helper.dart';

void main() {
  group('propertyTest helper', () {
    test('runs with fixed seed producing deterministic results', () {
      final results1 = <int>[];
      final results2 = <int>[];

      // Run twice — same seed should produce same sequence
      final random1 = Random(kPropertyTestSeed);
      for (var i = 0; i < 10; i++) {
        results1.add(random1.nextInt(1000));
      }

      final random2 = Random(kPropertyTestSeed);
      for (var i = 0; i < 10; i++) {
        results2.add(random2.nextInt(1000));
      }

      expect(results1, equals(results2));
    });

    test('seed is 42', () {
      expect(kPropertyTestSeed, 42);
    });

    test('default iterations is >= 100', () {
      expect(kDefaultIterations, greaterThanOrEqualTo(100));
    });

    propertyTest('propertyTest executes 100+ iterations', body: (random, i) {
      // This test body is called 100 times
      expect(i, lessThan(kDefaultIterations));
    });
  });

  group('Email generators', () {
    propertyTest('generateValidEmail produces emails with @ and domain',
        body: (random, i) {
      final email = generateValidEmail(random);
      expect(email.contains('@'), isTrue);
      expect(email.split('@').length, 2);
      expect(email.split('@')[1].contains('.'), isTrue);
      expect(email.length, lessThanOrEqualTo(254));
    });

    propertyTest('generateInvalidEmail produces invalid emails',
        body: (random, i) {
      final email = generateInvalidEmail(random);
      // At least one condition should be violated
      final hasAt = email.contains('@');
      final hasDotAfterAt =
          hasAt && email.split('@').length == 2 && email.split('@')[1].contains('.');
      final isWithinLength = email.length <= 254;
      final isNonEmpty = email.isNotEmpty;

      // Invalid means at least one of these fails
      expect(
        !isNonEmpty || !hasAt || !hasDotAfterAt || !isWithinLength,
        isTrue,
        reason: 'Generated email "$email" should be invalid',
      );
    });
  });

  group('Password generators', () {
    propertyTest('generateValidPassword meets all criteria', body: (random, i) {
      final password = generateValidPassword(random);
      expect(password.length, greaterThanOrEqualTo(8));
      expect(password.contains(RegExp(r'[a-zA-Z]')), isTrue);
      expect(password.contains(RegExp(r'[0-9]')), isTrue);
    });

    propertyTest('generateInvalidPassword violates at least one criterion',
        body: (random, i) {
      final password = generateInvalidPassword(random);
      final hasMinLength = password.length >= 8;
      final hasLetter = password.contains(RegExp(r'[a-zA-Z]'));
      final hasDigit = password.contains(RegExp(r'[0-9]'));

      expect(
        !hasMinLength || !hasLetter || !hasDigit,
        isTrue,
        reason: 'Generated password "$password" should be invalid',
      );
    });
  });

  group('Message generators', () {
    propertyTest('generateValidMessage produces 1-2000 char messages',
        body: (random, i) {
      final message = generateValidMessage(random);
      expect(message.length, greaterThanOrEqualTo(1));
      expect(message.length, lessThanOrEqualTo(2000));
    });

    propertyTest('generateInvalidMessage produces invalid messages',
        body: (random, i) {
      final message = generateInvalidMessage(random);
      final trimmed = message.trim();
      // Invalid: empty, whitespace-only, or > 2000 chars
      expect(
        trimmed.isEmpty || message.length > 2000,
        isTrue,
        reason: 'Generated message should be invalid',
      );
    });
  });

  group('Duration generators', () {
    propertyTest('generateValidRecordingDuration is 1s-120s',
        body: (random, i) {
      final duration = generateValidRecordingDuration(random);
      expect(duration.inMilliseconds, greaterThanOrEqualTo(1000));
      expect(duration.inMilliseconds, lessThanOrEqualTo(120000));
    });

    propertyTest('generateTooShortDuration is < 1s', body: (random, i) {
      final duration = generateTooShortDuration(random);
      expect(duration.inMilliseconds, lessThan(1000));
    });

    propertyTest('generateExcessiveDuration is > 120s', body: (random, i) {
      final duration = generateExcessiveDuration(random);
      expect(duration.inMilliseconds, greaterThan(120000));
    });
  });

  group('Device generators', () {
    propertyTest('generateDeviceData produces valid device maps',
        body: (random, i) {
      final device = generateDeviceData(random);
      expect(device['id'], isNotNull);
      expect(device['device_id'], isNotNull);
      expect(device['name'], isNotNull);
      expect(device['type'], isNotNull);
      expect(device['capabilities'], isA<List>());
      expect(device['status'], anyOf('online', 'offline'));
    });
  });

  group('Routine generators', () {
    propertyTest('generateValidRoutineData produces valid routine maps',
        body: (random, i) {
      final routine = generateValidRoutineData(random);
      expect(routine['id'], isNotNull);
      expect(routine['name'], isNotNull);
      expect((routine['name'] as String).length, lessThanOrEqualTo(64));
      expect(routine['trigger'], isNotNull);
      expect(routine['actions'], isA<List>());
      expect((routine['actions'] as List).length, greaterThanOrEqualTo(1));
      expect((routine['actions'] as List).length, lessThanOrEqualTo(20));
    });

    propertyTest('generateInvalidRoutineData produces invalid routines',
        body: (random, i) {
      final routine = generateInvalidRoutineData(random);
      final name = routine['name'] as String? ?? '';
      final actions = routine['actions'] as List? ?? [];
      final trigger = routine['trigger'] as Map<String, dynamic>?;

      // At least one validation rule is violated
      final nameInvalid = name.isEmpty || name.length > 64;
      final actionsInvalid = actions.isEmpty || actions.length > 20;
      final triggerInvalid = trigger != null &&
          trigger['type'] == 'time' &&
          !RegExp(r'^([01]\d|2[0-3]):([0-5]\d)$').hasMatch(trigger['time'] ?? '');

      expect(
        nameInvalid || actionsInvalid || triggerInvalid,
        isTrue,
        reason: 'Generated routine should be invalid',
      );
    });
  });

  group('Backoff calculation', () {
    test('expectedBackoffDelay follows exponential pattern', () {
      expect(expectedBackoffDelay(0), Duration(seconds: 1));
      expect(expectedBackoffDelay(1), Duration(seconds: 2));
      expect(expectedBackoffDelay(2), Duration(seconds: 4));
      expect(expectedBackoffDelay(3), Duration(seconds: 8));
      expect(expectedBackoffDelay(4), Duration(seconds: 16));
      // Capped at 30
      expect(expectedBackoffDelay(5), Duration(seconds: 30));
      expect(expectedBackoffDelay(10), Duration(seconds: 30));
    });
  });

  group('Utility functions', () {
    test('randomInt produces values in range', () {
      final random = Random(kPropertyTestSeed);
      for (var i = 0; i < 100; i++) {
        final value = randomInt(random, 5, 10);
        expect(value, greaterThanOrEqualTo(5));
        expect(value, lessThanOrEqualTo(10));
      }
    });

    test('randomElement picks from list', () {
      final random = Random(kPropertyTestSeed);
      final list = ['a', 'b', 'c'];
      for (var i = 0; i < 100; i++) {
        final element = randomElement(random, list);
        expect(list.contains(element), isTrue);
      }
    });
  });
}
