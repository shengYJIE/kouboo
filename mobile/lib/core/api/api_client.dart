import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../auth/session_store.dart';

const defaultApiBaseUrl = 'https://api.huameiwenhua.cn';
const configuredApiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: defaultApiBaseUrl,
);

/// API 客户端，处理所有后端请求
class ApiClient {
  final Dio _dio;
  final SessionStore _sessionStore;
  final FutureOr<void> Function()? _onSessionExpired;
  final String baseUrl;
  Future<bool>? _refreshFuture;

  // 暴露 Dio 实例供服务层使用
  Dio get dio => _dio;

  ApiClient({
    required this.baseUrl,
    required SessionStore sessionStore,
    Dio? dio,
    FutureOr<void> Function()? onSessionExpired,
  })  : _sessionStore = sessionStore,
        _onSessionExpired = onSessionExpired,
        _dio = dio ?? Dio() {
    _configureDio();
  }

  void _configureDio() {
    _dio.options.baseUrl = baseUrl;
    _dio.options.connectTimeout = const Duration(seconds: 30);
    _dio.options.receiveTimeout = const Duration(seconds: 30);
    _dio.options.headers = {
      'Content-Type': 'application/json',
      'Accept': 'application/json',
    };

    // Request interceptor - 添加访问令牌
    _dio.interceptors.add(InterceptorsWrapper(
      onRequest: (options, handler) async {
        if (options.extra['skipAuth'] != true) {
          final accessToken = await _sessionStore.getAccessToken();
          if (accessToken != null) {
            options.headers['Authorization'] = 'Bearer $accessToken';
          }
        }
        handler.next(options);
      },
      onError: (error, handler) async {
        // 401 未授权 - 尝试刷新令牌
        if (error.response?.statusCode == 401 &&
            error.requestOptions.path != '/auth/refresh' &&
            error.requestOptions.extra['authRetry'] != true) {
          final refreshed = await _refreshOrExpire();
          if (refreshed) {
            // 重试原始请求
            final opts = error.requestOptions;
            final accessToken = await _sessionStore.getAccessToken();
            opts.headers['Authorization'] = 'Bearer $accessToken';
            opts.extra['authRetry'] = true;

            try {
              final response = await _dio.fetch<dynamic>(opts);
              return handler.resolve(response);
            } catch (e) {
              return handler.reject(error);
            }
          }
        }
        handler.next(error);
      },
    ));

    // Logging interceptor (仅在调试模式)
  }

  Future<bool> _refreshOrExpire() async {
    final pending = _refreshFuture;
    if (pending != null) return pending;
    final refresh = _tryRefreshToken().then((refreshed) async {
      if (!refreshed) {
        await _sessionStore.clearSession();
        await Future.sync(() => _onSessionExpired?.call());
      }
      return refreshed;
    });
    _refreshFuture = refresh;
    try {
      return await refresh;
    } finally {
      if (identical(_refreshFuture, refresh)) _refreshFuture = null;
    }
  }

  /// 尝试刷新访问令牌
  Future<bool> _tryRefreshToken() async {
    try {
      final refreshToken = await _sessionStore.getRefreshToken();
      if (refreshToken == null) {
        return false;
      }

      final response = await _dio.post<Map<String, dynamic>>(
        '/auth/refresh',
        data: {'refresh_token': refreshToken},
        options: Options(
          headers: {'Authorization': null}, // 不使用旧的访问令牌
        ),
      );

      if (response.statusCode == 200) {
        final data = response.data!;
        await _sessionStore.saveTokens(
          accessToken: data['access_token'] as String,
          refreshToken: data['refresh_token'] as String,
        );
        return true;
      }
      return false;
    } catch (e) {
      debugPrint('Token refresh failed');
      return false;
    }
  }

  /// GET 请求
  Future<Response<T>> get<T>(
    String path, {
    Map<String, dynamic>? queryParameters,
    Options? options,
    CancelToken? cancelToken,
  }) async {
    return _dio.get<T>(
      path,
      queryParameters: queryParameters,
      options: options,
      cancelToken: cancelToken,
    );
  }

  /// POST 请求
  Future<Response<T>> post<T>(
    String path, {
    dynamic data,
    Map<String, dynamic>? queryParameters,
    Options? options,
    CancelToken? cancelToken,
  }) async {
    return _dio.post<T>(
      path,
      data: data,
      queryParameters: queryParameters,
      options: options,
      cancelToken: cancelToken,
    );
  }

  /// PUT 请求
  Future<Response<T>> put<T>(
    String path, {
    dynamic data,
    Map<String, dynamic>? queryParameters,
    Options? options,
    CancelToken? cancelToken,
  }) async {
    return _dio.put<T>(
      path,
      data: data,
      queryParameters: queryParameters,
      options: options,
      cancelToken: cancelToken,
    );
  }

  /// DELETE 请求
  Future<Response<T>> delete<T>(
    String path, {
    dynamic data,
    Map<String, dynamic>? queryParameters,
    Options? options,
    CancelToken? cancelToken,
  }) async {
    return _dio.delete<T>(
      path,
      data: data,
      queryParameters: queryParameters,
      options: options,
      cancelToken: cancelToken,
    );
  }

  /// PATCH 请求
  Future<Response<T>> patch<T>(
    String path, {
    dynamic data,
    Map<String, dynamic>? queryParameters,
    Options? options,
    CancelToken? cancelToken,
  }) async {
    return _dio.patch<T>(
      path,
      data: data,
      queryParameters: queryParameters,
      options: options,
      cancelToken: cancelToken,
    );
  }

  /// 上传文件
  Future<Response<T>> upload<T>(
    String path, {
    required FormData formData,
    ProgressCallback? onSendProgress,
    Options? options,
    CancelToken? cancelToken,
  }) async {
    return _dio.post<T>(
      path,
      data: formData,
      onSendProgress: onSendProgress,
      options: options,
      cancelToken: cancelToken,
    );
  }

  /// 下载文件
  Future<Response<dynamic>> download(
    String urlPath,
    String savePath, {
    ProgressCallback? onReceiveProgress,
    Map<String, dynamic>? queryParameters,
    CancelToken? cancelToken,
  }) async {
    return _dio.download(
      urlPath,
      savePath,
      queryParameters: queryParameters,
      onReceiveProgress: onReceiveProgress,
      cancelToken: cancelToken,
    );
  }
}

class SessionExpiryNotifier extends ChangeNotifier {
  void expire() => notifyListeners();
}

final sessionExpiryProvider = ChangeNotifierProvider<SessionExpiryNotifier>(
    (_) => SessionExpiryNotifier());

/// API Client Provider
final apiClientProvider = Provider<ApiClient>((ref) {
  final sessionStore = ref.watch(sessionStoreProvider);
  final sessionExpiry = ref.read(sessionExpiryProvider);
  return ApiClient(
    baseUrl: configuredApiBaseUrl,
    sessionStore: sessionStore,
    onSessionExpired: sessionExpiry.expire,
  );
});
