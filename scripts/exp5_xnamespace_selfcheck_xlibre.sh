#!/usr/bin/env bash
# Add automated Xnamespace cases to the self-check panel.
# Refactors nsVerdict logic into pure evaluateNsAccess(src, dst), then adds
# 3 automated test cases to runSelfCheck so the three outcomes are verified
# without manual dropdown clicks.
set -u

REPO_DIR="${REPO_DIR:-$PWD/xlibre-25-3-explainer}"
[ -d "$PWD/.git" ] && [ "$(basename "$PWD")" = "xlibre-25-3-explainer" ] && REPO_DIR="$PWD"

FULL_REPO="${FULL_REPO:-swipswaps/xlibre-25-3-explainer}"
PAGES_URL="${PAGES_URL:-https://swipswaps.github.io/xlibre-25-3-explainer/}"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

[ -d "$REPO_DIR/.git" ] || { err "no repo at $REPO_DIR"; exit 0; }

log "Patching src/App.jsx to add Xnamespace self-check cases"
python3 - "$REPO_DIR/src/App.jsx" <<'PY_APP'
import pathlib, re, sys

path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

if "evaluateNsAccess" in text:
    print("[INFO] already has evaluateNsAccess; skipping")
    sys.exit(0)

evaluate_fn = '''
function evaluateNsAccess(src, dst) {
  if (!src || !dst) {
    return { allowed: false, reason: 'Select a source and target client.' };
  }
  // Xnamespace v1.0:
  //   - root is unrestricted and is the privileged management namespace.
  //   - clients in different namespaces cannot directly interact or access
  //     each other's resources.
  //   - the runtime management extension is visible only to superPower
  //     namespaces (today root, plus any namespace explicitly granted
  //     superpower). Other clients cannot discover the extension.
  //   - the protocol is DESIGN DRAFT (opcodes/encodings not frozen).
  //   - Xnamespace is X11-level logical isolation, not a kernel/OS sandbox.
  const srcSuper = src.ns === 'root' || Boolean(src.superpower);
  const dstSuper = dst.ns === 'root' || Boolean(dst.superpower);
  if (srcSuper) {
    return {
      allowed: true,
      reason: `Source is a superPower namespace (${src.ns}). It is unrestricted and can access resources in every namespace, including the management extension.`
    };
  }
  if (src.ns === dst.ns) {
    return {
      allowed: true,
      reason: `Both clients are in the same logical Xnamespace (${src.ns}); selections and resources are shared within that boundary.`
    };
  }
  if (dstSuper) {
    return {
      allowed: false,
      reason: `Blocked: ${src.ns} is not a superPower namespace and cannot access the superPower namespace ${dst.ns}. Only a superPower client can call the management extension; other clients cannot discover it.`
    };
  }
  return {
    allowed: false,
    reason: `Cross-namespace access is blocked (${src.ns} to ${dst.ns}): clients in different namespaces cannot directly interact or access each other's resources. Runtime namespace management is visible only to superPower namespaces (today root, or a namespace explicitly granted superpower). The protocol is still DESIGN DRAFT, and Xnamespace is X11-level logical isolation, not a kernel/OS sandbox.`
  };
}

'''

anchor = 'export default function App()'
if anchor not in text:
    print("[ERROR] App anchor not found"); sys.exit(0)
text = text.replace(anchor, evaluate_fn + anchor, 1)

pattern = re.compile(
    r'const nsVerdict = useMemo\(\(\) => \{.*?\}, \[clients, sourceId, targetId\]\);',
    re.DOTALL
)
new_nsverdict = '''const nsVerdict = useMemo(() => {
    const src = clients.find((c) => c.id === sourceId) || clients[0];
    const dst = clients.find((c) => c.id === targetId) || clients[1];
    return evaluateNsAccess(src, dst);
  }, [clients, sourceId, targetId]);'''
text, count = pattern.subn(new_nsverdict, text, count=1)
if count != 1:
    print("[ERROR] nsVerdict pattern did not match exactly once (count=" + str(count) + ")")
    sys.exit(0)

old_tail = '    setSelfCheck({ running: false, results });\n  };'
tail_count = text.count(old_tail)
if tail_count != 1:
    print("[ERROR] runSelfCheck tail anchor count=" + str(tail_count) + " (expected 1)")
    sys.exit(0)

test_checks = '''    // Xnamespace automated cases (3 required outcomes)
    try {
      const rootClient = { id: 'xfce-panel', ns: 'root', role: 'privileged-wm', superpower: true };
      const workClient = { id: 'browser-a', ns: 'ns-work', role: 'client', superpower: false };
      const sshClient = { id: 'term-b', ns: 'ns-ssh', role: 'client', superpower: false };
      const workSuper = { id: 'browser-a', ns: 'ns-work', role: 'client', superpower: true };

      const c1 = evaluateNsAccess(rootClient, workClient);
      add(
        'Xnamespace: root -> non-root allowed',
        c1.allowed === true && c1.reason.includes('root'),
        c1.allowed ? 'allowed; reason mentions root' : 'unexpected block: ' + c1.reason.slice(0, 80)
      );

      const c2 = evaluateNsAccess(workClient, sshClient);
      add(
        'Xnamespace: cross non-root blocked',
        c2.allowed === false && c2.reason.includes('Cross-namespace') && c2.reason.includes('DESIGN DRAFT'),
        c2.allowed ? 'unexpected allow' : 'blocked; reason mentions Cross-namespace + DESIGN DRAFT'
      );

      const c3 = evaluateNsAccess(workSuper, sshClient);
      add(
        'Xnamespace: superpower non-root -> other allowed',
        c3.allowed === true && c3.reason.includes('ns-work'),
        c3.allowed ? 'allowed; reason mentions ns-work' : 'unexpected block: ' + c3.reason.slice(0, 80)
      );
    } catch (e) {
      add('Xnamespace: automated cases', false, String(e));
    }

    setSelfCheck({ running: false, results });
  };'''
text = text.replace(old_tail, test_checks, 1)

path.write_text(text, encoding="utf-8")
print("[INFO] Xnamespace automated cases added to self-check")
PY_APP

log "Building"
if command -v npm >/dev/null; then
  (cd "$REPO_DIR" && npm run build) || { err "npm run build failed"; exit 0; }
  [ -f "$REPO_DIR/dist/index.html" ] || { err "dist/index.html missing"; exit 0; }
else
  err "npm not found"; exit 0
fi

log "Committing"
(
  cd "$REPO_DIR" || exit 0
  git branch -M main || warn "branch normalize failed"
  [ -n "$(git config user.name || true)" ] || git config user.name "swipswaps"
  [ -n "$(git config user.email || true)" ] || git config user.email "swipswaps@users.noreply.github.com"
  git add -A
  if ! git diff --cached --quiet; then
    git commit -m "feat: automated Xnamespace cases in self-check (root / cross-non-root / superpower)" || warn "commit failed"
  else
    log "no changes to commit"
  fi
  git push -u origin main || warn "push failed"
)

if command -v gh >/dev/null && gh auth status >/dev/null; then
  log "Triggering pages.yml"
  gh workflow run "pages.yml" -R "$FULL_REPO" || warn "workflow run failed"
  sleep 5
  RUN_JSON="$(gh api "repos/${FULL_REPO}/actions/runs?per_page=1" || true)"
  RUN_ID="$(printf '%s' "$RUN_JSON" | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin); r=d.get("workflow_runs") or []; print(r[0].get("id","") if r else "")
except Exception: print("")' || true)"
  case "$RUN_ID" in ''|*[!0-9]*) RUN_ID="" ;; esac
  if [ -n "$RUN_ID" ]; then
    for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
      ST="$(gh api "repos/${FULL_REPO}/actions/runs/${RUN_ID}" --jq '.status' || true)"
      CC="$(gh api "repos/${FULL_REPO}/actions/runs/${RUN_ID}" --jq '.conclusion' || true)"
      log "run ${RUN_ID}: status=${ST:-?} conclusion=${CC:-?}"
      [ "$ST" = "completed" ] && break
      sleep 5
    done
  fi
fi

log "Done. Open ${PAGES_URL} and click Run self-check."
