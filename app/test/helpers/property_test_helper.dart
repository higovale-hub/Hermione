import 'dart:math';

import 'package:flutter_test/flutter_test.dart';

/// Fixed seed for reproducibility in property-based tests.
const int kPropertyTestSeed = 42;

/// Default number of iterations for property tests.
const int kDefaultIterations = 100;

/// Executes a property-based test with a fixed seed (42) and 100+ iterations.
///
/// This provides deterministic random data generation for reproducibility
/// while testing universal properties across many inputs.
///
/// Usage:
/// ```dart
/// propertyTest('all valid emails pass validation', iterations: 150, body: (random, i) {
///   final email = generateValidEmail(random);
///   expect(validator.validateEmail(email).isValid, isTrue);
/// });
/// ```
void propertyTest(
  String description, {
  int iterations = kDefaultIterations,
  required void Function(Random random, int iteration) body,
}) {
  assert(iterations >= 100, 'Property tests must run at least 100 iterations');
  test(description, () {
    final random = Random(kPropertyTestSeed);
    for (var i = 0; i < iterations; i++) {
      try {
        body(random, i);
      } catch (e) {
        // Re-throw with iteration info for easier debugging
        throw TestFailure(
          'Property test failed at iteration $i:\n$e',
        );
      }
    }
  });
}

/// Grouped property test variant for use inside `group()` blocks.
/// Same as [propertyTest] but prefixes description with "property: ".
void groupedPropertyTest(
  String description, {
  int iterations = kDefaultIterations,
  required void Function(Random random, int iteration) body,
}) {
  propertyTest('property: $description', iterations: iterations, body: body);
}

// ============================================================================
// Random Data Generators
// ============================================================================

/// Characters allowed in the local part of an email.
const String _emailLocalChars = 'abcdefghijklmnopqrstuvwxyz0123456789._%+-';

/// Characters for domain labels.
const String _domainChars = 'abcdefghijklmnopqrstuvwxyz0123456789';

/// Top-level domains for generated emails.
const List<String> _tlds = [
  'com', 'org', 'net', 'io', 'dev', 'app', 'br', 'co', 'edu', 'gov',
];

/// Lowercase letters.
const String _lowerLetters = 'abcdefghijklmnopqrstuvwxyz';

/// Uppercase letters.
const String _upperLetters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

/// All letters.
const String _allLetters = _lowerLetters + _upperLetters;

/// Digits.
const String _digits = '0123456789';

/// Special characters commonly used in passwords.
const String _specialChars = '!@#\$%^&*()-_=+[]{}|;:,.<>?';

/// All printable ASCII characters for general string generation.
const String _printableAscii =
    'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    ' !@#\$%^&*()-_=+[]{}|;:,.<>?/~`\'"\\';

// ============================================================================
// Email Generators
// ============================================================================

/// Generates a valid email address (RFC 5322 simplified, max 254 chars).
String generateValidEmail(Random random) {
  final localLength = random.nextInt(20) + 1; // 1-20 chars
  final local = _randomString(random, _emailLocalChars, localLength);
  final domainLength = random.nextInt(10) + 2; // 2-11 chars
  final domain = _randomString(random, _domainChars, domainLength);
  final tld = _tlds[random.nextInt(_tlds.length)];
  return '$local@$domain.$tld';
}

/// Generates an invalid email (missing @, invalid domain, too long, etc.).
String generateInvalidEmail(Random random) {
  final type = random.nextInt(5);
  switch (type) {
    case 0:
      // Missing @
      return _randomString(random, _emailLocalChars, random.nextInt(15) + 3);
    case 1:
      // Missing domain
      final local = _randomString(random, _emailLocalChars, random.nextInt(10) + 1);
      return '$local@';
    case 2:
      // Missing TLD (no dot after @)
      final local = _randomString(random, _emailLocalChars, random.nextInt(10) + 1);
      final domain = _randomString(random, _domainChars, random.nextInt(5) + 1);
      return '$local@$domain';
    case 3:
      // Too long (> 254 chars): 210 + 1 (@) + 45 + 4 (.com) = 260 chars
      final local = _randomString(random, _emailLocalChars, 210);
      final domain = _randomString(random, _domainChars, 45);
      return '$local@$domain.com';
    case 4:
      // Empty string
      return '';
    default:
      return '';
  }
}

// ============================================================================
// Password Generators
// ============================================================================

/// Generates a valid password (min 8 chars, at least 1 letter + 1 digit).
String generateValidPassword(Random random) {
  final length = random.nextInt(24) + 8; // 8-31 chars
  final buffer = StringBuffer();

  // Ensure at least one letter
  buffer.write(_allLetters[random.nextInt(_allLetters.length)]);
  // Ensure at least one digit
  buffer.write(_digits[random.nextInt(_digits.length)]);

  // Fill remaining with mixed characters
  final remaining = length - 2;
  final mixedChars = _allLetters + _digits + _specialChars;
  for (var i = 0; i < remaining; i++) {
    buffer.write(mixedChars[random.nextInt(mixedChars.length)]);
  }

  // Shuffle the result to avoid predictable patterns
  final chars = buffer.toString().split('');
  chars.shuffle(random);
  return chars.join();
}

/// Generates an invalid password (too short, missing letter, or missing digit).
String generateInvalidPassword(Random random) {
  final type = random.nextInt(4);
  switch (type) {
    case 0:
      // Too short (< 8 chars)
      final length = random.nextInt(7) + 1; // 1-7 chars
      return _randomString(random, _allLetters + _digits, length);
    case 1:
      // No digits (only letters)
      final length = random.nextInt(16) + 8;
      return _randomString(random, _allLetters, length);
    case 2:
      // No letters (only digits)
      final length = random.nextInt(16) + 8;
      return _randomString(random, _digits, length);
    case 3:
      // Empty string
      return '';
    default:
      return '';
  }
}

// ============================================================================
// Message Generators
// ============================================================================

/// Generates a valid chat message (1-2000 chars after trim).
String generateValidMessage(Random random) {
  final length = random.nextInt(2000) + 1; // 1-2000 chars
  return _randomString(random, _printableAscii, length).trim().isEmpty
      ? 'a' // Ensure non-empty after trim
      : _randomString(random, _printableAscii, length);
}

/// Generates a short valid message (1-100 chars) for tests that don't need long strings.
String generateShortMessage(Random random) {
  final length = random.nextInt(100) + 1;
  final chars = _lowerLetters + _upperLetters + _digits + ' ';
  return _randomString(random, chars, length).trim().isEmpty
      ? 'message'
      : _randomString(random, chars, length);
}

/// Generates an invalid message (empty, whitespace-only, or > 2000 chars).
String generateInvalidMessage(Random random) {
  final type = random.nextInt(3);
  switch (type) {
    case 0:
      // Empty
      return '';
    case 1:
      // Whitespace only
      final length = random.nextInt(10) + 1;
      return ' ' * length;
    case 2:
      // Too long (> 2000 chars)
      final length = random.nextInt(1000) + 2001; // 2001-3000 chars
      return _randomString(random, _printableAscii, length);
    default:
      return '';
  }
}

// ============================================================================
// Duration Generators
// ============================================================================

/// Generates a valid recording duration (>= 1 second and <= 120 seconds).
Duration generateValidRecordingDuration(Random random) {
  // 1000ms to 120000ms
  final millis = random.nextInt(119001) + 1000;
  return Duration(milliseconds: millis);
}

/// Generates a duration that is too short for recording (< 1 second).
Duration generateTooShortDuration(Random random) {
  // 0ms to 999ms
  final millis = random.nextInt(1000);
  return Duration(milliseconds: millis);
}

/// Generates a duration that exceeds the max recording limit (> 120 seconds).
Duration generateExcessiveDuration(Random random) {
  // 120001ms to 240000ms
  final millis = random.nextInt(120000) + 120001;
  return Duration(milliseconds: millis);
}

/// Generates a random duration within a specified range.
Duration generateDuration(Random random, {int minMs = 0, int maxMs = 300000}) {
  final millis = random.nextInt(maxMs - minMs + 1) + minMs;
  return Duration(milliseconds: millis);
}

// ============================================================================
// Device Generators
// ============================================================================

/// Device types used in generation.
const List<String> _deviceTypes = [
  'light', 'switch', 'sensor', 'thermostat', 'lock', 'camera', 'plug',
];

/// Device capabilities by type.
const Map<String, List<String>> _deviceCapabilities = {
  'light': ['on_off', 'brightness', 'color'],
  'switch': ['on_off'],
  'sensor': ['temperature', 'humidity', 'motion'],
  'thermostat': ['on_off', 'temperature_set'],
  'lock': ['lock_unlock'],
  'camera': ['on_off', 'snapshot'],
  'plug': ['on_off', 'power_meter'],
};

/// Generates a random Device with valid data.
Map<String, dynamic> generateDeviceData(Random random) {
  final type = _deviceTypes[random.nextInt(_deviceTypes.length)];
  final capabilities = _deviceCapabilities[type] ?? ['on_off'];
  final isOnline = random.nextBool();
  final isSensor = type == 'sensor';
  final nameLength = random.nextInt(45) + 3; // 3-47 chars (within 50 limit)

  return {
    'id': _generateUuid(random),
    'device_id': 'esp32-${random.nextInt(999).toString().padLeft(3, '0')}',
    'name': _randomString(random, _lowerLetters + ' ', nameLength).trim(),
    'type': type,
    'capabilities': capabilities,
    'status': isOnline ? 'online' : 'offline',
    'state': {'power': random.nextBool()},
    'last_seen': DateTime.now()
        .subtract(Duration(minutes: random.nextInt(1440)))
        .toIso8601String(),
    if (isSensor) 'sensor_value': random.nextDouble() * 100,
  };
}

/// Generates a device with a name exceeding 50 characters (for truncation tests).
Map<String, dynamic> generateDeviceWithLongName(Random random) {
  final device = generateDeviceData(random);
  device['name'] = _randomString(random, _lowerLetters + ' ', random.nextInt(50) + 51);
  return device;
}

// ============================================================================
// Routine Generators
// ============================================================================

/// Generates a valid routine data map.
Map<String, dynamic> generateValidRoutineData(Random random) {
  final nameLength = random.nextInt(60) + 1; // 1-60 chars (within 64 limit)
  final actionCount = random.nextInt(5) + 1; // 1-5 actions

  return {
    'id': _generateUuid(random),
    'name': _randomString(random, _lowerLetters + ' ', nameLength).trim().isEmpty
        ? 'routine'
        : _randomString(random, _lowerLetters + ' ', nameLength).trim(),
    'trigger': _generateValidTrigger(random),
    'actions': List.generate(actionCount, (_) => _generateRoutineAction(random)),
    'is_active': random.nextBool(),
    'created_at': DateTime.now()
        .subtract(Duration(days: random.nextInt(365)))
        .toIso8601String(),
    'updated_at': DateTime.now().toIso8601String(),
  };
}

/// Generates an invalid routine data map (missing actions, invalid trigger, etc.).
Map<String, dynamic> generateInvalidRoutineData(Random random) {
  final type = random.nextInt(5);
  switch (type) {
    case 0:
      // Empty name
      return {
        ..._baseRoutineData(random),
        'name': '',
      };
    case 1:
      // Name too long (> 64 chars)
      return {
        ..._baseRoutineData(random),
        'name': _randomString(random, _lowerLetters, random.nextInt(50) + 65),
      };
    case 2:
      // No actions
      return {
        ..._baseRoutineData(random),
        'actions': <Map<String, dynamic>>[],
      };
    case 3:
      // Too many actions (> 20)
      return {
        ..._baseRoutineData(random),
        'actions': List.generate(
          random.nextInt(10) + 21,
          (_) => _generateRoutineAction(random),
        ),
      };
    case 4:
      // Invalid time trigger
      return {
        ..._baseRoutineData(random),
        'trigger': {'type': 'time', 'time': '25:99'},
      };
    default:
      return _baseRoutineData(random);
  }
}

Map<String, dynamic> _baseRoutineData(Random random) {
  return {
    'id': _generateUuid(random),
    'name': _randomString(random, _lowerLetters + ' ', 10),
    'trigger': _generateValidTrigger(random),
    'actions': [_generateRoutineAction(random)],
    'is_active': true,
    'created_at': DateTime.now().toIso8601String(),
    'updated_at': DateTime.now().toIso8601String(),
  };
}

Map<String, dynamic> _generateValidTrigger(Random random) {
  final isTimeTrigger = random.nextBool();
  if (isTimeTrigger) {
    final hour = random.nextInt(24).toString().padLeft(2, '0');
    final minute = random.nextInt(60).toString().padLeft(2, '0');
    return {'type': 'time', 'time': '$hour:$minute'};
  } else {
    return {
      'type': 'condition',
      'condition': {
        'device_id': _generateUuid(random),
        'property': 'temperature',
        'operator': ['>','<','==','!='][random.nextInt(4)],
        'value': random.nextInt(50),
      },
    };
  }
}

Map<String, dynamic> _generateRoutineAction(Random random) {
  return {
    'device_id': _generateUuid(random),
    'action': ['ligar', 'desligar', 'ajustar'][random.nextInt(3)],
    'params': random.nextBool() ? {'brightness': random.nextInt(100)} : null,
  };
}

// ============================================================================
// Time/Schedule Generators
// ============================================================================

/// Generates a valid time string in HH:MM format.
String generateValidTime(Random random) {
  final hour = random.nextInt(24).toString().padLeft(2, '0');
  final minute = random.nextInt(60).toString().padLeft(2, '0');
  return '$hour:$minute';
}

/// Generates an invalid time string.
String generateInvalidTime(Random random) {
  final type = random.nextInt(4);
  switch (type) {
    case 0:
      return '${random.nextInt(76) + 24}:${random.nextInt(60).toString().padLeft(2, '0')}';
    case 1:
      return '${random.nextInt(24).toString().padLeft(2, '0')}:${random.nextInt(40) + 60}';
    case 2:
      return _randomString(random, _lowerLetters, random.nextInt(5) + 1);
    case 3:
      return '';
    default:
      return '99:99';
  }
}

// ============================================================================
// Personality Mode Generators
// ============================================================================

/// Valid personality modes.
const List<String> validPersonalityModes = ['nerd', 'scientist', 'mixed'];

/// Generates a valid personality mode string.
String generateValidPersonalityMode(Random random) {
  return validPersonalityModes[random.nextInt(validPersonalityModes.length)];
}

/// Generates an invalid personality mode string.
String generateInvalidPersonalityMode(Random random) {
  final invalidModes = ['invalid', 'unknown', '', 'NERD', 'Scientist', 'MiXeD', '123'];
  return invalidModes[random.nextInt(invalidModes.length)];
}

// ============================================================================
// WebSocket/Connection Generators
// ============================================================================

/// Generates a reconnection attempt number (0-4 for valid, 5+ for exceeded).
int generateReconnectAttempt(Random random, {bool exceeded = false}) {
  if (exceeded) return random.nextInt(10) + 5;
  return random.nextInt(5);
}

/// Calculates expected backoff delay for a given attempt number.
Duration expectedBackoffDelay(int attempt) {
  final seconds = min(1 * pow(2, attempt).toInt(), 30);
  return Duration(seconds: seconds);
}

// ============================================================================
// Conversation/History Generators
// ============================================================================

/// Generates a random conversation ID (UUID v4 format).
String generateConversationId(Random random) {
  return _generateUuid(random);
}

/// Generates a list of unique conversation IDs.
List<String> generateUniqueConversationIds(Random random, int count) {
  final ids = <String>{};
  while (ids.length < count) {
    ids.add(_generateUuid(random));
  }
  return ids.toList();
}

// ============================================================================
// Notification Generators
// ============================================================================

/// Notification categories matching the app's enum.
const List<String> notificationCategories = [
  'sensorAlert',
  'routineComplete',
  'hermioneMessage',
];

/// Generates a random notification category.
String generateNotificationCategory(Random random) {
  return notificationCategories[random.nextInt(notificationCategories.length)];
}

/// Generates notification preferences (map of category → enabled).
Map<String, bool> generateNotificationPreferences(Random random) {
  return {
    for (final category in notificationCategories) category: random.nextBool(),
  };
}

// ============================================================================
// JWT Generators (for testing auth logic)
// ============================================================================

/// Generates a fake JWT payload with a given expiration time.
Map<String, dynamic> generateJwtPayload(Random random, {bool expired = false}) {
  final now = DateTime.now();
  final exp = expired
      ? now.subtract(Duration(hours: random.nextInt(24) + 1))
      : now.add(Duration(hours: random.nextInt(24) + 1));
  return {
    'sub': 'user-${random.nextInt(9999)}',
    'email': generateValidEmail(random),
    'exp': exp.millisecondsSinceEpoch ~/ 1000,
    'iat': now.millisecondsSinceEpoch ~/ 1000,
  };
}

/// Generates a corrupted/invalid JWT string.
String generateCorruptedJwt(Random random) {
  final type = random.nextInt(4);
  switch (type) {
    case 0:
      return ''; // Empty
    case 1:
      return 'not.a.jwt'; // Wrong format
    case 2:
      return _randomString(random, _lowerLetters + _digits, random.nextInt(50) + 5);
    case 3:
      return 'eyJhbGciOiJIUzI1NiJ9.CORRUPTED.signature'; // Corrupted payload
    default:
      return '';
  }
}

// ============================================================================
// Utility Functions
// ============================================================================

/// Generates a random string of the given length from the given character set.
String _randomString(Random random, String chars, int length) {
  return String.fromCharCodes(
    Iterable.generate(
      length,
      (_) => chars.codeUnitAt(random.nextInt(chars.length)),
    ),
  );
}

/// Generates a UUID v4-like string (not cryptographically random, for testing only).
String _generateUuid(Random random) {
  final hex = '0123456789abcdef';
  String segment(int length) =>
      String.fromCharCodes(Iterable.generate(
        length,
        (_) => hex.codeUnitAt(random.nextInt(hex.length)),
      ));
  return '${segment(8)}-${segment(4)}-4${segment(3)}-${segment(4)}-${segment(12)}';
}

/// Generates a random integer within a range (inclusive).
int randomInt(Random random, int min, int max) {
  return random.nextInt(max - min + 1) + min;
}

/// Picks a random element from a list.
T randomElement<T>(Random random, List<T> list) {
  return list[random.nextInt(list.length)];
}

/// Generates a random boolean with a given probability of being true.
bool randomBool(Random random, {double trueProbability = 0.5}) {
  return random.nextDouble() < trueProbability;
}
