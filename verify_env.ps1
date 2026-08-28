# 快速验证开发环境
# 检查所有必需工具是否已正确安装

Write-Host "=== Kouboo 开发环境快速验证 ===" -ForegroundColor Cyan

$allGood = $true

# 1. Flutter
Write-Host "`n[1/5] Flutter SDK" -ForegroundColor Yellow
$flutterExe = "C:\Users\syj\flutter\bin\flutter.bat"
if (Test-Path $flutterExe) {
    $version = & $flutterExe --version 2>&1 | Select-String "Flutter" | Select-Object -First 1
    Write-Host "  ✓ $version" -ForegroundColor Green
} else {
    Write-Host "  ✗ Flutter 未安装" -ForegroundColor Red
    $allGood = $false
}

# 2. Visual Studio Build Tools
Write-Host "`n[2/5] Visual Studio Build Tools" -ForegroundColor Yellow
$vsPath = "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools"
if (Test-Path $vsPath) {
    Write-Host "  ✓ 已安装: $vsPath" -ForegroundColor Green

    # 检查 VC++ 工具
    $vcToolsPath = "$vsPath\VC\Tools\MSVC"
    if (Test-Path $vcToolsPath) {
        $vcVersion = Get-ChildItem $vcToolsPath | Select-Object -First 1 -ExpandProperty Name
        Write-Host "  ✓ VC++ 工具: $vcVersion" -ForegroundColor Green
    } else {
        Write-Host "  ⚠ VC++ 工具未找到（可能仍在安装）" -ForegroundColor Yellow
    }
} else {
    Write-Host "  ✗ Visual Studio Build Tools 未安装" -ForegroundColor Red
    $allGood = $false
}

# 3. Android Studio
Write-Host "`n[3/5] Android Studio" -ForegroundColor Yellow
$asPath = "C:\Program Files\Android\Android Studio"
if (Test-Path $asPath) {
    Write-Host "  ✓ 已安装: $asPath" -ForegroundColor Green
} else {
    Write-Host "  ✗ Android Studio 未安装" -ForegroundColor Red
    $allGood = $false
}

# 4. Android SDK
Write-Host "`n[4/5] Android SDK" -ForegroundColor Yellow
$androidSdk = "$env:LOCALAPPDATA\Android\Sdk"
if (Test-Path $androidSdk) {
    Write-Host "  ✓ 已安装: $androidSdk" -ForegroundColor Green
} else {
    Write-Host "  ⚠ 未找到（需要启动 Android Studio 完成初始设置）" -ForegroundColor Yellow
}

# 5. Git
Write-Host "`n[5/5] Git" -ForegroundColor Yellow
try {
    $gitVersion = git --version 2>&1
    Write-Host "  ✓ $gitVersion" -ForegroundColor Green
} catch {
    Write-Host "  ✗ Git 未安装" -ForegroundColor Red
    $allGood = $false
}

# 总结
Write-Host "`n=== 验证结果 ===" -ForegroundColor Cyan
if ($allGood) {
    Write-Host "✓ 所有必需工具已安装" -ForegroundColor Green
    Write-Host "`n下一步：" -ForegroundColor Yellow
    Write-Host "1. 启动 Android Studio 完成初始设置"
    Write-Host "2. 运行: flutter doctor --android-licenses"
    Write-Host "3. 运行: flutter doctor -v"
    Write-Host "4. 生成平台文件: D:\kouboo\mobile\generate_platforms.ps1"
} else {
    Write-Host "✗ 部分工具缺失，请检查安装" -ForegroundColor Red
}
