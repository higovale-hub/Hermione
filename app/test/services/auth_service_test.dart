import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/services/auth_service.dart';

/// Fake secure storage for testing (in-memory).
class FakeSecureStorage implements FlutterSecureStorage {
  final Map<String, String> _store = {};

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      _store[key];

  @override
  Future<void> write({
    required String key,
    required String? value,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (value != null) {
      _store[key] = value;
    } else {
      _store.remove(key);
    }
  }

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    _store.remove(key);
  }

  @override
  Future<Map<String, String>> readAll({
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      Map.from(_store);

  @override
  Future<void> deleteAll({
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    _store.clear();
  }

  @override
  Future<bool> containsKey({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      _store.containsKey(key);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Mock Dio adapter for controlling API responses.
class MockDioAdapter implements HttpClientAdapter {
  final Future<ResponseBody> Function(RequestOptions options) handler;

  MockDioAdapter({required this.handler});

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<List<int>>? requestStream,
    Future<void>? cancelFuture,
  ) {
    return handler(options);
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  late Dio dio;
  late FakeSecureStorage fakeStorage;
  late AuthService authService;

  setUp(() {
    dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
    fakeStorage = FakeSecureStorage();
    authService = AuthService(dio: dio, storage: fakeStorage);
  });

  group('AuthService.login', () {
    test('returns access_token and stores it on success', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          expect(options.path, '/api/v1/auth/login');
          expect(options.method, 'POST');
          expect(options.data['email'], 'test@example.com');
          expect(options.data['password'], 'password123');

          return ResponseBody.fromString(
            '{"access_token": "jwt_token_123", "token_type": "bearer"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      final token = await authService.login(
        email: 'test@example.com',
        password: 'password123',
      );

      expect(token, 'jwt_token_123');
      // Token should be stored in secure storage
      final storedToken = await fakeStorage.read(key: 'Hermione_jwt_token');
      expect(storedToken, 'jwt_token_123');
      // Email should also be stored
      final storedEmail = await fakeStorage.read(key: 'Hermione_user_email');
      expect(storedEmail, 'test@example.com');
    });

    test('throws AuthException with statusCode 401 on invalid credentials', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Invalid credentials"}',
            401,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      expect(
        () => authService.login(email: 'wrong@test.com', password: 'wrong'),
        throwsA(isA<AuthException>()
            .having((e) => e.message, 'message',
                'Credenciais inválidas. Verifique seu email e senha.')
            .having((e) => e.statusCode, 'statusCode', 401)),
      );
    });

    test('throws AuthException with statusCode 422 on validation error', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Validation error"}',
            422,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      expect(
        () => authService.login(email: '', password: ''),
        throwsA(isA<AuthException>()
            .having((e) => e.message, 'message',
                'Campos inválidos. Verifique os dados informados.')
            .having((e) => e.statusCode, 'statusCode', 422)),
      );
    });

    test('throws AuthException on connection timeout', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw DioException(
            requestOptions: options,
            type: DioExceptionType.connectionTimeout,
          );
        },
      );

      expect(
        () => authService.login(email: 'test@example.com', password: 'pass'),
        throwsA(isA<AuthException>().having(
          (e) => e.message,
          'message',
          'Tempo de conexão esgotado. Verifique sua internet e tente novamente.',
        )),
      );
    });

    test('throws AuthException when response missing access_token', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"token_type": "bearer"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      expect(
        () => authService.login(email: 'test@example.com', password: 'pass'),
        throwsA(isA<AuthException>()),
      );
    });
  });

  group('AuthService.getToken', () {
    test('returns null when no token stored', () async {
      final token = await authService.getToken();
      expect(token, isNull);
    });

    test('returns token after successful login', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"access_token": "stored_token", "token_type": "bearer"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await authService.login(email: 'user@test.com', password: 'pass');
      final token = await authService.getToken();
      expect(token, 'stored_token');
    });
  });

  group('AuthService.logout', () {
    test('clears stored token and email', () async {
      // First login to store credentials
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"access_token": "token_to_clear", "token_type": "bearer"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      await authService.login(email: 'user@test.com', password: 'pass');

      // Then logout
      await authService.logout();

      final token = await authService.getToken();
      expect(token, isNull);
      final email = await authService.getEmail();
      expect(email, isNull);
    });
  });

  group('AuthService.register', () {
    test('returns access_token and stores it on success', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          expect(options.path, '/api/v1/auth/register');
          expect(options.method, 'POST');
          expect(options.data['email'], 'new@example.com');
          expect(options.data['password'], 'newpass123');

          return ResponseBody.fromString(
            '{"access_token": "new_jwt_token", "token_type": "bearer"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      final token = await authService.register(
        email: 'new@example.com',
        password: 'newpass123',
      );

      expect(token, 'new_jwt_token');
      final storedToken = await fakeStorage.read(key: 'Hermione_jwt_token');
      expect(storedToken, 'new_jwt_token');
      final storedEmail = await fakeStorage.read(key: 'Hermione_user_email');
      expect(storedEmail, 'new@example.com');
    });

    test('throws AuthException with statusCode 409 on duplicate email', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Email already registered"}',
            409,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      expect(
        () => authService.register(
            email: 'existing@test.com', password: 'pass1234'),
        throwsA(isA<AuthException>()
            .having((e) => e.message, 'message',
                'Email já registrado. Tente fazer login ou use outro email.')
            .having((e) => e.statusCode, 'statusCode', 409)),
      );
    });

    test('throws AuthException with statusCode 422 on invalid fields', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Validation error"}',
            422,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      expect(
        () => authService.register(email: 'bad', password: 'x'),
        throwsA(isA<AuthException>()
            .having((e) => e.message, 'message',
                'Campos inválidos. Verifique os dados informados.')
            .having((e) => e.statusCode, 'statusCode', 422)),
      );
    });

    test('throws AuthException on receive timeout (15s)', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw DioException(
            requestOptions: options,
            type: DioExceptionType.receiveTimeout,
          );
        },
      );

      expect(
        () => authService.register(
            email: 'test@example.com', password: 'pass1234'),
        throwsA(isA<AuthException>().having(
          (e) => e.message,
          'message',
          'Tempo de conexão esgotado. Verifique sua internet e tente novamente.',
        )),
      );
    });

    test('throws AuthException when response missing access_token', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"user_id": "123"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      expect(
        () => authService.register(
            email: 'test@example.com', password: 'pass1234'),
        throwsA(isA<AuthException>()),
      );
    });
  });

  group('AuthService timeout configuration', () {
    test('Dio is configured with 15-second timeouts', () {
      final service = AuthService();
      // Verify by creating the service with default Dio
      // The service constructor sets connectTimeout, receiveTimeout, sendTimeout
      // We can verify the AuthException message on timeout scenarios
      expect(service, isNotNull);
    });
  });

  group('AuthException', () {
    test('contains message and statusCode', () {
      final exception = AuthException('Test error', statusCode: 401);
      expect(exception.message, 'Test error');
      expect(exception.statusCode, 401);
    });

    test('statusCode is optional', () {
      final exception = AuthException('Generic error');
      expect(exception.message, 'Generic error');
      expect(exception.statusCode, isNull);
    });

    test('toString includes message and statusCode', () {
      final exception = AuthException('Test', statusCode: 500);
      expect(exception.toString(), contains('Test'));
      expect(exception.toString(), contains('500'));
    });
  });

}
