import 'dart:convert';
import 'dart:js_interop';
import 'dart:js_interop_unsafe';

/// Web/Electron implementation of the Desktop Bridge using `window.hermioneDesktop`.
/// When running in a regular browser (not inside Electron), every method degrades
/// silently with zero console errors (RNF-02).
class DesktopBridgeImpl {
  static JSObject? get _bridge {
    try {
      final prop = globalContext['hermioneDesktop'];
      if (prop == null || prop.isUndefinedOrNull) return null;
      return prop as JSObject;
    } catch (_) {
      return null;
    }
  }

  static bool get isDesktopShell => _bridge != null;

  static void pushAgentState(Map<String, dynamic> state) {
    final b = _bridge;
    if (b == null) return;
    try {
      b.callMethod('pushAgentState'.toJS, jsonEncode(state).toJS);
    } catch (_) {}
  }

  static void minimizeToMascot() {
    final b = _bridge;
    if (b == null) return;
    try {
      b.callMethod('minimizeToMascot'.toJS);
    } catch (_) {}
  }

  static void updateMascotSettings(Map<String, dynamic> settings) {
    final b = _bridge;
    if (b == null) return;
    try {
      b.callMethod('updateSettings'.toJS, jsonEncode(settings).toJS);
    } catch (_) {}
  }

  static void setPersonalityMode(String mode) {
    final b = _bridge;
    if (b == null) return;
    try {
      b.callMethod('setMode'.toJS, mode.toJS);
    } catch (_) {}
  }

  static void registerListeners({
    void Function(String command)? onQuickCommand,
    void Function(String mode)? onModeChanged,
    void Function(Map<String, dynamic> state)? onStateSync,
  }) {
    final b = _bridge;
    if (b == null) return;
    try {
      if (onQuickCommand != null) {
        b.callMethod(
          'onQuickCommand'.toJS,
          ((JSString cmd) {
            final text = cmd.toDart.trim();
            if (text.isNotEmpty) onQuickCommand(text);
          }).toJS,
        );
      }
      if (onModeChanged != null) {
        b.callMethod(
          'onModeChanged'.toJS,
          ((JSString mode) {
            final m = mode.toDart.trim();
            if (m.isNotEmpty) onModeChanged(m);
          }).toJS,
        );
      }
      if (onStateSync != null) {
        b.callMethod(
          'onStateSync'.toJS,
          ((JSString rawJson) {
            try {
              final decoded = jsonDecode(rawJson.toDart);
              if (decoded is Map) {
                onStateSync(Map<String, dynamic>.from(decoded));
              }
            } catch (_) {}
          }).toJS,
        );
      }
    } catch (_) {}
  }
}
