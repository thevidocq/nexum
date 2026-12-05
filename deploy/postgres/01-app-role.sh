#!/bin/sh
# Runs once, on the first start of an empty PostgreSQL volume: creates the application role.
# The owner role (POSTGRES_USER) runs migrations; the API connects as this role, so row-level
# security applies to every query it makes.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_user="$NEXUM_APP_DB_USER" -v app_password="$NEXUM_APP_DB_PASSWORD" <<'SQL'
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password';
GRANT CONNECT ON DATABASE :"DBNAME" TO :"app_user";
SQL
