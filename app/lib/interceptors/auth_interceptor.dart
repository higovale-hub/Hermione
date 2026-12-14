import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Callback type invoked when a 401 Unauthorized response is received
/// and cannot be recovered via refresh token rotation.
typedef OnUnauthorizedCallback = Future<void> Function();

/// Dio interceptor that handles JWT authentication and automatic token refresh.
///
/// Responsibilities:
/// - Adds `Authorization: Bearer {token}` header to all requests
/// - On 401: attempts refresh token rotation via POST /api/v1/auth/refresh when
///   a refresh token and [refreshDio] client are available, retrying once
/// - If refresh is unavailable or fails: clears stored tokens, invokes
///   [onUnauthorized] callback for auth state reset/logout, and rejects error
///
/// Validates: Requirements 10.2, 10.4
class AuthInterceptor extends Interceptor {
  final FlutterSecureStorage _storage;
  final OnUnauthorizedCallback _onUnauthorized;
  final Dio? _refreshDio;
  final String? Function()? _tokenFallback;
  final String? Function()? _refreshTokenFallback;
  final bool Function()? _shouldPersistTokens;
  final void Function(String newAccessToken, String? newRefreshToken)?
      _onTokenRefreshed;

  static const String _tokenKey = 'Hermione_jwt_token';
  static const String _refreshTokenKey = 'Hermione_refresh_token';
  static const String _retriedKey = '_auth_retried';

  /// Creates an [AuthInterceptor].
  ///
  /// [storage] - The secure storage instance for reading/deleting JWT tokens.
  /// [onUnauthorized] - Callback triggered on unrecoverable 401 responses.
  /// [refreshDio] - Optional Dio client used for POST /api/v1/auth/refresh and retry.
  /// [tokenFallback] - Optional in-memory access token fallback (used when rememberMe is false).
  /// [refreshTokenFallback] - Optional in-memory refresh token fallback.
  /// [shouldPersistTokens] - Whether refreshed tokens should be written back to storage.
  /// [onTokenRefreshed] - Callback invoked when token rotation succeeds.
  AuthInterceptor({
    required FlutterSecureStorage storage,
    required OnUnauthorizedCallback onUnauthorized,
    Dio? refreshDio,
    String? Function()? tokenFallback,
    String? Function()? refreshTokenFallback,
    bool Function()? shouldPersistTokens,
    void Function(String newAccessToken, String? newRefreshToken)?
        onTokenRefreshed,
  })  : _storage = storage,
        _onUnauthorized = onUnauthorized,
        _refreshDio = refreshDio,
        _tokenFallback = tokenFallback,
        _refreshTokenFallback = refreshTokenFallback,
        _shouldPersistTokens = shouldPersistTokens,
        _onTokenRefreshed = onTokenRefreshed;

  /// Adds the Authorization header with the stored (or in-memory) JWT token to every request.
  @override
  void onRequest(
    RequestOptions options,
    RequestInterceptorHandler handler,
  ) async {
    String? token;
    try {
      token = await _storage.read(key: _tokenKey);
    } catch (_) {
      token = null;
    }
    if (token == null || token.isEmpty) {
      token = _tokenFallback?.call();
    }
    if (token != null && token.isNotEmpty) {
      options.headers['Authorization'] = 'Bearer $token';
    }
    handler.next(options);
  }

  /// Intercepts error responses. On 401:
  /// 1. If a refresh token & refresh client exist and request hasn't been retried,
  ///    attempts POST /api/v1/auth/refresh and retries the original request.
  /// 2. Otherwise clears stored tokens, calls [onUnauthorized], and rejects error.
  @override
  void onError(
    DioException err,
    ErrorInterceptorHandler handler,
  ) async {
    if (err.response?.statusCode == 401) {
      final alreadyRetried = err.requestOptions.extra[_retriedKey] == true;
      String? refreshToken;
      try {
        refreshToken = await _storage.read(key: _refreshTokenKey);
      } catch (_) {
        refreshToken = null;
      }
      if (refreshToken == null || refreshToken.isEmpty) {
        refreshToken = _refreshTokenFallback?.call();
      }

      if (!alreadyRetried &&
          _refreshDio != null &&
          refreshToken != null &&
          refreshToken.isNotEmpty) {
        try {
          final refreshResp = await _refreshDio!.post(
            ApiConfig.refreshPath,
            data: {'refresh_token': refreshToken},
          );
          final data = refreshResp.data as Map<String, dynamic>;
          final newAccess = data['access_token'] as String?;
          final newRefresh = data['refresh_token'] as String?;

          if (newAccess != null && newAccess.isNotEmpty) {
            final shouldPersist = _shouldPersistTokens?.call() ?? true;
            if (shouldPersist) {
              try {
                await _storage.write(key: _tokenKey, value: newAccess);
                if (newRefresh != null && newRefresh.isNotEmpty) {
                  await _storage.write(
                    key: _refreshTokenKey,
                    value: newRefresh,
                  );
                }
              } catch (_) {
                // Non-fatal on restricted storage
              }
            }
            _onTokenRefreshed?.call(newAccess, newRefresh);

            // Retry original request with refreshed access token
            final retryOptions = err.requestOptions;
            retryOptions.headers['Authorization'] = 'Bearer $newAccess';
            retryOptions.extra[_retriedKey] = true;

            final retryResponse = await _refreshDio!.fetch(retryOptions);
            handler.resolve(retryResponse);
            return;
          }
        } catch (_) {
          // Refresh failed; fall through to logout cleanup below
        }
      }

      // Remove stored tokens
      try {
        await _storage.delete(key: _tokenKey);
        await _storage.delete(key: _refreshTokenKey);
      } catch (_) {}

      // Trigger auth state reset and redirect to login
      await _onUnauthorized();

      // Reject the error to prevent further handling
      handler.reject(err);
      return;
    }
    handler.next(err);
  }
}
