"""4단계 검증: 통합 직원 로그인 및 관리자 기능(UC-09 ~ UC-16, UC-21)과 필수 예외 처리."""
from datetime import date, timedelta
import pytest

from app import create_app
from database import connect_db
from init_db import seed_database


@pytest.fixture
def admin_env(tmp_path):
    db_file = tmp_path / "test_admin.db"
    seed_database(db_file, reset=True)
    app = create_app({"TESTING": True, "DATABASE": str(db_file)})
    with app.test_client() as client:
        resp = client.post(
            "/login",
            data={"login_id": "admin", "password": "admin1234"},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert "/admin" in resp.headers["Location"]
        yield client, db_file, app


def test_unified_staff_login_routing(tmp_path):
    db_file = tmp_path / "test_login.db"
    seed_database(db_file, reset=True)
    app = create_app({"TESTING": True, "DATABASE": str(db_file)})

    with app.test_client() as c:
        # 작업자 로그인 -> /worker 리다이렉트 + /admin 접근 차단
        r = c.post("/login", data={"login_id": "worker1", "password": "worker1234"})
        assert r.status_code == 302
        assert "/worker" in r.headers["Location"]
        assert c.get("/admin").status_code == 302

    with app.test_client() as c:
        # 비활성 작업자 차단
        r = c.post("/login", data={"login_id": "worker3", "password": "worker1234"})
        assert r.status_code == 200
        assert "비활성화된 작업자" in r.get_data(as_text=True)


def test_uc10_uc21_confirm_blocks_inactive_and_falls_back_to_sms(admin_env):
    c, db_file, _ = admin_env
    conn = connect_db(db_file)
    pending_no = conn.execute(
        "SELECT reservation_number FROM reservations WHERE status = 'PENDING' LIMIT 1"
    ).fetchone()["reservation_number"]
    inactive_wid = conn.execute(
        "SELECT worker_id FROM workers WHERE is_active = 0 LIMIT 1"
    ).fetchone()["worker_id"]
    active_wid = conn.execute(
        "SELECT worker_id FROM workers WHERE login_id = 'worker1'"
    ).fetchone()["worker_id"]
    conn.close()

    # 1. 비활성 작업자 배정 시도 -> 409 WORKER_CONFLICT 차단
    bad = c.post(
        f"/api/admin/reservations/{pending_no}/confirm",
        json={"final_amount": 35000, "worker_id": inactive_wid},
    )
    assert bad.status_code == 409
    assert bad.get_json()["code"] == "WORKER_CONFLICT"

    # 2. 알림톡 실패 -> SMS 대체 모드 설정 후 확정 실행
    c.put("/api/admin/settings/notification-mode", json={"mode": "ALIMTALK_FAIL_SMS_OK"})
    ok = c.post(
        f"/api/admin/reservations/{pending_no}/confirm",
        json={"final_amount": 40000, "worker_id": active_wid, "admin_notice": "현장 확인 완료"},
    )
    assert ok.status_code == 200
    notis = ok.get_json()["notifications"]
    assert len(notis) == 2
    assert notis[0]["channel"] == "ALIMTALK" and notis[0]["send_status"] == "FAIL"
    assert notis[1]["channel"] == "SMS" and notis[1]["send_status"] == "SUCCESS"

    # 3. 이미 확정된 예약을 다시 확정 시도 -> 400 잘못된 상태 변경 차단
    again = c.post(
        f"/api/admin/reservations/{pending_no}/confirm",
        json={"final_amount": 40000, "worker_id": active_wid},
    )
    assert again.status_code == 400


def test_uc09_update_confirmed_resends_notification_and_admin_cancel(admin_env):
    c, db_file, _ = admin_env
    conn = connect_db(db_file)
    confirmed_no = conn.execute(
        "SELECT reservation_number FROM reservations WHERE status = 'CONFIRMED' LIMIT 1"
    ).fetchone()["reservation_number"]
    conn.close()

    # 확정 예약 금액 변경 -> CHANGE 알림 자동 재발송
    upd = c.put(
        f"/api/admin/reservations/{confirmed_no}",
        json={"final_amount": 45000},
    )
    assert upd.status_code == 200
    assert len(upd.get_json()["notifications"]) >= 1

    # 관리자 취소 -> PAID였으므로 REFUND_PENDING 전환 + ADMIN_CANCEL 알림 발송
    canc = c.post(f"/api/admin/reservations/{confirmed_no}/cancel")
    assert canc.status_code == 200
    assert canc.get_json()["refund_pending"] is True
    assert len(canc.get_json()["notifications"]) >= 1


def test_uc11_schedule_conflict_blocks_closing_booked_date(admin_env):
    c, _, _ = admin_env
    today_str = date.today().isoformat()
    # 오늘 날짜에 PENDING/CONFIRMED 예약이 있으므로 종일 휴무 변경 시 409 충돌 차단
    resp = c.post(
        "/api/admin/schedule",
        json={
            "target_date": today_str,
            "open_time": "09:00",
            "close_time": "20:00",
            "slot_interval_minutes": 120,
            "is_closed_all_day": True,
        },
    )
    assert resp.status_code == 409
    assert resp.get_json()["code"] == "SCHEDULE_CONFLICT"

    # 월간 캘린더 요약 조회 정상 응답
    today = date.today()
    month_resp = c.get(f"/api/admin/schedule/month?year={today.year}&month={today.month}")
    assert month_resp.status_code == 200
    days = month_resp.get_json()["days"]
    assert today_str in days
    assert days[today_str]["reservation_count"] >= 1

    # 예약이 있는 오늘 날짜 일정 삭제 차단(409), 예약 없는 미래 날짜 삭제 성공(200)
    assert c.delete(f"/api/admin/schedule/{today_str}").status_code == 409
    empty_day = (today + timedelta(days=6)).isoformat()
    assert c.delete(f"/api/admin/schedule/{empty_day}").status_code == 200


def test_uc12_worker_delete_blocks_upcoming_and_preserves_past_name(admin_env):
    c, db_file, _ = admin_env
    conn = connect_db(db_file)
    worker1_id = conn.execute("SELECT worker_id FROM workers WHERE login_id = 'worker1'").fetchone()["worker_id"]
    worker2_id = conn.execute("SELECT worker_id FROM workers WHERE login_id = 'worker2'").fetchone()["worker_id"]
    conn.close()

    # 1. 관리자 아이디(admin)와 중복 등록 차단
    dup = c.post("/api/admin/workers", json={"name": "중복", "login_id": "admin", "password": "password"})
    assert dup.status_code == 409

    # 2. 오늘 확정 예약이 배정된 worker1은 비활성화/삭제 모두 409 차단
    assert c.put(f"/api/admin/workers/{worker1_id}", json={"is_active": False}).status_code == 409
    assert c.delete(f"/api/admin/workers/{worker1_id}").status_code == 409

    # 3. 완료된 과거 예약만 있는 worker2(김청소)는 삭제 가능하며, 과거 예약의 담당자 이름('김청소')은 영구 보존
    del_resp = c.delete(f"/api/admin/workers/{worker2_id}")
    assert del_resp.status_code == 200

    conn = connect_db(db_file)
    past = conn.execute(
        "SELECT assigned_worker_id, assigned_worker_name FROM reservations WHERE status = 'COMPLETED' AND customer_name = '박지훈'"
    ).fetchone()
    conn.close()
    assert past["assigned_worker_id"] is None
    assert past["assigned_worker_name"] == "김청소"


def test_uc13_uc14_uc15_payment_expense_and_statistics(admin_env):
    c, db_file, _ = admin_env
    conn = connect_db(db_file)
    refund_pending_no = conn.execute(
        "SELECT reservation_number FROM payments WHERE payment_status = 'REFUND_PENDING' LIMIT 1"
    ).fetchone()["reservation_number"]
    conn.close()

    # 환불 대기 -> 환불 완료 처리
    r_pay = c.put(f"/api/admin/payments/{refund_pending_no}", json={"payment_status": "REFUNDED"})
    assert r_pay.status_code == 200

    # 운영 지출 등록
    today_str = date.today().isoformat()
    r_exp = c.post(
        "/api/admin/expenses",
        json={"expense_date": today_str, "category": "장비 수리", "amount": 20000, "memo": "스팀기 점검"},
    )
    assert r_exp.status_code == 201

    # 통계 조회: 시작일 > 종료일 차단(400), 정상 기간 조회(200)
    bad_stat = c.get("/api/admin/statistics?start=2026-12-31&end=2026-12-01")
    assert bad_stat.status_code == 400

    start_str = (date.today() - timedelta(days=5)).isoformat()
    end_str = (date.today() + timedelta(days=5)).isoformat()
    ok_stat = c.get(f"/api/admin/statistics?start={start_str}&end={end_str}").get_json()
    assert ok_stat["ok"] is True
    assert ok_stat["refund_total"] == 30000
    assert ok_stat["net_revenue"] == ok_stat["paid_total"] - ok_stat["refund_total"]
    assert ok_stat["net_profit"] == ok_stat["net_revenue"] - ok_stat["expense_total"]


def test_uc16_review_hide_delete_requires_reason_and_preserves_log(admin_env):
    c, db_file, _ = admin_env
    conn = connect_db(db_file)
    rev_id = conn.execute("SELECT review_id FROM reviews LIMIT 1").fetchone()["review_id"]
    conn.close()

    # 1. 사유 없는 비공개 차단 (400)
    assert c.post(f"/api/admin/reviews/{rev_id}/hide", json={"reason": ""}).status_code == 400

    # 2. 사유 입력 비공개 성공 -> review_action_logs 기록
    assert c.post(f"/api/admin/reviews/{rev_id}/hide", json={"reason": "개인정보 노출"}).status_code == 200

    # 3. 사유 없는 삭제 차단 (400) -> 사유 입력 삭제 성공
    assert c.delete(f"/api/admin/reviews/{rev_id}", json={"reason": ""}).status_code == 400
    assert c.delete(f"/api/admin/reviews/{rev_id}", json={"reason": "광고성 도배"}).status_code == 200

    # 4. 원본 리뷰는 삭제되었지만 review_action_logs에 HIDE/DELETE 이력 영구 보존 확인
    conn = connect_db(db_file)
    assert conn.execute("SELECT COUNT(*) FROM reviews WHERE review_id = ?", (rev_id,)).fetchone()[0] == 0
    logs = conn.execute(
        "SELECT action_type, reason FROM review_action_logs WHERE target_review_id = ? ORDER BY log_id",
        (rev_id,),
    ).fetchall()
    conn.close()
    assert [(l["action_type"], l["reason"]) for l in logs] == [
        ("HIDE", "개인정보 노출"),
        ("DELETE", "광고성 도배"),
    ]
