# Builds both React frontends and serves them (plus reverse-proxying /api to
# the backend container) from a single hardened nginx image. Two build args
# wire up the cross-app redirect the frontends already support (see
# RUN_GUIDE.md / SETUP.md) -- point them at the real public URLs:
#
#   docker build --build-arg ADMIN_URL=https://admin.example.com \
#                 --build-arg PORTAL_URL=https://portal.example.com \
#                 -t audit-nginx -f nginx/Dockerfile .

# ── stage 1: build the audit workspace (frontend/) ─────────────────────────
FROM node:22-slim AS workspace-build
ARG ADMIN_URL=http://localhost:8000
ARG PORTAL_URL=http://localhost:5174
ENV VITE_PORTAL_URL=${PORTAL_URL}
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── stage 2: build the grantee portal (frontend-portal/) ───────────────────
FROM node:22-slim AS portal-build
ARG ADMIN_URL=http://localhost:8000
ARG PORTAL_URL=http://localhost:5174
ENV VITE_ADMIN_URL=${ADMIN_URL}
WORKDIR /src
COPY frontend-portal/package*.json ./
RUN npm ci
COPY frontend-portal/ ./
RUN npm run build

# ── stage 3: nginx, serving both dist/ trees + templated reverse proxy ─────
FROM nginx:1.27-alpine

# Only the HTTP template is baked in; docker-compose.prod.yml volume-mounts
# nginx/templates/tls.conf.template over this exact path to switch to
# TLS-terminating nginx without a rebuild -- see DEPLOYMENT.md.
RUN rm -f /etc/nginx/conf.d/default.conf
COPY nginx/templates/default.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/proxy_params.inc /etc/nginx/proxy_params.inc
COPY --from=workspace-build /src/dist /usr/share/nginx/html/admin
COPY --from=portal-build /src/dist /usr/share/nginx/html/portal

# nginx:alpine already runs its worker processes as the unprivileged `nginx`
# user; make sure the content we just copied in is readable by it.
RUN chown -R nginx:nginx /usr/share/nginx/html

EXPOSE 80 443

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://localhost/healthz || exit 1
