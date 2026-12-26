# 인프라 계획과 월 비용 (game_cat)

- 상태: 초안(Security 검수 전, 승인 전) / 2026-12-23 · 이슈: #20
- 범위: 계획과 비용 추정만 적는다. 실제 리소스 생성·과금·credential 발급·결제 설정은 하지 않았다. 생성은 8단계에서 승인 후 한다.
- 기준: [설계 문서](design.md) 2·3절(구성, 데이터 흐름), [화면 명세](screens/README.md).

## 0. 전제: shared infrastructure project 공용 구성을 그대로 따른다

game_cat은 shared infrastructure plan document(비공개 저장소, Orca 항목에서 승인)의 공용 GCP 구성과 공유 Cloud SQL 인스턴스 위에 올린다. 아래 항목은 내용을 다시 적지 않고 그대로 따른다.

| 영역 | 따르는 내용 |
|---|---|
| 요청 경로 | 브라우저는 Vercel 웹 주소의 `/api/*`만 부르고 Next.js rewrites가 서버 측에서 Cloud Run으로 넘긴다. 서버 주소는 서버 전용 환경 변수에만 둔다. 프록시 비밀값 헤더 없는 직접 호출은 거부한다 |
| DB 연결 | Cloud SQL 커넥터만 쓴다. 승인 네트워크는 비우고 SSL(신뢰할 수 있는 클라이언트 인증서)을 필수로 둔다 |
| 공유 인스턴스 분리 | 프로젝트 DB마다 `REVOKE CONNECT ... FROM PUBLIC`, 런타임 계정과 관리자 계정 분리, `roles/cloudsql.client`는 런타임 서비스 계정에만 공유 인스턴스 하나로 조건을 걸어 최소 부여 |
| 예산 | 50%·80% 알림, 100%에서 새 배포 중지와 Cloud Run 공개 호출 차단, 재개는 승인 |
| 배포 인증 | GitHub Actions는 키 파일 없이 Workload Identity Federation. 조건은 이 저장소와 `main` |
| Vercel | Hobby(무료). 운영 API 주소·비밀값은 Production 환경에만, 미리보기 배포 보호(Standard Protection) |
| OpenAI | 프로젝트별 키와 키마다 사용 한도. game_cat은 LLM 기능이 없어 키를 만들지 않는다 |

## 1. game_cat 추가분

| 항목 | 계획 | 이유 |
|---|---|---|
| API(FastAPI) | Cloud Run 서비스 1개, 서울(asia-northeast3), 요청 기반 과금, 최소 인스턴스 0·최대 2, 512MiB | 리플레이 검증(Python 코어 재시뮬레이션)이 들어가 요청당 CPU가 shared infrastructure project보다 크다 |
| DB | 공유 Cloud SQL 인스턴스 안에 `game_cat` DB 1개(`users`, `guests`, `matches`). 인스턴스를 새로 만들지 않는다 | 승인된 상한: 최소 인스턴스 1개 공유 |
| 리플레이 저장 | GCS 버킷 1개, 서울, Standard, 단일 리전, 비공개. 객체 경로는 `replays/<game_id>/<무작위 ID>`(지금 `game_id`는 `volleyball` 하나). 객체 버전 관리와 소프트 삭제는 끈다(소프트 삭제 보존 기간 0) | 설계 3절: 리플레이는 GCS에 쌓이고 학습에 쓴다. 결정(2026-12-23): 게임별로 나눈다. 버전·소프트 삭제가 켜져 있으면 지운 객체가 남아 60일 삭제가 지켜지지 않는다 |
| 리플레이 보관 | 이중 장치. (1) 매일 삭제 잡(Cloud Run Job + Cloud Scheduler): `python -m game_cat_api.jobs`가 경기 시각 기준 60일 지난 리플레이 객체를 지우고 `matches.replay_key`를 비운다. (2) 버킷 수명 주기 규칙: 생성 후 61일 삭제 | 확정(2026-12-24): 60일 보관. 잡이 멈춰도 수명 주기 규칙이 지운다. 인증·보관 검토(#23)와 같은 방식 |
| AI 모델 배포 | 웹 정적 파일(`apps/web/public/models/`)로 Vercel에서 서빙. 공개 버킷·Cloud CDN은 쓰지 않는다. 공개 `manifest.json`에는 가중치·구조·손잡이·`rules_version`만 두고, 예전 manifest의 MLflow 출처 필드(`source`: run ID, 레지스트리 URI)와 로컬 경로·학습 데이터 정보는 뺀다(내보내기 점검 항목, AI) | 모델이 작다(MLP, 모델당 수백 KB). 설계의 "ONNX를 Cloud CDN으로"는 별도 제안 |
| 비밀값 | Secret Manager 2개: DB 런타임 비밀번호, 프록시 비밀값. Cloud Run 비밀 참조로 주입하고 이미지·레포·CI 로그에 평문으로 두지 않는다. 프록시 비밀값은 Vercel Production 환경 변수에도 있으므로 교체할 때 두 곳을 함께 바꾼다 | 로그인은 httpOnly 쿠키 + 서버 세션(#23 Q-1 결정)이라 JWT 서명 키가 필요 없다 |
| Google OAuth | 같은 GCP 프로젝트에서 OAuth 클라이언트 관리(무료). 클라이언트 ID는 공개값. 시크릿이 필요한 흐름인지는 Back·Front와 확인 | 설계 2절 |
| 이미지 | Artifact Registry, 최근 이미지 2개만 남김 | shared infrastructure project와 같은 정책 |
| 서비스 계정 | 공유 GCP 프로젝트 안에 game_cat 전용 2개. 런타임(API) 계정과 삭제 잡 계정. 기본 Compute 서비스 계정은 쓰지 않는다. 권한은 1-1 | 같은 프로젝트의 다른 앱과 IAM 경계를 나눈다 |
| 라벨 | `app=game-cat`, `env=prod` | 결제 보고서에서 game_cat 몫을 나눠 본다 |
| 학습 | 로컬 PC. MLflow도 로컬(docker compose) | 승인된 상한. 클라우드 배포는 4절 별도 승인 |

### 1-1. 추가분 보안 점검 항목 (생성 전)

- **버킷 비공개와 재생:** 공개 액세스 방지 강제, 균일한 버킷 수준 액세스. 공개 URL·공개 버킷은 없다. 재생(V-01)은 API가 본인 확인 후 **서명 URL**로만 준다(5분 이하, 객체 하나, GET만). 서명을 위해 런타임 계정에 자기 자신에 대한 `roles/iam.serviceAccountTokenCreator`만 준다(키 파일 없이 서명).
- **IAM 경계(공유 프로젝트):** 런타임 계정은 이 버킷 하나에 버킷 수준으로 `roles/storage.objectCreator`와 `roles/storage.objectViewer`만 받는다(삭제 권한 없음). 비밀값은 비밀마다 `roles/secretmanager.secretAccessor`를 이 계정에만 주고 프로젝트 수준으로 주지 않는다. 다른 앱의 서비스 계정이 game_cat 비밀과 버킷에 접근하지 못하는지 생성 PR에서 확인한다.
- **삭제 잡 계정:** 삭제 잡 전용 런타임 서비스 계정을 둔다. 버킷 권한은 이 버킷의 객체 삭제(`storage.objects.delete`만 담은 커스텀 역할, 버킷 수준)뿐이다. `matches.replay_key`를 비우는 DB 접속(`cloudsql.client`와 전용 DB 사용자)은 Back과 정한다.
- **이름 없는 저장:** 객체 이름은 `game_id` 접두어 + 무작위 ID로 하고 `guest_id`·`google_sub`·닉네임을 넣지 않는다. 사람과의 연결은 DB의 `matches.replay_key`에만 둔다.
- **삭제 요청:** 회원은 계정 화면에서 기록이나 계정을 직접 지운다(#50). 개인정보 처리방침의 문의 메일로 받으면 운영자가 운영 계정으로 해당 객체와 매치 기록을 지운다(설계 3절). 60일 경과분은 삭제 잡과 수명 주기 규칙이 맡는다.
- **시도 제한 IP:** 신뢰 프록시(Vercel)가 붙인 `X-Forwarded-For`만 읽고, 프록시 비밀값이 맞는 요청에서만 믿는다(shared infrastructure project와 같다). 인스턴스가 최대 2개라 카운터는 메모리가 아닌 공유 저장소(DB)에 둔다(Back).
- **비용 남용 방지:** 업로드 크기 상한(예: 64KB, 5분 경기 약 18,000프레임 × 1바이트를 base64로 담아도 약 24KB), 게스트·IP별 업로드 횟수 제한, 검증 요청 시간 제한. 정확한 값은 Back과 정한다.

### 1-2. 승인 항목: 로컬 학습 사본

학습용으로 운영자 PC에 내려받은 리플레이 사본과 파생 데이터셋에는 버킷 수명 주기와 삭제 잡이 적용되지 않는다. 처리 방법은 Orca 승인 항목에서 정한다.

- PM 추천: 로컬 사본도 60일이 지나면 지우는 정리 스크립트를 두고, 삭제 요청이 오면 리플레이 ID로 로컬 사본(파생 데이터셋 포함)도 지운다.

## 2. 월 비용 표

![월 비용 요약](img/infra-cost-table.png)

가격 확인: 2026-12-23, USD, 세금 제외, 공식 가격 페이지 기준. 사용량 가정: 사용자 1~20명, 월 1,000경기, 경기당 API 요청 약 11회(업로드 1 + 화면 조회 10), 리플레이 1개 최대 25KB.

| 항목(game_cat 추가분) | 예상 월 비용 | 가정과 근거 | 가격 페이지 |
|---|---|---|---|
| Cloud SQL | $0 | 공유 인스턴스 안 DB 하나. 데이터가 수 MB라 최소 저장 공간 10GiB 안. 인스턴스 비용은 shared infrastructure project 쪽에 전액 넣었다 | [Cloud SQL](https://cloud.google.com/sql/pricing) |
| Cloud Run | $0~0.15 | 검증 2 vCPU·초 × 1,000 + 조회 0.2초 × 10,000 ≈ 4,000 vCPU·초, 0.5GiB로 2,000 GiB·초, 요청 1.1만. 무료 한도(18만 vCPU·초, 36만 GiB·초, 200만 요청, 결제 계정 합산) 안. 한도를 다 쓴 경우 서울 단가 $0.0000336/vCPU·초, $0.0000035/GiB·초, $0.40/100만 요청 | [Cloud Run](https://cloud.google.com/run/pricing) |
| GCS 저장 | $0.01 | 60일 누적 최대 약 0.05GiB × 서울 Standard $0.023/GiB·월(금액은 1년 보관 때 추정을 상한으로 그대로 둠). 무료 한도는 미국 3개 리전에만 있어 적용하지 않았다 | [Cloud Storage](https://cloud.google.com/storage/pricing) |
| GCS 작업 | $0.01 | 업로드 1,000회(Class A $0.005/1천), 서명 URL 재생·학습 내려받기·삭제 잡 조회 약 1.3만 회(Class B $0.0004/1천). 삭제는 무료 작업 | 같은 곳 |
| GCS 전송 | $0.04 | 학습용 월 1회 전체 내려받기 0.3GiB(1년 보관 때 추정, 60일이면 약 0.05GiB) × 아시아행 $0.12/GiB. 서명 URL 재생 1,000회 × 25KB는 $0.01 미만 | 같은 곳 |
| Secret Manager | $0~0.12 | 활성 버전 2개. 무료 6개는 결제 계정 합산(shared infrastructure project 3개와 합쳐 5개). 초과분 $0.06/버전·월 | [Secret Manager](https://cloud.google.com/secret-manager/pricing) |
| 삭제 잡 | $0~0.13 | Cloud Scheduler 작업 1개(무료 3개는 결제 계정 합산, 초과분 $0.10/작업·월) + Cloud Run Job 하루 1회 약 30 vCPU·초(무료 한도 안, 소진 시 $0.03) | [Cloud Scheduler](https://cloud.google.com/scheduler/pricing) |
| Artifact Registry | $0~0.06 | Python 이미지 2개 약 0.6GiB(추정). 무료 0.5GiB는 결제 계정 합산, 초과분 $0.10/GiB·월 | [Artifact Registry](https://cloud.google.com/artifact-registry/pricing) |
| 로그·네트워크 | $0(확인 필요) | 응답이 작은 JSON이라고 가정. 단가는 확인하지 않았다 | [Cloud Logging](https://cloud.google.com/stackdriver/pricing) |
| **GCP 추가분 소계** | **$0.06~0.52** | | |
| OpenAI | $0 | LLM 기능 없음. 키를 만들지 않는다 | - |
| Vercel | $0 | Hobby: 전송 100GB, 원본 전송 10GB, 함수 호출 100만 포함. 모델 파일 4개 약 1.2MB × 월 1,000방문 ≈ 1.2GB | [Vercel Hobby](https://vercel.com/docs/plans/hobby) |
| GitHub Actions | $0 | 공개 저장소의 표준 GitHub 호스팅 러너는 무료 | [GitHub Actions 과금](https://docs.github.com/en/billing/concepts/product-billing/github-actions) |
| Langfuse | 해당 없음 | LLM 기능 없음 | - |
| **game_cat 합계** | **$0.06~0.52** | | |

- 게임 1개 추가당 리플레이 저장 증가분: 월 약 $0.06(저장 $0.01 + 작업 $0.01 + 학습 내려받기 전송 $0.04). 버킷은 하나를 쓰고 `game_id` 접두어로 나눈다(삭제 잡·Scheduler는 게임이 늘어도 하나). 게임마다 위와 같은 리플레이 가정(월 1,000경기, 1개 최대 25KB, 금액은 1년 보관 때 추정을 상한으로 유지)을 썼다. 지금 등록 게임은 volleyball 하나라 위 합계는 그대로다.

### 2-1. 세 프로젝트 합계 (GCP $30 한도)

| 프로젝트 | 예상 월 GCP 비용 | 근거 |
|---|---|---|
| shared infrastructure project | 약 $12.7 | 그 계획의 비용 표. 공유 Cloud SQL 인스턴스·저장·백업 약 $12.4를 전액 포함 |
| game_cat | $0.06~0.52 | 위 표 |
| separate competition project | $0 | 노트북을 Kaggle에서만 돌려 GCP 리소스를 쓰지 않는다 |
| **세 프로젝트 합계** | **약 $12.8~13.2** | shared infrastructure project + game_cat + separate competition project |

| 구분 | 상한 | 예상(세 프로젝트 합계) | 여유 |
|---|---|---|---|
| GCP 전체 | $30 | 약 $13.2(최대) | 약 $16.8(상한의 44% 사용). 50% 알림($15) 아래 |
| OpenAI 전체 | $20 | game_cat $0 | game_cat 몫 없음 |
| 전체 | $50 | 약 $13.2(최대) | 약 $36.8 |

## 3. 예산 알림과 멈춤 (game_cat 추가분)

- 예산·알림 수신자·100% 절차는 0절대로 공용 예산 하나를 쓴다(GCP 전체 $30, 50%·80%·100%, 실제·예측 비용). game_cat 몫은 `app=game-cat` 라벨로 보고서에서 나눠 본다.
- 100%에서 game_cat은 shared infrastructure project와 같은 절차로 Cloud Run 공개 호출을 막는다. 그러면 리플레이 업로드도 멈춘다. 웹은 Vercel 정적 파일이라 AI 대전(브라우저 추론)은 계속 되고, 전적·리더보드만 멈춘다.
- GCS는 멈추지 않는다. 저장 비용이 월 수 센트라 지우지 않고, 61일 수명 주기 규칙만 둔다.

## 4. 별도 승인 항목 (합계에 넣지 않음)

| 항목 | 참고 금액 | 메모 |
|---|---|---|
| MLflow GCP 배포 | 확인 필요 | Cloud Run(최소 0) + 공유 Cloud SQL 안 DB + GCS 아티팩트. 아티팩트 1GiB면 저장 $0.023/월. 설계의 IAP 접근 제한을 외부 부하 분산기로 붙이면 전달 규칙 요금이 상시로 붙을 수 있다(단가 확인 필요). 승인 전 Cloud Run 직접 IAP 가능 여부부터 확인한다 |
| 클라우드 GPU 학습 | 확인 필요 | 시간당 과금. GPU 종류·리전 단가는 공식 페이지에서 확인하지 못했다. 쓸 때는 작업별 상한 시간과 금액을 Orca 승인 항목에서 먼저 정한다 |
| Cloud Run Jobs·Scheduler(평가·배포 잡) | 확인 필요 | 설계상 추후. 지금은 로컬 CLI |

## 5. 상한을 넘을 위험과 대응 (game_cat 추가분)

| 위험 | 대응 |
|---|---|
| 리플레이 업로드 남용(큰 본문, 반복 호출) | 업로드 크기 상한, 게스트·IP별 횟수 제한, 최대 인스턴스 2 |
| 검증 재시뮬레이션이 느려 CPU 시간이 늘어남 | 요청 시간 제한, 2단계에서 경기당 검증 시간을 재고 이 표를 다시 계산 |
| 버킷을 다른 리전·멀티 리전·공개로 만듦 | 서울 단일 리전, 공개 액세스 방지 강제를 생성 전 점검 항목으로 둔다 |
| 삭제 잡 정지·수명 주기 규칙 누락·버전 관리나 소프트 삭제가 켜짐으로 60일 넘게 보관 | 이중 장치(1절)를 두고, 버킷 생성 PR에서 수명 주기 61일·버전 관리 끔·소프트 삭제 0일을 함께 검수(개인정보 처리방침과 어긋남) |
| 모델 파일을 GCS·CDN에서 서빙하면서 전송 요금 발생 | MVP는 Vercel 정적 파일로 서빙. 바꾸려면 별도 제안 |
| 무료 한도(Secret Manager, Artifact Registry, Cloud Run, Cloud Scheduler)를 세 프로젝트가 나눠 씀 | 한도가 없을 때 금액도 표에 적었다(합 $0.52 이하) |
