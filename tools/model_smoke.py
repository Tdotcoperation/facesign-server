"""Opt-in public sample inference smoke test. NOT an accuracy/PAD benchmark."""
import argparse
import base64
import json
from pathlib import Path
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cv2
import numpy as np
from facesign.vision import engine, cosine


def main():
    parser = argparse.ArgumentParser(description="실제 모델 추론 스모크 테스트입니다. 인증 정확도를 평가하지 않습니다.")
    parser.add_argument("--public-sample", action="store_true", help="OpenCV 4.13.0 공개 샘플을 메모리로 다운로드합니다.")
    args = parser.parse_args()
    if not args.public_sample:
        parser.error("공개 샘플 사용에 동의하시면 --public-sample을 지정해 주세요.")
    raw = urllib.request.urlopen("https://raw.githubusercontent.com/opencv/opencv/4.13.0/samples/data/lena.jpg", timeout=30).read()
    first = engine.extract(base64.b64encode(raw).decode())
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    changed = cv2.convertScaleAbs(image, alpha=.95, beta=8)
    _, encoded = cv2.imencode(".jpg", changed, [cv2.IMWRITE_JPEG_QUALITY, 90])
    second = engine.extract(base64.b64encode(encoded).decode())
    print(json.dumps({"real_models": True, "embedding_dimensions": len(first["embedding"]), "self_cosine": cosine(first["embedding"], first["embedding"]), "brightness_variant_cosine": cosine(first["embedding"], second["embedding"]), "quality": first["quality"], "accuracy_evaluation": False, "pad_evaluation": False, "raw_images_saved": False}, indent=2))


if __name__ == "__main__":
    main()
