import 'package:flutter/services.dart';

class DeviceVideoSaver {
  const DeviceVideoSaver._();

  static const _channel = MethodChannel('cn.huameiwenhua.kouboo/media');

  static Future<String?> save(String path) => _channel.invokeMethod<String>(
        'saveVideo',
        {'path': path, 'relativePath': 'Movies/Kouboo'},
      );
}
