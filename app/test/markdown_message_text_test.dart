import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:Hermione_app/widgets/markdown_message_text.dart';

void main() {
  group('MarkdownMessageText', () {
    testWidgets(
      'hides long Markdown URLs behind clean clickable label and strips bold markers',
      (tester) async {
        const longUrl =
            'https://news.google.com/rss/articles/CBMi1AFBVV95cUxNS2ZBQ3R2X01sN1hVb2RpVzB1Y0h1Y1ZkZHN3YkNNVUVvRnFvWG9IWUU?oc=5';
        const sample =
            '1. **Diego Ribas relembra trajetória**: Entrevista divulgada hoje. [Leia mais aqui]($longUrl)';

        String? tappedUrl;
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: MarkdownMessageText(
                content: sample,
                onLinkTap: (url) => tappedUrl = url,
              ),
            ),
          ),
        );

        final selectable =
            tester.widget<SelectableText>(find.byType(SelectableText));
        final plainText = selectable.textSpan!.toPlainText();

        expect(plainText, contains('Diego Ribas relembra trajetória'));
        expect(plainText, isNot(contains('**')));
        expect(plainText, contains('Leia mais aqui ↗'));
        expect(plainText, isNot(contains('CBMi1AFBVV95cUxNS2ZBQ3')));
        expect(tappedUrl, isNull);
      },
    );

    test('formatBareUrlLabel shortens long Google News and path URLs cleanly', () {
      expect(
        MarkdownMessageText.formatBareUrlLabel(
          'https://news.google.com/rss/articles/CBMi1AFBVV95cUxNS2ZBQ3R2X01sN1hVb2RpVzB1Y0h1?oc=5',
        ),
        'news.google.com',
      );
      expect(
        MarkdownMessageText.formatBareUrlLabel(
          'https://www.ge.globo.com/futebol/times/flamengo/',
        ),
        'ge.globo.com/futebol/times',
      );
    });

    testWidgets('renders bare URLs shortened inside SelectableText', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: MarkdownMessageText(
              content:
                  'Veja em https://news.google.com/rss/articles/CBMi_wFBVV95cUxNMkF0RWRLS1RBZTBJYkp.',
            ),
          ),
        ),
      );

      final selectable =
          tester.widget<SelectableText>(find.byType(SelectableText));
      final plainText = selectable.textSpan!.toPlainText();

      expect(plainText, contains('news.google.com ↗.'));
      expect(plainText, isNot(contains('CBMi_wFBVV95')));
    });

    testWidgets('clipboard fallback works cleanly when openExternalUrl returns false',
        (tester) async {
      String? copiedText;
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') {
          copiedText = (call.arguments as Map)['text'] as String?;
        }
        return null;
      });
      addTearDown(() {
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
            .setMockMethodCallHandler(SystemChannels.platform, null);
      });

      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: MarkdownMessageText(
              content: '[Abrir notícia](https://ge.globo.com/flamengo)',
            ),
          ),
        ),
      );

      expect(find.byType(SelectableText), findsOneWidget);
      expect(copiedText, isNull);
    });
  });
}
