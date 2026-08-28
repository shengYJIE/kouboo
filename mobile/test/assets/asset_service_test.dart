import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/annotations.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/core/api/api_client.dart';
import 'package:kouboo/features/assets/models/asset.dart';
import 'package:kouboo/features/assets/asset_service.dart';

@GenerateMocks([ApiClient, Dio])
import 'asset_service_test.mocks.dart';

Map<String, dynamic> assetJson({int id = 9}) {
  return {
    'id': id,
    'owner_user_id': 2,
    'asset_type': 'audio',
    'asset_role': 'voice',
    'filename': 'voice.wav',
    's3_key': 'users/2/audio/voice.wav',
    'mime_type': 'audio/wav',
    'library_sequence': 7,
    'size_bytes': 1024,
    'is_deleted': false,
    'created_at': '2026-08-10T00:00:00Z',
    'updated_at': '2026-08-10T00:00:00Z',
  };
}

Response<Map<String, dynamic>> assetResponse(
  Map<String, dynamic> json, {
  int statusCode = 200,
}) {
  return Response<Map<String, dynamic>>(
    requestOptions: RequestOptions(path: '/assets/${json['id']}'),
    data: json,
    statusCode: statusCode,
  );
}

void main() {
  late MockApiClient apiClient;
  late MockDio uploadDio;
  late MockDio apiDio;
  late AssetService service;

  setUp(() {
    apiClient = MockApiClient();
    uploadDio = MockDio();
    apiDio = MockDio();
    when(apiClient.dio).thenReturn(apiDio);
    service = AssetService(apiClient: apiClient, uploadDio: uploadDio);
  });

  test('parses the backend asset array', () async {
    when(apiClient.get<List<dynamic>>('/assets')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        data: [assetJson()],
        statusCode: 200,
      ),
    );

    final response = await service.getAssets();

    final asset = response.assets.single;
    expect(asset.id, '9');
    expect(asset.name, 'voice.wav');
    expect(asset.type.name, 'voice');
    expect(asset.librarySequence, 7);
    expect(asset.mimeType, 'audio/wav');
    expect(asset.toJson()['librarySequence'], 7);
    expect(asset.toJson()['mimeType'], 'audio/wav');
    expect(asset.copyWith(name: 'renamed.wav').librarySequence, 7);
    expect(asset.copyWith(name: 'renamed.wav').mimeType, 'audio/wav');
  });

  test('creates an asset and uploads bytes to the presigned URL', () async {
    final file = File('${Directory.systemTemp.path}/kouboo-voice.wav');
    await file.writeAsBytes([1, 2, 3]);
    addTearDown(() => file.delete());

    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        data: {
          'asset_id': 9,
          'upload_url': 'https://oss.example/upload',
        },
        statusCode: 201,
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/upload',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenAnswer(
      (_) async => Response<void>(
        requestOptions: RequestOptions(path: 'https://oss.example/upload'),
        statusCode: 200,
      ),
    );

    final assetId = await service.uploadAsset(
      file: file,
      type: AssetType.voice,
      onProgress: (_) {},
    );

    expect(assetId, '9');
    verify(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: {
        'filename': 'kouboo-voice.wav',
        'asset_type': 'audio',
        'asset_role': 'voice',
        'mime_type': 'audio/wav',
        'size_bytes': 3,
      },
    )).called(1);
  });

  test('temporary album upload is scoped to its project', () async {
    final file = File('${Directory.systemTemp.path}/kouboo-insert.jpg');
    await file.writeAsBytes([1, 2, 3]);
    addTearDown(() => file.delete());
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        data: {
          'asset_id': 10,
          'upload_url': 'https://oss.example/temporary',
        },
        statusCode: 201,
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/temporary',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenAnswer(
      (_) async => Response<void>(
        requestOptions: RequestOptions(path: 'https://oss.example/temporary'),
        statusCode: 200,
      ),
    );

    await service.uploadAsset(
      file: file,
      type: AssetType.material,
      role: AssetRole.material,
      projectId: 31,
      temporary: true,
      onProgress: (_) {},
    );

    verify(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: {
        'filename': 'kouboo-insert.jpg',
        'asset_type': 'image',
        'asset_role': 'material',
        'mime_type': 'image/jpeg',
        'size_bytes': 3,
        'project_id': 31,
        'temporary': true,
      },
    )).called(1);
  });

  test('downloads an output asset through the authenticated API stream', () async {
    final directory = await Directory.systemTemp.createTemp('kouboo-output-');
    addTearDown(() => directory.delete(recursive: true));
    when(apiDio.download(
      '/assets/77/content',
      any,
      onReceiveProgress: anyNamed('onReceiveProgress'),
    )).thenAnswer((invocation) async {
      final path = invocation.positionalArguments[1] as String;
      await File(path).writeAsBytes([4, 5, 6]);
      return Response<void>(
        requestOptions: RequestOptions(path: '/assets/77/content'),
        statusCode: 200,
      );
    });

    final file = await service.downloadOutputAsset(
      '77',
      destinationDirectory: directory,
    );

    expect(await file.readAsBytes(), [4, 5, 6]);
    expect(file.path, endsWith('kouboo-output-77.mp4'));
    verify(apiClient.dio).called(greaterThan(0));
  });

  test('reports an API download failure', () async {
    final directory = await Directory.systemTemp.createTemp('kouboo-expired-');
    addTearDown(() => directory.delete(recursive: true));
    when(apiDio.download(
      '/assets/77/content',
      any,
      onReceiveProgress: anyNamed('onReceiveProgress'),
    )).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: '/assets/77/content'),
        response: Response<void>(
          requestOptions: RequestOptions(path: '/assets/77/content'),
          statusCode: 500,
        ),
        type: DioExceptionType.badResponse,
      ),
    );

    await expectLater(
      service.downloadOutputAsset('77', destinationDirectory: directory),
      throwsA(
        isA<AssetServiceException>()
            .having((error) => error.code, 'code', 'UNKNOWN_ERROR'),
      ),
    );
  });

  test('parses preparation fields from the backend asset payload', () async {
    when(apiClient.get<Map<String, dynamic>>('/assets/9')).thenAnswer(
      (_) async => assetResponse({
        ...assetJson(),
        'status': 'failed',
        'thumbnail_url': 'https://oss.example/thumb.jpg?signature=x',
        'validation_result': {
          'error_message': '未检测到清晰人声',
          'task_id': 55,
        },
        'voice_reference_text': '样本中实际朗读的原文',
      }),
    );

    final asset = await service.getAsset('9');

    expect(asset.status, AssetStatus.failed);
    expect(asset.thumbnailUrl, 'https://oss.example/thumb.jpg?signature=x');
    expect(asset.validationResult?['task_id'], 55);
    expect(asset.errorMessage, '未检测到清晰人声');
    expect(asset.voiceReferenceText, '样本中实际朗读的原文');
  });

  test('prepares an avatar without a voice reference text', () async {
    when(apiClient.post<Map<String, dynamic>>(
      '/assets/9/prepare',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/9/prepare'),
        data: {'asset_id': 9, 'status': 'processing', 'task_id': 55},
        statusCode: 202,
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/assets/9')).thenAnswer(
      (_) async => assetResponse({...assetJson(), 'status': 'processing'}),
    );

    final asset = await service.prepareAsset('9');

    expect(asset.status, AssetStatus.processing);
    verify(apiClient.post<Map<String, dynamic>>(
      '/assets/9/prepare',
      data: const <String, dynamic>{},
    )).called(1);
    verify(apiClient.get<Map<String, dynamic>>('/assets/9')).called(1);
  });

  test('prepares a voice with the trimmed spoken reference text', () async {
    when(apiClient.post<Map<String, dynamic>>(
      '/assets/9/prepare',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/9/prepare'),
        data: {'asset_id': 9, 'status': 'processing', 'task_id': 55},
        statusCode: 202,
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/assets/9')).thenAnswer(
      (_) async => assetResponse(assetJson()),
    );

    await service.prepareAsset('9', voiceReferenceText: '  实际朗读原文  ');

    verify(apiClient.post<Map<String, dynamic>>(
      '/assets/9/prepare',
      data: {'voice_reference_text': '实际朗读原文'},
    )).called(1);
  });

  test('blank reference text is never sent to prepare', () async {
    when(apiClient.post<Map<String, dynamic>>(
      '/assets/9/prepare',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/9/prepare'),
        data: {'asset_id': 9, 'status': 'ready'},
        statusCode: 200,
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/assets/9')).thenAnswer(
      (_) async => assetResponse(assetJson()),
    );

    await service.prepareAsset('9', voiceReferenceText: '   ');

    verify(apiClient.post<Map<String, dynamic>>(
      '/assets/9/prepare',
      data: const <String, dynamic>{},
    )).called(1);
  });

  test('prepare rejection keeps the backend error code and message', () async {
    when(apiClient.post<Map<String, dynamic>>(
      '/assets/9/prepare',
      data: anyNamed('data'),
    )).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: '/assets/9/prepare'),
        response: Response<Map<String, dynamic>>(
          requestOptions: RequestOptions(path: '/assets/9/prepare'),
          statusCode: 400,
          data: const {
            'code': 'VOICE_REFERENCE_TEXT_REQUIRED',
            'message': '请提供声音参考文案',
            'retryable': true,
          },
        ),
        type: DioExceptionType.badResponse,
      ),
    );

    await expectLater(
      service.prepareAsset('9'),
      throwsA(
        isA<AssetServiceException>()
            .having(
                (error) => error.code, 'code', 'VOICE_REFERENCE_TEXT_REQUIRED')
            .having((error) => error.message, 'message', '请提供声音参考文案'),
      ),
    );
  });

  test('pollAssetStatus stops once the asset is ready', () async {
    var calls = 0;
    when(apiClient.get<Map<String, dynamic>>('/assets/9')).thenAnswer(
      (_) async {
        calls += 1;
        return assetResponse({
          ...assetJson(),
          'status': calls < 2 ? 'processing' : 'ready',
        });
      },
    );

    final asset = await service.pollAssetStatus(
      '9',
      interval: Duration.zero,
      timeout: const Duration(seconds: 5),
    );

    expect(asset.status, AssetStatus.ready);
    expect(calls, 2);
  });

  test('pollAssetStatus stops once the asset failed', () async {
    when(apiClient.get<Map<String, dynamic>>('/assets/9')).thenAnswer(
      (_) async => assetResponse({
        ...assetJson(),
        'status': 'failed',
        'validation_result': {'error_message': '未检测到人脸'},
      }),
    );

    final asset = await service.pollAssetStatus(
      '9',
      interval: Duration.zero,
      timeout: const Duration(seconds: 5),
    );

    expect(asset.status, AssetStatus.failed);
    expect(asset.errorMessage, '未检测到人脸');
    verify(apiClient.get<Map<String, dynamic>>('/assets/9')).called(1);
  });

  test('pollAssetStatus throws a stable timeout error', () async {
    when(apiClient.get<Map<String, dynamic>>('/assets/9')).thenAnswer(
      (_) async => assetResponse({...assetJson(), 'status': 'processing'}),
    );

    await expectLater(
      service.pollAssetStatus(
        '9',
        interval: const Duration(milliseconds: 5),
        timeout: const Duration(milliseconds: 20),
      ),
      throwsA(
        isA<AssetServiceException>()
            .having((error) => error.code, 'code', 'PROCESSING_TIMEOUT'),
      ),
    );
  });
}
