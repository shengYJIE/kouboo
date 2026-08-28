import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// 会话存储，管理访问令牌和刷新令牌
///
/// 安全要求：
/// - 访问令牌和刷新令牌存储在平台安全存储（Keychain/Keystore）
/// - 用户 ID 等非敏感信息存储在 SharedPreferences
/// - 令牌不写入日志
class SessionStore {
  static const String _keyAccessToken = 'access_token';
  static const String _keyRefreshToken = 'refresh_token';
  static const String _keyUserId = 'user_id';
  static const String _keyUserEmail = 'user_email';

  final FlutterSecureStorage _secureStorage;
  final SharedPreferences _prefs;

  SessionStore({
    required SharedPreferences prefs,
    FlutterSecureStorage? secureStorage,
  })  : _prefs = prefs,
        _secureStorage = secureStorage ??
            const FlutterSecureStorage(
              aOptions: AndroidOptions(
                encryptedSharedPreferences: true,
              ),
            );

  /// 保存令牌（安全存储）
  Future<void> saveTokens({
    required String accessToken,
    required String refreshToken,
  }) async {
    await _secureStorage.write(key: _keyAccessToken, value: accessToken);
    await _secureStorage.write(key: _keyRefreshToken, value: refreshToken);
  }

  /// 获取访问令牌
  Future<String?> getAccessToken() async {
    return await _secureStorage.read(key: _keyAccessToken);
  }

  /// 获取刷新令牌
  Future<String?> getRefreshToken() async {
    return await _secureStorage.read(key: _keyRefreshToken);
  }

  /// 保存用户信息（非敏感）
  Future<void> saveUserInfo({
    required String userId,
    required String email,
  }) async {
    await _prefs.setString(_keyUserId, userId);
    await _prefs.setString(_keyUserEmail, email);
  }

  /// 获取用户 ID
  String? getUserId() {
    return _prefs.getString(_keyUserId);
  }

  /// 获取用户邮箱
  String? getUserEmail() {
    return _prefs.getString(_keyUserEmail);
  }

  /// 检查是否已登录
  Future<bool> isLoggedIn() async {
    final accessToken = await getAccessToken();
    return accessToken != null && accessToken.isNotEmpty;
  }

  /// 清除会话（退出登录）
  Future<void> clearSession() async {
    await _secureStorage.delete(key: _keyAccessToken);
    await _secureStorage.delete(key: _keyRefreshToken);
    await _prefs.remove(_keyUserId);
    await _prefs.remove(_keyUserEmail);
  }
}

/// SessionStore Provider
final sessionStoreProvider = Provider<SessionStore>((ref) {
  throw UnimplementedError('SessionStore must be initialized in main()');
});
