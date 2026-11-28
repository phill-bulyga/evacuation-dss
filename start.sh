#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
umask 077

if ! docker info >/dev/null 2>&1; then
  echo "Сначала запустите Docker Desktop, затем повторите команду ./start.sh"
  exit 1
fi

if [ ! -f .env ]; then
  password="$(openssl rand -hex 18)"
  cat > .env <<ENV
POSTGRES_USER=decision
POSTGRES_PASSWORD=${password}
POSTGRES_DB=decision
DATABASE_URL=postgresql+psycopg://decision:${password}@postgres:5432/decision
ENV
  echo "Создана локальная конфигурация .env"
fi

if ! grep -Eq '^[[:space:]]*(MONITORING_AUTH_USERS|MONITORING_AUTH_REQUIRED)[[:space:]]*=' .env; then
  chmod go-rwx .env
  monitoring_token="$(openssl rand -hex 32)"
  printf '%s\n' "" "MONITORING_AUTH_USERS='{\"admin\":{\"role\":\"admin\",\"token\":\"$monitoring_token\"}}'" >> .env
  unset monitoring_token
  echo "Создан локальный ключ администратора мониторинга в .env"
fi

docker compose up -d --build

for attempt in $(seq 1 60); do
  if curl -fsS http://localhost:3000/health >/dev/null 2>&1; then
    echo "Готово. Откройте http://localhost:3000"
    if command -v open >/dev/null 2>&1; then
      open http://localhost:3000
    fi
    exit 0
  fi
  sleep 2
done

echo "Сервисы запущены, но ещё не ответили за 2 минуты. Проверьте: docker compose ps"
exit 1
