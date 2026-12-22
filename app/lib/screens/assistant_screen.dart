import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/models/productivity_models.dart';
import 'package:Hermione_app/providers/productivity_provider.dart';

/// Tela de Assistente Pessoal: Tarefas (To-Do), Lembretes e Notas/Listas.
/// Sincronizada com os itens criados pela Hermione no chat ou manualmente.
class AssistantScreen extends ConsumerStatefulWidget {
  const AssistantScreen({super.key});

  @override
  ConsumerState<AssistantScreen> createState() => _AssistantScreenState();
}

class _AssistantScreenState extends ConsumerState<AssistantScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 3, vsync: this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ref.read(productivityProvider.notifier).refreshAll();
    });
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  String _formatDateTime(DateTime dt) {
    final dd = dt.day.toString().padLeft(2, '0');
    final mm = dt.month.toString().padLeft(2, '0');
    final hh = dt.hour.toString().padLeft(2, '0');
    final min = dt.minute.toString().padLeft(2, '0');
    return '$dd/$mm às $hh:$min';
  }

  Future<void> _openCreateDialog() async {
    final tab = _tabController.index;
    if (tab == 0) {
      await _showCreateTaskDialog();
    } else if (tab == 1) {
      await _showCreateReminderDialog();
    } else {
      await _showCreateNoteDialog();
    }
  }

  Future<void> _showCreateTaskDialog() async {
    final titleCtrl = TextEditingController();
    String priority = 'medium';

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          title: const Text('Nova Tarefa'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: titleCtrl,
                autofocus: true,
                decoration: const InputDecoration(labelText: 'O que fazer?'),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                value: priority,
                decoration: const InputDecoration(labelText: 'Prioridade'),
                items: const [
                  DropdownMenuItem(value: 'low', child: Text('Baixa')),
                  DropdownMenuItem(value: 'medium', child: Text('Média')),
                  DropdownMenuItem(value: 'high', child: Text('Alta')),
                ],
                onChanged: (v) {
                  if (v != null) setModalState(() => priority = v);
                },
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Cancelar'),
            ),
            FilledButton(
              onPressed: () async {
                if (titleCtrl.text.trim().isEmpty) return;
                Navigator.of(ctx).pop();
                await ref.read(productivityProvider.notifier).createTask(
                      title: titleCtrl.text.trim(),
                      priority: priority,
                    );
              },
              child: const Text('Salvar'),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _showCreateReminderDialog() async {
    final titleCtrl = TextEditingController();
    int inMinutes = 60;

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          title: const Text('Novo Lembrete'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: titleCtrl,
                autofocus: true,
                decoration: const InputDecoration(labelText: 'Lembrar de quê?'),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<int>(
                value: inMinutes,
                decoration: const InputDecoration(labelText: 'Quando lembrar?'),
                items: const [
                  DropdownMenuItem(value: 15, child: Text('Em 15 minutos')),
                  DropdownMenuItem(value: 30, child: Text('Em 30 minutos')),
                  DropdownMenuItem(value: 60, child: Text('Em 1 hora')),
                  DropdownMenuItem(value: 180, child: Text('Em 3 horas')),
                  DropdownMenuItem(value: 1440, child: Text('Amanhã neste horário')),
                ],
                onChanged: (v) {
                  if (v != null) setModalState(() => inMinutes = v);
                },
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Cancelar'),
            ),
            FilledButton(
              onPressed: () async {
                if (titleCtrl.text.trim().isEmpty) return;
                Navigator.of(ctx).pop();
                await ref.read(productivityProvider.notifier).createReminder(
                      title: titleCtrl.text.trim(),
                      remindAt: DateTime.now().add(Duration(minutes: inMinutes)),
                    );
              },
              child: const Text('Agendar'),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _showCreateNoteDialog() async {
    final titleCtrl = TextEditingController();
    final contentCtrl = TextEditingController();
    String category = 'shopping_list';

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          title: const Text('Nova Nota ou Lista'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: titleCtrl,
                autofocus: true,
                decoration: const InputDecoration(labelText: 'Título'),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                value: category,
                decoration: const InputDecoration(labelText: 'Tipo'),
                items: const [
                  DropdownMenuItem(
                      value: 'shopping_list', child: Text('Lista de Compras')),
                  DropdownMenuItem(value: 'note', child: Text('Nota rápida')),
                  DropdownMenuItem(value: 'idea', child: Text('Ideia')),
                ],
                onChanged: (v) {
                  if (v != null) setModalState(() => category = v);
                },
              ),
              const SizedBox(height: 12),
              TextField(
                controller: contentCtrl,
                maxLines: 3,
                decoration: InputDecoration(
                  labelText: category == 'shopping_list'
                      ? 'Itens (um por linha ou separados por vírgula)'
                      : 'Conteúdo',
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
              onPressed: () async {
                if (titleCtrl.text.trim().isEmpty) return;
                Navigator.of(ctx).pop();
                final raw = contentCtrl.text.trim();
                final items = category == 'shopping_list'
                    ? raw
                        .split(RegExp(r'[\n,]'))
                        .map((e) => e.trim())
                        .where((e) => e.isNotEmpty)
                        .toList()
                    : <String>[];
                await ref.read(productivityProvider.notifier).createNote(
                      title: titleCtrl.text.trim(),
                      content: category == 'shopping_list' ? '' : raw,
                      category: category,
                      items: items,
                    );
              },
              child: const Text('Salvar'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(productivityProvider);

    return Scaffold(
      body: Column(
        children: [
          TabBar(
            controller: _tabController,
            indicatorColor: Colors.tealAccent,
            labelColor: Colors.tealAccent,
            unselectedLabelColor: Colors.grey.shade400,
            tabs: [
              Tab(
                text: 'Tarefas (${state.tasks.where((t) => !t.isDone).length})',
              ),
              Tab(text: 'Lembretes (${state.reminders.length})'),
              Tab(text: 'Listas (${state.notes.length})'),
            ],
          ),
          if (state.error != null)
            Padding(
              padding: const EdgeInsets.all(8.0),
              child: Text(
                state.error!,
                style: TextStyle(color: Colors.red.shade300, fontSize: 13),
              ),
            ),
          Expanded(
            child: TabBarView(
              controller: _tabController,
              children: [
                _buildTasksTab(state),
                _buildRemindersTab(state),
                _buildNotesTab(state),
              ],
            ),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton(
        key: const Key('assistant_add_fab'),
        backgroundColor: Colors.teal,
        foregroundColor: Colors.white,
        onPressed: _openCreateDialog,
        tooltip: 'Adicionar',
        child: const Icon(Icons.add),
      ),
    );
  }

  Widget _buildTasksTab(ProductivityState state) {
    if (state.isLoading && state.tasks.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    if (state.tasks.isEmpty) {
      return RefreshIndicator(
        onRefresh: () =>
            ref.read(productivityProvider.notifier).refreshAll(force: true),
        child: ListView(
          children: const [
            SizedBox(height: 80),
            Center(
              child: Text(
                'Nenhuma tarefa ainda.\nPeça à Hermione no chat ou toque em +.',
                textAlign: TextAlign.center,
                style: TextStyle(color: Colors.grey),
              ),
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: () => ref.read(productivityProvider.notifier).refreshAll(),
      child: ListView.builder(
        padding: const EdgeInsets.all(12),
        itemCount: state.tasks.length,
        itemBuilder: (context, index) {
          final task = state.tasks[index];
          final priorityColor = task.priority == 'high'
              ? Colors.redAccent
              : task.priority == 'low'
                  ? Colors.blueGrey
                  : Colors.amber;

          return Card(
            margin: const EdgeInsets.only(bottom: 8),
            child: ListTile(
              leading: Checkbox(
                value: task.isDone,
                activeColor: Colors.teal,
                onChanged: (_) =>
                    ref.read(productivityProvider.notifier).toggleTaskDone(task),
              ),
              title: Text(
                task.title,
                style: TextStyle(
                  decoration: task.isDone ? TextDecoration.lineThrough : null,
                  color: task.isDone ? Colors.grey : null,
                ),
              ),
              subtitle: task.dueAt != null
                  ? Text('Prazo: ${_formatDateTime(task.dueAt!)}')
                  : null,
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: priorityColor,
                      shape: BoxShape.circle,
                    ),
                  ),
                  IconButton(
                    icon: const Icon(Icons.delete_outline, size: 20),
                    onPressed: () => ref
                        .read(productivityProvider.notifier)
                        .deleteTask(task.id),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }

  Widget _buildRemindersTab(ProductivityState state) {
    if (state.isLoading && state.reminders.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    if (state.reminders.isEmpty) {
      return RefreshIndicator(
        onRefresh: () =>
            ref.read(productivityProvider.notifier).refreshAll(force: true),
        child: ListView(
          children: const [
            SizedBox(height: 80),
            Center(
              child: Text(
                'Nenhum lembrete agendado.\nExperimente dizer no chat: "Me lembra em 30 min...".',
                textAlign: TextAlign.center,
                style: TextStyle(color: Colors.grey),
              ),
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: () => ref.read(productivityProvider.notifier).refreshAll(),
      child: ListView.builder(
        padding: const EdgeInsets.all(12),
        itemCount: state.reminders.length,
        itemBuilder: (context, index) {
          final rem = state.reminders[index];
          return Card(
            margin: const EdgeInsets.only(bottom: 8),
            child: ListTile(
              leading: const Icon(Icons.alarm, color: Colors.tealAccent),
              title: Text(rem.title),
              subtitle: Text(_formatDateTime(rem.remindAt)),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  IconButton(
                    tooltip: 'Adiar 15 min',
                    icon: const Icon(Icons.snooze, size: 20),
                    onPressed: () => ref
                        .read(productivityProvider.notifier)
                        .snoozeReminder(rem.id),
                  ),
                  IconButton(
                    icon: const Icon(Icons.delete_outline, size: 20),
                    onPressed: () => ref
                        .read(productivityProvider.notifier)
                        .deleteReminder(rem.id),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }

  Widget _buildNotesTab(ProductivityState state) {
    if (state.isLoading && state.notes.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    if (state.notes.isEmpty) {
      return RefreshIndicator(
        onRefresh: () =>
            ref.read(productivityProvider.notifier).refreshAll(force: true),
        child: ListView(
          children: const [
            SizedBox(height: 80),
            Center(
              child: Text(
                'Nenhuma nota ou lista salva.\nPeça à Hermione: "Adiciona leite e café na lista de compras".',
                textAlign: TextAlign.center,
                style: TextStyle(color: Colors.grey),
              ),
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: () => ref.read(productivityProvider.notifier).refreshAll(),
      child: ListView.builder(
        padding: const EdgeInsets.all(12),
        itemCount: state.notes.length,
        itemBuilder: (context, index) {
          final note = state.notes[index];
          return Card(
            margin: const EdgeInsets.only(bottom: 10),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(
                        note.category == 'shopping_list'
                            ? Icons.shopping_cart_outlined
                            : Icons.sticky_note_2_outlined,
                        color: Colors.tealAccent,
                        size: 20,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          note.title,
                          style: const TextStyle(
                            fontWeight: FontWeight.bold,
                            fontSize: 15,
                          ),
                        ),
                      ),
                      IconButton(
                        icon: const Icon(Icons.delete_outline, size: 20),
                        onPressed: () => ref
                            .read(productivityProvider.notifier)
                            .deleteNote(note.id),
                      ),
                    ],
                  ),
                  if (note.content.isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Text(note.content),
                  ],
                  if (note.items.isNotEmpty) ...[
                    const SizedBox(height: 6),
                    ...List.generate(note.items.length, (itemIdx) {
                      final item = note.items[itemIdx];
                      return CheckboxListTile(
                        dense: true,
                        contentPadding: EdgeInsets.zero,
                        controlAffinity: ListTileControlAffinity.leading,
                        value: item.checked,
                        activeColor: Colors.teal,
                        title: Text(
                          item.text,
                          style: TextStyle(
                            decoration: item.checked
                                ? TextDecoration.lineThrough
                                : null,
                            color: item.checked ? Colors.grey : null,
                          ),
                        ),
                        onChanged: (_) => ref
                            .read(productivityProvider.notifier)
                            .toggleNoteItem(note, itemIdx),
                      );
                    }),
                  ],
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}
