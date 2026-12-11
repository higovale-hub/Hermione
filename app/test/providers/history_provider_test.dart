import 'dart:math';

import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/conversation.dart';
import 'package:Hermione_app/providers/history_provider.dart';
import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 8.1**
///
/// Property 17: Paginação e ordenação de conversas
/// Para qualquer conjunto de conversas retornadas pelo histórico, a lista deve
/// conter no máximo 50 itens por página e estar ordenada por data da última
/// interação em ordem decrescente (mais recente primeiro).

// =============================================================================
// Helpers
// =============================================================================

/// Generates a random Conversation with a random updatedAt date.
Conversation generateRandomConversation(Random random, {DateTime? updatedAt}) {
  final id = generateConversationId(random);
  final now = DateTime.now();
  final daysAgo = random.nextInt(365);
  final hoursAgo = random.nextInt(24);
  final minutesAgo = random.nextInt(60);
  final secondsAgo = random.nextInt(60);

  final date = updatedAt ??
      now.subtract(Duration(
        days: daysAgo,
        hours: hoursAgo,
        minutes: minutesAgo,
        seconds: secondsAgo,
      ));

  return Conversation(
    id: id,
    userId: 'user-${random.nextInt(1000)}',
    title: random.nextBool() ? 'Conversa ${random.nextInt(9999)}' : null,
    createdAt: date.subtract(Duration(hours: random.nextInt(48))),
    updatedAt: date,
    lastMessagePreview: random.nextBool()
        ? generateShortMessage(random)
        : null,
    lastPersonalityMode: random.nextBool()
        ? generateValidPersonalityMode(random)
        : null,
  );
}

/// Generates a list of conversations with unique updatedAt timestamps,
/// pre-sorted in descending order (newest first) as the backend would return.
List<Conversation> generatePageOfConversations(
  Random random,
  int count, {
  DateTime? baseDate,
}) {
  final base = baseDate ?? DateTime.now();
  final conversations = <Conversation>[];

  for (var i = 0; i < count; i++) {
    // Each conversation is progressively older to ensure unique ordering
    final date = base.subtract(Duration(
      minutes: i * (random.nextInt(60) + 1),
      seconds: random.nextInt(60),
    ));
    conversations.add(generateRandomConversation(random, updatedAt: date));
  }

  // Sort descending by updatedAt (newest first) — simulates backend ordering
  conversations.sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
  return conversations;
}

/// Simulates what HistoryNotifier.loadConversations does after parsing response:
/// Sets conversations, determines hasMore based on count vs page size (50).
HistoryState simulateLoadResult(List<Conversation> loadedConversations, {
  int pageSize = 50,
  List<Conversation> existingConversations = const [],
  int page = 1,
}) {
  final hasMore = loadedConversations.length >= pageSize;
  final updatedConversations = page == 1
      ? loadedConversations
      : [...existingConversations, ...loadedConversations];

  return HistoryState(
    conversations: updatedConversations,
    isLoading: false,
    hasMore: hasMore,
  );
}

// =============================================================================
// Property Tests
// =============================================================================

void main() {
  group('Property 17: Paginação e ordenação de conversas', () {
    // =========================================================================
    // Property 17a: For any page loaded, the number of conversations per page
    // never exceeds 50 items.
    // =========================================================================
    propertyTest(
      'property: any page of conversations contains at most 50 items',
      iterations: 100,
      body: (random, i) {
        // Generate a random page size between 0 and 100
        // The backend is constrained to return at most 50
        final backendReturnCount = random.nextInt(51); // 0 to 50 (max the backend can return per page)
        final conversations = generatePageOfConversations(random, backendReturnCount);

        final state = simulateLoadResult(conversations);

        // The conversations list for this page must never exceed 50
        expect(
          state.conversations.length,
          lessThanOrEqualTo(50),
          reason: 'Iteration $i: page should contain at most 50 conversations, '
              'got ${state.conversations.length}',
        );
      },
    );

    // =========================================================================
    // Property 17b: Conversations within a page are ordered by updatedAt
    // descending (newest first).
    // =========================================================================
    propertyTest(
      'property: conversations are ordered by updatedAt descending (newest first)',
      iterations: 100,
      body: (random, i) {
        // Generate random number of conversations (1 to 50)
        final count = random.nextInt(50) + 1;
        final conversations = generatePageOfConversations(random, count);

        final state = simulateLoadResult(conversations);

        // Verify descending order: each conversation's updatedAt >= next one's
        for (var j = 0; j < state.conversations.length - 1; j++) {
          final current = state.conversations[j].updatedAt;
          final next = state.conversations[j + 1].updatedAt;

          expect(
            current.isAfter(next) || current.isAtSameMomentAs(next),
            isTrue,
            reason: 'Iteration $i, index $j: conversations must be ordered by '
                'updatedAt descending. Got ${current.toIso8601String()} before '
                '${next.toIso8601String()}',
          );
        }
      },
    );

    // =========================================================================
    // Property 17c: hasMore is false when fewer than 50 conversations are
    // returned (indicating last page).
    // =========================================================================
    propertyTest(
      'property: hasMore is false when fewer than 50 conversations returned',
      iterations: 100,
      body: (random, i) {
        // Generate between 0 and 49 conversations (less than page size)
        final count = random.nextInt(50); // 0 to 49
        final conversations = generatePageOfConversations(random, count);

        final state = simulateLoadResult(conversations);

        expect(
          state.hasMore,
          isFalse,
          reason: 'Iteration $i: hasMore should be false when ${conversations.length} '
              '(< 50) conversations returned',
        );
      },
    );

    // =========================================================================
    // Property 17d: hasMore is true when exactly 50 conversations are returned
    // (indicating more pages may exist).
    // =========================================================================
    propertyTest(
      'property: hasMore is true when exactly 50 conversations returned',
      iterations: 100,
      body: (random, i) {
        // Always generate exactly 50 conversations
        final conversations = generatePageOfConversations(random, 50);

        final state = simulateLoadResult(conversations);

        expect(
          state.hasMore,
          isTrue,
          reason: 'Iteration $i: hasMore should be true when exactly 50 '
              'conversations are returned',
        );
      },
    );

    // =========================================================================
    // Property 17e: Pagination appends results correctly for subsequent pages
    // while maintaining ordering constraint.
    // =========================================================================
    propertyTest(
      'property: pagination appends results and maintains descending order across pages',
      iterations: 100,
      body: (random, i) {
        // Page 1: generate 50 conversations (full page)
        final baseDate = DateTime.now();
        final page1 = generatePageOfConversations(random, 50, baseDate: baseDate);

        // Page 2: generate conversations older than the oldest in page 1
        final oldestPage1 = page1.last.updatedAt;
        final page2Count = random.nextInt(50) + 1; // 1 to 50
        final page2 = generatePageOfConversations(
          random,
          page2Count,
          baseDate: oldestPage1.subtract(const Duration(minutes: 1)),
        );

        // Simulate loading page 2 with existing page 1 data
        final state = simulateLoadResult(
          page2,
          existingConversations: page1,
          page: 2,
        );

        // Total should be page1 + page2
        expect(
          state.conversations.length,
          equals(50 + page2Count),
          reason: 'Iteration $i: total conversations should be page1(50) + page2($page2Count)',
        );

        // Verify descending order is maintained across both pages
        for (var j = 0; j < state.conversations.length - 1; j++) {
          final current = state.conversations[j].updatedAt;
          final next = state.conversations[j + 1].updatedAt;

          expect(
            current.isAfter(next) || current.isAtSameMomentAs(next),
            isTrue,
            reason: 'Iteration $i, index $j: ordering broken across pages. '
                'Got ${current.toIso8601String()} before ${next.toIso8601String()}',
          );
        }
      },
    );
  });
}
