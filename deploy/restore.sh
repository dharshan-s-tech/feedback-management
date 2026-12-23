#!/bin/sh
# Replaces the database contents with a backup and puts its evidence files back. See README.md.
# Usage: restore.sh opsdesk-<timestamp>
set -eu
set -o pipefail
: "${BACKUP_ENCRYPTION_KEY:?Set BACKUP_ENCRYPTION_KEY}"
dir="/backups/${1:?Usage: restore.sh opsdesk-<timestamp>}"
[ -f "$dir/database.dump.enc" ] && [ -f "$dir/vault.tar.gz.enc" ] || { echo "No complete backup in $dir" >&2; exit 1; }

decrypt() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_ENCRYPTION_KEY -in "$1"; }

# Prove both files are readable before anything is changed
decrypt "$dir/database.dump.enc" | pg_restore --file=/dev/null
decrypt "$dir/vault.tar.gz.enc" | tar -tz > /dev/null

decrypt "$dir/database.dump.enc" \
    | pg_restore --clean --if-exists --no-owner --single-transaction --exit-on-error --dbname="$PGDATABASE"
# Files already present stay; stored names are random, so nothing collides
decrypt "$dir/vault.tar.gz.enc" | tar -xz -C /vault
echo "Restored $1"
