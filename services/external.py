"""외부 연동 서비스 어댑터 (휴대전화 SMS 인증, 카카오톡 알림톡 / SMS 대체 발송)."""
from datetime import datetime
from database import get_setting
from security import encrypt_phone


def send_auth_sms(phone: str, code: str) -> dict:
    """휴대전화 본인인증 SMS 발송 (외부 API 연동 포인트)."""
    # 실제 외부 SMS API 연동 시 이 함수 내부만 교체하면 됨
    return {
        "success": True,
        "provider": "MOCK_SMS",
        "phone": phone,
        "code": code,
        "message": f"[화장실청소하는청년] 본인인증 번호는 [{code}]입니다. (3분 이내 입력)",
    }


def send_reservation_notification(
    conn,
    reservation_number: str,
    recipient_phone: str,
    notification_type: str,
    message_content: str,
    mode_override: str | None = None,
) -> list[dict]:
    """
    UC-21: 예약 확정·변경·관리자 취소 알림 발송.
    카카오톡 알림톡 발송을 우선 시도하고, 실패 시 SMS로 즉시 자동 대체 발송한다.
    각각의 발송 이력을 notifications 테이블에 기록한다.
    """
    mode = mode_override or get_setting(conn, "notification_mode", "ALIMTALK_OK")
    phone_enc = encrypt_phone(recipient_phone)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logs = []

    # 1. 카카오톡 알림톡 시도
    alimtalk_ok = mode == "ALIMTALK_OK"
    alimtalk_status = "SUCCESS" if alimtalk_ok else "FAIL"
    alimtalk_reason = None if alimtalk_ok else "카카오톡 미가입 또는 알림톡 API 응답 오류"

    conn.execute(
        """
        INSERT INTO notifications (
            reservation_number, recipient_phone_enc, notification_type,
            channel, message_content, send_status, failure_reason, sent_at
        ) VALUES (?, ?, ?, 'ALIMTALK', ?, ?, ?, ?)
        """,
        (
            reservation_number,
            phone_enc,
            notification_type,
            message_content,
            alimtalk_status,
            alimtalk_reason,
            now_str,
        ),
    )
    logs.append(
        {
            "channel": "ALIMTALK",
            "send_status": alimtalk_status,
            "failure_reason": alimtalk_reason,
        }
    )

    # 2. 알림톡 실패 시 SMS 자동 대체 발송
    if not alimtalk_ok:
        sms_ok = mode != "ALL_FAIL"
        sms_status = "SUCCESS" if sms_ok else "FAIL"
        sms_reason = None if sms_ok else "SMS 대체 발송 API 응답 오류"

        conn.execute(
            """
            INSERT INTO notifications (
                reservation_number, recipient_phone_enc, notification_type,
                channel, message_content, send_status, failure_reason, sent_at
            ) VALUES (?, ?, ?, 'SMS', ?, ?, ?, ?)
            """,
            (
                reservation_number,
                phone_enc,
                notification_type,
                message_content,
                sms_status,
                sms_reason,
                now_str,
            ),
        )
        logs.append(
            {
                "channel": "SMS",
                "send_status": sms_status,
                "failure_reason": sms_reason,
            }
        )

    return logs
