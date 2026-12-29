-- SENTINEL ID — Read-Only PostgreSQL 16 Schema & Compatibility Check Script
-- Execute ONLY against a disposable staging or production PostgreSQL 16 instance (never SQLite).
-- Contains ZERO destructive DDL/DML statements.

SELECT version() AS postgres_version;

SELECT version_num
FROM alembic_version;

SELECT tablename
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;

SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
ORDER BY tablename, indexname;

SELECT conrelid::regclass AS table_name, conname, contype
FROM pg_constraint
WHERE connamespace = 'public'::regnamespace
ORDER BY table_name, conname;

SELECT tgname, tgrelid::regclass AS table_name
FROM pg_trigger
WHERE NOT tgisinternal
ORDER BY table_name, tgname;
