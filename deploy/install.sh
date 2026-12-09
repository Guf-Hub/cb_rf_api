#!/usr/bin/env bash
# Установка cb_rf_api на чистый сервер Ubuntu 22.04, 24.04 или 26.04.
#
#   sudo ./deploy/install.sh                          # только API на 127.0.0.1:8000
#   sudo ./deploy/install.sh api.example.com me@example.com   # + nginx, HTTPS, файрвол
#
# Скрипт можно запускать повторно: он обновит контейнер и конфиг nginx.
set -euo pipefail

DOMAIN="${1:-}"
EMAIL="${2:-}"
cd "$(dirname "$0")/.."

if [[ $EUID -ne 0 ]]; then
    echo "Запустите через sudo: sudo $0 $*" >&2
    exit 1
fi
if [[ -n "$DOMAIN" && ! $DOMAIN =~ ^[A-Za-z0-9.-]+$ ]]; then
    echo "Неверный домен: $DOMAIN" >&2
    exit 1
fi
if [[ -n "$DOMAIN" && -z "$EMAIL" ]]; then
    echo "Для HTTPS нужен email для Let's Encrypt: sudo $0 $DOMAIN you@example.com" >&2
    exit 1
fi

echo "==> Пакеты"
apt-get update -q
apt-get install -y -q docker.io docker-compose-v2 openssl curl
if [[ -n "$DOMAIN" ]]; then
    apt-get install -y -q nginx certbot ufw
fi

echo "==> Настройки (.env)"
# Ключ создаётся только вместе с .env: пустой API_KEYS в своём .env означает открытый API.
if [[ ! -f .env ]]; then
    cp .env.example .env
    chmod 600 .env
    sed -i "s/^API_KEYS=$/API_KEYS=$(openssl rand -hex 24)/" .env
    grep -q '^API_KEYS=.' .env || {
        echo "Не удалось записать ключ в .env, API остался бы открытым" >&2
        exit 1
    }
    echo "Создан ключ доступа, он в .env (API_KEYS)."
fi

echo "==> Запуск API"
docker compose up -d --build
for _ in {1..30}; do
    curl -fsS http://127.0.0.1:8000/cb_rf/api/v1/info >/dev/null 2>&1 && break
    sleep 1
done
curl -fsS http://127.0.0.1:8000/cb_rf/api/v1/info >/dev/null || {
    echo "API не поднялся, смотрите: docker compose logs api" >&2
    exit 1
}

if [[ -n "$DOMAIN" ]]; then
    echo "==> Сертификат для $DOMAIN"
    mkdir -p /var/www/certbot
    if [[ ! -f "/etc/letsencrypt/live/$DOMAIN/fullchain.pem" ]]; then
        # Временный HTTP-сервер, чтобы Let's Encrypt проверил домен.
        cat >/etc/nginx/sites-available/cb_rf_api <<EOF
server {
    listen 80;
    server_name $DOMAIN;
    location /.well-known/acme-challenge/ { root /var/www/certbot; }
}
EOF
        ln -sf /etc/nginx/sites-available/cb_rf_api /etc/nginx/sites-enabled/cb_rf_api
        nginx -t && systemctl reload nginx
        certbot certonly --webroot -w /var/www/certbot -d "$DOMAIN" \
            --email "$EMAIL" --agree-tos --non-interactive
    fi

    echo "==> nginx"
    sed "s/__DOMAIN__/$DOMAIN/g" deploy/nginx.conf >/etc/nginx/sites-available/cb_rf_api
    ln -sf /etc/nginx/sites-available/cb_rf_api /etc/nginx/sites-enabled/cb_rf_api
    nginx -t && systemctl reload nginx
    # После продления сертификата nginx должен его перечитать.
    mkdir -p /etc/letsencrypt/renewal-hooks/deploy
    printf '#!/bin/sh\nsystemctl reload nginx\n' >/etc/letsencrypt/renewal-hooks/deploy/reload-nginx
    chmod +x /etc/letsencrypt/renewal-hooks/deploy/reload-nginx

    echo "==> Файрвол: открыты SSH, 80 и 443"
    # Порт SSH берём из sshd: если он не 22, правило OpenSSH отрезало бы доступ к серверу.
    for port in $(sshd -T 2>/dev/null | awk '$1 == "port" {print $2}'); do
        ufw allow "$port"/tcp
    done
    ufw allow OpenSSH
    ufw allow 'Nginx Full'
    ufw --force enable
fi

BASE="http://127.0.0.1:8000"
[[ -n "$DOMAIN" ]] && BASE="https://$DOMAIN"
# Сам ключ не печатаем, чтобы он не остался в истории терминала и логах.
cat <<EOF

Готово.
  Документация: $BASE/cb_rf/docs
  Проверка:     KEY=\$(grep '^API_KEYS=' .env | cut -d= -f2 | cut -d, -f1)
                curl -H "X-API-Key: \$KEY" "$BASE/cb_rf/api/v1/currency/rates/daily?code=USD"
Ключ хранится в .env. Новый ключ: допишите его в API_KEYS через запятую и выполните docker compose up -d.
EOF
