#!/bin/sh
# Back up the database and stored images of the compose stack.  Usage: scripts/backup.sh [folder]
# The .env file (with ANPR_SECRET_KEY / ANPR_ENCRYPTION_KEY) is NOT included: keep it separately,
# without it camera stream URLs cannot be decrypted after a restore.
set -eu
dir="${1:-backups}/$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$dir"
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$dir/database.dump"
docker compose exec -T api tar -C /app/var/storage -cf - . > "$dir/storage.tar"
echo "Backup written to $dir"
