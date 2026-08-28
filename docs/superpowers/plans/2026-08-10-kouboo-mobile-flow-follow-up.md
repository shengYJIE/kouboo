# Kouboo Mobile Flow Follow-up Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the narrow-screen home card overflow, make AI rewriting optional, simplify production settings, and add clickable offline avatar-capture and voice-recording demos.

**Architecture:** Keep the existing Flutter `Navigator`, Riverpod store, fixtures, and page structure. Make surgical changes in the existing home, script, and production pages; reuse `PrototypeAsset` for the two demo selections and a private production-page bottom sheet for both capture demos. No device permissions, plugins, backend calls, files, or new routes are introduced.

**Tech Stack:** Flutter 3.44, Dart 3.12, Material widgets, Riverpod 2, `flutter_test`.

---

## File map

- `mobile/lib/features/prototype/pages/prototype_home_page.dart`: give the four-column tool grid a safe fixed main-axis extent.
- `mobile/lib/features/prototype/widgets/prototype_components.dart`: keep each tool label bounded inside its card.
- `mobile/lib/features/prototype/pages/prototype_script_page.dart`: run local compliance independently of optional AI rewriting.
- `mobile/lib/features/prototype/prototype_state.dart`: remove model and auto-highlight state that no longer has a UI consumer.
- `mobile/lib/features/prototype/prototype_fixtures.dart`: add the two fixed offline demo assets.
- `mobile/lib/features/prototype/pages/prototype_production_page.dart`: remove obsolete settings and add the two reusable demo bottom-sheet entry points.
- `mobile/test/prototype/prototype_home_test.dart`: reproduce the real-device narrow-screen overflow and verify card ownership.
- `mobile/test/prototype/prototype_module_pages_test.dart`: verify direct continuation, removed settings, and demo capture interactions.

### Task 1: Keep home tool labels inside their cards

**Files:**
- Modify: `mobile/test/prototype/prototype_home_test.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_home_page.dart`
- Modify: `mobile/lib/features/prototype/widgets/prototype_components.dart`

- [ ] **Step 1: Write the failing narrow-screen widget test**

Add the component import and this test to `prototype_home_test.dart`:

```dart
import 'package:kouboo/features/prototype/widgets/prototype_components.dart';

testWidgets('homepage tool labels stay inside cards on a narrow screen',
    (tester) async {
  tester.view.physicalSize = const Size(390, 844);
  tester.view.devicePixelRatio = 1;
  addTearDown(() {
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
  });

  await tester.pumpWidget(const ProviderScope(child: KoubooApp()));
  await tester.pump();

  expect(tester.takeException(), isNull);
  final tiles = find.byType(ModuleTile);
  expect(tiles, findsNWidgets(4));
  for (final label in ['定制声音', '定制数字人', '文案提取', '智能字幕']) {
    expect(find.descendant(of: tiles, matching: find.text(label)), findsOneWidget);
  }
});
```

- [ ] **Step 2: Run the test and verify RED**

Run from `mobile`:

```text
flutter test --no-pub test/prototype/prototype_home_test.dart
```

Expected: FAIL because the current `childAspectRatio: .78` layout reports a bottom `RenderFlex` overflow at 390×844.

- [ ] **Step 3: Give the grid and labels stable bounds**

Replace `childAspectRatio: .78` in `prototype_home_page.dart` with:

```dart
mainAxisExtent: 120,
```

Update the `ModuleTile` label in `prototype_components.dart` to:

```dart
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
```

Keep the existing icon and eight-pixel gap in the same `Ink` child so the label cannot render outside the card.

- [ ] **Step 4: Run the focused test and verify GREEN**

```text
flutter test --no-pub test/prototype/prototype_home_test.dart
```

Expected: all homepage tests PASS and no overflow exception is captured.

- [ ] **Step 5: Commit the home fix**

```text
git add mobile/test/prototype/prototype_home_test.dart mobile/lib/features/prototype/pages/prototype_home_page.dart mobile/lib/features/prototype/widgets/prototype_components.dart
git commit -m "fix(mobile): keep home tools inside cards"
```

### Task 2: Make AI rewriting optional

**Files:**
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_script_page.dart`

- [ ] **Step 1: Write the failing direct-continuation test**

Add this test to `prototype_module_pages_test.dart`:

```dart
testWidgets('original compliant script continues without AI rewrite',
    (tester) async {
  await openExtract(tester);
  await tester.pumpAndSettle();

  expect(find.text('内容合规，可以继续'), findsOneWidget);
  expect(find.textContaining('AI 更口语版'), findsNothing);

  final next = tester.widget<FilledButton>(
    find.widgetWithText(FilledButton, '下一步'),
  );
  expect(next.onPressed, isNotNull);

  await tester.tap(find.widgetWithText(FilledButton, '下一步'));
  await tester.pumpAndSettle();
  expect(find.text('成片配置'), findsWidgets);
});
```

- [ ] **Step 2: Run the test and verify RED**

```text
flutter test --no-pub test/prototype/prototype_module_pages_test.dart --plain-name "original compliant script continues without AI rewrite"
```

Expected: FAIL because compliance remains `unchecked` until the current implementation confirms an AI rewrite.

- [ ] **Step 3: Run compliance on entry and after edits**

After creating `_controller` in `initState`, add:

```dart
WidgetsBinding.instance.addPostFrameCallback((_) {
  if (!mounted || _controller.text.trim().isEmpty) return;
  ref.read(prototypeStoreProvider.notifier).runComplianceCheck();
});
```

Replace the editor `onChanged` callback with:

```dart
onChanged: (value) {
  store.updateScript(value);
  if (value.trim().isNotEmpty) {
    store.runComplianceCheck();
  }
  setState(() {});
},
```

Tighten the continuation condition to:

```dart
final canContinue = state.draft.script.trim().isNotEmpty &&
    state.compliance == ComplianceStatus.passed;
```

Change the unchecked subtitle to describe the new behavior:

```dart
'输入文案后自动检测'
```

- [ ] **Step 4: Run the focused tests and verify GREEN**

```text
flutter test --no-pub test/prototype/prototype_module_pages_test.dart
```

Expected: direct continuation and existing rewrite-preview behavior both PASS.

- [ ] **Step 5: Commit the script-flow change**

```text
git add mobile/test/prototype/prototype_module_pages_test.dart mobile/lib/features/prototype/pages/prototype_script_page.dart
git commit -m "fix(mobile): make script rewrite optional"
```

### Task 3: Remove obsolete production settings

**Files:**
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_production_page.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`

- [ ] **Step 1: Write the failing absence assertions**

In the production-page widget test, navigate directly from the compliant original text, then add:

```dart
expect(find.text('选择模型'), findsNothing);
expect(find.text('高清模型V1'), findsNothing);
expect(find.text('高清模型V2'), findsNothing);
expect(find.text('自动剪重点'), findsNothing);
expect(find.text('智能匹配配音'), findsNothing);
```

- [ ] **Step 2: Run the test and verify RED**

```text
flutter test --no-pub test/prototype/prototype_module_pages_test.dart --plain-name "production page keeps avatar, voice and PIP editor together"
```

Expected: FAIL because all three obsolete production sections are still rendered.

- [ ] **Step 3: Remove obsolete UI and state**

Delete these widgets from `prototype_production_page.dart`:

```dart
_Section(
  title: '选择模型',
  child: _ChoiceRow(
    values: const ['高清模型V1', '高清模型V2'],
    selected: state.production.model,
    onSelect: store.setModel,
  ),
)
```

```dart
_SwitchRow(
  label: '自动剪重点',
  subtitle: '根据文案自动匹配画面节奏',
  value: state.production.autoHighlights,
  onChanged: store.setAutoHighlights,
)
```

```dart
_SwitchRow(
  label: '智能匹配配音',
  subtitle: '根据视频内容自动匹配音效',
  value: true,
  onChanged: (_) {},
)
```

Remove `model` and `autoHighlights` from the `ProductionSettings` constructor, fields, `copyWith` parameters, and returned object in `prototype_state.dart`. Change the default production state to:

```dart
this.production = const ProductionSettings(
  titleTemplate: '简约高亮',
  titleEnabled: true,
  titleDuration: '默认',
  subtitleEnabled: true,
  businessCardEnabled: true,
  music: '无音乐',
  videoSpeed: 1,
),
```

Delete `PrototypeStore.setModel` and `PrototypeStore.setAutoHighlights`.

- [ ] **Step 4: Prove no obsolete reference remains and verify GREEN**

```text
rg -n "production\.model|autoHighlights|setModel|setAutoHighlights|智能匹配配音|高清模型V" mobile/lib
flutter test --no-pub test/prototype/prototype_module_pages_test.dart
```

Expected: `rg` returns no matches; the module-page tests PASS.

- [ ] **Step 5: Commit the production simplification**

```text
git add mobile/test/prototype/prototype_module_pages_test.dart mobile/lib/features/prototype/pages/prototype_production_page.dart mobile/lib/features/prototype/prototype_state.dart
git commit -m "refactor(mobile): simplify production settings"
```

### Task 4: Add offline avatar and voice capture demos

**Files:**
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`
- Modify: `mobile/lib/features/prototype/prototype_fixtures.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_production_page.dart`

- [ ] **Step 1: Write failing interaction tests**

Add a helper that enters production without rewriting:

```dart
Future<void> openProduction(WidgetTester tester) async {
  await openExtract(tester);
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(FilledButton, '下一步'));
  await tester.pumpAndSettle();
}
```

Add the avatar demo test:

```dart
testWidgets('offline camera demo selects a local avatar', (tester) async {
  await openProduction(tester);
  await tester.ensureVisible(find.text('现场拍摄数字人（演示）'));
  await tester.tap(find.text('现场拍摄数字人（演示）'));
  await tester.pumpAndSettle();
  expect(find.text('摄像头画面仅为离线演示'), findsOneWidget);
  await tester.tap(find.text('使用演示数字人'));
  await tester.pumpAndSettle();

  final context = tester.element(find.text('成片配置').first);
  final container = ProviderScope.containerOf(context);
  expect(container.read(prototypeStoreProvider).draft.avatarId, 'avatar-local');
});
```

Add the voice demo test:

```dart
testWidgets('offline recording demo selects a local voice', (tester) async {
  await openProduction(tester);
  await tester.ensureVisible(find.text('现场录音生成声音（演示）'));
  await tester.tap(find.text('现场录音生成声音（演示）'));
  await tester.pumpAndSettle();
  expect(find.text('录音波形仅为离线演示'), findsOneWidget);
  await tester.tap(find.text('使用演示声音'));
  await tester.pumpAndSettle();

  final context = tester.element(find.text('成片配置').first);
  final container = ProviderScope.containerOf(context);
  expect(container.read(prototypeStoreProvider).draft.voiceId, 'voice-local');
});
```

Import `prototype_fixtures.dart` in the test so `prototypeStoreProvider` is available.

- [ ] **Step 2: Run the tests and verify RED**

```text
flutter test --no-pub test/prototype/prototype_module_pages_test.dart
```

Expected: FAIL because neither demo entry point nor local asset exists.

- [ ] **Step 3: Add fixed local demo assets**

Add these entries to `demoAssets()` in `prototype_fixtures.dart`:

```dart
PrototypeAsset(
  id: 'avatar-local',
  name: '现场拍摄数字人',
  kind: PrototypeAssetKind.avatar,
  description: '本地离线演示素材',
),
PrototypeAsset(
  id: 'voice-local',
  name: '现场录音声音',
  kind: PrototypeAssetKind.voice,
  description: '本地离线演示素材',
),
```

- [ ] **Step 4: Add the two entry buttons and shared demo sheet**

Wrap each existing `_AssetRow` in a `Column` and add these buttons:

```dart
OutlinedButton.icon(
  onPressed: () => _showCaptureDemo(
    context: context,
    title: '现场拍摄数字人',
    description: '摄像头画面仅为离线演示',
    confirmLabel: '使用演示数字人',
    icon: Icons.photo_camera_outlined,
    preview: const Icon(Icons.person, size: 72),
    onConfirm: () => store.selectAvatar('avatar-local'),
  ),
  icon: const Icon(Icons.photo_camera_outlined),
  label: const Text('现场拍摄数字人（演示）'),
)
```

```dart
OutlinedButton.icon(
  onPressed: () => _showCaptureDemo(
    context: context,
    title: '现场录音生成声音',
    description: '录音波形仅为离线演示',
    confirmLabel: '使用演示声音',
    icon: Icons.mic_none,
    preview: const MockWaveform(playing: true),
    onConfirm: () => store.selectVoice('voice-local'),
  ),
  icon: const Icon(Icons.mic_none),
  label: const Text('现场录音生成声音（演示）'),
)
```

Add this private helper to `PrototypeProductionPage`:

```dart
void _showCaptureDemo({
  required BuildContext context,
  required String title,
  required String description,
  required String confirmLabel,
  required IconData icon,
  required Widget preview,
  required VoidCallback onConfirm,
}) {
  showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    builder: (sheetContext) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(children: [
              Icon(icon, color: const Color(0xFF62F4E7)),
              const SizedBox(width: 10),
              Expanded(
                child: Text(title,
                    style: Theme.of(context).textTheme.titleLarge),
              ),
            ]),
            const SizedBox(height: 16),
            Container(
              height: 120,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: const Color(0xFF22242F),
                borderRadius: BorderRadius.circular(18),
              ),
              child: preview,
            ),
            const SizedBox(height: 12),
            Text(description),
            const Text('不会调用设备，也不会保存任何媒体文件。'),
            const SizedBox(height: 16),
            Row(children: [
              Expanded(
                child: OutlinedButton(
                  onPressed: () => Navigator.pop(sheetContext),
                  child: const Text('取消'),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: FilledButton(
                  onPressed: () {
                    onConfirm();
                    Navigator.pop(sheetContext);
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(content: Text('$title已选择')),
                    );
                  },
                  child: Text(confirmLabel),
                ),
              ),
            ]),
          ],
        ),
      ),
    ),
  );
}
```

- [ ] **Step 5: Run the focused tests and verify GREEN**

```text
flutter test --no-pub test/prototype/prototype_module_pages_test.dart
```

Expected: all module-page tests PASS; confirmation writes `avatar-local` or `voice-local` into the draft.

- [ ] **Step 6: Commit the offline demos**

```text
git add mobile/test/prototype/prototype_module_pages_test.dart mobile/lib/features/prototype/prototype_fixtures.dart mobile/lib/features/prototype/pages/prototype_production_page.dart
git commit -m "feat(mobile): add offline capture demos"
```

### Task 5: Format, verify, and build the APK

**Files:**
- Verify only: `mobile/`
- Build output: `mobile/build/app/outputs/flutter-apk/app-debug.apk`

- [ ] **Step 1: Format and verify formatting**

```text
dart format lib test
dart format --output=none --set-exit-if-changed lib test
```

Expected: the first command formats touched Dart files; the second exits 0 with no changes required.

- [ ] **Step 2: Run the complete test suite**

```text
flutter test --no-pub
```

Expected: all tests PASS with no layout overflow exception.

- [ ] **Step 3: Run static analysis**

```text
flutter analyze --no-fatal-infos --no-pub
```

Expected: exit code 0 with no errors or warnings.

- [ ] **Step 4: Build the debug APK**

```text
flutter build apk --debug
```

Expected: `build/app/outputs/flutter-apk/app-debug.apk` is produced successfully.

- [ ] **Step 5: Record artifact identity and source status**

```text
Get-Item build/app/outputs/flutter-apk/app-debug.apk | Format-List FullName,Length,LastWriteTime
Get-FileHash build/app/outputs/flutter-apk/app-debug.apk -Algorithm SHA256
& 'C:/Users/syj/AppData/Local/Android/Sdk/build-tools/36.0.0/aapt.exe' dump badging build/app/outputs/flutter-apk/app-debug.apk | Select-Object -First 3
git status --short
git log -6 --oneline --decorate
```

Expected: APK metadata is printed, the worktree contains no uncommitted source changes, and the new commits remain only on `ai/mobile-creation-flow/kimi` until the user approves integration.
