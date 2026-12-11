import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/notification_preferences.dart';
import 'package:Hermione_app/providers/notification_provider.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Mock Dio adapter for controlling API responses in tests.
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
  late NotificationNotifier notifier;

  setUp(() {
    dio = Dio(BaseOptions(baseUrl: ApiConfig.baseUrl));
    notifier = NotificationNotifier(token: 'fake-token', dio: dio);
  });

  group('NotificationNotifier - Initial State', () {
    test('initial state has default preferences, no navigation, no error', () {
      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.sensorAlert),
        true,
      );
      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.routineComplete),
        true,
      );
      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.hermioneMessage),
        true,
      );
      expect(notifier.state.pendingNavigation, isNull);
      expect(notifier.state.error, isNull);
      expect(notifier.state.isLoading, false);
    });
  });

  group('NotificationNotifier - handleNotificationTap', () {
    test('hermioneMessage sets pending navigation to chat route', () {
      notifier.handleNotificationTap(
        NotificationCategory.hermioneMessage,
        'msg-payload',
      );

      expect(notifier.state.pendingNavigation, NotificationRoutes.chat);
    });

    test('sensorAlert sets pending navigation to devices route', () {
      notifier.handleNotificationTap(
        NotificationCategory.sensorAlert,
        'sensor-payload',
      );

      expect(notifier.state.pendingNavigation, NotificationRoutes.devices);
    });

    test('routineComplete sets pending navigation to routines route', () {
      notifier.handleNotificationTap(
        NotificationCategory.routineComplete,
        'routine-payload',
      );

      expect(notifier.state.pendingNavigation, NotificationRoutes.routines);
    });

    test('clearPendingNavigation resets navigation state', () {
      notifier.handleNotificationTap(
        NotificationCategory.hermioneMessage,
        '',
      );
      expect(notifier.state.pendingNavigation, isNotNull);

      notifier.clearPendingNavigation();
      expect(notifier.state.pendingNavigation, isNull);
    });

    test('subsequent taps overwrite pending navigation', () {
      notifier.handleNotificationTap(
        NotificationCategory.hermioneMessage,
        '',
      );
      expect(notifier.state.pendingNavigation, NotificationRoutes.chat);

      notifier.handleNotificationTap(
        NotificationCategory.sensorAlert,
        '',
      );
      expect(notifier.state.pendingNavigation, NotificationRoutes.devices);
    });
  });

  group('NotificationNotifier - shouldShowNotification', () {
    test('returns true when category is enabled (default)', () {
      expect(
        notifier.shouldShowNotification(NotificationCategory.sensorAlert),
        true,
      );
      expect(
        notifier.shouldShowNotification(NotificationCategory.routineComplete),
        true,
      );
      expect(
        notifier.shouldShowNotification(NotificationCategory.hermioneMessage),
        true,
      );
    });

    test('returns false when category is disabled', () {
      final disabledPrefs = NotificationPreferences(enabled: {
        NotificationCategory.sensorAlert: false,
        NotificationCategory.routineComplete: true,
        NotificationCategory.hermioneMessage: true,
      });
      notifier.setPreferencesLocally(disabledPrefs);

      expect(
        notifier.shouldShowNotification(NotificationCategory.sensorAlert),
        false,
      );
      expect(
        notifier.shouldShowNotification(NotificationCategory.routineComplete),
        true,
      );
      expect(
        notifier.shouldShowNotification(NotificationCategory.hermioneMessage),
        true,
      );
    });

    test('returns false when all categories are disabled', () {
      final allDisabled = NotificationPreferences(enabled: {
        NotificationCategory.sensorAlert: false,
        NotificationCategory.routineComplete: false,
        NotificationCategory.hermioneMessage: false,
      });
      notifier.setPreferencesLocally(allDisabled);

      expect(
        notifier.shouldShowNotification(NotificationCategory.sensorAlert),
        false,
      );
      expect(
        notifier.shouldShowNotification(NotificationCategory.routineComplete),
        false,
      );
      expect(
        notifier.shouldShowNotification(NotificationCategory.hermioneMessage),
        false,
      );
    });
  });

  group('NotificationNotifier - updatePreferences', () {
    test('updates preferences on successful API call', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          expect(options.path, ApiConfig.notificationPreferencesPath);
          expect(options.method, 'PUT');
          return ResponseBody.fromString(
            '{"status": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      final newPrefs = NotificationPreferences(enabled: {
        NotificationCategory.sensorAlert: false,
        NotificationCategory.routineComplete: true,
        NotificationCategory.hermioneMessage: true,
      });

      await notifier.updatePreferences(newPrefs);

      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.sensorAlert),
        false,
      );
      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.routineComplete),
        true,
      );
      expect(notifier.state.isLoading, false);
      expect(notifier.state.error, isNull);
    });

    test('sets error on 401 unauthorized and does not update preferences',
        () async {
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

      final newPrefs = NotificationPreferences(enabled: {
        NotificationCategory.sensorAlert: true,
        NotificationCategory.routineComplete: true,
        NotificationCategory.hermioneMessage: false,
      });

      await notifier.updatePreferences(newPrefs);

      expect(notifier.state.error, contains('Não autorizado'));
      expect(notifier.state.isLoading, false);
      // Preferences should NOT have been updated
      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.hermioneMessage),
        true,
      );
    });

    test('sets error on 422 validation error', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Invalid data"}',
            422,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      final newPrefs = const NotificationPreferences();

      await notifier.updatePreferences(newPrefs);

      expect(notifier.state.error, contains('inválidos'));
      expect(notifier.state.isLoading, false);
    });

    test('sets error on connection timeout', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw DioException(
            requestOptions: options,
            type: DioExceptionType.connectionTimeout,
          );
        },
      );

      final newPrefs = const NotificationPreferences();

      await notifier.updatePreferences(newPrefs);

      expect(notifier.state.error, contains('Tempo de conexão esgotado'));
      expect(notifier.state.isLoading, false);
    });

    test('sets error on connection error', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw DioException(
            requestOptions: options,
            type: DioExceptionType.connectionError,
          );
        },
      );

      final newPrefs = const NotificationPreferences();

      await notifier.updatePreferences(newPrefs);

      expect(notifier.state.error, contains('Falha de conexão'));
      expect(notifier.state.isLoading, false);
    });

    test('sets generic error on unknown exception', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          throw Exception('Unexpected error');
        },
      );

      final newPrefs = const NotificationPreferences();

      await notifier.updatePreferences(newPrefs);

      expect(notifier.state.error, contains('Erro ao atualizar preferências'));
      expect(notifier.state.isLoading, false);
    });
  });

  group('NotificationNotifier - toggleCategory', () {
    test('toggleCategory disables an enabled category on success', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"status": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await notifier.toggleCategory(NotificationCategory.sensorAlert);

      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.sensorAlert),
        false,
      );
    });

    test('toggleCategory enables a disabled category on success', () async {
      // First disable
      final disabledPrefs = NotificationPreferences(enabled: {
        NotificationCategory.sensorAlert: false,
        NotificationCategory.routineComplete: true,
        NotificationCategory.hermioneMessage: true,
      });
      notifier.setPreferencesLocally(disabledPrefs);

      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"status": "ok"}',
            200,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await notifier.toggleCategory(NotificationCategory.sensorAlert);

      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.sensorAlert),
        true,
      );
    });
  });

  group('NotificationNotifier - setPreferencesLocally', () {
    test('sets preferences without API call', () {
      final prefs = NotificationPreferences(enabled: {
        NotificationCategory.sensorAlert: false,
        NotificationCategory.routineComplete: false,
        NotificationCategory.hermioneMessage: true,
      });

      notifier.setPreferencesLocally(prefs);

      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.sensorAlert),
        false,
      );
      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.routineComplete),
        false,
      );
      expect(
        notifier.state.preferences
            .isCategoryEnabled(NotificationCategory.hermioneMessage),
        true,
      );
    });
  });

  group('NotificationNotifier - clearError', () {
    test('clears error state', () async {
      dio.httpClientAdapter = MockDioAdapter(
        handler: (options) async {
          return ResponseBody.fromString(
            '{"detail": "Server Error"}',
            500,
            headers: {
              'content-type': ['application/json'],
            },
          );
        },
      );

      await notifier.updatePreferences(const NotificationPreferences());
      expect(notifier.state.error, isNotNull);

      notifier.clearError();
      expect(notifier.state.error, isNull);
    });
  });

  group('NotificationRoutes', () {
    test('chat route constant is /chat', () {
      expect(NotificationRoutes.chat, '/chat');
    });

    test('devices route constant is /devices', () {
      expect(NotificationRoutes.devices, '/devices');
    });

    test('routines route constant is /routines', () {
      expect(NotificationRoutes.routines, '/routines');
    });
  });
}
