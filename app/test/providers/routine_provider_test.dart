import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/routine.dart';
import 'package:Hermione_app/providers/routine_provider.dart';
import 'package:Hermione_app/services/routine_service.dart';

/// A fake RoutineService for testing — allows control over success/failure.
class FakeRoutineService extends RoutineService {
  List<Routine> routinesToReturn = [];
  Routine? createdRoutine;
  Routine? updatedRoutine;
  Routine? toggledRoutine;
  bool shouldFail = false;
  String failMessage = 'Erro simulado';

  FakeRoutineService() : super(token: 'fake-token');

  @override
  Future<List<Routine>> fetchRoutines() async {
    if (shouldFail) throw RoutineException(failMessage);
    return routinesToReturn;
  }

  @override
  Future<Routine> createRoutine(Routine routine) async {
    if (shouldFail) throw RoutineException(failMessage);
    createdRoutine = routine;
    return routine;
  }

  @override
  Future<Routine> updateRoutine(Routine routine) async {
    if (shouldFail) throw RoutineException(failMessage);
    updatedRoutine = routine;
    return routine;
  }

  @override
  Future<Routine> toggleActive(String routineId) async {
    if (shouldFail) throw RoutineException(failMessage);
    // Return a routine with toggled isActive
    final original = routinesToReturn.firstWhere((r) => r.id == routineId);
    toggledRoutine = original.copyWith(isActive: !original.isActive);
    return toggledRoutine!;
  }

  @override
  Future<void> deleteRoutine(String routineId) async {
    if (shouldFail) throw RoutineException(failMessage);
  }
}

/// Helper to create a valid test routine.
Routine _createTestRoutine({
  String id = 'routine-1',
  String name = 'Rotina Teste',
  bool isActive = true,
  int actionCount = 1,
  TriggerType triggerType = TriggerType.time,
  String? time = '08:30',
}) {
  return Routine(
    id: id,
    name: name,
    trigger: RoutineTrigger(
      type: triggerType,
      time: triggerType == TriggerType.time ? time : null,
      condition: triggerType == TriggerType.condition
          ? const DeviceCondition(
              deviceId: 'dev-1',
              property: 'temperature',
              operator: '>',
              value: 25,
            )
          : null,
    ),
    actions: List.generate(
      actionCount,
      (i) => RoutineAction(deviceId: 'device-$i', action: 'ligar'),
    ),
    isActive: isActive,
    createdAt: DateTime(2024, 1, 1),
    updatedAt: DateTime(2024, 1, 1),
  );
}

void main() {
  late FakeRoutineService fakeService;
  late RoutineNotifier notifier;

  setUp(() {
    fakeService = FakeRoutineService();
    notifier = RoutineNotifier.withService(fakeService);
  });

  group('RoutineNotifier - Initial State', () {
    test('initial state has empty routines, not loading, no error', () {
      expect(notifier.state.routines, isEmpty);
      expect(notifier.state.isLoading, false);
      expect(notifier.state.error, isNull);
    });
  });

  group('RoutineNotifier - fetchRoutines', () {
    test('fetchRoutines loads routines on success', () async {
      final routines = [
        _createTestRoutine(id: 'r1', name: 'Rotina 1'),
        _createTestRoutine(id: 'r2', name: 'Rotina 2'),
      ];
      fakeService.routinesToReturn = routines;

      await notifier.fetchRoutines();

      expect(notifier.state.routines.length, 2);
      expect(notifier.state.routines[0].id, 'r1');
      expect(notifier.state.routines[1].id, 'r2');
      expect(notifier.state.isLoading, false);
      expect(notifier.state.error, isNull);
    });

    test('fetchRoutines sets error on failure', () async {
      fakeService.shouldFail = true;
      fakeService.failMessage = 'Erro ao carregar rotinas.';

      await notifier.fetchRoutines();

      expect(notifier.state.routines, isEmpty);
      expect(notifier.state.isLoading, false);
      expect(notifier.state.error, contains('Erro ao carregar rotinas'));
    });
  });

  group('RoutineNotifier - createRoutine', () {
    test('createRoutine adds routine to list on success', () async {
      final routine = _createTestRoutine(id: 'new-1', name: 'Nova Rotina');

      await notifier.createRoutine(routine);

      expect(notifier.state.routines.length, 1);
      expect(notifier.state.routines.first.id, 'new-1');
      expect(notifier.state.isLoading, false);
      expect(notifier.state.error, isNull);
    });

    test('createRoutine sets error for invalid routine (empty name)', () async {
      final routine = _createTestRoutine(name: '');

      await notifier.createRoutine(routine);

      expect(notifier.state.routines, isEmpty);
      expect(notifier.state.error, 'Nome inválido');
    });

    test('createRoutine sets error for invalid routine (name too long)',
        () async {
      final routine = _createTestRoutine(name: 'A' * 65);

      await notifier.createRoutine(routine);

      expect(notifier.state.routines, isEmpty);
      expect(notifier.state.error, 'Nome inválido');
    });

    test('createRoutine sets error for invalid routine (no actions)', () async {
      final routine = _createTestRoutine(actionCount: 0);

      await notifier.createRoutine(routine);

      expect(notifier.state.routines, isEmpty);
      expect(notifier.state.error, 'Defina ao menos 1 ação');
    });

    test('createRoutine sets error for invalid routine (> 20 actions)',
        () async {
      final routine = _createTestRoutine(actionCount: 21);

      await notifier.createRoutine(routine);

      expect(notifier.state.routines, isEmpty);
      expect(notifier.state.error, 'Máximo 20 ações por rotina');
    });

    test('createRoutine sets error for invalid time trigger', () async {
      final routine = _createTestRoutine(
        triggerType: TriggerType.time,
        time: '25:99',
      );

      await notifier.createRoutine(routine);

      expect(notifier.state.routines, isEmpty);
      expect(notifier.state.error, 'Formato de horário inválido (HH:MM)');
    });

    test('createRoutine preserves previous state on backend failure', () async {
      // Pre-populate with existing routine
      fakeService.routinesToReturn = [
        _createTestRoutine(id: 'existing-1'),
      ];
      await notifier.fetchRoutines();
      expect(notifier.state.routines.length, 1);

      // Now make the service fail
      fakeService.shouldFail = true;
      fakeService.failMessage = 'Erro ao criar rotina.';

      final newRoutine = _createTestRoutine(id: 'new-1', name: 'Nova');
      await notifier.createRoutine(newRoutine);

      // Should still have only the original routine
      expect(notifier.state.routines.length, 1);
      expect(notifier.state.routines.first.id, 'existing-1');
      expect(notifier.state.error, contains('Erro ao criar rotina'));
    });
  });

  group('RoutineNotifier - updateRoutine', () {
    test('updateRoutine replaces routine in list on success', () async {
      fakeService.routinesToReturn = [
        _createTestRoutine(id: 'r1', name: 'Original'),
      ];
      await notifier.fetchRoutines();

      final updated = _createTestRoutine(id: 'r1', name: 'Atualizada');
      await notifier.updateRoutine(updated);

      expect(notifier.state.routines.length, 1);
      expect(notifier.state.routines.first.name, 'Atualizada');
      expect(notifier.state.isLoading, false);
      expect(notifier.state.error, isNull);
    });

    test('updateRoutine sets error for invalid routine', () async {
      fakeService.routinesToReturn = [
        _createTestRoutine(id: 'r1', name: 'Original'),
      ];
      await notifier.fetchRoutines();

      final invalid = _createTestRoutine(id: 'r1', name: '');
      await notifier.updateRoutine(invalid);

      // Should keep original
      expect(notifier.state.routines.first.name, 'Original');
      expect(notifier.state.error, 'Nome inválido');
    });

    test('updateRoutine preserves previous state on backend failure', () async {
      fakeService.routinesToReturn = [
        _createTestRoutine(id: 'r1', name: 'Original'),
      ];
      await notifier.fetchRoutines();

      fakeService.shouldFail = true;
      fakeService.failMessage = 'Erro ao atualizar rotina.';

      final updated = _createTestRoutine(id: 'r1', name: 'Nova');
      await notifier.updateRoutine(updated);

      // Should still have original name
      expect(notifier.state.routines.first.name, 'Original');
      expect(notifier.state.error, contains('Erro ao atualizar rotina'));
    });
  });

  group('RoutineNotifier - toggleActive', () {
    test('toggleActive inverts isActive optimistically then confirms',
        () async {
      final routine = _createTestRoutine(id: 'r1', isActive: true);
      fakeService.routinesToReturn = [routine];
      await notifier.fetchRoutines();

      await notifier.toggleActive('r1');

      expect(notifier.state.routines.first.isActive, false);
      expect(notifier.state.error, isNull);
    });

    test('toggleActive from inactive to active', () async {
      final routine = _createTestRoutine(id: 'r1', isActive: false);
      fakeService.routinesToReturn = [routine];
      await notifier.fetchRoutines();

      await notifier.toggleActive('r1');

      expect(notifier.state.routines.first.isActive, true);
      expect(notifier.state.error, isNull);
    });

    test('toggleActive reverts on backend failure', () async {
      final routine = _createTestRoutine(id: 'r1', isActive: true);
      fakeService.routinesToReturn = [routine];
      await notifier.fetchRoutines();

      fakeService.shouldFail = true;
      fakeService.failMessage = 'Erro ao alternar estado da rotina.';

      await notifier.toggleActive('r1');

      // Should revert to original state
      expect(notifier.state.routines.first.isActive, true);
      expect(notifier.state.error, contains('Erro ao alternar estado'));
    });
  });

  group('RoutineNotifier - deleteRoutine', () {
    test('deleteRoutine removes routine from list on success', () async {
      fakeService.routinesToReturn = [
        _createTestRoutine(id: 'r1', name: 'Rotina 1'),
        _createTestRoutine(id: 'r2', name: 'Rotina 2'),
      ];
      await notifier.fetchRoutines();
      expect(notifier.state.routines.length, 2);

      await notifier.deleteRoutine('r1');

      expect(notifier.state.routines.length, 1);
      expect(notifier.state.routines.first.id, 'r2');
      expect(notifier.state.error, isNull);
    });

    test('deleteRoutine restores routine on backend failure', () async {
      fakeService.routinesToReturn = [
        _createTestRoutine(id: 'r1', name: 'Rotina 1'),
      ];
      await notifier.fetchRoutines();

      fakeService.shouldFail = true;
      fakeService.failMessage = 'Erro ao excluir rotina.';

      await notifier.deleteRoutine('r1');

      // Should still have the routine
      expect(notifier.state.routines.length, 1);
      expect(notifier.state.routines.first.id, 'r1');
      expect(notifier.state.error, contains('Erro ao excluir rotina'));
    });
  });

  group('RoutineNotifier - null token (no service)', () {
    test('all methods are no-ops when token is null', () async {
      final nullNotifier = RoutineNotifier(token: null);

      await nullNotifier.fetchRoutines();
      expect(nullNotifier.state.routines, isEmpty);

      await nullNotifier.createRoutine(_createTestRoutine());
      expect(nullNotifier.state.routines, isEmpty);

      await nullNotifier.updateRoutine(_createTestRoutine());
      expect(nullNotifier.state.routines, isEmpty);

      await nullNotifier.toggleActive('r1');
      expect(nullNotifier.state.routines, isEmpty);

      await nullNotifier.deleteRoutine('r1');
      expect(nullNotifier.state.routines, isEmpty);
    });
  });
}
