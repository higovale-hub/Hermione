import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:dio/dio.dart';

import 'package:Hermione_app/interceptors/auth_interceptor.dart';
import 'package:Hermione_app/interceptors/retry_interceptor.dart';
import 'package:Hermione_app/models/auth_state.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/providers/notification_provider.dart';
import 'package:Hermione_app/services/api_config.dart';
import 'package:Hermione_app/services/notification_service.dart';
import 'package:Hermione_app/screens/login_screen.dart';
import 'package:Hermione_app/screens/home_screen.dart';

/// Global Dio instance configured with AuthInterceptor and RetryInterceptor.
///
/// - AuthInterceptor: adds Bearer token to all requests, handles 401 globally.
/// - RetryInterceptor: retries transient errors (timeouts, 5xx) up to 3 times.
///
/// Validates: Requirements 10.1, 10.3, 10.5
final dioProvider = Provider<Dio>((ref) {
  final baseOptions = BaseOptions(
    baseUrl: ApiConfig.baseUrl,
    connectTimeout: const Duration(seconds: 15),
    receiveTimeout: const Duration(seconds: 15),
    sendTimeout: const Duration(seconds: 15),
    headers: {'Content-Type': 'application/json'},
  );
  final dio = Dio(baseOptions);
  final refreshDio = Dio(baseOptions);

  final storage = const FlutterSecureStorage();

  // AuthInterceptor: injects JWT (storage or in-memory fallback), rotates
  // refresh_token on 401, clears state on failure.
  dio.interceptors.add(AuthInterceptor(
    storage: storage,
    refreshDio: refreshDio,
    tokenFallback: () =>
        ref.read(authProvider).token ??
        ref.read(authServiceProvider).memoryAccessToken,
    refreshTokenFallback: () =>
        ref.read(authServiceProvider).memoryRefreshToken,
    shouldPersistTokens: () => ref.read(authProvider).rememberMe,
    onTokenRefreshed: (newAccess, newRefresh) {
      ref.read(authServiceProvider).updateMemoryTokens(
            accessToken: newAccess,
            refreshToken: newRefresh,
          );
      ref.read(authProvider.notifier).updateToken(newAccess);
    },
    onUnauthorized: () async {
      ref.read(authProvider.notifier).handleUnauthorized();
    },
  ));

  // RetryInterceptor: retries timeouts and 5xx errors with backoff.
  dio.interceptors.add(RetryInterceptor(dio: dio));

  return dio;
});

/// Provider for NotificationService (push token registration, permission).
final notificationServiceProvider = Provider<NotificationService>((ref) {
  final dio = ref.watch(dioProvider);
  return NotificationService(dio: dio);
});

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  try {
    await Firebase.initializeApp();
  } catch (_) {
    // Allow running in dev environments before google-services.json / GoogleService-Info.plist is added.
  }
  runApp(const ProviderScope(child: HermioneApp()));
}

class HermioneApp extends StatelessWidget {
  const HermioneApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Hermione',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorScheme: ColorScheme.dark(
          primary: Colors.teal,
          secondary: Colors.tealAccent,
          tertiary: Colors.tealAccent,
          surface: const Color(0xFF1E1E2E),
          onPrimary: Colors.white,
          onSurface: Colors.grey.shade200,
          surfaceContainerHighest: const Color(0xFF2A2A3E),
        ),
        scaffoldBackgroundColor: const Color(0xFF121220),
        appBarTheme: const AppBarTheme(
          backgroundColor: Color(0xFF1E1E2E),
          elevation: 0,
          centerTitle: true,
        ),
        navigationBarTheme: NavigationBarThemeData(
          backgroundColor: const Color(0xFF1E1E2E),
          indicatorColor: Colors.teal.withOpacity(0.3),
          iconTheme: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return const IconThemeData(color: Colors.tealAccent);
            }
            return IconThemeData(color: Colors.grey.shade400);
          }),
          labelTextStyle: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return const TextStyle(
                color: Colors.tealAccent,
                fontSize: 12,
                fontWeight: FontWeight.w600,
              );
            }
            return TextStyle(
              color: Colors.grey.shade400,
              fontSize: 12,
            );
          }),
          elevation: 0,
          surfaceTintColor: Colors.transparent,
        ),
        cardTheme: CardThemeData(
          color: const Color(0xFF1E1E2E),
          elevation: 1,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
        ),
        inputDecorationTheme: InputDecorationTheme(
          filled: true,
          fillColor: const Color(0xFF2A2A3E),
          border: OutlineInputBorder(
            borderRadius: BorderRadius.circular(12),
            borderSide: BorderSide.none,
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(12),
            borderSide: const BorderSide(color: Colors.teal, width: 2),
          ),
        ),
        elevatedButtonTheme: ElevatedButtonThemeData(
          style: ElevatedButton.styleFrom(
            backgroundColor: Colors.teal,
            foregroundColor: Colors.white,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
            ),
            padding: const EdgeInsets.symmetric(vertical: 16),
          ),
        ),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            backgroundColor: Colors.teal,
            foregroundColor: Colors.white,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
            ),
          ),
        ),
        switchTheme: SwitchThemeData(
          thumbColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return Colors.tealAccent;
            }
            return Colors.grey;
          }),
          trackColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return Colors.teal.withOpacity(0.4);
            }
            return Colors.grey.withOpacity(0.3);
          }),
        ),
        progressIndicatorTheme: const ProgressIndicatorThemeData(
          color: Colors.tealAccent,
        ),
        pageTransitionsTheme: const PageTransitionsTheme(
          builders: {
            TargetPlatform.android: FadeUpwardsPageTransitionsBuilder(),
          },
        ),
      ),
      home: const _AuthGate(),
    );
  }
}

/// Routes to LoginScreen or HomeScreen based on auth state.
///
/// On successful authentication:
/// - Establishes WebSocket connection for real-time chat (Req 2.6)
/// - Requests notification permission and registers push token (Req 7.3, 7.5)
///
/// On logout/token expiration:
/// - Disconnects WebSocket
///
/// Validates: Requirements 1.4, 2.6, 7.3, 7.5, 11.5
class _AuthGate extends ConsumerStatefulWidget {
  const _AuthGate();

  @override
  ConsumerState<_AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends ConsumerState<_AuthGate> {
  bool _servicesInitialized = false;

  @override
  void initState() {
    super.initState();
  }

  /// Called when user becomes authenticated.
  /// Connects WebSocket and registers push notification token.
  Future<void> _initializePostLoginServices(String token) async {
    if (_servicesInitialized) return;
    _servicesInitialized = true;

    // 1. Connect WebSocket for real-time communication (Req 2.6)
    final chatNotifier = ref.read(chatProvider.notifier);
    await chatNotifier.connectWebSocket(token);

    // 2. Request notification permission and register push token (Req 7.3, 7.5)
    _registerPushNotifications(token);
  }

  /// Requests notification permission; if granted, initializes FCM and registers push token.
  Future<void> _registerPushNotifications(String token) async {
    try {
      final notifService = ref.read(notificationServiceProvider);
      await notifService.initializeFirebaseMessaging(
        onNotificationTap: (category, payload) {
          ref
              .read(notificationProvider.notifier)
              .handleNotificationTap(category, payload);
        },
      );
    } catch (_) {
      // Notification registration is non-critical; don't block the user.
    }
  }

  /// Called when user logs out or token expires.
  Future<void> _teardownServices() async {
    if (!_servicesInitialized) return;
    _servicesInitialized = false;

    // Disconnect WebSocket
    final chatNotifier = ref.read(chatProvider.notifier);
    await chatNotifier.disconnectWebSocket();
  }

  @override
  Widget build(BuildContext context) {
    final authState = ref.watch(authProvider);

    // Listen for auth state transitions to trigger service setup/teardown
    ref.listen<AuthState>(authProvider, (previous, next) {
      if (next.isAuthenticated && next.token != null) {
        _initializePostLoginServices(next.token!);
      } else if (previous?.isAuthenticated == true && !next.isAuthenticated) {
        _teardownServices();
      }
    });

    // While verifying stored credentials/refreshing session, show splash
    // screen instead of flashing LoginScreen.
    if (authState.isCheckingAuth) {
      return const _AuthSplashScreen();
    }

    // Also handle initial state (app start with valid JWT — Req 1.4, 11.5)
    if (authState.isAuthenticated && authState.token != null) {
      // Schedule post-frame to avoid calling during build
      WidgetsBinding.instance.addPostFrameCallback((_) {
        _initializePostLoginServices(authState.token!);
      });
      return const HomeScreen();
    }

    return const LoginScreen();
  }
}

/// Splash screen shown briefly while checking/restoring a remembered session.
class _AuthSplashScreen extends StatelessWidget {
  const _AuthSplashScreen();

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      key: Key('auth_splash_screen'),
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              Icons.assistant,
              size: 72,
              color: Colors.teal,
            ),
            SizedBox(height: 16),
            Text(
              'Hermione',
              style: TextStyle(
                fontSize: 28,
                fontWeight: FontWeight.bold,
              ),
            ),
            SizedBox(height: 24),
            SizedBox(
              width: 24,
              height: 24,
              child: CircularProgressIndicator(strokeWidth: 2.5),
            ),
          ],
        ),
      ),
    );
  }
}
