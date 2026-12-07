"""작업 전/후 이미지 파일 검증 및 저장 유틸리티."""
import uuid
from pathlib import Path
from werkzeug.datastructures import FileStorage

from database import BASE_DIR

UPLOAD_DIR = BASE_DIR / "static" / "uploads"
# SVG는 스크립트를 포함할 수 있어 업로드 허용 목록에서 제외 (저장형 XSS 방지)
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def save_work_photo(file_obj: FileStorage, reservation_number: str, photo_type: str) -> str:
    if not file_obj or not file_obj.filename:
        raise ValueError("업로드할 이미지 파일이 필요합니다.")

    ext = Path(file_obj.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("지원하지 않는 이미지 형식입니다. (jpg, png, webp, gif 허용)")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = f"{reservation_number}_{photo_type.lower()}_{uuid.uuid4().hex[:8]}{ext}"
    dest = UPLOAD_DIR / safe_name
    file_obj.save(str(dest))
    return f"/static/uploads/{safe_name}"
