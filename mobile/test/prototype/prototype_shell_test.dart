import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kouboo/app.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';

Widget previewApp() => ProviderScope(
      overrides: [prototypePreviewModeProvider.overrideWithValue(true)],
      child: const KoubooApp(),
    );

void main() {
  testWidgets('main shell exposes four bottom destinations', (tester) async {
    await tester.pumpWidget(previewApp());
    expect(find.text('AI 智能成片'), findsOneWidget);

    await tester.tap(find.text('资源'));
    await tester.pumpAndSettle();
    expect(find.text('我的资源'), findsOneWidget);
  });

  testWidgets('hero opens the first guided stage and can return',
      (tester) async {
    await tester.pumpWidget(previewApp());
    await tester.tap(find.text('AI 智能成片'));
    await tester.pumpAndSettle();
    expect(find.text('项目工作台 · 提取文案'), findsOneWidget);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('AI 智能成片'), findsOneWidget);
  });
}
