import 'dart:async';
import 'package:dio/dio.dart';

/// Dio interceptor that provides automatic retry for transient errors.
///
/// Retries requests up to [maxRetries] times with a fixed [retryDelay]
/// between attempts for:
/// - Timeout errors (connectionTimeout, receiveTimeout, sendTimeout)
/// - Server errors (5xx status codes)
///
/// Tracks retry count via request options extras using the key 'retryCount'.
///
/// Validates: Requirements 11.6
class RetryInterceptor extends Interceptor {
  /// Maximum number of retry attempts before giving up.
  static const int maxRetries = 3;

  /// Delay between retry attempts.
  static const Duration retryDelay = Duration(seconds: 2);

  /// Key used to store the current retry count in request extras.
  static const String _retryCountKey = 'retryCount';

  /// The Dio instance used to perform retries.
  final Dio _dio;

  /// Creates a [RetryInterceptor].
  ///
  /// [dio] - The Dio instance used to re-issue failed requests.
  RetryInterceptor({required Dio dio}) : _dio = dio;

  /// Intercepts errors and retries the request if the error is transient
  /// and the maximum retry count has not been reached.
  @override
  void onError(DioException err, ErrorInterceptorHandler handler) async {
    final retryCount = _getRetryCount(err.requestOptions);

    if (_isRetriable(err) && retryCount < maxRetries) {
      // Wait before retrying
      await Future.delayed(retryDelay);

      // Increment retry count in request extras
      final options = err.requestOptions;
      options.extra[_retryCountKey] = retryCount + 1;

      try {
        // Retry the request using the same options
        final response = await _dio.fetch(options);
        handler.resolve(response);
        return;
      } on DioException catch (retryError) {
        // If retry also fails, let it propagate through the interceptor chain
        // which will trigger this handler again for subsequent retries
        handler.reject(retryError);
        return;
      }
    }

    // Not retriable or max retries exhausted — pass through
    handler.next(err);
  }

  /// Returns the current retry count from request extras.
  int _getRetryCount(RequestOptions options) {
    return (options.extra[_retryCountKey] as int?) ?? 0;
  }

  /// Determines if an error is transient and eligible for retry.
  ///
  /// Retriable conditions:
  /// - Connection timeout
  /// - Receive timeout
  /// - Send timeout
  /// - Server errors (HTTP 5xx)
  bool _isRetriable(DioException err) {
    // Timeout errors are transient
    if (err.type == DioExceptionType.connectionTimeout ||
        err.type == DioExceptionType.receiveTimeout ||
        err.type == DioExceptionType.sendTimeout) {
      return true;
    }

    // Server errors (5xx) are transient
    final statusCode = err.response?.statusCode ?? 0;
    return statusCode >= 500 && statusCode < 600;
  }
}
