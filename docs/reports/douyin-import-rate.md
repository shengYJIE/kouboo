# 抖音导入成功率验收

## 2026-08-09 正式候选适用性复核

正式运行代码 `ee8274ca616b737c0f4690248282821172534745` 相对下方 `9d3db113` 的差异只涉及 OSS 客户端和验收/部署资料，没有修改 `backend/app/imports` 或 canary runner。因此固定 50 样本的 50/50、100% 结果继续作为当前候选证据，不重复请求外部平台以制造无意义波动。

## 样本与口径

- 日期：2026-08-08
- 固定样本：`tests/douyin_canary/samples.json`
- 分母：50；样本 ID、URL 和 `eligibility=included` 在 runner 启动时校验，运行期间不排除样本
- 运行命令：

```powershell
python tests/douyin_canary/run_canary.py `
  --output docs/reports/douyin_canary/2026-08-08-live-results-attempt4.json `
  --concurrency 3 --timeout 45
```

- 安全约束：不保存 cookies、Authorization、签名媒体 URL 或完整错误消息；结果 JSON 只保留样本 ID、状态、通道、耗时和错误码。

## 结果

### 当前代码候选：`9d3db113f7f83e24a397d8b816d27f481c2cfb5e`

- 使用当前代码候选独立重跑固定 50 个公开样本，结果文件为 `docs/reports/douyin_canary/2026-08-08-live-results-9d3db113.json`。
- 运行命令：
  ```powershell
  python tests/douyin_canary/run_canary.py `
    --output docs/reports/douyin_canary/2026-08-08-live-results-9d3db113.json `
    --concurrency 3 --timeout 45
  ```
- 分母：50；成功：50；失败：0；成功率：**100%**；主通道：50；yt-dlp：0。
- `run_at`：`2026-08-08T07:27:01.366224+00:00`。
- JSON SHA-256：`69f1a938dd33e9f3c5af976850e426328968f9e6385f785a150df9ab93a37fe8`。
- 证据复核：样本数 50、唯一 ID 50、状态全部为 `success`；敏感字段模式扫描 clean。因此硬闸门 3 PASS。

| 尝试 | 分母 | 成功 | 失败 | 主通道 | yt-dlp | 成功率 | 结果文件 |
|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 50 | 26 | 24 | 26 | 0 | 52% | `docs/reports/douyin_canary/2026-08-08-live-results.json` |
| 2 | 50 | 37 | 13 | 37 | 0 | 74% | `docs/reports/douyin_canary/2026-08-08-live-results-attempt2.json` |
| 3 | 50 | 47 | 3 | 47 | 0 | 94% | `docs/reports/douyin_canary/2026-08-08-live-results-attempt3.json` |
| 4 | 50 | 50 | 0 | 50 | 0 | **100%** | `docs/reports/douyin_canary/2026-08-08-live-results-attempt4.json` |

## 根因与修补

1. 部分公开入口返回 HTTP 200 的 Argus JS challenge 页面，没有 `_ROUTER_DATA`；没有绕过 challenge 或使用登录 cookies。
2. 主通道现在按顺序尝试 `iesdouyin.com`、`m.douyin.com` 和 `www.douyin.com` 的公开分享页，最多两个备用 host。
3. SSRF 对实际连接 IP 的检查保持不变；某个 host 因 DNS/CDN 轮换被拒绝时，仅继续下一个公开 host，不放宽私网、环回或云元数据规则。
4. 公开分享页的 `duration` 毫秒值转换为秒；旧 `RENDER_DATA` fixture 继续兼容。

## 判定

固定 50 样本最终成功率为 100%，超过 98% 目标。该报告只证明抖音导入 canary，不代表 G7 整体通过；完整跨主机流水线、真实性 OSS 冒烟和其余 G7 证据仍需单独验收。
