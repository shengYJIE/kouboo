import 'package:flutter/material.dart';

const prototypeColorPresets = <int>[
  0xFFFFFFFF,
  0xFF181818,
  0xFFFFE044,
  0xFFFF4D5E,
  0xFF34E7EB,
  0xFFF5C451,
  0xFF5B8CFF,
  0xFF7C4DFF,
  0xFFFF8A3D,
  0xFF38C976,
  0xFFFF78C8,
  0xFFB9C0CC,
];

Future<int?> showPrototypeColorPicker(
  BuildContext context, {
  required int initialColor,
}) {
  return showDialog<int>(
    context: context,
    builder: (_) => PrototypeColorPickerDialog(initialColor: initialColor),
  );
}

class PrototypeColorPickerDialog extends StatefulWidget {
  const PrototypeColorPickerDialog({required this.initialColor, super.key});

  final int initialColor;

  @override
  State<PrototypeColorPickerDialog> createState() =>
      _PrototypeColorPickerDialogState();
}

class _PrototypeColorPickerDialogState
    extends State<PrototypeColorPickerDialog> {
  late HSVColor _hsv;

  @override
  void initState() {
    super.initState();
    _hsv = HSVColor.fromColor(Color(widget.initialColor));
  }

  int get _value => _hsv.toColor().toARGB32();

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('选择颜色'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              key: const Key('selected-color-preview'),
              width: double.infinity,
              height: 48,
              decoration: BoxDecoration(
                color: Color(_value),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: Theme.of(context).dividerColor),
              ),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final color in prototypeColorPresets)
                  InkWell(
                    key: ValueKey(
                      'color-preset-${color.toRadixString(16).padLeft(8, '0')}',
                    ),
                    onTap: () => setState(
                      () => _hsv = HSVColor.fromColor(Color(color)),
                    ),
                    borderRadius: BorderRadius.circular(18),
                    child: CircleAvatar(
                      radius: 18,
                      backgroundColor: Color(color),
                    ),
                  ),
              ],
            ),
            _slider(
              '色相',
              _hsv.hue,
              0,
              360,
              (value) => _hsv = _hsv.withHue(value),
            ),
            _slider(
              '饱和度',
              _hsv.saturation,
              0,
              1,
              (value) => _hsv = _hsv.withSaturation(value),
            ),
            _slider(
              '亮度',
              _hsv.value,
              0,
              1,
              (value) => _hsv = _hsv.withValue(value),
            ),
            _slider(
              '透明度',
              _hsv.alpha,
              0,
              1,
              (value) => _hsv = _hsv.withAlpha(value),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('取消'),
        ),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(_value),
          child: const Text('确定'),
        ),
      ],
    );
  }

  Widget _slider(
    String label,
    double value,
    double min,
    double max,
    HSVColor Function(double value) update,
  ) {
    return Row(
      children: [
        SizedBox(width: 52, child: Text(label)),
        Expanded(
          child: Slider(
            value: value.clamp(min, max),
            min: min,
            max: max,
            onChanged: (next) => setState(() => _hsv = update(next)),
          ),
        ),
      ],
    );
  }
}

class PrototypeColorControls extends StatelessWidget {
  const PrototypeColorControls({
    required this.keyPrefix,
    required this.value,
    required this.onChanged,
    super.key,
  });

  final String keyPrefix;
  final int value;
  final ValueChanged<int> onChanged;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 10,
      runSpacing: 10,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        for (final color in prototypeColorPresets)
          InkWell(
            key: ValueKey('$keyPrefix-color-$color'),
            onTap: () => onChanged(color),
            borderRadius: BorderRadius.circular(20),
            child: CircleAvatar(
              radius: value == color ? 20 : 18,
              backgroundColor: Color(color),
              child: value == color ? const Icon(Icons.check, size: 16) : null,
            ),
          ),
        OutlinedButton.icon(
          key: Key('$keyPrefix-custom-color'),
          onPressed: () async {
            final color = await showPrototypeColorPicker(
              context,
              initialColor: value,
            );
            if (color != null) onChanged(color);
          },
          icon: const Icon(Icons.palette_outlined),
          label: const Text('更多颜色'),
        ),
      ],
    );
  }
}
