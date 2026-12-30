#!/usr/bin/env bash
# Check of an installation, after installing, upgrading or restoring. Run from the installation folder:  ./check.sh [--wait] [--trial]
#   --wait   wait up to three minutes for the services to be ready
#   --trial  worker and scheduler are off on purpose (restore.sh --trial)
# Exit code 0: everything works (warnings included). 1: something does not.
set -uo pipefail
cd "$(dirname "$0")" || exit 1
failed=0
ok()   { printf '  OK    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; failed=1; }
warn() { printf '  WARN  %s\n' "$1"; }
setting() { [ -f .env ] && grep -E "^$1=" .env | tail -1 | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$//' | tr -d "\"'\r"; }
ready() {
  local found; found="$(state)" && return 0
  # A trial has no worker nor scheduler: ready when nothing else is missing.
  [ "$TRIAL" -eq 1 ] && [ -n "$found" ] && [ -z "$(sed -n '/^fail|no \(worker\|scheduler\) /d; /^fail/p' <<<"$found")" ]
}
state() { docker compose exec -T api python -m app.cli health 2>/dev/null; }

WAIT=0; TRIAL=0
for a in "$@"; do case "$a" in --wait) WAIT=1 ;; --trial) TRIAL=1 ;; *) echo "Unknown option $a" >&2; exit 1 ;; esac; done
services="postgres redis api worker scheduler web"; [ "$TRIAL" -eq 0 ] || services="postgres redis api web"

if [ "$WAIT" -eq 1 ]; then
  for _ in $(seq 1 60); do ready && break; sleep 3; done
fi

echo "Containers"
for s in $services; do
  if [ -n "$(docker compose ps -q --status running "$s" 2>/dev/null)" ]; then ok "$s"; else bad "$s is not running (docker compose logs $s)"; fi
done

echo "Application"
answer="$(state)"
if [ -z "$answer" ]; then bad "the API does not answer (docker compose logs migrate api)"; else
  while IFS='|' read -r result text; do
    [[ "$TRIAL" -eq 1 && "$text" == "no "@(worker|scheduler)" "* ]] && continue
    case "$result" in ok) ok "$text" ;; warn) warn "$text" ;; *) bad "$text" ;; esac
  done <<<"$answer"
fi
expected="$(grep -oE 'version: str = "[^"]+"' backend/app/core/config.py | cut -d'"' -f2)"
case "$answer" in *"version $expected"*) ;; *) bad "the running version is not $expected, the one of this folder: ./upgrade.sh" ;; esac

echo "Web"
url="http://$(docker compose port web 8080 2>/dev/null | sed 's/^0\.0\.0\.0:/127.0.0.1:/; s/^\[::\]:/[::1]:/')"
page="$(curl -fsS --max-time 10 "$url/" 2>/dev/null)"
if [[ "$page" == *'<div id="root">'* ]]; then ok "the application is served at $url"; else bad "nothing is served at $url"; fi
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$url/api/v1/auth/me")"
if [ "$code" = 401 ]; then ok "the API answers through it"; else bad "the API does not answer through $url (HTTP $code)"; fi

echo "Safety of the data"
if [ -f .env ]; then
  case "$(stat -c %a .env)" in 600|400) ok ".env is readable by its owner only" ;; *) warn ".env can be read by other users: chmod 600 .env" ;; esac
fi
last="$(find backups -mindepth 1 -maxdepth 1 -name 'nexum-[0-9]*' -mtime -2 2>/dev/null | head -1)"
if [ -n "$last" ]; then ok "a backup of the last two days is in backups/"; else warn "no backup of the last two days in backups/ (./backup.sh; INSTALL.md, Backup)"; fi
[ "$(setting NEXUM_SIMULATOR_ENABLED)" != "true" ] || warn "the source simulator is on: for tests and demos only"

echo
if [ "$failed" -eq 0 ]; then echo "Everything works."; else echo "Something does not work: see FAIL above."; fi
exit "$failed"
