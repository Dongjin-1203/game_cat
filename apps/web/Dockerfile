# 빌드 위치는 apps/web/ 폴더다. compose.yaml의 web이 로컬 개발 서버로 쓴다.
# TypeScript 게임 코어(저장소 루트 packages/game-core-ts)는 추가 빌드 위치 `core`로 받는다.
# 웹이 `../../packages/game-core-ts`로 읽으므로 이미지 안에서도 저장소와 같은 폴더 모양을 지킨다.
# 운영은 Vercel 무료 플랜(design.md 기본값)이 빌드하므로 운영 단계는 두지 않는다. 배포는 8단계에서 정한다.
FROM node:26.13.1-bookworm-slim

ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /srv/game_cat/apps/web

COPY package.json package-lock.json ./
RUN npm ci

COPY --from=core src /srv/game_cat/packages/game-core-ts/src
COPY . ./
EXPOSE 3000
CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0", "--port", "3000"]
