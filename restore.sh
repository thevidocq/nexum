#!/usr/bin/env bash
# Restore a backup made by backup.sh. REPLACES all the data of this installation.
# Run from the installation folder:  ./restore.sh backups/nexum-<date>[.tar.gpg] [--with-env] [--yes]
#   --with-env  restore .env too: needed on a new server (its secret key decrypts the stored credentials)
#   --yes       do not ask for confirmation
# The images must be built, of the version of the backup or a later one (a later one migrates the data at the start).
set -euo pipefail
cd "$(dirname "$0")"
umask 077

fail() { echo "$1" >&2; exit 1; }
setting() {  # name, file
  [ -f "$2" ] && grep -E "^$1=" "$2" | tail -1 | cut -d= -f2- | tr -d "\"'\r" || true
}
SRC=""; WITH_ENV=0; YES=0
for a in "$@"; do
  case "$a" in
    --with-env) WITH_ENV=1 ;;
    --yes) YES=1 ;;
    -*) fail "Unknown option $a" ;;
    *) SRC="$a" ;;
  esac
done
[ -n "$SRC" ] || fail "Usage: ./restore.sh <backup folder or .tar.gpg> [--with-env] [--yes]"

if [ -f "$SRC" ]; then
  case "$SRC" in *.gpg) ;; *) fail "Not a backup folder nor a .tar.gpg file: $SRC" ;; esac
  command -v gpg >/dev/null || fail "gpg is needed to decrypt $SRC (apt install gnupg)."
  WORK="$(mktemp -d "$(dirname "$SRC")/.restore-XXXXXX")"
  trap 'rm -rf "$WORK"' EXIT
  PASSPHRASE_FILE="${NEXUM_BACKUP_PASSPHRASE_FILE:-$(setting NEXUM_BACKUP_PASSPHRASE_FILE .env)}"
  how=(); [ -z "$PASSPHRASE_FILE" ] || how=(--batch --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE")
  gpg "${how[@]}" --decrypt "$SRC" | tar -C "$WORK" -xf -
  SRC="$(find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -1)"
fi
for f in nexum.dump env.backup manifest.txt SHA256SUMS; do [ -f "$SRC/$f" ] || fail "Not a complete backup: $SRC/$f is missing."; done
SRC="$(cd "$SRC" && pwd)"
(cd "$SRC" && sha256sum -c --quiet SHA256SUMS) || fail "The checksums do not match: the backup is damaged."
cat "$SRC/manifest.txt"

# An older version cannot read newer data: said before anything is touched.
revision="$(sed -n 's/^migration: //p' "$SRC/manifest.txt")"
grep -rqE "^revision[^=]*= *[\"']${revision}[\"']" backend/migrations/versions \
  || fail "This backup is of a newer version (migration $revision): check out that version, build, and restore."

if [ "$WITH_ENV" -eq 0 ]; then
  [ -f .env ] || fail "No .env here: restore the one of the backup with --with-env."
  if [ "$(setting NEXUM_SECRET_KEY .env)" != "$(setting NEXUM_SECRET_KEY "$SRC/env.backup")" ]; then
    echo "WARNING: NEXUM_SECRET_KEY is not the one of the backup: authenticator apps and the stored credentials will not work."
    echo "         Use --with-env to restore the .env of the backup."
  fi
fi
if [ "$YES" -eq 0 ]; then
  echo; echo "This REPLACES all the data of this installation."
  read -r -p "Type RESTORE to continue: " answer
  [ "$answer" = "RESTORE" ] || fail "Cancelled: nothing was changed."
fi

if [ "$WITH_ENV" -eq 1 ]; then
  [ ! -f .env ] || cp .env ".env.before-restore.$(date +%s)"
  install -m 600 "$SRC/env.backup" .env
  echo "- .env restored (the previous one, if any, is .env.before-restore.*)"
fi

echo "- Stopping the application"
docker compose stop web api worker scheduler >/dev/null
# Recreated when .env changed. PostgreSQL on an empty volume first starts by itself to create its roles: ready is when it
# answers over TCP.
docker compose up -d postgres redis >/dev/null
for _ in $(seq 1 60); do
  docker compose exec -T postgres sh -c 'pg_isready -q -h 127.0.0.1 -U "$POSTGRES_USER" -d postgres' && break; sleep 2
done

echo "- Database"
# The roles keep the passwords they were created with: those of the .env in force are given to them again.
docker compose exec -T postgres sh -c 'psql -q -v ON_ERROR_STOP=1 -v db="$POSTGRES_DB" -v owner="$POSTGRES_USER" \
  -v owner_pw="$POSTGRES_PASSWORD" -v app="$NEXUM_APP_DB_USER" -v app_pw="$NEXUM_APP_DB_PASSWORD" -U "$POSTGRES_USER" -d postgres' <<'SQL'
SELECT format('CREATE ROLE %I LOGIN', :'app') WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app') \gexec
ALTER ROLE :"app" PASSWORD :'app_pw';
ALTER ROLE :"owner" PASSWORD :'owner_pw';
DROP DATABASE IF EXISTS :"db" WITH (FORCE);
CREATE DATABASE :"db" OWNER :"owner";
GRANT CONNECT ON DATABASE :"db" TO :"app";
SQL
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error --no-owner' < "$SRC/nexum.dump"
# Queues, locks and rate limits of the data that was replaced. What was waiting is in the database and is queued again.
docker compose exec -T redis redis-cli FLUSHALL >/dev/null

echo "- Starting"
docker compose up -d
./check.sh --wait
echo "Restore complete. An investigation that was running when the backup was made ends as interrupted within two minutes."
