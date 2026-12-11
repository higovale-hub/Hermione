import 'package:Hermione_app/services/websocket_service.dart';

/// Representa uma mensagem pendente aguardando reenvio.
class PendingMessage {
  final String content;
  final DateTime enqueuedAt;
  int retryCount;

  PendingMessage({
    required this.content,
    DateTime? enqueuedAt,
    this.retryCount = 0,
  }) : enqueuedAt = enqueuedAt ?? DateTime.now();
}

/// Gerencia mensagens que não puderam ser enviadas por rede lenta (> 5s).
///
/// Quando a latência de rede excede 5 segundos, mensagens são enfileiradas
/// para retry automático quando a conexão melhora.
class MessageQueue {
  final List<PendingMessage> _queue = [];

  /// Adiciona mensagem à fila quando latência > 5s.
  void enqueue(PendingMessage message) {
    _queue.add(message);
  }

  /// Tenta reenviar mensagens da fila quando conexão melhora.
  ///
  /// Itera pelas mensagens pendentes, envia cada uma via [ws.sendMessage].
  /// Mensagens enviadas com sucesso são removidas da fila.
  /// Mensagens que falham têm seu [retryCount] incrementado e permanecem na fila.
  Future<void> retryAll(WebSocketService ws) async {
    final toRemove = <PendingMessage>[];

    for (final message in _queue) {
      try {
        ws.sendMessage(message.content);
        toRemove.add(message);
      } catch (_) {
        message.retryCount++;
      }
    }

    for (final message in toRemove) {
      _queue.remove(message);
    }
  }

  /// Retorna true se há mensagens pendentes.
  bool get hasPending => _queue.isNotEmpty;

  /// Retorna o número de mensagens pendentes na fila.
  int get pendingCount => _queue.length;

  /// Remove todas as mensagens pendentes da fila.
  void clear() {
    _queue.clear();
  }
}
