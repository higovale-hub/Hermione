/// Helper for mapping personality mode strings to their display representations.
///
/// Validates: Requirements 4.1, 4.2
class PersonalityModeDisplay {
  const PersonalityModeDisplay({
    required this.emoji,
    required this.text,
  });

  /// The emoji(s) for this personality mode.
  final String emoji;

  /// The localized display text for this personality mode.
  final String text;

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is PersonalityModeDisplay &&
          runtimeType == other.runtimeType &&
          emoji == other.emoji &&
          text == other.text;

  @override
  int get hashCode => emoji.hashCode ^ text.hashCode;

  @override
  String toString() => '$emoji $text';
}

/// Maps a personality mode string to its display representation.
///
/// Returns the correct emoji and text for valid modes:
/// - "nerd" → 🎮 Nerd
/// - "scientist" → 🔬 Cientista
/// - "mixed" → 🎮🔬 Misto
///
/// Returns `null` for invalid or unrecognized modes.
///
/// Validates: Requirements 4.1, 4.2
PersonalityModeDisplay? getPersonalityModeDisplay(String mode) {
  switch (mode) {
    case 'nerd':
      return const PersonalityModeDisplay(emoji: '🎮', text: 'Nerd');
    case 'scientist':
      return const PersonalityModeDisplay(emoji: '🔬', text: 'Cientista');
    case 'mixed':
      return const PersonalityModeDisplay(emoji: '🎮🔬', text: 'Misto');
    default:
      return null;
  }
}

/// The set of valid personality mode strings.
const Set<String> validPersonalityModes = {'nerd', 'scientist', 'mixed'};

/// Returns true if the given mode string is a valid personality mode.
bool isValidPersonalityMode(String mode) {
  return validPersonalityModes.contains(mode);
}
