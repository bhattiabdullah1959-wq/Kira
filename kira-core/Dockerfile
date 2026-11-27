# KIRA CORE — static build served by nginx, config injected at start.
FROM node:22-alpine AS build

WORKDIR /app
COPY package.json package-lock.json* ./
# `npm ci` when a lockfile is present, `npm install` for a fresh clone that has
# not been installed yet. The lockfile itself is never rewritten here.
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY . .
# Record which sources this image was built from. The runtime stage keeps only
# dist/, so the stamp is taken here and copied forward; kira-acceptance takes the
# same hash over the sources the appliance ships and compares the two.
RUN sh ./stamp.sh > /build-stamp
RUN npm run build

FROM nginx:1.27-alpine

# nginx serves the panel on 80 in-container; compose maps DASHBOARD_PORT.
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY --from=build /build-stamp /usr/local/share/kira/sources.sha
COPY docker-entrypoint.d/40-kira-config.sh /docker-entrypoint.d/40-kira-config.sh
RUN chmod +x /docker-entrypoint.d/40-kira-config.sh

EXPOSE 80
