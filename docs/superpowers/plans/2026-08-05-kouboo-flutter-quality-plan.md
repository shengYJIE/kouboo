# Kouboo Flutter Quality Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the existing Flutter client initialize safely, match the stabilized backend API, pass static analysis, and pass automated logic tests without committing to a final visual design or native packages.

**Architecture:** Keep Riverpod, Dio, secure storage, and the current basic Material shell. Initialize asynchronous platform dependencies in `main()`, override concrete dependency providers once at the root `ProviderScope`, and test services/notifiers independently from final screens.

**Tech Stack:** Flutter, Dart 3, Riverpod 2, Dio 5, SharedPreferences, FlutterSecureStorage, Mockito, flutter_test.

---

### Task 1: Record and classify every analyzer/test failure

**Files:**
- Modify: `docs/reports/remediation-baseline.md`

- [ ] **Step 1: Refresh dependencies and generated mocks**

Run:

```powershell
Push-Location mobile
flutter pub get
dart run build_runner build --delete-conflicting-outputs
Pop-Location
```

Expected: both commands exit 0; generated mock changes are reviewed rather than blindly committed.

- [ ] **Step 2: Run analyzer and tests separately**

Run:

```powershell
Push-Location mobile
flutter analyze
flutter test --reporter expanded
Pop-Location
```

Expected before fixes: non-zero exits are recorded by file, error code, and failing test; warnings are not reported as errors.

### Task 2: Initialize SessionStore and root dependencies without runtime placeholders

**Files:**
- Modify: `mobile/lib/main.dart`
- Modify: `mobile/lib/app.dart`
- Modify: `mobile/lib/core/auth/session_store.dart`
- Modify: `mobile/lib/core/api/api_client.dart`
- Modify: `mobile/lib/features/auth/auth_provider.dart`
- Modify: `mobile/lib/features/assets/asset_provider.dart`
- Create: `mobile/test/app_bootstrap_test.dart`

- [ ] **Step 1: Write a failing root bootstrap test**

Build the app with in-memory preferences and injected services:

```dart
testWidgets('root providers initialize without UnimplementedError', (tester) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  await tester.pumpWidget(ProviderScope(
    overrides: [
      sessionStoreProvider.overrideWithValue(
        SessionStore(prefs: prefs, secureStorage: fakeStorage),
      ),
    ],
    child: const KoubooApp(),
  ));
  await tester.pumpAndSettle();
  expect(tester.takeException(), isNull);
});
```

Run:

```powershell
Push-Location mobile
flutter test test/app_bootstrap_test.dart
Pop-Location
```

Expected: FAIL at a current provider runtime placeholder.

- [ ] **Step 2: Initialize platform dependencies before runApp**

Use one async entrypoint:

```dart
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final prefs = await SharedPreferences.getInstance();
  runApp(ProviderScope(
    overrides: [sessionStoreProvider.overrideWithValue(SessionStore(prefs: prefs))],
    child: const KoubooApp(),
  ));
}
```

- [ ] **Step 3: Make dependency providers concrete**

`apiClientProvider` reads `sessionStoreProvider` and an environment-defined base URL. `authServiceProvider`, `assetServiceProvider`, and project/editor services read `apiClientProvider`. Replace each `throw UnimplementedError` provider body with the existing concrete constructor and explicit filter:

```dart
final allAssetsProvider = StateNotifierProvider<AssetListNotifier, AssetListState>(
  (ref) => AssetListNotifier(assetService: ref.watch(assetServiceProvider)),
);
```

Repeat with `AssetType.voice`, `AssetType.avatar`, and `AssetType.material`; `uploadManagerProvider` receives the same service.

- [ ] **Step 4: Start session checking after provider creation**

In `KoubooApp.initState()`, schedule exactly one `checkSession()` call through `Future.microtask`. Render only the current minimal loading/authenticated/unauthenticated status shell; do not add final navigation or visual components.

- [ ] **Step 5: Run bootstrap and auth tests**

Run:

```powershell
Push-Location mobile
flutter test test/app_bootstrap_test.dart test/auth
Pop-Location
```

Expected: exit 0.

- [ ] **Step 6: Commit bootstrap repair**

Run:

```powershell
git add mobile/lib/main.dart mobile/lib/app.dart mobile/lib/core mobile/lib/features/auth mobile/lib/features/assets/asset_provider.dart mobile/test/app_bootstrap_test.dart mobile/test/auth
git commit -m "fix: initialize Flutter dependencies safely"
```

### Task 3: Align authentication and error JSON with FastAPI

**Files:**
- Modify: `mobile/lib/features/auth/auth_service.dart`
- Modify: `mobile/lib/core/api/api_client.dart`
- Modify: `mobile/test/auth/auth_service_test.dart`
- Modify: `mobile/test/core/api_client_test.dart`

- [ ] **Step 1: Write failing contract tests using actual backend payload shapes**

Use `/auth/register`, `/auth/login`, `/auth/refresh`, and `/auth/logout`. FastAPI errors use `detail`, and backend user IDs are integers:

```dart
final payload = {
  'access_token': 'a',
  'refresh_token': 'r',
  'user_id': 42,
  'email': 'user@example.com',
};
expect(AuthResponse.fromJson(payload).userId, '42');
expect(AuthService.messageFrom({'detail': '邮箱或密码错误'}), '邮箱或密码错误');
```

- [ ] **Step 2: Run focused tests and verify failure**

Run:

```powershell
Push-Location mobile
flutter test test/auth/auth_service_test.dart test/core/api_client_test.dart
Pop-Location
```

Expected: FAIL for current `/api/auth/*` routes or JSON assumptions.

- [ ] **Step 3: Apply the single backend contract**

Remove `/api` from mobile routes unless backend application configuration adds it globally. Convert numeric IDs with `.toString()`. Parse `detail` when it is a string and fall back to a generic localized message when it is a validation array; never log token values.

- [ ] **Step 4: Test refresh serialization**

Assert that simultaneous 401 responses share one refresh future and retry once; refresh failure clears SessionStore and rethrows one authentication error. Use Dio's injected adapter or mocked client, not a live server.

- [ ] **Step 5: Run auth/API tests**

Run:

```powershell
Push-Location mobile
flutter test test/auth test/core
Pop-Location
```

Expected: exit 0.

- [ ] **Step 6: Commit API alignment**

Run:

```powershell
git add mobile/lib/features/auth/auth_service.dart mobile/lib/core/api/api_client.dart mobile/test/auth mobile/test/core
git commit -m "fix: align Flutter authentication contract"
```

### Task 4: Align assets, projects, sentences, and task progress

**Files:**
- Modify: `mobile/lib/features/assets/models/asset.dart`
- Modify: `mobile/lib/features/assets/asset_service.dart`
- Modify: `mobile/lib/features/projects/models/project.dart`
- Modify: `mobile/lib/features/projects/project_service.dart`
- Modify: `mobile/lib/features/projects/project_provider.dart`
- Modify: `mobile/lib/features/editor/editor_service.dart`
- Modify: `mobile/lib/features/editor/editor_provider.dart`
- Create: `mobile/test/assets/asset_service_test.dart`
- Create: `mobile/test/projects/project_service_test.dart`
- Create: `mobile/test/editor/editor_provider_test.dart`

- [ ] **Step 1: Add failing serialization and route tests**

Assert integer IDs normalize consistently, enum strings match backend values, sentence versions round-trip, and generation status maps `pending`, `processing`, `completed`, `failed`, and `cancelled`.

```dart
expect(Project.fromJson(projectJson).sentences.single.textVersion, 2);
expect(GenerationTask.fromJson(cancelledTask).status, GenerationStatus.cancelled);
verify(apiClient.get('/projects/7')).called(1);
```

- [ ] **Step 2: Run new tests and verify failures**

Run:

```powershell
Push-Location mobile
flutter test test/assets test/projects test/editor
Pop-Location
```

Expected: FAIL for mismatched route, ID, or status fields.

- [ ] **Step 3: Implement only stabilized G2 routes**

Map mobile services to `/assets`, `/projects`, `/projects/{id}/sentences`, `/tasks`, and `/tasks/{id}/cancel`. Keep project IDs as strings inside existing UI models if changing them would touch more files; convert at the JSON boundary and URL interpolation.

- [ ] **Step 4: Make polling bounded and disposable**

Project generation polling must stop on completed/failed/cancelled, timeout after the existing configured duration, and cancel its timer when the notifier is disposed. Tests use fake time and assert no request occurs after disposal.

- [ ] **Step 5: Run feature tests**

Run:

```powershell
Push-Location mobile
flutter test test/assets test/projects test/editor
Pop-Location
```

Expected: exit 0.

- [ ] **Step 6: Commit feature contract alignment**

Run:

```powershell
git add mobile/lib/features/assets mobile/lib/features/projects mobile/lib/features/editor mobile/test/assets mobile/test/projects mobile/test/editor
git commit -m "fix: align Flutter project and asset contracts"
```

### Task 5: Remove analyzer errors without redesigning the app

**Files:**
- Modify: only files named by `flutter analyze` error output under `mobile/lib` and `mobile/test`.

- [ ] **Step 1: Run analyzer and save exact remaining errors**

Run:

```powershell
Push-Location mobile
flutter analyze
Pop-Location
```

Expected before final fixes: every remaining error has a concrete file and diagnostic code.

- [ ] **Step 2: Apply surgical fixes**

For each error, correct the type, import, constructor, nullability, or override at the reported line. Do not change themes, page layout, introduce navigation, or add a dependency solely to silence analysis.

- [ ] **Step 3: Regenerate mocks once**

Run:

```powershell
Push-Location mobile
dart run build_runner build --delete-conflicting-outputs
flutter analyze
Pop-Location
```

Expected: analyzer exits 0 with zero error. Any warnings are listed and fixed only when they indicate a real defect in touched code.

- [ ] **Step 4: Run the complete Flutter suite**

Run:

```powershell
Push-Location mobile
flutter test --reporter expanded
Pop-Location
```

Expected: exit 0; zero test-file load failures.

- [ ] **Step 5: Commit analyzer repairs**

Run:

```powershell
git add mobile/lib mobile/test mobile/pubspec.lock
git commit -m "test: pass Flutter analysis and logic tests"
```

### Task 6: Close G4 independently

**Files:**
- Modify: `docs/reports/mvp-acceptance.md` only in the final plan.

- [ ] **Step 1: Verify generated and working-tree state**

Run:

```powershell
git status --short
git diff --check
git diff --name-only bfb812f..HEAD -- mobile
```

Expected: only intended Flutter source/tests/generated mocks changed; no Android/iOS/OHOS platform directory is added.

- [ ] **Step 2: Independent G4 review**

Reviewer reruns `flutter analyze` and `flutter test`, checks root provider initialization, verifies tokens are never logged, and confirms no final visual design or native package work entered the diff.

Expected: `G4 APPROVED`; otherwise remain at G4.
