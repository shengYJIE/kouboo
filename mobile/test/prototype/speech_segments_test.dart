import 'package:flutter_test/flutter_test.dart';

import 'package:kouboo/features/prototype/speech_segments.dart';

void main() {
  test('splits Chinese script into ordered speech segments', () {
    final result = splitSpeechSegments('第一句。第二句！第三句？');

    expect(result.map((item) => item.text), ['第一句。', '第二句！', '第三句？']);
    expect(result.map((item) => item.order), [0, 1, 2]);
  });

  test('creates one material card per sentence stop only', () {
    final result = splitSpeechSegments(
      '这是一段超过四十二字但不应该被逗号拆开的文案，继续说明内容；仍然属于同一句并且继续补充足够多的文字。下一句！最后一句？',
    );

    expect(result.map((item) => item.text).toList(), [
      '这是一段超过四十二字但不应该被逗号拆开的文案，继续说明内容；仍然属于同一句并且继续补充足够多的文字。',
      '下一句！',
      '最后一句？',
    ]);
  });

  test('preserves matching segment config and clears changed segments', () {
    final old = [
      SpeechSegment(id: 's1', text: '甲。', order: 0, overlayAssetId: 11),
      SpeechSegment(id: 's2', text: '乙。', order: 1, overlayAssetId: 12),
    ];

    final result = matchSpeechSegments(old, '甲。丙。');

    expect(result[0].id, 's1');
    expect(result[0].overlayAssetId, 11);
    expect(result[1].id, isNot('s2'));
    expect(result[1].overlayAssetId, isNull);
  });
}
