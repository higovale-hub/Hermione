import 'dart:typed_data';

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
    this.attachmentName,
    this.attachmentType,
    this.attachmentBytes,
    this.pendingApprovals = const [],
    this.toolCalls = const [],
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

  /// Optional attached filename (photo, PDF, Excel, CSV, etc.).
  final String? attachmentName;

  /// Optional attachment category: 'image', 'pdf', 'spreadsheet', 'document'.
  final String? attachmentType;

  /// Optional in-memory bytes for displaying image thumbnails locally.
  final Uint8List? attachmentBytes;

  /// External actions paused for explicit user confirmation (Human-in-the-Loop).
  final List<Map<String, dynamic>> pendingApprovals;

  /// Tool calls executed while generating this assistant message.
  final List<Map<String, dynamic>> toolCalls;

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
      attachmentName: json['attachment_name'] as String?,
      attachmentType: json['attachment_type'] as String?,
      pendingApprovals: _parseMapList(json['pending_approvals']),
      toolCalls: _parseMapList(json['tool_calls']),
    );
  }

  /// Creates a user message with pending status.
  factory ChatMessage.user(
    String content, {
    String? attachmentName,
    String? attachmentType,
    Uint8List? attachmentBytes,
  }) {
    return ChatMessage(
      content: content,
      role: 'user',
      timestamp: DateTime.now(),
      status: MessageStatus.pending,
      attachmentName: attachmentName,
      attachmentType: attachmentType,
      attachmentBytes: attachmentBytes,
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
      pendingApprovals: _parseMapList(data['pending_approvals']),
      toolCalls: _parseMapList(data['tool_calls']),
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
      if (attachmentName != null) 'attachment_name': attachmentName,
      if (attachmentType != null) 'attachment_type': attachmentType,
      if (pendingApprovals.isNotEmpty) 'pending_approvals': pendingApprovals,
      if (toolCalls.isNotEmpty) 'tool_calls': toolCalls,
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
    String? attachmentName,
    String? attachmentType,
    Uint8List? attachmentBytes,
    List<Map<String, dynamic>>? pendingApprovals,
    List<Map<String, dynamic>>? toolCalls,
  }) {
    return ChatMessage(
      content: content ?? this.content,
      role: role ?? this.role,
      conversationId: conversationId ?? this.conversationId,
      intent: intent ?? this.intent,
      timestamp: timestamp ?? this.timestamp,
      personalityMode: personalityMode ?? this.personalityMode,
      status: status ?? this.status,
      attachmentName: attachmentName ?? this.attachmentName,
      attachmentType: attachmentType ?? this.attachmentType,
      attachmentBytes: attachmentBytes ?? this.attachmentBytes,
      pendingApprovals: pendingApprovals ?? this.pendingApprovals,
      toolCalls: toolCalls ?? this.toolCalls,
    );
  }

  static List<Map<String, dynamic>> _parseMapList(dynamic raw) {
    if (raw is! List) return const [];
    return raw
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item))
        .toList();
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
