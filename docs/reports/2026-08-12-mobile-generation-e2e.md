# Mobile generation candidate verification

Date: 2026-08-12

Candidate commits: `c789a55..e4e9d7a`

## Local gates

- Flutter format: pass (`dart format --output=none --set-exit-if-changed lib test`).
- Flutter analyzer: pass with zero errors and zero warnings using
  `flutter analyze --no-fatal-infos --no-fatal-warnings`; 533 existing style
  infos remain and are not release-blocking.
- Flutter tests: 182 passed.
- Backend tests: 401 passed.
- GPU Worker tests: 375 passed, 120 skipped because real models are not
  available on the Windows development host.
- Release build: pass, application ID `cn.huameiwenhua.kouboo`, API base
  `https://api.huameiwenhua.cn`.

## Android device gate

- Device: PHK110 (`77820727`).
- Release APK installed with `adb install -r`: pass.
- Process launch: pass.
- Home page rendering: pass.
- AI generation entry and Douyin link input page navigation: pass.
- Crash scan after launch/navigation: no app crash found.

The complete real generation flow remains pending until the same candidate
Backend and RTX Worker are available together. No production service was
changed during this gate.

## Artifact

- APK: `mobile/build/app/outputs/flutter-apk/app-release.apk`
- Size: 56,405,460 bytes
- SHA-256: `DC39A69E409D01CA440AD9402F3C06480F51BB9715BEFA8287AB558F5360F8F0`

