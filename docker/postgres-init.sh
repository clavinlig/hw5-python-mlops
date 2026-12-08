#!/bin/sh
set -eu
export PGPASSWORD="$POSTGRES_PASSWORD"
psql -v ON_ERROR_STOP=1 --host postgres --username "$POSTGRES_USER" --dbname postgres <<'SQL'
SELECT format('CREATE DATABASE %I', name)
FROM (VALUES ('airflow'), ('mlflow'), ('pipeline_stats')) AS target(name)
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = target.name)
\gexec
\connect pipeline_stats
\getenv grafana_password GRAFANA_DB_PASSWORD
SELECT format('CREATE ROLE grafana_reader LOGIN PASSWORD %L', :'grafana_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_reader')
\gexec
ALTER ROLE grafana_reader PASSWORD :'grafana_password';
GRANT CONNECT ON DATABASE pipeline_stats TO grafana_reader;
GRANT USAGE ON SCHEMA public TO grafana_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO grafana_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO grafana_reader;
SQL
