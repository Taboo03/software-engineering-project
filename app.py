"""화장실청소하는청년 - 청소 서비스 예약 운영관리 시스템 Flask 애플리케이션."""
import os
from datetime import date, datetime
from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from database import DEFAULT_DB_PATH, close_db, ensure_migrations, get_db, get_setting
from init_db import seed_database
from security import decrypt_phone, encrypt_phone, mask_name, verify_password
from services.auth import (
    admin_required,
    get_valid_customer_session,
    request_phone_code,
    verify_phone_code,
    worker_required,
)
from services.schedule import generate_reservation_number, get_date_slots
from services.uploads import save_work_photo
from routes.admin_api import admin_api_bp
from routes.worker_api import worker_api_bp

STATUS_LABELS = {
    "PENDING": "대기",
    "CONFIRMED": "확정",
    "COMPLETED": "완료",
    "CANCELLED": "취소",
}

PAYMENT_LABELS = {
    "UNPAID": "미결제",
    "PAID": "결제 완료",
    "REFUND_PENDING": "환불 대기",
    "REFUNDED": "환불 완료",
}

NOTI_TYPE_LABELS = {
    "CONFIRM": "예약 확정",
    "CHANGE": "확정 예약 변경",
    "ADMIN_CANCEL": "관리자 취소",
}

CHANNEL_LABELS = {
    "ALIMTALK": "카카오 알림톡",
    "SMS": "문자(SMS)",
}


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get(
        "FLASK_SECRET_KEY", "cleaning-service-dev-secret-2026"
    )
    app.config["DATABASE"] = str(DEFAULT_DB_PATH)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16MB 업로드 제한

    # 인증번호 화면 안내(모의 SMS 시연용): 환경변수 SHOW_DEMO_AUTH_CODE=1 또는 테스트 모드에서만 활성화
    app.config["SHOW_DEMO_AUTH_CODE"] = os.environ.get(
        "SHOW_DEMO_AUTH_CODE", "0"
    ).lower() in ("1", "true", "yes")

    if test_config:
        app.config.update(test_config)
        if app.config.get("TESTING") and "SHOW_DEMO_AUTH_CODE" not in test_config:
            app.config["SHOW_DEMO_AUTH_CODE"] = True

    # DB가 아직 없으면 자동 생성 + 초기 시딩, 기존 DB는 안전 마이그레이션
    if not os.path.exists(app.config["DATABASE"]):
        seed_database(app.config["DATABASE"])
    else:
        ensure_migrations(app.config["DATABASE"])

    app.teardown_appcontext(close_db)
    app.register_blueprint(admin_api_bp)
    app.register_blueprint(worker_api_bp)

    def _enrich_reservation(row):
        d = dict(row)
        d["status_label"] = STATUS_LABELS.get(d["status"], d["status"])
        d["payment_label"] = PAYMENT_LABELS.get(
            d.get("payment_status", "UNPAID"), "미결제"
        )
        d["phone"] = decrypt_phone(d["customer_phone_enc"])
        return d

    # ============================================================
    # 고객용 사이트 (Customer)
    # ============================================================
    @app.route("/")
    def customer_home():
        db = get_db()
        rows = db.execute(
            """
            SELECT rv.review_id, rv.rating, rv.content, rv.created_at,
                   rv.admin_reply, rv.reply_is_hidden, r.customer_name
            FROM reviews rv
            JOIN reservations r ON r.reservation_number = rv.reservation_number
            WHERE rv.is_hidden = 0
            ORDER BY rv.created_at DESC
            LIMIT 10
            """
        ).fetchall()
        reviews = [
            {
                "id": row["review_id"],
                "customer_name": mask_name(row["customer_name"]),
                "rating": row["rating"],
                "date": row["created_at"][:10],
                "content": row["content"],
                "admin_reply": None if row["reply_is_hidden"] else row["admin_reply"],
            }
            for row in rows
        ]
        avg_row = db.execute(
            "SELECT ROUND(AVG(rating), 1) AS avg_rating FROM reviews WHERE is_hidden = 0"
        ).fetchone()
        avg_rating = avg_row["avg_rating"] if avg_row and avg_row["avg_rating"] else 0.0
        inquiry_url = get_setting(db, "inquiry_channel_url", "https://open.kakao.com/")
        return render_template(
            "customer/index.html",
            reviews=reviews,
            avg_rating=avg_rating,
            inquiry_url=inquiry_url,
        )

    @app.route("/reserve")
    def customer_reserve():
        auth_sess = get_valid_customer_session()
        return render_template(
            "customer/reserve.html",
            auth_session=auth_sess,
            default_date=date.today().isoformat(),
        )

    @app.route("/reservations")
    def customer_reservations():
        auth_sess = get_valid_customer_session()
        reservations = []
        if auth_sess:
            db = get_db()
            rows = db.execute(
                """
                SELECT r.*, p.final_amount AS amount, p.payment_status
                FROM reservations r
                LEFT JOIN payments p ON p.reservation_number = r.reservation_number
                WHERE r.customer_phone_hash = ?
                ORDER BY r.reserved_date DESC, r.reserved_time DESC
                """,
                (auth_sess["phone_hash"],),
            ).fetchall()
            reservations = [_enrich_reservation(r) for r in rows]
        return render_template(
            "customer/reservations.html",
            auth_session=auth_sess,
            reservations=reservations,
        )

    @app.route("/results")
    def customer_results():
        auth_sess = get_valid_customer_session()
        results = []
        if auth_sess:
            db = get_db()
            rows = db.execute(
                """
                SELECT r.*, p.final_amount AS amount, p.payment_status
                FROM reservations r
                LEFT JOIN payments p ON p.reservation_number = r.reservation_number
                WHERE r.customer_phone_hash = ? AND r.status = 'COMPLETED'
                ORDER BY r.completed_at DESC
                """,
                (auth_sess["phone_hash"],),
            ).fetchall()
            for row in rows:
                item = _enrich_reservation(row)
                photos = db.execute(
                    "SELECT photo_type, image_url FROM work_photos WHERE reservation_number = ?",
                    (item["reservation_number"],),
                ).fetchall()
                item["before_photos"] = [
                    p["image_url"] for p in photos if p["photo_type"] == "BEFORE"
                ]
                item["after_photos"] = [
                    p["image_url"] for p in photos if p["photo_type"] == "AFTER"
                ]
                review = db.execute(
                    "SELECT * FROM reviews WHERE reservation_number = ?",
                    (item["reservation_number"],),
                ).fetchone()
                item["review"] = dict(review) if review else None
                results.append(item)
        return render_template(
            "customer/results.html",
            auth_session=auth_sess,
            reservations=results,
        )

    # ============================================================
    # 공통 휴대전화 본인인증 API (UC-20)
    # ============================================================
    @app.route("/api/auth/request-code", methods=["POST"])
    def api_auth_request_code():
        data = request.get_json(silent=True) or {}
        body, status = request_phone_code(data.get("phone", ""))
        return jsonify(body), status

    @app.route("/api/auth/verify-code", methods=["POST"])
    def api_auth_verify_code():
        data = request.get_json(silent=True) or {}
        body, status = verify_phone_code(
            data.get("session_id", ""), data.get("code", "")
        )
        return jsonify(body), status

    @app.route("/api/auth/status", methods=["GET"])
    def api_auth_status():
        auth_sess = get_valid_customer_session()
        if not auth_sess:
            return jsonify({"ok": True, "authenticated": False})
        return jsonify(
            {
                "ok": True,
                "authenticated": True,
                "phone": auth_sess["phone"],
                "remaining_minutes": auth_sess["remaining_minutes"],
            }
        )

    @app.route("/api/auth/logout", methods=["POST"])
    def api_auth_logout():
        session.pop("customer_auth_session_id", None)
        return jsonify({"ok": True})

    # ============================================================
    # 고객용 예약 / 취소 / 리뷰 API (UC-01 ~ UC-05)
    # ============================================================
    @app.route("/api/schedule/slots", methods=["GET"])
    def api_schedule_slots():
        target_date = (request.args.get("date") or date.today().isoformat()).strip()
        db = get_db()
        return jsonify({"ok": True, **get_date_slots(db, target_date)})

    @app.route("/api/reservations", methods=["POST"])
    def api_create_reservation():
        """UC-01: 청소 예약 신청 (작업 전 사진 필수, BEGIN IMMEDIATE 동시성 제어)."""
        auth_sess = get_valid_customer_session()
        if not auth_sess:
            return jsonify({"ok": False, "error": "휴대전화 본인인증이 필요합니다."}), 401

        reserved_date = (request.form.get("reserved_date") or "").strip()
        reserved_time = (request.form.get("reserved_time") or "").strip()
        customer_name = (request.form.get("customer_name") or "").strip()
        address = (request.form.get("address") or "").strip()
        customer_request = (request.form.get("customer_request") or "").strip()
        try:
            bathroom_count = int(request.form.get("bathroom_count") or 0)
        except ValueError:
            bathroom_count = 0

        if not reserved_date or not reserved_time:
            return jsonify({"ok": False, "error": "희망 날짜와 시간을 선택해주세요."}), 400
        if not customer_name or not address:
            return jsonify({"ok": False, "error": "이름과 청소할 주소를 입력해주세요."}), 400
        if bathroom_count < 1:
            return jsonify({"ok": False, "error": "화장실 개수는 1개 이상이어야 합니다."}), 400

        photos = [f for f in request.files.getlist("before_photos") if f and f.filename]
        if not photos:
            return jsonify({"ok": False, "error": "현재 화장실 사진(작업 전 사진)을 1장 이상 첨부해주세요."}), 400

        db = get_db()
        try:
            # 트랜잭션 격리 및 동시성 제어 (동일 시간대 중복 예약 방지)
            db.execute("BEGIN IMMEDIATE")
            schedule_info = get_date_slots(db, reserved_date)
            matched = next(
                (s for s in schedule_info["slots"] if s["time"] == reserved_time),
                None,
            )
            if not schedule_info["is_open"] or not matched or not matched["available"]:
                db.rollback()
                return (
                    jsonify(
                        {
                            "ok": False,
                            "code": "SLOT_FULL",
                            "error": "선택하신 시간대가 마감되었거나 예약 불가 상태입니다. 입력하신 정보는 유지되니 다른 시간대를 선택해주세요.",
                        }
                    ),
                    409,
                )

            res_no = generate_reservation_number(db, reserved_date)
            saved_urls = []
            for photo_file in photos:
                saved_urls.append(save_work_photo(photo_file, res_no, "BEFORE"))

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute(
                """
                INSERT INTO reservations (
                    reservation_number, customer_name, customer_phone_enc, customer_phone_hash,
                    address, bathroom_count, reserved_date, reserved_time, customer_request,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
                """,
                (
                    res_no,
                    customer_name,
                    encrypt_phone(auth_sess["phone"]),
                    auth_sess["phone_hash"],
                    address,
                    bathroom_count,
                    reserved_date,
                    reserved_time,
                    customer_request or None,
                    now_str,
                ),
            )
            # 결제 레코드 1:1 생성 (미결제 UNPAID)
            db.execute(
                """
                INSERT INTO payments (reservation_number, final_amount, payment_status)
                VALUES (?, NULL, 'UNPAID')
                """,
                (res_no,),
            )
            # 작업 전 사진 연결
            for url in saved_urls:
                db.execute(
                    """
                    INSERT INTO work_photos (reservation_number, photo_type, image_url, uploaded_at)
                    VALUES (?, 'BEFORE', ?, ?)
                    """,
                    (res_no, url, now_str),
                )

            db.commit()
            return (
                jsonify(
                    {
                        "ok": True,
                        "reservation_number": res_no,
                        "message": f"예약 신청이 완료되었습니다. (예약번호: {res_no})",
                    }
                ),
                201,
            )
        except ValueError as e:
            db.rollback()
            return jsonify({"ok": False, "error": str(e)}), 400
        except Exception:
            db.rollback()
            raise

    @app.route("/api/reservations/<reservation_number>/cancel", methods=["POST"])
    def api_customer_cancel_reservation(reservation_number):
        """UC-03: 고객 예약 취소 (영구 삭제 금지, 잔여 수용 건수 복구, PAID -> REFUND_PENDING)."""
        auth_sess = get_valid_customer_session()
        if not auth_sess:
            return jsonify({"ok": False, "error": "휴대전화 본인인증이 필요합니다."}), 401

        db = get_db()
        res = db.execute(
            "SELECT * FROM reservations WHERE reservation_number = ?",
            (reservation_number,),
        ).fetchone()
        if not res:
            return jsonify({"ok": False, "error": "예약 정보를 찾을 수 없습니다."}), 404
        if res["customer_phone_hash"] != auth_sess["phone_hash"]:
            return jsonify({"ok": False, "error": "본인의 예약만 취소할 수 있습니다."}), 403
        if res["status"] not in ("PENDING", "CONFIRMED"):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "예약 대기 또는 확정 상태인 예약만 취소할 수 있습니다.",
                    }
                ),
                400,
            )

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # 영구 삭제하지 않고 CANCELLED로 기록, 작업자 배정 목록에서 자동 제외 (assigned_worker_name은 보존)
        db.execute(
            """
            UPDATE reservations
            SET status = 'CANCELLED',
                cancelled_by = 'CUSTOMER',
                cancelled_at = ?,
                assigned_worker_id = NULL
            WHERE reservation_number = ?
            """,
            (now_str, reservation_number),
        )
        # 이미 결제 완료(PAID) 상태면 환불 대기(REFUND_PENDING)로 전환
        pay = db.execute(
            "SELECT payment_status FROM payments WHERE reservation_number = ?",
            (reservation_number,),
        ).fetchone()
        refund_pending = False
        if pay and pay["payment_status"] == "PAID":
            db.execute(
                """
                UPDATE payments
                SET payment_status = 'REFUND_PENDING'
                WHERE reservation_number = ?
                """,
                (reservation_number,),
            )
            refund_pending = True

        db.commit()
        msg = (
            "예약이 취소되었으며 결제 상태가 '환불 대기'로 전환되었습니다."
            if refund_pending
            else "예약이 취소되었습니다."
        )
        return jsonify({"ok": True, "refund_pending": refund_pending, "message": msg})

    @app.route("/api/reservations/<reservation_number>/review", methods=["POST", "PUT", "DELETE"])
    def api_customer_review(reservation_number):
        """UC-05: 고객 리뷰 등록 / 수정 / 삭제 (세션 검증, 완료 건 한정, 중복 작성 방지)."""
        auth_sess = get_valid_customer_session()
        if not auth_sess:
            return jsonify({"ok": False, "error": "휴대전화 본인인증이 필요합니다."}), 401

        db = get_db()
        res = db.execute(
            "SELECT * FROM reservations WHERE reservation_number = ?",
            (reservation_number,),
        ).fetchone()
        if not res:
            return jsonify({"ok": False, "error": "예약 정보를 찾을 수 없습니다."}), 404
        if res["customer_phone_hash"] != auth_sess["phone_hash"]:
            return jsonify({"ok": False, "error": "본인의 예약에 대해서만 리뷰를 관리할 수 있습니다."}), 403
        if res["status"] != "COMPLETED":
            return jsonify({"ok": False, "error": "청소가 완료된 예약 건에만 리뷰를 작성할 수 있습니다."}), 400

        existing = db.execute(
            "SELECT * FROM reviews WHERE reservation_number = ?", (reservation_number,)
        ).fetchone()

        if request.method == "DELETE":
            if not existing:
                return jsonify({"ok": False, "error": "삭제할 리뷰가 존재하지 않습니다."}), 404
            db.execute("DELETE FROM reviews WHERE reservation_number = ?", (reservation_number,))
            db.commit()
            return jsonify({"ok": True, "message": "리뷰가 삭제되었습니다."})

        data = request.get_json(silent=True) or {}
        try:
            rating = int(data.get("rating", 0))
        except (TypeError, ValueError):
            rating = 0
        content = (data.get("content") or "").strip()

        if rating < 1 or rating > 5:
            return jsonify({"ok": False, "error": "별점은 1~5점 사이로 선택해주세요."}), 400
        if not content:
            return jsonify({"ok": False, "error": "리뷰 내용을 입력해주세요."}), 400

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if request.method == "POST":
            if existing:
                return jsonify({"ok": False, "error": "이미 해당 예약에 등록된 리뷰가 있습니다."}), 409
            db.execute(
                """
                INSERT INTO reviews (reservation_number, rating, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (reservation_number, rating, content, now_str),
            )
            db.commit()
            return jsonify({"ok": True, "message": "리뷰가 등록되었습니다."}), 201

        # PUT (수정)
        if not existing:
            return jsonify({"ok": False, "error": "수정할 리뷰가 존재하지 않습니다."}), 404
        db.execute(
            """
            UPDATE reviews
            SET rating = ?, content = ?, updated_at = ?
            WHERE reservation_number = ?
            """,
            (rating, content, now_str, reservation_number),
        )
        db.commit()
        return jsonify({"ok": True, "message": "리뷰가 수정되었습니다."})

    # ============================================================
    # 통합 직원 로그인 (관리자/작업자 자동 분기, 권한 엄격 분리)
    # ============================================================
    @app.route("/login", methods=["GET", "POST"])
    def staff_login():
        if session.get("admin_id"):
            return redirect(url_for("admin_dashboard"))
        if session.get("worker_id"):
            return redirect(url_for("worker_home"))

        error = None
        if request.method == "POST":
            login_id = (request.form.get("login_id") or "").strip()
            password = request.form.get("password") or ""
            db = get_db()

            # 1) 관리자 계정 확인
            admin = db.execute(
                "SELECT * FROM admins WHERE login_id = ?", (login_id,)
            ).fetchone()
            if admin:
                if verify_password(admin["password_hash"], password):
                    session.pop("worker_id", None)
                    session.pop("worker_name", None)
                    session["admin_id"] = admin["admin_id"]
                    session["admin_name"] = admin["name"]
                    return redirect(url_for("admin_dashboard"))
                error = "아이디 또는 비밀번호가 일치하지 않습니다."
                return render_template("staff_login.html", error=error)

            # 2) 작업자 계정 확인
            worker = db.execute(
                "SELECT * FROM workers WHERE login_id = ?", (login_id,)
            ).fetchone()
            if worker and verify_password(worker["password_hash"], password):
                if not worker["is_active"]:
                    error = "비활성화된 작업자 계정입니다. 관리자에게 문의해주세요."
                else:
                    session.pop("admin_id", None)
                    session.pop("admin_name", None)
                    session["worker_id"] = worker["worker_id"]
                    session["worker_name"] = worker["name"]
                    return redirect(url_for("worker_home"))
            else:
                error = "아이디 또는 비밀번호가 일치하지 않습니다."

        return render_template("staff_login.html", error=error)

    # ============================================================
    # 관리자용 사이트 (Admin - UC-07 ~ UC-16)
    # ============================================================
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if session.get("admin_id"):
            return redirect(url_for("admin_dashboard"))
        error = None
        if request.method == "POST":
            login_id = (request.form.get("login_id") or "").strip()
            password = request.form.get("password") or ""
            db = get_db()
            admin = db.execute(
                "SELECT * FROM admins WHERE login_id = ?", (login_id,)
            ).fetchone()
            if admin and verify_password(admin["password_hash"], password):
                session["admin_id"] = admin["admin_id"]
                session["admin_name"] = admin["name"]
                return redirect(url_for("admin_dashboard"))
            error = "아이디 또는 비밀번호가 일치하지 않습니다."
        return render_template("admin/login.html", error=error)

    @app.route("/admin/logout")
    def admin_logout():
        session.pop("admin_id", None)
        session.pop("admin_name", None)
        return redirect(url_for("staff_login"))

    @app.route("/admin")
    @admin_required
    def admin_dashboard():
        db = get_db()
        today_str = date.today().isoformat()

        today_total = db.execute(
            "SELECT COUNT(*) FROM reservations WHERE reserved_date = ?", (today_str,)
        ).fetchone()[0]
        pending_count = db.execute(
            "SELECT COUNT(*) FROM reservations WHERE status = 'PENDING'"
        ).fetchone()[0]
        completed_count = db.execute(
            "SELECT COUNT(*) FROM reservations WHERE status = 'COMPLETED'"
        ).fetchone()[0]
        paid_today = db.execute(
            """
            SELECT COALESCE(SUM(final_amount), 0)
            FROM payments
            WHERE payment_status = 'PAID' AND substr(paid_at, 1, 10) = ?
            """,
            (today_str,),
        ).fetchone()[0]
        refunded_today = db.execute(
            """
            SELECT COALESCE(SUM(final_amount), 0)
            FROM payments
            WHERE payment_status = 'REFUNDED' AND substr(refunded_at, 1, 10) = ?
            """,
            (today_str,),
        ).fetchone()[0]

        kpi = {
            "today_total": today_total,
            "pending_count": pending_count,
            "completed_count": completed_count,
            "today_revenue": paid_today - refunded_today,
        }

        res_rows = db.execute(
            """
            SELECT r.*, p.final_amount AS amount, p.payment_status
            FROM reservations r
            LEFT JOIN payments p ON p.reservation_number = r.reservation_number
            ORDER BY r.created_at DESC
            """
        ).fetchall()
        reservations = [_enrich_reservation(r) for r in res_rows]

        worker_rows = db.execute(
            """
            SELECT w.*,
                   (SELECT COUNT(*) FROM reservations r
                    WHERE r.assigned_worker_id = w.worker_id
                      AND r.reserved_date = ?
                      AND r.status IN ('CONFIRMED', 'COMPLETED')) AS today_count
            FROM workers w
            ORDER BY w.worker_id ASC
            """,
            (today_str,),
        ).fetchall()
        workers = [dict(w) for w in worker_rows]

        rev_rows = db.execute(
            """
            SELECT rv.*, r.customer_name
            FROM reviews rv
            JOIN reservations r ON r.reservation_number = rv.reservation_number
            ORDER BY rv.created_at DESC
            """
        ).fetchall()
        reviews = [
            {
                "id": row["review_id"],
                "reservation_number": row["reservation_number"],
                "customer_name": mask_name(row["customer_name"]),
                "rating": row["rating"],
                "date": row["created_at"][:10],
                "content": row["content"],
                "is_hidden": bool(row["is_hidden"]),
                "hidden_reason": row["hidden_reason"],
                "admin_reply": row["admin_reply"],
                "reply_is_hidden": bool(row["reply_is_hidden"]),
            }
            for row in rev_rows
        ]

        review_logs = [
            dict(l)
            for l in db.execute(
                "SELECT * FROM review_action_logs ORDER BY acted_at DESC LIMIT 30"
            ).fetchall()
        ]

        noti_rows = db.execute(
            "SELECT * FROM notifications ORDER BY sent_at DESC LIMIT 30"
        ).fetchall()
        notifications = [
            {
                "reservation_number": n["reservation_number"],
                "type_label": NOTI_TYPE_LABELS.get(
                    n["notification_type"], n["notification_type"]
                ),
                "channel_label": CHANNEL_LABELS.get(n["channel"], n["channel"]),
                "send_status": n["send_status"],
                "failure_reason": n["failure_reason"],
                "sent_at": n["sent_at"],
            }
            for n in noti_rows
        ]

        expenses = [
            dict(e)
            for e in db.execute(
                "SELECT * FROM operating_expenses ORDER BY expense_date DESC LIMIT 50"
            ).fetchall()
        ]
        noti_mode = get_setting(db, "notification_mode", "ALIMTALK_OK")

        return render_template(
            "admin/dashboard.html",
            admin_name=session.get("admin_name", "관리자"),
            today=today_str,
            month_start=date.today().replace(day=1).isoformat(),
            kpi=kpi,
            reservations=reservations,
            workers=workers,
            reviews=reviews,
            review_logs=review_logs,
            notifications=notifications,
            expenses=expenses,
            notification_mode=noti_mode,
        )

    # ============================================================
    # 작업자용 사이트 (Worker - UC-17 ~ UC-19, UC-22)
    # ============================================================
    @app.route("/worker/login", methods=["GET", "POST"])
    def worker_login():
        if session.get("worker_id"):
            return redirect(url_for("worker_home"))
        error = None
        if request.method == "POST":
            login_id = (request.form.get("login_id") or "").strip()
            password = request.form.get("password") or ""
            db = get_db()
            worker = db.execute(
                "SELECT * FROM workers WHERE login_id = ?", (login_id,)
            ).fetchone()
            if not worker or not verify_password(worker["password_hash"], password):
                error = "아이디 또는 비밀번호가 일치하지 않습니다."
            elif not worker["is_active"]:
                error = "비활성화된 작업자 계정입니다. 관리자에게 문의해주세요."
            else:
                session["worker_id"] = worker["worker_id"]
                session["worker_name"] = worker["name"]
                return redirect(url_for("worker_home"))
        return render_template("worker/login.html", error=error)

    @app.route("/worker/logout")
    def worker_logout():
        session.pop("worker_id", None)
        session.pop("worker_name", None)
        return redirect(url_for("staff_login"))

    @app.route("/worker")
    @worker_required
    def worker_home():
        db = get_db()
        worker_id = session["worker_id"]
        rows = db.execute(
            """
            SELECT r.*, p.final_amount AS amount, p.payment_status
            FROM reservations r
            LEFT JOIN payments p ON p.reservation_number = r.reservation_number
            WHERE r.assigned_worker_id = ? AND r.status IN ('CONFIRMED', 'COMPLETED')
            ORDER BY CASE WHEN r.status = 'CONFIRMED' THEN 0 ELSE 1 END,
                     r.reserved_date ASC, r.reserved_time ASC
            """,
            (worker_id,),
        ).fetchall()
        assigned = []
        for row in rows:
            item = _enrich_reservation(row)
            photos = db.execute(
                "SELECT photo_type, image_url FROM work_photos WHERE reservation_number = ?",
                (item["reservation_number"],),
            ).fetchall()
            item["before_photos"] = [p["image_url"] for p in photos if p["photo_type"] == "BEFORE"]
            item["after_photos"] = [p["image_url"] for p in photos if p["photo_type"] == "AFTER"]
            assigned.append(item)

        unavail_rows = db.execute(
            """
            SELECT * FROM worker_unavailable_schedules
            WHERE worker_id = ?
            ORDER BY target_date ASC
            """,
            (worker_id,),
        ).fetchall()
        unavailable_list = [dict(u) for u in unavail_rows]

        return render_template(
            "worker/index.html",
            worker_name=session.get("worker_name", "작업자"),
            assigned=assigned,
            unavailable_list=unavailable_list,
        )

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5001)

