/// Status of a chat message in the system.
enum MessageStatus { sent, pending, failed }

/// Represents a single chat message in a conversation.
class ChatMessage {
  const ChatMessage({
    required this.content,
    required this.role,
    this.conversationId,
    this.intent,
    this.timestamp,
    this.personalityMode,
    this.status = MessageStatus.sent,
  });

  /// The text content of the message.
  final String content;

  /// The role: 'user' or 'assistant'.
  final String role;

  /// The conversation this message belongs to.
  final String? conversationId;

  /// The classified intent (for assistant messages).
  final String? intent;

  /// When the message was created.
  final DateTime? timestamp;

  /// The personality mode active when this message was sent/received.
  /// Values: 'nerd', 'scientist', 'mixed'.
  final String? personalityMode;

  /// The delivery status of this message.
  final MessageStatus status;

  /// Creates a ChatMessage from a JSON map (e.g., from WebSocket or API response).
  factory ChatMessage.fromJson(Map<String, dynamic> json) {
    return ChatMessage(
      content: json['content'] as String? ?? '',
      role: json['role'] as String? ?? 'assistant',
      conversationId: json['conversation_id'] as String?,
      intent: json['intent'] as String?,
      timestamp: json['timestamp'] != null
          ? DateTime.tryParse(json['timestamp'] as String)
          : DateTime.now(),
      personalityMode: json['personality_mode'] as String?,
      status: _parseMessageStatus(json['status'] as String?),
    );
  }

  /// Creates a user message with pending status.
  factory ChatMessage.user(String content) {
    return ChatMessage(
      content: content,
      role: 'user',
      timestamp: DateTime.now(),
      status: MessageStatus.pending,
    );
  }

  /// Creates an assistant message from WebSocket data.
  factory ChatMessage.fromWebSocket(Map<String, dynamic> data) {
    return ChatMessage(
      content: data['content'] as String? ?? '',
      role: 'assistant',
      conversationId: data['conversation_id'] as String?,
      intent: data['intent'] as String?,
      timestamp: DateTime.now(),
      personalityMode: data['personality_mode'] as String?,
      status: MessageStatus.sent,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'content': content,
      'role': role,
      if (conversationId != null) 'conversation_id': conversationId,
      if (intent != null) 'intent': intent,
      if (timestamp != null) 'timestamp': timestamp!.toIso8601String(),
      if (personalityMode != null) 'personality_mode': personalityMode,
      'status': status.name,
    };
  }

  /// Creates a copy of this message with the given fields replaced.
  ChatMessage copyWith({
    String? content,
    String? role,
    String? conversationId,
    String? intent,
    DateTime? timestamp,
    String? personalityMode,
    MessageStatus? status,
  }) {
    return ChatMessage(
      content: content ?? this.content,
      role: role ?? this.role,
      conversationId: conversationId ?? this.conversationId,
      intent: intent ?? this.intent,
      timestamp: timestamp ?? this.timestamp,
      personalityMode: personalityMode ?? this.personalityMode,
      status: status ?? this.status,
    );
  }

  static MessageStatus _parseMessageStatus(String? value) {
    switch (value) {
      case 'pending':
        return MessageStatus.pending;
      case 'failed':
        return MessageStatus.failed;
      case 'sent':
      default:
        return MessageStatus.sent;
    }
  }
}
