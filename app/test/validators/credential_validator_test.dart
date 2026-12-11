import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/validators/credential_validator.dart';

void main() {
  group('CredentialValidator.validateEmail', () {
    test('retorna inválido para email vazio', () {
      final result = CredentialValidator.validateEmail('');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Email obrigatório');
    });

    test('retorna inválido para email com mais de 254 caracteres', () {
      final longEmail = '${'a' * 246}@test.com'; // 255 chars (> 254)
      final result = CredentialValidator.validateEmail(longEmail);
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Email muito longo');
    });

    test('retorna inválido para email sem @', () {
      final result = CredentialValidator.validateEmail('emailinvalido.com');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Email inválido');
    });

    test('retorna inválido para email sem domínio', () {
      final result = CredentialValidator.validateEmail('user@');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Email inválido');
    });

    test('retorna inválido para email sem TLD de ao menos 2 chars', () {
      final result = CredentialValidator.validateEmail('user@domain.c');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Email inválido');
    });

    test('retorna inválido para email com espaço', () {
      final result = CredentialValidator.validateEmail('user @domain.com');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Email inválido');
    });

    test('retorna válido para email correto simples', () {
      final result = CredentialValidator.validateEmail('user@example.com');
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });

    test('retorna válido para email com caracteres especiais no local', () {
      final result =
          CredentialValidator.validateEmail('user.name+tag@example.co.uk');
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });

    test('retorna válido para email com números', () {
      final result = CredentialValidator.validateEmail('user123@domain456.com');
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });

    test('retorna válido para email com exatamente 254 caracteres', () {
      // Construir email com exatamente 254 chars
      // local@domain.com -> local precisa ter 254 - 1(@) - 10(domain.com) = 243
      final local = 'a' * 243;
      final email = '$local@domain.com';
      expect(email.length, 254);
      final result = CredentialValidator.validateEmail(email);
      expect(result.isValid, isTrue);
    });
  });

  group('CredentialValidator.validatePassword', () {
    test('retorna inválido para senha com menos de 8 caracteres', () {
      final result = CredentialValidator.validatePassword('abc123');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Mínimo 8 caracteres');
    });

    test('retorna inválido para senha vazia', () {
      final result = CredentialValidator.validatePassword('');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Mínimo 8 caracteres');
    });

    test('retorna inválido para senha sem letras (apenas números)', () {
      final result = CredentialValidator.validatePassword('12345678');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Deve conter ao menos uma letra');
    });

    test('retorna inválido para senha sem números (apenas letras)', () {
      final result = CredentialValidator.validatePassword('abcdefgh');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Deve conter ao menos um número');
    });

    test('retorna inválido para senha com 7 caracteres mesmo com letra e número', () {
      final result = CredentialValidator.validatePassword('abc1234');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Mínimo 8 caracteres');
    });

    test('retorna válido para senha com 8 chars, letra e número', () {
      final result = CredentialValidator.validatePassword('abcdef12');
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });

    test('retorna válido para senha com caracteres especiais, letra e número', () {
      final result = CredentialValidator.validatePassword('P@ssw0rd!');
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });

    test('retorna válido para senha longa', () {
      final result =
          CredentialValidator.validatePassword('umaSenhaForte123ComMuitosChars');
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });

    test('retorna válido para senha com exatamente 8 caracteres', () {
      final result = CredentialValidator.validatePassword('Abcdefg1');
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });
  });

  group('ValidationResult', () {
    test('valid() tem isValid true e errorMessage null', () {
      const result = ValidationResult.valid();
      expect(result.isValid, isTrue);
      expect(result.errorMessage, isNull);
    });

    test('invalid() tem isValid false e errorMessage definida', () {
      const result = ValidationResult.invalid('Erro de teste');
      expect(result.isValid, isFalse);
      expect(result.errorMessage, 'Erro de teste');
    });
  });
}
