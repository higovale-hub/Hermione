import 'dart:typed_data';

/// Entrada individual no cache de áudio.
///
/// Armazena os dados de áudio, o timestamp de último acesso (para LRU),
/// e opcionalmente o ID da conversa associada.
class CacheEntry {
  final Uint8List data;
  DateTime accessedAt;
  final String? conversationId;

  CacheEntry({
    required this.data,
    DateTime? accessedAt,
    this.conversationId,
  }) : accessedAt = accessedAt ?? DateTime.now();
}

/// Gerencia cache de áudio TTS com limite de 50MB e eviction LRU.
///
/// Quando o cache atinge o limite de 50MB, as entradas com [accessedAt]
/// mais antigo são removidas primeiro (Least Recently Used).
///
/// O método [releaseNonVisibleResources] permite liberar entradas de
/// conversas não-visíveis quando o uso total de memória ultrapassa 300MB.
class AudioCacheManager {
  /// Limite máximo do cache em bytes (50MB).
  static const int maxCacheSizeBytes = 50 * 1024 * 1024; // 52.428.800 bytes

  /// Limite de memória do app para acionar liberação de recursos (300MB).
  static const int memoryThresholdBytes = 300 * 1024 * 1024;

  final Map<String, CacheEntry> _cache = {};
  int _currentSizeBytes = 0;

  /// Tamanho atual do cache em bytes.
  int get currentSizeBytes => _currentSizeBytes;

  /// Número de entradas no cache.
  int get entryCount => _cache.length;

  /// Adiciona áudio ao cache com a chave [key].
  ///
  /// Se a entrada já existe, ela é substituída (o tamanho antigo é subtraído).
  /// Se adicionar [audioData] excederia [maxCacheSizeBytes], remove as entradas
  /// com [accessedAt] mais antigo (LRU) até haver espaço suficiente.
  ///
  /// Se [audioData] é maior que [maxCacheSizeBytes], a entrada não é adicionada.
  void put(String key, Uint8List audioData, {String? conversationId}) {
    final entrySize = audioData.length;

    // Não adiciona se a entrada sozinha excede o limite total do cache.
    if (entrySize > maxCacheSizeBytes) {
      return;
    }

    // Se a chave já existe, remove a entrada antiga primeiro.
    if (_cache.containsKey(key)) {
      _currentSizeBytes -= _cache[key]!.data.length;
      _cache.remove(key);
    }

    // Evict entradas mais antigas (LRU) até haver espaço.
    while (_currentSizeBytes + entrySize > maxCacheSizeBytes &&
        _cache.isNotEmpty) {
      _evictOldest();
    }

    // Adiciona a nova entrada.
    _cache[key] = CacheEntry(
      data: audioData,
      conversationId: conversationId,
    );
    _currentSizeBytes += entrySize;
  }

  /// Recupera áudio do cache pela [key].
  ///
  /// Retorna os dados de áudio e atualiza [accessedAt] para marcar como
  /// recentemente usado. Retorna `null` se a chave não existe no cache.
  Uint8List? get(String key) {
    final entry = _cache[key];
    if (entry == null) {
      return null;
    }

    // Atualiza timestamp de acesso (LRU).
    entry.accessedAt = DateTime.now();
    return entry.data;
  }

  /// Libera recursos de conversas não-visíveis quando memória > 300MB.
  ///
  /// Remove todas as entradas do cache cujo [conversationId] é diferente
  /// de [currentConversationId]. Entradas sem [conversationId] também são
  /// removidas. Só atua se [appMemoryBytes] excede [memoryThresholdBytes].
  ///
  /// O parâmetro [appMemoryBytes] permite injetar o uso de memória atual
  /// do app para facilitar testes. Se não fornecido, assume que a memória
  /// excede o threshold (comportamento defensivo).
  void releaseNonVisibleResources(
    String currentConversationId, {
    int? appMemoryBytes,
  }) {
    final memoryUsage = appMemoryBytes ?? (memoryThresholdBytes + 1);

    // Só libera se memória excede o threshold de 300MB.
    if (memoryUsage <= memoryThresholdBytes) {
      return;
    }

    final keysToRemove = <String>[];

    for (final entry in _cache.entries) {
      if (entry.value.conversationId != currentConversationId) {
        keysToRemove.add(entry.key);
      }
    }

    for (final key in keysToRemove) {
      final removed = _cache.remove(key);
      if (removed != null) {
        _currentSizeBytes -= removed.data.length;
      }
    }
  }

  /// Remove a entrada com [accessedAt] mais antigo do cache (LRU eviction).
  void _evictOldest() {
    if (_cache.isEmpty) return;

    String? oldestKey;
    DateTime? oldestTime;

    for (final entry in _cache.entries) {
      if (oldestTime == null || entry.value.accessedAt.isBefore(oldestTime)) {
        oldestKey = entry.key;
        oldestTime = entry.value.accessedAt;
      }
    }

    if (oldestKey != null) {
      final removed = _cache.remove(oldestKey);
      if (removed != null) {
        _currentSizeBytes -= removed.data.length;
      }
    }
  }

  /// Remove uma entrada específica do cache pela [key].
  ///
  /// Retorna `true` se a entrada existia e foi removida.
  bool remove(String key) {
    final entry = _cache.remove(key);
    if (entry != null) {
      _currentSizeBytes -= entry.data.length;
      return true;
    }
    return false;
  }

  /// Limpa todo o cache.
  void clear() {
    _cache.clear();
    _currentSizeBytes = 0;
  }

  /// Verifica se uma chave existe no cache.
  bool containsKey(String key) => _cache.containsKey(key);
}
