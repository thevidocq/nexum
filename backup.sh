#!/usr/bin/env bash
# Backup of Nexum: the PostgreSQL database and .env. Everything else is rebuilt (Redis holds queues only).
# Run from the installation folder:  ./backup.sh [destination-folder]
# Default destination: backups/nexum-<date>. Keep copies off this server: they contain .env (secrets).
#
# Settings, from the environment or .env:
#   NEXUM_BACKUP_KEEP=7                                 complete backups kept in backups/ (0: all; never one of today removed)
#   NEXUM_BACKUP_GPG_RECIPIENT=<key id or e-mail>       encrypt with a public key: this server cannot read its backups
#   NEXUM_BACKUP_PASSPHRASE_FILE=/root/.nexum-backup    encrypt with a passphrase (AES-256)
# Encrypted, the folder becomes one file, backups/nexum-<date>.tar.gpg.
set -euo pipefail
cd "$(dirname "$0")"
umask 077

setting() {
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f .env ]; then v="$(grep -E "^$1=" .env | tail -1 | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$//' | tr -d "\"'\r" || true)"; fi
  printf '%s' "$v"
}
fail() { echo "$1" >&2; exit 1; }

[ -f .env ] || fail "No .env here: run it from the installation folder."
RECIPIENT="$(setting NEXUM_BACKUP_GPG_RECIPIENT)"
PASSPHRASE_FILE="$(setting NEXUM_BACKUP_PASSPHRASE_FILE)"
KEEP="$(setting NEXUM_BACKUP_KEEP)"; KEEP="${KEEP:-7}"
case "$KEEP" in *[!0-9]*) fail "NEXUM_BACKUP_KEEP must be a number." ;; esac
if [ -n "$RECIPIENT$PASSPHRASE_FILE" ]; then
  command -v gpg >/dev/null || fail "Encryption is set but gpg is not installed (apt install gnupg)."
  [ -z "$PASSPHRASE_FILE" ] || [ -r "$PASSPHRASE_FILE" ] || fail "Cannot read $PASSPHRASE_FILE."
fi

DEFAULT=0; [ -n "${1:-}" ] || DEFAULT=1
DEST="${1:-backups/nexum-$(date +%Y%m%d-%H%M%S)}"
# A failed backup removes its folder: never one that holds other files.
if [ -e "$DEST" ] && { [ ! -d "$DEST" ] || [ -n "$(ls -A "$DEST")" ]; }; then fail "$DEST exists and is not an empty folder."; fi
mkdir -p "$DEST"
DEST="$(cd "$DEST" && pwd)"
complete=0
trap '[ "$complete" -eq 1 ] || { echo "Backup failed: removing $DEST" >&2; rm -rf "$DEST" "$DEST.tar.gpg"; }' EXIT

# The commit the running images were built from: where this folder was when the newest of them was made. During an upgrade the
# folder is already at the next version, and the data is still of this one.
running_commit() {
  local id made newest=""
  for s in api web; do
    id="$(docker compose ps -aq "$s" 2>/dev/null | head -1)"
    [ -n "$id" ] || continue
    made="$(docker image inspect -f '{{.Created}}' "$(docker inspect -f '{{.Image}}' "$id")" 2>/dev/null | cut -d. -f1 | tr -d Z)"
    [[ "$made" > "$newest" ]] && newest="$made"
  done
  { [ -n "$newest" ] && git rev-parse --verify -q "HEAD@{${newest}Z}" 2>/dev/null; } || git rev-parse HEAD 2>/dev/null || echo unknown
}
sql() { docker compose exec -T postgres sh -c 'psql -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<<"$1"; }

echo "Backing up to $DEST"
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "$DEST/nexum.dump"
# Readable to its end: a dump cut by a full disk is found now, not on the day it is needed.
docker compose exec -T postgres pg_restore --file=/dev/null < "$DEST/nexum.dump"
cp .env "$DEST/env.backup"
commit="$(running_commit)"
{
  echo "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "version: $(git show "$commit:backend/app/core/config.py" 2>/dev/null | grep -oE 'version: str = "[^"]+"' | cut -d'"' -f2 || true)"
  echo "commit: $commit"
  echo "migration: $(sql 'SELECT version_num FROM alembic_version')"
} > "$DEST/manifest.txt"
(cd "$DEST" && sha256sum nexum.dump env.backup manifest.txt > SHA256SUMS)

if [ -n "$RECIPIENT$PASSPHRASE_FILE" ]; then
  how=(--symmetric --cipher-algo AES256 --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE")
  [ -z "$RECIPIENT" ] || how=(--encrypt --trust-model always --recipient "$RECIPIENT")
  tar -C "$(dirname "$DEST")" -cf - "$(basename "$DEST")" | gpg --batch --yes "${how[@]}" --output "$DEST.tar.gpg"
  rm -rf "$DEST"
  DEST="$DEST.tar.gpg"
fi
complete=1

if [ "$DEFAULT" -eq 1 ] && [ "$KEEP" -gt 0 ]; then
  # The names carry the date: in order of name, the newest last.
  find backups -mindepth 1 -maxdepth 1 -name 'nexum-[0-9]*' | sort | head -n "-$KEEP" | while read -r old; do
    # One of the last day stays: after a failed upgrade it can be the only one from before it.
    [ -z "$(find "$old" -maxdepth 0 -mtime -1)" ] || continue
    rm -rf "$old"; echo "Removed the old backup $old"
  done
fi
echo "Backup complete: $DEST ($(du -sh "$DEST" | cut -f1))"
[ -n "$RECIPIENT$PASSPHRASE_FILE" ] || echo "It holds the secrets of .env, not encrypted: keep it where only administrators read it."
