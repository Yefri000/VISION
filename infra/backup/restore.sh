#!/usr/bin/env bash
# Restaura un respaldo y aplica de inmediato la depuración de 3 meses antes de abrir el sistema.
# Uso: restore.sh /var/backups/vision/vision-db-AAAAMMDD-HHMM.dump /var/backups/vision/vision-files-AAAAMMDD-HHMM.tar.gz
set -euo pipefail
DB_DUMP=$1
FILES=$2
COMPOSE="docker compose -f $(dirname "$0")/../compose/docker-compose.yml"
$COMPOSE stop web api worker maintenance
$COMPOSE exec -T db pg_restore -U vision -d vision --clean --if-exists < "$DB_DUMP"
$COMPOSE run --rm -T --entrypoint sh api -c "rm -rf /srv/vision/data/* && tar -C /srv/vision/data -xzf -" < "$FILES"
$COMPOSE run --rm api vision retention-now
$COMPOSE run --rm api vision verify-audit
$COMPOSE up -d
