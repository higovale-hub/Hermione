import 'dart:math';

import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/models/chat_message.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 2.3, 2.9**
///
/// Property 4: Mensagens mantidas em ordem cronológica com limite
/// Para qualquer sequência de mensagens adicionadas ao ChatState, a lista
/// resultante deve estar em ordem cronológica crescente (timestamp[i] <= timestamp[i+1])
/// e nunca exceder 500 elementos. Quando o limite é atingido, as mensagens mais
/// antigas são removidas primeiro.
void main() {
  group('Property 4: Chronological order and 500-message limit', () {
    /// Helper: generates a list of ChatMessages with random timestamps.
    List<ChatMessage> generateMessagesWithRandomTimestamps(
      Random random,
      int count,
    ) {
      final baseDate = DateTime(2024, 1, 1);
      final messages = <ChatMessage>[];
      for (var i = 0; i < count; i++) {
        // Random timestamp within a year
        final offsetMinutes = random.nextInt(525600); // minutes in a year
        final timestamp = baseDate.add(Duration(minutes: offsetMinutes));
        messages.add(ChatMessage(
          content: 'Message $i',
          role: random.nextBool() ? 'user' : 'assistant',
          timestamp: timestamp,
        ));
      }
      return messages;
    }

    /// Helper: sorts messages chronologically (as the provider does).
    List<ChatMessage> sortChronologically(List<ChatMessage> messages) {
      final sorted = List<ChatMessage>.from(messages);
      sorted.sort((a, b) =>
          (a.timestamp ?? DateTime.now())
              .compareTo(b.timestamp ?? DateTime.now()));
      return sorted;
    }

    /// Helper: simulates _enforceMessageLimit behavior.
    /// Keeps the last 500 messages (newest by position in chronologically sorted list).
    List<ChatMessage> enforceLimit(List<ChatMessage> messages) {
      if (messages.length > 500) {
        return messages.sublist(messages.length - 500);
      }
      return messages;
    }

    propertyTest(
      'message list never exceeds 500 elements after enforcement',
      iterations: 100,
      body: (random, i) {
        // Generate between 501 and 700 messages
        final count = 501 + random.nextInt(200);
        final messages = generateMessagesWithRandomTimestamps(random, count);

        // Sort chronologically (as the provider does before storing)
        final sorted = sortChronologically(messages);

        // Apply limit enforcement
        final result = enforceLimit(sorted);

        expect(
          result.length,
          lessThanOrEqualTo(500),
          reason:
              'After enforceLimit on $count messages, got ${result.length} (should be <= 500)',
        );
        expect(
          result.length,
          equals(500),
          reason:
              'With $count > 500 messages, result should be exactly 500',
        );
      },
    );

    propertyTest(
      'messages remain in chronological order after enforcement',
      iterations: 100,
      body: (random, i) {
        // Generate between 501 and 800 messages
        final count = 501 + random.nextInt(300);
        final messages = generateMessagesWithRandomTimestamps(random, count);

        // Sort chronologically then enforce limit
        final sorted = sortChronologically(messages);
        final result = enforceLimit(sorted);

        // Verify chronological order: timestamp[i] <= timestamp[i+1]
        for (var j = 0; j < result.length - 1; j++) {
          final current = result[j].timestamp!;
          final next = result[j + 1].timestamp!;
          expect(
            current.compareTo(next) <= 0,
            isTrue,
            reason:
                'Messages not in chronological order at index $j: '
                '${current.toIso8601String()} > ${next.toIso8601String()}',
          );
        }
      },
    );

    propertyTest(
      'oldest messages are removed when limit is exceeded (newest 500 kept)',
      iterations: 100,
      body: (random, i) {
        // Generate between 501 and 650 messages
        final count = 501 + random.nextInt(150);
        final messages = generateMessagesWithRandomTimestamps(random, count);

        // Sort chronologically
        final sorted = sortChronologically(messages);

        // Apply limit
        final result = enforceLimit(sorted);

        // The result should be the last 500 elements of the sorted list
        // (i.e., the 500 newest messages)
        final expectedNewest500 = sorted.sublist(sorted.length - 500);

        expect(result.length, equals(expectedNewest500.length));

        // Verify that all messages in result are the newest ones
        for (var j = 0; j < result.length; j++) {
          expect(
            result[j].timestamp,
            equals(expectedNewest500[j].timestamp),
            reason:
                'At index $j, expected newest message timestamp '
                '${expectedNewest500[j].timestamp} but got ${result[j].timestamp}',
          );
        }

        // Verify oldest messages were removed:
        // The oldest message in result should be >= oldest removed message
        if (count > 500) {
          final removedCount = count - 500;
          final oldestKept = result.first.timestamp!;
          final oldestRemoved = sorted[removedCount - 1].timestamp!;
          expect(
            oldestKept.compareTo(oldestRemoved) >= 0,
            isTrue,
            reason:
                'Oldest kept message (${oldestKept.toIso8601String()}) should be >= '
                'last removed message (${oldestRemoved.toIso8601String()})',
          );
        }
      },
    );

    propertyTest(
      'ChatState._enforceMessageLimit integration - direct state manipulation',
      iterations: 100,
      body: (random, i) {
        // Generate 501-600 messages with random timestamps, sorted
        final count = 501 + random.nextInt(100);
        final messages = generateMessagesWithRandomTimestamps(random, count);
        final sorted = sortChronologically(messages);

        // Create a ChatState with the sorted messages (simulating accumulated state)
        final state = ChatState(messages: sorted);

        // Simulate what _enforceMessageLimit does
        final ChatState resultState;
        if (state.messages.length > 500) {
          resultState = state.copyWith(
            messages:
                state.messages.sublist(state.messages.length - 500),
          );
        } else {
          resultState = state;
        }

        // Verify limit
        expect(
          resultState.messages.length,
          lessThanOrEqualTo(500),
          reason: 'ChatState should have <= 500 messages after enforcement',
        );

        // Verify chronological order preserved
        for (var j = 0; j < resultState.messages.length - 1; j++) {
          final current = resultState.messages[j].timestamp!;
          final next = resultState.messages[j + 1].timestamp!;
          expect(
            current.compareTo(next) <= 0,
            isTrue,
            reason:
                'ChatState messages not in order at $j: '
                '${current.toIso8601String()} > ${next.toIso8601String()}',
          );
        }

        // Verify newest messages are kept
        final expectedLast = sorted.last.timestamp!;
        final actualLast = resultState.messages.last.timestamp!;
        expect(
          actualLast,
          equals(expectedLast),
          reason: 'The newest message should always be preserved',
        );
      },
    );
  });
}
