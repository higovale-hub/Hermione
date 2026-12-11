import '../models/routine.dart';
import 'credential_validator.dart';

/// Validador de rotinas de automação.
///
/// Implementa validação local de rotinas conforme regras:
/// - Nome: não vazio e máximo 64 caracteres.
/// - Ações: ao menos 1 ação, máximo 20 ações.
/// - Trigger: deve estar definido; se tipo "time", formato HH:MM válido.
class RoutineValidator {
  /// Valida uma rotina antes de envio ao backend.
  ///
  /// Regras de validação:
  /// 1. Nome não pode ser vazio e não pode exceder 64 caracteres.
  /// 2. Deve possuir ao menos 1 ação.
  /// 3. Não pode exceder 20 ações.
  /// 4. Trigger deve estar definido (não nulo).
  /// 5. Se trigger tipo "time", o campo time deve seguir formato HH:MM.
  static ValidationResult validateRoutine(Routine routine) {
    if (routine.name.isEmpty || routine.name.length > 64) {
      return const ValidationResult.invalid('Nome inválido');
    }
    if (routine.actions.isEmpty) {
      return const ValidationResult.invalid('Defina ao menos 1 ação');
    }
    if (routine.actions.length > 20) {
      return const ValidationResult.invalid('Máximo 20 ações por rotina');
    }
    if (routine.trigger.type == TriggerType.time) {
      final timeRegex = RegExp(r'^([01]\d|2[0-3]):([0-5]\d)$');
      if (!timeRegex.hasMatch(routine.trigger.time ?? '')) {
        return const ValidationResult.invalid(
            'Formato de horário inválido (HH:MM)');
      }
    }
    return const ValidationResult.valid();
  }
}
