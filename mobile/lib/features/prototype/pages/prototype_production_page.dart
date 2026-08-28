import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../assets/models/asset.dart';
import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../prototype_text_styles.dart';
import '../widgets/prototype_components.dart';
import 'prototype_avatar_page.dart';
import 'prototype_generation_pages.dart';
import 'prototype_scene_page.dart';
import 'prototype_text_style_page.dart';
import 'prototype_voice_page.dart';

class PrototypeProductionPage extends ConsumerWidget {
  const PrototypeProductionPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final view = ref.watch(prototypeStoreProvider.select((state) => (
          title: state.draft.title,
          scriptLength: state.draft.script.length,
          assets: state.assets,
          avatarId: state.draft.avatarId,
          voiceId: state.draft.voiceId,
          voiceReferenceText: state.draft.voiceReferenceText,
          remoteMode: state.remoteMode,
          sceneCount: state.draft.speechSegments
              .where((segment) => segment.insertAssetId != null)
              .length,
          subtitleTemplate: state.draft.subtitle.template,
          coverFontFamily: state.draft.cover.fontFamily,
          coverFontSize: state.draft.cover.fontSize,
          titleEnabled: state.production.titleEnabled,
          subtitleEnabled: state.production.subtitleEnabled,
          businessCardEnabled: state.production.businessCardEnabled,
          music: state.production.music,
          videoSpeed: state.production.videoSpeed,
        )));
    final store = ref.read(prototypeStoreProvider.notifier);
    final avatars = view.assets
        .where((asset) => asset.kind == PrototypeAssetKind.avatar)
        .toList();
    final voices = view.assets
        .where((asset) => asset.kind == PrototypeAssetKind.voice)
        .toList();

    return KoubooPageScaffold(
      title: '成片配置',
      bottomAction: BottomActionButton(
        label: '立即生成',
        onPressed: () {
          final missing = store.validateBeforeGeneration();
          if (missing.isNotEmpty) {
            showModalBottomSheet<void>(
              context: context,
              builder: (_) => Padding(
                padding: const EdgeInsets.fromLTRB(20, 8, 20, 28),
                child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('还差一点准备',
                          style: Theme.of(context).textTheme.titleLarge),
                      const SizedBox(height: 8),
                      Text('请先选择：${missing.join('、')}'),
                    ]),
              ),
            );
            return;
          }
          Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => const PrototypeGenerationPage()));
        },
      ),
      body: ListView(
        key: const Key('production-settings-list'),
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 20),
        children: [
          const _StageProgress(current: 2),
          const SizedBox(height: 18),
          Text(view.title, style: Theme.of(context).textTheme.headlineSmall),
          const SizedBox(height: 6),
          Text('${view.scriptLength} 字 · 所有设置可在当前页面直接调整',
              style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 20),
          _Section(
              title: '选择数字人',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (view.remoteMode)
                    _AvatarSummaryEntry(
                      assets: avatars,
                      selectedId: view.avatarId,
                    )
                  else ...[
                    _AssetRow(
                        assets: avatars,
                        selected: view.avatarId,
                        onSelect: store.selectAvatar),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: () => _showCaptureDemo(
                        context: context,
                        title: '现场拍摄数字人',
                        description: '摄像头画面仅为离线演示',
                        confirmLabel: '使用演示数字人',
                        icon: Icons.photo_camera_outlined,
                        preview: const Icon(Icons.person, size: 72),
                        onConfirm: () => store.selectAvatar('avatar-local'),
                      ),
                      icon: const Icon(Icons.photo_camera_outlined),
                      label: const Text('现场拍摄数字人（演示）'),
                    ),
                  ],
                ],
              )),
          _Section(
              title: '选择声音',
              child: view.remoteMode
                  ? _VoiceSummaryEntry(
                      assets: voices,
                      selectedId: view.voiceId,
                    )
                  : Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _AssetRow(
                            assets: voices,
                            selected: view.voiceId,
                            onSelect: store.selectVoice),
                        const SizedBox(height: 8),
                        OutlinedButton.icon(
                          onPressed: () => _showCaptureDemo(
                            context: context,
                            title: '现场录音生成声音',
                            description: '录音波形仅为离线演示',
                            confirmLabel: '使用演示声音',
                            icon: Icons.mic_none,
                            preview: const MockWaveform(playing: true),
                            onConfirm: () => store.selectVoice('voice-local'),
                          ),
                          icon: const Icon(Icons.mic_none),
                          label: const Text('现场录音生成声音（演示）'),
                        ),
                      ],
                    )),
          _Section(
            title: '语速与人声音量',
            child: Column(children: [
              const _SpeedSliderRow(),
              const _VolumeSliderRow(),
            ]),
          ),
          _Section(
            title: '画面素材',
            child: Card(
              child: ListTile(
                leading:
                    const CircleAvatar(child: Icon(Icons.view_in_ar_outlined)),
                title: const Text('逐句全屏素材'),
                subtitle: Text('${view.sceneCount} 个场景 · 可添加照片或视频'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
                    builder: (_) => const PrototypeScenePage())),
              ),
            ),
          ),
          _Section(
            title: '显示标题',
            child: Column(children: [
              _SwitchRow(
                  label: '标题开关',
                  subtitle:
                      '${view.coverFontFamily} · ${view.coverFontSize.round()}',
                  value: view.titleEnabled,
                  onChanged: store.setTitleEnabled),
              TextButton.icon(
                  onPressed: () => _openTextStyle(context, TextStyleKind.title),
                  icon: const Icon(Icons.edit_outlined),
                  label: const Text('自定义标题')),
            ]),
          ),
          _Section(
            title: '显示字幕',
            child: Column(children: [
              _SwitchRow(
                  label: '字幕开关',
                  subtitle: _subtitleTemplateLabel(view.subtitleTemplate),
                  value: view.subtitleEnabled,
                  onChanged: store.setSubtitleEnabled),
              TextButton.icon(
                  onPressed: () =>
                      _openTextStyle(context, TextStyleKind.subtitle),
                  icon: const Icon(Icons.edit_outlined),
                  label: const Text('自定义字幕')),
            ]),
          ),
          _SwitchRow(
              label: '显示个人名片',
              subtitle: '可设置名字和介绍',
              value: view.businessCardEnabled,
              onChanged: store.setBusinessCardEnabled),
          _Section(
              title: '背景音乐',
              child: _ChoiceRow(
                  values: const ['无音乐', '轻盈氛围', '温暖叙事'],
                  selected: view.music,
                  onSelect: store.setMusic)),
          _Section(
              title: '视频倍速',
              child: _ChoiceRow(
                  values: const ['0.8x', '1.0x', '1.2x'],
                  selected: '${view.videoSpeed.toStringAsFixed(1)}x',
                  onSelect: (value) => store
                      .setVideoSpeed(double.parse(value.replaceAll('x', ''))))),
        ],
      ),
    );
  }

  void _openTextStyle(BuildContext context, TextStyleKind kind) {
    Navigator.of(context).push(MaterialPageRoute<void>(
        builder: (_) => PrototypeTextStylePage(kind: kind)));
  }

  void _showCaptureDemo({
    required BuildContext context,
    required String title,
    required String description,
    required String confirmLabel,
    required IconData icon,
    required Widget preview,
    required VoidCallback onConfirm,
  }) {
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (sheetContext) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Icon(icon, color: const Color(0xFF62F4E7)),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      title,
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              Container(
                height: 120,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: const Color(0xFF22242F),
                  borderRadius: BorderRadius.circular(18),
                ),
                child: preview,
              ),
              const SizedBox(height: 12),
              Text(description),
              const Text('不会调用设备，也不会保存任何媒体文件。'),
              const SizedBox(height: 16),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => Navigator.pop(sheetContext),
                      child: const Text('取消'),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton(
                      onPressed: () {
                        onConfirm();
                        Navigator.pop(sheetContext);
                        ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(content: Text('$title已选择')),
                        );
                      },
                      child: Text(confirmLabel),
                    ),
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

String _subtitleTemplateLabel(String id) {
  for (final template in prototypeSubtitleTemplates) {
    if (template.id == id) return template.label;
  }
  return '旧版模板';
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.child});
  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(title, style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        child
      ]));
}

class _ChoiceRow extends StatelessWidget {
  const _ChoiceRow(
      {required this.values, required this.selected, required this.onSelect});
  final List<String> values;
  final String selected;
  final ValueChanged<String> onSelect;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(children: [
        for (final value in values)
          Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                  label: Text(value),
                  selected: value == selected,
                  onSelected: (_) => onSelect(value)))
      ]));
}

class _AssetRow extends StatelessWidget {
  const _AssetRow(
      {required this.assets, required this.selected, required this.onSelect});
  final List<PrototypeAsset> assets;
  final String? selected;
  final ValueChanged<String> onSelect;

  @override
  Widget build(BuildContext context) => SizedBox(
      height: 94,
      child: ListView.separated(
          scrollDirection: Axis.horizontal,
          itemCount: assets.length,
          separatorBuilder: (_, __) => const SizedBox(width: 10),
          itemBuilder: (_, index) {
            final asset = assets[index];
            final active = asset.id == selected;
            return GestureDetector(
                onTap: () => onSelect(asset.id),
                child: Container(
                    width: 120,
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                        color: active
                            ? const Color(0xFF0D665F)
                            : const Color(0xFF22242F),
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(
                            color: active
                                ? const Color(0xFF62F4E7)
                                : const Color(0xFF303342))),
                    child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(
                              asset.kind == PrototypeAssetKind.avatar
                                  ? Icons.person
                                  : Icons.graphic_eq,
                              color: const Color(0xFF62F4E7)),
                          const Spacer(),
                          Text(asset.name,
                              maxLines: 1, overflow: TextOverflow.ellipsis)
                        ])));
          }));
}

class _AvatarSummaryEntry extends StatelessWidget {
  const _AvatarSummaryEntry({required this.assets, required this.selectedId});

  final List<PrototypeAsset> assets;
  final String? selectedId;

  @override
  Widget build(BuildContext context) {
    PrototypeAsset? selected;
    for (final asset in assets) {
      if (asset.id == selectedId) selected = asset;
    }
    return Card(
      child: ListTile(
        leading: CircleAvatar(
          child: Icon(
            selected == null ? Icons.person_add_alt : Icons.person,
          ),
        ),
        title: Text(selected?.name ?? '未选择数字人'),
        subtitle: Text(
          selected == null
              ? '进入数字人库选择或创建'
              : switch (selected.status) {
                  AssetStatus.ready => '质检通过，可直接使用',
                  AssetStatus.failed => selected.errorMessage ?? '质检未通过',
                  _ => '正在准备，完成后可选择',
                },
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => const PrototypeAvatarPage()),
        ),
      ),
    );
  }
}

class _VoiceSummaryEntry extends StatelessWidget {
  const _VoiceSummaryEntry({required this.assets, required this.selectedId});

  final List<PrototypeAsset> assets;
  final String? selectedId;

  @override
  Widget build(BuildContext context) {
    PrototypeAsset? selected;
    for (final asset in assets) {
      if (asset.id == selectedId) selected = asset;
    }
    return Card(
      child: ListTile(
        leading: CircleAvatar(
          child:
              Icon(selected == null ? Icons.voice_over_off : Icons.graphic_eq),
        ),
        title: Text(selected?.name ?? '未选择声音'),
        subtitle: Text(
          selected == null
              ? '进入声音库试听或定制声音'
              : switch (selected.status) {
                  AssetStatus.ready => '质检通过，可以试听和使用',
                  AssetStatus.failed => selected.errorMessage ?? '质检未通过',
                  _ => '正在准备，完成后可选择',
                },
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => const PrototypeVoicePage()),
        ),
      ),
    );
  }
}

class _SpeedSliderRow extends ConsumerWidget {
  const _SpeedSliderRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final speed = ref.watch(
      prototypeStoreProvider.select((state) => state.draft.speed),
    );
    return _SliderRow(
      sliderKey: const Key('production-speed-slider'),
      label: '语速',
      value: speed,
      text: '${speed.toStringAsFixed(2)}x',
      onChanged: ref.read(prototypeStoreProvider.notifier).setSpeed,
      min: .8,
      max: 1.4,
    );
  }
}

class _VolumeSliderRow extends ConsumerWidget {
  const _VolumeSliderRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final volume = ref.watch(
      prototypeStoreProvider.select((state) => state.draft.volume),
    );
    return _SliderRow(
      sliderKey: const Key('production-volume-slider'),
      label: '人声音量',
      value: volume,
      text: '${(volume * 10).round()}',
      onChanged: ref.read(prototypeStoreProvider.notifier).setVolume,
      min: 0,
      max: 1,
    );
  }
}

class _SliderRow extends StatelessWidget {
  const _SliderRow(
      {required this.sliderKey,
      required this.label,
      required this.value,
      required this.text,
      required this.onChanged,
      required this.min,
      required this.max});
  final Key sliderKey;
  final String label;
  final double value;
  final String text;
  final ValueChanged<double> onChanged;
  final double min;
  final double max;

  @override
  Widget build(BuildContext context) => Row(children: [
        SizedBox(width: 68, child: Text(label)),
        Expanded(
            child: Slider(
                key: sliderKey,
                value: value.clamp(min, max),
                min: min,
                max: max,
                onChanged: onChanged)),
        Text(text)
      ]);
}

class _SwitchRow extends StatelessWidget {
  const _SwitchRow(
      {required this.label,
      required this.subtitle,
      required this.value,
      required this.onChanged});
  final String label;
  final String subtitle;
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => Card(
      child: SwitchListTile(
          value: value,
          onChanged: onChanged,
          title: Text(label),
          subtitle: Text(subtitle)));
}

class _StageProgress extends StatelessWidget {
  const _StageProgress({required this.current});
  final int current;

  @override
  Widget build(BuildContext context) {
    const labels = ['提取文案', '编辑与优化', '成片配置'];
    return Row(children: [
      for (var index = 0; index < labels.length; index++) ...[
        Expanded(
            child: Column(children: [
          Container(
              height: 4,
              decoration: BoxDecoration(
                  color: index <= current
                      ? const Color(0xFF62F4E7)
                      : const Color(0xFF303342),
                  borderRadius: BorderRadius.circular(4))),
          const SizedBox(height: 7),
          Text(labels[index],
              style: TextStyle(
                  fontSize: 12,
                  color: index == current
                      ? const Color(0xFF62F4E7)
                      : Colors.white60))
        ])),
        if (index < labels.length - 1) const SizedBox(width: 6)
      ]
    ]);
  }
}
