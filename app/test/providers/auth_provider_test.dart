import 'dart:convert';
import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:dio/dio.dart';

import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/services/auth_service.dart';
import '../helpers/property_test_helper.dart';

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
  late FakeSecureStorage fakeStorage;
  late Dio dio;
  late AuthService authService;
  late AuthNotifier notifier;

  setUp(() {
    fakeStorage = FakeSecureStorage();
    dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
    authService = AuthService(dio: dio, storage: fakeStorage);
    notifier = AuthNotifier(
      authService: authService,
      secureStorage: fakeStorage,
    );
  });

  group('AuthNotifier', () {
    test('initial state is not authenticated', () {
      expect(notifier.state.isAuthenticated, false);
      expect(notifier.state.isLoading, false);
      expect(notifier.state.token, null);
    });

    test('checkAuth sets authenticated when token exists', () async {
      final futureExp =
          DateTime.now().add(const Duration(hours: 1)).millisecondsSinceEpoch ~/
              1000;
      final header = base64Url.encode(utf8.encode('{"alg":"HS256"}'));
      final payload =
          base64Url.encode(utf8.encode(jsonEncode({'exp': futureExp})));
      final validJwt = '$header.$payload.fake_signature';

      await fakeStorage.write(key: 'Hermione_jwt_token', value: validJwt);

      await notifier.checkAuth();

      expect(notifier.state.isAuthenticated, true);
      expect(notifier.state.token, validJwt);
    });

    test('checkAuth leaves state unauthenticated when no token', () async {
      await notifier.checkAuth();

      expect(notifier.state.isAuthenticated, false);
      expect(notifier.state.token, null);
    });

    test('login stores token and sets authenticated on success', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"access_token": "new_token_abc", "token_type": "bearer"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await notifier.login(email: 'user@test.com', password: 'Password123');

      expect(notifier.state.isAuthenticated, true);
      expect(notifier.state.token, 'new_token_abc');
      expect(notifier.state.isLoading, false);
      expect(notifier.state.email, 'user@test.com');

      // Token should be stored in notifier's storage
      final storedToken = await fakeStorage.read(key: 'Hermione_jwt_token');
      expect(storedToken, 'new_token_abc');
    });

    test('login sets error message on 401 failure', () async {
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

      await notifier.login(email: 'bad@test.com', password: 'WrongPass123');

      expect(notifier.state.isAuthenticated, false);
      expect(notifier.state.error, contains('Credenciais inválidas'));
      expect(notifier.state.isLoading, false);
    });

    test('login sets generic error on connection failure', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw DioException(
            requestOptions: options,
            type: DioExceptionType.connectionTimeout,
          );
        },
      );

      await notifier.login(email: 'user@test.com', password: 'Password123');

      expect(notifier.state.isAuthenticated, false);
      expect(notifier.state.error, contains('Tempo de conexão esgotado'));
      expect(notifier.state.isLoading, false);
    });

    test('logout clears token and resets state', () async {
      // First login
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
      await notifier.login(email: 'user@test.com', password: 'Password123');
      expect(notifier.state.isAuthenticated, true);

      // Then logout
      await notifier.logout();

      expect(notifier.state.isAuthenticated, false);
      expect(notifier.state.token, null);

      // Token should be removed from storage
      final storedToken = await fakeStorage.read(key: 'Hermione_jwt_token');
      expect(storedToken, null);
    });
  });

  // ==========================================================================
  // Property 2: Token inválido redireciona para login
  // **Validates: Requirements 1.5, 10.6**
  // ==========================================================================
  group('Property 2: Token inválido redireciona para login', () {
    /// Creates a fake JWT from a payload map (base64url encoded).
    String createFakeJwt(Map<String, dynamic> payload) {
      final header = base64Url.encode(utf8.encode('{"alg":"HS256"}'));
      final payloadEncoded = base64Url.encode(utf8.encode(jsonEncode(payload)));
      return '$header.$payloadEncoded.fake_signature';
    }

    /// Helper: creates AuthNotifier with a pre-stored token and waits for checkAuth.
    Future<AuthNotifier> createNotifierWithToken(
      FakeSecureStorage storage,
      String token,
    ) async {
      await storage.write(key: 'Hermione_jwt_token', value: token);
      final dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
      final authService = AuthService(dio: dio, storage: storage);
      final notifier = AuthNotifier(
        authService: authService,
        secureStorage: storage,
      );
      // Wait for the async checkAuth() triggered in the constructor to complete
      await Future.delayed(Duration.zero);
      await Future.delayed(Duration.zero);
      return notifier;
    }

    /// Property 2a: For any expired JWT (exp < now), checkAuth sets isAuthenticated = false
    /// and clears the token from secure storage.
    test('property: expired JWT → checkAuth sets isAuthenticated = false (100 iterations)',
        () async {
      final random = Random(kPropertyTestSeed);
      for (var i = 0; i < 100; i++) {
        final payload = generateJwtPayload(random, expired: true);
        final token = createFakeJwt(payload);
        final storage = FakeSecureStorage();
        final notifier = await createNotifierWithToken(storage, token);

        expect(notifier.state.isAuthenticated, isFalse,
            reason: 'Iteration $i: expired token should set isAuthenticated = false. '
                'Token exp: ${payload["exp"]}');

        // Verify token was cleared from storage
        final storedToken = await storage.read(key: 'Hermione_jwt_token');
        expect(storedToken, isNull,
            reason: 'Iteration $i: expired token should be cleared from storage');

        notifier.dispose();
      }
    });

    test('property: corrupted JWT → checkAuth sets isAuthenticated = false (100 iterations)',
        () async {
      final random = Random(kPropertyTestSeed);
      for (var i = 0; i < 100; i++) {
        final corruptedToken = generateCorruptedJwt(random);
        final storage = FakeSecureStorage();

        // Skip empty tokens since checkAuth handles null/empty differently (no storage write needed)
        if (corruptedToken.isEmpty) continue;

        final notifier = await createNotifierWithToken(storage, corruptedToken);

        expect(notifier.state.isAuthenticated, isFalse,
            reason: 'Iteration $i: corrupted token "$corruptedToken" should set isAuthenticated = false');

        // Verify token was cleared from storage
        final storedToken = await storage.read(key: 'Hermione_jwt_token');
        expect(storedToken, isNull,
            reason: 'Iteration $i: corrupted token should be cleared from storage');

        notifier.dispose();
      }
    });

    test('property: valid JWT (exp > now) → checkAuth sets isAuthenticated = true (100 iterations)',
        () async {
      final random = Random(kPropertyTestSeed);
      for (var i = 0; i < 100; i++) {
        final payload = generateJwtPayload(random, expired: false);
        final token = createFakeJwt(payload);
        final storage = FakeSecureStorage();
        final notifier = await createNotifierWithToken(storage, token);

        expect(notifier.state.isAuthenticated, isTrue,
            reason: 'Iteration $i: valid (non-expired) token should set isAuthenticated = true. '
                'Token exp: ${payload["exp"]}');

        // Token should remain in storage
        final storedToken = await storage.read(key: 'Hermione_jwt_token');
        expect(storedToken, equals(token),
            reason: 'Iteration $i: valid token should remain in storage');

        notifier.dispose();
      }
    });

    test('property: JWT without exp field → checkAuth sets isAuthenticated = false (100 iterations)',
        () async {
      final random = Random(kPropertyTestSeed);
      for (var i = 0; i < 100; i++) {
        // Generate a JWT payload but remove the exp field
        final payload = generateJwtPayload(random, expired: false);
        payload.remove('exp');
        final token = createFakeJwt(payload);
        final storage = FakeSecureStorage();
        final notifier = await createNotifierWithToken(storage, token);

        expect(notifier.state.isAuthenticated, isFalse,
            reason: 'Iteration $i: JWT without exp field should set isAuthenticated = false');

        // Verify token was cleared
        final storedToken = await storage.read(key: 'Hermione_jwt_token');
        expect(storedToken, isNull,
            reason: 'Iteration $i: JWT without exp should be cleared from storage');

        notifier.dispose();
      }
    });
  });
}
