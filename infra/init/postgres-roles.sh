#!/bin/sh
# Runs once, when the database is first created.
# pelorant_app can't bypass row security and owns nothing (SPEC 3, Isolation).
set -eu
app_password=$(cat /secrets/postgres_app)
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v pw="$app_password" <<'SQL'
CREATE ROLE pelorant_app LOGIN PASSWORD :'pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
