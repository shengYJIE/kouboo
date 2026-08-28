import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:video_player/video_player.dart';

import '../../../core/theme/kouboo_theme.dart';
import '../../assets/asset_service.dart';
import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../widgets/prototype_components.dart';

/// 预览启动器：测试可注入以替代真实视频播放。
typedef AvatarPreviewLauncher = Future<void> Function(
  BuildContext context,
  PrototypeAsset asset,
);

class PrototypeAvatarPage extends ConsumerStatefulWidget {
  const PrototypeAvatarPage({super.key, this.previewLauncher});

  final AvatarPreviewLauncher? previewLauncher;

  @override
  ConsumerState<PrototypeAvatarPage> createState() =>
      _PrototypeAvatarPageState();
}

class _PrototypeAvatarPageState extends ConsumerState<PrototypeAvatarPage> {
  String? _selectedId;
  var _selectionTouched = false;
  final _thumbnailRefreshAttempted = <String>{};

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(prototypeStoreProvider);
    final store = ref.read(prototypeStoreProvider.notifier);
    final avatars = state.assets
        .where((asset) => asset.kind == PrototypeAssetKind.avatar)
        .toList();
    final selectedId = _selectionTouched ? _selectedId : state.draft.avatarId;

    return KoubooPageScaffold(
      title: '选择数字人',
      bottomAction: BottomActionButton(
        label: '确认使用',
        onPressed: selectedId == null
            ? null
            : () {
                store.selectAvatar(selectedId);
                Navigator.of(context).pop();
              },
      ),
      body: GridView.count(
        crossAxisCount: 2,
        childAspectRatio: 0.66,
        mainAxisSpacing: 12,
        crossAxisSpacing: 12,
        padding: const EdgeInsets.all(16),
        children: [
          _CreateAvatarCard(onTap: () => _createAvatar(context)),
          for (final avatar in avatars)
            _AvatarCard(
              asset: avatar,
              selected: avatar.id == selectedId,
              onSelect: avatar.isReady
                  ? () => setState(() {
                        _selectionTouched = true;
                        _selectedId = avatar.id;
                      })
                  : null,
              onPreview: avatar.isReady ? () => _preview(avatar) : null,
              onReprepare: avatar.isFailed
                  ? () => store.reprepareAsset(avatar.id)
                  : null,
              onThumbnailError: avatar.thumbnailUrl == null ||
                      !_thumbnailRefreshAttempted.add(avatar.id)
                  ? null
                  : store.loadRemoteLibraries,
            ),
        ],
      ),
    );
  }

  Future<void> _createAvatar(BuildContext context) async {
    final store = ref.read(prototypeStoreProvider.notifier);
    if (store.remoteCoordinator == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('登录后可上传视频创建数字人')),
      );
      return;
    }
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['mp4', 'mov'],
    );
    final path = result?.files.single.path;
    if (path == null || !context.mounted) return;
    await store.uploadAvatar(File(path));
  }

  Future<void> _preview(PrototypeAsset asset) async {
    final launcher = widget.previewLauncher;
    if (launcher != null) {
      await launcher(context, asset);
      return;
    }
    try {
      final url = await ref.read(assetServiceProvider).getDownloadUrl(asset.id);
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (_) => AvatarPreviewDialog(videoUrl: url, name: asset.name),
      );
    } on AssetServiceException catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(error.message)),
      );
    }
  }
}

class _CreateAvatarCard extends StatelessWidget {
  const _CreateAvatarCard({required this.onTap});

  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: const Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.add_circle_outline,
                size: 40, color: KoubooColors.action),
            SizedBox(height: 10),
            Text('创建数字人'),
            SizedBox(height: 4),
            Text(
              '上传一段真人视频',
              style: TextStyle(fontSize: 12, color: Colors.white54),
            ),
          ],
        ),
      ),
    );
  }
}

class _AvatarCard extends StatelessWidget {
  const _AvatarCard({
    required this.asset,
    required this.selected,
    required this.onSelect,
    required this.onPreview,
    required this.onReprepare,
    required this.onThumbnailError,
  });

  final PrototypeAsset asset;
  final bool selected;
  final VoidCallback? onSelect;
  final VoidCallback? onPreview;
  final VoidCallback? onReprepare;
  final VoidCallback? onThumbnailError;

  @override
  Widget build(BuildContext context) {
    final statusLabel = asset.isReady
        ? '就绪'
        : asset.isProcessing
            ? '处理中'
            : '未通过';
    final statusColor = asset.isReady
        ? KoubooColors.action
        : asset.isProcessing
            ? KoubooColors.warning
            : KoubooColors.error;
    return Card(
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: selected ? KoubooColors.action : Colors.transparent,
          width: 2,
        ),
      ),
      child: InkWell(
        onTap: onSelect,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(
              child: Stack(
                fit: StackFit.expand,
                children: [
                  if (asset.thumbnailUrl != null)
                    Image.network(
                      asset.thumbnailUrl!,
                      fit: BoxFit.cover,
                      loadingBuilder: (_, child, progress) => progress == null
                          ? child
                          : const Center(child: CircularProgressIndicator()),
                      errorBuilder: (_, __, ___) {
                        WidgetsBinding.instance.addPostFrameCallback((_) {
                          onThumbnailError?.call();
                        });
                        return const _AvatarCoverFallback();
                      },
                    )
                  else
                    const _AvatarCoverFallback(),
                  if (onPreview != null)
                    Positioned(
                      right: 4,
                      top: 4,
                      child: IconButton.filledTonal(
                        tooltip: '预览',
                        onPressed: onPreview,
                        icon: const Icon(Icons.play_arrow),
                      ),
                    ),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 8, 10, 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    asset.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: 4),
                  Row(
                    children: [
                      if (asset.durationSeconds != null)
                        Text(
                          '${asset.durationSeconds} 秒',
                          style: const TextStyle(
                            fontSize: 12,
                            color: Colors.white54,
                          ),
                        ),
                      const Spacer(),
                      StatusBadge(label: statusLabel, color: statusColor),
                    ],
                  ),
                  if (asset.isFailed) ...[
                    const SizedBox(height: 6),
                    Text(
                      asset.errorMessage ?? '质检未通过',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12,
                        color: KoubooColors.error,
                      ),
                    ),
                    Align(
                      alignment: Alignment.centerRight,
                      child: TextButton(
                        onPressed: onReprepare,
                        child: const Text('重新检测'),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _AvatarCoverFallback extends StatelessWidget {
  const _AvatarCoverFallback();

  @override
  Widget build(BuildContext context) {
    return Container(
      color: KoubooColors.elevatedSurface,
      alignment: Alignment.center,
      child: const Icon(Icons.person_outline, size: 48),
    );
  }
}

/// 独立预览弹层：单个 VideoPlayerController，关闭时释放。
class AvatarPreviewDialog extends StatefulWidget {
  const AvatarPreviewDialog({
    required this.videoUrl,
    required this.name,
    super.key,
  });

  final String videoUrl;
  final String name;

  @override
  State<AvatarPreviewDialog> createState() => _AvatarPreviewDialogState();
}

class _AvatarPreviewDialogState extends State<AvatarPreviewDialog> {
  late final VideoPlayerController _controller;
  var _initialized = false;

  @override
  void initState() {
    super.initState();
    _controller = VideoPlayerController.networkUrl(Uri.parse(widget.videoUrl))
      ..initialize().then((_) {
        if (!mounted) return;
        setState(() => _initialized = true);
        _controller.play();
      });
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Dialog(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          AspectRatio(
            aspectRatio: 9 / 16,
            child: _initialized
                ? VideoPlayer(_controller)
                : const Center(child: CircularProgressIndicator()),
          ),
          Padding(
            padding: const EdgeInsets.all(12),
            child: Text(widget.name),
          ),
        ],
      ),
    );
  }
}
