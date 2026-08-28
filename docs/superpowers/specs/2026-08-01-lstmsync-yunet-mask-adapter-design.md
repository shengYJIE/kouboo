# LstmSync YuNet 人脸对齐与内生遮罩设计

**状态：** 用户已于 2026-08-01 书面复核并批准方案 A，可进入实施计划；实施、服务器验证与合并仍分别受后续批准门禁约束。

## 1. 背景与根因

用户确认 `oneCodeSuperman/LstmSync` 与 `D:\kouboo\moxing` 中的文件是已获商业授权的完整开源交付。交付中有 LstmSync Python 推理码和 `256m.onnx` 等主模型，但没有 `checkpoints/repair.npy` 或 InsightFace detection/106 点权重。

当前源码仍有两个隐式运行依赖：

1. `LstmSync.__init__()` 无条件读取 `./checkpoints/repair.npy`；
2. `FaceDetector` 通过 InsightFace `FaceAnalysis` 获取人脸框与 106 点关键点，本地无权重时还可能触发网络下载。

因此以前预检中的 `auxiliary_models` 失败不是用户遗漏文件，而是源码的外部运行依赖没有随开源交付提供。

## 2. 目标与非目标

### 2.1 目标

- 保留已授权的 LstmSync ONNX 主模型、HuBERT 音频特征和音画合成流程。
- 用许可边界清晰的 OpenCV YuNet 替代 InsightFace 预训练权重。
- 在代码中确定性生成 LstmSync 输入遮罩，取消 `repair.npy`。
- 服务器断网后仍能初始化和执行唇形合成。
- 所有模型路径显式传入，不隐式下载，不使用用户原始文件名组装 shell 命令。

### 2.2 非目标

- 不更换或重训练 `256m.onnx`。
- 不在本次改造中加入多人脸跟踪、人脸识别、超分辨率或美颜。
- 不为了通过预检而伪造模型文件。
- 不在本次修改中部署生产服务或开放公网端口。

## 3. 固定依赖与许可

人脸检测固定为 OpenCV Zoo YuNet `face_detection_yunet_2023mar.onnx`：

- 上游仓库：`opencv/opencv_zoo`；
- 上游提交：`47534e27c9851bb1128ccc0102f1145e27f23f98`；
- 文件大小：`232589` 字节；
- SHA-256：`8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`；
- 目录许可证：MIT。

选用 `2023mar` 而不是 `2026may` ，因为当前 GPU 环境固定为 OpenCV `4.12.0.88`；上游说明 `2026may` 动态尺寸版的默认兼容目标是 OpenCV 5.x。

YuNet ONNX 不提交进 Git，与其他权重一样存放在 GPU 服务器数据盘。仓库只记录来源、版本、许可和校验值。上线与构建都以哈希为准，不使用可漂移的 `main` 最新文件。

## 4. 组件设计

### 4.1 YuNet 检测适配器

新增独立的 YuNet 适配器，对 LstmSync 只暴露一个简单合同：输入一帧 BGR/RGB 图像，输出人脸框与用于对齐的三点。

YuNet 原始结果包含人脸框、双眼、鼻尖、两个嘴角和置信度。适配器将：

1. 过滤置信度低于 `0.80` 的结果；
2. 有多张人脸时选择面积最大者，与现有数字人单主体假设一致；
3. 按 x 坐标而不是上游命名确定画面左眼/右眼，防止坐标语义颠倒；
4. 返回左眼中心、右眼中心和鼻尖给现有 `AlignRestore`；
5. 保留现有 `p_bias` 平滑逻辑，不同时引入新跟踪器。

适配器默认使用 OpenCV DNN CPU 推理。YuNet 仅约 227 KiB，而 LstmSync/HuBERT 仍使用 GPU；这样不增加第二套 CUDA provider 管理和显存竞争。P0 性能验收将真实计入逐帧检测时间。

### 4.2 依赖注入边界

不让 `moxing/lstmsync_func_onnx.py` 直接依赖 GPU worker 的配置。GPU worker 的 LstmSync adapter 负责：

- 校验 YuNet 模型路径与 SHA-256；
- 创建 YuNet 检测器；
- 生成固定遮罩；
- 把检测器和遮罩显式注入 LstmSync runner。

`LstmSync` 增加三个内部参数：由 adapter 从 `256m.onnx` 前导数字解析出的显式人脸分辨率、检测器与遮罩数组。显式分辨率同时修复原实现对 `256m` 直接调用 `int()` 的初始化错误。它不再导入 InsightFace，不再自己创建检测器，也不再从当前工作目录读取 `repair.npy`。未注入必要依赖时立即报出可诊断的 `ValueError`，不触发网络下载或 `exit()`。

### 4.3 确定性固定遮罩

遮罩工厂按 LstmSync 人脸输入分辨率生成 `float32` 三通道数组：

- 形状严格为 `(resolution, resolution, 3)`；
- 取值严格在 `[0, 1]`；
- 三个通道完全相同；
- 默认外部区域为 `1`，需要 LstmSync 重建的下半脸区域为 `0`；
- 初始归一化几何为 x 范围 `[0.08, 0.92]`、y 范围 `[0.52, 1.00]`，边缘使用分辨率的 `0.03` 作为高斯过渡宽度；
- 相同分辨率的结果必须字节级确定。

这一初始几何遵循常见 Wav2Lip/LstmSync “保留上半脸参考、重建下半脸” 的输入契约。参数不暴露给 App 用户。只有在 5090 上用授权真实视频完成盲测并有证据表明遮罩边缘或嘴部范围不合格时，才能在上述归一化参数处做单变量校准，并保留前后对比证据。

## 5. 数据流

1. GPU worker 接收已规范化的人物视频、16 kHz 单声道音频以及显式模型路径。
2. adapter 在 runner 初始化前校验 `256m.onnx`、HuBERT 目录与 YuNet 文件。
3. adapter 创建 YuNet 检测器和 256 分辨率固定遮罩，注入 LstmSync。
4. YuNet 对每帧选择最大合格人脸，生成左眼、右眼和鼻尖三点。
5. 现有 `AlignRestore` 完成对齐，现有 LstmSync ONNX 与 HuBERT 流程生成嘴部帧。
6. 现有逆仿射和软融合逻辑将人脸写回原帧，FFmpeg 合成最终音视频。

## 6. 错误处理

- YuNet 文件缺失、大小或 SHA-256 不符：初始化失败，不执行视频。
- 模型无法被 OpenCV DNN 解析：保留原始错误类型，补充受控模型路径，不回显环境凭据。
- 某帧没有合格人脸：失败任务并报告帧序号；P0 不默默复用前帧位置，避免错脸和漂移。
- 多人脸：仅处理最大面积合格脸，记录可观测告警。
- 遮罩形状、dtype 或取值不合同：在 runner 初始化前失败。
- 任何检测或对齐失败均不降级为隐式网络下载。

## 7. 预检与配置变更

现有 `AUX_MODELS_PATH` / `--aux-models` 契约替换为 `FACE_DETECTOR_MODEL` / `--face-detector-model`。新预检不再要求 `repair.npy` 或两个 InsightFace ONNX，而要求：

- YuNet 文件存在且恰好为 `232589` 字节；
- SHA-256 恰好为本文档固定值；
- OpenCV `FaceDetectorYN.create()` 能加载模型；
- 在不访问网络的情况下能创建遮罩和 runner。

数据盘目标路径固定为：

```text
/root/autodl-tmp/kouboo/models/face-detector/face_detection_yunet_2023mar.onnx
```

## 8. 测试与验收

### 8.1 自动测试

- 遮罩工厂：形状、dtype、范围、三通道一致性和字节级确定性。
- YuNet 适配器：置信度过滤、最大脸选择、双眼 x 排序、鼻尖映射和无脸错误。
- LstmSync 合同：必须显式注入检测器与遮罩，没有 InsightFace 导入，没有 `repair.npy` 文件读取。
- 预检：缺失/错哈希/无法加载的 YuNet 均失败，正确模型通过。
- 现有 GPU worker 全部测试不得回归。

### 8.2 5090 真实验证

1. 严格预检 exit 为 `0` 且 JSON `ok=true`。
2. 使用授权真人素材完成至少 1 分钟、25 fps 真实推理，不使用 mock 或空权重。
3. 逐帧检查输出时长、帧数、音频和视频可解码。
4. 人工检查不得出现连续错脸、明显抖动、口部黑边、遮罩断层或整体脸部错位。
5. 1 分钟门禁通过后，再运行现有 1/3/5/10 分钟 cold/hot 基准矩阵。

只有自动测试、严格预检、真实推理和人工画质检查同时通过，才能判定本改造通过；文件存在或模块可导入不等于推理可用。

## 9. 发布与回滚

- 实施在独立候选分支/工作树中完成，不自动合并。
- 新候选执行包记录 Git 提交、压缩包 SHA-256、YuNet SHA-256 与所有验证证据。
- 服务器上使用新源码目录和新模型路径进行非生产验证，不覆盖当前证据、HuBERT 或 LstmSync 权重。
- 回滚只切回上一个源码目录；不删除模型、输入、输出或预检证据。
- 候选提交的合并、生产部署和端口开放均需用户另行批准。
