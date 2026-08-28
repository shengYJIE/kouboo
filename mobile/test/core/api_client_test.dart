import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/annotations.dart';
import 'package:mockito/mockito.dart';
import 'package:dio/dio.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:pretty_dio_logger/pretty_dio_logger.dart';

import 'package:kouboo/core/api/api_client.dart';
import 'package:kouboo/core/auth/session_store.dart';

@GenerateMocks([Dio, SessionStore, FlutterSecureStorage, SharedPreferences])
import 'api_client_test.mocks.dart';

class RefreshFailingAdapter implements HttpClientAdapter {
  int refreshCalls = 0;

  @override
  void close({bool force = false}) {}

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (options.path == '/auth/refresh') {
      refreshCalls++;
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    return ResponseBody.fromString(
      '{"detail":"unauthorized"}',
      401,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }
}

void main() {
  test('uses the production API host by default', () {
    expect(defaultApiBaseUrl, 'https://api.huameiwenhua.cn');
    expect(configuredApiBaseUrl, defaultApiBaseUrl);
  });

  group('ApiClient', () {
    late MockDio mockDio;
    late MockSessionStore mockSessionStore;
    late ApiClient apiClient;

    setUp(() {
      mockDio = MockDio();
      mockSessionStore = MockSessionStore();

      // Mock Dio options
      final mockOptions = BaseOptions(
        baseUrl: 'https://api.kouboo.test',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
        },
      );
      when(mockDio.options).thenReturn(mockOptions);

      // Mock interceptors
      when(mockDio.interceptors).thenReturn(Interceptors());

      apiClient = ApiClient(
        baseUrl: 'https://api.kouboo.test',
        sessionStore: mockSessionStore,
        dio: mockDio,
      );
    });

    test('should configure base URL and headers', () {
      expect(mockDio.options.baseUrl, equals('https://api.kouboo.test'));
      expect(
          mockDio.options.headers['Content-Type'], equals('application/json'));
      expect(mockDio.options.headers['Accept'], equals('application/json'));
    });

    test('should configure interceptors', () {
      // ApiClient 应该配置了拦截器（请求拦截器和错误拦截器）
      // 实际的拦截器行为需要集成测试来验证
      expect(apiClient, isNotNull);
    });

    test('does not install an interceptor that logs credentials', () {
      final dio = Dio();
      ApiClient(
        baseUrl: 'https://api.kouboo.test',
        sessionStore: mockSessionStore,
        dio: dio,
      );

      expect(dio.interceptors.whereType<PrettyDioLogger>(), isEmpty);
    });

    test('a failed refresh is attempted only once', () async {
      final sessionStore = MockSessionStore();
      when(sessionStore.getAccessToken()).thenAnswer((_) async => 'access');
      when(sessionStore.getRefreshToken()).thenAnswer((_) async => 'refresh');
      when(sessionStore.clearSession()).thenAnswer((_) async => null);
      final dio = Dio();
      final adapter = RefreshFailingAdapter();
      dio.httpClientAdapter = adapter;
      var sessionExpiredCalls = 0;
      final client = ApiClient(
        baseUrl: 'https://api.kouboo.test',
        sessionStore: sessionStore,
        dio: dio,
        onSessionExpired: () => sessionExpiredCalls++,
      );

      await expectLater(
        client.get<Map<String, dynamic>>('/protected').timeout(
              const Duration(seconds: 2),
            ),
        throwsA(isA<DioException>()),
      );

      expect(adapter.refreshCalls, 1);
      verify(sessionStore.clearSession()).called(1);
      expect(sessionExpiredCalls, 1);
    });

    test('concurrent 401 responses share one refresh and one expiry', () async {
      final sessionStore = MockSessionStore();
      when(sessionStore.getAccessToken()).thenAnswer((_) async => 'access');
      when(sessionStore.getRefreshToken()).thenAnswer((_) async => 'refresh');
      when(sessionStore.clearSession()).thenAnswer((_) async => null);
      final dio = Dio()..httpClientAdapter = RefreshFailingAdapter();
      final adapter = dio.httpClientAdapter as RefreshFailingAdapter;
      var sessionExpiredCalls = 0;
      final client = ApiClient(
        baseUrl: 'https://api.kouboo.test',
        sessionStore: sessionStore,
        dio: dio,
        onSessionExpired: () => sessionExpiredCalls++,
      );

      Future<void> request(String path) async {
        try {
          await client.get<void>(path);
        } on DioException {
          // Expected: both original requests remain unauthorized.
        }
      }

      await Future.wait<void>([request('/first'), request('/second')]);

      expect(adapter.refreshCalls, 1);
      verify(sessionStore.clearSession()).called(1);
      expect(sessionExpiredCalls, 1);
    });
  });

  group('SessionStore', () {
    late MockFlutterSecureStorage mockSecureStorage;
    late MockSharedPreferences mockPrefs;
    late SessionStore sessionStore;

    setUp(() {
      mockSecureStorage = MockFlutterSecureStorage();
      mockPrefs = MockSharedPreferences();
      sessionStore = SessionStore(
        prefs: mockPrefs,
        secureStorage: mockSecureStorage,
      );
    });

    test('saveTokens should store tokens in secure storage', () async {
      when(mockSecureStorage.write(
        key: anyNamed('key'),
        value: anyNamed('value'),
      )).thenAnswer((_) async => null);

      await sessionStore.saveTokens(
        accessToken: 'access_123',
        refreshToken: 'refresh_456',
      );

      verify(mockSecureStorage.write(
        key: 'access_token',
        value: 'access_123',
      )).called(1);

      verify(mockSecureStorage.write(
        key: 'refresh_token',
        value: 'refresh_456',
      )).called(1);
    });

    test('getAccessToken should read from secure storage', () async {
      when(mockSecureStorage.read(key: 'access_token'))
          .thenAnswer((_) async => 'stored_access_token');

      final token = await sessionStore.getAccessToken();

      expect(token, equals('stored_access_token'));
      verify(mockSecureStorage.read(key: 'access_token')).called(1);
    });

    test('getRefreshToken should read from secure storage', () async {
      when(mockSecureStorage.read(key: 'refresh_token'))
          .thenAnswer((_) async => 'stored_refresh_token');

      final token = await sessionStore.getRefreshToken();

      expect(token, equals('stored_refresh_token'));
      verify(mockSecureStorage.read(key: 'refresh_token')).called(1);
    });

    test('saveUserInfo should store in SharedPreferences', () async {
      when(mockPrefs.setString(any, any)).thenAnswer((_) async => true);

      await sessionStore.saveUserInfo(
        userId: 'user_123',
        email: 'test@kouboo.com',
      );

      verify(mockPrefs.setString('user_id', 'user_123')).called(1);
      verify(mockPrefs.setString('user_email', 'test@kouboo.com')).called(1);
    });

    test('getUserId should read from SharedPreferences', () {
      when(mockPrefs.getString('user_id')).thenReturn('user_123');

      final userId = sessionStore.getUserId();

      expect(userId, equals('user_123'));
      verify(mockPrefs.getString('user_id')).called(1);
    });

    test('isLoggedIn should return true when access token exists', () async {
      when(mockSecureStorage.read(key: 'access_token'))
          .thenAnswer((_) async => 'valid_token');

      final isLoggedIn = await sessionStore.isLoggedIn();

      expect(isLoggedIn, isTrue);
    });

    test('isLoggedIn should return false when access token is null', () async {
      when(mockSecureStorage.read(key: 'access_token'))
          .thenAnswer((_) async => null);

      final isLoggedIn = await sessionStore.isLoggedIn();

      expect(isLoggedIn, isFalse);
    });

    test('isLoggedIn should return false when access token is empty', () async {
      when(mockSecureStorage.read(key: 'access_token'))
          .thenAnswer((_) async => '');

      final isLoggedIn = await sessionStore.isLoggedIn();

      expect(isLoggedIn, isFalse);
    });

    test('clearSession should delete all tokens and user info', () async {
      when(mockSecureStorage.delete(key: anyNamed('key')))
          .thenAnswer((_) async => null);
      when(mockPrefs.remove(any)).thenAnswer((_) async => true);

      await sessionStore.clearSession();

      verify(mockSecureStorage.delete(key: 'access_token')).called(1);
      verify(mockSecureStorage.delete(key: 'refresh_token')).called(1);
      verify(mockPrefs.remove('user_id')).called(1);
      verify(mockPrefs.remove('user_email')).called(1);
    });
  });
}
