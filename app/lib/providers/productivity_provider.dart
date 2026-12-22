import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/main.dart';
import 'package:Hermione_app/models/productivity_models.dart';
import 'package:Hermione_app/services/api_config.dart';

class ProductivityState {
  final List<PersonalTaskItem> tasks;
  final List<ReminderItem> reminders;
  final List<NoteListItem> notes;
  final bool isLoading;
  final String? error;

  const ProductivityState({
    this.tasks = const [],
    this.reminders = const [],
    this.notes = const [],
    this.isLoading = false,
    this.error,
  });

  ProductivityState copyWith({
    List<PersonalTaskItem>? tasks,
    List<ReminderItem>? reminders,
    List<NoteListItem>? notes,
    bool? isLoading,
    String? error,
  }) {
    return ProductivityState(
      tasks: tasks ?? this.tasks,
      reminders: reminders ?? this.reminders,
      notes: notes ?? this.notes,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

class ProductivityNotifier extends StateNotifier<ProductivityState> {
  final Dio _dio;
  DateTime? _lastFetchedAt;
  static const Duration _cacheTtl = Duration(seconds: 30);

  ProductivityNotifier(this._dio) : super(const ProductivityState());

  Future<void> refreshAll({bool force = false}) async {
    if (state.isLoading) return;
    if (!force &&
        _lastFetchedAt != null &&
        DateTime.now().difference(_lastFetchedAt!) < _cacheTtl) {
      return;
    }
    state = state.copyWith(isLoading: true, error: null);
    try {
      final results = await Future.wait([
        _dio.get(ApiConfig.tasksPath),
        _dio.get(ApiConfig.remindersPath),
        _dio.get(ApiConfig.notesPath),
      ]);

      final tasks = (results[0].data as List)
          .map((e) => PersonalTaskItem.fromJson(Map<String, dynamic>.from(e)))
          .toList();
      final reminders = (results[1].data as List)
          .map((e) => ReminderItem.fromJson(Map<String, dynamic>.from(e)))
          .toList();
      final notes = (results[2].data as List)
          .map((e) => NoteListItem.fromJson(Map<String, dynamic>.from(e)))
          .toList();

      if (!mounted) return;
      _lastFetchedAt = DateTime.now();
      state = state.copyWith(
        tasks: tasks,
        reminders: reminders,
        notes: notes,
        isLoading: false,
        error: null,
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: 'Não foi possível carregar sua agenda pessoal.',
      );
    }
  }

  Future<void> createTask({
    required String title,
    String priority = 'medium',
    DateTime? dueAt,
  }) async {
    try {
      final resp = await _dio.post(
        ApiConfig.tasksPath,
        data: {
          'title': title.trim(),
          'priority': priority,
          if (dueAt != null) 'due_at': dueAt.toUtc().toIso8601String(),
        },
      );
      final created =
          PersonalTaskItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      state = state.copyWith(tasks: [created, ...state.tasks], error: null);
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao criar tarefa.');
    }
  }

  Future<void> toggleTaskDone(PersonalTaskItem task) async {
    try {
      final Response resp;
      if (task.isDone) {
        resp = await _dio.patch(
          ApiConfig.taskPath(task.id),
          data: {'status': 'pending'},
        );
      } else {
        resp = await _dio.post(ApiConfig.taskCompletePath(task.id));
      }
      final updated =
          PersonalTaskItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      state = state.copyWith(
        tasks: state.tasks.map((t) => t.id == task.id ? updated : t).toList(),
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao atualizar tarefa.');
    }
  }

  Future<void> deleteTask(String id) async {
    try {
      await _dio.delete(ApiConfig.taskPath(id));
      if (!mounted) return;
      state = state.copyWith(
        tasks: state.tasks.where((t) => t.id != id).toList(),
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao excluir tarefa.');
    }
  }

  Future<void> createReminder({
    required String title,
    required DateTime remindAt,
    String recurrence = 'none',
  }) async {
    try {
      final resp = await _dio.post(
        ApiConfig.remindersPath,
        data: {
          'title': title.trim(),
          'remind_at': remindAt.toUtc().toIso8601String(),
          'recurrence': recurrence,
        },
      );
      final created =
          ReminderItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      final next = [...state.reminders, created]
        ..sort((a, b) => a.remindAt.compareTo(b.remindAt));
      state = state.copyWith(reminders: next, error: null);
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao agendar lembrete.');
    }
  }

  Future<void> snoozeReminder(String id, {int minutes = 15}) async {
    try {
      final resp = await _dio.post(
        ApiConfig.reminderSnoozePath(id),
        data: {'minutes': minutes},
      );
      final updated =
          ReminderItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      state = state.copyWith(
        reminders:
            state.reminders.map((r) => r.id == id ? updated : r).toList(),
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao adiar lembrete.');
    }
  }

  Future<void> deleteReminder(String id) async {
    try {
      await _dio.delete(ApiConfig.reminderPath(id));
      if (!mounted) return;
      state = state.copyWith(
        reminders: state.reminders.where((r) => r.id != id).toList(),
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao excluir lembrete.');
    }
  }

  Future<void> createNote({
    required String title,
    String content = '',
    String category = 'note',
    List<String> items = const [],
  }) async {
    try {
      final resp = await _dio.post(
        ApiConfig.notesPath,
        data: {
          'title': title.trim(),
          'content': content.trim(),
          'category': category,
          'items': items
              .where((it) => it.trim().isNotEmpty)
              .map((it) => {'text': it.trim(), 'checked': false})
              .toList(),
        },
      );
      final created =
          NoteListItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      state = state.copyWith(notes: [created, ...state.notes], error: null);
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao salvar nota/lista.');
    }
  }

  Future<void> toggleNoteItem(NoteListItem note, int index) async {
    if (index < 0 || index >= note.items.length) return;
    final updatedItems = List<NoteChecklistItem>.from(note.items);
    updatedItems[index] =
        updatedItems[index].copyWith(checked: !updatedItems[index].checked);

    try {
      final resp = await _dio.patch(
        ApiConfig.notePath(note.id),
        data: {
          'items': updatedItems.map((it) => it.toJson()).toList(),
        },
      );
      final updated =
          NoteListItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      state = state.copyWith(
        notes: state.notes.map((n) => n.id == note.id ? updated : n).toList(),
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao atualizar item da lista.');
    }
  }

  Future<void> deleteNote(String id) async {
    try {
      await _dio.delete(ApiConfig.notePath(id));
      if (!mounted) return;
      state = state.copyWith(
        notes: state.notes.where((n) => n.id != id).toList(),
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao excluir nota.');
    }
  }
}

final productivityProvider =
    StateNotifierProvider<ProductivityNotifier, ProductivityState>((ref) {
  final dio = ref.watch(dioProvider);
  return ProductivityNotifier(dio);
});
