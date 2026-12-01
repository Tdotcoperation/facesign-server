# 모델 및 라이브러리 라이선스 검토

2026-12-01에 모델 저장소 LICENSE, 설치된 배포물 메타데이터와 전체 전이 의존성 목록을 확인했습니다. 이는 법률 의견이나 모든 학습 데이터 권리의 보증이 아닙니다.

## AI 모델

고정 원본: https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7

| 모델 | 저장소 LICENSE | SHA-256 |
|---|---|---|
| YuNet 2023mar | MIT | 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 |
| SFace 2021dec | Apache-2.0 | 0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79 |

모델 파일의 Git LFS pointer에 기록된 SHA-256 및 바이트 크기를 고정하여 다운로드와 로딩 전 검사합니다. LICENSE 전문은 `licenses/`에 보존했습니다. 모델 가중치는 ZIP에 넣지 않고 공식 고정 커밋에서 다운로드합니다. 상업적 사용 전에 모델 학습 데이터의 권리·실제 서비스 약관·관할을 별도 검토해야 합니다. 비상업 전용 가중치를 무단으로 상업 사용하도록 설정하지 않았습니다.

## 디자인

Lucide SVG 경로: ISC 라이선스이며 전문을 `licenses/lucide-LICENSE`에 포함했습니다. Wanted Sans를 재배포하지 않고 로컬 설치본이 있으면 사용합니다. 없으면 Windows 맑은 고딕 또는 시스템 폰트로 대체합니다. 외부 폰트/CDN 추적 요청은 없습니다.

## Python 라이브러리

실행용 ZIP에는 Python 바이너리·wheel을 재배포하지 않습니다. 설치 프로그램이 서명 검증한 공식 Python 배포물과 PyPI의 해시 고정 wheel을 사용합니다. 아래는 메타데이터의 라이선스 선언이며 부속 네이티브 라이브러리까지 포함한 전문 의무 검토는 별도입니다. 특히 **pystray는 LGPLv3**입니다. 이를 수정하거나 설치된 바이너리/라이브러리를 묶어 재배포할 때에는 고지·소스 제공 등 적용 의무를 검토해 주세요. 현재 pystray를 수정하지 않고 독립 패키지로 설치합니다.

| 라이브러리 | 버전 | 선언된 라이선스 |
|---|---|---|
| [fastapi](https://pypi.org/project/fastapi/0.165.0/) | 0.165.0 | MIT |
| [uvicorn](https://pypi.org/project/uvicorn/0.55.0/) | 0.55.0 | BSD-3-Clause |
| [argon2-cffi](https://pypi.org/project/argon2-cffi/25.1.0/) | 25.1.0 | MIT |
| [python-multipart](https://pypi.org/project/python-multipart/0.0.34/) | 0.0.34 | Apache-2.0 |
| [cryptography](https://pypi.org/project/cryptography/50.0.2/) | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| [opencv-python-headless](https://pypi.org/project/opencv-python-headless/4.13.0.92/) | 4.13.0.92 | Apache 2.0 |
| [numpy](https://pypi.org/project/numpy/2.4.6/) | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| [pillow](https://pypi.org/project/pillow/13.0.0/) | 13.0.0 | MIT-CMU |
| [pystray](https://pypi.org/project/pystray/0.19.5/) | 0.19.5 | LGPLv3 |
| [websockets](https://pypi.org/project/websockets/17.4/) | 17.4 | BSD-3-Clause |
| [annotated-doc](https://pypi.org/project/annotated-doc/0.0.7/) | 0.0.7 | MIT |
| [anyio](https://pypi.org/project/anyio/4.16.0/) | 4.16.0 | MIT |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 |
| [click](https://pypi.org/project/click/8.5.1/) | 8.5.1 | BSD-3-Clause |
| [h11](https://pypi.org/project/h11/0.16.0/) | 0.16.0 | MIT |
| [opentelemetry-api](https://pypi.org/project/opentelemetry-api/1.45.3/) | 1.45.3 | Apache-2.0 |
| [pydantic](https://pypi.org/project/pydantic/2.14.4/) | 2.14.4 | MIT |
| [pydantic_core](https://pypi.org/project/pydantic_core/2.50.5/) | 2.50.5 | MIT |
| [starlette](https://pypi.org/project/starlette/1.10.0/) | 1.10.0 | BSD-3-Clause |
| [typing_extensions](https://pypi.org/project/typing_extensions/4.16.0/) | 4.16.0 | PSF-2.0 |
| [typing-inspection](https://pypi.org/project/typing-inspection/0.4.5/) | 0.4.5 | MIT |
| [argon2-cffi-bindings](https://pypi.org/project/argon2-cffi-bindings/26.2.0/) | 26.2.0 | MIT |
| [six](https://pypi.org/project/six/1.17.0/) | 1.17.0 | MIT |
| [annotated-types](https://pypi.org/project/annotated-types/0.8.0/) | 0.8.0 | MIT |
| [idna](https://pypi.org/project/idna/3.20/) | 3.20 | BSD-3-Clause |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause |

`requirements.lock`에는 Windows x64 / CPython 3.12에서 설치할 26개 전이 의존성의 버전과 wheel 해시가 있습니다. `pip-audit`로 해당 버전 목록을 조회한 결과 알려진 취약점이 보고되지 않았습니다. 이는 Python 인터프리터·모델·애플리케이션 전체에 취약점이 없다는 증거가 아닙니다.
