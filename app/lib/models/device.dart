/// Represents an IoT device in the system.
class Device {
  final String id;
  final String deviceId;
  final String name;
  final String type;
  final List<String> capabilities;
  final String status; // 'online' or 'offline'
  final Map<String, dynamic> state;
  final DateTime? lastSeen;
  final double? sensorValue;

  const Device({
    required this.id,
    required this.deviceId,
    required this.name,
    required this.type,
    required this.capabilities,
    required this.status,
    this.state = const {},
    this.lastSeen,
    this.sensorValue,
  });

  factory Device.fromJson(Map<String, dynamic> json) {
    final deviceId = json['device_id'] as String;
    return Device(
      id: (json['id'] as String?) ?? deviceId,
      deviceId: deviceId,
      name: json['name'] as String,
      type: json['type'] as String,
      capabilities: json['capabilities'] != null
          ? List<String>.from(json['capabilities'] as List)
          : const [],
      status: json['status'] as String,
      state: json['state'] as Map<String, dynamic>? ?? {},
      lastSeen: json['last_seen'] != null
          ? DateTime.parse(json['last_seen'] as String)
          : null,
      sensorValue: json['sensor_value'] != null
          ? (json['sensor_value'] as num).toDouble()
          : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'device_id': deviceId,
      'name': name,
      'type': type,
      'capabilities': capabilities,
      'status': status,
      'state': state,
      if (lastSeen != null) 'last_seen': lastSeen!.toIso8601String(),
      if (sensorValue != null) 'sensor_value': sensorValue,
    };
  }

  bool get isOnline => status == 'online';
  bool get isOffline => status == 'offline';
  bool get isSensor => type == 'sensor';

  /// Returns the device name truncated to 50 characters.
  String get displayName =>
      name.length > 50 ? '${name.substring(0, 50)}...' : name;

  /// Creates a copy of this device with the given fields replaced.
  Device copyWith({
    String? id,
    String? deviceId,
    String? name,
    String? type,
    List<String>? capabilities,
    String? status,
    Map<String, dynamic>? state,
    DateTime? lastSeen,
    double? sensorValue,
  }) {
    return Device(
      id: id ?? this.id,
      deviceId: deviceId ?? this.deviceId,
      name: name ?? this.name,
      type: type ?? this.type,
      capabilities: capabilities ?? this.capabilities,
      status: status ?? this.status,
      state: state ?? this.state,
      lastSeen: lastSeen ?? this.lastSeen,
      sensorValue: sensorValue ?? this.sensorValue,
    );
  }
}
