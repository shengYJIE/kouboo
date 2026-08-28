import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/app.dart';
import 'package:kouboo/main.dart' show productionOverrides;
import 'package:kouboo/core/api/api_client.dart';
import 'package:kouboo/features/auth/auth_provider.dart';
import 'package:kouboo/features/auth/auth_service.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'auth_provider_test.mocks.dart';

void main() {
  late MockAuthService authService;
  late MockSessionStore sessionStore;
  late AuthNotifier notifier;

  setUp(() {
    authService = MockAuthService();
    sessionStore = MockSessionStore();
    notifier = AuthNotifier(authService, sessionStore);
  });

  test('prototype store defaults to empty remote mode', () {
    final container = ProviderContainer();
    addTearDown(container.dispose);

    final state = container.read(prototypeStoreProvider);
    expect(state.remoteMode, isTrue);
    expect(state.draft.script, isEmpty);
    expect(state.assets, isEmpty);
  });

  Future<void> pumpAuthenticatedApp(WidgetTester tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          ...productionOverrides(sessionStore),
          authControllerProvider.overrideWith((_) => notifier),
        ],
        child: const KoubooApp(),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('restores a valid session before showing the shell',
      (tester) async {
    when(sessionStore.isLoggedIn()).thenAnswer((_) async => true);
    when(sessionStore.getUserId()).thenReturn('7');
    when(sessionStore.getUserEmail()).thenReturn('user@example.com');

    await pumpAuthenticatedApp(tester);

    expect(find.text('AI 智能成片'), findsOneWidget);
    expect(find.text('登录 Kouboo'), findsNothing);
    await tester.tap(find.text('项目'));
    await tester.pumpAndSettle();
    expect(find.text('夏日新品口播'), findsNothing);
    await tester.tap(find.text('我的'));
    await tester.pumpAndSettle();
    expect(find.text('user@example.com'), findsOneWidget);
    expect(find.text('退出登录'), findsOneWidget);
  });

  testWidgets('expired session returns to login after provider notification',
      (tester) async {
    when(sessionStore.isLoggedIn()).thenAnswer((_) async => true);
    when(sessionStore.getUserId()).thenReturn('7');
    when(sessionStore.getUserEmail()).thenReturn('user@example.com');
    final expiry = SessionExpiryNotifier();

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          ...productionOverrides(sessionStore),
          authServiceProvider.overrideWithValue(authService),
          sessionExpiryProvider.overrideWith((_) => expiry),
        ],
        child: const KoubooApp(),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('auth-email')), findsNothing);

    expiry.expire();
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('auth-email')), findsOneWidget);
  });

  testWidgets('logs in with the backend and opens the shell', (tester) async {
    when(sessionStore.isLoggedIn()).thenAnswer((_) async => false);
    when(authService.login(any)).thenAnswer(
      (_) async => AuthResponse(
        accessToken: 'access',
        refreshToken: 'refresh',
        userId: '8',
        email: 'login@example.com',
      ),
    );
    when(sessionStore.saveTokens(
      accessToken: anyNamed('accessToken'),
      refreshToken: anyNamed('refreshToken'),
    )).thenAnswer((_) async {});
    when(sessionStore.saveUserInfo(
      userId: anyNamed('userId'),
      email: anyNamed('email'),
    )).thenAnswer((_) async {});

    await pumpAuthenticatedApp(tester);
    await tester.enterText(
      find.byKey(const ValueKey('auth-email')),
      'login@example.com',
    );
    await tester.enterText(
      find.byKey(const ValueKey('auth-password')),
      'password123',
    );
    await tester.tap(find.widgetWithText(FilledButton, '登录'));
    await tester.pumpAndSettle();

    expect(find.text('AI 智能成片'), findsOneWidget);
    verify(authService.login(any)).called(1);
  });

  testWidgets('validates registration before calling the backend',
      (tester) async {
    when(sessionStore.isLoggedIn()).thenAnswer((_) async => false);
    await pumpAuthenticatedApp(tester);
    await tester.tap(find.text('没有账号？注册'));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const ValueKey('auth-email')),
      'not-an-email',
    );
    await tester.enterText(
      find.byKey(const ValueKey('auth-password')),
      'short',
    );
    await tester.tap(find.widgetWithText(FilledButton, '注册'));
    await tester.pump();

    expect(find.text('请输入有效邮箱'), findsOneWidget);
    expect(find.text('密码至少 8 位'), findsOneWidget);
    verifyNever(authService.register(any));
  });

  testWidgets('keeps a backend login error visible for retry', (tester) async {
    when(sessionStore.isLoggedIn()).thenAnswer((_) async => false);
    when(authService.login(any)).thenThrow(AuthException('邮箱或密码错误'));
    await pumpAuthenticatedApp(tester);
    await tester.enterText(
      find.byKey(const ValueKey('auth-email')),
      'login@example.com',
    );
    await tester.enterText(
      find.byKey(const ValueKey('auth-password')),
      'password123',
    );
    await tester.tap(find.widgetWithText(FilledButton, '登录'));
    await tester.pumpAndSettle();

    expect(find.text('邮箱或密码错误'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, '登录'), findsOneWidget);
  });
}
