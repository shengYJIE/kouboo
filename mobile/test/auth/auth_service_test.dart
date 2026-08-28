import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/annotations.dart';
import 'package:mockito/mockito.dart';
import 'package:dio/dio.dart';

import 'package:kouboo/core/api/api_client.dart';
import 'package:kouboo/features/auth/auth_service.dart';

@GenerateMocks([ApiClient])
import 'auth_service_test.mocks.dart';

String _tokenWithSub(String subject) {
  final header =
      base64Url.encode(utf8.encode('{"alg":"none"}')).replaceAll('=', '');
  final payload = base64Url
      .encode(utf8.encode(jsonEncode({'sub': subject})))
      .replaceAll('=', '');
  return '$header.$payload.';
}

void main() {
  group('AuthService', () {
    late MockApiClient mockApiClient;
    late AuthService authService;

    setUp(() {
      mockApiClient = MockApiClient();
      authService = AuthService(mockApiClient);
    });

    test('login uses the backend path and accepts a token-only response',
        () async {
      final token = _tokenWithSub('42');
      when(mockApiClient.post<Map<String, dynamic>>(
        '/auth/login',
        data: anyNamed('data'),
      )).thenAnswer(
        (_) async => Response(
          requestOptions: RequestOptions(path: '/auth/login'),
          statusCode: 200,
          data: {
            'access_token': token,
            'refresh_token': 'refresh-token',
            'token_type': 'bearer',
          },
        ),
      );

      final result = await authService.login(
        LoginRequest(email: 'user@example.com', password: 'password123'),
      );

      expect(result.userId, '42');
      expect(result.email, 'user@example.com');
    });

    group('register', () {
      test('should return AuthResponse on successful registration', () async {
        final responseData = {
          'access_token': 'new_access_token',
          'refresh_token': 'new_refresh_token',
          'user_id': 'user_123',
          'email': 'test@kouboo.com',
        };

        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/register',
          data: anyNamed('data'),
        )).thenAnswer((_) async => Response(
              requestOptions: RequestOptions(path: '/auth/register'),
              statusCode: 201,
              data: responseData,
            ));

        final request = RegisterRequest(
          email: 'test@kouboo.com',
          password: 'password123',
          displayName: 'Test User',
        );

        final result = await authService.register(request);

        expect(result.accessToken, equals('new_access_token'));
        expect(result.refreshToken, equals('new_refresh_token'));
        expect(result.userId, equals('user_123'));
        expect(result.email, equals('test@kouboo.com'));

        verify(mockApiClient.post<Map<String, dynamic>>(
          '/auth/register',
          data: {
            'email': 'test@kouboo.com',
            'password': 'password123',
            'display_name': 'Test User',
          },
        )).called(1);
      });

      test('should throw AuthException on 409 conflict (email exists)',
          () async {
        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/register',
          data: anyNamed('data'),
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/register'),
          response: Response(
            requestOptions: RequestOptions(path: '/auth/register'),
            statusCode: 409,
            data: {'message': '邮箱已被注册', 'code': 'EMAIL_EXISTS'},
          ),
          type: DioExceptionType.badResponse,
        ));

        final request = RegisterRequest(
          email: 'existing@kouboo.com',
          password: 'password123',
        );

        expect(
          () => authService.register(request),
          throwsA(isA<AuthException>()
              .having((e) => e.message, 'message', contains('邮箱已被注册'))
              .having((e) => e.code, 'code', equals('EMAIL_EXISTS'))),
        );
      });

      test('should throw AuthException on 400 bad request', () async {
        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/register',
          data: anyNamed('data'),
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/register'),
          response: Response(
            requestOptions: RequestOptions(path: '/auth/register'),
            statusCode: 400,
            data: {'message': '密码强度不足', 'code': 'WEAK_PASSWORD'},
          ),
          type: DioExceptionType.badResponse,
        ));

        final request = RegisterRequest(
          email: 'test@kouboo.com',
          password: '123',
        );

        expect(
          () => authService.register(request),
          throwsA(isA<AuthException>()
              .having((e) => e.message, 'message', contains('密码强度不足'))),
        );
      });
    });

    group('login', () {
      test('should return AuthResponse on successful login', () async {
        final responseData = {
          'access_token': 'login_access_token',
          'refresh_token': 'login_refresh_token',
          'user_id': 'user_456',
          'email': 'login@kouboo.com',
        };

        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/login',
          data: anyNamed('data'),
        )).thenAnswer((_) async => Response(
              requestOptions: RequestOptions(path: '/auth/login'),
              statusCode: 200,
              data: responseData,
            ));

        final request = LoginRequest(
          email: 'login@kouboo.com',
          password: 'password123',
        );

        final result = await authService.login(request);

        expect(result.accessToken, equals('login_access_token'));
        expect(result.refreshToken, equals('login_refresh_token'));
        expect(result.userId, equals('user_456'));
        expect(result.email, equals('login@kouboo.com'));

        verify(mockApiClient.post<Map<String, dynamic>>(
          '/auth/login',
          data: {
            'email': 'login@kouboo.com',
            'password': 'password123',
          },
        )).called(1);
      });

      test('should throw AuthException on 401 unauthorized', () async {
        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/login',
          data: anyNamed('data'),
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/login'),
          response: Response(
            requestOptions: RequestOptions(path: '/auth/login'),
            statusCode: 401,
            data: {'message': '邮箱或密码错误'},
          ),
          type: DioExceptionType.badResponse,
        ));

        final request = LoginRequest(
          email: 'wrong@kouboo.com',
          password: 'wrongpass',
        );

        expect(
          () => authService.login(request),
          throwsA(isA<AuthException>()
              .having((e) => e.code, 'code', equals('UNAUTHORIZED'))),
        );
      });

      test('should throw AuthException on 429 rate limit', () async {
        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/login',
          data: anyNamed('data'),
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/login'),
          response: Response(
            requestOptions: RequestOptions(path: '/auth/login'),
            statusCode: 429,
            data: {'message': '登录尝试过多'},
          ),
          type: DioExceptionType.badResponse,
        ));

        final request = LoginRequest(
          email: 'test@kouboo.com',
          password: 'password123',
        );

        expect(
          () => authService.login(request),
          throwsA(isA<AuthException>()
              .having((e) => e.code, 'code', equals('RATE_LIMIT'))
              .having((e) => e.message, 'message', contains('频繁'))),
        );
      });
    });

    group('refreshToken', () {
      test('should return new tokens on successful refresh', () async {
        final responseData = {
          'access_token': 'refreshed_access_token',
          'refresh_token': 'refreshed_refresh_token',
          'user_id': 'user_789',
          'email': 'refresh@kouboo.com',
        };

        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/refresh',
          data: anyNamed('data'),
        )).thenAnswer((_) async => Response(
              requestOptions: RequestOptions(path: '/auth/refresh'),
              statusCode: 200,
              data: responseData,
            ));

        final result = await authService.refreshToken('old_refresh_token');

        expect(result.accessToken, equals('refreshed_access_token'));
        expect(result.refreshToken, equals('refreshed_refresh_token'));

        verify(mockApiClient.post<Map<String, dynamic>>(
          '/auth/refresh',
          data: {'refresh_token': 'old_refresh_token'},
        )).called(1);
      });

      test('should throw AuthException on invalid refresh token', () async {
        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/refresh',
          data: anyNamed('data'),
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/refresh'),
          response: Response(
            requestOptions: RequestOptions(path: '/auth/refresh'),
            statusCode: 401,
            data: {'message': '刷新令牌无效或已过期'},
          ),
          type: DioExceptionType.badResponse,
        ));

        expect(
          () => authService.refreshToken('invalid_token'),
          throwsA(isA<AuthException>()),
        );
      });
    });

    group('logout', () {
      test('should call logout endpoint', () async {
        when(mockApiClient.post<void>(
          '/auth/logout',
          data: {'refresh_token': 'refresh-token'},
        )).thenAnswer(
          (_) async => Response<void>(
            requestOptions: RequestOptions(path: '/auth/logout'),
            statusCode: 200,
          ),
        );

        await authService.logout('refresh-token');

        verify(mockApiClient.post<void>(
          '/auth/logout',
          data: {'refresh_token': 'refresh-token'},
        )).called(1);
      });

      test('should throw AuthException on logout failure', () async {
        when(mockApiClient.post<void>(
          '/auth/logout',
          data: {'refresh_token': 'bad-token'},
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/logout'),
          response: Response(
            requestOptions: RequestOptions(path: '/auth/logout'),
            statusCode: 500,
          ),
          type: DioExceptionType.badResponse,
        ));

        expect(
          () => authService.logout('bad-token'),
          throwsA(isA<AuthException>()),
        );
      });
    });

    group('error handling', () {
      test('should handle connection timeout', () async {
        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/login',
          data: anyNamed('data'),
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/login'),
          type: DioExceptionType.connectionTimeout,
        ));

        final request = LoginRequest(
          email: 'test@kouboo.com',
          password: 'password123',
        );

        expect(
          () => authService.login(request),
          throwsA(isA<AuthException>()
              .having((e) => e.code, 'code', equals('TIMEOUT'))
              .having((e) => e.message, 'message', contains('超时'))),
        );
      });

      test('should handle connection error', () async {
        when(mockApiClient.post<Map<String, dynamic>>(
          '/auth/login',
          data: anyNamed('data'),
        )).thenThrow(DioException(
          requestOptions: RequestOptions(path: '/auth/login'),
          type: DioExceptionType.connectionError,
        ));

        final request = LoginRequest(
          email: 'test@kouboo.com',
          password: 'password123',
        );

        expect(
          () => authService.login(request),
          throwsA(isA<AuthException>()
              .having((e) => e.code, 'code', equals('CONNECTION_ERROR'))
              .having((e) => e.message, 'message', contains('网络'))),
        );
      });
    });
  });
}
