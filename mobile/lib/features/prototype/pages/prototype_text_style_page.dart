import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../prototype_text_styles.dart';
import '../widgets/prototype_color_picker.dart';
import '../widgets/prototype_components.dart';
import '../widgets/prototype_text_previews.dart';

enum TextStyleKind { title, subtitle }

typedef PreviewImageProviderBuilder = ImageProvider Function(String url);

class PrototypeTextStylePage extends ConsumerStatefulWidget {
  const PrototypeTextStylePage({
    required this.kind,
    this.imageProviderBuilder,
    super.key,
  });

  final TextStyleKind kind;
  final PreviewImageProviderBuilder? imageProviderBuilder;

  @override
  ConsumerState<PrototypeTextStylePage> createState() =>
      _PrototypeTextStylePageState();
}

class _PrototypeTextStylePageState
    extends ConsumerState<PrototypeTextStylePage> {
  late final TextEditingController _controller;
  late String _coverFont;
  late double _coverFontSize;
  late int _coverColor;
  late double _coverX;
  late double _coverY;
  late String _template;
  late double _subtitleFontSize;
  late int _subtitleColor;
  late String _position;
  var _saving = false;
  String? _error;
  ImageProvider? _avatarThumbnail;
  String? _resolvedAvatarId;
  var _thumbnailLoading = true;
  var _thumbnailFailed = false;
  var _libraryLoadAttempted = false;
  var _automaticRefreshAttempted = false;
  var _thumbnailRequest = 0;

  bool get _isSubtitle => widget.kind == TextStyleKind.subtitle;

  @override
  void initState() {
    super.initState();
    final state = ref.read(prototypeStoreProvider);
    final cover = state.draft.cover;
    _controller = TextEditingController(text: state.draft.title);
    _coverFont = cover.fontFamily;
    _coverFontSize = cover.fontSize.clamp(24, 120);
    _coverColor = cover.colorValue;
    _coverX = cover.xNormalized;
    _coverY = cover.yNormalized;
    _template = state.draft.subtitle.template;
    _subtitleFontSize = state.draft.subtitle.fontSize.clamp(56, 96);
    _subtitleColor = state.draft.subtitle.colorValue;
    _position = normalizeSubtitlePosition(state.draft.subtitle.position);
    WidgetsBinding.instance.addPostFrameCallback(
      (_) => _resolveAvatarThumbnail(),
    );
  }

  @override
  void dispose() {
    _thumbnailRequest++;
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    ref.listen<String?>(
      prototypeStoreProvider.select((state) => state.draft.avatarId),
      (previous, next) {
        if (previous == next) return;
        final invalidation = ++_thumbnailRequest;
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (!mounted || invalidation != _thumbnailRequest) return;
          setState(() {
            _resolvedAvatarId = null;
            _avatarThumbnail = null;
            _libraryLoadAttempted = false;
            _automaticRefreshAttempted = false;
            _thumbnailLoading = true;
            _thumbnailFailed = false;
          });
          _resolveAvatarThumbnail();
        });
      },
    );
    return KoubooPageScaffold(
      title: _isSubtitle ? '自定义字幕' : '自定义标题',
      bottomAction: BottomActionButton(
        key: const Key('text-style-save'),
        label: _saving ? '正在保存' : '保存设置',
        onPressed: _saving ? null : _save,
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
        children: [
          if (_isSubtitle) _subtitleEditor() else _coverEditor(),
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(
              _error!,
              key: const Key('text-style-error'),
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ],
        ],
      ),
    );
  }

  Widget _coverEditor() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Center(
          child: SizedBox(
            width: 230,
            child: CoverTitlePreview(
              thumbnail: _visibleAvatarThumbnail,
              thumbnailLoading: _thumbnailLoading,
              thumbnailFailed: _thumbnailFailed,
              onThumbnailError: _handleThumbnailError,
              onThumbnailRetry: _retryThumbnail,
              title: _controller.text.trim().isEmpty
                  ? '封面标题'
                  : _controller.text.trim(),
              fontFamily: _coverFont,
              fontSize: _coverFontSize,
              colorValue: _coverColor,
              xNormalized: _coverX,
              yNormalized: _coverY,
              onPositionChanged: (x, y) => setState(() {
                _coverX = x;
                _coverY = y;
              }),
            ),
          ),
        ),
        const SizedBox(height: 18),
        TextField(
          key: const Key('cover-title-input'),
          controller: _controller,
          maxLength: 255,
          maxLines: 2,
          onChanged: (_) => setState(() => _error = null),
          decoration: const InputDecoration(
            labelText: '封面标题',
            helperText: '拖动预览中的标题可调整位置，最多显示两行',
          ),
        ),
        const SizedBox(height: 12),
        Text('字体', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              for (final font in prototypeFonts)
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: ChoiceChip(
                    key: ValueKey('cover-font-${font.family}'),
                    label: Text(
                      font.label,
                      style: TextStyle(fontFamily: font.family),
                    ),
                    selected: _coverFont == font.family,
                    onSelected: (_) => setState(() => _coverFont = font.family),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        Text('字号 ${_coverFontSize.round()}'),
        Slider(
          key: const Key('cover-size-slider'),
          value: _coverFontSize,
          min: 24,
          max: 120,
          divisions: 96,
          onChanged: (value) => setState(() => _coverFontSize = value),
        ),
        PrototypeColorControls(
          keyPrefix: 'cover',
          value: _coverColor,
          onChanged: (value) => setState(() => _coverColor = value),
        ),
        const SizedBox(height: 8),
        Text(
          '位置 x=${_coverX.toStringAsFixed(2)}  y=${_coverY.toStringAsFixed(2)}',
        ),
      ],
    );
  }

  Widget _subtitleEditor() {
    final selected = _selectedTemplate;
    final legacy =
        !prototypeSubtitleTemplates.any((item) => item.id == _template);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Center(
          child: SizedBox(
            width: 230,
            child: DynamicSubtitlePreview(
              key: const Key('subtitle-main-preview'),
              template: selected,
              thumbnail: _visibleAvatarThumbnail,
              thumbnailLoading: _thumbnailLoading,
              thumbnailFailed: _thumbnailFailed,
              onThumbnailError: _handleThumbnailError,
              onThumbnailRetry: _retryThumbnail,
              text: '这是一条字幕预览',
              fontSize: _subtitleFontSize,
              colorValue: _subtitleColor,
              position: _position,
            ),
          ),
        ),
        const SizedBox(height: 18),
        Text('动态字幕模板', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        if (legacy) ...[
          ChoiceChip(
            key: const Key('subtitle-legacy-template'),
            label: Text('旧版模板 · $_template'),
            selected: true,
            onSelected: (_) {},
          ),
          const SizedBox(height: 8),
        ],
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              for (final template in prototypeSubtitleTemplates)
                Padding(
                  padding: const EdgeInsets.only(right: 10),
                  child: SubtitleTemplateCard(
                    key: ValueKey('subtitle-template-${template.id}'),
                    template: template,
                    thumbnail: _visibleAvatarThumbnail,
                    selected: _template == template.id,
                    onTap: () => setState(() {
                      _template = template.id;
                      _subtitleColor = template.colorValue;
                    }),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        Text('字幕位置', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          children: const {'top': '顶部', 'middle': '居中', 'bottom': '底部'}
              .entries
              .map(
                (entry) => ChoiceChip(
                  key: ValueKey('subtitle-position-${entry.key}'),
                  label: Text(entry.value),
                  selected: _position == entry.key,
                  onSelected: (_) => setState(() => _position = entry.key),
                ),
              )
              .toList(),
        ),
        const SizedBox(height: 16),
        Text('字号 ${_subtitleFontSize.round()}'),
        Slider(
          key: const Key('subtitle-size-slider'),
          value: _subtitleFontSize,
          min: 56,
          max: 96,
          divisions: 40,
          onChanged: (value) => setState(() => _subtitleFontSize = value),
        ),
        PrototypeColorControls(
          keyPrefix: 'subtitle',
          value: _subtitleColor,
          onChanged: (value) => setState(() => _subtitleColor = value),
        ),
      ],
    );
  }

  PrototypeSubtitleTemplateSpec get _selectedTemplate {
    for (final template in prototypeSubtitleTemplates) {
      if (template.id == _template) return template;
    }
    for (final template in prototypeLegacySubtitleTemplates) {
      if (template.id == _template) return template;
    }
    return prototypeLegacySubtitleTemplates.first;
  }

  PrototypeAsset? _selectedAvatar(PrototypeState state) {
    final id = state.draft.avatarId;
    if (id == null) return null;
    return state.assets
        .where(
          (asset) => asset.id == id && asset.kind == PrototypeAssetKind.avatar,
        )
        .firstOrNull;
  }

  ImageProvider? get _visibleAvatarThumbnail {
    final avatarId = ref.read(prototypeStoreProvider).draft.avatarId;
    return _resolvedAvatarId == avatarId ? _avatarThumbnail : null;
  }

  Future<void> _resolveAvatarThumbnail() async {
    final request = ++_thumbnailRequest;
    final store = ref.read(prototypeStoreProvider.notifier);
    var state = ref.read(prototypeStoreProvider);
    final avatarId = state.draft.avatarId;
    if (avatarId == null) {
      if (mounted && request == _thumbnailRequest) {
        setState(() {
          _resolvedAvatarId = null;
          _avatarThumbnail = null;
          _thumbnailLoading = false;
          _thumbnailFailed = true;
        });
      }
      return;
    }
    var asset = _selectedAvatar(state);
    if ((asset == null || asset.thumbnailUrl == null) &&
        !_libraryLoadAttempted &&
        state.remoteMode) {
      _libraryLoadAttempted = true;
      await store.loadRemoteLibraries();
      state = ref.read(prototypeStoreProvider);
      asset = _selectedAvatar(state);
    }
    if (!mounted ||
        request != _thumbnailRequest ||
        avatarId != ref.read(prototypeStoreProvider).draft.avatarId) {
      return;
    }
    final url = asset?.thumbnailUrl;
    setState(() {
      _resolvedAvatarId = avatarId;
      _avatarThumbnail = url == null
          ? null
          : (widget.imageProviderBuilder ?? NetworkImage.new)(url);
      _thumbnailLoading = false;
      _thumbnailFailed = url == null;
    });
  }

  Future<void> _handleThumbnailError() async {
    if (_automaticRefreshAttempted) {
      if (mounted) {
        setState(() {
          _thumbnailLoading = false;
          _thumbnailFailed = true;
        });
      }
      return;
    }
    _automaticRefreshAttempted = true;
    final request = ++_thumbnailRequest;
    final id = ref.read(prototypeStoreProvider).draft.avatarId;
    if (id == null) return;
    final refreshed =
        await ref.read(prototypeStoreProvider.notifier).refreshRemoteAsset(id);
    if (!mounted ||
        request != _thumbnailRequest ||
        id != ref.read(prototypeStoreProvider).draft.avatarId) {
      return;
    }
    if (!refreshed) {
      setState(() {
        _thumbnailLoading = false;
        _thumbnailFailed = true;
      });
      return;
    }
    await _resolveAvatarThumbnail();
  }

  Future<void> _retryThumbnail() async {
    if (_thumbnailLoading) return;
    setState(() {
      _thumbnailLoading = true;
      _thumbnailFailed = false;
      _automaticRefreshAttempted = false;
    });
    await _handleThumbnailError();
  }

  Future<void> _save() async {
    final store = ref.read(prototypeStoreProvider.notifier);
    if (!_isSubtitle) {
      final title = _controller.text.trim();
      if (title.isEmpty || title.length > 255) {
        setState(() => _error = '请输入 1–255 个字符的封面标题');
        return;
      }
      store.updateCoverTitleStyle(
        text: title,
        fontFamily: _coverFont,
        fontSize: _coverFontSize,
        colorValue: _coverColor,
        xNormalized: _coverX,
        yNormalized: _coverY,
      );
    } else {
      store.updateSubtitleStyle(
        template: _template,
        fontSize: _subtitleFontSize,
        colorValue: _subtitleColor,
        position: _position,
      );
    }

    final remote = ref.read(prototypeStoreProvider).remoteMode;
    if (remote) {
      setState(() {
        _saving = true;
        _error = null;
      });
      await store.saveRemote();
      if (!mounted) return;
      final state = ref.read(prototypeStoreProvider);
      if (state.syncStatus != SyncStatus.synced) {
        setState(() {
          _saving = false;
          _error = state.syncError ?? '保存失败，请稍后重试';
        });
        return;
      }
    }
    if (mounted && Navigator.of(context).canPop()) Navigator.of(context).pop();
  }
}
