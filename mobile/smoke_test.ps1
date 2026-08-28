Write-Host "=== Kouboo 冒烟测试 ===" -ForegroundColor Cyan

# 进入 mobile 目录
Set-Location $PSScriptRoot

# 1. 运行单元测试
Write-Host "`n运行单元测试..." -ForegroundColor Yellow
flutter test
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ 单元测试失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ 单元测试通过" -ForegroundColor Green

# 2. 代码分析
Write-Host "`n运行代码分析..." -ForegroundColor Yellow
flutter analyze
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ 代码分析失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ 代码分析通过" -ForegroundColor Green

# 3. 构建 Windows
Write-Host "`n构建 Windows 应用..." -ForegroundColor Yellow
flutter build windows --release
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Windows 构建失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ Windows 构建成功" -ForegroundColor Green

# 4. 构建 Web
Write-Host "`n构建 Web 应用..." -ForegroundColor Yellow
flutter build web --release --web-renderer canvaskit
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Web 构建失败" -ForegroundColor Red
    exit 1
}
Write-Host "✅ Web 构建成功" -ForegroundColor Green

Write-Host "`n=== 冒烟测试完成 ===" -ForegroundColor Cyan
Write-Host "✅ 所有检查通过" -ForegroundColor Green
Write-Host "`n构建产物:" -ForegroundColor White
Write-Host "  - Windows: build\windows\x64\runner\Release\" -ForegroundColor Gray
Write-Host "  - Web: build\web\" -ForegroundColor Gray
