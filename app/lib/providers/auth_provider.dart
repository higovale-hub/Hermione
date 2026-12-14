import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:Hermione_app/models/auth_state.dart';
import 'package:Hermione_app/services/auth_service.dart';
import 'package:Hermione_app/validators/credential_validator.dart';

final authServiceProvider = Provider<AuthService>((ref) => AuthService());

final authProvider = StateNotifierProvider<AuthNotifier, AuthState>((ref) {
  final authService = ref.watch(authServiceProvider);
  return AuthNotifier(authService: authService);
});

/// AuthNotifier manages authentication state using Riverpod's StateNotifier.
///
/// Responsibilities:
/// - checkAuth: Verify stored JWT expiration (exp > now → authenticated)
/// - login/register: Validate locally with CredentialValidator, then call AuthService
/// - logout: Remove JWT, reset state
/// - handleUnauthorized: Global 401 handler - remove JWT, reset state
class AuthNotifier extends StateNotifier<AuthState> {
  final AuthService _authService;
  final FlutterSecureStorage _secureStorage;

  static const String _tokenKey = 'Hermione_jwt_token';
  static const String _refreshTokenKey = 'Hermione_refresh_token';
  static const String _emailKey = 'Hermione_user_email';
  static const String _rememberMeKey = 'Hermione_remember_me';

  AuthNotifier({
    required AuthService authService,
    FlutterSecureStorage? secureStorage,
  })  : _authService = authService,
        _secureStorage = secureStorage ?? const FlutterSecureStorage(),
        super(const AuthState(isCheckingAuth: true)) {
    checkAuth();
  }

  /// Checks if a remembered session exists and restores it silently.
  ///
  /// - If `remember_me` is explicitly `'false'`, clears any residual tokens and
  ///   marks unauthenticated.
  /// - If stored access JWT has `exp > now`, restores authenticated state directly.
  /// - If access JWT is expired or missing, attempts silent refresh using the
  ///   stored `refresh_token` so remembered users open straight to HomeScreen.
  /// - Otherwise clears stale credentials and marks unauthenticated.
  Future<void> checkAuth() async {
    try {
      final rememberPref = await _secureStorage.read(key: _rememberMeKey);
      if (!mounted) return;
      final shouldRemember = rememberPref != 'false';

      if (!shouldRemember) {
        await _clearStoredCredentials();
        if (!mounted) return;
        state = const AuthState(
          isAuthenticated: false,
          isCheckingAuth: false,
          rememberMe: false,
        );
        return;
      }

      final token = await _secureStorage.read(key: _tokenKey);
      if (!mounted) return;

      if (token != null && token.isNotEmpty) {
        final expiration = _getTokenExpiration(token);
        if (expiration != null && expiration.isAfter(DateTime.now())) {
          final email = await _secureStorage.read(key: _emailKey);
          if (!mounted) return;
          state = AuthState(
            isAuthenticated: true,
            isCheckingAuth: false,
            rememberMe: true,
            token: token,
            email: email,
          );
          return;
        }
      }

      // Access token absent/expired: try silent renewal with refresh_token
      final storedRefresh = await _secureStorage.read(key: _refreshTokenKey);
      if (!mounted) return;

      if (storedRefresh != null && storedRefresh.isNotEmpty) {
        final refreshedToken = await _authService.refreshAccessToken();
        if (!mounted) return;
        if (refreshedToken != null && refreshedToken.isNotEmpty) {
          final email = await _secureStorage.read(key: _emailKey);
          if (!mounted) return;
          state = AuthState(
            isAuthenticated: true,
            isCheckingAuth: false,
            rememberMe: true,
            token: refreshedToken,
            email: email,
          );
          return;
        }
      }

      // Token expired/corrupted and refresh unavailable or failed
      if (token != null && token.isNotEmpty) {
        await _clearStoredCredentials();
        if (!mounted) return;
      }
      state = const AuthState(
        isAuthenticated: false,
        isCheckingAuth: false,
        rememberMe: true,
      );
    } catch (_) {
      // Any error during check: assume unauthenticated
      await _clearStoredCredentials();
      if (!mounted) return;
      state = const AuthState(
        isAuthenticated: false,
        isCheckingAuth: false,
        rememberMe: true,
      );
    }
  }

  /// Login with email and password.
  ///
  /// Validates credentials locally with CredentialValidator first.
  /// If valid, calls AuthService.login(). On success, updates state with token + email.
  /// When [rememberMe] is true, tokens are persisted so reopening the app skips LoginScreen.
  Future<void> login({
    required String email,
    required String password,
    bool rememberMe = true,
  }) async {
    // Local validation first (CredentialValidator)
    final emailValidation = CredentialValidator.validateEmail(email);
    if (!emailValidation.isValid) {
      state = state.copyWith(error: emailValidation.errorMessage);
      return;
    }

    final passwordValidation = CredentialValidator.validatePassword(password);
    if (!passwordValidation.isValid) {
      state = state.copyWith(error: passwordValidation.errorMessage);
      return;
    }

    // Proceed with login request
    state = state.copyWith(
      isLoading: true,
      rememberMe: rememberMe,
      error: null,
    );
    try {
      final token = await _authService.login(
        email: email,
        password: password,
        rememberMe: rememberMe,
      );
      if (!mounted) return;
      state = AuthState(
        isAuthenticated: true,
        isLoading: false,
        isCheckingAuth: false,
        rememberMe: rememberMe,
        token: token,
        email: email,
      );
    } on AuthException catch (e) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: e.message,
      );
    } catch (e) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: 'Erro de conexão. Tente novamente.',
      );
    }
  }

  /// Register with email and password.
  ///
  /// Validates credentials locally with CredentialValidator first.
  /// If valid, calls AuthService.register(). On success, updates state with token + email.
  Future<void> register({
    required String email,
    required String password,
    bool rememberMe = true,
  }) async {
    // Local validation first (CredentialValidator)
    final emailValidation = CredentialValidator.validateEmail(email);
    if (!emailValidation.isValid) {
      state = state.copyWith(error: emailValidation.errorMessage);
      return;
    }

    final passwordValidation = CredentialValidator.validatePassword(password);
    if (!passwordValidation.isValid) {
      state = state.copyWith(error: passwordValidation.errorMessage);
      return;
    }

    // Proceed with register request
    state = state.copyWith(
      isLoading: true,
      rememberMe: rememberMe,
      error: null,
    );
    try {
      final token = await _authService.register(
        email: email,
        password: password,
        rememberMe: rememberMe,
      );
      if (!mounted) return;
      state = AuthState(
        isAuthenticated: true,
        isLoading: false,
        isCheckingAuth: false,
        rememberMe: rememberMe,
        token: token,
        email: email,
      );
    } on AuthException catch (e) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: e.message,
      );
    } catch (e) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: 'Erro de conexão. Tente novamente.',
      );
    }
  }

  /// Updates the active access token in memory after a background refresh.
  void updateToken(String newToken) {
    if (!mounted || !state.isAuthenticated) return;
    state = state.copyWith(token: newToken);
  }

  /// Logout: removes JWT from secure storage, resets state to unauthenticated.
  ///
  /// Calls AuthService.logout() to clear stored credentials, then resets state.
  Future<void> logout() async {
    final prevRemember = state.rememberMe;
    await _authService.logout();
    if (!mounted) return;
    state = AuthState(
      isAuthenticated: false,
      isCheckingAuth: false,
      rememberMe: prevRemember,
    );
  }

  /// Global 401 handler.
  ///
  /// Removes JWT from secure storage, sets isAuthenticated = false.
  /// Called by AuthInterceptor when any request receives a 401 response.
  /// Cancels pending requests by clearing authentication state (interceptor
  /// will reject further requests without a valid token).
  Future<void> handleUnauthorized() async {
    final prevRemember = state.rememberMe;
    await _authService.logout();
    await _clearStoredCredentials();
    if (!mounted) return;
    state = AuthState(
      isAuthenticated: false,
      isCheckingAuth: false,
      rememberMe: prevRemember,
    );
  }

  /// Decodes the JWT payload to extract the expiration date.
  ///
  /// JWT structure: header.payload.signature (base64url encoded).
  /// Returns null if the token is malformed or cannot be decoded.
  DateTime? _getTokenExpiration(String token) {
    try {
      final parts = token.split('.');
      if (parts.length != 3) return null;

      // Decode the payload (second part)
      String payload = parts[1];
      // Add padding if needed for base64url
      final remainder = payload.length % 4;
      if (remainder > 0) {
        payload += '=' * (4 - remainder);
      }

      final decoded = utf8.decode(base64Url.decode(payload));
      final Map<String, dynamic> payloadMap = json.decode(decoded);

      final exp = payloadMap['exp'];
      if (exp == null) return null;

      if (exp is int) {
        return DateTime.fromMillisecondsSinceEpoch(exp * 1000);
      }

      return null;
    } catch (_) {
      return null;
    }
  }

  /// Clears stored JWT, refresh token, and email from secure storage.
  Future<void> _clearStoredCredentials() async {
    try {
      await _secureStorage.delete(key: _tokenKey);
      await _secureStorage.delete(key: _refreshTokenKey);
      await _secureStorage.delete(key: _emailKey);
    } catch (_) {
      // Silently ignore storage errors during cleanup
    }
  }
}
