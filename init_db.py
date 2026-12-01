"""SQLite 데이터베이스 생성 및 초기 시연용 데이터 적재 스크립트."""
import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

from database import BASE_DIR, DEFAULT_DB_PATH, connect_db, init_schema, set_setting
from security import encrypt_phone, hash_password, hash_phone

SAMPLE_IMG_DIR = BASE_DIR / "static" / "uploads" / "samples"


def create_sample_images():
    SAMPLE_IMG_DIR.mkdir(parents=True, exist_ok=True)
    before_svg = """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400">
  <rect width="600" height="400" fill="#f1f5f9"/>
  <rect x="40" y="40" width="520" height="320" rx="18" fill="#e2e8f0" stroke="#cbd5e1" stroke-width="2"/>
  <text x="300" y="185" text-anchor="middle" font-family="sans-serif" font-size="28" font-weight="700" fill="#475569">BEFORE (작업 전 사진)</text>
  <text x="300" y="225" text-anchor="middle" font-family="sans-serif" font-size="16" fill="#64748b">화장실 물때·곰팡이 사전 현장 상태</text>
</svg>"""
    after_svg = """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400">
  <rect width="600" height="400" fill="#eff6ff"/>
  <rect x="40" y="40" width="520" height="320" rx="18" fill="#dbeafe" stroke="#93c5fd" stroke-width="2"/>
  <text x="300" y="185" text-anchor="middle" font-family="sans-serif" font-size="28" font-weight="700" fill="#1d4ed8">AFTER (작업 후 사진)</text>
  <text x="300" y="225" text-anchor="middle" font-family="sans-serif" font-size="16" fill="#2563eb">청소 완료 · 물때 및 곰팡이 제거 완료</text>
</svg>"""
    (SAMPLE_IMG_DIR / "before_sample.svg").write_text(before_svg, encoding="utf-8")
    (SAMPLE_IMG_DIR / "after_sample.svg").write_text(after_svg, encoding="utf-8")


def seed_database(db_path: Path | None = None, reset: bool = False):
    target_path = Path(db_path) if db_path else DEFAULT_DB_PATH
    if reset and target_path.exists():
        target_path.unlink()

    init_schema(target_path)
    create_sample_images()

    conn = connect_db(target_path)
    try:
        # 이미 데이터가 있으면 중복 시딩 방지
        existing_admin = conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0]
        if existing_admin > 0 and not reset:
            print("Database already initialized. Use --reset to recreate.")
            return

        today = date.today()
        yesterday = today - timedelta(days=1)
        two_days_ago = today - timedelta(days=2)
        tomorrow = today + timedelta(days=1)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 시스템 기본 설정
        set_setting(conn, "base_price", "30000")
        set_setting(conn, "inquiry_channel_url", "https://open.kakao.com/")
        set_setting(conn, "notification_mode", "ALIMTALK_OK")

        # 1. 초기 Root 관리자 계정
        conn.execute(
            "INSERT INTO admins (login_id, password_hash, name, role) VALUES (?, ?, ?, 'ROOT')",
            ("admin", hash_password("admin1234"), "최고관리자"),
        )

        # 2. 작업자 계정 3명 (활성 2, 비활성 1)
        workers = [
            ("홍길동", "worker1", hash_password("worker1234"), 1),
            ("김청소", "worker2", hash_password("worker1234"), 1),
            ("이휴직", "worker3", hash_password("worker1234"), 0),
        ]
        conn.executemany(
            "INSERT INTO workers (name, login_id, password_hash, is_active) VALUES (?, ?, ?, ?)",
            workers,
        )
        worker1_id = conn.execute(
            "SELECT worker_id FROM workers WHERE login_id = 'worker1'"
        ).fetchone()["worker_id"]
        worker2_id = conn.execute(
            "SELECT worker_id FROM workers WHERE login_id = 'worker2'"
        ).fetchone()["worker_id"]

        # 3. 영업 일정 (오늘 - 2일 ~ 오늘 + 14일)
        for offset in range(-2, 15):
            d_str = (today + timedelta(days=offset)).isoformat()
            conn.execute(
                """
                INSERT OR IGNORE INTO operating_schedules
                (target_date, open_time, close_time, slot_interval_minutes, is_closed_all_day)
                VALUES (?, '09:00', '20:00', 120, 0)
                """,
                (d_str,),
            )

        # 내일 18:00~20:00 매장 차단 시간 1건
        tomorrow_sched = conn.execute(
            "SELECT schedule_id FROM operating_schedules WHERE target_date = ?",
            (tomorrow.isoformat(),),
        ).fetchone()
        if tomorrow_sched:
            conn.execute(
                """
                INSERT INTO blocked_time_slots (schedule_id, start_time, end_time, reason)
                VALUES (?, '18:00', '20:00', '장비 점검')
                """,
                (tomorrow_sched["schedule_id"],),
            )

        # 4. 작업자 불가 일정 1건
        conn.execute(
            """
            INSERT INTO worker_unavailable_schedules (worker_id, target_date, is_all_day, reason)
            VALUES (?, ?, 1, '개인 연차')
            """,
            (worker1_id, (today + timedelta(days=4)).isoformat()),
        )

        # 5. 예시 예약 5건 + 결제 + 사진 + 리뷰 + 알림
        sample_reservations = [
            {
                "number": f"R-{today.strftime('%Y%m%d')}-001",
                "customer_name": "김민수",
                "phone": "010-1234-5678",
                "address": "전남 무안군 청계면 목포대 인근 원룸 302호",
                "bathrooms": 1,
                "date": today.isoformat(),
                "time": "11:00",
                "request": "샤워부스 유리 물때 집중 청소 부탁드립니다.",
                "status": "PENDING",
                "worker_id": None,
                "worker_name": None,
                "amount": None,
                "pay_status": "UNPAID",
                "paid_at": None,
                "work_note": None,
                "admin_notice": None,
            },
            {
                "number": f"R-{today.strftime('%Y%m%d')}-002",
                "customer_name": "이서연",
                "phone": "010-1234-5678",
                "address": "전남 무안군 청계면 목포대 인근 원룸 204호",
                "bathrooms": 1,
                "date": today.isoformat(),
                "time": "15:00",
                "request": "현관 비밀번호는 방문 시 안내드리겠습니다.",
                "status": "CONFIRMED",
                "worker_id": worker1_id,
                "worker_name": "홍길동",
                "amount": 35000,
                "pay_status": "PAID",
                "paid_at": now_str,
                "work_note": None,
                "admin_notice": None,
            },
            {
                "number": f"R-{today.strftime('%Y%m%d')}-003",
                "customer_name": "박지훈",
                "phone": "010-1234-5678",
                "address": "전남 무안군 청계면 도림로 12, 201호",
                "bathrooms": 2,
                "date": yesterday.isoformat(),
                "time": "09:00",
                "request": "안방 화장실 곰팡이 제거 요청합니다.",
                "status": "COMPLETED",
                "worker_id": worker2_id,
                "worker_name": "김청소",
                "amount": 60000,
                "pay_status": "PAID",
                "paid_at": f"{yesterday.isoformat()} 13:00:00",
                "work_note": "실리콘 부위 곰팡이 제거 약품 처리 완료",
                "admin_notice": "약품 처리 후 2시간 이상 환기해주시면 더욱 좋습니다.",
            },
            {
                "number": f"R-{two_days_ago.strftime('%Y%m%d')}-004",
                "customer_name": "정하은",
                "phone": "010-2345-6789",
                "address": "전남 목포시 하당로 88, 101동 502호",
                "bathrooms": 1,
                "date": two_days_ago.isoformat(),
                "time": "13:00",
                "request": "배수구와 세면대 위주로 깔끔하게 부탁드립니다.",
                "status": "COMPLETED",
                "worker_id": worker1_id,
                "worker_name": "홍길동",
                "amount": 30000,
                "pay_status": "PAID",
                "paid_at": f"{two_days_ago.isoformat()} 15:20:00",
                "work_note": "배수구 트랩 분해 세척 완료",
                "admin_notice": "이용해주셔서 감사합니다. 다음에도 편하게 예약해주세요.",
            },
            {
                "number": f"R-{yesterday.strftime('%Y%m%d')}-005",
                "customer_name": "최유진",
                "phone": "010-3456-7890",
                "address": "전남 목포시 옥암동 남악로 45, 403호",
                "bathrooms": 1,
                "date": tomorrow.isoformat(),
                "time": "11:00",
                "request": "개인 일정 변경으로 취소",
                "status": "CANCELLED",
                "worker_id": None,
                "worker_name": "홍길동",
                "amount": 30000,
                "pay_status": "REFUND_PENDING",
                "paid_at": f"{yesterday.isoformat()} 10:00:00",
                "work_note": None,
                "admin_notice": None,
                "cancelled_by": "CUSTOMER",
                "cancelled_at": now_str,
            },
        ]

        for r in sample_reservations:
            conn.execute(
                """
                INSERT INTO reservations (
                    reservation_number, customer_name, customer_phone_enc, customer_phone_hash,
                    address, bathroom_count, reserved_date, reserved_time, customer_request,
                    status, assigned_worker_id, assigned_worker_name, work_note, admin_notice,
                    confirmed_at, completed_at, cancelled_by, cancelled_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["number"],
                    r["customer_name"],
                    encrypt_phone(r["phone"]),
                    hash_phone(r["phone"]),
                    r["address"],
                    r["bathrooms"],
                    r["date"],
                    r["time"],
                    r["request"],
                    r["status"],
                    r["worker_id"],
                    r["worker_name"],
                    r["work_note"],
                    r["admin_notice"],
                    now_str if r["status"] in ("CONFIRMED", "COMPLETED") else None,
                    now_str if r["status"] == "COMPLETED" else None,
                    r.get("cancelled_by"),
                    r.get("cancelled_at"),
                ),
            )

            # 결제 1:1 생성
            conn.execute(
                """
                INSERT INTO payments (reservation_number, final_amount, payment_status, paid_at)
                VALUES (?, ?, ?, ?)
                """,
                (r["number"], r["amount"], r["pay_status"], r["paid_at"]),
            )

            # 작업 전 사진 (필수)
            conn.execute(
                """
                INSERT INTO work_photos (reservation_number, photo_type, image_url)
                VALUES (?, 'BEFORE', '/static/uploads/samples/before_sample.svg')
                """,
                (r["number"],),
            )
            # 완료 건은 작업 후 사진 추가
            if r["status"] == "COMPLETED":
                conn.execute(
                    """
                    INSERT INTO work_photos (reservation_number, photo_type, image_url)
                    VALUES (?, 'AFTER', '/static/uploads/samples/after_sample.svg')
                    """,
                    (r["number"],),
                )

        # 6. 리뷰 2건
        res3 = sample_reservations[2]["number"]
        res4 = sample_reservations[3]["number"]
        conn.execute(
            """
            INSERT INTO reviews (reservation_number, rating, content, admin_reply, reply_updated_at)
            VALUES (?, 5, '물때랑 곰팡이가 정말 심했는데 새 화장실처럼 깨끗해졌어요! 사진으로 전후 비교도 바로 볼 수 있어서 믿음이 갑니다.',
                    '소중한 리뷰 감사합니다! 다음에도 깔끔한 서비스로 보답하겠습니다.', ?)
            """,
            (res3, now_str),
        )
        conn.execute(
            """
            INSERT INTO reviews (reservation_number, rating, content, admin_reply, reply_updated_at)
            VALUES (?, 5, '회원가입 없이 휴대폰 인증만으로 1분 만에 예약해서 너무 편했습니다. 시간 약속도 정확했어요.',
                    '편리하게 이용하셨다니 기쁩니다. 언제든 편하게 찾아주세요!', ?)
            """,
            (res4, now_str),
        )

        # 7. 알림 이력 3건 (알림톡 성공 1, 알림톡 실패 → SMS 대체 성공 2)
        res2 = sample_reservations[1]["number"]
        res5 = sample_reservations[4]["number"]
        conn.execute(
            """
            INSERT INTO notifications (
                reservation_number, recipient_phone_enc, notification_type,
                channel, message_content, send_status, failure_reason, sent_at
            ) VALUES (?, ?, 'CONFIRM', 'ALIMTALK', ?, 'SUCCESS', NULL, ?)
            """,
            (
                res2,
                encrypt_phone("010-1234-5678"),
                f"[예약 확정] {res2} / {today.isoformat()} 15:00 / 최종 금액 35,000원 / 담당자 홍길동",
                now_str,
            ),
        )
        conn.execute(
            """
            INSERT INTO notifications (
                reservation_number, recipient_phone_enc, notification_type,
                channel, message_content, send_status, failure_reason, sent_at
            ) VALUES (?, ?, 'ADMIN_CANCEL', 'ALIMTALK', ?, 'FAIL', '카카오톡 미가입 또는 API 오류', ?)
            """,
            (
                res5,
                encrypt_phone("010-3456-7890"),
                f"[예약 취소 안내] {res5} 예약이 취소 처리되었습니다.",
                now_str,
            ),
        )
        conn.execute(
            """
            INSERT INTO notifications (
                reservation_number, recipient_phone_enc, notification_type,
                channel, message_content, send_status, failure_reason, sent_at
            ) VALUES (?, ?, 'ADMIN_CANCEL', 'SMS', ?, 'SUCCESS', NULL, ?)
            """,
            (
                res5,
                encrypt_phone("010-3456-7890"),
                f"[예약 취소 안내] {res5} 예약이 취소 처리되었습니다.",
                now_str,
            ),
        )

        # 8. 운영 지출 3건
        expenses = [
            (two_days_ago.isoformat(), "청소 세제·약품", 28000, "곰팡이 제거제 및 친환경 세제 구매"),
            (yesterday.isoformat(), "소모품", 15000, "극세사 타월 및 수세미 세트"),
            (today.isoformat(), "교통비", 12000, "현장 이동 유류비"),
        ]
        conn.executemany(
            "INSERT INTO operating_expenses (expense_date, category, amount, memo) VALUES (?, ?, ?, ?)",
            expenses,
        )

        conn.commit()
        print(f"Database initialized and seeded successfully at {target_path}")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize SQLite DB with seed data.")
    parser.add_argument("--reset", action="store_true", help="Drop existing DB and recreate.")
    args = parser.parse_args()
    seed_database(reset=args.reset)
