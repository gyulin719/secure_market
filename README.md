# Secure Market

Flask 기반 중고거래 플랫폼입니다. 
회원가입, 상품 등록·검색, 1:1/전체 채팅, 신고 자동 차단, 내부 지갑 송금, 관리자 기능을 포함합니다.

## 주요 기능

- 아이디·이메일 중복 방지, scrypt 비밀번호 해시, 세션 버전 기반 강제 로그아웃
- 상품 등록·수정·삭제·판매 완료, 이미지 형식 검증 및 재인코딩
- 상품명·설명 검색, 최신순/가격순 정렬, 차단·삭제 상품 검색 제외
- 전체 채팅과 1:1 채팅
- 사용자·상품 신고, 임계치 이상 자동 차단/휴면
- 정수 원 단위 지갑과 원자적 잔액 차감·증가, 중복 송금 방지 토큰
- 관리자 사용자/상품/신고/송금/메시지 관리 및 감사 로그
- 전역 CSRF 방어, ORM 기반 파라미터 바인딩, Jinja 자동 이스케이프, 보안 헤더, 요청 속도 제한

## 실행

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
cp .env.example .env
flask --app run.py init-db
flask --app run.py create-admin
flask --app run.py run --debug
```

브라우저에서 `http://127.0.0.1:5000`에 접속합니다.

데모 데이터가 필요하면 빈 DB에서 다음을 실행합니다.

```bash
flask --app run.py seed-demo
```

데모 계정 비밀번호는 `DemoPassword!123`입니다.

## 테스트

```bash
pytest -q
```

## 운영 배포 전 필수 조치

1. `SECRET_KEY`를 48바이트 이상 무작위 값으로 설정합니다.
2. HTTPS 뒤에서 실행하고 `SESSION_COOKIE_SECURE=true`를 설정합니다.
3. SQLite 대신 PostgreSQL을 사용하고 `DATABASE_URL`을 변경합니다.
4. `TRUSTED_HOSTS`에 실제 도메인만 지정합니다.
5. `RATELIMIT_STORAGE_URI`를 Redis로 변경해 여러 프로세스가 제한 상태를 공유하게 합니다.
6. Flask 개발 서버를 사용하지 말고 Gunicorn/Waitress와 리버스 프록시를 사용합니다.
7. 업로드 파일은 애플리케이션 코드와 분리된 전용 저장소에 두고 악성 파일 검사를 추가합니다.
8. 관리자 2단계 인증, 이메일 인증, 비밀번호 재설정, 거래 이상 탐지, 백업·복구 절차를 추가합니다.

## 설계상 제한

- 실제 금융기관 송금이 아니라 플랫폼 내부 잔액 이동입니다.
- 채팅은 서버 렌더링 방식이며 WebSocket 실시간 알림은 포함하지 않았습니다.

