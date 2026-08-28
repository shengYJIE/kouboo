import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:just_audio/just_audio.dart';

import '../../../core/theme/kouboo_theme.dart';
import '../../assets/asset_service.dart';
import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../widgets/prototype_components.dart';
import 'prototype_voice_record_page.dart';

typedef VoiceDownloadUrl = Future<String> Function(String assetId);
typedef VoicePlayUrl = Future<void> Function(String url);
typedef VoiceStopPreview = Future<void> Function();

class PrototypeVoicePage extends ConsumerStatefulWidget {
  const PrototypeVoicePage({
    super.key,
    this.downloadUrl,
    this.playUrl,
    this.stopPreview,
  });

  final VoiceDownloadUrl? downloadUrl;
  final VoicePlayUrl? playUrl;
  final VoiceStopPreview? stopPreview;

  @override
  ConsumerState<PrototypeVoicePage> createState() => _PrototypeVoicePageState();
}

class _PrototypeVoicePageState extends ConsumerState<PrototypeVoicePage> {
  String? _selectedId;
  var _selectionTouched = false;
  AudioPlayer? _player;
  String? _playingId;
  var _previewRequestId = 0;
  String? _lastDraftVoiceId;

  @override
  void dispose() {
    _player?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(prototypeStoreProvider);
    final store = ref.read(prototypeStoreProvider.notifier);
    final voices = state.assets
        .where((asset) => asset.kind == PrototypeAssetKind.voice)
        .toList();
    if (_lastDraftVoiceId != state.draft.voiceId) {
      _lastDraftVoiceId = state.draft.voiceId;
      _selectionTouched = false;
      _selectedId = null;
    }
    final selectedId = _selectionTouched ? _selectedId : state.draft.voiceId;
    final canConfirm = voices.any(
      (voice) => voice.id == selectedId && voice.isReady,
    );

    return KoubooPageScaffold(
      title: '声音选择',
      bottomAction: BottomActionButton(
        label: '确认使用',
        onPressed: canConfirm
            ? () {
                store.selectVoice(selectedId!);
                Navigator.of(context).pop();
              }
            : null,
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: InkWell(
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => const PrototypeVoiceRecordPage(),
                ),
              ),
              borderRadius: BorderRadius.circular(12),
              child: const Padding(
                padding: EdgeInsets.all(20),
                child: Row(
                  children: [
                    Icon(Icons.mic_none, size: 36, color: KoubooColors.action),
                    SizedBox(width: 14),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '定制我的声音',
                            style: TextStyle(
                              fontSize: 16,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          SizedBox(height: 4),
                          Text(
                            '朗读一段文案，生成专属克隆声音',
                            style: TextStyle(
                              fontSize: 12,
                              color: Colors.white54,
                            ),
                          ),
                        ],
                      ),
                    ),
                    Icon(Icons.chevron_right),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 12),
          for (final voice in voices) ...[
            _VoiceCard(
              asset: voice,
              selected: voice.id == selectedId,
              playing: voice.id == _playingId,
              onSelect: voice.isReady
                  ? () => setState(() {
                        _selectionTouched = true;
                        _selectedId = voice.id;
                      })
                  : null,
              onPreview: voice.isReady ? () => _preview(voice) : null,
            ),
            const SizedBox(height: 8),
          ],
        ],
      ),
    );
  }

  Future<void> _preview(PrototypeAsset voice) async {
    final requestId = ++_previewRequestId;
    final stoppingCurrent = _playingId == voice.id;
    try {
      await _stopPreview();
      if (!mounted || requestId != _previewRequestId) return;
      if (stoppingCurrent) {
        setState(() => _playingId = null);
        return;
      }
      final url = await _downloadPreviewUrl(voice.id);
      if (!mounted || requestId != _previewRequestId) return;
      setState(() => _playingId = voice.id);
      try {
        await _playUrl(url);
      } on PlayerException catch (error) {
        if (!_isExpiredPreview(error) || requestId != _previewRequestId) {
          rethrow;
        }
        await _stopPreview();
        final refreshedUrl = await _downloadPreviewUrl(voice.id);
        if (!mounted || requestId != _previewRequestId) return;
        await _playUrl(refreshedUrl);
      }
    } on AssetServiceException catch (error) {
      if (!mounted || requestId != _previewRequestId) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(error.message)),
      );
    } on PlayerInterruptedException {
      if (!mounted || requestId != _previewRequestId) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('声音试听已中断，请重试')),
      );
    } on PlayerException {
      if (!mounted || requestId != _previewRequestId) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('声音试听失败，请重试')),
      );
    } finally {
      if (mounted && requestId == _previewRequestId && _playingId == voice.id) {
        setState(() => _playingId = null);
      }
    }
  }

  Future<String> _downloadPreviewUrl(String assetId) {
    final downloadUrl = widget.downloadUrl;
    if (downloadUrl != null) return downloadUrl(assetId);
    return ref.read(assetServiceProvider).getDownloadUrl(assetId);
  }

  static bool _isExpiredPreview(PlayerException error) {
    final message = (error.message ?? '').toLowerCase();
    return error.code == 403 ||
        message.contains('403') ||
        message.contains('expired');
  }

  Future<void> _stopPreview() async {
    final stopPreview = widget.stopPreview;
    if (stopPreview != null) return stopPreview();
    await (_player ??= AudioPlayer()).stop();
  }

  Future<void> _playUrl(String url) async {
    final playUrl = widget.playUrl;
    if (playUrl != null) return playUrl(url);
    final player = _player ??= AudioPlayer();
    await player.setUrl(url);
    await player.play();
  }
}

class _VoiceCard extends StatelessWidget {
  const _VoiceCard({
    required this.asset,
    required this.selected,
    required this.playing,
    required this.onSelect,
    required this.onPreview,
  });

  final PrototypeAsset asset;
  final bool selected;
  final bool playing;
  final VoidCallback? onSelect;
  final VoidCallback? onPreview;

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
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: selected ? KoubooColors.action : Colors.transparent,
          width: 2,
        ),
      ),
      child: InkWell(
        onTap: onSelect,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 14, 8, 8),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      asset.name,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                  StatusBadge(label: statusLabel, color: statusColor),
                  const SizedBox(width: 8),
                ],
              ),
              const SizedBox(height: 4),
              Text(
                [
                  asset.description,
                  if (asset.durationSeconds != null)
                    '${asset.durationSeconds} 秒',
                ].join(' · '),
                style: const TextStyle(fontSize: 12, color: Colors.white54),
              ),
              if (asset.isFailed)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(
                    asset.errorMessage ?? '质检未通过',
                    style: const TextStyle(
                      fontSize: 12,
                      color: KoubooColors.error,
                    ),
                  ),
                ),
              Row(
                children: [
                  if (selected)
                    const Text(
                      '当前选择',
                      style: TextStyle(
                        fontSize: 12,
                        color: KoubooColors.action,
                      ),
                    ),
                  const Spacer(),
                  if (onPreview != null)
                    IconButton.filledTonal(
                      tooltip: '试听',
                      onPressed: onPreview,
                      icon: Icon(playing ? Icons.stop : Icons.play_arrow),
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
