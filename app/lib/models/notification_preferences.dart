/// Categories of notifications the app can receive.
enum NotificationCategory { sensorAlert, routineComplete, hermioneMessage }

/// Represents user preferences for notification categories.
class NotificationPreferences {
  final Map<NotificationCategory, bool> enabled;

  const NotificationPreferences({
    this.enabled = const {
      NotificationCategory.sensorAlert: true,
      NotificationCategory.routineComplete: true,
      NotificationCategory.hermioneMessage: true,
    },
  });

  /// Returns whether the given category is enabled.
  /// Defaults to true if the category is not explicitly set.
  bool isCategoryEnabled(NotificationCategory category) =>
      enabled[category] ?? true;

  factory NotificationPreferences.fromJson(Map<String, dynamic> json) {
    final enabledMap = <NotificationCategory, bool>{};

    if (json['enabled'] != null) {
      final rawMap = json['enabled'] as Map<String, dynamic>;
      for (final entry in rawMap.entries) {
        final category = _parseCategoryFromString(entry.key);
        if (category != null) {
          enabledMap[category] = entry.value as bool;
        }
      }
    }

    return NotificationPreferences(
      enabled: enabledMap.isEmpty
          ? const {
              NotificationCategory.sensorAlert: true,
              NotificationCategory.routineComplete: true,
              NotificationCategory.hermioneMessage: true,
            }
          : enabledMap,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'enabled': enabled.map(
        (key, value) => MapEntry(_categoryToString(key), value),
      ),
    };
  }

  /// Creates a copy with the given category toggled.
  NotificationPreferences toggleCategory(NotificationCategory category) {
    final newEnabled = Map<NotificationCategory, bool>.from(enabled);
    newEnabled[category] = !(newEnabled[category] ?? true);
    return NotificationPreferences(enabled: newEnabled);
  }

  /// Creates a copy with the given fields replaced.
  NotificationPreferences copyWith({
    Map<NotificationCategory, bool>? enabled,
  }) {
    return NotificationPreferences(
      enabled: enabled ?? this.enabled,
    );
  }

  static NotificationCategory? _parseCategoryFromString(String value) {
    switch (value) {
      case 'sensor_alert':
        return NotificationCategory.sensorAlert;
      case 'routine_complete':
        return NotificationCategory.routineComplete;
      case 'hermione_message':
        return NotificationCategory.hermioneMessage;
      default:
        return null;
    }
  }

  static String _categoryToString(NotificationCategory category) {
    switch (category) {
      case NotificationCategory.sensorAlert:
        return 'sensor_alert';
      case NotificationCategory.routineComplete:
        return 'routine_complete';
      case NotificationCategory.hermioneMessage:
        return 'hermione_message';
    }
  }
}
