#!/bin/sh
# Automated PostgreSQL backup script for Hermione (gzip + integrity check + retention + optional S3).
# Required env: PGHOST (default: postgres), PGUSER (default: hermione), PGPASSWORD, PGDATABASE (default: hermione)
# Optional env: BACKUP_DIR (default: /backups), RETENTION_DAYS (default: 14), BACKUP_S3_BUCKET

set -eu

PGHOST="${PGHOST:-postgres}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:-${DB_USER:-hermione}}"
PGDATABASE="${PGDATABASE:-hermione}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

export PGPASSWORD="${PGPASSWORD:-${DB_PASSWORD:-}}"

mkdir -p "${BACKUP_DIR}"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/${PGDATABASE}_${TIMESTAMP}.sql.gz"
TMP_FILE="${OUT_FILE}.tmp"

echo "[backup] Starting backup of ${PGDATABASE}@${PGHOST}:${PGPORT} -> ${OUT_FILE}"

pg_dump -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}" \
  --no-owner --no-privileges --clean --if-exists \
  | gzip -9 > "${TMP_FILE}"

# Verify gzip integrity before committing final file
gzip -t "${TMP_FILE}"
mv "${TMP_FILE}" "${OUT_FILE}"

SIZE_BYTES="$(wc -c < "${OUT_FILE}")"
echo "[backup] Completed successfully (${SIZE_BYTES} bytes): ${OUT_FILE}"

# Optional off-site sync to S3 if AWS CLI and BACKUP_S3_BUCKET are configured
if [ -n "${BACKUP_S3_BUCKET:-}" ] && command -v aws >/dev/null 2>&1; then
  aws s3 cp "${OUT_FILE}" "s3://${BACKUP_S3_BUCKET}/postgres/$(basename "${OUT_FILE}")" --sse AES256
  echo "[backup] Uploaded to s3://${BACKUP_S3_BUCKET}/postgres/$(basename "${OUT_FILE}")"
fi

# Enforce retention policy
DELETED_COUNT="$(find "${BACKUP_DIR}" -type f -name "${PGDATABASE}_*.sql.gz" -mtime +"${RETENTION_DAYS}" -print -delete | wc -l)"
echo "[backup] Retention check (${RETENTION_DAYS}d): removed ${DELETED_COUNT} old backup(s)"
