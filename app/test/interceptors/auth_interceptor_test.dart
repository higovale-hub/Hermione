import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/interceptors/auth_interceptor.dart';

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

  /// Helper to set a value directly for test setup.
  void setToken(String key, String value) {
    _store[key] = value;
  }

  /// Helper to check if a key exists.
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

void main() {
  late FakeSecureStorage fakeStorage;
  late Dio dio;
  late bool onUnauthorizedCalled;

  setUp(() {
    fakeStorage = FakeSecureStorage();
    onUnauthorizedCalled = false;

    dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
    dio.interceptors.add(AuthInterceptor(
      storage: fakeStorage,
      onUnauthorized: () async {
        onUnauthorizedCalled = true;
      },
    ));
  });

  group('AuthInterceptor.onRequest - adds Authorization header', () {
    test('adds Bearer token header when token exists in storage', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'test_jwt_token_123');

      String? capturedAuthHeader;
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          capturedAuthHeader = options.headers['Authorization'];
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await dio.get('/api/v1/devices/');
      expect(capturedAuthHeader, 'Bearer test_jwt_token_123');
    });

    test('does not add Authorization header when no token in storage', () async {
      String? capturedAuthHeader;
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          capturedAuthHeader = options.headers['Authorization'];
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await dio.get('/api/v1/auth/login');
      expect(capturedAuthHeader, isNull);
    });

    test('does not add Authorization header when token is empty string', () async {
      fakeStorage.setToken('Hermione_jwt_token', '');

      String? capturedAuthHeader;
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          capturedAuthHeader = options.headers['Authorization'];
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await dio.get('/api/v1/devices/');
      expect(capturedAuthHeader, isNull);
    });
  });

  group('AuthInterceptor.onError - handles 401 responses', () {
    test('removes JWT from storage on 401 response', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'expired_token');

      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Token expired"}',
            401,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      try {
        await dio.get('/api/v1/devices/');
      } on DioException catch (e) {
        expect(e.response?.statusCode, 401);
      }

      // Token should be removed from storage
      expect(fakeStorage.hasKey('Hermione_jwt_token'), isFalse);
    });

    test('invokes onUnauthorized callback on 401 response', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'expired_token');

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

      try {
        await dio.get('/api/v1/conversation/message');
      } on DioException catch (_) {
        // Expected
      }

      expect(onUnauthorizedCalled, isTrue);
    });

    test('does not invoke onUnauthorized for non-401 errors', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'valid_token');

      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Server error"}',
            500,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      try {
        await dio.get('/api/v1/devices/');
      } on DioException catch (e) {
        expect(e.response?.statusCode, 500);
      }

      expect(onUnauthorizedCalled, isFalse);
      // Token should remain in storage
      expect(fakeStorage.hasKey('Hermione_jwt_token'), isTrue);
    });

    test('does not invoke onUnauthorized for 403 Forbidden', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'valid_token');

      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Forbidden"}',
            403,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      try {
        await dio.get('/api/v1/devices/');
      } on DioException catch (e) {
        expect(e.response?.statusCode, 403);
      }

      expect(onUnauthorizedCalled, isFalse);
      expect(fakeStorage.hasKey('Hermione_jwt_token'), isTrue);
    });

    test('rejects the error after handling 401 (prevents further processing)', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'expired_token');

      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Token expired"}',
            401,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      expect(
        () => dio.get('/api/v1/devices/'),
        throwsA(isA<DioException>().having(
          (e) => e.response?.statusCode,
          'statusCode',
          401,
        )),
      );
    });
  });

  group('AuthInterceptor integration', () {
    test('full flow: adds token to request, handles 401, clears state', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'my_jwt_token');

      String? capturedAuthHeader;
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          capturedAuthHeader = options.headers['Authorization'];
          // First request succeeds with token attached
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      // First request should have the token
      await dio.get('/api/v1/devices/');
      expect(capturedAuthHeader, 'Bearer my_jwt_token');

      // Now simulate 401
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Token revoked"}',
            401,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      try {
        await dio.get('/api/v1/devices/');
      } on DioException catch (_) {
        // Expected
      }

      // Token removed, callback called
      expect(fakeStorage.hasKey('Hermione_jwt_token'), isFalse);
      expect(onUnauthorizedCalled, isTrue);
    });

    test('rotates refresh_token and retries original request transparently on 401', () async {
      fakeStorage.setToken('Hermione_jwt_token', 'expired_access_token');
      fakeStorage.setToken('Hermione_refresh_token', 'valid_refresh_token');

      final refreshDio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
      refreshDio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          if (options.path == '/api/v1/auth/refresh') {
            return ResponseBody.fromString(
              '{"access_token": "fresh_access_token", "refresh_token": "fresh_refresh_token", "token_type": "bearer"}',
              200,
              headers: {
                'content-type': ['application/json'],
              },
            );
          }
          expect(options.headers['Authorization'], 'Bearer fresh_access_token');
          return ResponseBody.fromString(
            '{"ok": true}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      final authedDio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
      var unauthorizedFired = false;
      authedDio.interceptors.add(AuthInterceptor(
        storage: fakeStorage,
        refreshDio: refreshDio,
        onUnauthorized: () async {
          unauthorizedFired = true;
        },
      ));
      authedDio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Token expired"}',
            401,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      final response = await authedDio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      expect(unauthorizedFired, isFalse);
      expect(await fakeStorage.read(key: 'Hermione_jwt_token'), 'fresh_access_token');
      expect(await fakeStorage.read(key: 'Hermione_refresh_token'), 'fresh_refresh_token');
    });
  });
}
