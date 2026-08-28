import io
import json
import os
import platform
import subprocess
import uuid
from datetime import datetime
from typing import Union
import cv2
import torchvision
from PIL import Image, ImageDraw, ImageFont
from accelerate.utils import is_torch_version
from cryptography.fernet import Fernet
import torch
from insightface.app import FaceAnalysis
from torch import nn
import torch.nn.functional as F
from torchvision import transforms
import numpy as np
from einops import rearrange
import kornia
from tqdm import tqdm
import soundfile as sf
import onnxruntime as ort

from transformers import (
    Wav2Vec2FeatureExtractor,
    Wav2Vec2ForPreTraining,
    Wav2Vec2Model,
    HubertModel
)

__all__ = ["LstmSync"]
__dir__ = []

def get_video_fps(video_path):
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return int(fps)

###########################切脸处理
def save_debug_image(img_tensor, path, is_mask=True):
    """将 tensor 转为 numpy 并保存为图像"""
    if isinstance(img_tensor, torch.Tensor):
        img = img_tensor.squeeze().cpu().numpy()
    else:
        img = img_tensor.copy()

    if is_mask:
        # 二值或概率 mask 可视化
        img = (img * 255).astype(np.uint8)
        # 添加颜色映射更清晰
        img_color = cv2.applyColorMap(img, cv2.COLORMAP_JET)
        cv2.imwrite(path, img_color)
    else:
        # 图像数据
        img = (img.transpose(1, 2, 0) * 255).astype(np.uint8)
        cv2.imwrite(path, cv2.cvtColor(img, cv2.COLOR_RGB2BGR))


class AlignRestore(object):
    def __init__(self, align_points=3, resolution=256, device="cpu", dtype=torch.float16):
        if align_points == 3:
            self.upscale_factor = 1
            ratio = resolution / 256 * 2.8
            self.crop_ratio = (ratio, ratio)
            self.face_template = np.array([[19 - 2, 30 - 10], [56 + 2, 30 - 10], [37.5, 45 - 5]])
            self.face_template = self.face_template * ratio
            self.face_size = (int(75 * self.crop_ratio[0]), int(100 * self.crop_ratio[1]))
            self.p_bias = None
            self.device = device
            self.dtype = dtype
            self.fill_value = torch.tensor([127, 127, 127], device=device, dtype=dtype)
            self.mask = torch.ones((1, 1, self.face_size[1], self.face_size[0]), device=device, dtype=dtype)

    def align_warp_face(self, img, landmarks3, smooth=True):
        affine_matrix, self.p_bias = self.transformation_from_points(
            landmarks3, self.face_template, smooth, self.p_bias
        )

        img = rearrange(torch.from_numpy(img).to(device=self.device, dtype=self.dtype), "h w c -> c h w").unsqueeze(0)
        affine_matrix = torch.from_numpy(affine_matrix).to(device=self.device, dtype=self.dtype).unsqueeze(0)

        cropped_face = kornia.geometry.transform.warp_affine(
            img,
            affine_matrix,
            (self.face_size[1], self.face_size[0]),
            mode="bilinear",
            padding_mode="fill",
            fill_value=self.fill_value,
        )
        cropped_face = rearrange(cropped_face.squeeze(0), "c h w -> h w c").cpu().numpy().astype(np.uint8)
        return cropped_face, affine_matrix

    def restore_img(self, input_img, face, affine_matrix, scale_h=1, scale_w=1):
        h, w, _ = input_img.shape

        if isinstance(affine_matrix, np.ndarray):
            affine_matrix = torch.from_numpy(affine_matrix).to(device=self.device, dtype=self.dtype).unsqueeze(0)

        inv_affine_matrix = kornia.geometry.transform.invert_affine_transform(affine_matrix)
        face = face.to(dtype=self.dtype).unsqueeze(0)

        inv_face = kornia.geometry.transform.warp_affine(
            face, inv_affine_matrix, (h, w), mode="bilinear", padding_mode="fill", fill_value=self.fill_value
        ).squeeze(0)
        inv_face = (inv_face / 2 + 0.5).clamp(0, 1) * 255
        # inv_face = inv_face.clamp(0, 1) * 255

        input_img = rearrange(torch.from_numpy(input_img).to(device=self.device, dtype=self.dtype), "h w c -> c h w")
        inv_mask = kornia.geometry.transform.warp_affine(
            self.mask, inv_affine_matrix, (h, w), padding_mode="zeros"
        )  # (1, 1, h_up, w_up)

        inv_mask_erosion = kornia.morphology.erosion(
            inv_mask,
            torch.ones(
                (int(2 * self.upscale_factor), int(2 * self.upscale_factor)), device=self.device, dtype=self.dtype
            ),
        )

        inv_mask_erosion_t = inv_mask_erosion.squeeze(0).expand_as(inv_face)
        pasted_face = inv_mask_erosion_t * inv_face
        total_face_area = torch.sum(inv_mask_erosion.float())
        w_edge = int(total_face_area ** 0.5) // 20
        erosion_radius = w_edge * 2

        # Run on CPU to avoid consuming a large amount of GPU memory.
        inv_mask_erosion = inv_mask_erosion.squeeze().cpu().numpy().astype(np.float32)
        inv_mask_center = cv2.erode(inv_mask_erosion,
                                    np.ones((int(erosion_radius * scale_h), int(erosion_radius * scale_w)), np.uint8))
        inv_mask_center = torch.from_numpy(inv_mask_center).to(device=self.device, dtype=self.dtype)[None, None, ...]

        blur_size = w_edge * 2 + 1
        sigma = 0.3 * ((blur_size - 1) * 0.5 - 1) + 0.8
        inv_soft_mask = kornia.filters.gaussian_blur2d(
            inv_mask_center, (blur_size, blur_size), (sigma, sigma)
        ).squeeze(0)
        inv_soft_mask_3d = inv_soft_mask.expand_as(inv_face)
        img_back = inv_soft_mask_3d * pasted_face + (1 - inv_soft_mask_3d) * input_img

        img_back = rearrange(img_back, "c h w -> h w c").contiguous().to(dtype=torch.uint8)
        img_back = img_back.cpu().numpy()
        return img_back

    def transformation_from_points(self, points1: torch.Tensor, points0: torch.Tensor, smooth=True, p_bias=None):
        if isinstance(points0, np.ndarray):
            points2 = torch.tensor(points0, device=self.device, dtype=torch.float32)
        else:
            points2 = points0.clone()

        if isinstance(points1, np.ndarray):
            points1_tensor = torch.tensor(points1, device=self.device, dtype=torch.float32)
        else:
            points1_tensor = points1.clone()

        c1 = torch.mean(points1_tensor, dim=0)
        c2 = torch.mean(points2, dim=0)

        points1_centered = points1_tensor - c1
        points2_centered = points2 - c2

        s1 = torch.std(points1_centered)
        s2 = torch.std(points2_centered)

        points1_normalized = points1_centered / s1
        points2_normalized = points2_centered / s2

        covariance = torch.matmul(points1_normalized.T, points2_normalized)
        U, S, V = torch.svd(covariance)

        R = torch.matmul(V, U.T)

        det = torch.det(R)
        if det < 0:
            V[:, -1] = -V[:, -1]
            R = torch.matmul(V, U.T)

        sR = (s2 / s1) * R
        T = c2.reshape(2, 1) - (s2 / s1) * torch.matmul(R, c1.reshape(2, 1))

        M = torch.cat((sR, T), dim=1)

        if smooth:
            bias = points2_normalized[2] - points1_normalized[2]
            if p_bias is None:
                p_bias = bias
            else:
                bias = p_bias * 0.2 + bias * 0.8
            p_bias = bias
            M[:, 2] = M[:, 2] + bias

        return M.cpu().numpy(), p_bias


INSIGHTFACE_DETECT_SIZE = 512


class FaceDetector:
    def __init__(self, device="cuda"):
        self.app = FaceAnalysis(
            allowed_modules=["detection", "landmark_2d_106"],
            root="checkpoints/auxiliary",
            providers=["CUDAExecutionProvider"],
        )
        self.app.prepare(ctx_id=cuda_to_int(device), det_size=(INSIGHTFACE_DETECT_SIZE, INSIGHTFACE_DETECT_SIZE))

    def __call__(self, frame, threshold=0.5):
        f_h, f_w, _ = frame.shape

        faces = self.app.get(frame)

        get_face_store = None
        max_size = 0

        if len(faces) == 0:
            return None, None
        else:
            for face in faces:
                bbox = face.bbox.astype(np.int_).tolist()
                w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
                if w < 50 or h < 80:
                    continue
                if w / h > 1.5 or w / h < 0.2:
                    continue
                if face.det_score < threshold:
                    continue
                size_now = w * h

                if size_now > max_size:
                    max_size = size_now
                    get_face_store = face

        if get_face_store is None:
            return None, None
        else:
            face = get_face_store
            lmk = np.round(face.landmark_2d_106).astype(np.int_)

            halk_face_coord = np.mean([lmk[74], lmk[73]], axis=0)  # lmk[73]

            sub_lmk = lmk[LMK_ADAPT_ORIGIN_ORDER]
            halk_face_dist = np.max(sub_lmk[:, 1]) - halk_face_coord[1]
            upper_bond = halk_face_coord[1] - halk_face_dist  # *0.94

            x1, y1, x2, y2 = (np.min(sub_lmk[:, 0]), int(upper_bond), np.max(sub_lmk[:, 0]), np.max(sub_lmk[:, 1]))

            if y2 - y1 <= 0 or x2 - x1 <= 0 or x1 < 0:
                x1, y1, x2, y2 = face.bbox.astype(np.int_).tolist()

            y2 += int((x2 - x1) * 0.1)
            x1 -= int((x2 - x1) * 0.05)
            x2 += int((x2 - x1) * 0.05)

            x1 = max(0, x1)
            y1 = max(0, y1)
            x2 = min(f_w, x2)
            y2 = min(f_h, y2)

            return (x1, y1, x2, y2), lmk


def cuda_to_int(cuda_str: str) -> int:
    """
    Convert the string with format "cuda:X" to integer X.
    """
    if cuda_str == "cuda":
        return 0
    device = torch.device(cuda_str)
    if device.type != "cuda":
        raise ValueError(f"Device type must be 'cuda', got: {device.type}")
    return device.index


LMK_ADAPT_ORIGIN_ORDER = [
    1,
    10,
    12,
    14,
    16,
    3,
    5,
    7,
    0,
    23,
    21,
    19,
    32,
    30,
    28,
    26,
    17,
    43,
    48,
    49,
    51,
    50,
    102,
    103,
    104,
    105,
    101,
    73,
    74,
    86,
]


#################################
def load_fixed_mask(resolution: int, mask_image) -> torch.Tensor:
    # mask_image = cv2.imread(mask_image_path)
    mask_image = cv2.cvtColor(mask_image, cv2.COLOR_BGR2RGB)
    mask_image = cv2.resize(mask_image, (resolution, resolution), interpolation=cv2.INTER_LANCZOS4) / 255.0
    mask_image = rearrange(torch.from_numpy(mask_image), "h w c -> c h w")
    return mask_image


class ImageProcessor:
    def __init__(self, resolution: int = 512, device: str = "cpu", mask_image=None, dtype=torch.float16):
        self.resolution = resolution
        self.resize = transforms.Resize(
            (resolution, resolution), interpolation=transforms.InterpolationMode.BICUBIC, antialias=True
        )
        self.normalize = transforms.Normalize([0.5], [0.5], inplace=True)

        self.restorer = AlignRestore(resolution=resolution, device=device, dtype=dtype)

        if mask_image is None:
            self.mask_image = load_fixed_mask(resolution)
        else:
            self.mask_image = mask_image

        if device == "cpu":
            self.face_detector = None
        else:
            self.face_detector = FaceDetector(device=device)

    def affine_transform(self, image: torch.Tensor) -> np.ndarray:
        if self.face_detector is None:
            raise NotImplementedError("Using the CPU for face detection is not supported")
        bbox, landmark_2d_106 = self.face_detector(image)
        if bbox is None:
            raise RuntimeError("Face not detected")

        pt_left_eye = np.mean(landmark_2d_106[[43, 48, 49, 51, 50]], axis=0)  # left eyebrow center
        pt_right_eye = np.mean(landmark_2d_106[101:106], axis=0)  # right eyebrow center
        pt_nose = np.mean(landmark_2d_106[[74, 77, 83, 86]], axis=0)  # nose center

        landmarks3 = np.round([pt_left_eye, pt_right_eye, pt_nose])

        face, affine_matrix = self.restorer.align_warp_face(image.copy(), landmarks3=landmarks3, smooth=True)
        box = [0, 0, face.shape[1], face.shape[0]]  # x1, y1, x2, y2
        face = cv2.resize(face, (self.resolution, self.resolution), interpolation=cv2.INTER_LANCZOS4)
        face = rearrange(torch.from_numpy(face), "h w c -> c h w")
        return face, box, affine_matrix

    def preprocess_fixed_mask_image(self, image: torch.Tensor, affine_transform=False):
        if affine_transform:
            image, _, _ = self.affine_transform(image)
        else:
            image = self.resize(image)
        pixel_values = self.normalize(image / 255.0)
        # pixel_values = image / 255.0
        masked_pixel_values = pixel_values * self.mask_image
        return pixel_values, masked_pixel_values, self.mask_image[0:1]

    def prepare_masks_and_masked_images(self, images: Union[torch.Tensor, np.ndarray], affine_transform=False):
        if isinstance(images, np.ndarray):
            images = torch.from_numpy(images)
        if images.shape[3] == 3:
            images = rearrange(images, "f h w c -> f c h w")

        results = [self.preprocess_fixed_mask_image(image, affine_transform=affine_transform) for image in images]

        pixel_values_list, masked_pixel_values_list, masks_list = list(zip(*results))
        return torch.stack(pixel_values_list), torch.stack(masked_pixel_values_list), torch.stack(masks_list)

    def process_images(self, images: Union[torch.Tensor, np.ndarray]):
        if isinstance(images, np.ndarray):
            images = torch.from_numpy(images)
        if images.shape[3] == 3:
            images = rearrange(images, "f h w c -> f c h w")
        images = self.resize(images)
        pixel_values = self.normalize(images / 255.0)
        # pixel_values = images / 255.0
        return pixel_values

def get_filename_without_ext(filepath):
    # 获取文件名（包含扩展名）
    filename_with_ext = os.path.basename(filepath)
    # 分离文件名和扩展名
    filename_without_ext = filename_with_ext.split('.')[0]
    return filename_without_ext

##########################图像处理
class LstmSync():
    def __init__(
            self,
            human_path: str = None,
            hubert_path: str = None,
            batch_size: int = 4,
            sync_offset: int = 0,
            scale_h: float = 1.,
            scale_w: float = 1.,
    ):

        if human_path is None or hubert_path is None:
            print("模型路径不能为空！")
            exit()
        self.human_path = human_path
        self.hubert_path = hubert_path
        try:
            self.face_size = int(get_filename_without_ext(self.human_path))
        except Exception as e:
            print("请勿恶意修改权重文件名！")
            exit()
        self.use_cuda = torch.cuda.is_available()
        self.wav2lip_batch_size = batch_size
        self.syncnet_T = 16  # 时间步
        self.hparams_img_size = self.face_size
        self.audio_type = "hubert"
        self.sync_offset = sync_offset
        self.mask_image_path = np.load('./checkpoints/repair.npy')
        self.scale_h = scale_h
        self.scale_w = scale_w
        self.weight_dtype = torch.float32
        self.device = 'cuda' if self.use_cuda else 'cpu'
        self.mask_image = load_fixed_mask(self.hparams_img_size, self.mask_image_path)
        self.detect_face = ImageProcessor(resolution=self.hparams_img_size, device=self.device,
                                          mask_image=self.mask_image, dtype=torch.float16)
        self._ort_session = None
        self._input_names = None
        self._feature_extractor = None
        self._hubert_model = None
        self._load_inference_models()


    def _load_inference_models(self):
        if all(
            value is not None
            for value in (
                self._ort_session,
                self._input_names,
                self._feature_extractor,
                self._hubert_model,
            )
        ):
            return

        ort_session = ort.InferenceSession(
            self.human_path, providers=['CUDAExecutionProvider']
        )
        input_names = [input.name for input in ort_session.get_inputs()]
        feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(self.hubert_path)
        hubert_model = HubertModel.from_pretrained(self.hubert_path)
        hubert_model = hubert_model.to(self.device)
        hubert_model = hubert_model.half()
        hubert_model = hubert_model.eval()

        self._ort_session = ort_session
        self._input_names = input_names
        self._feature_extractor = feature_extractor
        self._hubert_model = hubert_model


    def __face_detect(self, images):
        faces = []
        boxs = []
        affine_matrixs = []
        for i in tqdm(range(0, len(images))):
            frame = cv2.cvtColor(images[i], cv2.COLOR_BGR2RGB)
            try:
                face, box, affine_matrix = self.detect_face.affine_transform(frame)
                face = rearrange(face.cpu().numpy(), "c h w -> h w c")
                face = face[..., ::-1]  # to rgb
                faces.append(face)
                boxs.append(box)
                affine_matrixs.append(affine_matrix)
            except Exception as e:
                cv2.imwrite('temp/noface.jpg', images[i])
                raise Exception("no face")

        results = [[face, box, affine_matrix] for face, box, affine_matrix in
                   zip(faces, boxs, affine_matrixs)]
        return results

    def __datagen(self, frames, mels):
        img_batch, mel_batch, frame_batch, coords_batch, affines_batch = [], [], [], [], []

        face_det_results = self.__face_detect(frames)  # BGR2RGB for CNN face detection

        for i, m in enumerate(mels):
            # idx = 0 if args.static else i % len(frames)
            # n_repeats = (len(mels) + n_frames - 1) // n_frames
            n_frames = len(frames)
            if i // n_frames % 2 == 0:
                idx = i % n_frames
            else:
                idx = n_frames - 1 - i % n_frames
            # end
            frame_to_save = frames[idx].copy()
            face, coords, affine_matrix = face_det_results[idx].copy()
            face = cv2.cvtColor(face, cv2.COLOR_BGR2RGB)
            img_batch.append(face)
            mel_batch.append(m)
            frame_batch.append(frame_to_save)
            coords_batch.append(coords)
            affines_batch.append(affine_matrix)

            if len(img_batch) >= self.wav2lip_batch_size:
                img_batch, mel_batch = np.asarray(img_batch), np.asarray(mel_batch)
                ref_pixel_values, masked_pixel_values, masks = self.detect_face.prepare_masks_and_masked_images(
                    img_batch, affine_transform=False
                )
                img_batch = np.concatenate((masks, masked_pixel_values, ref_pixel_values), axis=1)

                yield img_batch, mel_batch, frame_batch, coords_batch, affines_batch
                img_batch, mel_batch, frame_batch, coords_batch, affines_batch = [], [], [], [], []

        if len(img_batch) > 0:
            img_batch, mel_batch = np.asarray(img_batch), np.asarray(mel_batch)
            ref_pixel_values, masked_pixel_values, masks = self.detect_face.prepare_masks_and_masked_images(
                img_batch, affine_transform=False
            )
            img_batch = np.concatenate((masks, masked_pixel_values, ref_pixel_values), axis=1)

            yield img_batch, mel_batch, frame_batch, coords_batch, affines_batch

    def __dir__(self):
        return ['run']

    def run(self, video_path, video_fps25_path, video_temp_path, audio_path, audio_temp_path, video_out_path):
        video_temp_path = video_temp_path + ".avi"
        self._load_inference_models()
        ort_session = self._ort_session
        input_names = self._input_names
        if get_video_fps(video_path) != 25:
            print("Converting video to 25 fps...")
            # subprocess.call(
            #     f'ffmpeg -y -i {video_path} '
            #     f'-r 25 '
            #     f'-c:v libx264 -crf 16 -preset superfast -tune film -pix_fmt yuv420p '
            #     f'-c:a copy '  # 关键：不重编码音频，直接拷贝
            #     f'{video_fps25_path}',
            #     shell=platform.system() != 'Windows')
            subprocess.call(f'ffmpeg -y -i {video_path} -r 25 {video_fps25_path}',
                shell=platform.system() != 'Windows')
        else:
            video_fps25_path = video_path

        video_stream = cv2.VideoCapture(video_fps25_path)  ### 测试视频路径
        fps = video_stream.get(cv2.CAP_PROP_FPS)
        print('Reading video frames...')
        full_frames = []
        while 1:
            still_reading, frame = video_stream.read()

            if not still_reading:
                video_stream.release()
                break
            h, w, _ = frame.shape
            full_frames.append(frame)
        # 处理音频为16k
        subprocess.call(f'ffmpeg -y -i {audio_path} -ac 1 -ar 16000 {audio_temp_path}',
                        shell=platform.system() != 'Windows')
        if self.audio_type == "hubert":
            feature_extractor = self._feature_extractor
            model_r = self._hubert_model

            wav, sr = sf.read(audio_temp_path)

            input_values = feature_extractor(wav, sampling_rate=sr, return_tensors="pt").input_values
            input_values = input_values.half()
            input_values = input_values.to(self.device)

            with torch.no_grad():
                outputs = model_r(input_values)
                repst = outputs.last_hidden_state.permute(0, 2, 1)
                repst = repst.cpu().numpy()

            rep_step_size = 10
            rep_chunks = []
            rep_idx_multiplier = 50. / fps
            i = 0

            while 1:
                start_idx = int(max(i + self.sync_offset, 0) * rep_idx_multiplier)
                # start_idx = int(i * rep_idx_multiplier)
                if start_idx + rep_step_size > repst.shape[-1]:
                    rep_chunks.append(repst[0, :, repst.shape[-1] - rep_step_size:])
                    break
                rep_chunks.append(repst[0, :, start_idx: start_idx + rep_step_size])
                i += 1
        else:
            raise Exception("no audio_type")

        print("Length of rep chunks: {}".format(len(rep_chunks)))
        face_det_results = self.__datagen(full_frames.copy(), rep_chunks)
        frame_h, frame_w = full_frames[0].shape[:-1]
        out = cv2.VideoWriter(video_temp_path, cv2.VideoWriter_fourcc(*'DIVX'), fps, (frame_w, frame_h))
        wav2lip_batch_size = self.wav2lip_batch_size
        hn = np.zeros((2, wav2lip_batch_size, 576), dtype=np.float32)
        cn = np.zeros((2, wav2lip_batch_size, 576), dtype=np.float32)
        for i, (img_batch, mel_batch, frames, coords, affines) in enumerate(tqdm(face_det_results,
                                                                                 total=int(
                                                                                     np.ceil(
                                                                                         float(
                                                                                             len(rep_chunks)) / wav2lip_batch_size)))):
            img_batch = img_batch.astype(np.float32)
            mel_batch = np.transpose(mel_batch, (0, 2, 1)).astype(np.float32)
            # b = mel_batch.shape[0]
            # g_frames = []
            # for frame in range(b):

            #     if (i == 0 and frame == 0) or ((i * wav2lip_batch_size + frame + 1) % self.syncnet_T == 0):
            #         # 初始化时间步
            #         hn = np.zeros((2, 1, 576), dtype=np.float32)
            #         cn = np.zeros((2, 1, 576), dtype=np.float32)

            #     x_frame = img_batch[frame, :, :, :].astype(np.float32)
            #     x_frame = np.expand_dims(x_frame, axis=0)  # 在第0维增加一维
            #     indiv_frame = mel_batch[frame, :, :].astype(np.float32)
            #     indiv_frame = np.expand_dims(indiv_frame, axis=0)  # 在第0维增加一维
            #     g, hn, cn = ort_session.run(None, {
            #         input_names[0]: indiv_frame,
            #         input_names[1]: x_frame,
            #         input_names[2]: hn,
            #         input_names[3]: cn,
            #     })

            #     g_frames.append(g.squeeze().astype(np.float32))
            # pred = np.stack(g_frames, axis=0)
            pred, _, _ = ort_session.run(None, {
                input_names[0]: mel_batch,
                input_names[1]: img_batch,
                input_names[2]: hn,
                input_names[3]: cn,
            })
            for p, f, c, a in zip(pred, frames, coords, affines):
                x1, y1, x2, y2 = c
                height = int(y2 - y1)
                width = int(x2 - x1)
                p = p[[2, 1, 0], :, :]  # to rgb
                p = torchvision.transforms.functional.resize(
                    torch.from_numpy(p).to(self.device), size=(height, width), interpolation=transforms.InterpolationMode.BICUBIC, antialias=True
                )
                f = self.detect_face.restorer.restore_img(f, p, a, scale_h=self.scale_h, scale_w=self.scale_w)
                out.write(f)

        out.release()
        subprocess.call(
            f'ffmpeg -nostdin -y -i {video_temp_path} -i {audio_temp_path} '
            f'-c:v libx264 -crf 16 -preset superfast -pix_fmt yuv420p '
            f'-c:a aac -b:a 192k -ar 44100 -ac 2 '  # 转为标准 AAC
            f'-shortest '
            f'{video_out_path}',
            shell=platform.system() != 'Windows')
        return video_out_path
