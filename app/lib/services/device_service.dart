import 'package:dio/dio.dart';
import 'package:Hermione_app/services/api_config.dart';
import 'package:Hermione_app/models/device.dart';

class DeviceService {
  final Dio _dio;

  DeviceService({required String token})
      : _dio = Dio(BaseOptions(
          baseUrl: ApiConfig.baseUrl,
          headers: {
            'Authorization': 'Bearer $token',
            'Content-Type': 'application/json',
          },
        ));

  /// Fetch all registered devices.
  /// GET /api/v1/devices/ with 15s timeout.
  /// Returns a list of Device objects parsed from JSON.
  Future<List<Device>> fetchDevices() async {
    try {
      final response = await _dio.get(
        ApiConfig.devicesPath,
        options: Options(
          sendTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(seconds: 15),
        ),
      );
      final List<dynamic> data = response.data is List
          ? response.data
          : response.data['devices'] ?? [];
      return data.map((json) => Device.fromJson(json)).toList();
    } on DioException catch (e) {
      if (e.type == DioExceptionType.connectionTimeout ||
          e.type == DioExceptionType.receiveTimeout ||
          e.type == DioExceptionType.sendTimeout) {
        throw DeviceException('Timeout ao carregar dispositivos.');
      }
      throw DeviceException(
        e.response?.data?['message'] ?? 'Erro ao carregar dispositivos.',
      );
    }
  }

  /// Send a command to a specific device.
  /// POST /api/v1/devices/command with 10s timeout.
  /// Returns the response data with confirmed device state.
  Future<Map<String, dynamic>> sendCommand(
    String deviceId,
    String action, {
    Map<String, dynamic>? params,
  }) async {
    try {
      final response = await _dio.post(
        ApiConfig.deviceCommandPath,
        data: {
          'device_id': deviceId,
          'action': action,
          'params': params,
        },
        options: Options(
          sendTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(seconds: 20),
        ),
      );
      return response.data is Map<String, dynamic>
          ? response.data as Map<String, dynamic>
          : <String, dynamic>{};
    } on DioException catch (e) {
      if (e.type == DioExceptionType.connectionTimeout ||
          e.type == DioExceptionType.receiveTimeout ||
          e.type == DioExceptionType.sendTimeout) {
        throw DeviceException('Timeout ao enviar comando.');
      }
      throw DeviceException(
        e.response?.data?['message'] ?? 'Erro ao enviar comando.',
      );
    }
  }

  /// Trigger active MQTT discovery scan on the backend.
  /// POST /api/v1/devices/discover
  Future<Map<String, dynamic>> discoverDevices({
    double timeoutSeconds = 2.5,
  }) async {
    try {
      final response = await _dio.post(
        ApiConfig.deviceDiscoverPath,
        queryParameters: {'timeout_seconds': timeoutSeconds},
        options: Options(
          sendTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(seconds: 25),
        ),
      );
      final data = response.data is Map
          ? Map<String, dynamic>.from(response.data as Map)
          : <String, dynamic>{};
      final rawDevices = data['devices'] as List<dynamic>? ?? const [];
      return {
        'mqtt_connected': data['mqtt_connected'] == true,
        'newly_discovered': (data['newly_discovered'] as num?)?.toInt() ?? 0,
        'total': (data['total'] as num?)?.toInt() ?? rawDevices.length,
        'devices': rawDevices
            .whereType<Map>()
            .map((j) => Device.fromJson(Map<String, dynamic>.from(j)))
            .toList(),
      };
    } on DioException catch (e) {
      if (e.type == DioExceptionType.connectionTimeout ||
          e.type == DioExceptionType.receiveTimeout ||
          e.type == DioExceptionType.sendTimeout) {
        throw DeviceException('Timeout ao procurar dispositivos MQTT.');
      }
      final detail = e.response?.data is Map
          ? (e.response?.data['detail'] ?? e.response?.data['message'])
          : null;
      throw DeviceException(
        detail?.toString() ?? 'Erro ao procurar dispositivos MQTT.',
      );
    }
  }

  /// Register a new IoT device manually.
  /// POST /api/v1/devices/
  Future<Device> createDevice({
    required String deviceId,
    required String name,
    required String type,
    List<String> capabilities = const ['turn_on', 'turn_off'],
    String status = 'online',
  }) async {
    try {
      final response = await _dio.post(
        ApiConfig.devicesPath,
        data: {
          'device_id': deviceId.trim(),
          'name': name.trim(),
          'type': type,
          'capabilities': capabilities,
          'status': status,
          'state': <String, dynamic>{},
        },
        options: Options(
          sendTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(seconds: 20),
        ),
      );
      return Device.fromJson(Map<String, dynamic>.from(response.data as Map));
    } on DioException catch (e) {
      if (e.type == DioExceptionType.connectionTimeout ||
          e.type == DioExceptionType.receiveTimeout ||
          e.type == DioExceptionType.sendTimeout) {
        throw DeviceException('Timeout ao cadastrar dispositivo.');
      }
      final detail = e.response?.data is Map
          ? (e.response?.data['detail'] ?? e.response?.data['message'])
          : null;
      throw DeviceException(
        detail?.toString() ?? 'Erro ao cadastrar dispositivo.',
      );
    }
  }

  /// Remove a registered IoT device.
  /// DELETE /api/v1/devices/{deviceId}
  Future<void> deleteDevice(String deviceId) async {
    try {
      await _dio.delete(
        '${ApiConfig.devicesPath}$deviceId',
        options: Options(
          sendTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(seconds: 20),
        ),
      );
    } on DioException catch (e) {
      final detail = e.response?.data is Map
          ? (e.response?.data['detail'] ?? e.response?.data['message'])
          : null;
      throw DeviceException(
        detail?.toString() ?? 'Erro ao remover dispositivo.',
      );
    }
  }
}

class DeviceException implements Exception {
  final String message;
  DeviceException(this.message);

  @override
  String toString() => message;
}
