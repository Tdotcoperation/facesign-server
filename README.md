# Polaris Facesign · v0.3.0-alpha

Windows 자체 호스팅 얼굴 등록·비교 서버의 **실험용 알파 버전**입니다.

실제 YuNet 얼굴 검출과 SFace 특징 추출을 사용합니다. 가짜 인증 성공이나 임의 FID 응답을 제공하지 않습니다. **수동형 AI 위조 탐지와 실제 인증 정확도 검증을 완료하지 않아 로그인 인증 성공은 차단됩니다. 정식 운영 버전이 아닙니다.**

## 실행

Windows x64에서 ZIP을 풀고 `START.cmd`를 실행해 주세요. Python 3.12 x64를 자동 검색하고 없으면 서명된 설치 프로그램을 사용합니다. 전용 가상환경, 해시 고정 라이브러리, SHA-256 검증 모델을 설치합니다. 관리자 계정이 없으면 브라우저를 열고 `/consolemanager`에서 설정합니다.

기존 설치 갱신 시 서버를 종료하고 `data` 전체를 보존해 주세요. 기존 관리자 비밀번호·세션·정책 테이블을 추가 마이그레이션으로 유지합니다. Windows DPAPI 키는 원래 Windows 사용자 계정과 함께 보존해야 합니다.

## 이번 버전

- Windows 포트 예약·저장·재사용, 중복 실행 잠금, 비정상 종료 감지, 트레이 메뉴, 첫 설정 브라우저 실행
- 기존 관리자 계정/정책 보존, API 키 발급·권한·폐기, FID 목록·관리자 철회 삭제, 동의 기록, 상태/모델 진단, 제한된 설정 백업·오프라인 복구
- 명시적 동의 후 카메라 시작, 실제 모델 특징 추출, 정면 및 8방향 수동 캡처, 선택한 안경 상태에 따른 추가 캡처
- AES-GCM 암호화 프로필, 무작위 FID, 계정·서비스에 연결된 요청, 만료 및 일회용 결과 코드
- 재등록 취소/실패 시 원본 보존, 검증 완료 후 트랜잭션 교체 및 기존 FID 유지
- 동의 기반 1:1 Image 비교 API와 WebSocket Live 경로, 브라우저/Node.js SDK
- 한 방향 무작위 요청 및 프레임 순서·중복·연속성 검사. **수동형 AI PAD를 대신하지 않습니다.**
- 한국어 존댓말, 로컬 대체 폰트, Lucide SVG, 다크/라이트 테마, 반응형 동의 페이지

## 미구현·제한

안경 **자동** 감지, 수동형 AI PAD, 내장 패스키, 완성된 로그인 인증, 자동 콜백, 서비스 ID를 유지하는 키 회전, 전체 생체정보 백업/복구, 자동 보유 기간 파기는 제공하지 않습니다. 안경을 벗었는지 확인하는 모델과 자세 분류의 실물 검증도 필요합니다. 삭제·재등록의 본인 재인증은 신뢰된 연동 백엔드가 수행해야 하며 Facesign 내부에서 재인증 증거를 검증하지 않습니다.

## 문서와 검증

- [설치·API·SDK·문제 해결](docs/API.md)
- [실제 테스트 결과와 미검증 항목](docs/VALIDATION.md)
- [정식 전환 기준](docs/RELEASE-GATES.md)
- [모델/라이브러리 라이선스 검토](docs/LICENSES.md)
- [공식 사이트](https://facesign-server.vercel.app) · [개발문서](https://facesign-server.vercel.app/devdocs)

```powershell
.\START.cmd --install-only
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

테스트의 일부는 프로토콜·트랜잭션 검증을 위해 특징 추출기를 대체합니다. 실제 모델 스모크 테스트 및 실제 Windows 프로세스/TLS 테스트와 구분하며, 이를 생체인증 정확도 또는 위조 탐지 성능으로 보고하지 않습니다. 운영자의 실제 얼굴 영상을 테스트나 저장소에 포함하지 않습니다.

Vercel은 기존 `facesign-server` 프로젝트에서 `website/` 정적 사이트만 제공합니다. Windows 생체정보 서버는 Vercel에 올라가지 않습니다.
