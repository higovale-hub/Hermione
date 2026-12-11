import 'package:dio/dio.dart';
import 'package:Hermione_app/services/api_config.dart';
import 'package:Hermione_app/models/routine.dart';

/// Service responsible for CRUD operations on automation routines.
/// Communicates with the backend via REST API with JWT authentication.
class RoutineService {
  final Dio _dio;

  RoutineService({Dio? dio, required String token})
      : _dio = dio ??
            Dio(BaseOptions(
              baseUrl: ApiConfig.baseUrl,
              headers: {
                'Authorization': 'Bearer $token',
                'Content-Type': 'application/json',
              },
            ));

  /// Fetch all routines for the authenticated user.
  /// GET /api/v1/routines/
  Future<List<Routine>> fetchRoutines() async {
    try {
      final response = await _dio.get(ApiConfig.routinesPath);
      final List<dynamic> data = response.data is List
          ? response.data
          : response.data['routines'] ?? [];
      return data.map((json) => Routine.fromJson(json)).toList();
    } on DioException catch (e) {
      throw RoutineException(
        e.response?.data?['message'] ?? 'Erro ao carregar rotinas.',
      );
    }
  }

  /// Create a new routine.
  /// POST /api/v1/routines/
  Future<Routine> createRoutine(Routine routine) async {
    try {
      final response = await _dio.post(
        ApiConfig.routinesPath,
        data: routine.toJson(),
      );
      return Routine.fromJson(response.data);
    } on DioException catch (e) {
      throw RoutineException(
        e.response?.data?['message'] ?? 'Erro ao criar rotina.',
      );
    }
  }

  /// Update an existing routine.
  /// PUT /api/v1/routines/{id}
  Future<Routine> updateRoutine(Routine routine) async {
    try {
      final response = await _dio.put(
        ApiConfig.routinePath(routine.id),
        data: routine.toJson(),
      );
      return Routine.fromJson(response.data);
    } on DioException catch (e) {
      throw RoutineException(
        e.response?.data?['message'] ?? 'Erro ao atualizar rotina.',
      );
    }
  }

  /// Toggle the active/inactive state of a routine.
  /// PATCH /api/v1/routines/{id}/toggle
  Future<Routine> toggleActive(String routineId) async {
    try {
      final response = await _dio.patch(
        ApiConfig.routineTogglePath(routineId),
      );
      return Routine.fromJson(response.data);
    } on DioException catch (e) {
      throw RoutineException(
        e.response?.data?['message'] ?? 'Erro ao alternar estado da rotina.',
      );
    }
  }

  /// Delete a routine.
  /// DELETE /api/v1/routines/{id}
  Future<void> deleteRoutine(String routineId) async {
    try {
      await _dio.delete(ApiConfig.routinePath(routineId));
    } on DioException catch (e) {
      throw RoutineException(
        e.response?.data?['message'] ?? 'Erro ao excluir rotina.',
      );
    }
  }
}

/// Exception thrown by RoutineService operations.
class RoutineException implements Exception {
  final String message;
  RoutineException(this.message);

  @override
  String toString() => message;
}
