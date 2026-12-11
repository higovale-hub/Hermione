import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/validators/routine_validator.dart';
import 'package:Hermione_app/models/routine.dart';

/// Helper para criar uma rotina válida com valores padrão razoáveis.
Routine _validRoutine({
  String name = 'Rotina Teste',
  RoutineTrigger? trigger,
  List<RoutineAction>? actions,
}) {
  return Routine(
    id: 'test-id',
    name: name,
    trigger: trigger ??
        const RoutineTrigger(type: TriggerType.time, time: '08:00'),
    actions: actions ??
        const [RoutineAction(deviceId: 'dev-1', action: 'ligar')],
    isActive: true,
    createdAt: DateTime(2025, 1, 1),
    updatedAt: DateTime(2025, 1, 1),
  );
}

void main() {
  group('RoutineValidator.validateRoutine', () {
    group('validação de nome', () {
      test('retorna inválido para nome vazio', () {
        final routine = _validRoutine(name: '');
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Nome inválido');
      });

      test('retorna inválido para nome com mais de 64 caracteres', () {
        final routine = _validRoutine(name: 'a' * 65);
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Nome inválido');
      });

      test('retorna válido para nome com exatamente 64 caracteres', () {
        final routine = _validRoutine(name: 'a' * 64);
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });

      test('retorna válido para nome com 1 caractere', () {
        final routine = _validRoutine(name: 'A');
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });
    });

    group('validação de ações', () {
      test('retorna inválido para lista de ações vazia', () {
        final routine = _validRoutine(actions: []);
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Defina ao menos 1 ação');
      });

      test('retorna inválido para mais de 20 ações', () {
        final actions = List.generate(
          21,
          (i) => RoutineAction(deviceId: 'dev-$i', action: 'ligar'),
        );
        final routine = _validRoutine(actions: actions);
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Máximo 20 ações por rotina');
      });

      test('retorna válido para exatamente 20 ações', () {
        final actions = List.generate(
          20,
          (i) => RoutineAction(deviceId: 'dev-$i', action: 'ligar'),
        );
        final routine = _validRoutine(actions: actions);
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });

      test('retorna válido para exatamente 1 ação', () {
        final routine = _validRoutine(
          actions: const [RoutineAction(deviceId: 'dev-1', action: 'ligar')],
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });
    });

    group('validação de trigger temporal', () {
      test('retorna inválido para trigger time sem campo time', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: null),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Formato de horário inválido (HH:MM)');
      });

      test('retorna inválido para trigger time com formato inválido', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: '25:00'),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Formato de horário inválido (HH:MM)');
      });

      test('retorna inválido para trigger time com minutos inválidos', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: '12:60'),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Formato de horário inválido (HH:MM)');
      });

      test('retorna inválido para trigger time com formato sem dois dígitos', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: '8:00'),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Formato de horário inválido (HH:MM)');
      });

      test('retorna inválido para trigger time com string vazia', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: ''),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isFalse);
        expect(result.errorMessage, 'Formato de horário inválido (HH:MM)');
      });

      test('retorna válido para trigger time 00:00', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: '00:00'),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });

      test('retorna válido para trigger time 23:59', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: '23:59'),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });

      test('retorna válido para trigger time 12:30', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(type: TriggerType.time, time: '12:30'),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });
    });

    group('validação de trigger condição', () {
      test('retorna válido para trigger tipo condition', () {
        final routine = _validRoutine(
          trigger: const RoutineTrigger(
            type: TriggerType.condition,
            condition: DeviceCondition(
              deviceId: 'sensor-1',
              property: 'temperature',
              operator: '>',
              value: 30,
            ),
          ),
        );
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
      });
    });

    group('rotina completamente válida', () {
      test('retorna válido para rotina com todos os campos corretos', () {
        final routine = _validRoutine();
        final result = RoutineValidator.validateRoutine(routine);
        expect(result.isValid, isTrue);
        expect(result.errorMessage, isNull);
      });
    });
  });
}
