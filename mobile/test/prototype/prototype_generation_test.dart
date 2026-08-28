import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kouboo/features/assets/asset_service.dart';
import 'package:kouboo/features/assets/models/asset.dart' as remote_asset;
import 'package:kouboo/features/prototype/pages/prototype_production_page.dart';
import 'package:kouboo/features/prototype/pages/prototype_generation_pages.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';

import '../projects/project_service_test.mocks.dart';

class _PendingPlaybackAssetService extends AssetService {
  _PendingPlaybackAssetService() : super(apiClient: MockApiClient());

  int downloadCalls = 0;
  int previewUrlCalls = 0;

  @override
  Future<String> getDownloadUrl(String assetId) {
    previewUrlCalls++;
    return Completer<String>().future;
  }

  @override
  Future<File> downloadOutputAsset(
    String assetId, {
    Directory? destinationDirectory,
    void Function(int received, int total)? onProgress,
  }) {
    downloadCalls++;
    return Completer<File>().future;
  }
}

Future<void> openProduction(WidgetTester tester, PrototypeStore store) async {
  await tester.pumpWidget(ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: const MaterialApp(home: PrototypeProductionPage())));
  await tester.pumpAndSettle();
}

void main() {
  test('historical result formats detected media duration', () {
    expect(formatResultDuration(348240), '348.2 \u79d2');
  });

  test('worker progress maps to the real generation stage', () {
    expect(generationStageLabel(29), '语音合成');
    expect(generationStageLabel(30), '口型同步');
    expect(generationStageLabel(50), '口型同步');
    expect(generationStageLabel(69), '口型同步');
    expect(generationStageLabel(70), '画面合成');
    expect(generationStageLabel(84), '画面合成');
    expect(generationStageLabel(85), '字幕封面');
    expect(generationStageLabel(94), '字幕封面');
    expect(generationStageLabel(95), '字幕封面');
    expect(generationStageLabel(99), '字幕封面');
    expect(generationStageLabel(100), '成品完成');
  });

  testWidgets('generation timeline uses real worker boundaries at 50 percent',
      (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        generation: const PrototypeGeneration(
          status: GenerationStatus.running,
          progress: 50,
          stage: '口型同步',
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeGenerationPage()),
      ),
    );
    await tester.pump();

    expect(find.text('口型同步'), findsWidgets);
    expect(find.byIcon(Icons.check_circle), findsOneWidget);
  });

  testWidgets(
      'queued task shows position and unknown estimate without fake progress',
      (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        remoteMode: true,
        generation: const PrototypeGeneration(
          status: GenerationStatus.running,
          progress: 0,
          stage: '等待算力',
          queuePosition: 3,
          aheadCount: 2,
        ),
      ),
    );
    await tester.pumpWidget(ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: const MaterialApp(home: PrototypeGenerationPage()),
    ));
    await tester.pump();

    expect(find.text('当前第 3 位'), findsOneWidget);
    expect(find.text('前方 2 个任务'), findsOneWidget);
    expect(find.text('正在估算'), findsOneWidget);
    expect(find.text('0%'), findsOneWidget);
  });

  testWidgets('generation timeline completes lipsync at 70 percent',
      (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        generation: const PrototypeGeneration(
          status: GenerationStatus.running,
          progress: 70,
          stage: '画面合成',
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeGenerationPage()),
      ),
    );
    await tester.pump();

    expect(find.byIcon(Icons.check_circle), findsNWidgets(2));
  });

  testWidgets('generation timeline starts captions at 85 percent',
      (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        generation: const PrototypeGeneration(
          status: GenerationStatus.running,
          progress: 85,
          stage: '字幕封面',
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeGenerationPage()),
      ),
    );
    await tester.pump();

    expect(find.text('字幕封面'), findsWidgets);
    expect(find.byIcon(Icons.check_circle), findsNWidgets(3));
  });

  testWidgets('long generation error stays inside a bounded scroll area',
      (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        generation: PrototypeGeneration(
          status: GenerationStatus.failed,
          progress: 0,
          stage: 'Storyboard rendering failed: ${'ffmpeg details ' * 300}',
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeGenerationPage()),
      ),
    );
    await tester.pump();

    expect(tester.takeException(), isNull);
    expect(find.byKey(const Key('generation-error-scroll')), findsOneWidget);
  });

  test('remote generation never falls back to the preview timer', () async {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '23',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: '22',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '参考原文',
        ),
      ),
    );

    await store.startConfiguredGeneration();

    expect(store.state.generation.status, GenerationStatus.failed);
    expect(store.state.syncStatus, SyncStatus.error);
  });

  testWidgets('remote result exposes the durable output without prototype copy',
      (tester) async {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        generation: const PrototypeGeneration(
          status: GenerationStatus.completed,
          progress: 100,
          stage: '成品完成',
          outputAssetId: 77,
          durationMs: 2300,
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeResultPage(outputAssetId: 77)),
      ),
    );

    expect(find.text('成品视频已生成'), findsOneWidget);
    expect(find.textContaining('视觉原型'), findsNothing);
    await tester.scrollUntilVisible(
      find.text('2.3 秒'),
      160,
      scrollable: find.byType(Scrollable).last,
    );
    expect(find.text('2.3 秒'), findsOneWidget);
    expect(find.text('约 20 秒'), findsNothing);
    await tester.scrollUntilVisible(
      find.text('保存到设备'),
      160,
      scrollable: find.byType(Scrollable).last,
    );
    expect(find.text('保存到设备'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('分享视频'),
      80,
      scrollable: find.byType(Scrollable).last,
    );
    expect(find.text('分享视频'), findsOneWidget);
  });

  testWidgets('remote result stays bound to its constructed output asset',
      (tester) async {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        generation: const PrototypeGeneration(
          status: GenerationStatus.completed,
          progress: 100,
          stage: '成品完成',
          outputAssetId: 77,
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          prototypeStoreProvider.overrideWith((ref) => store),
        ],
        child: const MaterialApp(home: PrototypeResultPage(outputAssetId: 99)),
      ),
    );

    const page = PrototypeResultPage(outputAssetId: 99);
    expect(page.outputAssetId, 99);

    expect(find.byKey(const Key('remote-video-play')), findsOneWidget);
  });

  testWidgets('playing a remote result does not start the save download',
      (tester) async {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(remoteMode: true),
    );
    final assets = _PendingPlaybackAssetService();
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          prototypeStoreProvider.overrideWith((ref) => store),
          assetServiceProvider.overrideWithValue(assets),
        ],
        child: const MaterialApp(
          home: PrototypeResultPage(outputAssetId: 77),
        ),
      ),
    );

    await tester.tap(find.byKey(const Key('remote-video-play')));
    await tester.pump();

    expect(assets.previewUrlCalls, 1);
    expect(assets.downloadCalls, 0);
    await tester.scrollUntilVisible(
      find.text('保存到设备'),
      160,
      scrollable: find.byType(Scrollable).last,
    );
    expect(find.text('保存到设备'), findsOneWidget);
    expect(find.textContaining('下载中'), findsNothing);
  });

  testWidgets('missing required values show a clear bottom sheet',
      (tester) async {
    final base = demoPrototypeState();
    final store = PrototypeStore(
        initialState:
            base.copyWith(draft: base.draft.copyWith(avatarId: null)));
    await openProduction(tester, store);

    await tester.tap(find.widgetWithText(FilledButton, '立即生成'));
    await tester.pumpAndSettle();
    expect(find.text('还差一点准备'), findsOneWidget);
    expect(find.text('请先选择：人物'), findsOneWidget);
  });

  testWidgets('valid local settings open simulated generation', (tester) async {
    final store = PrototypeStore(
        initialState: demoPrototypeState(),
        generationDuration: const Duration(seconds: 10));
    await openProduction(tester, store);

    expect(store.validateBeforeGeneration(), isEmpty);
    await tester.tap(find.widgetWithText(FilledButton, '立即生成'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 350));
    expect(find.text('生成进度'), findsOneWidget);
    expect(find.text('正在生成'), findsOneWidget);
    await tester.tap(find.text('取消生成'));
    await tester.pump();
    expect(find.text('生成已取消'), findsOneWidget);
  });

  testWidgets('speed and volume controls still update only their draft fields',
      (tester) async {
    final store = PrototypeStore(initialState: demoPrototypeState());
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

  testWidgets('production summary counts sentence fullscreen materials',
      (tester) async {
    final base = demoPrototypeState();
    final segments = base.draft.speechSegments;
    final store = PrototypeStore(
      initialState: base.copyWith(
        draft: base.draft.copyWith(
          scenes: const [],
          speechSegments: [
            segments.first.copyWith(insertAssetId: 91),
            ...segments.skip(1),
          ],
        ),
      ),
    );
    await openProduction(tester, store);

    await tester.drag(
      find.byKey(const Key('production-settings-list')),
      const Offset(0, -900),
    );
    await tester.pumpAndSettle();

    expect(find.text('1 个场景 · 可添加照片或视频'), findsOneWidget);
  });

  testWidgets('remote production opens the independent voice selection page',
      (tester) async {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '23',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
            status: remote_asset.AssetStatus.ready,
          ),
          PrototypeAsset(
            id: '22',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
            status: remote_asset.AssetStatus.ready,
          ),
        ],
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '参考音频中的原文',
        ),
      ),
    );
    await openProduction(tester, store);

    final voiceSummary = find.text('声音');
    await tester.scrollUntilVisible(
      voiceSummary,
      160,
      scrollable: find.byType(Scrollable).last,
    );
    expect(find.byKey(const Key('voice-reference-text')), findsNothing);
    expect(find.text('上传声音样本'), findsNothing);

    await tester.tap(voiceSummary);
    await tester.pumpAndSettle();

    expect(find.text('声音选择'), findsOneWidget);
    expect(find.text('定制我的声音'), findsOneWidget);
  });
}
