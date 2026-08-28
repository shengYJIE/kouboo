# 为 Kouboo Mobile 项目生成平台文件
# 在开发环境配置完成后运行

$projectDir = "D:\kouboo\mobile"
$flutter = "C:\Users\syj\flutter\bin\flutter.bat"

Write-Host "=== 生成 Flutter 平台文件 ===" -ForegroundColor Cyan

# 进入项目目录
Set-Location $projectDir
Write-Host "项目目录: $projectDir" -ForegroundColor Green

# 生成平台文件
Write-Host "`n运行: flutter create . --platforms=android,ios,windows" -ForegroundColor Yellow
Write-Host "这将生成以下目录：" -ForegroundColor Cyan
Write-Host "  - android/    (Android 平台配置)" -ForegroundColor Gray
Write-Host "  - ios/        (iOS 平台配置)" -ForegroundColor Gray
Write-Host "  - windows/    (Windows 平台配置)" -ForegroundColor Gray
Write-Host ""

& $flutter create . --platforms=android,ios,windows

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n✓ 平台文件生成成功" -ForegroundColor Green

    # 验证平台目录
    Write-Host "`n验证平台目录：" -ForegroundColor Yellow

    if (Test-Path "android") {
        Write-Host "  ✓ android/" -ForegroundColor Green
    } else {
        Write-Host "  ✗ android/" -ForegroundColor Red
    }

    if (Test-Path "ios") {
        Write-Host "  ✓ ios/" -ForegroundColor Green
    } else {
        Write-Host "  ✗ ios/" -ForegroundColor Red
    }

    if (Test-Path "windows") {
        Write-Host "  ✓ windows/" -ForegroundColor Green
    } else {
        Write-Host "  ✗ windows/" -ForegroundColor Red
    }

    # 更新 .gitignore（平台文件部分已在之前添加）
    Write-Host "`n✓ .gitignore 已配置（跳过平台生成文件）" -ForegroundColor Green

} else {
    Write-Host "`n✗ 平台文件生成失败" -ForegroundColor Red
    Write-Host "请检查 flutter doctor 输出" -ForegroundColor Yellow
}

Write-Host "`n=== 完成 ===" -ForegroundColor Cyan
Write-Host "现在可以：" -ForegroundColor Yellow
Write-Host "1. 在 Android Studio 中打开项目: $projectDir"
Write-Host "2. 运行 Android 模拟器或连接真机"
Write-Host "3. 运行应用: flutter run"
Write-Host "4. 继续任务 20 开发"
