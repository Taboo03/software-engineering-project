"""관리자 전용 REST API Blueprint (UC-09 ~ UC-16, UC-21)."""
from datetime import date, datetime
from flask import Blueprint, jsonify, request, session

from database import get_db, get_setting, set_setting
from security import decrypt_phone, hash_password
from services.auth import admin_required
from services.external import send_reservation_notification
from services.schedule import (
    _overlaps,
    _to_hhmm,
    _to_minutes,
    get_available_workers_for_slot,
    get_date_slots,
)

admin_api_bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")


def _get_slot_interval(db, target_date: str) -> int:
    row = db.execute(
        "SELECT slot_interval_minutes FROM operating_schedules WHERE target_date = ?",
        (target_date,),
    ).fetchone()
    return int(row["slot_interval_minutes"]) if row else 120


# ============================================================
# UC-09 / UC-10 / UC-21: 예약 상세 조회, 확정, 수정, 취소
# ============================================================
@admin_api_bp.route("/reservations/<reservation_number>", methods=["GET"])
@admin_required
def get_reservation_detail(reservation_number):
    db = get_db()
    row = db.execute(
        """
        SELECT r.*, p.final_amount AS amount, p.payment_status, p.paid_at, p.refunded_at
        FROM reservations r
        LEFT JOIN payments p ON p.reservation_number = r.reservation_number
        WHERE r.reservation_number = ?
        """,
        (reservation_number,),
    ).fetchone()
    if not row:
        return jsonify({"ok": False, "error": "예약을 찾을 수 없습니다."}), 404

    detail = dict(row)
    detail["phone"] = decrypt_phone(detail["customer_phone_enc"])
    photos = db.execute(
        "SELECT photo_type, image_url, uploaded_at FROM work_photos WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchall()
    detail["before_photos"] = [p["image_url"] for p in photos if p["photo_type"] == "BEFORE"]
    detail["after_photos"] = [p["image_url"] for p in photos if p["photo_type"] == "AFTER"]

    interval = _get_slot_interval(db, detail["reserved_date"])
    available_workers = get_available_workers_for_slot(
        db,
        detail["reserved_date"],
        detail["reserved_time"],
        interval,
        exclude_reservation=reservation_number,
    )
    return jsonify({"ok": True, "reservation": detail, "available_workers": available_workers})


@admin_api_bp.route("/reservations/<reservation_number>/confirm", methods=["POST"])
@admin_required
def confirm_reservation(reservation_number):
    """UC-10 + UC-21: 예약 확정 (최종 금액 + 배정 가능 작업자 검증 + 동시 배정 방지 + 알림 발송)."""
    data = request.get_json(silent=True) or {}
    try:
        final_amount = int(data.get("final_amount", 0))
        worker_id = int(data.get("worker_id", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "최종 금액과 담당 작업자를 올바르게 입력해주세요."}), 400

    if final_amount <= 0 or worker_id <= 0:
        return jsonify({"ok": False, "error": "최종 금액(양수)과 담당 작업자를 지정해주세요."}), 400

    admin_notice = (data.get("admin_notice") or "").strip()
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        res = db.execute(
            "SELECT * FROM reservations WHERE reservation_number = ?",
            (reservation_number,),
        ).fetchone()
        if not res:
            db.rollback()
            return jsonify({"ok": False, "error": "예약을 찾을 수 없습니다."}), 404
        if res["status"] != "PENDING":
            db.rollback()
            return jsonify({"ok": False, "error": "예약 대기 상태인 예약만 확정할 수 있습니다."}), 400

        interval = _get_slot_interval(db, res["reserved_date"])
        available_workers = get_available_workers_for_slot(
            db, res["reserved_date"], res["reserved_time"], interval
        )
        matched_worker = next((w for w in available_workers if w["worker_id"] == worker_id), None)
        if not matched_worker:
            db.rollback()
            return (
                jsonify(
                    {
                        "ok": False,
                        "code": "WORKER_CONFLICT",
                        "error": "선택한 작업자는 비활성 상태이거나 해당 시간대에 이미 배정/불가 일정이 있습니다. 배정 가능 작업자를 다시 선택해주세요.",
                        "available_workers": available_workers,
                    }
                ),
                409,
            )

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            """
            UPDATE reservations
            SET status = 'CONFIRMED',
                assigned_worker_id = ?,
                assigned_worker_name = ?,
                admin_notice = COALESCE(NULLIF(?, ''), admin_notice),
                confirmed_at = ?
            WHERE reservation_number = ?
            """,
            (
                matched_worker["worker_id"],
                matched_worker["name"],
                admin_notice,
                now_str,
                reservation_number,
            ),
        )
        db.execute(
            "UPDATE payments SET final_amount = ? WHERE reservation_number = ?",
            (final_amount, reservation_number),
        )

        phone = decrypt_phone(res["customer_phone_enc"])
        msg = (
            f"[예약 확정] {reservation_number} / {res['reserved_date']} {res['reserved_time']} / "
            f"{res['address']} / 최종 금액 {final_amount:,}원 / 담당자 {matched_worker['name']}"
        )
        if admin_notice:
            msg += f" / 안내: {admin_notice}"

        noti_logs = send_reservation_notification(
            db, reservation_number, phone, "CONFIRM", msg
        )
        db.commit()
        return jsonify(
            {
                "ok": True,
                "message": "예약이 확정되었으며 고객에게 확정 알림이 발송되었습니다.",
                "notifications": noti_logs,
            }
        )
    except Exception:
        db.rollback()
        raise


@admin_api_bp.route("/reservations/<reservation_number>", methods=["PUT"])
@admin_required
def update_reservation(reservation_number):
    """UC-09: 예약 수정(일시/금액/작업자/요청사항/안내사항) + 확정 예약 핵심 조건 변경 시 UC-21 알림 재발송."""
    data = request.get_json(silent=True) or {}
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        res = db.execute(
            """
            SELECT r.*, p.final_amount
            FROM reservations r
            LEFT JOIN payments p ON p.reservation_number = r.reservation_number
            WHERE r.reservation_number = ?
            """,
            (reservation_number,),
        ).fetchone()
        if not res:
            db.rollback()
            return jsonify({"ok": False, "error": "예약을 찾을 수 없습니다."}), 404

        new_date = (data.get("reserved_date") or res["reserved_date"]).strip()
        new_time = (data.get("reserved_time") or res["reserved_time"]).strip()
        new_request = (
            data["customer_request"].strip()
            if "customer_request" in data and data["customer_request"] is not None
            else res["customer_request"]
        )
        new_notice = (
            data["admin_notice"].strip()
            if "admin_notice" in data and data["admin_notice"] is not None
            else res["admin_notice"]
        )
        new_amount = res["final_amount"]
        if "final_amount" in data and data["final_amount"] not in (None, ""):
            try:
                new_amount = int(data["final_amount"])
            except (TypeError, ValueError):
                db.rollback()
                return jsonify({"ok": False, "error": "최종 금액은 숫자로 입력해주세요."}), 400
            if new_amount <= 0:
                db.rollback()
                return jsonify({"ok": False, "error": "최종 금액은 0보다 커야 합니다."}), 400

        new_worker_id = res["assigned_worker_id"]
        new_worker_name = res["assigned_worker_name"]
        worker_changed = False
        if "worker_id" in data and data["worker_id"] not in (None, ""):
            try:
                req_wid = int(data["worker_id"])
            except (TypeError, ValueError):
                db.rollback()
                return jsonify({"ok": False, "error": "올바른 작업자를 선택해주세요."}), 400
            if req_wid != res["assigned_worker_id"]:
                worker_changed = True
                new_worker_id = req_wid

        datetime_changed = (new_date != res["reserved_date"]) or (new_time != res["reserved_time"])
        amount_changed = new_amount != res["final_amount"]

        # 일시 변경 시 새 시간대 수용량 검증
        if datetime_changed:
            if res["status"] in ("COMPLETED", "CANCELLED"):
                db.rollback()
                return jsonify({"ok": False, "error": "완료 또는 취소된 예약의 일시는 변경할 수 없습니다."}), 400
            sched_info = get_date_slots(db, new_date)
            slot = next((s for s in sched_info["slots"] if s["time"] == new_time), None)
            if not sched_info["is_open"] or not slot or not slot["available"]:
                db.rollback()
                return jsonify({"ok": False, "error": "변경하려는 시간대는 마감되었거나 예약 불가 상태입니다."}), 409

        # 작업자 변경 또는 확정 예약 일시 변경 시 작업자 가용성 검증
        if new_worker_id and (worker_changed or (datetime_changed and res["status"] == "CONFIRMED")):
            interval = _get_slot_interval(db, new_date)
            available_workers = get_available_workers_for_slot(
                db, new_date, new_time, interval, exclude_reservation=reservation_number
            )
            matched = next((w for w in available_workers if w["worker_id"] == new_worker_id), None)
            if not matched:
                db.rollback()
                return (
                    jsonify(
                        {
                            "ok": False,
                            "error": "선택한 작업자는 해당 일시에 배정할 수 없습니다. (비활성/불가 일정/타 예약 충돌)",
                            "available_workers": available_workers,
                        }
                    ),
                    409,
                )
            new_worker_name = matched["name"]

        db.execute(
            """
            UPDATE reservations
            SET reserved_date = ?,
                reserved_time = ?,
                customer_request = ?,
                admin_notice = ?,
                assigned_worker_id = ?,
                assigned_worker_name = ?
            WHERE reservation_number = ?
            """,
            (
                new_date,
                new_time,
                new_request,
                new_notice,
                new_worker_id,
                new_worker_name,
                reservation_number,
            ),
        )
        if amount_changed:
            db.execute(
                "UPDATE payments SET final_amount = ? WHERE reservation_number = ?",
                (new_amount, reservation_number),
            )

        noti_logs = []
        # 확정 예약의 핵심 조건(일시/금액/담당 작업자) 변경 시 UC-21 변경 안내 재발송
        if res["status"] == "CONFIRMED" and (datetime_changed or amount_changed or worker_changed):
            phone = decrypt_phone(res["customer_phone_enc"])
            msg = (
                f"[예약 변경 안내] {reservation_number} / 변경 일시: {new_date} {new_time} / "
                f"최종 금액: {new_amount:,}원 / 담당자: {new_worker_name}"
            )
            noti_logs = send_reservation_notification(
                db, reservation_number, phone, "CHANGE", msg
            )

        db.commit()
        return jsonify(
            {
                "ok": True,
                "message": "예약 정보가 저장되었습니다.",
                "notifications": noti_logs,
            }
        )
    except Exception:
        db.rollback()
        raise


@admin_api_bp.route("/reservations/<reservation_number>/cancel", methods=["POST"])
@admin_required
def admin_cancel_reservation(reservation_number):
    """UC-09 + UC-21: 관리자 예약 취소 (환불 대기 전환 + 취소 알림 발송)."""
    db = get_db()
    res = db.execute(
        "SELECT * FROM reservations WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchone()
    if not res:
        return jsonify({"ok": False, "error": "예약을 찾을 수 없습니다."}), 404
    if res["status"] not in ("PENDING", "CONFIRMED"):
        return jsonify({"ok": False, "error": "대기 또는 확정 상태인 예약만 취소할 수 있습니다."}), 400

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        """
        UPDATE reservations
        SET status = 'CANCELLED',
            cancelled_by = 'ADMIN',
            cancelled_at = ?,
            assigned_worker_id = NULL
        WHERE reservation_number = ?
        """,
        (now_str, reservation_number),
    )

    pay = db.execute(
        "SELECT payment_status FROM payments WHERE reservation_number = ?",
        (reservation_number,),
    ).fetchone()
    refund_pending = False
    if pay and pay["payment_status"] == "PAID":
        db.execute(
            "UPDATE payments SET payment_status = 'REFUND_PENDING' WHERE reservation_number = ?",
            (reservation_number,),
        )
        refund_pending = True

    phone = decrypt_phone(res["customer_phone_enc"])
    msg = f"[예약 취소 안내] {reservation_number} ({res['reserved_date']} {res['reserved_time']}) 예약이 관리자에 의해 취소되었습니다."
    noti_logs = send_reservation_notification(
        db, reservation_number, phone, "ADMIN_CANCEL", msg
    )
    db.commit()
    return jsonify(
        {
            "ok": True,
            "refund_pending": refund_pending,
            "notifications": noti_logs,
            "message": "예약이 취소되었으며 고객에게 취소 알림이 발송되었습니다.",
        }
    )


# ============================================================
# UC-11: 영업 일정, 시간 간격, 수동 차단 및 작업자 통합 일정 조회
# ============================================================
@admin_api_bp.route("/schedule/month", methods=["GET"])
@admin_required
def get_admin_schedule_month():
    """월간 캘린더용 날짜별 영업시간·휴무·차단·예약·작업자불가 요약 조회."""
    today = date.today()
    try:
        year = int(request.args.get("year", today.year))
        month = int(request.args.get("month", today.month))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "올바른 연/월을 입력해주세요."}), 400

    prefix = f"{year:04d}-{month:02d}-"
    db = get_db()

    sched_rows = db.execute(
        "SELECT * FROM operating_schedules WHERE target_date LIKE ? ORDER BY target_date",
        (prefix + "%",),
    ).fetchall()
    days = {}
    sched_id_to_date = {}
    for s in sched_rows:
        d = s["target_date"]
        sched_id_to_date[s["schedule_id"]] = d
        days[d] = {
            "target_date": d,
            "open_time": s["open_time"],
            "close_time": s["close_time"],
            "slot_interval_minutes": s["slot_interval_minutes"],
            "is_closed_all_day": bool(s["is_closed_all_day"]),
            "block_count": 0,
            "reservation_count": 0,
            "unavailable_count": 0,
        }

    # 수동 차단 건수
    if sched_id_to_date:
        placeholders = ",".join("?" for _ in sched_id_to_date)
        blk_rows = db.execute(
            f"SELECT schedule_id, COUNT(*) AS cnt FROM blocked_time_slots WHERE schedule_id IN ({placeholders}) GROUP BY schedule_id",
            tuple(sched_id_to_date.keys()),
        ).fetchall()
        for b in blk_rows:
            d = sched_id_to_date.get(b["schedule_id"])
            if d in days:
                days[d]["block_count"] = b["cnt"]

    # 대기/확정 예약 건수
    res_rows = db.execute(
        """
        SELECT reserved_date, COUNT(*) AS cnt
        FROM reservations
        WHERE reserved_date LIKE ? AND status IN ('PENDING', 'CONFIRMED')
        GROUP BY reserved_date
        """,
        (prefix + "%",),
    ).fetchall()
    for r in res_rows:
        d = r["reserved_date"]
        if d not in days:
            days[d] = {
                "target_date": d,
                "open_time": None,
                "close_time": None,
                "slot_interval_minutes": None,
                "is_closed_all_day": False,
                "block_count": 0,
                "reservation_count": 0,
                "unavailable_count": 0,
            }
        days[d]["reservation_count"] = r["cnt"]

    # 작업자 불가 일정 건수
    unav_rows = db.execute(
        """
        SELECT target_date, COUNT(*) AS cnt
        FROM worker_unavailable_schedules
        WHERE target_date LIKE ?
        GROUP BY target_date
        """,
        (prefix + "%",),
    ).fetchall()
    for u in unav_rows:
        d = u["target_date"]
        if d in days:
            days[d]["unavailable_count"] = u["cnt"]

    return jsonify({"ok": True, "year": year, "month": month, "days": days})


@admin_api_bp.route("/schedule/<target_date>", methods=["DELETE"])
@admin_required
def delete_admin_schedule(target_date):
    """특정 날짜 영업 일정 삭제 (대기/확정 예약이 없을 때만 허용)."""
    db = get_db()
    conflicts = db.execute(
        "SELECT reservation_number, reserved_time FROM reservations WHERE reserved_date = ? AND status IN ('PENDING', 'CONFIRMED')",
        (target_date,),
    ).fetchall()
    if conflicts:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "SCHEDULE_CONFLICT",
                    "error": "해당 날짜에 대기 또는 확정 예약이 있어 영업 일정을 삭제할 수 없습니다.",
                    "conflicts": [dict(c) for c in conflicts],
                }
            ),
            409,
        )
    db.execute("DELETE FROM operating_schedules WHERE target_date = ?", (target_date,))
    db.commit()
    return jsonify({"ok": True, "message": f"{target_date} 영업 일정이 삭제되었습니다."})


@admin_api_bp.route("/schedule", methods=["GET"])
@admin_required
def get_admin_schedule():
    target_date = (request.args.get("date") or date.today().isoformat()).strip()
    db = get_db()
    sched = db.execute(
        "SELECT * FROM operating_schedules WHERE target_date = ?", (target_date,)
    ).fetchone()
    blocks = []
    if sched:
        blocks = [
            dict(b)
            for b in db.execute(
                "SELECT * FROM blocked_time_slots WHERE schedule_id = ? ORDER BY start_time",
                (sched["schedule_id"],),
            ).fetchall()
        ]
    slot_summary = get_date_slots(db, target_date)

    # 작업자별 통합 일정표 (불가 일정 + 확정 배정 예약)
    workers = db.execute("SELECT worker_id, name, is_active FROM workers ORDER BY worker_id").fetchall()
    integrated = []
    for w in workers:
        unavails = [
            dict(u)
            for u in db.execute(
                "SELECT * FROM worker_unavailable_schedules WHERE worker_id = ? AND target_date = ?",
                (w["worker_id"], target_date),
            ).fetchall()
        ]
        assigned = [
            dict(r)
            for r in db.execute(
                """
                SELECT reservation_number, reserved_time, address, status
                FROM reservations
                WHERE assigned_worker_id = ? AND reserved_date = ? AND status IN ('CONFIRMED', 'COMPLETED')
                ORDER BY reserved_time
                """,
                (w["worker_id"], target_date),
            ).fetchall()
        ]
        integrated.append(
            {
                "worker_id": w["worker_id"],
                "name": w["name"],
                "is_active": bool(w["is_active"]),
                "unavailable": unavails,
                "assigned": assigned,
            }
        )

    return jsonify(
        {
            "ok": True,
            "schedule": dict(sched) if sched else None,
            "blocks": blocks,
            "slots": slot_summary["slots"],
            "integrated_workers": integrated,
        }
    )


@admin_api_bp.route("/schedule", methods=["POST"])
@admin_required
def save_admin_schedule():
    """UC-11: 영업시간·간격·종일 마감 저장 (기존 대기/확정 예약과 충돌 시 차단)."""
    data = request.get_json(silent=True) or {}
    target_date = (data.get("target_date") or "").strip()
    open_time = (data.get("open_time") or "09:00").strip()
    close_time = (data.get("close_time") or "20:00").strip()
    is_closed = 1 if data.get("is_closed_all_day") else 0
    try:
        interval = int(data.get("slot_interval_minutes", 120))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "예약 시간 간격은 숫자(분)여야 합니다."}), 400

    if not target_date or interval <= 0:
        return jsonify({"ok": False, "error": "날짜와 예약 시간 간격을 올바르게 입력해주세요."}), 400
    if not is_closed and _to_minutes(open_time) >= _to_minutes(close_time):
        return jsonify({"ok": False, "error": "영업 종료 시간은 시작 시간보다 늦어야 합니다."}), 400

    db = get_db()
    existing_res = db.execute(
        """
        SELECT reservation_number, reserved_time, status
        FROM reservations
        WHERE reserved_date = ? AND status IN ('PENDING', 'CONFIRMED')
        """,
        (target_date,),
    ).fetchall()

    # 기존 예약과 충돌 검증
    conflicts = []
    if is_closed:
        conflicts = [dict(r) for r in existing_res]
    else:
        valid_starts = set()
        cur = _to_minutes(open_time)
        close_m = _to_minutes(close_time)
        while cur + interval <= close_m:
            valid_starts.add(_to_hhmm(cur))
            cur += interval
        for r in existing_res:
            if r["reserved_time"] not in valid_starts:
                conflicts.append(dict(r))

    if conflicts:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "SCHEDULE_CONFLICT",
                    "error": "기존 대기/확정 예약과 충돌하는 일정 변경입니다. 해당 예약을 먼저 조정해주세요.",
                    "conflicts": conflicts,
                }
            ),
            409,
        )

    db.execute(
        """
        INSERT INTO operating_schedules (target_date, open_time, close_time, slot_interval_minutes, is_closed_all_day)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(target_date) DO UPDATE SET
            open_time = excluded.open_time,
            close_time = excluded.close_time,
            slot_interval_minutes = excluded.slot_interval_minutes,
            is_closed_all_day = excluded.is_closed_all_day
        """,
        (target_date, open_time, close_time, interval, is_closed),
    )
    db.commit()
    return jsonify({"ok": True, "message": f"{target_date} 영업 일정이 저장되었습니다."})


@admin_api_bp.route("/schedule/block", methods=["POST"])
@admin_required
def add_blocked_slot():
    """특정 시간대 수동 차단 (기존 대기/확정 예약과 충돌 시 차단)."""
    data = request.get_json(silent=True) or {}
    target_date = (data.get("target_date") or "").strip()
    start_time = (data.get("start_time") or "").strip()
    end_time = (data.get("end_time") or "").strip()
    reason = (data.get("reason") or "").strip()

    if not all([target_date, start_time, end_time]) or _to_minutes(start_time) >= _to_minutes(end_time):
        return jsonify({"ok": False, "error": "차단 시작·종료 시간을 올바르게 입력해주세요."}), 400

    db = get_db()
    sched = db.execute(
        "SELECT * FROM operating_schedules WHERE target_date = ?", (target_date,)
    ).fetchone()
    if not sched:
        return jsonify({"ok": False, "error": "먼저 해당 날짜의 영업 일정을 등록해주세요."}), 400

    interval = int(sched["slot_interval_minutes"])
    b_start, b_end = _to_minutes(start_time), _to_minutes(end_time)
    existing_res = db.execute(
        "SELECT reservation_number, reserved_time FROM reservations WHERE reserved_date = ? AND status IN ('PENDING', 'CONFIRMED')",
        (target_date,),
    ).fetchall()
    conflicts = [
        dict(r)
        for r in existing_res
        if _overlaps(b_start, b_end, _to_minutes(r["reserved_time"]), _to_minutes(r["reserved_time"]) + interval)
    ]
    if conflicts:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "SCHEDULE_CONFLICT",
                    "error": "해당 시간대에 이미 대기/확정 예약이 존재하여 차단할 수 없습니다.",
                    "conflicts": conflicts,
                }
            ),
            409,
        )

    db.execute(
        "INSERT INTO blocked_time_slots (schedule_id, start_time, end_time, reason) VALUES (?, ?, ?, ?)",
        (sched["schedule_id"], start_time, end_time, reason or None),
    )
    db.commit()
    return jsonify({"ok": True, "message": "차단 시간이 등록되었습니다."}), 201


@admin_api_bp.route("/schedule/block/<int:block_id>", methods=["DELETE"])
@admin_required
def delete_blocked_slot(block_id):
    db = get_db()
    db.execute("DELETE FROM blocked_time_slots WHERE block_id = ?", (block_id,))
    db.commit()
    return jsonify({"ok": True, "message": "차단 시간이 해제되었습니다."})


# ============================================================
# 관리자용 작업자 불가 일정 등록 / 수정 / 삭제 (일정 조율 지원)
# ============================================================
def _worker_confirmed_conflict(db, worker_id: int, target_date: str, is_all_day: bool, start_time: str | None, end_time: str | None):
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
    u_start, u_end = _to_minutes(start_time), _to_minutes(end_time)
    return [
        dict(r)
        for r in rows
        if _overlaps(u_start, u_end, _to_minutes(r["reserved_time"]), _to_minutes(r["reserved_time"]) + interval)
    ]


@admin_api_bp.route("/unavailable", methods=["POST"])
@admin_required
def admin_create_worker_unavailable():
    data = request.get_json(silent=True) or {}
    try:
        worker_id = int(data.get("worker_id", 0))
    except (TypeError, ValueError):
        worker_id = 0
    target_date = (data.get("target_date") or "").strip()
    is_all_day = bool(data.get("is_all_day", True))
    start_time = None if is_all_day else (data.get("start_time") or "").strip()
    end_time = None if is_all_day else (data.get("end_time") or "").strip()
    reason = (data.get("reason") or "").strip()

    if worker_id <= 0 or not target_date:
        return jsonify({"ok": False, "error": "작업자와 불가 날짜를 선택해주세요."}), 400
    if not is_all_day and (not start_time or not end_time or _to_minutes(start_time) >= _to_minutes(end_time)):
        return jsonify({"ok": False, "error": "시작·종료 시간을 올바르게 입력해주세요."}), 400

    db = get_db()
    conflicts = _worker_confirmed_conflict(db, worker_id, target_date, is_all_day, start_time, end_time)
    if conflicts:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "WORKER_SCHEDULE_CONFLICT",
                    "error": "해당 작업자에게 이미 확정 배정된 예약이 있어 불가 일정을 등록할 수 없습니다.",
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
    return jsonify({"ok": True, "unavailable_id": cur.lastrowid, "message": "작업자 불가 일정이 등록되었습니다."}), 201


@admin_api_bp.route("/unavailable/<int:unavailable_id>", methods=["PUT", "DELETE"])
@admin_required
def admin_modify_worker_unavailable(unavailable_id):
    db = get_db()
    existing = db.execute(
        "SELECT * FROM worker_unavailable_schedules WHERE unavailable_id = ?",
        (unavailable_id,),
    ).fetchone()
    if not existing:
        return jsonify({"ok": False, "error": "불가 일정을 찾을 수 없습니다."}), 404

    if request.method == "DELETE":
        db.execute("DELETE FROM worker_unavailable_schedules WHERE unavailable_id = ?", (unavailable_id,))
        db.commit()
        return jsonify({"ok": True, "message": "작업자 불가 일정이 해제되었습니다."})

    data = request.get_json(silent=True) or {}
    target_date = (data.get("target_date") or existing["target_date"]).strip()
    is_all_day = bool(data["is_all_day"]) if "is_all_day" in data else bool(existing["is_all_day"])
    start_time = None if is_all_day else (data.get("start_time") or existing["start_time"] or "").strip()
    end_time = None if is_all_day else (data.get("end_time") or existing["end_time"] or "").strip()
    reason = data.get("reason", existing["reason"])

    if not is_all_day and (not start_time or not end_time or _to_minutes(start_time) >= _to_minutes(end_time)):
        return jsonify({"ok": False, "error": "시작·종료 시간을 올바르게 입력해주세요."}), 400

    conflicts = _worker_confirmed_conflict(db, existing["worker_id"], target_date, is_all_day, start_time, end_time)
    if conflicts:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "WORKER_SCHEDULE_CONFLICT",
                    "error": "해당 시간에 배정된 확정 예약과 충돌하여 수정할 수 없습니다.",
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
    return jsonify({"ok": True, "message": "작업자 불가 일정이 수정되었습니다."})


# ============================================================
# UC-12: 작업자 계정 관리 (등록, 수정, 활성/비활성, 삭제)
# ============================================================
@admin_api_bp.route("/workers", methods=["POST"])
@admin_required
def create_worker():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    login_id = (data.get("login_id") or "").strip()
    password = data.get("password") or ""

    if not name or not login_id or len(password) < 4:
        return jsonify({"ok": False, "error": "이름, 아이디, 비밀번호(4자 이상)를 입력해주세요."}), 400

    db = get_db()
    # 작업자 및 관리자 아이디 전체 중복 검사 (통합 로그인 충돌 방지)
    dup_worker = db.execute("SELECT 1 FROM workers WHERE login_id = ?", (login_id,)).fetchone()
    dup_admin = db.execute("SELECT 1 FROM admins WHERE login_id = ?", (login_id,)).fetchone()
    if dup_worker or dup_admin:
        return jsonify({"ok": False, "error": "이미 사용 중인 로그인 아이디입니다."}), 409

    cur = db.execute(
        "INSERT INTO workers (name, login_id, password_hash, is_active) VALUES (?, ?, ?, 1)",
        (name, login_id, hash_password(password)),
    )
    db.commit()
    return jsonify({"ok": True, "worker_id": cur.lastrowid, "message": "작업자 계정이 등록되었습니다."}), 201


def _upcoming_confirmed_reservations(db, worker_id: int) -> list[dict]:
    today_str = date.today().isoformat()
    rows = db.execute(
        """
        SELECT reservation_number, reserved_date, reserved_time, address
        FROM reservations
        WHERE assigned_worker_id = ? AND status = 'CONFIRMED' AND reserved_date >= ?
        """,
        (worker_id, today_str),
    ).fetchall()
    return [dict(r) for r in rows]


@admin_api_bp.route("/workers/<int:worker_id>", methods=["PUT"])
@admin_required
def update_worker(worker_id):
    data = request.get_json(silent=True) or {}
    db = get_db()
    worker = db.execute("SELECT * FROM workers WHERE worker_id = ?", (worker_id,)).fetchone()
    if not worker:
        return jsonify({"ok": False, "error": "작업자를 찾을 수 없습니다."}), 404

    new_name = (data.get("name") or worker["name"]).strip()
    new_active = worker["is_active"]
    if "is_active" in data:
        new_active = 1 if data["is_active"] else 0

    # 비활성화 시 도래하지 않은 확정 예약이 배정되어 있으면 차단
    if worker["is_active"] == 1 and new_active == 0:
        upcoming = _upcoming_confirmed_reservations(db, worker_id)
        if upcoming:
            return (
                jsonify(
                    {
                        "ok": False,
                        "code": "UPCOMING_ASSIGNED",
                        "error": "예정된 확정 예약이 배정된 작업자는 비활성화할 수 없습니다. 먼저 담당 작업자를 변경해주세요.",
                        "reservations": upcoming,
                    }
                ),
                409,
            )

    new_pw_hash = worker["password_hash"]
    if data.get("password"):
        if len(data["password"]) < 4:
            return jsonify({"ok": False, "error": "비밀번호는 4자 이상이어야 합니다."}), 400
        new_pw_hash = hash_password(data["password"])

    db.execute(
        "UPDATE workers SET name = ?, password_hash = ?, is_active = ? WHERE worker_id = ?",
        (new_name, new_pw_hash, new_active, worker_id),
    )
    db.commit()
    return jsonify({"ok": True, "message": "작업자 정보가 수정되었습니다."})


@admin_api_bp.route("/workers/<int:worker_id>", methods=["DELETE"])
@admin_required
def delete_worker(worker_id):
    """작업자 삭제: 도래하지 않은 확정 예약이 있으면 차단. 삭제 시 과거 예약의 assigned_worker_name은 영구 보존."""
    db = get_db()
    worker = db.execute("SELECT * FROM workers WHERE worker_id = ?", (worker_id,)).fetchone()
    if not worker:
        return jsonify({"ok": False, "error": "작업자를 찾을 수 없습니다."}), 404

    upcoming = _upcoming_confirmed_reservations(db, worker_id)
    if upcoming:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "UPCOMING_ASSIGNED",
                    "error": "예정된 확정 예약이 배정된 작업자는 삭제할 수 없습니다. 먼저 담당 작업자를 변경해주세요.",
                    "reservations": upcoming,
                }
            ),
            409,
        )

    # FK ON DELETE SET NULL로 reservations.assigned_worker_id만 NULL 처리, assigned_worker_name은 보존됨
    db.execute("DELETE FROM workers WHERE worker_id = ?", (worker_id,))
    db.commit()
    return jsonify({"ok": True, "message": "작업자 계정이 삭제되었습니다. (과거 예약 이력은 보존됩니다.)"})


# ============================================================
# UC-13: 결제 상태 관리 및 기간별 매출
# ============================================================
@admin_api_bp.route("/payments/<reservation_number>", methods=["PUT"])
@admin_required
def update_payment_status(reservation_number):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("payment_status") or "").strip()
    if new_status not in ("UNPAID", "PAID", "REFUND_PENDING", "REFUNDED"):
        return jsonify({"ok": False, "error": "올바르지 않은 결제 상태입니다."}), 400

    db = get_db()
    pay = db.execute(
        "SELECT * FROM payments WHERE reservation_number = ?", (reservation_number,)
    ).fetchone()
    if not pay:
        return jsonify({"ok": False, "error": "결제 정보를 찾을 수 없습니다."}), 404

    cur = pay["payment_status"]
    allowed = {
        "UNPAID": {"PAID"},
        "PAID": {"REFUND_PENDING"},
        "REFUND_PENDING": {"REFUNDED"},
        "REFUNDED": set(),
    }
    if new_status != cur and new_status not in allowed.get(cur, set()):
        return (
            jsonify(
                {
                    "ok": False,
                    "error": f"결제 상태를 '{cur}'에서 '{new_status}'로 변경할 수 없습니다.",
                }
            ),
            400,
        )

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if new_status == "PAID":
        db.execute(
            "UPDATE payments SET payment_status = 'PAID', paid_at = COALESCE(paid_at, ?) WHERE reservation_number = ?",
            (now_str, reservation_number),
        )
    elif new_status == "REFUNDED":
        db.execute(
            "UPDATE payments SET payment_status = 'REFUNDED', refunded_at = ? WHERE reservation_number = ?",
            (now_str, reservation_number),
        )
    else:
        db.execute(
            "UPDATE payments SET payment_status = ? WHERE reservation_number = ?",
            (new_status, reservation_number),
        )
    db.commit()
    return jsonify({"ok": True, "message": "결제 상태가 변경되었습니다."})


# ============================================================
# UC-14: 운영 지출 관리 (CRUD)
# ============================================================
@admin_api_bp.route("/expenses", methods=["GET", "POST"])
@admin_required
def manage_expenses():
    db = get_db()
    if request.method == "GET":
        start = (request.args.get("start") or "").strip()
        end = (request.args.get("end") or "").strip()
        if start and end and start > end:
            return jsonify({"ok": False, "error": "시작일이 종료일보다 늦을 수 없습니다."}), 400
        if start and end:
            rows = db.execute(
                "SELECT * FROM operating_expenses WHERE expense_date BETWEEN ? AND ? ORDER BY expense_date DESC",
                (start, end),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM operating_expenses ORDER BY expense_date DESC"
            ).fetchall()
        items = [dict(r) for r in rows]
        total = sum(i["amount"] for i in items)
        return jsonify({"ok": True, "expenses": items, "total_amount": total})

    data = request.get_json(silent=True) or {}
    expense_date = (data.get("expense_date") or "").strip()
    category = (data.get("category") or "").strip()
    memo = (data.get("memo") or "").strip()
    try:
        amount = int(data.get("amount", -1))
    except (TypeError, ValueError):
        amount = -1
    if not expense_date or not category or amount < 0:
        return jsonify({"ok": False, "error": "지출 날짜, 항목, 금액(0 이상)을 입력해주세요."}), 400

    cur = db.execute(
        "INSERT INTO operating_expenses (expense_date, category, amount, memo) VALUES (?, ?, ?, ?)",
        (expense_date, category, amount, memo or None),
    )
    db.commit()
    return jsonify({"ok": True, "expense_id": cur.lastrowid, "message": "지출 내역이 등록되었습니다."}), 201


@admin_api_bp.route("/expenses/<int:expense_id>", methods=["PUT", "DELETE"])
@admin_required
def modify_expense(expense_id):
    db = get_db()
    existing = db.execute(
        "SELECT * FROM operating_expenses WHERE expense_id = ?", (expense_id,)
    ).fetchone()
    if not existing:
        return jsonify({"ok": False, "error": "지출 내역을 찾을 수 없습니다."}), 404

    if request.method == "DELETE":
        db.execute("DELETE FROM operating_expenses WHERE expense_id = ?", (expense_id,))
        db.commit()
        return jsonify({"ok": True, "message": "지출 내역이 삭제되었습니다."})

    data = request.get_json(silent=True) or {}
    expense_date = (data.get("expense_date") or existing["expense_date"]).strip()
    category = (data.get("category") or existing["category"]).strip()
    memo = data.get("memo", existing["memo"])
    try:
        amount = int(data.get("amount", existing["amount"]))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "금액은 숫자로 입력해주세요."}), 400
    if amount < 0:
        return jsonify({"ok": False, "error": "금액은 0 이상이어야 합니다."}), 400

    db.execute(
        "UPDATE operating_expenses SET expense_date = ?, category = ?, amount = ?, memo = ? WHERE expense_id = ?",
        (expense_date, category, amount, memo, expense_id),
    )
    db.commit()
    return jsonify({"ok": True, "message": "지출 내역이 수정되었습니다."})


# ============================================================
# UC-15: 기간별 통계 조회
# ============================================================
@admin_api_bp.route("/statistics", methods=["GET"])
@admin_required
def get_statistics():
    today = date.today()
    default_start = today.replace(day=1).isoformat()
    start = (request.args.get("start") or default_start).strip()
    end = (request.args.get("end") or today.isoformat()).strip()

    if start > end:
        return jsonify({"ok": False, "error": "시작일이 종료일보다 늦습니다. 날짜를 다시 설정해주세요."}), 400

    db = get_db()
    status_rows = db.execute(
        """
        SELECT status, COUNT(*) AS cnt
        FROM reservations
        WHERE reserved_date BETWEEN ? AND ?
        GROUP BY status
        """,
        (start, end),
    ).fetchall()
    by_status = {"PENDING": 0, "CONFIRMED": 0, "COMPLETED": 0, "CANCELLED": 0}
    for r in status_rows:
        by_status[r["status"]] = r["cnt"]

    # 매출: 결제 완료 처리일 기준 합산 - 환불 완료 처리일 기준 차감
    paid_sum = db.execute(
        """
        SELECT COALESCE(SUM(final_amount), 0)
        FROM payments
        WHERE paid_at IS NOT NULL AND substr(paid_at, 1, 10) BETWEEN ? AND ?
        """,
        (start, end),
    ).fetchone()[0]
    refund_sum = db.execute(
        """
        SELECT COALESCE(SUM(final_amount), 0)
        FROM payments
        WHERE payment_status = 'REFUNDED' AND refunded_at IS NOT NULL
          AND substr(refunded_at, 1, 10) BETWEEN ? AND ?
        """,
        (start, end),
    ).fetchone()[0]
    revenue = paid_sum - refund_sum

    expense_sum = db.execute(
        """
        SELECT COALESCE(SUM(amount), 0)
        FROM operating_expenses
        WHERE expense_date BETWEEN ? AND ?
        """,
        (start, end),
    ).fetchone()[0]

    return jsonify(
        {
            "ok": True,
            "start": start,
            "end": end,
            "total_reservations": sum(by_status.values()),
            "by_status": by_status,
            "paid_total": paid_sum,
            "refund_total": refund_sum,
            "net_revenue": revenue,
            "expense_total": expense_sum,
            "net_profit": revenue - expense_sum,
        }
    )


# ============================================================
# UC-16: 관리자 리뷰 관리 (답변 CRUD, 비공개/삭제 + ReviewActionLog 영구 기록)
# ============================================================
@admin_api_bp.route("/reviews/<int:review_id>/reply", methods=["PUT"])
@admin_required
def admin_reply_review(review_id):
    data = request.get_json(silent=True) or {}
    reply = (data.get("admin_reply") or "").strip()
    db = get_db()
    rev = db.execute("SELECT * FROM reviews WHERE review_id = ?", (review_id,)).fetchone()
    if not rev:
        return jsonify({"ok": False, "error": "리뷰를 찾을 수 없습니다."}), 404

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        "UPDATE reviews SET admin_reply = ?, reply_updated_at = ? WHERE review_id = ?",
        (reply or None, now_str if reply else None, review_id),
    )
    db.commit()
    return jsonify(
        {
            "ok": True,
            "message": "관리자 공식 답변이 저장되었습니다." if reply else "관리자 답변이 삭제되었습니다.",
        }
    )


@admin_api_bp.route("/reviews/<int:review_id>/reply-visibility", methods=["POST"])
@admin_required
def admin_toggle_reply_visibility(review_id):
    """관리자 공식 답변(댓글) 비공개 / 공개 전환 (삭제 없이 숨김 처리)."""
    data = request.get_json(silent=True) or {}
    is_hidden = 1 if data.get("is_hidden") else 0
    db = get_db()
    rev = db.execute("SELECT * FROM reviews WHERE review_id = ?", (review_id,)).fetchone()
    if not rev:
        return jsonify({"ok": False, "error": "리뷰를 찾을 수 없습니다."}), 404
    if not rev["admin_reply"]:
        return jsonify({"ok": False, "error": "등록된 관리자 답변이 없습니다."}), 400

    db.execute(
        "UPDATE reviews SET reply_is_hidden = ? WHERE review_id = ?",
        (is_hidden, review_id),
    )
    db.commit()
    return jsonify(
        {
            "ok": True,
            "reply_is_hidden": bool(is_hidden),
            "message": "관리자 답변이 비공개 처리되었습니다." if is_hidden else "관리자 답변이 공개로 전환되었습니다.",
        }
    )


@admin_api_bp.route("/reviews/<int:review_id>/hide", methods=["POST"])
@admin_required
def admin_hide_review(review_id):
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    if not reason:
        return jsonify({"ok": False, "error": "규정 위반 비공개 처리 사유를 반드시 입력해야 합니다."}), 400

    db = get_db()
    rev = db.execute("SELECT * FROM reviews WHERE review_id = ?", (review_id,)).fetchone()
    if not rev:
        return jsonify({"ok": False, "error": "리뷰를 찾을 수 없습니다."}), 404

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        "UPDATE reviews SET is_hidden = 1, hidden_reason = ?, hidden_at = ? WHERE review_id = ?",
        (reason, now_str, review_id),
    )
    db.execute(
        """
        INSERT INTO review_action_logs (target_review_id, reservation_number, admin_id, action_type, reason, acted_at)
        VALUES (?, ?, ?, 'HIDE', ?, ?)
        """,
        (review_id, rev["reservation_number"], session["admin_id"], reason, now_str),
    )
    db.commit()
    return jsonify({"ok": True, "message": "리뷰가 비공개 처리되었으며 처리 이력이 기록되었습니다."})


@admin_api_bp.route("/reviews/<int:review_id>/unhide", methods=["POST"])
@admin_required
def admin_unhide_review(review_id):
    db = get_db()
    db.execute(
        "UPDATE reviews SET is_hidden = 0, hidden_reason = NULL, hidden_at = NULL WHERE review_id = ?",
        (review_id,),
    )
    db.commit()
    return jsonify({"ok": True, "message": "리뷰 비공개가 해제되었습니다."})


@admin_api_bp.route("/reviews/<int:review_id>", methods=["DELETE"])
@admin_required
def admin_delete_review(review_id):
    """규정 위반 리뷰 삭제: 사유 필수, 원본 삭제 전 ReviewActionLog에 영구 기록."""
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    if not reason:
        return jsonify({"ok": False, "error": "규정 위반 삭제 사유를 반드시 입력해야 합니다."}), 400

    db = get_db()
    rev = db.execute("SELECT * FROM reviews WHERE review_id = ?", (review_id,)).fetchone()
    if not rev:
        return jsonify({"ok": False, "error": "리뷰를 찾을 수 없습니다."}), 404

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        """
        INSERT INTO review_action_logs (target_review_id, reservation_number, admin_id, action_type, reason, acted_at)
        VALUES (?, ?, ?, 'DELETE', ?, ?)
        """,
        (review_id, rev["reservation_number"], session["admin_id"], reason, now_str),
    )
    db.execute("DELETE FROM reviews WHERE review_id = ?", (review_id,))
    db.commit()
    return jsonify({"ok": True, "message": "리뷰가 삭제되었으며 삭제 사유와 일시가 이력에 영구 보존되었습니다."})


# ============================================================
# 알림 발송 테스트 모드 설정 (ALIMTALK_OK / ALIMTALK_FAIL_SMS_OK / ALL_FAIL)
# ============================================================
@admin_api_bp.route("/settings/notification-mode", methods=["PUT"])
@admin_required
def update_notification_mode():
    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "").strip()
    if mode not in ("ALIMTALK_OK", "ALIMTALK_FAIL_SMS_OK", "ALL_FAIL"):
        return jsonify({"ok": False, "error": "올바르지 않은 알림 모드입니다."}), 400
    db = get_db()
    set_setting(db, "notification_mode", mode)
    db.commit()
    return jsonify({"ok": True, "mode": mode, "message": "알림 발송 설정이 변경되었습니다."})
