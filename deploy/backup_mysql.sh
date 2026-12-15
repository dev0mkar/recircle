#!/usr/bin/env bash
# Daily MySQL + media backup for ReCircle. Run from cron as root, e.g.:
#   15 2 * * * /srv/recircle/deploy/backup_mysql.sh
#
# Credentials are read from /etc/recircle/mysql-backup.cnf (chmod 600):
#   [client]
#   user=recircle_backup
#   password=...
#   host=127.0.0.1
#   port=3306
set -euo pipefail

BACKUP_DIR=/var/backups/recircle
KEEP_DAYS=14
STAMP=$(date +%Y-%m-%d_%H%M)

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

# --single-transaction: consistent InnoDB snapshot without locking tables.
mysqldump --defaults-extra-file=/etc/recircle/mysql-backup.cnf \
    --single-transaction --routines --triggers recircle_db \
    | gzip > "$BACKUP_DIR/recircle_db_$STAMP.sql.gz"

tar -czf "$BACKUP_DIR/recircle_media_$STAMP.tar.gz" -C /var/lib/recircle media

find "$BACKUP_DIR" -type f -mtime +"$KEEP_DAYS" -delete
echo "Backup finished: $STAMP"
