"""
Qwen3-4B 文案改写与情绪标签适配器。

封装 Qwen2.5-3B-Instruct 模型用于：
1. 文案改写（风格转换、口语化等）
2. 情绪标注（识别句子情绪）

使用 non-thinking 模式以提高速度。
"""

import json
import logging

from .schemas import (
    Emotion,
    EmotionTagRequest,
    EmotionTagResult,
    RewriteRequest,
    RewriteResult,
    MarketingGenerationRequest,
    MarketingGenerationResult,
)

logger = logging.getLogger(__name__)


class QwenAdapter:
    """
    Qwen2.5-3B-Instruct 适配器（用于文案改写和情绪标注）。

    Attributes:
        model_name: 模型名称或路径
        enable_thinking: 是否启用 thinking 模式（默认 False，快速推理）
        max_input_length: 最大输入长度（字符数）
    """

    # 支持的模型列表
    SUPPORTED_MODELS = [
        "Qwen/Qwen3-4B",
        "Qwen/Qwen2.5-3B-Instruct",
        "Qwen/Qwen2.5-7B-Instruct",
        "Qwen/Qwen2.5-14B-Instruct",
    ]

    # 最大输入长度（避免超出 context window）
    MAX_INPUT_LENGTH = 4000

    def __init__(
        self,
        model_name: str = "Qwen/Qwen3-4B",
        enable_thinking: bool = False,
        device: str = "cuda",
        model=None,
        tokenizer=None,
    ):
        """
        初始化 Qwen 适配器。

        Args:
            model_name: 模型名称或路径
            enable_thinking: 是否启用 thinking 模式（默认 False）
            device: 设备（"cuda" 或 "cpu"）
            model: 可选的预加载模型（用于测试注入）
            tokenizer: 可选的预加载 tokenizer（用于测试注入）

        Raises:
            ValueError: 模型名称不支持
            RuntimeError: 模型加载失败
        """
        if model_name not in self.SUPPORTED_MODELS:
            logger.warning(
                f"模型 {model_name} 不在推荐列表中，可能无法正常工作。"
                f"推荐使用: {self.SUPPORTED_MODELS}"
            )

        self.model_name = model_name
        self.enable_thinking = enable_thinking
        self.device = device
        self.model = model
        self.tokenizer = tokenizer

    def _load_model(self):
        """加载模型和 tokenizer（惰性加载）"""
        if self.model is not None and self.tokenizer is not None:
            return

        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer

            if self.tokenizer is None:
                logger.info(f"加载 tokenizer: {self.model_name}")
                self.tokenizer = AutoTokenizer.from_pretrained(
                    self.model_name, trust_remote_code=True
                )

            if self.model is None:
                logger.info(f"加载模型: {self.model_name}")
                self.model = AutoModelForCausalLM.from_pretrained(
                    self.model_name,
                    torch_dtype="auto",
                    device_map=self.device,
                )
                self.model.eval()
                logger.info(f"模型加载成功: {self.model_name}")

        except Exception as e:
            logger.error(f"模型加载失败: {e}")
            raise RuntimeError(f"无法加载模型 {self.model_name}: {e}") from e

    def rewrite(self, request: RewriteRequest) -> RewriteResult:
        """
        改写文案。

        Args:
            request: 改写请求

        Returns:
            改写结果（包含改写后的句子和推断的情绪）

        Raises:
            ValueError: 输入为空或过长
            RuntimeError: 模型推理失败
        """
        if not request.sentences:
            raise ValueError("至少需要一个句子")

        total_length = sum(len(s) for s in request.sentences)
        if total_length > self.MAX_INPUT_LENGTH:
            raise ValueError(
                f"输入过长（{total_length} 字符），最大支持 {self.MAX_INPUT_LENGTH} 字符"
            )

        logger.info(
            f"开始改写 {len(request.sentences)} 个句子 "
            f"(style={request.style_prompt}, preserve_emotion={request.preserve_emotion})"
        )

        # 构建 prompt
        prompt = self._build_rewrite_prompt(request)

        # 调用模型
        try:
            output = self._generate(prompt)
            result = self._parse_rewrite_output(output, len(request.sentences))

            logger.info(
                f"改写完成: {len(result.rewritten_sentences)} 句, "
                f"置信度 {result.confidence:.2f}"
            )
            return result

        except Exception as e:
            logger.error(f"改写失败: {e}")
            raise RuntimeError(f"模型推理失败: {e}") from e

    def generate_marketing(
        self, request: MarketingGenerationRequest
    ) -> MarketingGenerationResult:
        """Generate one whole marketing script from a structured brief."""
        output = self._generate(self.build_marketing_prompt(request))
        return self._parse_marketing_output(output, request.max_length)

    def build_marketing_prompt(self, request: MarketingGenerationRequest) -> str:
        """Build the strict JSON-only marketing generation prompt."""
        brief = {
            "template": request.template,
            "max_length": request.max_length,
            "product_name": request.product_name,
            "selling_points": request.selling_points or "",
            "target_audience": request.target_audience or "",
            "promotion": request.promotion or "",
            "persona_style": request.persona_style or "",
        }
        return (
            "Generate one fluent Chinese spoken marketing script from this brief:\n"
            f"{json.dumps(brief, ensure_ascii=False)}\n"
            f"Keep generated_text within {request.max_length} Chinese characters. "
            "Return JSON only in this exact shape: "
            '{"generated_text":"...","confidence":0.9}'
        )

    @staticmethod
    def _parse_marketing_output(
        output: str, max_length: int
    ) -> MarketingGenerationResult:
        start = output.find("{")
        end = output.rfind("}") + 1
        if start < 0 or end == 0:
            raise ValueError("marketing output contains no JSON object")
        try:
            data = json.loads(output[start:end])
        except json.JSONDecodeError as exc:
            raise ValueError("marketing output is not valid JSON") from exc
        text = data.get("generated_text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("marketing output has no generated_text")
        if len(text) > max_length:
            raise ValueError("generated_text exceeds max_length")
        try:
            confidence = float(data["confidence"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("marketing output has invalid confidence") from exc
        return MarketingGenerationResult(text.strip(), confidence)

    def tag_emotion(self, request: EmotionTagRequest) -> EmotionTagResult:
        """
        标注情绪（不改写文本）。

        Args:
            request: 情绪标注请求

        Returns:
            情绪标注结果

        Raises:
            ValueError: 输入为空或过长
            RuntimeError: 模型推理失败
        """
        if not request.sentences:
            raise ValueError("至少需要一个句子")

        total_length = sum(len(s) for s in request.sentences)
        if total_length > self.MAX_INPUT_LENGTH:
            raise ValueError(
                f"输入过长（{total_length} 字符），最大支持 {self.MAX_INPUT_LENGTH} 字符"
            )

        logger.info(f"开始标注 {len(request.sentences)} 个句子的情绪")

        # 构建 prompt
        prompt = self._build_emotion_prompt(request)

        # 调用模型
        try:
            output = self._generate(prompt)
            result = self._parse_emotion_output(output, len(request.sentences))

            logger.info(
                f"情绪标注完成: {len(result.emotions)} 句, "
                f"置信度 {result.confidence:.2f}"
            )
            return result

        except Exception as e:
            logger.error(f"情绪标注失败: {e}")
            raise RuntimeError(f"模型推理失败: {e}") from e

    def _build_rewrite_prompt(self, request: RewriteRequest) -> str:
        """构建改写 prompt。"""
        style_instruction = ""
        if request.style_prompt:
            style_instruction = f"\n风格要求：{request.style_prompt}"

        emotion_instruction = ""
        if request.preserve_emotion:
            emotion_instruction = "\n注意：保持原句的情绪基调。"

        sentences_json = json.dumps(request.sentences, ensure_ascii=False, indent=2)

        # 构建与输入数量匹配的示例
        count = len(request.sentences)
        if count == 1:
            example_sentences = '["改写后的句子"]'
            example_emotions = '["neutral"]'
        else:
            example_sentences = json.dumps(
                [f"改写后的句子{i+1}" for i in range(count)], ensure_ascii=False
            )
            example_emotions = json.dumps(
                ["neutral"] * count, ensure_ascii=False
            )

        prompt = f"""请改写以下句子，使其更自然流畅。{style_instruction}{emotion_instruction}

输入句子：
{sentences_json}

请以 JSON 格式返回结果，格式如下：
{{
  "rewritten_sentences": {example_sentences},
  "emotions": {example_emotions},
  "confidence": 0.85
}}

情绪类型只能是以下之一：neutral, happy, sad, angry, fearful, surprised, disgusted

要求：
1. 改写后的句子数量必须与输入相同（{count} 个）
2. 每个句子对应一个情绪标签
3. confidence 为 0-1 之间的浮点数
4. 只返回 JSON，不要有其他文字

JSON："""

        return prompt

    def _build_emotion_prompt(self, request: EmotionTagRequest) -> str:
        """构建情绪标注 prompt。"""
        sentences_json = json.dumps(request.sentences, ensure_ascii=False, indent=2)

        prompt = f"""请分析以下句子的情绪。

输入句子：
{sentences_json}

请以 JSON 格式返回结果，格式如下：
{{
  "emotions": ["neutral", "happy", "sad", ...],
  "confidence": 0.90
}}

情绪类型只能是以下之一：neutral, happy, sad, angry, fearful, surprised, disgusted

要求：
1. 情绪数量必须与输入句子相同
2. confidence 为 0-1 之间的浮点数
3. 只返回 JSON，不要有其他文字

JSON："""

        return prompt

    def _generate(self, prompt: str) -> str:
        """
        调用模型生成。

        Args:
            prompt: 输入 prompt

        Returns:
            模型输出文本
        """
        # 惰性加载模型
        self._load_model()

        import torch

        # 准备输入
        messages = [{"role": "user", "content": prompt}]
        text = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=self.enable_thinking,
        )
        model_inputs = self.tokenizer([text], return_tensors="pt").to(self.device)

        # 生成
        with torch.no_grad():
            generated_ids = self.model.generate(
                **model_inputs,
                max_new_tokens=2048,
                do_sample=False,  # non-thinking 模式：确定性生成
                temperature=None,
                top_p=None,
            )

        # 解码输出
        generated_ids = [
            output_ids[len(input_ids):]
            for input_ids, output_ids in zip(model_inputs.input_ids, generated_ids)
        ]
        response = self.tokenizer.batch_decode(generated_ids, skip_special_tokens=True)[0]

        return response.strip()

    def _parse_rewrite_output(self, output: str, expected_count: int) -> RewriteResult:
        """
        解析改写输出。

        Args:
            output: 模型输出
            expected_count: 预期句子数量

        Returns:
            RewriteResult

        Raises:
            ValueError: 输出格式不合法
        """
        try:
            # 尝试提取 JSON（可能有前后缀）
            json_start = output.find("{")
            json_end = output.rfind("}") + 1
            if json_start == -1 or json_end == 0:
                raise ValueError("输出中未找到 JSON")

            json_str = output[json_start:json_end]
            data = json.loads(json_str)

            # 验证字段
            if "rewritten_sentences" not in data:
                raise ValueError("输出缺少 rewritten_sentences 字段")
            if "emotions" not in data:
                raise ValueError("输出缺少 emotions 字段")
            if "confidence" not in data:
                raise ValueError("输出缺少 confidence 字段")

            rewritten_sentences = data["rewritten_sentences"]
            emotions_raw = data["emotions"]
            confidence = float(data["confidence"])

            # 验证数量
            if len(rewritten_sentences) != expected_count:
                raise ValueError(
                    f"改写句子数量 ({len(rewritten_sentences)}) "
                    f"与输入 ({expected_count}) 不匹配"
                )
            if len(emotions_raw) != expected_count:
                raise ValueError(
                    f"情绪数量 ({len(emotions_raw)}) 与输入 ({expected_count}) 不匹配"
                )

            # 转换情绪枚举
            emotions = [self._parse_emotion(e) for e in emotions_raw]

            return RewriteResult(
                rewritten_sentences=rewritten_sentences,
                emotions=emotions,
                confidence=confidence,
            )

        except json.JSONDecodeError as e:
            logger.error(f"JSON 解析失败: {e}\n输出: {output}")
            raise ValueError(f"模型输出不是有效的 JSON: {e}") from e
        except Exception as e:
            logger.error(f"输出解析失败: {e}\n输出: {output}")
            raise ValueError(f"无法解析模型输出: {e}") from e

    def _parse_emotion_output(
        self, output: str, expected_count: int
    ) -> EmotionTagResult:
        """
        解析情绪标注输出。

        Args:
            output: 模型输出
            expected_count: 预期句子数量

        Returns:
            EmotionTagResult

        Raises:
            ValueError: 输出格式不合法
        """
        try:
            # 尝试提取 JSON
            json_start = output.find("{")
            json_end = output.rfind("}") + 1
            if json_start == -1 or json_end == 0:
                raise ValueError("输出中未找到 JSON")

            json_str = output[json_start:json_end]
            data = json.loads(json_str)

            # 验证字段
            if "emotions" not in data:
                raise ValueError("输出缺少 emotions 字段")
            if "confidence" not in data:
                raise ValueError("输出缺少 confidence 字段")

            emotions_raw = data["emotions"]
            confidence = float(data["confidence"])

            # 验证数量
            if len(emotions_raw) != expected_count:
                raise ValueError(
                    f"情绪数量 ({len(emotions_raw)}) 与输入 ({expected_count}) 不匹配"
                )

            # 转换情绪枚举
            emotions = [self._parse_emotion(e) for e in emotions_raw]

            return EmotionTagResult(
                emotions=emotions,
                confidence=confidence,
            )

        except json.JSONDecodeError as e:
            logger.error(f"JSON 解析失败: {e}\n输出: {output}")
            raise ValueError(f"模型输出不是有效的 JSON: {e}") from e
        except Exception as e:
            logger.error(f"输出解析失败: {e}\n输出: {output}")
            raise ValueError(f"无法解析模型输出: {e}") from e

    def _parse_emotion(self, emotion_str: str) -> Emotion:
        """
        解析情绪字符串为 Emotion 枚举。

        Args:
            emotion_str: 情绪字符串

        Returns:
            Emotion 枚举

        Raises:
            ValueError: 不是有效的情绪类型
        """
        try:
            return Emotion(emotion_str.lower())
        except ValueError:
            logger.warning(
                f"无效的情绪类型: {emotion_str}，使用 neutral 作为默认值"
            )
            return Emotion.NEUTRAL
