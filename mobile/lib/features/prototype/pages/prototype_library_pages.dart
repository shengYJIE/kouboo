import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:just_audio/just_audio.dart';

import '../../auth/auth_provider.dart';
import '../../projects/models/project.dart';
import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import 'prototype_generation_pages.dart';
import 'prototype_production_page.dart';
import 'prototype_resource_preview.dart';

class PrototypeProjectsPage extends ConsumerWidget {
  const PrototypeProjectsPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(prototypeStoreProvider);
    final projects = state.remoteMode ? state.projects : demoProjects();
    return _SimplePage(
      title: '我的项目',
      onRefresh: state.remoteMode
          ? ref.read(prototypeStoreProvider.notifier).loadRemoteLibraries
          : null,
      children: [
        if (state.remoteMode &&
            state.libraryStatus == SyncStatus.syncing &&
            projects.isEmpty)
          const Center(child: CircularProgressIndicator())
        else if (state.remoteMode && state.libraryStatus == SyncStatus.error)
          _LibraryError(
            message: state.libraryError ?? '项目加载失败',
            onRetry:
                ref.read(prototypeStoreProvider.notifier).loadRemoteLibraries,
          ),
        if (projects.isEmpty &&
            state.libraryStatus != SyncStatus.error &&
            state.libraryStatus != SyncStatus.syncing)
          const _LibraryEmpty(icon: Icons.video_library_outlined, text: '还没有项目')
        else if (projects.isNotEmpty)
          GridView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 2,
              crossAxisSpacing: 12,
              mainAxisSpacing: 12,
              childAspectRatio: 0.48,
            ),
            itemCount: projects.length,
            itemBuilder: (context, index) => _ProjectCard(
              project: projects[index],
              onTap: state.remoteMode &&
                      (projects[index].status == ProjectStatus.completed ||
                          state.syncStatus != SyncStatus.syncing)
                  ? () => _openProject(context, ref, projects[index])
                  : null,
            ),
          ),
      ],
    );
  }

  Future<void> _openProject(
    BuildContext context,
    WidgetRef ref,
    PrototypeProjectSummary project,
  ) async {
    if (project.status == ProjectStatus.completed) {
      if (project.outputAssetId == null) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('成品资源不存在')),
        );
        return;
      }
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => PrototypeResultPage(
            outputAssetId: project.outputAssetId,
            projectTitle: project.title,
          ),
        ),
      );
      return;
    }
    final opened = await ref
        .read(prototypeStoreProvider.notifier)
        .openRemoteProject(project.id);
    if (!context.mounted) return;
    if (!opened) {
      final message = ref.read(prototypeStoreProvider).syncError ?? '项目加载失败';
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(message)));
      return;
    }
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => const PrototypeProductionPage(),
      ),
    );
  }
}

class _ProjectCard extends StatelessWidget {
  const _ProjectCard({required this.project, required this.onTap});

  final PrototypeProjectSummary project;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final statusLabel = switch (project.status) {
      ProjectStatus.draft => '草稿',
      ProjectStatus.processing => '生成中',
      ProjectStatus.completed => '已完成',
      ProjectStatus.failed => '失败',
    };
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child:
            Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(
            child: Stack(fit: StackFit.expand, children: [
              if (project.coverUrl != null)
                Image.network(
                  project.coverUrl!,
                  key: Key('project-cover-${project.id}'),
                  fit: BoxFit.cover,
                  errorBuilder: (_, __, ___) =>
                      const ColoredBox(color: Color(0xFF242424)),
                )
              else
                const ColoredBox(color: Color(0xFF242424)),
              Positioned(
                left: 8,
                top: 8,
                child: Chip(label: Text(statusLabel)),
              ),
              if (project.status == ProjectStatus.processing &&
                  project.progress != null)
                Center(
                    child: Text('${project.progress}%',
                        style: const TextStyle(fontSize: 22))),
              if (project.status == ProjectStatus.completed)
                const Center(
                    child: CircleAvatar(child: Icon(Icons.play_arrow_rounded))),
            ]),
          ),
          Padding(
            padding: const EdgeInsets.all(10),
            child:
                Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(project.title, maxLines: 2, overflow: TextOverflow.ellipsis),
              const SizedBox(height: 4),
              Text(_date(project.updatedAt),
                  style: Theme.of(context).textTheme.bodySmall),
            ]),
          ),
        ]),
      ),
    );
  }

  static String _date(DateTime value) =>
      '${value.year.toString().padLeft(4, '0')}-${value.month.toString().padLeft(2, '0')}-${value.day.toString().padLeft(2, '0')}';
}

enum _ResourceCategory { audio, avatar, material }

class PrototypeResourcesPage extends ConsumerStatefulWidget {
  const PrototypeResourcesPage({super.key});

  @override
  ConsumerState<PrototypeResourcesPage> createState() =>
      _PrototypeResourcesPageState();
}

class _PrototypeResourcesPageState
    extends ConsumerState<PrototypeResourcesPage> {
  _ResourceCategory _category = _ResourceCategory.audio;
  final AudioPlayer _player = AudioPlayer();
  String? _playingId;

  @override
  void dispose() {
    _player.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(prototypeStoreProvider);
    final assets = state.remoteMode ? state.assets : demoAssets();
    final visible = assets
        .where(
          (asset) => switch (_category) {
            _ResourceCategory.audio => asset.kind == PrototypeAssetKind.voice,
            _ResourceCategory.avatar => asset.kind == PrototypeAssetKind.avatar,
            _ResourceCategory.material =>
              asset.kind == PrototypeAssetKind.image ||
                  asset.kind == PrototypeAssetKind.video,
          },
        )
        .toList();
    return _SimplePage(
      title: '我的资源',
      onRefresh: state.remoteMode
          ? ref.read(prototypeStoreProvider.notifier).loadRemoteLibraries
          : null,
      children: [
        SegmentedButton<_ResourceCategory>(
          segments: const [
            ButtonSegment(value: _ResourceCategory.audio, label: Text('音频')),
            ButtonSegment(value: _ResourceCategory.avatar, label: Text('数字人')),
            ButtonSegment(value: _ResourceCategory.material, label: Text('素材')),
          ],
          selected: {_category},
          onSelectionChanged: (value) =>
              setState(() => _category = value.single),
        ),
        const SizedBox(height: 12),
        if (_category == _ResourceCategory.material)
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton.tonalIcon(
              onPressed: state.remoteMode ? _pickMaterial : null,
              icon: const Icon(Icons.add_photo_alternate_outlined),
              label: const Text('上传素材'),
            ),
          ),
        if (state.remoteMode &&
            state.libraryStatus == SyncStatus.syncing &&
            visible.isEmpty)
          const Center(child: CircularProgressIndicator())
        else if (state.remoteMode && state.libraryStatus == SyncStatus.error)
          _LibraryError(
            message: state.libraryError ?? '资源加载失败',
            onRetry:
                ref.read(prototypeStoreProvider.notifier).loadRemoteLibraries,
          ),
        if (visible.isEmpty &&
            state.libraryStatus != SyncStatus.error &&
            state.libraryStatus != SyncStatus.syncing)
          const _LibraryEmpty(icon: Icons.folder_outlined, text: '还没有资源')
        else if (visible.isNotEmpty && _category == _ResourceCategory.audio)
          ListView.builder(
            key: const Key('resource-audio-list'),
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: visible.length,
            itemBuilder: (_, index) {
              final asset = visible[index];
              return Card(
                child: ListTile(
                  title: Text(_label(asset, '音频')),
                  subtitle: Text(
                    asset.librarySequence == null
                        ? asset.description
                        : asset.name,
                  ),
                  trailing: IconButton(
                    icon: Icon(
                      _playingId == asset.id
                          ? Icons.stop_circle_outlined
                          : Icons.play_circle_outline,
                    ),
                    onPressed: () => _toggleAudio(asset),
                  ),
                ),
              );
            },
          )
        else if (visible.isNotEmpty)
          GridView.builder(
            key: const Key('resource-grid'),
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 2,
              crossAxisSpacing: 12,
              mainAxisSpacing: 12,
              childAspectRatio: 0.72,
            ),
            itemCount: visible.length,
            itemBuilder: (_, index) => _resourceCard(visible[index]),
          ),
      ],
    );
  }

  Widget _resourceCard(PrototypeAsset asset) {
    final category = _category == _ResourceCategory.avatar ? '数字人' : '素材';
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => showPrototypeResourcePreview(
          context,
          mimeType: asset.mimeType,
          resolveUrl: () => ref
              .read(prototypeStoreProvider.notifier)
              .resolveAssetUrl(asset.id),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(
              child: asset.thumbnailUrl == null
                  ? ColoredBox(
                      color: const Color(0xFF242424),
                      child: Icon(
                        asset.kind == PrototypeAssetKind.video
                            ? Icons.play_circle_outline
                            : Icons.image_outlined,
                        size: 42,
                      ),
                    )
                  : Image.network(
                      asset.thumbnailUrl!,
                      key: Key('resource-thumbnail-${asset.id}'),
                      fit: BoxFit.cover,
                      errorBuilder: (_, __, ___) =>
                          const ColoredBox(color: Color(0xFF242424)),
                    ),
            ),
            Padding(
              padding: const EdgeInsets.all(10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(_label(asset, category)),
                  Text(
                    asset.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _label(PrototypeAsset asset, String category) =>
      asset.librarySequence == null
          ? asset.name
          : '$category ${asset.librarySequence}';

  Future<void> _toggleAudio(PrototypeAsset asset) async {
    try {
      if (_playingId == asset.id) {
        await _player.stop();
        if (mounted) setState(() => _playingId = null);
        return;
      }
      await _player.stop();
      final url = await ref
          .read(prototypeStoreProvider.notifier)
          .resolveAssetUrl(asset.id);
      await _player.setUrl(url);
      await _player.play();
      if (mounted) setState(() => _playingId = asset.id);
    } catch (_) {
      if (!mounted) return;
      setState(() => _playingId = null);
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('资源不可用')));
    }
  }

  Future<void> _pickMaterial() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['jpg', 'jpeg', 'png', 'mp4', 'mov'],
    );
    final path = result?.files.single.path;
    if (path == null) return;
    await ref.read(prototypeStoreProvider.notifier).uploadMaterial(File(path));
  }
}

class _LibraryEmpty extends StatelessWidget {
  const _LibraryEmpty({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 48),
      child: Column(
        children: [
          Icon(icon, size: 48, color: Colors.white38),
          const SizedBox(height: 12),
          Text(text),
        ],
      ),
    );
  }
}

class _LibraryError extends StatelessWidget {
  const _LibraryError({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Text(message),
        const SizedBox(height: 12),
        FilledButton.tonal(onPressed: onRetry, child: const Text('重试')),
      ],
    );
  }
}

class PrototypeProfilePage extends ConsumerWidget {
  const PrototypeProfilePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final remoteMode = ref.watch(
      prototypeStoreProvider.select((state) => state.remoteMode),
    );
    final auth = remoteMode ? ref.watch(authControllerProvider) : null;
    final authenticated = auth?.status == AuthStatus.authenticated;
    return _SimplePage(
      title: '我的',
      children: [
        Card(
          child: ListTile(
            leading: const CircleAvatar(child: Icon(Icons.person_outline)),
            title: Text(authenticated ? auth!.email! : '演示账号'),
            subtitle: Text(authenticated ? 'Kouboo 账号' : '本地视觉预览'),
          ),
        ),
        if (!authenticated)
          const Card(
            child: ListTile(
              leading: Icon(Icons.science_outlined),
              title: Text('视觉原型模式'),
              subtitle: Text('当前使用本地演示数据，不会访问正式服务'),
            ),
          ),
        for (final item in const [
          (Icons.storage_outlined, '缓存管理'),
          (Icons.download_outlined, '下载管理'),
          (Icons.monitor_heart_outlined, '诊断工具'),
          (Icons.info_outline, '关于 Kouboo'),
        ])
          Card(
            child: ListTile(
              leading: Icon(item.$1),
              title: Text(item.$2),
              trailing: const Icon(Icons.chevron_right),
              onTap: () {
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(content: Text('${item.$2}将在后端接入后启用')),
                );
              },
            ),
          ),
        if (authenticated)
          Card(
            child: ListTile(
              leading: const Icon(Icons.logout),
              title: const Text('退出登录'),
              onTap: () => ref.read(authControllerProvider.notifier).logout(),
            ),
          ),
      ],
    );
  }
}

class _SimplePage extends StatelessWidget {
  const _SimplePage({
    required this.title,
    required this.children,
    this.onRefresh,
  });

  final String title;
  final List<Widget> children;
  final Future<void> Function()? onRefresh;

  @override
  Widget build(BuildContext context) {
    final list = ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(16),
      children: [
        Text(title, style: Theme.of(context).textTheme.headlineSmall),
        const SizedBox(height: 16),
        ...children,
      ],
    );
    return SafeArea(
      child: onRefresh == null
          ? list
          : RefreshIndicator(
              onRefresh: onRefresh!,
              child: list,
            ),
    );
  }
}
