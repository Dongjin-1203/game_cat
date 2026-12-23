# 빌드 위치는 apps/web/ 폴더다. compose.yaml의 web이 로컬 개발 서버로 쓴다.
# 운영은 Vercel 무료 플랜(design.md 기본값)이 빌드하므로 운영 단계는 두지 않는다. 배포는 8단계에서 정한다.
FROM node:26.13.1-bookworm-slim

ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /srv/web

COPY package.json package-lock.json ./
RUN npm ci

COPY . ./
EXPOSE 3000
CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0", "--port", "3000"]
