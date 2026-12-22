import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/helpers/personality_mode_helper.dart';
import 'package:Hermione_app/providers/agent_state_provider.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/providers/device_provider.dart';
import 'package:Hermione_app/providers/history_provider.dart';
import 'package:Hermione_app/providers/productivity_provider.dart';
import 'package:Hermione_app/providers/routine_provider.dart';
import 'package:Hermione_app/screens/assistant_screen.dart';
import 'package:Hermione_app/screens/chat_screen.dart';
import 'package:Hermione_app/screens/devices_screen.dart';
import 'package:Hermione_app/screens/history_screen.dart';
import 'package:Hermione_app/screens/integrations_screen.dart';
import 'package:Hermione_app/screens/memories_screen.dart';
import 'package:Hermione_app/screens/routines_screen.dart';
import 'package:Hermione_app/services/desktop_bridge.dart';
import 'package:Hermione_app/theme/hermione_theme.dart';
import 'package:Hermione_app/widgets/hermione_avatar.dart';

/// Responsive shell for Hermione:
/// - Desktop (`>= 1024px`): Collapsible left sidebar (232px) with tabs + recent conversations,
///   no bottom bar (RF-02), unified top header (RF-04), and optional right contextual panel
///   on ultrawide (`>= 1440px`, RF-05).
/// - Mobile (`< 1024px`): Unified top header + Material 3 bottom NavigationBar (RF-02).
class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen> {
  int _currentIndex = 0;
  final Set<int> _visitedTabs = {0};
  bool _sidebarCollapsed = false;
  bool _rightPanelOpen = true;

  static const double _desktopBreakpoint = 1024.0;
  static const double _ultrawideBreakpoint = 1440.0;

  static const List<({String label, IconData icon, IconData selectedIcon})>
      _navItems = [
    (
      label: 'Chat',
      icon: Icons.chat_bubble_outline_rounded,
      selectedIcon: Icons.chat_bubble_rounded,
    ),
    (
      label: 'Agenda',
      icon: Icons.checklist_outlined,
      selectedIcon: Icons.checklist_rounded,
    ),
    (
      label: 'Dispositivos',
      icon: Icons.devices_outlined,
      selectedIcon: Icons.devices_rounded,
    ),
    (
      label: 'Rotinas',
      icon: Icons.schedule_outlined,
      selectedIcon: Icons.schedule_rounded,
    ),
    (
      label: 'Histórico',
      icon: Icons.history_outlined,
      selectedIcon: Icons.history_rounded,
    ),
  ];

  @override
  void initState() {
    super.initState();
    Future.microtask(_bootstrapWorkspaceData);
    DesktopBridge.registerListeners(
      onQuickCommand: (command) {
        if (!mounted) return;
        setState(() => _currentIndex = 0);
        ref.read(chatProvider.notifier).sendMessage(command);
      },
      onModeChanged: (mode) {
        if (!mounted) return;
        ref.read(chatProvider.notifier).setPersonalityMode(mode);
      },
      onStateSync: (payload) {
        if (!mounted) return;
        ref.read(agentStateProvider.notifier).applyExternalSync(payload);
      },
    );
  }

  Future<void> _bootstrapWorkspaceData() async {
    if (!mounted) return;
    if (!ref.read(authProvider).isAuthenticated) return;
    try {
      ref.read(historyProvider.notifier).loadConversations();
    } catch (_) {}
    try {
      ref.read(productivityProvider.notifier).refreshAll();
    } catch (_) {}
  }

  void _selectTab(int index) {
    if (_currentIndex == index) return;
    setState(() {
      _visitedTabs.add(index);
      _currentIndex = index;
    });
    ref.read(agentStateProvider.notifier).wakeUp();
  }

  void _openSettings() {
    Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => const IntegrationsScreen()),
    );
  }

  void _openMemories() {
    Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => const MemoriesScreen()),
    );
  }

  void _handleMinimizeToMascot() {
    if (DesktopBridge.isDesktopShell) {
      DesktopBridge.minimizeToMascot();
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text(
          'Modo Mascote flutuante disponível no aplicativo Desktop Windows (pasta desktop/).',
        ),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  Widget _buildTabPage(int index) {
    if (!_visitedTabs.contains(index)) {
      return const SizedBox.shrink();
    }
    switch (index) {
      case 0:
        return ChatScreen(
          embeddedInShell: true,
          onNavigateTab: _selectTab,
        );
      case 1:
        return const AssistantScreen();
      case 2:
        return const DevicesScreen();
      case 3:
        return const RoutinesScreen();
      case 4:
        return const HistoryScreen();
      default:
        return const SizedBox.shrink();
    }
  }

  @override
  Widget build(BuildContext context) {
    final screenWidth = MediaQuery.of(context).size.width;
    final isDesktop = screenWidth >= _desktopBreakpoint;
    final isUltrawide = screenWidth >= _ultrawideBreakpoint;

    return Scaffold(
      backgroundColor: HermioneColors.bgCanvas,
      appBar: _buildUnifiedHeader(
        isDesktop: isDesktop,
        isUltrawide: isUltrawide,
      ),
      body: Row(
        children: [
          if (isDesktop) _buildDesktopSidebar(),
          Expanded(
            child: IndexedStack(
              key: const Key('home_tab_indexed_stack'),
              index: _currentIndex,
              children: [
                for (var i = 0; i < _navItems.length; i++) _buildTabPage(i),
              ],
            ),
          ),
          if (isUltrawide && _rightPanelOpen) _buildRightContextPanel(),
        ],
      ),
      bottomNavigationBar: isDesktop
          ? null
          : Container(
              key: const Key('mobile_bottom_nav'),
              decoration: const BoxDecoration(
                border: Border(
                  top: BorderSide(color: HermioneColors.borderSubtle, width: 1),
                ),
              ),
              child: NavigationBar(
                selectedIndex: _currentIndex,
                onDestinationSelected: _selectTab,
                animationDuration: const Duration(milliseconds: 250),
                labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
                destinations: [
                  for (final item in _navItems)
                    NavigationDestination(
                      icon: Icon(item.icon),
                      selectedIcon: Icon(item.selectedIcon),
                      label: item.label,
                    ),
                ],
              ),
            ),
    );
  }

  /// RF-04 — Unified single top header (~60px):
  /// Hermione title, clickable Persona dropdown, optional right panel toggle,
  /// Minimize to Mascot button, and Settings icon (Logout lives inside Settings).
  PreferredSizeWidget _buildUnifiedHeader({
    required bool isDesktop,
    required bool isUltrawide,
  }) {
    return PreferredSize(
      preferredSize: const Size.fromHeight(60),
      child: Container(
        key: const Key('unified_header'),
        height: 60 + MediaQuery.of(context).padding.top,
        padding: EdgeInsets.only(
          top: MediaQuery.of(context).padding.top,
          left: 12,
          right: 12,
        ),
        decoration: const BoxDecoration(
          color: HermioneColors.bgSurface,
          border: Border(
            bottom: BorderSide(color: HermioneColors.borderSubtle, width: 1),
          ),
        ),
        child: Row(
          children: [
            if (isDesktop)
              IconButton(
                key: const Key('toggle_sidebar_button'),
                onPressed: () =>
                    setState(() => _sidebarCollapsed = !_sidebarCollapsed),
                icon: Icon(
                  _sidebarCollapsed
                      ? Icons.menu_open_rounded
                      : Icons.menu_rounded,
                  size: 20,
                  color: HermioneColors.textSecondary,
                ),
                tooltip: _sidebarCollapsed
                    ? 'Expandir barra lateral'
                    : 'Recolher barra lateral',
              ),
            SizedBox(width: isDesktop ? 4 : 2),
            ClipOval(
              child: Image.asset(
                'assets/hermione/idle.png',
                width: 26,
                height: 26,
                fit: BoxFit.cover,
                errorBuilder: (_, __, ___) => const CircleAvatar(
                  radius: 13,
                  backgroundColor: HermioneColors.bgCard,
                  child: Icon(
                    Icons.auto_awesome,
                    size: 15,
                    color: HermioneColors.accentPrimary,
                  ),
                ),
              ),
            ),
            const SizedBox(width: 8),
            const Text(
              'Hermione',
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w700,
                color: HermioneColors.textPrimary,
                letterSpacing: -0.2,
              ),
            ),
            if (isDesktop && _currentIndex != 0) ...[
              const SizedBox(width: 8),
              Text(
                '· ${_navItems[_currentIndex].label}',
                style: const TextStyle(
                  fontSize: 14,
                  color: HermioneColors.textSecondary,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ],
            SizedBox(width: isDesktop ? 14 : 8),
            // Clickable Persona / Mode Dropdown (RF-04) — isolated with Consumer + select
            Consumer(
              builder: (context, ref, _) {
                final personalityMode = ref.watch(
                  chatProvider.select((s) => s.personalityMode),
                );
                final modeDisplay =
                    getPersonalityModeDisplay(personalityMode) ??
                        getPersonalityModeDisplay('nerd')!;

                return PopupMenuButton<String>(
                  key: const Key('persona_mode_dropdown'),
                  tooltip: 'Trocar modo de personalidade',
                  color: HermioneColors.bgCard,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                    side: const BorderSide(color: HermioneColors.borderSubtle),
                  ),
                  onSelected: (mode) {
                    ref.read(chatProvider.notifier).setPersonalityMode(mode);
                  },
                  itemBuilder: (context) => const [
                    PopupMenuItem(
                      value: 'nerd',
                      child: Text('🎮 Modo Nerd — descontraído & direto'),
                    ),
                    PopupMenuItem(
                      value: 'scientist',
                      child: Text('🔬 Modo Cientista — técnico & analítico'),
                    ),
                    PopupMenuItem(
                      value: 'mixed',
                      child: Text('🎮🔬 Modo Misto — equilíbrio dinâmico'),
                    ),
                  ],
                  child: Container(
                    padding: EdgeInsets.symmetric(
                      horizontal: isDesktop ? 11 : 8,
                      vertical: 4,
                    ),
                    decoration: BoxDecoration(
                      color: HermioneColors.accentSecondary.withOpacity(0.14),
                      borderRadius: BorderRadius.circular(20),
                      border: Border.all(
                        color: HermioneColors.accentSecondary.withOpacity(0.45),
                      ),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(modeDisplay.emoji,
                            style: const TextStyle(fontSize: 13)),
                        const SizedBox(width: 4),
                        Text(
                          modeDisplay.text,
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: HermioneColors.accentSecondary,
                          ),
                        ),
                        const Icon(
                          Icons.keyboard_arrow_down_rounded,
                          size: 15,
                          color: HermioneColors.accentSecondary,
                        ),
                      ],
                    ),
                  ),
                );
              },
            ),
            const Spacer(),
            if (isUltrawide)
              IconButton(
                key: const Key('toggle_right_panel_button'),
                onPressed: () =>
                    setState(() => _rightPanelOpen = !_rightPanelOpen),
                icon: Icon(
                  _rightPanelOpen
                      ? Icons.view_sidebar_rounded
                      : Icons.view_sidebar_outlined,
                  size: 20,
                  color: _rightPanelOpen
                      ? HermioneColors.accentPrimary
                      : HermioneColors.textSecondary,
                ),
                tooltip: _rightPanelOpen
                    ? 'Ocultar painel contextual'
                    : 'Mostrar painel contextual',
              ),
            if (isDesktop)
              IconButton(
                key: const Key('minimize_to_mascot_button'),
                onPressed: _handleMinimizeToMascot,
                icon: const Icon(
                  Icons.picture_in_picture_alt_rounded,
                  size: 20,
                  color: HermioneColors.accentPrimary,
                ),
                tooltip: 'Minimizar para Mascote',
              ),
            IconButton(
              key: const Key('open_memories_button'),
              icon: const Icon(
                Icons.psychology_outlined,
                size: 20,
                color: HermioneColors.textSecondary,
              ),
              padding: const EdgeInsets.all(6),
              constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
              tooltip: 'Memória da Hermione',
              onPressed: _openMemories,
            ),
            IconButton(
              key: const Key('open_integrations_button'),
              icon: const Icon(
                Icons.settings_outlined,
                size: 20,
                color: HermioneColors.textSecondary,
              ),
              padding: const EdgeInsets.all(6),
              constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
              tooltip: 'Configurações & Integrações',
              onPressed: _openSettings,
            ),
          ],
        ),
      ),
    );
  }

  /// RF-02 — Collapsible Desktop Left Sidebar (232px expanded, 68px collapsed)
  /// with main tabs + New Chat + recent conversations list.
  Widget _buildDesktopSidebar() {
    final width = _sidebarCollapsed ? 68.0 : 236.0;

    return AnimatedContainer(
      key: const Key('desktop_sidebar'),
      duration: const Duration(milliseconds: 200),
      curve: Curves.easeOut,
      width: width,
      decoration: const BoxDecoration(
        color: HermioneColors.bgSurface,
        border: Border(
          right: BorderSide(color: HermioneColors.borderSubtle, width: 1),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 12, 10, 8),
            child: _sidebarCollapsed
                ? IconButton(
                    key: const Key('sidebar_new_chat_btn'),
                    onPressed: () {
                      ref.read(chatProvider.notifier).clearMessages();
                      _selectTab(0);
                    },
                    style: IconButton.styleFrom(
                      backgroundColor:
                          HermioneColors.accentPrimary.withOpacity(0.14),
                      foregroundColor: HermioneColors.accentPrimary,
                    ),
                    icon: const Icon(Icons.add_rounded, size: 20),
                    tooltip: 'Nova conversa',
                  )
                : OutlinedButton.icon(
                    key: const Key('sidebar_new_chat_btn'),
                    onPressed: () {
                      ref.read(chatProvider.notifier).clearMessages();
                      _selectTab(0);
                    },
                    style: OutlinedButton.styleFrom(
                      foregroundColor: HermioneColors.accentPrimary,
                      side: BorderSide(
                        color: HermioneColors.accentPrimary.withOpacity(0.45),
                      ),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 11,
                      ),
                    ),
                    icon: const Icon(Icons.add_rounded, size: 18),
                    label: const Text('Nova conversa'),
                  ),
          ),
          // Navigation tabs
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            child: Column(
              children: [
                for (int i = 0; i < _navItems.length; i++)
                  _SidebarNavTile(
                    label: _navItems[i].label,
                    icon: _currentIndex == i
                        ? _navItems[i].selectedIcon
                        : _navItems[i].icon,
                    selected: _currentIndex == i,
                    collapsed: _sidebarCollapsed,
                    onTap: () => _selectTab(i),
                  ),
              ],
            ),
          ),
          if (!_sidebarCollapsed) ...[
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 14, vertical: 8),
              child: Divider(),
            ),
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 14, vertical: 4),
              child: Text(
                'CONVERSAS RECENTES',
                style: TextStyle(
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 0.9,
                  color: HermioneColors.textSecondary,
                ),
              ),
            ),
            Expanded(
              child: Consumer(
                builder: (context, ref, _) {
                  final conversations = ref.watch(
                    historyProvider.select((s) => s.conversations),
                  );
                  final activeConversationId = ref.watch(
                    chatProvider.select((s) => s.conversationId),
                  );

                  if (conversations.isEmpty) {
                    return const Padding(
                      padding: EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 8,
                      ),
                      child: Text(
                        'Suas conversas aparecerão aqui.',
                        style: TextStyle(
                          fontSize: 12,
                          color: HermioneColors.textSecondary,
                        ),
                      ),
                    );
                  }

                  final visibleCount = conversations.take(12).length;
                  return ListView.builder(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 4,
                    ),
                    itemCount: visibleCount,
                    itemBuilder: (context, idx) {
                      final conv = conversations[idx];
                      final isActive =
                          activeConversationId == conv.id && _currentIndex == 0;
                      final title = (conv.title?.trim().isNotEmpty == true)
                          ? conv.title!
                          : (conv.displayPreview ?? 'Conversa sem título');
                      return InkWell(
                        onTap: () {
                          ref
                              .read(chatProvider.notifier)
                              .setConversationId(conv.id);
                          ref
                              .read(chatProvider.notifier)
                              .loadRecentMessages();
                          _selectTab(0);
                        },
                        borderRadius: BorderRadius.circular(10),
                        child: Container(
                          margin: const EdgeInsets.only(bottom: 3),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 10,
                              vertical: 8,
                            ),
                            decoration: BoxDecoration(
                              color: isActive
                                  ? HermioneColors.bgCard
                                  : Colors.transparent,
                              borderRadius: BorderRadius.circular(10),
                              border: isActive
                                  ? Border.all(
                                      color: HermioneColors.borderSubtle,
                                    )
                                  : null,
                            ),
                            child: Row(
                              children: [
                                Icon(
                                  Icons.chat_bubble_outline_rounded,
                                  size: 14,
                                  color: isActive
                                      ? HermioneColors.accentPrimary
                                      : HermioneColors.textSecondary,
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    title,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 12.5,
                                      color: isActive
                                          ? HermioneColors.textPrimary
                                          : HermioneColors.textSecondary,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        );
                      },
                    );
                },
              ),
            ),
          ] else
            const Spacer(),
        ],
      ),
    );
  }

  /// RF-05 (T07) — Optional collapsible Right Contextual Panel on Ultrawide (`>= 1440px`).
  Widget _buildRightContextPanel() {
    return Consumer(
      builder: (context, ref, _) {
        final prodState = ref.watch(productivityProvider);
        final deviceState = ref.watch(deviceProvider);
        final routineState = ref.watch(routineProvider);
        final agentState = ref.watch(agentStateProvider);

        final pendingTasks = prodState.tasks.where((t) => !t.isDone).toList();
        final activeReminders =
            prodState.reminders.where((r) => r.status == 'pending').toList();
        final onlineDevices =
            deviceState.devices.where((d) => d.status == 'online').length;
        final activeRoutines =
            routineState.routines.where((r) => r.isActive).toList();

        return Container(
          key: const Key('ultrawide_right_panel'),
          width: 300,
          decoration: const BoxDecoration(
            color: HermioneColors.bgSurface,
            border: Border(
              left: BorderSide(color: HermioneColors.borderSubtle, width: 1),
            ),
          ),
          child: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          // Hermione Live Presence mini-card
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: HermioneColors.bgCard,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: HermioneColors.borderSubtle),
            ),
            child: Row(
              children: [
                const HermioneAvatar(size: 56, showHalo: true),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Status da Hermione',
                        style: TextStyle(
                          fontSize: 12,
                          color: HermioneColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        agentState.currentMeta.label,
                        style: const TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: HermioneColors.accentPrimary,
                        ),
                      ),
                      if (agentState.bubbleText.isNotEmpty) ...[
                        const SizedBox(height: 3),
                        Text(
                          agentState.bubbleText,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 11.5,
                            color: HermioneColors.textSecondary,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          // Agenda & Pendências
          _RightContextCard(
            icon: Icons.event_note_rounded,
            title: 'Agenda & Pendências',
            subtitle:
                '${pendingTasks.length} tarefas · ${activeReminders.length} lembretes',
            onTap: () => _selectTab(1),
            children: [
              if (pendingTasks.isEmpty && activeReminders.isEmpty)
                const Text(
                  'Tudo em dia por aqui!',
                  style: TextStyle(
                    fontSize: 12,
                    color: HermioneColors.textSecondary,
                  ),
                )
              else ...[
                for (final r in activeReminders.take(2))
                  _ContextBullet(text: '⏰ ${r.title}'),
                for (final t in pendingTasks.take(3))
                  _ContextBullet(text: '• ${t.title}'),
              ],
            ],
          ),
          const SizedBox(height: 12),
          // Dispositivos IoT
          _RightContextCard(
            icon: Icons.devices_rounded,
            title: 'Dispositivos IoT',
            subtitle:
                '$onlineDevices/${deviceState.devices.length} online agora',
            onTap: () => _selectTab(2),
            children: [
              if (deviceState.devices.isEmpty)
                const Text(
                  'Nenhum dispositivo pareado.',
                  style: TextStyle(
                    fontSize: 12,
                    color: HermioneColors.textSecondary,
                  ),
                )
              else
                for (final d in deviceState.devices.take(3))
                  _ContextBullet(
                    text: '${d.status == "online" ? "🟢" : "⚪"} ${d.name}',
                  ),
            ],
          ),
          const SizedBox(height: 12),
          // Rotinas Ativas
          _RightContextCard(
            icon: Icons.schedule_rounded,
            title: 'Rotinas Ativas',
            subtitle: '${activeRoutines.length} automações ligadas',
            onTap: () => _selectTab(3),
            children: [
              if (activeRoutines.isEmpty)
                const Text(
                  'Nenhuma rotina ativa.',
                  style: TextStyle(
                    fontSize: 12,
                    color: HermioneColors.textSecondary,
                  ),
                )
              else
                for (final r in activeRoutines.take(3))
                  _ContextBullet(text: '⚡ ${r.name}'),
            ],
          ),
        ],
      ),
        );
      },
    );
  }
}

class _SidebarNavTile extends StatelessWidget {
  const _SidebarNavTile({
    required this.label,
    required this.icon,
    required this.selected,
    required this.collapsed,
    required this.onTap,
  });

  final String label;
  final IconData icon;
  final bool selected;
  final bool collapsed;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final color =
        selected ? HermioneColors.accentPrimary : HermioneColors.textSecondary;
    final tile = InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(10),
      child: Container(
        margin: const EdgeInsets.only(bottom: 4),
        padding: EdgeInsets.symmetric(
          horizontal: collapsed ? 0 : 12,
          vertical: 10,
        ),
        decoration: BoxDecoration(
          color: selected
              ? HermioneColors.accentPrimary.withOpacity(0.14)
              : Colors.transparent,
          borderRadius: BorderRadius.circular(10),
          border: selected
              ? Border.all(
                  color: HermioneColors.accentPrimary.withOpacity(0.35),
                )
              : null,
        ),
        child: collapsed
            ? Center(child: Icon(icon, size: 20, color: color))
            : Row(
                children: [
                  Icon(icon, size: 19, color: color),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      label,
                      style: TextStyle(
                        fontSize: 13.5,
                        fontWeight:
                            selected ? FontWeight.w600 : FontWeight.w500,
                        color: selected
                            ? HermioneColors.textPrimary
                            : HermioneColors.textSecondary,
                      ),
                    ),
                  ),
                ],
              ),
      ),
    );
    return collapsed ? Tooltip(message: label, child: tile) : tile;
  }
}

class _RightContextCard extends StatelessWidget {
  const _RightContextCard({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.children,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final List<Widget> children;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(14),
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: HermioneColors.bgCard,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: HermioneColors.borderSubtle),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 17, color: HermioneColors.accentPrimary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(
                      fontSize: 13.5,
                      fontWeight: FontWeight.w600,
                      color: HermioneColors.textPrimary,
                    ),
                  ),
                ),
                const Icon(
                  Icons.chevron_right_rounded,
                  size: 16,
                  color: HermioneColors.textSecondary,
                ),
              ],
            ),
            const SizedBox(height: 3),
            Text(
              subtitle,
              style: const TextStyle(
                fontSize: 11.5,
                color: HermioneColors.textSecondary,
              ),
            ),
            const SizedBox(height: 8),
            ...children,
          ],
        ),
      ),
    );
  }
}

class _ContextBullet extends StatelessWidget {
  const _ContextBullet({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Text(
        text,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: const TextStyle(
          fontSize: 12,
          color: HermioneColors.textPrimary,
        ),
      ),
    );
  }
}
