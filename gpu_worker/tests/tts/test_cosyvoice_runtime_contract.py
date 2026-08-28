"""
CosyVoice3 运行时契约测试。

验证：
- cosyvoice.lock.json 声明正确的源仓库、源提交、Matcha-TTS 子模块、模型 ID 和运行时基线
- pyproject.toml 声明哈希固定的 torchaudio 直接 URL
- Dockerfile.worker 安装 git、克隆精确仓库、检出精确提交、初始化子模块、验证 Matcha 提交
"""

import json
import re
import tomllib
from pathlib import Path

import pytest

# Expected values
EXPECTED_REPO = "https://github.com/FunAudioLLM/CosyVoice.git"
EXPECTED_COMMIT = "074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc"
EXPECTED_MATCHA_PATH = "third_party/Matcha-TTS"
EXPECTED_MATCHA_COMMIT = "dd9105b34bf2be2230f4aa1e4769fb586a3c824e"
EXPECTED_MODEL_ID = "FunAudioLLM/Fun-CosyVoice3-0.5B-2512"
EXPECTED_PYTHON = "3.11.15"
EXPECTED_TORCH = "2.12.1+cu130"
EXPECTED_TRANSFORMERS = "4.51.3"
EXPECTED_TOKENIZERS = "0.21.4"
EXPECTED_ONNXRUNTIME = "1.27.0"
EXPECTED_NUMPY = "2.2.6"
EXPECTED_TORCHAUDIO_VERSION = "2.11.0+cu130"
EXPECTED_TORCHAUDIO_URL = "https://download.pytorch.org/whl/cu130/torchaudio-2.11.0%2Bcu130-cp311-cp311-manylinux_2_28_x86_64.whl"
EXPECTED_TORCHAUDIO_SHA256 = "f6e1e3ab31abfa81f5c8801a0eab769d5308514dc644bb39dcf0a9057f364f16"
EXPECTED_MODEL_REVISION = "9f9c56f2514700ef79d64fd0afb693e0d672373b"
EXPECTED_MODEL_FILE_HASHES = {
    "cosyvoice3.yaml": "f5a6b2c6f05139d0f18861a1fe506f751e787026b77c05f7e8fef9f8a4405965",
    "speech_tokenizer_v3.onnx": "23236a74175dbdda47afc66dbadd5bcb41303c467a57c261cb8539ad9db9208d",
    "campplus.onnx": "a6ac6a63997761ae2997373e2ee1c47040854b4b759ea41ec48e4e42df0f4d73",
    "llm.pt": "69f43bd545131c30e98947fb360ea8b4dc9916d8e83dded7757c7ea4f5a24970",
    "flow.pt": "a6fab32a7825e5b0bc855ddd948f8db9370b0a786fbc249caa4595e95b608e4b",
    "hift.pt": "b279d7641eb97ae55b3b540cfba4f953c26492a2df758328a89a4d007ab87a65",
    "CosyVoice-BlankEN/model.safetensors": "130282af0dfa9fe5840737cc49a0d339d06075f83c5a315c3372c9a0740d0b96",
}

LOCK_FILE = Path("gpu_worker/cosyvoice.lock.json")
PYPROJECT_FILE = Path("gpu_worker/pyproject.toml")
DOCKERFILE = Path("infra/gpu/Dockerfile.worker")




@pytest.fixture(scope="module")
def pyproject_data():
    """加载 pyproject.toml 一次，供所有测试使用。"""
    with open(PYPROJECT_FILE, "rb") as f:
        return tomllib.load(f)


@pytest.fixture(scope="module")
def dockerfile_content():
    """加载 Dockerfile.worker 一次，供所有测试使用。"""
    with open(DOCKERFILE, "r", encoding="utf-8") as f:
        return f.read()


def test_lock_manifest():
    """测试 cosyvoice.lock.json 完整清单：源仓库、提交、子模块、模型和运行时基线。"""
    assert LOCK_FILE.exists(), f"Lock file not found: {LOCK_FILE}"

    with open(LOCK_FILE, "r", encoding="utf-8") as f:
        lock_data = json.load(f)

    source = lock_data.get("source", {})
    assert source.get("repository") == EXPECTED_REPO
    assert source.get("commit") == EXPECTED_COMMIT

    matcha = lock_data.get("submodules", {}).get("matcha_tts", {})
    assert matcha.get("path") == EXPECTED_MATCHA_PATH
    assert matcha.get("commit") == EXPECTED_MATCHA_COMMIT

    model = lock_data.get("model", {})
    assert model.get("id") == EXPECTED_MODEL_ID
    assert model.get("revision") == EXPECTED_MODEL_REVISION

    model_files = model.get("files", {})
    assert isinstance(model_files, dict), "model.files must be a dict"
    for path, expected_sha256 in EXPECTED_MODEL_FILE_HASHES.items():
        assert path in model_files, f"Missing file: {path}"
        assert model_files[path] == expected_sha256, f"Wrong SHA256 for {path}"

    required_files = model.get("required_files", [])
    for path in EXPECTED_MODEL_FILE_HASHES:
        assert path in required_files, f"Missing required file: {path}"

    runtime = lock_data.get("runtime", {})
    assert runtime.get("python") == EXPECTED_PYTHON
    assert runtime.get("torch") == EXPECTED_TORCH
    assert runtime.get("transformers") == EXPECTED_TRANSFORMERS
    assert runtime.get("onnxruntime_gpu") == EXPECTED_ONNXRUNTIME
    assert runtime.get("numpy") == EXPECTED_NUMPY

    torchaudio = runtime.get("torchaudio", {})
    assert torchaudio.get("version") == EXPECTED_TORCHAUDIO_VERSION
    assert torchaudio.get("wheel_url") == EXPECTED_TORCHAUDIO_URL
    assert torchaudio.get("sha256") == EXPECTED_TORCHAUDIO_SHA256


def test_pyproject_pins(pyproject_data):
    """测试 pyproject.toml 固定 torch、transformers、whisper 和 torchaudio 哈希。"""
    dependencies = pyproject_data.get("project", {}).get("dependencies", [])

    assert "torch==2.12.1" in dependencies
    assert "transformers==4.51.3" in dependencies
    assert "tokenizers==0.21.4" in dependencies
    assert "openai-whisper==20250625" in dependencies

    torchaudio_dep = next((dep for dep in dependencies if "torchaudio" in dep.lower()), None)
    assert torchaudio_dep
    assert f"torchaudio @ {EXPECTED_TORCHAUDIO_URL}" in torchaudio_dep
    assert f"sha256={EXPECTED_TORCHAUDIO_SHA256}" in torchaudio_dep


def test_dockerfile_source_and_submodule_contract(dockerfile_content):
    """测试 Dockerfile 安装 git、克隆官方仓库、检出精确提交、初始化子模块、验证 Matcha 提交。"""
    assert re.search(r'apt-get\s+install[\s\S]*?\bgit\b', dockerfile_content)
    assert EXPECTED_REPO in dockerfile_content
    assert EXPECTED_COMMIT in dockerfile_content
    assert not re.search(r'git\s+checkout\s+(main|master)\b', dockerfile_content)
    assert re.search(r'git\s+submodule\s+.*--recursive', dockerfile_content)
    assert EXPECTED_MATCHA_COMMIT in dockerfile_content
    assert EXPECTED_MATCHA_PATH in dockerfile_content


def test_dockerfile_pythonpath(dockerfile_content):
    """测试 Dockerfile 将 /opt/CosyVoice 和 Matcha-TTS 加入 PYTHONPATH。"""
    assert re.search(r'PYTHONPATH.*[:/]opt/CosyVoice', dockerfile_content)
    assert re.search(r'PYTHONPATH.*[:/]opt/CosyVoice/third_party/Matcha-TTS', dockerfile_content)


def test_matcha_inference_imports(pyproject_data):
    """测试 Matcha-TTS 推理时导入依赖已声明。

    Matcha-TTS dd9105b34bf2be2230f4aa1e4769fb586a3c824e 的 matcha.utils.__init__
    eagerly 导入 hydra、lightning、rich、gdown、wget 和 matplotlib。
    这些模块在 CosyVoiceAdapter(...) 构造时被触发，必须固定以保证可复现性。

    cosyvoice3.yaml 在 AutoModel(...) 构造时还加载：
    - cosyvoice.flow.DiT.dit.DiT 需要 x-transformers
    - cosyvoice.dataset.processor 需要 pyarrow 和 pyworld
    """
    dependencies = pyproject_data.get("project", {}).get("dependencies", [])

    required_pins = [
        "hydra-core==1.3.2",
        "lightning==2.2.4",
        "rich==13.7.1",
        "gdown==5.1.0",
        "wget==3.2",
        "matplotlib==3.11.1",
        "x-transformers==2.11.24",
        "pyarrow==18.1.0",
        "pyworld==0.3.4",
        "torchcodec==0.15.0",
    ]

    for pin in required_pins:
        assert pin in dependencies, f"Missing Matcha-TTS inference dependency: {pin}"
