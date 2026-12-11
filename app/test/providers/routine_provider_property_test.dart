import 'dart:math';

import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/routine.dart';
import 'package:Hermione_app/providers/routine_provider.dart';
import 'package:Hermione_app/services/routine_service.dart';
import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 6.3**
///
/// Property 13: Toggle de estado de rotina é idempotente
/// - Para qualquer rotina, invocar toggle deve inverter o estado
///   (active → inactive, inactive → active).
/// - Invocar toggle duas vezes consecutivas deve retornar ao estado original.

// =============================================================================
// Async variant of propertyTest for tests that require awaiting Futures
// =============================================================================

/// Async variant of [propertyTest] for tests that require awaiting Futures.
/// Uses the same seed (42) and 100 iterations for consistency.
void asyncPropertyTest(
  String description, {
  int iterations = kDefaultIterations,
  required Future<void> Function(Random random, int iteration) body,
}) {
  assert(iterations >= 100, 'Property tests must run at least 100 iterations');
  test(description, () async {
    final random = Random(kPropertyTestSeed);
    for (var i = 0; i < iterations; i++) {
      try {
        await body(random, i);
      } catch (e) {
        throw TestFailure(
          'Property test failed at iteration $i:\n$e',
        );
      }
    }
  });
}

// =============================================================================
// Fake RoutineService for property testing
// =============================================================================

/// A fake RoutineService for property testing — toggleActive returns
/// the routine with inverted isActive.
class FakeRoutineService extends RoutineService {
  List<Routine> routinesToReturn = [];
  bool shouldFail = false;

  FakeRoutineService() : super(token: 'fake-token');

  @override
  Future<List<Routine>> fetchRoutines() async {
    if (shouldFail) throw RoutineException('Erro simulado');
    return routinesToReturn;
  }

  @override
  Future<Routine> createRoutine(Routine routine) async {
    if (shouldFail) throw RoutineException('Erro simulado');
    return routine;
  }

  @override
  Future<Routine> updateRoutine(Routine routine) async {
    if (shouldFail) throw RoutineException('Erro simulado');
    return routine;
  }

  @override
  Future<Routine> toggleActive(String routineId) async {
    if (shouldFail) throw RoutineException('Erro simulado');
    final original = routinesToReturn.firstWhere((r) => r.id == routineId);
    // Simulate backend confirming the toggle
    final toggled = original.copyWith(isActive: !original.isActive);
    // Update internal list to reflect new state for subsequent calls
    routinesToReturn = routinesToReturn.map((r) {
      if (r.id == routineId) return toggled;
      return r;
    }).toList();
    return toggled;
  }

  @override
  Future<void> deleteRoutine(String routineId) async {
    if (shouldFail) throw RoutineException('Erro simulado');
  }
}

// =============================================================================
// Helper to create a Routine from generated data map
// =============================================================================

/// Creates a Routine from generated data map.
Routine _routineFromData(Map<String, dynamic> data) {
  return Routine(
    id: data['id'] as String,
    name: data['name'] as String,
    trigger: RoutineTrigger.fromJson(data['trigger'] as Map<String, dynamic>),
    actions: (data['actions'] as List)
        .map((a) => RoutineAction.fromJson(a as Map<String, dynamic>))
        .toList(),
    isActive: data['is_active'] as bool,
    createdAt: DateTime.parse(data['created_at'] as String),
    updatedAt: DateTime.parse(data['updated_at'] as String),
  );
}

void main() {
  group('Property 13: Toggle de estado de rotina é idempotente', () {
    asyncPropertyTest(
      'single toggle inverts isActive for any routine',
      iterations: 100,
      body: (random, i) async {
        // Arrange: generate a random routine
        final data = generateValidRoutineData(random);
        final routine = _routineFromData(data);
        final originalIsActive = routine.isActive;

        final fakeService = FakeRoutineService();
        fakeService.routinesToReturn = [routine];
        final notifier = RoutineNotifier.withService(fakeService);

        // Load routine into state
        await notifier.fetchRoutines();
        expect(notifier.state.routines.length, 1);
        expect(notifier.state.routines.first.isActive, originalIsActive);

        // Act: toggle once
        await notifier.toggleActive(routine.id);

        // Assert: isActive is inverted
        expect(
          notifier.state.routines.first.isActive,
          !originalIsActive,
          reason: 'Iteration $i: toggle should invert isActive from '
              '$originalIsActive to ${!originalIsActive}',
        );
      },
    );

    asyncPropertyTest(
      'double toggle returns to original state (idempotent)',
      iterations: 100,
      body: (random, i) async {
        // Arrange: generate a random routine
        final data = generateValidRoutineData(random);
        final routine = _routineFromData(data);
        final originalIsActive = routine.isActive;

        final fakeService = FakeRoutineService();
        fakeService.routinesToReturn = [routine];
        final notifier = RoutineNotifier.withService(fakeService);

        // Load routine into state
        await notifier.fetchRoutines();
        expect(notifier.state.routines.first.isActive, originalIsActive);

        // Act: toggle twice
        await notifier.toggleActive(routine.id);
        await notifier.toggleActive(routine.id);

        // Assert: isActive returns to original
        expect(
          notifier.state.routines.first.isActive,
          originalIsActive,
          reason: 'Iteration $i: double toggle should return isActive to '
              'original value $originalIsActive',
        );
      },
    );
  });
}
