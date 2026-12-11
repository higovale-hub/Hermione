import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/models/device.dart';
import 'package:Hermione_app/providers/device_provider.dart';
import 'package:Hermione_app/services/device_service.dart';
import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 5.2**
///
/// Property 9: Comando de dispositivo com optimistic update e confirmação
/// Para qualquer dispositivo e qualquer comando válido, o estado do dispositivo
/// deve primeiro mudar para "pendente" na UI, e após confirmação do backend,
/// atualizar para o estado final confirmado.

// =============================================================================
// Async variant of propertyTest for tests that require awaiting Futures
// =============================================================================

/// Async variant of [propertyTest] for tests that require awaiting Futures.
/// Uses the same seed (42) and 100 iterations for consistency.
void asyncPropertyTest(
  String description, {
  int iterations = kDefaultIterations,
  required Future<void> Function(Random random, int iteration) body,
}) {
  assert(iterations >= 100, 'Property tests must run at least 100 iterations');
  test(description, () async {
    final random = Random(kPropertyTestSeed);
    for (var i = 0; i < iterations; i++) {
      try {
        await body(random, i);
      } catch (e) {
        throw TestFailure(
          'Property test failed at iteration $i:\n$e',
        );
      }
    }
  });
}

// =============================================================================
// Fake DeviceService - controllable success/failure
// =============================================================================

/// A FakeDeviceService that succeeds on sendCommand with a configurable response.
class FakeSuccessDeviceService extends DeviceService {
  FakeSuccessDeviceService() : super(token: 'fake-token');

  final List<Device> fakeDevices = [];
  Map<String, dynamic> successResponse = {
    'state': {'power': true},
    'status': 'online',
  };

  @override
  Future<List<Device>> fetchDevices() async {
    return List<Device>.from(fakeDevices);
  }

  @override
  Future<Map<String, dynamic>> sendCommand(
    String deviceId,
    String action, {
    Map<String, dynamic>? params,
  }) async {
    return successResponse;
  }
}

/// A FakeDeviceService that always throws on sendCommand.
class FakeFailingDeviceService extends DeviceService {
  FakeFailingDeviceService() : super(token: 'fake-token');

  final List<Device> fakeDevices = [];
  String failureMessage = 'Erro ao enviar comando.';

  @override
  Future<List<Device>> fetchDevices() async {
    return List<Device>.from(fakeDevices);
  }

  @override
  Future<Map<String, dynamic>> sendCommand(
    String deviceId,
    String action, {
    Map<String, dynamic>? params,
  }) async {
    throw DeviceException(failureMessage);
  }
}

// =============================================================================
// Helpers
// =============================================================================

/// Creates a Device object from generated data map.
Device _deviceFromData(Map<String, dynamic> data) {
  return Device(
    id: data['id'] as String,
    deviceId: data['device_id'] as String,
    name: (data['name'] as String).trim().isEmpty
        ? 'device'
        : data['name'] as String,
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

/// Generates a random valid action.
String _randomAction(Random random) {
  const actions = ['ligar', 'desligar', 'ajustar'];
  return actions[random.nextInt(actions.length)];
}

/// Generates a confirmed state response from the backend based on the action.
Map<String, dynamic> _generateConfirmedResponse(
  Random random,
  String action,
) {
  final newPower = action == 'ligar';
  final newState = <String, dynamic>{'power': newPower};

  if (action == 'ajustar') {
    newState['brightness'] = random.nextInt(100) + 1;
  }

  return {
    'state': newState,
    'status': 'online',
  };
}

// =============================================================================
// Property Tests
// =============================================================================

void main() {
  // ===========================================================================
  // Property 9: Optimistic update - pending state and confirmation
  // **Validates: Requirements 5.2**
  // ===========================================================================
  group('Property 9: Optimistic update - pending state and confirmation', () {
    asyncPropertyTest(
      'after sendCommand is called, pendingCommands shows deviceId as pending',
      iterations: 100,
      body: (random, i) async {
        // Arrange: generate a random device
        final deviceData = generateDeviceData(random);
        final device = _deviceFromData(deviceData);
        final action = _randomAction(random);

        // Set up a success service with the device pre-loaded
        final service = FakeSuccessDeviceService();
        service.fakeDevices.add(device);
        service.successResponse = _generateConfirmedResponse(random, action);

        final notifier = DeviceNotifier.withService(service: service);
        await notifier.fetchDevices();

        // Act: start the command but don't await yet.
        // The pending state is set synchronously BEFORE the async service call.
        final future = notifier.sendCommand(device.deviceId, action);

        // Assert: pending state is set immediately (synchronous part executed)
        expect(
          notifier.state.pendingCommands.containsKey(device.deviceId),
          isTrue,
          reason:
              'Device ${device.deviceId} should be marked as pending '
              'immediately after sendCommand is called (iteration $i)',
        );
        expect(
          notifier.state.pendingCommands[device.deviceId],
          equals('pending'),
          reason:
              'Pending status value should be "pending" for device '
              '${device.deviceId} (iteration $i)',
        );

        // Cleanup: await completion and dispose
        await future;
        notifier.dispose();
      },
    );

    asyncPropertyTest(
      'after backend confirms success, pending is removed and device has confirmed state',
      iterations: 100,
      body: (random, i) async {
        // Arrange: generate a random device and action
        final deviceData = generateDeviceData(random);
        final device = _deviceFromData(deviceData);
        final action = _randomAction(random);

        // Generate the expected confirmed response from the backend
        final confirmedResponse = _generateConfirmedResponse(random, action);

        final service = FakeSuccessDeviceService();
        service.fakeDevices.add(device);
        service.successResponse = confirmedResponse;

        final notifier = DeviceNotifier.withService(service: service);
        await notifier.fetchDevices();

        // Act: send command and await full completion
        await notifier.sendCommand(device.deviceId, action);

        // Assert 1: pending state is removed after confirmation
        expect(
          notifier.state.pendingCommands.containsKey(device.deviceId),
          isFalse,
          reason:
              'After successful confirmation, device ${device.deviceId} '
              'should no longer be in pendingCommands (iteration $i)',
        );

        // Assert 2: device state matches confirmed response
        final updatedDevice = notifier.state.devices.firstWhere(
          (d) => d.deviceId == device.deviceId,
        );

        final expectedState =
            confirmedResponse['state'] as Map<String, dynamic>;
        final expectedStatus = confirmedResponse['status'] as String;

        expect(
          updatedDevice.state,
          equals(expectedState),
          reason:
              'Device state should match the confirmed response state '
              '(iteration $i). Expected: $expectedState, '
              'Got: ${updatedDevice.state}',
        );
        expect(
          updatedDevice.status,
          equals(expectedStatus),
          reason:
              'Device status should match the confirmed response status '
              '(iteration $i). Expected: $expectedStatus, '
              'Got: ${updatedDevice.status}',
        );

        // Assert 3: no error in state
        expect(
          notifier.state.error,
          isNull,
          reason:
              'No error should be set after successful command (iteration $i)',
        );

        // Cleanup
        notifier.dispose();
      },
    );
  });
}
