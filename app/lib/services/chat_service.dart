import 'package:dio/dio.dart';
import 'package:Hermione_app/services/api_config.dart';
import 'package:Hermione_app/models/chat_message.dart';

/// Service responsible for sending messages to the backend conversation API.
class ChatService {
  final Dio _dio;

  ChatService({required String token})
      : _dio = Dio(BaseOptions(
          baseUrl: ApiConfig.baseUrl,
          connectTimeout: const Duration(seconds: 10),
          receiveTimeout: const Duration(seconds: 30),
          headers: {
            'Authorization': 'Bearer $token',
            'Content-Type': 'application/json',
          },
        ));

  /// Send a text message via HTTP POST and receive the assistant's response.
  ///
  /// Request body: {"content": "message text", "conversation_id": null or string}
  /// Response body: {"content": "response", "conversation_id": "uuid", "intent": "conversation"}
  Future<ChatMessage> sendMessage(
    String content, {
    String? conversationId,
  }) async {
    try {
      final response = await _dio.post(
        ApiConfig.messagePath,
        data: {
          'content': content,
          'conversation_id': conversationId,
        },
      );

      final data = response.data as Map<String, dynamic>;
      return ChatMessage(
        content: data['content'] as String? ??
            data['response'] as String? ??
            '',
        role: 'assistant',
        conversationId: data['conversation_id'] as String?,
        intent: data['intent'] as String?,
        personalityMode: data['personality_mode'] as String?,
        timestamp: DateTime.now(),
      );
    } on DioException catch (e) {
      final message = e.response?.data is Map
          ? (e.response!.data as Map)['message'] as String? ??
              'Erro ao enviar mensagem. Tente novamente.'
          : 'Erro ao enviar mensagem. Tente novamente.';
      throw ChatException(message);
    }
  }
}

class ChatException implements Exception {
  final String message;
  ChatException(this.message);

  @override
  String toString() => message;
}
