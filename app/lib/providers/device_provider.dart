import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:Hermione_app/models/device.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/services/device_service.dart';
import 'package:Hermione_app/services/websocket_service.dart';

/// Device list state with pending commands tracking.
class DeviceState {
  final List<Device> devices;
  final bool isLoading;
  final bool isScanning;
  final String? error;
  final Map<String, String> pendingCommands; // deviceId -> "pending"

  const DeviceState({
    this.devices = const [],
    this.isLoading = false,
    this.isScanning = false,
    this.error,
    this.pendingCommands = const {},
  });

  DeviceState copyWith({
    List<Device>? devices,
    bool? isLoading,
    bool? isScanning,
    String? error,
    Map<String, String>? pendingCommands,
  }) {
    return DeviceState(
      devices: devices ?? this.devices,
      isLoading: isLoading ?? this.isLoading,
      isScanning: isScanning ?? this.isScanning,
      error: error,
      pendingCommands: pendingCommands ?? this.pendingCommands,
    );
  }
}

/// Manages IoT device list and commands with optimistic updates,
/// real-time WebSocket updates, and polling fallback.
final deviceProvider =
    StateNotifierProvider<DeviceNotifier, DeviceState>((ref) {
  final authState = ref.watch(authProvider);
  return DeviceNotifier(token: authState.token);
});

class DeviceNotifier extends StateNotifier<DeviceState> {
  DeviceService? _service;
  WebSocketService? _webSocketService;

  StreamSubscription<Map<String, dynamic>>? _wsSubscription;
  StreamSubscription<WebSocketConnectionState>? _wsStateSubscription;
  Timer? _pollingTimer;
  Timer? _errorDismissTimer;

  /// Tracks whether WebSocket is currently connected for polling fallback logic.
  bool _isWebSocketConnected = false;

  DeviceNotifier({String? token, WebSocketService? webSocketService})
      : super(const DeviceState()) {
    if (token != null) {
      _service = DeviceService(token: token);
    }
    _webSocketService = webSocketService;
  }

  /// Testing-only constructor that allows injecting a custom DeviceService.
  DeviceNotifier.withService({
    required DeviceService service,
    WebSocketService? webSocketService,
  }) : super(const DeviceState()) {
    _service = service;
    _webSocketService = webSocketService;
  }

  /// Sets the WebSocketService for real-time updates and starts subscriptions.
  void setWebSocketService(WebSocketService webSocketService) {
    _webSocketService = webSocketService;
    _startRealtimeUpdates();
    _startPollingFallback();
  }

  DateTime? _lastFetchedAt;
  static const Duration _cacheTtl = Duration(seconds: 30);

  /// Fetch all devices from the backend with loading state.
  Future<void> fetchDevices({bool force = false}) async {
    if (_service == null || state.isLoading) return;
    if (!force &&
        _lastFetchedAt != null &&
        DateTime.now().difference(_lastFetchedAt!) < _cacheTtl) {
      return;
    }

    state = state.copyWith(isLoading: true, error: null);

    try {
      final devices = await _service!.fetchDevices();
      if (!mounted) return;
      _lastFetchedAt = DateTime.now();
      state = state.copyWith(devices: devices, isLoading: false);
    } catch (e) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: e.toString(),
      );
    }
  }

  /// Send a command to a specific device with optimistic update.
  ///
  /// Steps:
  /// 1. Save current state of the device (snapshot)
  /// 2. Update UI with "pending" state for that device
  /// 3. Send command to backend via DeviceService
  /// 4. On success: update device with confirmed state from backend response
  /// 5. On failure (error or timeout 10s): revert to snapshot, show error for 5s
  Future<void> sendCommand(
    String deviceId,
    String action, {
    Map<String, dynamic>? params,
  }) async {
    if (_service == null) return;

    // 1. Save snapshot of the current device state
    final currentDevices = List<Device>.from(state.devices);
    final deviceIndex =
        currentDevices.indexWhere((d) => d.deviceId == deviceId);
    if (deviceIndex == -1) return;

    final snapshot = currentDevices[deviceIndex];

    // 2. Mark command as pending
    final updatedPending = Map<String, String>.from(state.pendingCommands);
    updatedPending[deviceId] = 'pending';
    state = state.copyWith(pendingCommands: updatedPending);

    try {
      // 3. Send command to backend
      final response =
          await _service!.sendCommand(deviceId, action, params: params);

      if (!mounted) return;

      // 4. On success: update device with confirmed state from backend
      final confirmedDevices = List<Device>.from(state.devices);
      final idx =
          confirmedDevices.indexWhere((d) => d.deviceId == deviceId);
      if (idx != -1) {
        final updatedDevice = _applyConfirmedState(
          confirmedDevices[idx],
          response,
        );
        confirmedDevices[idx] = updatedDevice;
      }

      // Remove pending status
      final clearedPending = Map<String, String>.from(state.pendingCommands);
      clearedPending.remove(deviceId);

      state = state.copyWith(
        devices: confirmedDevices,
        pendingCommands: clearedPending,
      );
    } catch (e) {
      if (!mounted) return;

      // 5. On failure: revert to snapshot, show error for 5 seconds
      final revertedDevices = List<Device>.from(state.devices);
      final idx =
          revertedDevices.indexWhere((d) => d.deviceId == deviceId);
      if (idx != -1) {
        revertedDevices[idx] = snapshot;
      }

      // Remove pending status
      final clearedPending = Map<String, String>.from(state.pendingCommands);
      clearedPending.remove(deviceId);

      state = state.copyWith(
        devices: revertedDevices,
        pendingCommands: clearedPending,
        error: e.toString(),
      );

      // Dismiss error after 5 seconds
      _errorDismissTimer?.cancel();
      _errorDismissTimer = Timer(const Duration(seconds: 5), () {
        if (mounted) {
          state = state.copyWith(error: null);
        }
      });
    }
  }

  /// Subscribe to WebSocket messages for real-time device_update events.
  void _startRealtimeUpdates() {
    if (_webSocketService == null) return;

    // Cancel existing subscription if any
    _wsSubscription?.cancel();
    _wsStateSubscription?.cancel();

    // Listen to WebSocket messages for device_update events
    _wsSubscription = _webSocketService!.messages.listen((message) {
      if (message['type'] == 'device_update') {
        _handleDeviceUpdate(message);
      }
    });

    // Track WebSocket connection state for polling fallback
    _wsStateSubscription =
        _webSocketService!.connectionState.listen((connectionState) {
      final wasConnected = _isWebSocketConnected;
      _isWebSocketConnected =
          connectionState == WebSocketConnectionState.connected;

      // If WebSocket just disconnected, start polling; if reconnected, stop polling
      if (wasConnected && !_isWebSocketConnected) {
        _startPollingFallback();
      } else if (!wasConnected && _isWebSocketConnected) {
        _stopPollingFallback();
      }
    });

    // Check current connection state
    _isWebSocketConnected = _webSocketService!.isConnected;
  }

  /// Handle a device_update event received from WebSocket.
  ///
  /// Expected format:
  /// ```json
  /// {
  ///   "type": "device_update",
  ///   "device_id": "esp32-001",
  ///   "state": {"power": true, "brightness": 80},
  ///   "status": "online"
  /// }
  /// ```
  void _handleDeviceUpdate(Map<String, dynamic> message) {
    if (!mounted) return;

    final updateDeviceId = message['device_id'] as String?;
    if (updateDeviceId == null) return;

    // Don't override device state if there's a pending command for it
    if (state.pendingCommands.containsKey(updateDeviceId)) return;

    final updatedDevices = List<Device>.from(state.devices);
    final idx = updatedDevices.indexWhere((d) => d.deviceId == updateDeviceId);

    if (idx != -1) {
      final device = updatedDevices[idx];
      updatedDevices[idx] = device.copyWith(
        state: message['state'] as Map<String, dynamic>? ?? device.state,
        status: message['status'] as String? ?? device.status,
      );
      state = state.copyWith(devices: updatedDevices);
    }
  }

  /// Start polling fallback every 30s when WebSocket is inactive.
  void _startPollingFallback() {
    // Only start polling if WebSocket is not connected
    if (_isWebSocketConnected) return;

    // Cancel existing timer to avoid duplicates
    _pollingTimer?.cancel();

    _pollingTimer = Timer.periodic(const Duration(seconds: 30), (_) {
      if (!_isWebSocketConnected && mounted) {
        fetchDevices();
      }
    });
  }

  /// Stop polling fallback (when WebSocket reconnects).
  void _stopPollingFallback() {
    _pollingTimer?.cancel();
    _pollingTimer = null;
  }

  /// Apply confirmed state from backend response to a device.
  Device _applyConfirmedState(
    Device device,
    Map<String, dynamic> response,
  ) {
    // Backend may return the full device or just updated fields
    if (response.containsKey('device')) {
      return Device.fromJson(response['device'] as Map<String, dynamic>);
    }

    return device.copyWith(
      state: response['state'] as Map<String, dynamic>? ?? device.state,
      status: response['status'] as String? ?? device.status,
    );
  }

  /// Trigger active MQTT discovery scan and update device list.
  Future<Map<String, dynamic>?> discoverDevices() async {
    if (_service == null || state.isScanning) return null;
    state = state.copyWith(isScanning: true, error: null);
    try {
      final result = await _service!.discoverDevices();
      if (!mounted) return result;
      _lastFetchedAt = DateTime.now();
      final devices = result['devices'] as List<Device>? ?? state.devices;
      state = state.copyWith(
        devices: devices,
        isScanning: false,
      );
      return result;
    } catch (e) {
      if (!mounted) return null;
      state = state.copyWith(
        isScanning: false,
        error: e.toString(),
      );
      return null;
    }
  }

  /// Register a new IoT device manually.
  Future<bool> createDevice({
    required String deviceId,
    required String name,
    required String type,
    List<String> capabilities = const ['turn_on', 'turn_off'],
    String status = 'online',
  }) async {
    if (_service == null) return false;
    try {
      final created = await _service!.createDevice(
        deviceId: deviceId,
        name: name,
        type: type,
        capabilities: capabilities,
        status: status,
      );
      if (!mounted) return true;
      _lastFetchedAt = DateTime.now();
      state = state.copyWith(
        devices: [...state.devices, created],
        error: null,
      );
      return true;
    } catch (e) {
      if (!mounted) return false;
      state = state.copyWith(error: e.toString());
      return false;
    }
  }

  /// Remove a registered IoT device.
  Future<bool> deleteDevice(String deviceId) async {
    if (_service == null) return false;
    try {
      await _service!.deleteDevice(deviceId);
      if (!mounted) return true;
      _lastFetchedAt = DateTime.now();
      state = state.copyWith(
        devices: state.devices.where((d) => d.deviceId != deviceId).toList(),
        error: null,
      );
      return true;
    } catch (e) {
      if (!mounted) return false;
      state = state.copyWith(error: e.toString());
      return false;
    }
  }

  @override
  void dispose() {
    _wsSubscription?.cancel();
    _wsStateSubscription?.cancel();
    _pollingTimer?.cancel();
    _errorDismissTimer?.cancel();
    super.dispose();
  }
}
