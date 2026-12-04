"""작업자 전용 REST API Blueprint (UC-18, UC-19, UC-22)."""
from datetime import datetime
from flask import Blueprint, jsonify, request, session

from database import get_db
from security import hash_password, verify_password
from services.auth import worker_required
from services.schedule import _overlaps, _to_minutes
from services.uploads import save_work_photo

worker_api_bp = Blueprint("worker_api", __name__, url_prefix="/api/worker")


def _get_slot_interval(db, target_date: str) -> int:
    row = db.execute(
        "SELECT slot_interval_minutes FROM operating_schedules WHERE target_date = ?",
        (target_date,),
    ).fetchone()
    return int(row["slot_interval_minutes"]) if row else 120


def _has_confirmed_conflict(
    db, worker_id: int, target_date: str, is_all_day: bool, start_time: str | None, end_time: str | None
) -> list[dict]:
    """해당 날짜·시간대에 작업자에게 이미 배정된 확정(CONFIRMED) 예약 충돌 여부 확인."""
    rows = db.execute(
        """
        SELECT reservation_number, reserved_time, address
        FROM reservations
        WHERE assigned_worker_id = ? AND reserved_date = ? AND status = 'CONFIRMED'
        """,
        (worker_id, target_date),
    ).fetchall()
    if not rows:
        return []
    if is_all_day:
        return [dict(r) for r in rows]

    interval = _get_slot_interval(db, target_date)
    u_start = _to_minutes(start_time)
    u_end = _to_minutes(end_time)
    conflicts = []
    for r in rows:
        r_start = _to_minutes(r["reserved_time"])
        r_end = r_start + interval
        if _overlaps(u_start, u_end, r_start, r_end):
            conflicts.append(dict(r))
    return conflicts


# ============================================================
# UC-18: 배정 작업 상세 조회 (작업 전 사진 포함)
# ============================================================
@worker_api_bp.route("/jobs/<reservation_number>", methods=["GET"])
@worker_required
def get_job_detail(reservation_number):
    db = get_db()
    worker_id = session["worker_id"]
    res = db.execute(
        "SELECT * FROM reservations WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchone()
    if not res:
        return jsonify({"ok": False, "error": "예약 정보를 찾을 수 없습니다."}), 404
    if res["assigned_worker_id"] != worker_id:
        return jsonify({"ok": False, "error": "본인에게 배정된 작업만 조회할 수 있습니다."}), 403

    photos = db.execute(
        "SELECT photo_id, photo_type, image_url, uploaded_at FROM work_photos WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchall()
    return jsonify(
        {
            "ok": True,
            "job": {
                "reservation_number": res["reservation_number"],
                "reserved_date": res["reserved_date"],
                "reserved_time": res["reserved_time"],
                "address": res["address"],
                "bathroom_count": res["bathroom_count"],
                "customer_request": res["customer_request"],
                "status": res["status"],
                "work_note": res["work_note"],
                "before_photos": [p["image_url"] for p in photos if p["photo_type"] == "BEFORE"],
                "after_photos": [p["image_url"] for p in photos if p["photo_type"] == "AFTER"],
            },
        }
    )


# ============================================================
# UC-19: 작업 결과 등록 및 완료 처리 (작업 후 사진 필수, 별도 알림 미발송)
# ============================================================
@worker_api_bp.route("/jobs/<reservation_number>/complete", methods=["POST"])
@worker_required
def complete_job(reservation_number):
    db = get_db()
    worker_id = session["worker_id"]
    res = db.execute(
        "SELECT * FROM reservations WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchone()
    if not res:
        return jsonify({"ok": False, "error": "예약 정보를 찾을 수 없습니다."}), 404
    if res["assigned_worker_id"] != worker_id:
        return jsonify({"ok": False, "error": "본인에게 배정된 작업만 완료 처리할 수 있습니다."}), 403
    if res["status"] != "CONFIRMED":
        return jsonify({"ok": False, "error": "확정 상태인 작업만 완료 처리할 수 있습니다."}), 400

    photos = [f for f in request.files.getlist("after_photos") if f and f.filename]
    if not photos:
        return jsonify({"ok": False, "error": "작업 후 사진을 1장 이상 등록해야 완료 처리할 수 있습니다."}), 400

    work_note = (request.form.get("work_note") or "").strip()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    try:
        saved_urls = [save_work_photo(f, reservation_number, "AFTER") for f in photos]
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    for url in saved_urls:
        db.execute(
            """
            INSERT INTO work_photos (reservation_number, photo_type, image_url, uploaded_at)
            VALUES (?, 'AFTER', ?, ?)
            """,
            (reservation_number, url, now_str),
        )
    db.execute(
        """
        UPDATE reservations
        SET status = 'COMPLETED',
            work_note = ?,
            completed_at = ?
        WHERE reservation_number = ?
        """,
        (work_note or None, now_str, reservation_number),
    )
    db.commit()
    return jsonify(
        {
            "ok": True,
            "after_photos": saved_urls,
            "message": "작업 후 사진 등록 및 작업 완료 처리가 완료되었습니다.",
        }
    )


@worker_api_bp.route("/jobs/<reservation_number>/after-photo", methods=["POST"])
@worker_required
def update_after_photo(reservation_number):
    """UC-19 대안 흐름: 완료 처리 후 작업 후 사진 보완·재등록."""
    db = get_db()
    worker_id = session["worker_id"]
    res = db.execute(
        "SELECT * FROM reservations WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchone()
    if not res:
        return jsonify({"ok": False, "error": "예약 정보를 찾을 수 없습니다."}), 404
    if res["assigned_worker_id"] != worker_id:
        return jsonify({"ok": False, "error": "본인에게 배정된 작업만 수정할 수 있습니다."}), 403
    if res["status"] != "COMPLETED":
        return jsonify({"ok": False, "error": "완료된 작업의 사진만 보완 수정할 수 있습니다."}), 400

    photos = [f for f in request.files.getlist("after_photos") if f and f.filename]
    if not photos:
        return jsonify({"ok": False, "error": "보완할 작업 후 사진을 선택해주세요."}), 400

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        saved_urls = [save_work_photo(f, reservation_number, "AFTER") for f in photos]
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    # 기존 AFTER 사진을 새 사진으로 교체
    db.execute(
        "DELETE FROM work_photos WHERE reservation_number = ? AND photo_type = 'AFTER'",
        (reservation_number,),
    )
    for url in saved_urls:
        db.execute(
            """
            INSERT INTO work_photos (reservation_number, photo_type, image_url, uploaded_at)
            VALUES (?, 'AFTER', ?, ?)
            """,
            (reservation_number, url, now_str),
        )
    db.commit()
    return jsonify({"ok": True, "after_photos": saved_urls, "message": "작업 후 사진이 업데이트되었습니다."})


@worker_api_bp.route("/jobs/<reservation_number>/note", methods=["PUT"])
@worker_required
def update_work_note(reservation_number):
    """완료된 작업의 현장 특이사항(work_note) 수정."""
    db = get_db()
    worker_id = session["worker_id"]
    res = db.execute(
        "SELECT * FROM reservations WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchone()
    if not res:
        return jsonify({"ok": False, "error": "예약 정보를 찾을 수 없습니다."}), 404
    if res["assigned_worker_id"] != worker_id:
        return jsonify({"ok": False, "error": "본인에게 배정된 작업만 수정할 수 있습니다."}), 403
    if res["status"] != "COMPLETED":
        return jsonify({"ok": False, "error": "완료된 작업의 특이사항만 수정할 수 있습니다."}), 400

    data = request.get_json(silent=True) or {}
    work_note = (data.get("work_note") or "").strip()
    db.execute(
        "UPDATE reservations SET work_note = ? WHERE reservation_number = ?",
        (work_note or None, reservation_number),
    )
    db.commit()
    return jsonify({"ok": True, "work_note": work_note, "message": "현장 특이사항이 저장되었습니다."})


@worker_api_bp.route("/password", methods=["PUT"])
@worker_required
def change_own_password():
    """작업자 본인 비밀번호 변경."""
    data = request.get_json(silent=True) or {}
    current_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""
    if len(new_pw) < 4:
        return jsonify({"ok": False, "error": "새 비밀번호는 4자 이상이어야 합니다."}), 400

    db = get_db()
    worker = db.execute(
        "SELECT * FROM workers WHERE worker_id = ?", (session["worker_id"],)
    ).fetchone()
    if not worker or not verify_password(worker["password_hash"], current_pw):
        return jsonify({"ok": False, "error": "현재 비밀번호가 일치하지 않습니다."}), 400

    db.execute(
        "UPDATE workers SET password_hash = ? WHERE worker_id = ?",
        (hash_password(new_pw), session["worker_id"]),
    )
    db.commit()
    return jsonify({"ok": True, "message": "비밀번호가 변경되었습니다."})


# ============================================================
# UC-22: 작업 불가 일정 관리 (등록, 조회, 수정, 삭제)
# ============================================================
@worker_api_bp.route("/unavailable", methods=["GET", "POST"])
@worker_required
def manage_unavailable():
    db = get_db()
    worker_id = session["worker_id"]

    if request.method == "GET":
        rows = db.execute(
            "SELECT * FROM worker_unavailable_schedules WHERE worker_id = ? ORDER BY target_date ASC",
            (worker_id,),
        ).fetchall()
        return jsonify({"ok": True, "schedules": [dict(r) for r in rows]})

    data = request.get_json(silent=True) or {}
    target_date = (data.get("target_date") or "").strip()
    is_all_day = bool(data.get("is_all_day", True))
    start_time = None if is_all_day else (data.get("start_time") or "").strip()
    end_time = None if is_all_day else (data.get("end_time") or "").strip()
    reason = (data.get("reason") or "").strip()

    if not target_date:
        return jsonify({"ok": False, "error": "불가 날짜를 선택해주세요."}), 400
    if not is_all_day:
        if not start_time or not end_time or _to_minutes(start_time) >= _to_minutes(end_time):
            return jsonify({"ok": False, "error": "시작·종료 시간을 올바르게 입력해주세요."}), 400

    conflicts = _has_confirmed_conflict(db, worker_id, target_date, is_all_day, start_time, end_time)
    if conflicts:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "WORKER_SCHEDULE_CONFLICT",
                    "error": "해당 시간에 배정된 확정 예약이 있습니다. 관리자에게 먼저 일정 조율을 요청해 주세요.",
                    "conflicts": conflicts,
                }
            ),
            409,
        )

    cur = db.execute(
        """
        INSERT INTO worker_unavailable_schedules (worker_id, target_date, is_all_day, start_time, end_time, reason)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (worker_id, target_date, 1 if is_all_day else 0, start_time, end_time, reason or None),
    )
    db.commit()
    return jsonify({"ok": True, "unavailable_id": cur.lastrowid, "message": "작업 불가 일정이 등록되었습니다."}), 201


@worker_api_bp.route("/unavailable/<int:unavailable_id>", methods=["PUT", "DELETE"])
@worker_required
def modify_unavailable(unavailable_id):
    db = get_db()
    worker_id = session["worker_id"]
    existing = db.execute(
        "SELECT * FROM worker_unavailable_schedules WHERE unavailable_id = ?",
        (unavailable_id,),
    ).fetchone()
    if not existing:
        return jsonify({"ok": False, "error": "불가 일정을 찾을 수 없습니다."}), 404
    if existing["worker_id"] != worker_id:
        return jsonify({"ok": False, "error": "본인의 불가 일정만 수정·삭제할 수 있습니다."}), 403

    if request.method == "DELETE":
        db.execute("DELETE FROM worker_unavailable_schedules WHERE unavailable_id = ?", (unavailable_id,))
        db.commit()
        return jsonify({"ok": True, "message": "작업 불가 일정이 삭제되었습니다. (근무 가능 상태로 복구)"})

    data = request.get_json(silent=True) or {}
    target_date = (data.get("target_date") or existing["target_date"]).strip()
    is_all_day = bool(data["is_all_day"]) if "is_all_day" in data else bool(existing["is_all_day"])
    start_time = None if is_all_day else (data.get("start_time") or existing["start_time"] or "").strip()
    end_time = None if is_all_day else (data.get("end_time") or existing["end_time"] or "").strip()
    reason = data.get("reason", existing["reason"])

    if not is_all_day:
        if not start_time or not end_time or _to_minutes(start_time) >= _to_minutes(end_time):
            return jsonify({"ok": False, "error": "시작·종료 시간을 올바르게 입력해주세요."}), 400

    conflicts = _has_confirmed_conflict(db, worker_id, target_date, is_all_day, start_time, end_time)
    if conflicts:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "WORKER_SCHEDULE_CONFLICT",
                    "error": "해당 시간에 배정된 확정 예약이 있습니다. 관리자에게 먼저 일정 조율을 요청해 주세요.",
                    "conflicts": conflicts,
                }
            ),
            409,
        )

    db.execute(
        """
        UPDATE worker_unavailable_schedules
        SET target_date = ?, is_all_day = ?, start_time = ?, end_time = ?, reason = ?
        WHERE unavailable_id = ?
        """,
        (target_date, 1 if is_all_day else 0, start_time, end_time, reason, unavailable_id),
    )
    db.commit()
    return jsonify({"ok": True, "message": "작업 불가 일정이 수정되었습니다."})
