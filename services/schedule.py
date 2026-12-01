"""영업 일정, 작업자 가용성 및 시간대별 잔여 수용 건수 계산 엔진."""
from datetime import datetime, timedelta


def _to_minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def _to_hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _overlaps(start_a: int, end_a: int, start_b: int, end_b: int) -> bool:
    return start_a < end_b and start_b < end_a


def get_available_workers_for_slot(
    conn, target_date: str, slot_start: str, interval_minutes: int, exclude_reservation: str | None = None
) -> list[dict]:
    """
    특정 날짜·시간대에 배정 가능한 작업자 목록 반환:
    1) 활성화(is_active = 1) 상태
    2) 해당 날짜·시간대에 작업 불가 일정(worker_unavailable_schedules) 없음
    3) 타 현장 확정 예약(CONFIRMED)이 겹치지 않음
    """
    s_start = _to_minutes(slot_start)
    s_end = s_start + interval_minutes

    active_workers = conn.execute(
        "SELECT worker_id, name, login_id FROM workers WHERE is_active = 1 ORDER BY worker_id ASC"
    ).fetchall()

    # 해당 날짜 작업 불가 일정
    unavail_rows = conn.execute(
        """
        SELECT worker_id, is_all_day, start_time, end_time
        FROM worker_unavailable_schedules
        WHERE target_date = ?
        """,
        (target_date,),
    ).fetchall()

    unavailable_worker_ids = set()
    for u in unavail_rows:
        if u["is_all_day"]:
            unavailable_worker_ids.add(u["worker_id"])
        elif u["start_time"] and u["end_time"]:
            if _overlaps(s_start, s_end, _to_minutes(u["start_time"]), _to_minutes(u["end_time"])):
                unavailable_worker_ids.add(u["worker_id"])

    # 해당 날짜 타 현장 확정 예약
    confirmed_rows = conn.execute(
        """
        SELECT reservation_number, assigned_worker_id, reserved_time
        FROM reservations
        WHERE reserved_date = ? AND status = 'CONFIRMED' AND assigned_worker_id IS NOT NULL
        """,
        (target_date,),
    ).fetchall()

    busy_worker_ids = set()
    for c in confirmed_rows:
        if exclude_reservation and c["reservation_number"] == exclude_reservation:
            continue
        c_start = _to_minutes(c["reserved_time"])
        c_end = c_start + interval_minutes
        if _overlaps(s_start, s_end, c_start, c_end):
            busy_worker_ids.add(c["assigned_worker_id"])

    result = []
    for w in active_workers:
        wid = w["worker_id"]
        if wid not in unavailable_worker_ids and wid not in busy_worker_ids:
            result.append(dict(w))
    return result


def get_working_worker_count(conn, target_date: str, slot_start: str, interval_minutes: int) -> int:
    """
    근무 가능 작업자 수: 활성화 상태이며 해당 일시에 작업 불가 일정이 없는 작업자 수.
    (요구분석서 4.2.5.3 기준)
    """
    s_start = _to_minutes(slot_start)
    s_end = s_start + interval_minutes

    active_workers = conn.execute(
        "SELECT worker_id FROM workers WHERE is_active = 1"
    ).fetchall()
    if not active_workers:
        return 0

    unavail_rows = conn.execute(
        """
        SELECT worker_id, is_all_day, start_time, end_time
        FROM worker_unavailable_schedules
        WHERE target_date = ?
        """,
        (target_date,),
    ).fetchall()

    unavailable_ids = set()
    for u in unavail_rows:
        if u["is_all_day"]:
            unavailable_ids.add(u["worker_id"])
        elif u["start_time"] and u["end_time"]:
            if _overlaps(s_start, s_end, _to_minutes(u["start_time"]), _to_minutes(u["end_time"])):
                unavailable_ids.add(u["worker_id"])

    return sum(1 for w in active_workers if w["worker_id"] not in unavailable_ids)


def get_date_slots(conn, target_date: str) -> dict:
    """
    특정 날짜의 영업 일정, 수동 차단 시간, 잔여 수용 건수(근무 가능 작업자 수 - 대기·확정 예약 수)를 계산해 반환.
    """
    sched = conn.execute(
        "SELECT * FROM operating_schedules WHERE target_date = ?", (target_date,)
    ).fetchone()
    if not sched:
        return {
            "target_date": target_date,
            "is_open": False,
            "reason": "해당 날짜의 영업 일정이 아직 등록되지 않았습니다.",
            "slots": [],
        }

    if sched["is_closed_all_day"]:
        return {
            "target_date": target_date,
            "is_open": False,
            "reason": "해당 날짜는 휴무(종일 예약 불가)입니다.",
            "slots": [],
        }

    open_m = _to_minutes(sched["open_time"])
    close_m = _to_minutes(sched["close_time"])
    interval = int(sched["slot_interval_minutes"])

    blocked_rows = conn.execute(
        "SELECT start_time, end_time, reason FROM blocked_time_slots WHERE schedule_id = ?",
        (sched["schedule_id"],),
    ).fetchall()

    res_rows = conn.execute(
        """
        SELECT reserved_time, COUNT(*) AS cnt
        FROM reservations
        WHERE reserved_date = ? AND status IN ('PENDING', 'CONFIRMED')
        GROUP BY reserved_time
        """,
        (target_date,),
    ).fetchall()
    reserved_map = {r["reserved_time"]: r["cnt"] for r in res_rows}

    slots = []
    cur = open_m
    while cur + interval <= close_m:
        slot_start = _to_hhmm(cur)
        slot_end = _to_hhmm(cur + interval)

        is_blocked = False
        block_reason = None
        for b in blocked_rows:
            if _overlaps(cur, cur + interval, _to_minutes(b["start_time"]), _to_minutes(b["end_time"])):
                is_blocked = True
                block_reason = b["reason"] or "매장 차단"
                break

        working_workers = get_working_worker_count(conn, target_date, slot_start, interval)
        booked = reserved_map.get(slot_start, 0)
        remaining = max(0, working_workers - booked)
        available = (not is_blocked) and (remaining >= 1)

        slots.append(
            {
                "time": slot_start,
                "end_time": slot_end,
                "working_workers": working_workers,
                "booked": booked,
                "remaining": remaining,
                "is_blocked": is_blocked,
                "block_reason": block_reason,
                "available": available,
            }
        )
        cur += interval

    return {
        "target_date": target_date,
        "is_open": True,
        "open_time": sched["open_time"],
        "close_time": sched["close_time"],
        "slot_interval_minutes": interval,
        "slots": slots,
    }


def generate_reservation_number(conn, target_date: str) -> str:
    """고유 예약번호 발급 (R-YYYYMMDD-NNN)."""
    compact = target_date.replace("-", "")
    prefix = f"R-{compact}-"
    row = conn.execute(
        """
        SELECT reservation_number FROM reservations
        WHERE reservation_number LIKE ?
        ORDER BY reservation_number DESC
        LIMIT 1
        """,
        (prefix + "%",),
    ).fetchone()
    if not row:
        seq = 1
    else:
        try:
            seq = int(row["reservation_number"].split("-")[-1]) + 1
        except ValueError:
            seq = 1
    return f"{prefix}{seq:03d}"
