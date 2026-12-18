import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/services/desktop_bridge.dart';

/// Manifest entry loaded from `assets/hermione/states.json`.
class HermioneSpriteStateMeta {
  const HermioneSpriteStateMeta({
    required this.key,
    required this.asset,
    required this.fallback,
    required this.loop,
    required this.priority,
    this.durationMs,
    this.label = '',
    this.animation = 'breathe',
  });

  final String key;
  final String asset;
  final String fallback;
  final bool loop;
  final int priority;
  final int? durationMs;
  final String label;
  final String animation;

  factory HermioneSpriteStateMeta.fromJson(
    String key,
    Map<String, dynamic> json,
  ) {
    return HermioneSpriteStateMeta(
      key: key,
      asset: json['asset']?.toString() ?? '$key.webp',
      fallback: json['fallback']?.toString() ?? 'idle.png',
      loop: json['loop'] != false,
      priority: (json['priority'] as num?)?.toInt() ?? 10,
      durationMs: (json['durationMs'] as num?)?.toInt(),
      label: json['label']?.toString() ?? key,
      animation: json['animation']?.toString() ?? 'breathe',
    );
  }
}

/// Configurable preferences for desktop mascot & composer.
class MascotSettings {
  const MascotSettings({
    this.mascotOnMinimize = true,
    this.hideInFullscreen = true,
    this.alwaysOnTop = true,
    this.muteBubbles = false,
    this.pauseAnimations = false,
    this.scale = 'M', // P (120px) | M (180px) | G (240px)
    this.sleepAfterMinutes = 15,
    this.composerMaxChars = 12000,
  });

  final bool mascotOnMinimize;
  final bool hideInFullscreen;
  final bool alwaysOnTop;
  final bool muteBubbles;
  final bool pauseAnimations;
  final String scale;
  final int sleepAfterMinutes;
  final int composerMaxChars;

  MascotSettings copyWith({
    bool? mascotOnMinimize,
    bool? hideInFullscreen,
    bool? alwaysOnTop,
    bool? muteBubbles,
    bool? pauseAnimations,
    String? scale,
    int? sleepAfterMinutes,
    int? composerMaxChars,
  }) {
    return MascotSettings(
      mascotOnMinimize: mascotOnMinimize ?? this.mascotOnMinimize,
      hideInFullscreen: hideInFullscreen ?? this.hideInFullscreen,
      alwaysOnTop: alwaysOnTop ?? this.alwaysOnTop,
      muteBubbles: muteBubbles ?? this.muteBubbles,
      pauseAnimations: pauseAnimations ?? this.pauseAnimations,
      scale: scale ?? this.scale,
      sleepAfterMinutes: sleepAfterMinutes ?? this.sleepAfterMinutes,
      composerMaxChars: composerMaxChars ?? this.composerMaxChars,
    );
  }

  Map<String, dynamic> toJson() => {
        'mascotOnMinimize': mascotOnMinimize,
        'hideInFullscreen': hideInFullscreen,
        'alwaysOnTop': alwaysOnTop,
        'muteBubbles': muteBubbles,
        'pauseAnimations': pauseAnimations,
        'scale': scale,
        'sleepAfterMinutes': sleepAfterMinutes,
        'composerMaxChars': composerMaxChars,
      };
}

/// Shared Single Source of Truth contract (PRD Section 6).
class AgentPresenceState {
  const AgentPresenceState({
    this.state = 'idle',
    this.mood = 'neutral',
    this.source = 'system',
    this.bubbleText = '',
    this.priority = 10,
    this.ttlMs,
    this.transitionMs = 200,
    required this.updatedAt,
    this.manifest = _defaultManifest,
    this.settings = const MascotSettings(),
  });

  final String state;
  final String mood;
  final String source;
  final String bubbleText;
  final int priority;
  final int? ttlMs;
  final int transitionMs;
  final DateTime updatedAt;
  final Map<String, HermioneSpriteStateMeta> manifest;
  final MascotSettings settings;

  HermioneSpriteStateMeta get currentMeta =>
      manifest[state] ?? manifest['idle'] ?? _defaultManifest['idle']!;

  /// Returns the bundled Flutter asset path for the active state.
  /// Prefers dedicated transparent PNG/WebP and falls back safely.
  String get assetPath {
    const bundledPngs = {
      'idle',
      'typing',
      'thinking',
      'speaking',
      'happy',
      'angry',
      'sleeping',
    };
    if (bundledPngs.contains(state)) {
      return 'assets/hermione/$state.png';
    }
    return 'assets/hermione/${currentMeta.fallback}';
  }

  Map<String, dynamic> toContractJson() => {
        'state': state,
        'mood': mood,
        'source': source,
        'bubbleText': bubbleText,
        'priority': priority,
        'ttlMs': ttlMs,
        'updatedAt': updatedAt.toIso8601String(),
      };

  AgentPresenceState copyWith({
    String? state,
    String? mood,
    String? source,
    String? bubbleText,
    int? priority,
    int? ttlMs,
    bool clearTtl = false,
    int? transitionMs,
    DateTime? updatedAt,
    Map<String, HermioneSpriteStateMeta>? manifest,
    MascotSettings? settings,
  }) {
    return AgentPresenceState(
      state: state ?? this.state,
      mood: mood ?? this.mood,
      source: source ?? this.source,
      bubbleText: bubbleText ?? this.bubbleText,
      priority: priority ?? this.priority,
      ttlMs: clearTtl ? null : (ttlMs ?? this.ttlMs),
      transitionMs: transitionMs ?? this.transitionMs,
      updatedAt: updatedAt ?? this.updatedAt,
      manifest: manifest ?? this.manifest,
      settings: settings ?? this.settings,
    );
  }
}

const Map<String, HermioneSpriteStateMeta> _defaultManifest = {
  'idle': HermioneSpriteStateMeta(
    key: 'idle',
    asset: 'idle.webp',
    fallback: 'idle.png',
    loop: true,
    priority: 10,
    label: 'Ociosa',
    animation: 'breathe',
  ),
  'typing': HermioneSpriteStateMeta(
    key: 'typing',
    asset: 'typing.webp',
    fallback: 'typing.png',
    loop: true,
    priority: 80,
    label: 'Teclando',
    animation: 'type',
  ),
  'speaking': HermioneSpriteStateMeta(
    key: 'speaking',
    asset: 'speaking.webp',
    fallback: 'speaking.png',
    loop: true,
    priority: 90,
    label: 'Falando',
    animation: 'speak',
  ),
  'thinking': HermioneSpriteStateMeta(
    key: 'thinking',
    asset: 'thinking.webp',
    fallback: 'thinking.png',
    loop: true,
    priority: 70,
    label: 'Pensando',
    animation: 'think',
  ),
  'happy': HermioneSpriteStateMeta(
    key: 'happy',
    asset: 'happy.webp',
    fallback: 'happy.png',
    loop: false,
    durationMs: 4000,
    priority: 60,
    label: 'Feliz',
    animation: 'bounce',
  ),
  'sad': HermioneSpriteStateMeta(
    key: 'sad',
    asset: 'sad.webp',
    fallback: 'thinking.png',
    loop: false,
    durationMs: 5000,
    priority: 60,
    label: 'Triste',
    animation: 'droop',
  ),
  'angry': HermioneSpriteStateMeta(
    key: 'angry',
    asset: 'angry.webp',
    fallback: 'angry.png',
    loop: false,
    durationMs: 4000,
    priority: 85,
    label: 'Com raiva',
    animation: 'shake',
  ),
  'sleeping': HermioneSpriteStateMeta(
    key: 'sleeping',
    asset: 'sleeping.webp',
    fallback: 'sleeping.png',
    loop: true,
    priority: 20,
    label: 'Dormindo',
    animation: 'sleep',
  ),
  'dragging': HermioneSpriteStateMeta(
    key: 'dragging',
    asset: 'dragging.webp',
    fallback: 'idle.png',
    loop: true,
    priority: 100,
    label: 'Arrastando',
    animation: 'tilt',
  ),
};

/// Priority + TTL + Idle-sleep state machine for Hermione (RF-11 & RF-12).
class AgentStateNotifier extends StateNotifier<AgentPresenceState> {
  AgentStateNotifier({bool enableSleepTimer = true})
      : _enableSleepTimer = enableSleepTimer,
        super(AgentPresenceState(updatedAt: DateTime.now())) {
    _loadManifest();
    if (_enableSleepTimer) {
      _resetSleepTimer();
    }
  }

  final bool _enableSleepTimer;
  Timer? _ttlTimer;
  Timer? _sleepTimer;
  String _previousSteadyState = 'idle';

  Future<void> _loadManifest() async {
    try {
      final raw = await rootBundle.loadString('assets/hermione/states.json');
      final decoded = jsonDecode(raw);
      if (decoded is! Map) return;
      final rawStates = decoded['states'];
      if (rawStates is! Map) return;

      final parsed = <String, HermioneSpriteStateMeta>{};
      rawStates.forEach((key, value) {
        if (value is Map) {
          parsed[key.toString()] = HermioneSpriteStateMeta.fromJson(
            key.toString(),
            Map<String, dynamic>.from(value),
          );
        }
      });
      if (parsed.isNotEmpty && mounted) {
        final transitionMs = (decoded['transitionMs'] as num?)?.toInt() ?? 200;
        state = state.copyWith(
          manifest: parsed,
          transitionMs: transitionMs,
        );
      }
    } catch (_) {
      // Safe fallback to built-in manifest in tests or minimal environments.
    }
  }

  /// Transitions to `nextState` honoring priority and optional TTL.
  /// Pass `force: true` to override a higher-priority active state (e.g., finishing a turn or testing).
  void transition(
    String nextState, {
    String? mood,
    String source = 'agent',
    String bubbleText = '',
    int? ttlMs,
    bool force = false,
  }) {
    final targetKey =
        state.manifest.containsKey(nextState) ? nextState : 'idle';
    final meta = state.manifest[targetKey] ?? _defaultManifest['idle']!;

    if (!force &&
        state.state != 'idle' &&
        state.state != 'sleeping' &&
        meta.priority < state.priority) {
      return;
    }

    if (meta.loop && targetKey != 'dragging' && targetKey != 'sleeping') {
      _previousSteadyState = targetKey;
    }

    _ttlTimer?.cancel();
    final effectiveTtl = ttlMs ?? meta.durationMs;

    state = state.copyWith(
      state: targetKey,
      mood: mood ?? (targetKey == 'happy' || targetKey == 'sad' || targetKey == 'angry' ? targetKey : 'neutral'),
      source: source,
      bubbleText: bubbleText,
      priority: meta.priority,
      ttlMs: effectiveTtl,
      clearTtl: effectiveTtl == null,
      updatedAt: DateTime.now(),
    );

    DesktopBridge.pushAgentState(state.toContractJson());

    if (effectiveTtl != null && effectiveTtl > 0) {
      _ttlTimer = Timer(Duration(milliseconds: effectiveTtl), () {
        if (!mounted) return;
        transition(
          _previousSteadyState,
          source: 'ttl',
          bubbleText: '',
          force: true,
        );
      });
    }

    if (_enableSleepTimer) {
      if (targetKey == 'idle') {
        _resetSleepTimer();
      } else {
        _sleepTimer?.cancel();
      }
    }
  }

  /// Convenience helper triggered by AI response optional `mood` field.
  void applyMoodFromResponse(String? mood, {String bubbleText = ''}) {
    final normalized = (mood ?? '').trim().toLowerCase();
    if (normalized == 'happy' ||
        normalized == 'sad' ||
        normalized == 'angry' ||
        normalized == 'thinking') {
      transition(
        normalized,
        mood: normalized,
        source: 'llm',
        bubbleText: bubbleText,
        force: true,
      );
    } else {
      transition(
        'idle',
        mood: 'neutral',
        source: 'llm',
        bubbleText: bubbleText,
        force: true,
      );
    }
  }

  /// Syncs state received back from the Electron overlay (e.g., dragging / Testar expressão).
  void applyExternalSync(Map<String, dynamic> payload) {
    final st = payload['state']?.toString();
    if (st == null || st.isEmpty) return;
    transition(
      st,
      mood: payload['mood']?.toString(),
      source: payload['source']?.toString() ?? 'overlay',
      bubbleText: payload['bubbleText']?.toString() ?? '',
      ttlMs: (payload['ttlMs'] as num?)?.toInt(),
      force: true,
    );
  }

  void updateSettings(MascotSettings next) {
    state = state.copyWith(settings: next);
    DesktopBridge.updateMascotSettings(next.toJson());
    if (_enableSleepTimer && state.state == 'idle') {
      _resetSleepTimer();
    }
  }

  void wakeUp() {
    if (state.state == 'sleeping') {
      transition('idle', source: 'user', force: true);
    } else if (_enableSleepTimer) {
      _resetSleepTimer();
    }
  }

  void _resetSleepTimer() {
    _sleepTimer?.cancel();
    final mins = state.settings.sleepAfterMinutes;
    if (mins <= 0) return;
    _sleepTimer = Timer(Duration(minutes: mins), () {
      if (mounted && state.state == 'idle') {
        transition('sleeping', source: 'inactivity', force: true);
      }
    });
  }

  @override
  void dispose() {
    _ttlTimer?.cancel();
    _sleepTimer?.cancel();
    super.dispose();
  }
}

final agentStateProvider =
    StateNotifierProvider<AgentStateNotifier, AgentPresenceState>((ref) {
  return AgentStateNotifier();
});
