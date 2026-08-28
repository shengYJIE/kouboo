class PrototypeFontSpec {
  const PrototypeFontSpec(this.family, this.label);

  final String family;
  final String label;
}

class PrototypeSubtitleTemplateSpec {
  const PrototypeSubtitleTemplateSpec({
    required this.id,
    required this.label,
    required this.fontFamily,
    required this.colorValue,
    required this.enterAnimation,
    required this.exitAnimation,
    required this.enterDurationMs,
    required this.exitDurationMs,
    this.strokeColorValue = 0xFF000000,
    this.strokeWidth = 3,
    this.backgroundColorValue,
    this.backgroundPadding = 0,
    this.shadowColorValue,
    this.shadowOffset = 0,
    this.legacy = false,
  });

  final String id;
  final String label;
  final String fontFamily;
  final int colorValue;
  final String enterAnimation;
  final String exitAnimation;
  final int enterDurationMs;
  final int exitDurationMs;
  final int strokeColorValue;
  final double strokeWidth;
  final int? backgroundColorValue;
  final double backgroundPadding;
  final int? shadowColorValue;
  final double shadowOffset;
  final bool legacy;
}

const prototypeFonts = <PrototypeFontSpec>[
  PrototypeFontSpec('Noto Sans SC', '思源黑体'),
  PrototypeFontSpec('Noto Serif SC', '思源宋体'),
  PrototypeFontSpec('ZCOOL QingKe HuangYou', '站酷庆科黄油体'),
  PrototypeFontSpec('Ma Shan Zheng', '马善政毛笔楷书'),
];

const prototypeSubtitleTemplates = <PrototypeSubtitleTemplateSpec>[
  PrototypeSubtitleTemplateSpec(
    id: 'simple_fade',
    label: '简约淡入',
    fontFamily: 'Noto Sans SC',
    colorValue: 0xFFFFFFFF,
    enterAnimation: 'fade_in',
    exitAnimation: 'fade_out',
    enterDurationMs: 220,
    exitDurationMs: 180,
  ),
  PrototypeSubtitleTemplateSpec(
    id: 'yellow_bounce',
    label: '醒目弹跳',
    fontFamily: 'ZCOOL QingKe HuangYou',
    colorValue: 0xFFFFE044,
    enterAnimation: 'bounce',
    exitAnimation: 'zoom_out',
    enterDurationMs: 280,
    exitDurationMs: 180,
  ),
  PrototypeSubtitleTemplateSpec(
    id: 'serif_rise',
    label: '雅致上移',
    fontFamily: 'Noto Serif SC',
    colorValue: 0xFF181818,
    enterAnimation: 'rise',
    exitAnimation: 'float_up',
    enterDurationMs: 260,
    exitDurationMs: 220,
    strokeWidth: 0,
    backgroundColorValue: 0xEBFFFFFF,
    backgroundPadding: 14,
  ),
  PrototypeSubtitleTemplateSpec(
    id: 'red_zoom',
    label: '红底缩放',
    fontFamily: 'ZCOOL QingKe HuangYou',
    colorValue: 0xFFFFFFFF,
    enterAnimation: 'zoom',
    exitAnimation: 'zoom_out',
    enterDurationMs: 240,
    exitDurationMs: 180,
    strokeWidth: 0,
    backgroundColorValue: 0xF2D61F32,
    backgroundPadding: 16,
  ),
  PrototypeSubtitleTemplateSpec(
    id: 'cyan_slide',
    label: '科技滑行',
    fontFamily: 'Noto Sans SC',
    colorValue: 0xFF34E7EB,
    enterAnimation: 'slide_left',
    exitAnimation: 'slide_left',
    enterDurationMs: 260,
    exitDurationMs: 220,
    strokeColorValue: 0xFF052246,
    strokeWidth: 4,
  ),
  PrototypeSubtitleTemplateSpec(
    id: 'gold_float',
    label: '沉稳鎏金',
    fontFamily: 'Ma Shan Zheng',
    colorValue: 0xFFF5C451,
    enterAnimation: 'float_up',
    exitAnimation: 'float_up',
    enterDurationMs: 280,
    exitDurationMs: 240,
    strokeWidth: 1,
    shadowColorValue: 0xD916120C,
    shadowOffset: 4,
  ),
];

const prototypeLegacySubtitleTemplates = <PrototypeSubtitleTemplateSpec>[
  PrototypeSubtitleTemplateSpec(
    id: 'simple_white',
    label: '旧版模板',
    fontFamily: 'Noto Sans CJK SC',
    colorValue: 0xFFFFFFFF,
    enterAnimation: 'none',
    exitAnimation: 'none',
    enterDurationMs: 0,
    exitDurationMs: 0,
    legacy: true,
  ),
  PrototypeSubtitleTemplateSpec(
    id: 'yellow_outline',
    label: '旧版模板',
    fontFamily: 'Noto Sans CJK SC',
    colorValue: 0xFFFFDD00,
    enterAnimation: 'none',
    exitAnimation: 'none',
    enterDurationMs: 0,
    exitDurationMs: 0,
    legacy: true,
  ),
  PrototypeSubtitleTemplateSpec(
    id: 'white_box',
    label: '旧版模板',
    fontFamily: 'Noto Sans CJK SC',
    colorValue: 0xFFFFFFFF,
    enterAnimation: 'none',
    exitAnimation: 'none',
    enterDurationMs: 0,
    exitDurationMs: 0,
    legacy: true,
  ),
];
