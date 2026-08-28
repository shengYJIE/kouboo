# Mobile Creation Flow Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a clickable offline Flutter prototype whose integrated homepage hero leads through script extraction, script editing/compliance, unified production configuration, segment-based material editing, and simulated generation.

**Architecture:** Restore the verified prototype foundation from commit `bee3566`, then replace the old independent-module workbench with a `Navigator`-driven three-stage flow. Keep fake data and selections in the existing Riverpod `PrototypeStore`; pages render local state and never call service or API classes.

**Tech Stack:** Flutter Material 3, Dart, Riverpod `StateNotifier`, Flutter widget/unit tests, existing Android configuration.

---

## File map

- `mobile/lib/app.dart`: starts the offline prototype shell.
- `mobile/lib/core/theme/kouboo_theme.dart`: shared colors, typography, and theme.
- `mobile/lib/features/prototype/prototype_state.dart`: extraction, compliance, configuration, scene, and generation state.
- `mobile/lib/features/prototype/prototype_fixtures.dart`: local scripts, assets, templates, and initial state.
- `mobile/lib/features/prototype/prototype_shell.dart`: four-tab shell.
- `mobile/lib/features/prototype/widgets/prototype_components.dart`: reusable dark cards, buttons, chips, headers, and sheets.
- `mobile/lib/features/prototype/pages/prototype_home_page.dart`: integrated homepage hero.
- `mobile/lib/features/prototype/pages/prototype_extract_page.dart`: stage 1 source selection and extraction.
- `mobile/lib/features/prototype/pages/prototype_script_page.dart`: stage 2 editing, rewrite, and compliance.
- `mobile/lib/features/prototype/pages/prototype_production_page.dart`: stage 3 unified production controls.
- `mobile/lib/features/prototype/pages/prototype_scene_page.dart`: segment material and PIP editing.
- `mobile/lib/features/prototype/pages/prototype_text_style_page.dart`: shared title/subtitle custom editor.
- `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`: simulated generation and result.
- `mobile/test/prototype/prototype_state_test.dart`: store transitions.
- `mobile/test/prototype/prototype_creation_flow_test.dart`: end-to-end widget flow.
- `mobile/test/prototype/prototype_home_test.dart`: homepage layout and entry.

### Task 1: Restore the verified prototype foundation

**Files:**
- Restore: `mobile/lib/app.dart`
- Create: `mobile/lib/core/theme/kouboo_theme.dart`
- Create: `mobile/lib/features/prototype/**`
- Create: `mobile/test/prototype/**`
- Restore: `mobile/android/gradle.properties`

- [ ] **Step 1: Restore only prior verified prototype files**

```powershell
git restore --source=bee3566 -- mobile/lib/app.dart mobile/lib/core/theme/kouboo_theme.dart mobile/lib/features/prototype mobile/test/prototype mobile/android/gradle.properties
```

Expected: `git status --short` lists only those mobile paths.

- [ ] **Step 2: Run the restored tests**

From `mobile` run `flutter test test/prototype`.

Expected: all restored prototype tests pass.

- [ ] **Step 3: Commit the baseline**

```powershell
git add mobile/lib mobile/test/prototype mobile/android/gradle.properties
git commit -m "feat(mobile): restore offline prototype foundation"
```

### Task 2: Add state for the three-stage flow

**Files:**
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/prototype_fixtures.dart`
- Modify: `mobile/test/prototype/prototype_state_test.dart`

- [ ] **Step 1: Add failing store tests**

```dart
test('extracts a local script from either supported source', () {
  final store = PrototypeStore(initialState: prototypeInitialState);
  store.setExtractSource(ExtractSource.douyin);
  store.setSourceValue('https://v.douyin.com/demo');
  store.completeExtraction();
  expect(store.state.extraction.completed, isTrue);
  expect(store.state.draft.script, contains('夏日新品'));

  store.setExtractSource(ExtractSource.video);
  store.setSourceValue('summer-demo.mp4');
  store.completeExtraction();
  expect(store.state.extraction.source, ExtractSource.video);
});

test('rewrite replacement produces a passing compliance result', () {
  final store = PrototypeStore(initialState: prototypeInitialState);
  store.previewRewrite('更口语');
  store.confirmRewrite();
  store.runComplianceCheck();
  expect(store.state.compliance, ComplianceStatus.passed);
  expect(store.state.draft.script, startsWith('AI 更口语版'));
});

test('templates and scene PIP position are retained', () {
  final store = PrototypeStore(initialState: prototypeInitialState);
  store.selectTitleTemplate('醒目黑金');
  store.selectSubtitleTemplate('3D翻转特效');
  store.setSceneMode('scene-1', PrototypeSceneMode.pip);
  store.setScenePosition('scene-1', PipPosition.topRight);
  expect(store.state.production.titleTemplate, '醒目黑金');
  expect(store.state.draft.subtitle.template, '3D翻转特效');
  expect(store.state.draft.scenes.first.pipPosition, PipPosition.topRight);
});
```

- [ ] **Step 2: Run and verify failure**

Run `flutter test test/prototype/prototype_state_test.dart` from `mobile`.

Expected: compile failures for new APIs.

- [ ] **Step 3: Implement minimal immutable state**

Add the types and complete `copyWith` methods:

```dart
enum ExtractSource { douyin, video }
enum ComplianceStatus { unchecked, checking, passed, needsChanges }
enum PipPosition { topLeft, topRight, bottomLeft, bottomRight }

class ExtractionState {
  const ExtractionState({required this.source, required this.sourceValue, required this.completed});
  final ExtractSource source;
  final String sourceValue;
  final bool completed;
}

class ProductionSettings {
  const ProductionSettings({
    required this.model,
    required this.titleTemplate,
    required this.titleEnabled,
    required this.titleDuration,
    required this.subtitleEnabled,
    required this.businessCardEnabled,
    required this.music,
    required this.videoSpeed,
    required this.autoHighlights,
  });
  final String model;
  final String titleTemplate;
  final bool titleEnabled;
  final String titleDuration;
  final bool subtitleEnabled;
  final bool businessCardEnabled;
  final String music;
  final double videoSpeed;
  final bool autoHighlights;
}
```

Extend `PrototypeScene` with `String scriptSegment` and `PipPosition pipPosition`. Extend `PrototypeState` with `ExtractionState extraction`, `ComplianceStatus compliance`, and `ProductionSettings production`. Add direct local-update methods `setExtractSource`, `setSourceValue`, `completeExtraction`, `runComplianceCheck`, `selectTitleTemplate`, `selectSubtitleTemplate`, `setSceneMode`, and `setScenePosition`.

Use one `const prototypeExtractedScript` fixture. Initialize three scenes whose `scriptSegment` values partition it.

- [ ] **Step 4: Run tests and commit**

Run `flutter test test/prototype/prototype_state_test.dart`; expect PASS.

```powershell
git add mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/prototype_fixtures.dart mobile/test/prototype/prototype_state_test.dart
git commit -m "feat(mobile): model guided creation state"
```

### Task 3: Rebuild the homepage hero and extraction stage

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_home_page.dart`
- Create: `mobile/lib/features/prototype/pages/prototype_extract_page.dart`
- Modify: `mobile/lib/features/prototype/widgets/prototype_components.dart`
- Modify: `mobile/test/prototype/prototype_home_test.dart`
- Create: `mobile/test/prototype/prototype_creation_flow_test.dart`

- [ ] **Step 1: Write failing widget tests**

```dart
testWidgets('homepage hero is one integrated card', (tester) async {
  await tester.pumpWidget(const ProviderScope(child: KoubooApp()));
  final hero = find.byKey(const Key('ai-production-hero'));
  expect(hero, findsOneWidget);
  expect(find.descendant(of: hero, matching: find.text('AI 智能成片')), findsOneWidget);
  expect(find.descendant(of: hero, matching: find.text('开始制作')), findsOneWidget);
  await tester.tap(find.text('开始制作'));
  await tester.pumpAndSettle();
  expect(find.text('提取文案'), findsWidgets);
});

testWidgets('douyin and video sources reveal extracted content', (tester) async {
  await tester.pumpWidget(const ProviderScope(child: KoubooApp()));
  await tester.tap(find.text('开始制作'));
  await tester.pumpAndSettle();
  await tester.enterText(find.byType(TextField), 'https://v.douyin.com/demo');
  await tester.tap(find.widgetWithText(FilledButton, '提取文案'));
  await tester.pumpAndSettle();
  expect(find.text('提取完成'), findsOneWidget);
  await tester.tap(find.text('本地视频'));
  await tester.tap(find.text('选择演示视频'));
  await tester.pumpAndSettle();
  expect(find.text('summer-demo.mp4'), findsOneWidget);
});
```

- [ ] **Step 2: Run and verify failure**

Run `flutter test test/prototype/prototype_home_test.dart test/prototype/prototype_creation_flow_test.dart`.

Expected: missing hero key, CTA, or page.

- [ ] **Step 3: Implement the integrated hero and extraction page**

Use one keyed `InkWell`/`Container` with a purple-to-teal gradient and `LayoutBuilder`. Keep title, description, decoration, and `开始制作` inside the same rounded card. Navigate directly to `PrototypeExtractPage`.

Build the extraction page with a two-option source control, link field, local video placeholder, extracted-script preview, empty-source validation, and a bottom safe-area button that changes from `提取文案` to `下一步`. Use `AnimatedSwitcher`; do not add packages or networking.

- [ ] **Step 4: Run tests and commit**

Run the two focused test files; expect PASS with no overflow exceptions.

```powershell
git add mobile/lib/features/prototype/pages/prototype_home_page.dart mobile/lib/features/prototype/pages/prototype_extract_page.dart mobile/lib/features/prototype/widgets/prototype_components.dart mobile/test/prototype/prototype_home_test.dart mobile/test/prototype/prototype_creation_flow_test.dart
git commit -m "feat(mobile): guide creators through script extraction"
```

### Task 4: Rebuild script editing, rewrite, and compliance

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_script_page.dart`
- Modify: `mobile/test/prototype/prototype_creation_flow_test.dart`

- [ ] **Step 1: Add a failing stage-two flow test**

```dart
testWidgets('script stage rewrites, checks compliance, and advances', (tester) async {
  await pumpAtExtractedScript(tester);
  await tester.tap(find.widgetWithText(FilledButton, '下一步'));
  await tester.pumpAndSettle();
  expect(find.text('编辑与优化'), findsOneWidget);
  expect(find.byType(TextField), findsOneWidget);
  await tester.tap(find.text('更口语'));
  await tester.tap(find.text('生成改写预览'));
  await tester.pump();
  expect(find.textContaining('AI 更口语版'), findsOneWidget);
  await tester.tap(find.text('确认替换'));
  await tester.pump();
  expect(find.text('内容合规，可以继续'), findsOneWidget);
  await tester.tap(find.widgetWithText(FilledButton, '下一步'));
  await tester.pumpAndSettle();
  expect(find.text('成片配置'), findsOneWidget);
});
```

- [ ] **Step 2: Run and verify failure**

Run `flutter test test/prototype/prototype_creation_flow_test.dart`.

- [ ] **Step 3: Implement one continuous editor**

Keep one multiline `TextField`, character count, three rewrite chips, preview/original switch, and explicit `确认替换`/`保留原文` actions. After edits or replacement run local compliance and render exactly one status:

```dart
const Text('正在检查内容合规性…');
const Text('内容合规，可以继续');
const Text('包含需要修改的表达，请调整后重试');
```

Enable `下一步` only when compliance is `passed`.

- [ ] **Step 4: Run tests and commit**

Run the flow test; expect PASS.

```powershell
git add mobile/lib/features/prototype/pages/prototype_script_page.dart mobile/test/prototype/prototype_creation_flow_test.dart
git commit -m "feat(mobile): add rewrite and compliance stage"
```

### Task 5: Build unified production and segment material editing

**Files:**
- Create: `mobile/lib/features/prototype/pages/prototype_production_page.dart`
- Rewrite: `mobile/lib/features/prototype/pages/prototype_scene_page.dart`
- Create: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart`
- Modify: `mobile/test/prototype/prototype_creation_flow_test.dart`

- [ ] **Step 1: Add failing configuration tests**

Test selecting `高清模型V2`, another avatar and voice, title/subtitle switches and templates, and opening both custom editors. Test opening the segment editor, setting scene 1 to `画中画`, choosing `右上`, picking a local material, saving, and seeing all choices after return.

- [ ] **Step 2: Run and verify failure**

Run `flutter test test/prototype/prototype_creation_flow_test.dart`.

- [ ] **Step 3: Implement the production page**

Use one scroll view and private section widgets in this file. Render sections in this order:

```dart
const productionSections = [
  '选择模型', '选择数字人', '选择声音', '语速调节', '人声音量',
  '自动剪重点', '画面素材', '显示标题', '显示字幕',
  '显示个人名片', '智能配音', '背景音乐', '视频倍速',
];
```

Use horizontal native choice cards, `Slider`, and `Switch`. Avatar and voice remain directly on this page. Fix `立即生成` in the bottom safe area.

- [ ] **Step 4: Implement shared title/subtitle customization**

Create `PrototypeTextStylePage` configured by `enum TextStyleKind { title, subtitle }`. The title form updates title text/template/duration. The subtitle form updates template/color/size/position. Save through `PrototypeStore` and pop; do not duplicate two page implementations.

- [ ] **Step 5: Implement segment material cards**

Each scene card shows `画面 N`, duration, full `scriptSegment`, material preview, full-screen/PIP choice, and a PIP position grid visible only in PIP mode. The labels are `左上`, `右上`, `左下`, `右下`. Add/replace opens a modal sheet of fixture image/video assets and immediately fills the current scene.

- [ ] **Step 6: Run tests and commit**

Run the flow test; expect PASS without overflow exceptions.

```powershell
git add mobile/lib/features/prototype/pages/prototype_production_page.dart mobile/lib/features/prototype/pages/prototype_scene_page.dart mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/test/prototype/prototype_creation_flow_test.dart
git commit -m "feat(mobile): unify production and scene editing"
```

### Task 6: Integrate simulated generation and remove obsolete routing

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`
- Modify/Delete: `mobile/lib/features/prototype/pages/prototype_workbench_page.dart`
- Modify: `mobile/test/prototype/prototype_shell_test.dart`
- Modify: `mobile/test/prototype/prototype_generation_test.dart`

- [ ] **Step 1: Replace obsolete workbench tests**

Replace the expectation that `AI 智能成片` opens `项目工作台` with expectations that it opens `提取文案`, proceeds through the stages, shows a missing-items sheet when required local values are absent, and opens `生成中` when they are selected.

- [ ] **Step 2: Run and verify failure**

Run `flutter test test/prototype/prototype_shell_test.dart test/prototype/prototype_generation_test.dart`.

- [ ] **Step 3: Wire the production CTA**

Call `validateBeforeGeneration()`. If non-empty, show the existing missing-items sheet. Otherwise call `startGeneration()` and push the existing generation page. Keep cancel, retry, completion, result, duplicate, save, and share feedback local. Delete the workbench page if it has no callers; otherwise make it a compatibility redirect. Remove only imports made unused by this change.

- [ ] **Step 4: Run tests and commit**

Run the two focused generation tests; expect PASS.

```powershell
git add -A mobile/lib/features/prototype mobile/test/prototype
git commit -m "feat(mobile): complete guided offline generation flow"
```

### Task 7: Format, analyze, test, and build

**Files:**
- Modify only formatter output inside owned mobile prototype paths.

- [ ] **Step 1: Format owned Dart paths**

Run `dart format lib/app.dart lib/core/theme lib/features/prototype test/prototype` from `mobile`.

- [ ] **Step 2: Run static analysis**

Run `flutter analyze`; expect `No issues found!`.

- [ ] **Step 3: Run all Flutter tests**

Run `flutter test`; expect all tests pass.

- [ ] **Step 4: Build Android debug APK**

Run `flutter build apk --debug`; expect exit code `0` and `build/app/outputs/flutter-apk/app-debug.apk`.

- [ ] **Step 5: Check patch hygiene**

From the worktree root run:

```powershell
git diff --check HEAD~1..HEAD
git status --short
```

Expected: no whitespace errors and clean status except ignored build output.

- [ ] **Step 6: Commit formatter-only changes if present**

```powershell
git add mobile/lib/app.dart mobile/lib/core/theme mobile/lib/features/prototype mobile/test/prototype
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) { git commit -m "style(mobile): format creation prototype" }
```

## Final verification evidence

The implementer must return the worktree path, branch name, every commit hash, `git status --short`, `git diff --check`, exact analysis/test/build exit codes, APK path and size, and any remaining visual limitation. No merge, rebase, push, deployment, worktree deletion, database action, backend modification, or user-file deletion is permitted.
