/// Represents a conversation session.
class Conversation {
  final String id;
  final String userId;
  final String? title;
  final DateTime createdAt;
  final DateTime updatedAt;
  final String? lastMessagePreview;
  final String? lastPersonalityMode;

  const Conversation({
    required this.id,
    required this.userId,
    this.title,
    required this.createdAt,
    required this.updatedAt,
    this.lastMessagePreview,
    this.lastPersonalityMode,
  });

  factory Conversation.fromJson(Map<String, dynamic> json) {
    return Conversation(
      id: json['id'] as String,
      userId: json['user_id'] as String,
      title: json['title'] as String?,
      createdAt: DateTime.parse(json['created_at'] as String),
      updatedAt: DateTime.parse(json['updated_at'] as String),
      lastMessagePreview: json['last_message_preview'] as String?,
      lastPersonalityMode: json['last_personality_mode'] as String?,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'user_id': userId,
      if (title != null) 'title': title,
      'created_at': createdAt.toIso8601String(),
      'updated_at': updatedAt.toIso8601String(),
      if (lastMessagePreview != null)
        'last_message_preview': lastMessagePreview,
      if (lastPersonalityMode != null)
        'last_personality_mode': lastPersonalityMode,
    };
  }

  /// Returns the preview text truncated to 100 characters.
  String? get displayPreview {
    if (lastMessagePreview == null) return null;
    return lastMessagePreview!.length > 100
        ? '${lastMessagePreview!.substring(0, 100)}...'
        : lastMessagePreview;
  }

  /// Creates a copy of this conversation with the given fields replaced.
  Conversation copyWith({
    String? id,
    String? userId,
    String? title,
    DateTime? createdAt,
    DateTime? updatedAt,
    String? lastMessagePreview,
    String? lastPersonalityMode,
  }) {
    return Conversation(
      id: id ?? this.id,
      userId: userId ?? this.userId,
      title: title ?? this.title,
      createdAt: createdAt ?? this.createdAt,
      updatedAt: updatedAt ?? this.updatedAt,
      lastMessagePreview: lastMessagePreview ?? this.lastMessagePreview,
      lastPersonalityMode: lastPersonalityMode ?? this.lastPersonalityMode,
    );
  }
}
