import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:kouboo/features/prototype/prototype_text_styles.dart';
import 'package:kouboo/features/prototype/widgets/prototype_color_picker.dart';
import 'package:kouboo/features/prototype/widgets/prototype_text_previews.dart';

void main() {
  testWidgets('color controls expose twelve presets and custom picker',
      (tester) async {
    var selected = 0xFFFFFFFF;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: StatefulBuilder(
            builder: (context, setState) => PrototypeColorControls(
              keyPrefix: 'test',
              value: selected,
              onChanged: (value) => setState(() => selected = value),
            ),
          ),
        ),
      ),
    );

    expect(prototypeColorPresets, hasLength(12));
    for (final color in prototypeColorPresets) {
      expect(find.byKey(ValueKey('test-color-$color')), findsOneWidget);
    }
    expect(find.byKey(const Key('test-custom-color')), findsOneWidget);
  });

  testWidgets('cover preview uses the supplied image and clamps drag updates',
      (tester) async {
    final image = MemoryImage(Uint8List.fromList(const <int>[1, 2, 3]));
    Offset? position;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Center(
            child: SizedBox(
              width: 180,
              child: CoverTitlePreview(
                thumbnail: image,
                title: '三个实用技巧',
                fontFamily: 'Noto Serif SC',
                fontSize: 72,
                colorValue: 0xFFFFE044,
                xNormalized: .5,
                yNormalized: .18,
                onPositionChanged: (x, y) => position = Offset(x, y),
              ),
            ),
          ),
        ),
      ),
    );

    expect(
      tester.widget<Image>(find.byKey(const Key('cover-thumbnail'))).image,
      same(image),
    );
    await tester.drag(
      find.byKey(const Key('cover-title-drag-target')),
      const Offset(1000, 1000),
    );
    expect(position, isNotNull);
    expect(position!.dx, inInclusiveRange(.05, .95));
    expect(position!.dy, inInclusiveRange(.05, .95));

    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    expect(tester.takeException(), isNull);
  });

  testWidgets('cover title has a practical touch target', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox(
            width: 180,
            child: CoverTitlePreview(
              title: 'A',
              fontFamily: 'Noto Sans SC',
              fontSize: 24,
              colorValue: 0xFFFFFFFF,
              xNormalized: .5,
              yNormalized: .5,
              onPositionChanged: (_, __) {},
            ),
          ),
        ),
      ),
    );

    final targetSize = tester.getSize(
      find.byKey(const Key('cover-title-drag-target')),
    );
    expect(targetSize.width, greaterThanOrEqualTo(48));
    expect(targetSize.height, greaterThanOrEqualTo(48));
  });

  testWidgets(
      'cover title wins horizontal vertical and diagonal drags in a list',
      (tester) async {
    Future<Offset> dragTitle(Offset delta) async {
      var position = const Offset(.5, .5);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ListView(
              children: [
                Center(
                  child: SizedBox(
                    width: 180,
                    child: CoverTitlePreview(
                      title: 'Drag me',
                      fontFamily: 'Noto Sans SC',
                      fontSize: 72,
                      colorValue: 0xFFFFFFFF,
                      xNormalized: .5,
                      yNormalized: .5,
                      onPositionChanged: (x, y) {
                        position = Offset(x, y);
                      },
                    ),
                  ),
                ),
                const SizedBox(height: 800),
              ],
            ),
          ),
        ),
      );

      final gesture = await tester.startGesture(
        tester.getCenter(find.byKey(const Key('cover-title-drag-target'))),
      );
      await gesture.moveBy(delta);
      final positionDuringDrag = position;
      await gesture.up();
      return positionDuringDrag;
    }

    expect((await dragTitle(const Offset(80, 0))).dx, greaterThan(.5));
    expect((await dragTitle(const Offset(0, 80))).dy, greaterThan(.5));
    final diagonal = await dragTitle(const Offset(80, 80));
    expect(diagonal.dx, greaterThan(.5));
    expect(diagonal.dy, greaterThan(.5));
  });

  testWidgets('cover title stays fully inside the five percent safe area',
      (tester) async {
    Offset? position;
    await tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox(
            width: 230,
            child: CoverTitlePreview(
              title: '第一行标题\n第二行标题',
              fontFamily: 'Noto Sans SC',
              fontSize: 120,
              colorValue: 0xFFFFFFFF,
              xNormalized: .5,
              yNormalized: .5,
              onPositionChanged: (x, y) => position = Offset(x, y),
            ),
          ),
        ),
      ),
    );
    final previewSize = tester.getSize(find.byType(CoverTitlePreview));
    final titleSize = tester.getSize(
      find.byKey(const Key('cover-title-drag-target')),
    );
    final minX = .05 + titleSize.width / previewSize.width / 2;
    final maxX = .95 - titleSize.width / previewSize.width / 2;
    final minY = .05 + titleSize.height / previewSize.height / 2;
    final maxY = .95 - titleSize.height / previewSize.height / 2;

    for (final delta in const [
      Offset(-1000, -1000),
      Offset(2000, 0),
      Offset(0, 2000),
      Offset(-2000, 0),
    ]) {
      await tester.drag(
        find.byKey(const Key('cover-title-drag-target')),
        delta,
      );
      expect(position!.dx, inInclusiveRange(minX, maxX));
      expect(position!.dy, inInclusiveRange(minY, maxY));
    }
  });

  testWidgets('cover title scales final pixels against 1080 width',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox(
            width: 230,
            child: CoverTitlePreview(
              title: '标题',
              fontFamily: 'Noto Sans SC',
              fontSize: 24,
              colorValue: 0xFFFFFFFF,
              xNormalized: .5,
              yNormalized: .5,
              onPositionChanged: (_, __) {},
            ),
          ),
        ),
      ),
    );

    final text = tester.widget<Text>(
      find.descendant(
        of: find.byKey(const Key('cover-title-drag-target')),
        matching: find.byType(Text),
      ),
    );
    expect(text.style?.fontSize, 8);
  });

  testWidgets('cover title reclamps after its font size grows', (tester) async {
    var fontSize = 24.0;
    var x = .5;
    var y = .5;
    late StateSetter update;
    await tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox(
            width: 230,
            child: StatefulBuilder(
              builder: (context, setState) {
                update = setState;
                return CoverTitlePreview(
                  title: '第一行标题\n第二行标题',
                  fontFamily: 'Noto Sans SC',
                  fontSize: fontSize,
                  colorValue: 0xFFFFFFFF,
                  xNormalized: x,
                  yNormalized: y,
                  onPositionChanged: (nextX, nextY) {
                    x = nextX;
                    y = nextY;
                  },
                );
              },
            ),
          ),
        ),
      ),
    );
    await tester.drag(
      find.byKey(const Key('cover-title-drag-target')),
      const Offset(1000, 0),
    );
    update(() => fontSize = 120);
    await tester.pump();
    await tester.pump();

    final previewRect = tester.getRect(find.byType(CoverTitlePreview));
    final titleRect = tester.getRect(
      find.byKey(const Key('cover-title-drag-target')),
    );
    expect(
      titleRect.right,
      lessThanOrEqualTo(previewRect.right - previewRect.width * .05 + .5),
    );
  });

  testWidgets('subtitle preview applies template font and one-line bounds',
      (tester) async {
    final template = prototypeSubtitleTemplates.firstWhere(
      (item) => item.id == 'serif_rise',
    );
    await tester.pumpWidget(
      MaterialApp(
        home: MediaQuery(
          data: const MediaQueryData(disableAnimations: true),
          child: Scaffold(
            body: DynamicSubtitlePreview(
              template: template,
              text: '这是一条很长但必须保持单行并且不能超出屏幕的字幕',
              fontSize: 72,
              colorValue: 0xFFFFFFFF,
              position: 'bottom',
            ),
          ),
        ),
      ),
    );

    expect(find.byKey(const Key('subtitle-preview-static')), findsOneWidget);
    final text = tester.widget<Text>(
      find.byKey(const Key('subtitle-preview-text')),
    );
    expect(text.style?.fontFamily, 'Noto Serif SC');
    expect(text.maxLines, 1);
    expect(text.overflow, TextOverflow.clip);
    expect(tester.takeException(), isNull);
  });

  testWidgets('subtitle preview animates when motion is enabled',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DynamicSubtitlePreview(
            template: prototypeSubtitleTemplates.first,
            text: '字幕预览',
            fontSize: 72,
            colorValue: 0xFFFFFFFF,
            position: 'middle',
          ),
        ),
      ),
    );

    expect(find.byKey(const Key('subtitle-preview-animated')), findsOneWidget);
    await tester.pump(const Duration(milliseconds: 100));
    expect(tester.takeException(), isNull);
  });

  testWidgets('template cards bind the six accepted motion specs',
      (tester) async {
    final image = MemoryImage(Uint8List.fromList(const <int>[1, 2, 3]));
    await tester.pumpWidget(
      MaterialApp(
        home: SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              for (final template in prototypeSubtitleTemplates)
                SubtitleTemplateCard(
                  key: ValueKey('card-${template.id}'),
                  template: template,
                  thumbnail: image,
                  selected: false,
                  onTap: () {},
                ),
            ],
          ),
        ),
      ),
    );

    final ids = tester
        .widgetList<DynamicSubtitlePreview>(
          find.byType(DynamicSubtitlePreview),
        )
        .map((preview) => preview.template.id)
        .toList();
    expect(ids, const [
      'simple_fade',
      'yellow_bounce',
      'serif_rise',
      'red_zoom',
      'cyan_slide',
      'gold_float',
    ]);
  });

  testWidgets('subtitle animation leaves the avatar frame stationary',
      (tester) async {
    final image = MemoryImage(Uint8List.fromList(const <int>[1, 2, 3]));
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DynamicSubtitlePreview(
            template: prototypeSubtitleTemplates.first,
            thumbnail: image,
            text: '字幕预览',
            fontSize: 72,
            colorValue: 0xFFFFFFFF,
            position: 'middle',
          ),
        ),
      ),
    );

    expect(
      find.ancestor(
        of: find.byKey(const Key('subtitle-thumbnail')),
        matching: find.byKey(const Key('subtitle-preview-animated')),
      ),
      findsNothing,
    );
  });

  testWidgets('subtitle animations stop outside TickerMode and dispose cleanly',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: TickerMode(
          enabled: false,
          child: Row(
            children: [
              for (final template in prototypeSubtitleTemplates)
                SizedBox(
                  width: 100,
                  child: DynamicSubtitlePreview(
                    template: template,
                    text: '字幕预览',
                    fontSize: 72,
                    colorValue: template.colorValue,
                    position: 'bottom',
                  ),
                ),
            ],
          ),
        ),
      ),
    );
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();

    expect(tester.takeException(), isNull);
  });

  testWidgets('color picker confirms a preset ARGB color', (tester) async {
    int? selected;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => TextButton(
            onPressed: () async {
              selected = await showPrototypeColorPicker(
                context,
                initialColor: 0xFFFFFFFF,
              );
            },
            child: const Text('open'),
          ),
        ),
      ),
    );

    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('color-preset-ffffe044')));
    await tester.tap(find.text('确定'));
    await tester.pumpAndSettle();

    expect(selected, 0xFFFFE044);
  });
}
