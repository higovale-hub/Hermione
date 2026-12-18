import 'desktop_bridge_stub.dart'
    if (dart.library.js_interop) 'desktop_bridge_web.dart';

/// Platform-safe facade for communicating with the Windows Electron shell
/// (`window.hermioneDesktop`) while degrading gracefully in standard browsers & mobile.
class DesktopBridge {
  DesktopBridge._();

  static bool get isDesktopShell => DesktopBridgeImpl.isDesktopShell;

  static void pushAgentState(Map<String, dynamic> state) =>
      DesktopBridgeImpl.pushAgentState(state);

  static void minimizeToMascot() => DesktopBridgeImpl.minimizeToMascot();

  static void updateMascotSettings(Map<String, dynamic> settings) =>
      DesktopBridgeImpl.updateMascotSettings(settings);

  static void setPersonalityMode(String mode) =>
      DesktopBridgeImpl.setPersonalityMode(mode);

  static void registerListeners({
    void Function(String command)? onQuickCommand,
    void Function(String mode)? onModeChanged,
    void Function(Map<String, dynamic> state)? onStateSync,
  }) =>
      DesktopBridgeImpl.registerListeners(
        onQuickCommand: onQuickCommand,
        onModeChanged: onModeChanged,
        onStateSync: onStateSync,
      );
}
