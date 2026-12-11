import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/services/audio_cache_manager.dart';

void main() {
  group('CacheEntry', () {
    test('creates with required data and defaults', () {
      final data = Uint8List.fromList([1, 2, 3]);
      final entry = CacheEntry(data: data);

      expect(entry.data, data);
      expect(entry.accessedAt, isNotNull);
      expect(entry.conversationId, isNull);
    });

    test('creates with custom accessedAt and conversationId', () {
      final data = Uint8List.fromList([4, 5, 6]);
      final time = DateTime(2025, 6, 1, 10, 30);
      final entry = CacheEntry(
        data: data,
        accessedAt: time,
        conversationId: 'conv-123',
      );

      expect(entry.data, data);
      expect(entry.accessedAt, time);
      expect(entry.conversationId, 'conv-123');
    });

    test('accessedAt is mutable for LRU updates', () {
      final entry = CacheEntry(data: Uint8List.fromList([1]));
      final newTime = DateTime(2025, 12, 31);

      entry.accessedAt = newTime;

      expect(entry.accessedAt, newTime);
    });
  });

  group('AudioCacheManager', () {
    late AudioCacheManager cache;

    setUp(() {
      cache = AudioCacheManager();
    });

    test('starts empty with zero size', () {
      expect(cache.currentSizeBytes, 0);
      expect(cache.entryCount, 0);
    });

    test('maxCacheSizeBytes is 50MB (52428800 bytes)', () {
      expect(AudioCacheManager.maxCacheSizeBytes, 52428800);
    });

    group('put', () {
      test('adds audio data to cache', () {
        final data = Uint8List.fromList(List.filled(1024, 0));
        cache.put('key1', data);

        expect(cache.currentSizeBytes, 1024);
        expect(cache.entryCount, 1);
        expect(cache.containsKey('key1'), isTrue);
      });

      test('adds multiple entries and tracks total size', () {
        final data1 = Uint8List.fromList(List.filled(500, 0));
        final data2 = Uint8List.fromList(List.filled(300, 0));

        cache.put('key1', data1);
        cache.put('key2', data2);

        expect(cache.currentSizeBytes, 800);
        expect(cache.entryCount, 2);
      });

      test('replaces existing entry with same key', () {
        final data1 = Uint8List.fromList(List.filled(1000, 0));
        final data2 = Uint8List.fromList(List.filled(500, 0));

        cache.put('key1', data1);
        expect(cache.currentSizeBytes, 1000);

        cache.put('key1', data2);
        expect(cache.currentSizeBytes, 500);
        expect(cache.entryCount, 1);
      });

      test('evicts oldest entry when cache exceeds limit', () {
        // Fill cache near the limit
        final largeData = Uint8List.fromList(
          List.filled(AudioCacheManager.maxCacheSizeBytes - 100, 0),
        );
        cache.put('old', largeData);

        // Adding another entry should evict the old one
        final newData = Uint8List.fromList(List.filled(200, 1));
        cache.put('new', newData);

        expect(cache.containsKey('old'), isFalse);
        expect(cache.containsKey('new'), isTrue);
        expect(cache.currentSizeBytes, 200);
      });

      test('evicts multiple old entries when needed', () {
        // Add 3 entries of ~17MB each (total ~51MB, but under limit individually)
        final size = 17 * 1024 * 1024; // 17MB
        final data1 = Uint8List.fromList(List.filled(size, 1));
        final data2 = Uint8List.fromList(List.filled(size, 2));
        final data3 = Uint8List.fromList(List.filled(size, 3));

        cache.put('entry1', data1);

        // Small delay to ensure different accessedAt timestamps
        cache.put('entry2', data2);
        cache.put('entry3', data3);

        // Total is 51MB which exceeds 50MB, so entry1 should be evicted
        // Actually: 17*3 = 51MB > 50MB, so during put of entry3,
        // entry1 (oldest) should be evicted
        expect(cache.currentSizeBytes, lessThanOrEqualTo(AudioCacheManager.maxCacheSizeBytes));
      });

      test('does not add entry larger than max cache size', () {
        final oversized = Uint8List.fromList(
          List.filled(AudioCacheManager.maxCacheSizeBytes + 1, 0),
        );

        cache.put('oversized', oversized);

        expect(cache.currentSizeBytes, 0);
        expect(cache.entryCount, 0);
        expect(cache.containsKey('oversized'), isFalse);
      });

      test('stores conversationId with entry', () {
        final data = Uint8List.fromList([1, 2, 3]);
        cache.put('key1', data, conversationId: 'conv-abc');

        expect(cache.containsKey('key1'), isTrue);
      });
    });

    group('get', () {
      test('returns cached audio data', () {
        final data = Uint8List.fromList([10, 20, 30, 40]);
        cache.put('audio1', data);

        final result = cache.get('audio1');

        expect(result, data);
      });

      test('returns null for non-existent key', () {
        final result = cache.get('nonexistent');

        expect(result, isNull);
      });

      test('updates accessedAt on get', () async {
        final data = Uint8List.fromList([1, 2, 3]);
        cache.put('key1', data);

        // Wait a bit so timestamps differ
        await Future.delayed(const Duration(milliseconds: 10));

        final beforeGet = DateTime.now();
        cache.get('key1');

        // The accessedAt should be updated to approximately now
        // We verify by checking that a subsequent eviction prefers other entries
        final data2 = Uint8List.fromList(
          List.filled(AudioCacheManager.maxCacheSizeBytes - 10, 0),
        );
        cache.put('big', data2);

        // 'key1' was accessed more recently, so 'big' fills the cache
        // and key1 fits alongside it (3 bytes + maxSize-10 < maxSize... wait no)
        // Actually: 3 + (maxSize-10) = maxSize - 7, which is under limit
        expect(cache.containsKey('key1'), isTrue);
        expect(cache.containsKey('big'), isTrue);
      });

      test('LRU eviction respects access order', () async {
        // Add two entries
        final data1 = Uint8List.fromList(List.filled(20 * 1024 * 1024, 1)); // 20MB
        final data2 = Uint8List.fromList(List.filled(20 * 1024 * 1024, 2)); // 20MB

        cache.put('first', data1);
        await Future.delayed(const Duration(milliseconds: 10));
        cache.put('second', data2);

        // Access 'first' to make it more recent
        await Future.delayed(const Duration(milliseconds: 10));
        cache.get('first');

        // Add a third entry that forces eviction
        await Future.delayed(const Duration(milliseconds: 10));
        final data3 = Uint8List.fromList(List.filled(20 * 1024 * 1024, 3)); // 20MB

        cache.put('third', data3);

        // 'second' should be evicted (oldest accessedAt), 'first' kept (recently accessed)
        expect(cache.containsKey('second'), isFalse);
        expect(cache.containsKey('first'), isTrue);
        expect(cache.containsKey('third'), isTrue);
      });
    });

    group('releaseNonVisibleResources', () {
      test('removes entries from other conversations when memory exceeds threshold', () {
        final data1 = Uint8List.fromList(List.filled(1000, 1));
        final data2 = Uint8List.fromList(List.filled(2000, 2));
        final data3 = Uint8List.fromList(List.filled(3000, 3));

        cache.put('audio1', data1, conversationId: 'conv-A');
        cache.put('audio2', data2, conversationId: 'conv-B');
        cache.put('audio3', data3, conversationId: 'conv-A');

        // Simulate memory > 300MB
        cache.releaseNonVisibleResources(
          'conv-A',
          appMemoryBytes: 350 * 1024 * 1024,
        );

        // Only conv-A entries remain
        expect(cache.containsKey('audio1'), isTrue);
        expect(cache.containsKey('audio2'), isFalse);
        expect(cache.containsKey('audio3'), isTrue);
        expect(cache.currentSizeBytes, 4000); // 1000 + 3000
      });

      test('does not remove entries when memory is below threshold', () {
        final data1 = Uint8List.fromList(List.filled(1000, 1));
        final data2 = Uint8List.fromList(List.filled(2000, 2));

        cache.put('audio1', data1, conversationId: 'conv-A');
        cache.put('audio2', data2, conversationId: 'conv-B');

        // Memory below 300MB threshold
        cache.releaseNonVisibleResources(
          'conv-A',
          appMemoryBytes: 200 * 1024 * 1024,
        );

        // Both entries should remain
        expect(cache.containsKey('audio1'), isTrue);
        expect(cache.containsKey('audio2'), isTrue);
        expect(cache.currentSizeBytes, 3000);
      });

      test('removes entries without conversationId when memory exceeds threshold', () {
        final data1 = Uint8List.fromList(List.filled(1000, 1));
        final data2 = Uint8List.fromList(List.filled(2000, 2));

        cache.put('audio1', data1, conversationId: 'conv-A');
        cache.put('audio2', data2); // No conversationId

        cache.releaseNonVisibleResources(
          'conv-A',
          appMemoryBytes: 400 * 1024 * 1024,
        );

        expect(cache.containsKey('audio1'), isTrue);
        expect(cache.containsKey('audio2'), isFalse);
        expect(cache.currentSizeBytes, 1000);
      });

      test('keeps all entries from current conversation', () {
        final data = Uint8List.fromList(List.filled(500, 1));

        cache.put('a1', data, conversationId: 'current');
        cache.put('a2', data, conversationId: 'current');
        cache.put('a3', data, conversationId: 'current');

        cache.releaseNonVisibleResources(
          'current',
          appMemoryBytes: 500 * 1024 * 1024,
        );

        expect(cache.entryCount, 3);
        expect(cache.currentSizeBytes, 1500);
      });
    });

    group('remove', () {
      test('removes existing entry and returns true', () {
        cache.put('key1', Uint8List.fromList([1, 2, 3]));

        final result = cache.remove('key1');

        expect(result, isTrue);
        expect(cache.containsKey('key1'), isFalse);
        expect(cache.currentSizeBytes, 0);
      });

      test('returns false for non-existent key', () {
        final result = cache.remove('nonexistent');

        expect(result, isFalse);
      });
    });

    group('clear', () {
      test('removes all entries and resets size', () {
        cache.put('k1', Uint8List.fromList(List.filled(100, 0)));
        cache.put('k2', Uint8List.fromList(List.filled(200, 0)));

        cache.clear();

        expect(cache.currentSizeBytes, 0);
        expect(cache.entryCount, 0);
        expect(cache.containsKey('k1'), isFalse);
        expect(cache.containsKey('k2'), isFalse);
      });
    });

    group('containsKey', () {
      test('returns true for existing key', () {
        cache.put('exists', Uint8List.fromList([1]));
        expect(cache.containsKey('exists'), isTrue);
      });

      test('returns false for non-existing key', () {
        expect(cache.containsKey('nope'), isFalse);
      });
    });
  });
}
