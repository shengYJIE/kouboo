# Kouboo Home Motion Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the Flutter prototype home with one scrollable and true card-owned labels, then remove avoidable animation and rebuild work across the complete offline creation flow.

**Architecture:** Keep the existing pages, Navigator routes, Riverpod store, fixtures, and Material components. Make surgical widget-tree changes in place: one `SingleChildScrollView` on home, one reusable implicit press-scale wrapper for the two clickable home card types, narrow Riverpod selectors for high-frequency pages, and one animation object per visual transition. No backend, media plugin, third-party animation package, or new route is introduced.

**Tech Stack:** Flutter 3.44.8, Dart 3.12.2, Material widgets, Riverpod 2.4, `flutter_test`, Android Gradle build.

---

## File map

- `mobile/lib/features/prototype/pages/prototype_home_page.dart`: replace nested home scrollables with one `SingleChildScrollView`, stable section keys, a four-card row, and a two-column avatar wrap.
- `mobile/lib/features/prototype/widgets/prototype_components.dart`: make tool contents descendants of a `Container`, add lightweight press feedback, and replace 22 waveform animations with one switcher.
- `mobile/lib/features/prototype/pages/prototype_extract_page.dart`: subscribe only to extraction state and use a 160 ms fade switch.
- `mobile/lib/features/prototype/pages/prototype_script_page.dart`: remove the redundant local rebuild while keeping character count, compliance, and optional rewrite behavior.
- `mobile/lib/features/prototype/pages/prototype_production_page.dart`: exclude speed and volume from the long page subscription and move each slider into a small selector-backed consumer.
- `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`: animate only the circular progress value with one `TweenAnimationBuilder<double>`.
- `mobile/test/prototype/prototype_home_test.dart`: verify the single home scrollable, section ownership, card descendants, narrow layout, and route regressions.
- `mobile/test/prototype/prototype_module_pages_test.dart`: verify extraction switching, script editing without duplicate UI state, and existing offline workflow behavior.
- `mobile/test/prototype/prototype_generation_test.dart`: verify speed and volume still update the Riverpod draft.
- `mobile/test/prototype/prototype_motion_test.dart`: verify press-scale accessibility, waveform animation count, and generation progress animation structure.
- `mobile/build/app/outputs/flutter-apk/`: generated Debug and Release APKs; binaries remain untracked.

## Task 1: Rebuild the home as one scroll tree

**Files:**
- Modify: `mobile/test/prototype/prototype_home_test.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_home_page.dart`

- [ ] **Step 1: Write failing home structure tests**

Add the home page import:

```dart
import 'package:kouboo/features/prototype/pages/prototype_home_page.dart';
```

Add these tests to `prototype_home_test.dart`:

```dart
testWidgets('homepage owns exactly one scrollable', (tester) async {
  await tester.pumpWidget(const ProviderScope(child: KoubooApp()));

  final home = find.byType(PrototypeHomePage);
  expect(home, findsOneWidget);
  expect(
    find.descendant(of: home, matching: find.byType(Scrollable)),
    findsOneWidget,
  );
  expect(find.descendant(of: home, matching: find.byType(ListView)), findsNothing);
  expect(find.descendant(of: home, matching: find.byType(GridView)), findsNothing);
  expect(
    find.descendant(of: home, matching: find.byType(CustomScrollView)),
    findsNothing,
  );
});

testWidgets('homepage headings and cards share their section columns',
    (tester) async {
  await tester.pumpWidget(const ProviderScope(child: KoubooApp()));

  final tools = find.byKey(const Key('home-tools-section'));
  final avatars = find.byKey(const Key('home-avatars-section'));
  expect(tester.widget(tools), isA<Column>());
  expect(tester.widget(avatars), isA<Column>());
  expect(find.descendant(of: tools, matching: find.text('创作工具')), findsOneWidget);
  expect(
    find.descendant(of: tools, matching: find.byType(ModuleTile)),
    findsNWidgets(4),
  );
  expect(find.descendant(of: avatars, matching: find.text('我的数字人')), findsOneWidget);
  expect(find.descendant(of: avatars, matching: find.text('查看全部')), findsOneWidget);
  for (final name in ['林汐', '人物 B', '新建人物']) {
    expect(find.descendant(of: avatars, matching: find.text(name)), findsOneWidget);
  }
});
```

- [ ] **Step 2: Run the tests and verify RED**

Run from `mobile`:

```text
flutter test --no-pub test/prototype/prototype_home_test.dart
```

Expected: FAIL because the current home contains a root `ListView`, a nested `GridView`, a horizontal `ListView`, and neither stable section key.

- [ ] **Step 3: Replace the home body with one `SingleChildScrollView`**

Replace the `SafeArea` body in `PrototypeHomePage.build` with this structure:

```dart
return SafeArea(
  child: SingleChildScrollView(
    padding: const EdgeInsets.fromLTRB(16, 18, 16, 24),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text(
          'Kouboo',
          style: TextStyle(fontSize: 31, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 4),
        Text(
          '让每一段表达，都有自己的数字人',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 22),
        GradientActionCard(
          key: const Key('ai-production-hero'),
          title: 'AI 智能成片',
          subtitle: '文案、人物、声音与画面自由组合',
          icon: Icons.auto_awesome,
          onTap: onStart,
        ),
        const SizedBox(height: 28),
        Column(
          key: const Key('home-tools-section'),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('创作工具', style: Theme.of(context).textTheme.headlineSmall),
            const SizedBox(height: 12),
            SizedBox(
              height: 120,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Expanded(
                    child: ModuleTile(
                      label: '定制声音',
                      icon: Icons.graphic_eq,
                      onTap: onOpenVoice,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: ModuleTile(
                      label: '定制数字人',
                      icon: Icons.face_retouching_natural,
                      onTap: () => _feedback(context, '数字人'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: ModuleTile(
                      label: '文案提取',
                      icon: Icons.text_snippet_outlined,
                      onTap: onStart,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: ModuleTile(
                      label: '智能字幕',
                      icon: Icons.subtitles_outlined,
                      onTap: () => _feedback(context, '字幕'),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
        const SizedBox(height: 28),
        Column(
          key: const Key('home-avatars-section'),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '我的数字人',
                    style: Theme.of(context).textTheme.headlineSmall,
                  ),
                ),
                TextButton(
                  onPressed: () => _feedback(context, '数字人资源库'),
                  child: const Text('查看全部'),
                ),
              ],
            ),
            const SizedBox(height: 10),
            LayoutBuilder(
              builder: (context, constraints) {
                final cardWidth = (constraints.maxWidth - 12) / 2;
                return Wrap(
                  spacing: 12,
                  runSpacing: 12,
                  children: [
                    SizedBox(
                      width: cardWidth,
                      height: 142,
                      child: const _AvatarPreview(name: '林汐', role: '生活方式'),
                    ),
                    SizedBox(
                      width: cardWidth,
                      height: 142,
                      child: const _AvatarPreview(name: '人物 B', role: '知识讲解'),
                    ),
                    SizedBox(
                      width: cardWidth,
                      height: 142,
                      child: const _AvatarPreview(name: '新建人物', role: '上传视频'),
                    ),
                  ],
                );
              },
            ),
          ],
        ),
        const SizedBox(height: 22),
        Card(
          child: ListTile(
            minVerticalPadding: 16,
            leading: const Icon(Icons.auto_awesome, color: Color(0xFF62F4E7)),
            title: const Text('热门字幕模板'),
            subtitle: const Text('简约高亮 · 双行跟随 · 品牌标题'),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => _feedback(context, '字幕模板'),
          ),
        ),
      ],
    ),
  ),
);
```

Remove `width: 154` from `_AvatarPreview` so each instance obeys its two-column `SizedBox` constraint.

- [ ] **Step 4: Run focused tests and verify GREEN**

```text
flutter test --no-pub test/prototype/prototype_home_test.dart
```

Expected: all home tests PASS; the existing 390×844 and 1.2 text-scale test reports no overflow.

- [ ] **Step 5: Commit the structural refactor**

```text
git add mobile/test/prototype/prototype_home_test.dart mobile/lib/features/prototype/pages/prototype_home_page.dart
git commit -m "refactor(mobile): use one home scroll tree"
```

## Task 2: Bind tool contents to their cards and add lightweight press feedback

**Files:**
- Create: `mobile/test/prototype/prototype_motion_test.dart`
- Modify: `mobile/test/prototype/prototype_home_test.dart`
- Modify: `mobile/lib/features/prototype/widgets/prototype_components.dart`

- [ ] **Step 1: Write failing ownership and press tests**

Add this assertion to the narrow-screen home test after finding the four `ModuleTile` widgets:

```dart
for (final label in ['定制声音', '定制数字人', '文案提取', '智能字幕']) {
  final tile = find.ancestor(
    of: find.text(label),
    matching: find.byType(ModuleTile),
  );
  final surface = find.descendant(of: tile, matching: find.byType(Container));
  expect(surface, findsOneWidget);
  expect(find.descendant(of: surface, matching: find.text(label)), findsOneWidget);
  expect(find.descendant(of: surface, matching: find.byType(Icon)), findsOneWidget);
}
```

Create `prototype_motion_test.dart` with:

```dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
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
}
```

- [ ] **Step 2: Run the tests and verify RED**

```text
flutter test --no-pub test/prototype/prototype_home_test.dart test/prototype/prototype_motion_test.dart
```

Expected: FAIL because `ModuleTile` still uses `Ink` as its surface and neither card type contains `AnimatedScale`.

- [ ] **Step 3: Add one private implicit press wrapper**

Add this widget to `prototype_components.dart`:

```dart
class _PressedScale extends StatefulWidget {
  const _PressedScale({required this.child});

  final Widget child;

  @override
  State<_PressedScale> createState() => _PressedScaleState();
}

class _PressedScaleState extends State<_PressedScale> {
  var _pressed = false;

  void _setPressed(bool value) {
    if (_pressed == value) return;
    setState(() => _pressed = value);
  }

  @override
  Widget build(BuildContext context) {
    final disableAnimations = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    return Listener(
      onPointerDown: (_) => _setPressed(true),
      onPointerUp: (_) => _setPressed(false),
      onPointerCancel: (_) => _setPressed(false),
      child: AnimatedScale(
        scale: _pressed ? 0.985 : 1,
        duration: disableAnimations
            ? Duration.zero
            : Duration(milliseconds: _pressed ? 90 : 140),
        curve: Curves.easeOutCubic,
        child: widget.child,
      ),
    );
  }
}
```

Wrap the existing `GradientActionCard` semantics tree in `_PressedScale` without changing its route callback or gradient:

```dart
return _PressedScale(
  child: Semantics(
    button: true,
    label: title,
    child: InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(24),
      child: Ink(
        padding: const EdgeInsets.all(24),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(24),
          gradient: const LinearGradient(
            colors: [KoubooColors.ai, Color(0xFF167D83)],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
        ),
        child: Row(children: [
          Expanded(child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)),
              const SizedBox(height: 8),
              Text(subtitle),
              const SizedBox(height: 18),
              DecoratedBox(
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.18),
                  borderRadius: BorderRadius.circular(99),
                ),
                child: const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                  child: Text('开始制作', style: TextStyle(fontWeight: FontWeight.w700)),
                ),
              ),
            ],
          )),
          Icon(icon, size: 42),
        ]),
      ),
    ),
  ),
);
```

Replace `ModuleTile.build` with a `Container`-owned icon and text while retaining one Material ripple:

```dart
return _PressedScale(
  child: Semantics(
    button: true,
    label: label,
    child: Material(
      color: KoubooColors.surface,
      borderRadius: BorderRadius.circular(16),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(16),
        child: Container(
          constraints: const BoxConstraints(minHeight: 88),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            border: Border.all(color: KoubooColors.border),
            borderRadius: BorderRadius.circular(16),
          ),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(icon, color: KoubooColors.action),
              const SizedBox(height: 8),
              Expanded(
                child: Center(
                  child: Text(
                    label,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    textAlign: TextAlign.center,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  ),
);
```

- [ ] **Step 4: Run focused tests and verify GREEN**

```text
flutter test --no-pub test/prototype/prototype_home_test.dart test/prototype/prototype_motion_test.dart
```

Expected: all tests PASS; every tool label and icon are descendants of one `Container`, normal press uses 90/140 ms, and reduced motion uses zero duration.

- [ ] **Step 5: Commit card ownership and motion**

```text
git add mobile/test/prototype/prototype_home_test.dart mobile/test/prototype/prototype_motion_test.dart mobile/lib/features/prototype/widgets/prototype_components.dart
git commit -m "perf(mobile): streamline home card feedback"
```

## Task 3: Narrow extraction and script rebuilds

**Files:**
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_extract_page.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_script_page.dart`

- [ ] **Step 1: Write failing extraction timing and editor regression tests**

Add these tests to `prototype_module_pages_test.dart`:

```dart
testWidgets('extraction source uses one 160 millisecond fade switch',
    (tester) async {
  await tester.pumpWidget(const ProviderScope(child: KoubooApp()));
  await tester.tap(find.text('AI 智能成片'));
  await tester.pumpAndSettle();

  final switcher = tester.widget<AnimatedSwitcher>(
    find.byType(AnimatedSwitcher),
  );
  expect(switcher.duration, const Duration(milliseconds: 160));

  await tester.tap(find.text('本地视频'));
  await tester.pump(const Duration(milliseconds: 160));
  expect(find.text('选择演示视频'), findsOneWidget);
});

testWidgets('script character count follows the Riverpod draft',
    (tester) async {
  await openExtract(tester);
  final editor = find.byType(TextField);
  await tester.enterText(editor, '新的演示文案');
  await tester.pump();

  expect(find.text('6 字'), findsOneWidget);
  expect(find.text('内容合规，可以继续'), findsOneWidget);
});
```

- [ ] **Step 2: Run the tests and verify RED**

```text
flutter test --no-pub test/prototype/prototype_module_pages_test.dart
```

Expected: the timing test FAILS because the extraction switch currently uses 180 ms.

- [ ] **Step 3: Select only extraction fields and use an explicit fade**

Replace the full-state watch at the top of `PrototypeExtractPage.build` with:

```dart
final extraction = ref.watch(
  prototypeStoreProvider.select((state) => state.extraction),
);
final store = ref.read(prototypeStoreProvider.notifier);
final source = extraction.source;
```

Use `extraction.completed` and `extraction.sourceValue` throughout the page, then update the switcher:

```dart
AnimatedSwitcher(
  duration: MediaQuery.of(context).disableAnimations
      ? Duration.zero
      : const Duration(milliseconds: 160),
  transitionBuilder: (child, animation) => FadeTransition(
    opacity: animation,
    child: child,
  ),
  child: source == ExtractSource.douyin
      ? TextField(
          key: const ValueKey('douyin-input'),
          controller: _sourceController,
          onChanged: store.setSourceValue,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
            labelText: '抖音分享链接',
            hintText: '粘贴 https://v.douyin.com/…',
            prefixIcon: Icon(Icons.link),
          ),
        )
      : Card(
          key: const ValueKey('video-input'),
          child: ListTile(
            leading: const CircleAvatar(child: Icon(Icons.video_library_outlined)),
            title: Text(extraction.sourceValue.isEmpty ? '选择演示视频' : extraction.sourceValue),
            subtitle: const Text('原型会模拟本地视频转写，不会上传文件'),
            trailing: FilledButton.tonal(
              onPressed: () {
                _sourceController.text = 'summer-demo.mp4';
                store.setSourceValue(_sourceController.text);
              },
              child: const Text('选择'),
            ),
          ),
        ),
)
```

- [ ] **Step 4: Remove the script editor's duplicate local rebuild**

Replace the full-state watch with three primitive selectors:

```dart
final script = ref.watch(
  prototypeStoreProvider.select((state) => state.draft.script),
);
final compliance = ref.watch(
  prototypeStoreProvider.select((state) => state.compliance),
);
final rewritePreview = ref.watch(
  prototypeStoreProvider.select((state) => state.rewritePreview),
);
final store = ref.read(prototypeStoreProvider.notifier);
final canContinue = script.trim().isNotEmpty &&
    compliance == ComplianceStatus.passed;
```

Render the count from `script.length`, render the preview from `rewritePreview`, and render `_ComplianceCard(status: compliance)`. Replace the editor callback with:

```dart
onChanged: (value) {
  store.updateScript(value);
  if (value.trim().isNotEmpty) {
    store.runComplianceCheck();
  }
},
```

After `store.confirmRewrite()`, keep the controller synchronization and compliance call but remove `setState`:

```dart
store.confirmRewrite();
_controller.text = ref.read(prototypeStoreProvider).draft.script;
store.runComplianceCheck();
```

- [ ] **Step 5: Run focused tests and verify GREEN**

```text
flutter test --no-pub test/prototype/prototype_module_pages_test.dart
```

Expected: all workflow tests PASS; source switching is 160 ms, character count updates, original compliant text still continues, and rewrite remains optional.

- [ ] **Step 6: Commit the rebuild reduction**

```text
git add mobile/test/prototype/prototype_module_pages_test.dart mobile/lib/features/prototype/pages/prototype_extract_page.dart mobile/lib/features/prototype/pages/prototype_script_page.dart
git commit -m "perf(mobile): narrow script flow rebuilds"
```

## Task 4: Collapse waveform and generation progress animations

**Files:**
- Modify: `mobile/test/prototype/prototype_motion_test.dart`
- Modify: `mobile/lib/features/prototype/widgets/prototype_components.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`

- [ ] **Step 1: Write failing animation-count tests**

Add the generation imports to `prototype_motion_test.dart`:

```dart
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:kouboo/features/prototype/pages/prototype_generation_pages.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';
```

Add these tests inside `main`:

```dart
testWidgets('waveform uses one switcher and no animated bars', (tester) async {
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
  addTearDown(store.dispose);

  await tester.pumpWidget(
    ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: const MaterialApp(home: PrototypeGenerationPage()),
    ),
  );
  await tester.pump();

  expect(find.byType(TweenAnimationBuilder<double>), findsOneWidget);
});
```

- [ ] **Step 2: Run the tests and verify RED**

```text
flutter test --no-pub test/prototype/prototype_motion_test.dart
```

Expected: FAIL because the waveform contains 22 `AnimatedContainer` widgets and the progress ring contains no `TweenAnimationBuilder<double>`.

- [ ] **Step 3: Replace the animated waveform bars with one group switch**

Replace `MockWaveform.build` with:

```dart
@override
Widget build(BuildContext context) {
  final disableAnimations = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
  final heights = playing
      ? [12.0, 19, 26, 33, 40, 12, 19, 26, 33, 40, 12, 19, 26, 33, 40, 12, 19, 26, 33, 40, 12, 19]
      : [12.0, 16, 20, 12, 16, 20, 12, 16, 20, 12, 16, 20, 12, 16, 20, 12, 16, 20, 12, 16, 20, 12];
  return SizedBox(
    height: 48,
    child: AnimatedSwitcher(
      duration: disableAnimations
          ? Duration.zero
          : const Duration(milliseconds: 160),
      transitionBuilder: (child, animation) => FadeTransition(
        opacity: animation,
        child: child,
      ),
      child: Row(
        key: ValueKey(playing),
        mainAxisAlignment: MainAxisAlignment.spaceEvenly,
        children: [
          for (final height in heights)
            Container(
              width: 3,
              height: height,
              decoration: BoxDecoration(
                color: KoubooColors.action,
                borderRadius: BorderRadius.circular(4),
              ),
            ),
        ],
      ),
    ),
  );
}
```

- [ ] **Step 4: Animate only the circular progress value**

Replace the `CircularProgressIndicator` in `PrototypeGenerationPage` with:

```dart
TweenAnimationBuilder<double>(
  tween: Tween<double>(end: generation.progress / 100),
  duration: MediaQuery.of(context).disableAnimations
      ? Duration.zero
      : const Duration(milliseconds: 160),
  builder: (context, value, child) => CircularProgressIndicator(
    value: value,
    strokeWidth: 10,
  ),
),
```

Keep the percentage text and the five static stage icons unchanged.

- [ ] **Step 5: Run focused tests and verify GREEN**

```text
flutter test --no-pub test/prototype/prototype_motion_test.dart test/prototype/prototype_generation_test.dart
```

Expected: all tests PASS; waveform has one switcher and 22 static bars, generation has one tween, and cancel/retry behavior remains unchanged.

- [ ] **Step 6: Commit the animation reduction**

```text
git add mobile/test/prototype/prototype_motion_test.dart mobile/lib/features/prototype/widgets/prototype_components.dart mobile/lib/features/prototype/pages/prototype_generation_pages.dart
git commit -m "perf(mobile): collapse flow animations"
```

## Task 5: Isolate high-frequency production sliders

**Files:**
- Modify: `mobile/test/prototype/prototype_generation_test.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_production_page.dart`

- [ ] **Step 1: Write failing keyed slider tests**

Add this test to `prototype_generation_test.dart`:

```dart
testWidgets('speed and volume controls still update only their draft fields',
    (tester) async {
  final store = PrototypeStore(initialState: demoPrototypeState());
  addTearDown(store.dispose);
  await openProduction(tester, store);

  final list = find.byKey(const Key('production-settings-list'));
  final speed = find.byKey(const Key('production-speed-slider'));
  final volume = find.byKey(const Key('production-volume-slider'));
  await tester.dragUntilVisible(speed, list, const Offset(0, -120));
  await tester.dragUntilVisible(volume, list, const Offset(0, -120));

  tester.widget<Slider>(speed).onChanged!(1.2);
  await tester.pump();
  expect(store.state.draft.speed, 1.2);

  tester.widget<Slider>(volume).onChanged!(0.4);
  await tester.pump();
  expect(store.state.draft.volume, 0.4);
});
```

- [ ] **Step 2: Run the test and verify RED**

```text
flutter test --no-pub test/prototype/prototype_generation_test.dart --plain-name "speed and volume controls still update only their draft fields"
```

Expected: FAIL because the two sliders do not yet have stable keys or isolated consumer widgets.

- [ ] **Step 3: Exclude speed and volume from the long page subscription**

Replace the full-state watch in `PrototypeProductionPage.build` with a named record selector:

```dart
final view = ref.watch(prototypeStoreProvider.select((state) => (
  title: state.draft.title,
  scriptLength: state.draft.script.length,
  assets: state.assets,
  avatarId: state.draft.avatarId,
  voiceId: state.draft.voiceId,
  sceneCount: state.draft.scenes.length,
  subtitleTemplate: state.draft.subtitle.template,
  titleTemplate: state.production.titleTemplate,
  titleEnabled: state.production.titleEnabled,
  subtitleEnabled: state.production.subtitleEnabled,
  businessCardEnabled: state.production.businessCardEnabled,
  music: state.production.music,
  videoSpeed: state.production.videoSpeed,
)));
final store = ref.read(prototypeStoreProvider.notifier);
final avatars = view.assets
    .where((asset) => asset.kind == PrototypeAssetKind.avatar)
    .toList();
final voices = view.assets
    .where((asset) => asset.kind == PrototypeAssetKind.voice)
    .toList();
```

Replace the corresponding `state` reads with `view` fields. Do not include `draft.speed` or `draft.volume` in this record.

- [ ] **Step 4: Add two primitive selector consumers**

Replace the two inline `_SliderRow` calls with:

```dart
const _SpeedSliderRow(),
const _VolumeSliderRow(),
```

Add these private widgets above `_SliderRow`:

```dart
class _SpeedSliderRow extends ConsumerWidget {
  const _SpeedSliderRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final speed = ref.watch(
      prototypeStoreProvider.select((state) => state.draft.speed),
    );
    return _SliderRow(
      sliderKey: const Key('production-speed-slider'),
      label: '语速',
      value: speed,
      text: '${speed.toStringAsFixed(2)}x',
      onChanged: ref.read(prototypeStoreProvider.notifier).setSpeed,
      min: .8,
      max: 1.4,
    );
  }
}

class _VolumeSliderRow extends ConsumerWidget {
  const _VolumeSliderRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final volume = ref.watch(
      prototypeStoreProvider.select((state) => state.draft.volume),
    );
    return _SliderRow(
      sliderKey: const Key('production-volume-slider'),
      label: '人声音量',
      value: volume,
      text: '${(volume * 10).round()}',
      onChanged: ref.read(prototypeStoreProvider.notifier).setVolume,
      min: 0,
      max: 1,
    );
  }
}
```

Add the required key to `_SliderRow`:

```dart
const _SliderRow({
  required this.sliderKey,
  required this.label,
  required this.value,
  required this.text,
  required this.onChanged,
  required this.min,
  required this.max,
});

final Key sliderKey;
```

Pass it to `Slider`:

```dart
Slider(
  key: sliderKey,
  value: value.clamp(min, max),
  min: min,
  max: max,
  onChanged: onChanged,
)
```

- [ ] **Step 5: Run production and workflow regressions**

```text
flutter test --no-pub test/prototype/prototype_generation_test.dart test/prototype/prototype_module_pages_test.dart
```

Expected: all tests PASS; speed and volume write the expected primitive fields, generation validation still works, and avatar, voice, PIP, title, subtitle, and offline demo interactions remain intact.

- [ ] **Step 6: Commit the selector isolation**

```text
git add mobile/test/prototype/prototype_generation_test.dart mobile/lib/features/prototype/pages/prototype_production_page.dart
git commit -m "perf(mobile): isolate production sliders"
```

## Task 6: Format, verify, and build uniquely named Debug and Release APKs

**Files:**
- Verify: `mobile/lib/`
- Verify: `mobile/test/`
- Generate: `mobile/build/app/outputs/flutter-apk/app-debug.apk`
- Generate: `mobile/build/app/outputs/flutter-apk/app-release.apk`
- Generate: `mobile/build/app/outputs/flutter-apk/kouboo-<commit>-debug.apk`
- Generate: `mobile/build/app/outputs/flutter-apk/kouboo-<commit>-release.apk`

- [ ] **Step 1: Format touched Dart files and prove formatting is stable**

Run from `mobile`:

```text
dart format lib test
dart format --output=none --set-exit-if-changed lib test
```

Expected: the second command exits 0 and reports no further formatting changes.

- [ ] **Step 2: Run all Flutter tests**

```text
flutter test --no-pub
```

Expected: all tests PASS with no overflow, pending timer, or uncaught framework exception.

- [ ] **Step 3: Run static analysis**

```text
flutter analyze --no-fatal-infos --no-pub
```

Expected: exit code 0 with no errors or warnings; existing informational lint output is allowed.

- [ ] **Step 4: Confirm the implementation worktree is ready for an artifact commit**

Run from the worktree root:

```text
git diff --check
git status --short
git diff --stat
```

Expected: no whitespace errors; only intended implementation/test files are modified. Commit any formatting-only changes with the source task they belong to; do not create an unrelated cleanup commit.

- [ ] **Step 5: Build both APK modes**

Run from `mobile`:

```text
flutter build apk --debug
flutter build apk --release
```

Expected: both commands exit 0 and create `app-debug.apk` and `app-release.apk` under `build/app/outputs/flutter-apk`.

- [ ] **Step 6: Copy artifacts to commit-specific filenames**

Run from `mobile` after all source commits are complete:

```powershell
$candidate = (git rev-parse --short=7 HEAD).Trim()
$apkDir = (Resolve-Path 'build/app/outputs/flutter-apk').Path
Copy-Item -LiteralPath (Join-Path $apkDir 'app-debug.apk') -Destination (Join-Path $apkDir "kouboo-$candidate-debug.apk")
Copy-Item -LiteralPath (Join-Path $apkDir 'app-release.apk') -Destination (Join-Path $apkDir "kouboo-$candidate-release.apk")
```

Expected: two uniquely named copies exist beside the standard Flutter outputs, preventing confusion with an older installation package.

- [ ] **Step 7: Record artifact identity**

```powershell
$candidate = (git rev-parse --short=7 HEAD).Trim()
$apkDir = (Resolve-Path 'build/app/outputs/flutter-apk').Path
$apks = @(
  (Join-Path $apkDir "kouboo-$candidate-debug.apk"),
  (Join-Path $apkDir "kouboo-$candidate-release.apk")
)
Get-Item -LiteralPath $apks | Select-Object FullName,Length,LastWriteTime
Get-FileHash -Algorithm SHA256 -LiteralPath $apks
$aapt = 'C:/Users/syj/AppData/Local/Android/Sdk/build-tools/36.0.0/aapt.exe'
foreach ($apk in $apks) {
  & $aapt dump badging $apk | Select-Object -First 3
  & $aapt dump xmltree $apk AndroidManifest.xml | Select-String 'application-debuggable'
}
```

Expected: both files report package `com.example.kouboo`, version `0.1.0` / code `1`; only the Debug APK reports `application-debuggable`; each file has a distinct full path, timestamp, size, and SHA-256.

- [ ] **Step 8: Record candidate commits and final repository state**

Run from the worktree root:

```text
git status --short
git log -8 --oneline --decorate
git diff bootstrap...HEAD --stat
```

Expected: generated APKs remain ignored, the worktree is clean, and all candidate commits remain on `ai/mobile-creation-flow/kimi`. Report the commits, test/analyze/build evidence, and artifact metadata in Chinese; do not merge into `bootstrap` without explicit user approval.
