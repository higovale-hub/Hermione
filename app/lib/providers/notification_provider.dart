import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:Hermione_app/models/notification_preferences.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Navigation route constants for notification tap handling.
class NotificationRoutes {
  static const String chat = '/chat';
  static const String devices = '/devices';
  static const String routines = '/routines';
}

/// State managed by the NotificationNotifier.
///
/// Contains user notification preferences, pending navigation target
/// after a notification tap, and any error information.
class NotificationState {
  final NotificationPreferences preferences;
  final String? pendingNavigation;
  final String? error;
  final bool isLoading;

  const NotificationState({
    this.preferences = const NotificationPreferences(),
    this.pendingNavigation,
    this.error,
    this.isLoading = false,
  });

  NotificationState copyWith({
    NotificationPreferences? preferences,
    String? pendingNavigation,
    String? error,
    bool? isLoading,
    bool clearPendingNavigation = false,
    bool clearError = false,
  }) {
    return NotificationState(
      preferences: preferences ?? this.preferences,
      pendingNavigation: clearPendingNavigation
          ? null
          : (pendingNavigation ?? this.pendingNavigation),
      error: clearError ? null : (error ?? this.error),
      isLoading: isLoading ?? this.isLoading,
    );
  }
}

/// Riverpod provider for notification state management.
///
/// Watches auth state to access the JWT token for API calls.
final notificationProvider =
    StateNotifierProvider<NotificationNotifier, NotificationState>((ref) {
  final authState = ref.watch(authProvider);
  return NotificationNotifier(token: authState.token);
});

/// Manages notification preferences, tap handling with navigation,
/// and preference updates via the backend API.
///
/// Validates: Requirements 7.2, 7.4, 7.6
class NotificationNotifier extends StateNotifier<NotificationState> {
  final Dio _dio;

  NotificationNotifier({
    String? token,
    Dio? dio,
  })  : _dio = dio ??
            Dio(BaseOptions(
              baseUrl: ApiConfig.baseUrl,
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 15),
              sendTimeout: const Duration(seconds: 15),
              headers: token != null
                  ? {'Authorization': 'Bearer $token'}
                  : null,
            )),
        super(const NotificationState());

  /// Handles a notification tap by mapping the category to its
  /// corresponding navigation route.
  ///
  /// Category → Route mapping:
  /// - [NotificationCategory.hermioneMessage] → ChatScreen (/chat)
  /// - [NotificationCategory.sensorAlert] → DevicesScreen (/devices)
  /// - [NotificationCategory.routineComplete] → RoutinesScreen (/routines)
  ///
  /// Sets [NotificationState.pendingNavigation] so the UI layer can
  /// observe the change and perform the actual navigation.
  ///
  /// Validates: Requirement 7.2
  void handleNotificationTap(NotificationCategory category, String payload) {
    final route = _routeForCategory(category);
    state = state.copyWith(pendingNavigation: route);
  }

  /// Clears the pending navigation after the UI has consumed it.
  ///
  /// Should be called by the UI after performing navigation to avoid
  /// navigating again on rebuild.
  void clearPendingNavigation() {
    state = state.copyWith(clearPendingNavigation: true);
  }

  /// Determines whether a notification should be shown based on
  /// the user's category preferences.
  ///
  /// Returns `true` if the category is enabled in preferences,
  /// `false` if the user has disabled that category.
  ///
  /// Validates: Requirement 7.6
  bool shouldShowNotification(NotificationCategory category) {
    return state.preferences.isCategoryEnabled(category);
  }

  /// Updates notification preferences on the backend via
  /// PUT /api/v1/notifications/preferences.
  ///
  /// On success, updates the local state with the new preferences.
  /// On failure, sets [NotificationState.error] with a descriptive message.
  ///
  /// Validates: Requirement 7.4
  Future<void> updatePreferences(NotificationPreferences newPreferences) async {
    state = state.copyWith(isLoading: true, clearError: true);

    try {
      await _dio.put(
        ApiConfig.notificationPreferencesPath,
        data: newPreferences.toJson(),
      );

      if (!mounted) return;
      state = state.copyWith(
        preferences: newPreferences,
        isLoading: false,
      );
    } on DioException catch (e) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: _mapDioError(e),
      );
    } catch (e) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: 'Erro ao atualizar preferências de notificação. Tente novamente.',
      );
    }
  }

  /// Toggles a specific notification category and persists the change.
  ///
  /// Convenience method that toggles the category in the current preferences
  /// and calls [updatePreferences] with the updated value.
  Future<void> toggleCategory(NotificationCategory category) async {
    final newPreferences = state.preferences.toggleCategory(category);
    await updatePreferences(newPreferences);
  }

  /// Sets preferences locally without an API call.
  ///
  /// Useful when loading preferences from a cached source or
  /// initializing from a backend response during login.
  void setPreferencesLocally(NotificationPreferences preferences) {
    state = state.copyWith(preferences: preferences);
  }

  /// Clears any current error state.
  void clearError() {
    state = state.copyWith(clearError: true);
  }

  /// Maps a [NotificationCategory] to its corresponding route path.
  String _routeForCategory(NotificationCategory category) {
    switch (category) {
      case NotificationCategory.hermioneMessage:
        return NotificationRoutes.chat;
      case NotificationCategory.sensorAlert:
        return NotificationRoutes.devices;
      case NotificationCategory.routineComplete:
        return NotificationRoutes.routines;
    }
  }

  /// Maps DioException types to user-friendly error messages.
  String _mapDioError(DioException e) {
    final statusCode = e.response?.statusCode;

    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.receiveTimeout ||
        e.type == DioExceptionType.sendTimeout) {
      return 'Tempo de conexão esgotado. Verifique sua internet e tente novamente.';
    }

    if (e.type == DioExceptionType.connectionError) {
      return 'Falha de conexão. Verifique sua internet e tente novamente.';
    }

    switch (statusCode) {
      case 401:
        return 'Não autorizado. Faça login novamente.';
      case 422:
        return 'Dados de preferências inválidos.';
      default:
        return 'Erro ao atualizar preferências. Tente novamente.';
    }
  }
}
