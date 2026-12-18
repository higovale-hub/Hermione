import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/main.dart';
import 'package:Hermione_app/services/api_config.dart';

class UserMemoryItem {
  final String id;
  final String category;
  final String content;
  final int importance;
  final String source;

  const UserMemoryItem({
    required this.id,
    required this.category,
    required this.content,
    this.importance = 3,
    this.source = 'chat',
  });

  factory UserMemoryItem.fromJson(Map<String, dynamic> json) {
    return UserMemoryItem(
      id: json['id']?.toString() ?? '',
      category: json['category']?.toString() ?? 'fact',
      content: json['content']?.toString() ?? '',
      importance: (json['importance'] as num?)?.toInt() ?? 3,
      source: json['source']?.toString() ?? 'chat',
    );
  }
}

class MemoryState {
  final List<UserMemoryItem> memories;
  final bool isLoading;
  final String? error;

  const MemoryState({
    this.memories = const [],
    this.isLoading = false,
    this.error,
  });

  MemoryState copyWith({
    List<UserMemoryItem>? memories,
    bool? isLoading,
    String? error,
  }) {
    return MemoryState(
      memories: memories ?? this.memories,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

class MemoryNotifier extends StateNotifier<MemoryState> {
  final Dio _dio;

  MemoryNotifier(this._dio) : super(const MemoryState());

  Future<void> refresh() async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      final resp = await _dio.get(ApiConfig.memoriesPath);
      final items = (resp.data as List)
          .map((e) => UserMemoryItem.fromJson(Map<String, dynamic>.from(e)))
          .toList();
      if (!mounted) return;
      state = state.copyWith(memories: items, isLoading: false, error: null);
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: 'Não foi possível carregar suas memórias.',
      );
    }
  }

  Future<void> createMemory({
    required String content,
    String category = 'fact',
    int importance = 3,
  }) async {
    try {
      final resp = await _dio.post(
        ApiConfig.memoriesPath,
        data: {
          'content': content.trim(),
          'category': category,
          'importance': importance,
        },
      );
      final created =
          UserMemoryItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      state = state.copyWith(
        memories: [created, ...state.memories],
        error: null,
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao salvar memória.');
    }
  }

  Future<void> updateMemory({
    required String id,
    required String content,
    required String category,
    required int importance,
  }) async {
    try {
      final resp = await _dio.patch(
        ApiConfig.memoryPath(id),
        data: {
          'content': content.trim(),
          'category': category,
          'importance': importance,
        },
      );
      final updated =
          UserMemoryItem.fromJson(Map<String, dynamic>.from(resp.data));
      if (!mounted) return;
      state = state.copyWith(
        memories:
            state.memories.map((m) => m.id == id ? updated : m).toList(),
        error: null,
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao editar memória.');
    }
  }

  Future<void> deleteMemory(String id) async {
    try {
      await _dio.delete(ApiConfig.memoryPath(id));
      if (!mounted) return;
      state = state.copyWith(
        memories: state.memories.where((m) => m.id != id).toList(),
        error: null,
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(error: 'Erro ao apagar memória.');
    }
  }
}

final memoryProvider =
    StateNotifierProvider<MemoryNotifier, MemoryState>((ref) {
  final dio = ref.watch(dioProvider);
  return MemoryNotifier(dio);
});
