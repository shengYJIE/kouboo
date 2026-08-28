import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../speech_segments.dart';
import '../widgets/prototype_components.dart';

class PrototypeScenePage extends ConsumerWidget {
  const PrototypeScenePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final segments = ref.watch(
      prototypeStoreProvider.select((state) => state.draft.speechSegments),
    );
    final store = ref.read(prototypeStoreProvider.notifier);
    return KoubooPageScaffold(
      title: '画面素材',
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
        children: [
          const Text('每句话都可以从相册添加照片或视频，作为本句后的全屏素材。'),
          const SizedBox(height: 14),
          for (final segment in segments)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: _SegmentCard(
                segment: segment,
                onInsert: () => _pick(context, store, segment.id),
              ),
            ),
        ],
      ),
    );
  }

  Future<void> _pick(
    BuildContext context,
    PrototypeStore store,
    String segmentId,
  ) async {
    final picked = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['jpg', 'jpeg', 'png', 'mp4', 'mov'],
    );
    final path = picked?.files.single.path;
    if (path == null) return;
    try {
      await store.attachTemporaryMaterial(
        segmentId,
        File(path),
        insert: true,
      );
    } catch (error) {
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(error.toString())),
      );
    }
  }
}

class _SegmentCard extends StatelessWidget {
  const _SegmentCard({
    required this.segment,
    required this.onInsert,
  });

  final SpeechSegment segment;
  final VoidCallback onInsert;

  @override
  Widget build(BuildContext context) => Card(
        key: const Key('speech-segment-card'),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('画面 ${segment.order + 1}',
                  style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 6),
              Text(segment.text),
              const SizedBox(height: 10),
              OutlinedButton.icon(
                onPressed: onInsert,
                icon: const Icon(Icons.fullscreen_outlined),
                label:
                    Text(segment.insertAssetId == null ? '添加全屏素材' : '替换全屏素材'),
              ),
            ],
          ),
        ),
      );
}
