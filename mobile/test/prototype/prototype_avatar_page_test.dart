import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/features/assets/asset_service.dart';
import 'package:kouboo/features/assets/models/asset.dart' as remote_asset;
import 'package:kouboo/features/projects/project_service.dart';
import 'package:kouboo/features/prototype/pages/prototype_avatar_page.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';

import '../projects/project_service_test.mocks.dart';
import '../assets/asset_service_test.mocks.dart' show MockDio;

PrototypeAsset avatarAsset({
  String id = '31',
  String name = '数字人 A',
  remote_asset.AssetStatus status = remote_asset.AssetStatus.ready,
  String? thumbnailUrl,
  int? durationSeconds = 12,
  String? errorMessage,
}) {
  return PrototypeAsset(
    id: id,
    name: name,
    kind: PrototypeAssetKind.avatar,
    description: '数字人物',
    status: status,
    thumbnailUrl: thumbnailUrl,
    durationSeconds: durationSeconds,
    errorMessage: errorMessage,
  );
}

Future<void> openAvatarPage(
  WidgetTester tester,
  PrototypeStore store, {
  AvatarPreviewLauncher? previewLauncher,
}) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: MaterialApp(
        home: PrototypeAvatarPage(previewLauncher: previewLauncher),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

PrototypeStore storeWithAvatars(
  List<PrototypeAsset> avatars, {
  RemoteCoordinator? remoteCoordinator,
}) {
  final base = demoPrototypeState();
  return PrototypeStore(
    initialState: base.copyWith(
      remoteMode: true,
      assets: avatars,
      draft: base.draft.copyWith(avatarId: null),
    ),
    remoteCoordinator: remoteCoordinator,
  );
}

void main() {
  testWidgets('avatar card uses the first frame thumbnail URL', (tester) async {
    final store = storeWithAvatars([
      avatarAsset(thumbnailUrl: 'https://cdn.example/avatar-first-frame.jpg'),
    ]);
    await openAvatarPage(tester, store);

    final image = tester.widget<Image>(find.byType(Image));
    expect((image.image as NetworkImage).url,
        'https://cdn.example/avatar-first-frame.jpg');
  });

  testWidgets('create card leads the two-column avatar grid', (tester) async {
    final store = storeWithAvatars([avatarAsset()]);
    await openAvatarPage(tester, store);

    expect(find.text('创建数字人'), findsOneWidget);
    expect(find.text('数字人 A'), findsOneWidget);
    expect(find.text('12 秒'), findsOneWidget);
    expect(find.text('就绪'), findsOneWidget);
  });

  testWidgets('confirm stays disabled until a ready card is selected',
      (tester) async {
    final store = storeWithAvatars([avatarAsset()]);
    await openAvatarPage(tester, store);

    FilledButton confirm() => tester.widget<FilledButton>(
          find.widgetWithText(FilledButton, '确认使用'),
        );
    expect(confirm().onPressed, isNull);

    await tester.ensureVisible(find.text('数字人 A'));
    await tester.tap(find.text('数字人 A'));
    await tester.pump();
    expect(confirm().onPressed, isNotNull);
    expect(store.state.draft.avatarId, isNull);
  });

  testWidgets('processing cards cannot be selected', (tester) async {
    final store = storeWithAvatars([
      avatarAsset(status: remote_asset.AssetStatus.processing),
    ]);
    await openAvatarPage(tester, store);

    expect(find.text('处理中'), findsOneWidget);
    await tester.ensureVisible(find.text('数字人 A'));
    await tester.tap(find.text('数字人 A'), warnIfMissed: false);
    await tester.pump();

    final confirm = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '确认使用'),
    );
    expect(confirm.onPressed, isNull);
  });

  testWidgets('failed cards explain the reason and offer re-preparation',
      (tester) async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/assets/31/prepare',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/31/prepare'),
        data: {'asset_id': 31, 'status': 'processing', 'task_id': 90},
        statusCode: 202,
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/assets/31')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/31'),
        data: {
          'id': 31,
          'owner_user_id': 2,
          'asset_type': 'video',
          'asset_role': 'avatar',
          'filename': 'avatar.mp4',
          's3_key': 'users/2/video/avatar.mp4',
          'mime_type': 'video/mp4',
          'size_bytes': 1024,
          'is_deleted': false,
          'status': 'ready',
          'created_at': '2026-08-10T00:00:00Z',
          'updated_at': '2026-08-10T00:00:00Z',
        },
        statusCode: 200,
      ),
    );
    final store = storeWithAvatars(
      [
        avatarAsset(
          status: remote_asset.AssetStatus.failed,
          errorMessage: '未检测到正脸',
        ),
      ],
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient, uploadDio: MockDio()),
      ),
    );
    await openAvatarPage(tester, store);

    expect(find.text('未检测到正脸'), findsOneWidget);
    expect(find.text('重新检测'), findsOneWidget);

    await tester.ensureVisible(find.text('重新检测'));
    await tester.tap(find.text('重新检测'));
    await tester.pumpAndSettle();

    verify(apiClient.post<Map<String, dynamic>>(
      '/assets/31/prepare',
      data: anyNamed('data'),
    )).called(1);
    expect(store.state.assets.single.status, remote_asset.AssetStatus.ready);
  });

  testWidgets('preview button does not change the selection', (tester) async {
    final store = storeWithAvatars([avatarAsset()]);
    PrototypeAsset? previewed;
    await openAvatarPage(
      tester,
      store,
      previewLauncher: (context, asset) async => previewed = asset,
    );

    await tester.tap(find.byTooltip('预览'));
    await tester.pumpAndSettle();

    expect(previewed?.id, '31');
    final confirm = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '确认使用'),
    );
    expect(confirm.onPressed, isNull);
    expect(store.state.draft.avatarId, isNull);
  });

  testWidgets('confirm keeps the avatar id and returns to production',
      (tester) async {
    final store = storeWithAvatars([avatarAsset()]);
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
                  builder: (_) => const PrototypeAvatarPage(),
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

    await tester.ensureVisible(find.text('数字人 A'));
    await tester.tap(find.text('数字人 A'));
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, '确认使用'));
    await tester.pumpAndSettle();

    expect(store.state.draft.avatarId, '31');
    expect(find.text('确认使用'), findsNothing);
  });
}
