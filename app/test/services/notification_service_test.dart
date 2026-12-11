import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/models/notification_preferences.dart';
import 'package:Hermione_app/services/notification_service.dart';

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

/// Fake permission handler that returns a controlled value.
class FakePermissionHandler implements PermissionHandler {
  final bool grantPermission;

  FakePermissionHandler({this.grantPermission = true});

  @override
  Future<bool> requestNotificationPermission() async {
    return grantPermission;
  }
}

void main() {
  late Dio dio;
  late NotificationService service;

  setUp(() {
    dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
  });

  group('NotificationService.requestPermission', () {
    test('returns true when permission is granted', () async {
      service = NotificationService(
        dio: dio,
        permissionHandler: FakePermissionHandler(grantPermission: true),
      );

      final result = await service.requestPermission();
      expect(result, isTrue);
    });

    test('returns false when permission is denied', () async {
      service = NotificationService(
        dio: dio,
        permissionHandler: FakePermissionHandler(grantPermission: false),
      );

      final result = await service.requestPermission();
      expect(result, isFalse);
    });
  });

  group('NotificationService.registerPushToken', () {
    setUp(() {
      service = NotificationService(
        dio: dio,
        permissionHandler: FakePermissionHandler(),
      );
    });

    test('sends POST with token and platform on success', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          expect(options.path, '/api/v1/notifications/register');
          expect(options.method, 'POST');
          expect(options.data['token'], 'fcm_token_abc123');
          expect(options.data['platform'], isNotNull);

          return ResponseBody.fromString(
            '{"status": "registered"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      // Should not throw
      await service.registerPushToken('fcm_token_abc123');
    });

    test('throws NotificationException on empty token', () {
      expect(
        () => service.registerPushToken(''),
        throwsA(isA<NotificationException>().having(
          (e) => e.message,
          'message',
          'Token de push não pode ser vazio.',
        )),
      );
    });

    test('throws NotificationException on 401 response', () async {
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

      expect(
        () => service.registerPushToken('some_token'),
        throwsA(isA<NotificationException>()
            .having((e) => e.statusCode, 'statusCode', 401)
            .having((e) => e.message, 'message',
                'Não autorizado. Faça login novamente.')),
      );
    });

    test('throws NotificationException on 422 response', () async {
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
        () => service.registerPushToken('invalid_token'),
        throwsA(isA<NotificationException>()
            .having((e) => e.statusCode, 'statusCode', 422)
            .having((e) => e.message, 'message',
                'Dados inválidos para registro de notificação.')),
      );
    });

    test('throws NotificationException on connection timeout', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw DioException(
            requestOptions: options,
            type: DioExceptionType.connectionTimeout,
          );
        },
      );

      expect(
        () => service.registerPushToken('some_token'),
        throwsA(isA<NotificationException>().having(
          (e) => e.message,
          'message',
          'Tempo de conexão esgotado. Verifique sua internet e tente novamente.',
        )),
      );
    });

    test('throws NotificationException on connection error', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw DioException(
            requestOptions: options,
            type: DioExceptionType.connectionError,
          );
        },
      );

      expect(
        () => service.registerPushToken('some_token'),
        throwsA(isA<NotificationException>().having(
          (e) => e.message,
          'message',
          'Falha de conexão. Verifique sua internet e tente novamente.',
        )),
      );
    });
  });

  group('NotificationService.setupNotificationHandlers', () {
    setUp(() {
      service = NotificationService(
        dio: dio,
        permissionHandler: FakePermissionHandler(),
      );
    });

    test('routes sensor_alert to NotificationCategory.sensorAlert', () {
      NotificationCategory? receivedCategory;
      String? receivedPayload;

      service.setupNotificationHandlers(
        onNotificationTap: (category, payload) {
          receivedCategory = category;
          receivedPayload = payload;
        },
      );

      service.handleNotificationTap({
        'category': 'sensor_alert',
        'data': '{"device_id": "esp32-001"}',
      });

      expect(receivedCategory, NotificationCategory.sensorAlert);
      expect(receivedPayload, '{"device_id": "esp32-001"}');
    });

    test('routes routine_complete to NotificationCategory.routineComplete', () {
      NotificationCategory? receivedCategory;
      String? receivedPayload;

      service.setupNotificationHandlers(
        onNotificationTap: (category, payload) {
          receivedCategory = category;
          receivedPayload = payload;
        },
      );

      service.handleNotificationTap({
        'category': 'routine_complete',
        'data': '{"routine_id": "r-123"}',
      });

      expect(receivedCategory, NotificationCategory.routineComplete);
      expect(receivedPayload, '{"routine_id": "r-123"}');
    });

    test('routes hermione_message to NotificationCategory.hermioneMessage', () {
      NotificationCategory? receivedCategory;
      String? receivedPayload;

      service.setupNotificationHandlers(
        onNotificationTap: (category, payload) {
          receivedCategory = category;
          receivedPayload = payload;
        },
      );

      service.handleNotificationTap({
        'category': 'hermione_message',
        'data': '{"conversation_id": "c-456"}',
      });

      expect(receivedCategory, NotificationCategory.hermioneMessage);
      expect(receivedPayload, '{"conversation_id": "c-456"}');
    });

    test('supports camelCase category values', () {
      NotificationCategory? receivedCategory;

      service.setupNotificationHandlers(
        onNotificationTap: (category, payload) {
          receivedCategory = category;
        },
      );

      service.handleNotificationTap({
        'category': 'sensorAlert',
        'data': '',
      });
      expect(receivedCategory, NotificationCategory.sensorAlert);

      service.handleNotificationTap({
        'category': 'routineComplete',
        'data': '',
      });
      expect(receivedCategory, NotificationCategory.routineComplete);

      service.handleNotificationTap({
        'category': 'hermioneMessage',
        'data': '',
      });
      expect(receivedCategory, NotificationCategory.hermioneMessage);
    });

    test('does not invoke handler for unknown category', () {
      bool handlerCalled = false;

      service.setupNotificationHandlers(
        onNotificationTap: (category, payload) {
          handlerCalled = true;
        },
      );

      service.handleNotificationTap({
        'category': 'unknown_category',
        'data': 'some data',
      });

      expect(handlerCalled, isFalse);
    });

    test('does not invoke handler when category is missing', () {
      bool handlerCalled = false;

      service.setupNotificationHandlers(
        onNotificationTap: (category, payload) {
          handlerCalled = true;
        },
      );

      service.handleNotificationTap({
        'data': 'some data',
      });

      expect(handlerCalled, isFalse);
    });

    test('uses empty string when data field is missing', () {
      String? receivedPayload;

      service.setupNotificationHandlers(
        onNotificationTap: (category, payload) {
          receivedPayload = payload;
        },
      );

      service.handleNotificationTap({
        'category': 'sensor_alert',
      });

      expect(receivedPayload, '');
    });

    test('does nothing when no handler is registered', () {
      // Should not throw even without setupNotificationHandlers called
      service.handleNotificationTap({
        'category': 'sensor_alert',
        'data': 'test',
      });
    });
  });

  group('NotificationException', () {
    test('contains message and statusCode', () {
      final exception = NotificationException('Test error', statusCode: 401);
      expect(exception.message, 'Test error');
      expect(exception.statusCode, 401);
    });

    test('statusCode is optional', () {
      final exception = NotificationException('Generic error');
      expect(exception.message, 'Generic error');
      expect(exception.statusCode, isNull);
    });

    test('toString includes message and statusCode', () {
      final exception = NotificationException('Test', statusCode: 500);
      expect(exception.toString(), contains('Test'));
      expect(exception.toString(), contains('500'));
    });
  });
}
