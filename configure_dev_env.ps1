# Flutter 开发环境配置脚本
# 在 Visual Studio 和 Android Studio 安装完成后运行

$flutter = "C:\Users\syj\flutter\bin\flutter.bat"

Write-Host "=== Flutter 开发环境配置 ===" -ForegroundColor Cyan

# 1. 检查 Visual Studio
Write-Host "`n[1/4] 检查 Visual Studio Build Tools..." -ForegroundColor Yellow
$vsPath = "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools"
if (Test-Path $vsPath) {
    Write-Host "✓ Visual Studio Build Tools 已安装" -ForegroundColor Green
} else {
    Write-Host "✗ Visual Studio Build Tools 未找到" -ForegroundColor Red
}

# 2. 检查 Android Studio
Write-Host "`n[2/4] 检查 Android Studio..." -ForegroundColor Yellow
$asPath = "C:\Program Files\Android\Android Studio"
if (Test-Path $asPath) {
    Write-Host "✓ Android Studio 已安装" -ForegroundColor Green
} else {
    Write-Host "✗ Android Studio 未找到" -ForegroundColor Red
}

# 3. 配置 Android SDK 路径（如果需要）
Write-Host "`n[3/4] 配置 Android SDK..." -ForegroundColor Yellow
$androidSdk = "$env:LOCALAPPDATA\Android\Sdk"
if (Test-Path $androidSdk) {
    Write-Host "✓ Android SDK 已存在: $androidSdk" -ForegroundColor Green
    & $flutter config --android-sdk $androidSdk
} else {
    Write-Host "⚠ Android SDK 未找到，需要首次启动 Android Studio 完成设置" -ForegroundColor Yellow
    Write-Host "  1. 启动 Android Studio" -ForegroundColor Cyan
    Write-Host "  2. 按照向导下载 Android SDK" -ForegroundColor Cyan
    Write-Host "  3. 接受 Android licenses: flutter doctor --android-licenses" -ForegroundColor Cyan
}

# 4. 运行 flutter doctor
Write-Host "`n[4/4] 运行 flutter doctor..." -ForegroundColor Yellow
& $flutter doctor -v

Write-Host "`n=== 配置完成 ===" -ForegroundColor Cyan
Write-Host "`n后续步骤：" -ForegroundColor Yellow
Write-Host "1. 如果 Android SDK 未安装，启动 Android Studio 并完成初始设置"
Write-Host "2. 运行: flutter doctor --android-licenses（接受许可协议）"
Write-Host "3. 验证: flutter doctor（确保无 X 标记）"
Write-Host "4. 创建 Android 平台文件: cd D:\kouboo\mobile && flutter create ."
Write-Host "5. 继续任务 20：资源库和分片上传"
