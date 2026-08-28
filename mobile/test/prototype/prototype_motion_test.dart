import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kouboo/features/prototype/pages/prototype_generation_pages.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';
import 'package:kouboo/features/prototype/widgets/prototype_components.dart';

Widget moduleHarness({bool disableAnimations = false}) {
  return MaterialApp(
    home: MediaQuery(
      data: MediaQueryData(disableAnimations: disableAnimations),
      child: Scaffold(
        body: Center(
          child: SizedBox(
            width: 100,
            height: 120,
            child: ModuleTile(
              label: '文案提取',
              icon: Icons.text_snippet_outlined,
              onTap: () {},
            ),
          ),
        ),
      ),
    ),
  );
}

void main() {
  testWidgets('module press uses one short implicit scale', (tester) async {
    await tester.pumpWidget(moduleHarness());
    final scale = find.byType(AnimatedScale);
    expect(scale, findsOneWidget);

    final gesture = await tester.startGesture(
      tester.getCenter(find.byType(ModuleTile)),
    );
    await tester.pump();
    expect(tester.widget<AnimatedScale>(scale).scale, 0.985);
    expect(
      tester.widget<AnimatedScale>(scale).duration,
      const Duration(milliseconds: 90),
    );

    await gesture.up();
    await tester.pump();
    expect(tester.widget<AnimatedScale>(scale).scale, 1);
    expect(
      tester.widget<AnimatedScale>(scale).duration,
      const Duration(milliseconds: 140),
    );
  });

  testWidgets('module press disables motion when requested', (tester) async {
    await tester.pumpWidget(moduleHarness(disableAnimations: true));
    final gesture = await tester.startGesture(
      tester.getCenter(find.byType(ModuleTile)),
    );
    await tester.pump();

    expect(
      tester.widget<AnimatedScale>(find.byType(AnimatedScale)).duration,
      Duration.zero,
    );
    await gesture.up();
  });

  testWidgets('waveform uses one switcher and no animated bars',
      (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: Scaffold(body: MockWaveform(playing: true))),
    );

    expect(find.byType(AnimatedSwitcher), findsOneWidget);
    expect(find.byType(AnimatedContainer), findsNothing);
    expect(find.byType(Container), findsNWidgets(22));
  });

  testWidgets('generation ring uses one tween animation', (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        generation: const PrototypeGeneration(
          status: GenerationStatus.running,
          progress: 20,
          stage: '语音合成',
        ),
      ),
      generationDuration: const Duration(seconds: 30),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeGenerationPage()),
      ),
    );
    await tester.pump();

    expect(find.byType(TweenAnimationBuilder<double>), findsOneWidget);
  });
}
