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
  static const String _emailKey = 'Hermione_user_email';

  AuthNotifier({
    required AuthService authService,
    FlutterSecureStorage? secureStorage,
  })  : _authService = authService,
        _secureStorage = secureStorage ?? const FlutterSecureStorage(),
        super(const AuthState()) {
    checkAuth();
  }

  /// Checks if a stored JWT exists and is not expired.
  ///
  /// Decodes the JWT payload (base64) to read the `exp` field.
  /// If exp > now → sets state to authenticated with the stored token and email.
  /// If expired, absent, or corrupted → clears token, sets unauthenticated.
  /// Does NOT send requests to the backend.
  Future<void> checkAuth() async {
    try {
      final token = await _secureStorage.read(key: _tokenKey);
      if (!mounted) return;

      if (token == null || token.isEmpty) {
        state = const AuthState(isAuthenticated: false);
        return;
      }

      // Decode JWT to check expiration
      final expiration = _getTokenExpiration(token);
      if (expiration == null) {
        // Corrupted token - clear and redirect to login
        await _clearStoredCredentials();
        if (!mounted) return;
        state = const AuthState(isAuthenticated: false);
        return;
      }

      if (expiration.isAfter(DateTime.now())) {
        // Token is still valid
        final email = await _secureStorage.read(key: _emailKey);
        if (!mounted) return;
        state = AuthState(
          isAuthenticated: true,
          token: token,
          email: email,
        );
      } else {
        // Token is expired - clear and redirect to login
        await _clearStoredCredentials();
        if (!mounted) return;
        state = const AuthState(isAuthenticated: false);
      }
    } catch (_) {
      // Any error during check: assume unauthenticated
      await _clearStoredCredentials();
      if (!mounted) return;
      state = const AuthState(isAuthenticated: false);
    }
  }

  /// Login with email and password.
  ///
  /// Validates credentials locally with CredentialValidator first.
  /// If valid, calls AuthService.login(). On success, updates state with token + email.
  /// On failure, sets error message. Timeout of 15s is handled by AuthService.
  Future<void> login({
    required String email,
    required String password,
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
    state = state.copyWith(isLoading: true, error: null);
    try {
      final token = await _authService.login(email: email, password: password);
      if (!mounted) return;
      state = AuthState(
        isAuthenticated: true,
        isLoading: false,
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
  /// On failure, sets error message. Timeout of 15s is handled by AuthService.
  Future<void> register({
    required String email,
    required String password,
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
    state = state.copyWith(isLoading: true, error: null);
    try {
      final token =
          await _authService.register(email: email, password: password);
      if (!mounted) return;
      state = AuthState(
        isAuthenticated: true,
        isLoading: false,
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

  /// Logout: removes JWT from secure storage, resets state to unauthenticated.
  ///
  /// Calls AuthService.logout() to clear stored credentials, then resets state.
  Future<void> logout() async {
    await _authService.logout();
    if (!mounted) return;
    state = const AuthState();
  }

  /// Global 401 handler.
  ///
  /// Removes JWT from secure storage, sets isAuthenticated = false.
  /// Called by AuthInterceptor when any request receives a 401 response.
  /// Cancels pending requests by clearing authentication state (interceptor
  /// will reject further requests without a valid token).
  Future<void> handleUnauthorized() async {
    await _clearStoredCredentials();
    if (!mounted) return;
    state = const AuthState(isAuthenticated: false);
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

  /// Clears stored JWT and email from secure storage.
  Future<void> _clearStoredCredentials() async {
    try {
      await _secureStorage.delete(key: _tokenKey);
      await _secureStorage.delete(key: _emailKey);
    } catch (_) {
      // Silently ignore storage errors during cleanup
    }
  }
}
