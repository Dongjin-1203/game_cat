# AI 상대 등록 절차

공개 manifest(`apps/web/public/models/manifest.json`)에 적힌 AI 상대를 DB의 `ai_models`에 넣는 방법이다. 등록하지 않으면 상대 목록 API가 빈 목록을 준다. 테이블 규칙은 [back-model.md](back-model.md)의 `ai_models`, manifest 필드는 [ai-plan.md](ai-plan.md) 5장이 기준이다.

## 언제, 누가

| 상황 | 할 일 | 하는 사람 |
|---|---|---|
| 새 DB를 만들었다 | 마이그레이션 → 등록 | 로컬은 개발자 본인 |
| manifest나 가중치(`.bin`)가 바뀌었다 | 새 이미지로 띄운 뒤 등록 | 로컬은 바뀐 코드를 받은 개발자 |
| AI 입력 대조(#41) 이전에 등록한 DB다(결과 저장이 500으로 실패한다) | 새 이미지로 띄운 뒤 등록 | 로컬은 바뀐 코드를 받은 개발자 |
| 마이그레이션이 추가됐다 | 마이그레이션 → 등록 | 로컬은 바뀐 코드를 받은 개발자 |

서버는 시작할 때 자동으로 등록하지 않는다. 운영에서 누가 어떤 순서로 실행할지는 8단계에서 DevOps가 정한다.

## 입력

- `manifest.json`과, 같은 폴더의 가중치 파일. api 이미지에는 둘 다 `/srv/models/`에 들어 있다.
- 환경 변수 `DATABASE_URL`(쓸 DB). 로컬에서는 `compose.yaml`이 넣는다.

manifest는 손으로 고치지 않는다. AI 학습 도구(`ml/`)가 만든 결과만 쓴다.

## 실행

로컬 개발 환경을 띄운 상태에서 저장소 루트에서 실행한다. 순서를 지킨다.

```bash
docker compose exec api alembic upgrade head
docker compose exec api python -m game_cat_api.opponents_import /srv/models/manifest.json
```

manifest만 다른 폴더에 두거나 표준 입력으로 넘기지 않는다. 가중치를 찾지 못해 상대를 모두 건너뛴다. Windows의 Git Bash에서는 `/srv/...`가 Windows 경로로 바뀌므로 명령 앞에 `MSYS_NO_PATHCONV=1`을 붙인다.

manifest나 가중치가 바뀌었으면 먼저 `docker compose up --build`로 이미지를 다시 만든다. 이미지 안의 파일은 저장소 폴더와 연결돼 있지 않다.

운영용 이미지(Dockerfile의 `server` 단계)에도 마이그레이션과 등록 명령, 입력 파일이 모두 들어 있어 이미지 하나로 같은 명령을 실행할 수 있다.

## 결과 확인

빈 DB에 처음 실행하면 이렇게 나온다.

```text
added=4 replaced=0 unchanged=0 skipped=0
```

| 값 | 뜻 |
|---|---|
| `added` | 새로 등록한 상대 |
| `replaced` | 내용이 바뀌어 이전 배포를 내리고 새로 넣은 상대 |
| `unchanged` | 이미 같은 내용이라 그대로 둔 상대 |
| `skipped` | 등록하지 않은 상대. 아래에 `skipped <상대>: <이유>`가 한 줄씩 나온다 |

마이그레이션을 하지 않은 DB에서는 테이블이 없다는 DB 오류로 멈춘다.

**`skipped`가 0인지 꼭 본다.** 건너뛴 상대가 있어도 명령은 성공(종료 코드 0)으로 끝나고 나머지는 등록된다. 이미 등록된 상대를 건너뛰면 이전 배포가 그대로 남는다.

| 이유 | 확인할 것 |
|---|---|
| `missing ...` | manifest에 필수 필드가 있는지 |
| `unknown game` | `game_id`가 맞는지 |
| `unknown difficulty`, `unknown algorithm` | API 명세에 있는 값인지 |
| `incompatible with the current core` | 마이그레이션을 끝까지 했는지, 규칙 버전·관측 크기·행동 수가 지금 게임 코어와 같은지 |
| `weights file cannot be read` | 가중치 파일이 manifest와 같은 폴더에 있는지 |
| `cannot be verified on the server: ...` | 온도가 0인지, `layers`와 가중치 크기가 맞는지 |

## 다시 실행해도 되는가

된다. 내용이 같으면 아무것도 바꾸지 않는다(`unchanged`).

- 모든 변경은 한 트랜잭션이다. 중간에 오류가 나면 전부 취소되고 이전 등록이 남는다.
- 이름, 소개, `character_key`, 난이도, 학습 방식, Elo, 실행값, 가중치 중 하나라도 다르면 새 배포가 된다. 이전 배포는 지우지 않고 내린 시각(`retired_at`)만 적으므로 지난 경기 기록은 그대로다.
- **새 배포가 되면 리더보드에서 그 AI의 상대 전적이 0부터 다시 시작한다.** 전적을 배포별로 세기 때문이다.
- 같은 이름의 가중치 파일을 바꾸면 두 경기의 결과 저장이 500으로 실패한다. 서버가 등록된 해시와 이미지 안의 가중치를 대조하기 때문이다.
  - 바꾸기 전에 시작한 경기
  - 가중치가 바뀐 이미지로 띄운 뒤, 등록을 마치기 전에 시작한 경기
- 그래서 **가중치를 바꿀 때는 새 파일 이름을 쓰고, 옛 파일을 하루 이상 남긴다**(결과 제출 기한이 경기 시작 후 24시간이다). 새 이미지로 띄우면 다른 일보다 등록을 먼저 끝낸다. 학습 도구가 이 규칙을 지킨다: 파일 이름은 `<상대 ID>-<SHA-256 앞 8자리>.bin`이고, 배포할 때 있던 `.bin`을 옮기거나 지우지 않는다. 하루는 새 등록을 마친 때부터 센다.
- manifest에서 빠진 상대는 자동으로 내려가지 않는다.
- 두 곳에서 동시에 실행하지 않는다. 겹치면 한쪽이 유일 제약 오류로 실패할 수 있다. 그때는 한 번 더 실행한다.

## `character_key`가 들어온 뒤 한 번 다시 등록하기

manifest에 `character_key`를 넣는 변경(#63, PR #70)을 받기 전에 상대를 등록한 DB에는 `volley-easy` 같은 `opponent_id`가 대신 들어 있다. 변경을 받은 뒤 한 번 다시 등록한다.

1. 이미지를 다시 만들어 띄운다: `docker compose up --build`
2. 다른 터미널에서 위 "실행"의 두 명령을 차례로 실행한다.
3. 결과가 `added=0 replaced=4 unchanged=0 skipped=0`인지 본다. 네 상대가 모두 새 배포로 바뀌었다는 뜻이다. `unchanged=4`이면 이미지가 예전 manifest를 담고 있거나 이미 다시 등록한 것이니 4번으로 확인한다.
4. API가 새 값을 내보내는지 본다(`API_PORT`를 바꿨으면 그 포트로).

```bash
curl -s http://localhost:8000/api/v1/games/volleyball/opponents
```

| `opponent_id` | `character_key` |
|---|---|
| `volley-easy` | `kitten` |
| `volley-normal` | `trainee` |
| `volley-hard` | `veteran` |
| `volley-champion` | `champion` |

`character_key`에 `volley-`로 시작하는 값이 남아 있으면 1번부터 다시 한다. 새 배포가 되므로 리더보드의 AI 상대 전적은 0부터 다시 시작한다.

## 되돌리기

이전 manifest와 가중치가 든 이미지로 같은 명령을 다시 실행한다. 이전 내용이 새 배포로 등록되고, 리더보드의 AI 전적은 이때도 0부터 시작한다.
