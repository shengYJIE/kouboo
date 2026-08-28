$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$fontDir = Join-Path $repoRoot 'mobile\assets\fonts'
$headers = @{ 'User-Agent' = 'Kouboo-font-vendor' }
$commitResponse = Invoke-RestMethod `
    -Headers $headers `
    -Uri 'https://api.github.com/repos/google/fonts/commits/main'
$commit = ([string]$commitResponse.sha).ToLowerInvariant()
if ($commit -notmatch '^[0-9a-f]{40}$') {
    throw 'Google Fonts main did not resolve to a 40-character commit'
}

$fonts = @(
    [ordered]@{
        id = 'noto_sans_sc'
        family = 'Noto Sans SC'
        remote = 'ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf'
        file = 'NotoSansSC-VariableFont_wght.ttf'
        license_file = 'OFL-NotoSansSC.txt'
    },
    [ordered]@{
        id = 'noto_serif_sc'
        family = 'Noto Serif SC'
        remote = 'ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf'
        file = 'NotoSerifSC-VariableFont_wght.ttf'
        license_file = 'OFL-NotoSerifSC.txt'
    },
    [ordered]@{
        id = 'zcool_qingke_huangyou'
        family = 'ZCOOL QingKe HuangYou'
        remote = 'ofl/zcoolqingkehuangyou/ZCOOLQingKeHuangYou-Regular.ttf'
        file = 'ZCOOLQingKeHuangYou-Regular.ttf'
        license_file = 'OFL-ZCOOLQingKeHuangYou.txt'
    },
    [ordered]@{
        id = 'ma_shan_zheng'
        family = 'Ma Shan Zheng'
        remote = 'ofl/mashanzheng/MaShanZheng-Regular.ttf'
        file = 'MaShanZheng-Regular.ttf'
        license_file = 'OFL-MaShanZheng.txt'
    }
)

if (($fonts.id | Sort-Object -Unique).Count -ne 4 -or
    ($fonts.family | Sort-Object -Unique).Count -ne 4) {
    throw 'Font IDs and families must be unique'
}

New-Item -ItemType Directory -Force -Path $fontDir | Out-Null
$utf8WithoutBom = New-Object System.Text.UTF8Encoding($false)
$manifestFonts = foreach ($font in $fonts) {
    $source = "https://raw.githubusercontent.com/google/fonts/$commit/$($font.remote)"
    $fontPath = Join-Path $fontDir $font.file
    $licensePath = Join-Path $fontDir $font.license_file
    Invoke-WebRequest -Headers $headers -Uri $source -OutFile $fontPath
    Invoke-WebRequest `
        -Headers $headers `
        -Uri "https://raw.githubusercontent.com/google/fonts/$commit/$((Split-Path $font.remote -Parent).Replace('\', '/'))/OFL.txt" `
        -OutFile $licensePath
    $licenseLines = [System.IO.File]::ReadAllLines($licensePath) |
        ForEach-Object { $_.TrimEnd() }
    [System.IO.File]::WriteAllText(
        $licensePath,
        ($licenseLines -join "`n") + "`n",
        $utf8WithoutBom
    )
    if ((Get-Item -LiteralPath $fontPath).Length -le 100000) {
        throw "Font download is unexpectedly small: $($font.file)"
    }
    if ((Get-Item -LiteralPath $licensePath).Length -le 100) {
        throw "Font license is missing or empty: $($font.license_file)"
    }
    [ordered]@{
        id = $font.id
        family = $font.family
        file = $font.file
        license = 'OFL-1.1'
        license_file = $font.license_file
        source = $source
        sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $fontPath).Hash.ToLowerInvariant()
    }
}

$manifest = [ordered]@{
    schema_version = 1
    fonts = @($manifestFonts)
}
$json = $manifest | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText(
    (Join-Path $fontDir 'manifest.json'),
    $json + [Environment]::NewLine,
    $utf8WithoutBom
)

Write-Output "Vendored $($manifestFonts.Count) fonts from google/fonts@$commit"
