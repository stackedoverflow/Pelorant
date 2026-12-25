# The built app behind Caddy, which also puts the two APIs on the same address.
FROM node:24.22.2-alpine AS build
WORKDIR /repo/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts
COPY contracts ../contracts
COPY web ./
RUN npm run build

FROM caddy:2.11.9-alpine
COPY web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /repo/web/dist /srv
