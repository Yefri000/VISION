#!/usr/bin/env bash
# Respaldo diario: base de datos + archivos privados. Conserva 7 días (decisión D-18).
# Programar con cron:  15 2 * * *  /opt/vision/infra/backup/backup.sh
set -euo pipefail
DEST=${VISION_BACKUP_DIR:-/var/backups/vision}
KEEP_DAYS=${VISION_BACKUP_DAYS:-7}
STAMP=$(date +%Y%m%d-%H%M)
COMPOSE="docker compose -f $(dirname "$0")/../compose/docker-compose.yml"
mkdir -p "$DEST"
umask 077
$COMPOSE exec -T db pg_dump -U vision -Fc vision > "$DEST/vision-db-$STAMP.dump"
$COMPOSE run --rm -T --entrypoint tar api -C /srv/vision/data --exclude=live --exclude='*.tmp' -czf - . > "$DEST/vision-files-$STAMP.tar.gz"
find "$DEST" -name 'vision-*' -mtime +"$KEEP_DAYS" -delete
echo "Respaldo completo: $DEST/*-$STAMP.*"
