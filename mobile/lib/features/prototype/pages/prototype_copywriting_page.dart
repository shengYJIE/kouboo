import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../projects/models/project.dart';
import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../widgets/prototype_components.dart';
import 'prototype_script_page.dart';

class PrototypeCopywritingPage extends ConsumerStatefulWidget {
  const PrototypeCopywritingPage({super.key});

  @override
  ConsumerState<PrototypeCopywritingPage> createState() =>
      _PrototypeCopywritingPageState();
}

class _PrototypeCopywritingPageState
    extends ConsumerState<PrototypeCopywritingPage> {
  static const _templates = <String, String>{
    'xiaohongshu_seeding': '小红书种草',
    'douyin_short_video': '抖音短视频',
    'moments_marketing': '朋友圈营销',
    'professional_review': '专业测评',
    'storytelling': '故事讲述',
  };

  final _productController = TextEditingController();
  final _lengthController = TextEditingController(text: '200');
  final _sellingPointsController = TextEditingController();
  final _audienceController = TextEditingController();
  final _promotionController = TextEditingController();
  final _personaController = TextEditingController();
  String _template = 'douyin_short_video';
  String? _error;

  @override
  void dispose() {
    for (final controller in [
      _productController,
      _lengthController,
      _sellingPointsController,
      _audienceController,
      _promotionController,
      _personaController,
    ]) {
      controller.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final sync = ref.watch(
      prototypeStoreProvider.select(
        (state) => (status: state.syncStatus, error: state.syncError),
      ),
    );
    final loading = sync.status == SyncStatus.syncing;
    return KoubooPageScaffold(
      title: 'AI 文案定制',
      bottomAction: BottomActionButton(
        label: loading ? '正在生成文案...' : '立即生成',
        onPressed: loading ? null : _submit,
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
        children: [
          Text(
            '告诉 AI 你想推广什么',
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          const SizedBox(height: 6),
          const Text('生成结果会进入整段文案编辑页，确认后再用于口播。'),
          const SizedBox(height: 18),
          _label('写作模板'),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final entry in _templates.entries)
                ChoiceChip(
                  label: Text(entry.value),
                  selected: _template == entry.key,
                  onSelected: (_) => setState(() => _template = entry.key),
                ),
            ],
          ),
          const SizedBox(height: 14),
          _input(_productController, '产品名称（必填）'),
          const SizedBox(height: 10),
          _input(_sellingPointsController, '产品卖点', maxLines: 3),
          const SizedBox(height: 10),
          _input(_audienceController, '适用人群'),
          const SizedBox(height: 10),
          _input(_promotionController, '优惠活动'),
          const SizedBox(height: 10),
          _input(_personaController, '人设风格'),
          const SizedBox(height: 10),
          _input(
            _lengthController,
            '字数限制（50-2000）',
            keyboard: TextInputType.number,
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(_error!, style: const TextStyle(color: Colors.redAccent)),
          ],
          if (sync.status == SyncStatus.error && sync.error != null) ...[
            const SizedBox(height: 8),
            Text(sync.error!, style: const TextStyle(color: Colors.redAccent)),
          ],
        ],
      ),
    );
  }

  Widget _label(String value) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(value, style: const TextStyle(fontWeight: FontWeight.w700)),
      );

  Widget _input(
    TextEditingController controller,
    String label, {
    int maxLines = 1,
    TextInputType? keyboard,
  }) {
    return TextField(
      controller: controller,
      maxLines: maxLines,
      keyboardType: keyboard,
      decoration: InputDecoration(labelText: label, alignLabelWithHint: true),
    );
  }

  Future<void> _submit() async {
    final product = _productController.text.trim();
    final length = int.tryParse(_lengthController.text.trim());
    setState(() {
      _error = product.isEmpty
          ? '请填写产品名称'
          : length == null || length < 50 || length > 2000
              ? '字数限制需在 50 到 2000 之间'
              : null;
    });
    if (_error != null) return;

    final ok =
        await ref.read(prototypeStoreProvider.notifier).generateMarketingCopy(
              CopywritingBrief(
                template: _template,
                maxLength: length!,
                productName: product,
                sellingPoints: _optional(_sellingPointsController),
                targetAudience: _optional(_audienceController),
                promotion: _optional(_promotionController),
                personaStyle: _optional(_personaController),
              ),
            );
    if (!mounted || !ok) return;
    unawaited(
      Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(builder: (_) => const PrototypeScriptPage()),
      ),
    );
  }

  String? _optional(TextEditingController controller) {
    final value = controller.text.trim();
    return value.isEmpty ? null : value;
  }
}
