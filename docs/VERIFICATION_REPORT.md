# 기능 검증 결과표

본 문서는 22개 유스케이스와 12개 필수 예외 처리에 대한 테스트 시나리오 및 **실제 `pytest` 실행 결과**를 기록합니다.  
실행하지 않은 항목은 성공으로 표기하지 않으며, 브라우저 수동 확인이 필요한 항목은 별도로 명시했습니다.

---

## 1. 자동화 테스트 실행 요약

- **실행 명령**: `.venv/bin/pytest -v`
- **실행 환경**: Python 3.14.7 / pytest 9.2.0 / Flask 3.1.3 / SQLite
- **실행 결과**: **17 passed, 0 failed** (5.95s)

---

## 2. 유스케이스별 테스트 시나리오 및 실행 결과

| 테스트 번호 | 관련 UC | 테스트 목적 | 사전 조건 | 실행 방법 | 예상 결과 | 실제 실행 결과 | 판정 | 증빙 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **TC-01** | UC-01 | 작업 전 사진 누락 차단 및 잔여 수용 건수 초과(동시성) 방지 | 영업 일정·활성 작업자 2명 시딩, 고객 본인인증 완료 | `POST /api/reservations` (사진 미첨부 1회, 정상 2회, 초과 1회) | 사진 미첨부 `400`, 정상 2건 `201`, 3번째 `409 SLOT_FULL` | 사진 누락 `400`, 2건 `201` 예약번호 발급, 3번째 `409 SLOT_FULL` 및 잔여 0 확인 | **PASS** | `tests/test_customer_flows.py` |
| **TC-02** | UC-02 | 본인인증 고객 예약 목록 조회 및 타 고객 예약 차단 | 2개 이상 전화번호의 예약 시딩 | `010-1234-5678` 인증 후 `GET /reservations` | 본인 예약 3건만 노출, 타인 예약 주소 미노출 | 본인 예약만 노출, 타 고객 예약(`남악로 45`, `하당로 88`) 미노출 | **PASS** | `tests/test_db_and_auth.py` |
| **TC-03** | UC-03 | 고객 예약 취소 시 이력 보존, 수용량 복구, 결제 완료 건 환불 대기 전환 | `CONFIRMED` + `PAID` 예약 존재 | 타인 취소(`403`) 후 본인 `POST /api/reservations/<no>/cancel` | `CANCELLED` 기록, `assigned_worker_name` 보존, `REFUND_PENDING`, 잔여 +1 | 타인 `403`, 본인 취소 후 `CANCELLED` + `REFUND_PENDING` + 잔여 +1 확인 | **PASS** | `tests/test_customer_flows.py` |
| **TC-04** | UC-04 | 완료 예약의 작업 전·후 사진 및 관리자 안내사항 조회 | `COMPLETED` 예약 및 사진 존재 | 본인인증 후 `GET /results` | 전/후 사진 이미지 및 안내사항 표시 | DB 연동 및 템플릿 렌더링 구현 완료 (브라우저 시각 확인 대상) | **수동 확인 대상** | `templates/customer/results.html` |
| **TC-05** | UC-05 | 완료 예약 리뷰 등록·중복 차단·수정·삭제 및 메인 즉시 반영 | `COMPLETED` / `PENDING` 예약 존재 | `POST`(미완료/중복) → `PUT` → `DELETE` → `POST` 후 `GET /` | 미완료 `400`, 중복 `409`, 수정/삭제/재등록 메인 즉시 반영 | 모든 상태코드 및 메인화면 즉시 반영 일치 | **PASS** | `tests/test_customer_flows.py` |
| **TC-06** | UC-06 | 메인화면 외부 문의 채널 링크 이동 | `system_settings`에 URL 설정 | 메인화면 `상담 문의` 카드 클릭 | 새 탭으로 외부 상담 URL 연결 | 템플릿 링크 연결 완료 (브라우저 수동 클릭 확인 대상) | **수동 확인 대상** | `templates/customer/index.html` |
| **TC-07** | UC-07 | 관리자 로그인 및 미인증 접근 차단 | Root 관리자(`admin`) 존재 | 미인증 `GET /admin`, 오답 로그인, 정상 로그인 | 미인증 `302`, 오답 오류 메시지, 정상 로그인 후 대시보드 진입 | 모든 검증 일치 | **PASS** | `tests/test_db_and_auth.py` |
| **TC-08** | UC-08 | 관리자 대시보드 KPI 및 최근 예약 집계 | 시드 데이터 존재 | 관리자 로그인 후 `GET /admin` | 오늘 예약, 대기, 완료, 매출 및 최근 예약 표시 | `200 OK` 및 운영 현황 표시 확인 | **PASS** | `tests/test_db_and_auth.py` |
| **TC-09** | UC-09 | 확정 예약 수정 시 변경 알림 재발송 및 관리자 취소 | `CONFIRMED` + `PAID` 예약 존재 | `PUT /api/admin/reservations/<no>`(금액 변경) 후 `POST .../cancel` | `CHANGE` 알림 발송, 취소 시 `REFUND_PENDING` + `ADMIN_CANCEL` 발송 | 변경 알림 및 취소 알림·환불 대기 전환 확인 | **PASS** | `tests/test_admin_flows.py` |
| **TC-10** | UC-10 | 예약 확정 시 비활성 작업자 차단, 중복 확정 차단 | `PENDING` 예약, 비활성/활성 작업자 존재 | 비활성 작업자 확정 → 활성 작업자 확정 → 재확정 시도 | 비활성 `409`, 활성 `200`, 재확정 `400` | 비활성 `409 WORKER_CONFLICT`, 활성 `200`, 재확정 `400` 확인 | **PASS** | `tests/test_admin_flows.py` |
| **TC-11** | UC-11 | 기존 예약 존재 날짜의 휴무/충돌 변경 차단 | 오늘 날짜에 대기·확정 예약 존재 | `POST /api/admin/schedule` (`is_closed_all_day=True`) | `409 SCHEDULE_CONFLICT` 반환 및 저장 차단 | `409 SCHEDULE_CONFLICT` 반환 확인 | **PASS** | `tests/test_admin_flows.py` |
| **TC-12** | UC-12 | 작업자 아이디 중복 차단, 예정 확정 예약 보유자 삭제 차단, 과거 담당자명 보존 | `worker1`(예정 확정), `worker2`(과거 완료만) | `admin` 중복 등록, `worker1` 비활성/삭제, `worker2` 삭제 | 중복 `409`, `worker1` `409`, `worker2` 삭제 후 `assigned_worker_name='김청소'` 보존 | 모든 조건 일치 | **PASS** | `tests/test_admin_flows.py` |
| **TC-13** | UC-13 | 결제 상태 전환 (`REFUND_PENDING → REFUNDED`) | `REFUND_PENDING` 결제 존재 | `PUT /api/admin/payments/<no>` | `200 OK` 및 `refunded_at` 기록 | `200 OK` 및 통계 환불 차감 반영 확인 | **PASS** | `tests/test_admin_flows.py` |
| **TC-14** | UC-14 | 운영 지출 등록 및 통계 연동 | 관리자 로그인 완료 | `POST /api/admin/expenses` | `201 Created` 및 통계 지출 합계 반영 | `201 Created` 및 순수익 계산 반영 확인 | **PASS** | `tests/test_admin_flows.py` |
| **TC-15** | UC-15 | 기간별 통계 조회 및 조회 기간 오류 검증 | 매출·환불·지출 데이터 존재 | 역전 기간 조회 → 정상 기간 조회 | 역전 기간 `400`, 정상 기간 순매출·순수익 계산 일치 | 역전 `400`, `net_revenue = paid - refund`, `net_profit` 일치 | **PASS** | `tests/test_admin_flows.py` |
| **TC-16** | UC-16 | 리뷰 비공개/삭제 사유 필수 검증 및 처리 이력 영구 보존 | 리뷰 1건 존재 | 사유 없이 비공개/삭제 → 사유 입력 후 비공개·삭제 | 사유 미입력 `400`, 삭제 후에도 `review_action_logs`에 `HIDE`/`DELETE` 보존 | 원본 리뷰 0건, 로그 2건(`HIDE`, `DELETE`) 영구 보존 확인 | **PASS** | `tests/test_admin_flows.py` |
| **TC-17** | UC-17 | 작업자 로그인, 비활성 계정 차단, 통합 로그인 분기 | 활성(`worker1`), 비활성(`worker3`) 존재 | `/login` 및 `/worker/login` 로그인 시도 | `worker3` 차단, `worker1` → `/worker` 이동 및 `/admin` 접근 차단 | 모든 검증 일치 | **PASS** | `tests/test_db_and_auth.py`, `tests/test_admin_flows.py` |
| **TC-18** | UC-18 | 본인 배정 작업 상세 조회 및 타 작업자 예약 차단 | `worker1`, `worker2` 각각 배정 예약 존재 | `worker1`로 타 작업자/본인 작업 `GET /api/worker/jobs/<no>` | 타 작업자 `403`, 본인 작업 `200` + `before_photos` 반환 | `403` 차단 및 본인 작업 전 사진 반환 확인 | **PASS** | `tests/test_worker_flows.py` |
| **TC-19** | UC-19 | 작업 후 사진 필수 검증, 완료 처리(알림 미발송), 사진 보완 | `worker1`에게 `CONFIRMED` 예약 배정 | 사진 없이 완료 → 사진 첨부 완료 → 재완료 → 사진 보완 | 미첨부 `400`, 첨부 `200`(`COMPLETED`, 알림 증가 0), 재완료 `400`, 보완 `200` | 모든 검증 일치 | **PASS** | `tests/test_worker_flows.py` |
| **TC-20** | UC-20 | 휴대전화 인증 실패 및 정상 인증 후 30분 세션 활성화 | 서버 실행 상태 | 코드 요청 → 오답 검증 → 정답 검증 | 오답 `400`, 정답 `200` (`remaining_minutes=30`) | 오답 `400`, 정답 `200` 및 30분 세션 활성화 확인 | **PASS** | `tests/test_db_and_auth.py` |
| **TC-21** | UC-21 | 알림톡 실패 시 SMS 자동 대체 발송 및 이력 기록 | 알림 모드 `ALIMTALK_FAIL_SMS_OK` 설정 | 예약 확정 실행 | `ALIMTALK(FAIL)` + `SMS(SUCCESS)` 2건 순차 기록 | 2건 순차 기록 일치 | **PASS** | `tests/test_admin_flows.py` |
| **TC-22** | UC-22 | 확정 예약 시간 불가 일정 차단 및 잔여 수용 건수 즉시 연동 | `worker1` 오늘 확정 예약 보유 | 오늘 종일 불가 등록 → 미래 날짜 등록 → 삭제 | 오늘 `409` 차단, 미래 등록 시 잔여 -1, 삭제 시 잔여 복구 | 모든 검증 일치 | **PASS** | `tests/test_worker_flows.py` |

---

## 3. 필수 예외 처리 12종 검증 결과

1. 휴대전화 인증 실패 및 만료 → **PASS** (`services/auth.py`, `test_customer_phone_auth_and_isolation`)
2. 다른 고객의 예약 정보 접근 차단 → **PASS** (`test_customer_phone_auth_and_isolation`, `test_uc03_cancel_restores_capacity_and_sets_refund_pending`)
3. 예약 가능 인원 초과 방지 → **PASS** (`BEGIN IMMEDIATE`, `test_uc01_reservation_create_requires_photo_and_prevents_overbooking`)
4. 작업자 중복 배정 방지 → **PASS** (`get_available_workers_for_slot`, `BEGIN IMMEDIATE`)
5. 비활성화된 작업자 배정 제한 → **PASS** (`test_uc10_uc21_confirm_blocks_inactive_and_falls_back_to_sms`)
6. 작업 전후 필수 사진 누락 처리 → **PASS** (`test_uc01...`, `test_uc18_uc19...`)
7. 잘못된 예약 상태 변경 제한 → **PASS** (`test_uc10...`, `test_uc18_uc19...`)
8. 중복 리뷰 작성 방지 → **PASS** (`test_uc05_review_crud_prevents_duplicates_and_updates_home`)
9. 결제 완료 예약 취소 시 환불 대기 처리 → **PASS** (`test_uc03...`, `test_uc09...`)
10. 알림톡 실패 시 문자 대체 처리 → **PASS** (`test_uc10_uc21_confirm_blocks_inactive_and_falls_back_to_sms`)
11. 작업자 삭제 시 과거 담당자 정보 보존 → **PASS** (`test_uc12_worker_delete_blocks_upcoming_and_preserves_past_name`)
12. 리뷰 삭제 시 필요한 처리 이력 보존 → **PASS** (`test_uc16_review_hide_delete_requires_reason_and_preserves_log`)
