# Flutter 配置脚本
# 在 Flutter 克隆完成后运行此脚本

$flutterBin = "C:\Users\syj\flutter\bin"
$flutterExe = Join-Path $flutterBin "flutter.bat"

Write-Host "开始配置 Flutter..." -ForegroundColor Green

# 验证 Flutter 已安装
if (-not (Test-Path $flutterExe)) {
    Write-Host "错误：找不到 Flutter，请确保克隆已完成" -ForegroundColor Red
    exit 1
}

Write-Host "✓ Flutter 已安装到: $flutterBin" -ForegroundColor Green

# 添加到 PATH 环境变量
Write-Host "正在配置环境变量..." -ForegroundColor Yellow
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")

if ($userPath -notlike "*$flutterBin*") {
    $newPath = if ($userPath) { "$userPath;$flutterBin" } else { $flutterBin }
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    Write-Host "✓ 已添加 Flutter 到用户 PATH" -ForegroundColor Green
} else {
    Write-Host "✓ Flutter 已在 PATH 中" -ForegroundColor Green
}

# 更新当前会话的 PATH
$env:Path = "$env:Path;$flutterBin"
Write-Host "✓ 当前会话 PATH 已更新" -ForegroundColor Green

# 运行 flutter doctor
Write-Host "`n运行 flutter doctor..." -ForegroundColor Yellow
& $flutterExe doctor -v

Write-Host "`n✓ Flutter 配置完成！" -ForegroundColor Green
Write-Host "`n后续步骤：" -ForegroundColor Cyan
Write-Host "1. 安装项目依赖: cd D:\kouboo\mobile && flutter pub get"
Write-Host "2. 生成代码: flutter pub run build_runner build"
Write-Host "3. 运行测试: flutter test"
Write-Host "4. 根据 flutter doctor 提示安装其他依赖"
