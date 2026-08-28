import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../prototype_text_styles.dart';

class CoverTitlePreview extends StatefulWidget {
  const CoverTitlePreview({
    required this.title,
    required this.fontFamily,
    required this.fontSize,
    required this.colorValue,
    required this.xNormalized,
    required this.yNormalized,
    required this.onPositionChanged,
    this.thumbnail,
    this.thumbnailLoading = false,
    this.thumbnailFailed = false,
    this.onThumbnailError,
    this.onThumbnailRetry,
    super.key,
  });

  final ImageProvider? thumbnail;
  final bool thumbnailLoading;
  final bool thumbnailFailed;
  final VoidCallback? onThumbnailError;
  final VoidCallback? onThumbnailRetry;
  final String title;
  final String fontFamily;
  final double fontSize;
  final int colorValue;
  final double xNormalized;
  final double yNormalized;
  final void Function(double x, double y) onPositionChanged;

  @override
  State<CoverTitlePreview> createState() => _CoverTitlePreviewState();
}

class _CoverTitlePreviewState extends State<CoverTitlePreview> {
  final _titleKey = GlobalKey();
  late double _x = widget.xNormalized;
  late double _y = widget.yNormalized;

  @override
  void didUpdateWidget(CoverTitlePreview oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.xNormalized != widget.xNormalized) _x = widget.xNormalized;
    if (oldWidget.yNormalized != widget.yNormalized) _y = widget.yNormalized;
    if (oldWidget.title != widget.title ||
        oldWidget.fontFamily != widget.fontFamily ||
        oldWidget.fontSize != widget.fontSize) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final size = context.size;
        if (size != null) _move(Offset.zero, size.width, size.height);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return AspectRatio(
      aspectRatio: 9 / 16,
      child: LayoutBuilder(
        builder: (context, constraints) {
          final width = constraints.maxWidth;
          final height = constraints.maxHeight;
          return ClipRRect(
            borderRadius: BorderRadius.circular(20),
            child: Stack(
              fit: StackFit.expand,
              children: [
                _AvatarFrameBackdrop(
                  thumbnail: widget.thumbnail,
                  loading: widget.thumbnailLoading,
                  failed: widget.thumbnailFailed,
                  onError: widget.onThumbnailError,
                  onRetry: widget.onThumbnailRetry,
                  imageKey: const Key('cover-thumbnail'),
                ),
                Positioned(
                  left: _x * width,
                  top: _y * height,
                  child: FractionalTranslation(
                    translation: const Offset(-.5, -.5),
                    child: RawGestureDetector(
                      key: const Key('cover-title-drag-target'),
                      behavior: HitTestBehavior.opaque,
                      gestures: {
                        _ImmediatePanGestureRecognizer:
                            GestureRecognizerFactoryWithHandlers<
                                _ImmediatePanGestureRecognizer>(
                          _ImmediatePanGestureRecognizer.new,
                          (recognizer) => recognizer.onUpdate =
                              (delta) => _move(delta, width, height),
                        ),
                      },
                      child: Container(
                        key: _titleKey,
                        constraints: BoxConstraints(
                          minWidth: 48,
                          minHeight: 48,
                          maxWidth: width * .9,
                        ),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 6,
                          vertical: 3,
                        ),
                        decoration: BoxDecoration(
                          color: Colors.black.withValues(alpha: .18),
                          borderRadius: BorderRadius.circular(6),
                        ),
                        child: Text(
                          widget.title,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            fontFamily: widget.fontFamily,
                            fontSize:
                                math.max(8, widget.fontSize * width / 1080),
                            height: 1.2,
                            color: Color(widget.colorValue),
                            shadows: const [
                              Shadow(color: Colors.black54, blurRadius: 4),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }

  void _move(Offset delta, double width, double height) {
    final titleSize = _titleKey.currentContext?.size ?? Size.zero;
    final halfWidth = titleSize.width / width / 2;
    final halfHeight = titleSize.height / height / 2;
    final minX = .05 + halfWidth;
    final maxX = .95 - halfWidth;
    final minY = .05 + halfHeight;
    final maxY = .95 - halfHeight;
    setState(() {
      _x = _clamp(_x + delta.dx / width, minX, maxX);
      _y = _clamp(_y + delta.dy / height, minY, maxY);
    });
    widget.onPositionChanged(_x, _y);
  }

  double _clamp(double value, double min, double max) {
    if (min >= max) return .5;
    return value.clamp(min, max);
  }
}

class _ImmediatePanGestureRecognizer extends OneSequenceGestureRecognizer {
  ValueChanged<Offset>? onUpdate;

  @override
  void addAllowedPointer(PointerDownEvent event) {
    startTrackingPointer(event.pointer);
    resolve(GestureDisposition.accepted);
  }

  @override
  void handleEvent(PointerEvent event) {
    if (event is PointerMoveEvent) onUpdate?.call(event.delta);
    if (event is PointerUpEvent || event is PointerCancelEvent) {
      stopTrackingPointer(event.pointer);
    }
  }

  @override
  void didStopTrackingLastPointer(int pointer) {}

  @override
  String get debugDescription => 'immediate pan';
}

class DynamicSubtitlePreview extends StatefulWidget {
  const DynamicSubtitlePreview({
    required this.template,
    required this.text,
    required this.fontSize,
    required this.colorValue,
    required this.position,
    this.thumbnail,
    this.thumbnailLoading = false,
    this.thumbnailFailed = false,
    this.onThumbnailError,
    this.onThumbnailRetry,
    super.key,
  });

  final PrototypeSubtitleTemplateSpec template;
  final ImageProvider? thumbnail;
  final bool thumbnailLoading;
  final bool thumbnailFailed;
  final VoidCallback? onThumbnailError;
  final VoidCallback? onThumbnailRetry;
  final String text;
  final double fontSize;
  final int colorValue;
  final String position;

  @override
  State<DynamicSubtitlePreview> createState() => _DynamicSubtitlePreviewState();
}

class _DynamicSubtitlePreviewState extends State<DynamicSubtitlePreview>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(
    vsync: this,
    duration: _animationDuration,
  );

  bool _motionDisabled = false;
  bool _tickerEnabled = true;

  Duration get _animationDuration => Duration(
        milliseconds: widget.template.enterDurationMs +
            widget.template.exitDurationMs +
            900,
      );

  @override
  void didUpdateWidget(DynamicSubtitlePreview oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.template.id != widget.template.id) {
      _controller.duration = _animationDuration;
      if (!_motionDisabled && TickerMode.valuesOf(context).enabled) {
        _controller.repeat();
      }
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final disabled = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    final tickerEnabled = TickerMode.valuesOf(context).enabled;
    if (disabled || !tickerEnabled) {
      _controller.stop();
    } else if (!_controller.isAnimating) {
      _controller.repeat();
    }
    _motionDisabled = disabled;
    _tickerEnabled = tickerEnabled;
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AspectRatio(
      aspectRatio: 9 / 16,
      child: LayoutBuilder(
        builder: (context, constraints) => Stack(
          fit: StackFit.expand,
          children: [
            _AvatarFrameBackdrop(
              thumbnail: widget.thumbnail,
              loading: widget.thumbnailLoading,
              failed: widget.thumbnailFailed,
              onError: widget.onThumbnailError,
              onRetry: widget.onThumbnailRetry,
              imageKey: const Key('subtitle-thumbnail'),
            ),
            Align(
              alignment: switch (widget.position) {
                'top' => const Alignment(0, -.72),
                'middle' => Alignment.center,
                _ => const Alignment(0, .72),
              },
              child: Padding(
                padding: EdgeInsets.symmetric(
                  horizontal: constraints.maxWidth * .05,
                ),
                child: _animatedCaption(constraints.maxWidth),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _animatedCaption(double width) {
    final caption = _caption(width);
    if (_motionDisabled || !_tickerEnabled || widget.template.legacy) {
      return KeyedSubtree(
        key: const Key('subtitle-preview-static'),
        child: caption,
      );
    }
    return AnimatedBuilder(
      key: const Key('subtitle-preview-animated'),
      animation: _controller,
      child: caption,
      builder: (context, child) {
        final motion = _motion(_controller.value);
        return Opacity(
          opacity: motion.opacity,
          child: Transform.translate(
            offset: motion.offset,
            child: Transform.scale(scale: motion.scale, child: child),
          ),
        );
      },
    );
  }

  Widget _caption(double width) {
    final background = widget.template.backgroundColorValue;
    final shadow = widget.template.shadowColorValue;
    return Container(
      decoration: background == null
          ? null
          : BoxDecoration(
              color: Color(background),
              borderRadius: BorderRadius.circular(6),
            ),
      padding: EdgeInsets.all(widget.template.backgroundPadding / 4),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Text(
          widget.text,
          key: const Key('subtitle-preview-text'),
          maxLines: 1,
          softWrap: false,
          overflow: TextOverflow.clip,
          style: TextStyle(
            fontFamily: widget.template.fontFamily,
            fontSize: math.max(8, widget.fontSize * width / 1080),
            color: Color(widget.colorValue),
            shadows: [
              if (widget.template.strokeWidth > 0)
                Shadow(
                  color: Color(widget.template.strokeColorValue),
                  blurRadius: widget.template.strokeWidth,
                ),
              if (shadow != null)
                Shadow(
                  color: Color(shadow),
                  offset: Offset(0, widget.template.shadowOffset / 2),
                  blurRadius: widget.template.shadowOffset,
                ),
            ],
          ),
        ),
      ),
    );
  }

  _PreviewMotion _motion(double value) {
    final entering = value < .2;
    final exiting = value > .8;
    final phase = entering
        ? value / .2
        : exiting
            ? (value - .8) / .2
            : 1.0;
    if (!entering && !exiting) return const _PreviewMotion();
    final animation = entering
        ? widget.template.enterAnimation
        : widget.template.exitAnimation;
    final amount = entering ? 1 - phase : phase;
    return switch (animation) {
      'fade_in' || 'fade_out' => _PreviewMotion(opacity: 1 - amount),
      'bounce' => _PreviewMotion(
          scale: .7 + .3 * Curves.bounceOut.transform(phase),
        ),
      'zoom' => _PreviewMotion(scale: .6 + .4 * phase),
      'zoom_out' => _PreviewMotion(scale: 1 - .25 * phase),
      'rise' => _PreviewMotion(offset: Offset(0, 18 * amount)),
      'float_up' => _PreviewMotion(
          offset: Offset(0, entering ? 18 * amount : -18 * phase),
        ),
      'slide_left' => _PreviewMotion(
          offset: Offset(entering ? 30 * amount : -30 * phase, 0),
        ),
      _ => const _PreviewMotion(),
    };
  }
}

class SubtitleTemplateCard extends StatelessWidget {
  const SubtitleTemplateCard({
    required this.template,
    required this.thumbnail,
    required this.selected,
    required this.onTap,
    super.key,
  });

  final PrototypeSubtitleTemplateSpec template;
  final ImageProvider? thumbnail;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 112,
      child: Card(
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(
          side: BorderSide(
            color: selected
                ? Theme.of(context).colorScheme.primary
                : Colors.transparent,
            width: 2,
          ),
          borderRadius: BorderRadius.circular(12),
        ),
        child: InkWell(
          onTap: onTap,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DynamicSubtitlePreview(
                template: template,
                thumbnail: thumbnail,
                text: '字幕预览',
                fontSize: 72,
                colorValue: template.colorValue,
                position: 'bottom',
              ),
              Padding(
                padding: const EdgeInsets.all(8),
                child: Text(
                  template.label,
                  style: TextStyle(fontFamily: template.fontFamily),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AvatarFrameBackdrop extends StatelessWidget {
  const _AvatarFrameBackdrop({
    required this.thumbnail,
    required this.loading,
    required this.failed,
    required this.onError,
    required this.onRetry,
    required this.imageKey,
  });

  final ImageProvider? thumbnail;
  final bool loading;
  final bool failed;
  final VoidCallback? onError;
  final VoidCallback? onRetry;
  final Key imageKey;

  @override
  Widget build(BuildContext context) {
    if (loading) {
      return ColoredBox(
        color: Theme.of(context).colorScheme.surfaceContainerHighest,
        child: const Center(child: CircularProgressIndicator()),
      );
    }
    if (failed || thumbnail == null) {
      return ColoredBox(
        color: Theme.of(context).colorScheme.surfaceContainerHighest,
        child: Center(
          child: TextButton.icon(
            key: const Key('avatar-thumbnail-retry'),
            onPressed: onRetry,
            icon: const Icon(Icons.refresh),
            label: const Text('封面加载失败，点击重试'),
          ),
        ),
      );
    }
    return Image(
      key: imageKey,
      image: thumbnail!,
      fit: BoxFit.cover,
      errorBuilder: (_, __, ___) {
        WidgetsBinding.instance.addPostFrameCallback((_) => onError?.call());
        return const ColoredBox(color: Color(0xFF202124));
      },
    );
  }
}

class _PreviewMotion {
  const _PreviewMotion({
    this.opacity = 1,
    this.scale = 1,
    this.offset = Offset.zero,
  });

  final double opacity;
  final double scale;
  final Offset offset;
}
