#!/usr/bin/env bash
# Upgrade to the version checked out in this folder (git pull, or git checkout <tag>, comes first).
# Run from the installation folder:  ./upgrade.sh [--force]
#   --force  go on with investigations running: they end as interrupted, and an analyst starts them again
# Backup, build, stop, migrate, start, check. If something fails, INSTALL.md, Going back.
set -euo pipefail
cd "$(dirname "$0")"

sql() { docker compose exec -T postgres sh -c 'psql -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<<"$1"; }
running="$(sql "SELECT count(*) FROM ai_runs WHERE status = 'running'")"
if [ "$running" -gt 0 ] && [ "${1:-}" != "--force" ]; then
  echo "$running investigations are running. Wait for them to end, or ./upgrade.sh --force to interrupt them." >&2
  exit 1
fi

./backup.sh
sim=(); [ -z "$(docker compose --profile sim ps -q simulator 2>/dev/null)" ] || sim=(--profile sim)
echo "Building"
docker compose "${sim[@]}" build
# Nothing of the old version runs while the data is migrated: its code does not know the new tables.
echo "Stopping the application"
docker compose stop web scheduler worker api
echo "Migrating and starting"
docker compose "${sim[@]}" up -d --remove-orphans
./check.sh --wait
docker image prune -f >/dev/null
