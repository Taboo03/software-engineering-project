"""SQLite 데이터베이스 연결 및 트랜잭션 헬퍼."""
import sqlite3
from pathlib import Path
from flask import current_app, g

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "instance" / "cleaning.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"


def get_db_path() -> Path:
    try:
        configured = current_app.config.get("DATABASE")
        if configured:
            return Path(configured)
    except RuntimeError:
        pass
    return DEFAULT_DB_PATH


def connect_db(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_db()
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_schema(db_path: Path | None = None):
    conn = connect_db(db_path)
    try:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        conn.executescript(schema_sql)
        conn.commit()
    finally:
        conn.close()


def ensure_migrations(db_path: Path | None = None):
    """기존 SQLite DB에 신규 컬럼이 없을 경우 안전하게 자동 추가."""
    conn = connect_db(db_path)
    try:
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(reviews)").fetchall()
        }
        if cols and "reply_is_hidden" not in cols:
            conn.execute(
                "ALTER TABLE reviews ADD COLUMN reply_is_hidden INTEGER NOT NULL DEFAULT 0"
            )
            conn.commit()
    finally:
        conn.close()


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute(
        "SELECT setting_value FROM system_settings WHERE setting_key = ?", (key,)
    ).fetchone()
    return row["setting_value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str):
    conn.execute(
        """
        INSERT INTO system_settings (setting_key, setting_value)
        VALUES (?, ?)
        ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value
        """,
        (key, str(value)),
    )
