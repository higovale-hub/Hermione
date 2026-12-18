import 'package:flutter/material.dart';

/// Design tokens for Hermione Desktop & Mobile UI (PRD — Redesign Desktop).
class HermioneColors {
  HermioneColors._();

  /// `--bg-canvas`: Main chat canvas background.
  static const Color bgCanvas = Color(0xFF0F111A);

  /// `--bg-surface`: Sidebar, unified header, and top/bottom navigation bars.
  static const Color bgSurface = Color(0xFF151825);

  /// `--bg-card`: Composer, message bubbles, mini-cards, and floating menus.
  static const Color bgCard = Color(0xFF1E2233);

  /// `--border-subtle`: 1px borders for cards, dividers, and composer.
  static const Color borderSubtle = Color(0xFF2C3248);

  /// `--accent-primary`: Active item, send button, input focus, and Hermione halo.
  static const Color accentPrimary = Color(0xFF4FD1B8);

  /// `--accent-secondary`: Persona/mode badges (Nerd), subtle alerts, indicators.
  static const Color accentSecondary = Color(0xFFD8B45A);

  /// `--text-primary`: Messages and headings.
  static const Color textPrimary = Color(0xFFE6E8F0);

  /// `--text-secondary`: Placeholders, metadata, and shortcut hints.
  static const Color textSecondary = Color(0xFF8E95A9);
}

/// Builds Hermione's Material 3 dark theme using the PRD design tokens and typography.
ThemeData buildHermioneTheme() {
  const fontFamily = 'Inter';
  const fontFallback = <String>[
    'Plus Jakarta Sans',
    'Segoe UI',
    'Roboto',
    'sans-serif',
  ];

  final baseTextTheme = ThemeData.dark().textTheme.apply(
        fontFamily: fontFamily,
        fontFamilyFallback: fontFallback,
        bodyColor: HermioneColors.textPrimary,
        displayColor: HermioneColors.textPrimary,
      );

  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.dark,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallback,
    textTheme: baseTextTheme.copyWith(
      headlineSmall: baseTextTheme.headlineSmall?.copyWith(
        fontWeight: FontWeight.w700,
        color: HermioneColors.textPrimary,
        letterSpacing: -0.3,
      ),
      titleLarge: baseTextTheme.titleLarge?.copyWith(
        fontWeight: FontWeight.w600,
        color: HermioneColors.textPrimary,
      ),
      titleMedium: baseTextTheme.titleMedium?.copyWith(
        fontWeight: FontWeight.w600,
        color: HermioneColors.textPrimary,
      ),
      bodyLarge: baseTextTheme.bodyLarge?.copyWith(
        color: HermioneColors.textPrimary,
        height: 1.45,
      ),
      bodyMedium: baseTextTheme.bodyMedium?.copyWith(
        color: HermioneColors.textPrimary,
        height: 1.45,
      ),
      bodySmall: baseTextTheme.bodySmall?.copyWith(
        color: HermioneColors.textSecondary,
      ),
      labelMedium: baseTextTheme.labelMedium?.copyWith(
        color: HermioneColors.textSecondary,
      ),
    ),
    colorScheme: const ColorScheme.dark(
      primary: HermioneColors.accentPrimary,
      secondary: HermioneColors.accentSecondary,
      tertiary: HermioneColors.accentPrimary,
      surface: HermioneColors.bgSurface,
      onPrimary: Color(0xFF0A1418),
      onSecondary: Color(0xFF1A160B),
      onSurface: HermioneColors.textPrimary,
      onSurfaceVariant: HermioneColors.textSecondary,
      outline: HermioneColors.borderSubtle,
      surfaceContainerHighest: HermioneColors.bgCard,
    ),
    scaffoldBackgroundColor: HermioneColors.bgCanvas,
    dividerColor: HermioneColors.borderSubtle,
    dividerTheme: const DividerThemeData(
      color: HermioneColors.borderSubtle,
      thickness: 1,
      space: 1,
    ),
    appBarTheme: const AppBarTheme(
      backgroundColor: HermioneColors.bgSurface,
      foregroundColor: HermioneColors.textPrimary,
      elevation: 0,
      scrolledUnderElevation: 0,
      surfaceTintColor: Colors.transparent,
      centerTitle: true,
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: HermioneColors.bgSurface,
      indicatorColor: HermioneColors.accentPrimary.withOpacity(0.18),
      iconTheme: WidgetStateProperty.resolveWith((states) {
        if (states.contains(WidgetState.selected)) {
          return const IconThemeData(color: HermioneColors.accentPrimary);
        }
        return const IconThemeData(color: HermioneColors.textSecondary);
      }),
      labelTextStyle: WidgetStateProperty.resolveWith((states) {
        if (states.contains(WidgetState.selected)) {
          return const TextStyle(
            color: HermioneColors.accentPrimary,
            fontSize: 12,
            fontWeight: FontWeight.w600,
          );
        }
        return const TextStyle(
          color: HermioneColors.textSecondary,
          fontSize: 12,
        );
      }),
      elevation: 0,
      surfaceTintColor: Colors.transparent,
    ),
    cardTheme: CardThemeData(
      color: HermioneColors.bgCard,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: HermioneColors.borderSubtle, width: 1),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: HermioneColors.bgCard,
      hintStyle: const TextStyle(color: HermioneColors.textSecondary),
      labelStyle: const TextStyle(color: HermioneColors.textSecondary),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: HermioneColors.borderSubtle, width: 1),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: HermioneColors.borderSubtle, width: 1),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: HermioneColors.accentPrimary, width: 1.5),
      ),
    ),
    elevatedButtonTheme: ElevatedButtonThemeData(
      style: ElevatedButton.styleFrom(
        backgroundColor: HermioneColors.accentPrimary,
        foregroundColor: const Color(0xFF0A1418),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
        ),
        padding: const EdgeInsets.symmetric(vertical: 16, horizontal: 20),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: HermioneColors.accentPrimary,
        foregroundColor: const Color(0xFF0A1418),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
        ),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: HermioneColors.textPrimary,
        side: const BorderSide(color: HermioneColors.borderSubtle),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
        ),
      ),
    ),
    switchTheme: SwitchThemeData(
      thumbColor: WidgetStateProperty.resolveWith((states) {
        if (states.contains(WidgetState.selected)) {
          return HermioneColors.accentPrimary;
        }
        return HermioneColors.textSecondary;
      }),
      trackColor: WidgetStateProperty.resolveWith((states) {
        if (states.contains(WidgetState.selected)) {
          return HermioneColors.accentPrimary.withOpacity(0.35);
        }
        return HermioneColors.borderSubtle;
      }),
    ),
    progressIndicatorTheme: const ProgressIndicatorThemeData(
      color: HermioneColors.accentPrimary,
    ),
    pageTransitionsTheme: const PageTransitionsTheme(
      builders: {
        TargetPlatform.android: FadeUpwardsPageTransitionsBuilder(),
      },
    ),
  );
}
