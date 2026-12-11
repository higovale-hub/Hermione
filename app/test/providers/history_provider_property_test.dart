import 'dart:math';

import 'package:flutter_test/flutter_test.dart';

import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 8.4**
///
/// Property 19: IDs de conversa únicos
/// Para qualquer número de conversas criadas, cada conversation_id gerado deve
/// ser único. A interseção entre quaisquer dois IDs gerados deve ser vazia
/// (UUID v4 collision resistance).
void main() {
  group('Property 19: Unique conversation IDs (UUID v4)', () {
    /// UUID v4 regex: xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx
    /// where y is one of 8, 9, a, b.
    final uuidV4Regex = RegExp(
      r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
    );

    /// Replicates the UUID v4 generation logic from HistoryNotifier._generateUuidV4()
    /// to test the algorithm directly without needing a full ProviderContainer.
    String generateUuidV4(Random random) {
      final bytes = List<int>.generate(16, (_) => random.nextInt(256));

      // Set version 4 (0100 in bits 6-7 of byte 6)
      bytes[6] = (bytes[6] & 0x0F) | 0x40;
      // Set variant (10xx in bits 6-7 of byte 8)
      bytes[8] = (bytes[8] & 0x3F) | 0x80;

      // Format as UUID string
      final hex =
          bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).toList();
      return '${hex[0]}${hex[1]}${hex[2]}${hex[3]}-'
          '${hex[4]}${hex[5]}-'
          '${hex[6]}${hex[7]}-'
          '${hex[8]}${hex[9]}-'
          '${hex[10]}${hex[11]}${hex[12]}${hex[13]}${hex[14]}${hex[15]}';
    }

    propertyTest(
      'all generated conversation IDs are unique (no duplicates)',
      iterations: 100,
      body: (random, i) {
        // Generate between 50 and 200 IDs per iteration
        final count = 50 + random.nextInt(151);
        final ids = <String>[];

        for (var j = 0; j < count; j++) {
          ids.add(generateUuidV4(random));
        }

        // Verify all IDs are unique using a Set
        final uniqueIds = ids.toSet();
        expect(
          uniqueIds.length,
          equals(ids.length),
          reason:
              'Generated $count IDs but only ${uniqueIds.length} are unique '
              '(iteration $i). Duplicates found.',
        );
      },
    );

    propertyTest(
      'all generated IDs conform to UUID v4 format',
      iterations: 100,
      body: (random, i) {
        // Generate between 50 and 200 IDs per iteration
        final count = 50 + random.nextInt(151);

        for (var j = 0; j < count; j++) {
          final id = generateUuidV4(random);

          expect(
            uuidV4Regex.hasMatch(id),
            isTrue,
            reason:
                'ID "$id" does not match UUID v4 format '
                '(iteration $i, index $j)',
          );
        }
      },
    );

    propertyTest(
      'IDs from helper generateUniqueConversationIds are all unique',
      iterations: 100,
      body: (random, i) {
        // Generate between 50 and 200 IDs using the helper
        final count = 50 + random.nextInt(151);
        final ids = generateUniqueConversationIds(random, count);

        expect(
          ids.length,
          equals(count),
          reason:
              'Expected $count unique IDs but got ${ids.length} '
              '(iteration $i)',
        );

        // Verify uniqueness
        final uniqueIds = ids.toSet();
        expect(
          uniqueIds.length,
          equals(ids.length),
          reason:
              'Generated $count IDs via helper but only '
              '${uniqueIds.length} are unique (iteration $i)',
        );
      },
    );

    propertyTest(
      'IDs from helper all conform to UUID v4 format (version nibble = 4)',
      iterations: 100,
      body: (random, i) {
        final count = 50 + random.nextInt(151);
        final ids = generateUniqueConversationIds(random, count);

        for (var j = 0; j < ids.length; j++) {
          final id = ids[j];

          // Check overall format: 8-4-4-4-12 hex chars
          expect(
            id.length,
            equals(36),
            reason:
                'UUID "$id" has length ${id.length}, expected 36 '
                '(iteration $i, index $j)',
          );

          // Check version nibble is '4' (13th character)
          expect(
            id[14],
            equals('4'),
            reason:
                'UUID "$id" version nibble is "${id[14]}", expected "4" '
                '(iteration $i, index $j)',
          );
        }
      },
    );

    propertyTest(
      'no collisions across separate batches of generated IDs',
      iterations: 100,
      body: (random, i) {
        // Generate two separate batches and ensure no overlap
        final count1 = 50 + random.nextInt(76); // 50-125
        final count2 = 50 + random.nextInt(76); // 50-125

        final batch1 = <String>[];
        final batch2 = <String>[];

        for (var j = 0; j < count1; j++) {
          batch1.add(generateUuidV4(random));
        }
        for (var j = 0; j < count2; j++) {
          batch2.add(generateUuidV4(random));
        }

        // Verify no intersection between batches
        final set1 = batch1.toSet();
        final set2 = batch2.toSet();
        final intersection = set1.intersection(set2);

        expect(
          intersection.isEmpty,
          isTrue,
          reason:
              'Found ${intersection.length} collision(s) between batch1 '
              '($count1 IDs) and batch2 ($count2 IDs) at iteration $i: '
              '${intersection.take(3)}',
        );
      },
    );
  });
}
