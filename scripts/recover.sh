#!/usr/bin/env bash
# Runs only inside the disposable CI PostgreSQL container.
set -euo pipefail
test "$POSTGRES_DB" = bridge_test
export PGUSER=postgres
backup=$(mktemp)
trap 'rm -f "$backup"' EXIT
pg_dump -Fc -d bridge_test -f "$backup"
createdb phase6_recovery
pg_restore --exit-on-error --single-transaction --dbname=phase6_recovery "$backup"
proof() {
  psql -X -v ON_ERROR_STOP=1 -At -d "$1" <<'SQL'
SELECT version_num FROM alembic_version;
SELECT count(*) FROM pg_extension WHERE extname='vector';
SELECT count(*) FROM a1.comments;
SELECT count(*) FROM a1.receipts;
SELECT count(*) FROM b1.assignments;
SELECT operation,receipt FROM b1.assignments ORDER BY operation;
SELECT count(*) FROM b1.cases WHERE state='recorded';
SELECT count(*) FROM b1.decisions;
SELECT count(*) FROM b1.history;
SELECT bool_and(relrowsecurity AND relforcerowsecurity) FROM pg_class
 WHERE relnamespace='b1'::regnamespace AND relkind='r';
SELECT has_table_privilege('db_api','b1.assignments','INSERT');
SQL
}
test "$(proof bridge_test)" = "$(proof phase6_recovery)"
test "$(psql -XAt -d phase6_recovery -c 'select count(*) from b1.assignments')" = 1
test "$(psql -XAt -d phase6_recovery -c "select has_table_privilege('db_api','b1.assignments','INSERT')")" = f
test "$(psql -XAt -d phase6_recovery -c 'select version_num from alembic_version')" = 0010
# Exercise rollback of an interrupted change on the restored copy only.
psql -X -v ON_ERROR_STOP=1 -d phase6_recovery -c "BEGIN; UPDATE b1.cases SET state='manual'; ROLLBACK;"
test "$(proof bridge_test)" = "$(proof phase6_recovery)"
echo 'Restore, ledger comparison, role denial and transaction rollback passed'
