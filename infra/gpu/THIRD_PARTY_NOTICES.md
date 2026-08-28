# P0 GPU runtime package notes

This bundle installs published packages; it does not redistribute model weights. Direct Python requirements are version-pinned in `requirements.p0.txt`; transitive and OS packages are resolved at build time. Verify the upstream license text and notices when building the image, and archive them with the operator evidence.

| Component | Source | Published license |
|---|---|---|
| PyTorch / torchvision | https://github.com/pytorch/pytorch | BSD-3-Clause |
| ONNX Runtime GPU | https://github.com/microsoft/onnxruntime | MIT |
| FFmpeg | https://ffmpeg.org/ | LGPL/GPL depending on build configuration |
| Transformers / Accelerate | https://github.com/huggingface/transformers and https://github.com/huggingface/accelerate | Apache-2.0 |
| OpenCV | https://github.com/opencv/opencv-python | Apache-2.0 |
| InsightFace Python package | https://github.com/deepinsight/insightface | MIT (code); supplied models require separate authorization |
| NumPy / Pillow / SoundFile / einops / Kornia / tqdm / cryptography | Their linked package metadata on https://pypi.org/ | See each published distribution |

These notes are inventory only. They do not assert commercial suitability or replace review of the LstmSync authorization and every separately supplied model.
