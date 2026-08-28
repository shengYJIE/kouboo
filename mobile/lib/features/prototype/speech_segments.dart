/// A sentence-sized piece of the final narration script.
class SpeechSegment {
  const SpeechSegment({
    required this.id,
    required this.text,
    required this.order,
    this.overlayAssetId,
    this.insertAssetId,
    this.overlayPosition = 'top_right',
    this.insertDurationSeconds = 3,
  });

  final String id;
  final String text;
  final int order;
  final int? overlayAssetId;
  final int? insertAssetId;
  final String overlayPosition;
  final int insertDurationSeconds;

  SpeechSegment copyWith({
    String? id,
    String? text,
    int? order,
    Object? overlayAssetId = _unset,
    Object? insertAssetId = _unset,
    String? overlayPosition,
    int? insertDurationSeconds,
  }) {
    return SpeechSegment(
      id: id ?? this.id,
      text: text ?? this.text,
      order: order ?? this.order,
      overlayAssetId: identical(overlayAssetId, _unset)
          ? this.overlayAssetId
          : overlayAssetId as int?,
      insertAssetId: identical(insertAssetId, _unset)
          ? this.insertAssetId
          : insertAssetId as int?,
      overlayPosition: overlayPosition ?? this.overlayPosition,
      insertDurationSeconds:
          insertDurationSeconds ?? this.insertDurationSeconds,
    );
  }
}

const _unset = Object();

/// Split the final script without dropping punctuation or meaningful line breaks.
List<SpeechSegment> splitSpeechSegments(String script) {
  final normalized = script.replaceAll(RegExp(r'\s+'), ' ').trim();
  if (normalized.isEmpty) return const [];

  final parts = normalized
      .split(RegExp(r'(?<=[。！？.!?])'))
      .map((value) => value.trim())
      .where((value) => value.isNotEmpty)
      .toList();
  return [
    for (var index = 0; index < parts.length; index++)
      SpeechSegment(
          id: 'segment-${index + 1}', text: parts[index], order: index),
  ];
}

/// Rebuild segments after a script edit while retaining only exact text matches.
List<SpeechSegment> matchSpeechSegments(
  List<SpeechSegment> previous,
  String script,
) {
  final fresh = splitSpeechSegments(script);
  final available = <String, SpeechSegment>{
    for (final segment in previous) segment.text: segment,
  };
  final usedIds = <String>{};
  var generated = 0;
  return [
    for (final segment in fresh)
      (() {
        final old = available.remove(segment.text);
        if (old != null && usedIds.add(old.id)) {
          return old.copyWith(order: segment.order, text: segment.text);
        }
        String id;
        do {
          generated += 1;
          id = 'segment-new-$generated';
        } while (!usedIds.add(id));
        return segment.copyWith(id: id);
      })(),
  ];
}
