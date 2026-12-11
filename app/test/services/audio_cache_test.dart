import 'dart:math';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/services/audio_cache_manager.dart';
import '../helpers/property_test_helper.dart';

/// Generates a random Uint8List of audio data with size between [minBytes] and [maxBytes].
Uint8List _generateRandomAudioData(Random random, {int minBytes = 1024, int maxBytes = 5 * 1024 * 1024}) {
  final size = random.nextInt(maxBytes - minBytes + 1) + minBytes;
  return Uint8List.fromList(List.generate(size, (_) => random.nextInt(256)));
}

/// Generates a unique cache key for a given iteration and index.
String _generateCacheKey(int iteration, int index) {
  return 'audio_${iteration}_$index';
}

void main() {
  /// **Validates: Requirements 11.4**
  group('Property 22: Cache de áudio limitado a 50MB', () {
    propertyTest(
      'Para qualquer sequência de inserções de áudio aleatórias (1KB-5MB), currentSizeBytes nunca excede maxCacheSizeBytes',
      body: (random, i) {
        final cache = AudioCacheManager();
        final insertCount = random.nextInt(20) + 5; // 5-24 insertions per iteration

        for (var j = 0; j < insertCount; j++) {
          final audioData = _generateRandomAudioData(random);
          final key = _generateCacheKey(i, j);

          cache.put(key, audioData);

          // After every insertion, verify the invariant holds
          expect(
            cache.currentSizeBytes,
            lessThanOrEqualTo(AudioCacheManager.maxCacheSizeBytes),
            reason: 'Cache size ${cache.currentSizeBytes} exceeded limit '
                '${AudioCacheManager.maxCacheSizeBytes} after inserting entry $j '
                '(size: ${audioData.length}) at iteration $i',
          );
        }
      },
    );

    propertyTest(
      'Após inserir dados que excederiam o limite, eviction LRU garante que o total permanece sob 50MB',
      body: (random, i) {
        final cache = AudioCacheManager();

        // First, fill the cache close to the limit
        final fillSize = random.nextInt(20 * 1024 * 1024) + 30 * 1024 * 1024; // 30-50MB
        final fillData = Uint8List(fillSize > AudioCacheManager.maxCacheSizeBytes
            ? AudioCacheManager.maxCacheSizeBytes - 1024
            : fillSize);
        cache.put(_generateCacheKey(i, 0), fillData);

        // Now insert additional entries that would push past the limit
        final overflowCount = random.nextInt(10) + 3; // 3-12 additional entries
        for (var j = 1; j <= overflowCount; j++) {
          final audioData = _generateRandomAudioData(random, minBytes: 1024, maxBytes: 5 * 1024 * 1024);
          cache.put(_generateCacheKey(i, j), audioData);

          // Invariant: cache never exceeds the limit
          expect(
            cache.currentSizeBytes,
            lessThanOrEqualTo(AudioCacheManager.maxCacheSizeBytes),
            reason: 'Cache exceeded 50MB limit after LRU eviction at iteration $i, insertion $j. '
                'Current size: ${cache.currentSizeBytes}',
          );
        }
      },
    );

    propertyTest(
      'O tamanho total reportado é sempre igual à soma dos tamanhos de todas as entradas no cache',
      body: (random, i) {
        final cache = AudioCacheManager();
        final insertCount = random.nextInt(15) + 5; // 5-19 insertions
        final trackedKeys = <String>[];
        final trackedSizes = <String, int>{};

        for (var j = 0; j < insertCount; j++) {
          final audioData = _generateRandomAudioData(random, minBytes: 1024, maxBytes: 2 * 1024 * 1024);
          final key = _generateCacheKey(i, j);

          cache.put(key, audioData);
          trackedKeys.add(key);
          trackedSizes[key] = audioData.length;
        }

        // Calculate the expected total by summing sizes of entries still in cache
        var expectedSize = 0;
        for (final key in trackedKeys) {
          if (cache.containsKey(key)) {
            expectedSize += trackedSizes[key]!;
          }
        }

        expect(
          cache.currentSizeBytes,
          equals(expectedSize),
          reason: 'currentSizeBytes (${cache.currentSizeBytes}) does not equal '
              'sum of cached entries ($expectedSize) at iteration $i',
        );
      },
    );
  });
}
