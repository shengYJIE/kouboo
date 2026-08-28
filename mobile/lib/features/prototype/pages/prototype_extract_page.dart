import 'dart:async';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../widgets/prototype_components.dart';
import 'prototype_copywriting_page.dart';
import 'prototype_script_page.dart';

class PrototypeExtractPage extends ConsumerStatefulWidget {
  const PrototypeExtractPage({super.key});

  @override
  ConsumerState<PrototypeExtractPage> createState() =>
      _PrototypeExtractPageState();
}

class _PrototypeExtractPageState extends ConsumerState<PrototypeExtractPage> {
  late final TextEditingController _sourceController;

  @override
  void initState() {
    super.initState();
    _sourceController = TextEditingController(
      text: ref.read(prototypeStoreProvider).extraction.sourceValue,
    );
  }

  @override
  void dispose() {
    _sourceController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final extraction = ref.watch(
      prototypeStoreProvider.select((state) => state.extraction),
    );
    final remoteMode = ref.watch(
      prototypeStoreProvider.select((state) => state.remoteMode),
    );
    final draftScript = ref.watch(
      prototypeStoreProvider.select((state) => state.draft.script),
    );
    final store = ref.read(prototypeStoreProvider.notifier);
    final source = extraction.source;
    final contentWidth = MediaQuery.sizeOf(context).width - 32;

    return KoubooPageScaffold(
      title: '项目工作台 · 提取文案',
      bottomAction: BottomActionButton(
        label: extraction.isLoading
            ? extraction.stage ?? '正在提取...'
            : extraction.completed
                ? '下一步'
                : '提取文案',
        onPressed: extraction.isLoading
            ? null
            : () async {
                if (extraction.completed) {
                  Navigator.of(context).push(
                    MaterialPageRoute<void>(
                        builder: (_) => const PrototypeScriptPage()),
                  );
                  return;
                }
                if (source == ExtractSource.audio) {
                  unawaited(
                    Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const PrototypeCopywritingPage(),
                      ),
                    ),
                  );
                  return;
                }
                if (_sourceController.text.trim().isEmpty) {
                  ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('请先提供抖音链接或选择视频')));
                  return;
                }
                store.setSourceValue(_sourceController.text.trim());
                if (!remoteMode) {
                  store.completeExtraction();
                  return;
                }
                if (source == ExtractSource.douyin) {
                  await store.importDouyinSource(_sourceController.text.trim());
                } else {
                  await store.importLocalSource(
                    File(_sourceController.text.trim()),
                    source,
                  );
                }
              },
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
        children: [
          const _FlowHeader(current: 0),
          const SizedBox(height: 18),
          Text('从哪里开始？', style: Theme.of(context).textTheme.headlineSmall),
          const SizedBox(height: 6),
          Text('抖音链接提取或本地视频提取都可以，下一步再进行文案编辑。',
              style: Theme.of(context).textTheme.bodyMedium),
          const SizedBox(height: 18),
          SegmentedButton<ExtractSource>(
            segments: const [
              ButtonSegment(
                  value: ExtractSource.douyin,
                  label: Text('抖音链接'),
                  icon: Icon(Icons.link)),
              ButtonSegment(
                  value: ExtractSource.video,
                  label: Text('本地视频'),
                  icon: Icon(Icons.video_file_outlined)),
              ButtonSegment(
                  value: ExtractSource.audio,
                  label: Text('AI 文案定制'),
                  icon: Icon(Icons.auto_awesome)),
            ],
            selected: {source},
            onSelectionChanged: (value) {
              _sourceController.clear();
              store.setExtractSource(value.first);
              if (value.first == ExtractSource.audio) {
                unawaited(
                  Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const PrototypeCopywritingPage(),
                    ),
                  ),
                );
              }
            },
          ),
          const SizedBox(height: 16),
          AnimatedSwitcher(
            duration: MediaQuery.of(context).disableAnimations
                ? Duration.zero
                : const Duration(milliseconds: 160),
            layoutBuilder: (currentChild, previousChildren) =>
                currentChild ?? const SizedBox.shrink(),
            transitionBuilder: (child, animation) => FadeTransition(
              opacity: animation,
              child: child,
            ),
            child: source == ExtractSource.douyin
                ? SizedBox(
                    key: const ValueKey('douyin-input'),
                    width: contentWidth,
                    child: TextField(
                      controller: _sourceController,
                      onChanged: store.setSourceValue,
                      keyboardType: TextInputType.url,
                      decoration: const InputDecoration(
                        labelText: '抖音分享链接',
                        hintText: '粘贴 https://v.douyin.com/…',
                        prefixIcon: Icon(Icons.link),
                      ),
                    ),
                  )
                : source == ExtractSource.audio
                    ? Card(
                        key: const ValueKey('copywriting-entry'),
                        child: ListTile(
                          leading: const CircleAvatar(
                            child: Icon(Icons.auto_awesome),
                          ),
                          title: const Text('AI 文案定制'),
                          subtitle: const Text('填写产品信息，生成整段口播文案'),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () => unawaited(
                            Navigator.of(context).push(
                              MaterialPageRoute<void>(
                                builder: (_) =>
                                    const PrototypeCopywritingPage(),
                              ),
                            ),
                          ),
                        ),
                      )
                    : SizedBox(
                        key: const ValueKey('video-input'),
                        width: contentWidth,
                        child: Card(
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Row(
                              children: [
                                const CircleAvatar(
                                    child: Icon(Icons.video_library_outlined)),
                                const SizedBox(width: 12),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Text(extraction.sourceValue.isEmpty
                                          ? !remoteMode
                                              ? '选择演示视频'
                                              : source == ExtractSource.video
                                                  ? '选择本地视频'
                                                  : '选择本地音频'
                                          : extraction.sourceValue),
                                      const SizedBox(height: 4),
                                      Text(remoteMode
                                          ? '文件将上传到你的私有资源库并提取整段文案'
                                          : '原型会模拟本地媒体转写，不会上传文件'),
                                    ],
                                  ),
                                ),
                                const SizedBox(width: 12),
                                SizedBox(
                                  width: 72,
                                  child: FilledButton.tonal(
                                    onPressed: () async {
                                      if (!remoteMode) {
                                        _sourceController.text =
                                            source == ExtractSource.video
                                                ? 'summer-demo.mp4'
                                                : 'voice-demo.wav';
                                        store.setSourceValue(
                                            _sourceController.text);
                                        return;
                                      }
                                      final result =
                                          await FilePicker.platform.pickFiles(
                                        type: FileType.custom,
                                        allowedExtensions:
                                            source == ExtractSource.video
                                                ? const ['mp4', 'mov']
                                                : const ['wav', 'mp3', 'm4a'],
                                      );
                                      final path = result?.files.single.path;
                                      if (path == null || !mounted) return;
                                      _sourceController.text = path;
                                      store.setSourceValue(path);
                                    },
                                    child: const Text('选择'),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
          ),
          if (extraction.error != null) ...[
            const SizedBox(height: 12),
            Text(
              extraction.error!,
              style: const TextStyle(color: Colors.redAccent),
            ),
          ],
          if (extraction.completed) ...[
            const SizedBox(height: 18),
            Card(
              color: const Color(0xFF183B3A),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(Icons.check_circle, color: Color(0xFF62F4E7)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text('提取完成',
                              style: TextStyle(fontWeight: FontWeight.w700)),
                          const SizedBox(height: 6),
                          Text(draftScript,
                              maxLines: 4, overflow: TextOverflow.ellipsis),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _FlowHeader extends StatelessWidget {
  const _FlowHeader({required this.current});

  final int current;

  @override
  Widget build(BuildContext context) {
    const labels = ['提取文案', '编辑与优化', '成片配置'];
    return Row(
      children: [
        for (var index = 0; index < labels.length; index++) ...[
          Expanded(
            child: Column(
              children: [
                Container(
                  height: 4,
                  decoration: BoxDecoration(
                    color: index <= current
                        ? const Color(0xFF62F4E7)
                        : const Color(0xFF303342),
                    borderRadius: BorderRadius.circular(4),
                  ),
                ),
                const SizedBox(height: 7),
                Text(labels[index],
                    style: TextStyle(
                        fontSize: 12,
                        color: index == current
                            ? const Color(0xFF62F4E7)
                            : Colors.white60)),
              ],
            ),
          ),
          if (index < labels.length - 1) const SizedBox(width: 6),
        ],
      ],
    );
  }
}
