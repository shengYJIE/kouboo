import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/annotations.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/core/auth/session_store.dart';
import 'package:kouboo/features/auth/auth_service.dart';
import 'package:kouboo/features/auth/auth_provider.dart';

@GenerateMocks([AuthService, SessionStore])
import 'auth_provider_test.mocks.dart';

void main() {
  group('AuthNotifier', () {
    late MockAuthService mockAuthService;
    late MockSessionStore mockSessionStore;
    late AuthNotifier authNotifier;

    setUp(() {
      mockAuthService = MockAuthService();
      mockSessionStore = MockSessionStore();
      authNotifier = AuthNotifier(mockAuthService, mockSessionStore);
    });

    test('initial state should be initial', () {
      expect(authNotifier.state.status, equals(AuthStatus.initial));
      expect(authNotifier.state.userId, isNull);
      expect(authNotifier.state.email, isNull);
    });

    group('checkSession', () {
      test('should set authenticated state when session exists', () async {
        when(mockSessionStore.isLoggedIn()).thenAnswer((_) async => true);
        when(mockSessionStore.getUserId()).thenReturn('user_123');
        when(mockSessionStore.getUserEmail()).thenReturn('test@kouboo.com');

        await authNotifier.checkSession();

        expect(authNotifier.state.status, equals(AuthStatus.authenticated));
        expect(authNotifier.state.userId, equals('user_123'));
        expect(authNotifier.state.email, equals('test@kouboo.com'));
      });

      test('should set unauthenticated state when no session', () async {
        when(mockSessionStore.isLoggedIn()).thenAnswer((_) async => false);

        await authNotifier.checkSession();

        expect(authNotifier.state.status, equals(AuthStatus.unauthenticated));
        expect(authNotifier.state.userId, isNull);
        expect(authNotifier.state.email, isNull);
      });

      test('should set unauthenticated when user info is incomplete', () async {
        when(mockSessionStore.isLoggedIn()).thenAnswer((_) async => true);
        when(mockSessionStore.getUserId()).thenReturn(null);
        when(mockSessionStore.getUserEmail()).thenReturn('test@kouboo.com');

        await authNotifier.checkSession();

        expect(authNotifier.state.status, equals(AuthStatus.unauthenticated));
      });
    });

    group('register', () {
      test('should set authenticated state on successful registration',
          () async {
        final authResponse = AuthResponse(
          accessToken: 'access_token',
          refreshToken: 'refresh_token',
          userId: 'user_new',
          email: 'new@kouboo.com',
        );

        when(mockAuthService.register(any))
            .thenAnswer((_) async => authResponse);
        when(mockSessionStore.saveTokens(
          accessToken: anyNamed('accessToken'),
          refreshToken: anyNamed('refreshToken'),
        )).thenAnswer((_) async => null);
        when(mockSessionStore.saveUserInfo(
          userId: anyNamed('userId'),
          email: anyNamed('email'),
        )).thenAnswer((_) async => null);

        final success = await authNotifier.register(
          email: 'new@kouboo.com',
          password: 'password123',
          displayName: 'New User',
        );

        expect(success, isTrue);
        expect(authNotifier.state.status, equals(AuthStatus.authenticated));
        expect(authNotifier.state.userId, equals('user_new'));
        expect(authNotifier.state.email, equals('new@kouboo.com'));

        verify(mockSessionStore.saveTokens(
          accessToken: 'access_token',
          refreshToken: 'refresh_token',
        )).called(1);

        verify(mockSessionStore.saveUserInfo(
          userId: 'user_new',
          email: 'new@kouboo.com',
        )).called(1);
      });

      test('should set error on registration failure', () async {
        when(mockAuthService.register(any))
            .thenThrow(AuthException('邮箱已被注册', code: 'EMAIL_EXISTS'));

        final success = await authNotifier.register(
          email: 'existing@kouboo.com',
          password: 'password123',
        );

        expect(success, isFalse);
        expect(authNotifier.state.status, equals(AuthStatus.unauthenticated));
        expect(authNotifier.state.errorMessage, contains('邮箱已被注册'));
      });
    });

    group('login', () {
      test('should set authenticated state on successful login', () async {
        final authResponse = AuthResponse(
          accessToken: 'login_access',
          refreshToken: 'login_refresh',
          userId: 'user_login',
          email: 'login@kouboo.com',
        );

        when(mockAuthService.login(any)).thenAnswer((_) async => authResponse);
        when(mockSessionStore.saveTokens(
          accessToken: anyNamed('accessToken'),
          refreshToken: anyNamed('refreshToken'),
        )).thenAnswer((_) async => null);
        when(mockSessionStore.saveUserInfo(
          userId: anyNamed('userId'),
          email: anyNamed('email'),
        )).thenAnswer((_) async => null);

        final success = await authNotifier.login(
          email: 'login@kouboo.com',
          password: 'password123',
        );

        expect(success, isTrue);
        expect(authNotifier.state.status, equals(AuthStatus.authenticated));
        expect(authNotifier.state.userId, equals('user_login'));
        expect(authNotifier.state.email, equals('login@kouboo.com'));
      });

      test('should set error on login failure', () async {
        when(mockAuthService.login(any))
            .thenThrow(AuthException('邮箱或密码错误', code: 'UNAUTHORIZED'));

        final success = await authNotifier.login(
          email: 'wrong@kouboo.com',
          password: 'wrongpass',
        );

        expect(success, isFalse);
        expect(authNotifier.state.status, equals(AuthStatus.unauthenticated));
        expect(authNotifier.state.errorMessage, contains('邮箱或密码错误'));
      });
    });

    group('logout', () {
      test('session expiration returns to unauthenticated without logout API',
          () {
        authNotifier.state = const AuthState.authenticated(
          userId: 'user_123',
          email: 'test@kouboo.com',
        );

        authNotifier.expireSession();

        expect(authNotifier.state.status, AuthStatus.unauthenticated);
        verifyNever(mockAuthService.logout(any));
      });

      test('should clear session and set unauthenticated', () async {
        // 先设置为已认证状态
        authNotifier.state = const AuthState.authenticated(
          userId: 'user_123',
          email: 'test@kouboo.com',
        );

        when(mockSessionStore.getRefreshToken())
            .thenAnswer((_) async => 'refresh-token');
        when(mockAuthService.logout('refresh-token'))
            .thenAnswer((_) async => null);
        when(mockSessionStore.clearSession()).thenAnswer((_) async => null);

        await authNotifier.logout();

        expect(authNotifier.state.status, equals(AuthStatus.unauthenticated));
        expect(authNotifier.state.userId, isNull);
        expect(authNotifier.state.email, isNull);

        verify(mockAuthService.logout('refresh-token')).called(1);
        verify(mockSessionStore.clearSession()).called(1);
      });

      test('should clear session even when logout API fails', () async {
        authNotifier.state = const AuthState.authenticated(
          userId: 'user_123',
          email: 'test@kouboo.com',
        );

        when(mockSessionStore.getRefreshToken())
            .thenAnswer((_) async => 'refresh-token');
        when(mockAuthService.logout('refresh-token'))
            .thenThrow(AuthException('服务器错误', code: 'SERVER_ERROR'));
        when(mockSessionStore.clearSession()).thenAnswer((_) async => null);

        await authNotifier.logout();

        expect(authNotifier.state.status, equals(AuthStatus.unauthenticated));
        verify(mockSessionStore.clearSession()).called(1);
      });
    });

    group('clearError', () {
      test('should clear error message when present', () {
        authNotifier.state =
            const AuthState.unauthenticated(errorMessage: '测试错误');

        authNotifier.clearError();

        expect(authNotifier.state.errorMessage, isNull);
      });

      test('should not change state when no error', () {
        authNotifier.state = const AuthState.unauthenticated();

        authNotifier.clearError();

        expect(authNotifier.state.status, equals(AuthStatus.unauthenticated));
        expect(authNotifier.state.errorMessage, isNull);
      });
    });
  });
}
