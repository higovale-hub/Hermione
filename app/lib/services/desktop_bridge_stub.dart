/// Non-web / fallback stub for Electron Windows Desktop Bridge (RNF-02).
class DesktopBridgeImpl {
  static bool get isDesktopShell => false;

  static void pushAgentState(Map<String, dynamic> state) {}

  static void minimizeToMascot() {}

  static void updateMascotSettings(Map<String, dynamic> settings) {}

  static void setPersonalityMode(String mode) {}

  static void registerListeners({
    void Function(String command)? onQuickCommand,
    void Function(String mode)? onModeChanged,
    void Function(Map<String, dynamic> state)? onStateSync,
  }) {}
}
