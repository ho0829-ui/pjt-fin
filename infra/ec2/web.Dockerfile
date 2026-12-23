# syntax=docker/dockerfile:1
# Vue 앱을 빌드해 Caddy 이미지에 담는다. 빌드 컨텍스트는 저장소 루트다.

FROM node:24-alpine AS build

ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
    CI=1

WORKDIR /src/frontend

RUN corepack enable

COPY frontend/package.json frontend/pnpm-lock.yaml ./

RUN pnpm install --frozen-lockfile

COPY frontend ./

RUN pnpm build

FROM caddy:2.11.9-alpine

COPY infra/ec2/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/frontend/dist /srv

EXPOSE 80 443
