#!/usr/bin/env bash
# btrfs NOCOW fix + POST remeasure. set -u only; no sed; no set -e.
set -u

REPO_DIR="${REPO_DIR:-$PWD/xlibre-25-3-explainer}"
[ -d "$REPO_DIR/.git" ] || [ -d "$PWD/.git" ] && [ "$(basename "$PWD")" = "xlibre-25-3-explainer" ] && REPO_DIR="$PWD"
FULL_REPO="${FULL_REPO:-swipswaps/xlibre-25-3-explainer}"
DB="${REPO_DIR}/data/xlibre_explainer.db"
BAK="${DB}.bak"
HEALTH="http://127.0.0.1:8000/api/health"
CPS="http://127.0.0.1:8000/api/checkpoints"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

as_root() { if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi; }

[ -d "$REPO_DIR/.git" ] || { err "no repo"; exit 0; }
[ -f "$DB" ] || { err "no DB at $DB"; exit 0; }
command -v chattr >/dev/null || { err "chattr missing"; exit 0; }

FS="$(df -T "${REPO_DIR}/data" 2>/dev/null | tail -1 | awk '{print $2}')"
log "filesystem: ${FS:-unknown}"
[ "$FS" = "btrfs" ] || { warn "not btrfs; skipping"; exit 0; }

log "WAL checkpoint"
python3 - "$DB" <<'PY_CKPT' || warn "checkpoint failed"
import sqlite3, sys
c = sqlite3.connect(sys.argv[1]); c.execute("PRAGMA wal_checkpoint(TRUNCATE);"); c.close()
print("[INFO] checkpointed")
PY_CKPT

log "backup -> $BAK"
cp -a "$DB" "$BAK" || { err "backup failed"; exit 0; }

log "chattr +C data/"
if ! as_root chattr +C "${REPO_DIR}/data"; then
  err "chattr +C failed"; rm -f "$BAK"; exit 0
fi

log "stop backend"
(cd "$REPO_DIR" && docker compose stop backend) || warn "stop failed"

log "remove old DB files"
rm -f "$DB" "${DB}-wal" "${DB}-shm" || warn "rm failed"

log "restore DB (reflink=never)"
if ! cp --reflink=never "$BAK" "$DB"; then
  err "restore failed; backup at $BAK"; exit 0
fi
rm -f "$BAK"

if command -v lsattr >/dev/null; then
  log "lsattr (expect C):"
  lsattr "$DB" 2>&1 || true
fi

log "start backend"
(cd "$REPO_DIR" && docker compose start backend) || warn "start failed"

i=1
while [ "$i" -le 15 ]; do
  curl -fsS -m 2 "$HEALTH" >/dev/null && { log "backend healthy"; break; }
  sleep 2; i=$((i + 1))
done

log "POST 5 samples"
TMP="$(mktemp)"
j=1
while [ "$j" -le 5 ]; do
  m="nocow-$(date +%s%N)-$j"
  curl -sS -o /dev/null -m 5 -w '%{time_starttransfer} %{http_code}\n' \
    -X POST -H 'Content-Type: application/json' \
    -d "{\"note\":\"$m\"}" "$CPS" >> "$TMP" || printf '0 000\n' >> "$TMP"
  j=$((j + 1))
done

python3 - "$TMP" <<'PY_STATS'
import sys
rows = []
for line in open(sys.argv[1], encoding='utf-8'):
    p = line.strip().split()
    if len(p) >= 2:
        try: rows.append((float(p[0])*1000, p[1]))
        except ValueError: pass
if not rows:
    print("no samples"); sys.exit(0)
t = sorted(r[0] for r in rows); n = len(t)
med = t[n//2] if n % 2 else (t[n//2-1] + t[n//2]) / 2
codes = {}
for _, c in rows: codes[c] = codes.get(c, 0) + 1
cs = ','.join(f'{k}x{v}' for k, v in sorted(codes.items()))
print(f"samples={n} codes={cs}")
print(f"ttfb_median={med:.1f}ms min={min(t):.1f}ms max={max(t):.1f}ms")
PY_STATS
rm -f "$TMP"

log "commit"
(
  cd "$REPO_DIR" || exit 0
  git branch -M main || warn "branch normalize failed"
  [ -n "$(git config user.name || true)" ] || git config user.name "swipswaps"
  [ -n "$(git config user.email || true)" ] || git config user.email "swipswaps@users.noreply.github.com"
  git add -A
  if ! git diff --cached --quiet; then
    git commit -m "chore: btrfs NOCOW on data/ + POST remeasure" || warn "commit failed"
  fi
  git push -u origin main || warn "push failed"
)
