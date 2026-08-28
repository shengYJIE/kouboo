import 'package:flutter/material.dart';

import '../widgets/prototype_components.dart';

class PrototypeHomePage extends StatelessWidget {
  const PrototypeHomePage({
    required this.onStart,
    required this.onOpenVoice,
    super.key,
  });

  final VoidCallback onStart;
  final VoidCallback onOpenVoice;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(16, 18, 16, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text('Kouboo',
                style: TextStyle(fontSize: 31, fontWeight: FontWeight.w800)),
            const SizedBox(height: 4),
            Text('让每一段表达，都有自己的数字人',
                style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 22),
            GradientActionCard(
              key: const Key('ai-production-hero'),
              title: 'AI 智能成片',
              subtitle: '文案、人物、声音与画面自由组合',
              icon: Icons.auto_awesome,
              onTap: onStart,
            ),
            const SizedBox(height: 28),
            Column(
              key: const Key('home-tools-section'),
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('创作工具', style: Theme.of(context).textTheme.headlineSmall),
                const SizedBox(height: 12),
                SizedBox(
                  height: 120,
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Expanded(
                        child: ModuleTile(
                            label: '定制声音',
                            icon: Icons.graphic_eq,
                            onTap: onOpenVoice),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: ModuleTile(
                            label: '定制数字人',
                            icon: Icons.face_retouching_natural,
                            onTap: () => _feedback(context, '数字人')),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: ModuleTile(
                            label: '文案提取',
                            icon: Icons.text_snippet_outlined,
                            onTap: onStart),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: ModuleTile(
                            label: '智能字幕',
                            icon: Icons.subtitles_outlined,
                            onTap: () => _feedback(context, '字幕')),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 28),
            Column(
              key: const Key('home-avatars-section'),
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                        child: Text('我的数字人',
                            style: Theme.of(context).textTheme.headlineSmall)),
                    TextButton(
                        onPressed: () => _feedback(context, '数字人资源库'),
                        child: const Text('查看全部')),
                  ],
                ),
                const SizedBox(height: 10),
                LayoutBuilder(
                  builder: (context, constraints) {
                    final cardWidth = (constraints.maxWidth - 12) / 2;
                    return Wrap(
                      spacing: 12,
                      runSpacing: 12,
                      children: [
                        SizedBox(
                          width: cardWidth,
                          height: 142,
                          child: const _AvatarPreview(name: '林汐', role: '生活方式'),
                        ),
                        SizedBox(
                          width: cardWidth,
                          height: 142,
                          child:
                              const _AvatarPreview(name: '人物 B', role: '知识讲解'),
                        ),
                        SizedBox(
                          width: cardWidth,
                          height: 142,
                          child:
                              const _AvatarPreview(name: '新建人物', role: '上传视频'),
                        ),
                      ],
                    );
                  },
                ),
              ],
            ),
            const SizedBox(height: 22),
            Card(
              child: ListTile(
                minVerticalPadding: 16,
                leading:
                    const Icon(Icons.auto_awesome, color: Color(0xFF62F4E7)),
                title: const Text('热门字幕模板'),
                subtitle: const Text('简约高亮 · 双行跟随 · 品牌标题'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => _feedback(context, '字幕模板'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _feedback(BuildContext context, String name) {
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text('$name原型入口')));
  }
}

class _AvatarPreview extends StatelessWidget {
  const _AvatarPreview({required this.name, required this.role});

  final String name;
  final String role;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
            colors: [Color(0xFF22242F), Color(0xFF3A2966)]),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const CircleAvatar(
              radius: 26,
              backgroundColor: Color(0xFF00695C),
              child: Icon(Icons.person_outline)),
          const Spacer(),
          Text(name,
              style:
                  const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
          Text(role, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
  }
}
