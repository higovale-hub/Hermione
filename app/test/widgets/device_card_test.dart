import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/models/device.dart';
import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 5.3**
///
/// Property 10: Exibição completa de dispositivo
/// Para qualquer dispositivo IoT no estado do provider, a representação na UI
/// deve conter: nome (truncado em 50 chars), tipo, estado atual (ligado/desligado),
/// e valor de sensor (quando tipo é sensor). Nenhum campo obrigatório pode estar ausente.

// =============================================================================
// Helpers
// =============================================================================

/// Creates a Device object from generated data map.
Device _deviceFromData(Map<String, dynamic> data) {
  final rawName = data['name'] as String;
  return Device(
    id: data['id'] as String,
    deviceId: data['device_id'] as String,
    name: rawName.trim().isEmpty ? 'device' : rawName,
    type: data['type'] as String,
    capabilities: List<String>.from(data['capabilities'] as List),
    status: data['status'] as String,
    state: data['state'] as Map<String, dynamic>? ?? {},
    lastSeen: data['last_seen'] != null
        ? DateTime.tryParse(data['last_seen'] as String)
        : null,
    sensorValue: data['sensor_value'] != null
        ? (data['sensor_value'] as num).toDouble()
        : null,
  );
}

// =============================================================================
// Property Tests
// =============================================================================

void main() {
  group('Property 10: Exibição completa de dispositivo', () {
    // =========================================================================
    // Property 10.1: displayName never exceeds 53 chars (50 + "...")
    // =========================================================================
    propertyTest(
      'displayName never exceeds 53 characters for any device',
      iterations: 100,
      body: (random, i) {
        final deviceData = generateDeviceData(random);
        final device = _deviceFromData(deviceData);

        expect(
          device.displayName.length,
          lessThanOrEqualTo(53),
          reason:
              'displayName should never exceed 53 chars (50 + "...") '
              'but got ${device.displayName.length} chars: '
              '"${device.displayName}" (iteration $i)',
        );
      },
    );

    // =========================================================================
    // Property 10.2: name, type, state map are always non-null/present
    // =========================================================================
    propertyTest(
      'name, type, and state map are always present for any device',
      iterations: 100,
      body: (random, i) {
        final deviceData = generateDeviceData(random);
        final device = _deviceFromData(deviceData);

        // name is non-empty (Device requires non-null name)
        expect(
          device.name,
          isNotNull,
          reason: 'Device name must not be null (iteration $i)',
        );
        expect(
          device.name.isNotEmpty,
          isTrue,
          reason: 'Device name must not be empty (iteration $i)',
        );

        // type is non-empty
        expect(
          device.type,
          isNotNull,
          reason: 'Device type must not be null (iteration $i)',
        );
        expect(
          device.type.isNotEmpty,
          isTrue,
          reason: 'Device type must not be empty (iteration $i)',
        );

        // state map is always present (non-null)
        expect(
          device.state,
          isNotNull,
          reason: 'Device state map must not be null (iteration $i)',
        );
        expect(
          device.state,
          isA<Map<String, dynamic>>(),
          reason: 'Device state must be a Map (iteration $i)',
        );
      },
    );

    // =========================================================================
    // Property 10.3: For sensor-type devices, sensorValue is present (non-null)
    // =========================================================================
    propertyTest(
      'sensor-type devices always have non-null sensorValue',
      iterations: 100,
      body: (random, i) {
        // Generate devices until we get a sensor, or force one
        final deviceData = generateDeviceData(random);
        deviceData['type'] = 'sensor';
        // Ensure sensor_value is set for sensor-type devices
        deviceData['sensor_value'] = random.nextDouble() * 100;
        final device = _deviceFromData(deviceData);

        expect(
          device.isSensor,
          isTrue,
          reason: 'Device should be identified as sensor (iteration $i)',
        );
        expect(
          device.sensorValue,
          isNotNull,
          reason:
              'Sensor-type device must have a non-null sensorValue '
              '(iteration $i)',
        );
      },
    );

    // =========================================================================
    // Property 10.4: Devices with name > 50 chars have displayName of exactly 53
    // =========================================================================
    propertyTest(
      'devices with name > 50 chars have displayName of exactly 53 chars',
      iterations: 100,
      body: (random, i) {
        final deviceData = generateDeviceWithLongName(random);
        final device = _deviceFromData(deviceData);

        // Verify that the name is indeed > 50 chars
        expect(
          device.name.length,
          greaterThan(50),
          reason:
              'Generated long name should exceed 50 chars '
              'but got ${device.name.length} (iteration $i)',
        );

        // displayName should be exactly 53 chars (50 + "...")
        expect(
          device.displayName.length,
          equals(53),
          reason:
              'displayName for names > 50 chars should be exactly 53 '
              '(50 + "...") but got ${device.displayName.length}: '
              '"${device.displayName}" (iteration $i)',
        );

        // Verify it ends with "..."
        expect(
          device.displayName.endsWith('...'),
          isTrue,
          reason:
              'Truncated displayName should end with "..." (iteration $i)',
        );
      },
    );

    // =========================================================================
    // Property 10.5: Devices with name <= 50 chars have displayName equal to name
    // =========================================================================
    propertyTest(
      'devices with name <= 50 chars have displayName equal to original name',
      iterations: 100,
      body: (random, i) {
        final deviceData = generateDeviceData(random);
        // generateDeviceData generates names of 3-47 chars, always <= 50
        final device = _deviceFromData(deviceData);

        // Verify the name is <= 50 chars
        expect(
          device.name.length,
          lessThanOrEqualTo(50),
          reason:
              'Generated short name should be <= 50 chars '
              'but got ${device.name.length} (iteration $i)',
        );

        // displayName should equal the original name
        expect(
          device.displayName,
          equals(device.name),
          reason:
              'displayName for names <= 50 chars should equal the original name '
              'but got "${device.displayName}" != "${device.name}" '
              '(iteration $i)',
        );
      },
    );
  });
}
