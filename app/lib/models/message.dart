/// Represents a chat message stored in the conversation history.
class Message {
  final String id;
  final String content;
  final String role; // 'user' or 'assistant'
  final String? conversationId;
  final DateTime? timestamp;

  const Message({
    required this.id,
    required this.content,
    required this.role,
    this.conversationId,
    this.timestamp,
  });

  factory Message.fromJson(Map<String, dynamic> json) {
    return Message(
      id: json['id'] as String,
      content: json['content'] as String,
      role: json['role'] as String,
      conversationId: json['conversation_id'] as String?,
      timestamp: json['timestamp'] != null
          ? DateTime.parse(json['timestamp'] as String)
          : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'content': content,
      'role': role,
      if (conversationId != null) 'conversation_id': conversationId,
      if (timestamp != null) 'timestamp': timestamp!.toIso8601String(),
    };
  }

  bool get isUser => role == 'user';
  bool get isAssistant => role == 'assistant';
}
