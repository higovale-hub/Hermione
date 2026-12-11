/// Type of trigger for a routine.
enum TriggerType { time, condition }

/// Represents a condition based on a device's state.
class DeviceCondition {
  final String deviceId;
  final String property; // e.g., "temperature", "power"
  final String operator; // ">", "<", "==", "!="
  final dynamic value;

  const DeviceCondition({
    required this.deviceId,
    required this.property,
    required this.operator,
    required this.value,
  });

  factory DeviceCondition.fromJson(Map<String, dynamic> json) {
    return DeviceCondition(
      deviceId: json['device_id'] as String,
      property: json['property'] as String,
      operator: json['operator'] as String,
      value: json['value'],
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'device_id': deviceId,
      'property': property,
      'operator': operator,
      'value': value,
    };
  }
}

/// Represents the trigger configuration for a routine.
class RoutineTrigger {
  final TriggerType type;
  final String? time; // HH:MM format for type=time
  final DeviceCondition? condition; // For type=condition

  const RoutineTrigger({
    required this.type,
    this.time,
    this.condition,
  });

  factory RoutineTrigger.fromJson(Map<String, dynamic> json) {
    final typeStr = json['type'] as String;
    final type = typeStr == 'condition' ? TriggerType.condition : TriggerType.time;

    return RoutineTrigger(
      type: type,
      time: json['time'] as String?,
      condition: json['condition'] != null
          ? DeviceCondition.fromJson(json['condition'] as Map<String, dynamic>)
          : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'type': type.name,
      if (time != null) 'time': time,
      if (condition != null) 'condition': condition!.toJson(),
    };
  }
}

/// Represents a single action within a routine.
class RoutineAction {
  final String deviceId;
  final String action; // e.g., "ligar", "desligar", "ajustar"
  final Map<String, dynamic>? params;

  const RoutineAction({
    required this.deviceId,
    required this.action,
    this.params,
  });

  factory RoutineAction.fromJson(Map<String, dynamic> json) {
    return RoutineAction(
      deviceId: json['device_id'] as String,
      action: json['action'] as String,
      params: json['params'] as Map<String, dynamic>?,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'device_id': deviceId,
      'action': action,
      if (params != null) 'params': params,
    };
  }
}

/// Represents an automation routine.
class Routine {
  final String id;
  final String name; // Max 64 characters
  final RoutineTrigger trigger;
  final List<RoutineAction> actions; // 1 to 20 actions
  final bool isActive;
  final DateTime createdAt;
  final DateTime updatedAt;

  const Routine({
    required this.id,
    required this.name,
    required this.trigger,
    required this.actions,
    this.isActive = true,
    required this.createdAt,
    required this.updatedAt,
  });

  factory Routine.fromJson(Map<String, dynamic> json) {
    return Routine(
      id: json['id'] as String,
      name: json['name'] as String,
      trigger: RoutineTrigger.fromJson(json['trigger'] as Map<String, dynamic>),
      actions: (json['actions'] as List)
          .map((a) => RoutineAction.fromJson(a as Map<String, dynamic>))
          .toList(),
      isActive: json['is_active'] as bool? ?? true,
      createdAt: DateTime.parse(json['created_at'] as String),
      updatedAt: DateTime.parse(json['updated_at'] as String),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'name': name,
      'trigger': trigger.toJson(),
      'actions': actions.map((a) => a.toJson()).toList(),
      'is_active': isActive,
      'created_at': createdAt.toIso8601String(),
      'updated_at': updatedAt.toIso8601String(),
    };
  }

  /// Creates a copy of this routine with the given fields replaced.
  Routine copyWith({
    String? id,
    String? name,
    RoutineTrigger? trigger,
    List<RoutineAction>? actions,
    bool? isActive,
    DateTime? createdAt,
    DateTime? updatedAt,
  }) {
    return Routine(
      id: id ?? this.id,
      name: name ?? this.name,
      trigger: trigger ?? this.trigger,
      actions: actions ?? this.actions,
      isActive: isActive ?? this.isActive,
      createdAt: createdAt ?? this.createdAt,
      updatedAt: updatedAt ?? this.updatedAt,
    );
  }
}
