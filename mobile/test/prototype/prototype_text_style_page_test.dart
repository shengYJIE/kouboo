import 'dart:async';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kouboo/features/assets/asset_service.dart';
import 'package:kouboo/features/projects/models/project.dart'
    show ProjectStatus;
import 'package:kouboo/features/projects/project_service.dart';
import 'package:kouboo/features/prototype/pages/prototype_text_style_page.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';
import 'package:kouboo/features/prototype/prototype_text_styles.dart';
import 'package:kouboo/features/prototype/widgets/prototype_text_previews.dart';
import 'package:mockito/mockito.dart';

import '../projects/project_service_test.mocks.dart';

Future<void> pumpEditor(
  WidgetTester tester,
  PrototypeStore store,
  TextStyleKind kind, {
  PreviewImageProviderBuilder? imageProviderBuilder,
}) {
  return tester.pumpWidget(
    ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: MaterialApp(
        home: PrototypeTextStylePage(
          kind: kind,
          imageProviderBuilder: imageProviderBuilder,
        ),
      ),
    ),
  );
}

void main() {
  testWidgets('six template cards share the main preview image provider',
      (tester) async {
    final image = MemoryImage(Uint8List.fromList(const <int>[1, 2, 3]));
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        draft: base.draft.copyWith(avatarId: '31'),
        assets: const [
          PrototypeAsset(
            id: '31',
            name: '数字人 31',
            kind: PrototypeAssetKind.avatar,
            description: '数字人物',
            thumbnailUrl: 'https://cdn.example/avatar-31.jpg',
          ),
        ],
      ),
    );
    await pumpEditor(
      tester,
      store,
      TextStyleKind.subtitle,
      imageProviderBuilder: (_) => image,
    );
    await tester.pump();

    final previews = tester
        .widgetList<DynamicSubtitlePreview>(
          find.byType(DynamicSubtitlePreview),
        )
        .toList();
    expect(previews, hasLength(7));
    expect(
      previews.every((preview) => identical(preview.thumbnail, image)),
      isTrue,
    );
    for (final template in prototypeSubtitleTemplates) {
      expect(
        find.byKey(ValueKey('subtitle-template-${template.id}')),
        findsOneWidget,
      );
    }
  });

  testWidgets('text color updates the live preview before save',
      (tester) async {
    final titleStore = PrototypeStore(initialState: demoPrototypeState());
    await pumpEditor(tester, titleStore, TextStyleKind.title);
    final coverColor = find.byKey(const ValueKey('cover-color-4294921566'));
    tester.widget<InkWell>(coverColor).onTap!();
    await tester.pump();
    expect(
      tester
          .widget<CoverTitlePreview>(find.byType(CoverTitlePreview))
          .colorValue,
      0xFFFF4D5E,
    );

    final subtitleStore = PrototypeStore(initialState: demoPrototypeState());
    await pumpEditor(tester, subtitleStore, TextStyleKind.subtitle);
    final subtitleColor =
        find.byKey(const ValueKey('subtitle-color-4294921566'));
    tester.widget<InkWell>(subtitleColor).onTap!();
    await tester.pump();
    expect(
      tester
          .widget<DynamicSubtitlePreview>(
            find.byKey(const Key('subtitle-main-preview')),
          )
          .colorValue,
      0xFFFF4D5E,
    );
  });

  testWidgets('editor uses selected avatar thumbnail instead of project cover',
      (tester) async {
    final base = demoPrototypeState();
    final state = base.copyWith(
      projectId: 7,
      projects: [
        PrototypeProjectSummary(
          id: '7',
          title: '旧项目',
          status: ProjectStatus.draft,
          updatedAt: DateTime.utc(2026, 8, 19),
          coverUrl: 'https://cdn.example/old-project-cover.jpg',
        ),
      ],
      draft: base.draft.copyWith(avatarId: '31'),
      assets: const [
        PrototypeAsset(
          id: '31',
          name: '当前数字人',
          kind: PrototypeAssetKind.avatar,
          description: '数字人物',
          thumbnailUrl: 'https://cdn.example/current-avatar.jpg',
        ),
      ],
    );
    final store = PrototypeStore(initialState: state);
    await pumpEditor(tester, store, TextStyleKind.title);
    await tester.pump();

    final preview = tester.widget<CoverTitlePreview>(
      find.byType(CoverTitlePreview),
    );
    expect(
      (preview.thumbnail as NetworkImage).url,
      'https://cdn.example/current-avatar.jpg',
    );
  });

  testWidgets('missing avatar loads libraries once', (tester) async {
    final apiClient = MockApiClient();
    when(apiClient.get<List<dynamic>>('/projects')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        data: const [],
      ),
    );
    when(apiClient.get<List<dynamic>>('/assets')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        data: const [
          {
            'id': 31,
            'filename': 'avatar-31.mp4',
            'asset_type': 'video',
            'asset_role': 'avatar',
            'mime_type': 'video/mp4',
            'status': 'ready',
            'thumbnail_url': 'https://cdn.example/avatar-31.jpg',
            'created_at': '2026-08-19T00:00:00Z',
            'updated_at': '2026-08-19T00:00:00Z',
          },
        ],
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [],
        draft: base.draft.copyWith(avatarId: '31'),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );
    await pumpEditor(tester, store, TextStyleKind.title);
    await tester.pumpAndSettle();

    verify(apiClient.get<List<dynamic>>('/assets')).called(1);
    final preview = tester.widget<CoverTitlePreview>(
      find.byType(CoverTitlePreview),
    );
    expect(
      (preview.thumbnail as NetworkImage).url,
      'https://cdn.example/avatar-31.jpg',
    );
  });

  testWidgets('broken thumbnail refreshes once then exposes retry',
      (tester) async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/assets/31')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/31'),
        data: const {
          'id': 31,
          'filename': 'avatar-31.mp4',
          'asset_type': 'video',
          'asset_role': 'avatar',
          'mime_type': 'video/mp4',
          'status': 'ready',
          'thumbnail_url': 'https://cdn.example/avatar-31-new.jpg',
          'created_at': '2026-08-19T00:00:00Z',
          'updated_at': '2026-08-19T00:00:00Z',
        },
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        draft: base.draft.copyWith(avatarId: '31'),
        assets: const [
          PrototypeAsset(
            id: '31',
            name: '数字人 31',
            kind: PrototypeAssetKind.avatar,
            description: '数字人物',
            thumbnailUrl: 'https://cdn.example/avatar-31-expired.jpg',
          ),
        ],
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );
    await pumpEditor(tester, store, TextStyleKind.title);
    await tester.pump();
    var preview = tester.widget<CoverTitlePreview>(
      find.byType(CoverTitlePreview),
    );
    preview.onThumbnailError?.call();
    await tester.pumpAndSettle();
    preview = tester.widget<CoverTitlePreview>(find.byType(CoverTitlePreview));
    preview.onThumbnailError?.call();
    await tester.pump();

    verify(apiClient.get<Map<String, dynamic>>('/assets/31')).called(1);
    expect(find.byKey(const Key('avatar-thumbnail-retry')), findsOneWidget);
  });

  testWidgets('late refresh for old avatar cannot replace current avatar',
      (tester) async {
    final apiClient = MockApiClient();
    final oldRefresh = Completer<Response<Map<String, dynamic>>>();
    when(apiClient.get<Map<String, dynamic>>('/assets/31'))
        .thenAnswer((_) => oldRefresh.future);
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        draft: base.draft.copyWith(avatarId: '31'),
        assets: const [
          PrototypeAsset(
            id: '31',
            name: '数字人 31',
            kind: PrototypeAssetKind.avatar,
            description: '数字人物',
            thumbnailUrl: 'https://cdn.example/avatar-31-expired.jpg',
          ),
          PrototypeAsset(
            id: '32',
            name: '数字人 32',
            kind: PrototypeAssetKind.avatar,
            description: '数字人物',
            thumbnailUrl: 'https://cdn.example/avatar-32.jpg',
          ),
        ],
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );
    await pumpEditor(tester, store, TextStyleKind.title);
    await tester.pump();
    tester
        .widget<CoverTitlePreview>(find.byType(CoverTitlePreview))
        .onThumbnailError
        ?.call();
    store.selectAvatar('32');
    await tester.pump();
    oldRefresh.complete(
      Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/31'),
        data: const {
          'id': 31,
          'filename': 'avatar-31.mp4',
          'asset_type': 'video',
          'asset_role': 'avatar',
          'mime_type': 'video/mp4',
          'status': 'ready',
          'thumbnail_url': 'https://cdn.example/avatar-31-new.jpg',
          'created_at': '2026-08-19T00:00:00Z',
          'updated_at': '2026-08-19T00:00:00Z',
        },
      ),
    );
    await tester.pumpAndSettle();

    final preview = tester.widget<CoverTitlePreview>(
      find.byType(CoverTitlePreview),
    );
    expect(
      (preview.thumbnail as NetworkImage).url,
      'https://cdn.example/avatar-32.jpg',
    );
  });

  testWidgets('cover editor saves synchronized title font size and color',
      (tester) async {
    final store = PrototypeStore(initialState: demoPrototypeState());
    await pumpEditor(tester, store, TextStyleKind.title);

    expect(find.byType(CoverTitlePreview), findsOneWidget);
    await tester.enterText(
      find.byKey(const Key('cover-title-input')),
      '三个实用技巧',
    );
    await tester.drag(find.byType(ListView), const Offset(0, -260));
    await tester.pumpAndSettle();
    final serifFont = find.byKey(const ValueKey('cover-font-Noto Serif SC'));
    await tester.tap(serifFont);
    await tester.tap(find.byKey(const Key('cover-custom-color')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('color-preset-ffffe044')));
    await tester.tap(find.text('确定'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('text-style-save')));
    await tester.pump();

    expect(store.state.draft.title, '三个实用技巧');
    expect(store.state.draft.cover.title, '三个实用技巧');
    expect(store.state.draft.cover.fontFamily, 'Noto Serif SC');
    expect(store.state.draft.cover.colorValue, 0xFFFFE044);
  });

  testWidgets('subtitle editor shows six dynamic templates and legacy card',
      (tester) async {
    final store = PrototypeStore(initialState: demoPrototypeState());
    await pumpEditor(tester, store, TextStyleKind.subtitle);

    expect(find.byType(DynamicSubtitlePreview), findsNWidgets(7));
    for (final template in prototypeSubtitleTemplates) {
      expect(
        find.byKey(ValueKey('subtitle-template-${template.id}')),
        findsOneWidget,
      );
    }
    expect(find.byKey(const Key('subtitle-legacy-template')), findsOneWidget);

    await tester.drag(find.byType(ListView), const Offset(0, -220));
    await tester.pump(const Duration(milliseconds: 300));
    final yellow =
        find.byKey(const ValueKey('subtitle-template-yellow_bounce'));
    await tester.tap(yellow);
    final topPosition = find.byKey(const ValueKey('subtitle-position-top'));
    await tester.ensureVisible(topPosition);
    await tester.pump(const Duration(milliseconds: 300));
    await tester.tap(topPosition);
    await tester.tap(find.byKey(const Key('text-style-save')));
    await tester.pump();

    expect(store.state.draft.subtitle.template, 'yellow_bounce');
    expect(store.state.draft.subtitle.position, 'top');
    expect(store.state.draft.subtitle.colorValue, 0xFFFFE044);
  });

  testWidgets('legacy subtitle label sits above a left-aligned template list',
      (tester) async {
    final store = PrototypeStore(initialState: demoPrototypeState());
    await pumpEditor(tester, store, TextStyleKind.subtitle);

    final legacyRect = tester.getRect(
      find.byKey(const Key('subtitle-legacy-template')),
    );
    final firstTemplateRect = tester.getRect(
      find.byKey(const ValueKey('subtitle-template-simple_fade')),
    );
    final listRect = tester.getRect(find.byType(ListView));

    expect(legacyRect.bottom, lessThan(firstTemplateRect.top));
    expect(firstTemplateRect.left, closeTo(listRect.left + 16, .5));
  });

  testWidgets('saving an old subtitle does not upgrade its template id',
      (tester) async {
    final store = PrototypeStore(initialState: demoPrototypeState());
    await pumpEditor(tester, store, TextStyleKind.subtitle);

    await tester.tap(find.byKey(const Key('text-style-save')));
    await tester.pump();

    expect(store.state.draft.subtitle.template, 'simple_white');
  });

  testWidgets('remote save failure keeps the cover editor and local edits',
      (tester) async {
    final apiClient = MockApiClient();
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects',
        data: anyNamed('data'),
      ),
    ).thenThrow(StateError('backend unavailable'));
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(remoteMode: true),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );
    await pumpEditor(tester, store, TextStyleKind.title);

    await tester.enterText(
      find.byKey(const Key('cover-title-input')),
      '保留的标题',
    );
    await tester.tap(find.byKey(const Key('text-style-save')));
    await tester.pumpAndSettle();

    expect(find.byType(PrototypeTextStylePage), findsOneWidget);
    expect(store.state.draft.title, '保留的标题');
    expect(store.state.syncStatus, SyncStatus.error);
  });

  testWidgets(
      'font size color and position update before save and survive error',
      (tester) async {
    final apiClient = MockApiClient();
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects',
        data: anyNamed('data'),
      ),
    ).thenThrow(StateError('backend unavailable'));
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(remoteMode: true),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );
    await pumpEditor(tester, store, TextStyleKind.title);
    tester
        .widget<ChoiceChip>(
          find.byKey(const ValueKey('cover-font-Noto Serif SC')),
        )
        .onSelected!(true);
    tester
        .widget<Slider>(find.byKey(const Key('cover-size-slider')))
        .onChanged!(96);
    tester
        .widget<InkWell>(
          find.byKey(const ValueKey('cover-color-4294959172')),
        )
        .onTap!();
    await tester.pump();
    await tester.drag(
      find.byKey(const Key('cover-title-drag-target')),
      const Offset(0, 30),
    );
    await tester.pump();
    await tester.tap(find.byKey(const Key('text-style-save')));
    await tester.pumpAndSettle();

    final preview = tester.widget<CoverTitlePreview>(
      find.byType(CoverTitlePreview),
    );
    expect(find.byType(PrototypeTextStylePage), findsOneWidget);
    expect(preview.fontFamily, 'Noto Serif SC');
    expect(preview.fontSize, 96);
    expect(preview.colorValue, 0xFFFFE044);
    expect(preview.yNormalized, isNot(.18));
  });
}
