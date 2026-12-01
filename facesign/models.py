"""Pinned upstream LFS SHA-256 values, checked before every model load."""
import hashlib
import os
from pathlib import Path
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "models"
REVISION = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
MODELS = {
    "yunet": ("face_detection_yunet", "face_detection_yunet_2023mar.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", 232589),
    "sface": ("face_recognition_sface", "face_recognition_sface_2021dec.onnx", "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", 38696353),
}


def verified_path(name):
    _, filename, expected, size = MODELS[name]
    path = DIRECTORY / filename
    if not path.is_file() or path.stat().st_size != size:
        raise RuntimeError(f"AI 모델을 설치해 주세요: {name}")
    with path.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    if actual != expected:
        raise RuntimeError(f"AI 모델 무결성 검사에 실패했습니다: {name}")
    return str(path)


def install():
    DIRECTORY.mkdir(exist_ok=True)
    for name, (folder, filename, expected, size) in MODELS.items():
        try:
            verified_path(name)
            print(f"Model verified: {name}")
            continue
        except RuntimeError:
            pass
        url = f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{REVISION}/models/{folder}/{filename}"
        fd, temporary = tempfile.mkstemp(prefix="download-", suffix=".tmp", dir=DIRECTORY)
        try:
            checksum = hashlib.sha256()
            total = 0
            with os.fdopen(fd, "wb") as f, urllib.request.urlopen(url, timeout=60) as response:
                while chunk := response.read(1024*1024):
                    total += len(chunk)
                    if total > size:
                        raise RuntimeError("모델 다운로드 크기가 올바르지 않습니다.")
                    checksum.update(chunk)
                    f.write(chunk)
                f.flush()
                os.fsync(f.fileno())
            if total != size or checksum.hexdigest() != expected:
                raise RuntimeError("모델 다운로드 무결성 검사에 실패했습니다.")
            os.replace(temporary, DIRECTORY / filename)
            print(f"Model installed and verified: {name}")
        finally:
            Path(temporary).unlink(missing_ok=True)


if __name__ == "__main__":
    install()
