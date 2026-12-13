import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:Hermione_app/interceptors/auth_interceptor.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Factory for creating pre-configured Dio instances with authentication
/// and automatic refresh-token rotation via [AuthInterceptor].
class ApiServiceFactory {
  /// Creates a Dio instance with the configured base URL, optional auth token,
  /// and optional [AuthInterceptor] wired with a dedicated refresh client.
  static Dio create({
    String? token,
    FlutterSecureStorage? storage,
    OnUnauthorizedCallback? onUnauthorized,
  }) {
    final baseOptions = BaseOptions(
      baseUrl: ApiConfig.baseUrl,
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 30),
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      },
    );

    final dio = Dio(baseOptions);

    if (onUnauthorized != null) {
      final refreshDio = Dio(baseOptions);
      dio.interceptors.add(
        AuthInterceptor(
          storage: storage ?? const FlutterSecureStorage(),
          onUnauthorized: onUnauthorized,
          refreshDio: refreshDio,
        ),
      );
    }

    return dio;
  }
}
