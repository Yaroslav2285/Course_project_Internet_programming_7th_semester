# Multi-stage Dockerfile для Frontend: сборка Vite в Node LTS -> раздача статики через Nginx

FROM node:22-alpine AS builder

WORKDIR /app

# Сначала копируем package-файлы и ставим зависимости строго по lock-файлу
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# Финальный минимальный образ Nginx (работает от непривилегированного пользователя nginx)
FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

# Настраиваем пути pid/кеша для запуска Nginx без root на порту 8080
RUN sed -i -E 's|(/var)?/run/nginx.pid|/tmp/nginx.pid|g' /etc/nginx/nginx.conf \
    && sed -i '/^user /d' /etc/nginx/nginx.conf \
    && chown -R nginx:nginx /var/cache/nginx /var/log/nginx /usr/share/nginx/html /etc/nginx/conf.d

USER nginx

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1

# Обходим root-скрипты стандартного docker-entrypoint.d и запускаем nginx напрямую
ENTRYPOINT []
CMD ["nginx", "-g", "daemon off;"]
