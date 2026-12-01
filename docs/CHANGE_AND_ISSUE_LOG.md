# 설계 변경 이력 및 오류·수정 이력

## 1. 기존 설계 대비 변경 이력

| 번호 | 구분 | 기존 설계 | 변경 내용 | 변경 이유 |
| --- | --- | --- | --- | --- |
| **CHG-01** | 유스케이스 범위 | 21개 유스케이스 언급 | 첨부된 `최종_유스케이스다이어그램.pdf` 실측 기준 **22개(`UC-01 ~ UC-22`) 전체** 구현 | 문서에 `UC-22(작업 불가 일정 관리)`가 포함되어 있어 누락 없이 정합성 확보 |
| **CHG-02** | 로그인 진입점 | 관리자 로그인(`UC-07`)과 작업자 로그인(`UC-17`) 화면 분리 | 고객 메인 푸터에 **`직원 로그인(/login)` 통합 진입점** 제공 (기존 `/admin/login`, `/worker/login`도 유지) | 고객 화면 UI 단순화 및 실제 서비스 UX 개선. 내부 인증·권한 세션은 엄격히 분리하며 작업자 생성 시 관리자 ID 중복 검사 추가 |
| **CHG-03** | 설정 관리 | 미확정 정책(외부 문의 URL, 기본 요금, 알림 테스트 모드) | `system_settings` 키-값 테이블 추가 | 미확정 정책을 코드에 하드코딩하지 않고 DB 설정값으로 유연하게 관리 |
| **CHG-04** | 전화번호 암호화 | 외부 암호화 라이브러리 사용 가능 | Python 표준 라이브러리(`hmac`, `hashlib`, `os.urandom`) 기반 인증 암호화 + 검색용 `phone_hash` 컬럼 도입 | Windows/macOS 환경에서 C 확장 패키지 빌드 오류 없이 즉시 실행 가능하도록 호환성 확보 및 암호화 상태에서도 인덱스 검색 지원 |
| **CHG-05** | 외부 API 연동 | 실제 휴대전화 SMS 인증 API 및 카카오 알림톡/SMS API | 어댑터 패턴(`services/external.py`) 기반 모의 서비스 구현 + 관리자 알림 모드 전환 제공 | 별도 유료 API 키 없이도 인증·알림톡 성공·알림톡 실패→SMS 자동 대체 흐름을 100% 재현 및 검증 |
| **CHG-06** | 시퀀스 다이어그램 PDF | `최종_시퀀스다이어그램.pdf` | 업로드 확인 시 `최종_클래스다이어그램.pdf`와 동일 파일(SHA-1 일치)임을 확인하여 사용자에게 고지 | 요구분석서·유스케이스 이벤트 흐름·클래스 다이어그램을 교차 검증하여 메시지 전달 순서 및 예외 흐름 구현 |

---

## 2. 개발 중 오류 및 수정 이력

| 번호 | 발생 단계 | 오류 내용 | 원인 | 수정 조치 | 검증 결과 |
| --- | --- | --- | --- | --- | --- |
| **ISS-01** | 2단계 (`pytest`) | `ModuleNotFoundError: No module named 'app'` | `tests/` 하위에서 루트 모듈 import 경로 미설정 | `pytest.ini`에 `pythonpath = .` 및 `testpaths = tests` 추가 | `pytest -v` 정상 수집 및 통과 |
| **ISS-02** | 3단계 (`app.py`) | 라우트 블록 편집 중 중복 라우트 발생 및 슬라이싱으로 `create_app()` 반환부 누락 (`NoneType`) | 중복 제거 시 줄 번호 오계산으로 파일 하단 절단 | 관리자·작업자 라우트 및 `return app` 복원 후 `py_compile` 및 `pytest` 재검증 | 8/8 테스트 통과 |
| **ISS-03** | 3단계 (`app.js`) | 예약 취소 및 리뷰 저장 버튼의 `data-*` 속성명 불일치 (`data-cancel-res` vs `data-cancel-reservation`) | HTML 템플릿과 JS 이벤트 바인딩 속성명 차이 | `static/js/app.js`를 HTML 템플릿 속성명(`data-cancel-reservation`, `data-review-form`, `data-review-save`)으로 통일 | 프론트엔드 이벤트 바인딩 일치 확인 |
| **ISS-04** | 디자인 공유 (GitHub Pages) | `HTTP 422: Your current plan does not support GitHub Pages for this repository` | 저장소가 Private(비공개) 상태라 무료 플랜에서 Pages 미지원 | 사용자 승인 후 저장소를 Public으로 전환하고 `gh-pages` 브랜치 배포 활성화 | `https://taboo03.github.io/software-engineering-project/` 정상 배포 |
