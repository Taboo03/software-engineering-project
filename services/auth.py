"""인증 및 권한 제어 서비스 (관리자, 작업자, 비회원 휴대전화 30분 세션)."""
import hmac
import secrets
import uuid
from datetime import datetime, timedelta
from functools import wraps
from flask import current_app, jsonify, redirect, request, session, url_for

from database import get_db
from security import (
    decrypt_phone,
    encrypt_phone,
    hash_auth_code,
    hash_phone,
    is_valid_phone,
    normalize_phone,
)
from services.external import send_auth_sms

CODE_TTL_MINUTES = 3
SESSION_TTL_MINUTES = 30
MAX_RESEND_COUNT = 5


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "관리자 로그인이 필요합니다."}), 401
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def worker_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        worker_id = session.get("worker_id")
        if not worker_id:
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "작업자 로그인이 필요합니다."}), 401
            return redirect(url_for("worker_login", next=request.path))

        # 비활성화되거나 삭제된 작업자 즉시 차단
        db = get_db()
        worker = db.execute(
            "SELECT worker_id, name, is_active FROM workers WHERE worker_id = ?",
            (worker_id,),
        ).fetchone()
        if not worker or not worker["is_active"]:
            session.pop("worker_id", None)
            session.pop("worker_name", None)
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "비활성화된 계정입니다."}), 403
            return redirect(url_for("worker_login"))
        return view(*args, **kwargs)

    return wrapped


def get_valid_customer_session():
    """현재 브라우저에 유효한 휴대전화 본인인증 세션(30분)이 있으면 반환."""
    sid = session.get("customer_auth_session_id")
    if not sid:
        return None
    db = get_db()
    row = db.execute(
        "SELECT * FROM phone_auth_sessions WHERE session_id = ? AND is_verified = 1",
        (sid,),
    ).fetchone()
    if not row or not row["session_expires_at"]:
        session.pop("customer_auth_session_id", None)
        return None

    expires_at = datetime.strptime(row["session_expires_at"], "%Y-%m-%d %H:%M:%S")
    now = datetime.now()
    if now >= expires_at:
        session.pop("customer_auth_session_id", None)
        return None

    remaining_minutes = max(1, int((expires_at - now).total_seconds() // 60) + 1)
    return {
        "session_id": row["session_id"],
        "phone": decrypt_phone(row["phone_number_enc"]),
        "phone_hash": row["phone_hash"],
        "expires_at": row["session_expires_at"],
        "remaining_minutes": remaining_minutes,
    }


def request_phone_code(phone_raw: str) -> tuple[dict, int]:
    """UC-20: 휴대전화 인증번호 요청 (유효시간 3분, 최근 10분 내 재전송 5회 제한)."""
    if not is_valid_phone(phone_raw):
        return {"ok": False, "error": "올바른 휴대전화 번호를 입력해주세요. (예: 010-1234-5678)"}, 400

    phone = normalize_phone(phone_raw)
    p_hash = hash_phone(phone)
    db = get_db()

    # 최근 10분 내 요청 횟수 확인 (무차별 대입/남용 방지)
    ten_min_ago = (datetime.now() - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    recent_count = db.execute(
        "SELECT COUNT(*) FROM phone_auth_sessions WHERE phone_hash = ? AND created_at >= ?",
        (p_hash, ten_min_ago),
    ).fetchone()[0]
    if recent_count >= MAX_RESEND_COUNT:
        return {
            "ok": False,
            "error": "인증번호 재전송 횟수를 초과했습니다. 잠시 후 다시 시도해주세요.",
        }, 429

    code = f"{secrets.randbelow(1000000):06d}"
    session_id = str(uuid.uuid4())
    expires_at = (datetime.now() + timedelta(minutes=CODE_TTL_MINUTES)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    sms_result = send_auth_sms(phone, code)
    if not sms_result.get("success"):
        return {"ok": False, "error": "인증 문자 발송 중 일시적 오류가 발생했습니다."}, 502

    db.execute(
        """
        INSERT INTO phone_auth_sessions (
            session_id, phone_number_enc, phone_hash, auth_code_hash,
            code_expires_at, resend_count, is_verified
        ) VALUES (?, ?, ?, ?, ?, ?, 0)
        """,
        (
            session_id,
            encrypt_phone(phone),
            p_hash,
            hash_auth_code(code, session_id),
            expires_at,
            recent_count,
        ),
    )
    db.commit()

    result = {
        "ok": True,
        "session_id": session_id,
        "phone": phone,
        "code_expires_at": expires_at,
        "message": "인증번호가 발송되었습니다. (3분 이내 입력)",
    }
    # 시연/테스트 환경에서만 인증번호를 응답에 포함 (운영 환경 노출 시 누구나 타인 번호로 인증 가능)
    if current_app.config.get("SHOW_DEMO_AUTH_CODE"):
        result["demo_code"] = code
    return result, 200


def verify_phone_code(session_id: str, code: str) -> tuple[dict, int]:
    """UC-20: 인증번호 검증 후 30분 본인인증 세션 활성화."""
    if not session_id or not code:
        return {"ok": False, "error": "인증번호를 입력해주세요."}, 400

    db = get_db()
    row = db.execute(
        "SELECT * FROM phone_auth_sessions WHERE session_id = ?", (session_id,)
    ).fetchone()
    if not row:
        return {"ok": False, "error": "유효하지 않은 인증 요청입니다. 다시 요청해주세요."}, 400

    now = datetime.now()
    code_expires_at = datetime.strptime(row["code_expires_at"], "%Y-%m-%d %H:%M:%S")
    if now > code_expires_at:
        return {"ok": False, "error": "인증번호 유효시간(3분)이 만료되었습니다. 재전송해주세요."}, 400

    expected_hash = hash_auth_code(code.strip(), session_id)
    if not hmac.compare_digest(expected_hash, row["auth_code_hash"]):
        return {"ok": False, "error": "인증번호가 일치하지 않습니다."}, 400

    session_expires_at = (now + timedelta(minutes=SESSION_TTL_MINUTES)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    db.execute(
        """
        UPDATE phone_auth_sessions
        SET is_verified = 1, session_expires_at = ?
        WHERE session_id = ?
        """,
        (session_expires_at, session_id),
    )
    db.commit()

    session["customer_auth_session_id"] = session_id
    phone = decrypt_phone(row["phone_number_enc"])
    return {
        "ok": True,
        "phone": phone,
        "session_expires_at": session_expires_at,
        "remaining_minutes": SESSION_TTL_MINUTES,
        "message": "본인인증이 완료되었습니다. (30분간 유지)",
    }, 200
