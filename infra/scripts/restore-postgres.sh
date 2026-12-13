#!/bin/sh
# Restore a gzipped PostgreSQL backup created by backup-postgres.sh.
# Usage: ./infra/scripts/restore-postgres.sh /backups/hermione_20261213T030000Z.sql.gz

set -eu

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_file.sql.gz>" >&2
  exit 1
fi

BACKUP_FILE="$1"
if [ ! -f "${BACKUP_FILE}" ]; then
  echo "[restore] Backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

PGHOST="${PGHOST:-postgres}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:-${DB_USER:-hermione}}"
PGDATABASE="${PGDATABASE:-hermione}"
export PGPASSWORD="${PGPASSWORD:-${DB_PASSWORD:-}}"

echo "[restore] Verifying archive integrity..."
gzip -t "${BACKUP_FILE}"

echo "[restore] Restoring ${BACKUP_FILE} into ${PGDATABASE}@${PGHOST}:${PGPORT}..."
gunzip -c "${BACKUP_FILE}" | psql -v ON_ERROR_STOP=1 -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}"
echo "[restore] Restore completed successfully."
