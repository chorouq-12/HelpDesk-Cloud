#!/bin/sh
# Sauvegarde PostgreSQL -> stockage objet (S3 en prod via IRSA, MinIO en dev).
set -eu

ts="$(date -u +%Y%m%dT%H%M%SZ)"
key="backups/postgres/helpdesk-${ts}.sql.gz"
export AWS_DEFAULT_REGION="${S3_REGION:-eu-west-3}"

endpoint_opt=""
[ -n "${S3_ENDPOINT:-}" ] && endpoint_opt="--endpoint-url ${S3_ENDPOINT}"
sse_opt=""
[ -n "${S3_SSE:-}" ] && sse_opt="--sse ${S3_SSE}"

echo "Sauvegarde vers s3://${BACKUP_BUCKET}/${key}"
# shellcheck disable=SC2086
pg_dump --no-owner --clean --if-exists | gzip -9 \
  | aws s3 cp - "s3://${BACKUP_BUCKET}/${key}" ${endpoint_opt} ${sse_opt}
echo "Sauvegarde terminée."
