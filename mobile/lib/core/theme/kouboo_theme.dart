import 'package:flutter/material.dart';

abstract final class KoubooColors {
  static const canvas = Color(0xFF101117);
  static const surface = Color(0xFF171821);
  static const elevatedSurface = Color(0xFF22242F);
  static const border = Color(0xFF303342);
  static const action = Color(0xFF62F4E7);
  static const ai = Color(0xFF5B2DCC);
  static const warning = Color(0xFFF4B35F);
  static const error = Color(0xFFFF7B8A);
}

ThemeData koubooDarkTheme() {
  final scheme = ColorScheme.fromSeed(
    seedColor: KoubooColors.action,
    brightness: Brightness.dark,
    surface: KoubooColors.surface,
    error: KoubooColors.error,
  );
  final rounded = RoundedRectangleBorder(
    borderRadius: BorderRadius.circular(16),
  );

  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.dark,
    scaffoldBackgroundColor: KoubooColors.canvas,
    colorScheme: scheme,
    appBarTheme: const AppBarTheme(
      centerTitle: false,
      elevation: 0,
      backgroundColor: KoubooColors.canvas,
      surfaceTintColor: Colors.transparent,
    ),
    cardTheme: CardThemeData(
      color: KoubooColors.surface,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: rounded.copyWith(
        side: const BorderSide(color: KoubooColors.border),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size.fromHeight(52),
        backgroundColor: KoubooColors.action,
        foregroundColor: KoubooColors.canvas,
        shape: rounded,
        textStyle: const TextStyle(fontWeight: FontWeight.w700),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: KoubooColors.elevatedSurface,
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: const BorderSide(color: KoubooColors.border),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: const BorderSide(color: KoubooColors.border),
      ),
    ),
    navigationBarTheme: const NavigationBarThemeData(
      backgroundColor: KoubooColors.surface,
      indicatorColor: KoubooColors.elevatedSurface,
      labelTextStyle: WidgetStatePropertyAll(TextStyle(fontSize: 12)),
    ),
    sliderTheme: const SliderThemeData(
      activeTrackColor: KoubooColors.action,
      thumbColor: KoubooColors.action,
    ),
    switchTheme: const SwitchThemeData(
      thumbColor: WidgetStatePropertyAll(KoubooColors.action),
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: KoubooColors.surface,
      modalBackgroundColor: KoubooColors.surface,
      showDragHandle: true,
    ),
  );
}
