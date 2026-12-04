"""5단계 검증: 작업자 배정 작업 조회(UC-18), 작업 완료/사진필수(UC-19), 불가 일정/충돌차단(UC-22)."""
import io
from datetime import date, timedelta
import pytest

from app import create_app
from database import connect_db
from init_db import seed_database


@pytest.fixture
def worker_env(tmp_path):
    db_file = tmp_path / "test_worker.db"
    seed_database(db_file, reset=True)
    app = create_app({"TESTING": True, "DATABASE": str(db_file)})
    with app.test_client() as client:
        resp = client.post(
            "/login",
            data={"login_id": "worker1", "password": "worker1234"},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert "/worker" in resp.headers["Location"]
        yield client, db_file, app


def _fake_after_photo(name="after.jpg"):
    return (io.BytesIO(b"\xff\xd8\xff\xe0fake-after-jpeg"), name)


def test_uc18_uc19_job_detail_and_complete_requires_after_photo(worker_env):
    c, db_file, _ = worker_env
    conn = connect_db(db_file)
    # worker1에게 배정된 CONFIRMED 예약 + worker2에게 배정된 COMPLETED 예약 조회
    my_job = conn.execute(
        "SELECT reservation_number FROM reservations WHERE status = 'CONFIRMED' AND assigned_worker_name = '홍길동' LIMIT 1"
    ).fetchone()["reservation_number"]
    other_job = conn.execute(
        "SELECT reservation_number FROM reservations WHERE assigned_worker_name = '김청소' LIMIT 1"
    ).fetchone()["reservation_number"]
    before_noti_cnt = conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
    conn.close()

    # 1. 타 작업자 예약 상세 조회 차단 (403)
    assert c.get(f"/api/worker/jobs/{other_job}").status_code == 403

    # 2. 본인 배정 작업 상세 조회 (작업 전 사진 포함)
    detail = c.get(f"/api/worker/jobs/{my_job}")
    assert detail.status_code == 200
    assert len(detail.get_json()["job"]["before_photos"]) >= 1

    # 3. 작업 후 사진 누락 시 완료 차단 (400)
    no_photo = c.post(
        f"/api/worker/jobs/{my_job}/complete",
        data={"work_note": "사진 없음"},
        content_type="multipart/form-data",
    )
    assert no_photo.status_code == 400
    assert "작업 후 사진" in no_photo.get_json()["error"]

    # 4. 작업 후 사진 첨부 후 완료 성공 -> COMPLETED, 별도 알림 미발송 확인
    ok = c.post(
        f"/api/worker/jobs/{my_job}/complete",
        data={"work_note": "물때 완벽 제거", "after_photos": _fake_after_photo()},
        content_type="multipart/form-data",
    )
    assert ok.status_code == 200

    conn = connect_db(db_file)
    row = conn.execute(
        "SELECT status, work_note FROM reservations WHERE reservation_number = ?",
        (my_job,),
    ).fetchone()
    after_cnt = conn.execute(
        "SELECT COUNT(*) FROM work_photos WHERE reservation_number = ? AND photo_type = 'AFTER'",
        (my_job,),
    ).fetchone()[0]
    after_noti_cnt = conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
    conn.close()

    assert row["status"] == "COMPLETED"
    assert row["work_note"] == "물때 완벽 제거"
    assert after_cnt == 1
    assert after_noti_cnt == before_noti_cnt  # 완료 처리 시 별도 알림 미발송

    # 5. 이미 완료된 작업 재완료 시도 -> 400 차단
    again = c.post(
        f"/api/worker/jobs/{my_job}/complete",
        data={"after_photos": _fake_after_photo("after2.jpg")},
        content_type="multipart/form-data",
    )
    assert again.status_code == 400

    # 6. 완료 후 사진 보완 수정 (UC-19 대안 흐름) -> 200 성공
    reup = c.post(
        f"/api/worker/jobs/{my_job}/after-photo",
        data={"after_photos": _fake_after_photo("after_updated.jpg")},
        content_type="multipart/form-data",
    )
    assert reup.status_code == 200

    # 7. 완료 후 현장 특이사항 수정 -> 200 성공 및 DB 반영 확인
    note_upd = c.put(
        f"/api/worker/jobs/{my_job}/note",
        json={"work_note": "배수구 트랩까지 추가 세척 완료"},
    )
    assert note_upd.status_code == 200
    conn = connect_db(db_file)
    assert (
        conn.execute(
            "SELECT work_note FROM reservations WHERE reservation_number = ?", (my_job,)
        ).fetchone()["work_note"]
        == "배수구 트랩까지 추가 세척 완료"
    )
    conn.close()

    # 8. 작업자 본인 비밀번호 변경 성공
    pw_ok = c.put(
        "/api/worker/password",
        json={"current_password": "worker1234", "new_password": "newpass5678"},
    )
    assert pw_ok.status_code == 200


def test_uc22_unavailable_schedule_blocks_confirmed_conflict_and_updates_capacity(worker_env):
    c, _, _ = worker_env
    today_str = date.today().isoformat()
    future_date = (date.today() + timedelta(days=3)).isoformat()

    # 1. 오늘 15:00에 worker1에게 확정 예약이 있으므로 해당 시간대/종일 불가 등록 시 409 충돌 차단
    conflict = c.post(
        "/api/worker/unavailable",
        json={"target_date": today_str, "is_all_day": True, "reason": "갑작스런 외출"},
    )
    assert conflict.status_code == 409
    assert conflict.get_json()["code"] == "WORKER_SCHEDULE_CONFLICT"

    # 2. 예약 없는 미래 날짜 등록 전 잔여 수용 건수(2명) 확인
    before_rem = c.get(f"/api/schedule/slots?date={future_date}").get_json()["slots"][0]["remaining"]
    assert before_rem == 2

    # 3. 미래 날짜 종일 불가 등록 -> 고객 예약 가능 시간대 잔여 수용 건수 즉시 -1 감소
    created = c.post(
        "/api/worker/unavailable",
        json={"target_date": future_date, "is_all_day": True, "reason": "병원 진료"},
    )
    assert created.status_code == 201
    uid = created.get_json()["unavailable_id"]

    after_rem = c.get(f"/api/schedule/slots?date={future_date}").get_json()["slots"][0]["remaining"]
    assert after_rem == before_rem - 1

    # 4. 불가 일정 삭제 -> 잔여 수용 건수 즉시 복구
    deleted = c.delete(f"/api/worker/unavailable/{uid}")
    assert deleted.status_code == 200
    restored_rem = c.get(f"/api/schedule/slots?date={future_date}").get_json()["slots"][0]["remaining"]
    assert restored_rem == before_rem
