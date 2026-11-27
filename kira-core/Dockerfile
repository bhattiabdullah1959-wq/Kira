# KIRA CORE — static build served by nginx, config injected at start.
FROM node:22-alpine AS build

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

FROM nginx:1.27-alpine

# nginx serves the panel on 80 in-container; compose maps DASHBOARD_PORT.
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY docker-entrypoint.d/40-kira-config.sh /docker-entrypoint.d/40-kira-config.sh
RUN chmod +x /docker-entrypoint.d/40-kira-config.sh

EXPOSE 80
