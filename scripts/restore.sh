#!/bin/sh
# Restore a backup made by backup.sh. REPLACES the current database content.  Usage: scripts/restore.sh <folder>
set -eu
dir="$1"
test -f "$dir/database.dump" && test -f "$dir/storage.tar"
printf 'This overwrites the current database with %s. Type "restore" to continue: ' "$dir"
read -r answer
test "$answer" = restore
docker compose stop api worker camera
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$dir/database.dump"
docker compose run --rm -T --no-deps api tar -C /app/var/storage -xf - < "$dir/storage.tar"
docker compose up -d
echo "Restore finished"
