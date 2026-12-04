# Snupel FastAPI

## 서비스 종료 안내

강원 스포츠 패스포트(Snupel) 서비스는 종료되었습니다.

강원도 스포츠 관광 패스포트 **Snupel**의 FastAPI 백엔드입니다. 회원 인증, 스포츠·관광 콘텐츠 탐색, 코스 추천, 패스포트·스탬프 수집, 인증 사진 제출, 커뮤니티 피드, 관리자 검수 기능을 제공합니다.

서버 API와 DB는 이 저장소에서 관리합니다. MySQL 테이블 정의는 `app/models/`, 스키마 변경 이력은 `alembic/versions/`, DB 연결 설정은 `app/config/`에 있습니다. 화면과 정적 사이트 배포는 별도 [`snupel` 프론트엔드 저장소](https://github.com/snupels/snupel)가 담당합니다.

## 기술 스택

- Python 3.12
- FastAPI, Pydantic
- SQLAlchemy async ORM, MySQL, Alembic
- SQLAdmin
- `uv` 패키지 관리
- S3 호환 스토리지 업로드 URL 발급

## 빠른 시작

필요한 도구는 Python 3.12, `uv`, MySQL입니다.

```bash
git clone <repository-url>
cd snupel-fastapi
cp .env.example .env
uv sync
uv run --env-file .env alembic upgrade head
uv run --env-file .env uvicorn app.main:app --reload --port 8000
```

기본 개발 DB URL은 `mysql+aiomysql://snupel:snupel@127.0.0.1:3306/snupel`입니다. 다른 계정이나 호스트를 쓰면 `.env`의 `DATABASE_URL`을 바꾸면 됩니다.

서버 실행 후 확인할 수 있는 주소입니다.

| 주소 | 용도 |
| --- | --- |
| `http://localhost:8000/docs` | Swagger UI |
| `http://localhost:8000/api/docs` | OpenAPI JSON |
| `http://localhost:8000/api/health` | 헬스 체크 |
| `http://localhost:8000/admin` | SQLAdmin 관리자 화면 |

## 환경 변수

`.env.example`을 복사해 `.env`를 만들고 로컬 값으로 채웁니다. `.env`에는 비밀값이 들어가므로 커밋하지 않습니다.

| 변수 | 설명 |
| --- | --- |
| `DATABASE_URL` | 비동기 MySQL 연결 문자열. 개발 환경에서는 없으면 로컬 기본값을 사용합니다. |
| `DATABASE_SSL_CA` | DB CA 인증서 묶음의 절대 경로. production에서 필수이며 서버 인증서·호스트 이름을 검증합니다. API·동기화·Alembic 연결에 공통 적용됩니다. |
| `ENVIRONMENT` | `development` 또는 `production`. production에서는 DB URL과 충분히 긴 비밀값 검사가 강화됩니다. |
| `JWT_SECRET` | API 액세스 토큰 서명 비밀값. production에서는 32바이트 이상이어야 합니다. |
| `ADMIN_SESSION_SECRET` | 관리자 세션 쿠키 서명 비밀값. 없으면 `JWT_SECRET`을 사용합니다. |
| `ADMIN_EMAILS` | SQLAdmin 로그인 허용 이메일 목록. 쉼표로 여러 개를 지정합니다. |
| `AUTH_ACCESS_TOKEN_EXPIRES_IN` | 액세스 토큰 만료 시간(초). 기본값은 604800초입니다. |
| `AUTH_ALLOWED_REDIRECT_URIS` | OAuth 로그인 후 허용할 리디렉션 URI 목록. production에서는 반드시 등록된 URI만 허용됩니다. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth 설정. |
| `KAKAO_CLIENT_ID`, `KAKAO_CLIENT_SECRET` | Kakao OAuth 설정. `KAKAO_CLIENT_ID`는 관광 데이터 주소·좌표 보완에도 사용됩니다. |
| `MAIL_HOST`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` | 관리자 로그인 OTP, 계정 찾기, 비밀번호 재설정 메일 발송 설정. |
| `DATA_GO_KR_SERVICE_KEY` | 공공데이터포털 관광·날씨 API 인증키. |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `OPENROUTER_FALLBACK_MODEL` | AI 코스 추천에 사용할 OpenRouter 설정. 키가 없으면 서비스의 fallback 추천 로직을 사용합니다. |
| `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | 인증 사진과 프로필 이미지는 비공개 버킷에 보관합니다. Cloudflare R2는 `S3_ENDPOINT_URL=https://<계정 ID>.r2.cloudflarestorage.com`과 `S3_REGION=auto`를 사용합니다. R2 업로드 URL은 요청한 이미지 형식과 파일 크기(최대 10 MiB)를 서명합니다. |
| `LOCAL_STORAGE_DIR`, `LOCAL_STORAGE_BASE_URL` | 서버에서 인증 사진과 프로필 이미지를 보관할 때 씁니다. 쓰기 가능한 비공개 디렉터리(예: `/var/lib/snupel-fastapi`)와 API HTTPS 주소를 지정합니다. 로컬 저장소를 켜면 S3 설정은 사용하지 않습니다. |
| `STAMP_IMAGE_BUCKET`, `STAMP_IMAGE_BASE_URL` | 공개 스탬프 SVG만 담는 별도 버킷과 공개 도메인(`https://assets.sportspassport.kr`)입니다. R2 연결 시 두 값을 설정하고, S3 호환 키에 두 버킷의 객체 읽기·쓰기 권한을 부여합니다. |

`MAIL_HOST`와 `MAIL_PORT`의 기본값은 각각 `smtp.daum.net`, `465`입니다.

## 데이터베이스

이 저장소는 SQLAlchemy 모델과 Alembic migration을 기준으로 MySQL 스키마를 관리합니다. 프론트엔드 저장소에는 DB migration이 없습니다. 운영 환경에서는 `DATABASE_URL`과 `DATABASE_SSL_CA`를 설정해 인증서와 호스트 이름을 검증하는 TLS 연결을 사용합니다.

새 데이터베이스에는 모든 Alembic 마이그레이션을 적용합니다.

```bash
uv run --env-file .env alembic upgrade head
```

이미 기존 스키마가 적용된 데이터베이스를 Alembic 관리 대상으로만 연결해야 할 때는 현재 head를 기준점으로 기록합니다.

```bash
uv run --env-file .env alembic stamp head
```

스키마를 바꾸는 기능을 추가할 때는 기존 migration을 수정하지 말고 `alembic/versions/`에 새 migration을 추가합니다.

## API 영역

모든 서비스 API는 `/api` 아래에 있습니다. 요청·응답 스키마와 세부 파라미터는 `/docs`에서 확인하세요.

| 경로 | 기능 |
| --- | --- |
| `/api/auth` | 회원가입, 로그인, 내 인증 정보, 프로필 수정, OAuth, 비밀번호 재설정 |
| `/api/activities`, `/api/activities/map` | 스포츠·관광 활동 CRUD와 지도 범위 조회 |
| `/api/sports`, `/api/events` | 스포츠 체험과 행사 탐색 |
| `/api/courses` | 관광 코스 CRUD와 일정 조회 |
| `/api/course-recommendations` | 사용자 조건 기반 코스 추천 |
| `/api/passports` | 사용자 패스포트와 미션 진행 현황 |
| `/api/badges`, `/api/collected-badges` | 배지 카탈로그와 사용자 수집 배지 |
| `/api/stamp-catalog`, `/api/collected-stamps` | 스탬프 카탈로그와 사용자 수집 스탬프 |
| `/api/stamp-submissions` | 인증 사진 업로드 URL 발급, 제출, 내 제출 목록, 피드 공개 설정 |
| `/api/community-feed` | 공개 인증 피드, 좋아요, 댓글, 내 피드, 팔로잉 피드 |
| `/api/community-profiles` | 커뮤니티 프로필 조회와 팔로우/언팔로우 |
| `/api/me` | 마이페이지 배지, 저장한 활동, 활동 기록, 리워드 신청 |
| `/api/weather` | 지역·좌표 기반 날씨 조회 |
| `/api/admin/*` | 관리자용 리워드 신청, 코스 미션 생성, 스탬프 제출 검수 |

인증이 필요한 API는 `Authorization: Bearer <token>` 헤더를 사용합니다. 공통 오류 응답은 기존 클라이언트 호환을 위해 `{ "error": "...", "message": "..." }` 형태를 유지합니다.

## 관광 데이터 동기화

### 맞춤 코스의 하루 일정 구성

`/api/course-recommendations`는 선택한 스포츠 체험 한 곳을 중심으로 식사·관광·휴식 후보를 별도로 확보합니다. 동일 종목 체험 업체를 여러 곳 순회하는 코스는 AI 결과에서도 거부하고 조건 기반 일정으로 대체합니다. 선택 가능한 장소가 적으면 실제 확인되는 장소만 반환합니다.

추천은 한 곳의 스포츠 체험과 주변 식사·관광·휴식을 연결합니다. 장소별 역할과 방문 순서, 예상 활동·이동 소요시간을 반환하며 여유 시간의 총량을 지킵니다. 여행일·출발 시각 입력, 도착·출발 시각 계산 및 운영시간·휴무·휴게시간 검증은 사용하지 않습니다. 캐시된 구버전 클라이언트의 `travelDate`, `startTime` 입력은 호환성을 위해 수신만 하고 추천에 반영하지 않습니다.

추천용 운영시간 추가 조회는 하지 않습니다. AI 결과에도 가능한 식사·휴식 역할이 포함되어 있는지 확인하고, 누락되면 검증된 기본 조합으로 대체합니다. 운영 점검 워크플로는 양양 해양레저 반복·강릉·원주 골프 조건으로 공개 장소 데이터만 읽어 확인합니다.

공공데이터포털 키를 `DATA_GO_KR_SERVICE_KEY`에 설정한 뒤 실행합니다.

```bash
uv run --env-file .env python -m app.jobs.sync_tourism
```

동기화 작업은 국문 TourAPI, 두루누비, 강원도 스포츠 관련 파일 데이터를 읽어 `activities` 데이터를 보강합니다. 기존 산림청 산 목록 API는 폐기되어 더 이상 호출하지 않으며, 해당 캐시 행은 연결된 기록을 보존한 채 비활성화합니다. 국문 TourAPI는 첫 실행에 관광정보 동기화 목록 전체를 대조하고, 이후 매일 한국 시간 전일 `modifiedtime`의 변경분을 반영합니다. 실패한 날짜는 다음 실행에서 순서대로 재처리합니다. `showflag=0`인 콘텐츠는 사용자 화면에서 숨깁니다. 다른 소스는 검증된 전체 목록을 받은 경우에만 해당 소스의 DB 행을 대조합니다. Kakao REST API 키가 있으면 주소와 좌표 보정에도 사용합니다.

소스별 마지막 성공 날짜·시각, 건수, 최근 오류는 `sync_state` 테이블과 `/admin/tourism-sync`에서 확인할 수 있습니다. 한 소스가 실패해도 다른 소스의 성공분은 저장되며, CLI 작업은 실패한 소스가 있으면 종료 코드 1을 반환합니다. `MAIL_*`와 `ADMIN_EMAILS`가 설정되어 있으면 실패 알림을 관리자에게 보냅니다. 마이그레이션을 적용한 뒤 첫 동기화를 실행하세요. 실행 전후 `sync_state`와 `activities`의 소스별 건수를 비교하고, `/admin/tourism-sync`에서 오류를 확인하세요.

장소 데이터의 원문 주소는 DB에 보존합니다. 응답 주소와 주소 검색에서는 확인된 행정구역 오기 `강월특별자치도`를 `강원특별자치도`로 표시합니다. 탐색·상세·지도·추천 조회는 주소 또는 시군이 명시적으로 강원도 밖인 항목을 페이지네이션 전에 제외합니다. 두루누비 수집도 설명문에 포함된 ‘강원’보다 실제 행정구역 주소를 우선합니다. 리틀코브·모쿠서프·포이푸·이스트사이드·포인트브레이크·서프스타의 확인된 이름 변형은 상세주소(층 포함)가 일치할 때만 하나로 표시하며, 스탬프 연결 항목을 우선합니다. 이 조회 규칙은 원문 행·스탬프·인증 기록을 삭제하거나 재배정하지 않습니다.

## 운영 배포

Ubuntu 서버에서 API는 systemd로 실행하며 DB는 MySQL을 사용합니다. `api.sportspassport.kr`은 Cloudflare 프록시를 거쳐 서버의 nginx(Cloudflare Origin CA 인증서, SSL 모드 Full (strict))로 들어오고, nginx가 요청을 `127.0.0.1:8000`의 uvicorn으로 넘깁니다.

서버에 이미지를 저장할 경우 `LOCAL_STORAGE_DIR=/var/lib/snupel-fastapi`와 `LOCAL_STORAGE_BASE_URL=https://api.sportspassport.kr`을 설정합니다. 인증·프로필 사진의 업로드와 조회에는 10분 동안 유효한 서명 URL을 사용합니다. `/api/storage/`에는 10 MiB 요청 제한을 적용하고, 쿼리의 서명이 로그에 남지 않도록 nginx와 uvicorn의 해당 요청 로그를 끕니다. 공개 스탬프 SVG는 API의 `/stamps/`에서 제공하므로 `STAMP_IMAGE_BASE_URL=https://api.sportspassport.kr`을 설정하면 됩니다.

- `deploy/oci/bootstrap.sh`: 새 인스턴스 1회 설정. nginx·uv 설치, OCI 기본 iptables 규칙에 80/443 허용 추가.
- `deploy/nginx/api.sportspassport.kr.conf`: API 리버스 프록시. 배포 전에 `/etc/ssl/cloudflare/api.sportspassport.kr.pem`과 `.key`에 인증서와 키를 설치합니다.
- `deploy/snupel-fastapi.service`: API 서버 systemd 서비스 (loopback 바인딩)
- `deploy/snupel-tourism-sync.service`: 관광 데이터 동기화 1회 실행 서비스
- `deploy/snupel-tourism-sync.timer`: 매일 한국 시간 08:30 동기화 타이머

`main`에 반영하거나 수동 실행하면 `.github/workflows/deploy.yml`이 `ruff`·`pytest`를 통과한 코드를 SSH로 서버에 배포하고, 의존성 동기화·Alembic 적용 후 API 서비스와 관광 데이터 타이머를 재시작합니다. 필요한 GitHub secrets는 `SSH_HOST`, `SSH_USER`(`ubuntu`), `SSH_PRIVATE_KEY`, `SSH_KNOWN_HOSTS`, `DEPLOY_PATH`(`/home/ubuntu/snupel-fastapi`)와 OAuth 값입니다. 서버의 `.env`는 배포 파일 동기화 대상에서 제외됩니다. 정적 프론트엔드는 프론트엔드 저장소에서 Cloudflare Workers로 배포합니다.

### 빈 DB에서 시작하기

1. `.env`의 `DATABASE_URL`에는 DB 인증서에 등록된 호스트 이름을, `DATABASE_SSL_CA`에는 해당 인증서의 CA 파일을 지정합니다.
2. Deploy 워크플로를 실행하면 `alembic upgrade head`가 스키마와 기본 데이터(스탬프 카탈로그·미션 등)를 만듭니다.
3. 스탬프는 API의 `/stamps/`에서 제공됩니다. R2를 사용할 경우 `uv run --env-file .env python -m scripts.upload_stamp_catalog app/static/stamps`로 업로드합니다.
4. 관광 데이터 첫 동기화를 실행합니다: `uv run --env-file .env python -m app.jobs.sync_tourism`

## 관리자 화면

관리자 화면은 `/admin`에서 SQLAdmin으로 제공됩니다. `ADMIN_EMAILS`에 등록된 사용자만 로그인할 수 있고, 로그인에는 계정 비밀번호와 이메일 OTP가 필요합니다. OTP 발송을 위해 `MAIL_*` 설정이 필요합니다.

관리자 API는 `require_admin` 의존성을 사용합니다. 관리자 계정도 일반 로그인 API에서 발급된 JWT를 사용하며, 이메일이 `ADMIN_EMAILS`에 포함되어야 합니다.

## 개발 규칙

코드는 계층 흐름을 유지합니다.

```text
routes -> deps -> services -> repositories -> models
```

- HTTP 요청·응답 처리는 `app/routes/`에 둡니다.
- 요청·응답 검증 모델은 `app/schemas/`에 둡니다.
- 비즈니스 로직은 `app/services/`, DB 접근은 `app/repositories/`에 둡니다.
- SQLAlchemy 모델은 `app/models/`에 두고 `app/models/__init__.py`에서 다시 export합니다.
- 새 테이블이나 컬럼이 필요하면 새 Alembic migration을 추가합니다.
- `/api/*` 경로, 상태 코드, 응답 shape, 오류 body는 기존 클라이언트와 호환되게 유지합니다.

## 검증

변경 전후로 관련 테스트를 먼저 돌리고, 전달 전에는 전체 검증을 실행합니다.

```bash
uv run ruff check .
uv run pytest
```

의존성을 바꾸면 `pyproject.toml`과 `uv.lock`을 함께 업데이트합니다.

## 프로젝트 구조

```text
app/
├── config/        # 환경 설정과 비동기 DB 세션
├── deps/          # 인증, 관리자 권한, rate limit 의존성
├── jobs/          # 관광 데이터 동기화 작업
├── models/        # SQLAlchemy 모델과 enum
├── repositories/  # DB 접근 계층
├── routes/        # FastAPI 라우터
├── schemas/       # Pydantic 요청·응답 스키마
├── services/      # 비즈니스 로직과 외부 API 연동
├── static/        # 스탬프 정적 이미지
├── admin.py       # SQLAdmin 설정
└── main.py        # FastAPI 앱 생성과 라우터 등록

alembic/           # DB 마이그레이션
deploy/            # OCI 인스턴스 설정, nginx, systemd 배포 파일
tests/             # pytest 테스트
```

## 자체 제작 티셔츠 신청

- `GET /api/me/passport-rewards/tee`: 본인 스탬프·신청 내역과 서버 잔여 수량.
- `POST /api/me/passport-rewards/tee/claim`: 승인되어 스탬프북에 기록된 서로 다른 스탬프 5개, 회원당 1회, 접수 완료 순 선착순 100명. 사이즈(S/M/L/XL/2XL)·수령인·연락처·우편번호·주소 및 별도 배송 동의가 필요합니다.
- 캠페인 행 잠금과 사용자·접수 순번 고유 제약으로 동시 신청을 직렬화하고 저장 완료 후 응답합니다. 동일 회원의 재시도는 기존 접수 결과를 반환합니다. 탈퇴·배송 완료로 접수 슬롯이 다시 늘어나지는 않습니다. 스탬프·배지는 차감하지 않습니다.
- 기존 `ADMIN_EMAILS` 관리자만 `/api/admin/passport-tee-claims` 목록 및 `PATCH /api/admin/passport-tee-claims/{id}` 배송 상태 관리를 이용합니다. 미션 심사 권한을 자동으로 확장하지 않습니다. 모든 관련 응답은 `no-store`입니다.
- 실제 택배 발송·재고 제작은 운영자 업무입니다. API는 접수 및 requested → preparing → shipped → completed 진행 상태를 기록하며, 배송 정보는 공개 피드나 프로필에 노출하지 않습니다.
- `TEE_TEST_MYSQL_URL`은 전용 `tee_reward_tests` DB에서만 실행하는 CI 동시성 테스트용입니다. 운영 DB에 설정하지 마세요.
