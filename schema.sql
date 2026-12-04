PRAGMA foreign_keys = ON;

-- 1. 관리자 (Admin)
CREATE TABLE IF NOT EXISTS admins (
    admin_id INTEGER PRIMARY KEY AUTOINCREMENT,
    login_id TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'ROOT' CHECK (role IN ('ROOT')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 2. 작업자 (Worker)
CREATE TABLE IF NOT EXISTS workers (
    worker_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    login_id TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 3. 휴대전화 인증 세션 (PhoneAuthSession)
CREATE TABLE IF NOT EXISTS phone_auth_sessions (
    session_id TEXT PRIMARY KEY,
    phone_number_enc TEXT NOT NULL,
    phone_hash TEXT NOT NULL,
    auth_code_hash TEXT NOT NULL,
    code_expires_at TEXT NOT NULL,
    resend_count INTEGER NOT NULL DEFAULT 0,
    is_verified INTEGER NOT NULL DEFAULT 0 CHECK (is_verified IN (0, 1)),
    session_expires_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_phone_auth_hash ON phone_auth_sessions(phone_hash);

-- 4. 영업 일정 (OperatingSchedule)
CREATE TABLE IF NOT EXISTS operating_schedules (
    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_date TEXT NOT NULL UNIQUE,
    open_time TEXT NOT NULL,
    close_time TEXT NOT NULL,
    slot_interval_minutes INTEGER NOT NULL DEFAULT 120 CHECK (slot_interval_minutes > 0),
    is_closed_all_day INTEGER NOT NULL DEFAULT 0 CHECK (is_closed_all_day IN (0, 1))
);

-- 5. 매장 차단 시간 (BlockedTimeSlot)
CREATE TABLE IF NOT EXISTS blocked_time_slots (
    block_id INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_id INTEGER NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    reason TEXT,
    FOREIGN KEY (schedule_id) REFERENCES operating_schedules(schedule_id) ON DELETE CASCADE
);

-- 6. 작업자 불가 일정 (WorkerUnavailableSchedule)
CREATE TABLE IF NOT EXISTS worker_unavailable_schedules (
    unavailable_id INTEGER PRIMARY KEY AUTOINCREMENT,
    worker_id INTEGER NOT NULL,
    target_date TEXT NOT NULL,
    is_all_day INTEGER NOT NULL DEFAULT 0 CHECK (is_all_day IN (0, 1)),
    start_time TEXT,
    end_time TEXT,
    reason TEXT,
    FOREIGN KEY (worker_id) REFERENCES workers(worker_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_worker_unavail_date ON worker_unavailable_schedules(worker_id, target_date);

-- 7. 예약 (Reservation)
CREATE TABLE IF NOT EXISTS reservations (
    reservation_number TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    customer_phone_enc TEXT NOT NULL,
    customer_phone_hash TEXT NOT NULL,
    address TEXT NOT NULL,
    bathroom_count INTEGER NOT NULL CHECK (bathroom_count >= 1),
    reserved_date TEXT NOT NULL,
    reserved_time TEXT NOT NULL,
    customer_request TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'CANCELLED')),
    assigned_worker_id INTEGER,
    assigned_worker_name TEXT,
    work_note TEXT,
    admin_notice TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    confirmed_at TEXT,
    completed_at TEXT,
    cancelled_by TEXT CHECK (cancelled_by IS NULL OR cancelled_by IN ('CUSTOMER', 'ADMIN')),
    cancelled_at TEXT,
    FOREIGN KEY (assigned_worker_id) REFERENCES workers(worker_id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_res_date_time ON reservations(reserved_date, reserved_time);
CREATE INDEX IF NOT EXISTS idx_res_phone_hash ON reservations(customer_phone_hash);
CREATE INDEX IF NOT EXISTS idx_res_worker ON reservations(assigned_worker_id);

-- 8. 작업 사진 (WorkPhoto)
CREATE TABLE IF NOT EXISTS work_photos (
    photo_id INTEGER PRIMARY KEY AUTOINCREMENT,
    reservation_number TEXT NOT NULL,
    photo_type TEXT NOT NULL CHECK (photo_type IN ('BEFORE', 'AFTER')),
    image_url TEXT NOT NULL,
    uploaded_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (reservation_number) REFERENCES reservations(reservation_number) ON DELETE CASCADE
);

-- 9. 결제 (Payment)
CREATE TABLE IF NOT EXISTS payments (
    payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    reservation_number TEXT NOT NULL UNIQUE,
    final_amount INTEGER,
    payment_status TEXT NOT NULL DEFAULT 'UNPAID' CHECK (payment_status IN ('UNPAID', 'PAID', 'REFUND_PENDING', 'REFUNDED')),
    paid_at TEXT,
    refunded_at TEXT,
    FOREIGN KEY (reservation_number) REFERENCES reservations(reservation_number) ON DELETE CASCADE
);

-- 10. 운영 지출 (OperatingExpense)
CREATE TABLE IF NOT EXISTS operating_expenses (
    expense_id INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_date TEXT NOT NULL,
    category TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    memo TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 11. 리뷰 (Review)
CREATE TABLE IF NOT EXISTS reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    reservation_number TEXT NOT NULL UNIQUE,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    content TEXT NOT NULL,
    is_hidden INTEGER NOT NULL DEFAULT 0 CHECK (is_hidden IN (0, 1)),
    hidden_reason TEXT,
    hidden_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT,
    admin_reply TEXT,
    reply_is_hidden INTEGER NOT NULL DEFAULT 0 CHECK (reply_is_hidden IN (0, 1)),
    reply_updated_at TEXT,
    FOREIGN KEY (reservation_number) REFERENCES reservations(reservation_number) ON DELETE CASCADE
);

-- 12. 리뷰 처리 이력 (ReviewActionLog) - 원본 리뷰 삭제 시에도 영구 보존
CREATE TABLE IF NOT EXISTS review_action_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_review_id INTEGER NOT NULL,
    reservation_number TEXT NOT NULL,
    admin_id INTEGER NOT NULL,
    action_type TEXT NOT NULL CHECK (action_type IN ('HIDE', 'DELETE')),
    reason TEXT NOT NULL,
    acted_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 13. 알림 (Notification)
CREATE TABLE IF NOT EXISTS notifications (
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    reservation_number TEXT NOT NULL,
    recipient_phone_enc TEXT NOT NULL,
    notification_type TEXT NOT NULL CHECK (notification_type IN ('CONFIRM', 'CHANGE', 'ADMIN_CANCEL')),
    channel TEXT NOT NULL CHECK (channel IN ('ALIMTALK', 'SMS')),
    message_content TEXT NOT NULL,
    send_status TEXT NOT NULL CHECK (send_status IN ('SUCCESS', 'FAIL')),
    failure_reason TEXT,
    sent_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (reservation_number) REFERENCES reservations(reservation_number) ON DELETE CASCADE
);

-- 시스템 설정 (미확정 정책 및 운영 설정 관리)
CREATE TABLE IF NOT EXISTS system_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL
);
