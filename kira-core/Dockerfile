# KIRA CORE — static build served by nginx, config injected at start.
#
# Base images are pinned by tag and index digest (resolved 2026-12-15) so two
# builds of this commit get the same Node and nginx layers on amd64 and arm64.
FROM node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS build

WORKDIR /app
COPY package.json package-lock.json* ./
# `npm ci` when a lockfile is present, `npm install` for a fresh clone that has
# not been installed yet. The lockfile itself is never rewritten here.
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY . .
# Which sources this image came from is the kira.sources label, which `kira update`
# sets from the tree it builds (compose build.labels); that hash covers this file
# too. Nothing is computed or carried in here, so a build made outside
# `kira update` is honestly reported as unstamped.
RUN npm run build

FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10

# nginx serves the panel on 80 in-container; compose maps DASHBOARD_PORT.
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY docker-entrypoint.d/40-kira-config.sh /docker-entrypoint.d/40-kira-config.sh
RUN chmod +x /docker-entrypoint.d/40-kira-config.sh

EXPOSE 80
