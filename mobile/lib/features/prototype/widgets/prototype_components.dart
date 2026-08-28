import 'package:flutter/material.dart';

import '../../../core/theme/kouboo_theme.dart';
import '../prototype_state.dart';

class KoubooPageScaffold extends StatelessWidget {
  const KoubooPageScaffold({
    required this.title,
    required this.body,
    this.bottomAction,
    super.key,
  });

  final String title;
  final Widget body;
  final Widget? bottomAction;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: SafeArea(child: body),
      bottomNavigationBar: bottomAction,
    );
  }
}

class _PressedScale extends StatefulWidget {
  const _PressedScale({required this.child});

  final Widget child;

  @override
  State<_PressedScale> createState() => _PressedScaleState();
}

class _PressedScaleState extends State<_PressedScale> {
  var _pressed = false;

  void _setPressed(bool value) {
    if (_pressed == value) return;
    setState(() => _pressed = value);
  }

  @override
  Widget build(BuildContext context) {
    final disableAnimations =
        MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    return Listener(
      onPointerDown: (_) => _setPressed(true),
      onPointerUp: (_) => _setPressed(false),
      onPointerCancel: (_) => _setPressed(false),
      child: AnimatedScale(
        scale: _pressed ? 0.985 : 1,
        duration: disableAnimations
            ? Duration.zero
            : Duration(milliseconds: _pressed ? 90 : 140),
        curve: Curves.easeOutCubic,
        child: widget.child,
      ),
    );
  }
}

class GradientActionCard extends StatelessWidget {
  const GradientActionCard({
    required this.title,
    required this.subtitle,
    required this.icon,
    required this.onTap,
    super.key,
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return _PressedScale(
      child: Semantics(
        button: true,
        label: title,
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(24),
          child: Ink(
            padding: const EdgeInsets.all(24),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(24),
              gradient: const LinearGradient(
                colors: [KoubooColors.ai, Color(0xFF167D83)],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        style: Theme.of(context)
                            .textTheme
                            .headlineSmall
                            ?.copyWith(fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 8),
                      Text(subtitle),
                      const SizedBox(height: 18),
                      DecoratedBox(
                        decoration: BoxDecoration(
                          color: Colors.white.withValues(alpha: 0.18),
                          borderRadius: BorderRadius.circular(99),
                        ),
                        child: const Padding(
                          padding: EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 8,
                          ),
                          child: Text(
                            '开始制作',
                            style: TextStyle(fontWeight: FontWeight.w700),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                Icon(icon, size: 42),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class ModuleTile extends StatelessWidget {
  const ModuleTile({
    required this.label,
    required this.icon,
    required this.onTap,
    super.key,
  });

  final String label;
  final IconData icon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return _PressedScale(
      child: Semantics(
        button: true,
        label: label,
        child: Material(
          color: KoubooColors.surface,
          borderRadius: BorderRadius.circular(16),
          child: InkWell(
            onTap: onTap,
            borderRadius: BorderRadius.circular(16),
            child: Container(
              constraints: const BoxConstraints(minHeight: 88),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                border: Border.all(color: KoubooColors.border),
                borderRadius: BorderRadius.circular(16),
              ),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(icon, color: KoubooColors.action),
                  const SizedBox(height: 8),
                  Expanded(
                    child: Center(
                      child: Text(
                        label,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.center,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class StatusBadge extends StatelessWidget {
  const StatusBadge({
    required this.label,
    required this.color,
    super.key,
  });

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(99),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        child: Text(label, style: TextStyle(color: color, fontSize: 12)),
      ),
    );
  }
}

class AssetChoiceCard extends StatelessWidget {
  const AssetChoiceCard({
    required this.title,
    required this.selected,
    required this.onTap,
    required this.onPreview,
    super.key,
  });

  final String title;
  final bool selected;
  final VoidCallback onTap;
  final VoidCallback onPreview;

  @override
  Widget build(BuildContext context) {
    return Card(
      color: selected ? KoubooColors.elevatedSurface : null,
      child: ListTile(
        minVerticalPadding: 14,
        onTap: onTap,
        leading: CircleAvatar(child: Text(title.characters.first)),
        title: Text(title),
        subtitle: Text(selected ? '当前选择' : '点击选择'),
        trailing: IconButton(
          tooltip: '预览',
          onPressed: onPreview,
          icon: const Icon(Icons.play_circle_outline),
        ),
      ),
    );
  }
}

class InlineSettingRow extends StatelessWidget {
  const InlineSettingRow({
    required this.label,
    required this.value,
    required this.control,
    super.key,
  });

  final String label;
  final String value;
  final Widget control;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        children: [
          Expanded(child: Text(label)),
          Text(value, style: const TextStyle(color: Colors.white70)),
          const SizedBox(width: 12),
          Flexible(child: control),
        ],
      ),
    );
  }
}

class SceneCard extends StatelessWidget {
  const SceneCard({
    required this.scene,
    required this.onChanged,
    required this.onPickAsset,
    super.key,
  });

  final PrototypeScene scene;
  final ValueChanged<PrototypeScene> onChanged;
  final VoidCallback onPickAsset;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    scene.title,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                Text('${scene.startSeconds}s–${scene.endSeconds}s'),
              ],
            ),
            const SizedBox(height: 12),
            SegmentedButton<PrototypeSceneMode>(
              segments: const [
                ButtonSegment(
                  value: PrototypeSceneMode.fullScreen,
                  label: Text('全屏'),
                ),
                ButtonSegment(
                  value: PrototypeSceneMode.pip,
                  label: Text('画中画'),
                ),
              ],
              selected: {scene.mode},
              onSelectionChanged: (value) {
                onChanged(scene.copyWith(mode: value.first));
              },
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                const Text('位置'),
                const SizedBox(width: 12),
                DropdownButton<String>(
                  value: scene.position,
                  items: const [
                    DropdownMenuItem(value: '居中', child: Text('居中')),
                    DropdownMenuItem(value: '左下', child: Text('左下')),
                    DropdownMenuItem(value: '右下', child: Text('右下')),
                  ],
                  onChanged: (value) {
                    if (value != null) {
                      onChanged(scene.copyWith(position: value));
                    }
                  },
                ),
                const Spacer(),
                TextButton(
                  onPressed: () {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('裁剪比例已保留为竖版画布')),
                    );
                  },
                  child: const Text('裁剪'),
                ),
              ],
            ),
            TextButton.icon(
              onPressed: onPickAsset,
              icon: const Icon(Icons.collections_outlined),
              label: const Text('替换素材'),
            ),
          ],
        ),
      ),
    );
  }
}

class BottomActionButton extends StatelessWidget {
  const BottomActionButton({
    required this.label,
    required this.onPressed,
    super.key,
  });

  final String label;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
      child: FilledButton(onPressed: onPressed, child: Text(label)),
    );
  }
}

class MockWaveform extends StatelessWidget {
  const MockWaveform({required this.playing, super.key});

  final bool playing;

  @override
  Widget build(BuildContext context) {
    final disableAnimations =
        MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    final heights = playing
        ? const [
            12.0,
            19,
            26,
            33,
            40,
            12,
            19,
            26,
            33,
            40,
            12,
            19,
            26,
            33,
            40,
            12,
            19,
            26,
            33,
            40,
            12,
            19,
          ]
        : const [
            12.0,
            16,
            20,
            12,
            16,
            20,
            12,
            16,
            20,
            12,
            16,
            20,
            12,
            16,
            20,
            12,
            16,
            20,
            12,
            16,
            20,
            12,
          ];
    return SizedBox(
      height: 48,
      child: AnimatedSwitcher(
        duration: disableAnimations
            ? Duration.zero
            : const Duration(milliseconds: 160),
        transitionBuilder: (child, animation) => FadeTransition(
          opacity: animation,
          child: child,
        ),
        child: Row(
          key: ValueKey(playing),
          mainAxisAlignment: MainAxisAlignment.spaceEvenly,
          children: [
            for (final height in heights)
              Container(
                width: 3,
                height: height.toDouble(),
                decoration: BoxDecoration(
                  color: KoubooColors.action,
                  borderRadius: BorderRadius.circular(4),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class MockPreview extends StatelessWidget {
  const MockPreview({
    required this.label,
    required this.child,
    super.key,
  });

  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return AspectRatio(
      aspectRatio: 9 / 12,
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [KoubooColors.elevatedSurface, KoubooColors.ai],
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
          ),
          borderRadius: BorderRadius.circular(24),
        ),
        child: Stack(
          children: [
            Center(child: child),
            Positioned(
              left: 16,
              bottom: 14,
              child: Text(label),
            ),
          ],
        ),
      ),
    );
  }
}
