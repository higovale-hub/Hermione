import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/providers/agent_state_provider.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/providers/integrations_provider.dart';
import 'package:Hermione_app/screens/memories_screen.dart';
import 'package:Hermione_app/theme/hermione_theme.dart';

/// Configurações → Integrações & Visibilidade do Agente:
/// Google Workspace (Calendar + Gmail), Telegram, Briefing Matinal,
/// Memória de Longo Prazo e Log de Auditoria de Ações da Hermione.
class IntegrationsScreen extends ConsumerStatefulWidget {
  const IntegrationsScreen({super.key});

  @override
  ConsumerState<IntegrationsScreen> createState() => _IntegrationsScreenState();
}

class _IntegrationsScreenState extends ConsumerState<IntegrationsScreen> {
  final _briefingTimeCtrl = TextEditingController(text: '07:30');
  final _briefingCityCtrl = TextEditingController(text: 'Rio de Janeiro');
  final _learnUrlCtrl = TextEditingController();
  final _learnTopicCtrl = TextEditingController();
  bool _briefingActive = true;
  bool _syncedBriefingFields = false;

  @override
  void initState() {
    super.initState();
    Future.microtask(() => ref.read(integrationsProvider.notifier).refresh());
  }

  @override
  void dispose() {
    _briefingTimeCtrl.dispose();
    _briefingCityCtrl.dispose();
    _learnUrlCtrl.dispose();
    _learnTopicCtrl.dispose();
    super.dispose();
  }

  void _copyToClipboard(String text, String label) {
    Clipboard.setData(ClipboardData(text: text));
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text('$label copiado para a área de transferência!'),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(integrationsProvider);

    if (!_syncedBriefingFields && !state.isLoading) {
      _briefingTimeCtrl.text = state.briefing.time;
      _briefingCityCtrl.text = state.briefing.city;
      _briefingActive = state.briefing.isActive;
      _syncedBriefingFields = true;
    }

    ref.listen<IntegrationsState>(integrationsProvider, (prev, next) {
      if (next.statusMessage != null &&
          next.statusMessage != prev?.statusMessage) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(next.statusMessage!),
            behavior: SnackBarBehavior.floating,
          ),
        );
      } else if (next.error != null && next.error != prev?.error) {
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
      appBar: AppBar(
        title: const Text('Configurações & Integrações'),
        actions: [
          IconButton(
            onPressed: state.isLoading
                ? null
                : () {
                    _syncedBriefingFields = false;
                    ref.read(integrationsProvider.notifier).refresh();
                  },
            icon: const Icon(Icons.refresh),
            tooltip: 'Atualizar',
          ),
        ],
      ),
      body: state.isLoading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: () async {
                _syncedBriefingFields = false;
                await ref.read(integrationsProvider.notifier).refresh();
              },
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  _buildGoogleCard(state),
                  const SizedBox(height: 12),
                  _buildTelegramCard(state),
                  const SizedBox(height: 12),
                  _buildBriefingCard(state),
                  const SizedBox(height: 12),
                  _buildKnowledgeBaseCard(state),
                  const SizedBox(height: 12),
                  _buildMemoryCard(state),
                  const SizedBox(height: 12),
                  _buildDesktopMascotCard(),
                  const SizedBox(height: 16),
                  _buildAuditSection(state),
                  const SizedBox(height: 20),
                  _buildAccountLogoutCard(),
                ],
              ),
            ),
    );
  }

  Widget _buildGoogleCard(IntegrationsState state) {
    final g = state.google;
    return Card(
      key: const Key('integration_google_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.calendar_month, color: Colors.tealAccent),
                const SizedBox(width: 10),
                const Expanded(
                  child: Text(
                    'Google Calendar & Gmail',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                  ),
                ),
                _StatusPill(
                  label: g.connected ? 'Conectado' : 'Desconectado',
                  active: g.connected,
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              g.connected
                  ? 'Conta vinculada: ${g.accountEmail ?? "Google Workspace"}'
                  : 'Conecte sua conta Google para consultar agenda, marcar reuniões, resumir e enviar e-mails com confirmação.',
              style: TextStyle(fontSize: 13, color: Colors.grey.shade400),
            ),
            if (state.googleAuthorizeUrl != null && !g.connected) ...[
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.black26,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        state.googleAuthorizeUrl!,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontSize: 11, color: Colors.tealAccent),
                      ),
                    ),
                    IconButton(
                      icon: const Icon(Icons.copy, size: 18),
                      tooltip: 'Copiar link OAuth',
                      onPressed: () => _copyToClipboard(
                        state.googleAuthorizeUrl!,
                        'Link Google OAuth',
                      ),
                    ),
                  ],
                ),
              ),
            ],
            const SizedBox(height: 12),
            Row(
              children: [
                if (!g.connected)
                  FilledButton.icon(
                    key: const Key('google_connect_btn'),
                    onPressed: state.isBusy
                        ? null
                        : () => ref
                            .read(integrationsProvider.notifier)
                            .requestGoogleConnectUrl(),
                    icon: const Icon(Icons.link, size: 18),
                    label: const Text('Conectar Google'),
                  )
                else
                  OutlinedButton.icon(
                    key: const Key('google_disconnect_btn'),
                    onPressed: state.isBusy
                        ? null
                        : () => ref
                            .read(integrationsProvider.notifier)
                            .disconnectGoogle(),
                    icon: const Icon(Icons.link_off, size: 18),
                    label: const Text('Desconectar'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildTelegramCard(IntegrationsState state) {
    final tg = state.telegram;
    return Card(
      key: const Key('integration_telegram_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.send_rounded, color: Colors.lightBlueAccent),
                const SizedBox(width: 10),
                const Expanded(
                  child: Text(
                    'Telegram Bot',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                  ),
                ),
                _StatusPill(
                  label: tg.connected ? 'Vinculado' : 'Não vinculado',
                  active: tg.connected,
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              tg.connected
                  ? 'Chat vinculado: ${tg.username != null ? "@${tg.username}" : (tg.chatId ?? "ativo")}'
                  : 'Converse com a Hermione por texto, voz ou foto e receba alertas proativos direto no Telegram.',
              style: TextStyle(fontSize: 13, color: Colors.grey.shade400),
            ),
            if (state.telegramLinkCode != null) ...[
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                decoration: BoxDecoration(
                  color: Colors.lightBlueAccent.withOpacity(0.12),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: Colors.lightBlueAccent.withOpacity(0.4)),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        '/vincular ${state.telegramLinkCode}',
                        style: const TextStyle(
                          fontWeight: FontWeight.w700,
                          color: Colors.lightBlueAccent,
                        ),
                      ),
                    ),
                    IconButton(
                      icon: const Icon(Icons.copy, size: 18),
                      onPressed: () => _copyToClipboard(
                        '/vincular ${state.telegramLinkCode}',
                        'Comando Telegram',
                      ),
                    ),
                  ],
                ),
              ),
            ],
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (!tg.connected)
                  FilledButton.icon(
                    key: const Key('telegram_link_btn'),
                    onPressed: state.isBusy
                        ? null
                        : () => ref
                            .read(integrationsProvider.notifier)
                            .generateTelegramCode(),
                    icon: const Icon(Icons.qr_code_2, size: 18),
                    label: const Text('Gerar código'),
                  )
                else ...[
                  FilledButton.icon(
                    key: const Key('telegram_test_btn'),
                    onPressed: state.isBusy
                        ? null
                        : () => ref
                            .read(integrationsProvider.notifier)
                            .sendTelegramTest(),
                    icon: const Icon(Icons.notifications_active, size: 18),
                    label: const Text('Testar aviso'),
                  ),
                  OutlinedButton.icon(
                    onPressed: state.isBusy
                        ? null
                        : () => ref
                            .read(integrationsProvider.notifier)
                            .disconnectTelegram(),
                    icon: const Icon(Icons.link_off, size: 18),
                    label: const Text('Desvincular'),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildBriefingCard(IntegrationsState state) {
    return Card(
      key: const Key('integration_briefing_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.wb_sunny_outlined, color: Colors.amberAccent),
                const SizedBox(width: 10),
                const Expanded(
                  child: Text(
                    'Briefing Matinal Proativo',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                  ),
                ),
                Switch(
                  value: _briefingActive,
                  onChanged: (v) => setState(() => _briefingActive = v),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _briefingTimeCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Horário (HH:MM)',
                      isDense: true,
                      border: OutlineInputBorder(),
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  flex: 2,
                  child: TextField(
                    controller: _briefingCityCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Cidade (Clima)',
                      isDense: true,
                      border: OutlineInputBorder(),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.icon(
                  key: const Key('briefing_save_btn'),
                  onPressed: state.isBusy
                      ? null
                      : () => ref
                          .read(integrationsProvider.notifier)
                          .saveMorningBriefing(
                            time: _briefingTimeCtrl.text,
                            city: _briefingCityCtrl.text,
                            isActive: _briefingActive,
                          ),
                  icon: const Icon(Icons.save_outlined, size: 18),
                  label: const Text('Salvar'),
                ),
                OutlinedButton.icon(
                  key: const Key('briefing_run_now_btn'),
                  onPressed: state.isBusy
                      ? null
                      : () => ref
                          .read(integrationsProvider.notifier)
                          .runMorningBriefingNow(_briefingCityCtrl.text),
                  icon: const Icon(Icons.play_arrow, size: 18),
                  label: const Text('Gerar agora'),
                ),
              ],
            ),
            if (state.lastBriefingPreview != null) ...[
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.black26,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  state.lastBriefingPreview!,
                  style: const TextStyle(fontSize: 12, height: 1.35),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildKnowledgeBaseCard(IntegrationsState state) {
    return Card(
      key: const Key('integration_knowledge_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.menu_book_outlined, color: Colors.tealAccent),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'Base de Conhecimento (${state.knowledgeSources.length})',
                    style: const TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'Ensine sites, wikis (ex.: wiki.bambulab.com) ou envie links/PDFs direto no chat para treinar a Hermione.',
              style: TextStyle(fontSize: 12, color: Colors.grey.shade400),
            ),
            const SizedBox(height: 10),
            TextField(
              key: const Key('knowledge_url_input'),
              controller: _learnUrlCtrl,
              decoration: const InputDecoration(
                labelText: 'URL da página ou wiki',
                hintText: 'https://wiki.bambulab.com/pt-br/home',
                isDense: true,
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('knowledge_topic_input'),
                    controller: _learnTopicCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Tema (opcional)',
                      hintText: 'Ex.: Impressão 3D / Bambu Lab',
                      isDense: true,
                      border: OutlineInputBorder(),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton.icon(
                  key: const Key('knowledge_learn_url_btn'),
                  onPressed: state.isBusy
                      ? null
                      : () async {
                          final url = _learnUrlCtrl.text.trim();
                          if (url.isEmpty) return;
                          await ref
                              .read(integrationsProvider.notifier)
                              .learnUrl(
                                url: url,
                                topic: _learnTopicCtrl.text.trim(),
                              );
                          _learnUrlCtrl.clear();
                          _learnTopicCtrl.clear();
                        },
                  icon: const Icon(Icons.school_outlined, size: 18),
                  label: const Text('Treinar'),
                ),
              ],
            ),
            if (state.knowledgeSources.isNotEmpty) ...[
              const SizedBox(height: 12),
              for (final src in state.knowledgeSources)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    src.sourceType == 'url'
                        ? Icons.public
                        : Icons.description_outlined,
                    size: 18,
                    color: Colors.tealAccent,
                  ),
                  title: Text(
                    src.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w500),
                  ),
                  subtitle: Text(
                    '${src.topic} • ${src.chunkCount} trechos',
                    style: TextStyle(fontSize: 11, color: Colors.grey.shade400),
                  ),
                  trailing: IconButton(
                    icon: const Icon(Icons.delete_outline, size: 18),
                    tooltip: 'Esquecer fonte',
                    onPressed: state.isBusy
                        ? null
                        : () => ref
                            .read(integrationsProvider.notifier)
                            .deleteKnowledgeSource(src.id),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildMemoryCard(IntegrationsState state) {
    return Card(
      key: const Key('integration_memory_card'),
      child: ListTile(
        leading: const Icon(Icons.psychology_outlined, color: Colors.purpleAccent),
        title: const Text('Memória da Hermione'),
        subtitle: Text(
          '${state.memoriesCount} memórias salvas (preferências, rotinas e fatos)',
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () {
          Navigator.of(context).push(
            MaterialPageRoute(builder: (_) => const MemoriesScreen()),
          );
        },
      ),
    );
  }

  Widget _buildDesktopMascotCard() {
    final agentState = ref.watch(agentStateProvider);
    final s = agentState.settings;
    final notifier = ref.read(agentStateProvider.notifier);

    return Card(
      key: const Key('settings_mascot_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Row(
              children: [
                Icon(Icons.auto_awesome, color: HermioneColors.accentPrimary),
                SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'Mascote Desktop (Windows) & Composer',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            const Text(
              'Controle o comportamento da Hermione flutuante ao minimizar no Windows e o limite de texto do composer.',
              style: TextStyle(fontSize: 12, color: HermioneColors.textSecondary),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Modo Mascote ao minimizar'),
              subtitle: const Text('Envia o app para a bandeja e exibe a Hermione'),
              value: s.mascotOnMinimize,
              onChanged: (v) => notifier.updateSettings(s.copyWith(mascotOnMinimize: v)),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Ocultar/pausar em tela cheia'),
              subtitle: const Text('Evita distrações em jogos ou vídeos fullscreen'),
              value: s.hideInFullscreen,
              onChanged: (v) => notifier.updateSettings(s.copyWith(hideInFullscreen: v)),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Fixar sempre no topo'),
              value: s.alwaysOnTop,
              onChanged: (v) => notifier.updateSettings(s.copyWith(alwaysOnTop: v)),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Pausar animações (movimento reduzido)'),
              value: s.pauseAnimations,
              onChanged: (v) => notifier.updateSettings(s.copyWith(pauseAnimations: v)),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                const Expanded(
                  child: Text(
                    'Tamanho do mascote',
                    style: TextStyle(fontSize: 13),
                  ),
                ),
                SegmentedButton<String>(
                  segments: const [
                    ButtonSegment(value: 'P', label: Text('P')),
                    ButtonSegment(value: 'M', label: Text('M')),
                    ButtonSegment(value: 'G', label: Text('G')),
                  ],
                  selected: {s.scale},
                  onSelectionChanged: (sel) =>
                      notifier.updateSettings(s.copyWith(scale: sel.first)),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                const Expanded(
                  child: Text(
                    'Limite do composer (chars)',
                    style: TextStyle(fontSize: 13),
                  ),
                ),
                DropdownButton<int>(
                  value: const [8000, 12000, 16000].contains(s.composerMaxChars)
                      ? s.composerMaxChars
                      : 12000,
                  dropdownColor: HermioneColors.bgCard,
                  items: const [
                    DropdownMenuItem(value: 8000, child: Text('8.000')),
                    DropdownMenuItem(value: 12000, child: Text('12.000')),
                    DropdownMenuItem(value: 16000, child: Text('16.000')),
                  ],
                  onChanged: (val) {
                    if (val != null) {
                      notifier.updateSettings(s.copyWith(composerMaxChars: val));
                    }
                  },
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildAccountLogoutCard() {
    return Card(
      key: const Key('settings_logout_card'),
      child: ListTile(
        leading: const Icon(Icons.logout_rounded, color: Colors.redAccent),
        title: const Text(
          'Sair da conta',
          style: TextStyle(
            color: Colors.redAccent,
            fontWeight: FontWeight.w600,
          ),
        ),
        subtitle: const Text(
          'Encerrar sessão atual neste dispositivo',
          style: TextStyle(fontSize: 12, color: HermioneColors.textSecondary),
        ),
        onTap: () async {
          await ref.read(authProvider.notifier).logout();
          if (mounted) {
            Navigator.of(context).popUntil((route) => route.isFirst);
          }
        },
      ),
    );
  }

  Widget _buildAuditSection(IntegrationsState state) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          'Auditoria de Ações do Agente',
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 8),
        if (state.auditLogs.isEmpty)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Text(
                'Nenhuma ação registrada ainda. Quando a Hermione usar ferramentas, elas aparecerão aqui.',
                style: TextStyle(fontSize: 13, color: Colors.grey.shade400),
              ),
            ),
          )
        else
          for (final log in state.auditLogs)
            Card(
              margin: const EdgeInsets.only(bottom: 8),
              child: ListTile(
                dense: true,
                leading: Icon(
                  log.status == 'success'
                      ? Icons.check_circle_outline
                      : log.status == 'pending_approval'
                          ? Icons.shield_outlined
                          : log.status == 'rejected'
                              ? Icons.cancel_outlined
                              : Icons.warning_amber_rounded,
                  color: log.status == 'success'
                      ? Colors.greenAccent
                      : log.status == 'pending_approval'
                          ? Colors.amberAccent
                          : Colors.orangeAccent,
                ),
                title: Text(
                  log.displayName,
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
                subtitle: Text(
                  '${log.riskLevel} • ${log.status}'
                  '${log.durationMs > 0 ? " • ${log.durationMs}ms" : ""}',
                  style: TextStyle(fontSize: 12, color: Colors.grey.shade400),
                ),
              ),
            ),
      ],
    );
  }
}

class _StatusPill extends StatelessWidget {
  const _StatusPill({required this.label, required this.active});

  final String label;
  final bool active;

  @override
  Widget build(BuildContext context) {
    final color = active ? Colors.greenAccent : Colors.grey.shade400;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withOpacity(0.15),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: color.withOpacity(0.5)),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: color,
          fontSize: 11,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}
