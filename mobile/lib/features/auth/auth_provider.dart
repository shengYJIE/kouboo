import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/api/api_client.dart';
import '../../core/auth/session_store.dart';
import 'auth_service.dart';

final authServiceProvider = Provider<AuthService>((ref) {
  return AuthService(ref.watch(apiClientProvider));
});

final authControllerProvider =
    StateNotifierProvider<AuthNotifier, AuthState>((ref) {
  final notifier = AuthNotifier(
    ref.watch(authServiceProvider),
    ref.watch(sessionStoreProvider),
  );
  final sessionExpiry = ref.read(sessionExpiryProvider);
  sessionExpiry.addListener(notifier.expireSession);
  ref.onDispose(() => sessionExpiry.removeListener(notifier.expireSession));
  return notifier;
});

/// 认证状态
enum AuthStatus {
  initial,
  authenticated,
  unauthenticated,
}

/// 认证状态类
class AuthState {
  final AuthStatus status;
  final String? userId;
  final String? email;
  final String? errorMessage;

  const AuthState({
    required this.status,
    this.userId,
    this.email,
    this.errorMessage,
  });

  const AuthState.initial()
      : status = AuthStatus.initial,
        userId = null,
        email = null,
        errorMessage = null;

  const AuthState.authenticated({
    required String userId,
    required String email,
  })  : status = AuthStatus.authenticated,
        userId = userId,
        email = email,
        errorMessage = null;

  const AuthState.unauthenticated({String? errorMessage})
      : status = AuthStatus.unauthenticated,
        userId = null,
        email = null,
        errorMessage = errorMessage;

  bool get isAuthenticated => status == AuthStatus.authenticated;
  bool get isUnauthenticated => status == AuthStatus.unauthenticated;
}

/// 认证 Provider
class AuthNotifier extends StateNotifier<AuthState> {
  final AuthService _authService;
  final SessionStore _sessionStore;

  AuthNotifier(this._authService, this._sessionStore)
      : super(const AuthState.initial());

  /// 检查会话状态
  Future<void> checkSession() async {
    final isLoggedIn = await _sessionStore.isLoggedIn();
    if (isLoggedIn) {
      final userId = _sessionStore.getUserId();
      final email = _sessionStore.getUserEmail();
      if (userId != null && email != null) {
        state = AuthState.authenticated(userId: userId, email: email);
        return;
      }
    }
    state = const AuthState.unauthenticated();
  }

  /// 注册
  Future<bool> register({
    required String email,
    required String password,
    String? displayName,
  }) async {
    try {
      final request = RegisterRequest(
        email: email,
        password: password,
        displayName: displayName,
      );

      final response = await _authService.register(request);

      await _sessionStore.saveTokens(
        accessToken: response.accessToken,
        refreshToken: response.refreshToken,
      );

      await _sessionStore.saveUserInfo(
        userId: response.userId,
        email: response.email,
      );

      state = AuthState.authenticated(
        userId: response.userId,
        email: response.email,
      );

      return true;
    } on AuthException catch (e) {
      state = AuthState.unauthenticated(errorMessage: e.message);
      return false;
    }
  }

  /// 登录
  Future<bool> login({
    required String email,
    required String password,
  }) async {
    try {
      final request = LoginRequest(email: email, password: password);

      final response = await _authService.login(request);

      await _sessionStore.saveTokens(
        accessToken: response.accessToken,
        refreshToken: response.refreshToken,
      );

      await _sessionStore.saveUserInfo(
        userId: response.userId,
        email: response.email,
      );

      state = AuthState.authenticated(
        userId: response.userId,
        email: response.email,
      );

      return true;
    } on AuthException catch (e) {
      state = AuthState.unauthenticated(errorMessage: e.message);
      return false;
    }
  }

  /// 退出登录
  Future<void> logout() async {
    try {
      final refreshToken = await _sessionStore.getRefreshToken();
      if (refreshToken != null) {
        await _authService.logout(refreshToken);
      }
    } catch (e) {
      // 忽略退出错误
    } finally {
      await _sessionStore.clearSession();
      state = const AuthState.unauthenticated();
    }
  }

  void expireSession() {
    state = const AuthState.unauthenticated(
      errorMessage: '登录已过期，请重新登录',
    );
  }

  /// 清除错误
  void clearError() {
    if (state.errorMessage != null) {
      state = const AuthState.unauthenticated();
    }
  }
}
