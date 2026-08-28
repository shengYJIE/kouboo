import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../prototype_state.dart';
import '../prototype_fixtures.dart';
import '../widgets/prototype_components.dart';
import 'prototype_production_page.dart';
import '../../projects/models/project.dart';

class PrototypeScriptPage extends ConsumerStatefulWidget {
  const PrototypeScriptPage({super.key});

  @override
  ConsumerState<PrototypeScriptPage> createState() =>
      _PrototypeScriptPageState();
}

class _PrototypeScriptPageState extends ConsumerState<PrototypeScriptPage> {
  late final TextEditingController _controller;
  var _style = '更口语';

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(
        text: ref.read(prototypeStoreProvider).draft.script);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || _controller.text.trim().isEmpty) return;
      ref.read(prototypeStoreProvider.notifier).runComplianceCheck();
    });
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final script = ref.watch(
      prototypeStoreProvider.select((state) => state.draft.script),
    );
    final compliance = ref.watch(
      prototypeStoreProvider.select((state) => state.compliance),
    );
    final rewritePreview = ref.watch(
      prototypeStoreProvider.select((state) => state.rewritePreview),
    );
    final sync = ref.watch(
      prototypeStoreProvider.select(
        (state) => (status: state.syncStatus, error: state.syncError),
      ),
    );
    final store = ref.read(prototypeStoreProvider.notifier);
    final canContinue =
        script.trim().isNotEmpty && compliance == ComplianceStatus.passed;

    return KoubooPageScaffold(
      title: '编辑与优化',
      bottomAction: BottomActionButton(
        label: '下一步',
        onPressed: canContinue
            ? () {
                unawaited(store.saveRemote());
                Navigator.of(context).push(MaterialPageRoute<void>(
                    builder: (_) => const PrototypeProductionPage()));
              }
            : null,
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 20),
        children: [
          const _StageProgress(current: 1),
          const SizedBox(height: 20),
          Row(
            children: [
              Expanded(
                  child: Text('整段文案',
                      style: Theme.of(context).textTheme.headlineSmall)),
              Text('${script.length} 字',
                  style: Theme.of(context).textTheme.bodySmall),
            ],
          ),
          const SizedBox(height: 6),
          const Text('自动分段用于后续画面编排，你仍然可以编辑整段内容。'),
          const SizedBox(height: 14),
          TextField(
            controller: _controller,
            minLines: 10,
            maxLines: 16,
            onChanged: (value) {
              store.updateScript(value);
              if (value.trim().isNotEmpty) {
                store.runComplianceCheck();
              }
            },
            decoration: const InputDecoration(
                hintText: '输入整段口播文案', alignLabelWithHint: true),
          ),
          const SizedBox(height: 20),
          Text('AI 文案改写', style: Theme.of(context).textTheme.titleLarge),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final style in ['更口语', '更生动', '更简洁'])
                ChoiceChip(
                    label: Text(style),
                    selected: _style == style,
                    onSelected: (_) => setState(() => _style = style)),
            ],
          ),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: sync.status == SyncStatus.syncing
                ? null
                : () => unawaited(store.previewRewriteRemote(
                    _remoteRewriteStyle(_style),
                    displayStyle: _style)),
            icon: const Icon(Icons.auto_awesome),
            label: Text(
              sync.status == SyncStatus.syncing ? '正在改写...' : '生成改写预览',
            ),
          ),
          if (sync.status == SyncStatus.error && sync.error != null) ...[
            const SizedBox(height: 8),
            Text(
              sync.error!,
              style: const TextStyle(color: Colors.redAccent),
            ),
          ],
          if (rewritePreview case final preview?) ...[
            const SizedBox(height: 14),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('AI 改写预览',
                        style: TextStyle(fontWeight: FontWeight.w700)),
                    const SizedBox(height: 8),
                    Text(preview),
                    const SizedBox(height: 14),
                    Row(
                      children: [
                        Expanded(
                            child: TextButton(
                                onPressed: store.discardRewrite,
                                child: const Text('保留原文'))),
                        Expanded(
                          child: FilledButton(
                            onPressed: () {
                              store.confirmRewrite();
                              _controller.text =
                                  ref.read(prototypeStoreProvider).draft.script;
                              store.runComplianceCheck();
                            },
                            child: const Text('确认替换'),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ],
          const SizedBox(height: 20),
          _ComplianceCard(status: compliance),
        ],
      ),
    );
  }

  RewriteStyle _remoteRewriteStyle(String style) {
    if (style.contains('生动')) return RewriteStyle.humorous;
    if (style.contains('简洁')) return RewriteStyle.professional;
    return RewriteStyle.casual;
  }
}

class _ComplianceCard extends StatelessWidget {
  const _ComplianceCard({required this.status});

  final ComplianceStatus status;

  @override
  Widget build(BuildContext context) {
    final (icon, color, title, subtitle) = switch (status) {
      ComplianceStatus.passed => (
          Icons.verified,
          const Color(0xFF62F4E7),
          '内容合规，可以继续',
          '模拟检测已完成'
        ),
      ComplianceStatus.needsChanges => (
          Icons.warning_amber,
          const Color(0xFFF4B35F),
          '需要修改后再继续',
          '检测到需要调整的表达'
        ),
      ComplianceStatus.checking => (
          Icons.sync,
          const Color(0xFFF4B35F),
          '正在检查内容合规性…',
          '请稍候'
        ),
      ComplianceStatus.unchecked => (
          Icons.shield_outlined,
          Colors.white54,
          '等待合规检测',
          '输入文案后自动检测'
        ),
    };
    return Card(
      child: ListTile(
        leading: Icon(icon, color: color),
        title: Text(title),
        subtitle: Text(subtitle),
      ),
    );
  }
}

class _StageProgress extends StatelessWidget {
  const _StageProgress({required this.current});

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
                        borderRadius: BorderRadius.circular(4))),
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
