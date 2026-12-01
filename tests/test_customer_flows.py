"""3단계 검증: 고객 예약 신청(동시성/사진필수), 예약 취소(환불대기/수용량복구), 리뷰 CRUD(중복방지)."""
import io
from datetime import date, timedelta
import pytest

from app import create_app
from database import connect_db
from init_db import seed_database


@pytest.fixture
def env(tmp_path):
    db_file = tmp_path / "test_customer.db"
    seed_database(db_file, reset=True)
    app = create_app({"TESTING": True, "DATABASE": str(db_file)})
    with app.test_client() as client:
        yield client, db_file, app


def _auth_customer(client, phone="010-9999-8888"):
    r1 = client.post("/api/auth/request-code", json={"phone": phone})
    assert r1.status_code == 200
    d1 = r1.get_json()
    r2 = client.post(
        "/api/auth/verify-code",
        json={"session_id": d1["session_id"], "code": d1["demo_code"]},
    )
    assert r2.status_code == 200


def _fake_photo(name="before.jpg"):
    return (io.BytesIO(b"\xff\xd8\xff\xe0fake-jpeg-data"), name)


def test_uc01_reservation_create_requires_photo_and_prevents_overbooking(env):
    c, db_file, _ = env
    target_date = (date.today() + timedelta(days=2)).isoformat()
    _auth_customer(c, "010-5555-1111")

    # 1. 작업 전 사진 누락 -> 400 차단
    no_photo = c.post(
        "/api/reservations",
        data={
            "reserved_date": target_date,
            "reserved_time": "09:00",
            "customer_name": "테스터",
            "address": "목포대 101호",
            "bathroom_count": "1",
        },
        content_type="multipart/form-data",
    )
    assert no_photo.status_code == 400
    assert "사진" in no_photo.get_json()["error"]

    # 2. 활성 작업자 2명이므로 동일 시간대 2건까지 성공, 3번째는 409 SLOT_FULL 차단
    for idx in range(2):
        ok = c.post(
            "/api/reservations",
            data={
                "reserved_date": target_date,
                "reserved_time": "09:00",
                "customer_name": f"고객{idx+1}",
                "address": f"목포대 {101+idx}호",
                "bathroom_count": "1",
                "before_photos": _fake_photo(f"before{idx}.jpg"),
            },
            content_type="multipart/form-data",
        )
        assert ok.status_code == 201
        res_no = ok.get_json()["reservation_number"]
        assert res_no.startswith("R-")

    # 3번째 동시/초과 예약 -> 409 SLOT_FULL
    overflow = c.post(
        "/api/reservations",
        data={
            "reserved_date": target_date,
            "reserved_time": "09:00",
            "customer_name": "초과고객",
            "address": "목포대 103호",
            "bathroom_count": "1",
            "before_photos": _fake_photo("before3.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert overflow.status_code == 409
    assert overflow.get_json()["code"] == "SLOT_FULL"

    # 슬롯 조회 시 09:00 잔여 0, available=False 확인
    slots_resp = c.get(f"/api/schedule/slots?date={target_date}").get_json()
    slot_09 = next(s for s in slots_resp["slots"] if s["time"] == "09:00")
    assert slot_09["remaining"] == 0
    assert slot_09["available"] is False


def test_uc03_cancel_restores_capacity_and_sets_refund_pending(env):
    c, db_file, app = env
    # 시드 데이터의 010-1234-5678 고객으로 인증 (오늘 15:00 CONFIRMED + PAID 예약 보유)
    _auth_customer(c, "010-1234-5678")

    conn = connect_db(db_file)
    confirmed = conn.execute(
        "SELECT reservation_number, reserved_date, reserved_time FROM reservations WHERE status = 'CONFIRMED' LIMIT 1"
    ).fetchone()
    res_no = confirmed["reservation_number"]
    r_date = confirmed["reserved_date"]
    r_time = confirmed["reserved_time"]
    conn.close()

    # 타인 번호로 취소 시도 -> 403 차단
    with app.test_client() as other:
        _auth_customer(other, "010-8888-7777")
        forbidden = other.post(f"/api/reservations/{res_no}/cancel")
        assert forbidden.status_code == 403

    # 취소 전 잔여 수용 건수 확인
    before_slots = c.get(f"/api/schedule/slots?date={r_date}").get_json()["slots"]
    before_rem = next(s["remaining"] for s in before_slots if s["time"] == r_time)

    # 본인 취소 실행
    resp = c.post(f"/api/reservations/{res_no}/cancel")
    assert resp.status_code == 200
    assert resp.get_json()["refund_pending"] is True

    # DB 검증: 영구 삭제 안 됨 + CANCELLED + assigned_worker_id=NULL + assigned_worker_name 보존 + REFUND_PENDING
    conn = connect_db(db_file)
    row = conn.execute(
        "SELECT status, cancelled_by, assigned_worker_id, assigned_worker_name FROM reservations WHERE reservation_number = ?",
        (res_no,),
    ).fetchone()
    pay = conn.execute(
        "SELECT payment_status FROM payments WHERE reservation_number = ?", (res_no,)
    ).fetchone()
    conn.close()

    assert row["status"] == "CANCELLED"
    assert row["cancelled_by"] == "CUSTOMER"
    assert row["assigned_worker_id"] is None
    assert row["assigned_worker_name"] == "홍길동"
    assert pay["payment_status"] == "REFUND_PENDING"

    # 잔여 수용 건수 +1 복구 확인
    after_slots = c.get(f"/api/schedule/slots?date={r_date}").get_json()["slots"]
    after_rem = next(s["remaining"] for s in after_slots if s["time"] == r_time)
    assert after_rem == before_rem + 1


def test_uc05_review_crud_prevents_duplicates_and_updates_home(env):
    c, db_file, _ = env
    _auth_customer(c, "010-1234-5678")

    conn = connect_db(db_file)
    # 010-1234-5678의 COMPLETED 예약(이미 리뷰 1건 존재)과 PENDING 예약 조회
    completed_no = conn.execute(
        "SELECT reservation_number FROM reservations WHERE status = 'COMPLETED' AND customer_name = '박지훈'"
    ).fetchone()["reservation_number"]
    pending_no = conn.execute(
        "SELECT reservation_number FROM reservations WHERE status = 'PENDING' AND customer_name = '김민수'"
    ).fetchone()["reservation_number"]
    conn.close()

    # 1. 미완료(PENDING) 예약에 리뷰 작성 시도 -> 400 차단
    r_pending = c.post(
        f"/api/reservations/{pending_no}/review",
        json={"rating": 5, "content": "미완료 리뷰"},
    )
    assert r_pending.status_code == 400

    # 2. 이미 리뷰가 있는 완료 예약에 중복 작성 -> 409 차단
    r_dup = c.post(
        f"/api/reservations/{completed_no}/review",
        json={"rating": 5, "content": "중복 리뷰"},
    )
    assert r_dup.status_code == 409

    # 3. 기존 리뷰 수정 -> 메인화면 즉시 반영
    r_put = c.put(
        f"/api/reservations/{completed_no}/review",
        json={"rating": 4, "content": "수정된 리뷰 내용입니다!"},
    )
    assert r_put.status_code == 200
    assert "수정된 리뷰 내용입니다!" in c.get("/").get_data(as_text=True)

    # 4. 리뷰 삭제 -> 메인화면에서 즉시 제거 & 재작성 가능
    r_del = c.delete(f"/api/reservations/{completed_no}/review")
    assert r_del.status_code == 200
    assert "수정된 리뷰 내용입니다!" not in c.get("/").get_data(as_text=True)

    # 5. 삭제 후 신규 리뷰 등록 성공
    r_new = c.post(
        f"/api/reservations/{completed_no}/review",
        json={"rating": 5, "content": "새로 작성한 리뷰입니다!"},
    )
    assert r_new.status_code == 201
    assert "새로 작성한 리뷰입니다!" in c.get("/").get_data(as_text=True)
