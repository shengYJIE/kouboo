#!/bin/bash
# Flutter 快速验证脚本

echo "=== Flutter 安装验证 ==="

FLUTTER_BIN="/c/Users/syj/flutter/bin"
FLUTTER_EXE="$FLUTTER_BIN/flutter"

# 检查 Flutter 可执行文件
if [ ! -f "$FLUTTER_EXE" ]; then
    echo "❌ 错误：找不到 Flutter"
    exit 1
fi

echo "✓ Flutter 可执行文件存在"

# 检查版本
echo ""
echo "=== Flutter 版本 ==="
"$FLUTTER_EXE" --version

echo ""
echo "=== 配置检查 ==="
echo "Flutter 路径: $FLUTTER_BIN"
echo "当前 PATH: $PATH"

if [[ ":$PATH:" == *":$FLUTTER_BIN:"* ]]; then
    echo "✓ Flutter 已在 PATH 中"
else
    echo "⚠ Flutter 未在 PATH 中（需要在 PowerShell 中配置）"
fi

echo ""
echo "✓ 验证完成"
