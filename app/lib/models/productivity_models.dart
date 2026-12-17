/// Models for Hermione's Personal Assistant (Tasks, Reminders, Notes/Lists).

class PersonalTaskItem {
  final String id;
  final String title;
  final String? description;
  final String status; // pending | done | cancelled
  final String priority; // low | medium | high
  final DateTime? dueAt;
  final DateTime? completedAt;

  const PersonalTaskItem({
    required this.id,
    required this.title,
    this.description,
    this.status = 'pending',
    this.priority = 'medium',
    this.dueAt,
    this.completedAt,
  });

  bool get isDone => status == 'done';

  factory PersonalTaskItem.fromJson(Map<String, dynamic> json) {
    return PersonalTaskItem(
      id: json['id']?.toString() ?? '',
      title: json['title']?.toString() ?? '',
      description: json['description']?.toString(),
      status: json['status']?.toString() ?? 'pending',
      priority: json['priority']?.toString() ?? 'medium',
      dueAt: json['due_at'] != null
          ? DateTime.tryParse(json['due_at'].toString())?.toLocal()
          : null,
      completedAt: json['completed_at'] != null
          ? DateTime.tryParse(json['completed_at'].toString())?.toLocal()
          : null,
    );
  }
}

class ReminderItem {
  final String id;
  final String title;
  final String? notes;
  final DateTime remindAt;
  final String status; // scheduled | snoozed | sent | cancelled
  final String recurrence; // none | daily | weekly | monthly

  const ReminderItem({
    required this.id,
    required this.title,
    this.notes,
    required this.remindAt,
    this.status = 'scheduled',
    this.recurrence = 'none',
  });

  factory ReminderItem.fromJson(Map<String, dynamic> json) {
    return ReminderItem(
      id: json['id']?.toString() ?? '',
      title: json['title']?.toString() ?? '',
      notes: json['notes']?.toString(),
      remindAt: DateTime.tryParse(json['remind_at']?.toString() ?? '')
              ?.toLocal() ??
          DateTime.now(),
      status: json['status']?.toString() ?? 'scheduled',
      recurrence: json['recurrence']?.toString() ?? 'none',
    );
  }
}

class NoteChecklistItem {
  final String text;
  final bool checked;

  const NoteChecklistItem({
    required this.text,
    this.checked = false,
  });

  factory NoteChecklistItem.fromJson(Map<String, dynamic> json) {
    return NoteChecklistItem(
      text: json['text']?.toString() ?? '',
      checked: json['checked'] == true,
    );
  }

  Map<String, dynamic> toJson() => {
        'text': text,
        'checked': checked,
      };

  NoteChecklistItem copyWith({String? text, bool? checked}) {
    return NoteChecklistItem(
      text: text ?? this.text,
      checked: checked ?? this.checked,
    );
  }
}

class NoteListItem {
  final String id;
  final String title;
  final String content;
  final String category; // note | shopping_list | idea | reference
  final List<NoteChecklistItem> items;
  final bool pinned;

  const NoteListItem({
    required this.id,
    required this.title,
    this.content = '',
    this.category = 'note',
    this.items = const [],
    this.pinned = false,
  });

  factory NoteListItem.fromJson(Map<String, dynamic> json) {
    final rawItems = (json['items'] as List?) ?? const [];
    return NoteListItem(
      id: json['id']?.toString() ?? '',
      title: json['title']?.toString() ?? '',
      content: json['content']?.toString() ?? '',
      category: json['category']?.toString() ?? 'note',
      items: rawItems
          .whereType<Map>()
          .map((m) => NoteChecklistItem.fromJson(Map<String, dynamic>.from(m)))
          .toList(),
      pinned: json['pinned'] == true,
    );
  }
}
