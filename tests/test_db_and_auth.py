"""2단계 검증: SQLite 13개 테이블, 전화번호 암호화, 관리자/작업자/휴대전화 30분 인증 세션 테스트."""
import pytest
from app import create_app
from database import connect_db
from init_db import seed_database
from security import decrypt_phone, encrypt_phone


@pytest.fixture
def client(tmp_path):
    db_file = tmp_path / "test_cleaning.db"
    seed_database(db_file, reset=True)
    app = create_app({"TESTING": True, "DATABASE": str(db_file)})
    with app.test_client() as client:
        yield client, db_file


def test_schema_has_all_13_tables_and_seed_data(client):
    _, db_file = client
    conn = connect_db(db_file)
    tables = {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    expected = {
        "admins",
        "workers",
        "phone_auth_sessions",
        "operating_schedules",
        "blocked_time_slots",
        "worker_unavailable_schedules",
        "reservations",
        "work_photos",
        "payments",
        "operating_expenses",
        "reviews",
        "review_action_logs",
        "notifications",
    }
    assert expected.issubset(tables)
    assert conn.execute("SELECT COUNT(*) FROM reservations").fetchone()[0] == 5
    conn.close()


def test_phone_encryption_roundtrip():
    token = encrypt_phone("01012345678")
    assert "010-1234-5678" not in token
    assert decrypt_phone(token) == "010-1234-5678"


def test_admin_login_and_access_control(client):
    c, _ = client
    # 미인증 시 관리자 페이지 접근 차단 -> 로그인 리다이렉트
    resp = c.get("/admin")
    assert resp.status_code == 302
    assert "/admin/login" in resp.headers["Location"]

    # 잘못된 비밀번호 실패
    resp = c.post("/admin/login", data={"login_id": "admin", "password": "wrong"})
    assert resp.status_code == 200
    assert "일치하지 않습니다" in resp.get_data(as_text=True)

    # 정상 로그인
    resp = c.post(
        "/admin/login",
        data={"login_id": "admin", "password": "admin1234"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "운영 현황" in resp.get_data(as_text=True)


def test_worker_login_blocks_inactive_and_scopes_jobs(client):
    c, _ = client
    # 비활성 작업자(worker3) 로그인 차단
    resp = c.post("/worker/login", data={"login_id": "worker3", "password": "worker1234"})
    assert resp.status_code == 200
    assert "비활성화된 작업자" in resp.get_data(as_text=True)

    # 활성 작업자(worker1) 로그인 성공 및 본인 배정 작업만 조회
    resp = c.post(
        "/worker/login",
        data={"login_id": "worker1", "password": "worker1234"},
        follow_redirects=True,
    )
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "홍길동 작업자님" in html
    assert "목포대 인근 원룸 204호" in html
    # worker2(김청소)에게 배정된 도림로 12는 worker1 화면에 노출되지 않아야 함
    assert "도림로 12" not in html


def test_customer_phone_auth_and_isolation(client):
    c, _ = client
    # 1. 인증번호 요청
    resp = c.post("/api/auth/request-code", json={"phone": "010-1234-5678"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    sid = data["session_id"]
    code = data["demo_code"]

    # 2. 틀린 인증번호 실패
    bad = c.post("/api/auth/verify-code", json={"session_id": sid, "code": "000000"})
    assert bad.status_code == 400

    # 3. 올바른 인증번호 성공 -> 30분 세션 활성화
    ok = c.post("/api/auth/verify-code", json={"session_id": sid, "code": code})
    assert ok.status_code == 200
    assert ok.get_json()["remaining_minutes"] == 30

    # 4. 본인 번호(010-1234-5678)의 예약만 조회되고 타 고객(최유진/정하은) 예약은 차단됨
    res_page = c.get("/reservations").get_data(as_text=True)
    assert "목포대 인근 원룸 302호" in res_page
    assert "남악로 45" not in res_page
    assert "하당로 88" not in res_page


def test_demo_code_hidden_unless_enabled(tmp_path):
    app = create_app(
        {"TESTING": True, "DATABASE": str(tmp_path / "t.db"), "SHOW_DEMO_AUTH_CODE": False}
    )
    client = app.test_client()
    res = client.post("/api/auth/request-code", json={"phone": "010-9999-8888"})
    assert res.status_code == 200
    assert "demo_code" not in res.get_json()


def test_svg_upload_rejected():
    import io
    import pytest
    from werkzeug.datastructures import FileStorage
    from services.uploads import save_work_photo

    svg = FileStorage(stream=io.BytesIO(b"<svg onload='alert(1)'/>"), filename="x.svg")
    with pytest.raises(ValueError):
        save_work_photo(svg, "R-TEST", "BEFORE")
