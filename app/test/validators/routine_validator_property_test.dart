import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/validators/routine_validator.dart';
import 'package:Hermione_app/models/routine.dart';

import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 6.2, 6.7**
///
/// Property 12: Validação de rotina
/// Gerar rotinas com dados aleatórios e verificar que validação rejeita
/// corretamente para cada caso inválido.
void main() {
  group('RoutineValidator - Property-Based Tests', () {
    group('Valid routine properties', () {
      propertyTest(
        'property: valid routines are always accepted',
        iterations: 150,
        body: (random, i) {
          final data = generateValidRoutineData(random);
          final routine = Routine.fromJson(data);
          final result = RoutineValidator.validateRoutine(routine);
          expect(
            result.isValid,
            isTrue,
            reason:
                'Valid routine "${data['name']}" was rejected at iteration $i: ${result.errorMessage}',
          );
          expect(result.errorMessage, isNull);
        },
      );
    });

    group('Invalid routine properties', () {
      propertyTest(
        'property: invalid routines are always rejected',
        iterations: 150,
        body: (random, i) {
          final data = generateInvalidRoutineData(random);
          final routine = Routine.fromJson(data);
          final result = RoutineValidator.validateRoutine(routine);
          expect(
            result.isValid,
            isFalse,
            reason:
                'Invalid routine was accepted at iteration $i: name="${data['name']}", actions=${(data['actions'] as List).length}',
          );
          expect(result.errorMessage, isNotNull);
        },
      );

      propertyTest(
        'property: routine validation returns specific error messages',
        iterations: 150,
        body: (random, i) {
          final data = generateInvalidRoutineData(random);
          final routine = Routine.fromJson(data);
          final result = RoutineValidator.validateRoutine(routine);
          expect(
            result.errorMessage,
            isIn([
              'Nome inválido',
              'Defina ao menos 1 ação',
              'Máximo 20 ações por rotina',
              'Formato de horário inválido (HH:MM)',
            ]),
            reason:
                'Unexpected error message "${result.errorMessage}" at iteration $i',
          );
        },
      );
    });

    group('Empty name property', () {
      propertyTest(
        'property: routines with empty name are always rejected',
        iterations: 100,
        body: (random, i) {
          final routine = _buildRoutine(
            name: '',
            trigger: _randomValidTrigger(random),
            actionCount: random.nextInt(5) + 1,
            random: random,
          );
          final result = RoutineValidator.validateRoutine(routine);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Nome inválido');
        },
      );
    });

    group('Name too long property', () {
      propertyTest(
        'property: routines with name > 64 chars are always rejected',
        iterations: 100,
        body: (random, i) {
          final nameLength = random.nextInt(50) + 65; // 65-114 chars
          final name = _randomString(random, nameLength);
          final routine = _buildRoutine(
            name: name,
            trigger: _randomValidTrigger(random),
            actionCount: random.nextInt(5) + 1,
            random: random,
          );
          final result = RoutineValidator.validateRoutine(routine);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Nome inválido');
        },
      );
    });

    group('Empty actions property', () {
      propertyTest(
        'property: routines with no actions are always rejected',
        iterations: 100,
        body: (random, i) {
          final nameLength = random.nextInt(60) + 1;
          final name = _randomString(random, nameLength);
          final routine = _buildRoutine(
            name: name,
            trigger: _randomValidTrigger(random),
            actionCount: 0,
            random: random,
          );
          final result = RoutineValidator.validateRoutine(routine);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Defina ao menos 1 ação');
        },
      );
    });

    group('Too many actions property', () {
      propertyTest(
        'property: routines with > 20 actions are always rejected',
        iterations: 100,
        body: (random, i) {
          final actionCount = random.nextInt(10) + 21; // 21-30 actions
          final nameLength = random.nextInt(60) + 1;
          final name = _randomString(random, nameLength);
          final routine = _buildRoutine(
            name: name,
            trigger: _randomValidTrigger(random),
            actionCount: actionCount,
            random: random,
          );
          final result = RoutineValidator.validateRoutine(routine);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Máximo 20 ações por rotina');
        },
      );
    });

    group('Invalid time format property', () {
      propertyTest(
        'property: routines with invalid time trigger are always rejected',
        iterations: 100,
        body: (random, i) {
          final invalidTime = generateInvalidTime(random);
          final nameLength = random.nextInt(60) + 1;
          final name = _randomString(random, nameLength);
          final routine = _buildRoutine(
            name: name,
            trigger: RoutineTrigger(type: TriggerType.time, time: invalidTime),
            actionCount: random.nextInt(5) + 1,
            random: random,
          );
          final result = RoutineValidator.validateRoutine(routine);
          expect(result.isValid, isFalse);
          expect(
            result.errorMessage,
            'Formato de horário inválido (HH:MM)',
            reason:
                'Invalid time "$invalidTime" was not rejected at iteration $i',
          );
        },
      );

      propertyTest(
        'property: routines with valid time trigger are always accepted',
        iterations: 100,
        body: (random, i) {
          final validTime = generateValidTime(random);
          final nameLength = random.nextInt(60) + 1;
          final name = _randomString(random, nameLength);
          final routine = _buildRoutine(
            name: name,
            trigger: RoutineTrigger(type: TriggerType.time, time: validTime),
            actionCount: random.nextInt(5) + 1,
            random: random,
          );
          final result = RoutineValidator.validateRoutine(routine);
          expect(
            result.isValid,
            isTrue,
            reason:
                'Valid time "$validTime" was rejected at iteration $i: ${result.errorMessage}',
          );
        },
      );
    });
  });
}

// ============================================================================
// Test Helpers
// ============================================================================

/// Builds a Routine with the specified properties for testing.
Routine _buildRoutine({
  required String name,
  required RoutineTrigger trigger,
  required int actionCount,
  required Random random,
}) {
  final actions = List.generate(
    actionCount,
    (i) => RoutineAction(
      deviceId: 'device-${random.nextInt(999)}',
      action: ['ligar', 'desligar', 'ajustar'][random.nextInt(3)],
    ),
  );

  return Routine(
    id: 'test-${random.nextInt(99999)}',
    name: name,
    trigger: trigger,
    actions: actions,
    isActive: random.nextBool(),
    createdAt: DateTime(2025, 1, 1),
    updatedAt: DateTime(2025, 1, 1),
  );
}

/// Generates a random valid trigger (either time or condition).
RoutineTrigger _randomValidTrigger(Random random) {
  if (random.nextBool()) {
    final hour = random.nextInt(24).toString().padLeft(2, '0');
    final minute = random.nextInt(60).toString().padLeft(2, '0');
    return RoutineTrigger(type: TriggerType.time, time: '$hour:$minute');
  } else {
    return RoutineTrigger(
      type: TriggerType.condition,
      condition: DeviceCondition(
        deviceId: 'sensor-${random.nextInt(999)}',
        property: 'temperature',
        operator: ['>', '<', '==', '!='][random.nextInt(4)],
        value: random.nextInt(50),
      ),
    );
  }
}

/// Generates a random string of lowercase letters with the given length.
String _randomString(Random random, int length) {
  const chars = 'abcdefghijklmnopqrstuvwxyz';
  return String.fromCharCodes(
    Iterable.generate(
      length,
      (_) => chars.codeUnitAt(random.nextInt(chars.length)),
    ),
  );
}
