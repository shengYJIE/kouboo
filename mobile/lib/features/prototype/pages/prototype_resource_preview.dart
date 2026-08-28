import 'package:flutter/material.dart';
import 'package:video_player/video_player.dart';

class PrototypeResourcePreview extends StatefulWidget {
  const PrototypeResourcePreview({
    required this.mimeType,
    required this.resolveUrl,
    super.key,
  });

  final String mimeType;
  final Future<String> Function() resolveUrl;

  @override
  State<PrototypeResourcePreview> createState() =>
      _PrototypeResourcePreviewState();
}

class _PrototypeResourcePreviewState extends State<PrototypeResourcePreview> {
  String? _url;
  bool _unavailable = false;
  int _attempts = 0;
  VideoPlayerController? _controller;

  bool get _isVideo => widget.mimeType.startsWith('video/');

  @override
  void initState() {
    super.initState();
    _resolve();
  }

  Future<void> _resolve() async {
    if (_attempts >= 2) {
      if (mounted) setState(() => _unavailable = true);
      return;
    }
    _attempts++;
    VideoPlayerController? candidate;
    try {
      final url = await widget.resolveUrl();
      if (!mounted) return;
      if (_isVideo) {
        candidate = VideoPlayerController.networkUrl(Uri.parse(url));
        await candidate.initialize();
        if (!mounted) {
          await candidate.dispose();
          return;
        }
        await _controller?.dispose();
        setState(() {
          _controller = candidate;
          _url = url;
        });
        candidate = null;
      } else {
        setState(() => _url = url);
      }
    } catch (_) {
      await candidate?.dispose();
      await _resolve();
    }
  }

  void _imageFailed() {
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted || _unavailable) return;
      setState(() => _url = null);
      await _resolve();
    });
  }

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_unavailable) return const Center(child: Text('资源不可用'));
    final url = _url;
    if (url == null) return const Center(child: CircularProgressIndicator());
    if (!_isVideo) {
      return InteractiveViewer(
        child: Image.network(
          url,
          fit: BoxFit.contain,
          errorBuilder: (_, __, ___) {
            _imageFailed();
            return const Center(child: CircularProgressIndicator());
          },
        ),
      );
    }
    final controller = _controller!;
    return GestureDetector(
      onTap: () => setState(() {
        controller.value.isPlaying ? controller.pause() : controller.play();
      }),
      child: Stack(
        alignment: Alignment.center,
        children: [
          AspectRatio(
            aspectRatio: controller.value.aspectRatio,
            child: VideoPlayer(controller),
          ),
          if (!controller.value.isPlaying)
            const CircleAvatar(child: Icon(Icons.play_arrow_rounded)),
        ],
      ),
    );
  }
}

Future<void> showPrototypeResourcePreview(
  BuildContext context, {
  required String mimeType,
  required Future<String> Function() resolveUrl,
}) {
  return showDialog<void>(
    context: context,
    builder: (_) => Dialog(
      child: SizedBox(
        width: 420,
        height: 620,
        child: PrototypeResourcePreview(
          mimeType: mimeType,
          resolveUrl: resolveUrl,
        ),
      ),
    ),
  );
}
