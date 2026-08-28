#!/usr/bin/env bash
set -eu
umask 077

backup_dir=${BACKUP_DIR:-/opt/kouboo-production-green/backups}
env_file=${ENV_FILE:-/opt/kouboo-production-green/shared/env.production.ee8274ca616b737c0f4690248282821172534745}
retention_days=${RETENTION_DAYS:-30}
timestamp=$(date -u +%Y%m%dT%H%M%SZ)

[ -f "$env_file" ] || { echo "production env file is missing" >&2; exit 1; }
set -a
. "$env_file"
set +a

install -d -m 700 "$backup_dir/postgres" "$backup_dir/redis"

postgres_tmp="$backup_dir/postgres/.kouboo-$timestamp.dump"
postgres_backup="$backup_dir/postgres/kouboo-$timestamp.dump"
manifest_tmp="$backup_dir/postgres/.kouboo-$timestamp.manifest.tsv"
manifest_backup="$backup_dir/postgres/kouboo-$timestamp.manifest.tsv"
redis_tmp="$backup_dir/redis/.kouboo-$timestamp.rdb"
redis_backup="$backup_dir/redis/kouboo-$timestamp.rdb"
scratch="kouboo_backup_check_$(printf '%s' "$timestamp" | tr -cd '0-9')"
scratch_created=

cleanup() {
    rm -f -- "$postgres_tmp" "$manifest_tmp" "$redis_tmp"
    if [ -n "$scratch_created" ]; then
        docker exec -u postgres kouboo-green-postgres dropdb -p 25432 -U kouboo --if-exists "$scratch" >/dev/null || true
    fi
}
trap cleanup EXIT

docker exec -u postgres kouboo-green-postgres pg_dump -p 25432 -U kouboo -d kouboo --format=custom >"$postgres_tmp"
docker exec -i -u postgres kouboo-green-postgres pg_restore --list <"$postgres_tmp" >/dev/null
docker exec -u postgres kouboo-green-postgres createdb -p 25432 -U kouboo "$scratch"
scratch_created=1
docker exec -i -u postgres kouboo-green-postgres pg_restore -p 25432 -U kouboo -d "$scratch" --no-owner --no-acl <"$postgres_tmp"

version=$(docker exec -u postgres kouboo-green-postgres psql -p 25432 -U kouboo -d "$scratch" -Atc "select version_num from alembic_version")
printf 'alembic_version\t%s\n' "$version" >"$manifest_tmp"
docker exec -u postgres kouboo-green-postgres psql -p 25432 -U kouboo -d "$scratch" -Atc "select tablename from pg_tables where schemaname='public' order by tablename" |
while IFS= read -r table; do
    stats=$(docker exec -u postgres kouboo-green-postgres psql -p 25432 -U kouboo -d "$scratch" -AtF $'\t' -c "select count(*), coalesce(md5(string_agg(row_hash, '' order by row_hash)), md5('')) from (select md5(row_to_json(t)::text) as row_hash from \"$table\" t) rows")
    printf '%s\t%s\n' "$table" "$stats" >>"$manifest_tmp"
done
docker exec -u postgres kouboo-green-postgres dropdb -p 25432 -U kouboo --if-exists "$scratch"
scratch_created=
mv "$postgres_tmp" "$postgres_backup"
mv "$manifest_tmp" "$manifest_backup"

docker exec kouboo-green-redis redis-cli --no-auth-warning -h 127.0.0.1 -p 26379 -a "$REDIS_PASSWORD" SAVE >/dev/null
docker cp kouboo-green-redis:/data/dump.rdb "$redis_tmp" >/dev/null
test -s "$redis_tmp"
mv "$redis_tmp" "$redis_backup"

find "$backup_dir/postgres" -type f -name 'kouboo-*.dump' -mtime "+$retention_days" -delete
find "$backup_dir/postgres" -type f -name 'kouboo-*.manifest.tsv' -mtime "+$retention_days" -delete
find "$backup_dir/redis" -type f -name 'kouboo-*.rdb' -mtime "+$retention_days" -delete
trap - EXIT

printf 'backup_ok postgres=%s manifest=%s redis=%s\n' "$(basename "$postgres_backup")" "$(basename "$manifest_backup")" "$(basename "$redis_backup")"
