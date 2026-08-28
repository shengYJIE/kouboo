# 三端签名构建和真机冒烟测试

## 概述

Kouboo 移动端支持三个平台：
- **Windows 桌面** (已完成)
- **Web 渐进式应用** (已完成)
- **HarmonyOS NEXT** (文档完成，需 DevEco Studio 实现)

## 1. Windows 桌面签名构建

### 签名证书准备

```powershell
# 生成自签名证书（开发测试）
$cert = New-SelfSignedCertificate `
  -Type CodeSigningCert `
  -Subject "CN=Kouboo Development" `
  -KeyUsage DigitalSignature `
  -FriendlyName "Kouboo Code Signing" `
  -CertStoreLocation "Cert:\CurrentUser\My" `
  -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3")

# 导出证书
$password = ConvertTo-SecureString -String "your_password" -Force -AsPlainText
Export-PfxCertificate `
  -Cert $cert `
  -FilePath "D:\kouboo\mobile\windows\kouboo_cert.pfx" `
  -Password $password
```

### 构建和签名

```powershell
# 1. 构建 Windows 应用
flutter build windows --release

# 2. 创建 MSIX 包
flutter pub run msix:create

# 3. 签名 MSIX（如果需要）
signtool sign /f kouboo_cert.pfx /p your_password /fd SHA256 `
  build\windows\x64\runner\Release\kouboo.msix
```

### 测试清单

- [ ] 应用启动正常
- [ ] 登录/注册功能
- [ ] 资源上传（分片上传）
- [ ] 项目创建和编辑
- [ ] 字幕编辑器
- [ ] 画面槽拖拽
- [ ] 视频生成
- [ ] 下载和分享

## 2. Web 应用构建

### 构建生产版本

```bash
# 构建 Web 应用
flutter build web --release --web-renderer canvaskit

# 输出目录: build/web/
```

### PWA 配置

已配置文件：
- `web/manifest.json` - PWA 清单
- `web/icons/` - 应用图标
- Service Worker 支持

### 部署到服务器

```bash
# 示例：部署到 Nginx
sudo cp -r build/web/* /var/www/kouboo/
sudo systemctl reload nginx

# 或使用 Firebase Hosting
firebase deploy --only hosting
```

### 测试清单

- [ ] 桌面浏览器访问（Chrome/Edge/Firefox）
- [ ] 移动浏览器访问（Chrome Mobile/Safari）
- [ ] PWA 安装功能
- [ ] 离线缓存（Service Worker）
- [ ] 响应式布局
- [ ] 触摸手势支持
- [ ] 文件上传功能
- [ ] 视频播放

## 3. HarmonyOS NEXT 构建

### 前置条件

```bash
# 1. 安装 DevEco Studio 5.0.0+
# 下载: https://developer.harmonyos.com/deveco-studio

# 2. 配置 HarmonyOS SDK (API 12+)

# 3. 创建 HarmonyOS 项目
flutter create . --platforms=harmony
```

### 签名配置

在 DevEco Studio 中：

1. **自动签名**（开发测试）
   - Build > Generate Key and CSR
   - 在 AGC 控制台创建应用
   - 下载 profile 文件

2. **手动签名**（发布）
   - 准备 .p12 证书和 .p7b profile
   - 在 `build-profile.json5` 配置签名信息

```json5
{
  "app": {
    "signingConfigs": [{
      "name": "default",
      "type": "HarmonyOS",
      "material": {
        "certpath": "path/to/cert.p12",
        "storePassword": "your_password",
        "keyAlias": "your_alias",
        "keyPassword": "your_password",
        "profile": "path/to/profile.p7b",
        "signAlg": "SHA256withECDSA"
      }
    }]
  }
}
```

### 构建 HAP

```bash
# 构建 HarmonyOS 应用包
flutter build hap --release

# 输出: build/harmony/outputs/default/entry-default-signed.hap
```

### 测试清单

- [ ] 真机安装（HarmonyOS NEXT 设备）
- [ ] 应用启动和权限授予
- [ ] 原生视频播放器
- [ ] 文件选择器（图片/视频）
- [ ] 网络请求功能
- [ ] 数据持久化
- [ ] 应用生命周期
- [ ] 内存和性能监控

## 4. 自动化测试脚本

### smoke_test.sh

```bash
#!/bin/bash

echo "=== Kouboo 冒烟测试 ==="

# 1. 运行单元测试
echo "运行单元测试..."
flutter test
if [ $? -ne 0 ]; then
  echo "❌ 单元测试失败"
  exit 1
fi
echo "✅ 单元测试通过"

# 2. 代码分析
echo "运行代码分析..."
flutter analyze
if [ $? -ne 0 ]; then
  echo "❌ 代码分析失败"
  exit 1
fi
echo "✅ 代码分析通过"

# 3. 构建 Windows
echo "构建 Windows 应用..."
flutter build windows --release
if [ $? -ne 0 ]; then
  echo "❌ Windows 构建失败"
  exit 1
fi
echo "✅ Windows 构建成功"

# 4. 构建 Web
echo "构建 Web 应用..."
flutter build web --release
if [ $? -ne 0 ]; then
  echo "❌ Web 构建失败"
  exit 1
fi
echo "✅ Web 构建成功"

echo ""
echo "=== 冒烟测试完成 ==="
echo "✅ 所有检查通过"
```

### smoke_test.ps1

```powershell
Write-Host "=== Kouboo 冒烟测试 ===" -ForegroundColor Cyan

# 1. 运行单元测试
Write-Host "运行单元测试..." -ForegroundColor Yellow
flutter test
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ 单元测试失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ 单元测试通过" -ForegroundColor Green

# 2. 代码分析
Write-Host "运行代码分析..." -ForegroundColor Yellow
flutter analyze
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ 代码分析失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ 代码分析通过" -ForegroundColor Green

# 3. 构建 Windows
Write-Host "构建 Windows 应用..." -ForegroundColor Yellow
flutter build windows --release
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Windows 构建失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ Windows 构建成功" -ForegroundColor Green

# 4. 构建 Web
Write-Host "构建 Web 应用..." -ForegroundColor Yellow
flutter build web --release
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Web 构建失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ Web 构建成功" -ForegroundColor Green

Write-Host ""
Write-Host "=== 冒烟测试完成 ===" -ForegroundColor Cyan
Write-Host "✅ 所有检查通过" -ForegroundColor Green
```

## 5. CI/CD 集成

### GitHub Actions 示例

```yaml
name: Build and Test

on:
  push:
    branches: [ main, develop ]
  pull_request:
    branches: [ main ]

jobs:
  test:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v3
      
      - uses: subosito/flutter-action@v2
        with:
          flutter-version: '3.44.8'
          channel: 'stable'
      
      - name: Install dependencies
        run: flutter pub get
        working-directory: mobile
      
      - name: Run tests
        run: flutter test
        working-directory: mobile
      
      - name: Analyze code
        run: flutter analyze
        working-directory: mobile
  
  build-windows:
    needs: test
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v3
      
      - uses: subosito/flutter-action@v2
        with:
          flutter-version: '3.44.8'
      
      - name: Build Windows
        run: flutter build windows --release
        working-directory: mobile
      
      - name: Upload artifact
        uses: actions/upload-artifact@v3
        with:
          name: windows-build
          path: mobile/build/windows/x64/runner/Release/
  
  build-web:
    needs: test
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      
      - uses: subosito/flutter-action@v2
        with:
          flutter-version: '3.44.8'
      
      - name: Build Web
        run: flutter build web --release
        working-directory: mobile
      
      - name: Upload artifact
        uses: actions/upload-artifact@v3
        with:
          name: web-build
          path: mobile/build/web/
```

## 6. 发布检查清单

### 发布前

- [ ] 所有单元测试通过
- [ ] 代码分析无错误
- [ ] 版本号更新 (`pubspec.yaml`)
- [ ] CHANGELOG 更新
- [ ] 签名证书配置正确
- [ ] 隐私政策和用户协议

### Windows

- [ ] MSIX 包构建成功
- [ ] 数字签名验证通过
- [ ] 安装和卸载测试
- [ ] 应用商店元数据准备

### Web

- [ ] PWA 离线功能测试
- [ ] HTTPS 部署
- [ ] SEO 元数据配置
- [ ] 性能优化（Lighthouse 评分）

### HarmonyOS

- [ ] HAP 包签名验证
- [ ] 应用商店审核资料
- [ ] 隐私权限说明
- [ ] 适配多种设备尺寸

## 7. 性能基准

### 启动时间
- 冷启动: < 3 秒
- 热启动: < 1 秒

### 内存占用
- 空闲: < 150 MB
- 编辑: < 300 MB
- 渲染: < 500 MB

### 包体积
- Windows MSIX: < 50 MB
- Web (gzip): < 5 MB
- HarmonyOS HAP: < 30 MB

## 8. 问题排查

### Windows 签名失败
```powershell
# 检查证书
Get-PfxCertificate -FilePath kouboo_cert.pfx

# 重新导入证书
Import-PfxCertificate -FilePath kouboo_cert.pfx -CertStoreLocation Cert:\CurrentUser\My
```

### Web 部署 404
- 检查 `base href` 配置
- 确认服务器支持 SPA 路由
- 配置 Nginx rewrite 规则

### HarmonyOS 安装失败
- 检查设备 API 版本
- 验证签名配置
- 查看 DevEco Studio 日志
