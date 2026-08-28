from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DEBUG_MANIFEST = ROOT / "mobile" / "android" / "app" / "src" / "debug" / "AndroidManifest.xml"
MAIN_MANIFEST = ROOT / "mobile" / "android" / "app" / "src" / "main" / "AndroidManifest.xml"


def test_only_debug_builds_allow_loopback_cleartext_for_adb_reverse():
    debug = DEBUG_MANIFEST.read_text(encoding="utf-8")
    main = MAIN_MANIFEST.read_text(encoding="utf-8")

    assert 'android:usesCleartextTraffic="true"' in debug
    assert 'android:usesCleartextTraffic="true"' not in main
