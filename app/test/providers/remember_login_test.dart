import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/main.dart';
import 'package:Hermione_app/models/auth_state.dart';
import 'package:Hermione_app/providers/agent_state_provider.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/screens/home_screen.dart';
import 'package:Hermione_app/screens/login_screen.dart';
import 'package:Hermione_app/services/auth_service.dart';

class _InMemoryStorage implements FlutterSecureStorage {
  final Map<String, String> store = {};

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
      store[key];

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
      store[key] = value;
    } else {
      store.remove(key);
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
    store.remove(key);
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
      Map.from(store);

  @override
  Future<void> deleteAll({
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    store.clear();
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
      store.containsKey(key);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _StubAdapter implements HttpClientAdapter {
  final Future<ResponseBody> Function(RequestOptions options) handler;

  _StubAdapter(this.handler);

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<List<int>>? requestStream,
    Future<void>? cancelFuture,
  ) =>
      handler(options);

  @override
  void close({bool force = false}) {}
}

String _makeJwt({required int expSecondsSinceEpoch}) {
  final header = base64Url.encode(utf8.encode(json.encode({'alg': 'HS256'})));
  final payload = base64Url.encode(
    utf8.encode(json.encode({'sub': 'user-1', 'exp': expSecondsSinceEpoch})),
  );
  return '$header.$payload.sig';
}

class _ControlledAuthNotifier extends AuthNotifier {
  _ControlledAuthNotifier(AuthState initialState, AuthService service)
      : super(authService: service) {
    state = initialState;
  }

  @override
  Future<void> checkAuth() async {
    // Controlled explicitly by test
  }
}

class _NoopChatNotifier extends ChatNotifier {
  _NoopChatNotifier(super.ref);

  @override
  Future<void> connectWebSocket(String token) async {}

  @override
  Future<void> disconnectWebSocket() async {}
}

void main() {
  group('Remember Me & Silent Refresh', () {
    test('login with rememberMe=true persists tokens and restores on startup',
        () async {
      final storage = _InMemoryStorage();
      final validJwt = _makeJwt(
        expSecondsSinceEpoch:
            DateTime.now().add(const Duration(hours: 1)).millisecondsSinceEpoch ~/
                1000,
      );

      final dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
      dio.httpClientAdapter = _StubAdapter((options) async {
        return ResponseBody.fromString(
          json.encode({
            'access_token': validJwt,
            'refresh_token': 'refresh-abc-123',
          }),
          200,
          headers: {
            Headers.contentTypeHeader: ['application/json'],
          },
        );
      });

      final service = AuthService(dio: dio, storage: storage);
      final notifier = AuthNotifier(
        authService: service,
        secureStorage: storage,
      );
      await Future<void>.delayed(Duration.zero);

      await notifier.login(
        email: 'mari@example.com',
        password: 'password123',
        rememberMe: true,
      );

      expect(notifier.state.isAuthenticated, isTrue);
      expect(notifier.state.rememberMe, isTrue);
      expect(storage.store['Hermione_jwt_token'], validJwt);
      expect(storage.store['Hermione_refresh_token'], 'refresh-abc-123');
      expect(storage.store['Hermione_remember_me'], 'true');

      // Simulate fresh app launch
      final reopenedNotifier = AuthNotifier(
        authService: service,
        secureStorage: storage,
      );
      await Future<void>.delayed(const Duration(milliseconds: 20));

      expect(reopenedNotifier.state.isCheckingAuth, isFalse);
      expect(reopenedNotifier.state.isAuthenticated, isTrue);
      expect(reopenedNotifier.state.token, validJwt);
      expect(reopenedNotifier.state.email, 'mari@example.com');
    });

    test(
        'login with rememberMe=false keeps session only in memory and asks login on reopen',
        () async {
      final storage = _InMemoryStorage();
      final validJwt = _makeJwt(
        expSecondsSinceEpoch:
            DateTime.now().add(const Duration(hours: 1)).millisecondsSinceEpoch ~/
                1000,
      );

      final dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
      dio.httpClientAdapter = _StubAdapter((options) async {
        return ResponseBody.fromString(
          json.encode({
            'access_token': validJwt,
            'refresh_token': 'refresh-temp',
          }),
          200,
          headers: {
            Headers.contentTypeHeader: ['application/json'],
          },
        );
      });

      final service = AuthService(dio: dio, storage: storage);
      final notifier = AuthNotifier(
        authService: service,
        secureStorage: storage,
      );
      await Future<void>.delayed(Duration.zero);

      await notifier.login(
        email: 'mari@example.com',
        password: 'password123',
        rememberMe: false,
      );

      expect(notifier.state.isAuthenticated, isTrue);
      expect(notifier.state.rememberMe, isFalse);
      expect(service.memoryAccessToken, validJwt);
      expect(storage.store['Hermione_jwt_token'], isNull);
      expect(storage.store['Hermione_refresh_token'], isNull);
      expect(storage.store['Hermione_remember_me'], 'false');

      // Simulate fresh app launch
      final reopenedNotifier = AuthNotifier(
        authService: service,
        secureStorage: storage,
      );
      await Future<void>.delayed(const Duration(milliseconds: 20));

      expect(reopenedNotifier.state.isCheckingAuth, isFalse);
      expect(reopenedNotifier.state.isAuthenticated, isFalse);
      expect(reopenedNotifier.state.rememberMe, isFalse);
    });

    test(
        'checkAuth silently refreshes expired access_token using refresh_token when remembered',
        () async {
      final storage = _InMemoryStorage();
      final expiredJwt = _makeJwt(
        expSecondsSinceEpoch: DateTime.now()
                .subtract(const Duration(minutes: 30))
                .millisecondsSinceEpoch ~/
            1000,
      );
      final freshJwt = _makeJwt(
        expSecondsSinceEpoch:
            DateTime.now().add(const Duration(hours: 1)).millisecondsSinceEpoch ~/
                1000,
      );

      storage.store['Hermione_remember_me'] = 'true';
      storage.store['Hermione_jwt_token'] = expiredJwt;
      storage.store['Hermione_refresh_token'] = 'valid-refresh-token';
      storage.store['Hermione_user_email'] = 'mari@example.com';

      var refreshCalled = false;
      final dio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
      dio.httpClientAdapter = _StubAdapter((options) async {
        if (options.path.contains('/auth/refresh')) {
          refreshCalled = true;
          return ResponseBody.fromString(
            json.encode({
              'access_token': freshJwt,
              'refresh_token': 'rotated-refresh-token',
            }),
            200,
            headers: {
              Headers.contentTypeHeader: ['application/json'],
            },
          );
        }
        return ResponseBody.fromString('{}', 404);
      });

      final service = AuthService(dio: dio, storage: storage);
      final notifier = AuthNotifier(
        authService: service,
        secureStorage: storage,
      );
      await Future<void>.delayed(const Duration(milliseconds: 30));

      expect(refreshCalled, isTrue);
      expect(notifier.state.isCheckingAuth, isFalse);
      expect(notifier.state.isAuthenticated, isTrue);
      expect(notifier.state.token, freshJwt);
      expect(notifier.state.email, 'mari@example.com');
      expect(storage.store['Hermione_jwt_token'], freshJwt);
      expect(storage.store['Hermione_refresh_token'], 'rotated-refresh-token');
    });
  });

  group('LoginScreen & AuthGate UI', () {
    testWidgets('LoginScreen displays Lembrar meu login checked by default',
        (tester) async {
      await tester.pumpWidget(
        const ProviderScope(
          child: MaterialApp(home: LoginScreen()),
        ),
      );

      expect(find.text('Lembrar meu login'), findsOneWidget);
      final tile = tester.widget<CheckboxListTile>(
        find.byKey(const Key('remember_me_checkbox')),
      );
      expect(tile.value, isTrue);

      // Toggle off
      await tester.tap(find.byKey(const Key('remember_me_checkbox')));
      await tester.pump();

      final toggledTile = tester.widget<CheckboxListTile>(
        find.byKey(const Key('remember_me_checkbox')),
      );
      expect(toggledTile.value, isFalse);
    });

    testWidgets(
        'HermioneApp shows splash while checking auth and never flashes LoginScreen',
        (tester) async {
      final storage = _InMemoryStorage();
      final service = AuthService(storage: storage);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authProvider.overrideWith(
              (ref) => _ControlledAuthNotifier(
                const AuthState(isCheckingAuth: true, isAuthenticated: false),
                service,
              ),
            ),
          ],
          child: const HermioneApp(),
        ),
      );

      expect(find.byKey(const Key('auth_splash_screen')), findsOneWidget);
      expect(find.byType(LoginScreen), findsNothing);
      expect(find.byType(HomeScreen), findsNothing);
    });

    testWidgets(
        'HermioneApp opens directly on HomeScreen when remembered session is authenticated',
        (tester) async {
      final storage = _InMemoryStorage();
      final service = AuthService(storage: storage);
      final validJwt = _makeJwt(
        expSecondsSinceEpoch:
            DateTime.now().add(const Duration(hours: 1)).millisecondsSinceEpoch ~/
                1000,
      );

      final stubDio = Dio(BaseOptions(baseUrl: 'http://localhost:8000'));
      stubDio.httpClientAdapter = _StubAdapter((options) async {
        final body = options.path.contains('/history')
            ? '{"conversations": [], "total": 0, "has_more": false}'
            : '{"tasks": [], "reminders": [], "notes": []}';
        return ResponseBody.fromString(
          body,
          200,
          headers: {
            Headers.contentTypeHeader: ['application/json'],
          },
        );
      });

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            dioProvider.overrideWithValue(stubDio),
            authProvider.overrideWith(
              (ref) => _ControlledAuthNotifier(
                AuthState(
                  isAuthenticated: true,
                  isCheckingAuth: false,
                  rememberMe: true,
                  token: validJwt,
                  email: 'mari@example.com',
                ),
                service,
              ),
            ),
            chatProvider.overrideWith((ref) => _NoopChatNotifier(ref)),
            agentStateProvider.overrideWith(
              (ref) => AgentStateNotifier(enableSleepTimer: false),
            ),
          ],
          child: const HermioneApp(),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      expect(find.byType(HomeScreen), findsOneWidget);
      expect(find.byType(LoginScreen), findsNothing);
      expect(find.byKey(const Key('auth_splash_screen')), findsNothing);
    });
  });
}
