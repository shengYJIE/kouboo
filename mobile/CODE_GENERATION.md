# Flutter 代码生成文档

本项目使用以下代码生成工具：

## 工具列表

- **json_serializable**: JSON 序列化/反序列化
- **freezed**: 不可变数据类和联合类型
- **mockito**: 测试 mock 对象生成

## 生成命令

### 生成所有文件

```bash
cd mobile
flutter pub get
flutter pub run build_runner build --delete-conflicting-outputs
```

### 监听模式（开发时）

```bash
flutter pub run build_runner watch --delete-conflicting-outputs
```

### 清理生成的文件

```bash
flutter pub run build_runner clean
```

## 生成的文件模式

- `*.g.dart` - json_serializable 生成的序列化代码
- `*.freezed.dart` - freezed 生成的数据类代码
- `*.mocks.dart` - mockito 生成的测试 mock 代码

**注意：** 这些文件已被添加到 `.gitignore`，不会提交到版本控制。

## 使用示例

### JSON 序列化

```dart
import 'package:json_annotation/json_annotation.dart';

part 'user.g.dart';

@JsonSerializable()
class User {
  final String id;
  final String name;
  
  User({required this.id, required this.name});
  
  factory User.fromJson(Map<String, dynamic> json) => _$UserFromJson(json);
  Map<String, dynamic> toJson() => _$UserToJson(this);
}
```

### Freezed 数据类

```dart
import 'package:freezed_annotation/freezed_annotation.dart';

part 'result.freezed.dart';

@freezed
class Result<T> with _$Result<T> {
  const factory Result.success(T data) = Success<T>;
  const factory Result.error(String message) = Error<T>;
}
```

### Mockito Mock 类

```dart
import 'package:mockito/annotations.dart';

@GenerateMocks([ApiClient, SessionStore])
void main() {
  // 测试代码
}
```
