# Flutter 安装脚本
# 此脚本将解压 Flutter SDK 并配置环境变量

param(
    [string]$FlutterZip = "C:\Users\syj\flutter_windows.zip",
    [string]$InstallDir = "C:\Users\syj"
)

Write-Host "开始安装 Flutter SDK..." -ForegroundColor Green

# 检查 ZIP 文件是否存在
if (-not (Test-Path $FlutterZip)) {
    Write-Host "错误：找不到 Flutter ZIP 文件: $FlutterZip" -ForegroundColor Red
    exit 1
}

Write-Host "ZIP 文件大小: $((Get-Item $FlutterZip).Length / 1MB) MB" -ForegroundColor Cyan

# 解压 Flutter SDK
Write-Host "正在解压 Flutter SDK 到 $InstallDir..." -ForegroundColor Yellow
try {
    Expand-Archive -Path $FlutterZip -DestinationPath $InstallDir -Force
    Write-Host "✓ 解压完成" -ForegroundColor Green
} catch {
    Write-Host "错误：解压失败 - $_" -ForegroundColor Red
    exit 1
}

# 验证安装
$flutterBin = Join-Path $InstallDir "flutter\bin"
$flutterExe = Join-Path $flutterBin "flutter.bat"

if (-not (Test-Path $flutterExe)) {
    Write-Host "错误：找不到 flutter.bat" -ForegroundColor Red
    exit 1
}

Write-Host "✓ Flutter SDK 已安装到: $flutterBin" -ForegroundColor Green

# 添加到用户 PATH 环境变量
Write-Host "正在配置环境变量..." -ForegroundColor Yellow

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$flutterBin*") {
    $newPath = "$userPath;$flutterBin"
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    Write-Host "✓ 已添加 Flutter 到 PATH" -ForegroundColor Green

    # 更新当前会话的 PATH
    $env:Path = "$env:Path;$flutterBin"
} else {
    Write-Host "✓ Flutter 已在 PATH 中" -ForegroundColor Green
}

# 运行 flutter doctor
Write-Host "`n运行 flutter doctor 检查环境..." -ForegroundColor Yellow
& $flutterExe doctor

Write-Host "`n✓ Flutter 安装完成！" -ForegroundColor Green
Write-Host "请重启终端或 IDE 以使环境变量生效" -ForegroundColor Cyan
Write-Host "`n下一步操作：" -ForegroundColor Yellow
Write-Host "1. 关闭并重新打开终端/IDE"
Write-Host "2. 运行: flutter doctor"
Write-Host "3. 根据提示安装其他依赖（Android SDK、Visual Studio 等）"
Write-Host "4. 进入项目目录: cd D:\kouboo\mobile"
Write-Host "5. 安装依赖: flutter pub get"
Write-Host "6. 生成代码: flutter pub run build_runner build"
Write-Host "7. 运行测试: flutter test"

# 清理 ZIP 文件（可选）
$cleanup = Read-Host "`n是否删除安装包 flutter_windows.zip? (Y/N)"
if ($cleanup -eq "Y" -or $cleanup -eq "y") {
    Remove-Item $FlutterZip -Force
    Write-Host "✓ 已删除安装包" -ForegroundColor Green
}
