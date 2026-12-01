# Polaris Facesign v0.3.0-alpha API

이 버전은 실험용입니다. 실제 YuNet/SFace 추론과 암호화된 등록을 지원하지만 **로그인 인증 성공을 반환하지 않습니다**. 수동형 AI 위조 탐지, 패스키, 안경 자동 감지는 미구현입니다. `accepted`, `ready`, `fid`, 얼굴 유사도는 로그인 허용 신호가 아닙니다.

## 설치 및 기존 데이터

1. Windows x64에서 ZIP을 별도 폴더에 풀어 주세요. 기존 설치를 갱신하실 때는 서버를 종료하고 `data` 폴더 전체를 안전하게 보존해 주세요. 새 코드만 덮어쓰고 기존 `data`를 삭제하지 마세요.
2. `START.cmd`를 실행해 주세요. 기존 Python 3.12 x64를 검색하고, 없으면 python.org의 서명된 3.12.10 설치 프로그램을 실행합니다. `.venv`에 Windows/CPython 3.12용 해시 고정 의존성을 설치합니다. 모델은 최초 실행에 약 39 MB를 다운로드합니다.
3. 관리자 계정이 없으면 `/consolemanager`를 자동으로 엽니다. 기존 계정과 정책 테이블은 추가 마이그레이션으로 유지합니다.
4. 관리자 콘솔에서 실제 운영자 정보와 동의서를 작성하고 API 키를 발급해 주세요. 시스템 트레이에서 콘솔 열기와 종료를 사용할 수 있습니다. 첫 실행 외에는 브라우저를 자동으로 열지 않습니다.
5. 설치만 검증하려면 `START.cmd --install-only`를 사용해 주세요.

기본 포트는 5828입니다. 충돌하면 5828~5928 또는 OS가 할당한 포트를 사용하고 `data/server.json`에 저장합니다. 동일 데이터 폴더의 중복 실행은 OS 파일 잠금으로 차단합니다. 비정상 종료 후에는 SQLite 무결성을 확인합니다. SQLite 트랜잭션은 작업 중단 시 미완료 변경을 롤백합니다. 프로세스 자동 재시작 서비스는 제공하지 않습니다.

## 신뢰 경계와 계정 연결

- API 키는 **연결 서비스의 백엔드에만** 보관해 주세요. `Authorization: Bearer fsk_...`를 사용합니다. 브라우저, 앱 공개 코드, URL에 API 키를 넣지 마세요.
- `account`는 백엔드에서 이미 로그인한 세션으로부터 결정한 불투명 계정 ID여야 합니다. 사용자가 전달한 임의 계정이나 FID를 그대로 신뢰하지 마세요. 허용 문자는 영문자, 숫자, `_ . : @ -`이며 128자 이내입니다. 이메일 등 개인정보 대신 내부 ID를 권장합니다.
- 키 ID는 서비스 격리 단위입니다. 다른 키의 프로필·결과를 읽거나 수정할 수 없습니다. 이 버전은 키 교체 시 서비스 ID를 유지하는 회전 기능을 제공하지 않습니다. 키 폐기 후 기존 프로필 삭제는 로컬 관리자가 처리할 수 있습니다.
- 삭제·재등록 전 연결 서비스가 계정 비밀번호나 패스키 등으로 **최근 본인 재인증**을 수행해야 합니다. Facesign의 관리 grant는 이 신뢰된 백엔드가 보내는 승인입니다. Facesign 내부에서 패스키나 재인증 증거를 검증하는 기능은 아직 없습니다. 이 연동 조건을 충족하지 않는 서비스에서 관리 grant를 발급하지 마세요.
- FID는 무작위 프로필 ID이며 비밀번호나 인증 토큰이 아닙니다. 동의 없는 1:N 검색 API는 없습니다.

## API 키 권한

| 권한 | 허용 범위 |
|---|---|
| `register` | 새 계정 등록 요청 및 결과 교환 |
| `authenticate` | 계정에 연결된 1:1 비교 세션 및 결과 교환 |
| `manage` | 본인 재인증 후 삭제·재등록 grant, 요청 및 결과 교환 |

키의 원문은 발급 시 한 번만 표시하고 DB에는 SHA-256을 저장합니다. 폐기하면 해당 키의 진행 세션·결과·grant도 제거합니다. 관리자 콘솔은 루프백에서만 접속할 수 있고, Argon2 비밀번호, 1시간 세션, HttpOnly/SameSite 쿠키, POST Origin 검사, 요청 제한을 사용합니다.

## 서버에서 세션 생성

`POST /v1/{operation}/request`

`operation`: `register`, `reregister`, `delete`, `authenticate`.

```json
{"account":"user_123"}
```

등록 외 요청에는 기존 `fid`가 필요합니다. 삭제·재등록에는 추가로 `grant`가 필요합니다.

```json
{"account":"user_123","fid":"fs_...","grant":"..."}
```

```json
{
  "session_url":"http://127.0.0.1:5828/flow#...",
  "session_token":"...",
  "expires_in":600,
  "assurance":"experimental",
  "authentication_available":false
}
```

사용자를 `session_url`로 이동시켜 주세요. 토큰은 URL fragment로 전달되어 HTTP 접근 로그에 포함되지 않으며, 페이지가 시작되면 주소창에서도 제거됩니다. 새로고침하면 처음 발급받은 링크를 다시 열어야 하며, 동의 후의 페이지 재개는 지원하지 않습니다. 세션 토큰은 10분 동안만 유효한 민감한 capability이므로 안전하게 전달해 주세요. 외부 사이트로 자동 리디렉션하거나 FID를 URL에 넣는 기능은 없습니다.

### 관리 작업 승인

계정 재인증 완료 후 `manage` 키로 `POST /v1/management-grants`를 호출해 주세요.

```json
{"account":"user_123","fid":"fs_..."}
```

응답의 `grant`는 120초 동안 한 번만 사용할 수 있고 해당 서비스·계정·FID에 묶입니다. grant를 이용해 삭제 또는 재등록 세션을 생성해 주세요. 삭제 페이지에서는 카메라를 켜지 않으며 최종 확인이 필요합니다. 재등록은 다시 동의하고 전체 촬영을 완료해야 합니다. 원본 프로필은 완료 트랜잭션 전까지 유지되며, 취소·품질 실패·충돌 시 교체되지 않습니다. 성공적으로 교체하면 FID를 유지하고 revision만 증가합니다.

## 브라우저 전용 API

아래 API에는 API 키 대신 `Authorization: Bearer {session_token}`을 사용합니다. 변경 요청은 Facesign 페이지와 정확히 일치하는 Origin이 필요합니다. 다른 출처에 대한 CORS 허용은 제공하지 않습니다.

| 경로 | 입력 및 동작 |
|---|---|
| `GET /v1/flow` | 작업, 동의서 본문·버전, 만료 시각 확인 |
| `POST /v1/flow/consent` | `{"version":1,"accepted":true,"glasses":false}`. 최신 버전에 명시적으로 동의해야 합니다. |
| `POST /v1/flow/frame` | `{"image":"JPEG 또는 PNG 원본의 base64","sequence":0}`. data URL 접두사를 제외해 주세요. |
| `POST /v1/flow/complete` | `{"confirmed":true}`. 등록·재등록은 모든 샘플이 필요하고 삭제는 최종 확인이 필요합니다. |
| `POST /v1/flow/cancel` | `{}`. 임시 특징을 제거하고 기존 프로필을 유지합니다. |

서버가 동의를 저장한 **후에만** 브라우저가 카메라 권한을 요청합니다. 서버도 동의 확인 전에 이미지를 디코딩하거나 특징을 추출하지 않습니다. 촬영 중 정책이 바뀌면 새 세션에서 다시 동의해야 합니다.

정면 → 위 → 오른쪽 위 → 오른쪽 → 오른쪽 아래 → 아래 → 왼쪽 아래 → 왼쪽 → 왼쪽 위 순으로 촬영합니다. 현재는 각 방향의 촬영 버튼을 누르는 방식입니다. 서버가 검출한 방향이 목표와 일치해야 진행됩니다. 완료 진행선은 파란색에서 길어진 녹색으로 바뀌며 유지됩니다. 안경을 직접 선택한 경우 같은 9방향을 안경 없이 추가 촬영합니다. 자동 안경 감지와 실물 자세 정확도 검증은 아직 없습니다.

품질 조건: 단일 얼굴, 얼굴 영역 최소 100px, 전체 얼굴이 화면 내부에 위치, 밝기·선명도·눈 수평 조건, 유효한 128차원 특징, 샘플 간 일관성입니다. 자세 분류는 5개 랜드마크의 상대 위치를 이용한 **실험적 휴리스틱**입니다. 기준값은 대상 환경에서 보정되지 않았습니다.

JPEG/PNG는 160~1920 × 160~1080px, base64 문자열은 최대 2,800,000자입니다. 일반 요청 본문은 32KB, 이미지 요청은 3MB로 제한합니다. 0부터 시작하는 sequence를 사용하고 응답의 다음 sequence를 따라 주세요. 동일 인코딩 프레임 재전송, 순서 역행, 0.3초보다 빠른 유효 프레임을 거절합니다. 이것만으로 재촬영·가상 카메라·재인코딩 위조를 방지할 수는 없습니다.

## 일회용 결과 교환

완료 응답에는 FID 대신 **60초 동안 유효한 일회용 code**가 있습니다. 전용 페이지는 코드를 표시합니다. 현재 연결 서비스로의 자동 콜백/자동 코드 전달은 제공하지 않으므로 사용자가 코드를 전달하거나 직접 만든 동일 출처 화면에서 완료 응답을 안전하게 연결해 주세요.

연결 서비스 백엔드가 같은 키로 `POST /v1/{operation}/result`를 호출합니다.

```json
{"code":"..."}
```

```json
{"fid":"fs_...","operation":"register","authenticated":false}
```

작업·서비스가 일치할 때만 원자적으로 소비되며 중복 호출은 410입니다. 등록이 완료되었다는 사실을 로그인 성공으로 처리하지 마세요.

## Image 및 WebSocket Live 비교

인증 세션을 만든 후 사용자 동의를 받아 주세요.

- `POST /v1/authenticate/image`: frame과 같은 형식입니다. 실제 등록 특징과 비교하고 품질 저하·불일치를 거절합니다. 응답은 `assurance: comparison_only`, `authenticated: false`입니다.
- `WS(S) /v1/authenticate/live`: 동일 출처에서 연결하고 첫 JSON 메시지로 `{"token":"..."}`을 전달합니다. 이후 frame JSON을 전송합니다. Origin·세션·동의·계정·sequence를 검사합니다. 무작위 `left`, `right`, `up` 중 한 방향만 요구하며 눈 깜빡임·입 벌리기는 요구하지 않습니다.
- 라이브 경로는 최소 프레임 수와 서버 수신 시각, 3초 초과 단절, 단일 인물 특징 일관성, 요청 방향을 검사합니다. 수동형 AI PAD가 없으므로 방향을 완료하더라도 `PAD_NOT_VALIDATED`이며 인증은 거절됩니다.
- 이미지/일반 frame API의 실험 결과도 인증 완료 endpoint를 통해 성공으로 바뀌지 않습니다. 이 버전에 인증 제한을 해제하는 설정은 없습니다.
- WebSocket 첫 메시지/다음 프레임 대기 시간은 10초, 세션별 최대 프레임은 180개입니다. 브라우저 기본 촬영 UI는 HTTP frame 경로를 사용하며 SDK에서 Live 연결을 사용할 수 있습니다.

## JavaScript SDK 예시

### 연결 서비스 백엔드 (Node.js)

```js
import { FacesignServer } from './sdk/server.mjs';
const facesign = new FacesignServer(process.env.FACESIGN_URL, process.env.FACESIGN_API_KEY);
// accountId는 검증된 로그인 세션에서 가져오세요.
const session = await facesign.request('register', accountId);
// 사용자에게 session.session_url을 전달하세요.
// 전용 페이지에서 반환받은 code는 백엔드에서 교환하세요.
const result = await facesign.exchange('register', code);
// result.fid를 해당 계정에 연결하세요. 로그인 성공으로 처리하지 마세요.
```

### Facesign의 동일 출처 페이지

```js
import { FacesignSession } from '/sdk/facesign.js';
const session = new FacesignSession(location.origin, sessionToken);
const info = await session.info();
// 실제 동의서를 표시하고 사용자가 동의한 뒤에만 호출하세요.
await session.consent(info.policy_version);
// 이 이후에만 getUserMedia를 호출하세요.
const socket = session.live(message => {
  // authenticated:false이며 로그인 허용에 사용하지 마세요.
  console.log(message.code ?? message.next_direction);
});
// 서버의 challenge 메시지를 받은 뒤 frame과 sequence를 전송하세요.
// socket.send(JSON.stringify({image: jpegBase64, sequence: 0}));
```

## HTTPS / WSS

기본값은 루프백 HTTP입니다. 외부 연결은 유효한 인증서와 호스트를 직접 설정해야 합니다.

```powershell
$env:FACESIGN_BIND = '0.0.0.0'
$env:FACESIGN_HOSTS = 'facesign.example.com'
$env:FACESIGN_TLS_CERT = 'C:\certs\fullchain.pem'
$env:FACESIGN_TLS_KEY = 'C:\certs\privkey.pem'
.\START.cmd
```

위 도메인은 예시이며 운영자가 소유한 실제 도메인과 인증서로 바꿔 주세요. 관리자 콘솔은 여전히 서버 PC의 루프백 연결만 허용합니다. 프록시 전달 헤더는 신뢰하지 않습니다. 공인 인증서 발급·갱신, 방화벽 공개, DNS, 역방향 프록시 자동 설정은 포함하지 않습니다. 루프백의 자체 서명 인증서로 TLS 통신은 테스트했으나 공인 도메인의 외부 네트워크 운용은 별도 검증이 필요합니다. 루프백 WSS 연결과 잘못된 세션 거절은 실제 테스트했습니다.

## 저장 · 백업 · 복구

- 얼굴 원본 파일은 저장하지 않습니다. 프레임은 프로세스 메모리에서 처리하고 폐기합니다. 메모리 덤프·OS 페이지파일의 물리적 삭제까지 보장하지는 않습니다.
- 프로필·미완료 샘플은 AES-256-GCM으로 암호화하고 FID/세션을 AAD로 결합합니다. Windows에서는 마스터 키를 해당 Windows 사용자 계정의 DPAPI로 보호합니다. 같은 계정 권한의 악성 프로그램이나 관리자 침해까지 막지는 못합니다.
- 만료 세션은 시작 시 및 30초마다 정리합니다. 완료·취소 시 임시 특징을 제거합니다. 삭제 시 관련 세션·결과·동의를 함께 처리하며 SQLite secure_delete를 사용합니다. SSD/백업의 물리적 완전 삭제를 보장하지 않습니다.
- 콘솔의 `.fsb` 백업은 scrypt와 AES-GCM으로 암호화한 **설정 백업**입니다. 관리자·정책·철회 기록·감사 로그를 보존하되 생체 프로필·세션·grant는 제외하고 API 키를 폐기 상태로 저장합니다. 전체 생체 데이터 복구는 미구현입니다. 과거 백업으로 철회된 생체정보를 되살리지 않도록 의도적으로 제한했습니다.
- `RESTORE.cmd`는 서버가 꺼졌을 때만 실행해 주세요. 잘못된 비밀번호·변조·불완전한 DB는 기존 파일을 교체하기 전에 거절합니다. 복구는 현재 설정을 교체하므로 먼저 필요한 설정 백업을 보존해 주세요. 복구 뒤 새 API 키와 새 동의·등록이 필요합니다.
- 기록 보유 기간은 정책 입력만 지원하며 자동 보유 기간 파기 스케줄은 없습니다. 운영자가 실제 정책에 맞게 관리해야 합니다.

## 오류 해결

| 상태/코드 | 조치 |
|---|---|
| 401 `API_KEY_INVALID` | 키·폐기 여부를 확인해 주세요. |
| 403 `SCOPE_REQUIRED` / `REAUTH_REQUIRED` | 권한 또는 연결 서비스의 최근 본인 재인증을 확인해 주세요. |
| 403 `CONSENT_REQUIRED` | 동의 전 카메라를 켜지 말고 동의 절차를 완료해 주세요. |
| 409 `POLICY_CHANGED` | 새 요청을 만들고 최신 동의서를 확인해 주세요. |
| 409 `SEQUENCE_REJECTED` / `REPLAY_REJECTED` | 이전 프레임을 반복하지 말고 서버 응답의 순번을 사용해 주세요. |
| 409 `PROFILE_CHANGED` | 다른 작업으로 프로필이 변경되었습니다. 요청을 새로 만들어 주세요. |
| 410 `SESSION_EXPIRED` / `RESULT_EXPIRED` | 만료 또는 이미 소비된 요청입니다. 새 세션을 시작해 주세요. |
| 413 | 이미지 해상도·요청 크기를 줄여 주세요. |
| 422 `QUALITY_REJECTED` | 한 분만 화면에 들어오도록 하고 조명·흔들림·얼굴 크기를 조정해 주세요. |
| 429 | 잠시 후 다시 시도해 주세요. IP 300회/분, 키 120회/분, frame 90회/분, 관리자 로그인 5회/분 제한입니다. |
| 503 `MODEL_UNAVAILABLE` | START.cmd를 다시 실행해 모델 해시 검사와 설치를 진행해 주세요. |
| 503 `PAD_NOT_VALIDATED` | 미구현 위조 탐지로 인한 의도적인 거절입니다. 다른 검증된 로그인 수단을 사용해 주세요. |

한글 경로에서도 모델을 메모리 버퍼로 불러옵니다. Python 설치 실패 시 `python-install.log`, 실행 오류는 `data/server.log`를 확인해 주세요. 조직 정책에 의해 PowerShell 실행이 차단되면 관리자에게 문의해 주세요. 로그에 API 키·세션 토큰·얼굴 영상을 추가하지 마세요.
