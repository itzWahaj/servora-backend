#!/usr/bin/env bash
# Foodie's Lounge — first-time VPS setup (unique ports, isolated DB/Redis)
set -euo pipefail

APP_DIR=/var/www/foodies_lounge_backend
DB_NAME=foodies_lounge_db
DB_USER=foodies_lounge
DB_PASS="${DB_PASS:?DB_PASS required}"
DJANGO_SECRET_KEY="${DJANGO_SECRET_KEY:?DJANGO_SECRET_KEY required}"
VPS_IP="${VPS_IP:?VPS_IP required — e.g. export VPS_IP=your.server.ip}"
# Unique ports — Flaship uses 8002 (nginx loopback) and 3000 (Next)
PUBLIC_PORT="${PUBLIC_PORT:-8003}"
DAPHNE_PORT=8004
# Redis DBs reserved for this app (Flaship uses 0–1)
REDIS_BROKER_DB=10
REDIS_RESULT_DB=11
REDIS_CART_DB=12
REDIS_CACHE_DB=14
# channels layer uses 13 (see REDIS_CHANNELS_URL below)

echo "==> App directory: $APP_DIR"
mkdir -p "$APP_DIR"/{logs,media,staticfiles}
cd "$APP_DIR"

if [[ ! -d .venv ]]; then
  echo "==> Creating venv"
  python3.12 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -U pip wheel
pip install -r requirements/production.txt

echo "==> Ensuring PostgreSQL role + database (shared :5432, isolated name)"
sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '${DB_USER}') THEN
    CREATE ROLE ${DB_USER} LOGIN PASSWORD '${DB_PASS}';
  ELSE
    ALTER ROLE ${DB_USER} WITH PASSWORD '${DB_PASS}';
  END IF;
END
\$\$;
SELECT 'CREATE DATABASE ${DB_NAME} OWNER ${DB_USER}'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${DB_NAME}')\gexec
GRANT ALL PRIVILEGES ON DATABASE ${DB_NAME} TO ${DB_USER};
\c ${DB_NAME}
CREATE EXTENSION IF NOT EXISTS pg_trgm;
GRANT ALL ON SCHEMA public TO ${DB_USER};
SQL

echo "==> Writing .env"
cat > "$APP_DIR/.env" <<EOF
DJANGO_SECRET_KEY=${DJANGO_SECRET_KEY}
DJANGO_SETTINGS_MODULE=config.settings.production
ALLOWED_HOSTS=${VPS_IP},localhost,127.0.0.1
SECURE_SSL_REDIRECT=false
CSRF_TRUSTED_ORIGINS=http://${VPS_IP}:${PUBLIC_PORT}

DB_NAME=${DB_NAME}
DB_USER=${DB_USER}
DB_PASSWORD=${DB_PASS}
DB_HOST=127.0.0.1
DB_PORT=5432

REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_CHANNELS_URL=redis://127.0.0.1:6379/13
REDIS_CART_URL=redis://127.0.0.1:6379/${REDIS_CART_DB}
REDIS_CACHE_URL=redis://127.0.0.1:6379/${REDIS_CACHE_DB}
CELERY_BROKER_URL=redis://127.0.0.1:6379/${REDIS_BROKER_DB}
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/${REDIS_RESULT_DB}

CORS_ALLOWED_ORIGINS=http://${VPS_IP}:${PUBLIC_PORT},http://localhost:3000,http://localhost:3001,http://127.0.0.1:3001

DEFAULT_FROM_EMAIL=${DEFAULT_FROM_EMAIL:-Servora <noreply@example.com>}
PUBLIC_BASE_URL=${PUBLIC_BASE_URL:-http://${VPS_IP}:${PUBLIC_PORT}}
EOF
chmod 640 "$APP_DIR/.env"

echo "==> Migrate + collectstatic + seed"
export DJANGO_SETTINGS_MODULE=config.settings.production
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py seed_menu || true

echo "==> Permissions for www-data"
chown -R www-data:www-data "$APP_DIR"
chmod -R u+rwX,g+rX "$APP_DIR"
# Keep venv executable
chmod -R a+rX "$APP_DIR/.venv"

echo "==> Install systemd units"
cp "$APP_DIR/deploy/foodies-lounge-api.service" /etc/systemd/system/
cp "$APP_DIR/deploy/foodies-lounge-celery.service" /etc/systemd/system/
cp "$APP_DIR/deploy/foodies-lounge-celery-beat.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable foodies-lounge-api foodies-lounge-celery foodies-lounge-celery-beat
systemctl restart foodies-lounge-api foodies-lounge-celery foodies-lounge-celery-beat

echo "==> Nginx site on :${PUBLIC_PORT}"
cp "$APP_DIR/deploy/nginx-foodies-lounge.conf" /etc/nginx/sites-available/foodies-lounge
ln -sfn /etc/nginx/sites-available/foodies-lounge /etc/nginx/sites-enabled/foodies-lounge
nginx -t
systemctl reload nginx

# Open firewall port if ufw is active
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow ${PUBLIC_PORT}/tcp comment 'Foodies Lounge API' || true
fi

echo ""
echo "============================================"
echo " Foodie's Lounge API is up"
echo " Public:  http://${VPS_IP}:${PUBLIC_PORT}/"
echo " Daphne:  127.0.0.1:${DAPHNE_PORT} (internal)"
echo " Postgres DB: ${DB_NAME} (port 5432 shared)"
echo " Redis DBs: ${REDIS_BROKER_DB}/${REDIS_RESULT_DB}/${REDIS_CART_DB}"
echo "============================================"
systemctl --no-pager --full status foodies-lounge-api | head -20
curl -sS -o /dev/null -w "API HTTP %{http_code}\n" "http://127.0.0.1:${PUBLIC_PORT}/api/restaurant/" || true
