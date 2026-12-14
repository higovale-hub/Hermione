import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Service responsible for authentication operations (register, login, logout).
/// Uses Dio for HTTP requests with a 15-second timeout.
/// Stores JWT in flutter_secure_storage after successful login/register.
class AuthService {
  final Dio _dio;
  final FlutterSecureStorage _storage;

  static const _tokenKey = 'Hermione_jwt_token';
  static const _refreshTokenKey = 'Hermione_refresh_token';
  static const _emailKey = 'Hermione_user_email';
  static const _rememberMeKey = 'Hermione_remember_me';
  static const Duration _requestTimeout = Duration(seconds: 15);

  /// In-memory session tokens used when rememberMe is false (or when Web
  /// storage is restricted), so authenticated requests work during the active
  /// session without persisting across restarts.
  String? _memoryAccessToken;
  String? _memoryRefreshToken;

  String? get memoryAccessToken => _memoryAccessToken;
  String? get memoryRefreshToken => _memoryRefreshToken;

  AuthService({Dio? dio, FlutterSecureStorage? storage})
      : _dio = dio ??
            Dio(BaseOptions(
              baseUrl: ApiConfig.baseUrl,
              connectTimeout: _requestTimeout,
              receiveTimeout: _requestTimeout,
              sendTimeout: _requestTimeout,
            )),
        _storage = storage ?? const FlutterSecureStorage();

  /// Registers a new user with email and password.
  /// Returns JWT token on success.
  /// Throws [AuthException] with descriptive message and statusCode on failure.
  Future<String> register({
    required String email,
    required String password,
    bool rememberMe = true,
  }) async {
    try {
      final response = await _dio.post(
        ApiConfig.registerPath,
        data: {
          'email': email,
          'password': password,
        },
      );

      final data = response.data as Map<String, dynamic>;
      final token = data['access_token'];
      if (token == null || token is! String || token.isEmpty) {
        throw AuthException(
          'Resposta inválida do servidor.',
        );
      }

      final refreshToken = data['refresh_token'];
      final refreshValue =
          refreshToken is String && refreshToken.isNotEmpty ? refreshToken : null;
      await _persistSession(
        token: token,
        refreshToken: refreshValue,
        email: email,
        rememberMe: rememberMe,
      );
      return token;
    } on AuthException {
      rethrow;
    } on DioException catch (e) {
      throw _handleDioError(e);
    } catch (e) {
      if (e is AuthException) rethrow;
      throw AuthException('Erro de conexão. Tente novamente.');
    }
  }

  /// Authenticates user with email and password.
  /// Returns JWT token on success.
  /// Throws [AuthException] with descriptive message and statusCode on failure.
  Future<String> login({
    required String email,
    required String password,
    bool rememberMe = true,
  }) async {
    try {
      final response = await _dio.post(
        ApiConfig.loginPath,
        data: {
          'email': email,
          'password': password,
        },
      );

      final data = response.data as Map<String, dynamic>;
      final token = data['access_token'];
      if (token == null || token is! String || token.isEmpty) {
        throw AuthException(
          'Resposta inválida do servidor.',
        );
      }

      final refreshToken = data['refresh_token'];
      final refreshValue =
          refreshToken is String && refreshToken.isNotEmpty ? refreshToken : null;
      await _persistSession(
        token: token,
        refreshToken: refreshValue,
        email: email,
        rememberMe: rememberMe,
      );
      return token;
    } on AuthException {
      rethrow;
    } on DioException catch (e) {
      throw _handleDioError(e);
    } catch (e) {
      if (e is AuthException) rethrow;
      throw AuthException('Erro de conexão. Tente novamente.');
    }
  }

  /// Persists tokens to secure storage when [rememberMe] is true, or clears
  /// persistent tokens and keeps them only in memory for the current run when
  /// [rememberMe] is false.
  Future<void> _persistSession({
    required String token,
    required String? refreshToken,
    required String email,
    required bool rememberMe,
  }) async {
    _memoryAccessToken = token;
    _memoryRefreshToken = refreshToken;

    try {
      await _storage.write(
        key: _rememberMeKey,
        value: rememberMe ? 'true' : 'false',
      );
      if (rememberMe) {
        await _storage.write(key: _tokenKey, value: token);
        if (refreshToken != null) {
          await _storage.write(key: _refreshTokenKey, value: refreshToken);
        }
        await _storage.write(key: _emailKey, value: email);
      } else {
        await _storage.delete(key: _tokenKey);
        await _storage.delete(key: _refreshTokenKey);
        await _storage.delete(key: _emailKey);
      }
    } catch (_) {
      // Non-fatal on restricted Web/Safari private storage; in-memory AuthState still works.
    }
  }

  /// Updates the in-memory tokens (used when AuthInterceptor rotates tokens).
  void updateMemoryTokens({String? accessToken, String? refreshToken}) {
    if (accessToken != null && accessToken.isNotEmpty) {
      _memoryAccessToken = accessToken;
    }
    if (refreshToken != null && refreshToken.isNotEmpty) {
      _memoryRefreshToken = refreshToken;
    }
  }

  /// Returns whether "Remember Me" is enabled (defaults to true).
  Future<bool> getRememberMe() async {
    try {
      final raw = await _storage.read(key: _rememberMeKey);
      return raw != 'false';
    } catch (_) {
      return true;
    }
  }

  /// Clears stored JWT, refresh token, and email from secure storage (logout).
  Future<void> logout() async {
    _memoryAccessToken = null;
    _memoryRefreshToken = null;
    try {
      await _storage.delete(key: _tokenKey);
      await _storage.delete(key: _refreshTokenKey);
      await _storage.delete(key: _emailKey);
    } catch (_) {
      // Non-fatal on restricted storage
    }
  }

  /// Retrieves stored JWT token.
  Future<String?> getToken() async {
    return await _storage.read(key: _tokenKey);
  }

  /// Retrieves stored refresh token.
  Future<String?> getRefreshToken() async {
    return await _storage.read(key: _refreshTokenKey);
  }

  /// Rotates the access/refresh token pair via POST /api/v1/auth/refresh.
  /// Returns the new access token on success, or null if refresh fails.
  Future<String?> refreshAccessToken() async {
    final storedRefresh =
        await _storage.read(key: _refreshTokenKey) ?? _memoryRefreshToken;
    if (storedRefresh == null || storedRefresh.isEmpty) {
      return null;
    }

    try {
      final response = await _dio.post(
        ApiConfig.refreshPath,
        data: {'refresh_token': storedRefresh},
      );
      final data = response.data as Map<String, dynamic>;
      final newAccess = data['access_token'];
      final newRefresh = data['refresh_token'];
      if (newAccess is! String || newAccess.isEmpty) {
        return null;
      }

      _memoryAccessToken = newAccess;
      if (newRefresh is String && newRefresh.isNotEmpty) {
        _memoryRefreshToken = newRefresh;
      }

      final shouldPersist = await getRememberMe();
      if (shouldPersist) {
        try {
          await _storage.write(key: _tokenKey, value: newAccess);
          if (newRefresh is String && newRefresh.isNotEmpty) {
            await _storage.write(key: _refreshTokenKey, value: newRefresh);
          }
        } catch (_) {
          // Non-fatal on restricted Web/Safari storage
        }
      }
      return newAccess;
    } catch (_) {
      await logout();
      return null;
    }
  }

  /// Retrieves stored email.
  Future<String?> getEmail() async {
    return await _storage.read(key: _emailKey);
  }

  /// Maps DioException to AuthException with descriptive messages
  /// based on HTTP status codes.
  AuthException _handleDioError(DioException e) {
    final statusCode = e.response?.statusCode;

    // Timeout or connection error
    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.receiveTimeout ||
        e.type == DioExceptionType.sendTimeout) {
      return AuthException(
        'Tempo de conexão esgotado. Verifique sua internet e tente novamente.',
        statusCode: statusCode,
      );
    }

    if (e.type == DioExceptionType.connectionError) {
      return AuthException(
        'Falha de conexão. Verifique sua internet e tente novamente.',
        statusCode: statusCode,
      );
    }

    // HTTP error responses
    switch (statusCode) {
      case 401:
        return AuthException(
          'Credenciais inválidas. Verifique seu email e senha.',
          statusCode: 401,
        );
      case 409:
        return AuthException(
          'Email já registrado. Tente fazer login ou use outro email.',
          statusCode: 409,
        );
      case 422:
        return AuthException(
          'Campos inválidos. Verifique os dados informados.',
          statusCode: 422,
        );
      case 429:
        return AuthException(
          'Muitas tentativas de login. Aguarde alguns minutos e tente novamente.',
          statusCode: 429,
        );
      default:
        return AuthException(
          'Erro de conexão. Tente novamente.',
          statusCode: statusCode,
        );
    }
  }
}

/// Exception thrown by AuthService for authentication-related errors.
/// Contains a descriptive [message] and optional HTTP [statusCode].
class AuthException implements Exception {
  final String message;
  final int? statusCode;

  AuthException(this.message, {this.statusCode});

  @override
  String toString() => 'AuthException: $message (statusCode: $statusCode)';
}
