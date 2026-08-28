# Kouboo Cover Title and Dynamic Subtitle Customization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a production-candidate Android/ECS/RTX implementation in which users can position and style a separate project cover title and select six whole-caption animated subtitle templates with consistent bundled Chinese fonts.

**Architecture:** Keep project visual settings inside the existing versioned `config_json`, validate and sanitize them at the ECS boundary, and resolve trusted template IDs inside the Worker. Reuse the current FFmpeg cover renderer and ASS subtitle renderer; publish the titled cover through the existing `preview_object_key` contract and preserve the locked video, queue, TTS, lipsync, scene, playback, and save paths.

**Tech Stack:** Flutter/Riverpod, FastAPI/Pydantic 2/SQLAlchemy 2, Python 3.11/pytest, FFmpeg/libass, OSS, Android release build.

---

## Execution boundaries

- Approved design: `docs/superpowers/specs/2026-08-18-title-subtitle-customization-design.md`.
- Candidate base: `210bd5605317357ff848b4e70d30b6e78c74b4da`.
- Work only in a new worktree outside the dirty source worktree; create it with `superpowers:using-git-worktrees` at execution time.
- Do not modify `D:\kouboo` user changes, automatically merge, push, rebase, reset, clean, or delete user files.
- No Alembic migration is needed or permitted.
- Tasks 2–6 modify shared visual contracts and run serially. Tasks 7–9 modify shared Flutter state/page files and run serially. Do not assign two writers to the same worktree.
- ECS/RTX isolation deployment and Android installation are explicit approval gates. Production API/Caddy/Worker cutover is outside this plan and needs a later, separate approval.
- Do not update `docs/acceptance/memory.yaml` until the user personally passes Android E2E.

## Dependency graph

```text
Task 0 worktree/baseline
  └─ Task 1 canonical font bundle
       ├─ Task 2 Backend visual contract
       └─ Task 3 Worker font verification
            └─ Task 4 trusted subtitle templates
                 └─ Task 5 ASS entry/stable/exit rendering
                      └─ Task 6 cover + generation wiring
                           └─ Task 7 Flutter state/serialization
                                └─ Task 8 Flutter preview widgets
                                     └─ Task 9 editor/project refresh integration
                                          └─ Task 10 full local verification/review
                                               └─ Task 11 isolated ECS/RTX/Android acceptance
```

## File map

**Create**

- `mobile/assets/fonts/NotoSansSC-VariableFont_wght.ttf` — canonical sans-serif font asset.
- `mobile/assets/fonts/NotoSerifSC-VariableFont_wght.ttf` — canonical serif font asset.
- `mobile/assets/fonts/ZCOOLQingKeHuangYou-Regular.ttf` — canonical display font asset.
- `mobile/assets/fonts/MaShanZheng-Regular.ttf` — canonical brush font asset.
- `mobile/assets/fonts/OFL-NotoSansSC.txt`, `OFL-NotoSerifSC.txt`, `OFL-ZCOOLQingKeHuangYou.txt`, `OFL-MaShanZheng.txt` — redistributable license evidence.
- `mobile/assets/fonts/manifest.json` — filenames, family names, sources, licenses, and SHA-256 values.
- `scripts/vendor-render-fonts.ps1` — resolve one Google Fonts commit, download the four fonts/licenses, and generate the manifest.
- `backend/app/projects/visual_config.py` — trusted project visual schemas, legacy compatibility, and sanitization.
- `backend/tests/projects/test_visual_config.py` — visual contract tests.
- `gpu_worker/worker/media/font_registry.py` — manifest/hash validation and exact font lookup.
- `gpu_worker/worker/media/caption_templates.py` — six new dynamic and three legacy static template definitions.
- `gpu_worker/tests/media/test_font_registry.py` — missing/hash/family contract tests.
- `gpu_worker/tests/media/test_caption_templates.py` — template registry tests.
- `mobile/lib/features/prototype/prototype_text_styles.dart` — Flutter font/template metadata and legacy compatibility.
- `mobile/lib/features/prototype/widgets/prototype_color_picker.dart` — dependency-free ARGB picker.
- `mobile/lib/features/prototype/widgets/prototype_text_previews.dart` — cover drag preview and animated caption preview.
- `mobile/test/prototype/prototype_text_previews_test.dart` — preview motion and drag safety tests.
- `docs/reports/2026-08-18-title-subtitle-acceptance.md` — candidate evidence, created only after execution.

**Modify**

- `mobile/pubspec.yaml`
- `mobile/lib/features/prototype/prototype_state.dart`
- `mobile/lib/features/prototype/prototype_fixtures.dart`
- `mobile/lib/features/prototype/pages/prototype_text_style_page.dart`
- `mobile/lib/features/prototype/pages/prototype_production_page.dart`
- `mobile/test/prototype/prototype_state_test.dart`
- `mobile/test/prototype/prototype_remote_coordinator_test.dart`
- `mobile/test/prototype/prototype_text_style_page_test.dart`
- `mobile/test/prototype/prototype_creation_flow_test.dart`
- `backend/app/renders/caption_schemas.py`
- `backend/app/api/projects.py`
- `backend/app/projects/generation_service.py`
- `backend/tests/test_projects.py`
- `backend/tests/projects/test_task_dispatch.py`
- `gpu_worker/worker/runner.py`
- `gpu_worker/worker/generation.py`
- `gpu_worker/worker/media/captions.py`
- `gpu_worker/worker/media/cover.py`
- `gpu_worker/tests/test_runner.py`
- `gpu_worker/tests/integration/test_generation_contract.py`
- `gpu_worker/tests/media/test_captions.py`
- `gpu_worker/tests/media/test_cover.py`
- `gpu_worker/tests/media/test_final_render.py`

### Task 0: Create the isolated implementation worktree and capture the baseline

**Files:**
- Add in worktree: `docs/superpowers/specs/2026-08-18-title-subtitle-customization-design.md`
- Add in worktree: `docs/superpowers/plans/2026-08-18-title-subtitle-customization-implementation.md`

- [ ] **Step 1: Load the worktree skill and verify the candidate base**

Run:

```powershell
git -C D:\kouboo rev-parse --show-toplevel
git -C D:\kouboo rev-parse 210bd5605317357ff848b4e70d30b6e78c74b4da^{commit}
git -C D:\kouboo worktree list --porcelain
```

Expected: the repository root is `D:/kouboo`, the commit resolves exactly, and the chosen target is not already registered.

- [ ] **Step 2: Create a new branch and worktree**

Run after following `superpowers:using-git-worktrees`:

```powershell
git -C D:\kouboo worktree add D:\kouboo\.worktrees\title-subtitle-customization -b codex/title-subtitle-customization 210bd5605317357ff848b4e70d30b6e78c74b4da
git -C D:\kouboo\.worktrees\title-subtitle-customization status --short --branch
```

Expected: branch `codex/title-subtitle-customization`, clean status, HEAD `210bd560...`.

- [ ] **Step 3: Add the approved spec and this plan with `apply_patch`**

Copy the exact approved document contents from `D:\kouboo\docs\superpowers\...` into the same paths in the new worktree using `apply_patch`, then run:

```powershell
git status --short
git diff --check
```

Expected: only the two approved documents are new; no whitespace errors.

- [ ] **Step 4: Run baseline focused suites before product edits**

Run:

```powershell
cd D:\kouboo\.worktrees\title-subtitle-customization\backend
python -m pytest tests/test_projects.py tests/projects/test_task_dispatch.py tests/renders/test_cover.py tests/renders/test_caption_styles.py -q
cd ..\gpu_worker
python -m pytest tests/media/test_captions.py tests/media/test_cover.py tests/media/test_final_render.py tests/integration/test_generation_contract.py -q
cd ..\mobile
flutter pub get
flutter analyze --no-fatal-infos
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_state_test.dart test/prototype/prototype_remote_coordinator_test.dart -r expanded
```

Expected: all baseline commands pass. Flutter may report the recorded baseline `info` debt, but must report no errors or warnings. If a baseline fails, record the exact pre-existing failure and stop before implementation.

- [ ] **Step 5: Commit the approved documents**

```powershell
git add -- docs/superpowers/specs/2026-08-18-title-subtitle-customization-design.md docs/superpowers/plans/2026-08-18-title-subtitle-customization-implementation.md
git commit -m "docs: specify cover title and dynamic subtitles"
```

Expected: one documentation-only commit.

### Task 1: Vendor one canonical, licensed font bundle

**Files:**
- Create: `mobile/assets/fonts/*.ttf`
- Create: `mobile/assets/fonts/OFL-*.txt`
- Create: `mobile/assets/fonts/manifest.json`
- Modify: `mobile/pubspec.yaml`

- [ ] **Step 1: Write a failing manifest integrity test**

Create `gpu_worker/tests/media/test_font_registry.py` with the contract used by later code:

```python
import hashlib
import json
from pathlib import Path

FONT_DIR = Path(__file__).parents[3] / "mobile" / "assets" / "fonts"


def test_font_manifest_matches_vendored_files():
    manifest = json.loads((FONT_DIR / "manifest.json").read_text("utf-8"))
    assert {item["id"] for item in manifest["fonts"]} == {
        "noto_sans_sc", "noto_serif_sc", "zcool_qingke_huangyou", "ma_shan_zheng"
    }
    for item in manifest["fonts"]:
        path = FONT_DIR / item["file"]
        assert path.is_file() and path.stat().st_size > 100_000
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
        assert (FONT_DIR / item["license_file"]).is_file()
```

- [ ] **Step 2: Run the test and verify RED**

Run:

```powershell
cd gpu_worker
python -m pytest tests/media/test_font_registry.py -q
```

Expected: FAIL because `mobile/assets/fonts/manifest.json` does not exist.

- [ ] **Step 3: Download the four official OFL font files and license texts**

Use these official Google Fonts repository paths and keep the listed filenames:

```text
https://github.com/google/fonts/raw/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf
https://github.com/google/fonts/raw/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf
https://github.com/google/fonts/raw/main/ofl/zcoolqingkehuangyou/ZCOOLQingKeHuangYou-Regular.ttf
https://github.com/google/fonts/raw/main/ofl/mashanzheng/MaShanZheng-Regular.ttf
```

Create `scripts/vendor-render-fonts.ps1`. It must call the GitHub commits API once to resolve `google/fonts` `main` to a 40-character commit, download all font/license files through `raw.githubusercontent.com/google/fonts/$commit/...`, rename the variable files to `NotoSansSC-VariableFont_wght.ttf` and `NotoSerifSC-VariableFont_wght.ttf`, compute lowercase SHA-256 with `Get-FileHash`, and generate `manifest.json`. The script must fail if the commit is not 40 lowercase hex characters, any font is smaller than 100,000 bytes, any license is missing, or the four IDs/families are not unique.

- [ ] **Step 4: Generate and inspect the complete manifest**

Run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\vendor-render-fonts.ps1
Get-Content -Raw -Encoding UTF8 mobile\assets\fonts\manifest.json | ConvertFrom-Json | ConvertTo-Json -Depth 5
Get-FileHash -Algorithm SHA256 mobile\assets\fonts\*.ttf
```

Expected: `schema_version=1`; exactly four entries; immutable raw GitHub URLs containing the same resolved 40-character commit; four distinct lowercase 64-character hashes; all four OFL files present. The generated manifest is the authoritative actual content.

- [ ] **Step 5: Register all fonts in Flutter**

Add exact `flutter.fonts` entries in `mobile/pubspec.yaml`:

```yaml
  fonts:
    - family: Noto Sans SC
      fonts:
        - asset: assets/fonts/NotoSansSC-VariableFont_wght.ttf
    - family: Noto Serif SC
      fonts:
        - asset: assets/fonts/NotoSerifSC-VariableFont_wght.ttf
    - family: ZCOOL QingKe HuangYou
      fonts:
        - asset: assets/fonts/ZCOOLQingKeHuangYou-Regular.ttf
    - family: Ma Shan Zheng
      fonts:
        - asset: assets/fonts/MaShanZheng-Regular.ttf
```

- [ ] **Step 6: Run integrity and Flutter asset checks**

```powershell
cd gpu_worker
python -m pytest tests/media/test_font_registry.py -q
cd ..\mobile
flutter pub get
flutter analyze --no-fatal-infos
```

Expected: manifest integrity PASS and Flutter resolves all assets.

- [ ] **Step 7: Commit**

```powershell
git add -- mobile/assets/fonts mobile/pubspec.yaml scripts/vendor-render-fonts.ps1 gpu_worker/tests/media/test_font_registry.py
git commit -m "build: vendor licensed subtitle fonts"
```

### Task 2: Add the trusted Backend visual contract

**Files:**
- Create: `backend/app/projects/visual_config.py`
- Create: `backend/tests/projects/test_visual_config.py`
- Modify: `backend/app/renders/caption_schemas.py`
- Modify: `backend/app/api/projects.py`
- Modify: `backend/app/projects/generation_service.py`
- Modify: `backend/tests/test_projects.py`
- Modify: `backend/tests/projects/test_task_dispatch.py`

- [ ] **Step 1: Write RED schema and route tests**

Test these exact cases:

```python
def test_new_dynamic_template_is_sanitized():
    config = sanitize_project_visuals({
        "subtitle": {"enabled": True, "template": "yellow_bounce", "font_size": 72,
                     "color_value": 0xFFFFE044, "position": "bottom", "ignored": "drop"}
    })
    assert config["subtitle"] == {
        "enabled": True, "template": "yellow_bounce", "font_size": 72,
        "color_value": 0xFFFFE044, "position": "bottom"
    }


def test_legacy_template_keeps_legacy_id():
    config = sanitize_project_visuals({"subtitle": {"template": "white_box"}})
    assert config["subtitle"]["template"] == "white_box"


def test_cover_title_and_project_title_must_match(client, auth_headers):
    response = client.post("/projects", headers=auth_headers, json={
        "title": "项目名", "config_json": json.dumps({"cover": {"title": "另一标题"}})
    })
    assert response.status_code == 400
```

Also assert unknown template/font, invalid ARGB, unsafe coordinates, invalid size, and Chinese legacy position mapping behavior.

- [ ] **Step 2: Run RED**

```powershell
cd backend
python -m pytest tests/projects/test_visual_config.py tests/test_projects.py tests/projects/test_task_dispatch.py -q
```

Expected: FAIL because `visual_config.py` and deep validation do not exist.

- [ ] **Step 3: Extend the shared font and animation enums**

In `caption_schemas.py`, add only:

```python
class FontFamily(str, Enum):
    # keep existing values
    ZCOOL_QINGKE_HUANGYOU = "ZCOOL QingKe HuangYou"
    MA_SHAN_ZHENG = "Ma Shan Zheng"


class AnimationPreset(str, Enum):
    # keep existing values
    BOUNCE = "bounce"
    ZOOM = "zoom"
    FLOAT_UP = "float_up"
```

- [ ] **Step 4: Implement a narrow sanitizing contract**

Create `visual_config.py` with `SubtitleProjectConfig`, the exact six new IDs plus three legacy IDs, `top/middle/bottom`, and:

```python
NEW_TEMPLATE_IDS = {
    "simple_fade", "yellow_bounce", "serif_rise",
    "red_zoom", "cyan_slide", "gold_float",
}
LEGACY_TEMPLATE_IDS = {"simple_white", "yellow_outline", "white_box"}


def sanitize_project_visuals(config: dict) -> dict:
    sanitized: dict = {}
    if config.get("cover") is not None:
        sanitized["cover"] = CoverConfig.model_validate(config["cover"]).model_dump(mode="json")
    if config.get("subtitle") is not None:
        sanitized["subtitle"] = SubtitleProjectConfig.model_validate(
            config["subtitle"]
        ).model_dump(mode="json")
    return sanitized
```

Normalize old Chinese positions to English before Pydantic validation. Do not transform legacy template IDs.

- [ ] **Step 5: Enforce the contract in create/update and task dispatch**

In `projects.py`, validate visuals before storing, replace raw `cover`/`subtitle` values with the sanitized values, and return HTTP 400 with a short Chinese message for invalid visual data. If a non-empty `cover.title` is supplied, require it to equal the request/project title. In `GenerationService.dispatch`, sanitize again and put only sanitized `cover`/`subtitle` objects into the task payload instead of copying raw dictionaries.

- [ ] **Step 6: Run GREEN and Backend regression**

```powershell
python -m pytest tests/projects/test_visual_config.py tests/test_projects.py tests/projects/test_task_dispatch.py tests/renders/test_cover.py tests/renders/test_caption_styles.py -q
python -m pytest -q
```

Expected: focused and full Backend suites PASS; no migration is generated.

- [ ] **Step 7: Commit**

```powershell
git add -- backend/app/projects/visual_config.py backend/app/renders/caption_schemas.py backend/app/api/projects.py backend/app/projects/generation_service.py backend/tests/projects/test_visual_config.py backend/tests/test_projects.py backend/tests/projects/test_task_dispatch.py
git commit -m "feat: validate project visual styles"
```

### Task 3: Fail Worker startup on a missing or drifting font bundle

**Files:**
- Create: `gpu_worker/worker/media/font_registry.py`
- Modify: `gpu_worker/worker/runner.py`
- Modify: `gpu_worker/worker/media/captions.py`
- Modify: `gpu_worker/worker/media/cover.py`
- Modify: `gpu_worker/tests/media/test_font_registry.py`
- Modify: `gpu_worker/tests/test_runner.py`

- [ ] **Step 1: Extend RED tests**

Add assertions that `load_font_registry()` returns all four exact families/file paths, rejects a missing file, rejects one modified byte, and that `_load_configured_capabilities` does not mark `video_generation` loaded when validation raises.

- [ ] **Step 2: Run RED**

```powershell
cd gpu_worker
python -m pytest tests/media/test_font_registry.py tests/test_runner.py -q
```

Expected: FAIL because runtime validation and exact lookup are absent.

- [ ] **Step 3: Implement exact registry loading**

Use the canonical path `Path(__file__).resolve().parents[3] / "mobile/assets/fonts"`. Parse `manifest.json`, stream SHA-256 in 1 MiB blocks, and return immutable entries keyed by family. Expose:

```python
def load_font_registry(font_dir: Path | None = None) -> dict[str, FontAsset]: ...
def validate_font_bundle(font_dir: Path | None = None) -> None: ...
def font_file_for(family: str) -> Path: ...
def fonts_dir() -> Path: ...
```

No system-font fallback is allowed for the four new families.

- [ ] **Step 4: Validate before Worker registration**

Call `validate_font_bundle()` in `_load_configured_capabilities` whenever `render` or `video_generation` is configured, before setting loaded capability flags.

- [ ] **Step 5: Point both renderers at the bundle**

In `cover.py`, return `font_file_for(config.title_font_family)` for the four canonical families. In `captions.py`, keep ASS `Fontname` equal to the manifest family and add escaped `fontsdir=<canonical directory>` to the FFmpeg `subtitles` filter. Preserve legacy fallback behavior only for legacy/non-vendored fonts.

- [ ] **Step 6: Run GREEN**

```powershell
python -m pytest tests/media/test_font_registry.py tests/test_runner.py tests/media/test_captions.py tests/media/test_cover.py -q
```

Expected: all PASS, including a test that startup fails before registration when a font hash differs.

- [ ] **Step 7: Commit**

```powershell
git add -- gpu_worker/worker/media/font_registry.py gpu_worker/worker/runner.py gpu_worker/worker/media/captions.py gpu_worker/worker/media/cover.py gpu_worker/tests/media/test_font_registry.py gpu_worker/tests/test_runner.py
git commit -m "feat: verify bundled render fonts"
```

### Task 4: Define trusted dynamic templates without changing legacy output

**Files:**
- Create: `gpu_worker/worker/media/caption_templates.py`
- Create: `gpu_worker/tests/media/test_caption_templates.py`
- Modify: `gpu_worker/worker/generation.py`
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`

- [ ] **Step 1: Write RED registry tests**

Assert nine total IDs, six `dynamic=True`, three legacy `dynamic=False`, exact font bindings, expected default colors, and:

```python
assert resolve_template("simple_white").enter_animation == "none"
assert resolve_template("yellow_bounce").font_family == "ZCOOL QingKe HuangYou"
assert resolve_template("gold_float").exit_animation == "float_up"
with pytest.raises(ValueError, match="unknown subtitle template"):
    resolve_template("client_ass_tag")
```

- [ ] **Step 2: Run RED**

```powershell
python -m pytest tests/media/test_caption_templates.py tests/integration/test_generation_contract.py -q
```

Expected: FAIL because the registry does not exist and generation still hard-codes three templates.

- [ ] **Step 3: Implement the frozen template registry**

Use a frozen `CaptionTemplate` dataclass with font, default text/stroke/background/shadow, enter/exit animation and duration. Define the six approved new templates and reproduce the existing three legacy visual values with `enter_animation="none"` and `exit_animation="none"`.

- [ ] **Step 4: Resolve templates in `_caption_events`**

Replace template-specific conditionals with `resolve_template(config.get("template", "simple_white"))`. Apply user `color_value` only to `text_color_rgb/alpha`; keep template stroke/background/shadow. Populate new exit fields on `CaptionEvent`. Keep phrase text, punctuation removal, one-line splitting, storyboard suppression, coordinates, and duration calculations unchanged.

- [ ] **Step 5: Run GREEN and the locked generation contract**

```powershell
python -m pytest tests/media/test_caption_templates.py tests/integration/test_generation_contract.py tests/media/test_captions.py -q
```

Expected: all nine templates resolve; legacy expected events are byte-for-byte equivalent in style/timing; new templates carry trusted animations and fonts.

- [ ] **Step 6: Commit**

```powershell
git add -- gpu_worker/worker/media/caption_templates.py gpu_worker/worker/generation.py gpu_worker/tests/media/test_caption_templates.py gpu_worker/tests/integration/test_generation_contract.py
git commit -m "feat: add trusted dynamic caption templates"
```

### Task 5: Render whole-caption entry, stable, and exit phases in ASS

**Files:**
- Modify: `gpu_worker/worker/media/captions.py`
- Modify: `gpu_worker/tests/media/test_captions.py`
- Modify: `gpu_worker/tests/media/test_final_render.py`

- [ ] **Step 1: Write RED phase and escaping tests**

Cover fade, bounce, rise, zoom, horizontal slide, float, background-layer parity, a 300 ms short event, consecutive events, braces/backslashes/newlines, and legacy `none`. Assert the generated Dialogue intervals are contiguous, never exceed the original event, never overlap the next event, and both background/foreground use identical phase boundaries.

- [ ] **Step 2: Run RED**

```powershell
python -m pytest tests/media/test_captions.py tests/media/test_final_render.py -q
```

Expected: FAIL because only one entrance tag and one Dialogue exist.

- [ ] **Step 3: Extend `CaptionEvent` compatibly**

Keep existing `animation` and `animation_duration_ms` fields as entrance fields. Add defaults:

```python
exit_animation: str = "none"
exit_animation_duration_ms: int = 0
```

Existing constructors and legacy tests must continue to work unchanged.

- [ ] **Step 4: Implement bounded phase windows**

Add a pure helper that returns contiguous `enter`, `stable`, `exit` windows. Cap each requested motion duration to the available event duration, reserve `min(250, duration // 3)` ms for readable stable text, and proportionally shrink enter/exit when necessary. Never create zero/negative Dialogue intervals.

- [ ] **Step 5: Emit trusted ASS tags per phase**

Implement only registry-generated animation names:

- fade: `\fad`;
- bounce: scale 70→110→100 on entry and 100→75 with fade on exit;
- rise/float: bounded `\move` plus fade;
- zoom: scale 60→100 on entry and 100→65 on exit;
- slide: bounded right→target on entry and target→left on exit.

Escape user text before adding override tags. Build phase Dialogue lines separately; do not accept ASS fragments from configuration. Apply the same phase/tag to the optional background-box layer.

- [ ] **Step 6: Run GREEN and full decode fixture**

```powershell
python -m pytest tests/media/test_captions.py tests/media/test_final_render.py -q
```

Expected: unit tests PASS and the rendered fixture fully decodes with the current media contract.

- [ ] **Step 7: Commit**

```powershell
git add -- gpu_worker/worker/media/captions.py gpu_worker/tests/media/test_captions.py gpu_worker/tests/media/test_final_render.py
git commit -m "feat: render whole-caption motion phases"
```

### Task 6: Wire cover config into generation and publish the titled JPEG as project preview

**Files:**
- Modify: `gpu_worker/worker/generation.py`
- Modify: `gpu_worker/worker/media/cover.py`
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`
- Modify: `gpu_worker/tests/media/test_cover.py`
- Modify: `gpu_worker/tests/media/test_final_render.py`

- [ ] **Step 1: Write RED generation tests**

Assert that a valid `input_data.cover` becomes `RenderRequest.cover_config`, a titled cover path is uploaded to `outputs/task_<id>/preview.jpg`, raw preview extraction remains for absent cover, title wrapping does not mutate the original project title, and cover failure publishes neither completed output nor fallback preview.

- [ ] **Step 2: Run RED**

```powershell
python -m pytest tests/integration/test_generation_contract.py tests/media/test_cover.py tests/media/test_final_render.py -q
```

Expected: FAIL because `RenderRequest` receives no cover config and preview always comes from the MP4.

- [ ] **Step 3: Pass a validated `CoverConfig` to `RenderRequest`**

In `run_full_generation`, parse only the sanitized task `cover` object:

```python
cover_data = input_data.get("cover")
cover_config = CoverConfig.model_validate(cover_data) if cover_data else None
```

Pass `cover_config=cover_config` without changing sentence, scene, storyboard, caption, audio, or lipsync arguments.

- [ ] **Step 4: Make title wrapping presentation-only**

Add a pure cover helper that measures the selected font at 1080 px width, produces at most two display lines within the safe width, and raises on text that cannot fit at the selected minimum size. Do not insert newline characters into `config_json` or `Project.title`.

- [ ] **Step 5: Choose the correct preview source**

When `render_result.cover_path` is a JPEG, upload that file to the existing expected `preview_object_key`. Otherwise extract the raw MP4 preview as today. Keep any separate `cover` artifact upload if existing clients/tests use it, and calculate finalize progress from actual steps so it reaches 100 exactly once.

- [ ] **Step 6: Run GREEN and generation regression**

```powershell
python -m pytest tests/integration/test_generation_contract.py tests/media/test_cover.py tests/media/test_captions.py tests/media/test_final_render.py -q
```

Expected: titled preview contract PASS, absent-cover behavior unchanged, final media tests PASS.

- [ ] **Step 7: Commit**

```powershell
git add -- gpu_worker/worker/generation.py gpu_worker/worker/media/cover.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/media/test_cover.py gpu_worker/tests/media/test_final_render.py
git commit -m "feat: publish styled project covers"
```

### Task 7: Persist independent cover style and dynamic subtitle IDs in Flutter

**Files:**
- Create: `mobile/lib/features/prototype/prototype_text_styles.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/prototype_fixtures.dart`
- Modify: `mobile/test/prototype/prototype_state_test.dart`
- Modify: `mobile/test/prototype/prototype_remote_coordinator_test.dart`

- [ ] **Step 1: Write RED state/serialization tests**

Assert:

```dart
store.updateCoverTitleStyle(
  text: '三个实用技巧',
  fontFamily: 'Noto Serif SC',
  fontSize: 78,
  colorValue: 0xFFFFE044,
  xNormalized: .42,
  yNormalized: .18,
);
expect(store.state.draft.title, '三个实用技巧');
expect(store.state.draft.cover.title, '三个实用技巧');
```

Also assert save/reload preserves all cover fields, saves only template ID for subtitles, preserves `white_box` without auto-upgrade, normalizes Chinese legacy positions, and sends identical project title/cover title.

- [ ] **Step 2: Run RED**

```powershell
cd mobile
flutter test --no-pub test/prototype/prototype_state_test.dart test/prototype/prototype_remote_coordinator_test.dart -r expanded
```

Expected: FAIL because `PrototypeCover` lacks style fields and save/load omits `cover`.

- [ ] **Step 3: Define the client template metadata**

In `prototype_text_styles.dart`, define the four font specs, six visible dynamic template specs, and three hidden legacy specs. Each dynamic spec contains only UI metadata matching the Worker registry: ID, Chinese label, family, default ARGB, motion enum, enter/exit milliseconds, stroke/background/shadow preview values.

- [ ] **Step 4: Expand `PrototypeCover` and keep title synchronization explicit**

Add `enabled`, `fontFamily`, `fontSize`, `colorValue`, `xNormalized`, and `yNormalized`. Implement `updateCoverTitleStyle` so `draft.title` and `draft.cover.title` change in one state update. Update `setTitleEnabled` to synchronize `production.titleEnabled` and `draft.cover.enabled`.

- [ ] **Step 5: Serialize and restore the exact contract**

In `saveDraft`, remove any old `cover` from `previousConfig`, then write a `cover` object only when enabled. Encode `title_color` as `{r,g,b,a}`, serialize both cover/subtitle font sizes with `.round()`, and serialize normalized coordinates as doubles. Restore valid remote values; for absent cover use `enabled=false` and `title=project.name`. Preserve old subtitle IDs and normalize position strings.

- [ ] **Step 6: Run GREEN**

```powershell
dart format lib/features/prototype/prototype_text_styles.dart lib/features/prototype/prototype_state.dart lib/features/prototype/prototype_fixtures.dart test/prototype/prototype_state_test.dart test/prototype/prototype_remote_coordinator_test.dart
flutter test --no-pub test/prototype/prototype_state_test.dart test/prototype/prototype_remote_coordinator_test.dart -r expanded
```

Expected: all state and remote serialization tests PASS.

- [ ] **Step 7: Commit**

```powershell
git add -- mobile/lib/features/prototype/prototype_text_styles.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/prototype_fixtures.dart mobile/test/prototype/prototype_state_test.dart mobile/test/prototype/prototype_remote_coordinator_test.dart
git commit -m "feat: persist cover and subtitle styles"
```

### Task 8: Build reusable real-preview, drag, animation, and color controls

**Files:**
- Create: `mobile/lib/features/prototype/widgets/prototype_color_picker.dart`
- Create: `mobile/lib/features/prototype/widgets/prototype_text_previews.dart`
- Create: `mobile/test/prototype/prototype_text_previews_test.dart`

- [ ] **Step 1: Write RED Widget tests**

Test that `CoverTitlePreview` uses a supplied network/asset thumbnail, translates drag deltas into clamped normalized coordinates, keeps the title in the safe rectangle, and emits no update after disposal. Test that `DynamicSubtitlePreview` uses the template font/motion, disables animation when `MediaQuery.disableAnimations` is true, and never lays text outside one line. Test ARGB picker preset and HSV/alpha selection.

- [ ] **Step 2: Run RED**

```powershell
flutter test --no-pub test/prototype/prototype_text_previews_test.dart -r expanded
```

Expected: FAIL because the widgets do not exist.

- [ ] **Step 3: Implement the native color picker**

Use Material `HSVColor`, four `Slider`s for hue/saturation/value/alpha, six preset color buttons, Cancel, and Confirm. Return a single ARGB `int`; add no dependency.

- [ ] **Step 4: Implement the cover preview**

Use `LayoutBuilder` + `AspectRatio(9 / 16)` + `Stack`. Render the selected avatar/project thumbnail with a loading/error placeholder. Use `GestureDetector.onPanUpdate` to convert pixel deltas to normalized coordinates and clamp against measured title width/height plus a 5% safe inset.

- [ ] **Step 5: Implement the animated subtitle preview**

Use one `AnimationController` and template-specific `TweenSequence`s for opacity/offset/scale. Cycle enter→stable→exit with the exact client registry durations, pause when offscreen/disposed, and use `FittedBox(fit: BoxFit.scaleDown)` only above the minimum readable font size; production text splitting remains a Worker responsibility.

- [ ] **Step 6: Run GREEN**

```powershell
dart format lib/features/prototype/widgets/prototype_color_picker.dart lib/features/prototype/widgets/prototype_text_previews.dart test/prototype/prototype_text_previews_test.dart
flutter test --no-pub test/prototype/prototype_text_previews_test.dart -r expanded
```

Expected: all preview and picker tests PASS without timers/controllers leaking.

- [ ] **Step 7: Commit**

```powershell
git add -- mobile/lib/features/prototype/widgets/prototype_color_picker.dart mobile/lib/features/prototype/widgets/prototype_text_previews.dart mobile/test/prototype/prototype_text_previews_test.dart
git commit -m "feat: add text style preview controls"
```

### Task 9: Replace the mock editors and refresh project covers after completion

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_production_page.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/test/prototype/prototype_text_style_page_test.dart`
- Modify: `mobile/test/prototype/prototype_creation_flow_test.dart`

- [ ] **Step 1: Write RED interaction tests**

Cover title text edit, drag, four fonts, size, preset/custom color, save synchronization, validation of blank/overlong text, and retained editor state after remote failure. Cover six visible dynamic template cards, hidden legacy compatibility card, animation preview, custom color override, size/position save, and no automatic legacy upgrade. Assert generation completion refreshes the current project and exposes the new `cover_url` without App restart.

- [ ] **Step 2: Run RED**

```powershell
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_creation_flow_test.dart -r expanded
```

Expected: FAIL against the current `MockPreview` and three static chips.

- [ ] **Step 3: Implement the approved title editor**

Use `CoverTitlePreview`, independent local cover state, title input, four font cards, 24–120 size slider constrained by safe-area measurement, preset/custom color, and one Save action. Save through `updateCoverTitleStyle`, call existing `saveRemote`, show error without popping on failure, and pop only after success/local-only mode.

- [ ] **Step 4: Implement the approved dynamic subtitle editor**

Use `DynamicSubtitlePreview`, horizontal six-template cards, 56–96 slider, preset/custom color, and top/middle/bottom controls. If the loaded ID is legacy, show one selected “旧版模板” compatibility card until the user explicitly chooses a new template.

- [ ] **Step 5: Keep production navigation and refresh semantics**

Keep the existing production switches and routes. After a completed generation, fetch the project once and update the project list/current project state so the titled `cover_url` appears immediately; do not poll or regenerate a cover on page open.

- [ ] **Step 6: Run GREEN and full Flutter checks**

```powershell
dart format lib test
flutter analyze --no-fatal-infos
flutter test --no-pub -r expanded
```

Expected: analyze and all Flutter tests PASS; no locked creation/navigation tests change their business expectations.

- [ ] **Step 7: Commit**

```powershell
git add -- mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/lib/features/prototype/pages/prototype_production_page.dart mobile/lib/features/prototype/prototype_state.dart mobile/test/prototype/prototype_text_style_page_test.dart mobile/test/prototype/prototype_creation_flow_test.dart
git commit -m "feat: complete cover and subtitle editors"
```

### Task 10: Run the complete local quality gate and independent review

**Files:**
- Create: `docs/reports/2026-08-18-title-subtitle-acceptance.md`
- Modify only if evidence finds defects: files owned by Tasks 1–9

- [ ] **Step 1: Scan for plan placeholders and unsafe drift**

Run:

```powershell
$markers = @('T' + 'BD', 'TO' + 'DO', 'implement' + ' later')
$hits = Select-String -Path mobile/assets/fonts/manifest.json,docs/superpowers/plans/2026-08-18-title-subtitle-customization-implementation.md -Pattern $markers
if ($hits) { $hits; throw 'placeholder marker found' }
git diff --check 210bd5605317357ff848b4e70d30b6e78c74b4da..HEAD
git status --short
```

Expected: no placeholder markers; diff check clean; status clean.

- [ ] **Step 2: Run Backend full gate**

```powershell
cd backend
python -m pytest -q
python -m mypy app
```

Expected: PASS with recorded test counts.

- [ ] **Step 3: Run Worker full gate**

```powershell
cd ..\gpu_worker
python -m pytest -q
python -m mypy worker
```

Expected: PASS with recorded test counts.

- [ ] **Step 4: Run Flutter full gate and release build**

```powershell
cd ..\mobile
flutter pub get
flutter analyze --no-fatal-infos
flutter test --no-pub -r expanded
flutter build apk --release
Get-FileHash -Algorithm SHA256 build\app\outputs\flutter-apk\app-release.apk
```

Expected: PASS and one release APK SHA-256.

- [ ] **Step 5: Verify the media fixture**

Run focused real-FFmpeg tests, then probe the produced fixture for H.264/AAC, 1080×1920, yuv420p, 25fps, exact expected frame count, complete decode, and A/V difference ≤120ms. Save the command outputs in the acceptance report; do not claim visual animation acceptance from unit tests alone.

- [ ] **Step 6: Perform the required non-author review**

Follow the current `AGENTS.md`: provide the approved spec, candidate commit range, test evidence, and a separate read-only worktree to a `terminal_team_reviewer`. Require severity-ranked findings against the spec and locked memory baseline. The reviewer must not edit or share the implementation worktree. Fix findings in the implementation worktree and rerun affected tests; the code author is not the only reviewer.

- [ ] **Step 7: Record candidate evidence and commit**

Write exact commit range, font hashes/licenses, test counts, APK path/hash, media probe values, known limitations, and unchanged locked features to `docs/reports/2026-08-18-title-subtitle-acceptance.md`, then:

```powershell
git add -- docs/reports/2026-08-18-title-subtitle-acceptance.md
git commit -m "docs: record title subtitle candidate evidence"
git status --short --branch
```

Expected: clean candidate branch. Report every candidate commit and verification result to the user; do not merge.

### Task 11: Deploy only to isolated acceptance and complete Android E2E

**Files:**
- Append evidence: `docs/reports/2026-08-18-title-subtitle-acceptance.md`
- Do not modify production database, Caddy, API entry, or production Worker in this task.

- [ ] **Step 1: Obtain explicit deployment approval**

Report the exact candidate HEAD, commit list, clean status, archive scope, test evidence, current ECS/RTX rollback commits, intended acceptance ports/runtime, and Android APK hash. Stop until the user explicitly approves the isolated deployment and phone installation.

- [ ] **Step 2: Build and verify tracked-file-only archives**

Use existing deployment scripts with the candidate commit. Record archive paths and SHA-256. Confirm the archives contain the four font files, manifest, licenses, Backend, Worker, and no secrets/model weights/generated media.

- [ ] **Step 3: Deploy ECS acceptance without database migration**

Deploy to the existing isolated acceptance environment only. Verify health, current Alembic version unchanged, project visual validation, title/project-name mismatch rejection, legacy templates accepted, and six new IDs accepted. Do not switch Caddy or the formal domain.

- [ ] **Step 4: Deploy an isolated RTX Worker**

Record the formal Worker PID/commit/cwd/Python/env/runtime and restore command. Use the established TERM-only pause/restore protocol if acceptance requires exclusive claiming. Verify font manifest/hash startup gate, health, acceptance registration, claim, lease, heartbeat, and rollback. Do not use KILL, `pkill`, or `killall`.

- [ ] **Step 5: Execute real fixed-input template E2E**

Generate one titled-cover task for each of the six templates using the same short fixed script/avatar/voice. Verify task completion, OSS `final_video.mp4` and titled `preview.jpg`, four font identities by extracted frames, entry/stable/exit frames, no punctuation, one line, full-screen material subtitle suppression, 1080×1920, 25fps, exact target frames, full decode, and A/V≤120ms. Record per-template wall time and compare with the locked baseline.

- [ ] **Step 6: Install the release APK without clearing user data**

Verify `adb devices`, package/application ID, APK SHA-256, and signing certificate before install. Install with replacement only; do not uninstall or clear data unless separately approved.

- [ ] **Step 7: Complete Android user-visible E2E**

On the unlocked phone: edit title, drag, switch all four fonts, size/color, save, confirm project-name sync, generate, confirm the project card refreshes with the titled cover, play all six dynamic template outputs, and save one output to the system gallery. Then run the locked regression checklist for Douyin import, AI rewrite, AI copywriting, avatar, recording/cloned voice, full-screen material, generation, projects, resources, login, and registration.

- [ ] **Step 8: Restore formal services and report, without production cutover**

Whether acceptance passes or fails, stop the isolated Worker with TERM and restore/verify the previously recorded formal Worker if it was paused. Keep formal ECS/Caddy/API unchanged. Append task IDs, object keys, screenshots/video evidence, timings, phone result, and restoration evidence to the report. Only after the user personally confirms success may a separate production-cutover plan be proposed and the memory lock be updated.
