import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/models/routine.dart';
import 'package:Hermione_app/providers/routine_provider.dart';
import 'package:Hermione_app/validators/routine_validator.dart';

/// Routines management screen showing configured automation routines.
///
/// Displays a list of routines with name, trigger type, action count,
/// and active/inactive toggle. Supports create, edit, and delete operations
/// with inline validation and confirmation dialogs.
class RoutinesScreen extends ConsumerStatefulWidget {
  const RoutinesScreen({super.key});

  @override
  ConsumerState<RoutinesScreen> createState() => _RoutinesScreenState();
}

class _RoutinesScreenState extends ConsumerState<RoutinesScreen> {
  @override
  void initState() {
    super.initState();
    Future.microtask(() => ref.read(routineProvider.notifier).fetchRoutines());
  }

  @override
  Widget build(BuildContext context) {
    final routineState = ref.watch(routineProvider);

    // Show error snackbar when error changes
    ref.listen<RoutineState>(routineProvider, (prev, next) {
      if (next.error != null && next.error != prev?.error) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(next.error!),
            backgroundColor: Colors.red.shade700,
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
    });

    return Scaffold(
      body: _buildBody(routineState),
      floatingActionButton: FloatingActionButton(
        onPressed: () => _showRoutineForm(context),
        backgroundColor: Colors.teal,
        child: const Icon(Icons.add),
      ),
    );
  }

  Widget _buildBody(RoutineState routineState) {
    if (routineState.isLoading && routineState.routines.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }

    if (routineState.error != null && routineState.routines.isEmpty) {
      return Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(Icons.error_outline, size: 48, color: Colors.red),
            const SizedBox(height: 16),
            Text(routineState.error!),
            const SizedBox(height: 16),
            FilledButton(
              onPressed: () =>
                  ref.read(routineProvider.notifier).fetchRoutines(force: true),
              child: const Text('Tentar novamente'),
            ),
          ],
        ),
      );
    }

    if (routineState.routines.isEmpty) {
      return const Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.auto_awesome, size: 48, color: Colors.grey),
            SizedBox(height: 16),
            Text('Nenhuma rotina configurada'),
            SizedBox(height: 8),
            Text(
              'Toque no + para criar uma rotina',
              style: TextStyle(color: Colors.grey),
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: () =>
          ref.read(routineProvider.notifier).fetchRoutines(force: true),
      child: ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: routineState.routines.length,
        itemBuilder: (context, index) {
          final routine = routineState.routines[index];
          return _RoutineCard(
            routine: routine,
            onToggle: () => ref
                .read(routineProvider.notifier)
                .toggleActive(routine.id),
            onEdit: () => _showRoutineForm(context, routine: routine),
            onDelete: () => _confirmDelete(context, routine),
          );
        },
      ),
    );
  }

  void _showRoutineForm(BuildContext context, {Routine? routine}) {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Theme.of(context).colorScheme.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      builder: (ctx) => _RoutineFormSheet(
        routine: routine,
        onSave: (newRoutine) {
          if (routine != null) {
            ref.read(routineProvider.notifier).updateRoutine(newRoutine);
          } else {
            ref.read(routineProvider.notifier).createRoutine(newRoutine);
          }
        },
      ),
    );
  }

  Future<void> _confirmDelete(BuildContext context, Routine routine) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Excluir rotina'),
        content: Text('Deseja excluir a rotina "${routine.name}"?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            style: FilledButton.styleFrom(backgroundColor: Colors.red),
            child: const Text('Excluir'),
          ),
        ],
      ),
    );

    if (confirmed == true) {
      ref.read(routineProvider.notifier).deleteRoutine(routine.id);
    }
  }
}

/// Individual routine card widget showing routine info and controls.
class _RoutineCard extends StatelessWidget {
  final Routine routine;
  final VoidCallback onToggle;
  final VoidCallback onEdit;
  final VoidCallback onDelete;

  const _RoutineCard({
    required this.routine,
    required this.onToggle,
    required this.onEdit,
    required this.onDelete,
  });

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  _triggerIcon,
                  size: 20,
                  color: routine.isActive
                      ? Colors.tealAccent
                      : Colors.grey,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    routine.name,
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w600,
                      color: routine.isActive ? null : Colors.grey,
                    ),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Switch(
                  value: routine.isActive,
                  onChanged: (_) => onToggle(),
                  activeColor: Colors.tealAccent,
                ),
              ],
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                _buildTriggerChip(),
                const SizedBox(width: 8),
                _buildActionCountChip(),
                const Spacer(),
                IconButton(
                  icon: const Icon(Icons.edit_outlined, size: 20),
                  onPressed: onEdit,
                  tooltip: 'Editar',
                  visualDensity: VisualDensity.compact,
                ),
                IconButton(
                  icon: const Icon(Icons.delete_outline, size: 20),
                  onPressed: onDelete,
                  tooltip: 'Excluir',
                  color: Colors.red.shade300,
                  visualDensity: VisualDensity.compact,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  IconData get _triggerIcon {
    return routine.trigger.type == TriggerType.time
        ? Icons.access_time
        : Icons.device_hub;
  }

  Widget _buildTriggerChip() {
    final label = routine.trigger.type == TriggerType.time
        ? 'Horário: ${routine.trigger.time ?? "--:--"}'
        : 'Condição';

    return Chip(
      avatar: Icon(_triggerIcon, size: 16),
      label: Text(label, style: const TextStyle(fontSize: 12)),
      visualDensity: VisualDensity.compact,
      padding: EdgeInsets.zero,
    );
  }

  Widget _buildActionCountChip() {
    final count = routine.actions.length;
    return Chip(
      avatar: const Icon(Icons.bolt, size: 16),
      label: Text(
        '$count ${count == 1 ? "ação" : "ações"}',
        style: const TextStyle(fontSize: 12),
      ),
      visualDensity: VisualDensity.compact,
      padding: EdgeInsets.zero,
    );
  }
}

/// Bottom sheet form for creating or editing a routine.
class _RoutineFormSheet extends StatefulWidget {
  final Routine? routine;
  final void Function(Routine routine) onSave;

  const _RoutineFormSheet({
    this.routine,
    required this.onSave,
  });

  @override
  State<_RoutineFormSheet> createState() => _RoutineFormSheetState();
}

class _RoutineFormSheetState extends State<_RoutineFormSheet> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _nameController;
  late final TextEditingController _timeController;
  late final TextEditingController _deviceIdController;
  late final TextEditingController _actionController;

  late TriggerType _triggerType;
  late bool _isActive;
  final List<RoutineAction> _actions = [];

  String? _nameError;
  String? _triggerError;
  String? _actionsError;

  @override
  void initState() {
    super.initState();
    final routine = widget.routine;
    _nameController = TextEditingController(text: routine?.name ?? '');
    _timeController = TextEditingController(
      text: routine?.trigger.time ?? '',
    );
    _deviceIdController = TextEditingController();
    _actionController = TextEditingController();
    _triggerType = routine?.trigger.type ?? TriggerType.time;
    _isActive = routine?.isActive ?? true;
    if (routine != null) {
      _actions.addAll(routine.actions);
    }
  }

  @override
  void dispose() {
    _nameController.dispose();
    _timeController.dispose();
    _deviceIdController.dispose();
    _actionController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final isEditing = widget.routine != null;
    return Padding(
      padding: EdgeInsets.only(
        left: 24,
        right: 24,
        top: 24,
        bottom: MediaQuery.of(context).viewInsets.bottom + 24,
      ),
      child: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              // Header
              Row(
                children: [
                  Text(
                    isEditing ? 'Editar Rotina' : 'Nova Rotina',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const Spacer(),
                  IconButton(
                    onPressed: () => Navigator.of(context).pop(),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
              const SizedBox(height: 24),

              // Name field
              TextField(
                controller: _nameController,
                decoration: InputDecoration(
                  labelText: 'Nome da rotina',
                  hintText: 'Ex: Boa noite',
                  border: const OutlineInputBorder(),
                  errorText: _nameError,
                  counterText: '${_nameController.text.length}/64',
                ),
                maxLength: 64,
                onChanged: (_) {
                  setState(() => _nameError = null);
                },
              ),
              const SizedBox(height: 16),

              // Trigger type selector
              Text(
                'Tipo de Trigger',
                style: Theme.of(context).textTheme.titleSmall,
              ),
              const SizedBox(height: 8),
              SegmentedButton<TriggerType>(
                segments: const [
                  ButtonSegment(
                    value: TriggerType.time,
                    label: Text('Horário'),
                    icon: Icon(Icons.access_time),
                  ),
                  ButtonSegment(
                    value: TriggerType.condition,
                    label: Text('Condição'),
                    icon: Icon(Icons.device_hub),
                  ),
                ],
                selected: {_triggerType},
                onSelectionChanged: (set) {
                  setState(() {
                    _triggerType = set.first;
                    _triggerError = null;
                  });
                },
              ),
              const SizedBox(height: 16),

              // Trigger config
              if (_triggerType == TriggerType.time)
                TextField(
                  controller: _timeController,
                  decoration: InputDecoration(
                    labelText: 'Horário (HH:MM)',
                    hintText: '22:30',
                    border: const OutlineInputBorder(),
                    prefixIcon: const Icon(Icons.access_time),
                    errorText: _triggerError,
                  ),
                  keyboardType: TextInputType.datetime,
                  onChanged: (_) {
                    setState(() => _triggerError = null);
                  },
                ),

              if (_triggerType == TriggerType.condition)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (_triggerError != null)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 8),
                            child: Text(
                              _triggerError!,
                              style: TextStyle(
                                color: Theme.of(context).colorScheme.error,
                                fontSize: 12,
                              ),
                            ),
                          ),
                        const Text(
                          'Condição baseada em dispositivo',
                          style: TextStyle(fontSize: 12, color: Colors.grey),
                        ),
                      ],
                    ),
                  ),
                ),

              const SizedBox(height: 24),

              // Actions section
              Row(
                children: [
                  Text(
                    'Ações (${_actions.length}/20)',
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                  const Spacer(),
                  if (_actions.length < 20)
                    TextButton.icon(
                      onPressed: _showAddActionDialog,
                      icon: const Icon(Icons.add, size: 18),
                      label: const Text('Adicionar'),
                    ),
                ],
              ),
              if (_actionsError != null)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    _actionsError!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                      fontSize: 12,
                    ),
                  ),
                ),
              const SizedBox(height: 8),

              // Actions list
              if (_actions.isEmpty)
                const Card(
                  child: Padding(
                    padding: EdgeInsets.all(16),
                    child: Center(
                      child: Text(
                        'Nenhuma ação adicionada',
                        style: TextStyle(color: Colors.grey),
                      ),
                    ),
                  ),
                )
              else
                ...List.generate(_actions.length, (index) {
                  final action = _actions[index];
                  return Card(
                    margin: const EdgeInsets.only(bottom: 8),
                    child: ListTile(
                      dense: true,
                      leading: const Icon(Icons.bolt, size: 20),
                      title: Text(action.action),
                      subtitle: Text(
                        'Dispositivo: ${action.deviceId}',
                        style: const TextStyle(fontSize: 12),
                      ),
                      trailing: IconButton(
                        icon: const Icon(Icons.remove_circle_outline,
                            size: 20, color: Colors.red),
                        onPressed: () {
                          setState(() {
                            _actions.removeAt(index);
                            _actionsError = null;
                          });
                        },
                      ),
                    ),
                  );
                }),

              const SizedBox(height: 24),

              // Save button
              FilledButton(
                onPressed: _onSave,
                style: FilledButton.styleFrom(
                  backgroundColor: Colors.teal,
                  minimumSize: const Size.fromHeight(48),
                ),
                child: Text(isEditing ? 'Salvar Alterações' : 'Criar Rotina'),
              ),
              const SizedBox(height: 16),
            ],
          ),
        ),
      ),
    );
  }

  void _showAddActionDialog() {
    _deviceIdController.clear();
    _actionController.clear();

    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Adicionar Ação'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: _deviceIdController,
              decoration: const InputDecoration(
                labelText: 'ID do Dispositivo',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _actionController,
              decoration: const InputDecoration(
                labelText: 'Ação (ex: ligar, desligar)',
                border: OutlineInputBorder(),
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () {
              if (_deviceIdController.text.isNotEmpty &&
                  _actionController.text.isNotEmpty) {
                setState(() {
                  _actions.add(RoutineAction(
                    deviceId: _deviceIdController.text.trim(),
                    action: _actionController.text.trim(),
                  ));
                  _actionsError = null;
                });
                Navigator.of(ctx).pop();
              }
            },
            child: const Text('Adicionar'),
          ),
        ],
      ),
    );
  }

  void _onSave() {
    // Inline validation
    bool hasError = false;

    final name = _nameController.text.trim();
    if (name.isEmpty || name.length > 64) {
      setState(() => _nameError = name.isEmpty
          ? 'Nome obrigatório'
          : 'Máximo 64 caracteres');
      hasError = true;
    }

    if (_triggerType == TriggerType.time) {
      final timeRegex = RegExp(r'^([01]\d|2[0-3]):([0-5]\d)$');
      if (!timeRegex.hasMatch(_timeController.text.trim())) {
        setState(
            () => _triggerError = 'Formato inválido. Use HH:MM (ex: 22:30)');
        hasError = true;
      }
    }

    if (_actions.isEmpty) {
      setState(() => _actionsError = 'Defina ao menos 1 ação');
      hasError = true;
    }

    if (hasError) return;

    final trigger = RoutineTrigger(
      type: _triggerType,
      time: _triggerType == TriggerType.time
          ? _timeController.text.trim()
          : null,
      condition: _triggerType == TriggerType.condition
          ? const DeviceCondition(
              deviceId: '',
              property: '',
              operator: '==',
              value: null,
            )
          : null,
    );

    final now = DateTime.now();
    final routine = Routine(
      id: widget.routine?.id ?? '',
      name: name,
      trigger: trigger,
      actions: List.from(_actions),
      isActive: _isActive,
      createdAt: widget.routine?.createdAt ?? now,
      updatedAt: now,
    );

    // Validate with RoutineValidator for full consistency
    final validation = RoutineValidator.validateRoutine(routine);
    if (!validation.isValid) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(validation.errorMessage ?? 'Erro de validação'),
          backgroundColor: Colors.red.shade700,
          behavior: SnackBarBehavior.floating,
        ),
      );
      return;
    }

    widget.onSave(routine);
    Navigator.of(context).pop();
  }
}
