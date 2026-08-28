# Kouboo Mobile 项目初始化脚本
# 在 Flutter 安装完成后运行

$projectDir = "D:\kouboo\mobile"
$flutter = "C:\Users\syj\flutter\bin\flutter.bat"

Write-Host "=== Kouboo Mobile 项目初始化 ===" -ForegroundColor Cyan

# 检查 Flutter
if (-not (Test-Path $flutter)) {
    Write-Host "错误: Flutter 未安装" -ForegroundColor Red
    exit 1
}

# 进入项目目录
Set-Location $projectDir
Write-Host "项目目录: $projectDir" -ForegroundColor Green

# 1. 安装依赖
Write-Host "`n[1/3] 安装项目依赖..." -ForegroundColor Yellow
& $flutter pub get

if ($LASTEXITCODE -ne 0) {
    Write-Host "错误: 依赖安装失败" -ForegroundColor Red
    exit 1
}
Write-Host "✓ 依赖安装完成" -ForegroundColor Green

# 2. 生成代码
Write-Host "`n[2/3] 生成代码文件 (*.g.dart, *.freezed.dart, *.mocks.dart)..." -ForegroundColor Yellow
& $flutter pub run build_runner build --delete-conflicting-outputs

if ($LASTEXITCODE -ne 0) {
    Write-Host "错误: 代码生成失败" -ForegroundColor Red
    exit 1
}
Write-Host "✓ 代码生成完成" -ForegroundColor Green

# 3. 运行测试
Write-Host "`n[3/3] 运行单元测试..." -ForegroundColor Yellow
& $flutter test

if ($LASTEXITCODE -ne 0) {
    Write-Host "警告: 部分测试失败，请检查输出" -ForegroundColor Yellow
} else {
    Write-Host "✓ 所有测试通过" -ForegroundColor Green
}

Write-Host "`n=== 初始化完成 ===" -ForegroundColor Cyan
Write-Host "任务 19 验证: " -NoNewline
if ($LASTEXITCODE -eq 0) {
    Write-Host "✓ 通过" -ForegroundColor Green
} else {
    Write-Host "✗ 需要修复" -ForegroundColor Red
}
