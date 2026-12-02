#!/bin/sh
# Creates private, encrypted document buckets and one bucket-scoped access key per owning service (SDD §12.5).
# Runs in the minio/mc container (docker compose service "minio-init"); safe to re-run.
set -eu

mc alias set local "${S3_ENDPOINT_URL:-http://minio:9000}" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null

for bucket in application-documents claim-documents; do
  mc mb --ignore-existing "local/$bucket"
  mc anonymous set none "local/$bucket"
  mc encrypt set sse-s3 "local/$bucket"
  mc admin policy create local "$bucket-rw" "/policies/$bucket-rw.json"
done

mc admin user add local "$APPLICATION_DOCS_ACCESS_KEY" "$APPLICATION_DOCS_SECRET_KEY"
mc admin policy attach local application-documents-rw --user "$APPLICATION_DOCS_ACCESS_KEY" 2>/dev/null || true
mc admin user add local "$CLAIM_DOCS_ACCESS_KEY" "$CLAIM_DOCS_SECRET_KEY"
mc admin policy attach local claim-documents-rw --user "$CLAIM_DOCS_ACCESS_KEY" 2>/dev/null || true

echo "init-minio: buckets, encryption and service access keys are ready"
