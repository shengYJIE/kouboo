import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:share_plus/share_plus.dart';
import 'package:video_player/video_player.dart';

import '../../../core/theme/kouboo_theme.dart';
import '../../../core/media/device_video_saver.dart';
import '../../assets/asset_service.dart';
import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../widgets/prototype_components.dart';

class PrototypeGenerationPage extends ConsumerStatefulWidget {
  const PrototypeGenerationPage({super.key});

  @override
  ConsumerState<PrototypeGenerationPage> createState() =>
      _PrototypeGenerationPageState();
}

class _PrototypeGenerationPageState
    extends ConsumerState<PrototypeGenerationPage> {
  var _openedResult = false;
  late final AppLifecycleListener _lifecycleListener;
  late final PrototypeStore _store;

  @override
  void initState() {
    super.initState();
    _store = ref.read(prototypeStoreProvider.notifier);
    _store.attachGenerationView();
    _lifecycleListener = AppLifecycleListener(
      onStateChange: (state) => _store.setGenerationForeground(
        state == AppLifecycleState.resumed,
      ),
    );
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _store.startConfiguredGeneration();
    });
  }

  @override
  void dispose() {
    _lifecycleListener.dispose();
    _store.detachGenerationView();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final generation =
        ref.watch(prototypeStoreProvider.select((value) => value.generation));
    ref.listen<GenerationStatus>(
        prototypeStoreProvider.select((value) => value.generation.status),
        (previous, next) {
      if (next == GenerationStatus.completed && !_openedResult) {
        if (!mounted) return;
        _openedResult = true;
        final outputAssetId =
            ref.read(prototypeStoreProvider).generation.outputAssetId;
        Navigator.of(context).pushReplacement(MaterialPageRoute<void>(
            builder: (_) => PrototypeResultPage(
                  outputAssetId: outputAssetId,
                )));
      }
    });
    final failed = generation.status == GenerationStatus.failed;
    final cancelled = generation.status == GenerationStatus.cancelled;
    return KoubooPageScaffold(
      title: '生成进度',
      body: Padding(
        padding: const EdgeInsets.all(24),
        child:
            Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Spacer(),
          Center(
              child: SizedBox(
                  width: 150,
                  height: 150,
                  child: Stack(alignment: Alignment.center, children: [
                    TweenAnimationBuilder<double>(
                      tween: Tween<double>(end: generation.progress / 100),
                      duration: MediaQuery.of(context).disableAnimations
                          ? Duration.zero
                          : const Duration(milliseconds: 160),
                      builder: (context, value, child) =>
                          CircularProgressIndicator(
                        value: value,
                        strokeWidth: 10,
                      ),
                    ),
                    Text('${generation.progress}%',
                        style: Theme.of(context).textTheme.headlineMedium)
                  ]))),
          const SizedBox(height: 24),
          Text(
              failed
                  ? '生成遇到问题'
                  : cancelled
                      ? '生成已取消'
                      : '正在生成',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.headlineSmall),
          const SizedBox(height: 8),
          if (generation.queuePosition case final position?) ...[
            Text('当前第 $position 位', textAlign: TextAlign.center),
            Text('前方 ${generation.aheadCount ?? position - 1} 个任务',
                textAlign: TextAlign.center),
            Text(
              generation.estimatedWaitSeconds == null
                  ? '正在估算'
                  : '预计等待 ${generation.estimatedWaitSeconds} 秒',
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
          ],
          Flexible(
            child: ConstrainedBox(
              key: const Key('generation-error-scroll'),
              constraints: const BoxConstraints(maxHeight: 220),
              child: SingleChildScrollView(
                child: Text(
                  generation.stage,
                  textAlign: TextAlign.center,
                  softWrap: true,
                  style: const TextStyle(color: Colors.white70),
                ),
              ),
            ),
          ),
          const SizedBox(height: 28),
          const _GenerationStages(),
          const Spacer(),
          if (failed || cancelled)
            FilledButton(
                onPressed: () =>
                    ref.read(prototypeStoreProvider.notifier).retryGeneration(),
                child: const Text('重新生成'))
          else
            OutlinedButton(
                onPressed: () => ref
                    .read(prototypeStoreProvider.notifier)
                    .cancelGeneration(),
                child: const Text('取消生成')),
          const SizedBox(height: 8),
          const Text('退出页面不会取消任务',
              textAlign: TextAlign.center,
              style: TextStyle(color: Colors.white54)),
        ]),
      ),
    );
  }
}

class _GenerationStages extends ConsumerWidget {
  const _GenerationStages();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final progress = ref.watch(
        prototypeStoreProvider.select((value) => value.generation.progress));
    const stages = ['语音合成', '口型同步', '画面合成', '字幕封面', '成品完成'];
    const completionThresholds = [30, 70, 85, 99, 100];
    return Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
      for (var index = 0; index < stages.length; index++)
        Expanded(
            child: Column(children: [
          Icon(
              progress >= completionThresholds[index]
                  ? Icons.check_circle
                  : Icons.radio_button_unchecked,
              color: progress >= completionThresholds[index]
                  ? KoubooColors.action
                  : Colors.white30),
          const SizedBox(height: 6),
          Text(stages[index],
              textAlign: TextAlign.center, style: const TextStyle(fontSize: 11))
        ]))
    ]);
  }
}

String formatResultDuration(int? durationMs) {
  if (durationMs == null) return '\u65f6\u957f\u5f85\u68c0\u6d4b';
  final seconds = durationMs / 1000;
  final value = seconds == seconds.roundToDouble()
      ? seconds.toStringAsFixed(0)
      : seconds.toStringAsFixed(1);
  return '$value \u79d2';
}

class PrototypeResultPage extends ConsumerStatefulWidget {
  const PrototypeResultPage({
    required this.outputAssetId,
    this.projectTitle,
    super.key,
  });

  final int? outputAssetId;
  final String? projectTitle;

  @override
  ConsumerState<PrototypeResultPage> createState() =>
      _PrototypeResultPageState();
}

class _PrototypeResultPageState extends ConsumerState<PrototypeResultPage> {
  File? _downloadedFile;
  var _downloading = false;
  var _progress = 0;
  VideoPlayerController? _videoController;
  var _videoLoading = false;
  String? _videoError;

  @override
  void dispose() {
    _videoController?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(prototypeStoreProvider);
    final draft = state.draft;
    final remote = state.remoteMode;
    final historicalResult = widget.projectTitle != null;
    final detectedDurationMs = _videoController?.value.isInitialized == true
        ? _videoController!.value.duration.inMilliseconds
        : null;
    final durationLabel = formatResultDuration(
      historicalResult
          ? detectedDurationMs
          : state.generation.durationMs ?? detectedDurationMs,
    );
    return KoubooPageScaffold(
      title: '成品预览',
      body: ListView(padding: const EdgeInsets.all(16), children: [
        MockPreview(
          label: remote ? '成品视频已生成' : '本地成品占位预览',
          child: remote
              ? _remoteVideo()
              : const Icon(Icons.play_circle_fill, size: 84),
        ),
        const SizedBox(height: 16),
        Text(
          widget.projectTitle ?? draft.title,
          style: Theme.of(context).textTheme.titleLarge,
        ),
        const SizedBox(height: 8),
        Row(children: [
          StatusBadge(label: durationLabel, color: KoubooColors.action),
          const SizedBox(width: 8),
          const StatusBadge(label: '1080 × 1920', color: KoubooColors.warning)
        ]),
        const SizedBox(height: 20),
        FilledButton.icon(
            onPressed: _downloading
                ? null
                : remote && widget.outputAssetId != null
                    ? _download
                    : () => _offlineNotice(context),
            icon: const Icon(Icons.download_outlined),
            label: Text(
              _downloading ? '下载中 $_progress%' : '保存到设备',
            )),
        const SizedBox(height: 8),
        OutlinedButton.icon(
            onPressed: _downloading
                ? null
                : remote && widget.outputAssetId != null
                    ? _share
                    : () => _offlineNotice(context),
            icon: const Icon(Icons.share_outlined),
            label: const Text('分享视频')),
        if (!historicalResult)
          TextButton.icon(
              onPressed: () {
                ref.read(prototypeStoreProvider.notifier).duplicateProject();
                Navigator.of(context).pop();
              },
              icon: const Icon(Icons.copy_outlined),
              label: const Text('复制项目')),
      ]),
    );
  }

  Widget _remoteVideo() {
    if (widget.outputAssetId == null) {
      return const Text('成品资源不存在或已过期');
    }
    final controller = _videoController;
    if (controller != null && controller.value.isInitialized) {
      return Stack(alignment: Alignment.center, children: [
        AspectRatio(
          aspectRatio: controller.value.aspectRatio,
          child: VideoPlayer(controller),
        ),
        IconButton.filled(
          key: const Key('remote-video-play'),
          onPressed: () {
            controller.value.isPlaying ? controller.pause() : controller.play();
            setState(() {});
          },
          icon: Icon(
            controller.value.isPlaying ? Icons.pause : Icons.play_arrow,
          ),
        ),
      ]);
    }
    return Column(mainAxisSize: MainAxisSize.min, children: [
      IconButton(
        key: const Key('remote-video-play'),
        onPressed: _videoLoading ? null : _loadVideo,
        icon: _videoLoading
            ? const CircularProgressIndicator()
            : const Icon(Icons.play_circle_fill, size: 84),
      ),
      if (_videoError != null) Text(_videoError!),
    ]);
  }

  Future<void> _loadVideo() async {
    setState(() {
      _videoLoading = true;
      _videoError = null;
    });
    for (var attempt = 0; attempt < 2; attempt++) {
      VideoPlayerController? controller;
      try {
        final outputAssetId = widget.outputAssetId;
        if (outputAssetId == null) throw StateError('output asset missing');
        final url = await ref
            .read(assetServiceProvider)
            .getDownloadUrl(outputAssetId.toString());
        controller = VideoPlayerController.networkUrl(Uri.parse(url));
        await controller.initialize();
        await controller.play();
        if (!mounted) {
          await controller.dispose();
          return;
        }
        await _videoController?.dispose();
        setState(() {
          _videoController = controller;
          _videoLoading = false;
        });
        return;
      } catch (_) {
        await controller?.dispose();
      }
    }
    if (mounted) {
      setState(() {
        _videoLoading = false;
        _videoError = '成品播放失败，请重试';
      });
    }
  }

  Future<File?> _ensureDownloaded() async {
    if (_downloadedFile case final file? when file.existsSync()) return file;
    final outputAssetId = widget.outputAssetId;
    if (outputAssetId == null) {
      _showError('成品资源不存在或已过期，请重新生成');
      return null;
    }
    setState(() {
      _downloading = true;
      _progress = 0;
    });
    try {
      final file = await ref.read(assetServiceProvider).downloadOutputAsset(
        outputAssetId.toString(),
        onProgress: (received, total) {
          if (!mounted || total <= 0) return;
          setState(() => _progress = (received * 100 / total).round());
        },
      );
      _downloadedFile = file;
      return file;
    } on AssetServiceException catch (error) {
      _showError(error.message);
      return null;
    } catch (_) {
      _showError('成品下载失败，请检查网络后重试');
      return null;
    } finally {
      if (mounted) setState(() => _downloading = false);
    }
  }

  Future<void> _download() async {
    final file = await _ensureDownloaded();
    if (file != null && mounted) {
      try {
        if (Platform.isAndroid) await DeviceVideoSaver.save(file.path);
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('已保存到相册')),
          );
        }
      } catch (_) {
        _showError('保存到相册失败，请重试');
      }
    }
  }

  Future<void> _share() async {
    final file = await _ensureDownloaded();
    if (file == null) return;
    await Share.shareXFiles(
      [XFile(file.path, mimeType: 'video/mp4')],
      subject: ref.read(prototypeStoreProvider).draft.title,
    );
  }

  void _showError(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(message)),
    );
  }

  void _offlineNotice(BuildContext context) {
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('这是视觉原型，后端接入后启用此功能')));
  }
}
