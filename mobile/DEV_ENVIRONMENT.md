# Flutter 开发环境安装指南

## 安装状态

### 已完成
- ✅ Flutter SDK 3.44.8 (stable)
- ✅ Dart SDK 3.12.2
- ✅ Git
- ✅ Chrome/Edge (Web 开发)
- ✅ Windows 10/11

### 安装中
- 🔄 Visual Studio 2022 Build Tools (Windows 桌面开发)
- 🔄 Android Studio 2026.1.3.7 (Android 开发)

## 安装进度

### Visual Studio Build Tools
- **安装路径**: `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools`
- **工作负载**: Desktop development with C++
- **状态**: 安装程序已启动，正在安装组件

### Android Studio
- **安装路径**: `C:\Program Files\Android\Android Studio`
- **版本**: 2026.1.3.7
- **状态**: 正在下载安装包 (~1.2GB)

## 安装完成后的步骤

### 1. 配置 Android SDK

首次启动 Android Studio：
```bash
# 启动 Android Studio
"C:\Program Files\Android\Android Studio\bin\studio64.exe"

# 按照向导完成初始设置：
# - 选择 Standard 安装类型
# - 下载 Android SDK、SDK Platform、Android Emulator
# - 接受所有许可协议
```

Android SDK 将安装到：`%LOCALAPPDATA%\Android\Sdk`

### 2. 接受 Android Licenses

```powershell
flutter doctor --android-licenses
# 输入 'y' 接受所有许可协议
```

### 3. 配置 Android SDK 路径（如果需要）

```powershell
flutter config --android-sdk "$env:LOCALAPPDATA\Android\Sdk"
```

### 4. 验证环境

```powershell
# 运行配置脚本
D:\kouboo\configure_dev_env.ps1

# 或手动运行
flutter doctor -v
```

期望输出：
```
[√] Flutter (Channel stable, 3.44.8)
[√] Windows Version (Windows 11)
[√] Android toolchain (Android SDK version X.X.X)
[√] Chrome - develop for the web
[√] Visual Studio - develop Windows apps (Visual Studio Build Tools 2022)
```

### 5. 生成平台文件

```powershell
# 为 Kouboo Mobile 生成 Android/iOS/Windows 平台文件
D:\kouboo\mobile\generate_platforms.ps1

# 或手动运行
cd D:\kouboo\mobile
flutter create . --platforms=android,ios,windows
```

这将生成：
- `android/` - Android 平台配置
- `ios/` - iOS 平台配置（需要 macOS）
- `windows/` - Windows 平台配置

### 6. 运行应用

```powershell
cd D:\kouboo\mobile

# Windows 桌面
flutter run -d windows

# Android 模拟器（需先启动模拟器）
flutter run -d android

# Chrome 浏览器
flutter run -d chrome
```

## 常见问题

### Q: flutter doctor 显示 Android licenses 未接受
**A**: 运行 `flutter doctor --android-licenses` 并输入 'y'

### Q: 找不到 Android SDK
**A**: 
1. 启动 Android Studio 完成初始设置
2. 运行 `flutter config --android-sdk "%LOCALAPPDATA%\Android\Sdk"`

### Q: Visual Studio 未检测到
**A**: 
1. 确认安装完成：`Test-Path "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools"`
2. 重新运行 `flutter doctor`
3. 如果仍失败，重启终端

### Q: 如何更新 Flutter
**A**: 
```bash
cd C:\Users\syj\flutter
git pull
flutter upgrade
```

## HarmonyOS NEXT 支持

HarmonyOS NEXT 支持需要额外配置，将在任务 24 中完成：
- 安装 DevEco Studio
- 配置 HarmonyOS SDK
- 安装 Flutter HarmonyOS 插件

## 下一步

完成开发环境配置后，继续：
- **任务 20**: 资源库和分片上传
- **任务 21**: 项目文案、改写和句子编辑器
- **任务 22**: 字幕、画面槽和画中画编辑器
- **任务 23**: 封面、任务进度、下载和分享
- **任务 24**: HarmonyOS NEXT 平台插件
- **任务 25**: 三端签名构建和真机冒烟测试
