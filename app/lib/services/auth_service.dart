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
  static const Duration _requestTimeout = Duration(seconds: 15);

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

      try {
        await _storage.write(key: _tokenKey, value: token);
        final refreshToken = data['refresh_token'];
        if (refreshToken is String && refreshToken.isNotEmpty) {
          await _storage.write(key: _refreshTokenKey, value: refreshToken);
        }
        await _storage.write(key: _emailKey, value: email);
      } catch (_) {
        // Non-fatal on restricted Web/Safari private storage; in-memory AuthState still works.
      }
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

      try {
        await _storage.write(key: _tokenKey, value: token);
        final refreshToken = data['refresh_token'];
        if (refreshToken is String && refreshToken.isNotEmpty) {
          await _storage.write(key: _refreshTokenKey, value: refreshToken);
        }
        await _storage.write(key: _emailKey, value: email);
      } catch (_) {
        // Non-fatal on restricted Web/Safari private storage; in-memory AuthState still works.
      }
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

  /// Clears stored JWT, refresh token, and email from secure storage (logout).
  Future<void> logout() async {
    await _storage.delete(key: _tokenKey);
    await _storage.delete(key: _refreshTokenKey);
    await _storage.delete(key: _emailKey);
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
    final storedRefresh = await _storage.read(key: _refreshTokenKey);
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

      await _storage.write(key: _tokenKey, value: newAccess);
      if (newRefresh is String && newRefresh.isNotEmpty) {
        await _storage.write(key: _refreshTokenKey, value: newRefresh);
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
