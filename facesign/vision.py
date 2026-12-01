"""Real YuNet detection and SFace embeddings. No PAD or accuracy claim."""
import base64
import binascii
import io
import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from .models import verified_path

DIRECTIONS = ["front", "up", "up_right", "right", "down_right", "down", "down_left", "left", "up_left"]
# Provisional conservative threshold, NOT a measured FAR guarantee.
MATCH_THRESHOLD = 0.60


class VisionError(ValueError):
    pass


def cosine(a, b):
    a, b = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
    if a.shape != (128,) or b.shape != (128,) or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise VisionError("얼굴 특징 데이터가 올바르지 않습니다.")
    denominator = float(np.linalg.norm(a)*np.linalg.norm(b))
    if denominator < 1e-8:
        raise VisionError("얼굴 특징 데이터가 유효하지 않습니다.")
    return float(np.clip(np.dot(a, b)/denominator, -1, 1))


def direction(pose, baseline):
    x, y = np.asarray(pose)-np.asarray(baseline)
    horizontal = "right" if x < -0.12 else "left" if x > 0.12 else ""
    vertical = "up" if y < -0.10 else "down" if y > 0.10 else ""
    return "_".join(filter(None, [vertical, horizontal])) or "front"


class Engine:
    def __init__(self):
        self.lock = threading.Lock()
        self.detector = self.recognizer = None

    def load(self):
        if self.detector is None:
            # OpenCV's Windows path reader cannot reliably handle Korean paths.
            detector_bytes = np.frombuffer(Path(verified_path("yunet")).read_bytes(), np.uint8)
            recognizer_bytes = np.frombuffer(Path(verified_path("sface")).read_bytes(), np.uint8)
            detector = cv2.FaceDetectorYN.create("onnx", detector_bytes, np.array([], np.uint8), (640, 480), 0.9, 0.3, 5000)
            recognizer = cv2.FaceRecognizerSF.create("onnx", recognizer_bytes, np.array([], np.uint8))
            self.detector, self.recognizer = detector, recognizer

    def extract(self, encoded):
        if not isinstance(encoded, str) or len(encoded) > 2_800_000:
            raise VisionError("이미지 크기를 줄여 주세요.")
        try:
            raw = base64.b64decode(encoded, validate=True)
            with Image.open(io.BytesIO(raw)) as probe:
                if probe.format not in ("JPEG", "PNG") or not (160 <= probe.width <= 1920 and 160 <= probe.height <= 1080):
                    raise VisionError("160~1920 × 160~1080 크기의 JPEG 또는 PNG를 사용해 주세요.")
                probe.verify()
            image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        except (binascii.Error, ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
            raise VisionError("이미지를 읽을 수 없습니다.") from exc
        if image is None:
            raise VisionError("이미지를 읽을 수 없습니다.")
        with self.lock:
            self.load()
            h, w = image.shape[:2]
            self.detector.setInputSize((w, h))
            _, faces = self.detector.detect(image)
            if faces is None or len(faces) != 1:
                raise VisionError("화면에 한 분의 얼굴만 충분히 크게 보여 주세요.")
            face = faces[0]
            x, y, fw, fh = face[:4]
            if min(fw, fh) < 100 or x < 0 or y < 0 or x+fw > w or y+fh > h:
                raise VisionError("얼굴 전체가 화면 안에 크게 보이도록 조정해 주세요.")
            crop = image[int(y):int(y+fh), int(x):int(x+fw)]
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            brightness = float(gray.mean())
            if sharpness < 70 or not 45 <= brightness <= 215:
                raise VisionError("밝은 곳에서 카메라를 고정하고 다시 시도해 주세요.")
            points = face[4:14].reshape(5, 2)
            eyes = (points[0]+points[1])/2
            mouth = (points[3]+points[4])/2
            distance = float(np.linalg.norm(points[0]-points[1]))
            if distance < 25 or abs(float(points[0,1]-points[1,1]))/distance > 0.25:
                raise VisionError("고개를 기울이지 말고 눈을 수평으로 맞춰 주세요.")
            pose = [(float(points[2,0])-float(eyes[0]))/distance,
                    (float(points[2,1])-float(eyes[1]))/max(1, float(mouth[1]-eyes[1]))]
            aligned = self.recognizer.alignCrop(image, face)
            feature = self.recognizer.feature(aligned).flatten().copy()
            if feature.shape != (128,) or not np.isfinite(feature).all() or np.linalg.norm(feature) < 1e-8:
                raise VisionError("얼굴 특징을 안전하게 추출하지 못했습니다.")
            feature /= np.linalg.norm(feature)
        return {"embedding": feature.tolist(), "pose": pose, "quality": {"sharpness": round(sharpness, 1), "brightness": round(brightness, 1)}}


engine = Engine()
