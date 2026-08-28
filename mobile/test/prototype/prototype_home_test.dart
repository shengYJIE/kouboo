import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kouboo/app.dart';
import 'package:kouboo/features/prototype/pages/prototype_home_page.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/widgets/prototype_components.dart';

Widget previewApp() => ProviderScope(
      overrides: [prototypePreviewModeProvider.overrideWithValue(true)],
      child: const KoubooApp(),
    );

void main() {
  testWidgets('homepage hero is integrated and opens extraction',
      (tester) async {
    await tester.pumpWidget(previewApp());

    final hero = find.byKey(const Key('ai-production-hero'));
    expect(hero, findsOneWidget);
    expect(find.descendant(of: hero, matching: find.text('AI 智能成片')),
        findsOneWidget);
    expect(
        find.descendant(of: hero, matching: find.text('开始制作')), findsOneWidget);

    await tester.tap(find.text('开始制作'));
    await tester.pumpAndSettle();
    expect(find.text('提取文案'), findsWidgets);
  });

  testWidgets('homepage can still open voice module', (tester) async {
    await tester.pumpWidget(previewApp());
    await tester.tap(find.text('定制声音'));
    await tester.pumpAndSettle();
    expect(find.text('声音选择'), findsOneWidget);
  });

  testWidgets('homepage tool labels stay inside cards on a narrow screen',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 1.2;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
      tester.platformDispatcher.clearTextScaleFactorTestValue();
    });

    await tester.pumpWidget(previewApp());
    await tester.pump();

    expect(tester.takeException(), isNull);
    final tiles = find.byType(ModuleTile);
    expect(tiles, findsNWidgets(4));
    for (final label in ['定制声音', '定制数字人', '文案提取', '智能字幕']) {
      expect(
        find.descendant(of: tiles, matching: find.text(label)),
        findsOneWidget,
      );
      final tile = find.widgetWithText(ModuleTile, label);
      final surface = find.descendant(
        of: tile,
        matching: find.byType(Container),
      );
      expect(surface, findsOneWidget);
      expect(
        find.descendant(of: surface, matching: find.text(label)),
        findsOneWidget,
      );
      expect(
        find.descendant(of: surface, matching: find.byType(Icon)),
        findsOneWidget,
      );
    }
  });

  testWidgets('homepage owns exactly one scrollable', (tester) async {
    await tester.pumpWidget(previewApp());

    final home = find.byType(PrototypeHomePage);
    expect(home, findsOneWidget);
    expect(
      find.descendant(of: home, matching: find.byType(Scrollable)),
      findsOneWidget,
    );
    expect(
      find.descendant(of: home, matching: find.byType(ListView)),
      findsNothing,
    );
    expect(
      find.descendant(of: home, matching: find.byType(GridView)),
      findsNothing,
    );
    expect(
      find.descendant(of: home, matching: find.byType(CustomScrollView)),
      findsNothing,
    );
  });

  testWidgets('homepage headings and cards share their section columns',
      (tester) async {
    await tester.pumpWidget(previewApp());

    final tools = find.byKey(const Key('home-tools-section'));
    final avatars = find.byKey(const Key('home-avatars-section'));
    expect(tester.widget(tools), isA<Column>());
    expect(tester.widget(avatars), isA<Column>());
    expect(
      find.descendant(of: tools, matching: find.text('创作工具')),
      findsOneWidget,
    );
    expect(
      find.descendant(of: tools, matching: find.byType(ModuleTile)),
      findsNWidgets(4),
    );
    expect(
      find.descendant(of: avatars, matching: find.text('我的数字人')),
      findsOneWidget,
    );
    expect(
      find.descendant(of: avatars, matching: find.text('查看全部')),
      findsOneWidget,
    );
    for (final name in ['林汐', '人物 B', '新建人物']) {
      expect(
        find.descendant(of: avatars, matching: find.text(name)),
        findsOneWidget,
      );
    }
  });
}
