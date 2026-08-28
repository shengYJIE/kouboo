# 抖音解析器运维文档

## 概述

抖音导入模块提供双通道视频导入能力：
- **主通道**：自建解析器，直接解析抖音页面
- **备用通道**：yt-dlp，在主通道失败时自动切换

## 架构设计

### URL 安全策略

**SSRF 防护：**
- ✅ 阻断 localhost (127.0.0.0/8, ::1)
- ✅ 阻断私有网络 (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16)
- ✅ 阻断链路本地 (169.254.0.0/16, fe80::/10)
- ✅ 阻断云元数据 (169.254.169.254)
- ✅ 重定向链验证
- ✅ 最大重定向次数限制

**URL 提取：**
- 支持 HTTP/HTTPS URL
- 支持短链接和长链接
- 自动从分享文本中提取
- 拒绝非 HTTP(S) 协议

### 通道切换逻辑

```
用户输入
  ↓
URL 提取与验证
  ↓
主通道解析
  ├─ 成功 → 返回结果
  ├─ 私密/删除/地区限制 → 直接返回错误（不重试）
  └─ 其他错误 → 切换备用通道
       ↓
    yt-dlp 解析
      ├─ 成功 → 返回结果
      └─ 失败 → 返回聚合错误
```

## 错误码

| 错误码 | 说明 | 可重试 | 建议 |
|--------|------|--------|------|
| `INVALID_URL` | 无效的 URL 格式 | ❌ | 检查链接格式 |
| `SSRF_BLOCKED` | 被安全策略阻止 | ❌ | 使用公网 URL |
| `VIDEO_NOT_FOUND` | 视频不存在或已删除 | ❌ | 直接上传视频 |
| `VIDEO_PRIVATE` | 视频已设为私密 | ❌ | 直接上传视频 |
| `GEO_RESTRICTED` | 地区限制 | ❌ | 使用代理或上传视频 |
| `TIMEOUT` | 请求超时 | ✅ | 稍后重试 |
| `PRIMARY_PARSE_FAILED` | 主解析器失败 | ✅ | 自动切换备用通道 |
| `YTDLP_FAILED` | yt-dlp 失败 | ❌ | 检查 yt-dlp 安装 |
| `ALL_CHANNELS_FAILED` | 所有通道均失败 | ❌ | 直接上传视频 |

## API 使用

### 导入抖音视频

**请求：**
```bash
POST /imports/douyin
Authorization: Bearer <token>
Content-Type: application/json

{
  "share_text": "7.89 abc@def.com https://v.douyin.com/aBc123/ 复制此链接"
}
```

**成功响应（200）：**
```json
{
  "video_id": "7123456789012345678",
  "title": "测试视频",
  "video_url": "https://example.com/video.mp4",
  "cover_url": "https://example.com/cover.jpg",
  "description": "视频描述",
  "author": "作者昵称",
  "duration": 30.5,
  "channel_used": "primary"
}
```

**错误响应（404 - 视频不存在）：**
```json
{
  "detail": {
    "code": "VIDEO_NOT_FOUND",
    "message": "视频不存在或已被删除",
    "retryable": false,
    "suggestion": "建议：直接上传视频文件"
  }
}
```

## 监控指标

### 关键指标

1. **通道成功率**
   - `primary_success_rate`：主通道成功率（目标 ≥ 98%）
   - `ytdlp_success_rate`：yt-dlp 成功率
   - `overall_success_rate`：总体成功率

2. **性能指标**
   - `parse_latency_p95`：解析延迟 P95（目标 ≤ 12s）
   - `expand_short_url_latency`：短链展开延迟
   - `primary_parse_latency`：主通道解析延迟

3. **错误分布**
   - 按错误码统计
   - 私密/删除/地区限制占比
   - 超时和网络错误占比

### 日志记录

```python
# 成功
logger.info(f"导入成功: video_id={video_id}, channel={channel}, latency={latency}ms")

# 通道切换
logger.warning(f"主通道失败: {error_code} - {message}, 切换到备用通道")

# 完全失败
logger.error(f"所有通道失败: video_id={video_id}, errors={errors}")
```

## 故障处理

### 主通道失败率上升

**可能原因：**
1. 抖音页面结构变化
2. 反爬虫策略更新
3. 网络问题

**处理步骤：**
1. 检查最近的失败日志和错误码分布
2. 使用固定测试 URL 验证主通道
3. 如果是页面结构变化：
   - 更新 `primary.py` 中的解析逻辑
   - 添加新的 fixture 测试用例
   - 部署后验证成功率恢复

### yt-dlp 失败率上升

**可能原因：**
1. yt-dlp 版本过旧
2. 依赖缺失
3. 抖音 API 变化

**处理步骤：**
```bash
# 更新 yt-dlp
pip install --upgrade yt-dlp

# 验证安装
yt-dlp --version

# 测试单个 URL
yt-dlp --print json "https://www.douyin.com/video/7123456789012345678"
```

### SSRF 误报

**现象：** 合法 URL 被阻止

**处理：**
1. 检查 URL 是否确实指向私有地址
2. 如果是 DNS 重绑定攻击，保持阻止
3. 如果是误报，更新 `url_policy.py` 白名单逻辑

## 测试

### 单元测试

```bash
# URL 策略测试
pytest tests/imports/test_url_policy.py -v

# 通道切换测试
pytest tests/imports/test_channel_fallback.py -v

# 所有导入测试
pytest tests/imports/ -v
```

### 集成测试

```python
# 测试真实抖音 URL（需要网络）
@pytest.mark.integration
async def test_real_douyin_url():
    service = DouyinImportService()
    result = await service.import_from_url(
        "https://www.douyin.com/video/7123456789012345678"
    )
    assert result.video_id
    assert result.video_url
```

### Canary 测试

维护一组已知可访问的公开视频 URL，定期测试：

```python
CANARY_URLS = [
    "https://www.douyin.com/video/xxx1",
    "https://www.douyin.com/video/xxx2",
    # 定期更新
]

# 每小时运行一次
@pytest.mark.canary
async def test_canary_urls():
    success_count = 0
    for url in CANARY_URLS:
        try:
            await service.import_from_url(url)
            success_count += 1
        except ImportError:
            pass
    
    success_rate = success_count / len(CANARY_URLS)
    assert success_rate >= 0.80  # 80% 通过即可
```

## 维护清单

### 每周
- [ ] 检查通道成功率趋势
- [ ] 查看错误码分布变化
- [ ] 更新 canary URL 列表（移除失效，添加新测试样本）

### 每月
- [ ] 更新 yt-dlp 到最新版本
- [ ] 审查 SSRF 防护规则
- [ ] 性能指标回顾

### 按需
- [ ] 抖音页面结构变化 → 更新主解析器
- [ ] 发现新的攻击向量 → 更新安全策略
- [ ] 用户反馈导入失败 → 分析日志并修复

## 配置

```python
# 环境变量
DOUYIN_IMPORT_TIMEOUT=30  # 请求超时（秒）
DOUYIN_MAX_REDIRECTS=10   # 最大重定向次数
DOUYIN_USER_AGENT="Mozilla/5.0..."  # 自定义 User-Agent
```

## 依赖

```
httpx>=0.27.0         # HTTP 客户端
beautifulsoup4>=4.15  # HTML 解析
yt-dlp>=2026.7.4      # 视频下载工具
```
