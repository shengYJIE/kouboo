import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kouboo/core/media/device_video_saver.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('saves an mp4 through the Android MediaStore channel', () async {
    final calls = <MethodCall>[];
    const channel = MethodChannel('cn.huameiwenhua.kouboo/media');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      return 'content://media/external/video/media/7';
    });
    addTearDown(() => TestDefaultBinaryMessengerBinding
        .instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, null));

    final uri = await DeviceVideoSaver.save('/data/user/0/kouboo/output.mp4');

    expect(uri, 'content://media/external/video/media/7');
    expect(calls.single.method, 'saveVideo');
    expect(calls.single.arguments, {
      'path': '/data/user/0/kouboo/output.mp4',
      'relativePath': 'Movies/Kouboo',
    });
  });
}
