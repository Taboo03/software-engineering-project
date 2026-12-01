# 유스케이스별 구현 추적표 (UC-01 ~ UC-22)

첨부된 `최종_유스케이스다이어그램.pdf`에 정의된 **총 22개 유스케이스**의 실제 구현 코드, DB 테이블, 테스트 매핑 추적표입니다.

| UC ID | 유스케이스명 | 주 액터 | 구현 엔드포인트 / 화면 | 핵심 구현 파일 | 관련 DB 테이블 | 자동화 테스트 |
| --- | --- | --- | --- | --- | --- | --- |
| **UC-01** | 청소 예약 신청 | 고객 | `GET /reserve`, `GET /api/schedule/slots`, `POST /api/reservations` | `app.py`, `services/schedule.py`, `services/uploads.py`, `templates/customer/reserve.html` | `reservations`, `payments`, `work_photos`, `operating_schedules` | `test_uc01_reservation_create_requires_photo_and_prevents_overbooking` |
| **UC-02** | 청소 예약 내역 조회 | 고객 | `GET /reservations` | `app.py`, `templates/customer/reservations.html` | `reservations`, `payments`, `phone_auth_sessions` | `test_customer_phone_auth_and_isolation` |
| **UC-03** | 청소 예약 취소 | 고객 | `POST /api/reservations/<no>/cancel` | `app.py`, `static/js/app.js` | `reservations`, `payments` | `test_uc03_cancel_restores_capacity_and_sets_refund_pending` |
| **UC-04** | 청소 완료 결과 조회 | 고객 | `GET /results` | `app.py`, `templates/customer/results.html` | `reservations`, `work_photos`, `reviews` | `test_customer_phone_auth_and_isolation`, 수동 UI 확인 |
| **UC-05** | 리뷰 관리 (등록/수정/삭제) | 고객 | `POST/PUT/DELETE /api/reservations/<no>/review` | `app.py`, `templates/customer/results.html`, `static/js/app.js` | `reviews`, `reservations` | `test_uc05_review_crud_prevents_duplicates_and_updates_home` |
| **UC-06** | 외부 문의 채널 이동 | 고객 | 메인화면 `상담 문의` 카드 (`system_settings.inquiry_channel_url`) | `app.py`, `templates/customer/index.html` | `system_settings` | 수동 UI 확인 |
| **UC-07** | 관리자 로그인 | 관리자 | `GET/POST /login`, `GET/POST /admin/login`, `GET /admin/logout` | `app.py`, `services/auth.py`, `templates/staff_login.html`, `templates/admin/login.html` | `admins` | `test_admin_login_and_access_control`, `test_unified_staff_login_routing` |
| **UC-08** | 대시보드 조회 | 관리자 | `GET /admin` | `app.py`, `templates/admin/dashboard.html` | `reservations`, `payments` | `test_admin_login_and_access_control` |
| **UC-09** | 예약 정보 관리 (조회/수정/취소) | 관리자 | `GET/PUT /api/admin/reservations/<no>`, `POST /api/admin/reservations/<no>/cancel` | `routes/admin_api.py`, `static/js/admin.js` | `reservations`, `work_photos`, `payments`, `notifications` | `test_uc09_update_confirmed_resends_notification_and_admin_cancel` |
| **UC-10** | 예약 확정 | 관리자 | `POST /api/admin/reservations/<no>/confirm` | `routes/admin_api.py`, `services/schedule.py` | `reservations`, `payments`, `workers`, `notifications` | `test_uc10_uc21_confirm_blocks_inactive_and_falls_back_to_sms` |
| **UC-11** | 예약 일정 및 시간 관리 | 관리자 | `GET/POST /api/admin/schedule`, `POST/DELETE /api/admin/schedule/block` | `routes/admin_api.py`, `services/schedule.py` | `operating_schedules`, `blocked_time_slots`, `worker_unavailable_schedules` | `test_uc11_schedule_conflict_blocks_closing_booked_date` |
| **UC-12** | 작업자 계정 관리 | 관리자 | `POST /api/admin/workers`, `PUT/DELETE /api/admin/workers/<id>` | `routes/admin_api.py`, `static/js/admin.js` | `workers`, `reservations` | `test_uc12_worker_delete_blocks_upcoming_and_preserves_past_name` |
| **UC-13** | 결제 및 매출 관리 | 관리자 | `PUT /api/admin/payments/<no>` | `routes/admin_api.py`, `static/js/admin.js` | `payments` | `test_uc13_uc14_uc15_payment_expense_and_statistics` |
| **UC-14** | 운영 지출 관리 | 관리자 | `GET/POST /api/admin/expenses`, `PUT/DELETE /api/admin/expenses/<id>` | `routes/admin_api.py`, `static/js/admin.js` | `operating_expenses` | `test_uc13_uc14_uc15_payment_expense_and_statistics` |
| **UC-15** | 통계 조회 | 관리자 | `GET /api/admin/statistics` | `routes/admin_api.py`, `static/js/admin.js` | `reservations`, `payments`, `operating_expenses` | `test_uc13_uc14_uc15_payment_expense_and_statistics` |
| **UC-16** | 리뷰 관리 (답변/비공개/삭제) | 관리자 | `PUT /api/admin/reviews/<id>/reply`, `POST /hide`, `POST /unhide`, `DELETE` | `routes/admin_api.py`, `static/js/admin.js` | `reviews`, `review_action_logs` | `test_uc16_review_hide_delete_requires_reason_and_preserves_log` |
| **UC-17** | 작업자 로그인 | 작업자 | `GET/POST /login`, `GET/POST /worker/login`, `GET /worker/logout` | `app.py`, `services/auth.py`, `templates/staff_login.html`, `templates/worker/login.html` | `workers` | `test_worker_login_blocks_inactive_and_scopes_jobs`, `test_unified_staff_login_routing` |
| **UC-18** | 배정 작업 조회 | 작업자 | `GET /worker`, `GET /api/worker/jobs/<no>` | `app.py`, `routes/worker_api.py`, `templates/worker/index.html` | `reservations`, `work_photos` | `test_uc18_uc19_job_detail_and_complete_requires_after_photo` |
| **UC-19** | 작업 결과 등록 및 완료 처리 | 작업자 | `POST /api/worker/jobs/<no>/complete`, `POST /after-photo` | `routes/worker_api.py`, `services/uploads.py`, `static/js/worker.js` | `reservations`, `work_photos` | `test_uc18_uc19_job_detail_and_complete_requires_after_photo` |
| **UC-20** | 휴대전화 인증 | 고객 (공통) | `POST /api/auth/request-code`, `POST /api/auth/verify-code`, `GET /api/auth/status` | `services/auth.py`, `services/external.py`, `static/js/app.js` | `phone_auth_sessions` | `test_customer_phone_auth_and_isolation` |
| **UC-21** | 예약 알림 발송 | 관리자 (공통) | `send_reservation_notification()`, `PUT /api/admin/settings/notification-mode` | `services/external.py`, `routes/admin_api.py` | `notifications`, `system_settings` | `test_uc10_uc21_confirm_blocks_inactive_and_falls_back_to_sms` |
| **UC-22** | 작업 불가 일정 관리 | 작업자 | `GET/POST /api/worker/unavailable`, `PUT/DELETE /api/worker/unavailable/<id>` | `routes/worker_api.py`, `static/js/worker.js` | `worker_unavailable_schedules` | `test_uc22_unavailable_schedule_blocks_confirmed_conflict_and_updates_capacity` |
