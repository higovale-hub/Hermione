import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:Hermione_app/models/routine.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/services/routine_service.dart';
import 'package:Hermione_app/validators/routine_validator.dart';

/// State for the routine management provider.
class RoutineState {
  final List<Routine> routines;
  final bool isLoading;
  final String? error;

  const RoutineState({
    this.routines = const [],
    this.isLoading = false,
    this.error,
  });

  RoutineState copyWith({
    List<Routine>? routines,
    bool? isLoading,
    String? error,
  }) {
    return RoutineState(
      routines: routines ?? this.routines,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

/// Riverpod provider for routine management.
final routineProvider =
    StateNotifierProvider<RoutineNotifier, RoutineState>((ref) {
  final authState = ref.watch(authProvider);
  return RoutineNotifier(token: authState.token);
});

/// Manages CRUD operations on automation routines with local validation,
/// optimistic updates, and rollback on failure.
class RoutineNotifier extends StateNotifier<RoutineState> {
  RoutineService? _service;

  RoutineNotifier({String? token}) : super(const RoutineState()) {
    if (token != null) {
      _service = RoutineService(token: token);
    }
  }

  /// Constructor for testing — accepts a RoutineService directly.
  RoutineNotifier.withService(RoutineService service)
      : _service = service,
        super(const RoutineState());

  DateTime? _lastFetchedAt;
  static const Duration _cacheTtl = Duration(seconds: 30);

  /// Fetch all routines from the backend.
  Future<void> fetchRoutines({bool force = false}) async {
    if (_service == null || state.isLoading) return;
    if (!force &&
        _lastFetchedAt != null &&
        DateTime.now().difference(_lastFetchedAt!) < _cacheTtl) {
      return;
    }

    state = state.copyWith(isLoading: true, error: null);

    try {
      final routines = await _service!.fetchRoutines();
      _lastFetchedAt = DateTime.now();
      state = state.copyWith(routines: routines, isLoading: false);
    } catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: e.toString(),
      );
    }
  }

  /// Create a new routine.
  ///
  /// Validates locally with RoutineValidator first. If invalid, sets error
  /// without calling the backend. If valid, calls RoutineService.createRoutine().
  /// On success, adds the routine to the list.
  /// On failure, preserves the previous state.
  Future<void> createRoutine(Routine routine) async {
    if (_service == null) return;

    // Local validation first
    final validation = RoutineValidator.validateRoutine(routine);
    if (!validation.isValid) {
      state = state.copyWith(error: validation.errorMessage);
      return;
    }

    final previousState = state;
    state = state.copyWith(isLoading: true, error: null);

    try {
      final created = await _service!.createRoutine(routine);
      state = state.copyWith(
        routines: [...state.routines, created],
        isLoading: false,
      );
    } catch (e) {
      // Rollback: restore previous state and set error
      state = previousState.copyWith(error: e.toString());
    }
  }

  /// Update an existing routine.
  ///
  /// Validates locally first. On success, replaces the routine in the list.
  /// On failure, keeps original state without partial changes.
  Future<void> updateRoutine(Routine routine) async {
    if (_service == null) return;

    // Local validation first
    final validation = RoutineValidator.validateRoutine(routine);
    if (!validation.isValid) {
      state = state.copyWith(error: validation.errorMessage);
      return;
    }

    final previousState = state;
    state = state.copyWith(isLoading: true, error: null);

    try {
      final updated = await _service!.updateRoutine(routine);
      final updatedList = state.routines.map((r) {
        return r.id == updated.id ? updated : r;
      }).toList();
      state = state.copyWith(routines: updatedList, isLoading: false);
    } catch (e) {
      // Rollback: restore previous state and set error
      state = previousState.copyWith(error: e.toString());
    }
  }

  /// Toggle active/inactive state of a routine.
  ///
  /// Optimistically inverts isActive in local state, then calls backend.
  /// On failure, reverts to the original state.
  Future<void> toggleActive(String routineId) async {
    if (_service == null) return;

    final previousState = state;

    // Optimistic update: invert isActive locally
    final updatedList = state.routines.map((r) {
      if (r.id == routineId) {
        return r.copyWith(isActive: !r.isActive);
      }
      return r;
    }).toList();
    state = state.copyWith(routines: updatedList, error: null);

    try {
      final confirmed = await _service!.toggleActive(routineId);
      // Replace with backend-confirmed state
      final confirmedList = state.routines.map((r) {
        return r.id == confirmed.id ? confirmed : r;
      }).toList();
      state = state.copyWith(routines: confirmedList);
    } catch (e) {
      // Rollback: restore previous state and set error
      state = previousState.copyWith(error: e.toString());
    }
  }

  /// Delete a routine.
  ///
  /// Removes from local list optimistically, then calls backend.
  /// On failure, adds back to list and sets error.
  Future<void> deleteRoutine(String routineId) async {
    if (_service == null) return;

    final previousState = state;

    // Optimistic removal
    final updatedList =
        state.routines.where((r) => r.id != routineId).toList();
    state = state.copyWith(routines: updatedList, error: null);

    try {
      await _service!.deleteRoutine(routineId);
    } catch (e) {
      // Rollback: restore previous state and set error
      state = previousState.copyWith(error: e.toString());
    }
  }
}
