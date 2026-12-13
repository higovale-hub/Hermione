import 'dart:async';
import 'dart:io' show Platform;

import 'package:dio/dio.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:permission_handler/permission_handler.dart';
import 'package:Hermione_app/models/notification_preferences.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Exception thrown by NotificationService for notification-related errors.
class NotificationException implements Exception {
  final String message;
  final int? statusCode;

  NotificationException(this.message, {this.statusCode});

  @override
  String toString() =>
      'NotificationException: $message (statusCode: $statusCode)';
}

/// Service responsible for push notification management.
///
/// Handles:
/// - Requesting notification permission from the OS
/// - Registering push tokens with the backend
/// - Setting up notification handlers that route by category
///
/// Validates: Requirements 7.1, 7.3, 7.5
class NotificationService {
  final Dio _dio;
  final PermissionHandler _permissionHandler;

  NotificationService({
    Dio? dio,
    PermissionHandler? permissionHandler,
  })  : _dio = dio ??
            Dio(BaseOptions(
              baseUrl: ApiConfig.baseUrl,
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 15),
              sendTimeout: const Duration(seconds: 15),
            )),
        _permissionHandler = permissionHandler ?? DefaultPermissionHandler();

  /// Requests notification permission from the operating system.
  ///
  /// Returns `true` if permission was granted, `false` otherwise.
  /// On platforms where permission is always granted (e.g., Android < 13),
  /// returns `true` immediately.
  ///
  /// Validates: Requirement 7.3
  Future<bool> requestPermission() async {
    return await _permissionHandler.requestNotificationPermission();
  }

  /// Registers the device push token with the backend.
  ///
  /// Sends a POST request to /api/v1/notifications/register with:
  /// - `token`: The push notification token from FCM/APNs
  /// - `platform`: "android" or "ios" based on current platform
  ///
  /// Throws [NotificationException] if registration fails.
  ///
  /// Validates: Requirement 7.5
  Future<void> registerPushToken(String token) async {
    if (token.isEmpty) {
      throw NotificationException('Token de push não pode ser vazio.');
    }

    final platform = _getCurrentPlatform();

    try {
      await _dio.post(
        ApiConfig.notificationRegisterPath,
        data: {
          'token': token,
          'platform': platform,
        },
      );
    } on DioException catch (e) {
      throw _handleDioError(e);
    } catch (e) {
      if (e is NotificationException) rethrow;
      throw NotificationException(
        'Erro ao registrar token de notificação. Tente novamente.',
      );
    }
  }

  /// Configures handlers for incoming push notifications.
  ///
  /// Parses the notification payload to determine its [NotificationCategory]
  /// and invokes [onNotificationTap] with the category and raw payload string
  /// when the user taps a notification.
  ///
  /// Category routing:
  /// - `sensor_alert` / `sensorAlert` → [NotificationCategory.sensorAlert]
  /// - `routine_complete` / `routineComplete` → [NotificationCategory.routineComplete]
  /// - `hermione_message` / `hermioneMessage` → [NotificationCategory.hermioneMessage]
  ///
  /// Validates: Requirement 7.1
  void setupNotificationHandlers({
    required Function(NotificationCategory, String) onNotificationTap,
  }) {
    _onNotificationTap = onNotificationTap;
  }

  /// Internal reference to the notification tap callback.
  Function(NotificationCategory, String)? _onNotificationTap;
  StreamSubscription<String>? _tokenRefreshSubscription;
  StreamSubscription<RemoteMessage>? _openedAppSubscription;

  /// Initializes Firebase Cloud Messaging end-to-end:
  /// 1. Registers notification tap handler
  /// 2. Requests OS notification permission
  /// 3. Obtains and registers the FCM device token with the backend
  /// 4. Subscribes to token refreshes and notification tap events
  Future<bool> initializeFirebaseMessaging({
    required Function(NotificationCategory, String) onNotificationTap,
  }) async {
    setupNotificationHandlers(onNotificationTap: onNotificationTap);

    final granted = await requestPermission();
    if (!granted) {
      return false;
    }

    try {
      final messaging = FirebaseMessaging.instance;

      final fcmToken = await messaging.getToken();
      if (fcmToken != null && fcmToken.isNotEmpty) {
        await registerPushToken(fcmToken);
      }

      await _tokenRefreshSubscription?.cancel();
      _tokenRefreshSubscription = messaging.onTokenRefresh.listen((newToken) {
        if (newToken.isNotEmpty) {
          unawaited(registerPushToken(newToken).catchError((_) {}));
        }
      });

      await _openedAppSubscription?.cancel();
      _openedAppSubscription =
          FirebaseMessaging.onMessageOpenedApp.listen((RemoteMessage message) {
        handleNotificationTap(message.data);
      });

      final initialMessage = await messaging.getInitialMessage();
      if (initialMessage != null) {
        handleNotificationTap(initialMessage.data);
      }

      return true;
    } catch (_) {
      return false;
    }
  }

  /// Opens OS app settings so the user can enable notifications manually.
  Future<bool> openNotificationSettings() async {
    try {
      return await openAppSettings();
    } catch (_) {
      return false;
    }
  }

  /// Releases active FCM stream subscriptions.
  Future<void> dispose() async {
    await _tokenRefreshSubscription?.cancel();
    await _openedAppSubscription?.cancel();
    _tokenRefreshSubscription = null;
    _openedAppSubscription = null;
  }

  /// Handles an incoming notification payload by parsing its category
  /// and invoking the registered tap handler.
  ///
  /// Called externally when a notification is tapped (e.g., from a
  /// platform channel or messaging plugin callback).
  ///
  /// [payload] is the raw notification data as a Map. Expected fields:
  /// - `category`: one of "sensor_alert", "routine_complete", "hermione_message"
  /// - `data`: optional payload string passed to the handler
  void handleNotificationTap(Map<String, dynamic> payload) {
    if (_onNotificationTap == null) return;

    final category = _parseCategoryFromPayload(payload);
    if (category == null) return;

    final data = payload['data']?.toString() ?? '';
    _onNotificationTap!(category, data);
  }

  /// Parses a [NotificationCategory] from a notification payload map.
  ///
  /// Supports both snake_case and camelCase category values.
  /// Returns `null` if the category is unrecognized or missing.
  NotificationCategory? _parseCategoryFromPayload(
      Map<String, dynamic> payload) {
    final categoryStr = payload['category']?.toString();
    if (categoryStr == null) return null;

    switch (categoryStr) {
      case 'sensor_alert':
      case 'sensorAlert':
        return NotificationCategory.sensorAlert;
      case 'routine_complete':
      case 'routineComplete':
        return NotificationCategory.routineComplete;
      case 'hermione_message':
      case 'hermioneMessage':
        return NotificationCategory.hermioneMessage;
      default:
        return null;
    }
  }

  /// Returns the current platform string ("web", "android", or "ios").
  String _getCurrentPlatform() {
    if (kIsWeb) return 'web';
    if (Platform.isAndroid) return 'android';
    if (Platform.isIOS) return 'ios';
    return 'unknown';
  }

  /// Maps DioException to NotificationException with descriptive messages.
  NotificationException _handleDioError(DioException e) {
    final statusCode = e.response?.statusCode;

    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.receiveTimeout ||
        e.type == DioExceptionType.sendTimeout) {
      return NotificationException(
        'Tempo de conexão esgotado. Verifique sua internet e tente novamente.',
        statusCode: statusCode,
      );
    }

    if (e.type == DioExceptionType.connectionError) {
      return NotificationException(
        'Falha de conexão. Verifique sua internet e tente novamente.',
        statusCode: statusCode,
      );
    }

    switch (statusCode) {
      case 401:
        return NotificationException(
          'Não autorizado. Faça login novamente.',
          statusCode: 401,
        );
      case 422:
        return NotificationException(
          'Dados inválidos para registro de notificação.',
          statusCode: 422,
        );
      default:
        return NotificationException(
          'Erro ao registrar notificação. Tente novamente.',
          statusCode: statusCode,
        );
    }
  }
}

/// Abstract handler for notification permission requests.
///
/// Allows testing without depending on platform-specific plugins.
abstract class PermissionHandler {
  /// Requests notification permission from the OS.
  /// Returns `true` if granted, `false` otherwise.
  Future<bool> requestNotificationPermission();
}

/// Default permission handler backed by `permission_handler` (Android 13+)
/// and `firebase_messaging` (iOS).
///
/// Validates: Requirement 7.3
class DefaultPermissionHandler implements PermissionHandler {
  @override
  Future<bool> requestNotificationPermission() async {
    if (kIsWeb) return true;
    try {
      if (Platform.isIOS) {
        final settings = await FirebaseMessaging.instance.requestPermission(
          alert: true,
          badge: true,
          sound: true,
          provisional: false,
        );
        return settings.authorizationStatus == AuthorizationStatus.authorized ||
            settings.authorizationStatus == AuthorizationStatus.provisional;
      }

      if (Platform.isAndroid) {
        final status = await Permission.notification.request();
        return status.isGranted || status.isProvisional;
      }

      return true;
    } catch (_) {
      // Safe fallback when platform channels / Firebase are unavailable (e.g., desktop/tests)
      return false;
    }
  }
}
