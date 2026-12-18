import 'dart:js_interop';
import 'dart:js_interop_unsafe';

/// Opens an external HTTP/HTTPS URL in a new browser tab safely.
Future<bool> openExternalUrl(String url) async {
  final trimmed = url.trim();
  if (!trimmed.startsWith('http://') && !trimmed.startsWith('https://')) {
    return false;
  }
  try {
    globalContext.callMethod(
      'open'.toJS,
      trimmed.toJS,
      '_blank'.toJS,
      'noopener,noreferrer'.toJS,
    );
    return true;
  } catch (_) {
    return false;
  }
}
