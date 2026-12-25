FROM node:22-alpine AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30-alpine
# Security updates that are newer than the base image. The image pins Nginx to its own build; the package
# of Alpine gets fixes sooner. The optional modules (geoip, njs, ...) are not used.
USER root
RUN sed -i 's/^nginx=.*/nginx/; /^nginx-module/d' /etc/apk/world \
    && apk upgrade --no-cache \
    && apk add --no-cache --upgrade nginx
USER 101
# Rendered by the image entrypoint at startup; only variables starting with OPSDESK_ or NGINX_LOCAL are replaced
ENV OPSDESK_LISTEN_PORT=8080 \
    OPSDESK_BACKEND=backend:8000 \
    OPSDESK_MAX_BODY=55m \
    OPSDESK_HSTS= \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 \
    NGINX_ENVSUBST_FILTER="^(OPSDESK_|NGINX_LOCAL)"
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY nginx-security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=builder /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=4s --retries=4 CMD wget -q -O /dev/null "http://127.0.0.1:${OPSDESK_LISTEN_PORT}/healthz" || exit 1
