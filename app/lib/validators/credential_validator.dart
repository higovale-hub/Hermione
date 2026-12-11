/// Resultado de validação de credenciais.
///
/// Encapsula o resultado de uma validação indicando se é válido
/// e, caso inválido, a mensagem de erro específica.
class ValidationResult {
  final bool isValid;
  final String? errorMessage;

  const ValidationResult.valid()
      : isValid = true,
        errorMessage = null;

  const ValidationResult.invalid(this.errorMessage) : isValid = false;
}

/// Validador de credenciais de autenticação.
///
/// Implementa validação local de email e senha conforme regras:
/// - Email: formato RFC 5322 simplificado, máximo 254 caracteres.
/// - Senha: mínimo 8 caracteres, ao menos 1 letra e 1 número.
class CredentialValidator {
  /// Valida email conforme RFC 5322 simplificado + max 254 chars.
  ///
  /// Regras de validação:
  /// 1. Email não pode ser vazio.
  /// 2. Email não pode ter mais de 254 caracteres.
  /// 3. Email deve seguir o formato: local@domínio.tld (regex simplificada).
  static ValidationResult validateEmail(String email) {
    if (email.isEmpty) return const ValidationResult.invalid('Email obrigatório');
    if (email.length > 254) {
      return const ValidationResult.invalid('Email muito longo');
    }
    final regex = RegExp(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$');
    if (!regex.hasMatch(email)) {
      return const ValidationResult.invalid('Email inválido');
    }
    return const ValidationResult.valid();
  }

  /// Valida senha: min 8 chars, ao menos 1 letra e 1 número.
  ///
  /// Regras de validação:
  /// 1. Senha deve ter no mínimo 8 caracteres.
  /// 2. Senha deve conter ao menos uma letra (a-z ou A-Z).
  /// 3. Senha deve conter ao menos um número (0-9).
  static ValidationResult validatePassword(String password) {
    if (password.length < 8) {
      return const ValidationResult.invalid('Mínimo 8 caracteres');
    }
    if (!RegExp(r'[a-zA-Z]').hasMatch(password)) {
      return const ValidationResult.invalid('Deve conter ao menos uma letra');
    }
    if (!RegExp(r'[0-9]').hasMatch(password)) {
      return const ValidationResult.invalid('Deve conter ao menos um número');
    }
    return const ValidationResult.valid();
  }
}
