# Kouboo Mobile

Kouboo 智能口播数字人移动应用，支持 Android、iOS 和 HarmonyOS NEXT。

## 技术栈

- **框架**: Flutter 3.x
- **状态管理**: Riverpod 2.x
- **网络**: Dio 5.x
- **本地存储**: SharedPreferences + FlutterSecureStorage
- **代码生成**: json_serializable, freezed, mockito

## 项目结构

```
mobile/
├── lib/
│   ├── main.dart                 # 应用入口
│   ├── app.dart                  # 应用主框架
│   ├── core/                     # 核心基础设施
│   │   ├── api/                  # API 客户端
│   │   │   └── api_client.dart
│   │   └── auth/                 # 认证存储
│   │       └── session_store.dart
│   └── features/                 # 功能模块
│       └── auth/                 # 认证功能
│           ├── auth_service.dart
│           └── auth_provider.dart
├── test/                         # 单元测试
│   ├── core/
│   │   └── api_client_test.dart
│   └── auth/
│       ├── auth_service_test.dart
│       └── auth_provider_test.dart
├── integration_test/             # 集成测试
├── android/                      # Android 平台
├── ios/                          # iOS 平台
├── ohos/                         # HarmonyOS NEXT 平台
└── pubspec.yaml                  # 依赖配置
```

## 环境准备

### 1. 安装 Flutter

参考官方文档：https://flutter.dev/docs/get-started/install

推荐版本：Flutter 3.x 稳定版

### 2. 安装依赖

```bash
cd mobile
flutter pub get
```

### 3. 生成代码

```bash
flutter pub run build_runner build --delete-conflicting-outputs
```

## 开发

### 运行测试

```bash
# 运行所有单元测试
flutter test

# 运行特定测试文件
flutter test test/auth/auth_service_test.dart

# 查看测试覆盖率
flutter test --coverage
```

### 代码分析

```bash
# 运行静态分析
flutter analyze

# 格式化代码
dart format lib/ test/
```

### 代码生成

```bash
# 监听模式（开发时）
flutter pub run build_runner watch --delete-conflicting-outputs

# 一次性生成
flutter pub run build_runner build --delete-conflicting-outputs
```

## 运行应用

### Android

```bash
flutter run -d android
```

### iOS

```bash
flutter run -d ios
```

### 模拟器

```bash
# 列出可用设备
flutter devices

# 运行在特定设备
flutter run -d <device_id>
```

## 构建

### Android APK

```bash
flutter build apk --release
```

### iOS IPA

```bash
flutter build ios --release
```

### HarmonyOS HAP

详见 `docs/build/harmonyos-next.md`

## 核心功能

### 已完成 ✅

- **API Client**: HTTP 客户端，自动令牌刷新和错误处理
- **Session Store**: 安全的令牌存储（Keychain/Keystore）
- **Auth Service**: 注册、登录、刷新令牌、退出登录
- **Auth Provider**: Riverpod 状态管理
- **单元测试**: API、认证服务和状态管理测试

### 待实现 🚧

- **UI 界面**: 登录、注册、主页面
- **资源库**: 声音、人物、素材上传和管理
- **项目编辑**: 文案、改写、句子编辑器
- **字幕编辑**: 模板和自定义字幕
- **场景编辑**: 画中画、全屏素材
- **封面编辑**: 抽帧、标题叠加
- **任务进度**: 渲染进度、下载、分享

## 架构设计

### 分层架构

```
UI Layer (Widgets)
    ↓
Provider Layer (Riverpod)
    ↓
Service Layer (Business Logic)
    ↓
Repository Layer (Data Access)
    ↓
API Client / Local Storage
```

### 状态管理

使用 Riverpod 管理应用状态：
- **Provider**: 依赖注入和状态管理
- **StateNotifier**: 复杂状态逻辑
- **FutureProvider**: 异步数据加载
- **StreamProvider**: 实时数据流

### 安全要求

- 访问令牌和刷新令牌存储在平台安全存储
- 敏感数据不写入日志
- API 错误不暴露服务器内部信息
- 自动令牌刷新，失败时清除会话

## 测试策略

- **单元测试**: 业务逻辑、服务、状态管理
- **Widget 测试**: UI 组件和交互
- **集成测试**: 端到端用户流程
- **Mock 测试**: 使用 mockito 隔离外部依赖

## API 端点

后端 API 基地址配置在运行时注入，支持：
- 开发环境: `http://localhost:8000`
- 测试环境: `https://test-api.kouboo.com`
- 生产环境: `https://api.kouboo.com`

## 许可证

专有软件 - Kouboo 项目
