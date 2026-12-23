# game_cat
웹기반 고전 게임 대결 플랫폼

에이전트와 기여자 작업 기준(브랜치·커밋·PR·머지 규칙, 검증 절차)은 [AGENTS.md](AGENTS.md)를 본다.

## 현재 상태
지금 레포에는 문서만 있다. 코드는 2026-12-18 초기화로 내렸다. 예전 코드를 되살릴지는 1단계 계획에서 정한다.

0~8단계 개발 흐름으로 진행하고, 단계마다 GitHub 마일스톤과 이슈로 작업을 나눈다.

## 문서
- [docs/design.md](docs/design.md) — 설계 문서
- [docs/screens/README.md](docs/screens/README.md) — 0단계 화면 명세
- [docs/devlog/](docs/devlog/) — 개발 일지 (초기화 전 기록)
- [docs/ppo-integration-plan.md](docs/ppo-integration-plan.md) — PPO 도입 계획 (초기화 전 기록)

## 코드·실행·학습
게임 코어(`packages/game-core-ts`, `game_core_py`), 골든 리플레이(`shared/golden-replays`), 웹 앱(`apps/web`), 학습 파이프라인(`ml`)과 그 실행·테스트·학습 명령은 지금 없다. 1단계 이후 복원 예정이다.
