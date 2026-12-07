# 화장실청소하는청년 — 청소 서비스 예약 운영관리 시스템

> **라이브 테스트 사이트 (PythonAnywhere)**: https://taboo03.pythonanywhere.com/

소프트웨어공학 1조 설계 문서(요구분석명세서, 유스케이스 명세서, 클래스 다이어그램)를 기반으로 구현한 **Python Flask + SQLite** 기반의 청소 서비스 예약·운영 통합 웹 시스템입니다.

---

## 주요 기능

- **고객용 사이트 (비회원)**
  - 휴대전화 본인인증 및 30분 세션 유지 (예약 폼 입력 중 인증 시 입력 내용 유지) (`UC-20`)
  - 카카오 우편번호 검색 API(`t1.kakaocdn.net`) + 상세 주소 입력, 실시간 잔여 수용 건수 조회, 작업 전 사진 필수 첨부, 동시성 제어 예약 신청 (`UC-01`)
  - 본인 예약 조회 및 취소(영구 삭제 금지, 결제 완료 건 `환불 대기` 자동 전환, 수용량 복구) (`UC-02`, `UC-03`)
  - 청소 완료 전·후 사진 비교, 관리자 안내사항 확인, 리뷰 등록·수정·삭제 (`UC-04`, `UC-05`)
  - 외부 상담 채널(오픈채팅) 연결 (`UC-06`)
- **관리자용 사이트**
  - 통합 직원 로그인(`/login`) 및 권한 분리 (`UC-07`)
  - 운영 현황 대시보드(오늘 예약, 확정 대기, 작업 완료, 오늘 매출) (`UC-08`)
  - 예약 상세/수정/취소, 예약 확정(최종 금액 + 배정 가능 작업자 검증 + 중복 배정 차단) (`UC-09`, `UC-10`)
  - 카카오톡 알림톡 발송 및 실패 시 SMS 자동 대체 발송 + 이력 기록 (`UC-21`)
  - **월간 일정 캘린더**, 날짜별 영업시간·간격·수동 차단·일정 삭제(기존 예약 충돌 방지), 작업자 통합 일정표 및 **작업자 불가 일정 등록·수정·삭제** (`UC-11`)
  - 작업자 계정 등록·비밀번호 변경·활성/비활성·삭제(과거 담당자명 영구 보존) (`UC-12`)
  - 결제 상태 관리(`미결제`/`결제 완료`/`환불 대기`/`환불 완료`), 운영 지출 관리, 기간별 통계 (`UC-13 ~ UC-15`)
  - 리뷰 공식 답변, **리뷰 및 관리자 답변 비공개/공개 전환**, 규정 위반 삭제 및 처리 이력(`ReviewActionLog`) 영구 보존 (`UC-16`)
- **작업자용 사이트**
  - 활성 계정 검증 로그인, 본인 비밀번호 변경, 배정 일정 요약·상태 필터(`전체`/`진행 예정`/`완료`) (`UC-17`, `UC-18`)
  - 작업 전 사진 확인, 작업 후 사진 필수 등록 및 완료 처리(완료 후 사진 보완 및 **현장 특이사항 수정** 지원) (`UC-19`)
  - 작업 불가 일정 등록·수정·삭제(확정 배정 예약 충돌 차단, 고객 예약 가능 시간대 즉시 반영) (`UC-22`)

---

## 기술 스택

- **Backend**: Python 3.10+, Flask 3.x, SQLite (`BEGIN IMMEDIATE` 트랜잭션 동시성 제어, NFS 호환 `DELETE` 저널 모드)
- **Frontend**: HTML5, CSS3 (PC·모바일 반응형, 한국어 UI), Vanilla JavaScript, 카카오 우편번호 API
- **Security**: Werkzeug 비밀번호 단방향 해시, 인증번호 HMAC-SHA256 상수 시간 비교, 휴대전화 번호 대칭 암호화 + 검색용 해시, SVG 업로드 차단 및 XSS 이스케이프
- **Testing**: `pytest` (21개 자동화 테스트 스위트)

---

## 실행 방법

### 1. Windows (PowerShell / CMD)
```powershell
git clone https://github.com/Taboo03/software-engineering-project.git
cd software-engineering-project

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# SQLite DB 생성 및 시연용 데이터 적재
python init_db.py --reset

# 서버 실행 (http://127.0.0.1:5001)
python app.py
```

### 2. macOS / Linux
```bash
git clone https://github.com/Taboo03/software-engineering-project.git
cd software-engineering-project

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# SQLite DB 생성 및 시연용 데이터 적재
python init_db.py --reset

# 서버 실행 (http://127.0.0.1:5001)
python app.py
```

> **인증번호 화면 안내(시연용)**: 실제 SMS 연동 전이라 인증번호를 화면에 띄워야 시연이 가능합니다. 이 안내는 보안상 기본 비활성화되어 있으므로, 시연 환경에서만 환경변수 `SHOW_DEMO_AUTH_CODE=1`을 설정하세요. (PythonAnywhere: WSGI 파일에서 `os.environ["SHOW_DEMO_AUTH_CODE"] = "1"`) 운영 환경에서는 `FLASK_SECRET_KEY`, `APP_ENC_KEY`도 반드시 별도 값으로 지정하세요.

### 3. 자동화 테스트 실행
```bash
pytest -v
```

---

## 시연용 계정 및 초기 데이터

`python init_db.py --reset` 실행 시 아래 계정과 가상 데이터(향후 14일 영업 일정, 예약 5건, 리뷰 2건, 알림 이력 3건, 지출 3건)가 자동 생성됩니다.

| 역할 | 로그인 경로 | 아이디 / 번호 | 비밀번호 / 비고 |
| --- | --- | --- | --- |
| **관리자 (Root)** | `/login` (또는 `/admin/login`) | `admin` | `admin1234` |
| **작업자 (활성)** | `/login` (또는 `/worker/login`) | `worker1` (홍길동), `worker2` (김청소) | `worker1234` |
| **작업자 (비활성)** | `/login` (또는 `/worker/login`) | `worker3` (이휴직) | `worker1234` (로그인 차단 테스트용) |
| **고객 (샘플 보유)** | `/reserve`, `/reservations`, `/results` | `010-1234-5678` | 인증번호 요청 시 화면에 테스트 코드 안내 |

---

## 프로젝트 구조

```text
├── app.py                     # Flask 메인 앱 (고객 라우트, 통합 로그인, 블루프린트 등록)
├── database.py                # SQLite 연결, WAL/FK 설정, 시스템 설정 헬퍼
├── schema.sql                 # 13개 도메인 테이블 + system_settings DDL
├── init_db.py                 # DB 생성 및 시연용 계정·데이터 시딩 스크립트
├── security.py                # 비밀번호/인증번호 해시, 휴대전화 암호화/복호화
├── export_static.py           # GitHub Pages 정적 디자인 내보내기 스크립트
├── routes/
│   ├── admin_api.py           # 관리자 REST API (UC-09 ~ UC-16, UC-21)
│   └── worker_api.py          # 작업자 REST API (UC-18, UC-19, UC-22)
├── services/
│   ├── auth.py                # 권한 데코레이터 & 휴대전화 30분 인증 세션 (UC-20)
│   ├── schedule.py            # 영업시간·차단·작업자 가용성·잔여 수용 건수 계산 엔진
│   ├── external.py            # 모의 SMS 인증 및 알림톡→SMS 자동 대체 어댑터 (UC-21)
│   └── uploads.py             # 작업 전/후 사진 확장자 검증 및 저장
├── templates/                 # 고객·관리자·작업자·통합 로그인 HTML 템플릿
├── static/                    # 공통 CSS, 고객/관리자/작업자 JS, 업로드 이미지
├── tests/                     # pytest 자동화 테스트 (21개 테스트 케이스)
└── docs/                      # 설계 PDF 및 최종 제출 산출물 문서
```

---

## 최종 산출물 문서

- [유스케이스별 구현 추적표](docs/UC_TRACEABILITY.md)
- [기능 검증 결과표](docs/VERIFICATION_REPORT.md)
- [설계 변경 및 오류·수정 이력](docs/CHANGE_AND_ISSUE_LOG.md)
- [시연 영상 촬영 순서](docs/DEMO_SCRIPT.md)
- [포트폴리오 작성용 기술 문서](docs/PORTFOLIO_TECH_DOC.md)

---

## 보안 수정 내역 (PR #1, 2026-12-07)

보안 점검에서 발견된 문제 3가지와 보완 사항 1가지를 수정했습니다. 수정 후 `pytest` 21개(회귀 테스트 2개 추가)가 모두 통과합니다.

### 1. 관리자 화면 저장형 XSS 차단 — `static/js/admin.js`

- **문제**: 고객이 입력한 이름·주소·요청사항이 관리자 예약 상세 화면에 `innerHTML`로 그대로 삽입되었습니다. 요청사항에 `<img src=x onerror=...>` 같은 값을 넣으면, 관리자가 예약을 여는 순간 관리자 권한으로 스크립트가 실행될 수 있었습니다.
- **수정**: 파일 맨 위에 HTML 이스케이프 함수 `esc()`를 추가하고, 사용자 입력값을 화면에 넣기 전에 항상 `esc()`를 거치도록 했습니다.

```js
// 추가된 함수: <, >, &, ", ' 를 HTML 엔티티로 바꿔 태그로 해석되지 않게 함
function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// 수정 전
`<strong>${r.customer_name}</strong> ... 요청사항: ${r.customer_request || '없음'}`
// 수정 후
`<strong>${esc(r.customer_name)}</strong> ... 요청사항: ${esc(r.customer_request || '없음')}`
```

- **적용 위치**: 예약 상세(고객명·전화번호·주소·화장실 수·요청사항·작업 특이사항·사진 경로), 수동 차단 사유, 작업자 불가 일정 사유(수정 버튼의 `onclick` 인자 포함), 작업자 이름.

### 2. SVG 업로드 차단 — `services/uploads.py`

- **문제**: SVG 파일은 내부에 `<script>`나 `onload` 같은 스크립트를 넣을 수 있습니다. 업로드된 파일이 같은 도메인의 `/static/uploads/`에서 그대로 열리기 때문에 1번과 같은 XSS 경로가 될 수 있었습니다. (오류 문구에도 SVG가 빠져 있어 의도치 않게 허용된 상태였습니다.)
- **수정**: 허용 확장자 목록에서 `.svg`를 제거했습니다.

```python
# 수정 전
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}
# 수정 후
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
```

### 3. 인증번호 응답 노출 제어 — `services/auth.py`, `app.py`

- **문제**: 인증번호 요청 API(`/api/auth/request-code`)가 실제 인증번호(`demo_code`)를 항상 응답에 담아 보냈습니다. 누구나 남의 휴대전화 번호로 인증을 통과해 그 번호의 예약을 조회·취소할 수 있었습니다.
- **수정**: `SHOW_DEMO_AUTH_CODE` 설정이 켜져 있을 때만 `demo_code`를 응답에 포함합니다. 기본값은 꺼짐이고, 테스트(`TESTING=True`)에서는 자동으로 켜집니다.

```python
# app.py: 환경변수로 설정 (기본 비활성화)
app.config["SHOW_DEMO_AUTH_CODE"] = os.environ.get(
    "SHOW_DEMO_AUTH_CODE", "0"
).lower() in ("1", "true", "yes")

# services/auth.py: 설정이 켜진 경우에만 응답에 인증번호 포함
if current_app.config.get("SHOW_DEMO_AUTH_CODE"):
    result["demo_code"] = code
```

- **시연 시 주의**: 실제 SMS 연동 전이므로, 시연 환경(PythonAnywhere)에서는 WSGI 파일에 `os.environ["SHOW_DEMO_AUTH_CODE"] = "1"`을 추가하고 Reload 해야 화면에 인증번호가 표시됩니다.

### 4. 인증번호 비교 방식 보완 — `services/auth.py`

- **수정**: 인증번호 해시 비교를 `!=`에서 `hmac.compare_digest()`로 바꿨습니다. 일반 문자열 비교는 앞에서부터 다른 글자를 만나는 순간 멈추므로, 응답 시간 차이로 값을 추측하는 타이밍 공격에 쓰일 수 있습니다. `compare_digest()`는 항상 같은 시간이 걸립니다.

```python
# 수정 전
if expected_hash != row["auth_code_hash"]:
# 수정 후
if not hmac.compare_digest(expected_hash, row["auth_code_hash"]):
```

### 추가된 테스트 — `tests/test_db_and_auth.py`

| 테스트 | 검증 내용 |
| --- | --- |
| `test_demo_code_hidden_unless_enabled` | 설정을 끄면 인증번호 요청 응답에 `demo_code`가 없어야 함 |
| `test_svg_upload_rejected` | `.svg` 파일 업로드 시 `ValueError`로 거부되어야 함 |

### 남은 개선 과제

- 인증번호 입력 실패 횟수 제한 (현재 3분 안에는 무제한 시도 가능)
- 운영 환경에서 `FLASK_SECRET_KEY`, `APP_ENC_KEY`를 코드 기본값이 아닌 별도 값으로 지정
- 실제 SMS 연동 후 `SHOW_DEMO_AUTH_CODE` 비활성화
