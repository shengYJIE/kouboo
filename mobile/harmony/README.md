# HarmonyOS NEXT 平台插件

Kouboo 移动端 HarmonyOS NEXT 平台适配插件。

## 功能

- **原生视频播放器**: 使用 HarmonyOS 原生 VideoPlayer 组件
- **文件选择器**: 支持从本地选择音频、视频、图片文件
- **网络请求**: 封装 @ohos.net.http 实现网络请求
- **数据存储**: 使用 Preferences 实现持久化存储

## 目录结构

```
harmony/
├── entry/
│   └── src/
│       └── main/
│           ├── ets/
│           │   ├── entryability/          # 应用入口
│           │   ├── pages/                 # Flutter 容器页面
│           │   └── plugins/               # 原生插件实现
│           │       ├── VideoPlayerPlugin.ets
│           │       ├── FilePickerPlugin.ets
│           │       ├── HttpClientPlugin.ets
│           │       └── StoragePlugin.ets
│           ├── resources/                 # 资源文件
│           └── module.json5              # 模块配置
└── build-profile.json5                   # 构建配置
```

## 开发环境

- **DevEco Studio**: 5.0.0+
- **HarmonyOS SDK**: API 12+
- **Flutter**: 3.44.8+

## 插件实现

### 1. 视频播放器插件

```typescript
// plugins/VideoPlayerPlugin.ets
import { MethodChannel } from '@ohos/flutter'

export class VideoPlayerPlugin {
  private channel: MethodChannel
  private player: media.AVPlayer

  constructor() {
    this.channel = new MethodChannel('kouboo/video_player')
    this.channel.setMethodCallHandler(this.handleMethodCall.bind(this))
  }

  private async handleMethodCall(call: MethodCall): Promise<any> {
    switch (call.method) {
      case 'initialize':
        return this.initialize(call.arguments['url'])
      case 'play':
        return this.play()
      case 'pause':
        return this.pause()
      case 'seek':
        return this.seek(call.arguments['position'])
      case 'dispose':
        return this.dispose()
      default:
        throw new Error('Method not implemented')
    }
  }

  private async initialize(url: string): Promise<void> {
    this.player = await media.createAVPlayer()
    this.player.url = url
    
    // 监听状态变化
    this.player.on('stateChange', (state) => {
      this.channel.invokeMethod('onStateChanged', { state })
    })
    
    // 监听进度
    this.player.on('timeUpdate', (time) => {
      this.channel.invokeMethod('onProgressChanged', { position: time })
    })
  }

  private async play(): Promise<void> {
    await this.player.play()
  }

  private async pause(): Promise<void> {
    await this.player.pause()
  }

  private async seek(position: number): Promise<void> {
    await this.player.seek(position)
  }

  private async dispose(): Promise<void> {
    await this.player.release()
  }
}
```

### 2. 文件选择器插件

```typescript
// plugins/FilePickerPlugin.ets
import { picker } from '@kit.CoreFileKit'
import { MethodChannel } from '@ohos/flutter'

export class FilePickerPlugin {
  private channel: MethodChannel

  constructor() {
    this.channel = new MethodChannel('kouboo/file_picker')
    this.channel.setMethodCallHandler(this.handleMethodCall.bind(this))
  }

  private async handleMethodCall(call: MethodCall): Promise<any> {
    switch (call.method) {
      case 'pickFile':
        return this.pickFile(call.arguments['type'])
      case 'pickMultipleFiles':
        return this.pickMultipleFiles(call.arguments['type'])
      default:
        throw new Error('Method not implemented')
    }
  }

  private async pickFile(type: string): Promise<string> {
    const photoPicker = new picker.PhotoViewPicker()
    const result = await photoPicker.select({
      MIMEType: this.getMimeType(type),
      maxSelectNumber: 1
    })
    
    return result.photoUris[0]
  }

  private async pickMultipleFiles(type: string): Promise<string[]> {
    const photoPicker = new picker.PhotoViewPicker()
    const result = await photoPicker.select({
      MIMEType: this.getMimeType(type),
      maxSelectNumber: 9
    })
    
    return result.photoUris
  }

  private getMimeType(type: string): picker.PhotoViewMIMETypes {
    switch (type) {
      case 'image':
        return picker.PhotoViewMIMETypes.IMAGE_TYPE
      case 'video':
        return picker.PhotoViewMIMETypes.VIDEO_TYPE
      default:
        return picker.PhotoViewMIMETypes.IMAGE_VIDEO_TYPE
    }
  }
}
```

### 3. 网络请求插件

```typescript
// plugins/HttpClientPlugin.ets
import { http } from '@kit.NetworkKit'
import { MethodChannel } from '@ohos/flutter'

export class HttpClientPlugin {
  private channel: MethodChannel

  constructor() {
    this.channel = new MethodChannel('kouboo/http_client')
    this.channel.setMethodCallHandler(this.handleMethodCall.bind(this))
  }

  private async handleMethodCall(call: MethodCall): Promise<any> {
    switch (call.method) {
      case 'request':
        return this.request(call.arguments)
      default:
        throw new Error('Method not implemented')
    }
  }

  private async request(args: Record<string, Object>): Promise<http.HttpResponse> {
    const httpRequest = http.createHttp()
    
    const response = await httpRequest.request(
      args['url'] as string,
      {
        method: args['method'] as http.RequestMethod,
        header: args['headers'] as Record<string, string>,
        extraData: args['body'],
        connectTimeout: 30000,
        readTimeout: 30000
      }
    )
    
    httpRequest.destroy()
    return response
  }
}
```

### 4. 数据存储插件

```typescript
// plugins/StoragePlugin.ets
import { preferences } from '@kit.ArkData'
import { MethodChannel } from '@ohos/flutter'

export class StoragePlugin {
  private channel: MethodChannel
  private dataStore: preferences.Preferences | null = null

  constructor() {
    this.channel = new MethodChannel('kouboo/storage')
    this.channel.setMethodCallHandler(this.handleMethodCall.bind(this))
    this.initialize()
  }

  private async initialize(): Promise<void> {
    this.dataStore = await preferences.getPreferences(
      getContext(),
      'kouboo_storage'
    )
  }

  private async handleMethodCall(call: MethodCall): Promise<any> {
    switch (call.method) {
      case 'getString':
        return this.getString(call.arguments['key'])
      case 'setString':
        return this.setString(call.arguments['key'], call.arguments['value'])
      case 'remove':
        return this.remove(call.arguments['key'])
      case 'clear':
        return this.clear()
      default:
        throw new Error('Method not implemented')
    }
  }

  private async getString(key: string): Promise<string | null> {
    if (!this.dataStore) return null
    return await this.dataStore.get(key, '') as string
  }

  private async setString(key: string, value: string): Promise<void> {
    if (!this.dataStore) return
    await this.dataStore.put(key, value)
    await this.dataStore.flush()
  }

  private async remove(key: string): Promise<void> {
    if (!this.dataStore) return
    await this.dataStore.delete(key)
    await this.dataStore.flush()
  }

  private async clear(): Promise<void> {
    if (!this.dataStore) return
    await this.dataStore.clear()
    await this.dataStore.flush()
  }
}
```

## Flutter 集成

在 Flutter 侧创建对应的 Dart 接口：

```dart
// lib/platform/harmony/harmony_video_player.dart
import 'package:flutter/services.dart';

class HarmonyVideoPlayer {
  static const MethodChannel _channel = MethodChannel('kouboo/video_player');
  
  Future<void> initialize(String url) async {
    await _channel.invokeMethod('initialize', {'url': url});
  }
  
  Future<void> play() async {
    await _channel.invokeMethod('play');
  }
  
  Future<void> pause() async {
    await _channel.invokeMethod('pause');
  }
  
  Future<void> seek(int position) async {
    await _channel.invokeMethod('seek', {'position': position});
  }
  
  Future<void> dispose() async {
    await _channel.invokeMethod('dispose');
  }
}
```

## 构建和测试

```bash
# 1. 安装 DevEco Studio
# 下载地址: https://developer.harmonyos.com/deveco-studio

# 2. 创建 HarmonyOS 项目
flutter create . --platforms=harmony

# 3. 在 DevEco Studio 中打开 harmony 目录

# 4. 实现插件代码（参考上面的示例）

# 5. 构建 HAP 包
flutter build hap

# 6. 安装到设备
flutter install

# 7. 运行应用
flutter run -d harmony
```

## 权限配置

在 `module.json5` 中添加所需权限：

```json
{
  "module": {
    "requestPermissions": [
      {
        "name": "ohos.permission.INTERNET"
      },
      {
        "name": "ohos.permission.READ_MEDIA"
      },
      {
        "name": "ohos.permission.WRITE_MEDIA"
      }
    ]
  }
}
```

## 注意事项

1. **API 兼容性**: HarmonyOS NEXT 使用全新的 ArkTS 和 ArkUI，与旧版 HarmonyOS 不兼容
2. **Flutter 支持**: 需要 Flutter 3.44.8+ 才支持 HarmonyOS NEXT
3. **设备要求**: 需要运行 HarmonyOS NEXT (API 12+) 的设备
4. **签名**: 真机调试和发布需要配置 HarmonyOS 签名

## 参考文档

- [HarmonyOS NEXT 开发文档](https://developer.huawei.com/consumer/cn/harmonyos/)
- [Flutter HarmonyOS 支持](https://flutter.dev/multi-platform/harmony)
- [ArkTS 开发指南](https://developer.huawei.com/consumer/cn/doc/arkts/)
