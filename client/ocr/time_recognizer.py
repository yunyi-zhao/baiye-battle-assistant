"""
时间识别模块。
从游戏截图中识别倒计时文本（MM:SS 格式），并解析为秒数。

支持两种 OCR 引擎：
  - PaddleOCR（优先）：识别精度更高，适合游戏 UI 字体
  - Tesseract（备选）：开源跨平台，使用限定字符集加速

引擎均采用延迟初始化，仅在首次调用 recognize() 时加载。
"""

import logging
import re
from typing import Optional

from PIL import Image, ImageFilter, ImageOps

logger = logging.getLogger(__name__)

# OCR 误识别纠正映射表（仅处理数字和冒号场景）
_OCR_CORRECTION: dict[str, str] = {
    "O": "0",   # 字母 O → 数字 0
    "o": "0",   # 小写 o → 0
    "l": "1",   # 小写 L → 1
    "I": "1",   # 大写 i → 1
    "i": "1",   # 小写 i → 1（部分字体）
    "S": "5",   # S 误认为 5（偶发）
    "B": "8",   # B 误认为 8（偶发）
    ";": ":",   # 分号误认为冒号
    ".": ":",   # 句点误认为冒号（竖向排列字体）
}

# 匹配 MM:SS 格式的正则，分钟 0-59，秒 0-59
_TIME_PATTERN = re.compile(r"\b([0-5]?\d):([0-5]\d)\b")


class TimeRecognizer:
    """从截图中识别时间文本（MM:SS 格式），解析为秒数。"""

    def __init__(self, engine: str = "paddleocr") -> None:
        """
        初始化识别器，不立即加载 OCR 引擎（延迟到首次 recognize 调用时加载）。

        Args:
            engine: OCR 引擎选择，"paddleocr" 或 "tesseract"。
                    若首选引擎加载失败，自动降级到另一个引擎。
        """
        if engine not in ("paddleocr", "tesseract"):
            raise ValueError(f"不支持的 OCR 引擎: {engine}，请使用 'paddleocr' 或 'tesseract'")

        self._engine_name: str = engine
        self._paddle_ocr = None      # PaddleOCR 实例，延迟初始化
        self._tesseract_ok: bool = False  # Tesseract 是否可用

        # 标记引擎是否已经完成初始化尝试，避免重复加载
        self._initialized: bool = False

        logger.info("TimeRecognizer 初始化：engine=%s（延迟加载）", engine)

    # ── 引擎初始化 ────────────────────────────────────────────────────────────

    def _ensure_engine(self) -> None:
        """
        确保 OCR 引擎已加载。
        首次调用时触发实际加载；后续调用直接返回。
        若首选引擎失败，尝试降级到备用引擎。
        """
        if self._initialized:
            return
        self._initialized = True

        if self._engine_name == "paddleocr":
            self._init_paddle()
            if self._paddle_ocr is None:
                logger.warning("PaddleOCR 加载失败，尝试降级到 Tesseract")
                self._init_tesseract()
        else:
            self._init_tesseract()
            if not self._tesseract_ok:
                logger.warning("Tesseract 加载失败，尝试降级到 PaddleOCR")
                self._init_paddle()

    def _init_paddle(self) -> None:
        """尝试加载 PaddleOCR 引擎。失败时记录日志，不抛出异常。"""
        try:
            from paddleocr import PaddleOCR  # type: ignore[import]
            # PaddleOCR v3.x API: 不再支持 show_log 参数
            # use_angle_cls=False：禁用方向分类（游戏倒计时不会旋转）
            # lang='en'：仅识别英文字符（数字和冒号）
            self._paddle_ocr = PaddleOCR(
                use_angle_cls=False,
                lang="en",
                enable_mkldnn=False,
            )
            logger.info("PaddleOCR 加载成功")
        except ImportError:
            logger.warning("PaddleOCR 未安装（pip install paddleocr），跳过")
            self._paddle_ocr = None
        except Exception as exc:
            logger.error("PaddleOCR 加载失败：%s", exc)
            self._paddle_ocr = None

    def _init_tesseract(self) -> None:
        """尝试加载 Tesseract 引擎（检查 pytesseract 是否可用）。"""
        try:
            import pytesseract  # type: ignore[import]
            # 简单探测一下 tesseract 是否实际安装
            pytesseract.get_tesseract_version()
            self._tesseract_ok = True
            logger.info("Tesseract 加载成功")
        except ImportError:
            logger.warning("pytesseract 未安装（pip install pytesseract），跳过")
            self._tesseract_ok = False
        except Exception as exc:
            logger.error("Tesseract 不可用（是否已安装 tesseract-ocr？）：%s", exc)
            self._tesseract_ok = False

    # ── 图像预处理 ─────────────────────────────────────────────────────────────

    def preprocess(self, image: Image.Image) -> Image.Image:
        """
        对截图进行预处理，提升 OCR 识别率。

        处理步骤：
          1. 放大 2.5 倍（放大后细节更清晰，减少 OCR 误识别）
          2. 转灰度
          3. 自适应二值化（处理光照不均匀的情况）
          4. 轻微锐化，使边缘更清晰

        Args:
            image: 原始 PIL 图像（通常是截取的时间区域）

        Returns:
            预处理后的 PIL 图像（灰度模式，L）
        """
        # 步骤 1：放大 2.5 倍，使用 LANCZOS 重采样保留细节
        scale_factor = 2.5
        new_width = int(image.width * scale_factor)
        new_height = int(image.height * scale_factor)
        img = image.resize((new_width, new_height), Image.LANCZOS)

        # 步骤 2：转为灰度图
        img = img.convert("L")

        # 步骤 3：自适应二值化
        # PIL 没有内置自适应阈值，使用 ImageOps.autocontrast 增强对比度后再二值化
        img = ImageOps.autocontrast(img, cutoff=2)

        # 步骤 4：锐化，使数字边缘更清晰
        img = img.filter(ImageFilter.SHARPEN)

        # 步骤 5：全局二值化（固定阈值 128，autocontrast 后效果较稳定）
        threshold = 128
        img = img.point(lambda pixel: 255 if pixel > threshold else 0, "L")

        logger.debug(
            "预处理完成：原始尺寸=%s 放大后=%s",
            image.size,
            img.size,
        )
        return img

    # ── OCR 识别 ──────────────────────────────────────────────────────────────

    def recognize(self, image: Image.Image) -> Optional[str]:
        """
        对图像执行 OCR，返回识别到的时间文本。

        Args:
            image: 预处理后（或原始）的 PIL 图像

        Returns:
            形如 "15:30" 的时间字符串；识别失败时返回 None。
        """
        self._ensure_engine()

        # 优先使用 PaddleOCR
        if self._paddle_ocr is not None:
            result = self._recognize_paddle(image)
            if result is not None:
                return result

        # 备用：Tesseract
        if self._tesseract_ok:
            result = self._recognize_tesseract(image)
            if result is not None:
                return result

        logger.debug("所有 OCR 引擎均未识别到有效时间文本")
        return None

    def _recognize_paddle(self, image: Image.Image) -> Optional[str]:
        """使用 PaddleOCR 识别，返回最匹配的时间文本或 None。"""
        try:
            import numpy as np  # type: ignore[import]
            # PaddleOCR 需要 3 通道 RGB 输入，灰度图需转回 RGB
            if image.mode != "RGB":
                image = image.convert("RGB")
            img_array = np.array(image)

            # 兼容 PaddleOCR v3.x (predict) 和 v2.x (ocr) API
            candidates: list[tuple[float, str]] = []

            if hasattr(self._paddle_ocr, "predict"):
                # v3.x API: predict() 返回 list[OCRResult]
                # OCRResult 是 dict-like，含 rec_texts 和 rec_scores 列表
                result = self._paddle_ocr.predict(img_array)
                if not result:
                    return None
                item = result[0]
                texts = item.get("rec_texts", []) if hasattr(item, "get") else getattr(item, "rec_texts", [])
                scores = item.get("rec_scores", []) if hasattr(item, "get") else getattr(item, "rec_scores", [])
                if not texts:
                    return None
                for text, conf in zip(texts, scores):
                    corrected = self._correct_ocr_text(str(text))
                    if _TIME_PATTERN.search(corrected):
                        candidates.append((float(conf), corrected))
                        logger.debug(
                            "PaddleOCR 候选：原文=%r 纠正=%r 置信度=%.3f",
                            text, corrected, float(conf),
                        )
            else:
                # v2.x API: ocr() 返回 list[list[tuple[box, (text, conf)]]]
                results = self._paddle_ocr.ocr(img_array, cls=False)
                if not results or not results[0]:
                    return None
                for line in results[0]:
                    if line is None:
                        continue
                    text_info = line[1]
                    text = text_info[0]
                    confidence = text_info[1]
                    corrected = self._correct_ocr_text(text)
                    if _TIME_PATTERN.search(corrected):
                        candidates.append((confidence, corrected))
                        logger.debug(
                            "PaddleOCR 候选：原文=%r 纠正=%r 置信度=%.3f",
                            text, corrected, confidence,
                        )

            if not candidates:
                return None

            # 取置信度最高的结果
            candidates.sort(key=lambda x: x[0], reverse=True)
            best_text = candidates[0][1]
            logger.debug("PaddleOCR 最佳结果：%r", best_text)
            return best_text

        except Exception as exc:
            logger.error("PaddleOCR 识别异常：%s", exc)
            return None

    def _recognize_tesseract(self, image: Image.Image) -> Optional[str]:
        """使用 Tesseract 识别，返回最匹配的时间文本或 None。"""
        try:
            import pytesseract  # type: ignore[import]

            # --psm 7：将整幅图视为单行文本
            # -c tessedit_char_whitelist：限定字符集，加快识别并减少误识别
            custom_config = r"--psm 7 -c tessedit_char_whitelist=0123456789:"
            text: str = pytesseract.image_to_string(image, config=custom_config)
            text = text.strip()
            corrected = self._correct_ocr_text(text)
            logger.debug("Tesseract 原始输出：%r 纠正后：%r", text, corrected)

            if _TIME_PATTERN.search(corrected):
                return corrected
            return None

        except Exception as exc:
            logger.error("Tesseract 识别异常：%s", exc)
            return None

    # ── 文本纠正与解析 ─────────────────────────────────────────────────────────

    def _correct_ocr_text(self, text: str) -> str:
        """
        对 OCR 输出进行字符级纠正，处理常见误识别。

        Args:
            text: OCR 原始输出文本

        Returns:
            纠正后的文本
        """
        result = []
        for char in text:
            result.append(_OCR_CORRECTION.get(char, char))
        return "".join(result)

    def parse_time(self, text: str) -> Optional[int]:
        """
        将时间文本解析为游戏剩余秒数。

        Args:
            text: 时间文本，如 "30:00"、"15:30"、"05:00"，
                  也可以是包含时间的更长字符串（会提取第一个匹配项）

        Returns:
            对应的秒数：
              "30:00" → 1800, "25:00" → 1500,
              "15:30" → 930,  "05:00" → 300
            解析失败返回 None。
        """
        # 先做字符纠正，再用正则提取
        corrected = self._correct_ocr_text(text)
        match = _TIME_PATTERN.search(corrected)
        if match is None:
            logger.debug("parse_time：无法从 %r 中提取时间格式", text)
            return None

        try:
            minutes = int(match.group(1))
            seconds = int(match.group(2))
        except ValueError as exc:
            logger.debug("parse_time：数字转换失败 %r：%s", text, exc)
            return None

        total_seconds = minutes * 60 + seconds
        logger.debug(
            "parse_time：%r → %02d:%02d → %d 秒",
            text, minutes, seconds, total_seconds,
        )
        return total_seconds

    # ── 完整流程 ──────────────────────────────────────────────────────────────

    def get_game_seconds(self, image: Image.Image) -> Optional[int]:
        """
        完整识别流程：OCR 识别 → 文本解析。

        优先用原图直接识别（PaddleOCR 对原图效果更好），
        失败后再尝试预处理后识别（适配 Tesseract 等引擎）。

        Args:
            image: 来自 ScreenCapture 的原始截图

        Returns:
            游戏倒计时剩余秒数；任一步骤失败返回 None。
        """
        # 优先用原图直接识别
        text = self.recognize(image)
        if text is None:
            # 原图失败，用预处理后再试一次
            processed = self.preprocess(image)
            text = self.recognize(processed)
        if text is None:
            return None

        game_seconds = self.parse_time(text)
        if game_seconds is None:
            logger.debug("get_game_seconds：识别文本 %r 无法解析为秒数", text)
        else:
            logger.debug("get_game_seconds：识别成功，剩余 %d 秒（%s）", game_seconds, text)

        return game_seconds
