#!/bin/sh
# Dumps the database and archives the evidence vault on a schedule, encrypted with BACKUP_ENCRYPTION_KEY.
# Runs in the "backup" service. Unencrypted data never touches the disk.
set -eu
set -o pipefail
umask 077
: "${BACKUP_ENCRYPTION_KEY:?Set BACKUP_ENCRYPTION_KEY}"
interval=$(( ${BACKUP_INTERVAL_HOURS:-24} * 3600 ))
keep_days=${BACKUP_KEEP_DAYS:-14}

encrypt() { openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_ENCRYPTION_KEY; }
decrypt() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_ENCRYPTION_KEY -in "$1"; }

run_backup() {
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    work="/backups/.partial-$stamp"
    mkdir "$work" || return 1
    # The dump comes first: files uploaded meanwhile are extra in the archive, never missing.
    # Each file is read back and checked before the backup counts.
    if pg_dump --format=custom | encrypt > "$work/database.dump.enc" \
        && decrypt "$work/database.dump.enc" | pg_restore --file=/dev/null \
        && tar -cz -C /vault . | encrypt > "$work/vault.tar.gz.enc" \
        && decrypt "$work/vault.tar.gz.enc" | tar -tz > /dev/null \
        && mv "$work" "/backups/opsdesk-$stamp"
    then
        touch /backups/.last-success
        echo "Backup opsdesk-$stamp finished"
        # Expired backups are only removed after a newer one succeeded
        find /backups -maxdepth 1 -type d -name 'opsdesk-*' -mtime "+$keep_days" -exec rm -rf {} +
        return 0
    fi
    rm -rf "$work"
    echo "Backup $stamp FAILED" >&2
    return 1
}

if [ "${1:-loop}" = "once" ]; then
    run_backup
    exit
fi

while true; do
    if run_backup; then sleep "$interval"; else sleep 300; fi
done
