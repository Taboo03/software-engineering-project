"""Flask 템플릿을 GitHub Pages용 정적 HTML/CSS/JS로 내보내는 스크립트."""
import shutil
from pathlib import Path
from app import app

OUT_DIR = Path("site")

ROUTES = {
    "/": "index.html",
    "/reserve": "reserve.html",
    "/reservations": "reservations.html",
    "/results": "results.html",
    "/admin": "admin.html",
    "/worker": "worker.html",
}

REPLACEMENTS = [
    ('href="/static/', 'href="static/'),
    ('src="/static/', 'src="static/'),
    ('href="/results#review-section"', 'href="results.html#review-section"'),
    ('href="/reservations"', 'href="reservations.html"'),
    ('href="/reserve"', 'href="reserve.html"'),
    ('href="/results"', 'href="results.html"'),
    ('href="/admin"', 'href="admin.html"'),
    ('href="/worker"', 'href="worker.html"'),
    ('href="/"', 'href="index.html"'),
]


def export():
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)

    # static 폴더 복사
    shutil.copytree("static", OUT_DIR / "static")

    # 각 라우트 HTML 렌더링 및 상대경로 치환
    client = app.test_client()
    for route, filename in ROUTES.items():
        resp = client.get(route)
        assert resp.status_code == 200, f"{route} failed: {resp.status_code}"
        html = resp.get_data(as_text=True)
        for old, new in REPLACEMENTS:
            html = html.replace(old, new)
        (OUT_DIR / filename).write_text(html, encoding="utf-8")

    # GitHub Pages Jekyll 비활성화 파일
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Exported {len(ROUTES)} pages to {OUT_DIR.resolve()}")


if __name__ == "__main__":
    export()
