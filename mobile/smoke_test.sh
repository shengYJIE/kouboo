#!/bin/bash

echo "=== Kouboo 冒烟测试 ==="

# 进入 mobile 目录
cd "$(dirname "$0")"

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

# 3. 构建 Windows (仅在 Windows 上)
if [[ "$OSTYPE" == "msys" || "$OSTYPE" == "win32" ]]; then
  echo "构建 Windows 应用..."
  flutter build windows --release
  if [ $? -ne 0 ]; then
    echo "❌ Windows 构建失败"
    exit 1
  fi
  echo "✅ Windows 构建成功"
fi

# 4. 构建 Web
echo "构建 Web 应用..."
flutter build web --release --web-renderer canvaskit
if [ $? -ne 0 ]; then
  echo "❌ Web 构建失败"
  exit 1
fi
echo "✅ Web 构建成功"

echo ""
echo "=== 冒烟测试完成 ==="
echo "✅ 所有检查通过"
echo ""
echo "构建产物:"
if [[ "$OSTYPE" == "msys" || "$OSTYPE" == "win32" ]]; then
  echo "  - Windows: build/windows/x64/runner/Release/"
fi
echo "  - Web: build/web/"
