import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../services/url_opener.dart';
import '../theme/hermione_theme.dart';

/// Selectable rich-text widget for Hermione chat bubbles.
///
/// Supports:
/// - Full mouse/touch text selection (`SelectableText.rich`)
/// - Markdown links `[label](https://...)` rendered cleanly as clickable labels
///   (hiding long raw URLs such as Google News redirect tokens)
/// - Bare `http://` / `https://` URLs shortened to a clean readable domain label
/// - Bold `**text**`, italic `*text*`, inline code `` `code` ``,
///   fenced code blocks ```` ```...``` ````, and Markdown headings (`#`, `##`, `###`).
class MarkdownMessageText extends StatefulWidget {
  const MarkdownMessageText({
    super.key,
    required this.content,
    this.baseStyle,
    this.onLinkTap,
  });

  final String content;
  final TextStyle? baseStyle;

  /// Optional override for link taps (useful in tests or custom navigation).
  final void Function(String url)? onLinkTap;

  /// Formats a bare URL into a concise, readable display label.
  static String formatBareUrlLabel(String rawUrl) {
    final uri = Uri.tryParse(rawUrl);
    if (uri == null || uri.host.isEmpty) {
      return rawUrl.length > 42 ? '${rawUrl.substring(0, 39)}...' : rawUrl;
    }
    final host = uri.host.replaceFirst(RegExp(r'^www\.'), '');
    final segments = uri.pathSegments.where((s) => s.isNotEmpty).toList();
    // Hide opaque redirect paths (e.g. Google News /rss/articles/CBMi...)
    if (host.contains('news.google.com') ||
        (segments.isNotEmpty && segments.last.length > 40)) {
      return host;
    }
    if (segments.isEmpty) return host;
    final shortPath = '/${segments.take(2).join('/')}';
    final combined = '$host$shortPath';
    if (combined.length <= 44) return combined;
    return '${combined.substring(0, 41)}...';
  }

  @override
  State<MarkdownMessageText> createState() => _MarkdownMessageTextState();
}

class _MarkdownMessageTextState extends State<MarkdownMessageText> {
  final List<TapGestureRecognizer> _recognizers = [];
  TextSpan? _cachedSpan;
  String? _cachedContent;
  TextStyle? _cachedStyle;

  static final RegExp _tokenRegex = RegExp(
    r'```(?:[a-zA-Z0-9_+-]*)\n?([\s\S]*?)```' // 1: fenced code block
    r'|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)' // 2: link label, 3: link url
    r'|\*\*(.+?)\*\*' // 4: bold
    r'|`([^`\n]+)`' // 5: inline code
    r'|(?<!\*)\*([^*\n]+)\*(?!\*)' // 6: italic
    r'|(https?:\/\/[^\s<>()]+)', // 7: bare url
    dotAll: false,
  );

  static final RegExp _headingRegex = RegExp(r'^(#{1,3})\s+(.+)$');

  @override
  void dispose() {
    _clearRecognizers();
    super.dispose();
  }

  void _clearRecognizers() {
    for (final r in _recognizers) {
      r.dispose();
    }
    _recognizers.clear();
  }

  Future<void> _handleLinkTap(String url) async {
    if (widget.onLinkTap != null) {
      widget.onLinkTap!(url);
      return;
    }
    final opened = await openExternalUrl(url);
    if (!opened && mounted) {
      await Clipboard.setData(ClipboardData(text: url));
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Link copiado para a área de transferência'),
          duration: Duration(seconds: 2),
          behavior: SnackBarBehavior.floating,
        ),
      );
    }
  }

  TextSpan _buildLinkSpan(String label, String url, TextStyle base) {
    final recognizer = TapGestureRecognizer()
      ..onTap = () => _handleLinkTap(url);
    _recognizers.add(recognizer);

    final cleanLabel = label.trim().isEmpty
        ? MarkdownMessageText.formatBareUrlLabel(url)
        : label.trim();

    return TextSpan(
      text: '$cleanLabel ↗',
      style: base.copyWith(
        color: HermioneColors.accentPrimary,
        fontWeight: FontWeight.w500,
        decoration: TextDecoration.underline,
        decorationColor: HermioneColors.accentPrimary.withOpacity(0.65),
      ),
      recognizer: recognizer,
    );
  }

  List<InlineSpan> _parseInline(String text, TextStyle base) {
    final spans = <InlineSpan>[];
    var cursor = 0;

    for (final match in _tokenRegex.allMatches(text)) {
      if (match.start > cursor) {
        spans.add(TextSpan(text: text.substring(cursor, match.start), style: base));
      }

      if (match.group(1) != null) {
        // Fenced code block
        final code = match.group(1)!.trimRight();
        spans.add(
          TextSpan(
            text: code,
            style: base.copyWith(
              fontFamily: 'monospace',
              fontSize: (base.fontSize ?? 15) - 1.5,
              color: HermioneColors.accentPrimary,
              backgroundColor: HermioneColors.bgSurface,
            ),
          ),
        );
      } else if (match.group(2) != null && match.group(3) != null) {
        // Markdown link [label](url)
        final label = match.group(2)!;
        final url = match.group(3)!;
        spans.add(_buildLinkSpan(label, url, base));
      } else if (match.group(4) != null) {
        // Bold **text** — recursively parse links/code inside bold
        final boldText = match.group(4)!;
        spans.addAll(
          _parseInline(
            boldText,
            base.copyWith(fontWeight: FontWeight.w700),
          ),
        );
      } else if (match.group(5) != null) {
        // Inline code `code`
        spans.add(
          TextSpan(
            text: ' ${match.group(5)!} ',
            style: base.copyWith(
              fontFamily: 'monospace',
              fontSize: (base.fontSize ?? 15) - 1.5,
              color: HermioneColors.accentSecondary,
              backgroundColor: HermioneColors.bgSurface,
            ),
          ),
        );
      } else if (match.group(6) != null) {
        // Italic *text*
        spans.add(
          TextSpan(
            text: match.group(6)!,
            style: base.copyWith(fontStyle: FontStyle.italic),
          ),
        );
      } else if (match.group(7) != null) {
        // Bare URL — strip trailing punctuation so periods/commas stay outside link
        var url = match.group(7)!;
        var trailing = '';
        while (url.isNotEmpty && '.,;:!?'.contains(url[url.length - 1])) {
          trailing = url[url.length - 1] + trailing;
          url = url.substring(0, url.length - 1);
        }
        spans.add(
          _buildLinkSpan(
            MarkdownMessageText.formatBareUrlLabel(url),
            url,
            base,
          ),
        );
        if (trailing.isNotEmpty) {
          spans.add(TextSpan(text: trailing, style: base));
        }
      }

      cursor = match.end;
    }

    if (cursor < text.length) {
      spans.add(TextSpan(text: text.substring(cursor), style: base));
    }

    return spans;
  }

  TextSpan _buildDocumentSpan(String content, TextStyle base) {
    _clearRecognizers();

    // If the content contains fenced code blocks, parse as a single stream
    if (content.contains('```')) {
      return TextSpan(style: base, children: _parseInline(content, base));
    }

    final lines = content.split('\n');
    final children = <InlineSpan>[];

    for (var i = 0; i < lines.length; i++) {
      final line = lines[i];
      final headingMatch = _headingRegex.firstMatch(line);
      if (headingMatch != null) {
        final level = headingMatch.group(1)!.length;
        final headingText = headingMatch.group(2)!;
        final headingStyle = base.copyWith(
          fontWeight: FontWeight.w700,
          fontSize: (base.fontSize ?? 15) + (level == 1 ? 3 : level == 2 ? 2 : 1),
          color: HermioneColors.textPrimary,
        );
        children.addAll(_parseInline(headingText, headingStyle));
      } else {
        children.addAll(_parseInline(line, base));
      }
      if (i < lines.length - 1) {
        children.add(const TextSpan(text: '\n'));
      }
    }

    return TextSpan(style: base, children: children);
  }

  @override
  Widget build(BuildContext context) {
    final effectiveStyle = widget.baseStyle ??
        const TextStyle(
          color: HermioneColors.textPrimary,
          fontSize: 15,
          height: 1.45,
        );

    if (_cachedSpan == null ||
        _cachedContent != widget.content ||
        _cachedStyle != effectiveStyle) {
      _cachedContent = widget.content;
      _cachedStyle = effectiveStyle;
      _cachedSpan = _buildDocumentSpan(widget.content, effectiveStyle);
    }

    return SelectableText.rich(
      _cachedSpan!,
      style: effectiveStyle,
      cursorColor: HermioneColors.accentPrimary,
    );
  }
}
