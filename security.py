"""보안 유틸리티: 비밀번호 해시, 인증번호 해시, 휴대전화 번호 암호화/복호화."""
import base64
import hashlib
import hmac
import os
import re
from werkzeug.security import check_password_hash, generate_password_hash

# 로컬/시연 기본 키 (운영 환경에서는 환경변수 APP_ENC_KEY로 주입)
_SECRET_KEY = os.environ.get(
    "APP_ENC_KEY", "cleaning-service-se-team1-default-key-2026"
).encode("utf-8")


def normalize_phone(phone: str) -> str:
    """숫자만 추출해 010-XXXX-XXXX 형태로 정규화."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits.startswith("010"):
        return f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
    return digits


def is_valid_phone(phone: str) -> bool:
    digits = re.sub(r"\D", "", phone or "")
    return len(digits) in (10, 11) and digits.startswith("01")


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    return check_password_hash(password_hash, password)


def hash_auth_code(code: str, salt: str) -> str:
    return hmac.new(_SECRET_KEY, f"{salt}:{code}".encode("utf-8"), hashlib.sha256).hexdigest()


def hash_phone(phone: str) -> str:
    normalized = normalize_phone(phone)
    return hmac.new(_SECRET_KEY, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def _keystream(nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(
            _SECRET_KEY, nonce + counter.to_bytes(4, "big"), hashlib.sha256
        ).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_phone(phone: str) -> str:
    """전화번호 대칭 암호화 (표준 라이브러리 기반 nonce + HMAC 무결성 태그)."""
    normalized = normalize_phone(phone).encode("utf-8")
    nonce = os.urandom(16)
    stream = _keystream(nonce, len(normalized))
    ciphertext = bytes(a ^ b for a, b in zip(normalized, stream))
    tag = hmac.new(_SECRET_KEY, nonce + ciphertext, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")


def decrypt_phone(token: str) -> str:
    if not token:
        return ""
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, tag, ciphertext = raw[:16], raw[16:32], raw[32:]
    expected = hmac.new(_SECRET_KEY, nonce + ciphertext, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Invalid encrypted phone token")
    stream = _keystream(nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode("utf-8")


def mask_name(name: str) -> str:
    if not name:
        return "고객"
    if len(name) <= 1:
        return name
    if len(name) == 2:
        return name[0] + "*"
    return name[0] + "*" * (len(name) - 2) + name[-1]
