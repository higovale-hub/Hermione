import 'package:dio/dio.dart';
import 'package:Hermione_app/services/api_config.dart';

/// Factory for creating pre-configured Dio instances with authentication.
///
/// Individual service classes (ChatService, DeviceService, VoiceService)
/// use their own Dio instances with tokens. This class provides a shared
/// factory for common Dio configuration.
class ApiServiceFactory {
  /// Creates a Dio instance with the base URL and optional auth token.
  static Dio create({String? token}) {
    return Dio(BaseOptions(
      baseUrl: ApiConfig.baseUrl,
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 30),
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      },
    ));
  }
}
