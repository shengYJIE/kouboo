import 'dart:convert';

import 'package:dio/dio.dart';
import '../../core/api/api_client.dart';

/// 认证异常
class AuthException implements Exception {
  final String message;
  final String? code;

  AuthException(this.message, {this.code});

  @override
  String toString() =>
      'AuthException: $message${code != null ? ' ($code)' : ''}';
}

/// 注册请求
class RegisterRequest {
  final String email;
  final String password;
  final String? displayName;

  RegisterRequest({
    required this.email,
    required this.password,
    this.displayName,
  });

  Map<String, dynamic> toJson() => {
        'email': email,
        'password': password,
        if (displayName != null) 'display_name': displayName,
      };
}

/// 登录请求
class LoginRequest {
  final String email;
  final String password;

  LoginRequest({
    required this.email,
    required this.password,
  });

  Map<String, dynamic> toJson() => {
        'email': email,
        'password': password,
      };
}

/// 认证响应
class AuthResponse {
  final String accessToken;
  final String refreshToken;
  final String userId;
  final String email;

  AuthResponse({
    required this.accessToken,
    required this.refreshToken,
    required this.userId,
    required this.email,
  });

  factory AuthResponse.fromJson(
    Map<String, dynamic> json, {
    String? fallbackEmail,
  }) {
    final accessToken = json['access_token'] as String;
    return AuthResponse(
      accessToken: accessToken,
      refreshToken: json['refresh_token'] as String,
      userId: (json['user_id'] as Object?)?.toString() ??
          _jwtSubject(accessToken) ??
          fallbackEmail ??
          '',
      email: json['email'] as String? ?? fallbackEmail ?? '',
    );
  }
}

String? _jwtSubject(String token) {
  final parts = token.split('.');
  if (parts.length != 3) return null;
  try {
    final payload = jsonDecode(
      utf8.decode(base64Url.decode(base64Url.normalize(parts[1]))),
    ) as Map<String, dynamic>;
    return payload['sub']?.toString();
  } on FormatException {
    return null;
  }
}

/// 认证服务
class AuthService {
  final ApiClient _apiClient;

  AuthService(this._apiClient);

  /// 注册
  Future<AuthResponse> register(RegisterRequest request) async {
    try {
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/auth/register',
        data: request.toJson(),
      );

      if (response.statusCode == 201 || response.statusCode == 200) {
        return AuthResponse.fromJson(response.data!,
            fallbackEmail: request.email);
      } else {
        throw AuthException('注册失败');
      }
    } on DioException catch (e) {
      throw _handleDioError(e);
    }
  }

  /// 登录
  Future<AuthResponse> login(LoginRequest request) async {
    try {
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/auth/login',
        data: request.toJson(),
      );

      if (response.statusCode == 200) {
        return AuthResponse.fromJson(response.data!,
            fallbackEmail: request.email);
      } else {
        throw AuthException('登录失败');
      }
    } on DioException catch (e) {
      throw _handleDioError(e);
    }
  }

  /// 刷新令牌
  Future<AuthResponse> refreshToken(String refreshToken) async {
    try {
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/auth/refresh',
        data: {'refresh_token': refreshToken},
      );

      if (response.statusCode == 200) {
        return AuthResponse.fromJson(response.data!);
      } else {
        throw AuthException('令牌刷新失败');
      }
    } on DioException catch (e) {
      throw _handleDioError(e);
    }
  }

  /// 退出登录
  Future<void> logout(String refreshToken) async {
    try {
      await _apiClient.post<void>(
        '/auth/logout',
        data: {'refresh_token': refreshToken},
      );
    } on DioException catch (e) {
      // 退出登录即使失败也应该清除本地会话
      throw _handleDioError(e);
    }
  }

  /// 处理 Dio 错误
  AuthException _handleDioError(DioException e) {
    if (e.response != null) {
      final statusCode = e.response!.statusCode;
      final data = e.response!.data;

      String message = '请求失败';
      String? code;

      if (data is Map<String, dynamic>) {
        message = (data['message'] ?? data['detail'] ?? message) as String;
        code = data['code'] as String?;
      }

      switch (statusCode) {
        case 400:
          return AuthException(message, code: code ?? 'BAD_REQUEST');
        case 401:
          return AuthException('认证失败', code: code ?? 'UNAUTHORIZED');
        case 403:
          return AuthException('无权限', code: code ?? 'FORBIDDEN');
        case 409:
          return AuthException(message, code: code ?? 'CONFLICT');
        case 429:
          return AuthException('请求过于频繁，请稍后重试', code: 'RATE_LIMIT');
        case 500:
          return AuthException('服务器错误', code: 'SERVER_ERROR');
        default:
          return AuthException(message, code: code);
      }
    }

    // 网络错误
    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.sendTimeout ||
        e.type == DioExceptionType.receiveTimeout) {
      return AuthException('连接超时，请检查网络', code: 'TIMEOUT');
    }

    if (e.type == DioExceptionType.connectionError) {
      return AuthException('网络连接失败', code: 'CONNECTION_ERROR');
    }

    return AuthException('未知错误', code: 'UNKNOWN');
  }
}
