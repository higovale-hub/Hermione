import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/providers/agent_state_provider.dart';
import 'package:Hermione_app/theme/hermione_theme.dart';

/// Animated Hermione character widget with 200ms crossfade, subtle `#4FD1B8` halo,
/// state-driven micro-motion, safe fallback, and `prefers-reduced-motion` support (RNF-04).
class HermioneAvatar extends ConsumerStatefulWidget {
  const HermioneAvatar({
    super.key,
    this.size = 132,
    this.showHalo = true,
    this.showStatePill = false,
    this.overrideState,
  });

  final double size;
  final bool showHalo;
  final bool showStatePill;
  final String? overrideState;

  @override
  ConsumerState<HermioneAvatar> createState() => _HermioneAvatarState();
}

class _HermioneAvatarState extends ConsumerState<HermioneAvatar>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 2800),
    )..repeat();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final agentState = ref.watch(agentStateProvider);
    final activeKey = widget.overrideState ?? agentState.state;
    final meta = agentState.manifest[activeKey] ?? agentState.currentMeta;
    final reduceMotion = MediaQuery.disableAnimationsOf(context) ||
        agentState.settings.pauseAnimations;

    final assetPath = widget.overrideState != null
        ? 'assets/hermione/${const {'idle', 'typing', 'thinking', 'speaking', 'happy', 'angry', 'sleeping'}.contains(activeKey) ? '$activeKey.png' : meta.fallback}'
        : agentState.assetPath;

    final imageWidget = AnimatedSwitcher(
      duration: Duration(milliseconds: agentState.transitionMs),
      switchInCurve: Curves.easeInOut,
      switchOutCurve: Curves.easeInOut,
      child: Image.asset(
        assetPath,
        key: ValueKey<String>(assetPath),
        width: widget.size,
        height: widget.size,
        fit: BoxFit.contain,
        filterQuality: FilterQuality.high,
        errorBuilder: (_, __, ___) => Image.asset(
          'assets/hermione/idle.png',
          width: widget.size,
          height: widget.size,
          fit: BoxFit.contain,
          errorBuilder: (_, __, ___) => Icon(
            Icons.auto_awesome,
            size: widget.size * 0.5,
            color: HermioneColors.accentPrimary,
          ),
        ),
      ),
    );

    final animatedCharacter = reduceMotion
        ? imageWidget
        : AnimatedBuilder(
            animation: _controller,
            builder: (context, child) {
              final t = _controller.value * 2 * math.pi;
              double dy = 0;
              double dx = 0;
              double angle = 0;
              double scale = 1.0;

              switch (meta.animation) {
                case 'bounce':
                  dy = -math.sin(t * 2).abs() * 5.0;
                  scale = 1.0 + math.sin(t * 2).abs() * 0.02;
                  break;
                case 'shake':
                  dx = math.sin(t * 6) * 3.0;
                  break;
                case 'tilt':
                  angle = 0.06;
                  dy = -3.0;
                  break;
                case 'type':
                  dy = math.sin(t * 3) * 1.5;
                  break;
                case 'speak':
                  scale = 1.0 + math.sin(t * 3) * 0.015;
                  break;
                case 'droop':
                  dy = 3.0 + math.sin(t) * 1.0;
                  break;
                case 'sleep':
                  scale = 1.0 + math.sin(t * 0.5) * 0.012;
                  break;
                case 'think':
                case 'breathe':
                default:
                  dy = math.sin(t) * 2.2;
                  scale = 1.0 + math.sin(t) * 0.008;
                  break;
              }

              return Transform.translate(
                offset: Offset(dx, dy),
                child: Transform.rotate(
                  angle: angle,
                  child: Transform.scale(
                    scale: scale,
                    child: child,
                  ),
                ),
              );
            },
            child: imageWidget,
          );

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Stack(
          alignment: Alignment.center,
          clipBehavior: Clip.none,
          children: [
            if (widget.showHalo)
              Container(
                width: widget.size * 0.92,
                height: widget.size * 0.92,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: RadialGradient(
                    colors: [
                      HermioneColors.accentPrimary.withOpacity(0.24),
                      HermioneColors.accentPrimary.withOpacity(0.05),
                      Colors.transparent,
                    ],
                  ),
                ),
              ),
            animatedCharacter,
            if (activeKey == 'sleeping')
              Positioned(
                top: 4,
                right: 6,
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                  decoration: BoxDecoration(
                    color: HermioneColors.bgCard.withOpacity(0.9),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: HermioneColors.borderSubtle),
                  ),
                  child: const Text(
                    'Zzz',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w600,
                      color: HermioneColors.accentSecondary,
                    ),
                  ),
                ),
              ),
          ],
        ),
        if (widget.showStatePill) ...[
          const SizedBox(height: 6),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
            decoration: BoxDecoration(
              color: HermioneColors.bgCard,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: HermioneColors.borderSubtle),
            ),
            child: Text(
              meta.label,
              style: const TextStyle(
                fontSize: 11,
                color: HermioneColors.textSecondary,
              ),
            ),
          ),
        ],
      ],
    );
  }
}
