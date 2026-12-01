from flask import Flask, render_template

app = Flask(__name__)

# 디자인 미리보기용 샘플 데이터 (2단계에서 SQLite DB로 교체)
SAMPLE_REVIEWS = [
    {
        "id": 1,
        "customer_name": "김*연",
        "rating": 5,
        "date": "2026-11-28",
        "content": "물때랑 곰팡이가 정말 심했는데 새 화장실처럼 깨끗해졌어요! 사진으로 전후 비교도 바로 볼 수 있어서 믿음이 갑니다.",
        "admin_reply": "소중한 리뷰 감사합니다! 다음에도 깔끔한 서비스로 보답하겠습니다.",
    },
    {
        "id": 2,
        "customer_name": "박*훈",
        "rating": 5,
        "date": "2026-11-25",
        "content": "회원가입 없이 휴대폰 인증만으로 1분 만에 예약해서 너무 편했습니다. 시간 약속도 정확했어요.",
        "admin_reply": "편리하게 이용하셨다니 기쁩니다. 언제든 편하게 찾아주세요!",
    },
    {
        "id": 3,
        "customer_name": "이*서",
        "rating": 4,
        "date": "2026-11-20",
        "content": "배수구랑 실리콘 부분까지 꼼꼼하게 작업해주셨습니다. 안내사항도 친절했어요.",
        "admin_reply": None,
    },
]

SAMPLE_RESERVATIONS = [
    {
        "number": "R-20261201-001",
        "short_id": "R-001",
        "customer_name": "김민수",
        "phone": "010-1234-5678",
        "address": "목포대 인근 원룸 302호",
        "bathrooms": 1,
        "date": "2026-12-01",
        "time": "10:00",
        "status": "PENDING",
        "status_label": "대기",
        "payment_status": "UNPAID",
        "payment_label": "미결제",
        "amount": None,
        "worker_name": None,
        "request": "샤워부스 유리 물때 집중 청소 부탁드립니다.",
    },
    {
        "number": "R-20261201-002",
        "short_id": "R-002",
        "customer_name": "이서연",
        "phone": "010-2345-6789",
        "address": "목포대 인근 원룸 204호",
        "bathrooms": 1,
        "date": "2026-12-01",
        "time": "14:00",
        "status": "CONFIRMED",
        "status_label": "확정",
        "payment_status": "PAID",
        "payment_label": "결제 완료",
        "amount": 35000,
        "worker_name": "홍길동",
        "request": "현관 비밀번호는 문자로 안내드렸습니다.",
    },
    {
        "number": "R-20261201-003",
        "short_id": "R-003",
        "customer_name": "박지훈",
        "phone": "010-3456-7890",
        "address": "무안군 청계면 도림로 12",
        "bathrooms": 2,
        "date": "2026-12-01",
        "time": "09:00",
        "status": "COMPLETED",
        "status_label": "완료",
        "payment_status": "PAID",
        "payment_label": "결제 완료",
        "amount": 60000,
        "worker_name": "김청소",
        "request": "안방 화장실 곰팡이 제거 요청합니다.",
    },
    {
        "number": "R-20261130-004",
        "short_id": "R-004",
        "customer_name": "최유진",
        "phone": "010-4567-8901",
        "address": "목포시 하당로 88 101동 502호",
        "bathrooms": 1,
        "date": "2026-11-30",
        "time": "16:00",
        "status": "CANCELLED",
        "status_label": "취소",
        "payment_status": "REFUND_PENDING",
        "payment_label": "환불 대기",
        "amount": 30000,
        "worker_name": "홍길동",
        "request": "개인 일정 변경으로 취소",
    },
]

SAMPLE_WORKERS = [
    {"id": 1, "name": "홍길동", "login_id": "worker1", "is_active": True, "today_count": 2},
    {"id": 2, "name": "김청소", "login_id": "worker2", "is_active": True, "today_count": 1},
    {"id": 3, "name": "이휴직", "login_id": "worker3", "is_active": False, "today_count": 0},
]


@app.route("/")
def customer_home():
    return render_template("customer/index.html", reviews=SAMPLE_REVIEWS)


@app.route("/reserve")
def customer_reserve():
    return render_template("customer/reserve.html")


@app.route("/reservations")
def customer_reservations():
    return render_template(
        "customer/reservations.html", reservations=SAMPLE_RESERVATIONS
    )


@app.route("/results")
def customer_results():
    completed = [r for r in SAMPLE_RESERVATIONS if r["status"] == "COMPLETED"]
    return render_template("customer/results.html", reservations=completed)


@app.route("/admin")
def admin_dashboard():
    kpi = {
        "today_total": 5,
        "pending_count": 2,
        "completed_count": 3,
        "today_revenue": 150000,
    }
    return render_template(
        "admin/dashboard.html",
        kpi=kpi,
        reservations=SAMPLE_RESERVATIONS,
        workers=SAMPLE_WORKERS,
        reviews=SAMPLE_REVIEWS,
    )


@app.route("/worker")
def worker_home():
    assigned = [r for r in SAMPLE_RESERVATIONS if r["status"] in ("CONFIRMED", "COMPLETED")]
    return render_template("worker/index.html", assigned=assigned)


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5001)
