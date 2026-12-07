# 설계 변경 이력 및 오류·수정 이력

## 1. 기존 설계 대비 변경 이력

| 번호 | 구분 | 기존 설계 | 변경 내용 | 변경 이유 |
| --- | --- | --- | --- | --- |
| **CHG-01** | 유스케이스 범위 | 21개 유스케이스 언급 | 첨부된 `최종_유스케이스다이어그램.pdf` 실측 기준 **22개(`UC-01 ~ UC-22`) 전체** 구현 | 문서에 `UC-22(작업 불가 일정 관리)`가 포함되어 있어 누락 없이 정합성 확보 |
| **CHG-02** | 로그인 진입점 | 관리자 로그인(`UC-07`)과 작업자 로그인(`UC-17`) 화면 분리 | 고객 메인 푸터에 **`직원 로그인(/login)` 통합 진입점** 제공 및 로그아웃 시 `/login` 리다이렉트 (기존 `/admin/login`, `/worker/login` 유지) | 고객 화면 UI 단순화 및 실제 서비스 UX 개선. 내부 권한 세션은 엄격히 분리하며 작업자 생성 시 관리자 ID 중복 검사 추가 |
| **CHG-03** | 설정 관리 | 미확정 정책(외부 문의 URL, 기본 요금, 알림 테스트 모드) | `system_settings` 키-값 테이블 추가 | 미확정 정책을 코드에 하드코딩하지 않고 DB 설정값으로 유연하게 관리 |
| **CHG-04** | 전화번호 암호화 | 외부 암호화 라이브러리 사용 가능 | Python 표준 라이브러리(`hmac`, `hashlib`, `os.urandom`) 기반 인증 암호화 + 검색용 `phone_hash` 컬럼 도입 | Windows/macOS/PythonAnywhere에서 C 확장 빌드 오류 없이 즉시 실행 가능하고 암호화 상태에서도 인덱스 검색 지원 |
| **CHG-05** | 외부 API 연동 | 실제 휴대전화 SMS 인증 API 및 카카오 알림톡/SMS API | 어댑터 패턴(`services/external.py`) 기반 모의 서비스 구현 + `SHOW_DEMO_AUTH_CODE` 환경변수 기본 OFF | 유료 API 키 없이도 인증·알림톡 성공·실패→SMS 자동 대체 흐름을 검증하되 운영 환경 인증번호 노출 차단 |
| **CHG-06** | 시퀀스 다이어그램 PDF | `최종_시퀀스다이어그램.pdf` | 확인 결과 `최종_클래스다이어그램.pdf`와 동일 파일(SHA-1 일치)임을 사용자에게 고지 | 요구분석서·유스케이스 이벤트 흐름·클래스 다이어그램을 교차 검증하여 메시지 전달 순서 및 예외 흐름 구현 |
| **CHG-07** | 관리자 일정 관리 확장 | 날짜 선택 기반 영업시간 설정 및 불가 일정 조회 | **월간 캘린더**, 날짜 일정 초기화(`DELETE`), **관리자용 작업자 불가 일정 등록·수정·삭제** 추가 | 월 단위 영업시간·휴무·예약·차단 현황을 한눈에 파악하고 관리자가 일정 조율 결과를 직접 반영할 수 있도록 개선 |
| **CHG-08** | 고객 예약 UX 확장 | 주소 단일 텍스트 입력 및 단순 취소 확인 | **카카오 우편번호 검색 API(`t1.kakaocdn.net`) + 상세 주소 입력**, 비새로고침 인증(입력 폼 유지), **확정 예약 취소 시 수수료 안내 팝업** 추가 | 실제 서비스 수준의 입력 편의성 및 확정 후 취소 수수료 고지 UX 강화 |
| **CHG-09** | 예약 검색·필터링 | 관리자·작업자 예약 단순 목록 표시 | 관리자 `예약 관리` 및 작업자 `배정 일정`에 **상태·날짜·키워드 실시간 검색 필터** 추가 | 예약 데이터 누적 시 관리자와 작업자가 원하는 예약을 즉시 찾을 수 있도록 실사용성 개선 |
| **CHG-10** | 리뷰 답변 비공개 & 작업자 편의 | 리뷰 비공개·삭제만 지원, 작업자 완료 후 사진 보완만 지원 | **관리자 답변(댓글) 비공개/공개 전환**(`reply_is_hidden` 자동 마이그레이션), **완료 후 현장 특이사항 수정(`PUT /note`)**, **작업자/관리자 비밀번호 변경 UI** 추가 | 운영 중 답변 임시 숨김, 현장 특이사항 보완, 계정 비밀번호 관리 요구사항 반영 |
| **CHG-11** | 보안 하드닝 (PR #1) | 기본 업로드 및 템플릿 문자열 조합 | **SVG 업로드 차단**, 관리자 대시보드 `esc()` HTML 이스케이프(Stored XSS 방어), 인증번호 `hmac.compare_digest` 상수 시간 비교 적용 | 웹 애플리케이션 주요 보안 취약점(XSS, 타이밍 공격, 인증 우회) 사전 차단 |

---

## 2. 개발 중 오류 및 수정 이력

| 번호 | 발생 단계 | 오류 내용 | 원인 | 수정 조치 | 검증 결과 |
| --- | --- | --- | --- | --- | --- |
| **ISS-01** | 2단계 (`pytest`) | `ModuleNotFoundError: No module named 'app'` | `tests/` 하위에서 루트 모듈 import 경로 미설정 | `pytest.ini`에 `pythonpath = .` 및 `testpaths = tests` 추가 | `pytest -v` 정상 수집 및 통과 |
| **ISS-02** | 3단계 (`app.py`) | 라우트 편집 중 중복 라우트 발생 및 슬라이싱으로 `create_app()` 반환부 누락 (`NoneType`) | 중복 제거 시 줄 번호 오계산으로 파일 하단 절단 | 관리자·작업자 라우트 및 `return app` 복원 후 `py_compile` 및 `pytest` 재검증 | 전체 테스트 통과 |
| **ISS-03** | 3단계 (`app.js`) | 예약 취소 및 리뷰 저장 버튼의 `data-*` 속성명 불일치 | HTML 템플릿과 JS 이벤트 바인딩 속성명 차이 | `static/js/app.js` 속성명을 HTML 템플릿과 통일 | 프론트엔드 이벤트 바인딩 일치 |
| **ISS-04** | GitHub Pages 배포 | `HTTP 422: Your current plan does not support GitHub Pages` | 저장소가 Private 상태라 무료 플랜에서 Pages 미지원 | 사용자 승인 후 Public 전환 및 `gh-pages` 브랜치 활성화 | 정적 디자인 페이지 정상 배포 |
| **ISS-05** | PythonAnywhere 배포 | `/admin` 로그인 시 `500 Internal Server Error` | `init_db.py` 실행 시 기본 키, WSGI에서는 별도 `APP_ENC_KEY`를 사용해 전화번호 복호화 실패 | WSGI와 DB 초기화 암호화 키 통일 | `/admin` 대시보드 정상 접속 |
| **ISS-06** | 신규 작업자 로그인 | 작업자 계정 생성 후 로그아웃하여 로그인 시 실패 | `admin_logout`이 `/login`이 아닌 관리자 전용 `/admin/login`으로 리다이렉트 | `admin_logout`·`worker_logout` 모두 통합 로그인(`/login`)으로 수정 | `test_new_worker_login_after_admin_logout_and_password_change` PASS |
| **ISS-07** | 우편번호 API | `t1.daumcdn.net` 도메인 종료 예정 안내 문구 노출 | 구 다음 CDN 주소 사용 | 최신 카카오 CDN(`t1.kakaocdn.net`)으로 이전 및 `kakao.Postcode`/`daum.Postcode` 양쪽 호환 처리 | 안내 문구 제거 및 정상 검색 |
| **ISS-08** | 고객 예약 UX | 예약 폼을 먼저 입력한 뒤 본인인증 완료 시 입력값 초기화 | 인증 성공 시 무조건 `window.location.reload()` 호출 | `/reserve`에 `data-no-reload="1"` 적용해 인증 카드만 DOM 부분 교체 | 입력값·첨부 사진 유지 확인 |
| **ISS-09** | 관리자 일정 UI | 작업자 불가 일정 `시간대 불가` 선택 시 시간 입력칸이 `불가 사유` 칸과 겹침 | 130px 그리드 1칸 안에 `<input type="time">` 2개 배치 | 2줄 구조로 분리해 시간대 선택 시 아래 줄에 넓게 펼침 | PC/모바일 레이아웃 정상 |
| **ISS-10** | PythonAnywhere 운영 | 사이트 극심한 지연, Reload 타임아웃, `sqlite3.OperationalError: database is locked` | PythonAnywhere 공유 NFS 파일시스템과 SQLite `PRAGMA journal_mode = WAL` 락 충돌 | `database.py`에서 `WAL` 제거(기본 `DELETE` 모드 전환) 및 DB 재생성 | `pytest 21/21 PASS` 및 락 해소 |
| **ISS-11** | 취소 팝업 반영 | 코드 배포 후 브라우저에서 확정 예약 취소 수수료 팝업 미표시 | 브라우저가 이전 `static/js/app.js`를 캐싱 | `templates/base.html`에 `?v=20261207` 캐시 버스팅 쿼리 추가 | 새 JS 즉시 로드 확인 |
