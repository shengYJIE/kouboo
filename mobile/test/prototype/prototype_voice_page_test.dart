import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:just_audio/just_audio.dart';

import 'package:kouboo/features/assets/models/asset.dart' as remote_asset;
import 'package:kouboo/features/prototype/pages/prototype_voice_page.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';

PrototypeAsset voiceAsset({
  String id = '41',
  String name = '清澈女声',
  remote_asset.AssetStatus status = remote_asset.AssetStatus.ready,
  int? durationSeconds = 9,
  String? errorMessage,
}) {
  return PrototypeAsset(
    id: id,
    name: name,
    kind: PrototypeAssetKind.voice,
    description: '克隆声音',
    status: status,
    durationSeconds: durationSeconds,
    errorMessage: errorMessage,
  );
}

Future<void> openVoicePage(
  WidgetTester tester,
  PrototypeStore store, {
  VoiceDownloadUrl? downloadUrl,
  VoicePlayUrl? playUrl,
  VoiceStopPreview? stopPreview,
}) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: MaterialApp(
        home: PrototypeVoicePage(
          downloadUrl: downloadUrl,
          playUrl: playUrl,
          stopPreview: stopPreview,
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

PrototypeStore storeWithVoices(
  List<PrototypeAsset> voices, {
  String? selectedId,
}) {
  final base = demoPrototypeState();
  return PrototypeStore(
    initialState: base.copyWith(
      remoteMode: true,
      assets: voices,
      draft: base.draft.copyWith(voiceId: selectedId),
    ),
  );
}

void main() {
  testWidgets('custom voice card leads the vertical voice list',
      (tester) async {
    final store = storeWithVoices([voiceAsset()]);
    await openVoicePage(tester, store);

    expect(find.text('定制我的声音'), findsOneWidget);
    expect(find.text('清澈女声'), findsOneWidget);
    expect(find.text('就绪'), findsOneWidget);
  });

  testWidgets('tapping the custom card opens the recording page',
      (tester) async {
    final store = storeWithVoices([voiceAsset()]);
    await openVoicePage(tester, store);

    await tester.tap(find.text('定制我的声音'));
    await tester.pumpAndSettle();

    expect(find.text('录制声音样本'), findsOneWidget);
  });

  testWidgets('confirm stays disabled until a ready voice is selected',
      (tester) async {
    final store = storeWithVoices([voiceAsset()]);
    await openVoicePage(tester, store);

    FilledButton confirm() => tester.widget<FilledButton>(
          find.widgetWithText(FilledButton, '确认使用'),
        );
    expect(confirm().onPressed, isNull);

    await tester.tap(find.text('清澈女声'));
    await tester.pump();
    expect(confirm().onPressed, isNotNull);
    expect(store.state.draft.voiceId, isNull);
  });

  testWidgets('processing and failed voices cannot be confirmed',
      (tester) async {
    final store = storeWithVoices([
      voiceAsset(status: remote_asset.AssetStatus.processing),
      voiceAsset(
        id: '42',
        name: '沙哑男声',
        status: remote_asset.AssetStatus.failed,
        errorMessage: '样本中人声过短',
      ),
    ]);
    await openVoicePage(tester, store);

    expect(find.text('处理中'), findsOneWidget);
    expect(find.text('样本中人声过短'), findsOneWidget);

    await tester.tap(find.text('清澈女声'));
    await tester.pump();
    await tester.tap(find.text('沙哑男声'));
    await tester.pump();

    final confirm = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '确认使用'),
    );
    expect(confirm.onPressed, isNull);
  });

  testWidgets('a previously selected non-ready voice cannot be confirmed',
      (tester) async {
    final store = storeWithVoices(
      [voiceAsset(status: remote_asset.AssetStatus.processing)],
      selectedId: '41',
    );
    await openVoicePage(tester, store);

    final confirm = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '确认使用'),
    );
    expect(confirm.onPressed, isNull);
  });

  testWidgets('preview does not change the selection', (tester) async {
    final store = storeWithVoices([voiceAsset()]);
    final played = <String>[];
    await openVoicePage(
      tester,
      store,
      downloadUrl: (assetId) async => 'https://example/$assetId.m4a',
      playUrl: (url) async => played.add(url),
      stopPreview: () async {},
    );

    await tester.tap(find.byTooltip('试听'));
    await tester.pumpAndSettle();

    expect(played, ['https://example/41.m4a']);
    final confirm = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '确认使用'),
    );
    expect(confirm.onPressed, isNull);
    expect(store.state.draft.voiceId, isNull);
  });

  testWidgets('a stale preview URL cannot override the latest tap',
      (tester) async {
    final store = storeWithVoices([
      voiceAsset(id: '41', name: '声音 A'),
      voiceAsset(id: '42', name: '声音 B'),
    ]);
    final first = Completer<String>();
    final second = Completer<String>();
    final played = <String>[];
    await openVoicePage(
      tester,
      store,
      downloadUrl: (assetId) => assetId == '41' ? first.future : second.future,
      playUrl: (url) async => played.add(url),
      stopPreview: () async {},
    );

    await tester.tap(find.byTooltip('试听').at(0));
    await tester.pump();
    await tester.tap(find.byTooltip('试听').at(1));
    await tester.pump();

    second.complete('https://example/b.m4a');
    await tester.pump();
    expect(played, ['https://example/b.m4a']);

    first.complete('https://example/a.m4a');
    await tester.pumpAndSettle();
    expect(played, ['https://example/b.m4a']);
  });

  testWidgets('an interrupted stale player operation is ignored',
      (tester) async {
    final store = storeWithVoices([
      voiceAsset(id: '41', name: '声音 A'),
      voiceAsset(id: '42', name: '声音 B'),
    ]);
    Completer<void>? activePlay;
    final played = <String>[];
    await openVoicePage(
      tester,
      store,
      downloadUrl: (assetId) async => 'https://example/$assetId.m4a',
      playUrl: (url) {
        played.add(url);
        if (url.contains('/41.')) {
          activePlay = Completer<void>();
          return activePlay!.future;
        }
        return Future<void>.value();
      },
      stopPreview: () async {
        final pending = activePlay;
        if (pending != null && !pending.isCompleted) {
          pending.completeError(PlayerInterruptedException('superseded'));
        }
      },
    );

    await tester.tap(find.byTooltip('试听').at(0));
    await tester.pump();
    expect(played, ['https://example/41.m4a']);

    await tester.tap(find.byTooltip('试听').at(1));
    await tester.pumpAndSettle();

    expect(played, ['https://example/41.m4a', 'https://example/42.m4a']);
  });

  testWidgets('an expired preview URL refreshes once and clears playback state',
      (tester) async {
    final store = storeWithVoices([voiceAsset()]);
    var downloads = 0;
    var plays = 0;
    await openVoicePage(
      tester,
      store,
      downloadUrl: (_) async => 'https://example/${++downloads}.m4a',
      playUrl: (_) async {
        plays += 1;
        if (plays == 1) throw PlayerException(403, 'signed URL expired');
      },
      stopPreview: () async {},
    );

    await tester.tap(find.byTooltip('试听'));
    await tester.pumpAndSettle();

    expect(downloads, 2);
    expect(plays, 2);
    expect(find.byIcon(Icons.play_arrow), findsOneWidget);
  });

  testWidgets('a preview player failure is handled and clears playback state',
      (tester) async {
    final store = storeWithVoices([voiceAsset()]);
    await openVoicePage(
      tester,
      store,
      downloadUrl: (_) async => 'https://example/voice.m4a',
      playUrl: (_) async => throw PlayerException(500, 'decoder failed'),
      stopPreview: () async {},
    );

    await tester.tap(find.byTooltip('试听'));
    await tester.pumpAndSettle();

    expect(find.textContaining('试听失败'), findsOneWidget);
    expect(find.byIcon(Icons.play_arrow), findsOneWidget);
  });

  testWidgets('confirm keeps the voice id and returns', (tester) async {
    final store = storeWithVoices([voiceAsset()]);
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: MaterialApp(
          home: Builder(
            builder: (context) => FilledButton(
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => const PrototypeVoicePage(),
                ),
              ),
              child: const Text('打开'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('打开'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('清澈女声'));
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, '确认使用'));
    await tester.pumpAndSettle();

    expect(store.state.draft.voiceId, '41');
    expect(find.text('确认使用'), findsNothing);
  });

  testWidgets('a newly adopted voice supersedes a pending local selection',
      (tester) async {
    final store = storeWithVoices([
      voiceAsset(id: '41', name: '旧声音'),
      voiceAsset(id: '42', name: '新定制声音'),
    ]);
    await openVoicePage(tester, store);

    await tester.tap(find.text('旧声音'));
    await tester.pump();
    store.selectVoice('42');
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, '确认使用'));
    await tester.pump();

    expect(store.state.draft.voiceId, '42');
  });
}
