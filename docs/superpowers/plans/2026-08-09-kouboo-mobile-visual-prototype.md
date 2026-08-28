# Kouboo 手机 App 离线视觉原型实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. 本计划按勾选步骤执行；当前项目明确只使用本地 Codex，不派生外部 Agent。

**Goal:** 在不连接正式后端的前提下，交付一个可完整点击的 Kouboo Android 视觉原型 APK，让产品方在真机上确认首页、模块编辑和模拟生成体验。

**Architecture:** 在现有 Flutter + Material 3 + Riverpod 工程上增加独立的 features/prototype 功能域。原型使用本地 fixture 和一个 Riverpod 状态控制器驱动所有页面；页面通过 Flutter 原生 Navigator 跳转，后续接入后端时只替换数据源，不改变已确认的视觉组件和页面结构。

**Tech Stack:** Flutter 3.44.8 / Dart 3.12.2、Material 3、flutter_riverpod 2.x、现有 flutter_test/mockito；不新增依赖。

---

## 0. 已知基线与外部前置条件

**Files:**
- Read: mobile/pubspec.yaml
- Read: mobile/analysis_options.yaml
- Read: mobile/BUILD_AND_TEST.md
- Read: mobile/generate_platforms.ps1

- [ ] **Step 1: 确认 Flutter 基线，不修改用户环境**

Run from mobile/:

    flutter --version
    flutter doctor -v
    flutter devices

Expected: Flutter 3.44.8 / Dart 3.12.2。当前已确认 Android SDK 缺失，只有 Windows、Chrome、Edge。不要自动安装 Android Studio 或 Android SDK；系统级安装必须由用户批准并完成。

- [ ] **Step 2: 记录现有测试基线**

    flutter test
    flutter analyze --no-fatal-infos

Expected: 现有测试 35 项通过；分析命令以 0 退出。当前 flutter analyze 会因既有 190 条 info 级 lint 返回非零，原型阶段不进行无关的全仓 lint 重构；新增代码不得产生 warning/error。

- [ ] **Step 3: 检查工作树边界**

    git status --short

只允许变更计划中列出的 mobile/ 文件和必要的计划/测试文档；不得修改 gpu_worker_deployment_status.md、ssh_config_temp。

## 1. 生成 Android 平台骨架

**Files:**
- Create: mobile/android/**（Flutter 生成的 Android 平台文件）
- Modify: mobile/.metadata（仅 Flutter 生成命令需要时）
- Preserve: mobile/lib/**、mobile/test/**、mobile/pubspec.yaml 的现有业务内容

- [ ] **Step 1: 生成 Android 平台文件**

    cd D:\kouboo\mobile
    flutter create . --platforms=android

Expected: mobile/android/ 出现；已有 lib/、test/ 和 pubspec.yaml 内容保留。

- [ ] **Step 2: 验证 Dart 工程仍可解析**

    flutter pub get
    flutter analyze --no-fatal-infos

Expected: 无新增 warning/error。若 flutter create 改写 app.dart 或 main.dart，恢复本计划后续任务所需的入口结构。

- [ ] **Step 3: Commit 平台骨架**

    git add mobile/android mobile/.metadata mobile/pubspec.yaml mobile/pubspec.lock
    git commit -m "chore(mobile): add android platform scaffold"

## 2. 建立深色主题和原型状态模型

**Files:**
- Create: mobile/lib/core/theme/kouboo_theme.dart
- Create: mobile/lib/features/prototype/prototype_fixtures.dart
- Create: mobile/lib/features/prototype/prototype_state.dart
- Create: mobile/test/prototype/prototype_state_test.dart
- Modify: mobile/lib/app.dart

- [ ] **Step 1: 先写状态测试**

覆盖整段改写、生成缺失项、模拟生成完成：

    test('整段改写先进入预览，确认后才替换正文', () {
      final store = PrototypeStore(initialState: demoPrototypeState());
      final original = store.state.draft.script;

      store.previewRewrite('更口语');
      expect(store.state.draft.script, original);
      expect(store.state.rewritePreview, isNotNull);

      store.confirmRewrite();
      expect(store.state.draft.script, isNot(original));
    });

    test('生成缺少人物时只返回缺失项', () {
      final base = demoPrototypeState();
      final store = PrototypeStore(
        initialState: base.copyWith(
          draft: base.draft.copyWith(avatarId: null),
        ),
      );

      expect(store.validateBeforeGeneration(), ['人物']);
      expect(store.state.generation.status, GenerationStatus.idle);
    });

    test('模拟生成可完成', () async {
      final store = PrototypeStore(
        initialState: demoPrototypeState(),
        generationDuration: const Duration(milliseconds: 120),
      );

      store.startGeneration();
      await Future<void>.delayed(const Duration(milliseconds: 220));

      expect(store.state.generation.status, GenerationStatus.completed);
      expect(store.state.generation.progress, 100);
    });

- [ ] **Step 2: 运行失败测试**

    flutter test test/prototype/prototype_state_test.dart

Expected: FAIL，提示 PrototypeStore、demoPrototypeState 和枚举尚未定义。

- [ ] **Step 3: 定义最小本地模型**

prototype_state.dart 必须定义：

    enum GenerationStatus { idle, running, failed, cancelled, completed }
    enum PrototypeAssetKind { avatar, voice, image, video }
    enum PrototypeSceneMode { fullScreen, pip }

    class PrototypeDraft {
      const PrototypeDraft({
        required this.title,
        required this.script,
        required this.avatarId,
        required this.voiceId,
        required this.speed,
        required this.volume,
        required this.scenes,
        required this.subtitle,
        required this.cover,
      });

      final String title;
      final String script;
      final String? avatarId;
      final String? voiceId;
      final double speed;
      final double volume;
      final List<PrototypeScene> scenes;
      final PrototypeSubtitle subtitle;
      final PrototypeCover cover;

      PrototypeDraft copyWith({
        String? title,
        String? script,
        Object? avatarId = _unset,
        Object? voiceId = _unset,
        double? speed,
        double? volume,
        List<PrototypeScene>? scenes,
        PrototypeSubtitle? subtitle,
        PrototypeCover? cover,
      }) {
        return PrototypeDraft(
          title: title ?? this.title,
          script: script ?? this.script,
          avatarId: identical(avatarId, _unset)
              ? this.avatarId
              : avatarId as String?,
          voiceId: identical(voiceId, _unset)
              ? this.voiceId
              : voiceId as String?,
          speed: speed ?? this.speed,
          volume: volume ?? this.volume,
          scenes: scenes ?? this.scenes,
          subtitle: subtitle ?? this.subtitle,
          cover: cover ?? this.cover,
        );
      }
    }

    class PrototypeState {
      const PrototypeState({
        required this.draft,
        required this.assets,
        required this.rewritePreview,
        required this.generation,
        required this.selectedTab,
      });

      final PrototypeDraft draft;
      final List<PrototypeAsset> assets;
      final String? rewritePreview;
      final PrototypeGeneration generation;
      final int selectedTab;

      PrototypeState copyWith({
        PrototypeDraft? draft,
        List<PrototypeAsset>? assets,
        Object? rewritePreview = _unset,
        PrototypeGeneration? generation,
        int? selectedTab,
      }) {
        return PrototypeState(
          draft: draft ?? this.draft,
          assets: assets ?? this.assets,
          rewritePreview: identical(rewritePreview, _unset)
              ? this.rewritePreview
              : rewritePreview as String?,
          generation: generation ?? this.generation,
          selectedTab: selectedTab ?? this.selectedTab,
        );
      }
    }

    class PrototypeStore extends StateNotifier<PrototypeState> {
      PrototypeStore({
        required PrototypeState initialState,
        this.generationDuration = const Duration(seconds: 8),
      }) : super(initialState);

      final Duration generationDuration;
      List<String> validateBeforeGeneration();
      void updateScript(String value);
      void previewRewrite(String style);
      void confirmRewrite();
      void selectAvatar(String id);
      void selectVoice(String id);
      void setSpeed(double value);
      void setVolume(double value);
      void updateScene(
        String id,
        PrototypeScene Function(PrototypeScene) update,
      );
      void setSubtitle(PrototypeSubtitle value);
      void setCover(PrototypeCover value);
      void startGeneration();
      void cancelGeneration();
      void retryGeneration();
    }

文件顶部定义 const Object _unset = Object();。copyWith 的可空字段用该 sentinel 区分“不修改”和“设置为 null”，从而让测试能清空 avatarId/voiceId。生成 Timer 在 dispose() 中取消。

- [ ] **Step 4: 集中定义 fixture**

prototype_fixtures.dart 提供固定中文项目、人物、声音、图片、视频、场景和成品占位数据，并暴露：

    PrototypeState demoPrototypeState();
    List<PrototypeProjectSummary> demoProjects();
    List<PrototypeAsset> demoAssets();

所有 UI 禁止直接硬编码业务 fixture。

- [ ] **Step 5: 实现深色主题**

kouboo_theme.dart 定义 KoubooColors 和 koubooDarkTheme()。颜色必须为：画布 #101117、表面 #171821、抬升表面 #22242F、边框 #303342、动作青 #62F4E7、AI 紫 #5B2DCC、警告橙 #F4B35F、错误红 #FF7B8A。主题固定深色，按钮、输入框、底部导航、滑块、开关和底部抽屉统一读取主题。

- [ ] **Step 6: 让状态测试通过**

    flutter test test/prototype/prototype_state_test.dart

Expected: PASS；测试结束没有 pending Timer。

- [ ] **Step 7: Commit 主题和状态层**

    git add mobile/lib/core/theme mobile/lib/features/prototype/prototype_fixtures.dart mobile/lib/features/prototype/prototype_state.dart mobile/test/prototype/prototype_state_test.dart
    git commit -m "feat(mobile): add offline prototype theme and state"

## 3. 建立共享组件和主框架

**Files:**
- Create: mobile/lib/features/prototype/prototype_shell.dart
- Create: mobile/lib/features/prototype/widgets/prototype_components.dart
- Create: mobile/test/prototype/prototype_shell_test.dart
- Modify: mobile/lib/app.dart

- [ ] **Step 1: 先写导航测试**

    testWidgets('主框架四个底部入口可切换', (tester) async {
      await tester.pumpWidget(const ProviderScope(child: KoubooApp()));
      expect(find.text('AI 智能成片'), findsOneWidget);

      await tester.tap(find.text('资源'));
      await tester.pumpAndSettle();

      expect(find.text('我的资源'), findsOneWidget);
    });

另一个测试点击 AI 智能成片进入项目工作台，再用 pageBack 返回首页。

- [ ] **Step 2: 实现共享组件**

prototype_components.dart 只放通用视觉组件，构造参数固定如下：

| Component | Required props | Responsibility |
|---|---|---|
| KoubooPageScaffold | title, body, bottomAction | 统一 AppBar、背景和安全区 |
| GradientActionCard | title, subtitle, icon, onTap | 首页 AI 主入口 |
| ModuleTile | label, icon, onTap | 首页快捷模块 |
| StatusBadge | label, color | 就绪、待补充、失败状态 |
| AssetChoiceCard | title, selected, onTap, onPreview | 人物/声音/素材选择 |
| InlineSettingRow | label, value, control | 行内设置容器 |
| SceneCard | scene, onChanged, onPickAsset | 场景配置 |
| BottomActionButton | label, onPressed | 固定底部主要动作 |
| MockWaveform | playing | 本地试听动画 |
| MockPreview | label, child | 人物、画面和成品占位预览 |

BottomActionButton 的完整实现：

    class BottomActionButton extends StatelessWidget {
      const BottomActionButton({
        required this.label,
        required this.onPressed,
        super.key,
      });

      final String label;
      final VoidCallback? onPressed;

      @override
      Widget build(BuildContext context) {
        return SafeArea(
          minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: FilledButton(
            onPressed: onPressed,
            child: Text(label),
          ),
        );
      }
    }

组件接收显示数据和回调，不读取 API、不持有页面导航状态。点击目标最小 44dp。

- [ ] **Step 3: 实现 PrototypeShell**

使用 NavigationBar + IndexedStack 保留首页、项目、资源、我的四个主 Tab。模块全屏页使用 Navigator.push，不复制底部导航。selectedTab 由 prototypeStoreProvider 控制。

- [ ] **Step 4: 接入 KoubooApp**

app.dart 使用 koubooDarkTheme()，home 设置为 PrototypeShell，移除“初始化中”占位页。原有 API/auth provider 保留，但原型启动时不得读取网络或会话。

- [ ] **Step 5: 运行导航测试**

    flutter test test/prototype/prototype_shell_test.dart

Expected: PASS；无 MissingProvider、UnimplementedError 或网络访问。

- [ ] **Step 6: Commit 主框架**

    git add mobile/lib/app.dart mobile/lib/features/prototype/prototype_shell.dart mobile/lib/features/prototype/widgets mobile/test/prototype/prototype_shell_test.dart
    git commit -m "feat(mobile): add prototype shell and shared components"

## 4. 实现首页、项目、资源和我的

**Files:**
- Create: mobile/lib/features/prototype/pages/prototype_home_page.dart
- Create: mobile/lib/features/prototype/pages/prototype_library_pages.dart
- Create: mobile/test/prototype/prototype_home_test.dart

- [ ] **Step 1: 写首页 Widget 测试**

断言首页包含 AI 智能成片、定制声音、定制数字人、文案提取、我的数字人、智能字幕；点击主卡进入工作台，点击定制声音进入声音页。

- [ ] **Step 2: 实现首页门户**

顶部品牌、渐变主卡、4 列模块网格、横向人物卡、字幕模板卡。模块卡只调用传入 onTap，不直接操作全局状态。

- [ ] **Step 3: 实现项目/资源/我的页面**

项目页展示草稿、生成中、已完成、失败四类 fixture；资源页用分段控件展示人物、声音、图片、视频；我的页显示“视觉原型模式”。每个占位动作通过 SnackBar 或底部面板给出反馈，不留死按钮。

- [ ] **Step 4: 运行首页测试**

    flutter test test/prototype/prototype_home_test.dart

Expected: PASS；首页到工作台/模块页导航完成。

- [ ] **Step 5: Commit 门户页面**

    git add mobile/lib/features/prototype/pages/prototype_home_page.dart mobile/lib/features/prototype/pages/prototype_library_pages.dart mobile/test/prototype/prototype_home_test.dart
    git commit -m "feat(mobile): add modular prototype home and libraries"

## 5. 实现工作台与核心模块

**Files:**
- Create: mobile/lib/features/prototype/pages/prototype_workbench_page.dart
- Create: mobile/lib/features/prototype/pages/prototype_script_page.dart
- Create: mobile/lib/features/prototype/pages/prototype_avatar_page.dart
- Create: mobile/lib/features/prototype/pages/prototype_voice_page.dart
- Create: mobile/lib/features/prototype/pages/prototype_scene_page.dart
- Create: mobile/lib/features/prototype/pages/prototype_subtitle_cover_page.dart
- Create: mobile/test/prototype/prototype_module_pages_test.dart

- [ ] **Step 1: 先写模块交互测试**

    testWidgets('文案页编辑整段文本并确认 AI 改写', (tester) async {
      await tester.pumpWidget(prototypeTestApp());
      await tester.tap(find.text('整段文案'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byType(TextField).first,
        '新的整段口播内容',
      );
      await tester.tap(find.text('生成改写预览'));
      await tester.pumpAndSettle();
      expect(find.text('确认替换'), findsOneWidget);
      await tester.tap(find.text('确认替换'));
      expect(find.text('新的整段口播内容'), findsNothing);
    });

    testWidgets('人物与声音分别选择并回显摘要', (tester) async {
      await tester.pumpWidget(prototypeTestApp());
      await tester.tap(find.text('人物选择'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('人物 B'));
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.textContaining('人物 B'), findsOneWidget);
    });

另写场景模式、素材抽屉、字幕、封面测试。

- [ ] **Step 2: 实现工作台**

展示项目标题、保存状态、整段文案/人物/声音/画面/字幕封面五张模块卡和固定底部“立即生成”。不得显示编号步骤条。卡片读取 PrototypeState 摘要并 Navigator.push 到模块页。

- [ ] **Step 3: 实现整段文案页**

单个多行 TextField；改写方向使用 ChoiceChip；候选改写通过 PrototypeStore 生成；预览和确认分离；返回时保留文本。只在底部显示“已自动分句用于生成”弱提示。

- [ ] **Step 4: 实现人物页与声音页**

人物页使用预览卡和质检 Badge。声音页使用 MockWaveform、试听动画、语速和音量 Slider。选择在当前页立即生效；创建、上传或录音只使用 showModalBottomSheet。

- [ ] **Step 5: 实现画面页**

使用预览区、横向场景选择和 SceneCard。卡片行内提供缩略图、时间范围、全屏/画中画、位置、替换、裁剪、添加场景。素材抽屉返回后直接更新当前场景。

- [ ] **Step 6: 实现字幕封面页**

同页提供字幕模板、显示开关、字号、颜色、位置和封面模式。颜色和素材选择使用底部抽屉并回写 PrototypeStore。

- [ ] **Step 7: 运行模块测试**

    flutter test test/prototype/prototype_module_pages_test.dart

Expected: PASS；整段文案、人物、声音、场景、字幕封面修改均在返回工作台后显示摘要。

- [ ] **Step 8: Commit 核心模块**

    git add mobile/lib/features/prototype/pages mobile/test/prototype/prototype_module_pages_test.dart
    git commit -m "feat(mobile): add prototype workbench modules"

## 6. 实现模拟生成与成品页

**Files:**
- Create: mobile/lib/features/prototype/pages/prototype_generation_pages.dart
- Create: mobile/test/prototype/prototype_generation_test.dart

- [ ] **Step 1: 写生成流程测试**

覆盖：缺失项抽屉；满足条件进入进度页；阶段推进到 100%；取消；失败重试；完成进入成品页。

- [ ] **Step 2: 实现校验抽屉**

点击立即生成调用 validateBeforeGeneration()。缺失人物、声音或文案时显示中文缺失项和直达模块按钮，不启动 Timer。

- [ ] **Step 3: 实现模拟进度页**

调用 startGeneration()，用约 8 秒定时器推进语音合成、口型同步、画面合成、字幕封面、成品完成五阶段。退出页面不取消任务；取消按钮调用 cancelGeneration()。

- [ ] **Step 4: 实现成品页**

展示本地封面、项目标题、时长、分辨率。保存、分享、复制项目均有 SnackBar；保存和分享提示“视觉原型，后端接入后启用”。复制项目重置为新草稿并返回工作台。

- [ ] **Step 5: 运行生成测试**

    flutter test test/prototype/prototype_generation_test.dart

Expected: PASS；测试注入短 generationDuration，不等待真实 8 秒。

- [ ] **Step 6: Commit 生成流程**

    git add mobile/lib/features/prototype/pages/prototype_generation_pages.dart mobile/test/prototype/prototype_generation_test.dart
    git commit -m "feat(mobile): add simulated generation and result pages"

## 7. 完整静态检查和自动化测试

**Files:**
- Modify: 仅本计划新增文件中的格式/静态检查问题
- Preserve: 不相关旧服务、模型和旧测试

- [ ] **Step 1: 格式化新增代码**

    dart format lib/features/prototype lib/core/theme test/prototype lib/app.dart

Expected: exit code 0，git diff 只显示计划内文件。

- [ ] **Step 2: 静态分析**

    flutter analyze --no-fatal-infos

Expected: exit code 0；新增代码没有 warning/error，既有 info lint 不作为本原型阻塞。不要为降低历史 info 数量重构无关旧代码。

- [ ] **Step 3: 运行全部测试**

    flutter test

Expected: 原有 35 项和新增原型测试全部通过，0 failure。

- [ ] **Step 4: Web 视觉冒烟作为 APK 前置替代验证**

    flutter run -d chrome

人工检查首页 → 工作台 → 文案 → 人物 → 声音 → 画面 → 字幕封面 → 模拟生成 → 成品。此步骤只验证 Flutter 视觉和交互，不能替代 Android APK 硬闸门。

- [ ] **Step 5: Commit 验证修正**

    git add mobile/lib mobile/test
    git commit -m "test(mobile): verify offline visual prototype"

## 8. Android APK 硬闸门

**Files:**
- Generated: mobile/build/app/outputs/flutter-apk/app-debug.apk
- Create: mobile/build/prototype-verification.md

- [ ] **Step 1: 确认 Android SDK 可用**

    flutter doctor -v
    flutter devices

Expected: Android toolchain 为 [√]，至少有 Android 模拟器或 USB 真机。当前环境 Android SDK 缺失；未得到用户授权前不得自动安装系统组件。此处是 APK 构建的外部阻塞闸门。

- [ ] **Step 2: 构建调试 APK**

    cd D:\kouboo\mobile
    flutter build apk --debug

Expected: exit code 0，产物位于 build/app/outputs/flutter-apk/app-debug.apk。

- [ ] **Step 3: 安装并人工冒烟**

    flutter install

人工路径：启动 → 首页主入口 → 整段文案编辑/改写确认 → 人物选择 → 声音试听/滑块 → 画面场景/画中画 → 字幕封面 → 立即生成 → 进度 → 成品页 → 返回项目 → 项目/资源/我的。

Expected: 每个点击都有页面、状态、弹层或 SnackBar；无溢出、黑屏、崩溃、编号步骤条或逐句编辑列表。

- [ ] **Step 4: 记录真机证据**

在 mobile/build/prototype-verification.md 记录 Flutter 版本、设备型号、APK 路径、测试结果和已知视觉调整点；不记录 Token、AccessKey 或后端凭证。

- [ ] **Step 5: 最终状态检查**

    git status --short
    git diff HEAD~1 --stat

Expected: 只包含原型计划内移动端源代码、测试和构建记录；保留用户现有未跟踪文件；不自动 merge 或 push。

## 9. 计划自审结果

- 规格覆盖：目标、非目标、首页、工作台、整段文案、人物、声音、画面、字幕封面、项目/资源/我的、进度、成品、视觉令牌、状态、测试和 APK 均有对应任务。
- 占位符扫描：没有待填内容、模糊错误处理或依赖其他任务猜测实现的步骤。
- 类型一致性：PrototypeStore、PrototypeState、PrototypeDraft、PrototypeScene、GenerationStatus 在 Task 2 定义，后续页面和测试使用相同名称。
- 范围检查：只交付离线视觉原型，不混入 API、OSS、认证、GPU 或 HarmonyOS；后端嵌入另行制定计划。
- 外部阻塞：Android SDK 当前缺失。在用户完成 Android Studio/SDK 安装或提供 SDK 路径前，可以完成 Dart、Web/Windows 视觉验证，但不能报告 APK 构建通过。
