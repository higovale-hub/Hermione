import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/validators/credential_validator.dart';

import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 1.1, 1.8**
///
/// Property 1: Validação de credenciais
/// Gerar 100+ emails e senhas aleatórios e verificar que validação aceita
/// se e somente se segue as regras definidas.
void main() {
  group('CredentialValidator - Property-Based Tests', () {
    group('Email validation properties', () {
      propertyTest(
        'property: valid emails are always accepted',
        iterations: 150,
        body: (random, i) {
          final email = generateValidEmail(random);
          final result = CredentialValidator.validateEmail(email);
          expect(
            result.isValid,
            isTrue,
            reason: 'Valid email "$email" was rejected at iteration $i',
          );
          expect(result.errorMessage, isNull);
        },
      );

      propertyTest(
        'property: invalid emails are always rejected',
        iterations: 150,
        body: (random, i) {
          final email = generateInvalidEmail(random);
          final result = CredentialValidator.validateEmail(email);
          expect(
            result.isValid,
            isFalse,
            reason: 'Invalid email "$email" was accepted at iteration $i',
          );
          expect(result.errorMessage, isNotNull);
        },
      );

      propertyTest(
        'property: email validation returns specific error messages',
        iterations: 100,
        body: (random, i) {
          final email = generateInvalidEmail(random);
          final result = CredentialValidator.validateEmail(email);
          // Error message must be one of the defined messages
          expect(
            result.errorMessage,
            isIn(['Email obrigatório', 'Email muito longo', 'Email inválido']),
            reason:
                'Unexpected error message "${result.errorMessage}" for email "$email" at iteration $i',
          );
        },
      );

      propertyTest(
        'property: emails longer than 254 chars are always rejected as too long',
        iterations: 100,
        body: (random, i) {
          // Generate email guaranteed to be > 254 chars (244 + 11 = 255+)
          final localLength = 244 + random.nextInt(50);
          final local = String.fromCharCodes(
            Iterable.generate(
              localLength,
              (_) => 'abcdefghijklmnopqrstuvwxyz'
                  .codeUnitAt(random.nextInt(26)),
            ),
          );
          final longEmail = '$local@domain.com';
          assert(longEmail.length > 254);

          final result = CredentialValidator.validateEmail(longEmail);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Email muito longo');
        },
      );

      propertyTest(
        'property: empty email always returns "Email obrigatório"',
        iterations: 100,
        body: (random, i) {
          final result = CredentialValidator.validateEmail('');
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Email obrigatório');
        },
      );
    });

    group('Password validation properties', () {
      propertyTest(
        'property: valid passwords are always accepted',
        iterations: 150,
        body: (random, i) {
          final password = generateValidPassword(random);
          final result = CredentialValidator.validatePassword(password);
          expect(
            result.isValid,
            isTrue,
            reason: 'Valid password "$password" was rejected at iteration $i',
          );
          expect(result.errorMessage, isNull);
        },
      );

      propertyTest(
        'property: invalid passwords are always rejected',
        iterations: 150,
        body: (random, i) {
          final password = generateInvalidPassword(random);
          final result = CredentialValidator.validatePassword(password);
          expect(
            result.isValid,
            isFalse,
            reason:
                'Invalid password "$password" was accepted at iteration $i',
          );
          expect(result.errorMessage, isNotNull);
        },
      );

      propertyTest(
        'property: password validation returns specific error messages',
        iterations: 100,
        body: (random, i) {
          final password = generateInvalidPassword(random);
          final result = CredentialValidator.validatePassword(password);
          expect(
            result.errorMessage,
            isIn([
              'Mínimo 8 caracteres',
              'Deve conter ao menos uma letra',
              'Deve conter ao menos um número',
            ]),
            reason:
                'Unexpected error message "${result.errorMessage}" for password "$password" at iteration $i',
          );
        },
      );

      propertyTest(
        'property: passwords shorter than 8 chars always fail with length error',
        iterations: 100,
        body: (random, i) {
          final length = random.nextInt(7) + 1; // 1-7 chars
          final chars = 'abcdefghijklmnopqrstuvwxyz0123456789';
          final password = String.fromCharCodes(
            Iterable.generate(
              length,
              (_) => chars.codeUnitAt(random.nextInt(chars.length)),
            ),
          );
          final result = CredentialValidator.validatePassword(password);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Mínimo 8 caracteres');
        },
      );

      propertyTest(
        'property: passwords with only digits (8+ chars) fail with letter error',
        iterations: 100,
        body: (random, i) {
          final length = random.nextInt(16) + 8; // 8-23 chars
          final password = String.fromCharCodes(
            Iterable.generate(
              length,
              (_) => '0123456789'.codeUnitAt(random.nextInt(10)),
            ),
          );
          final result = CredentialValidator.validatePassword(password);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Deve conter ao menos uma letra');
        },
      );

      propertyTest(
        'property: passwords with only letters (8+ chars) fail with digit error',
        iterations: 100,
        body: (random, i) {
          final length = random.nextInt(16) + 8; // 8-23 chars
          final letters = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ';
          final password = String.fromCharCodes(
            Iterable.generate(
              length,
              (_) => letters.codeUnitAt(random.nextInt(letters.length)),
            ),
          );
          final result = CredentialValidator.validatePassword(password);
          expect(result.isValid, isFalse);
          expect(result.errorMessage, 'Deve conter ao menos um número');
        },
      );
    });
  });
}
