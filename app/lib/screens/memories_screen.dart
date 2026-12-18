import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/providers/memory_provider.dart';

/// Tela para o usuário visualizar, adicionar, editar e apagar as memórias de longo prazo da Hermione.
class MemoriesScreen extends ConsumerStatefulWidget {
  const MemoriesScreen({super.key});

  @override
  ConsumerState<MemoriesScreen> createState() => _MemoriesScreenState();
}

class _MemoriesScreenState extends ConsumerState<MemoriesScreen> {
  static const Map<String, String> _categoryLabels = {
    'routine': 'Rotina',
    'preference': 'Preferência',
    'person': 'Pessoa',
    'project': 'Projeto',
    'goal': 'Meta',
    'health': 'Saúde',
    'fact': 'Fato',
  };

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ref.read(memoryProvider.notifier).refresh();
    });
  }

  Future<void> _openEditor({UserMemoryItem? existing}) async {
    final contentCtrl = TextEditingController(text: existing?.content ?? '');
    String category = existing?.category ?? 'routine';
    int importance = existing?.importance ?? 3;

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          title: Text(existing == null ? 'Nova Memória' : 'Editar Memória'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: contentCtrl,
                  autofocus: true,
                  maxLines: 3,
                  decoration: const InputDecoration(
                    labelText: 'O que a Hermione deve lembrar?',
                    hintText: 'Ex.: Toda terça tenho academia às 19h',
                  ),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: category,
                  decoration: const InputDecoration(labelText: 'Categoria'),
                  items: _categoryLabels.entries
                      .map((e) =>
                          DropdownMenuItem(value: e.key, child: Text(e.value)))
                      .toList(),
                  onChanged: (v) {
                    if (v != null) setModalState(() => category = v);
                  },
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<int>(
                  value: importance,
                  decoration: const InputDecoration(labelText: 'Importância'),
                  items: const [
                    DropdownMenuItem(value: 1, child: Text('1 — Baixa')),
                    DropdownMenuItem(value: 2, child: Text('2 — Normal')),
                    DropdownMenuItem(value: 3, child: Text('3 — Média')),
                    DropdownMenuItem(value: 4, child: Text('4 — Alta')),
                    DropdownMenuItem(
                        value: 5, child: Text('5 — Essencial (sempre lembrar)')),
                  ],
                  onChanged: (v) {
                    if (v != null) setModalState(() => importance = v);
                  },
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Cancelar'),
            ),
            FilledButton(
              onPressed: () async {
                final text = contentCtrl.text.trim();
                if (text.length < 3) return;
                Navigator.of(ctx).pop();
                if (existing == null) {
                  await ref.read(memoryProvider.notifier).createMemory(
                        content: text,
                        category: category,
                        importance: importance,
                      );
                } else {
                  await ref.read(memoryProvider.notifier).updateMemory(
                        id: existing.id,
                        content: text,
                        category: category,
                        importance: importance,
                      );
                }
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
    final state = ref.watch(memoryProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Memória da Hermione'),
        centerTitle: true,
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.read(memoryProvider.notifier).refresh(),
        child: state.isLoading && state.memories.isEmpty
            ? const Center(child: CircularProgressIndicator())
            : state.memories.isEmpty
                ? ListView(
                    children: const [
                      SizedBox(height: 90),
                      Icon(Icons.psychology_outlined,
                          size: 56, color: Colors.teal),
                      SizedBox(height: 12),
                      Padding(
                        padding: EdgeInsets.symmetric(horizontal: 24),
                        child: Text(
                          'Nenhuma memória salva ainda.\nConte sua rotina no chat ou toque em + para ensinar algo à Hermione.',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: Colors.grey),
                        ),
                      ),
                    ],
                  )
                : ListView.builder(
                    padding: const EdgeInsets.all(12),
                    itemCount: state.memories.length,
                    itemBuilder: (context, idx) {
                      final mem = state.memories[idx];
                      final label = _categoryLabels[mem.category] ?? mem.category;
                      return Card(
                        margin: const EdgeInsets.only(bottom: 10),
                        child: ListTile(
                          title: Text(mem.content),
                          subtitle: Padding(
                            padding: const EdgeInsets.only(top: 6),
                            child: Row(
                              children: [
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 8, vertical: 2),
                                  decoration: BoxDecoration(
                                    color: Colors.teal.withOpacity(0.2),
                                    borderRadius: BorderRadius.circular(12),
                                  ),
                                  child: Text(
                                    label,
                                    style: const TextStyle(
                                      color: Colors.tealAccent,
                                      fontSize: 11,
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Text(
                                  '★' * mem.importance,
                                  style: const TextStyle(
                                    color: Colors.amber,
                                    fontSize: 12,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              IconButton(
                                tooltip: 'Editar',
                                icon: const Icon(Icons.edit_outlined, size: 20),
                                onPressed: () => _openEditor(existing: mem),
                              ),
                              IconButton(
                                tooltip: 'Apagar',
                                icon:
                                    const Icon(Icons.delete_outline, size: 20),
                                onPressed: () => ref
                                    .read(memoryProvider.notifier)
                                    .deleteMemory(mem.id),
                              ),
                            ],
                          ),
                        ),
                      );
                    },
                  ),
      ),
      floatingActionButton: FloatingActionButton(
        key: const Key('memories_add_fab'),
        backgroundColor: Colors.teal,
        foregroundColor: Colors.white,
        onPressed: () => _openEditor(),
        tooltip: 'Adicionar memória',
        child: const Icon(Icons.add),
      ),
    );
  }
}
