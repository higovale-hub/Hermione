import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../helpers/personality_mode_helper.dart';
import '../models/conversation.dart';
import '../providers/history_provider.dart';
import 'chat_screen.dart';

/// History screen displaying paginated conversation list with search,
/// infinite scroll, and new conversation creation.
///
/// Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5
class HistoryScreen extends ConsumerStatefulWidget {
  const HistoryScreen({super.key});

  @override
  ConsumerState<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends ConsumerState<HistoryScreen> {
  final _scrollController = ScrollController();
  final _searchController = TextEditingController();
  Timer? _debounceTimer;

  @override
  void initState() {
    super.initState();
    _scrollController.addListener(_onScroll);
    // Load initial conversations
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ref.read(historyProvider.notifier).loadConversations(page: 1);
    });
  }

  @override
  void dispose() {
    _scrollController.removeListener(_onScroll);
    _scrollController.dispose();
    _searchController.dispose();
    _debounceTimer?.cancel();
    super.dispose();
  }

  /// Infinite scroll: load next page when near the bottom.
  void _onScroll() {
    if (_scrollController.position.pixels >=
        _scrollController.position.maxScrollExtent - 200) {
      final state = ref.read(historyProvider);
      if (!state.isLoading && state.hasMore && state.searchQuery == null) {
        ref.read(historyProvider.notifier).loadNextPage();
      }
    }
  }

  /// Debounced search handler (300ms delay, min 2 chars).
  void _onSearchChanged(String query) {
    _debounceTimer?.cancel();
    _debounceTimer = Timer(const Duration(milliseconds: 300), () {
      final trimmed = query.trim();
      if (trimmed.length >= 2) {
        ref.read(historyProvider.notifier).searchConversations(trimmed);
      } else {
        ref.read(historyProvider.notifier).clearSearch();
      }
    });
  }

  /// Clears search field and results.
  void _clearSearch() {
    _searchController.clear();
    ref.read(historyProvider.notifier).clearSearch();
  }

  /// Creates a new conversation and navigates to chat.
  Future<void> _createNewConversation() async {
    await ref.read(historyProvider.notifier).createNewConversation();
    if (mounted) {
      Navigator.of(context).push(
        MaterialPageRoute(builder: (_) => const ChatScreen()),
      );
    }
  }

  /// Selects an existing conversation and navigates to chat.
  Future<void> _selectConversation(Conversation conversation) async {
    await ref
        .read(historyProvider.notifier)
        .selectConversation(conversation.id);
    if (mounted) {
      Navigator.of(context).push(
        MaterialPageRoute(builder: (_) => const ChatScreen()),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(historyProvider);
    final isSearching =
        state.searchQuery != null && state.searchQuery!.isNotEmpty;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Histórico'),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(56),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: TextField(
              controller: _searchController,
              onChanged: _onSearchChanged,
              decoration: InputDecoration(
                hintText: 'Buscar conversas (mín. 2 caracteres)...',
                hintStyle: TextStyle(color: Colors.grey.shade500),
                prefixIcon:
                    Icon(Icons.search, color: Colors.grey.shade400),
                suffixIcon: _searchController.text.isNotEmpty
                    ? IconButton(
                        icon: Icon(Icons.clear, color: Colors.grey.shade400),
                        onPressed: _clearSearch,
                      )
                    : null,
                filled: true,
                fillColor: Theme.of(context)
                    .colorScheme
                    .surfaceContainerHighest
                    .withOpacity(0.5),
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(24),
                  borderSide: BorderSide.none,
                ),
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 10,
                ),
              ),
            ),
          ),
        ),
      ),
      body: _buildBody(state, isSearching),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _createNewConversation,
        icon: const Icon(Icons.add),
        label: const Text('Nova Conversa'),
        backgroundColor: Colors.teal,
        foregroundColor: Colors.white,
      ),
    );
  }

  Widget _buildBody(HistoryState state, bool isSearching) {
    // Error state with retry
    if (state.error != null && state.conversations.isEmpty && !isSearching) {
      return _buildErrorState(state.error!);
    }

    // Determine which list to show
    final conversations =
        isSearching ? (state.searchResults ?? []) : state.conversations;

    // Loading state (initial load)
    if (state.isLoading && conversations.isEmpty) {
      return const Center(
        child: CircularProgressIndicator(color: Colors.tealAccent),
      );
    }

    // Empty state
    if (conversations.isEmpty && !state.isLoading) {
      if (isSearching) {
        return _buildEmptySearchState(state.searchQuery!);
      }
      return _buildEmptyState();
    }

    // Conversation list with infinite scroll
    return ListView.builder(
      controller: _scrollController,
      padding: const EdgeInsets.only(bottom: 80), // Space for FAB
      itemCount: conversations.length + (state.isLoading && !isSearching ? 1 : 0),
      itemBuilder: (context, index) {
        // Loading indicator at the bottom during pagination
        if (index == conversations.length) {
          return const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: Center(
              child: CircularProgressIndicator(color: Colors.tealAccent),
            ),
          );
        }

        final conversation = conversations[index];
        return _ConversationTile(
          conversation: conversation,
          searchQuery: isSearching ? state.searchQuery : null,
          onTap: () => _selectConversation(conversation),
        );
      },
    );
  }

  /// Error state with retry button.
  /// Validates: Requirements 8.5
  Widget _buildErrorState(String error) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(
              Icons.cloud_off,
              size: 64,
              color: Colors.grey.shade600,
            ),
            const SizedBox(height: 16),
            Text(
              error,
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 16,
                color: Colors.grey.shade400,
              ),
            ),
            const SizedBox(height: 24),
            ElevatedButton.icon(
              onPressed: () {
                ref
                    .read(historyProvider.notifier)
                    .loadConversations(page: 1, force: true);
              },
              icon: const Icon(Icons.refresh),
              label: const Text('Tentar novamente'),
            ),
          ],
        ),
      ),
    );
  }

  /// Empty state when no conversations exist.
  Widget _buildEmptyState() {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(
            Icons.chat_bubble_outline,
            size: 64,
            color: Colors.grey.shade600,
          ),
          const SizedBox(height: 16),
          Text(
            'Nenhuma conversa ainda',
            style: TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w500,
              color: Colors.grey.shade400,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'Toque em "Nova Conversa" para começar',
            style: TextStyle(fontSize: 14, color: Colors.grey.shade500),
          ),
        ],
      ),
    );
  }

  /// Empty search results state.
  Widget _buildEmptySearchState(String query) {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(
            Icons.search_off,
            size: 64,
            color: Colors.grey.shade600,
          ),
          const SizedBox(height: 16),
          Text(
            'Nenhum resultado para "$query"',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 16,
              color: Colors.grey.shade400,
            ),
          ),
        ],
      ),
    );
  }
}

/// A single conversation tile in the history list.
/// Shows title, preview (100 chars), date/time, and personality mode emoji.
class _ConversationTile extends StatelessWidget {
  const _ConversationTile({
    required this.conversation,
    required this.onTap,
    this.searchQuery,
  });

  final Conversation conversation;
  final VoidCallback onTap;
  final String? searchQuery;

  @override
  Widget build(BuildContext context) {
    final title = conversation.title ?? 'Conversa sem título';
    final preview = conversation.displayPreview;
    final modeDisplay = conversation.lastPersonalityMode != null
        ? getPersonalityModeDisplay(conversation.lastPersonalityMode!)
        : null;

    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      leading: CircleAvatar(
        backgroundColor: Colors.teal.withOpacity(0.2),
        child: Text(
          modeDisplay?.emoji ?? '💬',
          style: const TextStyle(fontSize: 18),
        ),
      ),
      title: Row(
        children: [
          Expanded(
            child: searchQuery != null
                ? _buildHighlightedText(title, searchQuery!, context,
                    style: const TextStyle(
                      fontWeight: FontWeight.w600,
                      fontSize: 15,
                    ))
                : Text(
                    title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontWeight: FontWeight.w600,
                      fontSize: 15,
                    ),
                  ),
          ),
          if (modeDisplay != null)
            Padding(
              padding: const EdgeInsets.only(left: 8),
              child: Text(
                modeDisplay.emoji,
                style: const TextStyle(fontSize: 14),
              ),
            ),
        ],
      ),
      subtitle: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (preview != null) ...[
            const SizedBox(height: 4),
            searchQuery != null
                ? _buildHighlightedText(preview, searchQuery!, context,
                    style: TextStyle(
                      fontSize: 13,
                      color: Colors.grey.shade400,
                    ))
                : Text(
                    preview,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 13,
                      color: Colors.grey.shade400,
                    ),
                  ),
          ],
          const SizedBox(height: 4),
          Text(
            _formatDateTime(conversation.updatedAt),
            style: TextStyle(
              fontSize: 11,
              color: Colors.grey.shade500,
            ),
          ),
        ],
      ),
      onTap: onTap,
    );
  }

  /// Formats a DateTime for display in the tile.
  String _formatDateTime(DateTime dateTime) {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final conversationDay =
        DateTime(dateTime.year, dateTime.month, dateTime.day);

    final hour = dateTime.hour.toString().padLeft(2, '0');
    final minute = dateTime.minute.toString().padLeft(2, '0');
    final time = '$hour:$minute';

    if (conversationDay == today) {
      return 'Hoje, $time';
    }

    final yesterday = today.subtract(const Duration(days: 1));
    if (conversationDay == yesterday) {
      return 'Ontem, $time';
    }

    final day = dateTime.day.toString().padLeft(2, '0');
    final month = dateTime.month.toString().padLeft(2, '0');
    final year = dateTime.year;
    return '$day/$month/$year, $time';
  }

  /// Builds text with highlighted search matches.
  /// Validates: Requirements 8.3 (highlighting search results)
  Widget _buildHighlightedText(
    String text,
    String query,
    BuildContext context, {
    TextStyle? style,
  }) {
    final lowerText = text.toLowerCase();
    final lowerQuery = query.toLowerCase();
    final spans = <TextSpan>[];

    int start = 0;
    int index = lowerText.indexOf(lowerQuery, start);

    while (index != -1) {
      // Add text before match
      if (index > start) {
        spans.add(TextSpan(
          text: text.substring(start, index),
          style: style,
        ));
      }
      // Add highlighted match
      spans.add(TextSpan(
        text: text.substring(index, index + query.length),
        style: (style ?? const TextStyle()).copyWith(
          backgroundColor: Colors.tealAccent.withOpacity(0.3),
          color: Colors.tealAccent,
          fontWeight: FontWeight.w600,
        ),
      ));
      start = index + query.length;
      index = lowerText.indexOf(lowerQuery, start);
    }

    // Add remaining text
    if (start < text.length) {
      spans.add(TextSpan(
        text: text.substring(start),
        style: style,
      ));
    }

    return RichText(
      text: TextSpan(children: spans),
      maxLines: 2,
      overflow: TextOverflow.ellipsis,
    );
  }
}
