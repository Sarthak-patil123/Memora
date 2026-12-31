ARG NODE_SHA
ARG NGINX_SHA
FROM node@sha256:${NODE_SHA} AS build
WORKDIR /srv
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src src
RUN npm run build
FROM nginx@sha256:${NGINX_SHA}
COPY --from=build /srv/dist /srv/web
COPY infra/release/nginx.conf /etc/nginx/nginx.conf
USER 10001:10001
ENTRYPOINT ["nginx","-g","daemon off;"]
