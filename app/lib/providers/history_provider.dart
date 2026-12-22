import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:dio/dio.dart';

import '../models/conversation.dart';
import '../providers/auth_provider.dart';
import '../providers/chat_provider.dart';
import '../services/api_config.dart';

/// Number of conversations loaded per page.
const int _conversationsPerPage = 50;

/// Minimum characters required for search.
const int _minSearchChars = 2;

/// Search request timeout in seconds.
const int _searchTimeoutSeconds = 3;

/// Provider for the conversation history.
final historyProvider =
    StateNotifierProvider<HistoryNotifier, HistoryState>((ref) {
  return HistoryNotifier(ref);
});

/// State for the conversation history screen.
class HistoryState {
  const HistoryState({
    this.conversations = const [],
    this.isLoading = false,
    this.error,
    this.hasMore = true,
    this.searchQuery,
    this.searchResults,
  });

  /// List of conversations loaded so far (paginated, ordered by date desc).
  final List<Conversation> conversations;

  /// Whether a load or search operation is in progress.
  final bool isLoading;

  /// Current error message, if any.
  final String? error;

  /// Whether there are more conversations to load (infinite scroll).
  final bool hasMore;

  /// Current search query, if any.
  final String? searchQuery;

  /// Search results (null when not searching, empty list for no results).
  final List<Conversation>? searchResults;

  HistoryState copyWith({
    List<Conversation>? conversations,
    bool? isLoading,
    String? error,
    bool? hasMore,
    String? searchQuery,
    List<Conversation>? searchResults,
    bool clearError = false,
    bool clearSearchQuery = false,
    bool clearSearchResults = false,
  }) {
    return HistoryState(
      conversations: conversations ?? this.conversations,
      isLoading: isLoading ?? this.isLoading,
      error: clearError ? null : (error ?? this.error),
      hasMore: hasMore ?? this.hasMore,
      searchQuery:
          clearSearchQuery ? null : (searchQuery ?? this.searchQuery),
      searchResults:
          clearSearchResults ? null : (searchResults ?? this.searchResults),
    );
  }
}

/// Manages conversation history, search, creation, and selection.
///
/// Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5
class HistoryNotifier extends StateNotifier<HistoryState> {
  HistoryNotifier(this._ref) : super(const HistoryState());

  final Ref _ref;

  /// Current page number for pagination tracking.
  int _currentPage = 0;
  DateTime? _lastFetchedAt;
  static const Duration _cacheTtl = Duration(seconds: 30);

  /// Loads conversations with pagination (50 per page, ordered by date desc).
  /// Appends results to existing list. Sets hasMore=false if returned < 50.
  ///
  /// Validates: Requirements 8.1
  Future<void> loadConversations({int page = 1, bool force = false}) async {
    if (state.isLoading) return;
    if (page == 1 &&
        !force &&
        _lastFetchedAt != null &&
        DateTime.now().difference(_lastFetchedAt!) < _cacheTtl) {
      return;
    }

    state = state.copyWith(isLoading: true, clearError: true);

    try {
      final dio = _createDio();
      final response = await dio.get(
        ApiConfig.historyPath,
        queryParameters: {
          'page': page,
          'limit': _conversationsPerPage,
        },
      );

      final data = response.data;
      final List<dynamic> conversationList = data is List
          ? data
          : (data['conversations'] as List<dynamic>? ?? []);

      final loadedConversations = conversationList
          .map((json) => Conversation.fromJson(json as Map<String, dynamic>))
          .toList();

      // Determine if there are more pages
      final hasMore = loadedConversations.length >= _conversationsPerPage;

      // If page == 1, replace list; otherwise append
      final updatedConversations = page == 1
          ? loadedConversations
          : [...state.conversations, ...loadedConversations];

      _currentPage = page;
      if (page == 1) {
        _lastFetchedAt = DateTime.now();
      }

      state = state.copyWith(
        conversations: updatedConversations,
        isLoading: false,
        hasMore: hasMore,
      );
    } on DioException catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: _extractDioError(e),
      );
    } catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: 'Erro ao carregar conversas: $e',
      );
    }
  }

  /// Loads the next page of conversations (infinite scroll).
  Future<void> loadNextPage() async {
    if (!state.hasMore || state.isLoading) return;
    await loadConversations(page: _currentPage + 1);
  }

  /// Searches conversations by text (min 2 chars, timeout 3s, case-insensitive).
  /// Stores results in searchResults field.
  ///
  /// Validates: Requirements 8.3
  Future<void> searchConversations(String query) async {
    final trimmedQuery = query.trim();

    // Clear search results if query is too short
    if (trimmedQuery.length < _minSearchChars) {
      state = state.copyWith(
        clearSearchQuery: true,
        clearSearchResults: true,
      );
      return;
    }

    state = state.copyWith(
      isLoading: true,
      searchQuery: trimmedQuery,
      clearError: true,
    );

    try {
      final dio = _createDio();
      final response = await dio.get(
        ApiConfig.conversationSearchPath,
        queryParameters: {'q': trimmedQuery},
        options: Options(
          receiveTimeout: const Duration(seconds: _searchTimeoutSeconds),
        ),
      );

      final data = response.data;
      final List<dynamic> resultList = data is List
          ? data
          : (data['conversations'] as List<dynamic>? ?? []);

      final results = resultList
          .map((json) => Conversation.fromJson(json as Map<String, dynamic>))
          .toList();

      state = state.copyWith(
        isLoading: false,
        searchResults: results,
        searchQuery: trimmedQuery,
      );
    } on DioException catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: _extractDioError(e),
        searchResults: [],
      );
    } catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: 'Erro na busca: $e',
        searchResults: [],
      );
    }
  }

  /// Clears current search and returns to normal conversation list.
  void clearSearch() {
    state = state.copyWith(
      clearSearchQuery: true,
      clearSearchResults: true,
    );
  }

  /// Creates a new conversation with a UUID v4 generated locally.
  /// Adds the new conversation to the top of the list.
  ///
  /// Validates: Requirements 8.4
  Future<Conversation> createNewConversation() async {
    final newId = _generateUuidV4();
    final now = DateTime.now();

    final authState = _ref.read(authProvider);
    final userId = authState.email ?? '';

    final newConversation = Conversation(
      id: newId,
      userId: userId,
      title: null,
      createdAt: now,
      updatedAt: now,
      lastMessagePreview: null,
      lastPersonalityMode: null,
    );

    // Add to top of list immediately
    final updatedConversations = [newConversation, ...state.conversations];
    state = state.copyWith(conversations: updatedConversations);

    // Set conversation in ChatProvider
    final chatNotifier = _ref.read(chatProvider.notifier);
    chatNotifier.setConversationId(newId);
    chatNotifier.clearMessages();

    return newConversation;
  }

  /// Selects a conversation and loads its messages via ChatProvider.
  ///
  /// Validates: Requirements 8.2
  Future<void> selectConversation(String conversationId) async {
    final chatNotifier = _ref.read(chatProvider.notifier);
    chatNotifier.setConversationId(conversationId);
    await chatNotifier.loadRecentMessages();
  }

  /// Generates a UUID v4 string (random-based).
  /// Format: xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx
  /// where y is one of 8, 9, a, b.
  String _generateUuidV4() {
    final random = Random.secure();
    final bytes = List<int>.generate(16, (_) => random.nextInt(256));

    // Set version 4 (0100 in bits 6-7 of byte 6)
    bytes[6] = (bytes[6] & 0x0F) | 0x40;
    // Set variant (10xx in bits 6-7 of byte 8)
    bytes[8] = (bytes[8] & 0x3F) | 0x80;

    // Format as UUID string
    final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).toList();
    return '${hex[0]}${hex[1]}${hex[2]}${hex[3]}-'
        '${hex[4]}${hex[5]}-'
        '${hex[6]}${hex[7]}-'
        '${hex[8]}${hex[9]}-'
        '${hex[10]}${hex[11]}${hex[12]}${hex[13]}${hex[14]}${hex[15]}';
  }

  /// Creates a configured Dio instance with auth token.
  Dio _createDio() {
    final authState = _ref.read(authProvider);
    final token = authState.token;

    return Dio(BaseOptions(
      baseUrl: ApiConfig.baseUrl,
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 15),
      headers: {
        'Content-Type': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      },
    ));
  }

  /// Extracts a user-friendly error message from a DioException.
  String _extractDioError(DioException e) {
    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.receiveTimeout) {
      return 'Timeout: servidor não respondeu';
    }
    if (e.type == DioExceptionType.receiveTimeout) {
      return 'Busca excedeu o tempo limite';
    }
    if (e.response?.data is Map) {
      return (e.response!.data as Map)['message'] as String? ??
          'Erro de conexão';
    }
    return 'Erro de conexão: ${e.message}';
  }
}
