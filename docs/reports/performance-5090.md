# RTX 5090 LstmSync 性能基线（G1）

## 2026-08-09 正式候选适用性复核

正式运行代码为 `ee8274ca616b737c0f4690248282821172534745`。相对 2026-08-08 的 `9d3db113` 矩阵候选，运行时代码只修改阿里云 S3/OSS 寻址、签名区域和上传复用，没有改动 LstmSync、HuBERT、分段、FFmpeg 或媒体校验算法。因此不重复执行约 2.5 小时的同一 1/3/5/10 分钟矩阵；下方 8/8 数据继续适用于当前候选。

当前候选另通过正式 HTTPS 短链路 3/3，以及任务 `4` 崩溃重领后的完整成片：1,115,452 bytes，输出 SHA-256 `3f91399fcf5e557e33329468a1b409569bf4f4354f4e6eb6a105c31ffb38c8e8`。这验证了本次 OSS 改动，不把它虚报为新的长时性能测量。

## 2026-08-08 统一候选硬闸门复测

- 代码候选：`9d3db113f7f83e24a397d8b816d27f481c2cfb5e`
- RTX release：`/root/autodl-tmp/kouboo/releases/9d3db113f7f83e24a397d8b816d27f481c2cfb5e`
- 结果目录：`/root/autodl-tmp/kouboo/runtime/performance-9d3db113f7f83e24a397d8b816d27f481c2cfb5e/matrix/`
- 8/8 case 通过；每个 case 均满足 `frames_ok=True`、`duration_ok=True`、`black_frames_ok=True`、退出码 0。

| 时长 | cold 墙钟秒 | hot 墙钟秒 |
|---:|---:|---:|
| 1 分钟 | 234.435 | 209.469 |
| 3 分钟 | 635.951 | 623.392 |
| 5 分钟 | 1049.569 | 1034.663 |
| 10 分钟 | 2077.825 | 2020.924 |

最长 10 分钟样本实际输出 14960 帧、598.643 秒；峰值显存约 3990 MiB、RSS 约 9821 MiB、临时盘约 1063 MiB，无 OOM。所有输出均由独立 `ffprobe` 复核为 H.264/AAC，并完成独立 SHA-256 校验。

该复测关闭统一候选性能硬闸门；以下旧候选条目保留作历史对照。

**状态：** PASSED
**执行日期：** 2026-08-05（Asia/Shanghai）
**候选提交：** `f5d78b410fe4af33c3b735992b8465c2ea98da21`
**远端发布：** `/opt/kouboo-remediation/releases/f5d78b410fe4af33c3b735992b8465c2ea98da21`
**原始证据：** `/opt/kouboo-remediation/evidence/g1/f5d78b410fe4af33c3b735992b8465c2ea98da21`

## 运行时与模型合同

- GPU：NVIDIA GeForce RTX 5090，32607 MiB；驱动 `580.95.05`。
- Python：`3.11.15`；PyTorch：`2.12.1+cu130`；CUDA：`13.0`。
- ONNX Runtime：`1.27.0`，providers 包含 `CUDAExecutionProvider`。
- FFmpeg/ffprobe：`4.4.2-0ubuntu0.22.04.1`。
- 主权重 `256.m.onnx`：`024885b6818c6c52a58597cc74a475f2267537be061d8fb4855b8c43bda4a77e`。
- `repair.npy`：`9ea50edde851bf3b12aa22d67b6f0db4f2930f3d9b7b3febcbd383e14117bfca`。
- `2d106det.onnx`：`f001b856447c413801ef5c42091ed0cd516fcd21f2d6b79635b1e733a7109dbf`。
- `det_10g.onnx`：`5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91`。
- HuBERT `pytorch_model.bin`：`9cf43abec3f0410ad6854afa4d376c69ccb364b48ddddfd25c4c5aa16398eab0`。
- 严格预检：SSH 退出 `0`，JSON `ok=true`；报告 SHA-256 为 `f085a40e0b45ca5e3759ffaa1eb676f83d0529d673335103c1607bd00365a443`。

输入固定为：

- 人物视频 `avatar.mp4`：`87f47661b486f5f6491ddc141509c20aac765496d8a464c03cdda4c7dfea4f5c`。
- 口播音频 `speech.mp3`：`fcc3b786fd0e9f6fbac3f8400ac8789e777ac06d0e0af425dff02dc417e10f4c`。

## 1/3/5/10 分钟 cold/hot 实测

矩阵进程退出码为 `0`。cold 包含该时长 runner 初始化；hot 在同一进程复用 runner，但作者实现仍在每个 60 秒分段内重新初始化 ONNX/HuBERT，不能解释为常驻模型热推理。

| Case | 状态 | 墙钟秒 | RTF | GPU 峰值 MiB | RSS 峰值 MiB | 临时盘峰值 MiB | 分段 | 实际/期望帧 | 实际/期望时长 ms | 输出 SHA-256 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 01m-cold | passed | 316.387792 | 5.2731 | 3988 | 8276.53 | 94.33 | 1 | 1496/1500 | 59885/60000 | `117d2f8e589d4004d527f54b403e3bce665054ca006e7fc08c4c4d019490a018` |
| 01m-hot | passed | 304.268253 | 5.0711 | 3988 | 9530.70 | 94.33 | 1 | 1496/1500 | 59885/60000 | `117d2f8e589d4004d527f54b403e3bce665054ca006e7fc08c4c4d019490a018` |
| 03m-cold | passed | 810.959227 | 4.5053 | 4272 | 9543.73 | 282.78 | 3 | 4488/4500 | 179609/180000 | `e5a76a82d65a37a93fe51463caa196ec47f130f962982f23af591277e6e05516` |
| 03m-hot | passed | 748.955894 | 4.1609 | 4288 | 9545.82 | 282.78 | 3 | 4488/4500 | 179609/180000 | `e5a76a82d65a37a93fe51463caa196ec47f130f962982f23af591277e6e05516` |
| 05m-cold | passed | 1252.752197 | 4.1758 | 4274 | 9548.22 | 470.82 | 5 | 7480/7500 | 299333/300000 | `a040acd10fc6e340db3632d9cba255e1d33b23bbffef2fefb2018a1f8b6076f0` |
| 05m-hot | passed | 1243.616622 | 4.1454 | 4274 | 9548.86 | 470.82 | 5 | 7480/7500 | 299333/300000 | `a040acd10fc6e340db3632d9cba255e1d33b23bbffef2fefb2018a1f8b6076f0` |
| 10m-cold | passed | 2458.370369 | 4.0973 | 4298 | 9550.23 | 941.48 | 10 | 14960/15000 | 598643/600000 | `4eecca7cdca2d1fa16dd6afe1589c31c4d9a6699e5ca19dcc1402d231a989d23` |
| 10m-hot | passed | 2441.785073 | 4.0696 | 4278 | 9551.47 | 941.48 | 10 | 14960/15000 | 598643/600000 | `4eecca7cdca2d1fa16dd6afe1589c31c4d9a6699e5ca19dcc1402d231a989d23` |

每份报告的顶层 `checks` 均且仅包含 `performed`、`frames_ok`、`duration_ok`、`black_frames_ok`，四项均为 `true`。三项资源字段均为有限非负数，GPU 峰值均小于 32607 MiB。

## 媒体与哈希复核

- 8/8 MP4 均经 fresh `ffprobe` 成功解析，均包含 H.264 视频流和 AAC 音频流。
- 8/8 实际文件 SHA-256 与对应报告记录一致。
- 1/3/5/10 分钟 cold/hot 的帧数分别为 1496、4488、7480、14960；均位于作者尾帧合同（每段最多缺 4 帧、200 ms）内。
- 最长 10 分钟 cold/hot 均完成，未发生 OOM；临时盘峰值 941.48 MiB。
- cold/hot 同输入输出哈希逐时长一致，结果可复现。

此前“1 分钟约 60 秒”的描述没有可复用的新版本证据。本次严格探针实测为 cold `316.387792` 秒、hot `304.268253` 秒，因此旧描述被本报告取代。

## 失败与修补记录

初始候选 `8b30f8ca137d70ba5073f1e5a72ccd2f30a2f011` 的 3 分钟 cold 在拼接校验处失败：作者每个分段允许尾帧缺失，`-c copy` 拼接仍保持 `r_frame_rate=25/1`，但容器平均帧率不是精确 25。提交 `f5d78b4` 增加真实回归测试，并让帧率合同优先验证编码节奏 `r_frame_rate`、缺失时回退 `avg_frame_rate`；帧数、时长、音视频流和尾帧容差均未放宽。该修补经独立 reviewer 返回 `REVIEW APPROVED` 后才重跑本矩阵。

G1 只证明 LstmSync 分段基线；Whisper、Qwen、CosyVoice 和完整成片流水线性能仍须在 G3/G6 单独验收。

---

## 2026-08-07 常驻模型候选复测

- 候选提交：`a0edccc6190f8bd4c982f1c4fd59fe0da28a8ff8`
- 精简源码包 SHA-256：`267efe85af953597c4f3c73090327f78ebc94f00f57c642bb5519879a022e191`
- RTX release：`/root/autodl-tmp/kouboo/releases/a0edccc6190f8bd4c982f1c4fd59fe0da28a8ff8`
- `256.m.onnx` SHA-256：`024885b6818c6c52a58597cc74a475f2267537be061d8fb4855b8c43bda4a77e`
- HuBERT `pytorch_model.bin` SHA-256：`9cf43abec3f0410ad6854afa4d376c69ccb364b48ddddfd25c4c5aa16398eab0`
- 常驻加载合同：RTX 上 `gpu_worker/tests/lipsync/test_lstmsync_contract.py` 为 `12 passed`；同一 Runner 的 ONNX、feature extractor 和 HuBERT factory 各加载一次，失败初始化可重试。

| Case | 状态 | 墙钟秒 | 模型加载秒 | GPU 峰值 MiB | RSS 峰值 MiB | 帧 | 视频/音频秒 | 黑帧 | 输出 SHA-256 |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| 5.5s cold smoke | passed | 45.112789 | 24.165912 | 3144 | 3459.76 | 138 | 5.520/5.526 | 0 | `b78ff9f47d55f859b901511c10e2e293c330e782786ec84c809de97d24acc75a` |
| 30s cold smoke | passed | 121.309432 | 18.223588 | 3582 | 5336.81 | 746 | 29.840/29.861 | 0 | `88322650f83f98dad458f8d101cd421c8e22e0d8a7bcdc9c31ae21556b954ea4` |
| 01m cold resident | passed | 249.184848 | included | 4014 | 7884.12 | 1496 | 59.885 container | 0 | `1d1ea00d8b98f196bdc13ad42a48c08d598631d607ede4c2b9508eff9695ca39` |
| 01m hot same runner | passed | 229.238755 | reused | 4014 | 7937.75 | 1496 | 59.885 container | 0 | `1d1ea00d8b98f196bdc13ad42a48c08d598631d607ede4c2b9508eff9695ca39` |

本次 1 分钟 cold/hot 相对上表旧基线分别缩短约 21.2% 和 24.7%；hot 比本次 cold 少 19.95 秒。以上是同机同素材实测，不外推到完整生成流水线。3/5/10 分钟矩阵按后端优先计划留到候选冻结后的最终单次长门，未在本轮重复执行。

---

## 2026-08-07 冻结候选最终矩阵

- 候选提交：`31f2a083e9a2127346f9def10dca4a72ab1c0d2f`
- 归档 SHA-256：`1c8dd95db9665297dfb2274bb0c36ea25af2c4f3f4006d94788fecbde94bc998`
- RTX release：`/root/autodl-tmp/kouboo/releases/31f2a083e9a2127346f9def10dca4a72ab1c0d2f`
- 原始证据：`/root/autodl-tmp/kouboo/runtime/performance-31f2a083e9a2127346f9def10dca4a72ab1c0d2f`
- 结果：8/8 passed；两次 benchmark 顶层均为 `ok=true`

| Case | 墙钟秒 | RTF | GPU MiB | RSS MiB | 临时盘 MiB | 帧 | 输出秒 | SHA-256 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 01m cold | 251.626968 | 4.194 | 3992 | 7904.45 | 94.33 | 1496 | 59.885 | `117d2f8e589d4004d527f54b403e3bce665054ca006e7fc08c4c4d019490a018` |
| 01m hot | 226.365035 | 3.773 | 3992 | 7982.15 | 94.33 | 1496 | 59.885 | `117d2f8e589d4004d527f54b403e3bce665054ca006e7fc08c4c4d019490a018` |
| 03m cold | 698.659855 | 3.881 | 3996 | 9276.76 | 282.78 | 4488 | 179.609 | `e5a76a82d65a37a93fe51463caa196ec47f130f962982f23af591277e6e05516` |
| 03m hot | 656.525938 | 3.647 | 3996 | 9280.26 | 282.78 | 4488 | 179.609 | `e5a76a82d65a37a93fe51463caa196ec47f130f962982f23af591277e6e05516` |
| 05m cold | 1119.345679 | 3.731 | 3986 | 10485.25 | 470.82 | 7480 | 299.333 | `a040acd10fc6e340db3632d9cba255e1d33b23bbffef2fefb2018a1f8b6076f0` |
| 05m hot | 1129.031073 | 3.763 | 3986 | 10485.25 | 470.82 | 7480 | 299.333 | `a040acd10fc6e340db3632d9cba255e1d33b23bbffef2fefb2018a1f8b6076f0` |
| 10m cold | 2212.508531 | 3.688 | 3994 | 10485.25 | 941.48 | 14960 | 598.643 | `4eecca7cdca2d1fa16dd6afe1589c31c4d9a6699e5ca19dcc1402d231a989d23` |
| 10m hot | 2252.424566 | 3.754 | 3994 | 10485.25 | 941.48 | 14960 | 598.643 | `4eecca7cdca2d1fa16dd6afe1589c31c4d9a6699e5ca19dcc1402d231a989d23` |

全部 case 的 `performed`、`frames_ok`、`duration_ok` 和 `black_frames_ok` 均为 true，输出均包含 H.264 视频和 AAC 音频，无 OOM。相同长度的 cold/hot 输出哈希一致；确定性未改变。

相对旧矩阵，1/3/5/10 分钟 cold 分别缩短约 20.5%、13.8%、10.6%、10.0%，hot 分别缩短约 25.6%、12.3%、9.2%、7.8%。但本次 5 分钟和 10 分钟 hot 分别比同轮 cold 慢约 9.7 秒和 39.9 秒，因此只声明相对旧实现的实测改善，不声明所有长度都存在热启动加速。
