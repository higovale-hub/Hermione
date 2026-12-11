import 'dart:math';

import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/interceptors/auth_interceptor.dart';

import '../helpers/property_test_helper.dart';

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

  void setToken(String key, String value) {
    _store[key] = value;
  }

  bool hasKey(String key) => _store.containsKey(key);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Mock Dio adapter for controlling API responses in interceptor tests.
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

/// Generates a random JWT-like token string for testing.
String _generateRandomToken(Random random) {
  const chars =
      'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-';
  final length = random.nextInt(100) + 20; // 20-119 chars
  return String.fromCharCodes(
    Iterable.generate(length, (_) => chars.codeUnitAt(random.nextInt(chars.length))),
  );
}

/// Generates a random HTTP error status code that is NOT 401.
/// Returns codes in the 4xx/5xx range excluding 401.
int _generateNon401ErrorStatus(Random random) {
  // Pool of valid 4xx/5xx codes excluding 401
  final codes = <int>[
    400, 402, 403, 404, 405, 406, 407, 408, 409, 410,
    411, 412, 413, 414, 415, 416, 417, 418, 422, 423,
    424, 425, 426, 428, 429, 431, 451,
    500, 501, 502, 503, 504, 505, 507, 508, 511,
  ];
  return codes[random.nextInt(codes.length)];
}

void main() {
  group('AuthInterceptor Property Tests', () {
    /// **Validates: Requirements 10.4**
    ///
    /// Property 21: 401 invalida sessão
    /// For any randomly generated JWT token stored in secure storage,
    /// when ANY request returns 401, the interceptor:
    /// 1. Removes the JWT from storage (key 'Hermione_jwt_token')
    /// 2. Calls the onUnauthorized callback (isAuthenticated = false)
    asyncPropertyTest(
      'Property 21: any 401 response removes JWT and calls onUnauthorized',
      body: (random, i) async {
        // Arrange: fresh instances each iteration
        final fakeStorage = FakeSecureStorage();
        var onUnauthorizedCalled = false;

        final dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
        dio.interceptors.add(AuthInterceptor(
          storage: fakeStorage,
          onUnauthorized: () async {
            onUnauthorizedCalled = true;
          },
        ));

        // Generate a random JWT token
        final token = _generateRandomToken(random);
        fakeStorage.setToken('Hermione_jwt_token', token);

        // Mock adapter returns 401 for any request
        dio.httpClientAdapter = MockDioAdapter(
          handler: (options) async {
            return ResponseBody.fromString(
              '{"detail": "Unauthorized"}',
              401,
              headers: {
                'content-type': ['application/json'],
              },
            );
          },
        );

        // Act: make a request that will get 401
        try {
          await dio.get('/api/v1/resource/$i');
        } on DioException catch (e) {
          expect(e.response?.statusCode, 401);
        }

        // Assert: JWT removed from storage
        expect(
          fakeStorage.hasKey('Hermione_jwt_token'),
          isFalse,
          reason: 'Token "$token" should be removed from storage after 401 '
              '(iteration $i)',
        );

        // Assert: onUnauthorized callback was invoked
        expect(
          onUnauthorizedCalled,
          isTrue,
          reason: 'onUnauthorized should be called after 401 (iteration $i)',
        );
      },
    );

    /// **Validates: Requirements 10.4** (negative case)
    ///
    /// For any non-401 error (random 4xx/5xx except 401), the token
    /// should NOT be removed and onUnauthorized should NOT be called.
    asyncPropertyTest(
      'Property 21 (negative): non-401 errors preserve JWT and do not call onUnauthorized',
      body: (random, i) async {
        // Arrange: fresh instances each iteration
        final fakeStorage = FakeSecureStorage();
        var onUnauthorizedCalled = false;

        final dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
        dio.interceptors.add(AuthInterceptor(
          storage: fakeStorage,
          onUnauthorized: () async {
            onUnauthorizedCalled = true;
          },
        ));

        // Generate a random JWT token
        final token = _generateRandomToken(random);
        fakeStorage.setToken('Hermione_jwt_token', token);

        // Generate a non-401 error status code
        final statusCode = _generateNon401ErrorStatus(random);

        // Mock adapter returns the non-401 error
        dio.httpClientAdapter = MockDioAdapter(
          handler: (options) async {
            return ResponseBody.fromString(
              '{"detail": "Error $statusCode"}',
              statusCode,
              headers: {
                'content-type': ['application/json'],
              },
            );
          },
        );

        // Act: make a request that will get a non-401 error
        try {
          await dio.get('/api/v1/resource/$i');
        } on DioException catch (e) {
          expect(e.response?.statusCode, statusCode);
        }

        // Assert: JWT should still be in storage
        expect(
          fakeStorage.hasKey('Hermione_jwt_token'),
          isTrue,
          reason: 'Token should remain in storage for status $statusCode '
              '(iteration $i)',
        );

        // Assert: onUnauthorized should NOT have been called
        expect(
          onUnauthorizedCalled,
          isFalse,
          reason: 'onUnauthorized should not be called for status $statusCode '
              '(iteration $i)',
        );
      },
    );
  });
}
