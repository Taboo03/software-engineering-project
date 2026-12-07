# 포트폴리오 기술 문서 — 화장실청소하는청년 (청소 서비스 예약 운영관리 시스템)

## 1. 프로젝트 개요
- **프로젝트명**: 청소 서비스 예약 운영관리 시스템 (`화장실청소하는청년`)
- **라이브 배포**: https://taboo03.pythonanywhere.com/
- **개발 목표**: 요구분석명세서 → 유스케이스 명세서(22개) → 클래스 다이어그램(13개 엔티티)으로 이어지는 소프트웨어공학 설계 산출물을 실제 동작하는 데이터베이스 연동 웹 애플리케이션으로 구현·배포·검증
- **핵심 가치**: 비회원 고객의 간편 예약 경험과 관리자의 수용량·작업자·정산·이력 무결성·보안을 동시에 만족

---

## 2. 시스템 아키텍처

```text
[Browser: PC / Mobile Responsive UI + 카카오 우편번호 API]
   ├── Customer UI  (/, /reserve, /reservations, /results)
   ├── Unified Auth (/login, /api/auth/*)
   ├── Admin UI     (/admin, /api/admin/*)
   └── Worker UI    (/worker, /api/worker/*)
          │
          ▼
[Flask Application Layer]
   ├── routes/admin_api.py   (UC-09 ~ UC-16, UC-21, 월간 캘린더, 불가일정 관리)
   ├── routes/worker_api.py  (UC-18, UC-19, UC-22, 특이사항 수정, 비밀번호 변경)
   └── services/
        ├── auth.py          (RBAC 데코레이터, 30분 휴대전화 인증 세션)
        ├── schedule.py      (영업시간·차단·작업자 가용성·잔여 수용 건수 엔진)
        ├── external.py      (SMS 인증 & 알림톡→SMS 자동 대체 어댑터)
        └── uploads.py       (이미지 확장자 검증, SVG 차단)
          │
          ▼
[SQLite Database — 13 Domain Tables + system_settings]
```

---

## 3. 핵심 기술 구현 포인트

### 3.1 동시성 제어 및 초과 예약·중복 배정 방지
- **문제**: 동일 날짜·시간대에 다수 고객이 동시에 예약 신청하거나, 관리자가 동일 작업자를 두 예약에 동시 배정할 경우 데이터 부정합(Overbooking / Double-assignment) 발생 가능.
- **해결**:
  - **`BEGIN IMMEDIATE` 트랜잭션**을 사용하여 쓰기 락을 선점한 뒤, 트랜잭션 내부에서 `잔여 수용 건수 = 근무 가능 작업자 수 - (대기 + 확정 예약 수)` 및 작업자 가용성을 재검증.
  - 충돌 시 `409 Conflict (SLOT_FULL / WORKER_CONFLICT)`를 반환하고, 프론트엔드에서는 고객이 이미 입력한 신청 정보(주소, 사진, 요청사항 등)를 유지한 채 최신 시간대 목록만 재조회하도록 UX 설계.

### 3.2 데이터 무결성 및 감사 이력 영구 보존
- **예약 취소 시 Soft-State 관리**: 취소된 예약을 `DELETE`하지 않고 `status = 'CANCELLED'`, `cancelled_by`, `cancelled_at`으로 기록하여 매출·취소율 통계와 감사 추적성 유지. 결제 완료 건 취소 시 `REFUND_PENDING` 자동 전환.
- **작업자 삭제 시 담당자명 보존**: `reservations.assigned_worker_id`는 `ON DELETE SET NULL`로 외래키 정합성을 유지하되, 확정 시점에 `assigned_worker_name`을 스냅샷으로 별도 저장하여 퇴사/삭제 이후에도 과거 작업 이력 보존.
- **리뷰 관리 감사 로그**: 규정 위반 리뷰 비공개/삭제 시 사유 입력을 강제하고 `review_action_logs` 테이블에 독립적으로 기록하여 원본 리뷰가 삭제되어도 처리 이력을 영구 보존. 관리자 답변(댓글)도 삭제 없이 `reply_is_hidden`으로 비공개 전환 지원.

### 3.3 보안 하드닝 (Security Hardening)
- **개인정보 암호화**: 고객 휴대전화 번호는 nonce + HMAC 무결성 태그 기반 암호화(`customer_phone_enc`)로 저장하며, 검색·격리 검증은 별도의 `customer_phone_hash` 인덱스를 사용.
- **인증 보안 (`UC-20`)**: 인증번호 6자리 해시 저장(3분 만료, 10분 내 5회 제한), `hmac.compare_digest` 상수 시간 비교 적용, `SHOW_DEMO_AUTH_CODE` 기본 OFF로 운영 환경 인증번호 노출 차단.
- **Stored XSS 방어**: 업로드 확장자에서 `.svg` 제거(`services/uploads.py`), 관리자 대시보드 동적 렌더링에 `esc()` HTML 이스케이프 적용(`static/js/admin.js`).
- **역할별 접근 제어**: 통합 로그인(`/login`)으로 진입점을 단순화하되, `@admin_required` / `@worker_required` 데코레이터로 관리자·작업자 권한과 URL 접근을 엄격히 분리.

### 3.4 외부 서비스 장애 대응 (Fallback Pattern)
- `services/external.py`에 어댑터 패턴을 적용하여 카카오톡 알림톡 발송 실패를 감지하는 즉시 SMS 발송으로 자동 대체 전환하고, 알림톡 실패 로그와 SMS 성공 로그를 각각 `notifications` 테이블에 기록.

### 3.5 클라우드 배포 트러블슈팅 사례 (PythonAnywhere + SQLite NFS)
- **이슈**: PythonAnywhere 배포 후 공유 네트워크 파일시스템(NFS) 환경에서 SQLite `PRAGMA journal_mode = WAL` 사용 시 `database is locked` 및 웹앱 Reload 타임아웃 발생.
- **해결**: NFS 환경과 호환되는 기본 `DELETE` 저널 모드로 전환(`database.py`)하고 `BEGIN IMMEDIATE` 트랜잭션 격리는 그대로 유지하여 데이터 정합성과 배포 안정성을 동시에 확보.

---

## 4. 품질 보증 및 테스트 전략
- **자동화 테스트 (`pytest`)**: 4개 테스트 스위트(`test_db_and_auth.py`, `test_customer_flows.py`, `test_admin_flows.py`, `test_worker_flows.py`)에 걸쳐 총 **21개 통합·보안 테스트**를 작성하고, 매 테스트마다 격리된 임시 SQLite DB(`tmp_path`)에서 실제 HTTP 요청·응답 및 DB 상태를 검증하여 **21/21 PASS** 달성.
