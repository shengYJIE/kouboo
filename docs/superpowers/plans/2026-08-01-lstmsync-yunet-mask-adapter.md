# LstmSync YuNet Runtime Adapter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用固定版本的 OpenCV YuNet 和代码生成的下半脸遮罩取代 LstmSync 对 InsightFace 权重与 `repair.npy` 的隐式依赖，并交付可在 RTX 5090 上严格预检和真实验证的候选执行包。

**Architecture:** GPU worker 新增独立的 YuNet 适配器和确定性遮罩工厂；`lstmsync_adapter` 校验模型并将检测器、遮罩和显式分辨率注入获授权的 LstmSync runner。预检、benchmark、Compose 和运维文档统一改用单个固定 SHA-256 的 YuNet 文件，不允许任何隐式网络下载。

**Tech Stack:** Python 3.11, NumPy 2.2.6, OpenCV 4.12.0.88 `FaceDetectorYN`, PyTorch 2.12.1+cu130, ONNX Runtime GPU 1.27.0, pytest 8.4.2, Docker Compose 配置验证, FFmpeg/ffprobe。

## Global Constraints

- YuNet 固定为 `face_detection_yunet_2023mar.onnx`，上游提交 `47534e27c9851bb1128ccc0102f1145e27f23f98`，大小 `232589` 字节，SHA-256 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`，目录许可证 MIT。
- YuNet ONNX、LstmSync/HuBERT 权重、媒体、凭据和生成证据不提交进 Git。
- P0 LstmSync 权重使用已校验的 `256m.onnx`；分辨率按文件名前导数字 `256` 解析，不再在 LstmSync 内对 `256m` 直接调用 `int()`。
- 遮罩是 `(resolution, resolution, 3)` 的 `float32` 数组，取值 `[0,1]`，三通道相同；x `[0.08,0.92]`、y `[0.52,1.00]`，过渡宽度为分辨率的 `0.03`。
- YuNet 置信度阈值固定为 `0.80`；多脸选择框面积最大者；无脸必须失败并报告帧序号。
- 不新增 Python 推理框架，不加入人脸识别、多人跟踪、超分辨率或美颜。
- 不修改 LstmSync ONNX、HuBERT 特征提取、60 秒分段、音画合成和最终媒体验证算法。
- 所有外部路径必须显式传入；不得使用用户原始文件名组装 shell 字符串。
- 服务器验证使用数据盘路径 `/root/autodl-tmp/kouboo/models/face-detector/face_detection_yunet_2023mar.onnx`，不写入 30 GB 系统盘。
- 未获用户另行批准前，不合并候选提交、不生产部署、不开放端口、不删除旧模型或验证证据。

---

## File Structure

- Create `gpu_worker/worker/capabilities/lipsync/yunet.py`: YuNet 文件合同、检测结果选择和 OpenCV adapter。
- Create `gpu_worker/worker/capabilities/lipsync/mask.py`: 与文件系统无关的确定性遮罩工厂。
- Create `gpu_worker/tests/lipsync/test_yunet.py`: YuNet 哈希、多脸选择、三点映射和无脸合同测试。
- Create `gpu_worker/tests/lipsync/test_mask.py`: 遮罩形状、dtype、几何、通道一致性和确定性测试。
- Modify `moxing/lstmsync_func_onnx.py`: 移除 InsightFace/`repair.npy`，改为显式注入分辨率、检测器和遮罩。
- Modify `gpu_worker/worker/capabilities/lipsync/lstmsync_adapter.py`: 统一 runner 创建、`256m` 分辨率解析与 YuNet 资产校验。
- Modify `gpu_worker/worker/capabilities/lipsync/pipeline.py`: 将 YuNet 模型路径沿受控分段流程传递。
- Modify `gpu_worker/worker/probes/lstmsync_benchmark.py`: benchmark 配置、CLI、runner factory 与证据加入 YuNet。
- Modify `gpu_worker/worker/probes/gpu5090_preflight.py`: 用 YuNet 强校验替换 `auxiliary_models`。
- Modify existing tests under `gpu_worker/tests/lipsync/` and `gpu_worker/tests/probes/`: 同步公开签名与失败合同。
- Modify `infra/gpu/requirements.p0.txt`: 移除 `insightface==0.7.3`。
- Modify `infra/gpu/env.example` and `infra/gpu/docker-compose.p0.yml`: 用单个 YuNet 模型目录/文件替换 auxiliary checkpoints volume。
- Modify `infra/gpu/Dockerfile.p0`: 保留 OpenCV 并断言 `FaceDetectorYN` 可用。
- Modify `infra/gpu/THIRD_PARTY_NOTICES.md` and `model_licenses/README.md`: 记录 YuNet 固定版本、MIT 许可和 SHA-256。
- Modify `docs/operations/gpu-5090-p0.md`: 改写模型准备、严格预检、native Conda 验证、benchmark 与回滚命令。

### Task 1: YuNet model contract and face selection

**Files:**
- Create: `gpu_worker/worker/capabilities/lipsync/yunet.py`
- Create: `gpu_worker/tests/lipsync/test_yunet.py`

**Interfaces:**
- Consumes: `numpy.ndarray`, `cv2.FaceDetectorYN`, explicit `Path` to the fixed YuNet ONNX.
- Produces: `YUNET_FILENAME`, `YUNET_SIZE_BYTES`, `YUNET_SHA256`, `FaceAlignment`, `validate_yunet_model(path: Path) -> Path`, `load_yunet_detector(model_path: Path, *, detector_factory=...) -> Any`, `select_face(faces: np.ndarray | None, score_threshold: float = 0.80) -> FaceAlignment`, and `YuNetFaceDetector(model_path: Path)` callable returning `FaceAlignment`.

- [ ] **Step 1: Write failing tests for the fixed asset contract**

```python
def test_validate_yunet_model_rejects_missing_wrong_size_and_wrong_hash(tmp_path):
    with pytest.raises(FileNotFoundError, match="YuNet model"):
        validate_yunet_model(tmp_path / YUNET_FILENAME)
    wrong = tmp_path / YUNET_FILENAME
    wrong.write_bytes(b"not-the-fixed-model")
    with pytest.raises(ValueError, match="size"):
        validate_yunet_model(wrong)
    wrong.write_bytes(b"\x00" * YUNET_SIZE_BYTES)
    with pytest.raises(ValueError, match="SHA-256"):
        validate_yunet_model(wrong)

def test_fixed_contract_constants_are_exact():
    assert YUNET_FILENAME == "face_detection_yunet_2023mar.onnx"
    assert YUNET_SIZE_BYTES == 232_589
    assert YUNET_SHA256 == "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
```

- [ ] **Step 2: Run the focused tests and confirm the contract is absent**

Run: `python -m pytest gpu_worker/tests/lipsync/test_yunet.py -q`

Expected: FAIL during collection because `gpu_worker.worker.capabilities.lipsync.yunet` does not exist.

- [ ] **Step 3: Implement bounded hashing and exact asset validation**

```python
YUNET_FILENAME = "face_detection_yunet_2023mar.onnx"
YUNET_SIZE_BYTES = 232_589
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"

def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()

def validate_yunet_model(path: Path) -> Path:
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"YuNet model does not exist: {resolved}")
    if resolved.stat().st_size != YUNET_SIZE_BYTES:
        raise ValueError("YuNet model size does not match the fixed contract")
    if sha256_file(resolved) != YUNET_SHA256:
        raise ValueError("YuNet model SHA-256 does not match the fixed contract")
    return resolved
```

- [ ] **Step 4: Add failing tests for multi-face selection and landmark ordering**

```python
def yunet_row(x, y, w, h, right_eye, left_eye, nose, score):
    return [x, y, w, h, *right_eye, *left_eye, *nose, 0, 0, 0, 0, score]

def test_select_face_filters_score_chooses_largest_and_orders_eyes_by_x():
    faces = np.asarray([
        yunet_row(0, 0, 400, 400, (300, 100), (100, 100), (200, 220), 0.79),
        yunet_row(10, 20, 100, 120, (90, 60), (30, 60), (60, 90), 0.95),
        yunet_row(20, 30, 200, 220, (170, 80), (50, 80), (110, 130), 0.90),
    ], dtype=np.float32)
    selected = select_face(faces)
    assert selected.bbox_xywh == (20, 30, 200, 220)
    np.testing.assert_array_equal(
        selected.landmarks3,
        np.asarray([[50, 80], [170, 80], [110, 130]], dtype=np.float32),
    )

def test_select_face_rejects_empty_or_low_confidence_results():
    with pytest.raises(RuntimeError, match="face not detected"):
        select_face(None)
    with pytest.raises(RuntimeError, match="face not detected"):
        select_face(np.zeros((1, 15), dtype=np.float32))
```

- [ ] **Step 5: Implement the pure selector and OpenCV adapter**

```python
@dataclass(frozen=True)
class FaceAlignment:
    bbox_xywh: tuple[int, int, int, int]
    landmarks3: np.ndarray
    score: float

def select_face(faces: np.ndarray | None, score_threshold: float = 0.80) -> FaceAlignment:
    if faces is None or len(faces) == 0:
        raise RuntimeError("face not detected")
    eligible = [row for row in faces if float(row[14]) >= score_threshold]
    if not eligible:
        raise RuntimeError("face not detected")
    row = max(eligible, key=lambda item: float(item[2] * item[3]))
    eyes = sorted((row[4:6], row[6:8]), key=lambda point: float(point[0]))
    landmarks = np.asarray([eyes[0], eyes[1], row[8:10]], dtype=np.float32)
    return FaceAlignment(
        bbox_xywh=tuple(int(round(value)) for value in row[:4]),
        landmarks3=landmarks,
        score=float(row[14]),
    )

class YuNetFaceDetector:
    def __init__(self, model_path: Path, score_threshold: float = 0.80):
        self.score_threshold = score_threshold
        self.detector = load_yunet_detector(
            model_path,
            detector_factory=lambda model, config, size: cv2.FaceDetectorYN.create(
                model, config, size, score_threshold, 0.3, 5000
            ),
        )

    def __call__(self, frame: np.ndarray) -> FaceAlignment:
        height, width = frame.shape[:2]
        self.detector.setInputSize((width, height))
        _retval, faces = self.detector.detect(frame)
        return select_face(faces, self.score_threshold)
```

The loader used above is:

```python
def load_yunet_detector(model_path: Path, *, detector_factory=None) -> Any:
    model = validate_yunet_model(model_path)
    factory = detector_factory or (
        lambda path, config, size: cv2.FaceDetectorYN.create(
            path, config, size, 0.80, 0.3, 5000
        )
    )
    detector = factory(str(model), "", (320, 320))
    if detector is None:
        raise RuntimeError("OpenCV returned no YuNet detector")
    return detector
```

- [ ] **Step 6: Run YuNet unit tests and the existing lipsync suite**

Run: `python -m pytest gpu_worker/tests/lipsync/test_yunet.py gpu_worker/tests/lipsync -q`

Expected: all selected tests PASS; no existing lipsync failure.

- [ ] **Step 7: Commit the YuNet component**

```bash
git add gpu_worker/worker/capabilities/lipsync/yunet.py gpu_worker/tests/lipsync/test_yunet.py
git commit -m "feat: add fixed yunet face detector adapter"
```

### Task 2: Deterministic lower-face mask factory

**Files:**
- Create: `gpu_worker/worker/capabilities/lipsync/mask.py`
- Create: `gpu_worker/tests/lipsync/test_mask.py`

**Interfaces:**
- Consumes: positive integer face resolution.
- Produces: `create_lower_face_mask(resolution: int) -> numpy.ndarray` with exact shape, dtype, value range and deterministic geometry required by the design.

- [ ] **Step 1: Write failing mask contract tests**

```python
def test_mask_contract_is_three_channel_float32_and_bounded():
    mask = create_lower_face_mask(256)
    assert mask.shape == (256, 256, 3)
    assert mask.dtype == np.float32
    assert float(mask.min()) >= 0.0
    assert float(mask.max()) <= 1.0
    np.testing.assert_array_equal(mask[..., 0], mask[..., 1])
    np.testing.assert_array_equal(mask[..., 1], mask[..., 2])

def test_mask_geometry_preserves_upper_face_and_masks_lower_center():
    mask = create_lower_face_mask(256)
    assert mask[64, 128, 0] == 1.0
    assert mask[220, 128, 0] == 0.0
    assert mask[220, 5, 0] > 0.99

def test_mask_is_deterministic_and_rejects_invalid_resolution():
    np.testing.assert_array_equal(
        create_lower_face_mask(256), create_lower_face_mask(256)
    )
    with pytest.raises(ValueError, match="resolution"):
        create_lower_face_mask(0)
```

- [ ] **Step 2: Run tests and confirm the factory is absent**

Run: `python -m pytest gpu_worker/tests/lipsync/test_mask.py -q`

Expected: FAIL during collection because `mask.py` does not exist.

- [ ] **Step 3: Implement the fixed geometry and feathering**

```python
def create_lower_face_mask(resolution: int) -> np.ndarray:
    if not isinstance(resolution, int) or resolution <= 0:
        raise ValueError("resolution must be a positive integer")
    x0, x1 = round(resolution * 0.08), round(resolution * 0.92)
    y0, y1 = round(resolution * 0.52), resolution
    single = np.ones((resolution, resolution), dtype=np.float32)
    single[y0:y1, x0:x1] = 0.0
    radius = max(1, round(resolution * 0.03))
    kernel = radius * 2 + 1
    single = cv2.GaussianBlur(single, (kernel, kernel), sigmaX=0)
    return np.repeat(single[..., None], 3, axis=2).astype(np.float32, copy=False)
```

- [ ] **Step 4: Run mask tests twice to verify byte-level determinism in one pinned environment**

Run: `python -m pytest gpu_worker/tests/lipsync/test_mask.py -q && python -m pytest gpu_worker/tests/lipsync/test_mask.py -q`

Expected: both runs PASS.

- [ ] **Step 5: Commit the mask component**

```bash
git add gpu_worker/worker/capabilities/lipsync/mask.py gpu_worker/tests/lipsync/test_mask.py
git commit -m "feat: generate deterministic lstmsync face mask"
```

### Task 3: Make the licensed LstmSync runner accept explicit runtime dependencies

**Files:**
- Modify: `moxing/lstmsync_func_onnx.py`
- Modify: `gpu_worker/tests/lipsync/test_lstmsync_contract.py`

**Interfaces:**
- Consumes: `face_size: int`, callable `face_detector`, and NumPy `mask_image` from the GPU worker adapter.
- Produces: `LstmSync(..., face_size=256, face_detector=detector, mask_image=mask)` with no InsightFace import, no `repair.npy` read, no filename-to-int conversion and frame-indexed no-face failures.

- [ ] **Step 1: Add a source-level regression test for forbidden hidden dependencies**

```python
def test_licensed_source_has_no_hidden_insightface_or_repair_dependency():
    source = Path("moxing/lstmsync_func_onnx.py").read_text(encoding="utf-8")
    assert "from insightface" not in source
    assert "repair.npy" not in source
    assert "FaceAnalysis(" not in source
```

- [ ] **Step 2: Run the regression test and prove the current source fails it**

Run: `python -m pytest gpu_worker/tests/lipsync/test_lstmsync_contract.py::test_licensed_source_has_no_hidden_insightface_or_repair_dependency -q`

Expected: FAIL because the current source contains all three hidden dependencies.

- [ ] **Step 3: Add an injected-runner constructor contract test without loading heavy models**

```python
def test_lstmsync_constructor_uses_explicit_resolution_detector_and_mask(monkeypatch):
    module = importlib.import_module("moxing.lstmsync_func_onnx")
    mask = np.ones((256, 256, 3), dtype=np.float32)
    detector = lambda _frame: SimpleNamespace(
        landmarks3=np.asarray([[50, 60], [150, 60], [100, 110]], dtype=np.float32)
    )
    monkeypatch.setattr(module, "ImageProcessor", lambda **kwargs: kwargs)
    runner = module.LstmSync(
        human_path="/models/256m.onnx",
        hubert_path="/models/hubert",
        face_size=256,
        face_detector=detector,
        mask_image=mask,
    )
    assert runner.face_size == 256
    assert runner.detect_face["face_detector"] is detector
    assert runner.detect_face["mask_image"] is mask

def test_load_fixed_mask_preserves_already_normalized_values():
    module = importlib.import_module("moxing.lstmsync_func_onnx")
    mask = np.ones((256, 256, 3), dtype=np.float32)
    mask[128:, 32:224] = 0.0
    tensor = module.load_fixed_mask(256, mask)
    assert tensor.shape == (3, 256, 256)
    assert tensor.dtype == torch.float32
    assert float(tensor[:, 64, 64].min()) == 1.0
    assert float(tensor[:, 200, 128].max()) == 0.0

@pytest.mark.parametrize(
    "mask",
    [
        np.ones((128, 128, 3), dtype=np.float32),
        np.ones((256, 256, 3), dtype=np.float64),
        np.full((256, 256, 3), 2.0, dtype=np.float32),
    ],
)
def test_load_fixed_mask_rejects_invalid_contract(mask):
    module = importlib.import_module("moxing.lstmsync_func_onnx")
    with pytest.raises(ValueError, match="mask_image"):
        module.load_fixed_mask(256, mask)
```

- [ ] **Step 4: Surgically replace only the hidden dependency boundary**

Modify `moxing/lstmsync_func_onnx.py` so that:

```python
class ImageProcessor:
    def __init__(self, resolution=512, device="cpu", mask_image=None,
                 dtype=torch.float16, face_detector=None):
        # existing resize/normalization/restorer initialization stays unchanged
        if face_detector is None:
            raise ValueError("face_detector is required")
        self.face_detector = face_detector
        self.mask_image = load_fixed_mask(resolution, mask_image)

    def affine_transform(self, image: torch.Tensor) -> np.ndarray:
        alignment = self.face_detector(image)
        face, affine_matrix = self.restorer.align_warp_face(
            image.copy(), landmarks3=alignment.landmarks3, smooth=True
        )
        # existing resize and tensor conversion stays unchanged
```

and:

```python
class LstmSync:
    def __init__(self, human_path=None, hubert_path=None, batch_size=4,
                 sync_offset=0, scale_h=1.0, scale_w=1.0, *,
                 face_size=None, face_detector=None, mask_image=None):
        if human_path is None or hubert_path is None:
            raise ValueError("human_path and hubert_path are required")
        if not isinstance(face_size, int) or face_size <= 0:
            raise ValueError("face_size must be a positive integer")
        if face_detector is None or mask_image is None:
            raise ValueError("face_detector and mask_image are required")
        self.face_size = face_size
        self.use_cuda = torch.cuda.is_available()
        self.device = "cuda" if self.use_cuda else "cpu"
        self.detect_face = ImageProcessor(
            resolution=face_size,
            device=self.device,
            mask_image=mask_image,
            dtype=torch.float16,
            face_detector=face_detector,
        )
```

Replace `load_fixed_mask` with a strict array-contract conversion. The injected mask is already normalized; do not call `cv2.cvtColor`, resize it, or divide it by `255`:

```python
def load_fixed_mask(resolution: int, mask_image: np.ndarray) -> torch.Tensor:
    mask = np.asarray(mask_image)
    if mask.shape != (resolution, resolution, 3):
        raise ValueError("mask_image has an invalid shape")
    if mask.dtype != np.float32:
        raise ValueError("mask_image must use float32")
    if not np.isfinite(mask).all() or float(mask.min()) < 0.0 or float(mask.max()) > 1.0:
        raise ValueError("mask_image values must be finite and within [0, 1]")
    return rearrange(torch.from_numpy(mask.copy()), "h w c -> c h w")
```

Set `self.use_cuda` and `self.device` before constructing `ImageProcessor`; retain the remaining existing assignments exactly once after the validation block.

Remove only the now-unused `FaceAnalysis` import, `FaceDetector` implementation, its exclusive 106-point constants, `get_filename_without_ext()` and `np.load('./checkpoints/repair.npy')`. Keep the ONNX, HuBERT, alignment, restoration and media code unchanged.

- [ ] **Step 5: Make no-face errors identify the failing frame**

Replace the broad side-effecting catch in `LstmSync.__face_detect` with:

```python
for frame_index, frame_bgr in enumerate(images):
    frame = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    try:
        face, box, affine_matrix = self.detect_face.affine_transform(frame)
    except Exception as exc:
        raise RuntimeError(f"face detection failed at frame {frame_index}: {exc}") from exc
```

Do not write `temp/noface.jpg`.

- [ ] **Step 6: Run contract and source compilation tests**

Run: `python -m pytest gpu_worker/tests/lipsync/test_lstmsync_contract.py -q && python -m compileall -q moxing gpu_worker`

Expected: all contract tests PASS and compileall exits `0`.

- [ ] **Step 7: Commit the dependency-injection boundary**

```bash
git add moxing/lstmsync_func_onnx.py gpu_worker/tests/lipsync/test_lstmsync_contract.py
git commit -m "refactor: inject lstmsync face runtime dependencies"
```

### Task 4: Wire YuNet through adapter, segmented pipeline and benchmark

**Files:**
- Modify: `gpu_worker/worker/capabilities/lipsync/lstmsync_adapter.py`
- Modify: `gpu_worker/worker/capabilities/lipsync/pipeline.py`
- Modify: `gpu_worker/worker/probes/lstmsync_benchmark.py`
- Modify: `gpu_worker/tests/lipsync/test_lstmsync_contract.py`
- Modify: `gpu_worker/tests/lipsync/test_pipeline.py`
- Modify: `gpu_worker/tests/probes/test_lstmsync_benchmark.py`

**Interfaces:**
- Consumes: the exact `YuNetFaceDetector`, `validate_yunet_model`, and `create_lower_face_mask` interfaces from Tasks 1–2.
- Produces: `parse_face_resolution(path: Path) -> int`, `create_lstmsync_runner(human_model_path, hubert_model_path, face_detector_model_path, *, runner_factory=None) -> Any`, `run_lstmsync(..., face_detector_model_path, ...)`, `BenchmarkConfig.face_detector_model_path`, a three-path benchmark runner factory, and CLI `--face-detector-model`.

- [ ] **Step 1: Write failing tests for `256m.onnx` resolution parsing**

```python
@pytest.mark.parametrize(
    ("name", "expected"),
    [("256m.onnx", 256), ("256o.onnx", 256), ("384m.onnx", 384)],
)
def test_parse_face_resolution_uses_leading_digits(name, expected):
    assert parse_face_resolution(Path(name)) == expected

def test_parse_face_resolution_rejects_name_without_leading_digits():
    with pytest.raises(ValueError, match="leading resolution"):
        parse_face_resolution(Path("model.onnx"))
```

- [ ] **Step 2: Run the parser tests and confirm the function is absent**

Run: `python -m pytest gpu_worker/tests/lipsync/test_lstmsync_contract.py -q`

Expected: FAIL because `parse_face_resolution` is not defined/exported.

- [ ] **Step 3: Implement the shared runner factory**

```python
def parse_face_resolution(path: Path) -> int:
    match = re.match(r"^(\d+)", Path(path).stem)
    if match is None:
        raise ValueError("LstmSync model filename must start with the leading resolution")
    return int(match.group(1))

def create_lstmsync_runner(human_model_path, hubert_model_path,
                           face_detector_model_path, *, runner_factory=None):
    human = Path(human_model_path).resolve()
    hubert = Path(hubert_model_path).resolve()
    if not human.is_file():
        raise FileNotFoundError(f"human model path does not exist: {human}")
    if not hubert.is_dir():
        raise FileNotFoundError(f"HuBERT model directory does not exist: {hubert}")
    resolution = parse_face_resolution(human)
    detector = YuNetFaceDetector(face_detector_model_path)
    mask = create_lower_face_mask(resolution)
    factory = runner_factory or importlib.import_module(
        "moxing.lstmsync_func_onnx"
    ).LstmSync
    return factory(
        human_path=str(human),
        hubert_path=str(hubert),
        face_size=resolution,
        face_detector=detector,
        mask_image=mask,
    )
```

Update `run_lstmsync` to accept `face_detector_model_path: Path` immediately after `hubert_model_path` and call `create_lstmsync_runner`.

- [ ] **Step 4: Update pipeline tests first, then propagate the explicit path**

In `test_segmented_pipeline_runs_controlled_clips_sequentially`, create `face_detector_model_path = tmp_path / YUNET_FILENAME`, monkeypatch `pipeline.run_lstmsync` with a recording fake that writes the requested output, and assert every recorded call receives that exact path. Then add `face_detector_model_path: Path` to `execute_segmented_lipsync` and pass it to `run_lstmsync` for each segment. The test must not create fake YuNet bytes or invoke `validate_yunet_model`.

Run: `python -m pytest gpu_worker/tests/lipsync/test_pipeline.py -q`

Expected after implementation: PASS.

- [ ] **Step 5: Extend benchmark configuration and CLI**

```python
@dataclass(frozen=True)
class BenchmarkConfig:
    video_path: Path
    audio_path: Path
    weights_path: Path
    hubert_path: Path
    face_detector_model_path: Path
    output_dir: Path
    durations_minutes: tuple[int, ...] = DEFAULT_DURATIONS_MINUTES
    startup_modes: tuple[str, ...] = DEFAULT_STARTUP_MODES
```

Add required CLI argument:

```python
parser.add_argument("--face-detector-model", type=Path, required=True)
```

Change `_create_runner` to call `create_lstmsync_runner(weights_path, hubert_path, face_detector_model_path)`, validate the detector path in `_validate_config`, propagate it to `execute_segmented_lipsync`, and include a `face_detector` entry in benchmark input evidence.

Change the annotated injection contract in `run_benchmark` from `Callable[[Path, Path], Any]` to `Callable[[Path, Path, Path], Any]`, and call it with `config.weights_path`, `config.hubert_path`, and `config.face_detector_model_path`. Update each injected test lambda to accept exactly those three positional arguments.

- [ ] **Step 6: Update benchmark tests with explicit non-hardware collaborator injection**

Every `BenchmarkConfig` fixture must create `yunet = tmp_path / YUNET_FILENAME` and set `face_detector_model_path=yunet`. Tests that call `_validate_config` write any nonempty test bytes only to exercise path validation; tests that construct a real runner monkeypatch `create_lstmsync_runner`. CLI tests add `--face-detector-model <path>`.

Run: `python -m pytest gpu_worker/tests/probes/test_lstmsync_benchmark.py -q`

Expected: all benchmark unit tests PASS without GPU/model inference.

- [ ] **Step 7: Run the entire GPU worker suite**

Run: `python -m pytest gpu_worker/tests -q`

Expected: all tests PASS; test count is greater than the previous 38.

- [ ] **Step 8: Commit runtime wiring**

```bash
git add gpu_worker/worker/capabilities/lipsync/lstmsync_adapter.py \
  gpu_worker/worker/capabilities/lipsync/pipeline.py \
  gpu_worker/worker/probes/lstmsync_benchmark.py \
  gpu_worker/tests/lipsync/test_lstmsync_contract.py \
  gpu_worker/tests/lipsync/test_pipeline.py \
  gpu_worker/tests/probes/test_lstmsync_benchmark.py
git commit -m "feat: wire yunet through lstmsync execution"
```

### Task 5: Replace auxiliary preflight and infrastructure configuration

**Files:**
- Modify: `gpu_worker/worker/probes/gpu5090_preflight.py`
- Modify: `gpu_worker/tests/probes/test_gpu5090_preflight.py`
- Modify: `infra/gpu/env.example`
- Modify: `infra/gpu/docker-compose.p0.yml`
- Modify: `infra/gpu/Dockerfile.p0`
- Modify: `infra/gpu/requirements.p0.txt`
- Modify: `infra/gpu/THIRD_PARTY_NOTICES.md`
- Modify: `model_licenses/README.md`

**Interfaces:**
- Consumes: `validate_yunet_model(path)` from Task 1 and current runtime/HuBERT/output checks.
- Produces: `evaluate_preflight(..., face_detector_model_path: Path, output_dir: Path, yunet_loader=load_yunet_detector, runner_loader=create_lstmsync_runner)`, CLI `--face-detector-model`, env `FACE_DETECTOR_MODEL`, host env `P0_FACE_DETECTOR_DIR`, JSON checks `face_detector_model` and `lstmsync_runner`, and a container read-only `/models/face-detector` mount.

- [ ] **Step 1: Rewrite preflight tests before production code**

Replace auxiliary fixtures with a `yunet` path and monkeypatch validation:

```python
def test_preflight_accepts_fixed_yunet_contract(tmp_path):
    yunet = tmp_path / YUNET_FILENAME
    yunet.write_bytes(b"fixture")
    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(tmp_path),
        hubert_path=complete_hubert(tmp_path),
        face_detector_model_path=yunet,
        output_dir=complete_output(tmp_path),
        yunet_loader=lambda path: object(),
        runner_loader=lambda *_paths: object(),
    )
    assert report["checks"]["face_detector_model"]["ok"] is True
    assert report["checks"]["lstmsync_runner"]["ok"] is True
    assert "auxiliary_models" not in report["checks"]
```

Add these exact failure-path tests:

```python
def test_preflight_rejects_missing_yunet(tmp_path):
    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(tmp_path),
        hubert_path=complete_hubert(tmp_path),
        face_detector_model_path=tmp_path / YUNET_FILENAME,
        output_dir=complete_output(tmp_path),
    )
    assert report["checks"]["face_detector_model"]["ok"] is False
    assert "does not exist" in report["checks"]["face_detector_model"]["reason"]

def test_preflight_rejects_wrong_yunet_hash_or_size(tmp_path):
    yunet = tmp_path / YUNET_FILENAME
    yunet.write_bytes(b"wrong")
    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(tmp_path),
        hubert_path=complete_hubert(tmp_path),
        face_detector_model_path=yunet,
        output_dir=complete_output(tmp_path),
    )
    assert report["checks"]["face_detector_model"]["ok"] is False
    assert "fixed contract" in report["checks"]["face_detector_model"]["reason"]

def test_preflight_serializes_runner_initialization_failure(tmp_path):
    paths = complete_cli_paths(tmp_path)
    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(tmp_path),
        hubert_path=paths.hubert,
        face_detector_model_path=paths.yunet,
        output_dir=paths.output,
        yunet_loader=lambda _path: object(),
        runner_loader=lambda *_paths: (_ for _ in ()).throw(
            RuntimeError("runner rejected dependencies")
        ),
    )
    assert report["checks"]["lstmsync_runner"]["ok"] is False
    assert "runner rejected dependencies" in report["checks"]["lstmsync_runner"]["reason"]

def test_cli_uses_face_detector_environment_path(tmp_path, monkeypatch, capsys):
    paths = complete_cli_paths(tmp_path)
    monkeypatch.setenv("LSTMSYNC_WEIGHTS", str(paths.weights))
    monkeypatch.setenv("HUBERT_MODEL_PATH", str(paths.hubert))
    monkeypatch.setenv("FACE_DETECTOR_MODEL", str(paths.yunet))
    monkeypatch.setenv("GPU_OUTPUT_DIR", str(paths.output))
    monkeypatch.setattr(gpu5090_preflight, "collect_probe", lambda **_kwargs: complete_runtime(tmp_path))
    monkeypatch.setattr(gpu5090_preflight, "load_yunet_detector", lambda _path: object())
    monkeypatch.setattr(gpu5090_preflight, "create_lstmsync_runner", lambda *_paths: object())
    assert gpu5090_preflight.main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["checks"]["face_detector_model"]["ok"] is True

def test_cli_serializes_yunet_loader_error(tmp_path, monkeypatch, capsys):
    paths = complete_cli_paths(tmp_path)
    monkeypatch.setattr(gpu5090_preflight, "collect_probe", lambda **_kwargs: complete_runtime(tmp_path))
    monkeypatch.setattr(
        gpu5090_preflight,
        "load_yunet_detector",
        lambda _path: (_ for _ in ()).throw(RuntimeError("decoder rejected model")),
    )
    monkeypatch.setattr(gpu5090_preflight, "create_lstmsync_runner", lambda *_paths: object())
    code = gpu5090_preflight.main([
        "--json", "--weights", str(paths.weights),
        "--hubert-model", str(paths.hubert),
        "--face-detector-model", str(paths.yunet),
        "--output-dir", str(paths.output),
    ])
    report = json.loads(capsys.readouterr().out)
    assert code == 1
    assert report["checks"]["face_detector_model"]["ok"] is False
    assert "decoder rejected model" in report["checks"]["face_detector_model"]["reason"]
```

Implement `complete_hubert`, `complete_output`, and a small frozen `complete_cli_paths` fixture helper once at the top of the test module so every test uses the same explicit layout.

- [ ] **Step 2: Run preflight tests and verify they fail against the old contract**

Run: `python -m pytest gpu_worker/tests/probes/test_gpu5090_preflight.py -q`

Expected: FAIL because `face_detector_model_path` and `face_detector_model` do not exist.

- [ ] **Step 3: Implement the new strict preflight contract**

Remove `auxiliary_models_path`, recursive ONNX counting, `--aux-models` and `AUX_MODELS_PATH`. Add:

```python
import cv2

from ..capabilities.lipsync.yunet import (
    YUNET_SHA256,
    load_yunet_detector,
)
from ..capabilities.lipsync.lstmsync_adapter import create_lstmsync_runner
```

```python
def _yunet_check(path: Path, *, yunet_loader=load_yunet_detector) -> dict[str, Any]:
    try:
        model = Path(path).resolve()
        yunet_loader(model)
        return _check(True, path=str(model), size_bytes=model.stat().st_size,
                      sha256=YUNET_SHA256)
    except (FileNotFoundError, OSError, RuntimeError, ValueError, cv2.error) as exc:
        return _check(False, f"YuNet validation failed: {exc}", path=str(Path(path).resolve()))

def _runner_check(weights_path: Path, hubert_path: Path, face_detector_model_path: Path,
                  *, runner_loader=create_lstmsync_runner) -> dict[str, Any]:
    try:
        runner_loader(weights_path, hubert_path, face_detector_model_path)
        return _check(True)
    except Exception as exc:
        return _check(False, f"LstmSync runner initialization failed: {exc}")
```

Derive the weights path from `runtime["weights"]["path"]` and add `lstmsync_runner = _runner_check(weights, hubert, face_detector, runner_loader=runner_loader)` to the report. This proves offline construction of the detector, generated mask and licensed runner, not merely file presence.

`evaluate_preflight` must pass its injected `yunet_loader` and `runner_loader` to the two checks. In `main()`, pass the module-level collaborators explicitly as `yunet_loader=load_yunet_detector` and `runner_loader=create_lstmsync_runner`; this keeps the production CLI strict and makes the CLI tests above able to replace collaborators without binding stale default arguments.

The report key must be exactly `face_detector_model`; CLI/env names must be exactly `--face-detector-model` / `FACE_DETECTOR_MODEL`.

- [ ] **Step 4: Update the read-only model mount and environment template**

`infra/gpu/env.example`:

```dotenv
P0_FACE_DETECTOR_DIR=/srv/kouboo-p0/models/face-detector
```

`infra/gpu/docker-compose.p0.yml`:

```yaml
environment:
  FACE_DETECTOR_MODEL: /models/face-detector/face_detection_yunet_2023mar.onnx
volumes:
  - type: bind
    source: ${P0_FACE_DETECTOR_DIR:-./.local/face-detector}
    target: /models/face-detector
    read_only: true
```

Remove `P0_AUX_MODELS_DIR`, `AUX_MODELS_PATH` and `/workspace/checkpoints`.

- [ ] **Step 5: Remove InsightFace and assert OpenCV YuNet capability**

Delete exactly `insightface==0.7.3` from `infra/gpu/requirements.p0.txt`. Add this Docker build assertion after dependency installation:

```dockerfile
&& python -c "import cv2; assert hasattr(cv2, 'FaceDetectorYN')" \
```

Do not alter the pinned PyTorch, CUDA, ONNX Runtime or other direct dependency versions.

- [ ] **Step 6: Record third-party provenance**

Add YuNet filename, upstream repository/commit, MIT license path, size and SHA-256 to both notice files. State that the ONNX is an external deployment asset and is not committed to Git. Remove any statement that InsightFace public pretrained weights are part of the P0 runtime.

- [ ] **Step 7: Verify tests and static infrastructure configuration**

Run:

```bash
python -m pytest gpu_worker/tests/probes/test_gpu5090_preflight.py -q
python -m pytest gpu_worker/tests -q
docker compose -f infra/gpu/docker-compose.p0.yml config --quiet
rg -n "AUX_MODELS_PATH|P0_AUX_MODELS_DIR|aux-models|repair.npy|from insightface|insightface==" \
  gpu_worker infra moxing
```

Expected: all tests PASS; Compose exits `0`; final `rg` prints nothing.

- [ ] **Step 8: Commit preflight and infrastructure migration**

```bash
git add gpu_worker/worker/probes/gpu5090_preflight.py \
  gpu_worker/tests/probes/test_gpu5090_preflight.py \
  infra/gpu/env.example infra/gpu/docker-compose.p0.yml \
  infra/gpu/Dockerfile.p0 infra/gpu/requirements.p0.txt \
  infra/gpu/THIRD_PARTY_NOTICES.md model_licenses/README.md
git commit -m "feat: replace auxiliary preflight with fixed yunet"
```

### Task 6: Update operations guide and prepare the reviewable candidate

**Files:**
- Modify: `docs/operations/gpu-5090-p0.md`
- Verify only: all implementation files from Tasks 1–5
- Create outside Git: `D:\AI-Agent-Workspaces\kouboo\artifacts\kouboo-p0-5090-<commit>.tgz`

**Interfaces:**
- Consumes: final CLI/env signatures and exact asset contract from Tasks 1–5.
- Produces: operator commands for both the generic Compose package and the actual AutoDL native Conda layout, plus a clean candidate commit and archive hash ready for user approval.

- [ ] **Step 1: Rewrite model preparation and native AutoDL commands**

The guide must use these exact native paths:

```text
/root/autodl-tmp/kouboo/models/lstmsync/256m.onnx
/root/autodl-tmp/kouboo/models/hubert/chinese-hubert-large
/root/autodl-tmp/kouboo/models/face-detector/face_detection_yunet_2023mar.onnx
/root/autodl-tmp/kouboo/output
```

Include this exact YuNet verification command:

```bash
test "$(stat -c %s /root/autodl-tmp/kouboo/models/face-detector/face_detection_yunet_2023mar.onnx)" = "232589"
echo "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4  /root/autodl-tmp/kouboo/models/face-detector/face_detection_yunet_2023mar.onnx" | sha256sum -c -
```

Include native preflight with `--face-detector-model`, `set -o pipefail`, `${PIPESTATUS[0]}`, and evidence under `/root/autodl-tmp/kouboo/output/evidence`.

- [ ] **Step 2: Update benchmark commands and rollback boundary**

Both native and Compose benchmark examples must include:

```text
--face-detector-model /root/autodl-tmp/kouboo/models/face-detector/face_detection_yunet_2023mar.onnx
```

or the container equivalent `/models/face-detector/face_detection_yunet_2023mar.onnx`. The guide must run the 1-minute `cold` gate first, require manual visual inspection, and only then run the 1/3/5/10 cold/hot matrix. Rollback switches source release directories and never deletes current models or evidence.

- [ ] **Step 3: Commit the operations guide**

```bash
git add docs/operations/gpu-5090-p0.md
git commit -m "docs: document native yunet gpu validation"
```

- [ ] **Step 4: Run the complete local verification gate from a clean candidate**

Run:

```bash
python -m pytest gpu_worker/tests -q
python -m compileall -q gpu_worker moxing
docker compose -f infra/gpu/docker-compose.p0.yml config --quiet
git diff --check
git status --short
rg -n "AUX_MODELS_PATH|P0_AUX_MODELS_DIR|aux-models|repair.npy|from insightface|insightface==" \
  gpu_worker infra moxing docs/operations/gpu-5090-p0.md
```

Expected: tests PASS with zero failures; compileall and Compose exit `0`; diff check is clean; worktree is clean; forbidden-reference scan prints nothing.

- [ ] **Step 5: Build a tracked-file-only candidate archive outside Git**

```powershell
$commit = git rev-parse --short HEAD
$artifact = "D:\AI-Agent-Workspaces\kouboo\artifacts\kouboo-p0-5090-$commit.tgz"
git archive --format=tar.gz --output=$artifact HEAD
Get-FileHash -Algorithm SHA256 -LiteralPath $artifact
```

Expected: one archive path and one SHA-256 are reported; the archive contains no `.onnx`, media, credentials or generated evidence.

- [ ] **Step 6: Stop at the approval gate**

Report in Chinese:

- every candidate commit produced by Tasks 1–6;
- full test count and exit status;
- compileall/Compose/staged safety evidence;
- candidate archive path and SHA-256;
- known gap that Docker image build remains unverified if the local Docker daemon is unavailable;
- exact server actions proposed next.

Do not merge, upload, overwrite the current server source, download the YuNet asset on the server, run a real 5090 workload, or delete any old file until the user explicitly approves those actions.
