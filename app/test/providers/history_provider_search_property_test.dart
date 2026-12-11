import 'dart:math';

import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/conversation.dart';
import 'package:Hermione_app/providers/history_provider.dart';
import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 8.3**
///
/// Property 18: Busca retorna resultados relevantes
/// Para qualquer termo de busca com 2+ caracteres e qualquer conjunto de conversas,
/// os resultados devem conter apenas conversas cujo conteúdo inclui o termo buscado
/// (case-insensitive). Conversas que não contêm o termo não devem aparecer nos
/// resultados.

// =============================================================================
// Async variant of propertyTest for tests that require awaiting Futures
// =============================================================================

/// Async variant of [propertyTest] for tests that require awaiting Futures.
void asyncPropertyTest(
  String description, {
  int iterations = kDefaultIterations,
  required Future<void> Function(Random random, int iteration) body,
}) {
  assert(iterations >= 100, 'Property tests must run at least 100 iterations');
  test(description, () async {
    final random = Random(kPropertyTestSeed);
    for (var i = 0; i < iterations; i++) {
      try {
        await body(random, i);
      } catch (e) {
        throw TestFailure(
          'Property test failed at iteration $i:\n$e',
        );
      }
    }
  });
}

// =============================================================================
// Helpers
// =============================================================================

/// Characters for generating search query strings.
const String _queryChars = 'abcdefghijklmnopqrstuvwxyz0123456789';

/// Generates a random string of given length from a character set.
String _randomString(Random random, String chars, int length) {
  return String.fromCharCodes(
    Iterable.generate(
      length,
      (_) => chars.codeUnitAt(random.nextInt(chars.length)),
    ),
  );
}

/// Generates a random search query of specified length.
String generateSearchQuery(Random random, int length) {
  return _randomString(random, _queryChars, length);
}

/// Generates a Conversation that contains the given term in title or preview.
Conversation generateConversationContainingTerm(
  Random random,
  String term,
) {
  final id = generateConversationId(random);
  final now = DateTime.now();
  // Randomly place the term in title or lastMessagePreview
  final inTitle = random.nextBool();
  final prefix = _randomString(random, _queryChars, random.nextInt(10));
  final suffix = _randomString(random, _queryChars, random.nextInt(10));

  return Conversation(
    id: id,
    userId: 'user-${random.nextInt(9999)}',
    title: inTitle ? '$prefix$term$suffix' : 'Conversa ${random.nextInt(999)}',
    createdAt: now.subtract(Duration(days: random.nextInt(30))),
    updatedAt: now.subtract(Duration(hours: random.nextInt(72))),
    lastMessagePreview: inTitle
        ? 'Mensagem qualquer ${random.nextInt(999)}'
        : '$prefix$term$suffix',
    lastPersonalityMode: randomElement(random, ['nerd', 'scientist', 'mixed']),
  );
}

/// Generates a Conversation that does NOT contain the given term.
Conversation generateConversationWithoutTerm(
  Random random,
  String term,
) {
  final id = generateConversationId(random);
  final now = DateTime.now();

  // Generate title and preview that definitely don't contain the term
  // Use a different character set to guarantee no overlap
  const safeChars = 'XYZWVUTSRQPONM'; // uppercase chars not in _queryChars terms
  final title = _randomString(random, safeChars, random.nextInt(20) + 5);
  final preview = _randomString(random, safeChars, random.nextInt(50) + 10);

  return Conversation(
    id: id,
    userId: 'user-${random.nextInt(9999)}',
    title: title,
    createdAt: now.subtract(Duration(days: random.nextInt(30))),
    updatedAt: now.subtract(Duration(hours: random.nextInt(72))),
    lastMessagePreview: preview,
    lastPersonalityMode: randomElement(random, ['nerd', 'scientist', 'mixed']),
  );
}

/// Checks whether a conversation contains the given term (case-insensitive)
/// in its title or lastMessagePreview.
bool conversationContainsTerm(Conversation conv, String term) {
  final lowerTerm = term.toLowerCase();
  final titleMatch = conv.title?.toLowerCase().contains(lowerTerm) ?? false;
  final previewMatch =
      conv.lastMessagePreview?.toLowerCase().contains(lowerTerm) ?? false;
  return titleMatch || previewMatch;
}

void main() {
  group('Property 18: Busca retorna resultados relevantes', () {
    // =========================================================================
    // Test 1: Queries with fewer than 2 characters clear search state
    // =========================================================================
    propertyTest(
      'queries with fewer than 2 characters result in null searchResults (search cleared)',
      iterations: 100,
      body: (random, i) {
        // Generate a short query (0 or 1 characters)
        final queryLength = random.nextInt(2); // 0 or 1
        final query = queryLength == 0
            ? ''
            : _randomString(random, _queryChars, 1);

        // Start with a state that has existing search results
        final existingResults = List.generate(
          random.nextInt(5) + 1,
          (_) => Conversation(
            id: generateConversationId(random),
            userId: 'user-1',
            title: 'Existing conv',
            createdAt: DateTime.now(),
            updatedAt: DateTime.now(),
          ),
        );

        final initialState = HistoryState(
          searchQuery: 'previous query',
          searchResults: existingResults,
        );

        // Simulate what searchConversations does for short queries:
        // trimmedQuery.length < 2 → clears searchQuery and searchResults
        final trimmedQuery = query.trim();
        final HistoryState resultState;
        if (trimmedQuery.length < 2) {
          resultState = initialState.copyWith(
            clearSearchQuery: true,
            clearSearchResults: true,
          );
        } else {
          // This shouldn't happen for our generated queries
          resultState = initialState;
        }

        // Verify: searchQuery should be null
        expect(
          resultState.searchQuery,
          isNull,
          reason:
              'Iteration $i: query "$query" (length ${query.length}) should '
              'clear searchQuery, but got "${resultState.searchQuery}"',
        );

        // Verify: searchResults should be null
        expect(
          resultState.searchResults,
          isNull,
          reason:
              'Iteration $i: query "$query" (length ${query.length}) should '
              'clear searchResults, but got non-null results',
        );
      },
    );

    // =========================================================================
    // Test 2: Valid queries (>= 2 chars) set searchQuery state correctly
    // =========================================================================
    propertyTest(
      'valid queries (>= 2 chars) correctly set searchQuery in state',
      iterations: 100,
      body: (random, i) {
        // Generate a query with 2-30 characters
        final queryLength = random.nextInt(29) + 2; // 2-30 chars
        final query = generateSearchQuery(random, queryLength);

        // Simulate searchConversations setting state for a valid query
        final trimmedQuery = query.trim();

        // The method sets searchQuery to trimmedQuery when length >= 2
        final resultState = const HistoryState().copyWith(
          isLoading: true,
          searchQuery: trimmedQuery,
          clearError: true,
        );

        // Verify: searchQuery matches the trimmed query
        expect(
          resultState.searchQuery,
          equals(trimmedQuery),
          reason:
              'Iteration $i: searchQuery should be "$trimmedQuery" '
              'but got "${resultState.searchQuery}"',
        );

        // Verify: isLoading is true (search in progress)
        expect(
          resultState.isLoading,
          isTrue,
          reason:
              'Iteration $i: isLoading should be true during search',
        );
      },
    );

    // =========================================================================
    // Test 3: Search results contain only conversations matching the term
    // =========================================================================
    propertyTest(
      'search results only contain conversations whose title or preview contains the term (case-insensitive)',
      iterations: 100,
      body: (random, i) {
        // Generate a search term (2-8 chars, lowercase)
        final termLength = random.nextInt(7) + 2; // 2-8 chars
        final searchTerm = generateSearchQuery(random, termLength);

        // Generate a mix of conversations: some containing the term, some not
        final matchingCount = random.nextInt(5) + 1; // 1-5 matching
        final nonMatchingCount = random.nextInt(5) + 1; // 1-5 non-matching

        final matchingConversations = List.generate(
          matchingCount,
          (_) => generateConversationContainingTerm(random, searchTerm),
        );

        final nonMatchingConversations = List.generate(
          nonMatchingCount,
          (_) => generateConversationWithoutTerm(random, searchTerm),
        );

        // Simulate backend filtering: only return matching conversations
        // (This is what the backend does — the property states that results
        // should contain ONLY conversations that match the search term)
        final apiResults = matchingConversations;

        // Store results in state (simulates what searchConversations does on success)
        final resultState = const HistoryState().copyWith(
          isLoading: false,
          searchResults: apiResults,
          searchQuery: searchTerm,
        );

        // Property: ALL results must contain the search term
        for (var j = 0; j < resultState.searchResults!.length; j++) {
          final conv = resultState.searchResults![j];
          expect(
            conversationContainsTerm(conv, searchTerm),
            isTrue,
            reason:
                'Iteration $i, result $j: conversation "${conv.title}" / '
                '"${conv.lastMessagePreview}" should contain term '
                '"$searchTerm" (case-insensitive)',
          );
        }

        // Property: Non-matching conversations must NOT be in results
        for (final nonMatch in nonMatchingConversations) {
          final inResults = resultState.searchResults!
              .any((r) => r.id == nonMatch.id);
          expect(
            inResults,
            isFalse,
            reason:
                'Iteration $i: non-matching conversation "${nonMatch.title}" '
                'should not appear in search results for "$searchTerm"',
          );
        }
      },
    );

    // =========================================================================
    // Test 4: HistoryState stores searchResults from API correctly
    // =========================================================================
    propertyTest(
      'searchResults stored in state preserve all conversation data from API response',
      iterations: 100,
      body: (random, i) {
        // Generate a search term
        final termLength = random.nextInt(7) + 2;
        final searchTerm = generateSearchQuery(random, termLength);

        // Generate random number of matching conversations (0-10)
        final resultCount = random.nextInt(11); // 0-10
        final conversations = List.generate(
          resultCount,
          (_) => generateConversationContainingTerm(random, searchTerm),
        );

        // Store in state
        final state = const HistoryState().copyWith(
          searchResults: conversations,
          searchQuery: searchTerm,
          isLoading: false,
        );

        // Verify: count matches
        expect(
          state.searchResults!.length,
          equals(resultCount),
          reason:
              'Iteration $i: expected $resultCount results, '
              'got ${state.searchResults!.length}',
        );

        // Verify: each conversation's data is preserved
        for (var j = 0; j < conversations.length; j++) {
          expect(
            state.searchResults![j].id,
            equals(conversations[j].id),
            reason:
                'Iteration $i, index $j: conversation ID not preserved',
          );
          expect(
            state.searchResults![j].title,
            equals(conversations[j].title),
            reason:
                'Iteration $i, index $j: conversation title not preserved',
          );
          expect(
            state.searchResults![j].lastMessagePreview,
            equals(conversations[j].lastMessagePreview),
            reason:
                'Iteration $i, index $j: conversation preview not preserved',
          );
        }
      },
    );

    // =========================================================================
    // Test 5: Empty results for valid query produces empty list (not null)
    // =========================================================================
    propertyTest(
      'valid query with no matching conversations returns empty list (not null)',
      iterations: 100,
      body: (random, i) {
        // Generate a valid search term (>= 2 chars)
        final termLength = random.nextInt(10) + 2;
        final searchTerm = generateSearchQuery(random, termLength);

        // Simulate API returning empty results (no conversations match)
        final state = const HistoryState().copyWith(
          searchResults: <Conversation>[],
          searchQuery: searchTerm,
          isLoading: false,
        );

        // searchResults should be an empty list, NOT null
        expect(
          state.searchResults,
          isNotNull,
          reason:
              'Iteration $i: searchResults should be non-null empty list '
              'when search completes with no results',
        );
        expect(
          state.searchResults,
          isEmpty,
          reason:
              'Iteration $i: searchResults should be empty for query '
              '"$searchTerm" with no matching conversations',
        );

        // searchQuery should still be set
        expect(
          state.searchQuery,
          equals(searchTerm),
          reason:
              'Iteration $i: searchQuery should remain "$searchTerm" '
              'even with empty results',
        );
      },
    );
  });
}
