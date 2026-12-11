# game_cat
웹기반 고전 게임 대결 플랫폼

## 구조
- `packages/game-core-ts` — Volley Cat 규칙 (TypeScript, 웹용)
- `game_core_py` — 같은 규칙의 Python 구현 (학습, 리플레이 검증용)
- `shared/golden-replays` — 두 구현이 같은지 확인하는 골든 리플레이
- `apps/web` — Next.js 웹 앱 (`/play`에서 AI 봇과 대전)
- `docs/design.md` — 설계 문서

## 실행
```bash
npm install
npm run dev            # http://localhost:3000/play
npm test               # TS 코어 테스트
npm run golden         # 규칙을 바꿨을 때 골든 리플레이 재생성
cd game_core_py && uv run --group dev pytest   # Python 코어 + 골든 일치 테스트
```
