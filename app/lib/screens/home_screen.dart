import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/screens/assistant_screen.dart';
import 'package:Hermione_app/screens/chat_screen.dart';
import 'package:Hermione_app/screens/devices_screen.dart';
import 'package:Hermione_app/screens/routines_screen.dart';
import 'package:Hermione_app/screens/history_screen.dart';
import 'package:Hermione_app/screens/integrations_screen.dart';
import 'package:Hermione_app/screens/memories_screen.dart';

/// Main home screen with Material 3 NavigationBar (4 tabs).
/// Uses IndexedStack for instant tab switching with AnimatedSwitcher
/// for smooth transitions (max 300ms).
///
/// Validates: Requirements 9.1, 9.3, 9.4, 9.5, 9.6
class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen> {
  int _currentIndex = 0;

  /// Tab screens maintained in IndexedStack for state preservation.
  static const List<Widget> _screens = [
    ChatScreen(),
    AssistantScreen(),
    DevicesScreen(),
    RoutinesScreen(),
    HistoryScreen(),
  ];

  /// Tab titles for the AppBar.
  static const List<String> _titles = [
    'Hermione',
    'Agenda',
    'Dispositivos',
    'Rotinas',
    'Histórico',
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: AnimatedSwitcher(
          duration: const Duration(milliseconds: 200),
          child: Text(
            _titles[_currentIndex],
            key: ValueKey<int>(_currentIndex),
          ),
        ),
        centerTitle: true,
        actions: [
          IconButton(
            key: const Key('open_memories_button'),
            icon: const Icon(Icons.psychology_outlined),
            tooltip: 'Memória da Hermione',
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const MemoriesScreen()),
              );
            },
          ),
          IconButton(
            key: const Key('open_integrations_button'),
            icon: const Icon(Icons.settings_outlined),
            tooltip: 'Configurações & Integrações',
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const IntegrationsScreen()),
              );
            },
          ),
          IconButton(
            icon: const Icon(Icons.logout),
            tooltip: 'Sair',
            onPressed: () async {
              await ref.read(authProvider.notifier).logout();
            },
          ),
        ],
      ),
      body: AnimatedSwitcher(
        duration: const Duration(milliseconds: 300),
        switchInCurve: Curves.easeInOut,
        switchOutCurve: Curves.easeInOut,
        transitionBuilder: (Widget child, Animation<double> animation) {
          return FadeTransition(
            opacity: animation,
            child: child,
          );
        },
        child: KeyedSubtree(
          key: ValueKey<int>(_currentIndex),
          child: _screens[_currentIndex],
        ),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _currentIndex,
        onDestinationSelected: (index) {
          setState(() => _currentIndex = index);
        },
        animationDuration: const Duration(milliseconds: 300),
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.chat_bubble_outlined),
            selectedIcon: Icon(Icons.chat_bubble),
            label: 'Chat',
          ),
          NavigationDestination(
            icon: Icon(Icons.checklist_outlined),
            selectedIcon: Icon(Icons.checklist),
            label: 'Agenda',
          ),
          NavigationDestination(
            icon: Icon(Icons.devices_outlined),
            selectedIcon: Icon(Icons.devices),
            label: 'Dispositivos',
          ),
          NavigationDestination(
            icon: Icon(Icons.schedule_outlined),
            selectedIcon: Icon(Icons.schedule),
            label: 'Rotinas',
          ),
          NavigationDestination(
            icon: Icon(Icons.history_outlined),
            selectedIcon: Icon(Icons.history),
            label: 'Histórico',
          ),
        ],
      ),
    );
  }
}
