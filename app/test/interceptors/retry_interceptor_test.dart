import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/interceptors/retry_interceptor.dart';

/// Mock Dio adapter that tracks request attempts and can return different
/// responses per attempt.
class MockDioAdapter implements HttpClientAdapter {
  final Future<ResponseBody> Function(RequestOptions options, int attempt)
      handler;
  int _attemptCount = 0;

  MockDioAdapter({required this.handler});

  int get attemptCount => _attemptCount;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<List<int>>? requestStream,
    Future<void>? cancelFuture,
  ) {
    _attemptCount++;
    return handler(options, _attemptCount);
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  late Dio dio;
  late MockDioAdapter mockAdapter;

  setUp(() {
    dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
    dio.interceptors.add(RetryInterceptor(dio: dio));
  });

  group('RetryInterceptor - retriable error detection', () {
    test('retries on connectionTimeout error', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          if (attempt <= 1) {
            throw DioException(
              type: DioExceptionType.connectionTimeout,
              requestOptions: options,
              message: 'Connection timeout',
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      // 1 original + 1 retry = 2 attempts
      expect(mockAdapter.attemptCount, 2);
    });

    test('retries on receiveTimeout error', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          if (attempt <= 1) {
            throw DioException(
              type: DioExceptionType.receiveTimeout,
              requestOptions: options,
              message: 'Receive timeout',
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      expect(mockAdapter.attemptCount, 2);
    });

    test('retries on sendTimeout error', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          if (attempt <= 1) {
            throw DioException(
              type: DioExceptionType.sendTimeout,
              requestOptions: options,
              message: 'Send timeout',
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      expect(mockAdapter.attemptCount, 2);
    });

    test('retries on 500 Internal Server Error', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          if (attempt <= 1) {
            return ResponseBody.fromString(
              '{"detail": "Internal Server Error"}',
              500,
              headers: {
                'content-type': ['application/json'],
              },
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      expect(mockAdapter.attemptCount, 2);
    });

    test('retries on 502 Bad Gateway', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          if (attempt <= 1) {
            return ResponseBody.fromString(
              '{"detail": "Bad Gateway"}',
              502,
              headers: {
                'content-type': ['application/json'],
              },
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      expect(mockAdapter.attemptCount, 2);
    });

    test('retries on 503 Service Unavailable', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          if (attempt <= 1) {
            return ResponseBody.fromString(
              '{"detail": "Service Unavailable"}',
              503,
              headers: {
                'content-type': ['application/json'],
              },
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      expect(mockAdapter.attemptCount, 2);
    });
  });

  group('RetryInterceptor - non-retriable errors', () {
    test('does not retry on 400 Bad Request', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          return ResponseBody.fromString(
            '{"detail": "Bad Request"}',
            400,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      try {
        await dio.get('/api/v1/devices/');
        fail('Should have thrown DioException');
      } on DioException catch (e) {
        expect(e.response?.statusCode, 400);
      }

      // Only 1 attempt — no retry
      expect(mockAdapter.attemptCount, 1);
    });

    test('does not retry on 401 Unauthorized', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          return ResponseBody.fromString(
            '{"detail": "Unauthorized"}',
            401,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      try {
        await dio.get('/api/v1/devices/');
        fail('Should have thrown DioException');
      } on DioException catch (e) {
        expect(e.response?.statusCode, 401);
      }

      expect(mockAdapter.attemptCount, 1);
    });

    test('does not retry on 404 Not Found', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          return ResponseBody.fromString(
            '{"detail": "Not Found"}',
            404,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      try {
        await dio.get('/api/v1/devices/');
        fail('Should have thrown DioException');
      } on DioException catch (e) {
        expect(e.response?.statusCode, 404);
      }

      expect(mockAdapter.attemptCount, 1);
    });

    test('does not retry on connectionError (non-timeout)', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          throw DioException(
            type: DioExceptionType.connectionError,
            requestOptions: options,
            message: 'Connection refused',
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      try {
        await dio.get('/api/v1/devices/');
        fail('Should have thrown DioException');
      } on DioException catch (e) {
        expect(e.type, DioExceptionType.connectionError);
      }

      expect(mockAdapter.attemptCount, 1);
    });
  });

  group('RetryInterceptor - max retries', () {
    test('stops retrying after 3 attempts and passes error through', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          return ResponseBody.fromString(
            '{"detail": "Server Error"}',
            500,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      try {
        await dio.get('/api/v1/devices/');
        fail('Should have thrown DioException');
      } on DioException catch (e) {
        expect(e.response?.statusCode, 500);
      }

      // 1 original + 3 retries = 4 total attempts
      expect(mockAdapter.attemptCount, 4);
    });

    test('succeeds on third retry (last allowed attempt)', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          if (attempt <= 3) {
            return ResponseBody.fromString(
              '{"detail": "Server Error"}',
              500,
              headers: {
                'content-type': ['application/json'],
              },
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      // 1 original + 3 retries = 4 total attempts
      expect(mockAdapter.attemptCount, 4);
    });
  });

  group('RetryInterceptor - retry count tracking', () {
    test('increments retryCount in request extras on each retry', () async {
      final retryCounts = <int>[];

      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          final retryCount = (options.extra['retryCount'] as int?) ?? 0;
          retryCounts.add(retryCount);

          if (attempt <= 2) {
            return ResponseBody.fromString(
              '{"detail": "Server Error"}',
              500,
              headers: {
                'content-type': ['application/json'],
              },
            );
          }
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      await dio.get('/api/v1/devices/');

      // First attempt: retryCount=0, second attempt: retryCount=1, third: retryCount=2
      expect(retryCounts, [0, 1, 2]);
    });
  });

  group('RetryInterceptor - successful requests', () {
    test('does not interfere with successful requests', () async {
      mockAdapter = MockDioAdapter(
        handler: (options, attempt) async {
          return ResponseBody.fromString(
            '{"data": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );
      dio.httpClientAdapter = mockAdapter;

      final response = await dio.get('/api/v1/devices/');
      expect(response.statusCode, 200);
      expect(mockAdapter.attemptCount, 1);
    });
  });

  group('RetryInterceptor - constants verification', () {
    test('maxRetries is 3', () {
      expect(RetryInterceptor.maxRetries, 3);
    });

    test('retryDelay is 2 seconds', () {
      expect(RetryInterceptor.retryDelay, const Duration(seconds: 2));
    });
  });
}
