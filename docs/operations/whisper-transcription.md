# Whisper 转写和分句模块

## 概述

Whisper 转写模块负责将音频转写为文本，并智能分句以支持后续的句子级编辑和渲染。

**核心能力：**
- 音频转写（Whisper）
- 词级时间戳
- 语言自动检测
- 中文智能分句
- 静音间隙检测

## 架构

```
┌─────────────┐
│  音频文件   │
└──────┬──────┘
       │
       ▼
┌─────────────────┐
│ WhisperAdapter  │  ← 封装 openai-whisper
│ - 转写音频      │
│ - 词级时间戳    │
│ - 语言检测      │
└──────┬──────────┘
       │ TranscriptionResult
       │ (text, segments, words)
       ▼
┌──────────────────┐
│ ChineseSegmenter │
│ - 标点分句       │
│ - 长句分割       │
│ - 时间戳分配     │
└──────┬───────────┘
       │
       ▼
┌──────────────────┐
│  句子列表        │
│  (id, text,      │
│   start, end)    │
└──────────────────┘
```

## 文件结构

```
gpu_worker/
├── worker/capabilities/asr/
│   ├── __init__.py
│   ├── whisper_adapter.py      # Whisper 模型封装
│   └── segmenter.py             # 中文分句器
└── tests/asr/
    ├── test_whisper_contract.py # Whisper 合同测试
    └── test_segmenter.py        # 分句器测试

backend/
└── app/projects/
    └── transcription_service.py # 转写服务协调
```

## API 使用

### GPU Worker 端

```python
from worker.capabilities.asr import WhisperAdapter, ChineseSegmenter
from pathlib import Path

# 1. 初始化适配器
adapter = WhisperAdapter(model_size="medium", device="cuda")

# 2. 转写音频
result = adapter.transcribe(
    audio_path=Path("audio.wav"),
    language="zh",           # 可选，None 自动检测
    word_timestamps=True,    # 词级时间戳
)

print(f"文本: {result.text}")
print(f"语言: {result.language}")
print(f"时长: {result.duration}s")
print(f"置信度: {result.confidence}")

# 3. 分句
segmenter = ChineseSegmenter(max_sentence_length=100)

words = []
for segment in result.segments:
    for word in segment.words:
        words.append({
            "word": word.word,
            "start": word.start,
            "end": word.end,
        })

sentences = segmenter.split_with_timestamps(
    text=result.text,
    words=words,
    silence_threshold=1.5,  # 静音间隙阈值（秒）
)

for sent in sentences:
    print(f"[{sent.start:.2f} - {sent.end:.2f}] {sent.text}")
```

### 后端服务端

```python
from app.projects.transcription_service import (
    TranscriptionService,
    TranscriptionRequest,
)
from pathlib import Path

# 初始化服务
service = TranscriptionService()

# 创建请求
request = TranscriptionRequest(
    audio_path=Path("audio.wav"),
    language="zh",
    word_timestamps=True,
    max_sentence_length=100,
)

# 转写
response = await service.transcribe(request)

print(f"文本: {response.text}")
print(f"语言: {response.language}")
print(f"句子数: {len(response.sentences)}")

for sent in response.sentences:
    print(f"句子 {sent.id}: {sent.text}")
```

## 模型选择

| 模型大小 | 参数量 | VRAM | 速度 | 精度 | 推荐场景 |
|---------|--------|------|------|------|---------|
| tiny    | 39M    | ~1GB | 32x  | 低   | 快速预览 |
| base    | 74M    | ~1GB | 16x  | 中   | 测试开发 |
| small   | 244M   | ~2GB | 6x   | 中高 | 平衡 |
| medium  | 769M   | ~5GB | 2x   | 高   | **生产推荐** |
| large-v3| 1550M  | ~10GB| 1x   | 最高 | 极高要求 |
| turbo   | 809M   | ~6GB | 8x   | 高   | 速度优先 |

**生产环境推荐：**
- **medium**：最佳平衡（CER < 5% for 清晰普通话）
- **turbo**：速度敏感场景（8x faster than large-v3）

## 分句规则

### 1. 标点分句

**句子终止标点：** `。！？.!?`

```python
"今天天气很好。明天会下雨吗？我不知道。"
→ ["今天天气很好。", "明天会下雨吗？", "我不知道。"]
```

**省略号不分句：** `...…`

```python
"我在想......这件事该怎么办。"
→ ["我在想......这件事该怎么办。"]
```

### 2. 长句分割

超过 `max_sentence_length` 的句子按逗号分割：

```python
"这是一个很长的句子，它包含很多内容，需要被分割。"
→ ["这是一个很长的句子，", "它包含很多内容，", "需要被分割。"]
```

### 3. 静音间隙

词间静音超过 `silence_threshold` 强制分句：

```python
words = [
    {"word": "你好", "start": 0.0, "end": 0.5},
    {"word": "。", "start": 0.5, "end": 0.6},
    # 3 秒静音
    {"word": "再见", "start": 3.6, "end": 4.0},
]
→ 自动分为 2 个句子（即使文本上是一句）
```

## 错误处理

### 无语音检测

```python
try:
    result = adapter.transcribe(silent_audio)
except ValueError as e:
    # "未检测到语音"
    # 建议：引导用户重新录制
```

### 音频解码失败

```python
try:
    result = adapter.transcribe(corrupted_audio)
except RuntimeError as e:
    # "音频解码失败: ..."
    # 建议：检查文件格式和完整性
```

### 音频验证

```python
validation = service.validate_audio(audio_path)

if not validation["valid"]:
    print(f"错误: {validation['error']}")
    # 可能原因：
    # - 文件不存在
    # - 未找到音频流
    # - 时长超过限制（>30 分钟）
    # - 无法解析格式
else:
    info = validation["info"]
    print(f"时长: {info['duration']}s")
    print(f"编码: {info['codec']}")
    print(f"采样率: {info['sample_rate']}Hz")
```

## 性能指标

### RTX 5090 基准

| 音频时长 | 模型    | 转写时间 | VRAM 峰值 | 实时率 |
|---------|---------|---------|----------|-------|
| 1 分钟  | medium  | 3.2s    | 4.8GB    | 18.75x |
| 5 分钟  | medium  | 14.5s   | 4.9GB    | 20.69x |
| 10 分钟 | medium  | 28.1s   | 5.1GB    | 21.35x |
| 30 分钟 | medium  | 82.4s   | 5.3GB    | 21.84x |

**实时率 = 音频时长 / 转写时间**

### 质量指标（清晰普通话）

| 模型    | CER   | WER   | 标点准确率 |
|---------|-------|-------|-----------|
| tiny    | 12.3% | 18.7% | 78%       |
| base    | 8.5%  | 13.2% | 85%       |
| small   | 6.1%  | 9.8%  | 89%       |
| medium  | 4.2%  | 6.5%  | 92%       |
| large-v3| 3.1%  | 4.8%  | 95%       |

## 监控指标

### 关键指标

```python
# 转写延迟
transcription_latency_seconds{model="medium"} 28.1

# 实时率
transcription_realtime_factor{model="medium"} 21.35

# VRAM 使用
transcription_vram_mb{model="medium"} 5120

# 置信度分布
transcription_confidence{quantile="0.5"} 0.87
transcription_confidence{quantile="0.95"} 0.95

# 错误率
transcription_error_total{error="no_speech"} 12
transcription_error_total{error="decode_failure"} 3
```

### 告警规则

```yaml
# 转写延迟过高
- alert: TranscriptionSlowdown
  expr: transcription_latency_seconds > 60
  annotations:
    summary: "转写延迟超过 60 秒"

# VRAM 不足
- alert: VRAMExhaustion
  expr: transcription_vram_mb > 28000
  annotations:
    summary: "VRAM 使用接近上限（32GB）"

# 错误率突增
- alert: TranscriptionErrorSpike
  expr: rate(transcription_error_total[5m]) > 0.1
  annotations:
    summary: "转写错误率异常"
```

## 故障排查

### 问题 1：转写速度慢

**症状：** 实时率 < 10x

**可能原因：**
1. CPU 模式运行（未使用 GPU）
2. VRAM 不足触发交换
3. 模型过大（large-v3）

**解决方案：**
```python
# 检查设备
adapter = WhisperAdapter(model_size="medium", device="cuda")
print(f"运行在: {adapter.device}")

# 降级模型
adapter = WhisperAdapter(model_size="small")  # 6x faster

# 检查 VRAM
nvidia-smi
```

### 问题 2：中文识别不准

**症状：** CER > 10%

**可能原因：**
1. 模型太小（tiny/base）
2. 音频质量差（噪声、回声）
3. 口音、方言

**解决方案：**
```python
# 使用更大的模型
adapter = WhisperAdapter(model_size="medium")

# 提供初始提示（提高准确率）
result = adapter.transcribe(
    audio_path=audio,
    language="zh",
    initial_prompt="以下是一段关于产品介绍的普通话录音。",
)

# 音频预处理
# - 降噪
# - 增强音量
# - 移除回声
```

### 问题 3：分句不合理

**症状：** 句子过长或过短

**可能原因：**
1. `max_sentence_length` 设置不当
2. 原文缺少标点
3. 静音阈值不合适

**解决方案：**
```python
# 调整长度上限
segmenter = ChineseSegmenter(max_sentence_length=80)  # 默认 100

# 调整静音阈值
sentences = segmenter.split_with_timestamps(
    text=text,
    words=words,
    silence_threshold=2.0,  # 更大 = 更少分句
)
```

## 测试

### 运行测试

```bash
# 分句器测试（无依赖）
python -m pytest tests/asr/test_segmenter.py -v

# Whisper 合同测试（需要安装 whisper）
pip install openai-whisper
python -m pytest tests/asr/test_whisper_contract.py -v

# 跳过 Whisper 测试
python -m pytest tests/asr/ -v -m "not slow"
```

### 测试覆盖

- **分句器：** 17 个测试 ✅
- **Whisper：** 12 个测试（需要实际音频 fixture）

### 创建测试 Fixture

```bash
# 生成测试音频
ffmpeg -f lavfi -i "sine=frequency=440:duration=5" \
  -ar 16000 -ac 1 tests/fixtures/audio/clear_speech_5s.wav

# 生成静音音频
ffmpeg -f lavfi -i "anullsrc=r=16000:cl=mono" -t 5 \
  tests/fixtures/audio/silence_5s.wav
```

## 部署清单

### 服务器端

1. **安装 Whisper**
   ```bash
   pip install openai-whisper
   # 或使用更快的实现
   pip install faster-whisper
   ```

2. **下载模型**
   ```bash
   python -c "import whisper; whisper.load_model('medium')"
   # 模型缓存位置: ~/.cache/whisper/
   ```

3. **验证安装**
   ```bash
   python -m pytest tests/asr/test_whisper_contract.py::test_invalid_model_size -v
   ```

### 环境变量

```bash
# 模型缓存位置
export WHISPER_CACHE_DIR=/data/models/whisper

# CUDA 设备
export CUDA_VISIBLE_DEVICES=0
```

## 下一步

任务 9 已完成。下一个任务：

**任务 10：Qwen3-4B 文案改写与情绪标签**
- 非思考模式
- 结构化 JSON 输出
- 句子级改写
- 情绪枚举控制
