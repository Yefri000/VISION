# Compila el frontend y lo sirve con Caddy, que además es el proxy HTTPS hacia la API.
FROM node:24-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npx vite build

FROM caddy:2-alpine
COPY --from=build /web/dist /srv/web
COPY Caddyfile /etc/caddy/Caddyfile
