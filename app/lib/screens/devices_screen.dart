import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/models/device.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/providers/device_provider.dart';

/// Device control panel showing registered IoT devices.
///
/// Features:
/// - ListView.builder for efficient rendering of 100+ devices at 60fps
/// - Shimmer loading placeholders during initial fetch
/// - Command buttons with visual pending state
/// - Error auto-dismiss after 5s (handled by DeviceProvider)
/// - Retry button when loading fails and device list is empty
class DevicesScreen extends ConsumerStatefulWidget {
  const DevicesScreen({super.key});

  @override
  ConsumerState<DevicesScreen> createState() => _DevicesScreenState();
}

class _DevicesScreenState extends ConsumerState<DevicesScreen> {
  @override
  void initState() {
    super.initState();
    Future.microtask(() {
      final notifier = ref.read(deviceProvider.notifier);
      // Wire WebSocket service for real-time device updates
      final wsService = ref.read(webSocketServiceProvider);
      notifier.setWebSocketService(wsService);
      // Fetch initial device list
      notifier.fetchDevices();
    });
  }

  @override
  Widget build(BuildContext context) {
    final deviceState = ref.watch(deviceProvider);

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: Row(
            children: [
              const Text(
                'Dispositivos IoT',
                style: TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const Spacer(),
              OutlinedButton.icon(
                key: const Key('discover_mqtt_button'),
                onPressed:
                    deviceState.isScanning ? null : () => _scanMqtt(context),
                icon: deviceState.isScanning
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.radar, size: 18),
                label: Text(
                  deviceState.isScanning ? 'Buscando...' : 'Procurar MQTT',
                ),
              ),
              const SizedBox(width: 8),
              FilledButton.icon(
                key: const Key('add_device_button'),
                onPressed: () => _showAddDeviceDialog(context),
                icon: const Icon(Icons.add, size: 18),
                label: const Text('Adicionar'),
              ),
            ],
          ),
        ),
        // Error banner (auto-dismisses after 5s via DeviceProvider)
        if (deviceState.error != null && deviceState.devices.isNotEmpty)
          _DeviceErrorBanner(error: deviceState.error!),
        Expanded(child: _buildBody(deviceState)),
      ],
    );
  }

  Widget _buildBody(DeviceState deviceState) {
    // Loading shimmer during initial fetch
    if (deviceState.isLoading && deviceState.devices.isEmpty) {
      return const _ShimmerDeviceList();
    }

    // Error state with retry button when device list is empty
    if (deviceState.error != null && deviceState.devices.isEmpty) {
      return _DeviceErrorState(
        error: deviceState.error!,
        onRetry: () =>
            ref.read(deviceProvider.notifier).fetchDevices(force: true),
      );
    }

    // Empty state
    if (deviceState.devices.isEmpty) {
      return Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(Icons.devices_other, size: 48, color: Colors.grey),
            const SizedBox(height: 16),
            const Text(
              'Nenhum dispositivo registrado',
              style: TextStyle(color: Colors.grey),
            ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 12,
              runSpacing: 8,
              alignment: WrapAlignment.center,
              children: [
                OutlinedButton.icon(
                  onPressed:
                      deviceState.isScanning ? null : () => _scanMqtt(context),
                  icon: deviceState.isScanning
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.radar),
                  label: Text(
                    deviceState.isScanning
                        ? 'Procurando na rede...'
                        : 'Procurar via MQTT',
                  ),
                ),
                FilledButton.icon(
                  onPressed: () => _showAddDeviceDialog(context),
                  icon: const Icon(Icons.add),
                  label: const Text('Adicionar Dispositivo'),
                ),
              ],
            ),
          ],
        ),
      );
    }

    // Device list with pull-to-refresh
    return RefreshIndicator(
      onRefresh: () =>
          ref.read(deviceProvider.notifier).fetchDevices(force: true),
      color: Colors.tealAccent,
      child: ListView.builder(
        padding: const EdgeInsets.all(12),
        itemCount: deviceState.devices.length,
        // Use fixed extent for better performance with 100+ items
        itemExtent: 100,
        itemBuilder: (context, index) {
          final device = deviceState.devices[index];
          final isPending =
              deviceState.pendingCommands.containsKey(device.deviceId);
          return _DeviceCard(
            device: device,
            isPending: isPending,
            onTogglePower: () => _togglePower(device),
            onDelete: () => _confirmDeleteDevice(context, device),
          );
        },
      ),
    );
  }

  void _togglePower(Device device) {
    final isPoweredOn = device.state['power'] == true;
    final action = isPoweredOn ? 'turn_off' : 'turn_on';
    ref.read(deviceProvider.notifier).sendCommand(device.deviceId, action);
  }

  Future<void> _scanMqtt(BuildContext context) async {
    final messenger = ScaffoldMessenger.of(context);
    final res = await ref.read(deviceProvider.notifier).discoverDevices();
    if (!mounted) return;
    if (res == null) {
      final err = ref.read(deviceProvider).error;
      messenger.showSnackBar(
        SnackBar(
          content: Text(err ?? 'Não foi possível executar a busca MQTT.'),
        ),
      );
      return;
    }
    final connected = res['mqtt_connected'] == true;
    final newly = (res['newly_discovered'] as int?) ?? 0;
    final total = (res['total'] as int?) ?? 0;
    messenger.showSnackBar(
      SnackBar(
        content: Text(
          connected
              ? 'Varredura MQTT concluída: $newly novo(s), $total no total.'
              : 'Broker MQTT desconectado no servidor. Exibindo $total dispositivo(s) salvo(s).',
        ),
      ),
    );
  }

  Future<void> _confirmDeleteDevice(BuildContext context, Device device) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Remover dispositivo'),
        content: Text('Deseja remover "${device.name}" (${device.deviceId})?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Remover'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await ref.read(deviceProvider.notifier).deleteDevice(device.deviceId);
    }
  }

  Future<void> _showAddDeviceDialog(BuildContext context) async {
    final nameController = TextEditingController();
    final idController = TextEditingController();
    bool idEditedManually = false;
    String selectedType = 'light';
    String selectedStatus = 'online';
    bool submitting = false;
    String? formError;

    String slugify(String input) {
      const accents = 'áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ';
      const plain = 'aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC';
      var s = input.trim().toLowerCase();
      for (var i = 0; i < accents.length; i++) {
        s = s.replaceAll(accents[i], plain[i]);
      }
      return s
          .replaceAll(RegExp(r'[^a-z0-9]+'), '_')
          .replaceAll(RegExp(r'^_+|_+$'), '');
    }

    List<String> defaultCapabilities(String type) {
      switch (type) {
        case 'light':
          return ['turn_on', 'turn_off', 'set_brightness', 'status'];
        case 'sensor':
          return ['status'];
        default:
          return ['turn_on', 'turn_off', 'status'];
      }
    }

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: const Text('Adicionar Dispositivo'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TextField(
                  controller: nameController,
                  decoration: const InputDecoration(
                    labelText: 'Nome',
                    hintText: 'Ex: Luz da Sala',
                  ),
                  onChanged: (value) {
                    if (!idEditedManually) {
                      idController.text = slugify(value);
                    }
                  },
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: idController,
                  decoration: const InputDecoration(
                    labelText: 'ID do Dispositivo (MQTT)',
                    hintText: 'Ex: luz_sala',
                  ),
                  onChanged: (_) => idEditedManually = true,
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: selectedType,
                  decoration: const InputDecoration(labelText: 'Tipo'),
                  items: const [
                    DropdownMenuItem(value: 'light', child: Text('Lâmpada')),
                    DropdownMenuItem(value: 'switch', child: Text('Interruptor')),
                    DropdownMenuItem(value: 'plug', child: Text('Tomada')),
                    DropdownMenuItem(value: 'sensor', child: Text('Sensor')),
                    DropdownMenuItem(value: 'thermostat', child: Text('Termostato')),
                    DropdownMenuItem(value: 'other', child: Text('Outro')),
                  ],
                  onChanged: (val) {
                    if (val != null) {
                      setDialogState(() => selectedType = val);
                    }
                  },
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: selectedStatus,
                  decoration: const InputDecoration(labelText: 'Status inicial'),
                  items: const [
                    DropdownMenuItem(
                      value: 'online',
                      child: Text('Online (pronto para comandos)'),
                    ),
                    DropdownMenuItem(
                      value: 'offline',
                      child: Text('Offline (aguardando MQTT)'),
                    ),
                  ],
                  onChanged: (val) {
                    if (val != null) {
                      setDialogState(() => selectedStatus = val);
                    }
                  },
                ),
                if (formError != null) ...[
                  const SizedBox(height: 12),
                  Text(
                    formError!,
                    style: const TextStyle(color: Colors.redAccent, fontSize: 12),
                  ),
                ],
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: submitting ? null : () => Navigator.of(ctx).pop(),
              child: const Text('Cancelar'),
            ),
            FilledButton(
              onPressed: submitting
                  ? null
                  : () async {
                      final name = nameController.text.trim();
                      final id = idController.text.trim();
                      if (name.isEmpty || id.isEmpty) {
                        setDialogState(() {
                          formError = 'Informe o nome e o ID do dispositivo.';
                        });
                        return;
                      }
                      setDialogState(() {
                        submitting = true;
                        formError = null;
                      });
                      final ok = await ref
                          .read(deviceProvider.notifier)
                          .createDevice(
                            deviceId: id,
                            name: name,
                            type: selectedType,
                            capabilities: defaultCapabilities(selectedType),
                            status: selectedStatus,
                          );
                      if (!ctx.mounted) return;
                      if (ok) {
                        Navigator.of(ctx).pop();
                      } else {
                        setDialogState(() {
                          submitting = false;
                          formError = ref.read(deviceProvider).error ??
                              'Erro ao cadastrar dispositivo.';
                        });
                      }
                    },
              child: submitting
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('Salvar'),
            ),
          ],
        ),
      ),
    );
  }
}

/// Individual device card showing name, type, status, sensor value,
/// and command buttons with pending state.
class _DeviceCard extends StatelessWidget {
  final Device device;
  final bool isPending;
  final VoidCallback onTogglePower;
  final VoidCallback? onDelete;

  const _DeviceCard({
    required this.device,
    required this.isPending,
    required this.onTogglePower,
    this.onDelete,
  });

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;

    return Card(
      color: colorScheme.surface,
      elevation: 1,
      margin: const EdgeInsets.symmetric(vertical: 4),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: Row(
          children: [
            // Device type icon with status indicator
            _DeviceTypeIcon(device: device),
            const SizedBox(width: 12),
            // Device info (name, type, sensor value)
            Expanded(child: _DeviceInfo(device: device)),
            // Command button with pending state
            _CommandButton(
              device: device,
              isPending: isPending,
              onTogglePower: onTogglePower,
            ),
            if (onDelete != null) ...[
              const SizedBox(width: 4),
              IconButton(
                onPressed: onDelete,
                icon: const Icon(Icons.delete_outline, size: 18),
                tooltip: 'Remover dispositivo',
                color: Colors.grey,
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Device type icon with online/offline badge overlay.
class _DeviceTypeIcon extends StatelessWidget {
  final Device device;

  const _DeviceTypeIcon({required this.device});

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        Container(
          width: 44,
          height: 44,
          decoration: BoxDecoration(
            color: Colors.teal.withOpacity(0.15),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Icon(
            _iconForType(device.type),
            color: Colors.tealAccent,
            size: 24,
          ),
        ),
        // Online/offline status badge
        Positioned(
          right: 0,
          bottom: 0,
          child: Container(
            width: 12,
            height: 12,
            decoration: BoxDecoration(
              color: device.isOnline ? Colors.green : Colors.red.shade400,
              shape: BoxShape.circle,
              border: Border.all(
                color: const Color(0xFF1E1E2E),
                width: 2,
              ),
            ),
          ),
        ),
      ],
    );
  }

  IconData _iconForType(String type) {
    switch (type.toLowerCase()) {
      case 'light':
      case 'luz':
        return Icons.lightbulb_outline;
      case 'switch':
      case 'tomada':
        return Icons.power_outlined;
      case 'sensor':
        return Icons.sensors;
      case 'thermostat':
      case 'termostato':
        return Icons.thermostat;
      case 'camera':
      case 'câmera':
        return Icons.videocam_outlined;
      case 'lock':
      case 'fechadura':
        return Icons.lock_outline;
      case 'fan':
      case 'ventilador':
        return Icons.air;
      default:
        return Icons.devices_other;
    }
  }
}

/// Device information: name (truncated), type, and sensor value.
class _DeviceInfo extends StatelessWidget {
  final Device device;

  const _DeviceInfo({required this.device});

  @override
  Widget build(BuildContext context) {
    final isPoweredOn = device.state['power'] == true;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        // Display name truncated to 50 chars (via model getter)
        Text(
          device.displayName,
          style: const TextStyle(
            fontSize: 14,
            fontWeight: FontWeight.w600,
          ),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        const SizedBox(height: 4),
        Row(
          children: [
            // Device type
            Text(
              device.type,
              style: TextStyle(
                fontSize: 12,
                color: Colors.grey.shade400,
              ),
            ),
            const SizedBox(width: 8),
            // Power state indicator
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              decoration: BoxDecoration(
                color: isPoweredOn
                    ? Colors.teal.withOpacity(0.2)
                    : Colors.grey.withOpacity(0.2),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Text(
                isPoweredOn ? 'Ligado' : 'Desligado',
                style: TextStyle(
                  fontSize: 10,
                  fontWeight: FontWeight.w500,
                  color: isPoweredOn ? Colors.tealAccent : Colors.grey.shade500,
                ),
              ),
            ),
          ],
        ),
        // Sensor value if applicable
        if (device.isSensor && device.sensorValue != null) ...[
          const SizedBox(height: 4),
          Text(
            'Sensor: ${device.sensorValue!.toStringAsFixed(1)}',
            style: TextStyle(
              fontSize: 12,
              color: Colors.tealAccent.withOpacity(0.8),
              fontWeight: FontWeight.w500,
            ),
          ),
        ],
      ],
    );
  }
}

/// Toggle power command button with visual pending state.
class _CommandButton extends StatelessWidget {
  final Device device;
  final bool isPending;
  final VoidCallback onTogglePower;

  const _CommandButton({
    required this.device,
    required this.isPending,
    required this.onTogglePower,
  });

  @override
  Widget build(BuildContext context) {
    final isPoweredOn = device.state['power'] == true;

    if (isPending) {
      // Pending state: show loading indicator
      return Container(
        width: 44,
        height: 44,
        decoration: BoxDecoration(
          color: Colors.teal.withOpacity(0.1),
          borderRadius: BorderRadius.circular(10),
        ),
        child: const Center(
          child: SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(
              strokeWidth: 2,
              color: Colors.tealAccent,
            ),
          ),
        ),
      );
    }

    return IconButton(
      onPressed: device.isOnline ? onTogglePower : null,
      icon: Icon(
        isPoweredOn ? Icons.power_settings_new : Icons.power_settings_new,
        color: device.isOnline
            ? (isPoweredOn ? Colors.tealAccent : Colors.grey.shade500)
            : Colors.grey.shade700,
      ),
      tooltip: isPoweredOn ? 'Desligar' : 'Ligar',
      style: IconButton.styleFrom(
        backgroundColor: device.isOnline
            ? (isPoweredOn
                ? Colors.teal.withOpacity(0.2)
                : Colors.grey.withOpacity(0.1))
            : Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(10),
        ),
      ),
    );
  }
}

/// Error banner shown at the top when a command fails.
/// Auto-dismisses after 5s (handled by DeviceProvider timer).
class _DeviceErrorBanner extends StatelessWidget {
  final String error;

  const _DeviceErrorBanner({required this.error});

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      color: Colors.red.shade900.withOpacity(0.8),
      child: Row(
        children: [
          const Icon(Icons.error_outline, color: Colors.white, size: 18),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              error,
              style: const TextStyle(color: Colors.white, fontSize: 13),
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
            ),
          ),
        ],
      ),
    );
  }
}

/// Full-screen error state with retry button (shown when list is empty).
class _DeviceErrorState extends StatelessWidget {
  final String error;
  final VoidCallback onRetry;

  const _DeviceErrorState({
    required this.error,
    required this.onRetry,
  });

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.wifi_off, size: 48, color: Colors.red.shade300),
            const SizedBox(height: 16),
            Text(
              'Falha ao carregar dispositivos',
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w600,
                color: Colors.grey.shade200,
              ),
            ),
            const SizedBox(height: 8),
            Text(
              error,
              style: TextStyle(fontSize: 13, color: Colors.grey.shade400),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 24),
            FilledButton.icon(
              onPressed: onRetry,
              icon: const Icon(Icons.refresh),
              label: const Text('Tentar novamente'),
              style: FilledButton.styleFrom(
                backgroundColor: Colors.teal,
                foregroundColor: Colors.white,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Shimmer loading placeholder for the device list.
/// Uses a custom shimmer animation without external packages.
class _ShimmerDeviceList extends StatefulWidget {
  const _ShimmerDeviceList();

  @override
  State<_ShimmerDeviceList> createState() => _ShimmerDeviceListState();
}

class _ShimmerDeviceListState extends State<_ShimmerDeviceList>
    with SingleTickerProviderStateMixin {
  late AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1500),
    )..repeat();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, child) {
        return ListView.builder(
          padding: const EdgeInsets.all(12),
          itemCount: 6, // Show 6 shimmer placeholders
          itemBuilder: (context, index) {
            return _ShimmerCard(animation: _controller);
          },
        );
      },
    );
  }
}

/// Single shimmer card placeholder matching the device card layout.
class _ShimmerCard extends StatelessWidget {
  final Animation<double> animation;

  const _ShimmerCard({required this.animation});

  @override
  Widget build(BuildContext context) {
    final shimmerColor = Color.lerp(
      const Color(0xFF2A2A3E),
      const Color(0xFF3A3A4E),
      ((animation.value * 2) % 1.0),
    )!;

    return Card(
      color: const Color(0xFF1E1E2E),
      elevation: 1,
      margin: const EdgeInsets.symmetric(vertical: 4),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
        child: Row(
          children: [
            // Icon placeholder
            Container(
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                color: shimmerColor,
                borderRadius: BorderRadius.circular(10),
              ),
            ),
            const SizedBox(width: 12),
            // Text placeholders
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    height: 14,
                    width: 120,
                    decoration: BoxDecoration(
                      color: shimmerColor,
                      borderRadius: BorderRadius.circular(4),
                    ),
                  ),
                  const SizedBox(height: 8),
                  Container(
                    height: 10,
                    width: 80,
                    decoration: BoxDecoration(
                      color: shimmerColor,
                      borderRadius: BorderRadius.circular(4),
                    ),
                  ),
                ],
              ),
            ),
            // Button placeholder
            Container(
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                color: shimmerColor,
                borderRadius: BorderRadius.circular(10),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
